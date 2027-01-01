#include "client_guard.h"

#include "sockets.h"

#ifdef _WIN32
#include <iphlpapi.h>
#elif defined(__APPLE__)
#include <libproc.h>
#include <sys/proc_info.h>
#else
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <sstream>
#endif

#include <cstdio>
#include <vector>

namespace testserver {
namespace {
// One end of a connection, or a datagram's sender, in host order
struct End {
    std::uint32_t address = 0;
    std::uint16_t port = 0;
};

// The process that holds a socket: found false when nobody does (or the system does not tell), pid 0 when somebody
// does and the system does not say who
struct Owner {
    bool found = false;
    unsigned long pid = 0;
    std::uint64_t socket = 0; // a UDP socket's own name (ClientGuard::udp_socket)
};

#ifdef _WIN32
// The table's bytes (it can grow between the size call and the read), empty when it cannot be read
template <typename Get> std::vector<std::uint8_t> read_table(Get get) {
    std::vector<std::uint8_t> buffer(16384);
    for (int i = 0; i < 8; ++i) {
        DWORD size = static_cast<DWORD>(buffer.size());
        const DWORD result = get(buffer.data(), &size);
        if (result == NO_ERROR) {
            return buffer;
        }
        if (result != ERROR_INSUFFICIENT_BUFFER) {
            break;
        }
        buffer.resize(size + 4096);
    }
    return {};
}

// The owner of the socket that sent from peer: bound to every interface (the client's are) or to peer's address.
// The client when it is one of several.
Owner udp_owner(End peer, unsigned long client) {
    const auto table = read_table([](void *data, DWORD *size) {
        return GetExtendedUdpTable(data, size, FALSE, AF_INET, UDP_TABLE_OWNER_MODULE, 0);
    });
    Owner owner;
    if (table.empty()) {
        return owner;
    }
    const auto *rows = reinterpret_cast<const MIB_UDPTABLE_OWNER_MODULE *>(table.data());
    for (DWORD i = 0; i < rows->dwNumEntries; ++i) {
        const auto &row = rows->table[i];
        if (ntohs(static_cast<std::uint16_t>(row.dwLocalPort)) != peer.port ||
            (row.dwLocalAddr != 0 && ntohl(row.dwLocalAddr) != peer.address)) {
            continue;
        }
        owner = {row.dwOwningPid != 0, row.dwOwningPid, static_cast<std::uint64_t>(row.liCreateTimestamp.QuadPart)};
        if (row.dwOwningPid == client) {
            break;
        }
    }
    return owner;
}

// The owner of the peer's end of a connection: from it to this server's address and port
Owner tcp_owner(End peer, End server, unsigned long client) {
    const auto table = read_table([](void *data, DWORD *size) {
        return GetExtendedTcpTable(data, size, FALSE, AF_INET, TCP_TABLE_OWNER_PID_CONNECTIONS, 0);
    });
    Owner owner;
    if (table.empty()) {
        return owner;
    }
    const auto *rows = reinterpret_cast<const MIB_TCPTABLE_OWNER_PID *>(table.data());
    for (DWORD i = 0; i < rows->dwNumEntries; ++i) {
        const auto &row = rows->table[i];
        if (ntohs(static_cast<std::uint16_t>(row.dwLocalPort)) != peer.port ||
            ntohs(static_cast<std::uint16_t>(row.dwRemotePort)) != server.port ||
            ntohl(row.dwLocalAddr) != peer.address || ntohl(row.dwRemoteAddr) != server.address) {
            continue;
        }
        owner = {row.dwOwningPid != 0, row.dwOwningPid, 0};
        if (row.dwOwningPid == client) {
            break;
        }
    }
    return owner;
}

std::string image_of(unsigned long pid) {
    HANDLE process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (!process) {
        return "?";
    }
    char path[MAX_PATH];
    DWORD size = MAX_PATH;
    const bool ok = QueryFullProcessImageNameA(process, 0, path, &size) != 0;
    CloseHandle(process);
    return ok ? std::string(path) : std::string("?");
}
#elif defined(__APPLE__)
// The kernel's name for the IPv4 socket of this protocol with these ends that the process holds, 0 when it holds none
// (udp: server is not looked at)
std::uint64_t holds(int pid, int protocol, End peer, End server) {
    const int bytes = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, nullptr, 0);
    if (bytes <= 0) {
        return 0;
    }
    std::vector<proc_fdinfo> fds(static_cast<std::size_t>(bytes) / sizeof(proc_fdinfo) + 32);
    const int got = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, fds.data(), static_cast<int>(fds.size() * sizeof(proc_fdinfo)));
    for (int i = 0; i < got / static_cast<int>(sizeof(proc_fdinfo)); ++i) {
        const auto &fd = fds[static_cast<std::size_t>(i)];
        socket_fdinfo info{};
        if (fd.proc_fdtype != PROX_FDTYPE_SOCKET ||
            proc_pidfdinfo(pid, fd.proc_fd, PROC_PIDFDSOCKETINFO, &info, sizeof(info)) != static_cast<int>(sizeof(info)) ||
            info.psi.soi_protocol != protocol) {
            continue;
        }
        const bool tcp = protocol == IPPROTO_TCP;
        if (info.psi.soi_kind != (tcp ? SOCKINFO_TCP : SOCKINFO_IN)) {
            continue;
        }
        const in_sockinfo &in = tcp ? info.psi.soi_proto.pri_tcp.tcpsi_ini : info.psi.soi_proto.pri_in;
        const std::uint32_t local = ntohl(in.insi_laddr.ina_46.i46a_addr4.s_addr);
        if (!(in.insi_vflag & INI_IPV4) || ntohs(static_cast<std::uint16_t>(in.insi_lport)) != peer.port ||
            (local != peer.address && (tcp || local != 0))) {
            continue;
        }
        if (!tcp || (ntohs(static_cast<std::uint16_t>(in.insi_fport)) == server.port &&
                     ntohl(in.insi_faddr.ina_46.i46a_addr4.s_addr) == server.address)) {
            return in.insi_gencnt ? in.insi_gencnt : 1; // counts the sockets made
        }
    }
    return 0;
}

Owner owner_of(int protocol, End peer, End server, unsigned long client) {
    if (const auto socket = holds(static_cast<int>(client), protocol, peer, server)) {
        return {true, client, socket};
    }
    const int count = proc_listallpids(nullptr, 0);
    std::vector<int> pids(static_cast<std::size_t>(count > 0 ? count : 0) + 64);
    const int got = proc_listallpids(pids.data(), static_cast<int>(pids.size() * sizeof(int)));
    for (int i = 0; i < got; ++i) {
        const int pid = pids[static_cast<std::size_t>(i)];
        if (const auto socket = pid > 0 ? holds(pid, protocol, peer, server) : 0) {
            return {true, static_cast<unsigned long>(pid), socket};
        }
    }
    return {};
}

Owner udp_owner(End peer, unsigned long client) { return owner_of(IPPROTO_UDP, peer, {}, client); }
Owner tcp_owner(End peer, End server, unsigned long client) { return owner_of(IPPROTO_TCP, peer, server, client); }

std::string image_of(unsigned long pid) {
    char path[PROC_PIDPATHINFO_MAXSIZE];
    return proc_pidpath(static_cast<int>(pid), path, sizeof(path)) > 0 ? std::string(path) : std::string("?");
}
#else
// "0100007F:0EDD" of /proc/net: the address as the network's four bytes read as one number, the port in host order
bool parse_end(const std::string &text, End &out) {
    unsigned address = 0;
    unsigned port = 0;
    if (std::sscanf(text.c_str(), "%8X:%4X", &address, &port) != 2) {
        return false;
    }
    out = {ntohl(address), static_cast<std::uint16_t>(port)};
    return true;
}

// The sockets' inodes among a /proc/net table's rows that the test takes; 0 is a socket no process holds any more
template <typename Takes> std::vector<std::string> inodes(const char *table, Takes takes) {
    std::vector<std::string> out;
    std::ifstream file(table);
    std::string line;
    std::getline(file, line); // the heading
    while (std::getline(file, line)) {
        std::istringstream fields(line);
        std::string slot, local, remote, skip, inode;
        fields >> slot >> local >> remote;
        for (int i = 0; i < 6; ++i) { // st, queues, timer, retransmissions, uid, timeout
            fields >> skip;
        }
        End from, to;
        if (fields >> inode && inode != "0" && parse_end(local, from) && parse_end(remote, to) && takes(from, to)) {
            out.push_back("socket:[" + inode + "]");
        }
    }
    return out;
}

bool holds(const std::filesystem::path &process, const std::vector<std::string> &sockets) {
    std::error_code error;
    for (std::filesystem::directory_iterator it(process / "fd", error), end; !error && it != end; it.increment(error)) {
        std::error_code gone;
        const auto target = std::filesystem::read_symlink(it->path(), gone).string();
        for (const auto &s : sockets) {
            if (!gone && target == s) {
                return true;
            }
        }
    }
    return false;
}

// read_table gives the matching sockets as /proc/net has them at the time it is called
template <typename Read> Owner owner_of(Read read_table, unsigned long client) {
    const std::vector<std::string> sockets = read_table();
    if (sockets.empty()) {
        return {};
    }
    const std::filesystem::path proc("/proc");
    if (holds(proc / std::to_string(client), sockets)) {
        return {true, client, 0};
    }
    std::error_code error;
    for (std::filesystem::directory_iterator it(proc, error), end; !error && it != end; it.increment(error)) {
        const auto name = it->path().filename().string();
        if (name.find_first_not_of("0123456789") == std::string::npos && holds(it->path(), sockets)) {
            return {true, std::stoul(name), 0};
        }
    }
    // Nobody holds it. Either it was closed after the table was read (the client's own short-lived socket: nobody's
    // any more, as if the table had been read a moment later), or it is still there and another user's process holds
    // it, whose files cannot be read
    for (const auto &s : read_table()) {
        if (std::find(sockets.begin(), sockets.end(), s) != sockets.end()) {
            return {true, 0, 0};
        }
    }
    return {};
}

std::vector<std::string> udp_inodes(End peer) {
    return inodes("/proc/net/udp", [&](End from, End) {
        return from.port == peer.port && (from.address == 0 || from.address == peer.address);
    });
}

Owner udp_owner(End peer, unsigned long client) {
    return owner_of([&] { return udp_inodes(peer); }, client);
}

Owner tcp_owner(End peer, End server, unsigned long client) {
    const auto takes = [&](End from, End to) {
        return from.port == peer.port && from.address == peer.address && to.port == server.port &&
               to.address == server.address;
    };
    return owner_of([&] { return inodes("/proc/net/tcp", takes); }, client);
}

std::string image_of(unsigned long pid) {
    std::error_code error;
    const auto path = std::filesystem::read_symlink("/proc/" + std::to_string(pid) + "/exe", error);
    return error ? std::string("?") : path.string();
}
#endif
} // namespace

bool ClientGuard::allows_udp(const std::string &service, std::uint32_t peer_address, std::uint16_t peer_port) {
    if (!client_) {
        return true;
    }
    const Owner owner = udp_owner({peer_address, peer_port}, client_);
    if (!owner.found || owner.pid == client_) {
        return true;
    }
    report(service, "a datagram", peer_port, owner.pid);
    return false;
}

bool ClientGuard::allows_tcp(const std::string &service, std::uint32_t peer_address, std::uint16_t peer_port,
                             std::uint32_t server_address, std::uint16_t server_port) {
    if (!client_) {
        return true;
    }
    const Owner owner = tcp_owner({peer_address, peer_port}, {server_address, server_port}, client_);
    if (!owner.found || owner.pid == client_) {
        return true;
    }
    report(service, "a connection", peer_port, owner.pid);
    return false;
}

std::uint64_t ClientGuard::udp_socket(std::uint32_t peer_address, std::uint16_t peer_port) const {
#if defined(_WIN32) || defined(__APPLE__)
    return udp_owner({peer_address, peer_port}, client_).socket;
#else
    const auto sockets = udp_inodes({peer_address, peer_port}); // "socket:[INODE]"
    return sockets.empty() ? 0 : std::stoull(sockets.front().substr(8));
#endif
}

void ClientGuard::report(const std::string &service, const char *what, std::uint16_t port, unsigned long pid) {
    ++refused_;
    const std::uint64_t n = ++counts_[service + ":" + std::to_string(port) + ":" + std::to_string(pid)];
    if (n == 1 || n % 100 == 0) {
        std::printf("rejected: %s: %s from port %u of PID %lu (%s), not this run's client (PID %lu); %llu so far\n",
                    service.c_str(), what, static_cast<unsigned>(port), pid, image_of(pid).c_str(), client_,
                    static_cast<unsigned long long>(n));
        std::fflush(stdout);
    }
}
} // namespace testserver
