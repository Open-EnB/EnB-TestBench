"""Unit tests of route_check.py and make_route.py (e2e/_whole_route.scn's checker and its recording).

The server log is tools/fixtures/whole_route_server_log.txt: a passing run's (record-1, 2026-12-27), only the lines the
checker reads, without the packets' bytes except the client's own chat and room requests and the channel and text of two chat answers. The rest is written out here,
so a step, id or count that is dropped or changed in the checker fails a test."""
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_route  # noqa: E402
import route_check as rc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


LOG = os.path.join(os.path.dirname(HERE), 'fixtures', 'whole_route_server_log.txt')
FOCUS = 'LoginTask: accepting focus'
MESSAGES = [FOCUS, '(Elanor) Changing room from -1 to 0', '(Elanor) Changing room from 0 to -1', FOCUS, FOCUS,
            '(Zanor) Changing room from -1 to 0', FOCUS, '(Zanor) Changing room from -1 to 0', FOCUS,
            '(Zanor) Changing room from -1 to 0', FOCUS]
VIEWS = ['login', 'MainViewClass', 'StarbaseViewClass', 'MainViewClass', 'login', 'MainViewClass', 'login',
         'StarbaseViewClass', 'login', 'StarbaseViewClass', 'login', 'StarbaseViewClass', 'login']


def ideal():
    """(server lines, messages, views, crash lines, runner passed) of a run that passes"""
    views = [[v, 100, 0, 5000, ['LoginInterface'] if v == 'login' else ['DialogBoxInterface'] if i == 9 else []]
             for i, v in enumerate(VIEWS)]
    return rc.server_lines(LOG), list(MESSAGES), views, [], True


class RouteCheckTest(unittest.TestCase):
    def failed(self, *data):
        return [text for good, text in rc.judge(*data)[0] if not good]

    def test_the_ideal_log_passes(self):
        self.assertEqual(self.failed(*ideal()), [])

    def test_every_damaged_copy_fails(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            good = rc.prove(*ideal())
        self.assertTrue(good, out.getvalue())
        done, all_ = map(int, re.match(r'PROOF (\d+) of (\d+) ', out.getvalue()).groups())
        self.assertEqual(done, all_)
        self.assertGreaterEqual(all_, 212)

    def test_the_steps_and_ids_are_all_there(self):
        self.assertEqual(len(rc.SERVER), 90)
        self.assertEqual((rc.ELANOR, rc.ZANOR), (117440576, 100663360))
        self.assertEqual((rc.JUPITER, rc.SATURN, rc.STATION), (1070, 1071, 10701))
        self.assertEqual(len(rc.judge(*ideal())[0]), 128)

    def changed(self, pattern, new):
        """The ideal run with the first server line that has `pattern` replaced by the lines new(line)"""
        lines, *rest = ideal()
        at = next(i for i, x in enumerate(lines) if re.search(pattern, x))
        return self.failed(lines[:at] + new(lines[at]) + lines[at + 1:], *rest)

    def test_a_request_with_another_payload_fails(self):
        for name in ('WARP', 'ACTION', 'STARBASE_REQUEST'):
            for tail in ("; 1 of 16 bytes differ from the recording's, the first at 8", "; 12 bytes, the recording's 16"):
                with self.subTest(name=name, tail=tail):
                    self.assertEqual(len(self.changed(f'conversation: {name} is trigger', lambda x: [x + tail])), 1)

    def test_a_request_the_recording_lacks_fails(self):
        for line in ('conversation: WARP not in the recording (0 recorded triggers left)',
                     'conversation: SELECT_TALK_TREE not in the recording (0 recorded triggers left)',
                     'conversation: REQUEST_TARGET is trigger 6, again, the same as before',
                     'conversation: ACTION is trigger 19: 1 replies; passed over 1 recorded: WARP', 'WARP_INDEX NOT SENT'):
            with self.subTest(line=line):   # in session 1, where only VERB_REQUEST is known
                self.assertEqual(len(self.changed('#1: conversation: ACTION', lambda x: [x, 'Sector connection #1: ' + line])), 1)

    def test_a_known_note_passes_once_and_only_in_its_session(self):
        self.assertEqual(len(self.changed('VERB_REQUEST not in', lambda x: [x, x])), 1)
        self.assertEqual(len(self.changed('VERB_REQUEST not in', lambda x: [x.replace('#1:', '#2:')])), 1)
        self.assertEqual(self.changed('VERB_REQUEST not in', lambda x: []), [])

    def test_the_first_chat_request_may_only_change_in_its_first_two_bytes(self):
        first = r'#4: received CLIENT_CHAT_REQUEST .*00001e0+$'
        self.assertEqual(self.changed(first, lambda x: [re.sub(r'\| ....', '| abcd', x)]), [])
        self.assertEqual(len(self.changed(first, lambda x: [x.replace('00001e', '00001d')])), 1)

    def test_a_message_box_fails_except_where_the_connection_was_cut(self):
        for i, view in enumerate(VIEWS):
            data = ideal()
            data[2][i][4].append('DialogBoxInterface')
            self.assertEqual(bool(self.failed(*data)), view != 'login' and i != 9, i)

    def test_the_proof_is_not_run_on_a_failed_run(self):
        lines, *rest = ideal()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertFalse(rc.prove([x for x in lines if ': drop: ' not in x], *rest))
        self.assertIn('PROOF NOT RUN', out.getvalue())

    def test_the_chat_line_before_the_room_report_fails(self):
        # the run that led to this order (trial-cut, 2026-12-27): its last chat line went out 0.9 s before the client
        # reported its room
        lines, *rest = ideal()
        at = max(i for i, x in enumerate(lines) if 'STARBASE_ROOM_CHANGE' in x)
        hi = next(i for i in range(at, len(lines)) if re.search(rc.HI, lines[i]))
        lines.insert(at, lines.pop(hi))
        self.assertTrue(self.failed(lines, *rest))

    def test_an_answer_on_another_connection_fails(self):
        lines, *rest = ideal()
        at = next(i for i, x in enumerate(lines) if 'sent CLIENT_CHAT_EVENT' in x)
        lines[at] = re.sub(r'#\d+', '#99', lines[at])
        self.assertTrue(self.failed(lines, *rest))


class LoadTest(unittest.TestCase):
    def run_dir(self, d, leave_out=None, started=1, **more):
        files = {'testserver.log': 't=5 #1 auth#1: x\n', 'messages.log': 'm\n', 'd3d8shot.log': '', 'events.log': '',
                 'e2e.log': 'client pid 7\n' * started, 'result-_whole_route.json': '{"passed": true}', 'state.jsonl': '',
                 'client-stderr.txt': ''}
        files.update(more.get('files', {}))
        if leave_out != 'user/crashes':
            os.makedirs(os.path.join(d, 'user', 'crashes'))
        for name, text in files.items():
            if name != leave_out:
                with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
                    f.write(text)
        return rc.load(d)

    def test_a_missing_log_counts_as_a_crash(self):
        for name in (None, 'd3d8shot.log', 'events.log', 'client-stderr.txt', 'user/crashes'):
            with tempfile.TemporaryDirectory() as d:
                self.assertEqual(len(self.run_dir(d, name)[3]), int(name is not None), name)

    def test_a_crash_without_a_crash_line(self):
        """macOS and Linux: the client's hook that writes the line is empty there."""
        ended = '05:54:20 the folder the client worked in: not known, the client had ended\n'
        for name, text in (('user/crashes/crash-001.txt', ''), ('client-stderr.txt', 'x\nEnB-Next POSIX Crash Report\n'),
                           ('e2e.log', 'client pid 7\n' + ended)):
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                crash = self.run_dir(d, files={name: text})[3]
                self.assertEqual(len(crash), 1, crash)
                server, messages, views, _, passed = ideal()
                self.assertFalse(all(good for good, _ in rc.judge(server, messages, views, crash, passed)[0]))
        with tempfile.TemporaryDirectory() as d:        # what else a client says on stderr is no crash
            self.assertEqual(self.run_dir(d, files={'client-stderr.txt': 'nice(5) failed\n'})[3], [])

    def test_the_system_is_the_runs_own(self):
        for text, of in (("05:54:20 the client's system: darwin\n", 'darwin'), ('05:54:20 route_run.py: s; exe /a/client, sha256 1\n', None),
                         ('05:46:23 route_run.py: s; exe C:\\a\\client.exe, sha256 1\n', 'win32'),
                         ('18:39:40 session of 1: s; exe C:/a/client.exe, instance route\n', 'win32')):
            with self.subTest(text), tempfile.TemporaryDirectory() as d:
                self.run_dir(d, files={'e2e.log': text})
                self.assertEqual(rc.system(d), of)

    def test_one_client_start(self):
        for n in (0, 1, 2):
            with tempfile.TemporaryDirectory() as d:
                self.assertEqual(self.run_dir(d, started=n)[4], n == 1)

    def test_steps_with_more_than_one_click(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'e2e.log')
            with open(path, 'w', encoding='utf-8') as f:
                f.write("1:00 step a:1: click (1,2) until x 'y'\n1:00   1 click(s)\n1:01 step a:2: click (1,2) until x\n1:01   2 click(s)\n")
            self.assertEqual(rc.clicks(path), ['a:2 2 clicks'])


def request(payload, opcode='0x00a3'):
    return f'0 c>s {opcode} 0 {payload}'


class MakeRouteTest(unittest.TestCase):
    def build(self, d, extra=''):
        hi, conv = 'aabb0200686900000000', os.path.join(d, 'conv')
        os.makedirs(conv)
        for name, n in (('sp_dock', 3), ('sp_gate', 2), ('ui_chat_rejoin', 2)):
            text = 'conv 1\n' + extra
            for k in range(1, n + 1):
                text += f'session {k} 0\n# a comment\n{request("00")}\n'
                text += request(hi) + '\n' if (name, k) == ('ui_chat_rejoin', 2) else ''
            with open(os.path.join(conv, name + '.conv'), 'w') as f:
                f.write(text)
        live, out = os.path.join(d, 'live.ini'), os.path.join(d, 'out')
        with open(live, 'w') as f:
            f.write('[Scenario]\nName=x\n')
        with contextlib.redirect_stdout(io.StringIO()):
            make_route.main(conv, live, out)
        made = {}
        for n in os.listdir(out):
            with open(os.path.join(out, n), encoding='utf-8') as f:
                made[n] = f.read()
        return made

    def test_the_sessions_and_the_cut(self):
        with tempfile.TemporaryDirectory() as d:
            made = self.build(d)
        self.assertEqual(sorted(made), ['whole_route.conv', 'whole_route.ini', 'whole_route_nodrop.ini'])
        self.assertEqual(re.findall(r'(?m)^session (\S+) 0$', made['whole_route.conv']),
                         ['sp_dock#1', 'sp_dock#2', 'sp_dock#3', 'sp_gate#1', 'sp_gate#2', 'ui_chat_rejoin#1',
                          'ui_chat_rejoin#2', 'ui_chat_rejoin#2'])
        # session 7's second chat request is the line; the cut is at the next one
        self.assertIn('\nOpcode=0xA3\nCount=9\n', made['whole_route.ini'])
        self.assertNotIn('[Drop]', made['whole_route_nodrop.ini'])
        self.assertTrue(made['whole_route.ini'].startswith(made['whole_route_nodrop.ini']))

    def test_a_line_for_all_sessions_is_refused(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit):
            self.build(d, extra='chatter 1\n')


class ScenarioTest(unittest.TestCase):
    def test_named_only(self):
        # its verdict needs route_check.py and the joined recording: it must never run in a default set
        self.assertTrue(os.path.isfile(os.path.join(HERE, 'e2e', '_whole_route.scn')))
        self.assertFalse(os.path.exists(os.path.join(HERE, 'e2e', 'whole_route.scn')))


if __name__ == '__main__':
    unittest.main()
