// A test's world state, read from an INI file (EnB-Next's Westwood INI reader): the account, what the global
// server tells the client at login (GLOBAL_LOGIN), the galaxy and the characters of the five slots. The format
// is documented in tools/testserver/README.md and scenarios/*.ini.
#pragma once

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

struct Scenario {
    std::string name;
    std::string account;  // empty: any account name is accepted
    std::string password; // empty: any password is accepted
    std::string ticket = "testbench-1";
    bool server_info_answered = false; // [ServerInfo] Answer=1: GET /ServerInfo answers server_info (else 404)
    std::vector<std::pair<std::string, std::string>> server_info; // its lines, in order ("LKeyUrl" may be empty)
    std::int32_t version_status = 0; // VERSION_RESPONSE: 0 accepted, 1 too old, 2 too new
    std::int32_t create_sector = 0;  // [Create] Sector: where a created character starts
    std::string create_sector_name;  // [Create] SectorName: its location on character select
    bool home_world = false;         // [World] Mode=home: serve Antares.Replay's empty HomeEntry
    std::int32_t home_sector = 1070;
    std::string home_sector_name = "Jupiter";
    bool replay_log_format = false;  // [Replay] LogFormat=antreplay: log lines match antreplay's events
    int auto_play = 0;               // [Replay] AutoPlay=N: start recording N on first LOGIN
    bool rebase_adv_time = false;    // [Replay] RebaseAdvTime=1: replayed ADVANCED_POSITIONAL_UPDATEs get the game clock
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
