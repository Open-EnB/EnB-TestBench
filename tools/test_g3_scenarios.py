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
        'lkey_soft': {'LoginKey=lkey-testbench-synthetic', '[Clock]', 'Marks=5310000,5460000,7020000'},
        'lkey_hard': {'LoginKey=lkey-testbench-synthetic', '[Clock]', 'Marks=6960000'},
        'lkey_retry': {'LoginKey=lkey-testbench-synthetic', '[Renewal]', 'FailFirst=1', '[Clock]',
                       'Marks=5460000,6270000,6420000'},
        'lkey_hard_retry': {'LoginKey=lkey-testbench-synthetic', '[Renewal]', 'FailFirst=1', '[Clock]',
                            'Marks=6960000,7080000'},
        'panels_mixed': {'[ServerInfo]', 'Answer=1', 'Panel.RNW=http://@PANELHOST@/panel/rnw',
                         'Panel.PIT=http://@PANELHOST@/panel/pit', 'Panel.SUPPORT=https://example.invalid/panel/support'},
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
            self.assertEqual(len(marks), touchcheck.CASES[k]['marks'], k)

    def test_touch_pattern_matches_both_clients(self):
        touch = re.compile(r"received (GET|POST) \S*touchsession\.jsp")
        for line in ('t=5 #9 auth#4: received POST /misc/touchsession.jsp lkey=(not logged)',
                     't=5 #9 auth#4: received GET /misc/touchsession.jsp'):
            self.assertTrue(touch.search(line), line)
        for k in LKEY:
            self.assertIn(touch.pattern, FilesTest.text(f'ts_lkey_{k}'))


class BoxPatternTest(unittest.TestCase):
    """The AUTH-01 patterns against the client's own messages.log line for each failure (phase-3-design.md section 3.3;
    calibrated on b3-83a8804e8, #118): 'EATicket failure: TEXT CODE  tsk_login.cpp(LINE)'."""

    B300 = ('The server is temporarily unavailable. This may be due to routine server maintenance or a problem with your '
            'Internet Service Provider. Please check your ISP connection or try again later. (INV-300)')
    B301 = ('The server is temporarily unavailable. This may be due to routine server maintenance or other network '
            'issues. Please try again later. (INV-301)')
    TEXT = {'refuse': B300, 'hang': B300, 'http500': B301, 'no_valid': B301, 'redirect302': B301,
            'valid_false': 'The account name or password was not accepted.',
            'valid_false_code': 'Account suspended', 'valid_false_reason': 'The account name or password was not accepted.'}
    CODE = {'valid_false_code': 3}

    def boxes(self, name):
        return [s['pattern'] for s in scenario(name)['steps'] if s['op'] == 'wait-event' and s['source'] == 'msg'
                and 'EATicket failure' in s['pattern'].pattern]

    @staticmethod
    def line(text, code):
        return f'14:22:15.844000 WARN  -: EATicket failure: {text} {code}  tsk_login.cpp(1127)'

    def test_each_scenario_waits_for_its_text_and_only_that(self):
        for fault, text in self.TEXT.items():
            code = self.CODE.get(fault, 0)
            pats = self.boxes(f'ts_auth_{fault}')
            self.assertTrue(pats, fault)
            for p in pats:
                self.assertTrue(p.search(self.line(text, code)), fault)
                self.assertFalse(p.search(self.line(text + ' for 30 days', code)), f'{fault}: a longer text')
                self.assertFalse(p.search(self.line(text, code + 1)), f'{fault}: another code')
                for other, other_text in self.TEXT.items():
                    if other_text != text:
                        self.assertFalse(p.search(self.line(other_text, code)), f'{fault} matches {other}')
        # retail's wording ("EA.com") is not this client's: a deliberate deviation, so the scenario must not accept it
        retail = self.B300.replace('The server', 'EA.com')
        for p in self.boxes('ts_auth_refuse'):
            self.assertFalse(p.search(self.line(retail, 0)))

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
        'soft': [('mark', 88.5 * M, 5310000), ('mark', 91 * M, 5460000), ('touch', 91 * M + 4000, 'POST', 'Success'),
                 ('mark', 117 * M, 7020000)],
        'hard': [('touch', 115 * M + 2000, 'POST', 'Success'), ('mark', 116 * M, 6960000)],
        'retry': [('mark', 91 * M, 5460000), ('touch', 91 * M + 4000, 'POST', 'Failed'), ('mark', 104.5 * M, 6270000),
                  ('mark', 107 * M, 6420000), ('touch', 107 * M + 5000, 'POST', 'Success')],
        'hard_retry': [('touch', 115 * M + 2000, 'GET', 'Failed'), ('mark', 116 * M, 6960000), ('mark', 118 * M, 7080000),
                       ('touch', 130 * M + 2500, 'GET', 'Success')],
    }

    def test_marks_are_the_server_scenarios(self):
        for case, events in self.GOOD.items():
            ini = [int(m) for l in ini_lines(f'lkey_{case}') if l.startswith('Marks=') for m in l[6:].split(',')]
            self.assertEqual([e[2] for e in events if e[0] == 'mark'], ini, case)
            self.assertEqual(len(ini), touchcheck.CASES[case]['marks'], case)

    def test_the_brackets_are_reported_and_a_looser_one_refused(self):
        for case in ('soft', 'retry'):
            lines, code = judge([(e[0], int(e[1])) + tuple(e[2:]) for e in self.GOOD[case]], case)
            self.assertEqual(code, 0, lines)
            self.assertRegex(lines[-1], r'figures bracketed to -\d\.\d/\+\d\.\d min, provisional')
        loose = [('mark', 80 * M, 4800000)] + [(e[0], int(e[1])) + tuple(e[2:]) for e in self.GOOD['soft'][1:]]
        self.assertEqual(judge(loose, 'soft')[1], 1)
        lines, code = judge([(e[0], int(e[1])) + tuple(e[2:]) for e in self.GOOD['soft']], 'soft', max_bracket_min=1.0)
        self.assertEqual(code, 1, lines)        # -1.5 min is looser than 1
        tight = [('mark', int(89.5 * M), 5370000), ('mark', int(90.5 * M), 5430000), ('touch', int(90.5 * M) + 4000, 'POST', 'Success'),
                 ('mark', 117 * M, 7020000)]
        lines, code = judge(tight, 'soft', max_bracket_min=1.0)
        self.assertEqual(code, 0, lines)        # the calibrated figures: a scenario edit, no code
        self.assertIn('-0.5/+0.5', lines[-1])

    def test_good_runs_pass_in_both_formats(self):
        for case, events in self.GOOD.items():
            for antreplay in (True, False):
                lines, code = judge([(e[0], int(e[1])) + tuple(e[2:]) for e in events], case, antreplay)
                self.assertEqual(code, 0, (case, antreplay, lines))
                self.assertIn('PASS', lines[-1])

    def test_the_failures_each_check_catches(self):
        g = self.GOOD
        cases = [
            # the 88.5 min group sent a touch (its Leave_Sectors ran past 90 min, or the figure is wrong)
            ('soft', [g['soft'][0], ('touch', 89 * M + 45000, 'POST', 'Success')] + g['soft'][1:]),
            # the touch came 90 s after its sector change
            ('soft', [g['soft'][0], g['soft'][1], ('touch', 91 * M + 90000, 'POST', 'Success'), g['soft'][3]]),
            # no reset: the hard touch fired at 115 min
            ('soft', g['soft'][:3] + [('touch', 115 * M + 2000, 'POST', 'Success'), g['soft'][3]]),
            # the soft touch rode no sector change: it fired before the mark
            ('soft', [g['soft'][0], ('touch', 90 * M + 100, 'POST', 'Success')] + g['soft'][1:2] + g['soft'][3:]),
            # the answer is not the one the server scenario gives
            ('soft', [g['soft'][0], g['soft'][1], ('touch', 91 * M + 4000, 'POST', 'Failed'), g['soft'][3]]),
            # a touch before 115 min with no sector change
            ('hard', [('touch', 100 * M, 'POST', 'Success'), ('mark', 116 * M, 6960000)]),
            # the hard touch 30 s after its deadline: past the start-up offset and the poll
            ('hard', [('touch', 115 * M + 30000, 'POST', 'Success'), ('mark', 116 * M, 6960000)]),
            # the hard touch after the 116 min mark
            ('hard', [('touch', 116 * M + 5000, 'POST', 'Success'), ('mark', 116 * M, 6960000)]),
            # the 'nothing' group too late: 15 min after the failure the retry is due
            ('retry', [g['retry'][0], g['retry'][1], ('mark', 106.5 * M, 6270000), g['retry'][3], g['retry'][4]]),
            # the 'nothing' group too early: it brackets nothing
            ('retry', [g['retry'][0], g['retry'][1], ('mark', 95 * M, 6270000), g['retry'][3], g['retry'][4]]),
            # the retry fired within the 'nothing' group
            ('retry', [g['retry'][0], g['retry'][1], g['retry'][2], ('touch', 105 * M, 'POST', 'Success'), g['retry'][3]]),
            # a third touch
            ('retry', g['retry'] + [('touch', 108 * M, 'POST', 'Success')]),
            # a sector change at 118 min sent a touch
            ('hard_retry', g['hard_retry'][:3] + [('touch', 118 * M + 3000, 'POST', 'Success')]),
            # the retry less than 15 min after the failure
            ('hard_retry', g['hard_retry'][:3] + [('touch', 125 * M, 'POST', 'Success')]),
            # the retry 5 s late: a poll away
            ('hard_retry', g['hard_retry'][:3] + [('touch', 130 * M + 7000, 'POST', 'Success')]),
        ]
        for case, events in cases:
            lines, code = judge([(e[0], int(e[1])) + tuple(e[2:]) for e in events], case)
            self.assertEqual(code, 1, (case, events, lines))

    def test_a_missing_mark_is_not_comparable_never_a_pass(self):
        lines, code = judge([('touch', 91 * M, 'POST', 'Success')], 'soft')
        self.assertEqual(code, 2, lines)
        self.assertIn('NOT COMPARABLE', lines[0])

    def test_no_touch_at_all_fails(self):
        lines, code = judge([(e[0], int(e[1])) + tuple(e[2:]) for e in self.GOOD['soft'] if e[0] == 'mark'], 'soft')
        self.assertEqual(code, 1, lines)

    def test_another_path_is_not_a_touch(self):
        events = [(e[0], int(e[1])) + tuple(e[2:]) for e in self.GOOD['soft']]
        rows = [r for r in (touchcheck.parse_line(l) for l in make_log(events, True)) if r]
        lines, code = touchcheck.check(rows, 'soft', re.compile('renew/touch'))
        self.assertEqual(code, 1, lines)

    def test_reading_a_run_folder_and_a_missing_one(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'testserver.log'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(make_log([(e[0], int(e[1])) + tuple(e[2:]) for e in self.GOOD['soft']], True)) + '\n')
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


G3 = ('RNW', 'SUPPORT', 'BUG', 'HELP', 'CREDITS')


class PanelrectTest(unittest.TestCase):
    W, H = 64, 48
    RECT = (10, 10, 30, 20)
    G3 = 'RNW,SUPPORT,BUG,HELP,CREDITS'

    def image(self, rows):
        return (self.W, self.H, 3, rows)

    def png(self, d, name, rows):
        path = os.path.join(d, name)
        bmp2png.write_png(path, self.W, self.H, rows)
        return path

    def panels(self, d, names=('RNW', 'SUPPORT', 'BUG', 'HELP', 'CREDITS')):
        with open(os.path.join(d, 'panels.jsonl'), 'w') as f:
            for name in names:
                r = self.RECT
                f.write(json.dumps({'ev': 'CreateBrowser', 'name': name, 'x': r[0], 'y': r[1], 'w': r[2], 'h': r[3]}) + '\n')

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

    def test_pixels_boxes_and_edges(self):
        closed = solid(self.W, self.H, (10, 10, 10))
        opened = put(put(closed, 5, 5, 40, 30, (200, 200, 200)), 8, 8, 20, 10, (30, 30, 30))
        a, b = self.image(closed), self.image(opened)
        self.assertEqual(panelrect.box_of(panelrect.changed_pixels(a, b)), (5, 5, 44, 34))
        self.assertEqual(panelrect.changed_pixels(a, a), {})
        self.assertEqual(panelrect.coverage(a, b, (5, 5, 40, 30)), 1.0)
        self.assertEqual(panelrect.coverage(a, b, (0, 0, 10, 10)), 0.25)
        self.assertEqual(panelrect.coverage(a, b, (60, 40, 20, 20)), 0.0)
        self.assertTrue(panelrect.edges_within((10, 10, 39, 29), (10, 10, 30, 20), 0)[0])
        self.assertTrue(panelrect.edges_within((8, 12, 41, 27), (10, 10, 30, 20), 2)[0])
        self.assertFalse(panelrect.edges_within((8, 12, 41, 27), (10, 10, 30, 20), 1)[0])

    def scene(self):
        closed = solid(self.W, self.H, (10, 10, 10))
        # the game's window, the same in both clients; its browser box (the rectangle) is open to the scene behind it
        frame = put(put(closed, 6, 6, 38, 28, (90, 90, 90)), 10, 10, 30, 20, (10, 10, 10))
        return closed, frame

    def test_check_passes_and_each_failure_is_caught(self):
        with tempfile.TemporaryDirectory() as d:
            self.panels(d)
            closed, frame = self.scene()
            closed_p = self.png(d, 'closed.png', closed)
            size = (self.W, self.H)
            retail_open = self.png(d, 'r_open.png', put(frame, 10, 10, 30, 20, (20, 40, 60)))
            theirs = [f'{n}={retail_open},{closed_p}' for n in G3]

            def mine(rows, names=G3):
                path = self.png(d, 'o.png', rows)
                return [f'{n}={path},{closed_p}' for n in names]
            view = put(frame, 10, 10, 30, 20, (200, 200, 200))
            ok = panelrect.check(d, size, mine(view), theirs)                       # default --require: the G3 set
            self.assertEqual(ok[1], 0, ok[0])
            self.assertIn('provisional', ok[0][-1])
            self.assertNotIn('NOT G3', ok[0][-1])
            self.assertTrue(any('a band of 4 px around the rectangle (measured' in l for l in ok[0]), ok[0])
            sub = panelrect.check(d, size, mine(view, ('BUG',)), theirs, ['BUG'])
            self.assertEqual(sub[1], 0, sub[0])
            self.assertTrue(sub[0][-1].endswith('NOT G3: subset'), sub[0])
            self.assertNotIn('NOT G3', panelrect.check(d, size, mine(view), theirs, list(G3))[0][-1])
            half = panelrect.check(d, size, mine(put(frame, 10, 10, 30, 10, (200, 200, 200)), ('BUG',)), theirs, ['BUG'])
            self.assertEqual(half[1], 1, half[0])
            self.assertTrue(any('coverage 0.5' in l and l.startswith('FAIL') for l in half[0]), half[0])
            self.assertTrue(any('edges' in l and l.startswith('FAIL') for l in half[0]), half[0])
            # a view drawn beyond the window must cross the frame, and covers it: the frame pixels are not retail's
            wide = put(view, 2, 2, 46, 36, (200, 200, 200))
            res = panelrect.check(d, size, mine(wide, ('RNW',)), theirs, ['RNW'])
            self.assertEqual(res[1], 1, res[0])
            self.assertTrue(any(' frame:' in l and l.startswith('FAIL') for l in res[0]), res[0])
            over = put(view, 8, 10, 32, 20, (200, 200, 200))                        # two pixels over the frame's inner edge
            res = panelrect.check(d, size, mine(over, ('RNW',)), theirs, ['RNW'])
            self.assertEqual(res[1], 1, res[0])
            self.assertTrue(any(' frame:' in l and l.startswith('FAIL') for l in res[0]), res[0])
            self.assertEqual(panelrect.check(d, size, mine(over, ('RNW',)), theirs, ['RNW'], frame_differ=0.2)[1], 0)   # a given share
            moved = put(put(closed, 12, 6, 38, 28, (90, 90, 90)), 10, 10, 30, 20, (200, 200, 200))   # the frame six pixels right
            res = panelrect.check(d, size, mine(moved, ('RNW',)), theirs, ['RNW'])
            self.assertEqual(res[1], 1, res[0])
            self.assertTrue(any('frame region' in l and l.startswith('FAIL') for l in res[0]), res[0])
            bare = put(closed, 10, 10, 30, 20, (200, 200, 200))                     # no frame at all
            res = panelrect.check(d, size, mine(bare, ('RNW',)), theirs, ['RNW'])
            self.assertEqual(res[1], 1, res[0])
            self.assertTrue(any('frame region' in l and l.startswith('FAIL') and "retail's has" in l for l in res[0]), res[0])
            shifted = put(frame, 16, 10, 30, 20, (200, 200, 200))                   # the view six pixels right
            self.assertEqual(panelrect.check(d, size, mine(shifted, ('RNW',)), theirs, ['RNW'])[1], 1)

    def test_check_excludes_the_scene_and_counts_it(self):
        """The open and closed shots of each client are at other frames: what changed beyond the frame region is the scene
        (a planet beside the window, an animated ship and HUD below), excluded from both sides, counted, never judged."""
        with tempfile.TemporaryDirectory() as d:
            self.panels(d)
            closed, frame = self.scene()
            closed_p = self.png(d, 'closed.png', closed)
            size = (self.W, self.H)
            view = put(frame, 10, 10, 30, 20, (200, 200, 200))
            retail_view = put(frame, 10, 10, 30, 20, (20, 40, 60))
            # retail: a ship far below the window (36 px) and a planet beside its left edge (partial, 6 rows) changed
            r_scene = put(put(retail_view, 56, 40, 6, 6, (255, 0, 0)), 2, 12, 3, 6, (0, 255, 0))
            r_open = self.png(d, 'r_open.png', r_scene)
            theirs = [f'RNW={r_open},{closed_p}', f'BUG={r_open},{closed_p}']      # a second retail shot of the window
            # ours: other scene changes (a taller ship, the HUD strip across the bottom), none of retail's
            o_open = self.png(d, 'o_open.png', put(put(view, 30, 38, 20, 8, (255, 128, 0)), 0, 44, 64, 4, (90, 90, 200)))
            res = panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], theirs, ['RNW'])
            self.assertEqual(res[1], 0, res[0])
            line = [l for l in res[0] if 'frame region' in l][0]
            self.assertIn('a band of 4 px around the rectangle (measured', line)                      # the scene beside the window is not the frame
            self.assertIn('scene beyond the region, excluded from both: 376 px of ours, 54 px of retail\'s', line)
            self.assertTrue(any(' frame:' in l and l.startswith('ok') for l in res[0]), res[0])
            # the same with the band given
            self.assertEqual(panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], theirs, ['RNW'], frame_band=4)[1], 0)
            # the scene excuses nothing inside the frame region: a frame ours lacks, a window ours shifted, a view that stops short
            bare = self.png(d, 'bare.png', put(put(closed, 10, 10, 30, 20, (200, 200, 200)), 30, 38, 20, 8, (255, 128, 0)))
            res = panelrect.check(d, size, [f'RNW={bare},{closed_p}'], theirs, ['RNW'])
            self.assertEqual(res[1], 1, res[0])
            self.assertTrue(any('frame region' in l and l.startswith('FAIL') and "retail's has" in l for l in res[0]), res[0])
            self.assertTrue(any(' frame:' in l and l.startswith('FAIL') for l in res[0]), res[0])
            moved = self.png(d, 'moved.png', put(put(closed, 12, 6, 38, 28, (90, 90, 90)), 10, 10, 30, 20, (200, 200, 200)))
            self.assertEqual(panelrect.check(d, size, [f'RNW={moved},{closed_p}'], theirs, ['RNW'])[1], 1)
            half = self.png(d, 'half.png', put(frame, 10, 10, 30, 10, (200, 200, 200)))
            res = panelrect.check(d, size, [f'RNW={half},{closed_p}'], theirs, ['RNW'])
            self.assertEqual(res[1], 1, res[0])
            # a window drawn 2 px bigger on every side: the extra is beyond the ring, scene, and within the tolerance of the size
            thick = self.png(d, 'thick.png', put(put(closed, 4, 4, 42, 32, (90, 90, 90)), 10, 10, 30, 20, (200, 200, 200)))
            self.assertEqual(panelrect.check(d, size, [f'RNW={thick},{closed_p}'], theirs, ['RNW'])[1], 0)
            # a window much bigger than retail's, its extra part beyond the ring (so the ring matches): too large, on any side
            for label, win in (('top', (6, 0, 38, 34)), ('bottom', (6, 6, 38, 40)), ('left', (0, 6, 44, 28)), ('right', (6, 6, 58, 28))):
                tall = self.png(d, f'big_{label}.png', put(put(closed, *win, (90, 90, 90)), 10, 10, 30, 20, (200, 200, 200)))
                res = panelrect.check(d, size, [f'RNW={tall},{closed_p}'], theirs, ['RNW'])
                self.assertEqual(res[1], 1, (label, res[0]))
                self.assertTrue(any('window size' in l and l.startswith('FAIL') and f'{label} ' in l for l in res[0]), (label, res[0]))
                self.assertFalse(any('frame region' in l and l.startswith('FAIL') for l in res[0]), (label, res[0]))   # the ring matched
            # the measured frame width: the frame's, not the scene's reach
            changed = panelrect.changed_pixels(self.image(r_scene), self.image(closed))
            self.assertEqual(panelrect.measured_band(changed, self.RECT), 4)
            self.assertEqual(panelrect.measured_sides(changed, self.RECT), (4, 4, 4, 4))
            self.assertEqual(panelrect.measured_band({}, self.RECT), 0)
            # a title bar thicker than the other sides is measured per side
            titled = put(closed, 6, 0, 38, 34, (90, 90, 90))
            self.assertEqual(panelrect.measured_sides(panelrect.changed_pixels(self.image(titled), self.image(closed)), self.RECT), (10, 4, 4, 4))

    def test_check_drops_the_frames_own_animation(self):
        """Retail's frame pixels that differ between its shots of one window (at other frames) are animation: dropped from
        the mask and the ring comparison, counted; too many of them is NOT COMPARABLE, never a judgment."""
        with tempfile.TemporaryDirectory() as d:
            self.panels(d)
            closed, frame = self.scene()
            closed_p = self.png(d, 'closed.png', closed)
            size = (self.W, self.H)
            view = put(frame, 10, 10, 30, 20, (200, 200, 200))
            retail_view = put(frame, 10, 10, 30, 20, (20, 40, 60))
            plain = self.png(d, 'r_plain.png', retail_view)
            blip = self.png(d, 'r_blip.png', put(retail_view, 6, 12, 2, 2, (255, 0, 0)))        # 4 frame px moving by themselves
            theirs = [f'RNW={blip},{closed_p}', f'BUG={plain},{closed_p}']
            o_open = self.png(d, 'o_open.png', view)
            res = panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], theirs, ['RNW'])
            self.assertEqual(res[1], 0, res[0])
            self.assertTrue(any('4 of retail\'s 464 dropped as unstable' in l for l in res[0]), res[0])
            self.assertTrue(any(' frame:' in l and '0 of retail\'s 460 stable frame px' in l for l in res[0]), res[0])
            # told from one retail shot only: the same pair, the unstable pixels now count against ours
            same = [f'RNW={blip},{closed_p}', f'BUG={blip},{closed_p}']
            self.assertEqual(panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], same, ['RNW'])[1], 1)
            # only a third of it stable is no judgment: the share is reported
            busy = self.png(d, 'r_busy.png', put(retail_view, 6, 6, 38, 4, (255, 0, 0)))        # the whole top of the frame
            res = panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], [f'RNW={busy},{closed_p}', f'BUG={plain},{closed_p}'], ['RNW'])
            self.assertEqual(res[1], 2, res[0])
            self.assertIn('unstable', res[0][-1])
            self.assertIn('0.328', res[0][-1])                                                   # 152 of 464
            self.assertEqual(panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], [f'RNW={busy},{closed_p}', f'BUG={plain},{closed_p}'],
                                             ['RNW'], max_unstable=0.4)[1], 0)
            # a second retail shot of the window is needed to tell it
            res = panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], [f'RNW={plain},{closed_p}'], ['RNW'])
            self.assertEqual(res[1], 2, res[0])
            self.assertIn('second retail shot', res[0][-1])
            # a frame 0 px wide (retail changed nothing beside the rectangle, or --frame-band 0): no judgment, not '0 of 0'
            nobox = self.png(d, 'r_nobox.png', put(closed, 10, 10, 30, 20, (20, 40, 60)))
            both = [f'RNW={nobox},{closed_p}', f'BUG={nobox},{closed_p}']
            res = panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], both, ['RNW'])
            self.assertEqual(res[1], 2, res[0])
            self.assertIn('0 px wide', res[0][-1])
            res = panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], [f'RNW={plain},{closed_p}', f'BUG={plain},{closed_p}'], ['RNW'], frame_band=0)
            self.assertEqual(res[1], 2, res[0])
            self.assertIn('0 px wide', res[0][-1])
            # a whole frame unstable (every ring pixel differs between the shots): the mask is empty
            everything = self.png(d, 'r_all2.png', put(put(closed, 6, 6, 38, 28, (255, 0, 0)), 10, 10, 30, 20, (20, 40, 60)))
            res = panelrect.check(d, size, [f'RNW={o_open},{closed_p}'], [f'RNW={everything},{closed_p}', f'BUG={plain},{closed_p}'], ['RNW'])
            self.assertEqual(res[1], 2, res[0])
            self.assertIn('unstable', res[0][-1])

    def test_check_is_not_comparable_without_its_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            self.panels(d, names=('RNW', 'BUG'))
            closed, frame = self.scene()
            closed_p = self.png(d, 'closed.png', closed)
            r_open = self.png(d, 'r_open.png', put(frame, 10, 10, 30, 20, (20, 40, 60)))
            o_open = self.png(d, 'o_open.png', put(frame, 10, 10, 30, 20, (200, 200, 200)))
            size = (self.W, self.H)
            good, retail = [f'RNW={o_open},{closed_p}'], [f'RNW={r_open},{closed_p}', f'BUG={r_open},{closed_p}']
            self.assertEqual(panelrect.check(d, size, good, retail, ['RNW'])[1], 0)
            self.assertEqual(panelrect.check(d, size, good, retail)[1], 2)                 # the default is the G3 set: four missing
            self.assertEqual(panelrect.check(d, size, good, [], ['RNW'])[1], 2)             # no retail shots: no judgment
            self.assertEqual(panelrect.check(d, size, good, retail, ['RNW', 'BUG'])[1], 2)  # a required panel missing
            self.assertEqual(panelrect.check(d, size, [f'PIT={o_open},{closed_p}'], [f'PIT={r_open},{closed_p}'], ['PIT'])[1], 2)  # no rectangle
            self.assertEqual(panelrect.check(d, (32, 32), good, retail, ['RNW'])[1], 2)     # another size
            self.assertEqual(panelrect.check(d, size, [], [], [])[1], 2)
            self.assertEqual(panelrect.check(os.path.join(d, 'none'), size, good, retail, ['RNW'])[1], 2)
            self.assertEqual(panelrect.check(d, size, ['NOPE=a,b'], [])[1], 2)

    def test_content_needs_its_stored_reference(self):
        with tempfile.TemporaryDirectory() as d:
            self.panels(d)
            closed, frame = self.scene()
            shot_p = self.png(d, 'shot.png', put(frame, 10, 10, 30, 20, (200, 200, 200)))
            size = (self.W, self.H)
            refs = os.path.join(d, 'refs')
            os.makedirs(refs)
            res = panelrect.content(d, size, refs, [f'BUG={shot_p}'], require=['BUG'])
            self.assertEqual(res[1], 2, res[0])
            self.assertIn('not_available_64x48.png', res[0][-1])
            for kind in ('not_available', 'credits', 'rnw_page'):
                self.assertEqual(panelrect.main(['crop', shot_p, '--rect', '10,10,30,20', '--out', os.path.join(refs, f'{kind}_64x48.png')]), 0)
                if kind == 'not_available':
                    res = panelrect.content(d, size, refs, [f'BUG={shot_p}', f'HELP={shot_p}'], require=['BUG', 'HELP'])
                    self.assertEqual(res[1], 0, res[0])
                    self.assertTrue(res[0][-1].endswith('NOT G3: subset'), res[0])
                    # SUPPORT's route is refused at ServerInfo: it shows the no-route view, the same reference as BUG and HELP
                    res = panelrect.content(d, size, refs, [f'SUPPORT={shot_p}'], require=['SUPPORT'])
                    self.assertEqual(res[1], 0, res[0])
                    self.assertIn('not_available_64x48.png', res[0][0])
                    self.assertEqual(panelrect.content(d, size, refs, [f'CREDITS={shot_p}'], require=['CREDITS'])[1], 2)   # not stored yet
                    self.assertEqual(panelrect.content(d, size, refs, [f'RNW={shot_p}'], require=['RNW'])[1], 2)           # not stored yet
            # a view with another reason line is no pass for SUPPORT either (no route_blocked reference exists any more)
            blocked_p = self.png(d, 'blocked.png', put(put(frame, 10, 10, 30, 20, (200, 200, 200)), 12, 22, 20, 3, (180, 180, 60)))
            self.assertEqual(panelrect.content(d, size, refs, [f'SUPPORT={blocked_p}'], require=['SUPPORT'])[1], 1)
            self.assertEqual(panelrect.content(d, size, refs, [f'BUG={blocked_p}'], require=['BUG'])[1], 1)
            self.assertFalse(os.path.exists(os.path.join(refs, 'route_blocked_64x48.png')))
            allshots = [f'{n}={shot_p}' for n in G3]
            res = panelrect.content(d, size, refs, allshots)                           # default --require: the G3 set
            self.assertEqual(res[1], 0, res[0])
            self.assertNotIn('NOT G3', res[0][-1])
            self.assertEqual(panelrect.content(d, size, refs, [f'BUG={shot_p}'])[1], 2)     # the default needs all five
            other = self.png(d, 'other.png', put(frame, 10, 10, 30, 20, (30, 90, 30)))
            self.assertEqual(panelrect.content(d, size, refs, [f'BUG={other}'], require=['BUG'])[1], 1)
            self.assertEqual(panelrect.content(d, size, refs, [f'PIT={shot_p}'], require=[])[1], 2)   # PIT: no kind
            self.assertEqual(panelrect.content(d, size, refs, [], require=[])[1], 2)
            self.assertEqual(panelrect.main(['crop', shot_p, '--rect', '60,10,30,20', '--out', os.path.join(d, 'x.png')]), 2)

    def test_relate_same_differ_and_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            self.panels(d, names=('BUG',))
            closed = solid(self.W, self.H, (10, 10, 10))
            a = self.png(d, 'a.png', put(closed, 10, 10, 30, 20, (200, 200, 200)))
            b = self.png(d, 'b.png', put(closed, 10, 10, 30, 20, (200, 200, 200)))
            c = self.png(d, 'c.png', put(closed, 10, 10, 30, 20, (50, 120, 50)))
            size = (self.W, self.H)
            self.assertEqual(panelrect.relate(d, size, 'BUG', [f'BUG={a},HELP={b}'], [f'BUG={a},CREDITS={c}'])[1], 0)
            self.assertEqual(panelrect.relate(d, size, 'BUG', [f'BUG={a},CREDITS={c}'], [])[1], 1)
            self.assertEqual(panelrect.relate(d, size, 'BUG', [], [f'BUG={a},HELP={b}'])[1], 1)
            res = panelrect.relate(d, size, 'BUG', [], [])
            self.assertEqual(res[1], 2)
            self.assertIn('NOTHING COMPARED', res[0][0])
            self.assertEqual(panelrect.relate(d, size, 'RNW', [], [])[1], 2)

    def test_bmp_shots_are_read_as_rgb(self):
        import struct
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'x.bmp')
            w, h = 2, 1
            row = bytes([30, 20, 10, 60, 50, 40])                # B G R, B G R
            with open(path, 'wb') as f:
                f.write(b'BM' + struct.pack('<IHHI', 54 + 8, 0, 0, 54) + struct.pack('<IiiHHIIiiII', 40, w, h, 1, 24, 0, 8, 0, 0, 0, 0)
                        + row + b'\0\0')
            self.assertEqual(panelrect.read_image(path)[3][0], bytes([10, 20, 30, 40, 50, 60]))

    def test_size_and_spec_arguments(self):
        self.assertEqual(panelrect.parse_size('1280x1024'), (1280, 1024))
        with self.assertRaises(ValueError):
            panelrect.parse_size('1280')
        with self.assertRaises(ValueError):
            panelrect.pair_spec('NOPE=a,b')


if __name__ == '__main__':
    unittest.main()
