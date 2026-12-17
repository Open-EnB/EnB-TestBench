// A recorded GLOBAL_AVATAR_LIST with this server's address (docs/test-server.md section 12, "The remainder"): the
// recording names the master at the address the recording's client dialled (antprox's, a loopback). Kept apart from
// main.cpp so it is unit-tested (conversation_test.cpp).
#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace testserver {
// Writes ADDRESS into every galaxy entry of the list in PAYLOAD, in place, every other byte the recording's. The list
// is read with the packet decoder (the five slots as they are, skeleton names included, the count, the galaxies);
// what follows the galaxies must be zeros (Net-7 sends its one galaxy in room for two: 2042 bytes, the second entry
// zeroed). Returns "" when patched, else why not (the payload is then unchanged): not a list, trailing bytes that
// are not padding, no galaxy, or a galaxy whose address is not a loopback.
std::string patch_avatar_list_address(std::vector<std::uint8_t> &payload, std::uint32_t address);
} // namespace testserver
