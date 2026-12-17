"""camchan.py: the camera channel's reader (the publisher is its model of d3d8shot.c Camera_Publish)."""
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camchan  # noqa: E402


def text(frame, views=2):
    return ''.join(f'frame {frame} view {i} of {views}: ' + ' '.join(['1.00000'] * 16) + '\r\n'
                   for i in range(views)).encode()


@unittest.skipUnless(sys.platform == 'win32', 'named shared memory')
class CameraChannelTest(unittest.TestCase):
    def setUp(self):
        self.c = camchan.CameraChannel()
        self.addCleanup(self.c.close)

    def test_nothing_published(self):
        self.assertEqual(self.c.raw(), b'')
        self.assertEqual(self.c.read(), '')
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'camera.txt')
            self.assertFalse(self.c.save(path))
            self.assertFalse(os.path.exists(path))

    def test_the_newest_publication(self):
        for frame in (2, 4, 6):
            self.c.publish(text(frame))
            self.assertEqual(self.c.raw(), text(frame))
        self.c.publish(text(8, views=1))              # shorter than the slot's last text
        self.assertEqual(self.c.raw(), text(8, views=1))
        self.assertEqual(self.c.read(), text(8, views=1).decode().replace('\r', ''))

    def test_camera_txt_is_the_publication_byte_for_byte(self):
        self.c.publish(text(12))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'camera.txt')
            self.assertTrue(self.c.save(path))
            with open(path, 'rb') as f:
                self.assertEqual(f.read(), text(12))

    def test_opened_by_name(self):
        other = camchan.CameraChannel(self.c.name)    # as the proxy opens the harness's block
        self.addCleanup(other.close)
        other.publish(text(2))
        self.assertEqual(self.c.raw(), text(2))
        self.assertEqual(self.c.env(), {'D3D8SHOT_CAMERAMAP': self.c.name})

    def test_two_channels_made_at_once_are_apart(self):
        with mock.patch('time.monotonic_ns', return_value=1):       # both within one timer tick
            a, b = camchan.CameraChannel(), camchan.CameraChannel()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        self.assertNotEqual(a.name, b.name)
        a.publish(text(2))
        self.assertEqual(b.raw(), b'')
        b.publish(text(4))
        self.assertEqual((a.raw(), b.raw()), (text(2), text(4)))

    def test_the_publication_outlives_the_writer(self):
        writer = camchan.CameraChannel(self.c.name)
        writer.publish(text(2))
        writer.publish(text(4))
        writer.close()                                  # the client is gone: its handle on the block with it
        self.assertEqual(self.c.raw(), text(4))

    def test_a_writer_killed_midway_leaves_the_last_publication(self):
        self.c.publish(text(2))
        self.c.publish(text(4))
        other = camchan.HEADER + (3 & 1) * camchan.TEXT   # the slot of the publication never finished
        self.c.map[other:other + 8] = b'garbage!'
        self.assertEqual(self.c.raw(), text(4))

    def test_never_torn_while_written(self):
        stop = threading.Event()

        def writer():
            frame = 0
            while not stop.is_set():
                frame += 2
                self.c.publish(text(frame, views=4))
        self.c.publish(text(0, views=4))
        t = threading.Thread(target=writer)
        t.start()
        try:
            for _ in range(3000):
                got = self.c.raw()
                frames = {line.split()[1] for line in got.splitlines()}
                self.assertEqual(len(frames), 1, got)
                self.assertEqual(got, text(int(frames.pop()), views=4))
        finally:
            stop.set()
            t.join()


if __name__ == '__main__':
    unittest.main()
