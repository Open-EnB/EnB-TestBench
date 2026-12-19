"""Unit tests for the per-user roots e2e gives a client (userroots.py, e2e.Session's use of it) and the report of a
client's early exit (contract 1.4 C-PRC-8, appendix C 1; T1). No game client is run: the process is a fake.

    python -m unittest discover -s tools/harness -p "test_userroots.py"
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import clientrun  # noqa: E402
import e2e  # noqa: E402
import userroots  # noqa: E402

KINDS = clientrun.USER_ROOT_KINDS
INHERITED = {'ENB_USER_ROOT': r'C:\inherited\user', 'ENB_TEMP_ROOT': r'C:\inherited\temp',
             'ENB_CREATOR_DIR': r'C:\inherited\creator'}


class RootsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.base = os.path.join(self.tmp, 'inst', 'unit')        # the instance's base folder
        os.makedirs(os.path.join(self.base, 'release'))
        self.pointer = os.path.join(self.base, userroots.POINTER)

    def tearDown(self):
        self._tmp.cleanup()

    def launch(self, run, kind='next-transitional', retail=False, restore=True, env=None, override=None):
        """One launch's env, notes; run is the run folder's name; the creator folder is the run's own."""
        out = os.path.join(self.tmp, run)
        creator = os.path.join(out, 'creator')
        os.makedirs(creator, exist_ok=True)
        env = dict(env or {}, D3D8SHOT_CREATOR_DIR=creator)
        if restore:
            userroots.forget(self.pointer)
        notes = userroots.apply(env, kind, retail, KINDS, out, creator, restore, self.pointer, override)
        return env, notes, out

    def test_the_kind_list(self):
        self.assertEqual(KINDS, ('next-transitional',))
        self.assertTrue(userroots.honours('next-transitional', False, KINDS))
        for kind in ('client-exact', 'retail-net7', 'retail-ea', 'next-portable', None):
            self.assertFalse(userroots.honours(kind, False, KINDS), kind)
        self.assertFalse(userroots.honours('next-transitional', True, KINDS))     # a retail run never

    def test_set_only_for_a_kind_that_honours_them(self):
        env, notes, out = self.launch('run1')
        self.assertEqual(env['ENB_USER_ROOT'], os.path.join(out, 'user'))
        self.assertEqual(env['ENB_TEMP_ROOT'], os.path.join(out, 'temp'))
        for v in ('ENB_USER_ROOT', 'ENB_TEMP_ROOT'):
            self.assertTrue(os.path.isdir(env[v]))
            self.assertEqual(os.listdir(env[v]), [])
            self.assertNotIn(os.path.join(self.base, 'release'), env[v])     # outside the instance
        self.assertTrue(any('ENB_USER_ROOT=' + env['ENB_USER_ROOT'] in n and 'ENB_TEMP_ROOT=' in n
                            and 'ENB_CREATOR_DIR=' in n for n in notes), notes)
        for kind, retail in (('client-exact', True), ('retail-net7', True), ('next-portable', False), (None, False)):
            env, notes, out = self.launch('run-' + str(kind), kind=kind, retail=retail)
            for v in userroots.VARS:
                self.assertNotIn(v, env)
            self.assertFalse(os.path.exists(os.path.join(out, 'user')))
            self.assertEqual(set(env), {'D3D8SHOT_CREATOR_DIR'})          # nothing else added: unchanged

    def test_creator_dir_is_d3d8shot_creator_dir(self):
        env, _, _ = self.launch('run1')
        self.assertEqual(env['ENB_CREATOR_DIR'], env['D3D8SHOT_CREATOR_DIR'])
        env2, _, _ = self.launch('run2', restore=False)                 # per launch, even when the roots carry over
        self.assertEqual(env2['ENB_CREATOR_DIR'], env2['D3D8SHOT_CREATOR_DIR'])
        self.assertNotEqual(env2['ENB_CREATOR_DIR'], env['ENB_CREATOR_DIR'])

    def test_fresh_with_a_restore(self):
        env1, _, _ = self.launch('run1')
        with open(os.path.join(env1['ENB_USER_ROOT'], 'enb_client.log'), 'w') as f:
            f.write('x')
        env2, notes, out2 = self.launch('run2')                          # --separate: a restore, a run folder each
        self.assertEqual(env2['ENB_USER_ROOT'], os.path.join(out2, 'user'))
        self.assertEqual(os.listdir(env2['ENB_USER_ROOT']), [])
        self.assertTrue(any('fresh' in n for n in notes))

    def test_carried_over_without_a_restore(self):
        env1, _, _ = self.launch('run1')
        with open(os.path.join(env1['ENB_USER_ROOT'], 'enb_client.log'), 'w') as f:
            f.write('x')
        env2, notes, _ = self.launch('run2', restore=False)
        self.assertEqual((env2['ENB_USER_ROOT'], env2['ENB_TEMP_ROOT']),
                         (env1['ENB_USER_ROOT'], env1['ENB_TEMP_ROOT']))
        self.assertTrue(any('carried over' in n for n in notes), notes)
        env3, _, _ = self.launch('run3', restore=False)                 # and on: still the first launch's
        self.assertEqual(env3['ENB_USER_ROOT'], env1['ENB_USER_ROOT'])
        env4, _, out4 = self.launch('run4')                              # a restore ends the carry
        self.assertEqual(env4['ENB_USER_ROOT'], os.path.join(out4, 'user'))
        env5, _, _ = self.launch('run5', restore=False)
        self.assertEqual(env5['ENB_USER_ROOT'], env4['ENB_USER_ROOT'])

    def test_no_restore_with_nothing_to_carry_is_fresh(self):
        env, notes, out = self.launch('run1', restore=False)
        self.assertEqual(env['ENB_USER_ROOT'], os.path.join(out, 'user'))
        self.assertTrue(any('no earlier launch' in n for n in notes), notes)
        with open(self.pointer, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['user'], env['ENB_USER_ROOT'])
        os.rmdir(env['ENB_TEMP_ROOT'])                                   # a carried folder gone: fresh again
        env2, _, out2 = self.launch('run2', restore=False)
        self.assertEqual(env2['ENB_USER_ROOT'], os.path.join(out2, 'user'))

    def test_a_restore_forgets_even_for_retail(self):
        self.launch('run1')
        self.assertTrue(os.path.exists(self.pointer))
        self.launch('run2', kind='client-exact', retail=True)            # the instance restored by a retail run
        self.assertFalse(os.path.exists(self.pointer))

    def test_inherited_stripped_for_retail(self):
        for kind in ('client-exact', 'retail-net7'):
            env, notes, _ = self.launch('run-' + kind, kind=kind, retail=True, env=INHERITED)
            for v in userroots.VARS:
                self.assertNotIn(v, env)
            text = '\n'.join(notes)
            self.assertIn('not passed', text)
            for value in INHERITED.values():
                self.assertNotIn(value, text)                            # named, never its value

    def test_inherited_overridden_for_an_honouring_kind(self):
        env, notes, out = self.launch('run1', env=INHERITED)
        self.assertEqual(env['ENB_USER_ROOT'], os.path.join(out, 'user'))
        self.assertEqual(env['ENB_TEMP_ROOT'], os.path.join(out, 'temp'))
        self.assertEqual(env['ENB_CREATOR_DIR'], env['D3D8SHOT_CREATOR_DIR'])
        text = '\n'.join(notes)
        self.assertIn('overridden', text)
        for value in INHERITED.values():
            self.assertNotIn(value, text)

    def test_other_variables_never_noted(self):
        env, notes, _ = self.launch('run1', env={'SOME_API_KEY': 'sk-secret-value'})
        self.assertEqual(env['SOME_API_KEY'], 'sk-secret-value')          # passed through, as before
        self.assertNotIn('sk-secret-value', '\n'.join(notes))

    def test_override_is_the_user_root_as_given(self):
        bad = os.path.join(self.tmp, 'a-file')
        open(bad, 'w').close()
        env, notes, out = self.launch('run1', override=os.path.join(bad, 'user'))
        self.assertEqual(env['ENB_USER_ROOT'], os.path.join(bad, 'user'))
        self.assertTrue(os.path.isdir(env['ENB_TEMP_ROOT']))
        self.assertFalse(os.path.exists(os.path.join(out, 'user')))
        self.assertFalse(os.path.exists(self.pointer))                   # never carried over
        self.assertTrue(any(userroots.OVERRIDE in n for n in notes))


class ExitReportTest(unittest.TestCase):
    LINE = r'enb: user folder setup failed: C:\x\a-file\user: 183 Cannot create a file when that file already exists.'

    def test_73_named_with_its_stderr(self):
        text = userroots.exit_report(73, self.LINE + '\r\n')
        self.assertTrue(text.startswith('the client exited (exit code 73: user folder setup failed)'), text)
        self.assertIn(self.LINE, text)

    def test_other_codes(self):
        self.assertEqual(userroots.exit_report(0, ''), 'the client exited (exit code 0); its stderr empty')
        self.assertIn('exit code 0xC0000005', userroots.exit_report(0xC0000005, ''))
        self.assertIn('not known', userroots.exit_report(None, ''))
        self.assertIn('not captured', userroots.exit_report(1, None))
        long = userroots.exit_report(1, 'x' * 2000)
        self.assertLess(len(long), 800)


class FakeClient:
    """A Popen that has ended: poll() is its exit code, after `late` polls that still say None (a client seen
    ending before its exit code is readable)."""
    def __init__(self, code, late=0):
        self.code, self.late = code, late

    def poll(self):
        if self.late:
            self.late -= 1
            return None
        return self.code


class FakeServer:
    def __init__(self, running=True):
        self.running = running

    def poll(self):
        return None if self.running else 0


class SessionEarlyExitTest(unittest.TestCase):
    """e2e.Session's early-exit report: a client that ends at once (U3a's setup failure, before any window) fails the
    session with its exit code and stderr, from the first liveness check, never a timeout."""

    def session(self, tmp, code, stderr):
        s = e2e.Session.__new__(e2e.Session)
        s.args = mock.Mock(testserver='replay')
        s.a = FakeServer()
        s.pid = 4242
        s.client_proc = FakeClient(code)
        s.client_handle = None
        s.stderr_path = os.path.join(tmp, 'client-stderr.txt')
        with open(s.stderr_path, 'w', encoding='utf-8') as f:
            f.write(stderr)
        s.stderr_file = open(s.stderr_path, 'ab')
        s.elog = open(os.path.join(tmp, 'e2e.log'), 'w', encoding='utf-8')
        return s

    def test_exit_73(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp, 73, ExitReportTest.LINE + '\n')
            try:
                with mock.patch.object(e2e, '_alive', return_value=False):
                    self.assertFalse(s.alive())
                    text = s.exit_report()
            finally:
                s.stderr_file.close()
                s.elog.close()
            self.assertTrue(text.startswith('the client exited (exit code 73: user folder setup failed)'), text)
            self.assertIn(ExitReportTest.LINE, text)
            with open(os.path.join(tmp, 'e2e.log'), encoding='utf-8') as f:
                log = f.read()
            self.assertIn('EARLY EXIT: the client exited (exit code 73', log)
            self.assertIn(ExitReportTest.LINE, log)

    def test_exit_code_read_once_the_client_has_ended(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp, 73, ExitReportTest.LINE + '\n')
            s.client_proc = FakeClient(73, late=3)
            try:
                with mock.patch.object(e2e, '_alive', return_value=False):
                    text = s.exit_report()
            finally:
                s.stderr_file.close()
                s.elog.close()
            self.assertTrue(text.startswith('the client exited (exit code 73: user folder setup failed)'), text)

    def test_server_gone_client_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp, None, '')
            s.a = FakeServer(running=False)
            try:
                with mock.patch.object(e2e, '_alive', return_value=True), mock.patch.object(e2e, 'EXIT_SETTLE', 0.2):
                    self.assertFalse(s.alive())
                    text = s.exit_report()
            finally:
                s.stderr_file.close()
                s.elog.close()
            self.assertIn('the test server exited', text)


if __name__ == '__main__':
    unittest.main()
