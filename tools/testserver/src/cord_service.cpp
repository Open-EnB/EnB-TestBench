#include "cord_service.h"

#include "protocol/message_time.h"

#include <algorithm>
#include <cstdio>
#include <utility>

namespace testserver {
namespace {
SOCKET open_udp(std::uint32_t address, std::uint16_t port) {
    SOCKET s = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (s == INVALID_SOCKET) {
        return s;
    }
    claim_address(s, SOCK_DGRAM);
    ignore_gone_peers(s);
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(address);
    a.sin_port = htons(port);
    if (bind(s, reinterpret_cast<sockaddr *>(&a), sizeof(a)) != 0) {
        closesocket(s);
        return INVALID_SOCKET;
    }
    nonblocking(s);
    return s;
}

std::optional<std::uint16_t> datagram_session(std::span<const std::uint8_t> datagram) {
    if (datagram.empty()) {
        return std::nullopt;
    }
    switch (static_cast<enb::CordPacketType>(datagram.front())) {
    case enb::CordPacketType::syn1:
        if (const auto s1 = enb::decode_cord_syn1(datagram)) {
            return s1->session;
        }
        return std::nullopt;
    case enb::CordPacketType::syn2:
        if (const auto s2 = enb::decode_cord_syn2(datagram)) {
            return s2->session;
        }
        return std::nullopt;
    case enb::CordPacketType::from_client:
        // Only bytes 0..4 are plaintext in data datagrams (session is BE16 at bytes 1..2).
        if (datagram.size() >= enb::cord_data_header_size) {
            return static_cast<std::uint16_t>((std::uint16_t{datagram[1]} << 8) | datagram[2]);
        }
        return std::nullopt;
    case enb::CordPacketType::go_away:
        if (const auto ga = enb::decode_cord_go_away(datagram)) {
            return ga->session;
        }
        return std::nullopt;
    default:
        return std::nullopt;
    }
}
// the first 16 bytes of a datagram, as hex
std::string head_hex(std::span<const std::uint8_t> datagram) {
    static constexpr char digits[] = "0123456789abcdef";
    std::string out;
    for (const auto b : datagram.first(std::min<std::size_t>(datagram.size(), 16))) {
        out += digits[b >> 4];
        out += digits[b & 15];
    }
    return out;
}
} // namespace

void CordPeer::send_datagram(std::span<const std::uint8_t> datagram, std::uint16_t peer_port) {
    const bool handshake = !datagram.empty() && datagram[0] < 4; // ACK1 / ACK2 from the listening port
    if (service_.put(handshake, address_, peer_port, datagram)) {
        ++datagrams_out;
    }
}

bool CordService::put(bool handshake, std::uint32_t address, std::uint16_t port, std::span<const std::uint8_t> datagram) {
    if (!line_ || !line_->takes(false, handshake)) {
        return transmit(handshake, address, port, datagram);
    }
    line_->enter({false, name_, handshake}, datagram.size(),
                 [this, handshake, address, port, copy = std::vector<std::uint8_t>(datagram.begin(), datagram.end())] {
                     transmit(handshake, address, port, copy);
                 });
    return true;
}

bool CordService::transmit(bool handshake, std::uint32_t address, std::uint16_t port,
                           std::span<const std::uint8_t> datagram) {
    sockaddr_in to{};
    to.sin_family = AF_INET;
    to.sin_addr.s_addr = htonl(address);
    to.sin_port = htons(port);
    const int sent = sendto(handshake ? handshake_ : data_, reinterpret_cast<const char *>(datagram.data()),
                            static_cast<int>(datagram.size()), 0, reinterpret_cast<const sockaddr *>(&to), sizeof(to));
    if (sent <= 0) {
        return false;
    }
    ports_.sent(port, static_cast<std::uint64_t>(sent));
    return true;
}

bool CordService::open(std::uint32_t address, std::uint16_t handshake_port, std::uint16_t data_port) {
    handshake_ = open_udp(address, handshake_port);
    data_ = open_udp(address, data_port);
    if (handshake_ == INVALID_SOCKET || data_ == INVALID_SOCKET) {
        close();
        return false;
    }
    address_ = address;
    handshake_port_ = handshake_port;
    data_port_ = data_port;
    return true;
}

void CordService::close() {
    peers_.clear();
    if (handshake_ != INVALID_SOCKET) {
        closesocket(handshake_);
        handshake_ = INVALID_SOCKET;
    }
    if (data_ != INVALID_SOCKET) {
        closesocket(data_);
        data_ = INVALID_SOCKET;
    }
}

void CordService::add_reads(fd_set &reads) const {
    FD_SET(handshake_, &reads);
    FD_SET(data_, &reads);
}

void CordService::serve(const fd_set &reads) {
    if (FD_ISSET(handshake_, &reads)) {
        receive(handshake_, true);
    }
    if (FD_ISSET(data_, &reads)) {
        receive(data_, false);
    }
}

void CordService::receive(SOCKET s, bool handshake) {
    std::uint8_t buffer[2048];
    for (;;) {
        sockaddr_in from{};
        socklen_t size = sizeof(from);
        const int got = recvfrom(s, reinterpret_cast<char *>(buffer), sizeof(buffer), 0,
                                 reinterpret_cast<sockaddr *>(&from), &size);
        if (got <= 0) {
            return;
        }
        take(s, handshake, from, std::span<const std::uint8_t>(buffer, static_cast<std::size_t>(got)), Via::socket);
    }
}

void CordService::take(SOCKET s, bool handshake, const sockaddr_in &from, std::span<const std::uint8_t> datagram,
                       Via via) {
    const bool released = via == Via::late;
    const std::uint16_t port = ntohs(from.sin_port);
    const std::uint32_t sender = ntohl(from.sin_addr.s_addr);
    const auto session = datagram_session(datagram);
    // Key by (sender, port, session): client.exe reuses its UDP socket across sector handoffs.
    const std::uint64_t key =
        (static_cast<std::uint64_t>(sender) << 32) | (static_cast<std::uint64_t>(port) << 16) | session.value_or(0);
    auto it = session ? peers_.find(key) : peers_.end();
    // a silent peer (a [Drop]) takes no more datagrams on its data port; a handshake from its key starts over
    const bool silent_peer = it != peers_.end() && it->second->silent;
    const bool unknown = it == peers_.end() || !it->second->conn || it->second->conn->is_closed() ||
                         (silent_peer && handshake);
    // a datagram no connection of the client's takes: from another process, it is not ours (nor the gate's count)
    if (via != Via::line && unknown && guard_ && !guard_->allows_udp(name_, sender, port)) {
        return;
    }
    if (via == Via::socket) {
        received_bytes += datagram.size();
        if (guard_ && handshake && !datagram.empty() &&
            datagram.front() == static_cast<std::uint8_t>(enb::CordPacketType::syn1) &&
            ports_.held_by(port, guard_->udp_socket(sender, port))) {
            // testserver.out, which no compare reads: the port is the system's choice
            std::printf("gate: %s: the client's UDP port %u has another socket: its count starts again\n",
                        name_.c_str(), static_cast<unsigned>(port));
            std::fflush(stdout);
        }
        if (line_ && line_->takes(true, handshake)) {
            line_->enter({true, name_, handshake}, datagram.size(),
                         [this, s, handshake, from, copy = std::vector<std::uint8_t>(datagram.begin(), datagram.end())] {
                             take(s, handshake, from, copy, Via::line);
                         });
            return;
        }
    }
    read_ops_.clear();
    if (silent_all_) {
        // the first datagram, then every one that differs from the one before it from the same client port
        auto &previous = silent_previous_[(static_cast<std::uint64_t>(sender) << 16) | port];
        const bool differs = !std::ranges::equal(previous, datagram);
        previous.assign(datagram.begin(), datagram.end());
        if (silent_count_++ == 0) {
            log_.event(name_, "silent: a client's datagram of " + std::to_string(datagram.size()) +
                                  " bytes, not answered: 0 bytes sent, nothing will be: " + head_hex(datagram));
        } else if (differs && silent_differs_ < silent_differs_max) {
            ++silent_differs_;
            log_.event(name_, "silent: datagram " + std::to_string(silent_count_) + " of " +
                                  std::to_string(datagram.size()) + " bytes differs: " + head_hex(datagram));
        }
        silent_last_ = clock_.now_ms();
        silent_idle_logged_ = false;
        if (on_datagram && !released) {
            on_datagram(name_, datagram.size(), false, read_ops_);
        }
        return;
    }
    if (silent_peer && !handshake) {
        if (on_datagram && !released) {
            on_datagram(name_, datagram.size(), true, read_ops_);
        }
        return;
    }
    if (!session) {
        if (on_datagram && !released) {
            on_datagram(name_, datagram.size(), false, read_ops_);
        }
        return;
    }
    if (unknown) {
        if (!handshake) {
            // EnB-Next: a datagram no connection takes is answered with GO_AWAY, from the port it reached
            const auto reply = enb::cord_go_away_reply(datagram, ntohl(from.sin_addr.s_addr), port);
            if (reply) {
                put(handshake, sender, port, *reply);
            }
            log_.event(name_, std::string("a datagram from a client port with no session") +
                                  (reply ? ": GO_AWAY sent" : ": ignored"));
            if (on_datagram && !released) {
                on_datagram(name_, datagram.size(), false, read_ops_);
            }
            return;
        }
        if (refuse_new_) { // [Drop] Reconnect=0: a new client is not served
            if (refused_logged_.insert(key).second) {
                log_.event(name_, "reconnect after the drop: refused (the handshake is not answered)");
            }
            if (on_datagram && !released) {
                on_datagram(name_, datagram.size(), false, read_ops_);
            }
            return;
        }
        if (late_handshake_ms && !released && !datagram.empty() &&
            datagram.front() == static_cast<std::uint8_t>(enb::CordPacketType::syn1)) {
            // [Late] Master=: the first SYN1 is kept and answered when due, its repeats are not
            const auto [held, first] = held_syns_.try_emplace(key);
            if (first) {
                held->second = HeldSyn{from, {datagram.begin(), datagram.end()},
                                       LateWait{"Master", late_handshake_ms}};
                held->second.wait.start(log_, name_);
            } else {
                ++held->second.repeats;
            }
            if (on_datagram) {
                on_datagram(name_, datagram.size(), false, read_ops_);
            }
            return;
        }
        // a new client: its connection waits for SYN1. Cookies from a counter, so every run sends the same.
        const std::string prefix = prefix_.empty() ? (name_ + "#") : prefix_;
        auto peer = std::make_unique<CordPeer>(*this, prefix + std::to_string(++count_), sender, port, *session);
        enb::CordServerHandshake hs{&key_, 0x5EB0000u + cookie_ * 2 + 1, 0x7E57u + cookie_, data_port_};
        ++cookie_;
        enb::CordConfig config{};
        config.local_port = data_port_;
        peer->conn = enb::CordConnection::server(hs, config, clock_, *peer);
        if (!peer->conn) {
            log_.event(name_, "no CORD connection could be made");
            if (on_datagram && !released) {
                on_datagram(name_, datagram.size(), false, read_ops_);
            }
            return;
        }
        log_.event(peer->name_, "a client: waiting for its handshake");
        if (dropped_ && !reconnect_logged_) {
            reconnect_logged_ = true;
            log_.event(peer->name_, "reconnect after the drop: accepted");
        }
        it = peers_.insert_or_assign(key, std::move(peer)).first;
    }
    CordPeer &peer = *it->second;
    if (!peer.opened) {
        peer.handshake_bytes.insert(peer.handshake_bytes.end(), datagram.begin(), datagram.end());
    }
    const auto result = peer.conn->receive(datagram, port);
    if (result == enb::CordReceiveResult::rejected) {
        log_.event(peer.name_, std::string("a ") + (handshake ? "handshake" : "data") + " datagram rejected");
    }
    if (!peer.opened && peer.conn->state() == enb::CordState::open) {
        peer.opened = true;
        log_.message(peer.name_, "--", "handshake done (session key exchanged with the server's RSA key)",
                     peer.handshake_bytes);
    }
    read_messages(peer);
    if (on_datagram && !released) {
        on_datagram(name_, datagram.size(), !handshake && read_ops_.empty(), read_ops_);
    }
}

void CordService::release_late() {
    for (auto it = held_syns_.begin(); it != held_syns_.end();) {
        if (!it->second.wait.due()) {
            ++it;
            continue;
        }
        const HeldSyn syn = std::move(it->second);
        it = held_syns_.erase(it);
        syn.wait.sent(log_, name_);
        log_.event(name_, "late Master: meanwhile silent: nothing sent to the client, " + std::to_string(syn.repeats) +
                              " repeat(s) of its SYN1 unanswered");
        take(handshake_, true, syn.from, syn.datagram, Via::late);
    }
    for (auto &[key, peer] : peers_) {
        if (!peer->late || !peer->late->started) {
            continue;
        }
        const bool closed = !peer->conn || peer->conn->is_closed();
        if (!closed && !peer->late->due()) {
            continue;
        }
        const LateWait wait = *peer->late;
        peer->late.reset();
        const auto frames = std::exchange(peer->held, {});
        if (closed) {
            wait.dropped(log_, peer->name_);
            late_meanwhile(*peer, wait);
            continue;
        }
        wait.sent(log_, peer->name_);
        late_meanwhile(*peer, wait);
        for (const auto &f : frames) {
            send_frame(*peer, f.opcode, f.payload, f.what);
        }
    }
}

void CordService::late_meanwhile(const CordPeer &peer, const LateWait &wait) {
    const auto n = peer.datagrams_out - peer.late_from_out;
    log_.event(peer.name_, "late " + std::string(wait.point) + ": meanwhile " +
                               (n ? std::to_string(n) + " datagram(s) sent to the client (acks, keep-alives), no packet"
                                  : std::string("silent: nothing sent to the client")));
}

void CordService::read_messages(CordPeer &peer) {
    while (auto message = peer.conn->read()) {
        std::span<const std::uint8_t> rest(message->data);
        while (rest.size() >= enb::packet_header_size) {
            const auto header = enb::decode_packet_header(rest);
            if (!header || header->size < enb::packet_header_size || header->size > rest.size()) {
                log_.message(peer.name_, "<-", "a message of " + std::to_string(message->data.size()) +
                                                    " bytes that is no packet", message->data);
                break;
            }
            const auto payload = rest.subspan(enb::packet_header_size, header->size - enb::packet_header_size);
            int times = 1;
            const bool chat = line_ && (header->opcode == static_cast<std::uint16_t>(enb::PacketOpcode::client_chat_request) ||
                                        header->opcode == static_cast<std::uint16_t>(enb::PacketOpcode::client_chat));
            // the scene's end: what comes after it is cut off where the client is stopped, a few frames more or less
            static constexpr std::string_view end = "/up end";
            numbers_over_ = numbers_over_ || (chat && !std::ranges::search(payload, end).empty());
            if (chat && ++chat_messages_ == line_->spec().fault_up) { // the planted fault: as if the connection had lost or repeated it
                times = line_->spec().fault_twice ? 2 : 0;
                line_->note("fault dir=up times=" + std::to_string(times));
            }
            for (; times > 0; --times) {
                took(peer, header->opcode, payload, message->channel);
            }
            rest = rest.subspan(header->size);
        }
    }
    if (peer.conn->is_closed() && !peer.close_logged) {
        peer.close_logged = true;
        log_.event(peer.name_, "closed");
        if (on_closed) {
            on_closed(peer);
        }
    }
}

void CordService::took(CordPeer &peer, std::uint16_t opcode, std::span<const std::uint8_t> payload, std::uint16_t channel) {
    log_.message(peer.name_, "<-", log_.label(opcode, payload.size()) + " on channel " + std::to_string(channel), payload);
    read_ops_.push_back(opcode);
    if (on_packet) {
        on_packet(peer, opcode, payload);
    }
    if (line_ && line_->spec().numbers && !peer.numbers_at &&
        opcode == static_cast<std::uint16_t>(enb::PacketOpcode::start_ack)) {
        peer.numbers_session = ++numbers_sessions_;
        peer.numbers_count = 0;
        peer.numbers_at = clock_.now_ms() + line_->spec().numbers;
    }
}

void CordService::number_tick() {
    for (auto &[key, peer] : peers_) {
        if (!peer->numbers_at || *peer->numbers_at > clock_.now_ms()) {
            continue;
        }
        if (numbers_over_ || peer->silent || !peer->conn || peer->conn->state() != enb::CordState::open) {
            peer->numbers_at.reset();
            continue;
        }
        *peer->numbers_at = clock_.now_ms() + line_->spec().numbers;
        // a MESSAGE_STRING {length with the NUL, colour, text, NUL}: the client writes it to its chat.log
        const std::string number = "line " + std::to_string(peer->numbers_session) + "." + std::to_string(++peer->numbers_count);
        std::string text = number;
        for (std::size_t i = 0; text.size() < line_->spec().length; ++i) {
            text += i % 8 ? 'x' : ' '; // words, which the chat window can wrap
        }
        if (text.back() == ' ') {
            text.back() = 'x';
        }
        const auto length = static_cast<std::uint16_t>(text.size() + 1);
        std::vector<std::uint8_t> payload{static_cast<std::uint8_t>(length & 0xff), static_cast<std::uint8_t>(length >> 8), 5};
        payload.insert(payload.end(), text.begin(), text.end());
        payload.push_back(0);
        send_frame(*peer, static_cast<std::uint16_t>(enb::PacketOpcode::message_string), payload, "(numbered: " + number + ")");
    }
}

void CordService::pump() {
    if (clock_.now_ms() - last_pump_ < 50) {
        return;
    }
    last_pump_ = clock_.now_ms();
    if (silent_all_ && silent_count_ && !silent_idle_logged_ && clock_.now_ms() - silent_last_ >= silent_idle_ms) {
        silent_idle_logged_ = true;
        log_.event(name_, "silent: no datagram from the client for " + std::to_string(silent_idle_ms) + " ms; " +
                              std::to_string(silent_count_) + " read, none answered, 0 bytes sent");
    }
    for (auto &[key, peer] : peers_) {
        if (peer->conn && !peer->conn->is_closed() && !peer->silent) {
            peer->conn->pump();
            read_messages(*peer);
        }
    }
}

void CordService::drop(CordPeer &peer, bool silent, bool reconnect, const std::string &why) {
    dropped_ = true;
    refuse_new_ = !reconnect;
    log_.event(peer.name_, std::string("drop: ") + (silent ? "silent from now on" : "closed by the server") + " " + why);
    if (silent) {
        peer.silent = true;
    } else {
        peer.conn->close();
        peer.conn->pump();
    }
}

CordPeer *CordService::find_peer(std::uint64_t key) {
    const auto it = peers_.find(key);
    return it == peers_.end() ? nullptr : it->second.get();
}

void CordService::send_frame(CordPeer &peer, std::uint16_t opcode, std::span<const std::uint8_t> payload,
                             const std::string &what) {
    if (peer.late) { // [Late]: this answer waits, and what follows it on this connection waits behind it
        if (!peer.late->started) {
            peer.late->start(log_, peer.name_);
            peer.late_from_out = peer.datagrams_out;
        }
        peer.held.push_back({opcode, {payload.begin(), payload.end()}, what});
        return;
    }
    if (!peer.channel) {
        peer.channel = peer.conn->open_channel(enb::CordChannelMode::reliable_ordered);
    }
    std::vector<std::uint8_t> frame;
    const auto header = enb::encode_packet_header(
        {static_cast<std::uint16_t>(payload.size() + enb::packet_header_size), opcode});
    frame.insert(frame.end(), header.begin(), header.end());
    frame.insert(frame.end(), payload.begin(), payload.end());
    int times = 1;
    if (line_ && what.starts_with("(numbered: ") && ++numbers_sent_ == line_->spec().fault_down) { // the planted fault
        times = line_->spec().fault_twice ? 2 : 0;
        line_->note("fault dir=down times=" + std::to_string(times));
    }
    bool queued = peer.channel.has_value();
    for (; queued && times > 0; --times) {
        queued = peer.conn->write(*peer.channel, frame);
    }
    if (opcode == static_cast<std::uint16_t>(enb::PacketOpcode::server_handoff) ||
        opcode == static_cast<std::uint16_t>(enb::PacketOpcode::logoff_confirmation)) {
        peer.numbers_at.reset(); // the client leaves: what follows may not be read
    }
    const std::string detail =
        what.empty() ? std::string() : (log_.antreplay_format() ? ": " + what : " " + what);
    log_.message(peer.name_, "->", log_.label(opcode, payload.size()) + detail + (queued ? "" : " NOT SENT"), payload);
    peer.conn->pump();
}
std::optional<std::uint16_t> datagram_session(std::span<const std::uint8_t> datagram) {
    if (datagram.empty()) {
        return std::nullopt;
    }
    switch (static_cast<enb::CordPacketType>(datagram.front())) {
    case enb::CordPacketType::syn1:
        if (const auto s1 = enb::decode_cord_syn1(datagram)) {
            return s1->session;
        }
        return std::nullopt;
    case enb::CordPacketType::syn2:
        if (const auto s2 = enb::decode_cord_syn2(datagram)) {
            return s2->session;
        }
        return std::nullopt;
    case enb::CordPacketType::from_client:
        // Only bytes 0..4 are plaintext in data datagrams (session is BE16 at bytes 1..2).
        if (datagram.size() >= enb::cord_data_header_size) {
            return static_cast<std::uint16_t>((std::uint16_t{datagram[1]} << 8) | datagram[2]);
        }
        return std::nullopt;
    case enb::CordPacketType::go_away:
        if (const auto ga = enb::decode_cord_go_away(datagram)) {
            return ga->session;
        }
        return std::nullopt;
    default:
        return std::nullopt;
    }
}
} // namespace testserver
