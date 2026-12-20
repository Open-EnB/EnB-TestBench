"""Tests for the G3 scenarios (test-plan AUTH-01, AUTH-04, WB-01, WB-02): the scenario files parse and stay out of the default
set and of a det capture's, each names a server scenario that exists, the server scenarios derived from replay.ini
differ from it only by what they say, the AUTH-01 box patterns match the texts of EnB-Next's design, the touch schedule's
judge (`tools/testserver/touchcheck.py`) and the panel rectangle check (`tools/harness/panelrect.py`).

    python -m unittest tools/test_g3_scenarios.py

Standard library only; no client and no server is run (the server's own options are the self-test's: run.py selftest --python).
"""
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'harness'))
sys.path.insert(0, os.path.join(HERE, 'testserver'))

import baseline  # noqa: E402
import bmp2png  # noqa: E402
import e2e  # noqa: E402
import panelrect  # noqa: E402
import touchcheck  # noqa: E402

SERVERS = os.path.join(HERE, 'testserver', 'scenarios')
AUTH = ('refuse', 'hang', 'http500', 'no_valid', 'redirect302', 'valid_false', 'valid_false_code', 'valid_false_reason')
LKEY = ('soft', 'hard', 'retry', 'hard_retry')
PANELS = ('rnw', 'support', 'bug', 'help', 'credits')
ALL = [f'ts_auth_{a}' for a in AUTH] + [f'ts_lkey_{k}' for k in LKEY] + [f'ts_panels_{p}' for p in PANELS]


def scenario(name):
    return e2e.load(name, e2e.load_gadgets(keys=e2e.GADGET_KEYS))


def ini_lines(name):
    """A server scenario's lines without comments and blanks."""
    with open(os.path.join(SERVERS, name + '.ini'), encoding='utf-8') as f:
        return [l.strip() for l in f.read().splitlines() if l.strip() and not l.lstrip().startswith(';')]


class FilesTest(unittest.TestCase):
    def test_every_scenario_parses_with_a_timeout_and_no_expected_fail(self):
        for name in ALL:
            sc = scenario(name)
            self.assertIsNone(sc['expected_fail'], name)
            self.assertGreaterEqual(sc['timeout'], 300, name)
            self.assertTrue(sc['steps'], name)

    def test_named_only(self):
        listed = e2e.scenario_names(False)
        self.assertFalse([n for n in listed if n.startswith(e2e.NAMED_ONLY)])
        for n in ALL:
            self.assertNotIn(n, listed)
            self.assertNotIn(n, e2e.scenario_names(True))
            self.assertTrue(os.path.exists(os.path.join(e2e.SCN, n + '.scn')), n)
        # and so a det capture's default set holds none of them (the 26 of the stored reference)
        import argparse
        units = baseline.det_units(argparse.Namespace(set='default', names=[], alone=None))
        self.assertFalse([n for n in units[0][1] if n.startswith(('ts_', '_'))])
        self.assertEqual(len(units[0][1]), 26)

    def test_server_scenarios_exist(self):
        for a in AUTH:
            self.assertTrue(os.path.exists(os.path.join(SERVERS, f'auth_{a}.ini')), a)
            self.assertIn(f'e2e.py --testserver auth_{a} --instance NAME run ts_auth_{a}', self.text(f'ts_auth_{a}'))
        for k in LKEY:
            self.assertTrue(os.path.exists(os.path.join(SERVERS, f'lkey_{k}.ini')), k)
            self.assertIn(f'--testserver lkey_{k} --instance NAME run ts_lkey_{k}', self.text(f'ts_lkey_{k}'))
            self.assertIn(f'--case {k}', self.text(f'ts_lkey_{k}'))
        for p in PANELS:
            self.assertIn('--testserver panels_mixed', self.text(f'ts_panels_{p}'))
        self.assertTrue(os.path.exists(os.path.join(SERVERS, 'panels_mixed.ini')))

    @staticmethod
    def text(name):
        with open(os.path.join(e2e.SCN, name + '.scn'), encoding='utf-8') as f:
            return f.read()


class ServerScenarioTest(unittest.TestCase):
    """lkey_* and panels_mixed are replay.ini and what their headers say, so the recordings and the home world stay
    the default set's."""

    ADDED = {
        'lkey_soft': {'LoginKey=lkey-testbench-synthetic', '[Clock]', 'Marks=5460000'},
        'lkey_hard': {'LoginKey=lkey-testbench-synthetic', '[Clock]', 'Marks=6960000'},
        'lkey_retry': {'LoginKey=lkey-testbench-synthetic', '[Renewal]', 'FailFirst=1', '[Clock]',
                       'Marks=5460000,5880000,6420000'},
        'lkey_hard_retry': {'LoginKey=lkey-testbench-synthetic', '[Renewal]', 'FailFirst=1', '[Clock]',
                            'Marks=6960000,7080000'},
        'panels_mixed': {'[ServerInfo]', 'Answer=1', 'Panel.RNW=http://@SERVER@/panel/rnw',
                         'Panel.PIT=http://@SERVER@/panel/pit', 'Panel.SUPPORT=https://example.invalid/panel/support'},
    }

    def test_replay_plus_what_the_header_says(self):
        replay = [l for l in ini_lines('replay') if l != 'Name=replay']
        for name, added in self.ADDED.items():
            mine = [l for l in ini_lines(name) if l != f'Name={name}']
            self.assertEqual([l for l in mine if l not in added or l in replay], replay, name)
            self.assertEqual(set(added) - set(mine), set(), name)
            self.assertIn(f'Name={name}', ini_lines(name))

    def test_marks_are_ascending_and_the_scenarios_wait_on_them(self):
        for k in LKEY:
            marks = [int(m) for l in ini_lines(f'lkey_{k}') if l.startswith('Marks=') for m in l[6:].split(',')]
            self.assertEqual(marks, sorted(set(marks)))
            text = FilesTest.text(f'ts_lkey_{k}')
            for m in marks:
                self.assertIn(f"'clock mark {m}'", text, k)
            self.assertEqual(marks, [int(x) for x in touchcheck.CASES[k]['marks']], k)

    def test_touch_pattern_matches_both_clients(self):
        touch = re.compile(r"received (GET|POST) \S*touchsession\.jsp")
        for line in ('t=5 #9 auth#4: received POST /misc/touchsession.jsp lkey=(not logged)',
                     't=5 #9 auth#4: received GET /misc/touchsession.jsp'):
            self.assertTrue(touch.search(line), line)
        for k in LKEY:
            self.assertIn(touch.pattern, FilesTest.text(f'ts_lkey_{k}'))


class BoxPatternTest(unittest.TestCase):
    """The AUTH-01 patterns against what the proxy logs for EnB-Next's boxes (phase-3-design.md section 3.3)."""

    B300 = ('The server is temporarily unavailable. This may be due to routine server maintenance or a problem with your '
            'Internet Service Provider. Please check your ISP connection or try again later. (INV-300)')
    B301 = ('The server is temporarily unavailable. This may be due to routine server maintenance or other network '
            'issues. Please try again later. (INV-301)')
    TEXT = {'refuse': B300, 'hang': B300, 'http500': B301, 'no_valid': B301, 'redirect302': B301,
            'valid_false': 'The account name or password was not accepted.',
            'valid_false_code': 'Account suspended', 'valid_false_reason': 'The account name or password was not accepted.'}

    def boxes(self, name):
        return [s['pattern'] for s in scenario(name)['steps'] if s['op'] == 'wait-event' and s['source'] == 'proxy'
                and 'MessageBox' in s['pattern'].pattern]

    def test_each_scenario_waits_for_its_text_and_only_that(self):
        for fault, text in self.TEXT.items():
            line = f'MessageBoxA("Login", "{text}", type 0x10) from client.exe: not shown (D69), IDOK returned'
            wide = line.replace('MessageBoxA', 'MessageBoxW')
            pats = self.boxes(f'ts_auth_{fault}')
            self.assertTrue(pats, fault)
            for p in pats:
                self.assertTrue(p.search(line) and p.search(wide), fault)
                for other, other_text in self.TEXT.items():
                    if other_text != text:
                        self.assertFalse(p.search(line.replace(text, other_text)), f'{fault} matches {other}')
        # retail's wording ("EA.com") is not this client's: a deliberate deviation, so the scenario must not accept it
        retail = self.B300.replace('The server', 'EA.com')
        for p in self.boxes('ts_auth_refuse'):
            self.assertFalse(p.search(f'MessageBoxA("x", "{retail}", type 0x10) from client.exe: not shown'))

    def test_a_second_attempt_follows_the_first(self):
        for fault in AUTH:
            ops = [(s['op'], s.get('gadget')) for s in scenario(f'ts_auth_{fault}')['steps']]
            clicks = [i for i, o in enumerate(ops) if o == ('click', 'login.ok')]
            self.assertEqual(len(clicks), 2, fault)
            self.assertIn(('shot', None), ops[clicks[0]:clicks[1]])


def log_row(t, seq, conn, text, antreplay):
    """A server log line in either of its formats."""
    if antreplay:
        verb, rest = text.split(' ', 1) if text.split(' ', 1)[0] in ('<-', '->') else ('--', text)
        word = {'<-': 'received ', '->': 'sent ', '--': ''}[verb]
        return f't={t} #{seq} {conn}: {word}{rest}'
    return f't={t} #{seq} {conn} {text}' if text.split(' ', 1)[0] in ('<-', '->', '--') else f't={t} #{seq} {conn} -- {text}'


def make_log(events, antreplay):
    """[(t, kind, ...)] -> log lines: ('mark', t, ms), ('touch', t, 'POST', 'Success')."""
    out, seq = [], 0
    for e in events:
        seq += 1
        if e[0] == 'mark':
            out.append(log_row(e[1], seq, 'server', f'clock mark {e[2]}', antreplay))
        else:
            _, t, method, answer = e
            conn = f'auth#{seq}'
            out.append(log_row(t, seq, conn, f'<- {method} /misc/touchsession.jsp lkey=(not logged)', antreplay))
            seq += 1
            out.append(log_row(t, seq, conn, f'-> 200 {answer}', antreplay))
    return out


def judge(events, case, antreplay=True, **kw):
    rows = [r for r in (touchcheck.parse_line(l) for l in make_log(events, antreplay)) if r]
    return touchcheck.check(rows, case, **kw)


M = 60000


class TouchcheckTest(unittest.TestCase):
    GOOD = {
        'soft': [('mark', 91 * M, 91 * M), ('touch', 91 * M + 4000, 'POST', 'Success')],
        'hard': [('touch', 115 * M + 2000, 'POST', 'Success'), ('mark', 116 * M, 116 * M)],
        'retry': [('mark', 91 * M, 91 * M), ('touch', 91 * M + 4000, 'POST', 'Failed'), ('mark', 98 * M, 98 * M),
                  ('mark', 107 * M, 107 * M), ('touch', 107 * M + 5000, 'POST', 'Success')],
        'hard_retry': [('touch', 115 * M + 2000, 'GET', 'Failed'), ('mark', 116 * M, 116 * M), ('mark', 118 * M, 118 * M),
                       ('touch', 130 * M + 2500, 'GET', 'Success')],
    }

    def test_good_runs_pass_in_both_formats(self):
        for case, events in self.GOOD.items():
            for antreplay in (True, False):
                lines, code = judge(events, case, antreplay)
                self.assertEqual(code, 0, (case, antreplay, lines))
                self.assertTrue(lines[-1].startswith('PASS'), lines)

    def test_the_failures_each_check_catches(self):
        def swap(case, i, new):
            ev = list(self.GOOD[case])
            ev[i] = new
            return ev
        cases = [
            # a touch before the soft deadline (a sector change at 80 min that should have sent nothing)
            ('soft', [('touch', 80 * M, 'POST', 'Success')] + self.GOOD['soft']),
            # the answer is not the one the server scenario gives
            ('soft', swap('soft', 1, ('touch', 91 * M + 4000, 'POST', 'Failed'))),
            # the soft touch sent at the hard deadline: no sector change rode it
            ('soft', swap('soft', 1, ('touch', 115 * M + 5000, 'POST', 'Success'))),
            # no sector change, a touch before 115 min
            ('hard', [('touch', 100 * M, 'POST', 'Success'), ('mark', 116 * M, 116 * M)]),
            # the hard touch sent late
            ('hard', [('touch', 116 * M + 30000, 'POST', 'Success'), ('mark', 116 * M, 116 * M)]),
            # the retry fired at 98 min, 7 min after the failure
            ('retry', [('mark', 91 * M, 91 * M), ('touch', 91 * M + 4000, 'POST', 'Failed'), ('mark', 98 * M, 98 * M),
                       ('touch', 98 * M + 1000, 'POST', 'Success'), ('mark', 107 * M, 107 * M)]),
            # a third touch
            ('retry', self.GOOD['retry'] + [('touch', 108 * M, 'POST', 'Success')]),
            # a sector change at 118 min sent a touch: the failed hard touch should have moved the soft deadline on
            ('hard_retry', [('touch', 115 * M + 2000, 'POST', 'Failed'), ('mark', 116 * M, 116 * M),
                            ('mark', 118 * M, 118 * M), ('touch', 118 * M + 3000, 'POST', 'Success')]),
            # the retry less than 15 min after the failure
            ('hard_retry', [('touch', 115 * M + 2000, 'POST', 'Failed'), ('mark', 116 * M, 116 * M),
                            ('mark', 118 * M, 118 * M), ('touch', 125 * M, 'POST', 'Success')]),
        ]
        for case, events in cases:
            lines, code = judge(events, case)
            self.assertEqual(code, 1, (case, lines))

    def test_a_missing_mark_is_not_comparable_never_a_pass(self):
        lines, code = judge([('touch', 91 * M, 'POST', 'Success')], 'soft')
        self.assertEqual(code, 2, lines)
        self.assertIn('NOT COMPARABLE', lines[0])

    def test_no_touch_at_all_fails(self):
        lines, code = judge([('mark', 91 * M, 91 * M)], 'soft')
        self.assertEqual(code, 1, lines)

    def test_another_path_is_not_a_touch(self):
        rows = [r for r in (touchcheck.parse_line(l) for l in make_log(self.GOOD['soft'], True)) if r]
        lines, code = touchcheck.check(rows, 'soft', re.compile('renew/touch'))
        self.assertEqual(code, 1, lines)

    def test_reading_a_run_folder_and_a_missing_one(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'testserver.log'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(make_log(self.GOOD['soft'], True)) + '\n')
            self.assertEqual(touchcheck.main([d, '--case', 'soft']), 0)
            self.assertEqual(touchcheck.main([os.path.join(d, 'none'), '--case', 'soft']), 2)


def solid(w, h, colour):
    return [bytes(colour) * w for _ in range(h)]


def put(rows, x, y, w, h, colour):
    rows = list(rows)
    for r in range(y, y + h):
        row = bytearray(rows[r])
        row[x * 3:(x + w) * 3] = bytes(colour) * w
        rows[r] = bytes(row)
    return rows


class PanelrectTest(unittest.TestCase):
    W, H = 64, 48

    def image(self, rows):
        return (self.W, self.H, 3, rows)

    def test_rects_from_the_proxy_log(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'panels.jsonl'), 'w') as f:
                for e in ({'ev': 'CreateBrowser', 'f': 5, 'name': 'RNW', 'x': 10, 'y': 8, 'w': 30, 'h': 20},
                          {'ev': 'DestroyBrowser', 'f': 9, 'name': 'RNW'},
                          {'ev': 'CreateBrowser', 'f': 50, 'name': 'RNW', 'x': 10, 'y': 8, 'w': 30, 'h': 20},
                          {'ev': 'CreateBrowser', 'f': 70, 'name': 'BUG', 'x': 1, 'y': 2, 'w': 3, 'h': 4}):
                    f.write(json.dumps(e) + '\n')
                f.write('not json\n')
            rects, conflicts = panelrect.retail_rects(d)
            self.assertEqual(rects, {'RNW': (10, 8, 30, 20), 'BUG': (1, 2, 3, 4)})
            self.assertEqual(conflicts, [])
            with open(os.path.join(d, 'panels.jsonl'), 'a') as f:
                f.write(json.dumps({'ev': 'CreateBrowser', 'name': 'BUG', 'x': 1, 'y': 2, 'w': 9, 'h': 4}) + '\n')
            self.assertEqual(len(panelrect.retail_rects(d)[1]), 1)
            self.assertEqual(panelrect.main(['rects', d]), 1)
            self.assertEqual(panelrect.main(['rects', os.path.join(d, 'empty')]), 2)

    def test_coverage_and_boxes(self):
        closed = solid(self.W, self.H, (10, 10, 10))
        opened = put(put(closed, 5, 5, 40, 30, (200, 200, 200)), 8, 8, 20, 10, (30, 30, 30))   # the window, then the page
        a, b = self.image(closed), self.image(opened)
        self.assertEqual(panelrect.changed_box(a, b), (5, 5, 44, 34))
        self.assertEqual(panelrect.changed_box(a, a), None)
        self.assertEqual(panelrect.coverage(a, b, (5, 5, 40, 30)), 1.0)
        self.assertEqual(panelrect.coverage(a, b, (0, 0, 10, 10)), 0.25)        # 5..9 of 10 in each direction
        self.assertEqual(panelrect.coverage(a, b, (60, 40, 20, 20)), 0.0)       # clipped to the image, nothing there
        self.assertTrue(panelrect.inside((5, 5, 44, 34), (5, 5, 44, 34), 0))
        self.assertFalse(panelrect.inside((5, 5, 50, 34), (5, 5, 44, 34), 4))
        self.assertTrue(panelrect.inside((4, 3, 46, 36), (5, 5, 44, 34), 2))

    def files(self, d, rects):
        """The retail run's panels.jsonl and two shot pairs: an exact panel, a short one, one drawn too wide."""
        with open(os.path.join(d, 'panels.jsonl'), 'w') as f:
            for name, r in rects.items():
                f.write(json.dumps({'ev': 'CreateBrowser', 'name': name, 'x': r[0], 'y': r[1], 'w': r[2], 'h': r[3]}) + '\n')
        closed = solid(self.W, self.H, (10, 10, 10))

        def png(name, rows):
            path = os.path.join(d, name)
            bmp2png.write_png(path, self.W, self.H, rows)
            return path
        return closed, png

    def test_check_passes_fails_and_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            closed, png = self.files(d, {'RNW': (10, 10, 30, 20), 'BUG': (10, 10, 30, 20), 'HELP': (10, 10, 30, 20)})
            scene = put(closed, 6, 6, 38, 28, (90, 90, 90))                       # the window, the game's own, in both clients
            rnw = put(scene, 10, 10, 30, 20, (200, 200, 200))                     # the panel fills its rectangle exactly
            bug = put(scene, 10, 10, 30, 10, (200, 200, 200))                     # fills only half of it
            wide = put(rnw, 0, 0, 64, 4, (200, 200, 200))                         # and draws outside the window too
            scene_p = png('scene.png', scene)
            retail = [f'RNW={png("r_open.png", rnw)},{scene_p}']
            ok = panelrect.check(d, (self.W, self.H), [f'RNW={png("rnw.png", rnw)},{scene_p}'], retail)
            self.assertEqual(ok[1], 0, ok[0])
            self.assertTrue(any('containment' in l and l.startswith('ok') for l in ok[0]), ok[0])
            half = panelrect.check(d, (self.W, self.H), [f'BUG={png("bug.png", bug)},{scene_p}'])
            self.assertEqual(half[1], 1, half[0])
            self.assertTrue(any('coverage 0.5' in l for l in half[0]), half[0])
            out = panelrect.check(d, (self.W, self.H), [f'RNW={png("wide.png", wide)},{scene_p}'], retail)
            self.assertEqual(out[1], 1, out[0])
            self.assertTrue(any('containment' in l and 'FAIL' in l for l in out[0]), out[0])
            self.assertEqual(panelrect.check(d, (32, 32), [f'RNW={png("rnw.png", rnw)},{scene_p}'])[1], 2)   # another size
            self.assertEqual(panelrect.check(d, (self.W, self.H), [f'PIT={png("rnw.png", rnw)},{scene_p}'])[1], 2)  # no rectangle
            self.assertEqual(panelrect.check(os.path.join(d, 'none'), (self.W, self.H), ['RNW=x,y'])[1], 2)

    def test_relate_same_and_differ(self):
        with tempfile.TemporaryDirectory() as d:
            closed, png = self.files(d, {'BUG': (10, 10, 30, 20)})
            a = png('a.png', put(closed, 10, 10, 30, 20, (200, 200, 200)))
            b = png('b.png', put(closed, 10, 10, 30, 20, (200, 200, 200)))
            c = png('c.png', put(closed, 10, 10, 30, 20, (50, 120, 50)))
            lines, code = panelrect.relate(d, (self.W, self.H), 'BUG', [f'BUG={a},HELP={b}'], [f'BUG={a},CREDITS={c}'])
            self.assertEqual(code, 0, lines)
            lines, code = panelrect.relate(d, (self.W, self.H), 'BUG', [f'BUG={a},CREDITS={c}'], [])
            self.assertEqual(code, 1, lines)
            lines, code = panelrect.relate(d, (self.W, self.H), 'BUG', [], [f'BUG={a},HELP={b}'])
            self.assertEqual(code, 1, lines)
            self.assertEqual(panelrect.relate(d, (self.W, self.H), 'RNW', [], [])[1], 2)

    def test_size_argument(self):
        self.assertEqual(panelrect.parse_size('1280x1024'), (1280, 1024))
        with self.assertRaises(ValueError):
            panelrect.parse_size('1280')
        with self.assertRaises(ValueError):
            panelrect.pair_spec('NOPE=a:b')


if __name__ == '__main__':
    unittest.main()
