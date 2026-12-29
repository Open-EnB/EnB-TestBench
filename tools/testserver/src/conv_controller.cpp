#include "conv_controller.h"

#include "conv_secrets.h"
#include "playback.h"
#include "packets/packet_codec.h"
#include "packets/session_packets.h"
#include "packets/world_packets.h"

#include <algorithm>

namespace testserver {
namespace {
std::string kind_text(ConversationScript::Outcome::Kind k) {
    using K = ConversationScript::Outcome::Kind;
    switch (k) {
    case K::matched: return "matched";
    case K::repeat: return "a repeat";
    case K::unexpected: return "not in the recording";
    case K::scripted: return "scripted";
    case K::chatter: return "chatter";
    case K::no_session: return "no recorded session left";
    }
    return "?";
}
} // namespace

std::uint32_t ConversationController::world_clock() const {
    const auto base = script_.recorded_server_clock().value_or(0);
    return base + static_cast<std::uint32_t>(clock_.now_ms() - login_at_);
}

void ConversationController::queue(CordPeer &peer, const ConversationScript::Outcome &out, std::uint64_t later) {
    for (const auto &r : out.replies) {
        pending_.push_back(Pending{clock_.now_ms() + r.delay_ms + (r.delay_ms ? later : 0), order_++, peer.key(), r.message, r.echo_login_time,
                                   out.trigger});
    }
}

void ConversationController::on_packet(CordPeer &peer, std::uint16_t opcode, std::span<const std::uint8_t> payload) {
    const std::string name = opcode_name(opcode);
    if (opcode == conv_op::login) {
        login_time_.clear();
        if (payload.size() >= 68) { // LOGIN's time_sent, its 4 bytes after the 64-byte ticket
            login_time_.assign(payload.begin() + 64, payload.begin() + 68);
        }
        login_at_ = clock_.now_ms();
        clock_given_ = false;
        pending_.clear(); // a new sector connection: what the last one still owed is not sent
        const auto out = script_.begin_session(payload);
        if (out.kind == ConversationScript::Outcome::Kind::no_session) {
            log_.event(peer.name_, "conversation: LOGIN, but " + kind_text(out.kind));
            return;
        }
        const auto &s = script_.sessions()[script_.session_index()];
        log_.event(peer.name_, "conversation: LOGIN begins recorded session " + std::to_string(script_.session_index() + 1) +
                                   " (" + s.label + ", sector " + std::to_string(s.sector) + ", " +
                                   std::to_string(script_.trigger_count(script_.session_index())) + " triggers): " +
                                   std::to_string(out.replies.size()) + " replies");
        // (LOGIN's bytes are not compared with the recording's: its ticket, its clock and its stack garbage differ)
        queue(peer, out, late_entry_);
        return;
    }
    const auto out = script_.on_client(opcode, payload);
    using K = ConversationScript::Outcome::Kind;
    switch (out.kind) {
    case K::scripted:
        if (opcode == conv_op::request_time) {
            const auto request = enb::decode_payload<enb::RequestTimePacket>(payload);
            enb::SetClientTimePacket time;
            time.client_sent = request.value ? request.value->time_sent : 0;
            time.server_received = time.server_sent = world_clock();
            sector_.send(peer, time, "(server clock " + std::to_string(time.server_sent) + ")");
            clock_given_ = true;
        } else if (opcode == conv_op::logoff_request) {
            sector_.send(peer, enb::LogoffConfirmationPacket{}, "(the client logs off)");
        }
        return;
    case K::chatter:
        return; // logged as received; nothing answers it
    case K::matched: {
        std::string text = "conversation: " + name + " is trigger " + std::to_string(out.trigger) + ": " +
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
        log_.event(peer.name_, text);
        queue(peer, out);
        return;
    }
    case K::repeat:
        log_.event(peer.name_, "conversation: " + name + " again, the same as trigger " + std::to_string(out.trigger) +
                                   ": answered once in the recording");
        return;
    case K::unexpected:
    case K::no_session:
        log_.event(peer.name_, "conversation: " + name + " " + kind_text(out.kind) + " (" +
                                   std::to_string(script_.triggers_left()) + " recorded triggers left)");
        return;
    }
}

void ConversationController::on_peer_closed(CordPeer &peer) {
    const auto key = peer.key();
    std::erase_if(pending_, [key](const Pending &p) { return p.peer == key; });
}

void ConversationController::tick() {
    if (pending_.empty()) {
        return;
    }
    const auto now = clock_.now_ms();
    std::vector<Pending> due;
    for (const auto &p : pending_) {
        if (p.due <= now) {
            due.push_back(p);
        }
    }
    if (due.empty()) {
        return;
    }
    std::erase_if(pending_, [now](const Pending &p) { return p.due <= now; });
    std::sort(due.begin(), due.end(), [](const Pending &a, const Pending &b) {
        return a.due != b.due ? a.due < b.due : a.order < b.order;
    });
    for (const auto &p : due) {
        CordPeer *peer = sector_.find_peer(p.peer);
        if (!peer) {
            continue;
        }
        std::vector<std::uint8_t> payload = p.message->payload;
        std::string what = "(recorded, trigger " + std::to_string(p.trigger) + ")";
        if (p.echo_login_time && payload.size() >= 4 && login_time_.size() == 4) {
            std::copy(login_time_.begin(), login_time_.end(), payload.begin());
            what = "(recorded, the client's LOGIN time echoed)";
        }
        // only an ADV that follows a CLIENT_SET_TIME the client has been sent (in send order) is on that clock: one
        // queued before it (the entry's) goes as recorded
        if (rebase_adv_ && clock_given_ &&
            p.message->opcode == static_cast<std::uint16_t>(enb::PacketOpcode::advanced_positional_update) &&
            script_.recorded_server_clock()) {
            // the game clock as REQUEST_TIME answers it, at the moment the reply was due
            set_adv_time_stamp(payload, *script_.recorded_server_clock() + static_cast<std::uint32_t>(p.due - login_at_) -
                                            adv_late_);
        }
        const auto &session = script_.sessions()[script_.session_index()];
        if (shift_adv_ && session.clock && script_.recorded_server_clock() &&
            p.message->opcode == static_cast<std::uint16_t>(enb::PacketOpcode::advanced_positional_update)) {
            if (const auto stamp = adv_time_stamp(payload)) { // (unsigned: wraps as the clock does)
                const auto recorded = *session.clock + static_cast<std::uint32_t>(p.message->time_ms);
                const auto played = *script_.recorded_server_clock() + static_cast<std::uint32_t>(p.due - login_at_);
                set_adv_time_stamp(payload, *stamp - recorded + played);
            }
        }
        for (const auto &n : unmask_secrets(p.message->opcode, payload, std::string{})) {
            log_.event(peer->name_, "conversation: " + n);
        }
        sector_.send_frame(*peer, p.message->opcode, payload, what);
        if (p.message->opcode == static_cast<std::uint16_t>(enb::PacketOpcode::set_client_time)) {
            clock_given_ = true;
        }
    }
}
} // namespace testserver
