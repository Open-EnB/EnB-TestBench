// The log of every message in and out: one line per event, the virtual time, a running number, the connection,
// the direction, the message's name and size, its decoded fields when known and its bytes in hex. No wall-clock
// time and no host-chosen value (an ephemeral port) is written, so two runs of one scenario give the same file.
#pragma once

#include "clock.h"

#include <cstdint>
#include <cstdio>
#include <map>
#include <span>
#include <string>
#include <string_view>

namespace testserver {
class MessageLog {
public:
    MessageLog(const TestClock &clock, const std::string &path);
    ~MessageLog();
    MessageLog(const MessageLog &) = delete;
    MessageLog &operator=(const MessageLog &) = delete;

    // dir: "<-" received from the client, "->" sent to it, "--" an event.
    void message(std::string_view connection, std::string_view dir, std::string_view what,
                 std::span<const std::uint8_t> bytes = {});
    void event(std::string_view connection, std::string_view text) { message(connection, "--", text); }

    void set_antreplay_format(bool on) { antreplay_format_ = on; }
    [[nodiscard]] bool antreplay_format() const { return antreplay_format_; }
    [[nodiscard]] std::string label(std::uint16_t opcode, std::size_t size) const;

private:
    const TestClock &clock_;
    std::FILE *file_ = nullptr;
    std::uint64_t count_ = 0;
    bool antreplay_format_ = false;
};

[[nodiscard]] std::string hex(std::span<const std::uint8_t> bytes);
// A message's name in the log (the names the server's own messages and the client's answers use; OPCODE_N else)
[[nodiscard]] std::string opcode_name(std::uint16_t opcode);
// Names to use first (a recorded conversation's, which come from Net-7's table through the recording's tools)
void set_opcode_names(const std::map<std::uint16_t, std::string> &names);
// "NAME (0xOPCODE) N bytes"
[[nodiscard]] std::string frame_label(std::uint16_t opcode, std::size_t size);
} // namespace testserver
