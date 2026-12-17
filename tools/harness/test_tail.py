"""tail.py: a growing log read through one handle."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tail  # noqa: E402


class TailTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, 'log.txt')
        self.now = 100.0

    def clock(self):
        return self.now

    def append(self, data):
        with open(self.path, 'ab') as f:
            f.write(data)

    def test_one_open_however_often_it_is_read(self):
        t = tail.Tail(self.path, self.clock)
        self.addCleanup(t.close)
        self.assertEqual(t.read(), b'')               # not there yet
        self.assertFalse(t.exists())
        with mock.patch.object(tail, 'open_shared', wraps=tail.open_shared) as opened:
            self.append(b'one\n')
            self.assertEqual(t.read(), b'one\n')
            for k in range(20):
                self.assertEqual(t.read(), b'')
                self.append(b'%d\n' % k)
                self.now += 0.3                       # past RECHECK too: the same file is not opened again
                self.assertEqual(t.read(), b'%d\n' % k)
            self.assertEqual(opened.call_count, 1)

    def test_a_writer_that_stays_open(self):
        with open(self.path, 'wb', buffering=0) as f:
            t = tail.Tail(self.path, self.clock)
            self.addCleanup(t.close)
            for k in range(5):
                f.write(b'line %d\n' % k)
                self.assertEqual(t.read(), b'line %d\n' % k)

    def test_limit(self):
        self.append(b'abcdef')
        t = tail.Tail(self.path, self.clock)
        self.addCleanup(t.close)
        self.assertEqual(t.read(4), b'abcd')
        self.assertEqual(t.read(4), b'ef')
        self.assertEqual(t.pos, 6)

    def test_the_file_can_be_removed_and_made_again(self):
        self.append(b'old\n')
        t = tail.Tail(self.path, self.clock)
        self.addCleanup(t.close)
        self.assertEqual(t.read(), b'old\n')
        os.remove(self.path)                          # the handle shares deleting
        self.now += 2
        self.assertEqual(t.read(), b'')
        self.append(b'old\nnew\n')                   # another file at the path: read on from where it was
        self.now += 2
        self.assertEqual(t.read(), b'new\n')

    def test_truncated_in_place(self):
        """CREATE_ALWAYS (open 'wb') on the same file: read from its start, not waited for at the old position."""
        self.append(b'a long first life\n')
        restarted = []
        t = tail.Tail(self.path, self.clock, restarted=lambda: restarted.append(True))
        self.addCleanup(t.close)
        self.assertEqual(t.read(), b'a long first life\n')
        with open(self.path, 'wb') as f:
            f.write(b'new\n')
        self.assertEqual(t.read(), b'new\n')              # at once: no RECHECK to wait for, it is the same file
        self.assertEqual((t.pos, restarted), (4, [True]))
        self.append(b'more\n')
        self.assertEqual(t.read(), b'more\n')
        self.assertEqual(restarted, [True])

    def test_truncation_drops_the_partial_line(self):
        self.append(b'one\nhalf a line')
        t = tail.TailLines(self.path, self.clock)
        self.addCleanup(t.close)
        self.assertEqual(t.lines(), [b'one'])
        with open(self.path, 'wb') as f:
            f.write(b'two\n')
        self.assertEqual(t.lines(), [b'two'])

    def test_recreated_shorter(self):
        self.append(b'a long first life\n')
        t = tail.TailLines(self.path, self.clock)
        self.addCleanup(t.close)
        self.assertEqual(t.lines(), [b'a long first life'])
        os.remove(self.path)
        self.append(b'short\n')
        self.now += 2                                     # past RECHECK
        self.assertEqual(t.lines(), [b'short'])
        self.assertEqual(t.pos, 6)

    @unittest.skipUnless(sys.platform == 'win32', 'share modes')
    def test_a_sharing_violation_is_tried_again(self):
        import ctypes
        from ctypes import wintypes
        self.append(b'held\n')
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k.CreateFileW(self.path, 0x80000000, 0, None, 3, 0x80, None)    # no sharing at all
        self.assertNotEqual(handle, wintypes.HANDLE(-1).value)
        t = tail.Tail(self.path, self.clock)
        self.addCleanup(t.close)
        try:
            with self.assertRaises(OSError) as raised:
                tail.open_shared(self.path)
            self.assertEqual(raised.exception.winerror, 32)      # ERROR_SHARING_VIOLATION
            self.assertEqual(t.read(), b'')
        finally:
            k.CloseHandle(handle)
        self.assertEqual(t.read(), b'held\n')

    def test_complete_lines_once(self):
        t = tail.TailLines(self.path, self.clock)
        self.addCleanup(t.close)
        self.assertEqual(t.lines(), [])
        self.append(b'a\r\nb')
        self.assertEqual(t.lines(), [b'a'])
        self.append(b'c\nd\n')
        self.assertEqual(t.lines(), [b'bc', b'd'])
        self.assertEqual(t.lines(), [])


if __name__ == '__main__':
    unittest.main()
