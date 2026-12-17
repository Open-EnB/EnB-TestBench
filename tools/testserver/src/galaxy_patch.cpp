#include "galaxy_patch.h"

#include "packets/packet_codec.h"
#include "packets/session_packets.h"

#include <algorithm>

namespace testserver {
std::string patch_avatar_list_address(std::vector<std::uint8_t> &payload, std::uint32_t address) {
    enb::PacketDecoder in(payload);
    enb::GlobalAvatarListPacket list;
    list.read(in);
    if (!in.ok()) {
        return "not a GLOBAL_AVATAR_LIST (the decoder stopped at byte " + std::to_string(in.position()) + ")";
    }
    const std::size_t end = in.position();
    if (!std::all_of(payload.begin() + static_cast<std::ptrdiff_t>(end), payload.end(),
                     [](std::uint8_t b) { return b == 0; })) {
        return "bytes after the galaxies (from " + std::to_string(end) + ") that are not zero padding";
    }
    const std::size_t n = list.galaxies.size();
    if (n == 0) {
        return "no galaxy in the list";
    }
    constexpr std::size_t entry = enb::GalaxyInfo::wire_size;
    constexpr std::size_t at_address = 68; // name[64], id
    const std::size_t base = end - n * entry;
    for (std::size_t i = 0; i < n; ++i) {
        const std::size_t at = base + i * entry + at_address;
        const std::uint32_t was = payload[at] | payload[at + 1] << 8 | payload[at + 2] << 16 |
                                  static_cast<std::uint32_t>(payload[at + 3]) << 24;
        if (was != list.galaxies[i].address) {
            return "galaxy " + std::to_string(i) + ": its address is not where the decoder read it";
        }
        if ((was >> 24) != 127) {
            return "galaxy " + std::to_string(i) + ": its address is not a loopback";
        }
    }
    for (std::size_t i = 0; i < n; ++i) {
        const std::size_t at = base + i * entry + at_address;
        for (int k = 0; k < 4; ++k) {
            payload[at + static_cast<std::size_t>(k)] = static_cast<std::uint8_t>(address >> (8 * k));
        }
    }
    return {};
}
} // namespace testserver
