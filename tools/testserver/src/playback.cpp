#include "playback.h"

#include "home_entry.h"

#include "packets/packet_codec.h"
#include "packets/session_packets.h"
#include "packets/social_packets.h"
#include "packets/world_packets.h"

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <utility>

namespace testserver {
namespace {
constexpr std::uint32_t kHomeServerStart = 751796671u; // HomeEntry.RecordedServerTime
constexpr std::uint8_t kSystemColor = 5;

std::string trim(std::string_view sv) {
    std::size_t start = 0;
    while (start < sv.size() && std::isspace(static_cast<unsigned char>(sv[start]))) {
        ++start;
    }
    std::size_t end = sv.size();
    while (end > start && std::isspace(static_cast<unsigned char>(sv[end - 1]))) {
        --end;
    }
    return std::string(sv.substr(start, end - start));
}

std::string to_lower(std::string s) {
    for (auto &c : s) {
        c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    }
    return s;
}

std::string format_hex32(std::uint32_t value) {
    char buf[16];
    std::snprintf(buf, sizeof(buf), "0x%08x", value);
    return buf;
}

std::string format_tenths(std::uint64_t ms) {
    char buf[32];
    std::snprintf(buf, sizeof(buf), "%.1f", static_cast<double>(ms) / 1000.0);
    return buf;
}

std::uint32_t read_le32(std::span<const std::uint8_t> bytes) {
    return static_cast<std::uint32_t>(bytes[0]) | (static_cast<std::uint32_t>(bytes[1]) << 8) |
           (static_cast<std::uint32_t>(bytes[2]) << 16) | (static_cast<std::uint32_t>(bytes[3]) << 24);
}

void write_le32(std::span<std::uint8_t> out, std::uint32_t value) {
    out[0] = static_cast<std::uint8_t>(value & 0xFF);
    out[1] = static_cast<std::uint8_t>((value >> 8) & 0xFF);
    out[2] = static_cast<std::uint8_t>((value >> 16) & 0xFF);
    out[3] = static_cast<std::uint8_t>((value >> 24) & 0xFF);
}

int hex_nibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

std::string_view next_token(std::string_view &sv) {
    while (!sv.empty() && (sv.front() == ' ' || sv.front() == '\t')) {
        sv.remove_prefix(1);
    }
    const auto sp = sv.find_first_of(" \t");
    const auto tok = sv.substr(0, sp);
    sv.remove_prefix(sp == std::string_view::npos ? sv.size() : sp);
    return tok;
}

std::uint64_t parse_u64(std::string_view sv) {
    std::uint64_t v = 0;
    for (char c : sv) {
        if (c >= '0' && c <= '9') {
            v = v * 10 + static_cast<std::uint64_t>(c - '0');
        }
    }
    return v;
}

std::uint16_t parse_hex16(std::string_view sv) {
    if (sv.size() >= 2 && sv[0] == '0' && (sv[1] == 'x' || sv[1] == 'X')) {
        sv.remove_prefix(2);
    }
    std::uint16_t v = 0;
    for (char c : sv) {
        const int n = hex_nibble(c);
        if (n >= 0) {
            v = static_cast<std::uint16_t>((v << 4) | n);
        }
    }
    return v;
}
} // namespace

std::size_t RecordingEntry::count_messages() const {
    std::size_t total = 0;
    for (const auto &s : sectors) {
        total += s.messages.size();
    }
    return total;
}

std::string RecordingEntry::list_line() const {
    return std::to_string(id) + "  " + date_text + "  " + avatar_name + "  (" + file_name + ")";
}

std::optional<RecordingEntry> load_recording(int id, const std::string &path, std::string &error, bool load_messages) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        error = path + ": cannot be read";
        return std::nullopt;
    }
    RecordingEntry entry;
    entry.id = id;
    entry.path = path;
    entry.loaded = load_messages;
    std::string line;
    while (std::getline(in, line)) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        if (line.empty() || line[0] == '#') {
            continue;
        }
        std::string_view rest(line);
        const auto head = next_token(rest);
        if (head == "avatar") {
            const auto id_str = next_token(rest);
            entry.avatar_id = static_cast<std::uint32_t>(std::stoul(std::string(id_str), nullptr, 0));
            entry.avatar_name = trim(rest);
        } else if (head == "date") {
            entry.date_text = trim(rest);
        } else if (head == "kind") {
            entry.kind = std::string(next_token(rest));
        } else if (head == "file") {
            entry.file_name = trim(rest);
        } else if (head == "session") {
            ++entry.session_count;
            if (load_messages) {
                RecordedSector sec;
                sec.session = std::string(next_token(rest));
                sec.sector_id = std::stoi(std::string(next_token(rest)));
                sec.duration_ms = parse_u64(next_token(rest));
                entry.sectors.push_back(std::move(sec));
            }
        } else if (entry.session_count > 0) {
            const auto dir = next_token(rest);
            if (dir != "s>c") {
                continue;
            }
            ++entry.message_count;
            if (!load_messages) {
                continue;
            }
            const auto op = next_token(rest);
            const auto name = next_token(rest);
            const auto data = next_token(rest);
            RecordedMessage m;
            m.time_ms = parse_u64(head);
            m.opcode = parse_hex16(op);
            m.name = std::string(name);
            m.payload.resize(data.size() / 2);
            for (std::size_t i = 0; i + 1 < data.size(); i += 2) {
                const int hi = hex_nibble(data[i]);
                const int lo = hex_nibble(data[i + 1]);
                m.payload[i / 2] = static_cast<std::uint8_t>(((hi < 0 ? 0 : hi) << 4) | (lo < 0 ? 0 : lo));
            }
            entry.sectors.back().messages.push_back(std::move(m));
        }
    }
    if (entry.session_count == 0) {
        error = path + ": no sector sessions";
        return std::nullopt;
    }
    return entry;
}

bool ReplayController::load_catalog(std::string &error) {
    catalog_.clear();
    next_.reset();
    for (const auto &spec : scenario_.recordings) {
        auto rec = load_recording(spec.id, spec.file, error, false);
        if (!rec) {
            return false;
        }
        log_.event("server", "recording " + std::to_string(rec->id) + " (" + rec->kind + "): " + rec->avatar_name +
                                 " (avatar " + format_hex32(rec->avatar_id) + "), " +
                                 std::to_string(rec->session_count) + " sector session(s), " +
                                 std::to_string(rec->total_messages()) + " messages (" + rec->file_name + ")");
        catalog_.push_back(std::move(*rec));
    }
    if (scenario_.auto_play > 0) {
        std::size_t idx = 0;
        if (!find_recording(scenario_.auto_play, idx)) {
            error = "Replay.AutoPlay=" + std::to_string(scenario_.auto_play) + ": no such recording";
            return false;
        }
        next_ = NextTarget{idx, 0};
    }
    return true;
}

RecordingEntry *ReplayController::find_recording(int id, std::size_t &index_out) {
    for (std::size_t i = 0; i < catalog_.size(); ++i) {
        if (catalog_[i].id == id) {
            index_out = i;
            if (!catalog_[i].loaded) {
                std::string err;
                auto loaded = load_recording(catalog_[i].id, catalog_[i].path, err, true);
                if (!loaded) {
                    log_.event("server", "recording " + std::to_string(id) + " failed to load: " + err);
                    return nullptr;
                }
                catalog_[i] = std::move(*loaded);
            }
            return &catalog_[i];
        }
    }
    return nullptr;
}

void ReplayController::observe(std::uint64_t peer_key, std::uint32_t client_time) {
    client_clocks_[peer_key] = ClientClock{client_time, clock_.now_ms()};
}

std::uint32_t ReplayController::client_now(std::uint64_t peer_key) const {
    const auto it = client_clocks_.find(peer_key);
    if (it == client_clocks_.end()) {
        return 0;
    }
    return static_cast<std::uint32_t>(it->second.client_time + (clock_.now_ms() - it->second.observed_at_ms));
}

std::uint32_t ReplayController::home_clock() const {
    return static_cast<std::uint32_t>(kHomeServerStart + clock_.now_ms());
}

std::uint64_t ReplayController::position_ms() const {
    if (!active_) {
        return 0;
    }
    return paused_ ? accumulated_ms_ : accumulated_ms_ + (clock_.now_ms() - running_since_ms_);
}

std::optional<std::uint32_t> ReplayController::recording_clock() const {
    if (!active_ || !has_clock_anchor_) {
        return std::nullopt;
    }
    const auto delta = static_cast<std::int64_t>(position_ms()) - static_cast<std::int64_t>(anchor_pos_ms_);
    return static_cast<std::uint32_t>(static_cast<std::int64_t>(clock_anchor_) + delta);
}

void ReplayController::on_login(CordPeer &peer, std::span<const std::uint8_t> payload) {
    std::uint32_t client_sent = 0;
    if (payload.size() >= 68) {
        client_sent = read_le32(payload.subspan(64, 4));
    } else {
        log_.event(peer.name_, "LOGIN is " + std::to_string(payload.size()) +
                                   " bytes, too short to read its time; the world entry follows with client time 0");
    }
    observe(peer.key(), client_sent);
    const auto next = std::exchange(next_, std::nullopt);
    stop_playback(peer.key(), "a new LOGIN");
    if (next) {
        start_playback(peer, *next);
    } else {
        send_home(peer, client_sent);
    }
}

void ReplayController::on_request_time(CordPeer &peer, std::span<const std::uint8_t> payload) {
    const auto req = enb::decode_payload<enb::RequestTimePacket>(payload);
    const std::uint32_t client_sent = req.value ? req.value->time_sent : 0;
    observe(peer.key(), client_sent);
    const auto rec_clk = (active_ && peer_key_ == peer.key()) ? recording_clock() : std::nullopt;
    const std::uint32_t srv = rec_clk.value_or(home_clock());
    enb::SetClientTimePacket reply{client_sent, srv, srv};
    const std::string what =
        rec_clk ? "on recording " + std::to_string(catalog_[rec_idx_].id) + "'s clock"
                : "(server clock " + std::to_string(srv) + ")";
    sector_.send(peer, reply, what);
}

void ReplayController::on_logoff_request(CordPeer &peer) {
    if (stop_playback(peer.key(), "the client logs off")) {
        next_.reset();
    }
    sector_.send(peer, enb::LogoffConfirmationPacket{}, "the client logs off");
}

void ReplayController::on_client_chat(CordPeer &peer, std::span<const std::uint8_t> payload) {
    const auto chat = enb::decode_payload<enb::ClientChatPacket>(payload);
    if (!chat.value) {
        log_.event(peer.name_, "CLIENT_CHAT not decoded");
        return;
    }
    handle_chat(peer, chat.value->text);
}

void ReplayController::on_avatar_emote(CordPeer &peer, std::span<const std::uint8_t> payload) {
    const auto chat = enb::decode_payload<enb::ChatstreamPacket>(payload);
    if (!chat.value) {
        return;
    }
    const auto &text = chat.value->chat;
    if (text.size() < 5 || text[0] != 1) {
        return;
    }
    const std::size_t len = static_cast<std::size_t>(text[2]) | (static_cast<std::size_t>(text[3]) << 8);
    if (len < 2 || 4 + len > text.size()) {
        return;
    }
    const std::string said(reinterpret_cast<const char *>(text.data() + 4), len - 1);
    if (!said.empty() && said[0] == '/') {
        handle_chat(peer, said);
    }
}

void ReplayController::on_peer_closed(CordPeer &peer) {
    stop_playback(peer.key(), "its connection closed");
    client_clocks_.erase(peer.key());
}

void ReplayController::send_home(CordPeer &peer, std::uint32_t client_sent) {
    const std::uint32_t now = home_clock();
    const auto msgs = build_home_entry(scenario_, client_sent, now);
    const std::string name(scenario_.slots[0].avatar.first_name.view());
    log_.event(peer.name_, name + "'s entry into " + scenario_.home_sector_name + " (sector " +
                               std::to_string(scenario_.home_sector) + "), " + std::to_string(msgs.size()) +
                               " messages, server time " + std::to_string(now));
    for (const auto &m : msgs) {
        sector_.send_frame(peer, m.opcode, m.payload, "");
    }
}

void ReplayController::answer(CordPeer &peer, std::span<const std::string_view> lines) {
    for (const auto line : lines) {
        const std::string s(line);
        sector_.send(peer, enb::MessageStringPacket{kSystemColor, s}, "\"" + s + "\"");
    }
}

void ReplayController::answer(CordPeer &peer, const std::vector<std::string> &lines) {
    for (const auto &s : lines) {
        sector_.send(peer, enb::MessageStringPacket{kSystemColor, s}, "\"" + s + "\"");
    }
}

void ReplayController::handle_chat(CordPeer &peer, const std::string &raw) {
    const std::string text = trim(raw);
    if (text.empty() || text[0] != '/') {
        log_.event(peer.name_, "chat \"" + raw + "\" is not a command; ignored");
        return;
    }
    log_.event(peer.name_, "command \"" + text + "\"");
    const auto sp = text.find(' ');
    const std::string word = text.substr(0, sp);
    const std::string rest = sp == std::string::npos ? std::string() : trim(text.substr(sp + 1));
    const std::string cmd = to_lower(word);

    const bool playing_here = active_ && peer_key_ == peer.key();
    if (cmd == "/help") {
        answer(peer, replay_help_lines());
        return;
    }
    if (cmd == "/list") {
        if (catalog_.empty()) {
            answer(peer, std::vector<std::string>{"No recordings."});
        } else {
            std::vector<std::string> lines;
            lines.push_back(std::to_string(catalog_.size()) + " recording(s); /play (id) plays one:");
            for (const auto &e : catalog_) {
                lines.push_back(e.list_line());
            }
            answer(peer, lines);
        }
        return;
    }
    if (cmd == "/play") {
        if (rest.empty() || !std::all_of(rest.begin(), rest.end(), [](unsigned char c) { return std::isdigit(c) != 0; })) {
            answer(peer, std::vector<std::string>{"Usage: /play (id), the id from /list."});
            return;
        }
        const int id = std::stoi(rest);
        std::size_t idx = 0;
        const auto *entry = find_recording(id, idx);
        if (!entry || entry->sectors.empty()) {
            answer(peer, std::vector<std::string>{
                             entry ? ("Recording " + std::to_string(id) + " can't be read.")
                                   : ("No recording " + std::to_string(id) + "; /list shows the ids.")});
            return;
        }
        std::size_t prev_rec = 0;
        std::size_t prev_sec = 0;
        const bool had_prev = stop_playback(peer.key(), "/play " + std::to_string(id), &prev_rec, &prev_sec);
        next_ = NextTarget{idx, 0};
        const auto &first = entry->sectors[0];
        log_.event("", "Playback of " + std::to_string(entry->id) + ": " + entry->avatar_name + " (avatar " +
                           format_hex32(entry->avatar_id) + "), " + entry->date_text + ", " + entry->file_name +
                           " (" + entry->kind + "): " + std::to_string(entry->sectors.size()) + " sector session(s), " +
                           std::to_string(entry->total_messages()) + " messages; handoff into sector " +
                           std::to_string(first.sector_id) + " (" + first.session + ")");
        answer(peer, std::vector<std::string>{"Playing " + entry->list_line() + "."});
        const std::int32_t from_sector =
            had_prev ? catalog_[prev_rec].sectors[prev_sec].sector_id : scenario_.home_sector;
        const std::string from_name =
            had_prev ? ("Replay " + std::to_string(catalog_[prev_rec].id)) : scenario_.home_sector_name;
        send_handoff(peer, first.sector_id, "Replay " + std::to_string(entry->id), from_sector, from_name,
                     "into recording " + std::to_string(entry->id) + "'s first sector " +
                         std::to_string(first.sector_id));
        return;
    }
    if (cmd == "/pause" || cmd == "/resume" || cmd == "/stop") {
        if (!playing_here) {
            answer(peer, std::vector<std::string>{"Nothing is playing; /list and /play (id) start a recording."});
            return;
        }
        const auto &entry = catalog_[rec_idx_];
        if (cmd == "/pause") {
            if (!paused_) {
                accumulated_ms_ += clock_.now_ms() - running_since_ms_;
                paused_ = true;
                log_.event("", "Playback of " + std::to_string(entry.id) + ": paused at " +
                                   format_tenths(accumulated_ms_) + " s of sector session " +
                                   std::to_string(session_idx_ + 1) + ", " + std::to_string(sent_count_) +
                                   " message(s) sent");
            }
            answer(peer, std::vector<std::string>{"Paused recording " + std::to_string(entry.id) +
                                                  "; /resume continues."});
            return;
        }
        if (cmd == "/resume") {
            if (paused_) {
                paused_ = false;
                running_since_ms_ = clock_.now_ms();
                log_.event("", "Playback of " + std::to_string(entry.id) + ": resumed at " +
                                   format_tenths(accumulated_ms_) + " s of sector session " +
                                   std::to_string(session_idx_ + 1));
                if (const auto rec_clk = recording_clock()) {
                    sector_.send(peer, enb::SetClientTimePacket{client_now(peer.key()), *rec_clk, *rec_clk},
                                 "the recording's clock after the pause");
                }
            }
            answer(peer, std::vector<std::string>{"Playing recording " + std::to_string(entry.id) + "."});
            return;
        }
        // /stop
        std::size_t stopped_rec = 0;
        std::size_t stopped_sec = 0;
        stop_playback(peer.key(), "/stop", &stopped_rec, &stopped_sec);
        next_.reset();
        const auto &stopped = catalog_[stopped_rec];
        answer(peer, std::vector<std::string>{"Stopped recording " + std::to_string(stopped.id) + "; back to " +
                                              scenario_.home_sector_name + "."});
        send_handoff(peer, scenario_.home_sector, scenario_.home_sector_name,
                     stopped.sectors[stopped_sec].sector_id, "Replay " + std::to_string(stopped.id),
                     "back to " + scenario_.home_sector_name);
        return;
    }
    answer(peer, std::vector<std::string>{"Unknown command " + word + "; /help lists the commands."});
}

void ReplayController::start_playback(CordPeer &peer, NextTarget target) {
    active_ = true;
    peer_key_ = peer.key();
    rec_idx_ = target.rec_idx;
    session_idx_ = target.session_idx;
    msg_idx_ = 0;
    sent_count_ = 0;
    accumulated_ms_ = 0;
    running_since_ms_ = clock_.now_ms();
    paused_ = false;
    has_clock_anchor_ = false;
    clock_anchor_ = 0;
    anchor_pos_ms_ = 0;

    const auto &entry = catalog_[rec_idx_];
    const auto &sec = entry.sectors[session_idx_];
    log_.event(peer.name_, "playback of " + std::to_string(entry.id) + ", sector session " +
                               std::to_string(session_idx_ + 1) + " of " + std::to_string(entry.sectors.size()) +
                               " (" + sec.session + ", sector " + std::to_string(sec.sector_id) + "): " +
                               std::to_string(sec.messages.size()) + " messages over " +
                               format_tenths(sec.duration_ms) + " s at the recorded pace");
    tick();
}

bool ReplayController::stop_playback(std::uint64_t peer_key, const std::string &why, std::size_t *stopped_rec_idx,
                                     std::size_t *stopped_session_idx) {
    if (!active_ || peer_key_ != peer_key) {
        return false;
    }
    const auto pos = position_ms();
    const auto rec_id = catalog_[rec_idx_].id;
    if (stopped_rec_idx) {
        *stopped_rec_idx = rec_idx_;
    }
    if (stopped_session_idx) {
        *stopped_session_idx = session_idx_;
    }
    active_ = false;
    if (auto *peer = sector_.find_peer(peer_key_)) {
        log_.event(peer->name_, "playback of " + std::to_string(rec_id) + " stopped (" + why + ") at " +
                                    format_tenths(pos) + " s of sector session " +
                                    std::to_string(session_idx_ + 1) + ", " + std::to_string(sent_count_) +
                                    " message(s) sent");
    }
    return true;
}

void ReplayController::send_handoff(CordPeer &peer, std::int32_t to_sector, const std::string &to_name,
                                    std::int32_t from_sector, const std::string &from_name, const std::string &what) {
    enb::ServerHandoffPacket handoff;
    handoff.ticket = scenario_.tickets[0];
    handoff.ticket.unknown_18[0] = to_sector;
    handoff.ticket.unknown_18[1] = from_sector;
    handoff.source_sector = from_name;
    handoff.name = to_name;
    sector_.send(peer, handoff, what);
}

void ReplayController::tick() {
    if (!active_ || paused_) {
        return;
    }
    auto *peer = sector_.find_peer(peer_key_);
    if (!peer || !peer->conn || peer->conn->is_closed()) {
        active_ = false;
        return;
    }
    const auto &entry = catalog_[rec_idx_];
    const auto &sec = entry.sectors[session_idx_];
    const std::uint64_t pos = position_ms();
    const bool has_next = session_idx_ + 1 < entry.sectors.size();
    const auto set_time_op = static_cast<std::uint16_t>(enb::PacketOpcode::set_client_time);
    const auto handoff_op = static_cast<std::uint16_t>(enb::PacketOpcode::server_handoff);
    const auto logoff_confirm_op = static_cast<std::uint16_t>(enb::PacketOpcode::logoff_confirmation);

    std::optional<std::string> ended;
    while (msg_idx_ < sec.messages.size()) {
        const auto &m = sec.messages[msg_idx_];
        if (m.opcode == logoff_confirm_op) {
            ended = "Logoff";
            break;
        }
        if (m.time_ms > pos) {
            return;
        }
        std::vector<std::uint8_t> payload = m.payload;
        if (m.opcode == set_time_op && payload.size() >= 12) {
            has_clock_anchor_ = true;
            clock_anchor_ = read_le32(std::span<const std::uint8_t>(payload).subspan(8, 4));
            anchor_pos_ms_ = m.time_ms;
            write_le32(std::span<std::uint8_t>(payload).subspan(0, 4), client_now(peer_key_));
        }
        if (scenario_.rebase_adv_time && has_clock_anchor_ &&
            m.opcode == static_cast<std::uint16_t>(enb::PacketOpcode::advanced_positional_update)) {
            // the game clock the client was given, at the message's recorded moment (not at this tick's)
            const auto at = static_cast<std::int64_t>(clock_anchor_) + static_cast<std::int64_t>(m.time_ms) -
                            static_cast<std::int64_t>(anchor_pos_ms_);
            set_adv_time_stamp(payload, static_cast<std::uint32_t>(at));
        }
        if (m.opcode == handoff_op) {
            if (has_next) {
                next_ = NextTarget{rec_idx_, session_idx_ + 1};
            } else {
                next_.reset();
            }
        }
        sector_.send_frame(*peer, m.opcode, payload, "");
        ++msg_idx_;
        ++sent_count_;
        if (m.opcode == handoff_op) {
            ended = "Handoff";
            break;
        }
    }
    if (!ended) {
        ended = "End";
    }

    active_ = false;
    log_.event(peer->name_, "playback of " + std::to_string(entry.id) + ", sector session " +
                                std::to_string(session_idx_ + 1) + ": " + *ended + ", " +
                                std::to_string(sent_count_) + " of " + std::to_string(sec.messages.size()) +
                                " message(s) sent");
    if (*ended == "Handoff") {
        if (has_next) {
            const auto &to = entry.sectors[session_idx_ + 1];
            log_.event("", "Playback of " + std::to_string(entry.id) +
                               ": sector change by the recording's SERVER_HANDOFF; the next login gets sector session " +
                               std::to_string(session_idx_ + 2) + " (sector " + std::to_string(to.sector_id) + ")");
        } else {
            log_.event("", "Playback of " + std::to_string(entry.id) +
                               ": the recording's last sector session handed off; the next login gets " +
                               scenario_.home_sector_name + ": end of the recording");
        }
        return;
    }

    if (has_next) {
        next_ = NextTarget{rec_idx_, session_idx_ + 1};
        const auto &to = entry.sectors[session_idx_ + 1];
        const std::string reason =
            (*ended == "Logoff") ? "the recorded client logged off" : "the recording ends there";
        log_.event("", "Playback of " + std::to_string(entry.id) + ": sector session " +
                           std::to_string(session_idx_ + 1) + " ended without a handoff (" + reason +
                           "); sector change to session " + std::to_string(session_idx_ + 2) + " (sector " +
                           std::to_string(to.sector_id) + ") by a handoff of ours");
        send_handoff(*peer, to.sector_id, "Replay " + std::to_string(entry.id), sec.sector_id,
                     "Replay " + std::to_string(entry.id),
                     "to recording " + std::to_string(entry.id) + "'s sector " + std::to_string(to.sector_id));
        return;
    }

    next_.reset();
    log_.event("", "Playback of " + std::to_string(entry.id) + ": end of the recording; back to " +
                       scenario_.home_sector_name);
    answer(*peer, std::vector<std::string>{"End of recording " + std::to_string(entry.id) + "; back to " +
                                           scenario_.home_sector_name + "."});
    send_handoff(*peer, scenario_.home_sector, scenario_.home_sector_name, sec.sector_id,
                 "Replay " + std::to_string(entry.id), "back to " + scenario_.home_sector_name);
}
} // namespace testserver
