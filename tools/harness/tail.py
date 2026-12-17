"""A log that another process appends to, read as it grows through ONE long-lived handle.

Defender's on-access scanner scans a file when it is opened or created (and when a written one is closed), so a
reader that reopens a growing log at every poll pays a scan each time: e2e polls its logs every 5-20 ms (2026-12-16:
testserver.log, d3d8shot_stamps.log, messages.log and audio.jsonl at 1,100-1,600 scans a session, README "Defender
and file churn"). Reading an already open handle costs no scan.

The handle shares reading, writing and deleting, so it stops nobody from writing, renaming or removing the file. If
the file at the path is replaced by another one (seen at most every RECHECK s, while there is nothing to read), the
new one is opened and read from the position reached, as a reopening reader would have read it. A file that is
shorter than what was read of it (truncated in place, as CREATE_ALWAYS does, or replaced by a shorter one) is read
from its start: waiting at the old position would drop what is written up to there. (One truncated and written past
that position again between two reads cannot be told from one that only grew.)
"""
import functools
import os
import time

RECHECK = 1.0
CHUNK = 1 << 20


@functools.lru_cache(maxsize=None)
def _kernel32():
    """kernel32 with CreateFileW declared: once, a log that is not there yet is tried at every poll."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    return k


def open_shared(path):
    """PATH opened unbuffered for reading, sharing read, write and delete; OSError as open raises it."""
    if os.name != 'nt':
        return open(path, 'rb', buffering=0)
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k = _kernel32()
    handle = k.CreateFileW(os.fspath(path), 0x80000000, 0x7, None, 3, 0x80, None)   # GENERIC_READ, OPEN_EXISTING
    if handle is None or handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        k.CloseHandle(wintypes.HANDLE(handle))
        raise
    return os.fdopen(fd, 'rb', buffering=0)


class Tail:
    def __init__(self, path, clock=time.monotonic, restarted=None):
        self.path = path
        self.pos = 0                    # the bytes read
        self.f = None
        self.clock = clock
        self.checked = 0.0
        self.on_restart = restarted     # called when the file is read from its start again

    def read(self, limit=CHUNK):
        """The next bytes of the file, at most LIMIT: b'' while there are none, or no file yet."""
        if self.f is None:
            try:
                self._open()
            except OSError:
                return b''
        else:
            self._rewind_if_shorter()
        data = self.f.read(limit) or b''
        if not data and self._replaced():
            data = self.f.read(limit) or b''
        self.pos += len(data)
        return data

    def exists(self):
        return self.f is not None or os.path.isfile(self.path)

    def _open(self):
        f = open_shared(self.path)
        self.f, self.checked = f, self.clock()
        self._rewind_if_shorter()
        f.seek(self.pos)

    def _rewind_if_shorter(self):
        """The open file is shorter than what was read: from its start."""
        if os.fstat(self.f.fileno()).st_size < self.pos:
            self.pos = 0
            self.f.seek(0)
            self.restarted()

    def restarted(self):
        if self.on_restart:
            self.on_restart()

    def _replaced(self):
        """Another file at the path now: it is opened in the old one's place."""
        now = self.clock()
        if now - self.checked < RECHECK:
            return False
        self.checked = now
        try:
            there, here = os.stat(self.path), os.fstat(self.f.fileno())
            if (there.st_ino, there.st_dev) == (here.st_ino, here.st_dev) or not there.st_ino:
                return False
            old = self.f
            self._open()
        except OSError:
            return False
        old.close()
        return True

    def close(self):
        if self.f is not None:
            self.f.close()
            self.f = None


class TailLines(Tail):
    """A Tail's complete lines ('\\n' ended, the end of line removed), each given once."""

    def __init__(self, path, clock=time.monotonic):
        super().__init__(path, clock)
        self.part = b''

    def restarted(self):
        self.part = b''                 # the partial line was the old text's

    def lines(self):
        done = []
        while True:
            chunk = self.read()         # may clear self.part (restarted)
            *whole, self.part = (self.part + chunk).split(b'\n')
            done += whole
            if len(chunk) < CHUNK:
                return [line.rstrip(b'\r') for line in done]
