// Masked secrets in a recorded conversation (docs/test-server.md section 12): antprox-rs masks the secrets in its
// /DUMP lines in place, with '*' bytes of the same length. A server message that holds a field made only of '*'
// gets a fixed, deterministic test value of the same length when it is replayed. A field with any other byte is
// never touched, so a conversation recorded without masking replays byte for byte as before.
//   GLOBAL_LOGIN (0x76):  ea_ticket, login_key and email (counted strings: u16 LE length, then the bytes)
//   GLOBAL_TICKET (0x6F): the ticket's 20-byte digest, at 4 (status) + 44
//   SERVER_HANDOFF (0x3A): the ticket's 20-byte digest, at 44
#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace testserver {
inline constexpr char kMaskedJoinTicket[] = "TESTBENCH-JOIN-00001"; // 20 bytes
inline constexpr char kMaskedLoginKey[] = "TESTBENCH-LKEY-00001";
inline constexpr char kMaskedEmail[] = "tester@example.invalid";

// Substitutes the all-'*' fields of `payload` (the server message `opcode`); `ticket` is the scenario's. Returns one
// note per substitution, e.g. "masked ticket in GLOBAL_TICKET replaced (20 bytes)"; empty when nothing was masked.
std::vector<std::string> unmask_secrets(std::uint16_t opcode, std::vector<std::uint8_t> &payload, const std::string &ticket);
} // namespace testserver
