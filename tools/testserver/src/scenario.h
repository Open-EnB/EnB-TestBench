// A test's world state, read from an INI file (EnB-Next's Westwood INI reader): the account, what the global
// server tells the client at login (GLOBAL_LOGIN), the galaxy and the characters of the five slots. The format
// is documented in tools/testserver/README.md and scenarios/*.ini.
#pragma once

#include "line.h"

#include "packets/session_packets.h"

#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace testserver {
struct RecordingSpec {
    int id = 0;
    std::string file;
};

// [Drop]: the server drops one connection once, at a scripted point (docs/test-server.md, AUTH-02)
struct DropSpec {
    bool set = false;
    std::string connection;    // "global", "master" or "sector"
    std::uint16_t opcode = 0;  // the client's message that counts
    int count = 1;             // the Nth such message, counted over the run on that kind of connection
    bool reconnect = true;     // whether a new connection of that kind is served afterwards (else refused)
    bool before = false;       // When=before: the message is logged and not answered, then the drop (default after)
    bool silent = false;       // How=silent: the server stops answering and keeps the connection; else it closes it
};

// [KeyFault]: the global server's key-exchange message {u32 BE n, modulus, u32 BE e, exponent} sent wrong, on every
// global connection, then nothing more (docs/test-server.md, "Key-exchange faults and silent servers")
struct KeyFaultSpec {
    bool set = false;
    std::optional<std::uint32_t> modulus_length;  // written over the modulus's length field, the bytes unchanged
    std::optional<std::uint32_t> exponent_length; // the same for the exponent's
    std::optional<std::uint32_t> send;            // only the first N bytes are sent (N below the message's size)
    bool close = false;                           // then the server closes; else the connection stays open
};

// [Late]: the named answers wait this many ms of real time (0: not held; docs/test-server.md)
struct LateSpec {
    bool set = false;
    std::uint32_t auth = 0;    // the AuthLogin answer
    std::uint32_t avatars = 0; // GLOBAL_AVATAR_LIST
    std::uint32_t ticket = 0;  // GLOBAL_TICKET
    std::uint32_t master = 0;  // the master's first handshake answer (ACK1)
    std::uint32_t handoff = 0; // the master's CLIENT_REDIRECT, every one
    std::uint32_t sector = 0;  // the sector's first message after LOGIN, every one
};

struct Scenario {
    std::string name;
    LineSpec line; // [Line]: a bad line (line.h)
    LateSpec late;
    DropSpec drop;
    KeyFaultSpec key_fault;
    bool silent_global = false; // [Silent] Connection=global: accepted, nothing ever sent
    bool silent_master = false; // [Silent] Connection=master: the EA-UDP handshake is never answered
    std::string account;  // empty: any account name is accepted
    std::string password; // empty: any password is accepted
    std::string ticket = "testbench-1";
    bool server_info_answered = false; // [ServerInfo] Answer=1: GET /ServerInfo answers server_info (else 404)
    // [AuthLogin] Answer=: how GET and POST /AuthLogin answer (docs/test-server.md section 4): "" the normal answer,
    // else valid_false, valid_false_code, valid_false_reason, http500, no_valid, refuse (no auth listener), hang, redirect302
    std::string auth_answer;
    std::int32_t auth_code = 1;                         // [AuthLogin] Code= (valid_false_code)
    std::string auth_message = "Login failed";          // [AuthLogin] Message= (valid_false_code)
    std::int32_t auth_reason_code = 1;                  // [AuthLogin] ReasonCode= (valid_false_reason)
    std::string auth_reason_text = "Login refused"; // [AuthLogin] ReasonText= (valid_false_reason)
    std::string auth_reason_url = "https://example.invalid/"; // [AuthLogin] ReasonUrl= (valid_false_reason)
    std::string auth_location = "/elsewhere/AuthLogin"; // [AuthLogin] Location= (redirect302)
    bool raw_auth_request = false;                      // [Log] RawAuthRequest=1: the request's line and headers, as received
    // [Renewal] FailFirst=N (AUTH-04, docs/test-server.md section 4): the first N session touches (the POST of
    // the renewal, and retail's GET touchsession.jsp) are answered `Failed`, the later ones as before
    std::int32_t renewal_fail_first = 0;
    // [Clock] Marks=MS,MS,...: the server logs `clock mark MS` once its clock reaches each (a wait for a virtual time
    // the scenario names: the network gate moves the clock with the client's virtual clock, section 9), ascending
    std::vector<std::uint64_t> clock_marks;
    std::vector<std::pair<std::string, std::string>> server_info; // its lines, in order ("LKeyUrl" may be empty)
    bool panel_host_used = false; // a server_info value holds @PANELHOST@: the server opens its 127.0.0.1 panel listener
    std::int32_t version_status = 0; // VERSION_RESPONSE: 0 accepted, 1 too old, 2 too new
    std::int32_t create_sector = 0;  // [Create] Sector: where a created character starts
    std::string create_sector_name;  // [Create] SectorName: its location on character select
    bool home_world = false;         // [World] Mode=home: serve Antares.Replay's empty HomeEntry
    std::int32_t home_sector = 1070;
    std::string home_sector_name = "Jupiter";
    bool replay_log_format = false;  // [Replay] LogFormat=antreplay: log lines match antreplay's events
    int auto_play = 0;               // [Replay] AutoPlay=N: start recording N on first LOGIN
    bool shift_adv_time = false;     // [Replay] ShiftAdvTime=1: they keep their place beside the recorded clock (# clock)
    bool rebase_adv_time = false;    // [Replay] RebaseAdvTime=1: replayed ADVANCED_POSITIONAL_UPDATEs get the game clock
    int adv_time_late = 0;           // [Replay] AdvTimeLate=MS, 0 to 10000: that TimeStamp so much earlier, as if the update came late
    bool log_datagrams = false;      // [Log] Datagrams=1: datagrams.log beside the server log (a line per client datagram)
    std::vector<RecordingSpec> recordings;
    std::string conversation;                 // [Conversation] File: a recorded conversation (conversation.h)
    std::vector<std::uint16_t> chatter;        // [Conversation] Chatter: more client opcodes that trigger nothing
    int lookahead = 8;                         // [Conversation] Lookahead: recorded triggers a match may pass over
    enb::GlobalLoginPacket login;
    enb::GalaxyInfo galaxy; // address filled from the server's bind address
    std::array<enb::AvatarSlot, enb::avatar_list_slots> slots{};
    std::array<enb::CharacterTicket, enb::avatar_list_slots> tickets{};
    std::array<bool, enb::avatar_list_slots> used{};
};

// Nothing (and a message in error) when the file cannot be read or a value is out of range.
[[nodiscard]] std::optional<Scenario> load_scenario(const std::string &path, std::string &error,
                                                    const std::string &root = "");
} // namespace testserver
