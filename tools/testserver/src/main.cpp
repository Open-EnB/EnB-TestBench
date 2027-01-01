// The test server (test-plan §11, phase 3S): the account login (plain HTTP, the client's authlogin.dll pointed
// at it by tools/harness/detnet.c), the global server (Westwood TCP: RSA key exchange, RC4, the login messages
// to character select and creation), the master over EA-UDP (MASTER_JOIN answered with CLIENT_REDIRECT) and a
// sector that answers the client's LOGIN with a recorded entry when the scenario has a world (--world FILE,
// run.py passes the scenario's), for one client, on one thread. Time is TestClock's only.
//
//   testserver --scenario FILE --key FILE [--bind auto|ADDR] [--log FILE] [--ready FILE] [--pace wall|manual]
//              [--auth-port N] [--global-port N] [--master-port N] [--sector-port N] [--control-port N]
//
// --bind auto (the default) takes a random address of 127.100-254.100-254.100-254 where every listener binds, so
// each server (and the client pointed at it) has a loopback address of its own, one a finished run's client does not
// know (#47: the first free address was handed to the next run at once). The client is named on the control port
// ("client PID"): the game's sockets then take nothing from any other process (client_guard.h). With
// --expect-client 1 the account login and the game's sockets are not served before that. --ready names a file
// written once everything listens ("address=..." and the ports, one per line). --pace wall advances the clock
// by the host's elapsed time (the driver below, standing in until the client's virtual clock drives it);
// --pace manual advances it only on the control port's lines: "advance N" (by N ms), "sync T" (to T, then serve
// everything already received before answering: the network gate's server half), "time", "quit"; each is
// answered "t=NOW". --pace gate is manual coupled to the client's virtual clock (tools/harness/detnet.c, the
// client half): the game's sockets (the global server's, the master's and the sector's) are read only inside a
// "sync T N", after the N bytes the client has sent them in all have arrived, so nothing reaches the client
// between two syncs; the answer adds what was sent to each client port ("t=T out=tPORT:BYTES,uPORT:BYTES ..."),
// for the client to see it all in its sockets before it reads them. The account login (authlogin.dll's HTTP) is
// served at once in every mode. A scenario's [Late] holds answers by the host's real time (late.h), not TestClock's,
// and is refused with --pace gate.
#include "client_guard.h"
#include "clock.h"
#include "conv_controller.h"
#include "conv_secrets.h"
#include "galaxy_patch.h"
#include "cord_service.h"
#include "late.h"
#include "msglog.h"
#include "playback.h"
#include "scenario.h"
#include "sockets.h"

#include "assets/ini.h"
#include "crypto/rsa.h"
#include "net/tcp_stream.h"
#include "packets/packet_codec.h"
#include "packets/session_packets.h"
#include "packets/world_packets.h"

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <map>
#include <memory>
#include <optional>
#include <random>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

namespace testserver {
namespace {
struct Options {
    std::string scenario;
    std::string key;
    std::string bind = "auto";
    std::string log;
    std::string ready;
    std::string pace = "wall";
    std::uint16_t auth_port = 3800;
    std::uint16_t global_port = 3805;
    std::uint16_t master_port = 3801;
    std::uint16_t master_data_port = 3101;
    std::uint16_t sector_port = 3500;
    std::uint16_t sector_data_port = 3102;
    std::uint16_t control_port = 3899;
    bool expect_client = false;
    std::string world;
    std::string root;
};

// One recorded message of a world file (world_from_trace.py): direction, opcode, name, payload
struct WorldMessage {
    bool to_client = false;
    std::uint64_t at_ms = 0; // a timed line ("@MS s>c ..."): ms after LOGIN
    std::uint16_t opcode = 0;
    std::string name;
    std::vector<std::uint8_t> payload;
};

void close_socket(SOCKET &s) {
    if (s != INVALID_SOCKET) {
        closesocket(s);
        s = INVALID_SOCKET;
    }
}

// exclusive false (the panel listener, 127.0.0.1): not claimed alone, so it never keeps another user of 127.0.0.1 away
SOCKET open_listener(std::uint32_t address, std::uint16_t port, int type, bool exclusive = true) {
    SOCKET s = socket(AF_INET, type, type == SOCK_STREAM ? IPPROTO_TCP : IPPROTO_UDP);
    if (s == INVALID_SOCKET) {
        return s;
    }
    if (exclusive) { // nobody else may take this address and port while we hold it
        claim_address(s, type);
    }
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(address);
    a.sin_port = htons(port);
    if (bind(s, reinterpret_cast<sockaddr *>(&a), sizeof(a)) != 0 ||
        (type == SOCK_STREAM && listen(s, 8) != 0)) {
        closesocket(s);
        return INVALID_SOCKET;
    }
    nonblocking(s);
    return s;
}

std::string dotted(std::uint32_t address) {
    return std::to_string(address >> 24) + "." + std::to_string((address >> 16) & 255) + "." +
           std::to_string((address >> 8) & 255) + "." + std::to_string(address & 255);
}

// every `placeholder` of value replaced by `with` (what is put in is not searched again)
void replace_placeholder(std::string &value, const std::string &placeholder, const std::string &with) {
    for (auto at = value.find(placeholder); at != std::string::npos; at = value.find(placeholder, at + with.size())) {
        value.replace(at, placeholder.size(), with);
    }
}

// %XX and '+' of a query value
std::string url_decode(std::string_view text) {
    std::string out;
    for (std::size_t i = 0; i < text.size(); ++i) {
        if (text[i] == '+') {
            out += ' ';
        } else if (text[i] == '%' && i + 2 < text.size() && std::isxdigit(static_cast<unsigned char>(text[i + 1])) &&
                   std::isxdigit(static_cast<unsigned char>(text[i + 2]))) {
            out += static_cast<char>(std::stoi(std::string(text.substr(i + 1, 2)), nullptr, 16));
            i += 2;
        } else {
            out += text[i];
        }
    }
    return out;
}

std::map<std::string, std::string> query_values(std::string_view query, bool decode_names = false) {
    std::map<std::string, std::string> out;
    while (!query.empty()) {
        const auto amp = query.find('&');
        const auto item = query.substr(0, amp);
        const auto eq = item.find('=');
        std::string key(item.substr(0, eq));
        if (decode_names) { // a POST body's names: decoded before they are redacted or looked up
            key = url_decode(key);
        }
        for (auto &c : key) {
            c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
        out[key] = eq == std::string_view::npos ? "" : url_decode(item.substr(eq + 1));
        query = amp == std::string_view::npos ? std::string_view{} : query.substr(amp + 1);
    }
    return out;
}

// " key=value" per field, sorted by key as the GET /AuthLogin line shows them; a secret's value is never logged
std::string shown_fields(const std::map<std::string, std::string> &values) {
    std::string shown;
    for (const auto &[k, v] : values) {
        shown += " " + k + "=" + (k == "password" || k == "lkey" || k == "ticket" ? std::string("(not logged)") : v);
    }
    return shown;
}

// A query or body as received ("a=1&B=2"): each item kept in its own spelling, but the value of password, lkey and
// ticket (the name percent-decoded, any case) replaced; with names_only just the names, comma-joined, in order
std::string raw_fields(std::string_view fields, bool names_only) {
    std::string out;
    while (!fields.empty()) {
        const auto amp = fields.find('&');
        const auto item = fields.substr(0, amp);
        fields = amp == std::string_view::npos ? std::string_view{} : fields.substr(amp + 1);
        const auto eq = item.find('=');
        const std::string name(item.substr(0, eq));
        std::string key = url_decode(name);
        for (auto &c : key) {
            c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
        if (!out.empty()) {
            out += names_only ? "," : "&";
        }
        out += name;
        if (!names_only && eq != std::string_view::npos) {
            out += "=" + (key == "password" || key == "lkey" || key == "ticket" ? std::string("(not logged)")
                                                                                 : std::string(item.substr(eq + 1)));
        }
    }
    return out;
}

// Whether the head's Content-Type is application/x-www-form-urlencoded (parameters allowed): only then is a body's text
// read as fields
bool form_content_type(const std::string &head) {
    int types = 0;
    bool form = false;
    std::size_t at = head.find("\r\n");
    while (at != std::string::npos) {
        const auto next = head.find("\r\n", at + 2);
        std::string line = head.substr(at + 2, next == std::string::npos ? std::string::npos : next - at - 2);
        at = next;
        const auto colon = line.find(':');
        if (colon == std::string::npos) {
            continue;
        }
        std::string name = line.substr(0, colon);
        while (!name.empty() && (name.back() == ' ' || name.back() == '\t')) name.pop_back();
        for (auto &c : name) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        if (name != "content-type") {
            continue;
        }
        std::string v = line.substr(colon + 1);
        v = v.substr(0, v.find(';'));
        v.erase(0, v.find_first_not_of(" \t"));
        while (!v.empty() && (v.back() == ' ' || v.back() == '\t')) v.pop_back();
        for (auto &c : v) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        ++types;
        form = v == "application/x-www-form-urlencoded";
    }
    return types == 1 && form; // two Content-Types (even alike): not read as a form
}

// The Content-Length of a POST head: 0 when absent, the number, or -1 when malformed (not 1 to 9 digits alone,
// whitespace only around them) or duplicated with different values. Over max_body is the caller's 413.
constexpr long max_body = 16384;
long content_length(const std::string &head) {
    long found = -1;
    bool seen = false;
    std::size_t at = head.find("\r\n");
    while (at != std::string::npos) {
        const auto next = head.find("\r\n", at + 2);
        std::string line = head.substr(at + 2, next == std::string::npos ? std::string::npos : next - at - 2);
        at = next;
        const auto colon = line.find(':');
        if (colon == std::string::npos) {
            continue;
        }
        std::string name = line.substr(0, colon);
        for (auto &c : name) {
            c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
        if (name != "content-length") {
            continue;
        }
        std::string_view v = std::string_view(line).substr(colon + 1);
        while (!v.empty() && (v.front() == ' ' || v.front() == '\t')) v.remove_prefix(1);
        while (!v.empty() && (v.back() == ' ' || v.back() == '\t')) v.remove_suffix(1);
        if (v.empty() || v.size() > 9 || !std::all_of(v.begin(), v.end(), [](char c) { return c >= '0' && c <= '9'; })) {
            return -1;
        }
        const long n = std::stol(std::string(v));
        if (seen && n != found) {
            return -1;
        }
        seen = true;
        found = n;
    }
    return seen ? found : 0;
}

class Server;

// One global (login) connection: the socket is the ByteStreamSink of EnB-Next's TcpStreamConnection
class GlobalConnection : public enb::ByteStreamSink {
public:
    GlobalConnection(SOCKET s, std::string name) : socket_(s), name_(std::move(name)) {}
    ~GlobalConnection() override { close_socket(socket_); }

    std::size_t write(std::span<const std::uint8_t> bytes) override {
        if (socket_ == INVALID_SOCKET || bytes.empty()) {
            return 0;
        }
        const int sent = send(socket_, reinterpret_cast<const char *>(bytes.data()), static_cast<int>(bytes.size()), 0);
        if (sent == SOCKET_ERROR) {
            if (!would_block()) {
                dead_ = true;
            }
            return 0;
        }
        if (sent_to_port) {
            *sent_to_port += static_cast<std::uint64_t>(sent);
        }
        return static_cast<std::size_t>(sent);
    }

    SOCKET socket_;
    std::string name_;
    std::optional<enb::TcpStreamConnection> tcp;
    bool dead_ = false;
    bool silent_ = false; // [Drop] How=silent: what the client sends is read and dropped, nothing is answered
    // [KeyFault] and [Silent]: no TcpStreamConnection (tcp stays empty), silent_ set, and what the log calls it
    std::string fault_;
    std::uint64_t fault_from_ = 0;     // the server's clock when the connection was accepted
    std::uint64_t fault_received_ = 0; // the client's bytes since
    bool opened_ = false;
    std::vector<std::uint8_t> key_bytes_; // what the client sent up to the end of the key exchange, for the log
    std::uint64_t *sent_to_port = nullptr; // the gate's count for the client's port (Server::tcp_sent_)
    // [Late]: the message that waits and those behind it, in order; late_request is the client message that asked
    struct Held {
        std::uint16_t opcode;
        std::vector<std::uint8_t> payload;
        std::string text;
    };
    std::optional<LateWait> late;
    std::vector<Held> held;
    std::uint16_t request = 0;      // the client message being handled
    std::uint16_t late_request = 0;
};

// A TCP connection that trades text: an account login's HTTP request and reply, or the control port's lines
struct TextConnection {
    SOCKET socket = INVALID_SOCKET;
    std::string name;
    std::string head;
    std::string reply;
    std::size_t sent = 0;
    bool done = false;
    bool waiting = false; // control: a "sync" not answered yet
    std::uint64_t need = 0; // control, --pace gate: the bytes the client says it has sent the game's sockets
    bool hanging = false;   // auth, [AuthLogin] Answer=hang: the request was read and is never answered
    bool panel = false;     // accepted on the panel listener (127.0.0.1): serves GET /panel/NAME and nothing else
    std::uint64_t hang_from = 0; // the server's clock when it began to hang
    std::optional<LateWait> late; // auth, [Late] Auth=: the reply is built and waits
    std::string late_line;        // and its log line, written when it goes out
    bool late_auth = false;       // the request being answered is an AuthLogin that [Late] holds
};

class Server {
public:
    Server(const Options &options, TestClock &clock, MessageLog &log, Scenario &scenario,
           const enb::RsaPrivateKey &key)
        : options_(options), clock_(clock), log_(log), scenario_(scenario), key_(key),
          master_("master", clock, log, key, 0, udp_ports_), sector_("sector", clock, log, key, 100, udp_ports_),
          replay_(clock, log, scenario, sector_) {
        if (scenario_.replay_log_format) {
            log_.set_antreplay_format(true);
            master_.set_prefix("Master connection #");
            sector_.set_prefix("Sector connection #");
        }
        master_.on_packet = [this](CordPeer &peer, std::uint16_t op, std::span<const std::uint8_t> payload) {
            const bool due = drop_due("master", op);
            if (!(due && scenario_.drop.before)) {
                handle_master(peer, op, payload);
            }
            if (due) {
                master_.drop(peer, scenario_.drop.silent, scenario_.drop.reconnect, drop_what(op));
            }
        };
        sector_.on_packet = [this](CordPeer &peer, std::uint16_t op, std::span<const std::uint8_t> payload) {
            const bool due = drop_due("sector", op);
            if (!(due && scenario_.drop.before)) {
                handle_sector(peer, op, payload);
            }
            if (due) {
                sector_.drop(peer, scenario_.drop.silent, scenario_.drop.reconnect, drop_what(op));
            }
        };
        if (scenario_.silent_master) {
            master_.silence();
        }
        master_.late_handshake_ms = scenario_.late.master;
        if (scenario_.line.set) {
            line_ = std::make_unique<Line>(scenario_.line, clock_, beside_log("line.log"));
            master_.set_line(line_.get());
            sector_.set_line(line_.get());
        }
        master_.set_guard(&guard_);
        sector_.set_guard(&guard_);
        if (scenario_.log_datagrams) {
            open_datagram_log();
        }
        sector_.on_closed = [this](CordPeer &peer) {
            if (conv_) {
                conv_->on_peer_closed(peer);
            }
            if (use_replay()) {
                replay_.on_peer_closed(peer);
            }
            if (timed_peer_ == peer.key()) {
                timed_stop();
            }
        };
    }

    // Whether a LOGIN is answered from the world file: only then are its timed lines sent
    [[nodiscard]] bool serves_world() const { return !world_.empty() && !use_replay() && scenario_.conversation.empty(); }

    bool load_replay(std::string &error) { return !use_replay() || replay_.load_catalog(error); }

    // [Conversation] File: the recorded conversation the sector plays (conversation.h); false and the error when it
    // cannot be read
    bool load_conversation(std::string &error) {
        if (scenario_.conversation.empty()) {
            return true;
        }
        if (!conv_script_.load(scenario_.conversation, error)) {
            return false;
        }
        for (const auto op : scenario_.chatter) {
            conv_script_.add_chatter(op);
        }
        if (const auto fault = scenario_.shift_adv_time ? conv_script_.shift_fault() : std::string{}; !fault.empty()) {
            error = scenario_.conversation + ": [Replay] ShiftAdvTime: " + fault;
            return false;
        }
        conv_script_.set_lookahead(static_cast<std::size_t>(std::max(0, scenario_.lookahead)));
        set_opcode_names(conv_script_.names());
        conv_.emplace(clock_, log_, sector_, conv_script_);
        conv_->set_rebase_adv_time(scenario_.rebase_adv_time);
        conv_->set_shift_adv_time(scenario_.shift_adv_time);
        conv_->set_adv_time_late(static_cast<std::uint32_t>(scenario_.adv_time_late));
        conv_->set_late_entry(scenario_.late.sector);
        if (conv_script_.has_global()) {
            // the recording's login connections answer the global side (character creation's name checks and
            // results, docs/test-server.md section 12); without them the global side is the script below
            conv_script_.make_global_script(global_script_);
            global_script_.set_lookahead(static_cast<std::size_t>(std::max(0, scenario_.lookahead)));
            const auto start = global_script_.begin_session({});
            if (!start.replies.empty()) {
                error = scenario_.conversation + ": the global session has server messages before the client's first";
                return false;
            }
            global_recorded_ = true;
        }
        return true;
    }

    [[nodiscard]] std::size_t conversation_sessions() const { return conv_ ? conv_script_.sessions().size() : 0; }
    [[nodiscard]] bool conversation_global() const { return global_recorded_; }

    [[nodiscard]] std::string beside_log(const std::string &name) const { // a file beside the server log
        const auto slash = options_.log.find_last_of("/\\");
        return slash == std::string::npos ? name : options_.log.substr(0, slash + 1) + name;
    }

    // [Log] Datagrams=1: datagrams.log beside the server log, one line per client datagram read on the game's UDP
    // sockets: "t=<virtual ms read> cum=<every game-socket byte read so far, this datagram's included, and those a short
    // sync counted lost: the N the detnet gate's rows carry> lost=<the bytes counted lost so far> size=<bytes> ack=<0|1> svc=<master|sector> ops=<opcodes in order, or ->".
    // datagrams.py join RUN adds the send time from detnet_gate.txt.
    void open_datagram_log() {
        const std::string path = beside_log("datagrams.log");
        dgram_file_ = std::fopen(path.c_str(), "wb");
        if (!dgram_file_) {
            return;
        }
        const auto handler = [this](const std::string &service, std::size_t size, bool ack_only,
                                    const std::vector<std::uint16_t> &opcodes) {
            std::string ops;
            for (const auto op : opcodes) {
                ops += (ops.empty() ? "" : ",") + std::to_string(op);
            }
            // cum: the bytes read plus those a short sync counted lost (lost_), the basis of the gate's SENT
            std::fprintf(dgram_file_, "t=%llu cum=%llu lost=%llu size=%zu ack=%d svc=%s ops=%s\n",
                         static_cast<unsigned long long>(clock_.now_ms()),
                         static_cast<unsigned long long>(received() + lost_), static_cast<unsigned long long>(lost_),
                         size, ack_only ? 1 : 0, service.c_str(), ops.empty() ? "-" : ops.c_str());
            std::fflush(dgram_file_);
        };
        master_.on_datagram = handler;
        sector_.on_datagram = handler;
    }

    ~Server() {
        if (dgram_file_) {
            std::fclose(dgram_file_);
        }
        close_socket(auth_);
        close_socket(panel_);
        close_socket(global_);
        close_socket(control_);
        for (auto &h : http_) {
            close_socket(h.socket);
        }
        for (auto &c : controls_) {
            close_socket(c.socket);
        }
    }

    // Every listener on one address; false (nothing held) if one does not bind.
    bool listen_at(std::uint32_t address) {
        // [AuthLogin] Answer=refuse: the auth port is not listened on, so the client's connect is refused
        if (scenario_.auth_answer != "refuse") {
            auth_ = open_listener(address, options_.auth_port, SOCK_STREAM);
        } else {
            const auto a = options_.auth_port;
            if (a == options_.global_port || a == options_.control_port || a == options_.master_port ||
                a == options_.master_data_port || a == options_.sector_port || a == options_.sector_data_port) {
                std::fprintf(stderr, "[AuthLogin] Answer=refuse: the auth port %u is one of this server's own ports, so the "
                                     "connection would not be refused\n", static_cast<unsigned>(a));
                return false;
            }
            SOCKET probe = open_listener(address, options_.auth_port, SOCK_STREAM); // free, or another listener would answer
            const bool bound = probe != INVALID_SOCKET;
            close_socket(probe);
            const bool taken = !bound || is_answered(address, options_.auth_port);
            if (taken) {
                if (!refuse_reported_) {
                    refuse_reported_ = true;
                    std::fprintf(stderr, "[AuthLogin] Answer=refuse: the auth port %u is already in use, so the connection "
                                         "would not be refused\n", static_cast<unsigned>(options_.auth_port));
                }
                return false;
            }
        }
        global_ = open_listener(address, options_.global_port, SOCK_STREAM);
        control_ = open_listener(address, options_.control_port, SOCK_STREAM);
        if ((auth_ == INVALID_SOCKET && scenario_.auth_answer != "refuse") || global_ == INVALID_SOCKET || control_ == INVALID_SOCKET ||
            !master_.open(address, options_.master_port, options_.master_data_port) ||
            !sector_.open(address, options_.sector_port, options_.sector_data_port)) {
            close_socket(auth_);
            close_socket(global_);
            close_socket(control_);
            master_.close();
            sector_.close();
            return false;
        }
        address_ = address;
        scenario_.galaxy.address = address; // where the client dials the master after character select
        return true;
    }

    // The panel listener: 127.0.0.1 at a port the OS picks (port 0, so parallel servers never collide), opened only when
    // a [ServerInfo] value uses @PANELHOST@. EnB-Next's client shows its web panels in WebView2, whose sandboxed network
    // service reaches loopback at 127.0.0.1 only, not at this server's own 127.x.y.z (docs/test-server.md section 4).
    // True when none is wanted or it is open (panel_port()), false (and the error) when it cannot be.
    bool open_panel_listener(std::string &error) {
        if (!scenario_.panel_host_used) {
            return true;
        }
        panel_ = open_listener(0x7F000001u, 0, SOCK_STREAM, false);
        sockaddr_in a{};
        socklen_t size = sizeof(a);
        if (panel_ == INVALID_SOCKET || getsockname(panel_, reinterpret_cast<sockaddr *>(&a), &size) != 0) {
            close_socket(panel_);
            error = "[ServerInfo] @PANELHOST@: no listener on 127.0.0.1 (the panel listener)";
            return false;
        }
        panel_port_ = ntohs(a.sin_port);
        return true;
    }

    [[nodiscard]] std::uint16_t panel_port() const { return panel_port_; } // 0: no panel listener
    [[nodiscard]] std::uint32_t address() const { return address_; }
    [[nodiscard]] bool quit() const { return quit_; }

    // One pass: waits up to wait_ms (host time, only a bound on blocking) for any socket, then serves them all.
    // Returns how many sockets were ready (0: none within wait_ms).
    // game false (--pace gate between syncs): the game's sockets are left alone (no reads, accepts or pumps).
    int poll(int wait_ms, bool game = true) {
        // nothing but the control port is accepted or read before the client is named: the guard cannot yet tell
        const bool client_named = !options_.expect_client || guard_.client() != 0;
        game = game && client_named;
        fd_set reads;
        fd_set writes;
        FD_ZERO(&reads);
        FD_ZERO(&writes);
        if (client_named && auth_ != INVALID_SOCKET) {
            FD_SET(auth_, &reads);
        }
        if (client_named && panel_ != INVALID_SOCKET) {
            FD_SET(panel_, &reads);
        }
        if (game) {
            FD_SET(global_, &reads);
            master_.add_reads(reads);
            sector_.add_reads(reads);
        }
        FD_SET(control_, &reads);
        for (auto &h : http_) { // empty until the client is named: nothing was accepted
            FD_SET(h.socket, h.reply.empty() || h.late ? &reads : &writes);
        }
        if (game) {
            for (auto &g : globals_) {
                FD_SET(g->socket_, &reads);
                if (g->tcp && g->tcp->unsent()) {
                    FD_SET(g->socket_, &writes);
                }
            }
        }
        for (auto &c : controls_) {
            FD_SET(c.socket, &reads);
        }
        timeval tv{0, wait_ms * 1000};
        const int ready = select(FD_SETSIZE, &reads, &writes, nullptr, &tv);
        if (game) {
            if (line_) {
                line_->release();
                sector_.number_tick();
            }
            timed_tick();
            if (use_replay()) {
                replay_.tick();
            }
            if (conv_) {
                conv_->tick();
            }
            master_.pump();
            sector_.pump();
        }
        if (scenario_.late.set) {
            release_late();
        }
        if (ready <= 0) {
            return 0;
        }
        if (auth_ != INVALID_SOCKET && FD_ISSET(auth_, &reads)) {
            accept_http();
        }
        if (panel_ != INVALID_SOCKET && FD_ISSET(panel_, &reads)) {
            accept_panel();
        }
        if (game) {
            if (FD_ISSET(global_, &reads)) {
                accept_global();
            }
            master_.serve(reads);
            sector_.serve(reads);
            if (use_replay()) {
                replay_.tick();
            }
            if (conv_) {
                conv_->tick();
            }
        }
        if (FD_ISSET(control_, &reads)) {
            accept_control();
        }
        for (auto &h : http_) {
            if (FD_ISSET(h.socket, &reads) || FD_ISSET(h.socket, &writes)) {
                serve_http(h);
            }
        }
        std::erase_if(http_, [](const TextConnection &h) { return h.done; });
        for (auto &g : globals_) {
            if (!game) {
                break;
            }
            if (FD_ISSET(g->socket_, &reads)) {
                read_global(*g);
            }
            if (g->tcp && FD_ISSET(g->socket_, &writes)) {
                g->tcp->flush();
            }
        }
        std::erase_if(globals_, [](const std::unique_ptr<GlobalConnection> &g) { return g->dead_; });
        for (auto &c : controls_) {
            if (FD_ISSET(c.socket, &reads)) {
                read_control(c);
            }
        }
        std::erase_if(controls_, [](const TextConnection &c) { return c.done; });
        return ready;
    }

    [[nodiscard]] bool sync_waiting() const {
        return std::any_of(controls_.begin(), controls_.end(), [](const TextConnection &c) { return c.waiting; });
    }

    // --pace gate: every byte the waiting sync says the client sent has been read (or given up on: lost_)
    [[nodiscard]] bool sync_received() const {
        const std::uint64_t got = received() + lost_;
        return std::all_of(controls_.begin(), controls_.end(), [got](const TextConnection &c) { return !c.waiting || got >= c.need; });
    }

    // --pace gate: the client's bytes did not all come within the bound (a datagram to a port nobody serves, or lost)
    void sync_short() {
        for (auto &c : controls_) {
            if (c.waiting && received() + lost_ < c.need) {
                log_.event("gate", "sync: " + std::to_string(c.need) + " bytes sent by the client, " +
                                       std::to_string(received() + lost_) + " arrived: the rest counted lost");
                lost_ = c.need - received();
            }
        }
    }

    // A sync's end: everything received is served (the caller polled until no socket was ready), the EA-UDP
    // services pumped at the new time, then the answer, so the test knows the server's replies are on the wire
    void finish_sync() {
        // [Clock] Marks=: each time the clock has reached is logged once (a scenario waits on the line)
        while (next_mark_ < scenario_.clock_marks.size() && scenario_.clock_marks[next_mark_] <= clock_.now_ms()) {
            log_.event("server", "clock mark " + std::to_string(scenario_.clock_marks[next_mark_]));
            ++next_mark_;
        }
        do { // with a [Line]: what it lets through is served, and the answers that are due at once go out too
            if (use_replay()) {
                replay_.tick();
            }
            if (conv_) {
                conv_->tick();
            }
            if (line_) {
                sector_.number_tick();
            }
            master_.pump();
            sector_.pump();
        } while (line_ && line_->release());
        std::string out;
        if (options_.pace == "gate") { // what each client port has been sent in all: TCP ports t, UDP ports u
            for (const auto &[port, bytes] : tcp_sent_) {
                out += (out.empty() ? " out=t" : ",t") + std::to_string(port) + ":" + std::to_string(bytes);
            }
            for (const auto &[port, count] : udp_ports_.ports()) {
                if (count.bytes) {
                    out += (out.empty() ? " out=u" : ",u") + std::to_string(port) + ":" + std::to_string(count.bytes);
                }
            }
            udp_ports_.answered();
            out += " in=" + std::to_string(received());
        }
        for (auto &c : controls_) {
            if (c.waiting) {
                c.waiting = false;
                const std::string reply = "t=" + std::to_string(clock_.now_ms()) + out + "\n";
                send(c.socket, reply.data(), static_cast<int>(reply.size()), 0);
            }
        }
    }

private:
    // [Late]: every held answer whose time has come goes out
    void release_late() {
        master_.release_late();
        sector_.release_late();
        for (auto &h : http_) {
            if (!h.done && h.late && h.late->due()) {
                h.late->sent(log_, h.name);
                h.late.reset();
                log_.message(h.name, "->", h.late_line);
                serve_http(h);
            }
        }
        std::erase_if(http_, [](const TextConnection &h) { return h.done; });
        for (auto &g : globals_) {
            if (g->dead_ || !g->late || !g->late->due()) {
                continue;
            }
            g->late->sent(log_, g->name_);
            g->late.reset();
            for (const auto &m : std::exchange(g->held, {})) {
                write_global(*g, m.opcode, m.payload, m.text);
            }
        }
    }

    SOCKET accept_one(SOCKET listener) {
        SOCKET s = accept(listener, nullptr, nullptr);
        if (s != INVALID_SOCKET && !selectable(s)) {
            close_socket(s);
        }
        if (s != INVALID_SOCKET) {
            nonblocking(s);
            send_at_once(s);
        }
        return s;
    }

    // accept_one for the game's listeners: a connection another process than the client made is closed at once (#47)
    SOCKET accept_client(SOCKET listener, const char *service, std::uint16_t server_port) {
        sockaddr_in peer{};
        socklen_t size = sizeof(peer);
        SOCKET s = accept(listener, reinterpret_cast<sockaddr *>(&peer), &size);
        if (s == INVALID_SOCKET) {
            return s;
        }
        if (!selectable(s) || !guard_.allows_tcp(service, ntohl(peer.sin_addr.s_addr), ntohs(peer.sin_port), address_, server_port)) {
            closesocket(s);
            return INVALID_SOCKET;
        }
        nonblocking(s);
        send_at_once(s);
        return s;
    }

    // ---- the account login (authlogin.dll's GET /AuthLogin, LKeyUrl's touchsession) ----
    void accept_http() {
        SOCKET s = accept_client(auth_, "auth", options_.auth_port);
        if (s == INVALID_SOCKET) {
            return;
        }
        TextConnection h;
        h.socket = s;
        h.name = "auth#" + std::to_string(++auth_count_);
        log_.event(h.name, "connected");
        http_.push_back(std::move(h));
    }

    // The panel listener's connection: the page's reader is any process of the machine (WebView2's network service, not
    // the client), so the client guard does not apply; it can only fetch the fixed panel pages, which tell nothing
    void accept_panel() {
        SOCKET s = accept_one(panel_);
        if (s == INVALID_SOCKET) {
            return;
        }
        TextConnection h;
        h.socket = s;
        h.panel = true;
        h.name = "panel#" + std::to_string(++panel_count_);
        log_.event(h.name, "connected");
        http_.push_back(std::move(h));
    }

    // an AuthLogin answer's log line: written now, or with the held reply when it goes out
    void answer_log(TextConnection &h, const std::string &text) {
        if (h.late_auth) {
            h.late_line = text;
        } else {
            log_.message(h.name, "->", text);
        }
    }

    void serve_http(TextConnection &h) {
        if (h.late) { // [Late] Auth=: nothing goes out before release_late(); only the client's close is looked for
            char buffer[4096];
            const int got = recv(h.socket, buffer, sizeof(buffer), 0);
            if (got == 0 || (got < 0 && !would_block())) {
                h.late->dropped(log_, h.name);
                close_socket(h.socket);
                h.done = true;
            }
            return;
        }
        if (h.hanging) { // read and never answered: the connection stays open until the client closes it
            char buffer[4096];
            const int got = recv(h.socket, buffer, sizeof(buffer), 0);
            if (got == 0 || (got < 0 && !would_block())) {
                log_.event(h.name, "closed by the client after " + std::to_string(clock_.now_ms() - h.hang_from) +
                                       " ms of the server's clock, unanswered");
                close_socket(h.socket);
                h.done = true;
            }
            return;
        }
        if (h.reply.empty()) {
            char buffer[4096];
            const int got = recv(h.socket, buffer, sizeof(buffer), 0);
            if (got <= 0) {
                if (got == 0 || !would_block()) {
                    log_.event(h.name, "closed by the client before a request");
                    close_socket(h.socket);
                    h.done = true;
                }
                return;
            }
            h.head.append(buffer, got);
            const auto end = h.head.find("\r\n\r\n");
            if (end == std::string::npos) {
                if (h.head.size() > 16384) {
                    log_.event(h.name, "request head too long: closed");
                    close_socket(h.socket);
                    h.done = true;
                }
                return;
            }
            // a POST's body (Content-Length bytes, at most 16 KiB) is read before the answer; a GET never waits
            const std::string head_text = h.head.substr(0, end);
            std::size_t body_size = 0;
            const bool post = head_text.starts_with("POST ");
            const long length = post ? content_length(head_text) : 0;
            if (post && (length < 0 || length > max_body)) { // refused, never dispatched
                const bool bad = length < 0;
                log_.event(h.name, bad ? "POST with a bad Content-Length: 400" : "POST body over 16 KiB: 413");
                h.reply = bad ? "HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                              : "HTTP/1.1 413 Payload Too Large\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
            } else {
                body_size = static_cast<std::size_t>(length);
                if (h.head.size() < end + 4 + body_size) {
                    return; // the rest of the body comes in later segments
                }
                h.reply = respond_http(h, head_text, h.head.substr(end + 4, body_size));
                if (h.hanging) {
                    h.hang_from = clock_.now_ms();
                    return;
                }
                if (h.late_auth) {
                    h.late_auth = false;
                    h.late.emplace(LateWait{"Auth", scenario_.late.auth});
                    h.late->start(log_, h.name);
                    return;
                }
            }
        }
        const int sent = send(h.socket, h.reply.data() + h.sent, static_cast<int>(h.reply.size() - h.sent), 0);
        if (sent > 0) {
            h.sent += static_cast<std::size_t>(sent);
        }
        if (h.sent >= h.reply.size() || (sent == SOCKET_ERROR && !would_block())) {
            end_sending(h.socket);
            close_socket(h.socket);
            log_.event(h.name, "closed");
            h.done = true;
        }
    }

    // The renewal endpoint: the default touchsession.jsp, or the path of the scenario's LKeyUrl
    [[nodiscard]] bool is_touch_path(const std::string &lower) const {
        if (lower.size() >= 17 && lower.ends_with("/touchsession.jsp")) {
            return true;
        }
        for (const auto &[k, v] : scenario_.server_info) {
            if (k == "LKeyUrl" && !v.empty()) {
                const auto scheme = v.find("://");
                const auto slash = v.find('/', scheme == std::string::npos ? 0 : scheme + 3);
                std::string want = slash == std::string::npos ? "/" : v.substr(slash, v.find_first_of("?#", slash) - slash);
                for (auto &c : want) {
                    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
                }
                return want == lower; // LKeyUrl is a full URL (section 5): its path exactly, not another path ending alike
            }
        }
        return false;
    }

    // [AuthLogin] Answer=: the scenario's failure answer, for GET and POST alike; "" when the connection hangs
    std::string fault_answer(TextConnection &h, bool post) {
        const std::string &a = scenario_.auth_answer;
        const std::string type = post ? "text/plain; charset=utf-8" : "text/plain";
        const auto ok_reply = [&](const std::string &body) {
            return "HTTP/1.1 200 OK\r\nContent-Type: " + type + "\r\nServer: AuthServer/2.5\r\nContent-Length: " +
                   std::to_string(body.size()) + "\r\nConnection: close\r\n\r\n" + body;
        };
        if (a == "valid_false") {
            answer_log(h, "200 Valid=FALSE");
            return ok_reply("Valid=FALSE\r\n");
        }
        if (a == "valid_false_code") {
            answer_log(h, "200 Valid=FALSE Code=" + std::to_string(scenario_.auth_code) + " Message=" + scenario_.auth_message);
            return ok_reply("Valid=FALSE\r\nCode=" + std::to_string(scenario_.auth_code) + "\r\nMessage=" + scenario_.auth_message + "\r\n");
        }
        if (a == "valid_false_reason") {
            answer_log(h, "200 Valid=FALSE reasoncode=" + std::to_string(scenario_.auth_reason_code) + " reasontext=" +
                                           scenario_.auth_reason_text + " reasonurl=" + scenario_.auth_reason_url);
            return ok_reply("Valid=FALSE\r\nreasoncode=" + std::to_string(scenario_.auth_reason_code) + "\r\nreasontext=" +
                            scenario_.auth_reason_text + "\r\nreasonurl=" + scenario_.auth_reason_url + "\r\n");
        }
        if (a == "no_valid") {
            answer_log(h, "200 without Valid (Ticket=x)");
            return ok_reply("Ticket=x\r\n");
        }
        if (a == "http500") {
            answer_log(h, "500, empty body");
            return "HTTP/1.1 500 Internal Server Error\r\nServer: AuthServer/2.5\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
        }
        if (a == "redirect302") {
            answer_log(h, "302 Location: " + scenario_.auth_location);
            return "HTTP/1.1 302 Found\r\nServer: AuthServer/2.5\r\nLocation: " + scenario_.auth_location +
                   "\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
        }
        log_.message(h.name, "->", "(no answer: the connection stays open until the client closes it)"); // hang
        h.hanging = true;
        return {};
    }

    // A panel's page (GET <anything>/panel/NAME): the same fixed page on the auth port and on the panel listener
    std::string panel_page(TextConnection &h, const std::string &path, const std::string &lower) {
        const auto name = lower.substr(lower.rfind('/') + 1); // /panel/help: the route's last segment; the query is not logged
        std::string safe; // the name as HTML text: a path's raw characters never become markup
        for (const char c : name) {
            safe += c == '&' ? "&amp;" : c == '<' ? "&lt;" : c == '>' ? "&gt;" : c == '"' ? "&quot;" : std::string(1, c);
        }
        log_.message(h.name, "<-", "GET " + path);
        log_.message(h.name, "->", "200 panel " + name);
        // a static reference page (owner-accepted crops, panelrect content): no script, animation, time or external request,
        // and nothing from the request but the route's name, so every load of one route draws the same pixels
        std::string bars;
        for (const char *c : {"#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#911eb4", "#46f0f0", "#f032e6"}) {
            bars += std::string("<td style=\"width:40px;height:24px;background:") + c + "\"></td>";
        }
        const std::string page =
            "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>EnB-TestBench panel " + safe + "</title></head>"
            "<body style=\"margin:12px;background:#123;color:#eee;font:16px Arial,sans-serif\">"
            "<div style=\"font-size:20px;font-weight:bold\">EnB-TestBench test server: panel " + safe + "</div>"
            "<table style=\"border-collapse:collapse;margin:10px 0\"><tr>" + bars + "</tr></table>"
            "<div>"
            "<span style=\"display:inline-block;width:90px;height:40px;border:2px solid #eee;margin-right:8px\"></span>"
            "<span style=\"display:inline-block;width:90px;height:40px;border:2px solid #f58231;margin-right:8px\"></span>"
            "<span style=\"display:inline-block;width:90px;height:40px;border:2px solid #46f0f0\"></span></div>"
            // a field and a link drawn as plain styled text: nothing focusable, selectable or hover-styled
            "<div style=\"margin:10px 0\"><span style=\"display:inline-block;width:200px;padding:2px 4px;background:#fff;"
            "color:#000;border:1px solid #888\">EnB-TestBench</span> <span style=\"color:#9cf;text-decoration:underline\">"
            "a link</span></div>"
            "<div>0123456789 ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz</div>"
            "</body></html>";
        return "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nServer: AuthServer/2.5\r\nContent-Length: " +
               std::to_string(page.size()) + "\r\nConnection: close\r\n\r\n" + page;
    }

    std::string respond_http(TextConnection &h, const std::string &head, const std::string &body_in) {
        const auto line_end = head.find("\r\n");
        const std::string line = head.substr(0, line_end);
        std::istringstream words(line);
        std::string method;
        std::string target;
        words >> method >> target;
        const auto q = target.find('?');
        const std::string path = target.substr(0, q);
        std::string lower = path;
        for (auto &c : lower) {
            c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
        if (h.panel) { // the panel listener serves the pages and nothing else: no sign-in, no ServerInfo, no renewal
            if (method == "GET" && lower.find("/panel/") != std::string::npos) {
                return panel_page(h, path, lower); // answered here, never handed to the other routes (/panel/serverinfo is a page)
            }
            log_.message(h.name, "<-", method + " " + path);
            log_.message(h.name, "->", "404");
            return "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
        }
        const bool auth_path = (method == "GET" && lower == "/authlogin") || (method == "POST" && lower.ends_with("/authlogin"));
        h.late_auth = auth_path && scenario_.late.auth != 0;
        if (auth_path && scenario_.raw_auth_request) { // [Log] RawAuthRequest=1
            std::string shown_line = line; // the line as received, the query's secret values replaced
            const auto at_target = line.find(target);
            if (q != std::string::npos && at_target != std::string::npos) {
                shown_line = line.substr(0, at_target + q + 1) + raw_fields(std::string_view(target).substr(q + 1), false) +
                             line.substr(at_target + target.size());
            }
            log_.message(h.name, "<-", "raw request line: " + shown_line);
            std::string content_type;
            bool folded_secret = false;
            for (auto at = line_end; at != std::string::npos && at < head.size();) {
                const auto next = head.find("\r\n", at + 2);
                std::string header = head.substr(at + 2, next == std::string::npos ? std::string::npos : next - at - 2);
                at = next;
                if (!header.empty() && (header[0] == ' ' || header[0] == '\t')) { // a folded line goes with its header
                    log_.message(h.name, "<-", folded_secret ? std::string("raw header: (continuation, not logged)")
                                                             : "raw header: " + header);
                    continue;
                }
                folded_secret = false;
                const auto colon = header.find(':');
                std::string name = colon == std::string::npos ? std::string() : header.substr(0, colon);
                while (!name.empty() && (name.back() == ' ' || name.back() == '\t')) name.pop_back();
                for (auto &c : name) {
                    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
                }
                if (name == "authorization" || name == "proxy-authorization" || name == "cookie" || name == "set-cookie") {
                    header = header.substr(0, colon + 1) + " (not logged)"; // the name and its place stay
                    folded_secret = true;
                } else if (name == "content-type") {
                    const auto v = header.find_first_not_of(" \t", colon + 1);
                    content_type = v == std::string::npos ? std::string() : header.substr(v);
                }
                log_.message(h.name, "<-", "raw header: " + header);
            }
            if (method == "POST" || !body_in.empty()) { // key names only of a form body; anything else is not parsed
                const bool form = form_content_type(head);
                if (form) {
                    log_.message(h.name, "<-", "raw body keys: " + raw_fields(body_in, true));
                } else {
                    log_.message(h.name, "<-", "raw body: " + std::to_string(body_in.size()) + " bytes, Content-Type " +
                                                   (content_type.empty() ? std::string("(none)") : content_type) + " (not logged)");
                }
            }
        }
        if (auth_path && !scenario_.auth_answer.empty()) {
            const bool post = method == "POST";
            if (post) {
                log_.message(h.name, "<-", "POST " + path + (scenario_.raw_auth_request && !form_content_type(head) ? std::string(" (body not logged)")
                                                                                                     : shown_fields(query_values(body_in, true))));
            } else {
                log_.message(h.name, "<-", "GET /AuthLogin" + shown_fields(query_values(q == std::string::npos ? "" : std::string_view(target).substr(q + 1), true)));
            }
            return fault_answer(h, post);
        }
        if (method == "GET" && lower == "/authlogin") {
            auto values = query_values(q == std::string::npos ? "" : std::string_view(target).substr(q + 1));
            const auto &user = values["username"];
            const auto &password = values["password"];
            // the query without the password: the test account's name and the client's other fields
            std::string shown;
            if (scenario_.raw_auth_request) { // [Log] RawAuthRequest=1: password, lkey and ticket, whatever their spelling
                shown = shown_fields(query_values(q == std::string::npos ? "" : std::string_view(target).substr(q + 1), true));
            } else {
                for (const auto &[k, v] : values) {
                    shown += " " + k + "=" + (k == "password" ? std::string("(not logged)") : v);
                }
            }
            log_.message(h.name, "<-", "GET /AuthLogin" + shown);
            const bool ok = (scenario_.account.empty() || scenario_.account == user) &&
                            (scenario_.password.empty() || scenario_.password == password);
            const std::string body = ok ? "Valid=TRUE\r\nTicket=" + scenario_.ticket + "\r\n" : "Valid=FALSE\r\n";
            answer_log(h, ok ? "200 Valid=TRUE Ticket=" + (scenario_.raw_auth_request ? std::string("(not logged)") : scenario_.ticket)
                                          : std::string("200 Valid=FALSE"));
            return "HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nServer: AuthServer/2.5\r\nContent-Length: " +
                   std::to_string(body.size()) + "\r\nConnection: close\r\n\r\n" + body;
        }
        if (method == "POST" && lower.ends_with("/authlogin")) { // <base>/AuthLogin: the server URL may carry a path (section 1) // EnB-Next's server interface 0.1, section 4
            auto values = query_values(body_in, true);
            log_.message(h.name, "<-", "POST " + path + (scenario_.raw_auth_request && !form_content_type(head) ? std::string(" (body not logged)")
                                                                                                 : shown_fields(values))); // before the lookups add empty keys
            const auto &user = values["username"];
            const auto &password = values["password"];
            const bool ok = (scenario_.account.empty() || scenario_.account == user) &&
                            (scenario_.password.empty() || scenario_.password == password);
            const std::string body = ok ? "Valid=TRUE\r\nTicket=" + scenario_.ticket + "\r\n" : "Valid=FALSE\r\n";
            answer_log(h, ok ? "200 Valid=TRUE Ticket=(not logged)" : std::string("200 Valid=FALSE"));
            return "HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nServer: AuthServer/2.5\r\nContent-Length: " +
                   std::to_string(body.size()) + "\r\nConnection: close\r\n\r\n" + body;
        }
        if (method == "POST" && is_touch_path(lower)) { // section 5: the body is lkey=<key>
            auto values = query_values(body_in, true);
            log_.message(h.name, "<-", "POST " + path + shown_fields(values));
            const bool ok = !values["lkey"].empty() && ++touches_ > static_cast<std::uint64_t>(scenario_.renewal_fail_first);
            const std::string body = ok ? "Success" : "Failed";
            log_.message(h.name, "->", ok ? "200 Success" : "200 Failed");
            return "HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nServer: AuthServer/2.5\r\nContent-Length: " +
                   std::to_string(body.size()) + "\r\nConnection: close\r\n\r\n" + body;
        }
        if (method == "GET" && scenario_.server_info_answered && lower.ends_with("/serverinfo")) { // section 3
            log_.message(h.name, "<-", "GET " + path);
            std::string body;
            const std::string self = dotted(address_) + ":" + std::to_string(options_.auth_port);
            const std::string panel_host = "127.0.0.1:" + std::to_string(panel_port_); // the panel listener (empty value if none)
            for (const auto &[k, v] : scenario_.server_info) {
                std::string value = v;
                replace_placeholder(value, "@SERVER@", self); // this server's own host:port, which each run picks (docs/test-server.md section 4)
                replace_placeholder(value, "@PANELHOST@", panel_host); // where a WebView2 panel can reach it: 127.0.0.1, the OS's port
                body += k + "=" + value + "\r\n";
            }
            log_.message(h.name, "->", "200 ServerInfo");
            return "HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nServer: AuthServer/2.5\r\nContent-Length: " +
                   std::to_string(body.size()) + "\r\nConnection: close\r\n\r\n" + body;
        }
        if (method == "GET" && scenario_.server_info_answered && lower.find("/panel/") != std::string::npos) { // a panel's page
            return panel_page(h, path, lower);
        }
        if (method == "GET" && lower.size() >= 17 && lower.ends_with("/touchsession.jsp")) {
            log_.message(h.name, "<-", "GET " + path);
            // retail's touch carries lkey= in the query; one without it is answered as before and is not counted
            const bool keyed = !query_values(q == std::string::npos ? "" : std::string_view(target).substr(q + 1), true)["lkey"].empty();
            if (keyed && ++touches_ <= static_cast<std::uint64_t>(scenario_.renewal_fail_first)) { // [Renewal] FailFirst=N
                log_.message(h.name, "->", "200 Failed");
                return "HTTP/1.1 200 \r\nServer: AuthServer/2.5\r\nContent-Type: text/plain; charset=ISO-8859-1\r\n"
                       "Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n6\r\nFailed\r\n0\r\n\r\n";
            }
            log_.message(h.name, "->", "200 Success");
            return "HTTP/1.1 200 \r\nServer: AuthServer/2.5\r\nContent-Type: text/plain; charset=ISO-8859-1\r\n"
                   "Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n7\r\nSuccess\r\n0\r\n\r\n";
        }
        log_.message(h.name, "<-", method + " " + path);
        log_.message(h.name, "->", "404");
        return "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
    }

    // ---- the global server ----
    void accept_global() {
        SOCKET s = accept_client(global_, "global", options_.global_port);
        if (s == INVALID_SOCKET) {
            return;
        }
        const std::string prefix = scenario_.replay_log_format ? "Global connection #" : "global#";
        auto g = std::make_unique<GlobalConnection>(s, prefix + std::to_string(++global_count_));
        sockaddr_in peer{};
        socklen_t peer_size = sizeof(peer);
        if (getpeername(s, reinterpret_cast<sockaddr *>(&peer), &peer_size) == 0) {
            g->sent_to_port = &tcp_sent_[ntohs(peer.sin_port)];
            *g->sent_to_port = 0; // a new connection is a new socket, also on a port the client had before
        }
        log_.event(g->name_, "connected");
        if (drop_done_ && scenario_.drop.connection == "global") { // [Drop]: this is the reconnect
            if (!scenario_.drop.reconnect) {
                log_.event(g->name_, "reconnect after the drop: refused (closed before the key exchange)");
                return;    // g's destructor closes the socket
            }
            log_.event(g->name_, "reconnect after the drop: accepted");
        }
        if (scenario_.silent_global) {
            log_.event(g->name_, "silent: accepted, 0 bytes sent, nothing will be sent");
            keep_faulted(std::move(g), "silent");
            return;
        }
        if (scenario_.key_fault.set) {
            send_key_fault(std::move(g));
            return;
        }
        const auto key = enb::encode_tcp_public_key(key_.public_key());
        log_.message(g->name_, "->", "RSA public key, " + std::to_string(key.size()) + " bytes", key);
        g->tcp.emplace(enb::TcpStreamConnection::server(&key_, *g));
        globals_.push_back(std::move(g));
    }

    // [KeyFault]: the server's own public-key message with the scenario's lengths written over its length fields (both
    // fields' places are the unaltered message's) and cut to Send bytes; nothing else is ever sent. load_key_fault has
    // checked Send against the message's size.
    void send_key_fault(std::unique_ptr<GlobalConnection> g) {
        const auto &f = scenario_.key_fault;
        auto bytes = enb::encode_tcp_public_key(key_.public_key());
        const std::size_t whole = bytes.size();
        const std::size_t exponent_at = 4 + key_.public_key().modulus.encode().size();
        std::string what;
        const std::size_t cut = f.send ? std::min<std::size_t>(*f.send, whole) : whole;
        const auto put = [&bytes, &what, cut](std::size_t at, std::uint32_t value, const char *field) {
            for (std::size_t i = 0; i < 4; ++i) {
                bytes[at + i] = static_cast<std::uint8_t>(value >> (24 - 8 * i));
            }
            char text[48];
            std::snprintf(text, sizeof(text), "%s length 0x%08x", field, static_cast<unsigned>(value));
            what += (what.empty() ? "" : ", ") + std::string(text) +
                    (at >= cut ? " (not sent)" : at + 4 > cut ? " (partly sent)" : "");
        };
        if (f.modulus_length) {
            put(0, *f.modulus_length, "modulus");
        }
        if (f.exponent_length) {
            put(exponent_at, *f.exponent_length, "exponent");
        }
        if (f.send) {
            bytes.resize(std::min<std::size_t>(*f.send, whole));
            what += std::string(what.empty() ? "" : ", ") + "truncated";
        }
        const std::size_t sent = g->write(bytes);
        log_.message(g->name_, "->", "keyfault " + what + ": " + std::to_string(sent) + " of " + std::to_string(whole) +
                                         " bytes sent", std::span<const std::uint8_t>(bytes).first(sent));
        if (f.close) {
            log_.event(g->name_, "keyfault: closed by the server");
            end_sending(g->socket_); // a FIN, so the client reads what was sent before it
            return;                        // g's destructor closes the socket
        }
        keep_faulted(std::move(g), "keyfault");
    }

    void keep_faulted(std::unique_ptr<GlobalConnection> g, const char *fault) {
        g->silent_ = true;
        g->fault_ = fault;
        g->fault_from_ = clock_.now_ms();
        globals_.push_back(std::move(g));
    }

    void read_global(GlobalConnection &g) {
        char buffer[8192];
        const int got = recv(g.socket_, buffer, sizeof(buffer), 0);
        if (got > 0) {
            global_received_ += static_cast<std::uint64_t>(got);
            if (g.silent_) { // [Drop] How=silent: the bytes are counted (the network gate's), nothing is read or answered
                if (!g.fault_.empty() && g.fault_received_ == 0) {
                    log_.event(g.name_, g.fault_ + ": the client sent data (not read, not answered)");
                }
                g.fault_received_ += static_cast<std::uint64_t>(got);
                return;
            }
        }
        if (!g.tcp) { // [KeyFault], [Silent]: only the client's end of the connection is left to see
            if (got == 0 || (got == SOCKET_ERROR && !would_block())) {
                log_.event(g.name_, g.fault_ + ": " +
                                        (got == 0 ? std::string("closed by the client")
                                                  : "socket error " + std::to_string(last_socket_error())) +
                                        " after " + std::to_string(clock_.now_ms() - g.fault_from_) + " ms, " +
                                        std::to_string(g.fault_received_) + " bytes received");
                g.dead_ = true;
            }
            return;
        }
        if (got == 0 || (got == SOCKET_ERROR && !would_block())) {
            log_.event(g.name_, got == 0 ? "closed by the client" : "socket error " + std::to_string(last_socket_error()));
            if (g.late) {
                g.late->dropped(log_, g.name_);
            }
            g.tcp->peer_closed();
            g.dead_ = true;
        } else if (got > 0) {
            std::span<const std::uint8_t> chunk(reinterpret_cast<const std::uint8_t *>(buffer), got);
            if (!g.opened_) {
                g.key_bytes_.insert(g.key_bytes_.end(), chunk.begin(), chunk.end());
            }
            while (!chunk.empty()) {
                const auto taken = g.tcp->receive(chunk);
                if (taken == 0) {
                    break;
                }
                chunk = chunk.subspan(taken);
            }
        }
        if (!g.opened_ && g.tcp->state() == enb::TcpState::open) {
            g.opened_ = true;
            log_.message(g.name_, "--", "key exchange done: RC4 both ways", g.key_bytes_);
        }
        if (g.tcp->state() == enb::TcpState::failed) {
            log_.event(g.name_, "key exchange or frame failed: closed");
            g.dead_ = true;
            return;
        }
        while (auto frame = g.tcp->read_frame()) {
            log_.message(g.name_, "<-", log_.label(frame->opcode, frame->payload.size()), frame->payload);
            if (g.late && frame->opcode == g.late_request) {
                log_.event(g.name_, "late " + std::string(g.late->point) + ": the request again, one answer");
                continue;
            }
            g.request = frame->opcode;
            const bool due = drop_due("global", frame->opcode);
            if (!(due && scenario_.drop.before)) {
                if (global_recorded_) {
                    handle_global_recorded(g, *frame);
                } else {
                    handle_global(g, *frame);
                }
            }
            if (due) {
                drop_global(g, drop_what(frame->opcode));
                return;
            }
        }
    }

    // ---- [Drop] (AUTH-02): one connection ends at a scripted point ----
    // True once, on the Nth client message of the scenario's opcode on the scenario's kind of connection.
    bool drop_due(const char *kind, std::uint16_t opcode) {
        const auto &d = scenario_.drop;
        if (!d.set || drop_done_ || d.connection != kind || d.opcode != opcode) {
            return false;
        }
        if (++drop_seen_ < d.count) {
            return false;
        }
        drop_done_ = true;
        return true;
    }

    [[nodiscard]] std::string drop_what(std::uint16_t opcode) const {
        const int n = scenario_.drop.count;
        return std::string(scenario_.drop.before ? "at" : "after") + " client message " + std::to_string(n) + (n % 100 >= 11 && n % 100 <= 13 ? "th"
                                                       : n % 10 == 1 ? "st" : n % 10 == 2 ? "nd" : n % 10 == 3 ? "rd" : "th") +
               " " + opcode_name(opcode) + " (0x" + hex_opcode(opcode) + ")" +
               (scenario_.drop.before ? ", not answered" : "");
    }

    static std::string hex_opcode(std::uint16_t opcode) {
        char text[8];
        std::snprintf(text, sizeof(text), "%04x", opcode);
        return text;
    }

    void drop_global(GlobalConnection &g, const std::string &why) {
        log_.event(g.name_, std::string("drop: ") + (scenario_.drop.silent ? "silent from now on" : "closed by the server") +
                                " " + why);
        if (scenario_.drop.silent) {
            g.silent_ = true;
            return;
        }
        if (g.tcp) {
            g.tcp->flush(); // the reply to the message that triggered it goes out first
        }
        end_sending(g.socket_); // a FIN, not a reset, so the client reads what was sent before it
        g.dead_ = true;
    }

    template <typename P> void send_global(GlobalConnection &g, const P &packet, const std::string &what) {
        const auto payload = enb::encode_payload(packet);
        if (!payload.value) {
            log_.event(g.name_, what + ": not encoded");
            return;
        }
        send_global_frame(g, static_cast<std::uint16_t>(P::opcode), *payload.value, what);
    }

    // one message to the global client, unless [Late] holds it (or one before it)
    void send_global_frame(GlobalConnection &g, std::uint16_t op, const std::vector<std::uint8_t> &payload,
                           const std::string &what) {
        if (!g.late) {
            const bool avatars = op == static_cast<std::uint16_t>(enb::PacketOpcode::global_avatar_list);
            const bool ticket = op == static_cast<std::uint16_t>(enb::PacketOpcode::global_ticket);
            const std::uint32_t ms = avatars ? scenario_.late.avatars : ticket ? scenario_.late.ticket : 0;
            if (ms) {
                g.late.emplace(LateWait{avatars ? "Avatars" : "Ticket", ms});
                g.late->start(log_, g.name_);
                g.late_request = g.request;
            }
        }
        if (g.late) {
            g.held.push_back({op, payload, what});
            return;
        }
        write_global(g, op, payload, what);
    }

    void write_global(GlobalConnection &g, std::uint16_t op, const std::vector<std::uint8_t> &payload,
                      const std::string &what) {
        const bool queued = g.tcp->send_frame(op, payload);
        log_.message(g.name_, "->", log_.label(op, payload.size()) + " " + what + (queued ? "" : " NOT SENT"), payload);
    }

    void send_avatar_list(GlobalConnection &g) {
        enb::GlobalAvatarListPacket list;
        list.slots = scenario_.slots;
        list.galaxies.push_back(scenario_.galaxy);
        std::string who;
        for (std::size_t i = 0; i < list.slots.size(); ++i) {
            if (scenario_.used[i]) {
                who += " " + std::to_string(i) + ":" + std::string(list.slots[i].avatar.first_name.view());
            }
        }
        send_global(g, list, "(slots" + (who.empty() ? std::string(" none") : who) + "; galaxy " +
                                 std::to_string(scenario_.galaxy.id) + " at " + dotted(address_) + ")");
    }

    // The global side from the recording (its `session global`): each client message matched to the recorded
    // login connections' triggers in order, as the sector's are (conversation.h), and the server messages that
    // followed it sent at once, as the scripted global side answers (the recording's delays are Net-7's database
    // work on the real clock). GLOBAL_AVATAR_LIST gets this server's address; anything else goes as recorded.
    void handle_global_recorded(GlobalConnection &g, const enb::TcpFrame &frame) {
        using K = ConversationScript::Outcome::Kind;
        const std::string name = opcode_name(frame.opcode);
        const auto out = global_script_.on_client(frame.opcode, frame.payload);
        if (out.kind == K::repeat) {
            log_.event(g.name_, "conversation: " + name + " again, the same as global trigger " +
                                    std::to_string(out.trigger) + ": answered once in the recording");
            return;
        }
        if (out.kind != K::matched) {
            log_.event(g.name_, "conversation: " + name + " not in the recording's global session (" +
                                    std::to_string(global_script_.triggers_left()) + " recorded triggers left)");
            return;
        }
        std::string text = "conversation: " + name + " is global trigger " + std::to_string(out.trigger) + ": " +
                           std::to_string(out.replies.size()) + " replies";
        if (out.skipped) {
            text += "; passed over " + std::to_string(out.skipped) + " recorded:";
            for (const auto &n : out.skipped_names) {
                text += " " + n;
            }
        }
        if (!out.payload_same) {
            text += "; " + out.payload_note;
        }
        log_.event(g.name_, text);
        for (const auto &r : out.replies) {
            std::vector<std::uint8_t> payload = r.message->payload;
            std::string what = "(recorded, global trigger " + std::to_string(out.trigger) + ")";
            if (r.message->opcode == static_cast<std::uint16_t>(enb::PacketOpcode::global_avatar_list)) {
                // never the recording's address: under --parallel it can be another run's server
                const std::string why = patch_avatar_list_address(payload, address_);
                if (!why.empty()) {
                    log_.event(g.name_, "ERROR: the recorded GLOBAL_AVATAR_LIST (global trigger " +
                                            std::to_string(out.trigger) + ") cannot take this server's address: " +
                                            why + "; not sent");
                    continue;
                }
                what = "(recorded, global trigger " + std::to_string(out.trigger) + "; galaxy at " + dotted(address_) +
                       ")";
            }
            for (const auto &n : unmask_secrets(r.message->opcode, payload, scenario_.ticket)) {
                log_.event(g.name_, "conversation: " + n);
            }
            send_global_frame(g, r.message->opcode, payload, what);
        }
    }

    void handle_global(GlobalConnection &g, const enb::TcpFrame &frame) {
        switch (static_cast<enb::PacketOpcode>(frame.opcode)) {
        case enb::PacketOpcode::version_request: {
            const auto request = enb::decode_payload<enb::VersionRequestPacket>(frame.payload);
            if (request.value) {
                log_.event(g.name_, "version " + std::to_string(request.value->major) + "." +
                                        std::to_string(request.value->minor));
            }
            enb::VersionResponsePacket response;
            response.status = scenario_.version_status;
            send_global(g, response, "(status " + std::to_string(response.status) + ")");
            break;
        }
        case enb::PacketOpcode::global_connect: {
            const auto connect = enb::decode_payload<enb::GlobalConnectPacket>(frame.payload);
            if (connect.value) {
                log_.event(g.name_, (scenario_.raw_auth_request ? std::string("ticket (not logged)")    // RawAuthRequest: no secret
                                                                : "ticket \"" + connect.value->ticket + "\"") +
                                        (connect.value->ticket == scenario_.ticket ? " (ours)" : " (not ours)"));
            }
            // GLOBAL_LOGIN first: the login screen reads its creation time once the avatar list is in
            send_global(g, scenario_.login, "(created " + std::to_string(scenario_.login.create_time) + ")");
            send_avatar_list(g);
            break;
        }
        case enb::PacketOpcode::global_ticket_request: {
            const auto request = enb::decode_payload<enb::GlobalTicketRequestPacket>(frame.payload);
            const int slot = request.value ? request.value->unknown_0c : -1;
            enb::GlobalTicketPacket ticket;
            if (slot >= 0 && slot < static_cast<int>(enb::avatar_list_slots) && scenario_.used[slot]) {
                ticket.ticket = scenario_.tickets[slot];
            } else {
                ticket.status = 1000; // not authorised
            }
            send_global(g, ticket, "(slot " + std::to_string(slot) + ", status " + std::to_string(ticket.status) + ")");
            break;
        }
        case enb::PacketOpcode::global_delete_character: {
            const auto request = enb::decode_payload<enb::GlobalDeleteCharacterPacket>(frame.payload);
            const int slot = request.value ? request.value->slot : -1;
            if (slot >= 0 && slot < static_cast<int>(enb::avatar_list_slots)) {
                scenario_.slots[slot] = {};
                scenario_.used[slot] = false;
            }
            send_avatar_list(g);
            break;
        }
        case enb::PacketOpcode::global_create_character: {
            const auto request = enb::decode_payload<enb::GlobalCreateCharacterPacket>(frame.payload);
            if (request.value && request.value->slot >= 0 &&
                request.value->slot < static_cast<int>(enb::avatar_list_slots)) {
                const auto slot = request.value->slot;
                auto &s = scenario_.slots[slot];
                s = {};
                s.character.slot = slot;
                s.character.galaxy_id = request.value->galaxy;
                s.character.id = 1000 + slot; // deterministic ids for created characters
                s.character.account_id = 1;
                s.character.level_combat = s.character.level_explore = s.character.level_trade = 1;
                s.avatar = request.value->avatar;
                scenario_.tickets[slot] = {};
                scenario_.tickets[slot].character_id = 0x40000000 | s.character.id;
                s.character.sector = scenario_.create_sector;
                (void)s.character.sector_name.assign(scenario_.create_sector_name);
                scenario_.tickets[slot].unknown_18[0] = scenario_.create_sector;
                scenario_.used[slot] = true;
                // the request's name is the account's (LoginTaskClass::Unknown_48 sends Username); the character's
                // is the avatar's first name
                log_.event(g.name_, "created \"" + std::string(request.value->avatar.first_name.view()) +
                                        "\" in slot " + std::to_string(slot) + " (account \"" +
                                        std::string(request.value->name.view()) + "\", galaxy " +
                                        std::to_string(request.value->galaxy) + ")");
            } else {
                log_.event(g.name_, "GLOBAL_CREATE_CHARACTER not decoded");
            }
            send_avatar_list(g);
            break;
        }
        default:
            log_.event(g.name_, "ignored");
            break;
        }
    }

    // ---- the master and the sector (EA-UDP, CordService) ----
    void handle_master(CordPeer &peer, std::uint16_t op, std::span<const std::uint8_t> payload) {
        if (op != static_cast<std::uint16_t>(enb::PacketOpcode::master_join)) {
            log_.event(peer.name_, "ignored");
            return;
        }
        const auto join = enb::decode_payload<enb::MasterJoinPacket>(payload);
        if (!join.value) {
            log_.event(peer.name_, "MASTER_JOIN not decoded");
            return;
        }
        // the sector the ticket names (GLOBAL_TICKET's), on this server's sector port
        enb::ClientRedirectPacket redirect;
        redirect.sector = join.value->ticket.unknown_18[0];
        redirect.ip = address_;
        redirect.port = options_.sector_port;
        log_.event(peer.name_, "MASTER_JOIN for character " + std::to_string(join.value->ticket.character_id));
        if (peer.late) {
            log_.event(peer.name_, "late Handoff: the request again, one answer");
            return;
        }
        if (scenario_.late.handoff) {
            peer.late.emplace(LateWait{"Handoff", scenario_.late.handoff});
        }
        master_.send(peer, redirect, "(sector " + std::to_string(redirect.sector) + " at " + dotted(address_) + ":" +
                                         std::to_string(redirect.port) + ")");
    }

    [[nodiscard]] bool use_replay() const { return scenario_.home_world || !scenario_.recordings.empty(); }

    void handle_sector(CordPeer &peer, std::uint16_t op, std::span<const std::uint8_t> payload) {
        // [Late] Sector=: armed at LOGIN (where there is a world to answer with), the next message to the client waits
        if (scenario_.late.sector && op == static_cast<std::uint16_t>(enb::PacketOpcode::login) &&
            (conv_ || use_replay() || !world_.empty())) {
            if (peer.late) {
                log_.event(peer.name_, "late Sector: the request again, one answer");
                return;
            }
            peer.late.emplace(LateWait{"Sector", scenario_.late.sector});
        }
        if (conv_) {
            conv_->on_packet(peer, op, payload);
            return;
        }
        if (use_replay()) {
            switch (static_cast<enb::PacketOpcode>(op)) {
            case enb::PacketOpcode::login:
                replay_.on_login(peer, payload);
                return;
            case enb::PacketOpcode::request_time:
                replay_.on_request_time(peer, payload);
                return;
            case enb::PacketOpcode::logoff_request:
                replay_.on_logoff_request(peer);
                return;
            case enb::PacketOpcode::client_chat:
                replay_.on_client_chat(peer, payload);
                return;
            case enb::PacketOpcode::chatstream:
                replay_.on_avatar_emote(peer, payload);
                return;
            case enb::PacketOpcode::start_ack:
            case enb::PacketOpcode::debug:
            case enb::PacketOpcode::client_chat_request:
            case enb::PacketOpcode::galaxy_map_init: {
                char hexbuf[12];
                std::snprintf(hexbuf, sizeof(hexbuf), "0x%04x", op);
                log_.event(peer.name_, opcode_name(op) + " " + hexbuf + " needs no answer");
                return;
            }
            default: {
                char hexbuf[12];
                std::snprintf(hexbuf, sizeof(hexbuf), "0x%04x", op);
                log_.event(peer.name_, opcode_name(op) + " " + hexbuf + " ignored");
                return;
            }
            }
        }
        if (op == static_cast<std::uint16_t>(enb::PacketOpcode::login)) {
            const auto login = enb::decode_payload<enb::LoginPacket>(payload);
            log_.event(peer.name_, login.value ? "LOGIN of \"" + std::string(login.value->name.view()) +
                                                     "\", character " + std::to_string(login.value->ticket.character_id) +
                                                     (world_.empty() ? ": the world is not served yet" : "")
                                               : std::string("LOGIN not decoded"));
            if (login.value && !world_.empty()) {
                // LOGIN's time_sent, its 4 bytes after the 64-byte ticket, echoed as they came
                replay_entry(peer, payload.size() >= 68 ? payload.subspan(64, 4) : std::span<const std::uint8_t>{});
            }
            return;
        }
        switch (static_cast<enb::PacketOpcode>(op)) {
        case enb::PacketOpcode::request_time: {
            // the server's clock: the recorded one at LOGIN, then TestClock's milliseconds since
            const auto request = enb::decode_payload<enb::RequestTimePacket>(payload);
            enb::SetClientTimePacket time;
            time.client_sent = request.value ? request.value->time_sent : 0;
            time.server_received = time.server_sent = world_clock();
            sector_.send(peer, time, "(server clock " + std::to_string(time.server_sent) + ")");
            break;
        }
        case enb::PacketOpcode::logoff_request:
            sector_.send(peer, enb::LogoffConfirmationPacket{}, "(the client logs off)");
            break;
        case enb::PacketOpcode::start_ack:
        case enb::PacketOpcode::debug:
        case enb::PacketOpcode::client_chat_request:
        case enb::PacketOpcode::galaxy_map_init:
            log_.event(peer.name_, "needs no answer");
            break;
        default:
            log_.event(peer.name_, "ignored");
            break;
        }
    }

    [[nodiscard]] std::uint32_t world_clock() const {
        return world_server_time_ + static_cast<std::uint32_t>(clock_.now_ms() - world_login_at_);
    }

    // The recorded sector's answer to LOGIN, up to and with START: every server message after the recorded LOGIN,
    // its CLIENT_SET_TIME echoing this client's LOGIN time (the recorded server clock kept, so the recorded times
    // in what follows stay consistent with it). The client's own requests in between (GALAXY_MAP_REQUEST) were
    // answered in the recording and are not waited for.
    void replay_entry(CordPeer &peer, std::span<const std::uint8_t> client_sent) {
        world_login_at_ = clock_.now_ms();
        timed_peer_ = peer.key(); // the timed lines start again with each LOGIN, to who sent it
        timed_next_ = 0;
        std::size_t i = 0;
        while (i < world_.size() && !(!world_[i].to_client && world_[i].opcode == 2)) {
            ++i;
        }
        int sent = 0;
        for (++i; i < world_.size(); ++i) {
            const auto &m = world_[i];
            if (!m.to_client) {
                continue;
            }
            std::vector<std::uint8_t> payload = m.payload;
            std::string what = "(recorded)";
            if (m.opcode == static_cast<std::uint16_t>(enb::PacketOpcode::set_client_time) && payload.size() >= 4 &&
                client_sent.size() == 4) {
                std::copy(client_sent.begin(), client_sent.end(), payload.begin());
                if (payload.size() >= 8) { // the recorded server clock, which REQUEST_TIME's answers go on from
                    world_server_time_ = static_cast<std::uint32_t>(payload[4] | payload[5] << 8 | payload[6] << 16 |
                                                                    static_cast<std::uint32_t>(payload[7]) << 24);
                }
                what = "(recorded, the client's LOGIN time echoed)";
            }
            sector_.send_frame(peer, m.opcode, payload, m.name + " " + what);
            ++sent;
            if (m.opcode == 5) { // START
                break;
            }
        }
        log_.event(peer.name_, "the recorded entry sent: " + std::to_string(sent) + " messages");
    }

    // The world file's timed lines ("@MS s>c 0xOP NAME HEX"), each once MS ms have passed since the last LOGIN; what is
    // still due when that connection is gone is not sent.
    void timed_tick() {
        if (!timed_peer_ || timed_next_ >= timed_.size() || clock_.now_ms() - world_login_at_ < timed_[timed_next_].at_ms) {
            return;
        }
        auto *peer = sector_.find_peer(*timed_peer_);
        if (!peer || peer->silent || !peer->conn || peer->conn->state() != enb::CordState::open) {
            timed_stop();
            return;
        }
        const std::uint64_t since_login = clock_.now_ms() - world_login_at_;
        for (; timed_next_ < timed_.size() && timed_[timed_next_].at_ms <= since_login; ++timed_next_) {
            const auto &m = timed_[timed_next_];
            sector_.send_frame(*peer, m.opcode, m.payload, m.name + " (timed, due at " + std::to_string(m.at_ms) + " ms)");
        }
    }

    void timed_stop() {
        if (timed_next_ < timed_.size()) {
            log_.event("sector", "the timed lines stop: the connection is gone, " +
                                     std::to_string(timed_.size() - timed_next_) + " not sent");
        }
        timed_peer_.reset();
    }

    // ---- the control port: the test's clock ----
    void accept_control() {
        SOCKET s = accept_one(control_);
        if (s == INVALID_SOCKET) {
            return;
        }
        TextConnection c;
        c.socket = s;
        c.name = "control";
        controls_.push_back(std::move(c));
    }

    void read_control(TextConnection &c) {
        char buffer[512];
        const int got = recv(c.socket, buffer, sizeof(buffer), 0);
        if (got <= 0) {
            if (got == 0 || !would_block()) {
                close_socket(c.socket);
                c.done = true;
            }
            return;
        }
        c.head.append(buffer, got);
        std::size_t end;
        while ((end = c.head.find('\n')) != std::string::npos) {
            std::string line = c.head.substr(0, end);
            c.head.erase(0, end + 1);
            if (!line.empty() && line.back() == '\r') {
                line.pop_back();
            }
            std::istringstream words(line);
            std::string verb;
            words >> verb;
            if (verb == "advance") {
                std::uint64_t ms = 0;
                words >> ms;
                clock_.advance(ms);
            } else if (verb == "sync") {
                // the network gate's server half (test-plan section 11, point 4): the clock to T (it never goes
                // back), then everything already received is served before the answer (finish_sync)
                std::uint64_t t = 0;
                c.need = 0;
                words >> t >> c.need;
                if (t > clock_.now_ms()) {
                    clock_.advance(t - clock_.now_ms());
                }
                c.waiting = true;
                continue;
            } else if (verb == "client") {
                unsigned long pid = 0;
                words >> pid;
                if (pid && !guard_.client()) { // once: the run has one client
                    guard_.set_client(pid);
                    std::printf("client PID %lu: the game's sockets take nothing from another process\n", pid);
                    std::fflush(stdout);
                }
            } else if (verb == "quit") {
                quit_ = true;
            }
            const std::string reply = "t=" + std::to_string(clock_.now_ms()) + "\n";
            send(c.socket, reply.data(), static_cast<int>(reply.size()), 0);
        }
    }

    const Options &options_;
    TestClock &clock_;
    MessageLog &log_;
    Scenario &scenario_;
    std::uint64_t touches_ = 0;   // the session touches answered so far ([Renewal] FailFirst=)
    std::size_t next_mark_ = 0;   // the next of the scenario's [Clock] Marks= to log
    const enb::RsaPrivateKey &key_;
    ClientGuard guard_;
    std::uint32_t address_ = 0;
    SOCKET auth_ = INVALID_SOCKET;
    SOCKET panel_ = INVALID_SOCKET;      // 127.0.0.1, an OS-picked port: only when @PANELHOST@ is used (open_panel_listener)
    std::uint16_t panel_port_ = 0;
    bool refuse_reported_ = false;
    SOCKET global_ = INVALID_SOCKET;
    std::unique_ptr<Line> line_; // [Line], else none
    UdpPorts udp_ports_; // before the two services, which count into it
    CordService master_;
    CordService sector_;
    ReplayController replay_;
    ConversationScript conv_script_;
    ConversationScript global_script_; // the recording's global session, when it has one
    bool global_recorded_ = false;
    std::optional<ConversationController> conv_;
    SOCKET control_ = INVALID_SOCKET;
    std::vector<TextConnection> http_;
    std::vector<TextConnection> controls_;
    std::vector<std::unique_ptr<GlobalConnection>> globals_;
    // the gate's counts: the bytes read from the game's sockets, those given up on, and those sent per client
    // TCP port (UDP: udp_ports_)
    [[nodiscard]] std::uint64_t received() const { return global_received_ + master_.received_bytes + sector_.received_bytes; }
    std::uint64_t global_received_ = 0;
    std::uint64_t lost_ = 0;
    std::map<std::uint16_t, std::uint64_t> tcp_sent_;

    std::uint32_t world_server_time_ = 0;
    std::uint64_t world_login_at_ = 0;
    std::optional<std::uint64_t> timed_peer_; // whose LOGIN the timed lines count from; none before the first
    std::size_t timed_next_ = 0;

public:
    std::vector<WorldMessage> world_;
    std::vector<WorldMessage> timed_; // the timed lines, in ascending order

private:
    int auth_count_ = 0;
    int panel_count_ = 0;
    int global_count_ = 0;
    int drop_seen_ = 0;        // [Drop]: client messages of its opcode so far on its kind of connection
    bool drop_done_ = false;   // [Drop]: it happened (once per run)
    bool quit_ = false;
    std::FILE *dgram_file_ = nullptr;
};

std::optional<enb::BigUint> hex_number(const std::string &text) {
    std::vector<std::uint8_t> bytes;
    std::string digits = (text.size() % 2) ? "0" + text : text;
    for (std::size_t i = 0; i + 1 < digits.size(); i += 2) {
        bytes.push_back(static_cast<std::uint8_t>(std::stoi(digits.substr(i, 2), nullptr, 16)));
    }
    return enb::BigUint::decode(bytes);
}

std::optional<enb::RsaPrivateKey> load_key(const std::string &path) {
    std::ifstream file(path, std::ios::binary);
    std::stringstream buffer;
    buffer << file.rdbuf();
    enb::Ini ini;
    if (!ini.load(buffer.str())) {
        return std::nullopt;
    }
    const auto n = hex_number(ini.get_string("RSA", "Modulus"));
    const auto e = hex_number(ini.get_string("RSA", "Exponent"));
    const auto d = hex_number(ini.get_string("RSA", "PrivateExponent"));
    const auto p = hex_number(ini.get_string("RSA", "PrimeP"));
    const auto q = hex_number(ini.get_string("RSA", "PrimeQ"));
    if (!n || !e || !d || !p || !q) {
        return std::nullopt;
    }
    return enb::RsaPrivateKey::create(*n, *e, *d, *p, *q);
}

int usage() {
    std::fprintf(stderr, "testserver --scenario FILE --key FILE [--bind auto|ADDR] [--log FILE] [--ready FILE] "
                         "[--pace wall|manual|gate] [--auth-port N] [--global-port N] [--master-port N] [--control-port N]\n");
    return 2;
}

int run(int argc, char **argv) {
    Options o;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (i + 1 >= argc) {
            return usage();
        }
        const std::string v = argv[++i];
        if (a == "--scenario") o.scenario = v;
        else if (a == "--key") o.key = v;
        else if (a == "--bind") o.bind = v;
        else if (a == "--log") o.log = v;
        else if (a == "--ready") o.ready = v;
        else if (a == "--pace") o.pace = v;
        else if (a == "--auth-port") o.auth_port = static_cast<std::uint16_t>(std::stoi(v));
        else if (a == "--global-port") o.global_port = static_cast<std::uint16_t>(std::stoi(v));
        else if (a == "--master-port") o.master_port = static_cast<std::uint16_t>(std::stoi(v));
        else if (a == "--sector-port") o.sector_port = static_cast<std::uint16_t>(std::stoi(v));
        else if (a == "--expect-client") o.expect_client = v != "0";
        else if (a == "--world") o.world = v;
        else if (a == "--root") o.root = v;
        else if (a == "--control-port") o.control_port = static_cast<std::uint16_t>(std::stoi(v));
        else return usage();
    }
    if (o.scenario.empty() || o.key.empty() || (o.pace != "wall" && o.pace != "manual" && o.pace != "gate")) {
        return usage();
    }
    std::string error;
    auto scenario = load_scenario(o.scenario, error, o.root);
    if (!scenario) {
        std::fprintf(stderr, "%s\n", error.c_str());
        return 1;
    }
    const auto key = load_key(o.key);
    if (!key) {
        std::fprintf(stderr, "%s: not an RSA key pair\n", o.key.c_str());
        return 1;
    }
    if (scenario->late.set && o.pace == "gate") {
        std::fprintf(stderr, "[Late]: answers held by real time, not with --pace gate (the client's virtual clock)\n");
        return 1;
    }
    if (scenario->key_fault.set || scenario->silent_global || scenario->silent_master) {
        // the fault scenarios are for a client on this machine: never on an address another machine reaches
        in_addr a{};
        if (o.bind != "auto" && !(inet_pton(AF_INET, o.bind.c_str(), &a) == 1 && (ntohl(a.s_addr) >> 24) == 127)) {
            std::fprintf(stderr, "[KeyFault] / [Silent]: a loopback address only, not --bind %s\n", o.bind.c_str());
            return 1;
        }
        const auto whole = enb::encode_tcp_public_key(key->public_key()).size();
        if (scenario->key_fault.send && *scenario->key_fault.send >= whole) {
            std::fprintf(stderr, "KeyFault.Send: %u is not below the message's %zu bytes\n",
                         static_cast<unsigned>(*scenario->key_fault.send), whole);
            return 1;
        }
    }
    start_sockets();
    TestClock clock;
    MessageLog log(clock, o.log);
    Server server(o, clock, log, *scenario, *key);
    if (!server.load_replay(error) || !server.load_conversation(error)) {
        std::fprintf(stderr, "%s\n", error.c_str());
        return 1;
    }
    if (!o.world.empty()) {
        std::ifstream world(o.world, std::ios::binary);
        if (!world) {
            std::fprintf(stderr, "%s: cannot be read\n", o.world.c_str());
            return 1;
        }
        std::string line;
        std::size_t line_number = 0;
        while (std::getline(world, line)) {
            ++line_number;
            if (line.empty() || line[0] == '#') {
                continue;
            }
            std::istringstream fields(line);
            std::string dir, op, name, data;
            fields >> dir;
            WorldMessage m;
            const bool timed = dir[0] == '@';
            if (timed) {
                const char *const end = dir.data() + dir.size();
                const auto at = std::from_chars(dir.data() + 1, end, m.at_ms);
                const bool number = dir.size() > 1 && at.ec == std::errc() && at.ptr == end;
                dir.clear();
                fields >> dir;
                if (!number || dir != "s>c" || (!server.timed_.empty() && m.at_ms < server.timed_.back().at_ms)) {
                    std::fprintf(stderr, "%s:%zu: a timed line is \"@MS s>c OPCODE NAME HEX\", the lines in ascending order\n",
                                 o.world.c_str(), line_number);
                    return 1;
                }
            }
            fields >> op >> name >> data;
            m.to_client = dir == "s>c";
            m.opcode = static_cast<std::uint16_t>(std::stoul(op, nullptr, 16));
            m.name = name;
            for (std::size_t i = 0; i + 1 < data.size(); i += 2) {
                m.payload.push_back(static_cast<std::uint8_t>(std::stoi(data.substr(i, 2), nullptr, 16)));
            }
            (timed ? server.timed_ : server.world_).push_back(std::move(m));
        }
        if (!server.timed_.empty() && !server.serves_world()) {
            std::fprintf(stderr, "%s: timed lines, but no recorded entry before them, or a scenario that does not serve the world file\n",
                         o.world.c_str());
            return 1;
        }
    }
    bool bound = false;
#ifdef __APPLE__
    // macOS has 127.0.0.1 alone on its loopback interface, not all of 127.x: one server at a time on the default ports
    // (a second one needs ports of its own), and the address is no longer the run's own
    if (o.bind == "auto") {
        o.bind = "127.0.0.1";
    }
#endif
    if (o.bind == "auto") {
        // three digits an octet, so every run's address is as long as every other's
        std::mt19937 random(std::random_device{}() ^ process_id());
        std::uniform_int_distribution<std::uint32_t> octet(100, 254);
        for (int i = 0; i < 200 && !bound; ++i) {
            const std::uint32_t a = octet(random);
            const std::uint32_t b = octet(random);
            bound = server.listen_at(0x7F000000u | a << 16 | b << 8 | octet(random));
        }
    } else {
        in_addr a{};
        bound = inet_pton(AF_INET, o.bind.c_str(), &a) == 1 && server.listen_at(ntohl(a.s_addr));
    }
    if (!bound) {
        std::fprintf(stderr, "no address where every listener binds (%s)\n", o.bind.c_str());
        return 1;
    }
    if (!server.open_panel_listener(error)) {
        std::fprintf(stderr, "%s\n", error.c_str());
        return 1;
    }
    const std::string where = dotted(server.address());
    log.event("server", "scenario \"" + scenario->name + "\", listening on " + where + ": auth " +
                            std::to_string(o.auth_port) + ", global " + std::to_string(o.global_port) + ", master " +
                            std::to_string(o.master_port) + " (data " + std::to_string(o.master_data_port) + "), sector " +
                            std::to_string(o.sector_port) + " (data " + std::to_string(o.sector_data_port) + "), control " + std::to_string(o.control_port) +
                            (server.panel_port() ? ", panel 127.0.0.1:" + std::to_string(server.panel_port()) : std::string()) +
                            ", pace " + o.pace +
                            (o.world.empty() ? std::string() : ", world of " + std::to_string(server.world_.size()) + " recorded messages" +
                                                                (server.timed_.empty() ? "" : " and " + std::to_string(server.timed_.size()) + " timed ones")) +
                            (server.conversation_sessions() ? ", a recorded conversation of " +
                                                                  std::to_string(server.conversation_sessions()) + " sector session(s)" +
                                                                  (server.conversation_global() ? " and the login connections" : "")
                                                            : std::string()));
    if (!o.ready.empty()) {
        std::ofstream ready(o.ready, std::ios::binary);
        ready << "address=" << where << "\nauth_port=" << o.auth_port << "\nglobal_port=" << o.global_port
              << "\nmaster_port=" << o.master_port << "\nsector_port=" << o.sector_port << "\nworld=" << server.world_.size();
        if (server.panel_port()) { // only when a [ServerInfo] value uses @PANELHOST@ (127.0.0.1:panel_port)
            ready << "\npanel_port=" << server.panel_port();
        }
        ready << "\ncontrol_port=" << o.control_port << "\n"; // last: start_server waits for it
    }
    if (scenario->rebase_adv_time) {
        log.event("server", "note: [Replay] RebaseAdvTime=1: each replayed ADVANCED_POSITIONAL_UPDATE's TimeStamp is "
                            "put on the game clock the client was given (CLIENT_SET_TIME), at the message's recorded moment");
    }
    if (scenario->shift_adv_time) {
        log.event("server", "note: [Replay] ShiftAdvTime=1: each replayed ADVANCED_POSITIONAL_UPDATE's TimeStamp keeps its "
                            "place beside the recorded server's clock, on the game clock the client was given");
    }
    if (scenario->adv_time_late) {
        log.event("server", "note: [Replay] AdvTimeLate: those TimeStamps are " +
                                std::to_string(scenario->adv_time_late) + " ms earlier");
    }
    std::printf("testserver listening on %s\n", where.c_str());
    std::fflush(stdout);
    // The pacing driver: the only place that reads the host's clock, and only to move TestClock in wall mode
    auto last = std::chrono::steady_clock::now();
    while (!server.quit()) {
        if (o.pace == "gate") { // the game's sockets only inside a sync, once the client's bytes are all in
            server.poll(10, false);
            if (server.sync_waiting()) {
                const auto start = std::chrono::steady_clock::now(); // a bound only: a lost datagram must not hang
                for (;;) {
                    const bool all_in = server.sync_received();
                    if (server.poll(all_in ? 0 : 1) == 0 && all_in) {
                        break;
                    }
                    if (!all_in && std::chrono::steady_clock::now() - start > std::chrono::milliseconds(1000)) {
                        server.sync_short();
                    }
                }
                server.finish_sync();
            }
            continue;
        }
        server.poll(10);
        while (server.sync_waiting()) { // a sync: serve until nothing is left to read, then answer
            if (server.poll(0) == 0) {
                server.finish_sync();
            }
        }
        if (o.pace == "wall") {
            const auto now = std::chrono::steady_clock::now();
            const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now - last).count();
            if (ms > 0) {
                clock.advance(static_cast<std::uint64_t>(ms));
                last += std::chrono::milliseconds(ms);
            }
        }
    }
    log.event("server", "quit");
    stop_sockets();
    return 0;
}
} // namespace
} // namespace testserver

int main(int argc, char **argv) { return testserver::run(argc, argv); }
