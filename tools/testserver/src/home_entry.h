// The empty home world (Antares.Replay HomeEntry): Karen's ship, PilotData, Jupiter ServerParameters, the
// replay help lines and START. Built from EnB-Next's packet and AuxData libraries; carries no turning planet
// or other objects, so the client goes draws-stable after login and returns here after /stop or at a
// recording's end.
#pragma once

#include "scenario.h"

#include <cstdint>
#include <span>
#include <string_view>
#include <vector>

namespace testserver {
struct HomeMessage {
    std::uint16_t opcode = 0;
    std::vector<std::uint8_t> payload;
};

[[nodiscard]] std::span<const std::string_view> replay_help_lines();
[[nodiscard]] std::vector<HomeMessage> build_home_entry(const Scenario &scenario, std::uint32_t client_sent,
                                                        std::uint32_t server_now);
} // namespace testserver
