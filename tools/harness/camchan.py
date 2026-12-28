"""The camera channel: the harness's side of d3d8shot.c's D3D8SHOT_CAMERAMAP.

The proxy publishes the frame's view matrices at every 2nd Present into a named shared memory block this module
creates, as the text camera.txt used to hold ('frame N view K of M:' and 16 floats a line, CRLF). No file is written
per publication: a file rewritten every 2 frames was created, scanned by Defender and renamed each time (2026-12-16,
tools/harness/README.md "Defender and file churn").

macOS and Linux have no named mapping: there the block is a file of zeros in the run's folder and its path is the name,
as framesched.py's frame map. The client maps it and writes no file of its own (EnB-Next, frame_map_posix.cpp).

The block (d3d8shot.c CameraBlock): LONG count (publications so far; the newest is slot count & 1), LONG len[2], LONG
pad, char text[2][TEXT]. The proxy fills the other slot and raises count after it: a reader that sees count unchanged
after copying a slot has a whole one (read() retries otherwise), and a client killed while writing leaves the last
publication intact.
"""
import itertools
import mmap
import os
import struct
import time

TEXT = 4096                     # d3d8shot.c CAMERA_TEXT
HEADER = 16
SIZE = HEADER + 2 * TEXT
_serial = itertools.count()     # in the block's name: monotonic_ns() alone repeats within a timer tick (15.6 ms)


class CameraChannel:
    def __init__(self, name=None, folder=None):
        """folder: the block is a new file there (needed off Windows); None: a named mapping, the proxy's."""
        self.name = name or f'enb-camera-{os.getpid()}-{time.monotonic_ns()}-{next(_serial)}'
        if folder is None:
            self.map = mmap.mmap(-1, SIZE, tagname=self.name)     # the proxy opens the same block by this name
            return
        self.name = os.path.join(os.path.abspath(folder), self.name + '.map')
        with open(self.name, 'x+b') as f:       # x: never the block of an earlier run
            f.write(bytes(SIZE))
            f.flush()
            self.map = mmap.mmap(f.fileno(), SIZE)

    def env(self):
        return {'D3D8SHOT_CAMERAMAP': self.name}

    def _long(self, offset):
        return struct.unpack_from('<i', self.map, offset)[0]

    def raw(self):
        """The newest publication's bytes, b'' before the first."""
        for _ in range(1000):
            count = self._long(0)
            if count == 0:
                return b''
            slot = count & 1
            at = HEADER + slot * TEXT
            data = bytes(self.map[at:at + max(0, min(self._long(4 + 4 * slot), TEXT))])
            if self._long(0) == count:
                return data
        return b''

    def publish(self, data):
        """The proxy's half (d3d8shot.c Camera_Publish), for the tests: DATA into the other slot, then count."""
        count = self._long(0)
        slot = (count + 1) & 1
        at = HEADER + slot * TEXT
        data = data[:TEXT]
        self.map[at:at + len(data)] = data
        struct.pack_into('<i', self.map, 4 + 4 * slot, len(data))
        struct.pack_into('<i', self.map, 0, count + 1)

    def read(self):
        """The newest publication as text with '\\n' line ends (as a text-mode read of camera.txt gave), '' for none."""
        return self.raw().decode('ascii', 'replace').replace('\r\n', '\n')

    def save(self, path):
        """The newest publication to PATH, byte for byte what the proxy's camera file held; nothing before the first."""
        data = self.raw()
        if not data:
            return False
        with open(path, 'wb') as f:
            f.write(data)
        return True

    def close(self):
        self.map.close()
