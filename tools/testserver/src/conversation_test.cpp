// The recorded conversation's script (conversation.cpp) without sockets: the trigger groups, the matching, the
// passes and repeats, the scripted opcodes and the first CLIENT_SET_TIME. Exit 0 when every check holds
// (tools/test_testserver.py runs it when it is built).
#include "conversation.h"

#include <cstdio>
#include <string>
#include <vector>

using testserver::ConversationScript;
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

int main() {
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
        check(!s.load_text("session a 1\n0 c>s 0x0002 LOGIN -\n", error), "no 'conv 1' line is refused");
        check(!s.load_text("conv 1\n0 c>s 0x0002 LOGIN -\n", error), "a message before a session is refused");
        check(!s.load_text("conv 1\nsession a 1\n0 x>y 0x0002 LOGIN -\n", error), "a bad direction is refused");
    }
    std::printf(failures ? "%d check(s) failed\n" : "conversation: all checks hold\n", failures);
    return failures ? 1 : 0;
}
