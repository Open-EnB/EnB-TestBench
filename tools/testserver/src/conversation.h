// A recorded conversation with a live server (docs/test-server.md section 12, phase 8): the sector's messages both
// ways from one run of a scenario against Net-7, played back keyed on the client's messages. The client's
// messages that ask for something (triggers) are matched in recorded order; each one matched releases the server
// messages that followed it in the recording, each at its recorded delay after it, on TestClock. Chatter (the
// client's position reports, its debug lines) is matched against nothing; time requests and the log-off are
// answered by script. Under --det the client repeats itself, so the same triggers come in the same order.
//
// The file (conv_from_antprox.py writes it; one line each, '#' comments):
//   conv 1                                       the format
//   source NAME                                  where it came from (a log file name), for the reader
//   chatter 0xOPCODE ...                         more client opcodes that trigger nothing (optional)
//   lookahead N                                  recorded triggers a match may pass over (default 8)
//   session LABEL SECTOR                         a sector connection: what follows belongs to it
//   session global 0                             the login connections (the global server), all of them in order:
//                                                its client messages are the global side's triggers (main.cpp)
//   MS c>s 0xOPCODE NAME HEX                     a client message, MS its time in the session (ms)
//   MS s>c 0xOPCODE NAME HEX                     a server message
//   # clock LABEL VALUE                          the server's clock (ms) at MS 0 of session LABEL (EnB-Server's own
//                                                recordings; the one '#' line that is read: [Replay] ShiftAdvTime)
#pragma once

#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <span>
#include <string>
#include <vector>

namespace testserver {
struct ConvMessage {
    bool to_client = false;
    std::uint64_t time_ms = 0;
    std::uint16_t opcode = 0;
    std::string name;
    std::vector<std::uint8_t> payload;
};

struct ConvSession {
    std::string label;
    std::int32_t sector = 0;
    std::optional<std::uint32_t> clock; // the server's clock at MS 0, when the file says it (# clock)
    std::vector<ConvMessage> messages;
};

// The opcodes the script answers itself, or never matches (a scenario's [Conversation] adds to them)
namespace conv_op {
constexpr std::uint16_t login = 0x0002;
constexpr std::uint16_t start = 0x0005;
constexpr std::uint16_t set_client_time = 0x0034;
constexpr std::uint16_t advanced_positional_update = 0x003E;
constexpr std::uint16_t request_time = 0x0044;
constexpr std::uint16_t debug = 0x001A;
constexpr std::uint16_t starbase_avatar_change = 0x009D; // and 0x009E, the same message's other class
constexpr std::uint16_t logoff_request = 0x00B9;
constexpr std::uint16_t logoff_confirmation = 0x00BA;
} // namespace conv_op

// The script without sockets: loading, the trigger groups, the matching. Unit-tested (conversation_test.cpp).
class ConversationScript {
public:
    struct Reply {
        std::uint64_t delay_ms = 0;      // after the trigger was received
        const ConvMessage *message = nullptr;
        bool echo_login_time = false;    // the session's first CLIENT_SET_TIME: the client's LOGIN time goes in
    };

    struct Outcome {
        enum class Kind { matched, repeat, unexpected, scripted, chatter, no_session };
        Kind kind = Kind::unexpected;
        std::size_t trigger = 0;          // the recorded trigger's number in its session (1 = the first after LOGIN)
        std::size_t skipped = 0;          // recorded triggers passed over to reach it
        std::vector<std::string> skipped_names;
        bool payload_same = false;        // the client's payload is the recorded one
        std::string payload_note;         // how it differs, when it does
        std::vector<Reply> replies;
    };

    bool load(const std::string &path, std::string &error);
    bool load_text(const std::string &text, std::string &error, const std::string &where = "conversation");

    void add_chatter(std::uint16_t opcode) { chatter_.insert(opcode); }
    void set_lookahead(std::size_t n) { lookahead_ = n; }
    [[nodiscard]] const std::vector<ConvSession> &sessions() const { return sessions_; }
    [[nodiscard]] std::size_t session_index() const { return session_; }
    [[nodiscard]] std::size_t triggers_left() const;
    [[nodiscard]] std::size_t trigger_count(std::size_t session) const;
    // every opcode's name the file uses, both ways
    [[nodiscard]] const std::map<std::uint16_t, std::string> &names() const { return names_; }
    [[nodiscard]] std::optional<std::uint32_t> recorded_server_clock() const { return server_clock_; }
    // the current session's `# clock`
    [[nodiscard]] std::optional<std::uint32_t> session_clock() const {
        return session_ < sessions_.size() ? sessions_[session_].clock : std::nullopt;
    }
    // Why [Replay] ShiftAdvTime cannot play this file, or "": every sector session needs its `# clock`, and before START
    // and any client message with an answer of its own a CLIENT_SET_TIME that agrees with it; every ADV a TimeStamp
    [[nodiscard]] std::string shift_fault() const;
    // The recording's global session (`session global`), when it has one: the global server's side, its own script
    // (one session, its triggers every client message on the login connections, matched as the sector's are).
    [[nodiscard]] bool has_global() const { return global_.has_value(); }
    void make_global_script(ConversationScript &out) const;

    // The client's LOGIN: the next recorded session starts; its replies are what followed the recorded LOGIN.
    Outcome begin_session(std::span<const std::uint8_t> payload);
    // Any other client message in the current session.
    Outcome on_client(std::uint16_t opcode, std::span<const std::uint8_t> payload);

    [[nodiscard]] bool is_chatter(std::uint16_t opcode) const;
    [[nodiscard]] static bool is_scripted(std::uint16_t opcode);

private:
    struct Trigger {
        std::size_t index = 0; // its message in the session
        std::vector<std::size_t> replies;
        bool consumed = false;
    };

    void build_triggers();
    Outcome take(std::size_t session, std::size_t t, std::span<const std::uint8_t> payload);

    std::vector<ConvSession> sessions_;
    std::optional<ConvSession> global_;
    std::vector<std::vector<Trigger>> triggers_; // per session; [0] the LOGIN (or the session's start)
    std::vector<std::size_t> first_time_;        // per session: its first CLIENT_SET_TIME, the one LOGIN's time goes in
    std::map<std::uint16_t, std::string> names_;
    std::set<std::uint16_t> chatter_{conv_op::debug, conv_op::starbase_avatar_change,
                                    static_cast<std::uint16_t>(conv_op::starbase_avatar_change + 1)};
    std::size_t lookahead_ = 8;
    std::size_t session_ = static_cast<std::size_t>(-1);
    std::size_t next_ = 0;               // the first trigger of the current session not yet consumed or passed
    std::optional<std::size_t> last_;    // the trigger matched last
    std::vector<std::uint8_t> last_payload_;
    bool built_ = false;
    std::optional<std::uint32_t> server_clock_;
};
} // namespace testserver
