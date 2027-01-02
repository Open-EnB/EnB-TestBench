"""Unit tests for errbox.py: a program that the harness starts natively shows no Windows error box. No game client is run.

    python -m unittest discover -s tools/harness -p "test_errbox.py"
"""
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))

CHILD = 'import ctypes; print(ctypes.windll.kernel32.GetErrorMode() & 3)'
# A thread that starts at address 1: ctypes catches a fault in its own call, but nothing of Python's catches this one
CRASH = ('import ctypes; k = ctypes.WinDLL("kernel32"); '
         'k.CreateThread(None, 0, ctypes.c_void_p(1), None, 0, None); k.Sleep(20000)')
# The mode is set to 0 first: a shell above may have set the bits already, and then nothing would be proven.
PARENT = f'''
import ctypes, subprocess, sys
sys.path.insert(0, {HERE!r})
import errbox
ctypes.windll.kernel32.SetErrorMode(0)
ask = lambda: subprocess.run([sys.executable, "-c", {CHILD!r}], capture_output=True, text=True).stdout.strip()
print("before", ask())
errbox.none()
print("after", ask())
done = subprocess.run([sys.executable, "-c", {CRASH!r}], capture_output=True, timeout=30)
print("crash", hex(done.returncode & 0xFFFFFFFF))
'''


class ErrorBoxTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'win32', 'Windows only')
    def test_a_child_inherits_the_mode_and_a_crash_ends_it(self):
        done = subprocess.run([sys.executable, '-c', PARENT], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = dict(line.split() for line in done.stdout.splitlines())
        self.assertEqual(said['before'], '0', 'the child did not start from a clean mode')
        self.assertEqual(said['after'], '3')
        self.assertEqual(said['crash'], '0xc0000005')

    def test_only_the_native_starts_set_it(self):
        with open(os.path.join(HERE, 'clientrun.py'), encoding='utf-8') as f:
            source = f.read()
        native = re.split(r'\n    def ', source.split('\n    def use_native(')[1])[0]
        self.assertIn('errbox.none()', native)
        self.assertEqual(source.count('errbox.none()'), 1)
        with open(os.path.join(HERE, 'route_run.py'), encoding='utf-8') as f:
            route = f.read()
        self.assertEqual(route.count('errbox.none()'), 1)
        self.assertLess(route.index('errbox.none()'), route.index('server.launch_client('))

    def test_no_start_asks_for_the_default_mode(self):
        for folder in (HERE, os.path.join(HERE, '..', 'testserver')):   # run.py there starts the client
            for name in os.listdir(folder):
                if name.endswith('.py') and name != os.path.basename(__file__):
                    with open(os.path.join(folder, name), encoding='utf-8') as f:
                        text = f.read()
                    self.assertNotIn('CREATE_DEFAULT_ERROR_MODE', text, name)
                    self.assertNotIn('0x04000000', text, name)


if __name__ == '__main__':
    unittest.main()
