#include "client_guard.h"

#include <ws2tcpip.h>

#include <iphlpapi.h>

#include <cstdio>
#include <vector>

namespace testserver {
namespace {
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
} // namespace

bool ClientGuard::allows_udp(const std::string &service, std::uint32_t peer_address, std::uint16_t peer_port) {
    if (!client_) {
        return true;
    }
    const auto table = read_table([](void *data, DWORD *size) {
        return GetExtendedUdpTable(data, size, FALSE, AF_INET, UDP_TABLE_OWNER_PID, 0);
    });
    if (table.empty()) {
        return true;
    }
    const auto *rows = reinterpret_cast<const MIB_UDPTABLE_OWNER_PID *>(table.data());
    unsigned long other = 0;
    for (DWORD i = 0; i < rows->dwNumEntries; ++i) {
        const auto &row = rows->table[i];
        // the sender's socket: bound to every interface (the client's are) or to the address the datagram came from
        if (ntohs(static_cast<std::uint16_t>(row.dwLocalPort)) != peer_port ||
            (row.dwLocalAddr != 0 && ntohl(row.dwLocalAddr) != peer_address)) {
            continue;
        }
        if (row.dwOwningPid == client_) {
            return true;
        }
        other = row.dwOwningPid;
    }
    if (!other) {
        return true;
    }
    report(service, "a datagram", peer_port, other);
    return false;
}

bool ClientGuard::allows_tcp(const std::string &service, std::uint32_t peer_address, std::uint16_t peer_port,
                             std::uint32_t server_address, std::uint16_t server_port) {
    if (!client_) {
        return true;
    }
    const auto table = read_table([](void *data, DWORD *size) {
        return GetExtendedTcpTable(data, size, FALSE, AF_INET, TCP_TABLE_OWNER_PID_CONNECTIONS, 0);
    });
    if (table.empty()) {
        return true;
    }
    const auto *rows = reinterpret_cast<const MIB_TCPTABLE_OWNER_PID *>(table.data());
    unsigned long other = 0;
    for (DWORD i = 0; i < rows->dwNumEntries; ++i) {
        const auto &row = rows->table[i];
        // the peer's end of this connection: from it to this server's address and port
        if (ntohs(static_cast<std::uint16_t>(row.dwLocalPort)) != peer_port ||
            ntohs(static_cast<std::uint16_t>(row.dwRemotePort)) != server_port ||
            ntohl(row.dwLocalAddr) != peer_address || ntohl(row.dwRemoteAddr) != server_address) {
            continue;
        }
        if (row.dwOwningPid == client_) {
            return true;
        }
        other = row.dwOwningPid;
    }
    if (!other) {
        return true;
    }
    report(service, "a connection", peer_port, other);
    return false;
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
