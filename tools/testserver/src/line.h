// [Line] (docs/test-server.md): a bad line between the client and the EA-UDP services, on the server's side of the
// sockets. Every datagram of the master and the sector passes it, in both directions: some are lost, doubled, held
// for a while or overtaken by later ones. Time is TestClock's (under --pace gate the client's virtual clock). The
// decisions come from the seed and the datagram's place in its own stream (direction, service, port), so two runs of a
// seed that send the same get the same, whatever order the system hands the sockets over in. TCP does not pass it.
#pragma once

#include "clock.h"

#include <cstdint>
#include <cstdio>
#include <functional>
#include <map>
#include <string>
#include <tuple>
#include <vector>

namespace testserver {
struct LineSpec {
    bool set = false;
    std::uint64_t seed = 0;
    std::uint32_t loss = 0;       // percent of the datagrams
    std::uint32_t twice = 0;      // percent: they arrive two times
    std::uint32_t delay_min = 0;  // ms, each datagram's own, those of a stream kept in order
    std::uint32_t delay_max = 0;
    std::uint32_t reorder = 0;    // percent: held for reorder_by ms more, later ones pass
    std::uint32_t reorder_by = 0;
    bool up = true;               // the client's datagrams
    bool down = true;             // the server's
    bool handshake = true;        // the handshake port's too; else those pass untouched
    std::uint32_t numbers = 0;    // ms: the sector sends a numbered chat line so often (0: none)
    std::uint32_t length = 0;     // its text's bytes, filled up (0: as short as it is)
    // the planted fault, above the connection's own resends: the judge must notice it
    std::uint32_t fault_up = 0;   // the N-th CLIENT_CHAT or CLIENT_CHAT_REQUEST (0: none)
    std::uint32_t fault_down = 0; // the N-th numbered line
    bool fault_twice = false;     // it comes twice, else not at all
};

class Line {
public:
    Line(const LineSpec &spec, const TestClock &clock, const std::string &log_path);
    ~Line();
    Line(const Line &) = delete;
    Line &operator=(const Line &) = delete;

    struct Stream {
        bool up;
        std::string service; // "master" or "sector"
        bool handshake;      // the handshake port's, else the data port's
        auto operator<=>(const Stream &) const = default;
    };
    [[nodiscard]] bool takes(bool up, bool handshake) const {
        return (up ? spec_.up : spec_.down) && (spec_.handshake || !handshake);
    }
    // One datagram enters the line; arrive is called for each copy that gets through, from release().
    void enter(const Stream &stream, std::size_t size, std::function<void()> arrive);
    // Lets every datagram out that is due, in order of time; how many.
    std::size_t release();
    void note(const std::string &text); // a line in line.log (the planted fault's)
    [[nodiscard]] const LineSpec &spec() const { return spec_; }

private:
    struct Flow {
        std::uint64_t count = 0;
        std::uint64_t last_due = 0;
    };
    using Key = std::tuple<std::uint64_t, Stream, std::uint64_t, int>; // due, stream, number in it, copy
    struct Held {
        std::size_t size;
        std::function<void()> arrive;
    };
    void write(const char *what, const Stream &stream, std::uint64_t number, std::size_t size, const std::string &rest);

    LineSpec spec_;
    const TestClock &clock_;
    std::FILE *file_ = nullptr;
    std::map<Stream, Flow> flows_;
    std::map<Key, Held> held_;
};
} // namespace testserver
