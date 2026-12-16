"""Offline tests of the test server's Python tools (tools/testserver: logcmp.py, world_from_trace.py): no server
binary, no client, no game data.

python -m unittest discover -s tools -p "test_*.py" (or run this file).
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'testserver'))
import logcmp  # noqa: E402

LOG_A = ('t=0 #1 server -- scenario "s", listening on 127.0.0.2: auth 3800, global 3805, pace manual\n'
         't=5 #2 master#1 -> CLIENT_REDIRECT (0x0036) 10 bytes (sector 1070 at 127.0.0.2:3500) | 2e0400000200007fac0d\n'
         't=9 #3 sector#1 <- LOGIN (0x0002) 8 bytes on channel 1 | 0011223344556677\n')


class LogcmpTest(unittest.TestCase):
    def write(self, folder, text):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'testserver.log'), 'w', encoding='utf-8') as f:
            f.write(text)
        return folder

    def run_cmp(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            old = sys.argv
            sys.argv = ['logcmp.py'] + list(args)
            try:
                rc = logcmp.main()
            finally:
                sys.argv = old
        return rc, out.getvalue()

    def test_own_address_masked(self):
        """Two runs on different loopback addresses compare SAME: the address and its packed bytes are masked."""
        with tempfile.TemporaryDirectory() as d:
            a = self.write(os.path.join(d, 'a'), LOG_A)
            b = self.write(os.path.join(d, 'b'), LOG_A.replace('127.0.0.2', '127.0.0.3').replace('0200007f', '0300007f'))
            rc, out = self.run_cmp(a, b, '--time')
            self.assertEqual(rc, 0, out)
            self.assertIn('SAME (3 lines)', out)

    def test_time_column(self):
        """The time column counts only with --time."""
        with tempfile.TemporaryDirectory() as d:
            a = self.write(os.path.join(d, 'a'), LOG_A)
            b = self.write(os.path.join(d, 'b'), LOG_A.replace('t=9 ', 't=10 '))
            self.assertEqual(self.run_cmp(a, b)[0], 0)
            rc, out = self.run_cmp(a, b, '--time')
            self.assertEqual(rc, 1)
            self.assertIn('line 3', out)

    def test_payload_byte_ranges(self):
        """A line that differs only in its payload names the differing bytes."""
        with tempfile.TemporaryDirectory() as d:
            a = self.write(os.path.join(d, 'a'), LOG_A)
            b = self.write(os.path.join(d, 'b'), LOG_A.replace('0011223344556677', '00ff223344aabb77'))
            rc, out = self.run_cmp(a, b)
            self.assertEqual(rc, 1)
            self.assertIn('bytes 1, 5-6', out)

    def test_byte_ranges_longer(self):
        self.assertEqual(logcmp.byte_ranges('0011', '001122'), 'bytes 2')


class WorldFromTraceTest(unittest.TestCase):
    def test_one_channel_in_order(self):
        """One channel's messages, in order, as 's>c' / 'c>s' lines; other channels left out."""
        trace = [
            {'channel': 'proxy:1#9', 'dir': 'ClientToProxy', 'op': '0x0002', 'name': 'LOGIN', 'data': 'aa'},
            {'channel': 'proxy:1#8', 'dir': 'ProxyToClient', 'op': '0x0005', 'name': 'START', 'data': 'ff'},
            {'channel': 'proxy:1#9', 'dir': 'ProxyToClient', 'op': '0x0034', 'name': 'CLIENT_SET_TIME', 'data': '0102'},
            {'channel': 'proxy:1#9', 'dir': 'ProxyToClient', 'op': '0x0005', 'name': 'START', 'data': '03'},
        ]
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 't.trace.jsonl')
            with open(src, 'w', encoding='utf-8') as f:
                f.writelines(json.dumps(m) + '\n' for m in trace)
            out = os.path.join(d, 'w.world')
            r = subprocess.run([sys.executable, os.path.join(HERE, 'testserver', 'world_from_trace.py'), src,
                                '--channel', 'proxy:1#9', '--out', out], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = [ln for ln in open(out).read().splitlines() if not ln.startswith('#')]
            self.assertEqual(lines, ['c>s 0x0002 LOGIN aa', 's>c 0x0034 CLIENT_SET_TIME 0102', 's>c 0x0005 START 03'])


class ReplayFromTraceTest(unittest.TestCase):
    def test_net7_sessions_and_empty_skipped(self):
        """Groups Net-7 sector sessions by avatar, skips empty sessions, and records ms offsets from LOGIN."""
        import struct
        login_4520 = b'\x00' * 16 + struct.pack('>ii', 0x40000070, 4520) + b'\x00' * 113
        login_4510 = b'\x00' * 16 + struct.pack('>ii', 0x40000070, 4510) + b'\x00' * 113
        login_1910 = b'\x00' * 16 + struct.pack('>ii', 0x40000070, 1910) + b'\x00' * 113
        ship = struct.pack('<i', 0x40000070)
        av_desc = ship + b'Zanor\x00' + b'\x00' * 14 + b'\x00' * 20
        trace = [
            {'t': 10.0, 'channel': 'proxy:1#3', 'dir': 'ClientToProxy', 'op': '0x0002', 'name': 'LOGIN', 'data': login_4520.hex()},
            {'t': 10.25, 'channel': 'proxy:1#3', 'dir': 'ProxyToClient', 'op': '0x0047', 'name': 'CLIENT_SHIP', 'data': ship.hex()},
            {'t': 10.30, 'channel': 'proxy:1#3', 'dir': 'ProxyToClient', 'op': '0x0061', 'name': 'AVATAR_DESCRIPTION', 'data': av_desc.hex()},
            {'t': 20.0, 'channel': 'proxy:1#4', 'dir': 'ClientToProxy', 'op': '0x0002', 'name': 'LOGIN', 'data': login_4510.hex()},
            {'t': 21.5, 'channel': 'proxy:1#4', 'dir': 'ProxyToClient', 'op': '0x0005', 'name': 'START', 'data': ship.hex()},
            {'t': 25.0, 'channel': 'proxy:1#5', 'dir': 'ClientToProxy', 'op': '0x0002', 'name': 'LOGIN', 'data': login_1910.hex()},
        ]
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'cap.trace.jsonl')
            with open(src, 'w', encoding='utf-8') as f:
                f.writelines(json.dumps(m) + '\n' for m in trace)
            with open(os.path.join(d, 'cap.json'), 'w', encoding='utf-8') as f:
                json.dump({'Started': '2026-10-19T02:31:39.2408037-07:00', 'ServerAddress': '216.219.87.147'}, f)
            out = os.path.join(d, 'out.replay')
            r = subprocess.run([sys.executable, os.path.join(HERE, 'testserver', 'replay_from_trace.py'), src,
                                '--name', 'cap', '--out', out], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = [ln for ln in open(out).read().splitlines() if not ln.startswith('#')]
            self.assertEqual(lines, [
                'avatar 0x40000070 Zanor',
                'date 2026-10-19 02:31',
                'kind Net7',
                'file cap',
                'session proxy:1#3 4520 300',
                f'250 s>c 0x0047 CLIENT_SHIP {ship.hex()}',
                f'300 s>c 0x0061 AVATAR_DESCRIPTION {av_desc.hex()}',
                'session proxy:1#4 4510 1500',
                f'1500 s>c 0x0005 START {ship.hex()}',
            ])


class MadeOnceTest(unittest.TestCase):
    """run.py's lock around making recorded files: one maker at a time, a dead holder's lock taken over."""

    def setUp(self):
        import importlib
        self.tmp = tempfile.TemporaryDirectory()
        self.run = importlib.import_module('run')
        self.repo, self.run.REPO = self.run.REPO, self.tmp.name

    def tearDown(self):
        self.run.REPO = self.repo
        self.tmp.cleanup()

    def test_one_at_a_time(self):
        import threading
        import time
        inside, most = [0], [0]

        def make():
            with self.run.MadeOnce('replay'):
                inside[0] += 1
                most[0] = max(most[0], inside[0])
                time.sleep(0.2)
                inside[0] -= 1
        ts = [threading.Thread(target=make) for _ in range(3)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(most[0], 1)
        self.assertFalse(os.path.exists(self.run.MadeOnce('replay').dir))

    def test_stale_lock_taken_over(self):
        lock = self.run.MadeOnce('world')
        os.makedirs(lock.dir)
        old = os.path.getmtime(lock.dir) - 2 * lock.STALE
        os.utime(lock.dir, (old, old))
        with lock:
            self.assertTrue(os.path.isdir(lock.dir))
        self.assertFalse(os.path.exists(lock.dir))


if __name__ == '__main__':
    unittest.main()
