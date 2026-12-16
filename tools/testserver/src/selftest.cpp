// The test server's self-test in C++: the client's whole path without the game, on EnB-Next's client side of
// the transports, in lock-step with a server started with --pace manual (every step of this program's clock is
// also sent to the server's control port as "sync T", so the two clocks never part):
//   GET /AuthLogin -> the global server (TcpStreamConnection::client: RSA, RC4): VERSION, GLOBAL_CONNECT (expects
//   GLOBAL_LOGIN and GLOBAL_AVATAR_LIST), GLOBAL_TICKET_REQUEST for slot 0 -> the master over EA-UDP
//   (CordConnection::client): MASTER_JOIN, expects CLIENT_REDIRECT -> the sector: LOGIN, then reads until START
//   when the scenario has a world -> LOGOFF_REQUEST, expects LOGOFF_CONFIRMATION.
// Its random input (session keys, padding, the CORD session) is fixed, so two runs give the same server log,
// the time column included.
//
//   testserver_selftest --ready FILE [--step MS]
// Prints one line per step; exit code 0 when every step passed.
#include "clock.h"

#include "net/cord_connection.h"
#include "net/tcp_stream.h"
#include "packets/packet_codec.h"
#include "packets/session_packets.h"
#include "packets/world_packets.h"
#include "protocol/message_time.h"

#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>

#include <cstdio>
#include <fstream>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace {
using testserver::TestClock;

std::map<std::string, std::string> g_ready;
std::uint32_t g_address = 0;
SOCKET g_control = INVALID_SOCKET;
TestClock g_clock;
int g_step = 10;

[[noreturn]] void fail(const std::string &what) {
    std::printf("FAIL %s\n", what.c_str());
    std::exit(1);
}

void ok(const std::string &what) {
    std::printf("ok   %s\n", what.c_str());
    std::fflush(stdout);
}

sockaddr_in endpoint(std::uint16_t port) {
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(g_address);
    a.sin_port = htons(port);
    return a;
}

SOCKET tcp_connect(std::uint16_t port) {
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    const auto a = endpoint(port);
    if (connect(s, reinterpret_cast<const sockaddr *>(&a), sizeof(a)) != 0) {
        fail("connect to port " + std::to_string(port));
    }
    return s;
}

// One step of the shared clock: this program's and, through the control port's "sync", the server's (which
// answers once it has served everything this program sent before the step)
void tick() {
    g_clock.advance(static_cast<std::uint64_t>(g_step));
    const std::string line = "sync " + std::to_string(g_clock.now_ms()) + "\n";
    send(g_control, line.data(), static_cast<int>(line.size()), 0);
    char reply[64];
    if (recv(g_control, reply, sizeof(reply), 0) <= 0) {
        fail("the control port closed");
    }
}

// Runs step until done() or the step budget is spent (steps of the shared clock, not host time)
void run_until(const std::function<void()> &step, const std::function<bool()> &done, const std::string &what,
               int steps = 3000) {
    for (int i = 0; i < steps; ++i) {
        step();
        if (done()) {
            return;
        }
        tick();
    }
    fail(what + ": not within " + std::to_string(steps * g_step) + " ms of the shared clock");
}

bool readable(SOCKET s) {
    fd_set reads;
    FD_ZERO(&reads);
    FD_SET(s, &reads);
    timeval tv{0, 2000}; // host time: only how long a socket is polled, never what the protocol sees
    return select(0, &reads, nullptr, nullptr, &tv) > 0;
}

std::string http_get(const std::string &path) {
    SOCKET s = tcp_connect(static_cast<std::uint16_t>(std::stoi(g_ready["auth_port"])));
    const std::string request = "GET " + path + " HTTP/1.1\r\nHost: test\r\nConnection: close\r\n\r\n";
    send(s, request.data(), static_cast<int>(request.size()), 0);
    std::string reply;
    char buffer[2048];
    run_until(
        [&] {
            while (readable(s)) {
                const int got = recv(s, buffer, sizeof(buffer), 0);
                if (got <= 0) {
                    return;
                }
                reply.append(buffer, got);
            }
        },
        [&] { return reply.find("\r\n\r\n") != std::string::npos && reply.find("Ticket=") != std::string::npos; },
        "the account login's reply");
    closesocket(s);
    return reply;
}

struct SocketSink : enb::ByteStreamSink {
    SOCKET s = INVALID_SOCKET;
    std::size_t write(std::span<const std::uint8_t> bytes) override {
        const int sent = send(s, reinterpret_cast<const char *>(bytes.data()), static_cast<int>(bytes.size()), 0);
        return sent > 0 ? static_cast<std::size_t>(sent) : 0;
    }
};

struct UdpSink : enb::DatagramSink {
    SOCKET s = INVALID_SOCKET;
    void send_datagram(std::span<const std::uint8_t> datagram, std::uint16_t port) override {
        const auto to = endpoint(port);
        sendto(s, reinterpret_cast<const char *>(datagram.data()), static_cast<int>(datagram.size()), 0,
               reinterpret_cast<const sockaddr *>(&to), sizeof(to));
    }
};

// One EA-UDP client connection and the packets read from it
struct CordClient {
    UdpSink sink;
    std::optional<enb::CordConnection> conn;
    std::optional<std::uint16_t> channel;
    std::vector<std::pair<std::uint16_t, std::vector<std::uint8_t>>> packets;

    explicit CordClient(std::uint16_t port, std::uint16_t session, std::uint64_t key) {
        sink.s = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
        sockaddr_in local{};
        local.sin_family = AF_INET;
        local.sin_addr.s_addr = htonl(0x7F000001u);
        bind(sink.s, reinterpret_cast<sockaddr *>(&local), sizeof(local));
        enb::CordClientHandshake hs{session, port, key, {}};
        for (std::size_t i = 0; i < hs.padding.size(); ++i) {
            hs.padding[i] = static_cast<std::uint8_t>(i * 37 + 11);
        }
        conn = enb::CordConnection::client(hs, enb::CordConfig{}, g_clock, sink);
        if (!conn) {
            fail("CordConnection::client");
        }
    }
    ~CordClient() { closesocket(sink.s); }

    void step() {
        std::uint8_t buffer[2048];
        while (readable(sink.s)) {
            sockaddr_in from{};
            int size = sizeof(from);
            const int got = recvfrom(sink.s, reinterpret_cast<char *>(buffer), sizeof(buffer), 0,
                                     reinterpret_cast<sockaddr *>(&from), &size);
            if (got <= 0) {
                break;
            }
            (void)conn->receive(std::span<const std::uint8_t>(buffer, static_cast<std::size_t>(got)), ntohs(from.sin_port));
        }
        conn->pump();
        while (auto message = conn->read()) {
            std::span<const std::uint8_t> rest(message->data);
            while (rest.size() >= enb::packet_header_size) {
                const auto header = enb::decode_packet_header(rest);
                if (!header || header->size < enb::packet_header_size || header->size > rest.size()) {
                    break;
                }
                const auto payload = rest.subspan(enb::packet_header_size, header->size - enb::packet_header_size);
                packets.emplace_back(header->opcode, std::vector<std::uint8_t>(payload.begin(), payload.end()));
                rest = rest.subspan(header->size);
            }
        }
    }

    template <typename P> void send(const P &packet) {
        if (!channel) {
            channel = conn->open_channel(enb::CordChannelMode::reliable_ordered);
        }
        const auto frame = enb::encode_frame(packet);
        if (!frame.value || !channel || !conn->write(*channel, *frame.value)) {
            fail("a packet not queued");
        }
    }

    bool has(enb::PacketOpcode op) const {
        for (const auto &[o, p] : packets) {
            if (o == static_cast<std::uint16_t>(op)) {
                return true;
            }
        }
        return false;
    }

    std::vector<std::uint8_t> payload_of(enb::PacketOpcode op) const {
        for (const auto &[o, p] : packets) {
            if (o == static_cast<std::uint16_t>(op)) {
                return p;
            }
        }
        return {};
    }
};

int run(int argc, char **argv) {
    std::string ready_path;
    for (int i = 1; i + 1 < argc; i += 2) {
        const std::string a = argv[i];
        if (a == "--ready") ready_path = argv[i + 1];
        else if (a == "--step") g_step = std::stoi(argv[i + 1]);
    }
    std::ifstream ready(ready_path);
    std::string line;
    while (std::getline(ready, line)) {
        const auto eq = line.find('=');
        if (eq != std::string::npos) {
            g_ready[line.substr(0, eq)] = line.substr(eq + 1);
        }
    }
    if (g_ready.find("address") == g_ready.end()) {
        std::fprintf(stderr, "testserver_selftest --ready FILE [--step MS]\n");
        return 2;
    }
    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
    in_addr a{};
    inet_pton(AF_INET, g_ready["address"].c_str(), &a);
    g_address = ntohl(a.s_addr);
    g_control = tcp_connect(static_cast<std::uint16_t>(std::stoi(g_ready["control_port"])));

    // the account login
    const auto reply = http_get("/AuthLogin?username=selftest&password=selftest&serviceID=2184&version=2.5");
    const auto t = reply.find("Ticket=");
    const std::string ticket = reply.substr(t + 7, reply.find("\r\n", t) - t - 7);
    ok("account login: ticket " + ticket);

    // the global server
    SocketSink global_sink;
    global_sink.s = tcp_connect(static_cast<std::uint16_t>(std::stoi(g_ready["global_port"])));
    enb::TcpClientHandshake ths;
    ths.session_key = 0x0123456789ABCDEFull;
    for (std::size_t i = 0; i < ths.padding.size(); ++i) {
        ths.padding[i] = static_cast<std::uint8_t>(i * 13 + 5);
    }
    auto tcp = enb::TcpStreamConnection::client(ths, global_sink);
    std::vector<enb::TcpFrame> frames;
    const auto pump_tcp = [&] {
        char buffer[8192];
        while (readable(global_sink.s)) {
            const int got = recv(global_sink.s, buffer, sizeof(buffer), 0);
            if (got <= 0) {
                break;
            }
            std::span<const std::uint8_t> chunk(reinterpret_cast<const std::uint8_t *>(buffer), static_cast<std::size_t>(got));
            while (!chunk.empty()) {
                const auto taken = tcp.receive(chunk);
                if (!taken) {
                    break;
                }
                chunk = chunk.subspan(taken);
            }
        }
        tcp.flush();
        while (auto f = tcp.read_frame()) {
            frames.push_back(std::move(*f));
        }
    };
    const auto has_frame = [&](enb::PacketOpcode op) {
        for (const auto &f : frames) {
            if (f.opcode == static_cast<std::uint16_t>(op)) {
                return true;
            }
        }
        return false;
    };
    run_until(pump_tcp, [&] { return tcp.state() == enb::TcpState::open; }, "the key exchange");
    ok("global: key exchange, RC4 both ways");
    const auto send_tcp = [&](const auto &packet) {
        const auto payload = enb::encode_payload(packet);
        if (!payload.value || !tcp.send_frame(static_cast<std::uint16_t>(std::decay_t<decltype(packet)>::opcode), *payload.value)) {
            fail("a frame not queued");
        }
    };
    send_tcp(enb::VersionRequestPacket{42, 0});
    run_until(pump_tcp, [&] { return has_frame(enb::PacketOpcode::version_response); }, "VERSION_RESPONSE");
    ok("global: VERSION_RESPONSE");
    send_tcp(enb::GlobalConnectPacket{ticket, "123456"});
    run_until(pump_tcp, [&] { return has_frame(enb::PacketOpcode::global_avatar_list); }, "GLOBAL_AVATAR_LIST");
    if (!has_frame(enb::PacketOpcode::global_login)) {
        fail("no GLOBAL_LOGIN before the avatar list");
    }
    ok("global: GLOBAL_LOGIN and GLOBAL_AVATAR_LIST");
    send_tcp(enb::GlobalTicketRequestPacket{0});
    run_until(pump_tcp, [&] { return has_frame(enb::PacketOpcode::global_ticket); }, "GLOBAL_TICKET");
    enb::CharacterTicket character;
    for (const auto &f : frames) {
        if (f.opcode == static_cast<std::uint16_t>(enb::PacketOpcode::global_ticket)) {
            const auto decoded = enb::decode_payload<enb::GlobalTicketPacket>(f.payload);
            if (!decoded.value || decoded.value->status != 0) {
                fail("GLOBAL_TICKET status");
            }
            character = decoded.value->ticket;
        }
    }
    ok("global: GLOBAL_TICKET for character " + std::to_string(character.character_id));
    closesocket(global_sink.s);

    // the master
    CordClient master(static_cast<std::uint16_t>(std::stoi(g_ready["master_port"])), 0x1234, 0x1111222233334444ull);
    run_until([&] { master.step(); }, [&] { return master.conn->state() == enb::CordState::open; }, "the master's handshake");
    ok("master: EA-UDP handshake");
    master.send(enb::MasterJoinPacket{character});
    run_until([&] { master.step(); }, [&] { return master.has(enb::PacketOpcode::client_redirect); }, "CLIENT_REDIRECT");
    const auto redirect = enb::decode_payload<enb::ClientRedirectPacket>(master.payload_of(enb::PacketOpcode::client_redirect));
    if (!redirect.value) {
        fail("CLIENT_REDIRECT not decoded");
    }
    ok("master: CLIENT_REDIRECT to sector " + std::to_string(redirect.value->sector) + " port " +
       std::to_string(redirect.value->port));
    master.conn->close();
    run_until([&] { master.step(); }, [&] { return master.conn->is_closed(); }, "the master's close");

    // the sector
    CordClient sector(redirect.value->port, 0x5678, 0x5555666677778888ull);
    run_until([&] { sector.step(); }, [&] { return sector.conn->state() == enb::CordState::open; }, "the sector's handshake");
    ok("sector: EA-UDP handshake");
    enb::LoginPacket login;
    login.ticket = character;
    login.time_sent = static_cast<std::uint32_t>(g_clock.now_ms());
    sector.send(login);
    const bool world = g_ready.count("world") ? g_ready["world"] != "0" : false;
    if (world) {
        run_until([&] { sector.step(); }, [&] { return sector.has(enb::PacketOpcode::start); }, "START");
        ok("sector: the recorded entry to START, " + std::to_string(sector.packets.size()) + " packets");
    }
    sector.send(enb::LogoffRequestPacket{});
    run_until([&] { sector.step(); }, [&] { return sector.has(enb::PacketOpcode::logoff_confirmation); }, "LOGOFF_CONFIRMATION");
    ok("sector: LOGOFF_CONFIRMATION");
    sector.conn->close();
    run_until([&] { sector.step(); }, [&] { return sector.conn->is_closed(); }, "the sector's close");
    ok("done at " + std::to_string(g_clock.now_ms()) + " ms of the shared clock");
    const std::string quit = "quit\n";
    send(g_control, quit.data(), static_cast<int>(quit.size()), 0);
    closesocket(g_control);
    WSACleanup();
    return 0;
}
} // namespace

int main(int argc, char **argv) { return run(argc, argv); }
