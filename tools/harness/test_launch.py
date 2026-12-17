"""Unit tests for the launch's safety (clientrun.py): a fresh mutex name per launch, the job object that kills a client
with its harness, the relaunch guard's notion of a harness-started client. No game client is run.

    python -m unittest discover -s tools/harness -p "test_launch.py"
"""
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


if __name__ == '__main__':
    unittest.main()
