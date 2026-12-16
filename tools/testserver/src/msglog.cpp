#include "msglog.h"

namespace testserver {
MessageLog::MessageLog(const TestClock &clock, const std::string &path) : clock_(clock) {
    if (!path.empty()) {
        file_ = std::fopen(path.c_str(), "w");
    }
    if (!file_) {
        file_ = stdout;
    }
}

MessageLog::~MessageLog() {
    if (file_ && file_ != stdout) {
        std::fclose(file_);
    }
}

std::string hex(std::span<const std::uint8_t> bytes) {
    static constexpr char digits[] = "0123456789abcdef";
    std::string out;
    out.reserve(bytes.size() * 2);
    for (const auto b : bytes) {
        out += digits[b >> 4];
        out += digits[b & 15];
    }
    return out;
}

void MessageLog::message(std::string_view connection, std::string_view dir, std::string_view what,
                         std::span<const std::uint8_t> bytes) {
    std::fprintf(file_, "t=%llu #%llu %.*s %.*s %.*s", static_cast<unsigned long long>(clock_.now_ms()),
                 static_cast<unsigned long long>(++count_), static_cast<int>(connection.size()), connection.data(),
                 static_cast<int>(dir.size()), dir.data(), static_cast<int>(what.size()), what.data());
    if (!bytes.empty()) {
        const auto text = hex(bytes);
        std::fprintf(file_, " | %s", text.c_str());
    }
    std::fputc('\n', file_);
    std::fflush(file_);
}
} // namespace testserver
