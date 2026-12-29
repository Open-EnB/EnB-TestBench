// The recorded conversation on the sector (conversation.h): the client's messages matched to the script, each
// match's replies queued on TestClock and sent when due (tick(), from the server's poll and before a sync's
// answer), REQUEST_TIME and LOGOFF_REQUEST answered by script, and a log line for every match, pass, repeat and
// surprise, so a run's server log says how well the recording fitted the client.
#pragma once

#include "clock.h"
#include "conversation.h"
#include "cord_service.h"
#include "msglog.h"

#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace testserver {
class ConversationController {
public:
    ConversationController(const TestClock &clock, MessageLog &log, CordService &sector, ConversationScript &script)
        : clock_(clock), log_(log), sector_(sector), script_(script) {}

    void on_packet(CordPeer &peer, std::uint16_t opcode, std::span<const std::uint8_t> payload);
    void on_peer_closed(CordPeer &peer);
    void tick();
    // [Replay] RebaseAdvTime=1: each recorded ADVANCED_POSITIONAL_UPDATE gets the game clock REQUEST_TIME answers with
    void set_rebase_adv_time(bool on) { rebase_adv_ = on; }
    // [Replay] AdvTimeLate=MS: that clock less MS, as if the update had been so long on its way
    void set_adv_time_late(std::uint32_t ms) { adv_late_ = ms; }
    // [Replay] ShiftAdvTime=1: each keeps the place its TimeStamp had beside the recorded server's clock (# clock), on
    // the clock REQUEST_TIME answers with
    void set_shift_adv_time(bool on) { shift_adv_ = on; }
    // [Late] Sector=: LOGIN's replies that have a delay of their own keep it from when the held entry goes out
    void set_late_entry(std::uint64_t ms) { late_entry_ = ms; }

private:
    struct Pending {
        std::uint64_t due = 0;
        std::uint64_t order = 0;
        std::uint64_t peer = 0;
        const ConvMessage *message = nullptr;
        bool echo_login_time = false;
        std::size_t trigger = 0;
    };

    void queue(CordPeer &peer, const ConversationScript::Outcome &out, std::uint64_t later = 0);
    [[nodiscard]] std::uint32_t world_clock() const;

    const TestClock &clock_;
    MessageLog &log_;
    CordService &sector_;
    ConversationScript &script_;
    std::vector<Pending> pending_;
    std::uint64_t order_ = 0;
    std::vector<std::uint8_t> login_time_; // the client's LOGIN time_sent (its 4 bytes after the ticket)
    std::uint64_t login_at_ = 0;
    bool rebase_adv_ = false;
    bool shift_adv_ = false;
    std::uint32_t adv_late_ = 0;
    std::uint64_t late_entry_ = 0;
    bool clock_given_ = false; // a CLIENT_SET_TIME has been sent to the client since its LOGIN (send order)
};
} // namespace testserver
