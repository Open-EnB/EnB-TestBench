"""Unit tests for detcensus.py's release barrier: D3D8SHOT_BARRIER_RELEASE found in an exe's code (release_at) and the
passes of runs compared (read_releases, compare_releases). No game, no exe: the code is built here."""
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import detcensus  # noqa: E402


def wait(event):
    """call rand; cdq; mov ecx, 1000; idiv ecx; add edx, 2000; push edx; mov edx, [event]; push edx; call ebx"""
    return (b'\xe8\x00\x00\x00\x00\x99\xb9\xe8\x03\x00\x00\xf7\xf9\x81\xc2\xd0\x07\x00\x00\x52\x8b\x15'
            + struct.pack('<I', event) + b'\x52\xff\xd3')


def release_proc(event=0xBCB6DC, second_event=None, second=True):
    """Delayed_Release_Thread_Proc as retail has it (0x9FBA30): its two waits return to +0x27 and +0x119."""
    first = (b'\x51\x53\x56\x57' + b'\xe8\x00\x00\x00\x00\x99\xb9\xe8\x03\x00\x00'
             + b'\x8b\x1d' + struct.pack('<I', 0xC43E78) + b'\xf7\xf9\x81\xc2\xd0\x07\x00\x00\x52\x8b\x15'
             + struct.pack('<I', event) + b'\x52\xff\xd3')
    code = first + b'\x90' * (0xFC - len(first))
    if second:
        code += wait(second_event if second_event is not None else event)
    return code + b'\xc3' * 0x40


def reader(base, code):
    def rd(va, n):
        o = va - base
        return code[o:o + n] if 0 <= o < len(code) else b''
    return rd


class ReleaseAt(unittest.TestCase):
    def test_retail(self):
        self.assertEqual(detcensus.release_at(reader(0x9FBA30, release_proc()), 0x9FBA30), '9FBA30,9FBA57,9FBB49')

    def test_ours_moved(self):
        """client-exact's function sits 0x10 higher: so do its sites (the map gives the start)"""
        self.assertEqual(detcensus.release_at(reader(0x9FBA40, release_proc()), 0x9FBA40), '9FBA40,9FBA67,9FBB59')

    def test_not_found(self):
        self.assertIsNone(detcensus.release_at(reader(0x9FBA30, release_proc(second=False)), 0x9FBA30))
        self.assertIsNone(detcensus.release_at(reader(0x9FBA30, release_proc(second_event=0xBCB6E0)), 0x9FBA30))
        self.assertIsNone(detcensus.release_at(reader(0x9FBA30, b'\x90' * 0x200), 0x9FBA30))
        self.assertIsNone(detcensus.release_at(reader(0x9FBA30, release_proc()), 0x9FBA20))


LOG = """detclock: virtual; main thread 1
release: the delayed-release thread is 9 (its wait at 009FBA57), created by thread 1 at frame 2805; first due 48000.000 ms (timeout 2041 ms)
release: pass 1 at frame 2928, virtual 48800.000 ms (due 48041.000, timeout 2041 ms): parked again after 0.31 ms
release: pass 2 at frame 3076, virtual 51266.667 ms (due 51267.000, timeout 2467 ms): parked again after 0.20 ms
"""


class Releases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def run_dir(self, name, text):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        with open(os.path.join(d, 'detclock.log'), 'w') as f:
            f.write(text)
        return d

    def test_read(self):
        p = detcensus.read_releases(self.run_dir('a', LOG))
        self.assertEqual([(x[0], x[1], x[2], x[4]) for x in p], [(1, 2928, 48800.0, 2041), (2, 3076, 51266.667, 2467)])
        self.assertEqual(p[0][5], 'parked again after 0.31 ms')

    def test_compare(self):
        a = self.run_dir('a', LOG)
        b = self.run_dir('b', LOG.replace('0.31 ms', '1.50 ms'))             # real time is not compared
        c = self.run_dir('c', LOG.replace('frame 3076, virtual 51266.667', 'frame 3077, virtual 51283.333'))
        d = self.run_dir('d', LOG.split('release: pass 2')[0])
        rows = detcensus.compare_releases([(r, detcensus.read_releases(r)) for r in (a, b, c, d)])
        self.assertEqual([r[2] for r in rows], [None, None, 1, 1])


if __name__ == '__main__':
    unittest.main()
