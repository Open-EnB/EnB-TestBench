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
//   testserver_selftest --ready FILE [--step MS] [--late MS]
// --late MS: the scenario's [Late] holds all six answers MS of real time; each is timed (never early), a request
// repeated while its answer waits is answered once, and the log has each wait's two lines.
// Prints one line per step; exit code 0 when every step passed.
#include "clock.h"
#include "sockets.h"

#include "net/cord_connection.h"
#include "net/tcp_stream.h"
#include "packets/packet_codec.h"
#include "packets/session_packets.h"
#include "packets/social_packets.h"
#include "packets/world_packets.h"
#include "protocol/message_time.h"

#include <algorithm>
#include <chrono>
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
    testserver::send_at_once(s);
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
    return select(FD_SETSIZE, &reads, nullptr, nullptr, &tv) > 0;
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
            socklen_t size = sizeof(from);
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

    std::size_t count(enb::PacketOpcode op) const {
        std::size_t n = 0;
        for (const auto &[o, p] : packets) {
            if (o == static_cast<std::uint16_t>(op)) {
                ++n;
            }
        }
        return n;
    }

    std::vector<std::uint8_t> payload_of(enb::PacketOpcode op) const {
        for (const auto &[o, p] : packets) {
            if (o == static_cast<std::uint16_t>(op)) {
                return p;
            }
        }
        return {};
    }

    std::vector<std::uint8_t> last_payload_of(enb::PacketOpcode op) const {
        for (auto it = packets.rbegin(); it != packets.rend(); ++it) {
            if (it->first == static_cast<std::uint16_t>(op)) {
                return it->second;
            }
        }
        return {};
    }
};

// AUTH-02: the master's or the sector's drop (scenarios drop_master, drop_sector, drop_sector_refuse,
// drop_sector_silent: docs/test-server.md section 4, [Drop]). mode: master, sector, sector_refuse or sector_silent.
void idle(const std::function<void()> &step, int steps) {
    for (int i = 0; i < steps; ++i) {
        step();
        tick();
    }
}

// --late: real time since a request was sent, and the check that its answer did not come before its time
struct Timed {
    std::chrono::steady_clock::time_point from = std::chrono::steady_clock::now();
    void check(long ms, const std::string &what) const {
        const auto got = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - from).count();
        if (ms > 0 && got < ms) {
            fail("late: " + what + " after " + std::to_string(got) + " ms, before its " + std::to_string(ms));
        }
    }
};

int count_lines(const std::string &path, const std::string &needle) {
    std::ifstream in(path);
    std::string line;
    int n = 0;
    while (std::getline(in, line)) {
        if (line.find(needle) != std::string::npos) {
            ++n;
        }
    }
    return n;
}

void drop_checks(const std::string &mode, const std::string &log_path, const enb::CharacterTicket &character) {
    const auto master_port = static_cast<std::uint16_t>(std::stoi(g_ready["master_port"]));
    const bool silent = mode == "sector_silent";
    const bool refuse = mode == "sector_refuse";
    const bool before = mode == "master_join" || mode == "sector_login"; // When=before: the message is not answered
    const bool is_master = mode.rfind("master", 0) == 0;
    CordClient master(master_port, 0x1234, 0x1111222233334444ull);
    run_until([&] { master.step(); }, [&] { return master.conn->state() == enb::CordState::open; }, "the master's handshake");
    master.send(enb::MasterJoinPacket{character});
    if (mode == "master_join") {
        run_until([&] { master.step(); }, [&] { return master.conn->is_closed(); }, "the master's close by the server");
        if (master.has(enb::PacketOpcode::client_redirect)) {
            fail("drop (before): MASTER_JOIN was answered");
        }
        ok("master: closed by the server on the first MASTER_JOIN, no CLIENT_REDIRECT");
    } else {
        run_until([&] { master.step(); }, [&] { return master.has(enb::PacketOpcode::client_redirect); }, "CLIENT_REDIRECT");
    }
    if (is_master) {
        if (!before) {
            ok("master: CLIENT_REDIRECT answered before the drop");
            run_until([&] { master.step(); }, [&] { return master.conn->is_closed(); }, "the master's close by the server");
            ok("master: closed by the server after the first MASTER_JOIN");
        }
        CordClient again(master_port, 0x1235, 0x1111222233334445ull);
        run_until([&] { again.step(); }, [&] { return again.conn->state() == enb::CordState::open; }, "the master's reconnect handshake");
        again.send(enb::MasterJoinPacket{character});
        run_until([&] { again.step(); }, [&] { return again.has(enb::PacketOpcode::client_redirect); }, "CLIENT_REDIRECT after the reconnect");
        idle([&] { again.step(); }, 100);
        if (again.conn->is_closed()) {
            fail("the master dropped the reconnect too");
        }
        ok("master: reconnect served (handshake, MASTER_JOIN, CLIENT_REDIRECT), not dropped again");
        again.conn->close();
        run_until([&] { again.step(); }, [&] { return again.conn->is_closed(); }, "the reconnect's close");
    } else {
        const auto redirect = enb::decode_payload<enb::ClientRedirectPacket>(master.payload_of(enb::PacketOpcode::client_redirect));
        if (!redirect.value) {
            fail("CLIENT_REDIRECT not decoded");
        }
        master.conn->close();
        run_until([&] { master.step(); }, [&] { return master.conn->is_closed(); }, "the master's close");
        CordClient sector(redirect.value->port, 0x5678, 0x5555666677778888ull);
        run_until([&] { sector.step(); }, [&] { return sector.conn->state() == enb::CordState::open; }, "the sector's handshake");
        enb::LoginPacket login;
        login.ticket = character;
        login.time_sent = static_cast<std::uint32_t>(g_clock.now_ms());
        sector.send(login);
        if (silent) {
            idle([&] { sector.step(); }, 100);
            if (sector.conn->is_closed()) {
                fail("drop (silent): the sector closed the connection");
            }
            sector.send(enb::LogoffRequestPacket{});
            idle([&] { sector.step(); }, 100);
            if (sector.has(enb::PacketOpcode::logoff_confirmation)) {
                fail("drop (silent): LOGOFF_REQUEST was answered");
            }
            ok("sector: silent after the first LOGIN (LOGOFF_REQUEST unanswered, connection kept)");
        } else {
            run_until([&] { sector.step(); }, [&] { return sector.conn->is_closed(); }, "the sector's close by the server");
            ok("sector: closed by the server after the first LOGIN");
        }
        CordClient again(redirect.value->port, 0x5679, 0x5555666677778889ull);
        if (refuse) {
            idle([&] { again.step(); }, 300);
            if (again.conn->state() == enb::CordState::open) {
                fail("reconnect refused: the handshake completed");
            }
            ok("sector: reconnect refused (the handshake gets no answer in 3 s)");
        } else {
            run_until([&] { again.step(); }, [&] { return again.conn->state() == enb::CordState::open; }, "the sector's reconnect handshake");
            login.time_sent = static_cast<std::uint32_t>(g_clock.now_ms());
            again.send(login);
            again.send(enb::LogoffRequestPacket{});
            run_until([&] { again.step(); }, [&] { return again.has(enb::PacketOpcode::logoff_confirmation); }, "LOGOFF_CONFIRMATION after the reconnect");
            if (again.conn->is_closed()) {
                fail("the sector dropped the reconnect too");
            }
            ok("sector: reconnect served (handshake, LOGIN, LOGOFF_CONFIRMATION), not dropped again");
            again.conn->close();
            run_until([&] { again.step(); }, [&] { return again.conn->is_closed(); }, "the reconnect's close");
        }
        if (silent) {
            sector.conn->close();
        }
    }
    const std::string kind = is_master ? "master#1" : "sector#1";
    if (count_lines(log_path, " " + kind + " ") == 0 || count_lines(log_path, " -- drop: ") != 1) {
        fail("the log has not exactly one drop line");
    }
    const int reconnects = count_lines(log_path, "reconnect after the drop");
    if (reconnects != 1 || count_lines(log_path, refuse ? "reconnect after the drop: refused" : "reconnect after the drop: accepted") != 1) {
        fail("the log has not exactly one reconnect line (" + std::to_string(reconnects) + ")");
    }
    ok("log: one drop line and one reconnect line");
}

int run(int argc, char **argv) {
    std::string ready_path;
    bool playback = false;
    std::string drop;     // --drop master|sector|sector_refuse|sector_silent: AUTH-02, the drop scenarios
    std::string conv_adv; // --conv-adv on|off|late|shift: the live conversation fixture (scenarios/conv_adv.conv), its ADVs checked
    long late = 0;        // --late MS
    long timed = 0;       // --timed N: the world has N timed lines soon after LOGIN and one much later
    long adv_expect = -1; // --adv-expect N: the TimeStamp session 2 of the synthetic recording's ADVANCED_POSITIONAL_UPDATE must carry
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--ready" && i + 1 < argc) ready_path = argv[++i];
        else if (a == "--step" && i + 1 < argc) g_step = std::stoi(argv[++i]);
        else if (a == "--playback") playback = true;
        else if (a == "--drop" && i + 1 < argc) drop = argv[++i];
        else if (a == "--late" && i + 1 < argc) late = std::stol(argv[++i]);
        else if (a == "--conv-adv" && i + 1 < argc) conv_adv = argv[++i];
        else if (a == "--timed" && i + 1 < argc) timed = std::stol(argv[++i]);
        else if (a == "--adv-expect" && i + 1 < argc) adv_expect = std::stol(argv[++i]);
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
    testserver::start_sockets();
    in_addr a{};
    inet_pton(AF_INET, g_ready["address"].c_str(), &a);
    g_address = ntohl(a.s_addr);
    g_control = tcp_connect(static_cast<std::uint16_t>(std::stoi(g_ready["control_port"])));

    // the account login
    const Timed auth_at;
    const auto reply = http_get("/AuthLogin?username=selftest&password=selftest&serviceID=2184&version=2.5");
    auth_at.check(late, "the AuthLogin answer");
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
    const Timed connect_at;
    send_tcp(enb::GlobalConnectPacket{ticket, "123456"});
    if (late) { // GLOBAL_LOGIN is not held: only the list behind it
        run_until(pump_tcp, [&] { return has_frame(enb::PacketOpcode::global_login); }, "GLOBAL_LOGIN");
        if (has_frame(enb::PacketOpcode::global_avatar_list)) {
            fail("late: GLOBAL_AVATAR_LIST came with GLOBAL_LOGIN");
        }
    }
    run_until(pump_tcp, [&] { return has_frame(enb::PacketOpcode::global_avatar_list); }, "GLOBAL_AVATAR_LIST");
    if (!has_frame(enb::PacketOpcode::global_login)) {
        fail("no GLOBAL_LOGIN before the avatar list");
    }
    connect_at.check(late, "GLOBAL_AVATAR_LIST");
    ok("global: GLOBAL_LOGIN and GLOBAL_AVATAR_LIST");
    const Timed ticket_at;
    send_tcp(enb::GlobalTicketRequestPacket{0});
    if (late) {
        send_tcp(enb::GlobalTicketRequestPacket{0}); // the request repeated while its answer waits
    }
    run_until(pump_tcp, [&] { return has_frame(enb::PacketOpcode::global_ticket); }, "GLOBAL_TICKET");
    ticket_at.check(late, "GLOBAL_TICKET");
    if (late) {
        idle(pump_tcp, 50);
        const auto n = std::count_if(frames.begin(), frames.end(), [](const enb::TcpFrame &f) {
            return f.opcode == static_cast<std::uint16_t>(enb::PacketOpcode::global_ticket);
        });
        if (n != 1) {
            fail("late: " + std::to_string(n) + " GLOBAL_TICKET answers to a repeated request");
        }
    }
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
    if (!drop.empty()) {
        const auto cut = ready_path.find_last_of("/\\");
        drop_checks(drop, (cut == std::string::npos ? std::string() : ready_path.substr(0, cut + 1)) + "testserver.log", character);
        const std::string quit = "quit\n";
        send(g_control, quit.data(), static_cast<int>(quit.size()), 0);
        closesocket(g_control);
        testserver::stop_sockets();
        return 0;
    }

    // the master
    const Timed master_at;
    CordClient master(static_cast<std::uint16_t>(std::stoi(g_ready["master_port"])), 0x1234, 0x1111222233334444ull);
    run_until([&] { master.step(); }, [&] { return master.conn->state() == enb::CordState::open; }, "the master's handshake");
    master_at.check(late, "the master's handshake");
    ok("master: EA-UDP handshake");
    const Timed handoff_at;
    master.send(enb::MasterJoinPacket{character});
    if (late && !playback) {
        master.send(enb::MasterJoinPacket{character});
    }
    run_until([&] { master.step(); }, [&] { return master.has(enb::PacketOpcode::client_redirect); }, "CLIENT_REDIRECT");
    const auto redirect = enb::decode_payload<enb::ClientRedirectPacket>(master.payload_of(enb::PacketOpcode::client_redirect));
    if (!redirect.value) {
        fail("CLIENT_REDIRECT not decoded");
    }
    handoff_at.check(late, "CLIENT_REDIRECT");
    if (late && !playback) {
        idle([&] { master.step(); }, 50);
        if (master.count(enb::PacketOpcode::client_redirect) != 1) {
            fail("late: a repeated MASTER_JOIN was answered twice");
        }
    }
    ok("master: CLIENT_REDIRECT to sector " + std::to_string(redirect.value->sector) + " port " +
       std::to_string(redirect.value->port));
    // the sector
    if (playback) {
        auto enter_sector = [&](const enb::CharacterTicket &ticket, std::uint16_t sess, std::uint64_t key,
                                std::uint32_t &login_sent_out) {
            const std::size_t redir_before = master.count(enb::PacketOpcode::client_redirect);
            master.send(enb::MasterJoinPacket{ticket});
            run_until([&] { master.step(); },
                      [&] { return master.count(enb::PacketOpcode::client_redirect) > redir_before; },
                      "CLIENT_REDIRECT");
            const auto redir = enb::decode_payload<enb::ClientRedirectPacket>(
                master.last_payload_of(enb::PacketOpcode::client_redirect));
            if (!redir.value) {
                fail("CLIENT_REDIRECT not decoded");
            }
            auto sec = std::make_unique<CordClient>(redir.value->port, sess, key);
            run_until([&] { sec->step(); }, [&] { return sec->conn->state() == enb::CordState::open; },
                      "sector handshake");
            enb::LoginPacket login;
            login.ticket = ticket;
            login.time_sent = static_cast<std::uint32_t>(g_clock.now_ms());
            login_sent_out = login.time_sent;
            sec->send(login);
            return sec;
        };

        std::uint32_t login_t = 0;
        auto sec0 = std::make_unique<CordClient>(redirect.value->port, 0x5678, 0x5555666677778888ull);
        run_until([&] { sec0->step(); }, [&] { return sec0->conn->state() == enb::CordState::open; },
                  "home sector handshake");
        enb::LoginPacket home_login;
        home_login.ticket = character;
        home_login.time_sent = static_cast<std::uint32_t>(g_clock.now_ms());
        sec0->send(home_login);
        run_until([&] { sec0->step(); }, [&] { return sec0->has(enb::PacketOpcode::start); }, "home START");
        if (sec0->count(enb::PacketOpcode::message_string) < 6) {
            fail("home help lines");
        }
        ok("playback: home entry and help lines");

        const auto send_chat = [&](CordClient &c, const std::string &text) {
            enb::ClientChatPacket chat;
            chat.game_id = static_cast<std::int32_t>(character.character_id);
            chat.text = text;
            c.send(chat);
        };
        send_chat(*sec0, "/list");
        run_until([&] { sec0->step(); },
                  [&] { return sec0->count(enb::PacketOpcode::message_string) >= 8; }, "/list answer");
        send_chat(*sec0, "/play 1");
        run_until([&] { sec0->step(); }, [&] { return sec0->has(enb::PacketOpcode::server_handoff); },
                  "/play 1 handoff");
        const auto ho0 = enb::decode_payload<enb::ServerHandoffPacket>(
            sec0->last_payload_of(enb::PacketOpcode::server_handoff));
        if (!ho0.value || ho0.value->ticket.unknown_18[0] != 4505) {
            fail("/play 1 handoff sector");
        }
        ok("playback: /list and /play 1 -> SERVER_HANDOFF 4505");
        sec0->conn->close();
        run_until([&] { sec0->step(); }, [&] { return sec0->conn->is_closed(); }, "sec0 close");

        auto sec1 = enter_sector(ho0.value->ticket, 0x5778, 0x5555666677778889ull, login_t);
        run_until([&] { sec1->step(); }, [&] { return sec1->has(enb::PacketOpcode::server_handoff); },
                  "session 1 handoff");
        const auto st1 = enb::decode_payload<enb::SetClientTimePacket>(
            sec1->payload_of(enb::PacketOpcode::set_client_time));
        if (!st1.value || st1.value->client_sent < login_t || st1.value->server_sent != 5000) {
            fail("session 1 CLIENT_SET_TIME rebase");
        }
        const auto ho1 = enb::decode_payload<enb::ServerHandoffPacket>(
            sec1->last_payload_of(enb::PacketOpcode::server_handoff));
        if (!ho1.value || ho1.value->ticket.unknown_18[0] != 45051) {
            fail("session 1 handoff sector");
        }
        ok("playback: session 1 rebased CLIENT_SET_TIME and handed off to 45051");
        sec1->conn->close();
        run_until([&] { sec1->step(); }, [&] { return sec1->conn->is_closed(); }, "sec1 close");

        auto sec2 = enter_sector(ho1.value->ticket, 0x5878, 0x555566667777888aull, login_t);
        run_until([&] { sec2->step(); },
                  [&] { return sec2->count(enb::PacketOpcode::message_string) >= 1; }, "session 2 first message");
        if (adv_expect >= 0) { // ADVANCED_POSITIONAL_UPDATE: flags u16, GameID i32, TimeStamp u32
            const auto adv = sec2->payload_of(enb::PacketOpcode::advanced_positional_update);
            if (adv.size() < 10) {
                fail("session 2 ADVANCED_POSITIONAL_UPDATE missing");
            }
            const std::uint32_t stamp = adv[6] | adv[7] << 8 | adv[8] << 16 | static_cast<std::uint32_t>(adv[9]) << 24;
            if (stamp != static_cast<std::uint32_t>(adv_expect)) {
                fail("session 2 ADVANCED_POSITIONAL_UPDATE TimeStamp " + std::to_string(stamp) + ", expected " +
                     std::to_string(adv_expect));
            }
            ok("playback: ADVANCED_POSITIONAL_UPDATE TimeStamp " + std::to_string(stamp));
        }
        send_chat(*sec2, "/pause");
        run_until([&] { sec2->step(); },
                  [&] { return sec2->count(enb::PacketOpcode::message_string) >= 2; }, "/pause answer");
        const std::size_t st_before = sec2->count(enb::PacketOpcode::set_client_time);
        sec2->send(enb::RequestTimePacket{200000});
        run_until([&] { sec2->step(); },
                  [&] { return sec2->count(enb::PacketOpcode::set_client_time) > st_before; },
                  "paused REQUEST_TIME");
        const auto st_paused = enb::decode_payload<enb::SetClientTimePacket>(
            sec2->last_payload_of(enb::PacketOpcode::set_client_time));
        if (!st_paused.value || st_paused.value->client_sent != 200000 || st_paused.value->server_sent < 9000) {
            fail("paused REQUEST_TIME recording clock");
        }
        send_chat(*sec2, "/resume");
        run_until([&] { sec2->step(); },
                  [&] { return sec2->count(enb::PacketOpcode::set_client_time) > st_before + 1; },
                  "/resume CLIENT_SET_TIME");
        send_chat(*sec2, "/stop");
        run_until([&] { sec2->step(); }, [&] { return sec2->has(enb::PacketOpcode::server_handoff); },
                  "/stop handoff");
        const auto ho_home = enb::decode_payload<enb::ServerHandoffPacket>(
            sec2->last_payload_of(enb::PacketOpcode::server_handoff));
        if (!ho_home.value || ho_home.value->ticket.unknown_18[0] != 1070) {
            fail("/stop handoff home");
        }
        ok("playback: session 2 /pause, recording clock REQUEST_TIME, /resume, /stop -> 1070");
        sec2->conn->close();
        run_until([&] { sec2->step(); }, [&] { return sec2->conn->is_closed(); }, "sec2 close");

        auto sec3 = enter_sector(ho_home.value->ticket, 0x5978, 0x555566667777888bull, login_t);
        run_until([&] { sec3->step(); }, [&] { return sec3->has(enb::PacketOpcode::start); }, "back home START");
        sec3->send(enb::LogoffRequestPacket{});
        run_until([&] { sec3->step(); }, [&] { return sec3->has(enb::PacketOpcode::logoff_confirmation); },
                  "LOGOFF_CONFIRMATION");
        ok("playback: back home START and LOGOFF_CONFIRMATION");
        sec3->conn->close();
        run_until([&] { sec3->step(); }, [&] { return sec3->conn->is_closed(); }, "sec3 close");
    } else {
        master.conn->close();
        run_until([&] { master.step(); }, [&] { return master.conn->is_closed(); }, "the master's close");

        CordClient sector(redirect.value->port, 0x5678, 0x5555666677778888ull);
        run_until([&] { sector.step(); }, [&] { return sector.conn->state() == enb::CordState::open; }, "the sector's handshake");
        ok("sector: EA-UDP handshake");
        enb::LoginPacket login;
        login.ticket = character;
        login.time_sent = static_cast<std::uint32_t>(g_clock.now_ms());
        const Timed entry_at;
        sector.send(login);
        if (late && conv_adv.empty()) { // while the entry waits: a repeated LOGIN, and another request
            sector.send(login);
            sector.send(enb::RequestTimePacket{static_cast<std::uint32_t>(g_clock.now_ms())});
        }
        if (!conv_adv.empty()) {
            // conv_adv.conv: ADV (stamp 1000), CLIENT_SET_TIME (server clock 5000), ADV, START, 5 ms later ADV. On: the
            // first goes as recorded (no clock sent yet), the others are on 5000 and 5005; off: all as recorded;
            // late (AdvTimeLate=200): 200 ms less than on. shift (ShiftAdvTime): 3999, 4001 and 4007 ms behind the
            // recorded clock (4998 at MS 0) at MS 1, 3 and 9, and as far behind 5000, 5000 and 5005 when played.
            run_until([&] { sector.step(); },
                      [&] { return sector.has(enb::PacketOpcode::start) &&
                                   sector.count(enb::PacketOpcode::advanced_positional_update) >= 3; },
                      "the conversation's ADVs");
            std::vector<std::uint32_t> stamps;
            for (const auto &[op, p] : sector.packets) {
                if (op == static_cast<std::uint16_t>(enb::PacketOpcode::advanced_positional_update) && p.size() >= 10) {
                    stamps.push_back(p[6] | p[7] << 8 | p[8] << 16 | static_cast<std::uint32_t>(p[9]) << 24);
                }
            }
            const std::vector<std::uint32_t> want = conv_adv == "on" ? std::vector<std::uint32_t>{1000, 5000, 5005}
                                                    : conv_adv == "late" ? std::vector<std::uint32_t>{1000, 4800, 4805}
                                                    : conv_adv == "shift" ? std::vector<std::uint32_t>{1001, 999, 998}
                                                                      : std::vector<std::uint32_t>{1000, 1000, 1000};
            if (stamps != want) {
                std::string got;
                for (const auto s : stamps) got += " " + std::to_string(s);
                fail("conversation ADV TimeStamps:" + got + " (RebaseAdvTime " + conv_adv + ")");
            }
            ok("conversation: ADV TimeStamps " + std::to_string(stamps[0]) + " " + std::to_string(stamps[1]) + " " +
               std::to_string(stamps[2]) + " with RebaseAdvTime " + conv_adv);
        }
        const bool world = g_ready.count("world") ? g_ready["world"] != "0" : false;
        if (world || late) {
            run_until([&] { sector.step(); }, [&] { return sector.has(enb::PacketOpcode::start); }, "START");
            entry_at.check(late, "the sector's entry");
            ok("sector: the recorded entry to START, " + std::to_string(sector.packets.size()) + " packets");
        }
        if (timed) { // the world's timed lines, REMOVE messages here; run.py checks their times in the server's log
            const auto lines = std::string("123456789").substr(0, static_cast<std::size_t>(timed));
            std::string want;
            for (int round = 0; round < 2; ++round) { // a second LOGIN starts them again
                if (round) {
                    login.time_sent = static_cast<std::uint32_t>(g_clock.now_ms());
                    sector.send(login);
                }
                want += lines;
                run_until([&] { sector.step(); },
                          [&] { return sector.count(enb::PacketOpcode::remove) >= want.size(); }, "the timed lines");
                idle([&] { sector.step(); }, 50);
                std::string order;
                for (const auto &[op, p] : sector.packets) {
                    if (op == static_cast<std::uint16_t>(enb::PacketOpcode::remove) && !p.empty()) {
                        order += std::to_string(p[0]);
                    }
                }
                if (order != want) {
                    fail("the timed lines came as " + order + ", not " + want);
                }
            }
            ok("sector: " + std::to_string(timed) + " timed lines after each of two LOGINs, once and in order");
        }
        if (late && conv_adv.empty()) {
            const auto clocks = sector.count(enb::PacketOpcode::set_client_time);
            run_until([&] { sector.step(); },
                      [&] { return sector.count(enb::PacketOpcode::set_client_time) >= std::max<std::size_t>(clocks, 2); },
                      "REQUEST_TIME's answer");
            idle([&] { sector.step(); }, 50);
            std::size_t start_at = 0, clock_at = 0;
            for (std::size_t i = 0; i < sector.packets.size(); ++i) {
                if (sector.packets[i].first == static_cast<std::uint16_t>(enb::PacketOpcode::start)) start_at = i;
                if (sector.packets[i].first == static_cast<std::uint16_t>(enb::PacketOpcode::set_client_time)) clock_at = i;
            }
            if (sector.count(enb::PacketOpcode::start) != 1 || clock_at < start_at) {
                fail("late: not one entry with what came after it behind it");
            }
            ok("late: one entry for two LOGINs, the later answer behind it");
        }
        sector.send(enb::LogoffRequestPacket{});
        run_until([&] { sector.step(); }, [&] { return sector.has(enb::PacketOpcode::logoff_confirmation); }, "LOGOFF_CONFIRMATION");
        ok("sector: LOGOFF_CONFIRMATION");
        sector.conn->close();
        run_until([&] { sector.step(); }, [&] { return sector.conn->is_closed(); }, "the sector's close");
    }
    if (master.conn->state() != enb::CordState::closed) {
        master.conn->close();
        run_until([&] { master.step(); }, [&] { return master.conn->is_closed(); }, "the master's close");
    }
    if (late && conv_adv.empty() && !playback) {
        const auto cut = ready_path.find_last_of("/\\");
        const auto log_path = (cut == std::string::npos ? std::string() : ready_path.substr(0, cut + 1)) + "testserver.log";
        for (const std::string point : {"Auth", "Avatars", "Ticket", "Master", "Handoff", "Sector"}) {
            if (count_lines(log_path, "late " + point + ": answer held for " + std::to_string(late) + " ms") != 1 ||
                count_lines(log_path, "late " + point + ": answer sent after ") != 1) {
                fail("late: the log has not one held and one sent line for " + point);
            }
        }
        // over UDP each wait also says what the client got meanwhile
        if (count_lines(log_path, "late Master: meanwhile silent: nothing sent to the client") != 1 ||
            count_lines(log_path, "late Handoff: meanwhile ") != 1 || count_lines(log_path, "late Sector: meanwhile ") != 1 ||
            count_lines(log_path, "datagram(s) sent to the client (acks, keep-alives), no packet") != 2) {
            fail("late: the log does not say what was sent during the UDP waits");
        }
        ok("late: each answer held once and sent once, in the log; acks went on for Handoff and Sector");
    }
    ok("done at " + std::to_string(g_clock.now_ms()) + " ms of the shared clock");
    const std::string quit = "quit\n";
    send(g_control, quit.data(), static_cast<int>(quit.size()), 0);
    closesocket(g_control);
    testserver::stop_sockets();
    return 0;
}
} // namespace

int main(int argc, char **argv) { return run(argc, argv); }
