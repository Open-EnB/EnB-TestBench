#include "conversation.h"

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <fstream>
#include <sstream>

namespace testserver {
namespace {
int nibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

bool parse_hex(const std::string &text, std::vector<std::uint8_t> &out) {
    if (text == "-") { // an empty payload
        return true;
    }
    if (text.size() % 2) {
        return false;
    }
    out.reserve(text.size() / 2);
    for (std::size_t i = 0; i < text.size(); i += 2) {
        const int hi = nibble(text[i]);
        const int lo = nibble(text[i + 1]);
        if (hi < 0 || lo < 0) {
            return false;
        }
        out.push_back(static_cast<std::uint8_t>(hi << 4 | lo));
    }
    return true;
}

std::string differ_note(std::span<const std::uint8_t> got, const std::vector<std::uint8_t> &want) {
    if (got.size() != want.size()) {
        return std::to_string(got.size()) + " bytes, the recording's " + std::to_string(want.size());
    }
    std::size_t n = 0;
    std::size_t first = 0;
    for (std::size_t i = 0; i < got.size(); ++i) {
        if (got[i] != want[i]) {
            if (n++ == 0) {
                first = i;
            }
        }
    }
    return std::to_string(n) + " of " + std::to_string(got.size()) + " bytes differ from the recording's, the first at " +
           std::to_string(first);
}
} // namespace

bool ConversationScript::load(const std::string &path, std::string &error) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        error = path + ": cannot be read";
        return false;
    }
    std::stringstream buffer;
    buffer << in.rdbuf();
    return load_text(buffer.str(), error, path);
}

bool ConversationScript::load_text(const std::string &text, std::string &error, const std::string &where) {
    sessions_.clear();
    global_.reset();
    names_.clear();
    built_ = false;
    std::istringstream in(text);
    std::string line;
    int number = 0;
    bool format = false;
    ConvSession *current = nullptr;
    while (std::getline(in, line)) {
        ++number;
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        const std::string at = where + ":" + std::to_string(number) + ": ";
        if (line.rfind("# clock ", 0) == 0) { // the server's clock at MS 0 of the session it stands in
            std::istringstream words(line.substr(8));
            std::string label;
            std::string value;
            std::string more;
            words >> label >> value >> more;
            if (!current || current->label != label || current->clock || !more.empty() || value.empty() ||
                value.size() > 10 || value.find_first_not_of("0123456789") != std::string::npos ||
                std::stoull(value) > 0xFFFFFFFFull) {
                error = at + "# clock LABEL VALUE: once in a session, with its label and a time in ms";
                return false;
            }
            current->clock = static_cast<std::uint32_t>(std::stoull(value));
            continue;
        }
        if (line.empty() || line[0] == '#') {
            continue;
        }
        std::istringstream words(line);
        std::string head;
        words >> head;
        if (head == "conv") {
            int version = 0;
            words >> version;
            if (version != 1) {
                error = at + "conv " + std::to_string(version) + ": this server reads format 1";
                return false;
            }
            format = true;
        } else if (head == "source") {
            continue;
        } else if (head == "chatter") { // more client opcodes that trigger nothing, for this recording
            std::string op;
            while (words >> op) {
                chatter_.insert(static_cast<std::uint16_t>(std::stoul(op, nullptr, 16)));
            }
        } else if (head == "lookahead") {
            words >> lookahead_;
        } else if (head == "session") {
            ConvSession s;
            words >> s.label >> s.sector;
            if (s.label == "global") {
                if (global_) {
                    error = at + "a second 'session global'";
                    return false;
                }
                global_ = std::move(s);
                current = &*global_;
            } else {
                sessions_.push_back(std::move(s));
                current = &sessions_.back();
            }
        } else if (!head.empty() && std::isdigit(static_cast<unsigned char>(head[0]))) {
            ConvMessage m;
            std::string dir;
            std::string op;
            std::string data;
            words >> dir >> op >> m.name >> data;
            m.time_ms = std::stoull(head);
            if (dir != "c>s" && dir != "s>c") {
                error = at + "the direction is c>s or s>c, not '" + dir + "'";
                return false;
            }
            m.to_client = dir == "s>c";
            m.opcode = static_cast<std::uint16_t>(std::stoul(op, nullptr, 16));
            if (m.name.empty() || !parse_hex(data, m.payload)) {
                error = at + "a message is MS DIR 0xOPCODE NAME HEX ('-' for no payload)";
                return false;
            }
            if (!current) {
                error = at + "a message before the first 'session' line";
                return false;
            }
            names_.emplace(m.opcode, m.name);
            current->messages.push_back(std::move(m));
        } else {
            error = at + "unknown line '" + head + "'";
            return false;
        }
    }
    if (!format) {
        error = where + ": no 'conv 1' line";
        return false;
    }
    if (sessions_.empty() && !global_) {
        error = where + ": no session";
        return false;
    }
    for (const auto *session : [&] {
             std::vector<const ConvSession *> all;
             for (const auto &x : sessions_) all.push_back(&x);
             if (global_) all.push_back(&*global_);
             return all;
         }()) {
        if (session->messages.empty()) { // nothing to match or send; its trigger 0 would have no message
            error = where + ": session " + session->label + " has no message";
            return false;
        }
    }
    session_ = static_cast<std::size_t>(-1);
    return true;
}

void ConversationScript::make_global_script(ConversationScript &out) const {
    out = ConversationScript{};
    if (global_) {
        out.sessions_.push_back(*global_);
        out.names_ = names_;
        out.lookahead_ = lookahead_;
    }
}

bool ConversationScript::is_chatter(std::uint16_t opcode) const { return chatter_.contains(opcode); }

bool ConversationScript::is_scripted(std::uint16_t opcode) {
    return opcode == conv_op::request_time || opcode == conv_op::logoff_request;
}

std::string ConversationScript::shift_fault() const {
    constexpr std::int32_t clock_slack_ms = 1000; // EnB-Server's step clock is up to 100 ms behind
    for (const auto &session : sessions_) {
        const std::string at = "session " + session.label;
        if (!session.clock) {
            return at + " has no '# clock' line";
        }
        const ConvMessage *time = nullptr;
        bool entry = true; // still among what followed the LOGIN by itself
        for (const auto &m : session.messages) {
            if (!m.to_client) {
                entry = entry && (m.opcode == conv_op::login || is_chatter(m.opcode) || is_scripted(m.opcode));
                continue;
            }
            if (m.opcode == conv_op::start) {
                entry = false;
            }
            if (entry && !time && m.opcode == conv_op::set_client_time) {
                time = &m;
            }
            if (m.opcode == conv_op::advanced_positional_update && m.payload.size() < 10) {
                return at + " has an ADVANCED_POSITIONAL_UPDATE without a TimeStamp";
            }
        }
        if (!time || time->payload.size() < 8) {
            return at + " has no CLIENT_SET_TIME between LOGIN and START";
        }
        const auto &p = time->payload;
        const auto said = static_cast<std::uint32_t>(p[4]) | static_cast<std::uint32_t>(p[5]) << 8 |
                          static_cast<std::uint32_t>(p[6]) << 16 | static_cast<std::uint32_t>(p[7]) << 24;
        const auto off = static_cast<std::int32_t>(*session.clock + static_cast<std::uint32_t>(time->time_ms) - said);
        if (off > clock_slack_ms || off < -clock_slack_ms) {
            return at + ": its '# clock' is " + std::to_string(off) + " ms from its CLIENT_SET_TIME";
        }
    }
    return "";
}

void ConversationScript::build_triggers() {
    triggers_.assign(sessions_.size(), {});
    first_time_.assign(sessions_.size(), static_cast<std::size_t>(-1));
    for (std::size_t s = 0; s < sessions_.size(); ++s) {
        auto &list = triggers_[s];
        list.push_back(Trigger{}); // [0]: the LOGIN, or the session's start when the recording has none
        bool login_seen = false;
        for (std::size_t i = 0; i < sessions_[s].messages.size(); ++i) {
            const auto &m = sessions_[s].messages[i];
            if (!m.to_client) {
                if (m.opcode == conv_op::login && !login_seen && list.size() == 1) {
                    login_seen = true;
                    list[0].index = i;
                } else if (!is_chatter(m.opcode) && !is_scripted(m.opcode) && m.opcode != conv_op::login) {
                    list.push_back(Trigger{i, {}, false});
                }
                continue;
            }
            if (m.opcode == conv_op::set_client_time && first_time_[s] == static_cast<std::size_t>(-1)) {
                first_time_[s] = i;
            }
            list.back().replies.push_back(i);
        }
    }
    built_ = true;
}

std::size_t ConversationScript::trigger_count(std::size_t session) const {
    return session < triggers_.size() ? triggers_[session].size() - 1 : 0;
}

std::size_t ConversationScript::triggers_left() const {
    if (session_ >= triggers_.size()) {
        return 0;
    }
    std::size_t n = 0;
    for (std::size_t t = next_; t < triggers_[session_].size(); ++t) {
        n += !triggers_[session_][t].consumed;
    }
    return n;
}

ConversationScript::Outcome ConversationScript::begin_session(std::span<const std::uint8_t> payload) {
    if (!built_) {
        build_triggers();
    }
    Outcome out;
    if (session_ + 1 >= sessions_.size()) {
        out.kind = Outcome::Kind::no_session;
        return out;
    }
    ++session_;
    next_ = 1;
    last_.reset();
    last_payload_.clear();
    server_clock_.reset();
    return take(session_, 0, payload);
}

ConversationScript::Outcome ConversationScript::take(std::size_t session, std::size_t t,
                                                     std::span<const std::uint8_t> payload) {
    Outcome out;
    out.kind = Outcome::Kind::matched;
    out.trigger = t;
    auto &list = triggers_[session];
    const auto &messages = sessions_[session].messages;
    for (std::size_t k = std::max<std::size_t>(next_, 1); k < t; ++k) {
        if (!list[k].consumed) {
            ++out.skipped;
            out.skipped_names.push_back(messages[list[k].index].name);
            list[k].consumed = true;
        }
    }
    auto &trigger = list[t];
    trigger.consumed = true;
    if (messages.empty()) { // load_text refuses such a session; a script built otherwise answers nothing
        return out;
    }
    if (t >= next_) {
        next_ = t + 1;
    }
    last_ = t;
    last_payload_.assign(payload.begin(), payload.end());
    const auto &recorded = messages[trigger.index];
    const bool has_login = t != 0 || (!messages.empty() && !messages[trigger.index].to_client &&
                                      messages[trigger.index].opcode == conv_op::login);
    if (has_login) {
        out.payload_same = std::equal(payload.begin(), payload.end(), recorded.payload.begin(), recorded.payload.end());
        if (!out.payload_same) {
            out.payload_note = differ_note(payload, recorded.payload);
        }
    }
    std::uint64_t at = has_login ? recorded.time_ms : 0;
    // The entry (LOGIN's replies up to START) goes at once, as section 5's recorded world does: its recorded pacing
    // is Net-7's packet pump on the real clock, and on the virtual clock the client loads ahead of it (a space
    // entry read its options file under a stand-in id before CLIENT_AVATAR came). What follows START keeps its
    // delays, counted from START.
    std::optional<std::uint64_t> start_at;
    if (t == 0) {
        for (const auto i : trigger.replies) {
            if (messages[i].opcode == conv_op::start) {
                start_at = messages[i].time_ms;
                break;
            }
        }
    }
    for (const auto i : trigger.replies) {
        const auto &m = messages[i];
        Reply r;
        if (start_at) {
            r.delay_ms = m.time_ms > *start_at ? m.time_ms - *start_at : 0;
        } else {
            r.delay_ms = m.time_ms >= at ? m.time_ms - at : 0;
        }
        r.message = &m;
        if (m.opcode == conv_op::set_client_time) {
            if (i != first_time_[session]) {
                continue; // REQUEST_TIME's answers are the script's
            }
            r.echo_login_time = true;
            if (m.payload.size() >= 8) {
                server_clock_ = static_cast<std::uint32_t>(m.payload[4] | m.payload[5] << 8 | m.payload[6] << 16 |
                                                           static_cast<std::uint32_t>(m.payload[7]) << 24);
            }
        } else if (m.opcode == conv_op::logoff_confirmation) {
            continue; // LOGOFF_REQUEST's answer is the script's
        }
        out.replies.push_back(r);
    }
    return out;
}

ConversationScript::Outcome ConversationScript::on_client(std::uint16_t opcode, std::span<const std::uint8_t> payload) {
    Outcome out;
    if (session_ >= sessions_.size()) {
        out.kind = Outcome::Kind::no_session;
        return out;
    }
    if (is_scripted(opcode)) {
        out.kind = Outcome::Kind::scripted;
        return out;
    }
    if (is_chatter(opcode)) {
        out.kind = Outcome::Kind::chatter;
        return out;
    }
    const auto &list = triggers_[session_];
    const auto &messages = sessions_[session_].messages;
    const auto op_of = [&](std::size_t t) { return messages[list[t].index].opcode; };
    if (next_ < list.size() && op_of(next_) == opcode) {
        return take(session_, next_, payload);
    }
    // the same request again (a click repeated until its answer came): the recording answered it once
    if (last_ && *last_ != 0 && op_of(*last_) == opcode &&
        std::equal(payload.begin(), payload.end(), last_payload_.begin(), last_payload_.end())) {
        out.kind = Outcome::Kind::repeat;
        out.trigger = *last_;
        return out;
    }
    // a recorded request the client did not make this time (a repeat in the recording): pass over it, within the
    // look-ahead; the candidate whose payload is the client's wins, else the first of the opcode
    std::optional<std::size_t> found;
    const auto end = std::min(list.size(), next_ + 1 + lookahead_);
    for (std::size_t t = next_ + 1; t < end; ++t) {
        if (op_of(t) != opcode) {
            continue;
        }
        const auto &p = messages[list[t].index].payload;
        if (std::equal(payload.begin(), payload.end(), p.begin(), p.end())) {
            found = t;
            break;
        }
        if (!found) {
            found = t;
        }
    }
    if (found) {
        return take(session_, *found, payload);
    }
    out.kind = Outcome::Kind::unexpected;
    return out;
}
} // namespace testserver
