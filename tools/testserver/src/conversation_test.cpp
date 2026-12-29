// The recorded conversation's script (conversation.cpp) without sockets: the trigger groups, the matching, the
// passes and repeats, the scripted opcodes and the first CLIENT_SET_TIME. Exit 0 when every check holds
// (tools/test_testserver.py runs it when it is built).
#include "conv_secrets.h"
#include "conversation.h"
#include "galaxy_patch.h"
#include "packets/packet_codec.h"
#include "packets/session_packets.h"
#include "playback.h"

#include <algorithm>
#include <cstdio>
#include <string>
#include <utility>
#include <vector>

using testserver::ConversationScript;
using testserver::shifted_stamp;
using Kind = ConversationScript::Outcome::Kind;

namespace {
int failures = 0;

void check(bool ok, const std::string &what) {
    if (!ok) {
        ++failures;
        std::printf("FAIL: %s\n", what.c_str());
    }
}

std::vector<std::uint8_t> bytes(std::initializer_list<int> v) {
    std::vector<std::uint8_t> out;
    for (int b : v) {
        out.push_back(static_cast<std::uint8_t>(b));
    }
    return out;
}

// One station session: LOGIN, the entry (a CLIENT_SET_TIME, CREATE, START), START_ACK, two SELECT_TALK_TREE (the
// second a repeat of the click in the recording), a time request answered by Net-7, a room change, the log-off.
const char *kText = R"(conv 1
source test
session proxy#1 10701
0 c>s 0x0002 LOGIN 0102
10 s>c 0x0034 CLIENT_SET_TIME 00000000e8030000e8030000
12 s>c 0x0004 CREATE 01
40 s>c 0x0005 START -
45 s>c 0x001d MESSAGE_STRING 00
50 c>s 0x009d STARBASE_AVATAR_CHANGE 00
60 c>s 0x0006 START_ACK -
70 s>c 0x00a5 CLIENT_CHAT_EVENT 02
1000 c>s 0x0055 SELECT_TALK_TREE 01
1030 s>c 0x0054 TALK_TREE 0a
1100 c>s 0x0055 SELECT_TALK_TREE 01
1130 s>c 0x0054 TALK_TREE 0b
1200 c>s 0x0044 REQUEST_TIME 00000000
1201 s>c 0x0034 CLIENT_SET_TIME 00000000f0030000f0030000
1300 c>s 0x009f STARBASE_ROOM_CHANGE 01
1400 c>s 0x00b9 LOGOFF_REQUEST -
1401 s>c 0x00ba LOGOFF_CONFIRMATION -
)";
} // namespace

std::string text_at(const std::vector<std::uint8_t> &p, std::size_t at, std::size_t n) {
    return std::string(p.begin() + static_cast<std::ptrdiff_t>(at), p.begin() + static_cast<std::ptrdiff_t>(at + n));
}

enb::GlobalLoginPacket login_packet(bool star) {
    enb::GlobalLoginPacket l;
    l.ea_customer = "customer";
    l.ea_ticket = star ? std::string(24, '*') : "real-ticket-value";
    l.metrics_id = "metrics";
    l.login_key = star ? std::string(20, '*') : "real-login-key";
    l.email = star ? std::string(30, '*') : "someone@real.example";
    l.alias = "alias";
    l.create_time = 5;
    return l;
}

// the three messages' masked fields are replaced, the others (and unmasked ones) never touched
void secrets_checks() {
    using testserver::unmask_secrets;
    const auto op = [](enb::PacketOpcode o) { return static_cast<std::uint16_t>(o); };
    {
        auto p = enb::encode_payload(login_packet(true)).value.value();
        const auto before = p;
        const auto notes = unmask_secrets(op(enb::PacketOpcode::global_login), p, "testbench-1");
        check(p.size() == before.size(), "GLOBAL_LOGIN: same length");
        check(notes.size() == 3 && notes[0] == "masked ticket in GLOBAL_LOGIN replaced (24 bytes)" &&
                  notes[1] == "masked lkey in GLOBAL_LOGIN replaced (20 bytes)" &&
                  notes[2] == "masked e-mail in GLOBAL_LOGIN replaced (30 bytes)",
              "GLOBAL_LOGIN: one note per field");
        const auto d = enb::decode_payload<enb::GlobalLoginPacket>(p);
        check(d.value.has_value(), "GLOBAL_LOGIN: still decodes");
        if (d.value) {
            check(d.value->ea_ticket == "testbench-1", "GLOBAL_LOGIN: the scenario's ticket, NUL-padded to the field: " + d.value->ea_ticket);
            check(d.value->login_key == testserver::kMaskedLoginKey, "GLOBAL_LOGIN: the test lkey");
            check(d.value->email == testserver::kMaskedEmail, "GLOBAL_LOGIN: the test e-mail");
            check(d.value->ea_customer == "customer" && d.value->metrics_id == "metrics" && d.value->alias == "alias" &&
                      d.value->create_time == 5,
                  "GLOBAL_LOGIN: the other fields kept");
        }
        check(std::count(p.begin(), p.end(), '*') == 0, "GLOBAL_LOGIN: no '*' left");
        const auto again = p;
        check(unmask_secrets(op(enb::PacketOpcode::global_login), p, "testbench-1").empty() && p == again,
              "GLOBAL_LOGIN: substituted twice changes nothing");
        // a short ticket field is truncated
        auto l = login_packet(true);
        l.ea_ticket = "****";
        auto q = enb::encode_payload(l).value.value();
        (void)unmask_secrets(op(enb::PacketOpcode::global_login), q, "testbench-1");
        const auto dq = enb::decode_payload<enb::GlobalLoginPacket>(q);
        check(dq.value && dq.value->ea_ticket == "test", "GLOBAL_LOGIN: a 4-byte ticket is truncated");
    }
    {
        auto p = enb::encode_payload(login_packet(false)).value.value();
        const auto before = p;
        check(unmask_secrets(op(enb::PacketOpcode::global_login), p, "testbench-1").empty() && p == before,
              "GLOBAL_LOGIN unmasked: untouched");
        auto l = login_packet(false);
        l.email = "a*b**c"; // a '*' among real bytes is not a masked field
        l.login_key = "*****real"; 
        auto q = enb::encode_payload(l).value.value();
        const auto qb = q;
        check(unmask_secrets(op(enb::PacketOpcode::global_login), q, "testbench-1").empty() && q == qb,
              "GLOBAL_LOGIN: '*' mixed with other bytes: untouched");
        auto m = login_packet(true);
        m.login_key = "real-key"; // only the other two masked
        auto r = enb::encode_payload(m).value.value();
        const auto notes = unmask_secrets(op(enb::PacketOpcode::global_login), r, "tb");
        const auto d = enb::decode_payload<enb::GlobalLoginPacket>(r);
        check(notes.size() == 2 && d.value && d.value->login_key == "real-key" && d.value->ea_ticket == "tb",
              "GLOBAL_LOGIN: only the masked fields change");
    }
    {
        // truncated and malformed GLOBAL_LOGIN: unchanged, no out-of-bounds read (a bad decode stops the walk)
        const auto full = enb::encode_payload(login_packet(true)).value.value();
        const auto opl = op(enb::PacketOpcode::global_login);
        // every cut: inside each counted string's length prefix (and body), and right after the e-mail
        bool all_same = true;
        for (std::size_t n = 0; n < full.size(); ++n) {
            std::vector<std::uint8_t> cut(full.begin(), full.begin() + static_cast<std::ptrdiff_t>(n));
            const auto cb = cut;
            if (!unmask_secrets(opl, cut, "testbench-1").empty() || cut != cb) {
                all_same = false;
                check(false, "GLOBAL_LOGIN cut at " + std::to_string(n) + " bytes: changed");
            }
        }
        check(all_same, "GLOBAL_LOGIN: every truncation (inside each length prefix, each body) is untouched");
        // a payload ending right after the e-mail (alias and the rest missing), the e-mail masked
        const std::size_t email_end = 2 + 8 + 2 + 24 + 8 + 2 + 7 + 2 + 20 + 2 + 30;
        std::vector<std::uint8_t> after_email(full.begin(), full.begin() + static_cast<std::ptrdiff_t>(email_end));
        check(after_email.size() == email_end && text_at(after_email, email_end - 30, 30) == std::string(30, '*'),
              "GLOBAL_LOGIN: the fixture's e-mail ends at " + std::to_string(email_end));
        const auto ab = after_email;
        check(unmask_secrets(opl, after_email, "testbench-1").empty() && after_email == ab,
              "GLOBAL_LOGIN ending right after the e-mail: untouched");
        // a length running past the end: each counted string in turn
        const std::size_t prefixes[] = {0, 2 + 8, 2 + 8 + 2 + 24 + 8, 2 + 8 + 2 + 24 + 8 + 2 + 7,
                                        2 + 8 + 2 + 24 + 8 + 2 + 7 + 2 + 20};
        for (const std::size_t at : prefixes) {
            auto bad = full;
            bad[at] = 0xFF;
            bad[at + 1] = 0xFF;
            const auto bb = bad;
            check(unmask_secrets(opl, bad, "testbench-1").empty() && bad == bb,
                  "GLOBAL_LOGIN: length past the end at " + std::to_string(at) + ": untouched");
        }
        // a zero-length field is never a masked one
        auto z = login_packet(false);
        z.ea_ticket.clear();
        z.login_key.clear();
        z.email.clear();
        auto zp = enb::encode_payload(z).value.value();
        const auto zb = zp;
        check(unmask_secrets(opl, zp, "testbench-1").empty() && zp == zb, "GLOBAL_LOGIN: zero-length fields untouched");
        auto zm = login_packet(true);
        zm.ea_ticket.clear(); // only the empty one is skipped; the others are still masked
        auto zmp = enb::encode_payload(zm).value.value();
        const auto zn = unmask_secrets(opl, zmp, "testbench-1");
        check(zn.size() == 2 && zn[0] == "masked lkey in GLOBAL_LOGIN replaced (20 bytes)", "GLOBAL_LOGIN: an empty ticket is skipped alone");
        // the empty payload and a payload of one byte
        std::vector<std::uint8_t> none, one{0x2A};
        check(unmask_secrets(opl, none, "t").empty() && none.empty() && unmask_secrets(opl, one, "t").empty() &&
                  one.size() == 1 && one[0] == 0x2A,
              "GLOBAL_LOGIN: empty and one-byte payloads untouched");
    }
    {
        enb::GlobalTicketPacket t;
        t.ticket.character_id = 0x40000001;
        t.ticket.digest.fill('*');
        auto p = enb::encode_payload(t).value.value();
        check(p.size() == 68, "GLOBAL_TICKET: 68 bytes: " + std::to_string(p.size()));
        const auto notes = unmask_secrets(op(enb::PacketOpcode::global_ticket), p, "testbench-1");
        check(notes.size() == 1 && notes[0] == "masked ticket in GLOBAL_TICKET replaced (20 bytes)", "GLOBAL_TICKET: the note");
        check(text_at(p, 48, 20) == testserver::kMaskedJoinTicket, "GLOBAL_TICKET: the join ticket at 4 + 44");
        const auto d = enb::decode_payload<enb::GlobalTicketPacket>(p);
        check(d.value && d.value->ticket.character_id == 0x40000001 && d.value->status == 0, "GLOBAL_TICKET: the rest kept");
        enb::GlobalTicketPacket u = t;
        for (std::size_t i = 0; i < u.ticket.digest.size(); ++i) u.ticket.digest[i] = static_cast<std::uint8_t>(i + 1);
        auto q = enb::encode_payload(u).value.value();
        const auto qb = q;
        check(unmask_secrets(op(enb::PacketOpcode::global_ticket), q, "x").empty() && q == qb, "GLOBAL_TICKET unmasked: untouched");
        u.ticket.digest.fill('*');
        u.ticket.digest[19] = 7; // one real byte
        q = enb::encode_payload(u).value.value();
        const auto q2 = q;
        check(unmask_secrets(op(enb::PacketOpcode::global_ticket), q, "x").empty() && q == q2,
              "GLOBAL_TICKET: 19 of 20 masked: untouched");
        std::vector<std::uint8_t> zero(68, 0);
        const auto z = zero;
        check(unmask_secrets(op(enb::PacketOpcode::global_ticket), zero, "x").empty() && zero == z,
              "GLOBAL_TICKET: a zero digest (an error status) is untouched");
    }
    {
        enb::ServerHandoffPacket h;
        h.ticket.character_id = 0x40000001;
        h.ticket.digest.fill('*');
        h.source_sector = "Sol";
        h.name = "Earth";
        auto p = enb::encode_payload(h).value.value();
        const auto notes = unmask_secrets(op(enb::PacketOpcode::server_handoff), p, "testbench-1");
        check(notes.size() == 1 && notes[0] == "masked ticket in SERVER_HANDOFF replaced (20 bytes)", "SERVER_HANDOFF: the note");
        check(text_at(p, 44, 20) == testserver::kMaskedJoinTicket, "SERVER_HANDOFF: the join ticket at 44");
        const auto d = enb::decode_payload<enb::ServerHandoffPacket>(p);
        check(d.value && d.value->source_sector == "Sol" && d.value->name == "Earth", "SERVER_HANDOFF: the names kept");
        h.ticket.digest.fill(0x41);
        auto q = enb::encode_payload(h).value.value();
        const auto qb = q;
        check(unmask_secrets(op(enb::PacketOpcode::server_handoff), q, "x").empty() && q == qb, "SERVER_HANDOFF unmasked: untouched");
    }
    {
        std::vector<std::uint8_t> other(80, '*');
        const auto o = other;
        check(unmask_secrets(0x0054, other, "x").empty() && other == o, "another opcode: untouched");
    }
}

// every server message of 0x76, 0x6F, 0x3A in the given conversation files stays byte for byte (the store's, read-only)
void stored_checks(int argc, char **argv) {
    std::size_t files = 0, checked = 0;
    for (int i = 1; i < argc; ++i) {
        ConversationScript s;
        std::string error;
        if (!s.load(argv[i], error)) {
            check(false, std::string(argv[i]) + ": " + error);
            continue;
        }
        ++files;
        ConversationScript g;
        s.make_global_script(g);
        for (const ConversationScript *c : {&s, &g}) {
            for (const auto &session : c->sessions()) {
                for (const auto &m : session.messages) {
                    if (!m.to_client) continue;
                    if (m.opcode != 0x76 && m.opcode != 0x6F && m.opcode != 0x3A) continue;
                    auto p = m.payload;
                    const auto notes = testserver::unmask_secrets(m.opcode, p, "testbench-1");
                    check(notes.empty() && p == m.payload, std::string(argv[i]) + ": " + m.name + " replays as recorded");
                    ++checked;
                }
            }
        }
    }
    if (argc > 1) std::printf("stored conversations: %zu files, %zu secret-bearing messages unchanged\n", files, checked);
}

int main(int argc, char **argv) {
    secrets_checks();
    stored_checks(argc, argv);
    std::string error;
    {
        ConversationScript s;
        check(s.load_text(kText, error), "the file loads: " + error);
        check(s.names().at(0x54) == "TALK_TREE", "names come from the file");
        auto login = s.begin_session(bytes({1, 2}));
        check(login.kind == Kind::matched && login.trigger == 0, "LOGIN begins the session");
        check(login.payload_same, "LOGIN's payload is the recorded one");
        check(login.replies.size() == 4, "the entry: CLIENT_SET_TIME, CREATE, START and a message after it (" + std::to_string(login.replies.size()) + ")");
        check(login.replies[0].echo_login_time && login.replies[0].delay_ms == 0, "the first CLIENT_SET_TIME echoes LOGIN's time");
        check(login.replies[3].delay_ms == 5, "after START: its delay from START");
        check(s.recorded_server_clock() == 1000u, "the recorded server clock comes from it");
        check(login.replies[1].delay_ms == 0 && login.replies[2].delay_ms == 0, "the entry up to START at once");
        check(s.trigger_count(0) == 4, "START_ACK, two SELECT_TALK_TREE, a room change: 4 triggers");

        check(s.on_client(0x9d, bytes({0})).kind == Kind::chatter, "STARBASE_AVATAR_CHANGE is chatter");
        auto ack = s.on_client(0x06, {});
        check(ack.kind == Kind::matched && ack.trigger == 1 && ack.replies.size() == 1 && ack.replies[0].delay_ms == 10,
              "START_ACK releases the chat event 10 ms after it");
        auto talk = s.on_client(0x55, bytes({1}));
        check(talk.kind == Kind::matched && talk.trigger == 2 && talk.replies.size() == 1, "the first SELECT_TALK_TREE");
        check(s.on_client(0x44, bytes({0, 0, 0, 0})).kind == Kind::scripted, "REQUEST_TIME is the script's");
        // the client did not repeat its click this time: the room change passes over the recorded repeat
        auto room = s.on_client(0x9f, bytes({1}));
        check(room.kind == Kind::matched && room.trigger == 4 && room.skipped == 1 && room.skipped_names[0] == "SELECT_TALK_TREE",
              "a recorded repeat the client did not make is passed over");
        check(room.replies.empty(), "nothing answered the room change; the recorded time answer is dropped");
        check(s.on_client(0xb9, {}).kind == Kind::scripted, "LOGOFF_REQUEST is the script's");
        check(s.on_client(0x55, bytes({7})).kind == Kind::unexpected, "a request after the recording's end");
        check(s.begin_session({}).kind == Kind::no_session, "no second session");
    }
    {
        ConversationScript s;
        check(s.load_text(kText, error), "loads again");
        s.begin_session(bytes({1, 3}));
        s.on_client(0x06, {});
        s.on_client(0x55, bytes({1}));
        auto again = s.on_client(0x55, bytes({1}));
        check(again.kind == Kind::matched && again.trigger == 3 && again.replies[0].message->payload == bytes({0x0b}),
              "a repeat the recording has too is matched to it");
        auto third = s.on_client(0x55, bytes({1}));
        check(third.kind == Kind::repeat && third.trigger == 3, "one more than the recording is a repeat");
        auto diff = s.on_client(0x9f, bytes({2}));
        check(diff.kind == Kind::matched && !diff.payload_same && diff.payload_note.find("1 of 1 bytes differ") == 0,
              "a payload unlike the recording's is matched and noted: " + diff.payload_note);
    }
    {
        // the login connections' session (character creation): its own script, matched as the sector's
        const char *text = "conv 1\nsession global 0\n0 c>s 0x0000 VERSION_REQUEST 01\n1 s>c 0x0001 VERSION_RESPONSE 00\n"
                           "5 c>s 0x0072 GLOBAL_CREATE_CHARACTER 0a\n6 s>c 0x0075 GLOBAL_ERROR 08\n"
                           "9 c>s 0x0072 GLOBAL_CREATE_CHARACTER 0b\n10 s>c 0x0070 GLOBAL_AVATAR_LIST 00\n"
                           "session proxy#1 10701\n0 c>s 0x0002 LOGIN 01\n1 s>c 0x0005 START -\n";
        ConversationScript s;
        check(s.load_text(text, error), "a file with a global session loads: " + error);
        check(s.has_global() && s.sessions().size() == 1, "the global session is not a sector session");
        ConversationScript g;
        s.make_global_script(g);
        check(g.begin_session({}).replies.empty(), "the global session starts with nothing to send");
        auto v = g.on_client(0x00, bytes({1}));
        check(v.kind == Kind::matched && v.replies.size() == 1 && v.replies[0].message->opcode == 0x01,
              "VERSION_REQUEST is the first global trigger");
        auto refused = g.on_client(0x72, bytes({0x0a}));
        check(refused.kind == Kind::matched && refused.replies[0].message->opcode == 0x75, "the first name: GLOBAL_ERROR");
        auto taken = g.on_client(0x72, bytes({0x0b}));
        check(taken.kind == Kind::matched && taken.trigger == 3 && taken.replies[0].message->opcode == 0x70,
              "the second name: the avatar list");
        check(!ConversationScript{}.load_text("conv 1\nsession global 0\nsession global 0\n", error),
              "a second global session is refused");
        ConversationScript none;
        check(none.load_text(kText, error) && !none.has_global(), "a sector-only file has no global session");
    }
    {
        ConversationScript s;
        check(!s.load_text("conv 1\nsession global 0\nsession a 1\n0 c>s 0x0002 LOGIN -\n", error),
              "an empty global session is refused");
        check(error.find("session global has no message") != std::string::npos, "and says which: " + error);
        check(!s.load_text("conv 1\nsession a 1\n", error), "an empty sector session is refused");
        check(!s.load_text("conv 1\nsession global 0\n", error), "a file of one empty global session is refused");
    }
    {
        // the server's clock at MS 0 of a session (EnB-Server's own recordings); any other '#' line is a comment
        const std::string head = "conv 1\n# Features a, b\nsession global 0\n# clock global 7\n0 c>s 0x0000 V 01\nsession a#1 5\n";
        const std::string tail = "0 c>s 0x0002 LOGIN 01\nsession a#2 6\n0 c>s 0x0002 LOGIN 01\n";
        ConversationScript s;
        check(s.load_text(head + "# clock a#1 4294967295\n# clocks\n" + tail, error), "clock lines load: " + error);
        check(s.sessions()[0].clock == 4294967295u && !s.sessions()[1].clock, "a session's clock is its own");
        for (const char *bad : {"# clock a#2 5\n", "# clock a#1\n", "# clock a#1 -5\n", "# clock a#1 5 6\n",
                                "# clock a#1 4294967296\n", "# clock a#1 5\n# clock a#1 5\n"}) {
            check(!s.load_text(head + bad + tail, error) && error.find("# clock LABEL VALUE") != std::string::npos,
                  std::string("refused: ") + bad);
        }
        check(!s.load_text("conv 1\n# clock a 5\n" + tail, error), "a clock before any session is refused");
    }
    {
        // [Replay] ShiftAdvTime: what it needs of a file, and which session's clock is used
        const std::string login = "0 c>s 0x0002 LOGIN 01\n";
        const std::string time = "4 s>c 0x0034 T 000000008813000088130000\n"; // the server's clock 5000
        const std::string start = "5 s>c 0x0005 START -\n";
        const std::string good = "conv 1\nsession a#1 5\n# clock a#1 4900\n" + login + time + start;
        const auto fault = [&](const std::string &text) {
            ConversationScript s;
            return s.load_text(text, error) ? s.shift_fault() : "not loaded: " + error;
        };
        const std::string wraps = "session a#2 6\n# clock a#2 4294967290\n" + login +
                                  "9 s>c 0x0034 T 000000000300000003000000\n10 s>c 0x0005 START -\n";
        check(fault(good).empty(), "a session with both clocks can be shifted: " + fault(good));
        check(fault(good + wraps).empty(), "and one whose clock wraps: " + fault(good + wraps));
        const std::string a2 = good + "session a#2 6\n";
        const std::string clocked = a2 + "# clock a#2 4999\n" + login;
        const std::pair<std::string, const char *> bad[] = {
            {a2 + login + time + start, "session a#2 has no '# clock'"},
            {clocked + start, "session a#2 has no CLIENT_SET_TIME"},
            {clocked + start + "6 s>c 0x0034 T 000000008813000088130000\n", "no CLIENT_SET_TIME"},
            {clocked + "1 c>s 0x0014 ASK 01\n" + time + start, "no CLIENT_SET_TIME"},
            {clocked + "4 s>c 0x0034 T 00000000\n" + start, "no CLIENT_SET_TIME"},
            {a2 + "# clock a#2 5997\n" + login + time + start, "is 1001 ms from"},
            {a2 + "# clock a#2 3995\n" + login + time + start, "is -1001 ms from"},
            {good + "9 s>c 0x003e ADV 000070000040e803\n", "without a TimeStamp"}};
        for (const auto &[text, want] : bad) {
            check(fault(text).find(want) != std::string::npos, std::string("cannot be shifted: ") + want + ": " + fault(text));
        }
        ConversationScript s;
        check(s.load_text(good + wraps, error), "two sessions load: " + error);
        const std::vector<std::uint8_t> payload{1};
        check(!s.session_clock(), "no session, no clock");
        s.begin_session(payload);
        check(s.session_clock() == 4900u, "the first session's clock");
        s.begin_session(payload);
        check(s.session_clock() == 4294967290u, "after a gate the second's");
        check(shifted_stamp(4850, 4900, 50, 7000, 250) == 7150, "100 ms behind stays 100 ms behind, played later");
        check(shifted_stamp(5450, 4900, 50, 7000, 20) == 7520, "500 ms ahead stays 500 ms ahead, played earlier");
        check(shifted_stamp(4294967295u, 4294967290u, 105, 3, 0) == 4294967199u, "both clocks may wrap");
    }
    {
        // the recorded avatar list's address (galaxy_patch.cpp)
        const std::uint32_t here = 0x7F00000B; // 127.0.0.11
        enb::GlobalAvatarListPacket list;
        enb::GalaxyInfo galaxy;
        (void)galaxy.name.assign("LocalDev");
        galaxy.id = 1;
        galaxy.address = 0x7F000002; // antprox's bind address, as recorded
        list.galaxies.push_back(galaxy);
        const auto scripted = enb::encode_payload(list).value.value();
        check(scripted.size() == 1958, "the scripted size: " + std::to_string(scripted.size()));
        auto p = scripted;
        check(testserver::patch_avatar_list_address(p, here).empty(), "1958 bytes: patched");
        auto decoded = enb::decode_payload<enb::GlobalAvatarListPacket>(p);
        check(decoded.value && decoded.value->galaxies[0].address == here, "the new address decodes");
        std::size_t changed = 0;
        for (std::size_t i = 0; i < p.size(); ++i) changed += p[i] != scripted[i];
        check(changed == 1, "only the address byte that differs (02 -> 0b) changes: " + std::to_string(changed));
        auto net7 = scripted; // Net-7's: its one galaxy in room for two, the second zeroed
        net7.resize(2042, 0);
        check(testserver::patch_avatar_list_address(net7, here).empty(), "2042 bytes with zero padding: patched");
        check(net7[1958 - 84 + 68] == 0x0B && net7[1958 - 84 + 71] == 0x7F, "at the first galaxy's address");
        auto junk = scripted;
        junk.resize(2042, 0);
        junk[2000] = 1;
        const auto before = junk;
        check(!testserver::patch_avatar_list_address(junk, here).empty() && junk == before,
              "trailing bytes that are not padding: refused, unchanged");
        enb::GlobalAvatarListPacket skel = list;
        (void)skel.slots[1].avatar.first_name.assign("Zanor");
        skel.slots[1].avatar.skeleton = "Skel_Terran_M";
        const auto with_skel = enb::encode_payload(skel);
        check(with_skel.value.has_value(), "a list with a skeleton name encodes");
        if (with_skel.value) {
            auto q = *with_skel.value;
            check(q.size() != scripted.size(), "the skeleton moves the galaxies: " + std::to_string(q.size()));
            check(testserver::patch_avatar_list_address(q, here).empty(), "a non-empty skeleton: patched");
            auto d = enb::decode_payload<enb::GlobalAvatarListPacket>(q);
            check(d.value && d.value->galaxies[0].address == here &&
                      d.value->slots[1].avatar.skeleton == "Skel_Terran_M",
                  "the address moved with it, the skeleton kept");
        }
        enb::GlobalAvatarListPacket remote = list;
        remote.galaxies[0].address = 0x0A000001; // 10.0.0.1
        auto r = enb::encode_payload(remote).value.value();
        const auto r0 = r;
        check(!testserver::patch_avatar_list_address(r, here).empty() && r == r0, "not a loopback: refused, unchanged");
        std::vector<std::uint8_t> nothing(100, 0);
        check(!testserver::patch_avatar_list_address(nothing, here).empty(), "not a list: refused");
        enb::GlobalAvatarListPacket none;
        auto n = enb::encode_payload(none).value.value();
        check(!testserver::patch_avatar_list_address(n, here).empty(), "no galaxy: refused");
    }
    {
        ConversationScript s;
        check(!s.load_text("session a 1\n0 c>s 0x0002 LOGIN -\n", error), "no 'conv 1' line is refused");
        check(!s.load_text("conv 1\n0 c>s 0x0002 LOGIN -\n", error), "a message before a session is refused");
        check(!s.load_text("conv 1\nsession a 1\n0 x>y 0x0002 LOGIN -\n", error), "a bad direction is refused");
    }
    std::printf(failures ? "%d check(s) failed\n" : "conversation: all checks hold\n", failures);
    return failures ? 1 : 0;
}
