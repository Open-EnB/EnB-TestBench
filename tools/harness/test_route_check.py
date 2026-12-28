"""Unit tests of route_check.py and make_route.py (e2e/_whole_route.scn's checker and its recording).

The ideal log is made from the checker's own expectations, so these tests show that every expected line is needed and
other damage fails, not that a pattern fits a real log: `route_check.py RUN --prove` on a real run shows that."""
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


def ideal():
    """(server lines, messages, views, crash lines, runner passed) that satisfy every expectation"""
    conn, lines = 0, []
    for name, pattern, bind in rc.SERVER:
        conn += bind == 'new'
        text = pattern.replace('^', '').replace('$', '')
        for old, new in ((r'(?P<c>\d+)', str(conn)), (r'\d+', '1'), (r'\(', '('), (r'\| ', '| '),
                         ('[0-9a-f]{8}', '06000000'), ('.*', ''), ('(GET|POST)', 'POST')):
            text = text.replace(old, new)
        assert re.search(pattern, text), (name, pattern, text)
        lines.append(text)
        if 'drop:' in text:
            lines.append(f'Sector connection #{conn + 1}: reconnect after the drop: accepted')
    messages = [m.replace('\\', '') for m in rc.MESSAGES]
    views = [[v, 100, 0, 5000, ['LoginInterface' if v == rc.LOGIN else 'DialogBoxInterface']] for v in rc.VIEWS]
    return lines, messages, views, [], True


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
        self.assertGreaterEqual(all_, len(rc.SERVER) + len(rc.MESSAGES) + len(rc.VIEWS))

    def test_the_chat_line_before_the_room_report_fails(self):
        # the run that led to this order (trial-cut, 2026-12-27): its last chat line went out 0.9 s before the client
        # reported its room
        lines, *rest = ideal()
        at = max(i for i, x in enumerate(lines) if 'STARBASE_ROOM_CHANGE' in x)
        self.assertRegex(lines[at + 1], rc.HI)
        lines[at], lines[at + 1] = lines[at + 1], lines[at]
        self.assertTrue(self.failed(lines, *rest))

    def test_an_answer_on_another_connection_fails(self):
        lines, *rest = ideal()
        at = next(i for i, x in enumerate(lines) if 'sent CLIENT_CHAT_EVENT' in x)
        lines[at] = re.sub(r'#\d+', '#99', lines[at])
        self.assertTrue(self.failed(lines, *rest))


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
