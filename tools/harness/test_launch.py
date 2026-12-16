"""Unit tests for the launch's safety (clientrun.py): a fresh mutex name per launch, the job object that kills a client
with its harness, the relaunch guard's notion of a harness-started client. No game client is run.

    python -m unittest discover -s tools/harness -p "test_launch.py"
"""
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
