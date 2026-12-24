// [Late] (docs/test-server.md): one answer held for a while by real time, and the two log lines that say when the
// wait began and ended. Real time (steady_clock), not TestClock: a late server is late whatever its clock does.
#pragma once

#include "msglog.h"

#include <chrono>
#include <cstdint>
#include <string>

namespace testserver {
struct LateWait {
    const char *point = "";   // the scenario's entry: "Auth", "Avatars", ...
    std::uint32_t ms = 0;     // how long
    bool started = false;     // the answer is there and waits (else: armed, the next answer will)
    std::chrono::steady_clock::time_point from{};

    void start(MessageLog &log, const std::string &connection) {
        started = true;
        from = std::chrono::steady_clock::now();
        log.event(connection, "late " + std::string(point) + ": answer held for " + std::to_string(ms) + " ms");
    }
    [[nodiscard]] long long elapsed_ms() const {
        return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - from).count();
    }
    [[nodiscard]] bool due() const { return started && elapsed_ms() >= static_cast<long long>(ms); }
    // the answer goes out now (logged before it)
    void sent(MessageLog &log, const std::string &connection) const {
        log.event(connection, "late " + std::string(point) + ": answer sent after " + std::to_string(elapsed_ms()) + " ms");
    }
    // the connection ended first
    void dropped(MessageLog &log, const std::string &connection) const {
        log.event(connection, "late " + std::string(point) + ": connection closed after " + std::to_string(elapsed_ms()) +
                                  " ms, answer not sent");
    }
};
} // namespace testserver
