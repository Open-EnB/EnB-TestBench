// A test's world state, read from an INI file (EnB-Next's Westwood INI reader): the account, what the global
// server tells the client at login (GLOBAL_LOGIN), the galaxy and the characters of the five slots. The format
// is documented in tools/testserver/README.md and scenarios/*.ini.
#pragma once

#include "packets/session_packets.h"

#include <array>
#include <cstdint>
#include <optional>
#include <string>

namespace testserver {
struct Scenario {
    std::string name;
    std::string account;  // empty: any account name is accepted
    std::string password; // empty: any password is accepted
    std::string ticket = "testbench-1";
    std::int32_t version_status = 0; // VERSION_RESPONSE: 0 accepted, 1 too old, 2 too new
    std::int32_t create_sector = 0;  // [Create] Sector: where a created character starts
    std::string create_sector_name;  // [Create] SectorName: its location on character select
    enb::GlobalLoginPacket login;
    enb::GalaxyInfo galaxy; // address filled from the server's bind address
    std::array<enb::AvatarSlot, enb::avatar_list_slots> slots{};
    std::array<enb::CharacterTicket, enb::avatar_list_slots> tickets{};
    std::array<bool, enb::avatar_list_slots> used{};
};

// Nothing (and a message in error) when the file cannot be read or a value is out of range.
[[nodiscard]] std::optional<Scenario> load_scenario(const std::string &path, std::string &error);
} // namespace testserver
