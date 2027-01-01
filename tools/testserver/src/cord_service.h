// One EA-UDP (CORD) service of the test server, the master or a sector: a handshake port where SYN1 and SYN2
// arrive and a data port announced in ACK2, both on the server's address, and a CordConnection (EnB-Next,
// server side) per client port. ACK1 and ACK2 leave from the handshake port, everything else from the data port
// (the client checks: EnB-Next's net_tests). Each CORD message holds game packets ({u16 size, u16 opcode,
// payload}); every packet in and out is logged, the datagrams and acks under them are not.
#pragma once

#include "client_guard.h"
#include "clock.h"
#include "late.h"
#include "line.h"
#include "msglog.h"
#include "sockets.h"

#include "crypto/rsa.h"
#include "net/cord_connection.h"
#include "packets/packet_codec.h"

#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <span>
#include <string>
#include <vector>

namespace testserver {
class CordService;

// The network gate's count (--pace gate) of the bytes sent to each of the client's UDP ports, the master's and the
// sectors' together. The client counts what it read per socket, so a port that comes back with another socket within
// a run starts again, at what the port was sent since the last answer: the client holds during a sync, so its new
// socket was there before the sync began and has all of that. A socket that serves one session after another (the
// 2002 client's) goes on counting.
class UdpPorts {
public:
    void sent(std::uint16_t port, std::uint64_t bytes) { ports_[port].bytes += bytes; }
    // A SYN1 came from the port, held by this socket (ClientGuard::udp_socket; 0, not known: nothing changes).
    // True when it is another one than before.
    bool held_by(std::uint16_t port, std::uint64_t socket) {
        if (!socket) {
            return false;
        }
        Port &p = ports_[port];
        const bool other = p.socket && p.socket != socket;
        if (other) {
            p.bytes -= p.answered;
            p.answered = 0;
        }
        p.socket = socket;
        return other;
    }
    // A sync's answer went out with the counts as they are now.
    void answered() {
        for (auto &[port, count] : ports_) {
            count.answered = count.bytes;
        }
    }
    struct Port {
        std::uint64_t bytes = 0;
        std::uint64_t answered = 0; // of them, those in the last answer
        std::uint64_t socket = 0;
    };
    [[nodiscard]] const std::map<std::uint16_t, Port> &ports() const { return ports_; }

private:
    std::map<std::uint16_t, Port> ports_;
};

class CordPeer : public enb::DatagramSink {
public:
    CordPeer(CordService &service, std::string name, std::uint32_t address, std::uint16_t port,
             std::uint16_t session)
        : service_(service), name_(std::move(name)), address_(address), port_(port), session_(session) {}
    void send_datagram(std::span<const std::uint8_t> datagram, std::uint16_t peer_port) override;
    [[nodiscard]] std::uint64_t key() const {
        return (static_cast<std::uint64_t>(address_) << 32) | (static_cast<std::uint64_t>(port_) << 16) | session_;
    }

    CordService &service_;
    std::string name_;
    std::uint32_t address_; // the client's, host order: replies go where its datagrams came from
    std::uint16_t port_;
    std::uint16_t session_;
    std::optional<enb::CordConnection> conn;
    std::optional<std::uint16_t> channel; // the server's reliable ordered channel, opened on the first send
    bool opened = false;
    std::vector<std::uint8_t> handshake_bytes; // the client's datagrams up to the end of the handshake, for the log
    bool close_logged = false;
    bool silent = false; // [Drop] How=silent: its datagrams are read and not answered, nothing more is sent
    // [Late]: armed or waiting; once an answer is sent to it, that one and all after it are kept here, in order
    std::optional<LateWait> late;
    struct Held {
        std::uint16_t opcode;
        std::vector<std::uint8_t> payload;
        std::string what;
    };
    std::vector<Held> held;
    std::uint64_t datagrams_out = 0; // sent to this client, acks and keep-alives included
    std::uint64_t late_from_out = 0; // datagrams_out when the wait began
    // [Line] Numbers=: when the next numbered line goes out; from START_ACK to the handoff or the logoff
    std::optional<std::uint64_t> numbers_at;
    int numbers_session = 0;
    int numbers_count = 0;
};

class CordService {
public:
    // A packet from a client: (peer, opcode, payload)
    using Handler = std::function<void(CordPeer &, std::uint16_t, std::span<const std::uint8_t>)>;

    CordService(std::string name, const TestClock &clock, MessageLog &log, const enb::RsaPrivateKey &key,
                std::uint32_t cookie_seed, UdpPorts &ports)
        : name_(std::move(name)), clock_(clock), log_(log), key_(key), cookie_(cookie_seed), ports_(ports) {}
    ~CordService() { close(); }

    bool open(std::uint32_t address, std::uint16_t handshake_port, std::uint16_t data_port);
    void close();
    void add_reads(fd_set &reads) const;
    void serve(const fd_set &reads);
    // Every connection's resends, acks and keep-alive (EnB-Next asks for about every 100 ms)
    void pump();
    void send_frame(CordPeer &peer, std::uint16_t opcode, std::span<const std::uint8_t> payload, const std::string &what);
    template <typename P> void send(CordPeer &peer, const P &packet, const std::string &what) {
        const auto payload = enb::encode_payload(packet);
        if (!payload.value) {
            log_.event(peer.name_, what + ": not encoded");
            return;
        }
        send_frame(peer, static_cast<std::uint16_t>(P::opcode), *payload.value, what);
    }

    // [Drop] (AUTH-02): the connection ends here, as the scenario says. close: the queued packets go out, then CLOSE;
    // silent: nothing more is answered or sent and the peer is kept. Logs one line. reconnect false: a new client's
    // handshake is then ignored (one line for each client port and session).
    void drop(CordPeer &peer, bool silent, bool reconnect, const std::string &why);

    // [Silent] Connection=master: from the start no datagram is answered and nothing is sent. One line at a client's
    // first datagram, and one once none has come for silent_idle_ms (the client gave up).
    void silence() { silent_all_ = true; }
    static constexpr std::uint64_t silent_idle_ms = 5000; // the client resends its handshake every second

    // [Late] Master=: the answer to a new client's SYN1 waits this long (0: not held); repeats meanwhile get nothing
    std::uint32_t late_handshake_ms = 0;
    // [Late]: sends what is due (CordPeer::late, a held handshake)
    void release_late();

    Handler on_packet;
    // [Log] Datagrams=1: called once for every datagram the run's client sent this service and that was read: its
    // size, whether it was a data datagram that carried no complete packet (an ack, or a part of a larger packet) and
    // the opcodes of the packets it completed, in order. Unset: nothing is recorded.
    using DatagramHandler = std::function<void(const std::string &service, std::size_t size, bool ack_only,
                                               const std::vector<std::uint16_t> &opcodes)>;
    DatagramHandler on_datagram;
    std::function<void(CordPeer &)> on_closed;
    void set_prefix(std::string prefix) { prefix_ = std::move(prefix); }
    // datagrams from anyone but the run's client are dropped before they are counted or answered (#47)
    void set_guard(ClientGuard *guard) { guard_ = guard; }
    // [Line]: every datagram, in and out, passes it
    void set_line(Line *line) { line_ = line; }
    // [Line] Numbers=: the numbered chat lines that are due
    void number_tick();
    [[nodiscard]] CordPeer *find_peer(std::uint64_t key);
    // The network gate's count (--pace gate) of every datagram byte received (those sent: UdpPorts)
    std::uint64_t received_bytes = 0;
    [[nodiscard]] std::uint32_t address() const { return address_; }
    [[nodiscard]] std::uint16_t handshake_port() const { return handshake_port_; }

private:
    friend class CordPeer;
    void receive(SOCKET s, bool handshake);
    // Where a datagram taken comes from: the socket; the [Line] (counted for the gate when it was read, reported
    // now); a SYN1 that [Late] held (counted and reported when it was read)
    enum class Via { socket, line, late };
    void take(SOCKET s, bool handshake, const sockaddr_in &from, std::span<const std::uint8_t> datagram, Via via);
    // a datagram to the client, through the [Line] if there is one; false: not sent
    bool put(bool handshake, std::uint32_t address, std::uint16_t port, std::span<const std::uint8_t> datagram);
    bool transmit(bool handshake, std::uint32_t address, std::uint16_t port, std::span<const std::uint8_t> datagram);
    void took(CordPeer &peer, std::uint16_t opcode, std::span<const std::uint8_t> payload, std::uint16_t channel);
    void read_messages(CordPeer &peer);

    std::string name_;
    std::string prefix_;
    const TestClock &clock_;
    MessageLog &log_;
    const enb::RsaPrivateKey &key_;
    ClientGuard *guard_ = nullptr;
    Line *line_ = nullptr;
    int numbers_sessions_ = 0;
    std::uint32_t numbers_sent_ = 0; // over the run
    bool numbers_over_ = false;       // the client typed `/up end`: no more numbered lines
    std::uint32_t chat_messages_ = 0; // the client's, over the run (the planted fault counts them)
    std::uint32_t cookie_;
    UdpPorts &ports_;
    std::uint32_t address_ = 0;
    std::uint16_t handshake_port_ = 0;
    std::uint16_t data_port_ = 0;
    SOCKET handshake_ = INVALID_SOCKET;
    SOCKET data_ = INVALID_SOCKET;
    std::map<std::uint64_t, std::unique_ptr<CordPeer>> peers_; // by client address << 32 | port << 16 | session
    int count_ = 0;
    std::vector<std::uint16_t> read_ops_; // the opcodes read_messages took since receive() cleared it
    std::uint64_t last_pump_ = 0;
    bool silent_all_ = false;      // silence()
    bool silent_idle_logged_ = false;
    std::uint64_t silent_count_ = 0;
    std::uint64_t silent_last_ = 0;
    std::map<std::uint64_t, std::vector<std::uint8_t>> silent_previous_; // by client address << 16 | port
    int silent_differs_ = 0; // the 'differs' lines written, at most silent_differs_max
    static constexpr int silent_differs_max = 200;
    bool dropped_ = false;         // a [Drop] happened: the next new client is a reconnect
    bool refuse_new_ = false;      // [Drop] Reconnect=0
    bool reconnect_logged_ = false;
    std::set<std::uint64_t> refused_logged_;
    struct HeldSyn { // [Late] Master=
        sockaddr_in from;
        std::vector<std::uint8_t> datagram;
        LateWait wait;
        std::uint64_t repeats = 0; // the SYN1's resends while it waits, unanswered
    };
    std::map<std::uint64_t, HeldSyn> held_syns_;
    // [Late]: what the client still got while the answer waited (acks and keep-alives, or nothing)
    void late_meanwhile(const CordPeer &peer, const LateWait &wait);
};
} // namespace testserver
