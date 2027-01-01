#include "scenario.h"

#include "assets/ini.h"

#include <algorithm>
#include <cctype>
#include <filesystem>
#include <fstream>
#include <sstream>

namespace testserver {
namespace {
template <std::size_t N>
bool text(const enb::Ini &ini, std::string_view section, std::string_view entry, enb::FixedText<N> &out,
          std::string &error) {
    const auto value = ini.get_string(section, entry);
    if (!out.assign(value)) {
        error = std::string(section) + "." + std::string(entry) + ": longer than " + std::to_string(N - 1) +
                " characters";
        return false;
    }
    return true;
}

std::uint8_t byte(const enb::Ini &ini, std::string_view section, std::string_view entry, int fallback = 0) {
    return static_cast<std::uint8_t>(ini.get_int(section, entry, fallback));
}

// "a,b,c,d,e": five floats; missing ones stay as they were.
void floats(const enb::Ini &ini, std::string_view section, std::string_view entry, std::array<float, 5> &out) {
    std::string value = ini.get_string(section, entry);
    std::stringstream in(value);
    std::string item;
    for (std::size_t i = 0; i < out.size() && std::getline(in, item, ','); ++i) {
        out[i] = std::stof(item);
    }
}

bool character(const enb::Ini &ini, const std::string &section, std::int32_t slot, enb::AvatarSlot &out,
               enb::CharacterTicket &ticket, std::string &error) {
    auto &c = out.character;
    c.slot = slot;
    c.id = ini.get_int(section, "Id", 0);
    if (c.id == 0) {
        error = section + ".Id: missing or 0 (a slot with id 0 is an empty slot: leave the section out)";
        return false;
    }
    c.sector = ini.get_int(section, "Sector", 0);
    c.galaxy_id = ini.get_int(section, "GalaxyId", 1);
    c.save_count = ini.get_int(section, "SaveCount", 1);
    c.account_id = ini.get_int(section, "AccountId", 1);
    c.admin_level = ini.get_int(section, "AdminLevel", 0);
    c.gm_flag = ini.get_int(section, "GMFlag", 0);
    c.level_combat = ini.get_int(section, "LevelCombat", 1);
    c.level_explore = ini.get_int(section, "LevelExplore", 1);
    c.level_trade = ini.get_int(section, "LevelTrade", 1);
    if (!text(ini, section, "SectorName", c.sector_name, error)) {
        return false;
    }
    auto &a = out.avatar;
    if (!text(ini, section, "FirstName", a.first_name, error) ||
        !text(ini, section, "LastName", a.last_name, error)) {
        return false;
    }
    a.avatar_type = ini.get_int(section, "AvatarType", 0);
    a.unknown_0c = byte(ini, section, "Unknown0C");
    a.avatar_version = byte(ini, section, "AvatarVersion", 2);
    a.race = ini.get_int(section, "Race", 0);
    a.profession = ini.get_int(section, "Profession", 0);
    a.gender = ini.get_int(section, "Gender", 0);
    a.mood_type = ini.get_int(section, "MoodType", 0);
    a.personality = byte(ini, section, "Personality");
    a.nlp = byte(ini, section, "NLP");
    a.body_type = byte(ini, section, "BodyType");
    a.pants_type = byte(ini, section, "PantsType");
    a.head_type = byte(ini, section, "HeadType");
    a.hair_num = byte(ini, section, "HairNum");
    a.ear_num = byte(ini, section, "EarNum");
    a.goggle_num = byte(ini, section, "GoggleNum");
    a.beard_num = byte(ini, section, "BeardNum");
    a.weapon_hip_num = byte(ini, section, "WeaponHipNum");
    a.weapon_unique_num = byte(ini, section, "WeaponUniqueNum");
    a.weapon_back_num = byte(ini, section, "WeaponBackNum");
    a.head_texture_num = byte(ini, section, "HeadTextureNum");
    a.tattoo_texture_num = byte(ini, section, "TattooTextureNum");
    a.tattoo_offset = ini.get_vec3(section, "TattooOffset");
    a.hair_color = ini.get_vec3(section, "HairColor");
    a.beard_color = ini.get_vec3(section, "BeardColor");
    a.eye_color = ini.get_vec3(section, "EyeColor");
    a.skin_color = ini.get_vec3(section, "SkinColor");
    a.shirt_primary_color = ini.get_vec3(section, "ShirtPrimaryColor");
    a.shirt_secondary_color = ini.get_vec3(section, "ShirtSecondaryColor");
    a.pants_primary_color = ini.get_vec3(section, "PantsPrimaryColor");
    a.pants_secondary_color = ini.get_vec3(section, "PantsSecondaryColor");
    a.shirt_primary_metal = ini.get_int(section, "ShirtPrimaryMetal", -1);
    a.shirt_secondary_metal = ini.get_int(section, "ShirtSecondaryMetal", -1);
    a.pants_primary_metal = ini.get_int(section, "PantsPrimaryMetal", -1);
    a.pants_secondary_metal = ini.get_int(section, "PantsSecondaryMetal", -1);
    a.skeleton = ini.get_string(section, "Skeleton");
    floats(ini, section, "BodyWeight", a.body_weight);
    floats(ini, section, "HeadWeight", a.head_weight);

    // Net-7's ticket (antreplay's HomeCharacter): the id with 0x40000000 set, the rest from the scenario.
    // Parse TicketCharacterId as 64-bit so unsigned 32-bit values (e.g. 0xC92F0340) do not sign-extend.
    if (ini.has_entry(section, "TicketCharacterId")) {
        const auto raw = ini.get_string(section, "TicketCharacterId");
        try {
            std::size_t idx = 0;
            ticket.character_id = std::stoll(raw, &idx, 0);
            if (idx != raw.size()) {
                error = section + ".TicketCharacterId: invalid integer '" + raw + "'";
                return false;
            }
        } catch (const std::exception &) {
            error = section + ".TicketCharacterId: invalid integer '" + raw + "'";
            return false;
        }
    } else {
        ticket.character_id = static_cast<std::int32_t>(0x40000000 | c.id);
    }
    ticket.unknown_04 = ini.get_int(section, "TicketUnknown04", 0);
    ticket.unknown_08 = ini.get_int(section, "TicketUnknown08", 0);
    ticket.unknown_0c = ini.get_int(section, "TicketUnknown0C", 0);
    ticket.unknown_18[0] = ini.get_int(section, "TicketToSector", c.sector);
    const auto digest = ini.get_string(section, "TicketDigest", "MY_Avatar_Ticket");
    for (std::size_t i = 0; i < digest.size() && i < ticket.digest.size(); ++i) {
        ticket.digest[i] = static_cast<std::uint8_t>(digest[i]);
    }
    return true;
}
std::string resolve_path(const std::string &root, const std::string &file) {
    if (root.empty() || file.empty()) {
        return file;
    }
    const std::filesystem::path p(file);
    return p.is_relative() ? (std::filesystem::path(root) / p).string() : file;
}

bool iequals(std::string_view a, std::string_view b) {
    return a.size() == b.size() && std::equal(a.begin(), a.end(), b.begin(), [](char x, char y) {
               return std::tolower(static_cast<unsigned char>(x)) == std::tolower(static_cast<unsigned char>(y));
           });
}
// [Line] (line.h): a misspelled or unclear entry would be a run on another line than the one asked for
bool line_section(const enb::Ini &ini, LineSpec &l, std::string &error) {
    const auto number = [](const std::string &v, std::uint32_t low, std::uint32_t high, std::uint32_t &out) {
        if (v.empty() || v.size() > 9 || !std::all_of(v.begin(), v.end(), [](unsigned char c) { return std::isdigit(c) != 0; })) {
            return false;
        }
        out = static_cast<std::uint32_t>(std::stoul(v));
        return out >= low && out <= high;
    };
    for (std::size_t i = 0; i < ini.entry_count("Line"); ++i) {
        const std::string name(ini.entry_name("Line", i));
        const std::string value(ini.get_string("Line", name));
        bool ok = false;
        std::uint32_t n = 0;
        if (iequals(name, "Seed")) {
            ok = number(value, 0, 999999999, n);
            l.seed = n;
        } else if (iequals(name, "Loss")) {
            ok = number(value, 0, 90, l.loss);
        } else if (iequals(name, "Double")) {
            ok = number(value, 0, 100, l.twice);
        } else if (iequals(name, "Delay")) { // MIN-MAX, or one number
            const auto dash = value.find('-');
            ok = number(value.substr(0, dash), 0, 10000, l.delay_min) &&
                 number(dash == std::string::npos ? value : value.substr(dash + 1), 0, 10000, l.delay_max);
        } else if (iequals(name, "Reorder")) {
            ok = number(value, 0, 90, l.reorder);
        } else if (iequals(name, "ReorderBy")) {
            ok = number(value, 0, 10000, l.reorder_by);
        } else if (iequals(name, "Direction")) {
            l.up = iequals(value, "both") || iequals(value, "up");
            l.down = iequals(value, "both") || iequals(value, "down");
            ok = l.up || l.down;
        } else if (iequals(name, "Handshake")) {
            ok = number(value, 0, 1, n);
            l.handshake = n == 1;
        } else if (iequals(name, "Numbers")) {
            ok = number(value, 50, 60000, l.numbers);
        } else if (iequals(name, "Length")) { // the client writes a chat line to its chat.log through 1,024 bytes
            ok = number(value, 20, 950, l.length);
        } else if (iequals(name, "Fault")) { // lose-up:N, double-up:N, lose-down:N, double-down:N
            const auto colon = value.find(':');
            const std::string what = value.substr(0, colon);
            ok = colon != std::string::npos && number(value.substr(colon + 1), 1, 1000000, n);
            l.fault_twice = iequals(what, "double-up") || iequals(what, "double-down");
            if (iequals(what, "lose-up") || iequals(what, "double-up")) {
                l.fault_up = n;
            } else if (iequals(what, "lose-down") || iequals(what, "double-down")) {
                l.fault_down = n;
            } else {
                ok = false;
            }
        } else {
            error = "Line." + name + ": not Seed, Loss, Double, Delay, Reorder, ReorderBy, Direction, Handshake, Numbers, Length or Fault";
            return false;
        }
        if (!ok) {
            error = "Line." + name + ": \"" + value + "\" is not a value of it (docs/test-server.md)";
            return false;
        }
    }
    return true;
}
} // namespace

std::optional<Scenario> load_scenario(const std::string &path, std::string &error, const std::string &root) {
    std::ifstream file(path, std::ios::binary);
    if (!file) {
        error = path + ": cannot be read";
        return std::nullopt;
    }
    std::stringstream buffer;
    buffer << file.rdbuf();
    enb::Ini ini(enb::IniNames::ascii_case_insensitive);
    if (!ini.load(buffer.str())) {
        error = path + ": no section";
        return std::nullopt;
    }
    Scenario s;
    s.name = ini.get_string("Scenario", "Name", path);
    s.account = ini.get_string("Account", "Name");
    s.password = ini.get_string("Account", "Password");
    s.ticket = ini.get_string("Account", "Ticket", s.ticket);
    // [ServerInfo]: Answer=1 makes GET /ServerInfo answer with the section's other entries as its lines, in
    // order (EnB-Next's server interface 0.1, section 3); Server and Features get a default when left out
    s.server_info_answered = ini.get_int("ServerInfo", "Answer", 0) != 0;
    if (s.server_info_answered) {
        if (!ini.has_entry("ServerInfo", "Server")) {
            s.server_info.emplace_back("Server", "EnB-TestBench-TestServer/1");
        }
        if (!ini.has_entry("ServerInfo", "Features")) {
            s.server_info.emplace_back("Features", "post-auth");
        }
        for (std::size_t i = 0; i < ini.entry_count("ServerInfo"); ++i) {
            const std::string name(ini.entry_name("ServerInfo", i));
            if (name != "Answer") {
                // the INI reader drops an entry with no value: "(empty)" stands for the empty value ("LKeyUrl=(empty)")
                auto value = ini.get_string("ServerInfo", name);
                s.panel_host_used = s.panel_host_used || value.find("@PANELHOST@") != std::string::npos;
                s.server_info.emplace_back(name, value == "(empty)" ? std::string() : std::move(value));
            }
        }
    }
    s.auth_answer = ini.get_string("AuthLogin", "Answer");
    for (auto &c : s.auth_answer) {
        c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    }
    if (!s.auth_answer.empty() && s.auth_answer != "valid_false" && s.auth_answer != "valid_false_code" && s.auth_answer != "valid_false_reason" &&
        s.auth_answer != "http500" && s.auth_answer != "no_valid" && s.auth_answer != "refuse" &&
        s.auth_answer != "hang" && s.auth_answer != "redirect302") {
        error = "AuthLogin.Answer: \"" + s.auth_answer + "\" is not valid_false, valid_false_code, valid_false_reason, http500, no_valid, refuse, hang or redirect302";
        return std::nullopt;
    }
    s.auth_code = ini.get_int("AuthLogin", "Code", s.auth_code);
    s.auth_message = ini.get_string("AuthLogin", "Message", s.auth_message);
    s.auth_reason_code = ini.get_int("AuthLogin", "ReasonCode", s.auth_reason_code);
    s.auth_reason_text = ini.get_string("AuthLogin", "ReasonText", s.auth_reason_text);
    s.auth_reason_url = ini.get_string("AuthLogin", "ReasonUrl", s.auth_reason_url);
    s.auth_location = ini.get_string("AuthLogin", "Location", s.auth_location);
    s.raw_auth_request = ini.get_int("Log", "RawAuthRequest", 0) != 0;
    s.renewal_fail_first = ini.get_int("Renewal", "FailFirst", 0);
    if (s.renewal_fail_first < 0 || s.renewal_fail_first > 1000) {
        error = "Renewal.FailFirst: " + std::to_string(s.renewal_fail_first) + " is not 0 to 1000";
        return std::nullopt;
    }
    {
        const auto marks = ini.get_string("Clock", "Marks"); // ms, comma separated, ascending
        std::size_t at = 0;
        if (!marks.empty() && marks.back() == ',') { // "1000," names a mark that is not there
            error = "Clock.Marks: \"" + marks + "\" is not milliseconds, ascending, comma separated (a trailing comma)";
            return std::nullopt;
        }
        while (at < marks.size()) {
            auto end = marks.find(',', at);
            if (end == std::string::npos) {
                end = marks.size();
            }
            auto item = marks.substr(at, end - at);
            while (!item.empty() && (item.front() == ' ' || item.front() == '\t')) {
                item.erase(item.begin());
            }
            while (!item.empty() && (item.back() == ' ' || item.back() == '\t')) {
                item.pop_back();
            }
            const bool digits = !item.empty() && item.size() <= 12 &&
                                std::all_of(item.begin(), item.end(), [](unsigned char c) { return std::isdigit(c) != 0; });
            const std::uint64_t value = digits ? std::stoull(item) : 0;
            if (!digits || (!s.clock_marks.empty() && value <= s.clock_marks.back())) {
                error = "Clock.Marks: \"" + marks + "\" is not milliseconds, ascending, comma separated";
                return std::nullopt;
            }
            s.clock_marks.push_back(value);
            at = end + 1;
        }
    }
    // [Drop] (AUTH-02): Connection=global|master|sector, Opcode=<the client's opcode, a number>, Count=<N, default 1>,
    // Reconnect=<1 default: a new connection is served; 0: refused>, How=close|silent, When=after|before
    if (ini.has_entry("Drop", "Connection") || ini.has_entry("Drop", "Opcode")) {
        auto &d = s.drop;
        d.set = true;
        d.connection = ini.get_string("Drop", "Connection");
        for (auto &c : d.connection) {
            c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
        if (d.connection != "global" && d.connection != "master" && d.connection != "sector") {
            error = "Drop.Connection: \"" + d.connection + "\" is not global, master or sector";
            return std::nullopt;
        }
        const auto opcode = ini.get_string("Drop", "Opcode");
        bool found = false;
        try {
            std::size_t idx = 0;
            const long v = std::stol(opcode, &idx, 0);
            found = idx == opcode.size() && v >= 0 && v <= 0xFFFF;
            d.opcode = static_cast<std::uint16_t>(v);
        } catch (const std::exception &) {
        }
        if (!found) {
            error = "Drop.Opcode: \"" + opcode + "\" is not an opcode number (0..65535, decimal or 0x..)";
            return std::nullopt;
        }
        d.count = ini.get_int("Drop", "Count", 1);
        if (d.count < 1) {
            error = "Drop.Count: must be 1 or more";
            return std::nullopt;
        }
        d.reconnect = ini.get_int("Drop", "Reconnect", 1) != 0;
        auto how = ini.get_string("Drop", "How", "close");
        for (auto &c : how) {
            c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
        if (how != "close" && how != "silent") {
            error = "Drop.How: \"" + how + "\" is not close or silent";
            return std::nullopt;
        }
        d.silent = how == "silent";
        auto when = ini.get_string("Drop", "When", "after");
        for (auto &c : when) {
            c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
        if (when != "after" && when != "before") {
            error = "Drop.When: \"" + when + "\" is not after or before";
            return std::nullopt;
        }
        d.before = when == "before";
    }
    // [KeyFault] and [Silent]: faults on what the client receives. A misspelled entry would be a run with no fault, so
    // only the known ones are taken
    for (std::size_t i = 0; i < ini.entry_count("KeyFault"); ++i) {
        const std::string name(ini.entry_name("KeyFault", i));
        const auto value = ini.get_string("KeyFault", name);
        std::uint64_t number = 0;
        bool ok = false;
        try {
            std::size_t idx = 0;
            number = std::stoull(value, &idx, 0);
            ok = idx == value.size() && value.front() != '-' && value.front() != '+' && number <= 0xFFFFFFFFu;
        } catch (const std::exception &) {
        }
        if (!ok) {
            error = "KeyFault." + name + ": \"" + value + "\" is not a number from 0 to 0xFFFFFFFF";
            return std::nullopt;
        }
        const auto n = static_cast<std::uint32_t>(number);
        if (iequals(name, "ModulusLength")) {
            s.key_fault.modulus_length = n;
        } else if (iequals(name, "ExponentLength")) {
            s.key_fault.exponent_length = n;
        } else if (iequals(name, "Send")) {
            s.key_fault.send = n;
        } else if (iequals(name, "Close") && n <= 1) {
            s.key_fault.close = n == 1;
        } else {
            error = "KeyFault." + name + ": not ModulusLength, ExponentLength, Send or Close=0|1";
            return std::nullopt;
        }
    }
    // [Late]: the same care; whole milliseconds only
    for (std::size_t i = 0; i < ini.entry_count("Late"); ++i) {
        const std::string name(ini.entry_name("Late", i));
        const auto value = ini.get_string("Late", name);
        std::uint32_t *out = iequals(name, "Auth")      ? &s.late.auth
                             : iequals(name, "Avatars") ? &s.late.avatars
                             : iequals(name, "Ticket")  ? &s.late.ticket
                             : iequals(name, "Master")  ? &s.late.master
                             : iequals(name, "Handoff") ? &s.late.handoff
                             : iequals(name, "Sector")  ? &s.late.sector
                                                        : nullptr;
        if (!out) {
            error = "Late." + name + ": not Auth, Avatars, Ticket, Master, Handoff or Sector";
            return std::nullopt;
        }
        const bool digits = !value.empty() && value.size() <= 6 &&
                            std::all_of(value.begin(), value.end(), [](unsigned char c) { return std::isdigit(c) != 0; });
        const unsigned long ms = digits ? std::stoul(value) : 0;
        if (ms < 1 || ms > 120000) {
            error = "Late." + name + ": \"" + value + "\" is not a whole number of milliseconds from 1 to 120000";
            return std::nullopt;
        }
        *out = static_cast<std::uint32_t>(ms);
    }
    if (!line_section(ini, s.line, error)) {
        return std::nullopt;
    }
    // the INI reader drops an empty section and an entry with no value, either of which would be a run with no fault:
    // these sections are read again from the text
    bool has_late = false;
    bool has_key_fault = false;
    bool has_silent = false;
    bool has_line = false;
    int adv_time_late_lines = 0;
    {
        const auto trim = [](const std::string &t) {
            const auto first = t.find_first_not_of(" \t\r");
            return first == std::string::npos ? std::string() : t.substr(first, t.find_last_not_of(" \t\r") - first + 1);
        };
        std::istringstream lines(buffer.str());
        std::string line;
        std::string section;
        bool in_fault = false;
        for (bool first = true; std::getline(lines, line); first = false) {
            if (first && line.starts_with("\xEF\xBB\xBF")) {
                line.erase(0, 3);
            }
            line = trim(line.substr(0, line.find(';')));
            if (line.empty()) {
                continue;
            }
            if (line.front() == '[') {
                section = trim(line.substr(1, line.find(']') - 1));
                in_fault = iequals(section, "KeyFault") || iequals(section, "Silent") || iequals(section, "Late") ||
                           iequals(section, "Line");
                has_line = has_line || iequals(section, "Line");
                has_late = has_late || iequals(section, "Late");
                has_key_fault = has_key_fault || iequals(section, "KeyFault");
                has_silent = has_silent || iequals(section, "Silent");
                continue;
            }
            adv_time_late_lines += iequals(trim(line.substr(0, line.find('='))), "AdvTimeLate");
            if (!in_fault) {
                continue;
            }
            const auto eq = line.find('=');
            const auto key = trim(line.substr(0, eq));
            if (eq == std::string::npos || key.empty() || trim(line.substr(eq + 1)).empty()) {
                error = section + ": \"" + line + "\" has no value";
                return std::nullopt;
            }
            if (iequals(section, "Silent") && !iequals(key, "Connection")) {
                error = "Silent." + key + ": not Connection";
                return std::nullopt;
            }
        }
    }
    if (has_key_fault) {
        s.key_fault.set = true;
        if (!s.key_fault.modulus_length && !s.key_fault.exponent_length && !s.key_fault.send) {
            error = "KeyFault: no ModulusLength, ExponentLength or Send";
            return std::nullopt;
        }
    }
    if (has_silent) {
        auto connection = ini.get_string("Silent", "Connection");
        s.silent_global = iequals(connection, "global");
        s.silent_master = iequals(connection, "master");
        if (!s.silent_global && !s.silent_master) {
            error = "Silent.Connection: \"" + connection + "\" is not global or master";
            return std::nullopt;
        }
    }
    if ((has_key_fault || has_silent) && (s.drop.set || (has_key_fault && has_silent))) {
        error = "[KeyFault], [Silent] and [Drop]: one fault to a scenario";
        return std::nullopt;
    }
    if (has_late) {
        s.late.set = true;
        if (!(s.late.auth || s.late.avatars || s.late.ticket || s.late.master || s.late.handoff || s.late.sector)) {
            error = "Late: no Auth, Avatars, Ticket, Master, Handoff or Sector";
            return std::nullopt;
        }
        if (has_key_fault || has_silent || s.drop.set) {
            error = "[Late] with [KeyFault], [Silent] or [Drop]: a late server or a faulty one, not both";
            return std::nullopt;
        }
    }
    if (has_line) {
        const auto &l = s.line;
        s.line.set = true;
        if (!ini.has_entry("Line", "Seed")) {
            error = "Line: no Seed";
            return std::nullopt;
        }
        if (l.delay_min > l.delay_max || (l.reorder != 0) != (l.reorder_by != 0)) {
            error = "Line: Delay is MIN-MAX, and Reorder and ReorderBy go together";
            return std::nullopt;
        }
        if (l.length && !l.numbers) {
            error = "Line: Length only with Numbers";
            return std::nullopt;
        }
        if ((l.fault_up && l.fault_down) || (l.fault_down && !l.numbers)) {
            error = "Line: one planted fault, and one of the numbered lines only with Numbers";
            return std::nullopt;
        }
        if (has_key_fault || has_silent || has_late || s.drop.set) {
            error = "[Line] with [KeyFault], [Silent], [Drop] or [Late]: a bad line or a bad server, not both";
            return std::nullopt;
        }
    }
    std::size_t info_size = 0; // the reply is at most 16 KiB (server interface 0.1, section 1)
    for (const auto &[k, v] : s.server_info) {
        info_size += k.size() + 1 + v.size() + 2;
    }
    if (info_size > 16384) {
        error = "ServerInfo: the reply would be " + std::to_string(info_size) + " bytes, over 16384";
        return std::nullopt;
    }
    s.version_status = ini.get_int("Global", "VersionStatus", 0);
    s.create_sector = ini.get_int("Create", "Sector", 0);
    s.create_sector_name = ini.get_string("Create", "SectorName");
    if (s.create_sector_name.size() >= 81) {
        error = "Create.SectorName: longer than 80 characters";
        return std::nullopt;
    }

    auto &l = s.login;
    l.ea_customer = ini.get_string("GlobalLogin", "EACustomer");
    l.ea_ticket = ini.get_string("GlobalLogin", "EATicket", "testbench");
    l.metrics_id = ini.get_string("GlobalLogin", "MetricsId");
    l.login_key = ini.get_string("GlobalLogin", "LoginKey");
    l.email = ini.get_string("GlobalLogin", "Email");
    l.alias = ini.get_string("GlobalLogin", "Alias");
    l.entitlement_expiry = ini.get_string("GlobalLogin", "EntitlementExpiry");
    l.approval_code = ini.get_string("GlobalLogin", "ApprovalCode");
    l.approval_message = ini.get_string("GlobalLogin", "ApprovalMessage");
    // 24 Sep 2002 00:00 UTC, the game's release (antreplay's stand-in): a negative or unset time crashes the
    // login screen's trial check (0x5AEBCE)
    l.create_time = ini.get_int("GlobalLogin", "CreateTime", 1032825600);
    l.referral_available = static_cast<std::int16_t>(ini.get_int("GlobalLogin", "ReferralAvailable", 0));
    l.total_referral_points = ini.get_int("GlobalLogin", "TotalReferralPoints", 0);
    l.spent_referral_points = ini.get_int("GlobalLogin", "SpentReferralPoints", 0);

    auto &g = s.galaxy;
    if (!text(ini, "Galaxy", "Name", g.name, error)) {
        return std::nullopt;
    }
    g.id = ini.get_int("Galaxy", "Id", 1);
    g.unknown_50 = static_cast<std::int16_t>(ini.get_int("Galaxy", "Port", 3801));
    g.unknown_54 = ini.get_int("Galaxy", "Players", 0);
    g.unknown_58 = ini.get_int("Galaxy", "MaxPlayers", 600);
    g.unknown_5c = static_cast<std::int16_t>(ini.get_int("Galaxy", "Unknown5C", 1));

    for (std::int32_t slot = 0; slot < static_cast<std::int32_t>(enb::avatar_list_slots); ++slot) {
        const auto section = "Slot" + std::to_string(slot);
        if (!ini.has_section(section)) {
            continue; // an empty slot is all zeros, as antreplay and Net-7 send it
        }
        if (!character(ini, section, slot, s.slots[slot], s.tickets[slot], error)) {
            return std::nullopt;
        }
        s.used[slot] = true;
    }

    const auto world_mode = ini.get_string("World", "Mode");
    s.home_world = iequals(world_mode, "home");
    const std::int32_t default_sector = s.used[0] && s.tickets[0].unknown_18[0] != 0 ? s.tickets[0].unknown_18[0] : 1070;
    s.home_sector = ini.get_int("World", "Sector", default_sector);
    s.home_sector_name = ini.get_string("World", "SectorName", "Jupiter");
    s.replay_log_format = iequals(ini.get_string("Replay", "LogFormat"), "antreplay");
    s.auto_play = ini.get_int("Replay", "AutoPlay", 0);
    s.rebase_adv_time = ini.get_int("Replay", "RebaseAdvTime", 0) != 0;
    s.shift_adv_time = ini.get_int("Replay", "ShiftAdvTime", 0) != 0;
    if (s.shift_adv_time && (s.rebase_adv_time || ini.get_string("Conversation", "File").empty())) {
        error = "Replay.ShiftAdvTime: needs a [Conversation], and no RebaseAdvTime";
        return std::nullopt;
    }
    if (adv_time_late_lines != (ini.has_entry("Replay", "AdvTimeLate") ? 1 : 0)) {
        // without a value, in another section, in a second [Replay] or twice: a run with no late update
        error = "Replay.AdvTimeLate: once, in the first [Replay], with a value";
        return std::nullopt;
    }
    if (adv_time_late_lines) {
        const std::string late(ini.get_string("Replay", "AdvTimeLate"));
        s.adv_time_late = -1;
        if (!late.empty() && late.size() <= 5 &&
            std::all_of(late.begin(), late.end(), [](unsigned char c) { return std::isdigit(c) != 0; })) {
            s.adv_time_late = std::stoi(late);
        }
        if (s.adv_time_late < 0 || s.adv_time_late > 10000) {
            error = "Replay.AdvTimeLate: \"" + late + "\" is not 0 to 10000 ms";
            return std::nullopt;
        }
        if (s.adv_time_late && (!s.rebase_adv_time || ini.get_string("Conversation", "File").empty())) {
            error = "Replay.AdvTimeLate: needs RebaseAdvTime=1 and a [Conversation]";
            return std::nullopt;
        }
    }
    s.log_datagrams = ini.get_int("Log", "Datagrams", 0) != 0;
    if (s.log_datagrams && s.line.set) {
        error = "[Line] with [Log] Datagrams=1: datagrams.log has the times of the reading; line.log has the datagrams";
        return std::nullopt;
    }
    for (std::size_t i = 0; i < ini.section_count(); ++i) {
        const auto sec = ini.section_name(i);
        if (sec.size() <= 9 || !iequals(sec.substr(0, 9), "Recording")) {
            continue;
        }
        const auto id_sv = sec.substr(9);
        if (!std::all_of(id_sv.begin(), id_sv.end(), [](unsigned char c) { return std::isdigit(c) != 0; })) {
            continue;
        }
        const int id = std::stoi(std::string(id_sv));
        const auto file = ini.get_string(sec, "File");
        if (id <= 0 || file.empty()) {
            error = std::string(sec) + ": missing File or non-positive id";
            return std::nullopt;
        }
        s.recordings.push_back(RecordingSpec{id, resolve_path(root, file)});
    }
    const auto conversation = ini.get_string("Conversation", "File");
    if (!conversation.empty()) {
        s.conversation = resolve_path(root, conversation);
        s.replay_log_format = true; // 'received NAME' / 'sent NAME': the live scenarios' steps match it
        std::string list = ini.get_string("Conversation", "Chatter");
        std::replace(list.begin(), list.end(), ',', ' ');
        std::istringstream ops(list);
        std::string op;
        while (ops >> op) {
            s.chatter.push_back(static_cast<std::uint16_t>(std::stoul(op, nullptr, 16)));
        }
        s.lookahead = ini.get_int("Conversation", "Lookahead", 8);
    }
    std::sort(s.recordings.begin(), s.recordings.end(),
              [](const RecordingSpec &a, const RecordingSpec &b) { return a.id < b.id; });
    return s;
}
} // namespace testserver
