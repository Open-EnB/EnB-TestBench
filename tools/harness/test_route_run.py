"""route_run.py, and what the harness does where there is no Windows: no client and no test server is started."""
import argparse
import io
import json
import os
import re
import shutil
import signal
import subprocess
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
import route_check  # noqa: E402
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
            self.assertRaises(ValueError, clientrun.char_key, '\u00e9')

    def test_text_needs_no_window(self):
        sent = []
        with POSIX:
            clientrun.post_step(0, 'text', '/gen Hi', send=lambda *m: sent.append(m), pause=lambda s: None)
        downs = [w for m, w, _ in sent if m == clientrun.WM['keydown']]
        self.assertEqual(downs, [0xBF, 0x47, 0x45, 0x4E, 0x20, 0x10, 0x48, 0x49])

    def test_the_system_is_not_asked(self):
        """'/' is one key without Shift whatever layout the system has (Spanish: Shift+7)"""
        with mock.patch.object(clientrun.ctypes, 'windll', None, create=True):
            self.assertEqual(clientrun.char_key('/'), (0xBF, False))
            self.assertEqual(clientrun.char_key('!'), (0x31, True))
            self.assertEqual((clientrun.scan_code(0xBF), clientrun.scan_code(0x07)), (0x35, 0))

    @unittest.skipUnless(os.name == 'nt', 'the tables against the system')
    def test_the_tables_are_the_us_layout(self):
        """Every VK and every ASCII sign against Windows' US layout, when it is loaded (active or not)"""
        import ctypes
        u = ctypes.WinDLL('user32')
        u.MapVirtualKeyExW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
        u.VkKeyScanExW.argtypes, u.VkKeyScanExW.restype = [ctypes.c_wchar, ctypes.c_void_p], ctypes.c_short
        loaded = (ctypes.c_void_p * u.GetKeyboardLayoutList(0, None))()
        u.GetKeyboardLayoutList(len(loaded), loaded)
        us = next((h for h in loaded if (h or 0) & 0xFFFFFFFF == clientrun.US_LAYOUT), None)
        if us is None:
            self.skipTest('the US layout is not loaded')
        self.assertEqual([clientrun.scan_code(vk) for vk in range(256)],
                         [u.MapVirtualKeyExW(vk, 0, us) for vk in range(256)])
        for c in map(chr, range(0x20, 0x7F)):
            v = u.VkKeyScanExW(c, us)
            self.assertEqual(clientrun.char_key(c), (v & 0xFF, bool(v & 0x100)), c)


class FakeUser32:
    """The client's window 10 on thread 1, the person's window 20 on thread 2; the client takes a layout it is asked for
    when TAKES"""
    def __init__(self, client, loaded, takes=True):
        self.layouts, self.loaded, self.takes, self.posted = {1: client, 2: client}, loaded, takes, []

    def GetForegroundWindow(self):
        return 20

    def GetWindowThreadProcessId(self, hwnd, _):
        return {10: 1, 20: 2}.get(hwnd, 0)

    def GetKeyboardLayout(self, thread):
        return self.layouts[thread]

    def GetKeyboardLayoutList(self, n, out):
        for i in range(n):
            out[i] = self.loaded[i]
        return len(self.loaded)

    def PostMessageW(self, hwnd, msg, w, l):
        self.posted.append((hwnd, msg, w, l))
        if self.takes:
            self.layouts[self.GetWindowThreadProcessId(hwnd, None)] = l
        return 1


class ClientLayoutTest(unittest.TestCase):
    US, ES = 0x04090409, 0x080A580A

    def test_us_is_left_alone(self):
        u = FakeUser32(self.US, [self.US, self.ES])
        self.assertTrue(clientrun.ClientLayout(10, u).ready())
        self.assertEqual(u.posted, [])

    def test_another_layout_is_changed_for_the_client_only(self):
        u = FakeUser32(self.ES, [self.ES, self.US])
        layout = clientrun.ClientLayout(10, u)
        self.assertFalse(layout.ready())
        self.assertIsNone(layout.ask())
        self.assertEqual(u.posted, [(10, 0x50, 0, self.US)])
        self.assertTrue(layout.ready())
        self.assertEqual(layout.state(), 'client 0x04090409, window in front 0x080A580A')

    def test_a_handle_with_high_bits(self):
        high = -0x7FFFFFFF00000000 | self.US
        self.assertTrue(clientrun.ClientLayout(10, FakeUser32(high, [high])).ready())

    def test_no_us_layout_is_refused_and_none_is_added(self):
        u = FakeUser32(self.ES, [self.ES])
        self.assertIn('not loaded', clientrun.ClientLayout(10, u).ask())
        self.assertEqual(u.posted, [])

    def test_a_client_that_does_not_take_it_is_not_ready(self):
        layout = clientrun.ClientLayout(10, FakeUser32(self.ES, [self.US, self.ES], takes=False))
        self.assertIsNone(layout.ask())
        self.assertFalse(layout.ready())
        self.assertIn('client 0x080A580A', layout.refusal())
        self.assertIn('did not take', layout.take(lambda: None, lambda s: None, 0.1))
        self.assertEqual(layout.take(lambda: 'the client is gone', lambda s: None), 'the client is gone')

    def test_a_layout_lost_later_is_asked_for_again(self):
        u, log = FakeUser32(self.US, [self.US, self.ES]), []
        layout = clientrun.ClientLayout(10, u)
        self.assertIsNone(layout.take(self.fail, log.append))
        self.assertEqual((u.posted, log), ([], []))             # nothing is done while it is the US one
        for n in (1, 2):
            u.layouts[1] = self.ES
            self.assertIsNone(layout.take(lambda: None, log.append))
            self.assertEqual((len(u.posted), len(log)), (n, 2 * n))

    def test_nothing_to_ask(self):
        self.assertTrue(clientrun.ClientLayout(0).ready())                                      # off Windows
        self.assertTrue(clientrun.ClientLayout(99, FakeUser32(self.ES, [self.US])).ready())     # the window is gone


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

    def refused(self, *args):
        """main's own reason, with everything else in order."""
        with mock.patch.object(route_run, 'RouteSession') as session, mock.patch('sys.stderr', io.StringIO()) as said, \
                mock.patch.object(e2e, 'load', return_value=scenario([{'op': 'alive'}])), \
                mock.patch.object(route_run, 'under_clientlock', return_value=True):
            session.side_effect = AssertionError('a run was started')
            self.assertEqual(route_run.main(['s', '--data', 'd', '--server', 't', '--server-scenario', 'i', '--out', 'o',
                                             '--windows-proof', *args]), 2)
        return said.getvalue()

    def test_a_start_program_on_windows(self):
        with mock.patch.object(route_run, 'WINDOWS', True):
            self.assertIn('--start: not on Windows', self.refused('--client', 'c.exe', '--start', 'hidden'))

    def test_a_package_with_its_libraries_elsewhere(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(route_run, 'WINDOWS', False):
            for folder in ('bin', 'lib'):
                os.makedirs(os.path.join(d, folder))
            self.assertIn('a package with bin/ and lib/', self.refused('--client', os.path.join(d, 'bin', 'client')))

    def test_retail_and_client_exact(self):
        args = ['s', '--data', 'd', '--server', 't', '--server-scenario', 'i', '--out', 'o', '--windows-proof', '--client']
        with mock.patch.object(route_run, 'RouteSession') as session, mock.patch('sys.stderr'), \
                mock.patch.object(e2e, 'load', return_value=scenario([{'op': 'alive'}])), \
                mock.patch.object(route_run, 'under_clientlock', return_value=True):
            self.assertEqual(route_run.main(args + ['client-exact.exe']), 2)
            with mock.patch.object(clientrun, 'window_tag', return_value='retail-net7'):
                self.assertEqual(route_run.main(args + ['client.exe']), 2)
            session.assert_not_called()

    def test_ports(self):
        self.assertEqual(route_run.ports('1,2,3,4,5'), [1, 2, 3, 4, 5])
        for text in ('1,2,3,4', '1,2,3,4,4', '0,1,2,3,4'):
            self.assertRaises(argparse.ArgumentTypeError, route_run.ports, text)


class EnvironmentTest(unittest.TestCase):
    def test_another_run_is_not_inherited(self):
        with tempfile.TemporaryDirectory() as d:
            env = route_run.client_env({'PATH': 'p', 'D3D8SHOT_QUEUE': 'old', 'DETNET_SERVER': 'old', 'ENB_ASSETS': 'old',
                                        'ENB_STATE_LOG': '5-6'}, d, d, 'next-transitional-x64')
            self.assertEqual(env['D3D8SHOT_TITLE_TAG'], 'next-transitional-x64')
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
            with mock.patch.object(route_run, 'WINDOWS', True):
                place = route_run.Place(os.path.join(build, 'enb_client_x64.exe'), release)
                self.assertFalse(rampguard.is_ours(place.exe, [os.path.join(d, 'out')]))
                place.copy()
            self.assertTrue(rampguard.is_ours(place.exe, [os.path.join(d, 'out')]))
            self.assertIn(os.path.basename(place.exe), rampguard.NAMES)
            self.assertEqual(sorted(os.listdir(release)), ['a.dll', 'client.exe'])
            self.assertEqual(place.map, os.path.join(build, 'enb_client_x64.map'))


def small_program(path):
    """A real program at PATH that lives for the seconds it is given: a copy of sleep. macOS kills a copy of a program of its own
    at once, and writes a crash report, unless the copy is signed again. Not sys.executable: Apple's becomes another program."""
    shutil.copy(shutil.which('sleep'), path)
    if sys.platform == 'darwin':
        subprocess.run(['codesign', '-f', '-s', '-', path], check=True, capture_output=True)
    subprocess.run([path, '0'], check=True)


@unittest.skipIf(os.name == 'nt', 'off Windows')
class NativePlaceTest(unittest.TestCase):
    def test_the_libraries_beside_the_program(self):
        with tempfile.TemporaryDirectory() as d:
            build, release = os.path.join(d, 'build'), os.path.join(d, 'release')
            os.makedirs(build)
            os.makedirs(release)
            for name in ('enb_client', 'enb_client.map', 'libopenal.so.1.24', 'libavcodec.63.dylib', 'notes.so.txt'):
                with open(os.path.join(build, name), 'w') as f:
                    f.write(name)
            os.symlink('libopenal.so.1.24', os.path.join(build, 'libopenal.so.1'))
            os.chmod(os.path.join(build, 'enb_client'), 0o755)
            os.makedirs(os.path.join(d, 'links'))
            link = os.path.join(d, 'links', 'client')
            os.symlink(os.path.join(build, 'enb_client'), link)
            place = route_run.Place(link, release)          # the libraries lie beside the program, not beside the link
            place.copy()
            self.assertEqual(sorted(os.listdir(release)),
                             ['enb_client', 'libavcodec.63.dylib', 'libopenal.so.1', 'libopenal.so.1.24'])
            self.assertTrue(os.access(place.exe, os.X_OK))
            self.assertEqual(place.dir, release)
            self.assertEqual(place.src_exe, os.path.realpath(os.path.join(build, 'enb_client')))

    def test_the_whole_application(self):
        with tempfile.TemporaryDirectory() as d:
            app, release = os.path.join(d, 'client.app'), os.path.join(d, 'release')
            for folder in ('MacOS', 'Frameworks'):
                os.makedirs(os.path.join(app, 'Contents', folder))
            os.makedirs(release)
            for name in ('Info.plist', 'MacOS/client', 'Frameworks/libopenal.1.24.dylib'):
                with open(os.path.join(app, 'Contents', name), 'w') as f:
                    f.write(name)
            os.symlink('libopenal.1.24.dylib', os.path.join(app, 'Contents', 'Frameworks', 'libopenal.1.dylib'))
            place = route_run.Place(os.path.join(app, 'Contents', 'MacOS', 'client'), release)
            place.copy()
            contents = os.path.join(release, 'client.app', 'Contents')
            self.assertEqual(place.dir, os.path.join(contents, 'MacOS'))
            self.assertEqual(place.exe, os.path.join(contents, 'MacOS', 'client'))
            self.assertTrue(os.path.isfile(os.path.join(contents, 'Info.plist')))
            self.assertEqual(os.readlink(os.path.join(contents, 'Frameworks', 'libopenal.1.dylib')), 'libopenal.1.24.dylib')

    def test_the_system_is_asked_for_the_folder(self):
        with tempfile.TemporaryDirectory() as d:
            program, folder = os.path.join(d, 'sleep'), os.path.join(d, 'folder')
            small_program(program)
            os.mkdir(folder)
            process = subprocess.Popen([program, '60'], cwd=folder)
            try:
                programs, said = route_run.running(process.pid)
                self.assertEqual(os.path.realpath(said), os.path.realpath(folder))
                self.assertIn(os.path.realpath(program), map(os.path.realpath, programs))
            finally:
                process.kill()
                process.wait()
        self.assertIsNone(route_run.running(process.pid))

    def asked(self, exe, *maps):
        """running() of a process in a /proc of our own. MAPS: (permissions, file)."""
        with tempfile.TemporaryDirectory() as proc:
            os.makedirs(os.path.join(proc, 'self'))
            os.makedirs(os.path.join(proc, '7'))
            os.symlink(exe, os.path.join(proc, '7', 'exe'))
            os.symlink('/run', os.path.join(proc, '7', 'cwd'))
            with open(os.path.join(proc, '7', 'maps'), 'w') as f:
                f.writelines(f'7f0000{i:02x}0000-7f0000{i:02x}1000 {how} 00000000 fe:01 {i + 9}{" " * 20}{name}\n'
                             for i, (how, name) in enumerate(maps))
            return route_run.running(7, proc)

    def test_a_program_under_the_emulator(self):
        """There the program is what is mapped to be executed; a program the client's file is only data for is another one."""
        emulator, mine, other = route_run.EMULATOR, '/run/my client', '/usr/bin/other'
        for exe, how, seen in ((emulator, 'r-xp', True), (emulator, 'r--p', False), (emulator, 'rw-s', False),
                               ('/usr/bin/other', 'r-xp', False), ('/tmp/rosetta', 'r-xp', False)):
            with self.subTest(exe, how=how):
                programs, folder = self.asked(exe, ('r-xp', emulator), ('r-xp', other), (how, mine), ('rw-p', '[heap]'))
                self.assertEqual((programs[0], folder), (exe, '/run'))
                self.assertEqual(mine in programs, seen)
                if exe != emulator:
                    self.assertEqual(programs, [exe])
        self.assertNotIn(mine, self.asked(emulator, ('r-xp', emulator), ('r-xp', other))[0])
        self.assertNotIn(mine, self.asked(emulator, ('r-xp', mine + ' (deleted)'))[0])


class RosettaMapTest(unittest.TestCase):
    """Also on Windows: lines of a real map (Docker on an ARM Mac, 2026-12-28)."""
    def test_what_is_executed(self):
        self.assertEqual(route_run.EMULATOR, '/run/rosetta/rosetta')
        self.assertEqual(route_run.executable_files("""\
00400000-00420000 r--p 00000000 00:4d 34669760                           /tmp/own-path/my-python
00420000-00701000 r-xp 00020000 00:4d 34669760                           /tmp/own-path/my-python
00a27000-00ba5000 rw-p 00626000 00:4d 34669760                           /tmp/own-path/my-python
00ba5000-00c4e000 rw-p 00000000 00:00 0
7fffff41b000-7fffff474000 r--p 00000000 00:4d 34567271                   /usr/lib/locale/C.utf8/LC_CTYPE
7fffff49e000-7fffff626000 r-xp 00028000 00:4d 34572059                   /usr/lib/x86_64-linux-gnu/libc.so.6
800000026000-800000098000 r-xp 00026000 00:3c 2                          /run/rosetta/rosetta
effff7ff8000-efffffff8000 rwxp 00000000 00:00 0
ffff802b2000-ffff802b4000 r-xp 00000000 00:00 0                          [vdso]
"""), ['/tmp/own-path/my-python', '/usr/lib/x86_64-linux-gnu/libc.so.6', '/run/rosetta/rosetta'])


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

    def session(self, d, sc, client, before_close=None, server=None, program='client', said=None, **more):
        """CLIENT: a stand-in, or a function that starts a real process from launch_client's arguments. SAID: what the system
        says of a stand-in, from the arguments it was started with; default: the program, in its own folder."""
        exe = os.path.join(d, *program.split('/'))
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        with open(exe, 'w') as f:
            f.write('the program')
        server = server or Process(11)
        module = mock.Mock()
        module.start_server.return_value = (server, {'address': '127.0.0.1'})
        real = callable(client)
        module.launch_client.configure_mock(**{'side_effect' if real else 'return_value': client})
        args = argparse.Namespace(**dict(dict(client=exe, data=d, server='t', server_scenario='i', testserver='i', start=None,
                                              out=os.path.join(d, 'o'), ports=[1, 2, 3, 4, 5], files=None), **more))
        self.launch = module.launch_client
        said = said or (lambda argv: ([argv[0]], os.path.dirname(argv[0])))
        # never a signal to a stand-in's number
        stack = [] if real else [
            mock.patch.object(route_run, 'running', lambda pid: said(self.launch.call_args.args[0]), create=True),
            mock.patch.object(route_run, 'end_client', lambda process: process.poll() is None and process.kill(), create=True),
            mock.patch.object(route_run, 'group_gone', create=True)]
        stack += [mock.patch.object(route_run, 'WINDOWS', False),
                 mock.patch.object(route_run, 'load_testserver', return_value=module),
                 mock.patch.object(clientrun, 'start_listener', return_value=None), mock.patch.object(clientrun, 'to_job'),
                 mock.patch.object(clientrun, 'find_window', return_value=0)]
        for p in stack:
            p.start()
            self.addCleanup(p.stop)
        s = route_run.RouteSession(args, sc)
        try:
            res = s.run(sc)
            if before_close:
                before_close(s)
        finally:
            self.failed = s.close()
        self.assertIsNotNone(server.poll())
        self.assertEqual(module.start_server.call_args.kwargs['more'][:4], ['--bind', '127.0.0.1', '--auth-port', '1'])
        with open(os.path.join(s.out, 'e2e.log'), encoding='utf-8') as f:
            return s, res, f.read()

    def test_every_step(self):
        with tempfile.TemporaryDirectory() as d:
            client = Process(12)
            s, res, log = self.session(d, e2e.parse('alive 0.2\n', 's'), client)
            self.assertTrue(res['passed'], res['failure'])
            self.assertEqual(self.failed, [])
            self.assertTrue(client.killed)
            self.assertEqual(re.findall(r'client pid \d+', log), ['client pid 12'])
            self.assertTrue(os.path.isfile(os.path.join(s.out, 'events.log')))
            self.assertFalse(os.path.exists(os.path.join(s.out, 'd3d8shot.log')))       # the client's to write, never ours

    def test_the_name_is_the_programs(self):
        for wide, want in ((True, 'next-transitional-x64'), (False, 'next-transitional')):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(clientrun, 'is_64_bit', return_value=wide):
                s, _, _ = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12))
                call = self.launch.call_args
                env = next(x for x in [*call.args, *call.kwargs.values()]
                           if isinstance(x, dict) and 'D3D8SHOT_TITLE_TAG' in x)
                self.assertEqual((s.window_tag, env['D3D8SHOT_TITLE_TAG']), (want, want))

    def test_it_has_what_the_pilot_is_given(self):
        """The session sets its own fields: one that e2e's steps hand to the pilot and this lacks stops the route there."""
        with open(e2e.__file__, encoding='utf-8') as f:
            given = {n for line in f if 'pilot = Pilot(' in line for n in re.findall(r'self\.(\w+)', line)}
        self.assertIn('held', given)
        with tempfile.TemporaryDirectory() as d:
            s, _, _ = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12))
        self.assertEqual([n for n in sorted(given) if not hasattr(s, n)], [])

    def files(self, d):
        os.makedirs(os.path.join(d, 'files'))
        with open(os.path.join(d, 'files', 'tutorial.dat'), 'w') as f:
            f.write('done')
        return os.path.join(d, 'files')

    def test_the_files_lie_beside_the_program_that_is_started(self):
        """The client changes into its program's folder: beside it, and in a folder of this run, never in the build."""
        for program in ('build/enb_client', 'build/client.app/Contents/MacOS/client'):
            with self.subTest(program), tempfile.TemporaryDirectory() as d:
                s, res, log = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), program=program,
                                           files=self.files(d))
                started = self.launch.call_args.args[0][0]
                beside = os.path.join(os.path.dirname(started), 'tutorial.dat')
                self.assertTrue(os.path.isfile(beside), beside)
                self.assertEqual(os.path.commonpath([started, s.out]), s.out)
                with open(started) as f:
                    self.assertEqual(f.read(), 'the program')
                self.assertEqual(os.listdir(os.path.dirname(os.path.join(d, *program.split('/')))), [program.split('/')[-1]])
                self.assertEqual(self.launch.call_args.args[1], os.path.dirname(started))
                self.assertIn(f'the folder the client worked in: {os.path.dirname(started)}', log)
                self.assertEqual(self.failed, [])

    def test_a_client_in_another_folder_is_no_pass(self):
        with tempfile.TemporaryDirectory() as d:
            s, _, log = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), said=lambda argv: ([argv[0]], d))
            self.assertIn('--files had no effect', self.failed[0])
            self.assertFalse(self.result(s)['passed'])
            self.assertIn(f'the folder the client worked in: {d}', log)

    def test_the_same_folder_in_another_spelling(self):
        with tempfile.TemporaryDirectory() as d:
            mark = os.path.join(d, 'Mark')
            open(mark, 'w').close()
            spelt = str.swapcase if os.path.exists(os.path.join(d, 'mARK')) else lambda x: os.path.join(x, '..', os.path.basename(x))
            self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12),
                         said=lambda argv: ([argv[0]], spelt(os.path.dirname(argv[0]))))
            self.assertEqual(self.failed, [])
        self.assertFalse(route_run.same(mark, mark))        # gone: no match, no error

    def test_a_program_that_becomes_the_client(self):
        with tempfile.TemporaryDirectory() as d:
            self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), start=os.path.join(d, 'hidden.sh'),
                         said=lambda argv: ([argv[1]], os.path.dirname(argv[1])))
            argv = self.launch.call_args.args[0]
            self.assertEqual(self.failed, [])
            self.assertEqual([os.path.basename(x) for x in argv[:3]], ['hidden.sh', 'client', '-PROTOCOL'])

    def test_under_the_emulator(self):
        """The run's own copy passes, and the log names the emulator; a foreign program, or the build the copy is of, fails."""
        for what, passes in (('copy', True), ('foreign', False), ('build', False), ('none', False)):
            with self.subTest(what), tempfile.TemporaryDirectory() as d:
                foreign = os.path.join(d, 'foreign')
                open(foreign, 'w').close()

                def said(argv, what=what):
                    mapped = {'copy': [foreign, argv[0]], 'foreign': [foreign], 'build': [os.path.join(d, 'client')], 'none': []}
                    return [route_run.EMULATOR] + mapped[what], os.path.dirname(argv[0])
                s, _, log = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), said=said)
                self.assertIn(f'the client ran under an emulator: {route_run.EMULATOR}', log)
                self.assertEqual(self.result(s)['passed'], passes, self.failed)
                if not passes:
                    self.assertIn(f'the process started is {route_run.EMULATOR}, not ', self.failed[0])

    def test_no_answer_about_a_client_that_is_there_is_no_pass(self):
        with tempfile.TemporaryDirectory() as d:
            s, _, _ = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), said=lambda argv: None)
            self.assertIn('the system does not say', self.failed[0])
            self.assertFalse(self.result(s)['passed'])

    def test_a_client_that_had_ended_is_not_asked_about(self):
        def ended(s):
            s.client_proc.killed = True
        with tempfile.TemporaryDirectory() as d:
            said = mock.Mock(return_value=None)
            _, _, log = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), ended, said=said)
            self.assertIn('not known, the client had ended', log)
            self.assertEqual(self.failed, [])
            said.assert_not_called()

    def test_a_file_with_the_name_of_the_clients_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            files = self.files(d)
            os.rename(os.path.join(files, 'tutorial.dat'), os.path.join(files, 'client'))
            with self.assertRaisesRegex(SystemExit, 'client is already in the client'):
                self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), files=files)
            self.launch.assert_not_called()

    @unittest.skipIf(os.name == 'nt', 'off Windows')
    def test_real_start_scripts(self):
        """A script that becomes the client passes; one with the client as a child does not. None of them leaves a process,
        and a watcher that sees the end can still write its last line."""
        built = tempfile.TemporaryDirectory()
        self.addCleanup(built.cleanup)
        client = os.path.join(built.name, 'sleep')
        small_program(client)
        for name, line, passes in (('exec', 'exec "$client" 60', True), ('child', '"$client" 60', False),
                                   ('child waited for', '"$client" 60 & wait', False),
                                   ('the script has ended', '"$client" 60 & exit 0', False)):
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                script, pids, last = (os.path.join(d, x) for x in ('start.sh', 'pids', 'last'))
                with open(script, 'w') as f:        # a helper beside the client, as a hidden start's watcher
                    f.write(f'#!/bin/sh\nclient=$1\nsleep 60 & echo $! > "{pids}"\n'
                            f'(while kill -0 $$; do sleep 0.1; done; echo ended > "{last}") 2>/dev/null &\n{line}\n')
                os.chmod(script, 0o755)

                def launch(argv, cwd, env, stderr, flags):
                    shutil.copy(client, argv[1])
                    return subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=stderr, **flags)
                s, _, _ = self.session(d, e2e.parse('alive 0.5\n', 's'), launch, program='sleep', start=script)
                self.assertEqual(self.result(s)['passed'], passes, self.failed)
                if passes:
                    self.assertEqual(self.failed, [])
                    self.assertTrue(os.path.isfile(last))
                self.assertRaises(ProcessLookupError, os.killpg, s.pid, 0)
                with open(pids) as f:
                    self.assertRaises(ProcessLookupError, os.kill, int(f.read()), 0)

    def test_a_client_that_ended_after_the_last_step(self):
        """A crash that no step saw fails the run; an end with 0 is said."""
        for code, text in ((0, None), (3, 'exit code 3'), (-11, 'by signal 11')):
            def ended(s, code=code):
                s.client_proc.code, s.client_proc.killed = code, True
            with self.subTest(code), tempfile.TemporaryDirectory() as d:
                s, res, log = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), ended)
                self.assertIn('the client had ended by itself', log)
                self.assertIn('the client had ended before the runner ended it', route_check.crash_signs(s.out))   # the same words
                self.assertIn(f"the client's system: {sys.platform}", log)
                self.assertEqual(self.result(s)['passed'], code == 0)
                self.assertEqual([x for x in self.failed if text and text in x], self.failed)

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

    def test_a_server_that_ends(self):
        with tempfile.TemporaryDirectory() as d:
            _, res, _ = self.session(d, e2e.parse('alive 5\n', 's'), Process(12), server=Process(11, after=6, code=1))
            self.assertFalse(res['passed'])

    def result(self, s):
        with open(os.path.join(s.out, 'result-s.json'), encoding='utf-8') as f:
            return json.load(f)

    def test_a_failed_end_does_the_rest_and_is_no_pass(self):
        def hangs(s):
            s.client_proc.wait = mock.Mock(side_effect=subprocess.TimeoutExpired('client', 15))

        def disk_full(s):       # any OSError
            stop = s.presents.stop
            s.presents.stop = mock.Mock(side_effect=lambda out: (stop(out), os.stat(os.path.join(out, 'none'))))

        def signalled(s):
            close = s.live_queue.close
            s.live_queue.close = lambda: (close(), sys.exit('signal'))
        for name, damage in (('client end', hangs), ('presents', disk_full), ('queue', signalled)):
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                client = Process(12)
                stop_listener = mock.patch.object(clientrun, 'stop_listener')
                with stop_listener as listener:
                    s, _, log = self.session(d, e2e.parse('alive 0.2\n', 's'), client, damage)     # the server: killed
                self.assertTrue(client.killed)
                listener.assert_called_once()
                self.assertTrue(s.ev is not None and s.elog.closed)
                self.assertTrue(self.failed[0].startswith(name), self.failed)
                self.assertIn('CLOSE: failed', log)
                self.assertIs(self.result(s)['passed'], False)
                self.assertIn(name, self.result(s)['failure'])

    def test_no_signal_cuts_the_end_short(self):
        seen = []
        before = signal.getsignal(signal.SIGTERM)

        def look(s):
            close = s.camera.close
            s.camera.close = lambda: (close(), seen.append([signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGINT)]))
        with tempfile.TemporaryDirectory() as d:
            self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12), look)
        self.assertEqual(seen, [[signal.SIG_IGN, signal.SIG_IGN]])
        self.assertIs(signal.getsignal(signal.SIGTERM), before)

    def test_a_windows_run_is_followed_by_the_relaunch_guard(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(clientrun, 'guard_relaunch') as relaunch, \
                mock.patch.object(route_run.RouteSession, '_record_ramp') as ramp:
            s, _, _ = self.session(d, e2e.parse('alive 0.2\n', 's'), Process(12),
                                   lambda s: setattr(route_run, 'WINDOWS', True))       # session() puts it back
            relaunch.assert_called_once_with(s.out, log=os.path.join(s.out, 'relaunch_guard.log'))
            ramp.assert_called_once()
            self.assertEqual(self.failed, [])


class StartTest(unittest.TestCase):
    def test_a_signal_while_the_server_starts_ends_it(self):
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, 'server')
            open(exe, 'wb').close()
            module, server = route_run.load_testserver(exe), Process(11)
            with mock.patch.object(module, 'world_file', return_value=None), mock.patch.object(module, 'replay_files'), \
                    mock.patch.object(module, 'scenario_path', return_value='i'), \
                    mock.patch.object(module.subprocess, 'Popen', return_value=server) as popen, \
                    mock.patch.object(module.time, 'sleep', side_effect=SystemExit('signal')):
                self.assertRaises(SystemExit, module.start_server, d, 'i')
            popen.call_args.kwargs['stdout'].close()
            self.assertTrue(server.killed)

    def test_no_ramp_guard_no_client(self):
        import rampguard
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, 'client.exe')
            open(exe, 'wb').close()
            args = argparse.Namespace(client=exe, data=d, server='t', server_scenario='i', testserver='i',
                                      out=os.path.join(d, 'o'), ports=[1, 2, 3, 4, 5], files=None, start=None)
            with mock.patch.object(route_run, 'WINDOWS', True), mock.patch.object(rampguard, 'want'), \
                    mock.patch.object(rampguard, 'ensure', return_value=None), \
                    mock.patch.object(camchan, 'CameraChannel') as camera, \
                    mock.patch.object(clientrun, 'guard_relaunch') as relaunch, \
                    mock.patch.object(route_run, 'load_testserver') as server:
                self.assertRaises(SystemExit, route_run.RouteSession, args, scenario([]))
            camera.return_value.close.assert_called_once()
            server.assert_not_called()
            relaunch.assert_not_called()


class LockTest(unittest.TestCase):
    def test_the_parent_must_hold_it(self):
        import clientlock
        me = os.getppid()
        for state, owner, slots, want in (('none', None, {}, False), ('ok', {'pid': me}, {}, True),
                                          ('ok', {'pid': me + 1}, {}, False),
                                          ('ok', {'mode': 'slots'}, {1: {'pid': me}}, True),
                                          ('ok', {'mode': 'slots'}, {1: {'pid': me + 1}}, False)):
            with mock.patch.object(clientlock, 'paths', return_value={'owner': 'x'}), \
                    mock.patch.object(clientlock, 'read_owner', return_value=(state, owner)), \
                    mock.patch.object(clientlock, 'live_slots', return_value=slots):
                self.assertIs(route_run.under_clientlock(), want, (state, owner, slots))


if __name__ == '__main__':
    unittest.main()
