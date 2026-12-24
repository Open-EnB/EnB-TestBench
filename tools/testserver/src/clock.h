// The test server's only time source. Nothing in the server reads an OS clock: time moves when the test (or the
// pacing driver in main.cpp, standing in for it until the client's virtual clock is coupled) calls advance().
// The one exception is a scenario's [Late] (late.h): a late answer is late by real time.
#pragma once

#include "net/transport.h"

#include <cstdint>

namespace testserver {
class TestClock : public enb::MonotonicClock {
public:
    [[nodiscard]] std::uint64_t now_ms() const override { return now_; }
    void advance(std::uint64_t ms) { now_ += ms; }

private:
    std::uint64_t now_ = 0;
};
} // namespace testserver
