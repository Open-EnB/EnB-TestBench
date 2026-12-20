"""Tests of uiafter.py (the state log's ui.windows after a server-log line) on synthetic run folders.

python -m unittest tools/harness/test_uiafter.py
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import uiafter  # noqa: E402

LOG = ('t=0 #1 server -- scenario "drop_master_join"\n'
       't=1000 #2 master#1 <- MASTER_JOIN (0x0035) 68 bytes\n'
       't=1000 #3 master#1 -- drop: closed by the server at client message 1st MASTER_JOIN (0x0035), not answered\n'
       't=3000 #4 auth#2 <- GET /AuthLogin password=(not logged) serviceid=2184 username=tester version=2.5\n')
AFTER = r'master#1 -- drop: closed'


def frame(f, ms, *windows):
    return json.dumps({'f': f, 'ms': ms, 'ui': {'windows': list(windows), 'focus': '', 'cursor': [0, 0]}})


def state(*frames):
    return '\n'.join(frames) + '\n'


GOOD = state(frame(1, 16, 'LoginInterface'), frame(60, 990, 'AvatarSelectionInterface'),
             frame(70, 1100, 'LoadingInterface'), frame(200, 3100, 'AvatarSelectionInterface'))


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.run_dir = self._tmp.name

    def put(self, name, text, folder=None):
        d = os.path.join(self.run_dir, folder) if folder else self.run_dir
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), 'w', encoding='utf-8', newline='') as f:
            f.write(text)

    def good(self, states=GOOD):
        self.put('testserver.log', LOG)
        self.put('state.jsonl', states)


class CheckTest(Case):
    def test_login_screen_before_the_drop_is_not_read(self):
        """The first frame holds LoginInterface at ms 16, before the drop at t=1000: only later frames count."""
        self.good()
        verdict, clean, checked, fails, notes = uiafter.check(self.run_dir, AFTER, no_window=['Login'])
        self.assertEqual((verdict, clean, checked, fails), ('PASS', 1, 1, []))
        self.assertEqual(notes, ['after t=1000 (2 frames)', 'coverage: open-ended'])

    def test_login_screen_back_after_the_drop_fails(self):
        self.good(GOOD + frame(300, 4000, 'LoginInterface') + '\n')
        verdict, clean, _, fails, notes = uiafter.check(self.run_dir, AFTER, no_window=['login'])
        self.assertEqual((verdict, clean, fails), ('FAIL', 0, ['no-window:login']))
        self.assertEqual(notes[2], 'frame 300: window LoginInterface')

    def test_the_frame_at_the_line_counts(self):
        self.good(state(frame(1, 16), frame(2, 1000, 'LoginInterface')))
        self.assertEqual(uiafter.check(self.run_dir, AFTER, no_window=['Login'])[0], 'FAIL')

    def test_window_must_appear(self):
        self.good()
        self.assertEqual(uiafter.check(self.run_dir, AFTER, window=['AvatarSelection'])[:4], ('PASS', 1, 1, []))
        verdict, clean, checked, fails, _ = uiafter.check(self.run_dir, AFTER, window=['Sector'], no_window=['Login'])
        self.assertEqual((verdict, clean, checked, fails), ('FAIL', 1, 2, ['window:Sector']))

    def test_not_comparable_cases(self):
        def one(**kw):
            r = uiafter.check(self.run_dir, kw.pop('after', AFTER), **dict({'no_window': ['Login']}, **kw))
            return r[0], r[3]
        self.assertEqual(one()[0], 'NOT-COMPARABLE')                                  # nothing there
        self.put('testserver.log', LOG)
        self.assertEqual(one(), ('NOT-COMPARABLE', ['missing:state.jsonl']))
        self.put('state.jsonl', GOOD)
        self.assertEqual(one(after='no such line'), ('NOT-COMPARABLE', ['no-line-matches']))
        self.assertEqual(one(no_window=[]), ('NOT-COMPARABLE', ['no-window-asked']))
        self.put('state.jsonl', state(frame(1, 0, 'LoginInterface'), frame(2, 0)))
        self.assertEqual(one(), ('NOT-COMPARABLE', ['no-virtual-ms']))
        self.put('state.jsonl', state(frame(1, 16), frame(2, 500)))
        self.assertEqual(one(), ('NOT-COMPARABLE', ['no-frame-after']))
        self.put('state.jsonl', GOOD)
        self.put('state_clock.json', '{}')
        self.assertEqual(one(), ('NOT-COMPARABLE', ['real-clock-state-log']))

    def test_sub_folder_logs(self):
        self.put('testserver.log', LOG, folder='ours-1')
        self.put('state.jsonl', GOOD, folder='ours-1')
        self.assertEqual(uiafter.check(self.run_dir, AFTER, no_window=['Login'])[0], 'PASS')


class UntilTest(Case):
    """L3: --until bounds the window and the state log must reach it; without it the coverage is open-ended."""

    def test_window_is_bounded_and_covered(self):
        # the login screen is back at ms 4000, after the sign-in line at t=3000 that --until names: not read
        self.good(GOOD + frame(300, 4000, 'LoginInterface') + '\n')
        verdict, clean, checked, fails, notes = uiafter.check(self.run_dir, AFTER, no_window=['Login'], until='auth#2 <- GET /AuthLogin')
        self.assertEqual((verdict, clean, checked, fails), ('PASS', 1, 1, []))
        self.assertEqual(notes, ['after t=1000 until t=3000 (1 frames)'])       # the frame at 3100 is past it too: only 1100 is in

    def test_a_login_screen_inside_the_window_fails(self):
        self.good(GOOD + frame(250, 2500, 'LoginInterface') + '\n')
        verdict, _, _, fails, notes = uiafter.check(self.run_dir, AFTER, no_window=['Login'], until='auth#2 <- GET /AuthLogin')
        self.assertEqual((verdict, fails), ('FAIL', ['no-window:Login']))
        self.assertEqual(notes[1], 'frame 250: window LoginInterface')

    def test_the_state_log_must_reach_the_until_line(self):
        self.good(state(frame(1, 16), frame(70, 1100, 'LoadingInterface'), frame(80, 2900, 'LoadingInterface')))
        verdict, _, _, fails, notes = uiafter.check(self.run_dir, AFTER, no_window=['Login'], until='auth#2 <- GET /AuthLogin')
        self.assertEqual((verdict, fails), ('NOT-COMPARABLE', ['state-log-ends-before-until']))
        self.assertIn('t=3000', notes[0])
        self.assertIn('2900', notes[0])
        self.good(state(frame(1, 16), frame(70, 1100, 'LoadingInterface'), frame(80, 3000, 'LoadingInterface')))   # at the line: covered
        self.assertEqual(uiafter.check(self.run_dir, AFTER, no_window=['Login'], until='auth#2 <- GET /AuthLogin')[0], 'PASS')

    def test_until_must_be_a_later_line(self):
        self.good()
        verdict, _, _, fails, _ = uiafter.check(self.run_dir, AFTER, no_window=['Login'], until='no such line')
        self.assertEqual((verdict, fails), ('NOT-COMPARABLE', ['no-until-line']))
        # a line before the --after line does not count (MASTER_JOIN is at t=1000 too, but before the drop line)
        verdict, _, _, fails, _ = uiafter.check(self.run_dir, AFTER, no_window=['Login'], until='MASTER_JOIN \\(0x0035\\)')
        self.assertEqual((verdict, fails), ('NOT-COMPARABLE', ['no-until-line']))

    def test_command_line(self):
        self.good()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = uiafter.main(['check', self.run_dir, '--after', AFTER, '--until', 'auth#2 <- GET', '--no-window', 'Login'])
        self.assertEqual(rc, 0)
        self.assertEqual(out.getvalue().strip(), f'RES PASS 1/1 exit=0 fail=[] run={self.run_dir} after t=1000 until t=3000 (1 frames)')
        self.assertNotIn('open-ended', out.getvalue())


class CommandTest(Case):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = uiafter.main(['check', self.run_dir, *args])
        return rc, out.getvalue().strip().split('\n')

    def test_lines(self):
        self.good()
        self.assertEqual(self.run_cli('--after', AFTER, '--no-window', 'Login'),
                         (0, [f'RES PASS 1/1 exit=0 fail=[] run={self.run_dir} after t=1000 (2 frames) coverage: open-ended']))
        self.put('state.jsonl', GOOD + frame(300, 4000, 'LoginInterface') + '\n')
        rc, lines = self.run_cli('--after', AFTER, '--no-window', 'Login')
        self.assertEqual(rc, 1)
        self.assertTrue(lines[0].startswith(f'RES FAIL 0/1 exit=1 fail=[no-window:Login] run={self.run_dir}'), lines[0])
        rc, lines = self.run_cli('--after', 'nothing like it', '--no-window', 'Login')
        self.assertEqual(rc, 2)
        self.assertTrue(lines[0].startswith('RES NOT-COMPARABLE 0/0 exit=2 fail=[no-line-matches]'), lines[0])


if __name__ == '__main__':
    unittest.main()
