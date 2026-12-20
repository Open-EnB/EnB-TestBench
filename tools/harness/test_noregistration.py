"""Tests of noregistration.py (the AUTH-03 check) on synthetic run folders, and the pin that its patterns are the
scenario's `expect-no antprox` lines. No client, no game data.

python -m unittest tools/harness/test_noregistration.py
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import noregistration  # noqa: E402

SERVER_LOG = ('t=0 #1 server -- scenario "charselect_two", listening on 127.100.1.2\n'
              't=10 #2 auth#1 -- connected\n'
              't=11 #3 auth#1 <- GET /AuthLogin password=(not logged) serviceid=2184 username=tester version=2.5\n'
              't=11 #4 auth#1 -> 200 Valid=TRUE Ticket=testbench-1\n'
              't=12 #5 auth#2 <- GET /ServerInfo\n'
              't=12 #6 auth#2 -> 404\n'
              't=13 #7 auth#3 <- POST /misc/touchsession.jsp lkey=(not logged)\n'
              't=14 #8 global#1 <- VERSION_REQUEST (0x0000) 8 bytes | 0000002a00000000\n')


def frame(f, *windows):
    return json.dumps({'f': f, 'ms': f * 16, 'ui': {'windows': list(windows), 'focus': '', 'cursor': [0, 0]}})


DETNET_OK = 'detnet: hooks installed\n'       # detnet.log as a client under the test profile leaves it: no ini opened
STATE = '\n'.join([frame(1), frame(2, 'LoginInterface'), frame(3, 'LoginInterface', 'Gadget::Button')]) + '\n'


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

    def good(self):
        self.put('testserver.log', SERVER_LOG)
        self.put('state.jsonl', STATE)


class CheckTest(Case):
    def test_clean_run_passes_without_counting_the_server_log(self):
        """H2: nothing routes retail's regserverurl to the test server, so a quiet log proves nothing: the item is
        left out of the count and reported NOT COMPARABLE, unless the caller says the requests would reach it."""
        self.good()
        self.assertEqual(noregistration.check(self.run_dir), ('PASS', 2, 2, [], ['server-log=NOT-COMPARABLE']))
        self.put('detnet.log', DETNET_OK)
        self.assertEqual(noregistration.check(self.run_dir, server_routed=True), ('PASS', 3, 3, [], ['server-log=routed']))

    def test_other_account_server_routes_fail(self):
        self.put('state.jsonl', STATE)
        for path in ('/Register', '/reg/complete', '/registration/post', '/misc/rg_regdata.ini', '/'):
            self.put('testserver.log', SERVER_LOG + f't=20 #9 auth#4 <- POST {path} a=b\n')
            verdict, clean, _, fails, notes = noregistration.check(self.run_dir)
            self.assertEqual((verdict, clean, fails), ('FAIL', 2, ['server-log']), path)
            self.assertEqual(noregistration.check(self.run_dir, server_routed=True)[:3], ('FAIL', 2, 3), path)
            self.assertIn(path, notes[0])

    def test_a_line_naming_the_registration_server_fails(self):
        self.put('state.jsonl', STATE)
        for word in ('regserverurl', 'rg_regdata.ini', 'Registration'):
            self.put('testserver.log', SERVER_LOG + f't=20 #9 server -- {word} asked\n')
            self.assertEqual(noregistration.check(self.run_dir)[3], ['server-log'], word)

    def test_known_routes_and_a_404_alone_do_not_fail(self):
        self.put('state.jsonl', STATE)
        self.put('testserver.log', SERVER_LOG + 't=20 #9 auth#5 <- GET /some/base/ServerInfo\nt=20 #10 auth#5 -> 404\n'
                                   't=21 #11 auth#6 <- GET /x/touchsession.jsp\nt=22 #12 auth#7 <- POST /base/AuthLogin a=b\n')
        self.assertEqual(noregistration.check(self.run_dir)[0], 'PASS')

    def test_a_registration_window_fails_even_after_the_login_screen(self):
        self.put('testserver.log', SERVER_LOG)
        self.put('state.jsonl', STATE + frame(9, 'RegistrationInterface') + '\n')
        verdict, clean, _, fails, notes = noregistration.check(self.run_dir)
        self.assertEqual((verdict, clean, fails), ('FAIL', 1, ['no-registration']))
        self.assertEqual(notes, ['server-log=NOT-COMPARABLE', 'frame 9: window RegistrationInterface'])

    def test_registration_first_fails_both_ways(self):
        self.put('testserver.log', SERVER_LOG)
        self.put('state.jsonl', frame(1, 'RegistrationInterface') + '\n' + frame(2, 'RegistrationInterface') + '\n')
        verdict, clean, _, fails, notes = noregistration.check(self.run_dir)
        self.assertEqual((verdict, clean, fails), ('FAIL', 0, ['no-registration', 'login-screen']))
        self.assertIn('windows seen: RegistrationInterface', notes[2])

    def test_login_screen_never_drawn_fails(self):
        self.put('testserver.log', SERVER_LOG)
        self.put('state.jsonl', frame(1) + '\n' + frame(2, 'SplashScreen') + '\n')
        self.assertEqual(noregistration.check(self.run_dir)[3:], (['login-screen'], ['server-log=NOT-COMPARABLE', 'windows seen: SplashScreen']))

    def test_names_are_options(self):
        self.put('testserver.log', SERVER_LOG)
        self.put('state.jsonl', frame(1, 'FrontEnd::SignIn') + '\n' + frame(2, 'FrontEnd::Signup') + '\n')
        self.assertEqual(noregistration.check(self.run_dir, login='signin', registration='signup')[3], ['no-registration'])

    def test_nothing_is_never_a_pass(self):
        self.assertEqual(noregistration.check(self.run_dir)[:4], ('NOT-COMPARABLE', 0, 0, ['missing:testserver.log', 'missing:state.jsonl']))
        self.put('testserver.log', SERVER_LOG)
        self.assertEqual(noregistration.check(self.run_dir)[3], ['missing:state.jsonl'])
        self.put('state.jsonl', '{"f":1,"ms":0}\nnot json\n{"f":2,"ui":{"windows":"x"}}\n')
        self.assertEqual(noregistration.check(self.run_dir)[3], ['no-frames-in-state.jsonl'])

    def test_logs_in_sub_folders_are_read(self):
        self.put('testserver.log', SERVER_LOG, folder='ours-1')
        self.put('state.jsonl', STATE, folder='ours-1')
        self.assertEqual(noregistration.check(self.run_dir)[0], 'PASS')
        self.put('testserver.log', SERVER_LOG + 't=20 #9 auth#4 <- POST /Register\n', folder='ours-1')
        self.assertEqual(noregistration.check(self.run_dir)[0], 'FAIL')


class ServerRoutedTest(Case):
    """L2: --server-routed counts a clean server log only for a run that shows it was under the test profile (readonly.py's
    check, #108): detnet.log is evidence and neither network.ini nor auth.ini was opened."""

    def check(self, **kw):
        return noregistration.check(self.run_dir, server_routed=True, **kw)

    def test_no_detnet_log_is_not_comparable(self):
        self.good()
        verdict, clean, checked, fails, notes = self.check()
        self.assertEqual((verdict, clean, checked, fails), ('NOT-COMPARABLE', 0, 0, ['server-routed-unproven']))
        self.assertIn('no detnet.log in the run', notes[0])

    def test_detnet_log_that_cannot_show_an_absence(self):
        self.good()
        for text, why in (('', 'detnet.log empty'), ('something else\n', 'lacks "detnet: hooks installed"'),
                          (DETNET_OK + 'detnet: the ini files are read as they are\n', 'lacks the file imports')):
            self.put('detnet.log', text)
            verdict, _, _, fails, notes = self.check()
            self.assertEqual((verdict, fails), ('NOT-COMPARABLE', ['server-routed-unproven']), text)
            self.assertIn(why, notes[0])

    def test_an_opened_ini_means_the_client_is_not_under_the_profile(self):
        self.good()
        self.put('detnet.log', DETNET_OK + 'C:\\x\\network.ini: served from memory with\n')
        verdict, _, _, fails, notes = self.check()
        self.assertEqual((verdict, fails), ('NOT-COMPARABLE', ['server-routed-unproven']))
        self.assertIn('network.ini opened', notes[0])
        self.put('detnet.log', DETNET_OK)                      # opened per the proxy's own log, not detnet's
        self.put('events.log', 'load: C:\\x\\ini\\auth.ini = ok\n')
        self.assertIn('auth.ini opened', self.check()[4][0])

    def test_a_hit_fails_with_or_without_the_evidence(self):
        self.put('state.jsonl', STATE)
        self.put('testserver.log', SERVER_LOG + 't=20 #9 auth#4 <- POST /Register\n')
        self.assertEqual(self.check()[:4], ('FAIL', 2, 3, ['server-log']))          # no detnet.log: a hit still fails
        self.put('detnet.log', DETNET_OK)
        self.assertEqual(self.check()[:4], ('FAIL', 2, 3, ['server-log']))

    def test_the_flag_changes_nothing_without_it(self):
        self.good()
        self.put('detnet.log', 'C:\\x\\auth.ini opened\n')
        self.assertEqual(noregistration.check(self.run_dir)[:3], ('PASS', 2, 2))


class CommandTest(Case):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = noregistration.main(['check', self.run_dir, *args])
        return rc, out.getvalue().strip().split('\n')

    def test_lines(self):
        self.good()
        self.assertEqual(self.run_cli(), (0, [f'RES PASS 2/2 exit=0 fail=[] run={self.run_dir} server-log=NOT-COMPARABLE']))
        self.put('detnet.log', DETNET_OK)
        self.assertEqual(self.run_cli('--server-routed'), (0, [f'RES PASS 3/3 exit=0 fail=[] run={self.run_dir} server-log=routed']))
        self.put('testserver.log', SERVER_LOG + 't=20 #9 auth#4 <- POST /Register\n')
        rc, lines = self.run_cli()
        self.assertEqual(rc, 1)
        self.assertTrue(lines[0].startswith(f'RES FAIL 2/3 exit=1 fail=[server-log] run={self.run_dir} testserver.log:9: '), lines[0])

    def test_not_comparable_line_and_missing_folder(self):
        self.assertEqual(self.run_cli(), (2, [f'RES NOT-COMPARABLE 0/0 exit=2 fail=[missing:testserver.log,missing:state.jsonl] run={self.run_dir}']))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = noregistration.main(['check', os.path.join(self.run_dir, 'nope')])
        self.assertEqual(rc, 2)
        self.assertIn('no-run-folder', out.getvalue())


class ScenarioPinTest(unittest.TestCase):
    """The scenario's expect-no antprox lines are this tool's patterns (one source of truth for what a registration
    request is), and the scenario is a probe: out of both default sets."""

    SCN = os.path.join(HERE, 'e2e', '_ts_noregistration.scn')

    def patterns(self):
        with open(self.SCN, encoding='utf-8') as f:
            return [m.group(1) for m in (re.match(r"expect-no antprox '(.*)'\s*$", l) for l in f) if m]

    def test_patterns_match_the_scenario(self):
        self.assertEqual(self.patterns(), [noregistration.REQUEST, noregistration.NAMED])

    def test_scenario_parses_and_is_not_in_the_default_set(self):
        sys.path.insert(0, os.path.dirname(HERE))
        import e2e
        sc = e2e.load('_ts_noregistration')
        self.assertEqual([s['op'] for s in sc['steps']].count('expect-no'), 3)
        for live in (False, True):
            self.assertNotIn('_ts_noregistration', e2e.scenario_names(live))


if __name__ == '__main__':
    unittest.main()
