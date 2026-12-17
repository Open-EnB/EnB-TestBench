#include "msglog.h"

#include <map>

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

namespace {
std::map<std::uint16_t, std::string> &extra_names() {
    static std::map<std::uint16_t, std::string> names;
    return names;
}
} // namespace

void set_opcode_names(const std::map<std::uint16_t, std::string> &names) {
    for (const auto &[op, name] : names) {
        extra_names()[op] = name;
    }
}

std::string opcode_name(std::uint16_t opcode) {
    if (const auto it = extra_names().find(opcode); it != extra_names().end()) {
        return it->second;
    }
    switch (opcode) {
    case 0: return "VERSION_REQUEST";
    case 1: return "VERSION_RESPONSE";
    case 2: return "LOGIN";
    case 3: return "LOGOFF";
    case 4: return "CREATE";
    case 5: return "START";
    case 6: return "START_ACK";
    case 7: return "REMOVE";
    case 8: return "SIMPLE_POSITIONAL_UDPATE";
    case 9: return "OBJECT_EFFECT";
    case 10: return "POINT_EFFECT";
    case 11: return "OBJECT_TO_OBJECT_EFFECT";
    case 14: return "OBJECT_TO_OBJECT_LINKED_EFFECT";
    case 15: return "REMOVE_EFFECT";
    case 16: return "DECAL";
    case 17: return "COLORIZATION";
    case 18: return "TURN";
    case 19: return "TILT";
    case 20: return "MOVE";
    case 23: return "REQUEST_TARGET";
    case 24: return "REQUEST_TARGETS_TARGET";
    case 25: return "SET_TARGET";
    case 26: return "DEBUG";
    case 27: return "AUX_DATA";
    case 28: return "PLAYER_VAR_AUX_DATA";
    case 29: return "MESSAGE_STRING";
    case 30: return "GROUP";
    case 31: return "TRADE";
    case 32: return "PRIORITY_MESSAGE";
    case 34: return "PUSH_MESSAGE";
    case 37: return "ITEM_BASE";
    case 38: return "CHANGE_BASE_ASSET";
    case 39: return "INVENTORY_MOVE";
    case 40: return "INVENTORY_SORT";
    case 41: return "ITEM_STATE";
    case 42: return "SET_ZBAND";
    case 43: return "SET_BBOX";
    case 44: return "ACTION";
    case 45: return "ACTION2";
    case 46: return "OPTION";
    case 47: return "INIT_RENDER_STATE";
    case 48: return "ACTIVATE_RENDER_STATE";
    case 49: return "ACTIVATE_NEXT_RENDER_STATE";
    case 50: return "DEACTIVATE_RENDER_STATE";
    case 51: return "CLIENT_CHAT";
    case 52: return "CLIENT_SET_TIME";
    case 53: return "MASTER_JOIN";
    case 54: return "CLIENT_REDIRECT";
    case 55: return "CLIENT_AVATAR";
    case 58: return "SERVER_HANDOFF";
    case 59: return "SERVER_READY";
    case 60: return "CLIENT_TYPE";
    case 62: return "ADVANCED_POSITIONAL_UPDATE";
    case 63: return "PLANET_POSITIONAL_UPDATE";
    case 64: return "CONSTANT_POSITIONAL_UPDATE";
    case 65: return "FORMATION_POSITIONAL_UPDATE";
    case 66: return "SERVER_PARAMETERS";
    case 67: return "REQUEST_TRANSFORM_CHANGE";
    case 68: return "REQUEST_TIME";
    case 70: return "COMPONENT_POSITIONAL_UPDATE";
    case 71: return "CLIENT_SHIP";
    case 74: return "CREATE_ATTACHMENT";
    case 78: return "STARBASE_REQUEST";
    case 79: return "STARBASE_SET";
    case 81: return "SKILL_STRING_RQ";
    case 82: return "LOUNGE_NPC";
    case 83: return "FIND_MEMBER";
    case 84: return "TALK_TREE";
    case 85: return "SELECT_TALK_TREE";
    case 86: return "TALK_TREE_ACTION";
    case 87: return "SKILL_UP";
    case 88: return "SKILL_ABILITY";
    case 90: return "VERB_REQUEST";
    case 92: return "VERB_UPDATE";
    case 93: return "EQUIP_USE";
    case 94: return "AVATAR_EMOTE";
    case 95: return "AVATAR_EMOTE_RESPONSE";
    case 97: return "AVATAR_DESCRIPTION";
    case 100: return "CLIENT_DAMAGE";
    case 101: return "UI_TRIGGER";
    case 102: return "OPEN_INTERFACE";
    case 106: return "CLIENT_SOUND";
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
    case 137: return "RELATIONSHIP";
    case 139: return "ATTACKER_UPDATES";
    case 146: return "CAMERA_CONTROL";
    case 147: return "JOB_LIST";
    case 148: return "JOB_DESCRIPTION";
    case 149: return "JOB_DELETE";
    case 150: return "JOB_ACCEPT_REPLY";
    case 151: return "GALAXY_MAP";
    case 152: return "GALAXY_MAP_INIT";
    case 153: return "NAVIGATION";
    case 155: return "WARP";
    case 156: return "WARP_INDEX";
    case 157:
    case 158: return "STARBASE_AVATAR_CHANGE";
    case 159:
    case 160: return "STARBASE_ROOM_CHANGE";
    case 161: return "TRIGGER_EMOTE";
    case 162: return "NOTIFY_EMOTE";
    case 163: return "CLIENT_CHAT_REQUEST";
    case 164: return "CLIENT_CHAT_LIST";
    case 165: return "CLIENT_CHAT_EVENT";
    case 166: return "CLIENT_CHAT_ERROR";
    case 178: return "NAME_DECAL";
    case 180: return "SUBPARTS";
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

std::string MessageLog::label(std::uint16_t opcode, std::size_t size) const {
    if (!antreplay_format_) {
        return frame_label(opcode, size);
    }
    char text[80];
    std::snprintf(text, sizeof(text), "%s 0x%04x, %zu bytes", opcode_name(opcode).c_str(), opcode, size);
    return text;
}

void MessageLog::message(std::string_view connection, std::string_view dir, std::string_view what,
                         std::span<const std::uint8_t> bytes) {
    if (antreplay_format_) {
        const auto t = static_cast<unsigned long long>(clock_.now_ms());
        const auto n = static_cast<unsigned long long>(++count_);
        if (dir == "--") {
            if (connection.empty()) {
                std::fprintf(file_, "t=%llu #%llu %.*s", t, n, static_cast<int>(what.size()), what.data());
            } else {
                std::fprintf(file_, "t=%llu #%llu %.*s: %.*s", t, n, static_cast<int>(connection.size()),
                             connection.data(), static_cast<int>(what.size()), what.data());
            }
        } else {
            const char *verb = dir == "->" ? "sent" : "received";
            std::fprintf(file_, "t=%llu #%llu %.*s: %s %.*s", t, n, static_cast<int>(connection.size()),
                         connection.data(), verb, static_cast<int>(what.size()), what.data());
        }
    } else {
        std::fprintf(file_, "t=%llu #%llu %.*s %.*s %.*s", static_cast<unsigned long long>(clock_.now_ms()),
                     static_cast<unsigned long long>(++count_), static_cast<int>(connection.size()), connection.data(),
                     static_cast<int>(dir.size()), dir.data(), static_cast<int>(what.size()), what.data());
    }
    if (!bytes.empty()) {
        const auto text = hex(bytes);
        std::fprintf(file_, " | %s", text.c_str());
    }
    std::fputc('\n', file_);
    std::fflush(file_);
}
} // namespace testserver
