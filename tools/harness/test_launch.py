"""Unit tests for the launch's safety (clientrun.py): a fresh mutex name per launch, the job object that kills a client
with its harness, the relaunch guard's notion of a harness-started client. No game client is run.

    python -m unittest discover -s tools/harness -p "test_launch.py"
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import clientrun  # noqa: E402


class MutexTest(unittest.TestCase):
    def _inst(self, tmp, data):
        inst = clientrun.Inst.__new__(clientrun.Inst)
        inst.name, inst.retail, inst.mutex_name = 'unit', True, None
        inst.exe = os.path.join(tmp, 'client.exe')
        with open(inst.exe, 'wb') as f:
            f.write(data)
        return inst

    def test_a_new_name_each_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = self._inst(tmp, b'MZ..enb_mutex_lock\x00..')
            seen = set()
            for _ in range(5):
                name = inst.own_mutex()
                self.assertRegex(name, r'^enb_mutex_[0-9a-f]{4}$')
                data = open(inst.exe, 'rb').read()
                self.assertEqual(data, b'MZ..' + name.encode() + b'\x00..')    # same length, one place
                seen.add(name)
            self.assertGreater(len(seen), 1)

    def test_a_held_name_is_not_taken(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = self._inst(tmp, b'enb_mutex_lock\x00')
            taken = []
            with mock.patch.object(clientrun, 'mutex_exists', lambda n: (taken.append(n) or len(taken) < 3)):
                name = inst.own_mutex()
            self.assertEqual(name, taken[-1])
            self.assertEqual(len(taken), 3)

    def test_off_and_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = self._inst(tmp, b'no mutex here')
            self.assertIsNone(inst.own_mutex())
            with mock.patch.dict(os.environ, {'ENB_OWN_MUTEX': '0'}):
                self.assertIsNone(self._inst(tmp, b'enb_mutex_lock\x00').own_mutex())

    @unittest.skipUnless(sys.platform == 'win32', 'Windows only')
    def test_mutex_exists(self):
        import ctypes
        name = f'enb_unit_test_{os.getpid()}'
        self.assertFalse(clientrun.mutex_exists(name))
        h = ctypes.windll.kernel32.CreateMutexW(None, False, name)
        try:
            self.assertTrue(clientrun.mutex_exists(name))
        finally:
            ctypes.windll.kernel32.CloseHandle(h)


class MessagePortTest(unittest.TestCase):
    """The debug-message port of each launch (#46): free, the proxy's to bind, its file msglisten's."""

    def test_a_free_port_in_the_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            note = os.path.join(tmp, 'msgport.txt')
            with open(note, 'w') as f:
                f.write('1\n')                      # an earlier launch's
            env = {}
            port = clientrun.message_port(env, tmp)
            self.assertIn(port, clientrun.MSG_PORTS)
            self.assertEqual(env['D3D8SHOT_MSGPORT'], str(port))
            self.assertGreater(int(env['D3D8SHOT_MSGWAIT']), 0)
            self.assertFalse(os.path.exists(note))

    def test_a_held_port_is_not_free(self):
        for host in ('0.0.0.0', '127.0.0.1'):
            with socket.socket() as s:
                s.bind((host, 0))
                s.listen()
                self.assertFalse(clientrun.port_free(s.getsockname()[1]), host)

    def test_msglisten_reads_the_port_once_written_whole(self):
        import msglisten
        with tempfile.TemporaryDirectory() as tmp:
            note = os.path.join(tmp, 'msgport.txt')
            self.assertIsNone(msglisten.file_port(note))
            for text, port in (('', None), ('234', None), ('23456\n', 23456), ('23456\na listener\n', 23456)):
                with open(note, 'w') as f:
                    f.write(text)
                self.assertEqual(msglisten.file_port(note), port, repr(text))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows only')
    def test_msglisten_sees_a_live_process(self):
        import msglisten
        self.assertTrue(msglisten.pid_alive(os.getpid()))
        p = subprocess.Popen([sys.executable, '-c', ''])
        p.wait()
        self.assertFalse(msglisten.pid_alive(p.pid))

    def _listen(self, argv, port_file, delay):
        """msglisten.main() with argv while port_file is written after delay seconds: (what it sent the listener
        there, the number of netstat runs, its output)."""
        import contextlib
        import io
        import threading

        import msglisten
        got, netstat = [], []
        with socket.socket() as server:
            server.bind(('127.0.0.1', 0))
            server.listen()
            server.settimeout(10)

            def client():
                time.sleep(delay)
                with open(port_file, 'w') as f:
                    f.write(f'{server.getsockname()[1]}\n')
                with server.accept()[0] as c:
                    got.append(c.recv(200))

            thread = threading.Thread(target=client)
            thread.start()
            text = io.StringIO()
            with mock.patch.object(sys, 'argv', ['msglisten.py', '--port-file', port_file, '--seconds', '4'] + argv), \
                    mock.patch.object(msglisten, 'pid_port', lambda pid: netstat.append(pid) or (None, None)), \
                    mock.patch.object(msglisten, 'pid_alive', lambda pid: True), contextlib.redirect_stdout(text):
                msglisten.main()
            thread.join()
        return got, len(netstat), text.getvalue()

    def test_msglisten_follows_the_port_file_without_a_pid(self):
        with tempfile.TemporaryDirectory() as tmp:
            got, netstat, text = self._listen([], os.path.join(tmp, 'msgport.txt'), 0.5)
        self.assertTrue(got and got[0].startswith(b'Smsglisten`'), text)
        self.assertEqual(netstat, 0)

    def test_msglisten_asks_netstat_seldom_while_the_file_is_awaited(self):
        with tempfile.TemporaryDirectory() as tmp:
            got, netstat, text = self._listen(['--pid', '4'], os.path.join(tmp, 'msgport.txt'), 1.5)
        self.assertTrue(got, text)
        self.assertLessEqual(netstat, 3, text)        # about one a second, not one every 0.2 s


@unittest.skipUnless(sys.platform == 'win32', 'Windows only')
class JobTest(unittest.TestCase):
    def test_child_dies_with_its_harness(self):
        """A harness process puts a long-running child in its job and is then killed: the child dies too."""
        code = ('import sys, subprocess, time; sys.path.insert(0, %r); import clientrun; '
                'c = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]); '
                'print(c.pid, clientrun.to_job(c), flush=True); time.sleep(60)' % HERE)
        harness = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE, text=True)
        child, ok = harness.stdout.readline().split()
        self.assertEqual(ok, 'True')
        child = int(child)
        self.assertTrue(clientrun._pid_alive(child))
        subprocess.run(['taskkill', '/F', '/PID', str(harness.pid)], capture_output=True)    # not /T: the job does it
        harness.wait(10)
        end = time.time() + 10
        while clientrun._pid_alive(child) and time.time() < end:
            time.sleep(0.1)
        self.assertFalse(clientrun._pid_alive(child))


class GuardTest(unittest.TestCase):
    def test_harness_started(self):
        table = {10: (1, 'explorer.exe'), 20: (10, 'client.exe'), 30: (31, 'python.exe'), 31: (1, 'bash.exe'),
                 40: (30, 'client.exe'), 50: (99, 'client.exe')}
        self.assertFalse(clientrun.harness_started(20, table))      # explorer's (the compatibility assistant)
        self.assertTrue(clientrun.harness_started(40, table))       # a python harness's
        self.assertFalse(clientrun.harness_started(50, table))      # its parent gone

    def test_victims_need_a_table_entry(self):
        """A client listed but not in the process table (started after the table was read) is never killed: the
        2026-12-16 guard killed the next run's own client that way."""
        table = {10: (1, 'explorer.exe'), 20: (10, 'client.exe'), 30: (1, 'python.exe'), 40: (30, 'client.exe')}
        self.assertEqual(clientrun.guard_victims([20, 40, 60], table), [20])


class ClientKindTest(unittest.TestCase):
    """start_antprox passes /CLIENTKIND:retail only to an antprox whose /DESCRIBE lists it (1.3.0 and later) and only
    for a retail-like instance. Nothing is launched: /DESCRIBE and Popen are mocked."""
    D130 = '{"version": "1.3.0", "options": [{"name": "/CLIENT"}, {"name": "/CLIENTKIND", "values": ["retail"]}]}'
    D121 = '{"version": "1.2.1", "options": [{"name": "/CLIENT"}, {"name": "/LOGDIR"}]}'

    def _argv(self, describe, retail=True, mode=('/SERVER:localhost',)):
        """The argv start_antprox hands to Popen, with antprox's /DESCRIBE answering `describe` (an Exception: fails)."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            exe = os.path.join(tmp, 'antprox.exe')
            with open(exe, 'wb') as f:
                f.write(b'x')
            inst = clientrun.Inst.__new__(clientrun.Inst)
            inst.retail, inst.exe, inst.dir = retail, os.path.join(tmp, 'client.exe'), tmp
            out = os.path.join(tmp, 'out')
            os.makedirs(out)
            if isinstance(describe, Exception):
                run = mock.Mock(side_effect=describe)
            else:
                run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, stdout=describe, stderr=''))
            popen = mock.Mock(side_effect=RuntimeError('stop: not launched'))
            clientrun._CLIENTKIND_CACHE.clear()
            with mock.patch.object(clientrun, 'antprox_exe', return_value=exe), \
                    mock.patch.dict(os.environ, {'TEMP': tmp}), \
                    mock.patch.object(clientrun.subprocess, 'run', run), \
                    mock.patch.object(clientrun.subprocess, 'Popen', popen):
                with self.assertRaises(RuntimeError):
                    clientrun.start_antprox(inst, out, {}, [], mode=mode)
            return popen.call_args[0][0]

    def test_1_3_0_gets_the_switch(self):
        argv = self._argv(self.D130)
        self.assertIn('/CLIENTKIND:retail', argv)
        self.assertEqual(argv.index('/CLIENTKIND:retail'), argv.index([a for a in argv if a.startswith('/CLIENT:')][0]) + 1)

    def test_1_2_1_gets_none(self):
        self.assertNotIn('/CLIENTKIND:retail', self._argv(self.D121))

    def test_describe_failure_gets_none(self):
        for bad in ('not json', '', '[]', OSError('no exe'), subprocess.TimeoutExpired('x', 1)):
            self.assertNotIn('/CLIENTKIND:retail', self._argv(bad), repr(bad))

    def test_non_retail_instance_gets_none(self):
        self.assertNotIn('/CLIENTKIND:retail', self._argv(self.D130, retail=False))

    def test_describe_runs_once_per_exe(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            exe = os.path.join(tmp, 'antprox.exe')
            with open(exe, 'wb') as f:
                f.write(b'x')
            clientrun._CLIENTKIND_CACHE.clear()
            run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, stdout=self.D130, stderr=''))
            with mock.patch.object(clientrun.subprocess, 'run', run):
                self.assertTrue(clientrun.antprox_knows_clientkind(exe))
                self.assertTrue(clientrun.antprox_knows_clientkind(exe))
            self.assertEqual(run.call_count, 1)
            self.assertFalse(clientrun.antprox_knows_clientkind(os.path.join(tmp, 'missing.exe')))


    def _probe(self, answers):
        """antprox_knows_clientkind on one exe, /DESCRIBE giving each of answers in turn; the results and the call count."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            exe = os.path.join(tmp, 'antprox.exe')
            with open(exe, 'wb') as f:
                f.write(b'x')
            clientrun._CLIENTKIND_CACHE.clear()
            run = mock.Mock(side_effect=answers)
            with mock.patch.object(clientrun.subprocess, 'run', run):
                got = [clientrun.antprox_knows_clientkind(exe) for _ in answers]
            return got, run.call_count

    def test_nonzero_exit_is_false(self):
        got, _ = self._probe([subprocess.CompletedProcess([], 1, stdout=self.D130, stderr='')])
        self.assertEqual(got, [False])

    def test_a_mention_is_not_the_option(self):
        for doc in ('{"error": "CLIENTKIND unsupported"}', '{"options": [{"name": "/CLIENT", "help": "see /CLIENTKIND"}]}',
                    '{"options": [{"name": "/CLIENTKINDS"}]}'):
            got, _ = self._probe([subprocess.CompletedProcess([], 0, stdout=doc, stderr='')])
            self.assertEqual(got, [False], doc)
        for name in ('CLIENTKIND', '/clientkind:', '-ClientKind='):
            doc = json.dumps({'options': [{'name': name}]})
            got, _ = self._probe([subprocess.CompletedProcess([], 0, stdout=doc, stderr='')])
            self.assertEqual(got, [True], name)

    def test_a_failed_probe_is_asked_again(self):
        ok = subprocess.CompletedProcess([], 0, stdout=self.D130, stderr='')
        got, calls = self._probe([subprocess.TimeoutExpired('x', 20), ok, ok])
        self.assertEqual((got, calls), ([False, True, True], 2))

    def test_a_replaced_exe_is_asked_again(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            exe = os.path.join(tmp, 'antprox.exe')
            with open(exe, 'wb') as f:
                f.write(b'x')
            clientrun._CLIENTKIND_CACHE.clear()
            run = mock.Mock(side_effect=[subprocess.CompletedProcess([], 0, stdout=self.D121, stderr=''),
                                         subprocess.CompletedProcess([], 0, stdout=self.D130, stderr='')])
            with mock.patch.object(clientrun.subprocess, 'run', run):
                self.assertFalse(clientrun.antprox_knows_clientkind(exe))
                with open(exe, 'wb') as f:
                    f.write(b'xy')
                self.assertTrue(clientrun.antprox_knows_clientkind(exe))

    def test_no_replay_mode_any_more(self):
        """antprox 1.3.0 has no /REPLAY (RS55): a start with no live mode is refused before anything starts."""
        with self.assertRaises(ValueError):
            self._argv(self.D130, mode=None)

    def test_live_mode_gets_the_switch_too(self):
        argv = self._argv(self.D130, mode=['/SERVER:localhost'])
        self.assertIn('/CLIENTKIND:retail', argv)
        self.assertNotIn('/REPLAY', argv)

if __name__ == '__main__':
    unittest.main()
