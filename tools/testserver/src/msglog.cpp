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

std::string opcode_name(std::uint16_t opcode) {
    switch (opcode) {
    case 0: return "VERSION_REQUEST";
    case 1: return "VERSION_RESPONSE";
    case 2: return "LOGIN";
    case 5: return "START";
    case 6: return "START_ACK";
    case 26: return "DEBUG";
    case 52: return "CLIENT_SET_TIME";
    case 53: return "MASTER_JOIN";
    case 54: return "CLIENT_REDIRECT";
    case 58: return "SERVER_HANDOFF";
    case 59: return "SERVER_READY";
    case 68: return "REQUEST_TIME";
    case 109: return "GLOBAL_CONNECT";
    case 110: return "GLOBAL_TICKET_REQUEST";
    case 111: return "GLOBAL_TICKET";
    case 112: return "GLOBAL_AVATAR_LIST";
    case 113: return "GLOBAL_DELETE_CHARACTER";
    case 114: return "GLOBAL_CREATE_CHARACTER";
    case 115: return "GLOBAL_HELLO";
    case 116: return "GLOBAL_PLAYER_STATUS";
    case 117: return "GLOBAL_ERROR";
    case 118: return "GLOBAL_LOGIN";
    case 152: return "GALAXY_MAP_INIT";
    case 163: return "CLIENT_CHAT_REQUEST";
    case 185: return "LOGOFF_REQUEST";
    case 186: return "LOGOFF_CONFIRMATION";
    default: return "OPCODE_" + std::to_string(opcode);
    }
}

std::string frame_label(std::uint16_t opcode, std::size_t size) {
    char text[80];
    std::snprintf(text, sizeof(text), "%s (0x%04x) %zu bytes", opcode_name(opcode).c_str(), opcode, size);
    return text;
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
