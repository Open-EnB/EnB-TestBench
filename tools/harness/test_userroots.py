"""Unit tests for the per-user roots e2e gives a client (userroots.py, e2e.Session's use of it) and the report of a
client's early exit (contract 1.4 C-PRC-8, appendix C 1; T1). No game client is run: the process is a fake.

    python -m unittest discover -s tools/harness -p "test_userroots.py"
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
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


class RootsFixture(unittest.TestCase):
    """An instance's base folder and launches of userroots.apply as e2e.Session makes them (no tests here)."""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.base = os.path.join(self.tmp, 'inst', 'unit')        # the instance's base folder
        os.makedirs(os.path.join(self.base, 'release'))
        self.pointer = os.path.join(self.base, userroots.POINTER)

    def tearDown(self):
        self._tmp.cleanup()

    def launch(self, run, kind='next-transitional', retail=False, restore=True, env=None, override=None):
        """One launch's env, notes; run is the run folder's name; the creator folder is the run's own. A restoring
        launch removes the record as Inst.prepare(restore=True) does (tools/test_clientrun.py tests that)."""
        out = os.path.join(self.tmp, run)
        creator = os.path.join(out, 'creator')
        os.makedirs(creator, exist_ok=True)
        env = dict(env or {}, D3D8SHOT_CREATOR_DIR=creator)
        if restore:
            userroots.forget(self.pointer)
        notes = userroots.apply(env, kind, retail, KINDS, out, creator, restore, self.pointer, override)
        return env, notes, out


class RootsTest(RootsFixture):
    def test_the_kind_list(self):
        self.assertEqual(KINDS, ('next-transitional', 'next-transitional-x64'))
        for kind in KINDS:
            self.assertTrue(userroots.honours(kind, False, KINDS), kind)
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


class RootsEdgeTest(RootsFixture):
    """Review of #82: absolute roots, a malformed record, a non-empty fresh root, unlisted kinds, the override."""

    def test_the_pointer_is_clientruns(self):
        self.assertEqual(userroots.POINTER, clientrun.Inst.USER_ROOTS_FILE)

    def test_relative_run_dir_gives_absolute_roots(self):
        old = os.getcwd()
        os.chdir(self.tmp)
        try:
            env = {'D3D8SHOT_CREATOR_DIR': 'creator'}
            userroots.apply(env, 'next-transitional', False, KINDS, os.path.join('rel', 'run1'), 'creator', True,
                            self.pointer)
        finally:
            os.chdir(old)
        for v in userroots.VARS:
            self.assertTrue(os.path.isabs(env[v]), (v, env[v]))
        self.assertEqual(env['ENB_USER_ROOT'], os.path.join(self.tmp, 'rel', 'run1', 'user'))
        with open(self.pointer, encoding='utf-8') as f:
            got = json.load(f)
        self.assertTrue(os.path.isabs(got['user']) and os.path.isabs(got['temp']))

    def test_a_malformed_record_gives_fresh_roots(self):
        real = os.path.join(self.tmp, 'kept')
        os.makedirs(os.path.join(real, 'user'))
        os.makedirs(os.path.join(real, 'temp'))
        bad = ['{not json', '[1, 2]', '"text"', '{"user": "x"}', '{"user": 1, "temp": 2}',
               json.dumps({'user': 'kept\\user', 'temp': 'kept\\temp'}),         # relative
               json.dumps({'user': os.path.join(real, 'user'), 'temp': os.path.join(real, 'gone')})]
        for n, content in enumerate(bad):
            with open(self.pointer, 'w', encoding='utf-8') as f:
                f.write(content)
            old = os.getcwd()
            os.chdir(self.tmp)                      # so a relative record would resolve, were it taken
            try:
                env, notes, out = self.launch(f'run{n}', restore=False)
            finally:
                os.chdir(old)
            self.assertEqual(env['ENB_USER_ROOT'], os.path.join(out, 'user'), content)
            self.assertTrue(any('no earlier launch' in x for x in notes), notes)

    def test_carried_record_not_rewritten(self):
        self.launch('run1')
        before = os.stat(self.pointer).st_mtime_ns
        os.utime(self.pointer, ns=(before - 10**9, before - 10**9))
        self.launch('run2', restore=False)
        self.assertEqual(os.stat(self.pointer).st_mtime_ns, before - 10**9)

    def test_a_non_empty_fresh_root_stops(self):
        out = os.path.join(self.tmp, 'run1')
        os.makedirs(os.path.join(out, 'user'))
        open(os.path.join(out, 'user', 'left.txt'), 'w').close()
        with self.assertRaises(SystemExit):
            self.launch('run1')

    def test_inherited_stripped_for_unlisted_kinds(self):
        for kind in ('next-portable', None):
            env, notes, _ = self.launch('run-' + str(kind), kind=kind, env=INHERITED)
            for v in userroots.VARS:
                self.assertNotIn(v, env)
            text = '\n'.join(notes)
            self.assertIn('not passed', text)
            for value in INHERITED.values():
                self.assertNotIn(value, text)

    def test_override_ignored_on_retail(self):
        bad = os.path.join(self.tmp, 'a-file')
        open(bad, 'w').close()
        for kind in ('client-exact', 'retail-net7'):
            env, notes, _ = self.launch('run-' + kind, kind=kind, retail=True, override=os.path.join(bad, 'user'))
            for v in userroots.VARS:
                self.assertNotIn(v, env)
            self.assertNotIn(userroots.OVERRIDE, '\n'.join(notes))


class NetProfileTest(unittest.TestCase):
    """ENB_NET_PROFILE=test by client kind (C-NET-9, section 3, contract 1.7): a per-kind table."""
    def test_table_is_the_transitional_kinds_only(self):
        self.assertEqual(clientrun.NET_PROFILE_KINDS, ('next-transitional', 'next-transitional-x64'))
        for kind in clientrun.NET_PROFILE_KINDS:
            env = {}
            notes = userroots.net_profile(env, kind, False, clientrun.NET_PROFILE_KINDS)
            self.assertEqual(env, {'ENB_NET_PROFILE': 'test'}, kind)
            self.assertEqual(len(notes), 1, kind)

    def test_real_table_never_sets_retail_client_exact_portable_or_unknown(self):
        for kind, retail in (('retail-net7', True), ('retail-ea', True), ('client-exact', True),
                             ('client-exact', False), ('next-portable', False), (None, False),
                             ('next-transitional', True)):
            env = {}
            self.assertEqual(userroots.net_profile(env, kind, retail, clientrun.NET_PROFILE_KINDS), [], kind)
            self.assertEqual(env, {}, kind)

    def test_real_table_keeps_a_caller_value(self):
        for value in ('other', 'test', ''):
            env = {'ENB_NET_PROFILE': value}
            userroots.net_profile(env, 'next-transitional', False, clientrun.NET_PROFILE_KINDS)
            self.assertEqual(env, {'ENB_NET_PROFILE': value})

    def test_listed_kind_gets_test(self):
        env = {'PATH': 'x'}
        notes = userroots.net_profile(env, 'next-transitional', False, ('next-transitional',))
        self.assertEqual(env['ENB_NET_PROFILE'], 'test')
        self.assertEqual(len(notes), 1)
        self.assertIn('ENB_NET_PROFILE=test', notes[0])

    def test_unlisted_and_retail_do_not(self):
        for kind, retail in (('next-native', False), ('next-transitional', True), (None, False)):
            env = {}
            self.assertEqual(userroots.net_profile(env, kind, retail, ('next-transitional',)), [])
            self.assertNotIn('ENB_NET_PROFILE', env)

    def test_caller_value_left_alone(self):
        env = {'ENB_NET_PROFILE': 'other'}
        notes = userroots.net_profile(env, 'next-transitional', False, ('next-transitional',))
        self.assertEqual(env['ENB_NET_PROFILE'], 'other')
        self.assertIn('kept', notes[0])
        env = {'ENB_NET_PROFILE': 'test'}            # for a kind not listed too: nothing touched
        self.assertEqual(userroots.net_profile(env, 'retail', True, ()), [])
        self.assertEqual(env, {'ENB_NET_PROFILE': 'test'})


class DisplayConfigTest(unittest.TestCase):
    """ENB_BACKBUFFER / ENB_GPU_ADAPTER passthrough, --det default for USER_ROOT_KINDS, and stripping for retail /
    client-exact (contract 1.8 C-HST-1, C-HST-6, C-PRC-8, TB-1)."""

    def test_next_transitional_det_defaults_backbuffer_and_preserves_caller(self):
        env = {}
        notes = userroots.display_config(env, 'next-transitional', False, KINDS, det=True)
        self.assertEqual(env, {'ENB_BACKBUFFER': '1280x1024'})
        self.assertTrue(any('ENB_BACKBUFFER=1280x1024' in n for n in notes), notes)

        env = {'ENB_BACKBUFFER': '1024x768', 'ENB_GPU_ADAPTER': '1'}
        notes = userroots.display_config(env, 'next-transitional', False, KINDS, det=True)
        self.assertEqual(env, {'ENB_BACKBUFFER': '1024x768', 'ENB_GPU_ADAPTER': '1'})
        self.assertTrue(any('ENB_BACKBUFFER' in n and 'kept' in n for n in notes), notes)
        self.assertTrue(any('ENB_GPU_ADAPTER' in n and 'kept' in n for n in notes), notes)
        # caller values not echoed in notes
        self.assertNotIn('1024x768', '\n'.join(notes))

    def test_next_transitional_non_det_does_not_default_backbuffer(self):
        env = {}
        notes = userroots.display_config(env, 'next-transitional', False, KINDS, det=False)
        self.assertEqual(env, {})
        self.assertEqual(notes, [])

        env = {'ENB_BACKBUFFER': '800x600', 'ENB_GPU_ADAPTER': 'AMD'}
        userroots.display_config(env, 'next-transitional', False, KINDS, det=False)
        self.assertEqual(env, {'ENB_BACKBUFFER': '800x600', 'ENB_GPU_ADAPTER': 'AMD'})

    def test_retail_and_client_exact_strip_both_and_never_default(self):
        for kind, retail in (('retail-net7', True), ('retail-ea', True), ('client-exact', True),
                             ('client-exact', False), ('next-transitional', True)):
            env = {'ENB_BACKBUFFER': '1920x1080', 'ENB_GPU_ADAPTER': '0', 'OTHER': 'keep'}
            notes = userroots.display_config(env, kind, retail, KINDS, det=True)
            self.assertEqual(env, {'OTHER': 'keep'}, (kind, retail))
            text = '\n'.join(notes)
            self.assertIn('not passed', text)
            self.assertNotIn('1920x1080', text)
            env2 = {}
            self.assertEqual(userroots.display_config(env2, kind, retail, KINDS, det=True), [], (kind, retail))
            self.assertEqual(env2, {}, (kind, retail))

    def test_unlisted_non_retail_preserves_caller_without_defaulting(self):
        for kind in ('next-portable', None):
            env = {}
            self.assertEqual(userroots.display_config(env, kind, False, KINDS, det=True), [])
            self.assertEqual(env, {})
            env2 = {'ENB_BACKBUFFER': '1280x720', 'ENB_GPU_ADAPTER': '0'}
            userroots.display_config(env2, kind, False, KINDS, det=True)
            self.assertEqual(env2, {'ENB_BACKBUFFER': '1280x720', 'ENB_GPU_ADAPTER': '0'})

    def test_native_binding_sets_roots_display_and_net_profile_for_non_retail(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kind in ('next-portable', 'next-transitional', None):
                out = os.path.join(tmp, f'run-{kind}')
                creator = os.path.join(out, 'creator')
                os.makedirs(creator, exist_ok=True)
                env = {'D3D8SHOT_CREATOR_DIR': creator}
                userroots.apply(env, kind, False, KINDS, out, creator, True, None, native=True)
                self.assertEqual(env['ENB_USER_ROOT'], os.path.abspath(os.path.join(out, 'user')))
                self.assertEqual(env['ENB_TEMP_ROOT'], os.path.abspath(os.path.join(out, 'temp')))
                self.assertEqual(env['ENB_CREATOR_DIR'], os.path.abspath(creator))
                userroots.display_config(env, kind, False, KINDS, det=False, native=True)
                self.assertEqual(env['ENB_BACKBUFFER'], '1280x1024')
                userroots.net_profile(env, kind, False, clientrun.NET_PROFILE_KINDS, native=True)
                self.assertEqual(env['ENB_NET_PROFILE'], 'test')
            # Retail and client-exact still stripped/refused even if native=True
            for kind, retail in (('retail-net7', True), ('client-exact', True), ('client-exact', False)):
                env = dict(INHERITED, ENB_BACKBUFFER='1024x768', ENB_GPU_ADAPTER='0')
                userroots.apply(env, kind, retail, KINDS, tmp, tmp, True, None, native=True)
                userroots.display_config(env, kind, retail, KINDS, det=True, native=True)
                userroots.net_profile(env, kind, retail, clientrun.NET_PROFILE_KINDS, native=True)
                for v in userroots.VARS + userroots.DISPLAY_VARS + (userroots.NET_PROFILE,):
                    self.assertNotIn(v, env, (kind, retail, v))


class ExitReportTest(unittest.TestCase):
    LINE = r'enb: user folder setup failed: C:\x\a-file\user: 183 Cannot create a file when that file already exists.'

    def test_73_named_with_its_stderr(self):
        text = userroots.exit_report(73, self.LINE + '\r\n')
        self.assertTrue(text.startswith('the client exited (exit code 73: user folder setup failed)'), text)
        self.assertIn(self.LINE, text)

    def test_78_named_beside_73(self):
        line = 'enb: server url refused: DETNET_AUTH_PORT missing'
        text = userroots.exit_report(78, line + '\r\n')
        self.assertTrue(text.startswith('the client exited (exit code 78: server URL refused (C-NET-9 (b)))'), text)
        self.assertIn(line, text)
        self.assertIn('73: user folder setup failed', userroots.exit_report(73, ''))      # 73 untouched
        self.assertEqual(set(userroots.EXIT_MEANING), {73, 78})
        self.assertEqual(userroots.exit_report(79, ''), 'the client exited (exit code 79); its stderr empty')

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

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.sessions = []

    def tearDown(self):
        for s in self.sessions:
            s.elog.close()
        self._tmp.cleanup()

    def session(self, code, stderr, testserver='replay', not_ours=None):
        s = e2e.Session.__new__(e2e.Session)
        s.args = mock.Mock(testserver=testserver)
        s.a = FakeServer()
        s.pid = 4242
        s.out = self.tmp
        s.client_proc = FakeClient(code)
        s.client_handle = None
        s.stderr_not_ours = not_ours
        s.stderr_path = os.path.join(self.tmp, 'client-stderr.txt')
        if stderr is not None:
            with open(s.stderr_path, 'w', encoding='utf-8') as f:
                f.write(stderr)
        s.elog = open(os.path.join(self.tmp, 'e2e.log'), 'w', encoding='utf-8')
        self.sessions.append(s)
        return s

    def log(self):
        self.sessions[-1].elog.flush()
        with open(os.path.join(self.tmp, 'e2e.log'), encoding='utf-8') as f:
            return f.read()

    def test_exit_73(self):
        s = self.session(73, ExitReportTest.LINE + '\n')
        with mock.patch.object(e2e, '_alive', return_value=False):
            self.assertFalse(s.alive())
            text = s.exit_report()
        self.assertTrue(text.startswith('the client exited (exit code 73: user folder setup failed)'), text)
        self.assertIn(ExitReportTest.LINE, text)
        log = self.log()
        self.assertIn('EARLY EXIT: the client exited (exit code 73', log)
        self.assertIn(ExitReportTest.LINE, log)

    def test_exit_code_read_once_the_client_has_ended(self):
        s = self.session(73, ExitReportTest.LINE + '\n')
        s.client_proc = FakeClient(73, late=3)
        with mock.patch.object(e2e, '_alive', return_value=False):
            text = s.exit_report()
        self.assertTrue(text.startswith('the client exited (exit code 73: user folder setup failed)'), text)

    def test_no_settle_without_a_process(self):
        s = self.session(None, '', testserver=None, not_ours='antprox')
        s.client_proc = None                    # antprox's client, no handle opened on it
        with mock.patch.object(e2e, '_alive', return_value=False), mock.patch.object(e2e, 'EXIT_SETTLE', 30.0):
            t0 = time.monotonic()
            text = s.exit_report()
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertIn('exit code not known', text)

    def test_server_gone_client_running(self):
        s = self.session(None, '')
        s.a = FakeServer(running=False)
        with mock.patch.object(e2e, '_alive', return_value=True), mock.patch.object(e2e, 'EXIT_SETTLE', 0.2):
            self.assertFalse(s.alive())
            text = s.exit_report()
        self.assertIn('the test server exited', text)

    def test_retail_says_why_not_captured(self):
        s = self.session(0xC0000005, None, not_ours='retail: its launch is left as it was')
        with mock.patch.object(e2e, '_alive', return_value=False):
            text = s.exit_report()
        self.assertIn('exit code 0xC0000005', text)
        self.assertIn('not captured (retail', text)
        self.assertFalse(os.path.exists(s.stderr_path))

    def test_antprox_quotes_its_enb_lines(self):
        s = self.session(73, None, testserver=None, not_ours='antprox')
        with open(os.path.join(self.tmp, 'antprox.out'), 'w', encoding='utf-8') as f:
            f.write('Replay server ready\n' + ExitReportTest.LINE + '\nClient exited\n')
        with mock.patch.object(e2e, '_alive', return_value=False):
            text = s.exit_report()
        self.assertIn("its stderr (its 'enb: ' lines in antprox.out): " + ExitReportTest.LINE, text)
        self.assertNotIn('Replay server ready', text)
        s2 = self.session(1, None, testserver=None, not_ours='antprox')
        with open(os.path.join(self.tmp, 'antprox.out'), 'w', encoding='utf-8') as f:
            f.write('Replay server ready\n')
        with mock.patch.object(e2e, '_alive', return_value=False):
            text = s2.exit_report()
        self.assertIn("not captured (under antprox it goes to antprox.out", text)

    def test_stderr_into_the_log_is_capped(self):
        big = ExitReportTest.LINE + '\n' + 'y' * (3 * 65536)
        s = self.session(73, big)
        with mock.patch.object(e2e, '_alive', return_value=False), mock.patch.object(e2e, 'STDERR_LOG_LIMIT', 4096):
            text = s.exit_report()
        self.assertLess(len(text), 800)
        log = self.log()
        self.assertLess(len(log), 4096 + 2000)
        self.assertIn('cut at 4096 bytes: the rest in ' + s.stderr_path, log)

    def test_read_capped(self):
        path = os.path.join(self.tmp, 'f.txt')
        with open(path, 'wb') as f:
            f.write(b'a' * 10 + b'b' * 10)
        self.assertEqual(e2e.read_capped(path, 10), ('a' * 10, True))
        self.assertEqual(e2e.read_capped(path, 10, tail=True), ('b' * 10, True))
        self.assertEqual(e2e.read_capped(path, 20), ('a' * 10 + 'b' * 10, False))
        self.assertEqual(e2e.read_capped(os.path.join(self.tmp, 'none'), 10), ('', False))


def _load_testserver_run():
    spec = importlib.util.spec_from_file_location(
        'testserver_run_t1', os.path.join(os.path.dirname(HERE), 'testserver', 'run.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# the middle process: e2e's place. Its stdout is the test's pipe (as detrun's is); it starts the "client" through
# launch_client and exits at once, the client still running.
MIDDLE = r"""
import importlib.util, json, os, sys
spec = importlib.util.spec_from_file_location('ts', sys.argv[1])
ts = importlib.util.module_from_spec(spec); spec.loader.exec_module(ts)
child = [os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'), '-c', sys.argv[2]]   # a GUI exe, as the client
if sys.argv[3] == 'stderr':
    with open(sys.argv[4], 'wb') as f:
        p = ts.launch_client(child, os.getcwd(), dict(os.environ), stderr=f)
else:
    p = ts.launch_client(child, os.getcwd(), dict(os.environ))
print('MIDDLE', p.pid, flush=True)
"""
# the "client" (pythonw: a GUI exe, as the client is): writes to its stdout and stderr where it has them, stays a
# while, exits 73
CHILD = (r"import os, sys, time" + "\n"
         r"for fd, b in ((1, b'LEAK-STDOUT\n'), (2, b'enb: user folder setup failed: X: 3 path\n')):" + "\n"
         r"    try: os.write(fd, b)" + "\n"
         r"    except OSError: pass" + "\n"
         r"time.sleep(4); sys.exit(73)")


class LaunchClientTest(unittest.TestCase):
    """tools/testserver/run.py launch_client with real processes: with stderr, the file gets it and the client
    inherits neither e2e's stdin nor its stdout (detrun's pipe); without, nothing is given or inherited."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.ts = _load_testserver_run()

    def tearDown(self):
        self._tmp.cleanup()

    def through_a_pipe(self, mode):
        """Runs MIDDLE with its stdout a pipe; (what the pipe got, seconds until it closed, stderr file)."""
        err = os.path.join(self.tmp, 'client-stderr.txt')
        t0 = time.monotonic()
        r = subprocess.run([sys.executable, '-c', MIDDLE, self.ts.__file__, CHILD, mode, err],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=30)
        took = time.monotonic() - t0
        pid = int(r.stdout.split()[1])
        _wait_gone(pid)
        return r.stdout, took, err

    def test_stderr_captured_stdout_not_inherited(self):
        out, took, err = self.through_a_pipe('stderr')
        self.assertNotIn(b'LEAK-STDOUT', out)
        self.assertLess(took, 3.5)          # the pipe closed with the middle process, not with the client
        with open(err, 'rb') as f:
            self.assertEqual(f.read(), b'enb: user folder setup failed: X: 3 path\n')

    def test_no_stderr_given_nothing_inherited(self):
        out, took, err = self.through_a_pipe('none')
        self.assertNotIn(b'LEAK-STDOUT', out)
        self.assertLess(took, 3.5)
        self.assertFalse(os.path.exists(err))

    def test_exit_73_and_the_report(self):
        err = os.path.join(self.tmp, 'client-stderr.txt')
        quick = (r"import os, sys; os.write(2, b'enb: user folder setup failed: X: 3 path\n'); sys.exit(73)")
        with open(err, 'wb') as f:
            p = self.ts.launch_client([sys.executable, '-c', quick], self.tmp, dict(os.environ), stderr=f)
        p.wait(30)
        s = e2e.Session.__new__(e2e.Session)
        s.args, s.a, s.pid, s.out = mock.Mock(testserver='replay'), FakeServer(), p.pid, self.tmp
        s.client_proc, s.client_handle, s.stderr_not_ours, s.stderr_path = p, None, None, err
        s.elog = open(os.path.join(self.tmp, 'e2e.log'), 'w', encoding='utf-8')
        try:
            self.assertFalse(s.alive())
            text = s.exit_report()
        finally:
            s.elog.close()
        self.assertEqual(text, 'the client exited (exit code 73: user folder setup failed); its stderr: '
                               'enb: user folder setup failed: X: 3 path')


def _wait_gone(pid, seconds=15):
    end = time.monotonic() + seconds
    while e2e._alive(pid) and time.monotonic() < end:
        time.sleep(0.1)


if __name__ == '__main__':
    unittest.main()
