#include "line.h"

#include <algorithm>
#include <utility>

namespace testserver {
namespace {
std::uint64_t mix(std::uint64_t x) { // splitmix64's step
    x += 0x9E3779B97F4A7C15u;
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9u;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBu;
    return x ^ (x >> 31);
}
} // namespace

Line::Line(const LineSpec &spec, const TestClock &clock, const std::string &log_path) : spec_(spec), clock_(clock) {
    if (!log_path.empty()) {
        file_ = std::fopen(log_path.c_str(), "wb");
    }
    if (file_) { // the settings as they were read: the judge (line.py) asks for what they promise
        std::fprintf(file_, "line seed=%llu loss=%u double=%u delay=%u-%u reorder=%u reorderby=%u direction=%s handshake=%d numbers=%u length=%u\n",
                     static_cast<unsigned long long>(spec.seed), spec.loss, spec.twice, spec.delay_min, spec.delay_max,
                     spec.reorder, spec.reorder_by, spec.up && spec.down ? "both" : spec.up ? "up" : "down",
                     spec.handshake ? 1 : 0, spec.numbers, spec.length);
        std::fflush(file_);
    }
}

Line::~Line() {
    if (file_) {
        std::fclose(file_);
    }
}

void Line::write(const char *what, const Stream &stream, std::uint64_t number, std::size_t size, const std::string &rest) {
    if (!file_) {
        return;
    }
    std::fprintf(file_, "t=%llu %s dir=%s svc=%s port=%s n=%llu size=%zu%s\n",
                 static_cast<unsigned long long>(clock_.now_ms()), what, stream.up ? "up" : "down",
                 stream.service.c_str(), stream.handshake ? "handshake" : "data",
                 static_cast<unsigned long long>(number), size, rest.c_str());
    std::fflush(file_);
}

void Line::note(const std::string &text) {
    if (file_) {
        std::fprintf(file_, "t=%llu %s\n", static_cast<unsigned long long>(clock_.now_ms()), text.c_str());
        std::fflush(file_);
    }
}

void Line::enter(const Stream &stream, std::size_t size, std::function<void()> arrive) {
    Flow &flow = flows_[stream];
    const std::uint64_t number = ++flow.count;
    std::uint64_t state = mix(spec_.seed);
    state = mix(state ^ ((stream.up ? 1u : 0u) | (stream.handshake ? 2u : 0u)));
    for (const char c : stream.service) {
        state = mix(state ^ static_cast<unsigned char>(c));
    }
    state = mix(state ^ number);
    const auto draw = [&state](std::uint32_t below) { // 0 to below - 1
        state = mix(state);
        return static_cast<std::uint32_t>(state % below);
    };
    const bool lost = draw(100) < spec_.loss;
    const int copies = draw(100) < spec_.twice ? 2 : 1;
    if (lost) {
        write("lost", stream, number, size, "");
        return;
    }
    std::string rest = " copies=" + std::to_string(copies);
    for (int copy = 1; copy <= copies; ++copy) {
        const std::uint32_t delay = spec_.delay_min + draw(spec_.delay_max - spec_.delay_min + 1);
        const bool back = draw(100) < spec_.reorder;
        std::uint64_t due = std::max(flow.last_due, clock_.now_ms() + delay);
        if (back) {
            due += spec_.reorder_by; // those after it do not wait for it
        } else {
            flow.last_due = due;
        }
        rest += " due=" + std::to_string(due) + (back ? "r" : "");
        held_.emplace(Key{due, stream, number, copy}, Held{size, arrive});
    }
    write("in", stream, number, size, rest);
}

std::size_t Line::release() {
    std::size_t n = 0;
    while (!held_.empty() && std::get<0>(held_.begin()->first) <= clock_.now_ms()) {
        auto node = held_.extract(held_.begin()); // arrive may enter further datagrams
        const auto &[due, stream, number, copy] = node.key();
        write("out", stream, number, node.mapped().size, " copy=" + std::to_string(copy));
        node.mapped().arrive();
        ++n;
    }
    return n;
}
} // namespace testserver
