"""route_run.py, and what the harness does where there is no Windows: no client and no test server is started."""
import argparse
import os
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camchan      # noqa: E402
import clientrun    # noqa: E402
import e2e          # noqa: E402
import msglisten    # noqa: E402
import route_run    # noqa: E402

POSIX = mock.patch.object(clientrun, 'os', types.SimpleNamespace(name='posix'))


def scenario(steps, **keys):
    return dict({'name': 's', 'timeout': 30, 'steps': [dict({'line': 's.scn:1'}, **s) for s in steps]}, **keys)


class CameraFileTest(unittest.TestCase):
    def test_a_new_file_of_zeros_for_every_run(self):
        with tempfile.TemporaryDirectory() as d:
            one, two = camchan.CameraChannel(folder=d), camchan.CameraChannel(folder=d)
            try:
                self.assertNotEqual(one.name, two.name)
                self.assertEqual(os.path.getsize(one.name), camchan.SIZE)
                one.publish(b'frame 2 view 0 of 1:')
                self.assertEqual(one.raw(), b'frame 2 view 0 of 1:')
                with open(one.name, 'rb') as f:
                    self.assertIn(b'frame 2 view 0 of 1:', f.read())     # what another process maps
                self.assertEqual(two.raw(), b'')
            finally:
                one.close()
                two.close()

    def test_an_earlier_block_is_never_reused(self):
        with tempfile.TemporaryDirectory() as d:
            camchan.CameraChannel(name='block', folder=d).close()
            with self.assertRaises(FileExistsError):
                camchan.CameraChannel(name='block', folder=d)


class KeysOffWindowsTest(unittest.TestCase):
    def test_a_key_that_is_not_known_is_refused(self):
        with POSIX:
            self.assertRaises(ValueError, clientrun.scan_code, 0x5B)
            self.assertRaises(ValueError, clientrun.char_key, '!')
            self.assertRaises(ValueError, clientrun.char_key, '\u00e9')

    def test_text_needs_no_window(self):
        sent = []
        with POSIX:
            clientrun.post_step(0, 'text', '/gen Hi', send=lambda *m: sent.append(m), pause=lambda s: None)
        downs = [w for m, w, _ in sent if m == clientrun.WM['keydown']]
        self.assertEqual(downs, [0xBF, 0x47, 0x45, 0x4E, 0x20, 0x10, 0x48, 0x49])

    @unittest.skipUnless(os.name == 'nt', 'the tables against the system')
    def test_the_tables_are_the_us_layout(self):
        import ctypes
        user32 = ctypes.windll.user32
        layout = user32.GetKeyboardLayout(0)
        if layout & 0xFFFFFFFF != 0x04090409:
            self.skipTest('not the US layout')
        self.assertEqual({vk: user32.MapVirtualKeyW(vk, 0) for vk in clientrun.SCAN_CODES}, clientrun.SCAN_CODES)
        chars = 'azAZ09' + ''.join(clientrun.CHAR_KEYS)
        want = [clientrun.char_key(c) for c in chars]
        with POSIX:
            self.assertEqual([clientrun.char_key(c) for c in chars], want)


class ListenerOffWindowsTest(unittest.TestCase):
    def test_a_process_is_asked_by_signal_0(self):
        for error, alive in ((None, True), (PermissionError, True), (ProcessLookupError, False)):
            with mock.patch.object(msglisten, 'os', types.SimpleNamespace(name='posix', kill=mock.Mock(side_effect=error))):
                self.assertIs(msglisten.pid_alive(7), alive)

    def test_no_netstat(self):
        with mock.patch.object(msglisten, 'os', types.SimpleNamespace(name='posix')), \
                mock.patch.object(msglisten.subprocess, 'run', side_effect=AssertionError('started')):
            self.assertEqual(msglisten.pid_port(7), (None, None))


class RefusalTest(unittest.TestCase):
    def test_a_step_or_a_source_it_does_not_have(self):
        self.assertIsNone(route_run.refusal(scenario([{'op': 'alive', 'seconds': 1}])))
        for step in ({'op': 'wait-exit'}, {'op': 'new-op'}, {'op': 'alive', 'presenting': True},
                     {'op': 'key', 'frame': {'kind': 'at', 'n': 1}}, {'op': 'wait-event', 'source': 'stubs'},
                     {'op': 'click', 'until': {'source': 'stubs'}}):
            self.assertIn('s.scn:1', route_run.refusal(scenario([{'op': 'alive'}, step])), step)
        for key in ('expected_fail', 'expect_crash', 'creator_avatar', 'frames', 'tutorial_fresh'):
            self.assertIn(key, route_run.refusal(scenario([], **{key: 'x'})))

    def test_nothing_is_started_for_it(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(route_run, 'RouteSession') as session, \
                mock.patch.object(e2e, 'load', return_value=scenario([{'op': 'new-op'}])), mock.patch('sys.stderr'):
            self.assertEqual(route_run.main(['s', '--client', 'c', '--data', d, '--server', 't', '--server-scenario', 'i',
                                             '--out', d, '--windows-proof']), 2)
            session.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'Windows')
    def test_windows_needs_the_switch_and_the_client_lock(self):
        args = ['s', '--client', 'c', '--data', 'd', '--server', 't', '--server-scenario', 'i', '--out', 'o']
        with mock.patch.object(route_run, 'RouteSession') as session, mock.patch('sys.stderr'), \
                mock.patch.object(e2e, 'load', return_value=scenario([{'op': 'alive'}])), \
                mock.patch.object(route_run, 'under_clientlock', return_value=False):
            self.assertEqual(route_run.main(args), 2)
            self.assertEqual(route_run.main(args + ['--windows-proof']), 2)
            session.assert_not_called()

    def test_ports(self):
        self.assertEqual(route_run.ports('1,2,3,4,5'), [1, 2, 3, 4, 5])
        for text in ('1,2,3,4', '1,2,3,4,4', '0,1,2,3,4'):
            self.assertRaises(argparse.ArgumentTypeError, route_run.ports, text)


class EnvironmentTest(unittest.TestCase):
    def test_another_run_is_not_inherited(self):
        with tempfile.TemporaryDirectory() as d:
            env = route_run.client_env({'PATH': 'p', 'D3D8SHOT_QUEUE': 'old', 'DETNET_SERVER': 'old', 'ENB_ASSETS': 'old',
                                        'ENB_STATE_LOG': '5-6'}, d, d)
            self.assertEqual((env['PATH'], env['ENB_STATE_LOG'], env['ENB_USER_ROOT']),
                             ('p', '5-6', os.path.join(d, 'user')))
            self.assertFalse({'D3D8SHOT_QUEUE', 'DETNET_SERVER', 'ENB_ASSETS'} & set(env))


class PlaceTest(unittest.TestCase):
    def test_the_ramp_guard_knows_the_copy(self):
        import rampguard
        with tempfile.TemporaryDirectory() as d:
            build, release = os.path.join(d, 'build'), os.path.join(d, 'out', 'release')
            os.makedirs(build)
            os.makedirs(release)
            for name in ('enb_client_x64.exe', 'a.dll', 'enb_client_x64.map'):
                with open(os.path.join(build, name), 'w') as f:
                    f.write(name)
            place = route_run.Place(os.path.join(build, 'enb_client_x64.exe'), release)
            self.assertFalse(rampguard.is_ours(place.exe, [os.path.join(d, 'out')]))
            place.copy()
            self.assertTrue(rampguard.is_ours(place.exe, [os.path.join(d, 'out')]))
            self.assertIn(os.path.basename(place.exe), rampguard.NAMES)
            self.assertEqual(sorted(os.listdir(release)), ['a.dll', 'client.exe'])
            self.assertEqual(place.map, os.path.join(build, 'enb_client_x64.map'))


class Process:
    """A stand-in for a Popen: it ends with CODE once it has been asked AFTER times."""
    def __init__(self, pid, after=None, code=0):
        self.pid, self.after, self.code, self.killed = pid, after, code, False

    def poll(self):
        if self.after is not None:
            self.after -= 1
        return self.code if self.killed or (self.after is not None and self.after < 0) else None

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return self.code


class SessionTest(unittest.TestCase):
    """A whole session with stand-ins for the two processes: what it writes, and that it cannot pass by mistake."""

    def session(self, d, sc, client):
        exe = os.path.join(d, 'client')
        open(exe, 'wb').close()
        server = Process(11)
        module = mock.Mock()
        module.start_server.return_value = (server, {'address': '127.0.0.1'})
        module.launch_client.return_value = client
        args = argparse.Namespace(client=exe, data=d, server='t', server_scenario='i', testserver='i',
                                  out=os.path.join(d, 'o'), ports=[1, 2, 3, 4, 5], files=None)
        stack = [mock.patch.object(route_run, 'WINDOWS', False),
                 mock.patch.object(route_run, 'load_testserver', return_value=module),
                 mock.patch.object(clientrun, 'start_listener', return_value=None), mock.patch.object(clientrun, 'to_job'),
                 mock.patch.object(clientrun, 'find_window', return_value=0)]
        for p in stack:
            p.start()
            self.addCleanup(p.stop)
        s = route_run.RouteSession(args, sc)
        try:
            res = s.run(sc)
        finally:
            s.close()
        self.assertTrue(server.killed)
        self.assertEqual(module.start_server.call_args.kwargs['more'][:4], ['--bind', '127.0.0.1', '--auth-port', '1'])
        with open(os.path.join(s.out, 'e2e.log'), encoding='utf-8') as f:
            return s, res, f.read()

    def test_every_step(self):
        with tempfile.TemporaryDirectory() as d:
            client = Process(12)
            s, res, log = self.session(d, e2e.parse('alive 0.2\n', 's'), client)
            self.assertTrue(res['passed'], res['failure'])
            self.assertTrue(client.killed)
            self.assertEqual(re.findall(r'client pid \d+', log), ['client pid 12'])
            self.assertTrue(os.path.isfile(os.path.join(s.out, 'events.log')))
            self.assertFalse(os.path.exists(os.path.join(s.out, 'd3d8shot.log')))       # the client's to write, never ours

    def test_a_client_that_ends(self):
        with tempfile.TemporaryDirectory() as d:
            _, res, log = self.session(d, e2e.parse('alive 5\n', 's'), Process(12, after=6, code=3))
            self.assertFalse(res['passed'])
            self.assertEqual(len(re.findall(r'client pid \d+', log)), 1)

    def test_a_line_that_does_not_come(self):
        with tempfile.TemporaryDirectory() as d:
            _, res, _ = self.session(d, e2e.parse('wait-event proxy "never" within 0.3\n', 's'), Process(12))
            self.assertFalse(res['passed'])

    def test_the_scenarios_own_time_limit(self):
        with tempfile.TemporaryDirectory() as d:
            _, res, _ = self.session(d, dict(e2e.parse('alive 30\n', 's'), timeout=0.3), Process(12))
            self.assertIn('timeout', res['failure'])


if __name__ == '__main__':
    unittest.main()
