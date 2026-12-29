// Recorded playback (Antares.Replay Playback + SectorServer): plays a recording's sector sessions paced on
// TestClock, rebases CLIENT_SET_TIME to the live client's clock while keeping the recorded server clock,
// handles SERVER_HANDOFF between sessions and back to the home world, and answers /help, /list, /play,
// /pause, /resume, /stop chat commands.
#pragma once

#include "clock.h"
#include "cord_service.h"
#include "msglog.h"
#include "scenario.h"

#include <cstdint>
#include <map>
#include <optional>
#include <span>
#include <string>
#include <vector>

namespace testserver {
struct RecordedMessage {
    std::uint64_t time_ms = 0;
    std::uint16_t opcode = 0;
    std::string name;
    std::vector<std::uint8_t> payload;
};

struct RecordedSector {
    std::string session;
    std::int32_t sector_id = 0;
    std::uint64_t duration_ms = 0;
    std::vector<RecordedMessage> messages;
};

struct RecordingEntry {
    int id = 0;
    std::string path;
    std::uint32_t avatar_id = 0;
    std::string avatar_name;
    std::string date_text;
    std::string kind;
    std::string file_name;
    std::size_t session_count = 0;
    std::size_t message_count = 0;
    bool loaded = false;
    std::vector<RecordedSector> sectors;

    [[nodiscard]] std::size_t total_messages() const { return loaded ? count_messages() : message_count; }
    [[nodiscard]] std::string list_line() const;

private:
    [[nodiscard]] std::size_t count_messages() const;
};

// The TimeStamp an ADVANCED_POSITIONAL_UPDATE's payload holds, if it is long enough.
inline std::optional<std::uint32_t> adv_time_stamp(const std::vector<std::uint8_t> &payload) {
    if (payload.size() < 10) {
        return std::nullopt;
    }
    return payload[6] | payload[7] << 8 | payload[8] << 16 | static_cast<std::uint32_t>(payload[9]) << 24;
}

// [Replay] ShiftAdvTime: a recorded stamp, as far from the clock now (`server` + `since_login` ms) as it was from the
// recorded one (`clock` + `ms`). Unsigned: it wraps as the clock does.
inline std::uint32_t shifted_stamp(std::uint32_t stamp, std::uint32_t clock, std::uint64_t ms, std::uint32_t server,
                                   std::uint64_t since_login) {
    return stamp - (clock + static_cast<std::uint32_t>(ms)) + (server + static_cast<std::uint32_t>(since_login));
}

// The TimeStamp of an ADVANCED_POSITIONAL_UPDATE's payload (flags u16, GameID i32, TimeStamp u32, ...): false when the
// payload is too short to hold it. [Replay] RebaseAdvTime=1 writes the game clock there (docs/test-server.md).
inline bool set_adv_time_stamp(std::vector<std::uint8_t> &payload, std::uint32_t time_stamp) {
    if (payload.size() < 10) {
        return false;
    }
    for (int i = 0; i < 4; ++i) {
        payload[6 + i] = static_cast<std::uint8_t>(time_stamp >> (8 * i));
    }
    return true;
}

// Loads header + message counts (lazy) or full messages from a .replay file made by replay_from_trace.py.
[[nodiscard]] std::optional<RecordingEntry> load_recording(int id, const std::string &path, std::string &error,
                                                           bool load_messages = true);

class ReplayController {
public:
    ReplayController(const TestClock &clock, MessageLog &log, const Scenario &scenario, CordService &sector)
        : clock_(clock), log_(log), scenario_(scenario), sector_(sector) {}

    bool load_catalog(std::string &error);
    [[nodiscard]] std::size_t recording_count() const { return catalog_.size(); }

    void on_login(CordPeer &peer, std::span<const std::uint8_t> payload);
    void on_request_time(CordPeer &peer, std::span<const std::uint8_t> payload);
    void on_logoff_request(CordPeer &peer);
    void on_client_chat(CordPeer &peer, std::span<const std::uint8_t> payload);
    void on_avatar_emote(CordPeer &peer, std::span<const std::uint8_t> payload);
    void on_peer_closed(CordPeer &peer);

    // Advances due playback messages on TestClock. Called from Server::poll() and before finish_sync().
    void tick();

private:
    struct ClientClock {
        std::uint32_t client_time = 0;
        std::uint64_t observed_at_ms = 0;
    };

    struct NextTarget {
        std::size_t rec_idx = 0;
        std::size_t session_idx = 0;
    };

    void observe(std::uint64_t peer_key, std::uint32_t client_time);
    [[nodiscard]] std::uint32_t client_now(std::uint64_t peer_key) const;
    [[nodiscard]] std::uint32_t home_clock() const;
    [[nodiscard]] std::uint64_t position_ms() const;
    [[nodiscard]] std::optional<std::uint32_t> recording_clock() const;

    void send_home(CordPeer &peer, std::uint32_t client_sent);
    void answer(CordPeer &peer, std::span<const std::string_view> lines);
    void answer(CordPeer &peer, const std::vector<std::string> &lines);
    void handle_chat(CordPeer &peer, const std::string &text);
    void start_playback(CordPeer &peer, NextTarget target);
    bool stop_playback(std::uint64_t peer_key, const std::string &why, std::size_t *stopped_rec_idx = nullptr,
                       std::size_t *stopped_session_idx = nullptr);
    void send_handoff(CordPeer &peer, std::int32_t to_sector, const std::string &to_name, std::int32_t from_sector,
                      const std::string &from_name, const std::string &what);
    [[nodiscard]] RecordingEntry *find_recording(int id, std::size_t &index_out);

    const TestClock &clock_;
    MessageLog &log_;
    const Scenario &scenario_;
    CordService &sector_;

    std::vector<RecordingEntry> catalog_;
    std::map<std::uint64_t, ClientClock> client_clocks_;
    std::optional<NextTarget> next_;

    bool active_ = false;
    std::uint64_t peer_key_ = 0;
    std::size_t rec_idx_ = 0;
    std::size_t session_idx_ = 0;
    std::size_t msg_idx_ = 0;
    std::size_t sent_count_ = 0;
    std::uint64_t accumulated_ms_ = 0;
    std::uint64_t running_since_ms_ = 0;
    bool paused_ = false;
    bool has_clock_anchor_ = false;
    std::uint32_t clock_anchor_ = 0;
    std::uint64_t anchor_pos_ms_ = 0;
};
} // namespace testserver
