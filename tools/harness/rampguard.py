"""The displays' gamma ramps stay as they were while harness clients run.

    python tools/harness/rampguard.py            the guard itself (ensure() starts it; a second one exits)
    python tools/harness/rampguard.py now        each display's ramp and whether a guard runs

A windowed client writes its own gamma ramp to the real display (SetDeviceGammaRamp), off the screen and from another
desktop too, and leaves it there when it is killed: the user's monitor turns brighter. One guard per machine, started
by e2e.py and clientrun.py before a client (ensure()), shared by every run and worktree:

- it keeps ONE original ramp per display, read only while no client of any kind runs. The first original must be the
  plain curve: an earlier client may have left its own. A display with another curve is not guarded, and the run says so;
- while a harness client runs, and GRACE s after the last one ended, it puts the original back when it changed;
- it writes nothing while any other client runs (the user's own game), nor to a display whose ramp cannot be read;
- it gives up until no client runs after BURST writes in 10 s (something else insists on its own ramp);
- it ends by itself IDLE s after the last client or ensure().

A harness client is one whose exe lies in client_data or ea_data (machine.py): inst\\NAME\\release or release. The
guard opens no handle on a client but to read its exe's path, and changes nothing in it: no run's result depends on
it. Its files are beside the client lock (clientlock.LOCK_ROOT): rampguard.log, rampguard.beat (its sign of life),
rampguard.want (the last ensure()).
"""
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import clientlock  # noqa: E402
import machine  # noqa: E402

NAMES = ('client.exe', 'enb_transitional_client.exe')
MUTEX = 'Local\\EnbTestBenchRampGuard'
GRACE = 3.0
BURST = 40
IDLE = 60.0
FRESH = 3.0             # a beat this young is a running guard's
START = 8.0             # ensure() waits this long for a new guard's first beat


def plain(r):
    """The plain curve, in either usual spelling (v * 256 or v * 257)."""
    return all(abs((r[c * 256 + i] >> 8) - i) <= 1 for c in range(3) for i in range(256))


def show(r):
    return [r[i] >> 8 for i in (32, 64, 128, 192, 255)]


class Guard:
    """The rules, without Windows: procs(now, ramps, own, other) at each look at the process list, ramps(now, ramps)
    in between. RAMPS is {display: tuple}, read BEFORE the process list was taken: a ramp read with no client in the
    later list is no client's. put(display, ramp) is True when the display then reads so."""

    def __init__(self, put, say, first_ok=plain):
        self.put, self.say, self.first_ok = put, say, first_ok
        self.original = {}
        self.idle = None                # the ramps at the last look without a client
        self.active = self.other = self.off = False
        self.last = None                # the last look with a client
        self.writes = []
        self.told = {}                  # display -> the ramp a line already said is not taken

    def procs(self, now, ramps, own, other):
        if other != self.other:
            self.say('another client runs: nothing is written' if other else 'the other client ended')
        self.other = other
        if own or other:
            self.idle, self.last = None, now
            for d, r in ramps.items():      # started beside a client: the plain curve is the original at any time
                if d not in self.original and self.first_ok(r):
                    self._take(d, r)
            if own and not self.active:
                self.active = True
                self.say('a harness client runs: guarding' if self.original else
                         'a harness client runs, but no original ramp was read: nothing is written')
            return self.ramps(now, ramps)
        if self.active:
            if now - self.last <= GRACE:
                return self.ramps(now, ramps)
            self.active = self.off = False
            self.writes = []
            self.say('no client left: the guard rests')
        before = self.idle or {}
        for d, r in ramps.items():
            if r == self.original.get(d):
                continue
            if d in self.original and d in before and before[d] != r:
                self._take(d, r)                    # changed between two looks without a client: the user's
            elif d not in self.original and self.first_ok(r):
                self._take(d, r)
            elif self.told.get(d) != r:
                self.told[d] = r
                self.say(f'{d} reads {show(r)}: not taken as the original')
        self.idle = {**before, **ramps}

    def _take(self, d, r):
        self.original[d] = r
        self.say(f'original {d} {show(r)}')

    def ramps(self, now, ramps):
        if not self.active or self.other or self.off:
            return
        for d, r in ramps.items():
            o = self.original.get(d)
            if o is None or r == o:
                continue
            self.writes = [t for t in self.writes if now - t < 10] + [now]
            if len(self.writes) > BURST:
                self.off = True
                self.say('too many changes: nothing more is written until no client runs')
                return
            self.say(f'{d} changed to {show(r)}: put back {"ok" if self.put(d, o) else "REFUSED"}')


def is_ours(path, roots):
    """A harness client's exe: under a root's inst or release folder."""
    p = os.path.normcase(os.path.abspath(path))
    return any(p.startswith(os.path.normcase(os.path.abspath(os.path.join(r, sub))) + os.sep)
               for r in roots if r for sub in ('inst', 'release'))


def files(root=None):
    root = root or clientlock.LOCK_ROOT
    return {k: os.path.join(root, 'rampguard.' + k) for k in ('log', 'beat', 'want')}


def beat(root=None):
    """The running guard's last sign of life, {'pid', 'displays', 'guarded'}, or None."""
    f = files(root)['beat']
    try:
        if abs(time.time() - os.path.getmtime(f)) > FRESH:
            return None
        with open(f, encoding='utf-8') as h:
            return json.load(h)
    except (OSError, ValueError):
        return None


def touch(path):
    with open(path, 'a', encoding='utf-8'):
        pass
    os.utime(path)


def verdict(b):
    if b is None:
        return "ramp guard: NOT running; a client may change the display's brightness"
    if not b['displays']:
        return 'ramp guard: no display has a gamma ramp here, nothing to guard'
    if b['guarded'] < b['displays']:
        return (f'ramp guard: only {b["guarded"]} of {b["displays"]} displays guarded; a curve was not the plain one '
                f'when the guard started')
    return f'ramp guard: pid {b["pid"]}, {b["guarded"]} display(s)'


def spawn(root):
    """A guard that outlives this run: out of its process tree and, where that is allowed, of its job."""
    flags = 0x00000008 | 0x00000200         # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    argv = [sys.executable, os.path.abspath(__file__), '--root', root]
    kw = dict(cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    try:
        return subprocess.Popen(argv, creationflags=flags | 0x01000000, **kw)       # CREATE_BREAKAWAY_FROM_JOB
    except OSError:
        return subprocess.Popen(argv, creationflags=flags, **kw)


def ensure(say=print, root=None):
    """Before a client starts: a guard runs, or say() tells why not. Never fails a run."""
    if sys.platform != 'win32':
        return None
    root = os.path.abspath(root or clientlock.LOCK_ROOT)
    try:
        os.makedirs(root, exist_ok=True)
        touch(files(root)['want'])          # before the look at the beat: a guard about to end looks at it last
        b = beat(root)
        if b is None:
            spawn(root)
            end = time.monotonic() + START
            while b is None and time.monotonic() < end:
                time.sleep(0.05)
                b = beat(root)
        say(verdict(b))
        return b
    except OSError as e:
        say(f'ramp guard: NOT running ({e})')
        return None


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('name', wintypes.WCHAR * 32), ('text', wintypes.WCHAR * 128),
                ('flags', wintypes.DWORD), ('id', wintypes.WCHAR * 128), ('key', wintypes.WCHAR * 128)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD),
                ('heap', ctypes.c_size_t), ('mod', wintypes.DWORD), ('threads', wintypes.DWORD),
                ('ppid', wintypes.DWORD), ('pri', wintypes.LONG), ('flags', wintypes.DWORD),
                ('exe', wintypes.WCHAR * 260)]


class Displays:
    """The attached displays' ramps through GDI."""

    def __init__(self):
        self.u, self.g = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
        self.g.CreateDCW.restype = ctypes.c_void_p
        self.g.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
        self.g.DeleteDC.argtypes = [ctypes.c_void_p]
        for f in (self.g.GetDeviceGammaRamp, self.g.SetDeviceGammaRamp):
            f.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.dcs = {}
        self.buf = (ctypes.c_ushort * 768)()

    def refresh(self):
        d, i, names = DISPLAY_DEVICEW(), 0, []
        d.cb = ctypes.sizeof(d)
        while self.u.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
            if d.flags & 1:                 # DISPLAY_DEVICE_ATTACHED_TO_DESKTOP
                names.append(d.name)
            i += 1
        for n in list(self.dcs):
            self.g.DeleteDC(self.dcs.pop(n))
        for n in names:
            dc = self.g.CreateDCW(n, n, None, None)
            if dc:
                self.dcs[n] = dc

    def read(self):
        return {n: tuple(self.buf) for n, dc in self.dcs.items() if self.g.GetDeviceGammaRamp(dc, self.buf)}

    def put(self, n, r):
        ok = self.g.SetDeviceGammaRamp(self.dcs[n], (ctypes.c_ushort * 768)(*r))
        return bool(ok and self.g.GetDeviceGammaRamp(self.dcs[n], self.buf) and tuple(self.buf) == r)


class Clients:
    """look() -> (a harness client runs, another client runs)."""

    def __init__(self, say):
        self.say, self.known = say, {}              # pid -> ours, or None while its path cannot be read
        self.roots = [machine.get('client_data'), machine.get('ea_data')]
        k = self.k = ctypes.WinDLL('kernel32')
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        for f in (k.Process32FirstW, k.Process32NextW):
            f.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.OpenProcess.restype = ctypes.c_void_p
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]

    def pids(self):
        s, e, out = self.k.CreateToolhelp32Snapshot(2, 0), PROCESSENTRY32W(), []
        e.size = ctypes.sizeof(e)
        more = self.k.Process32FirstW(s, ctypes.byref(e))
        while more:
            if e.exe.lower() in NAMES:
                out.append(e.pid)
            more = self.k.Process32NextW(s, ctypes.byref(e))
        self.k.CloseHandle(s)
        return out

    def path(self, pid):
        h = self.k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = self.k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        self.k.CloseHandle(h)
        return buf.value if ok else None

    def look(self):
        pids = self.pids()
        for p in [p for p in self.known if p not in pids]:
            del self.known[p]
            self.say(f'client {p} ended')
        for p in pids:
            if self.known.get(p) is None:
                path = self.path(p)
                new = is_ours(path, self.roots) if path else None
                if p not in self.known or new is not None:
                    self.say(f'client {p} {"a harness client" if new else "NOT a harness client"}: {path or "?"}')
                self.known[p] = new
        return any(self.known.values()), not all(self.known.values())


def serve(root):
    k = ctypes.WinDLL('kernel32')
    k.CreateMutexW.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    m = k.CreateMutexW(None, False, MUTEX)
    if not m or k.WaitForSingleObject(m, 2000) not in (0, 0x80):    # held: one guard runs (0x80: its holder died)
        return 'a ramp guard already runs'
    ctypes.WinDLL('winmm').timeBeginPeriod(1)
    f = files(root)
    os.makedirs(root, exist_ok=True)
    if os.path.exists(f['log']) and os.path.getsize(f['log']) > 1 << 20:
        os.replace(f['log'], f['log'] + '.old')
    with open(f['log'], 'a', encoding='utf-8') as log:
        def say(t):
            n = time.time()
            log.write(time.strftime('%m-%d %H:%M:%S', time.localtime(n)) + f'.{int(n % 1 * 1000):03} {t}\n')
            log.flush()
        say(f'guard starts, pid {os.getpid()}')
        try:
            watch(f, say)
            say('guard ends')
        except BaseException as e:
            say(f'guard fails: {e!r}')
            raise


def wanted(path):
    try:
        return time.time() - os.path.getmtime(path) < IDLE
    except OSError:
        return False


def watch(f, say):
    displays, clients = Displays(), Clients(say)
    guard = Guard(displays.put, say)
    next_dcs = next_list = next_beat = 0
    busy = time.monotonic()                 # the last look with a client
    while True:
        now = time.monotonic()
        if now >= next_dcs:
            displays.refresh()
            next_dcs = now + 2
        r = displays.read()
        if now < next_list:
            guard.ramps(now, r)
        else:
            next_list = now + 0.2
            own, other = clients.look()
            guard.procs(now, r, own, other)
            if own or other:
                busy = now
            if now >= next_beat:
                next_beat = now + 0.5
                try:
                    with open(f['beat'], 'w', encoding='utf-8') as h:
                        json.dump({'pid': os.getpid(), 'displays': len(r),
                                   'guarded': sum(d in guard.original for d in r)}, h)
                except OSError:
                    pass                    # a reader has it open: the next one
            if now - busy > IDLE and not wanted(f['want']):
                try:
                    os.remove(f['beat'])
                except OSError:
                    continue
                if not wanted(f['want']):   # an ensure() that touches it from here on finds no beat: a new guard
                    return
        time.sleep(0.004 if guard.active else 0.05)


def main():
    if sys.platform != 'win32':
        return 'rampguard: Windows only'
    root = sys.argv[sys.argv.index('--root') + 1] if '--root' in sys.argv else clientlock.LOCK_ROOT
    if 'now' in sys.argv[1:]:
        d = Displays()
        d.refresh()
        for n, r in d.read().items():
            print(f'{n} {show(r)}{" plain" if plain(r) else ""}')
        print(verdict(beat(root)))
        return 0
    return serve(root)


if __name__ == '__main__':
    sys.exit(main())
