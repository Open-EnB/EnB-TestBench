"""The displays' gamma ramps stay as they were while harness clients run.

    python tools/harness/rampguard.py            the guard itself (ensure() starts it; a second one exits)
    python tools/harness/rampguard.py now        each display's ramp and whether a guard runs

A windowed client writes its own gamma ramp to the real display (SetDeviceGammaRamp), off the screen and from another
desktop too, and leaves it there when it is killed: the user's monitor turns brighter. One guard per machine, started
by e2e.py and clientrun.py before a client (ensure()), shared by every run and worktree:

- it keeps ONE original ramp per display, read only while no harness client runs, nor another that may set a ramp. The
  first original must be the plain curve: an earlier client may have left its own. A display with another curve is not
  guarded, and the run says so. A display that reads plain again has the plain curve as its original from then on;
- while a harness client runs, and GRACE s after the last one ended (up to LAST s while a ramp is still wrong), it puts
  the original back when it changed; at most once a second after a refusal or BURST writes in 10 s. A program that
  changes the ramp step by step (f.lux) is therefore undone during a run;
- it writes nothing while another client runs that may set a ramp of its own (the user's own game: retail, an older
  EnB-Next), nor to a display whose ramp cannot be read; beside a harness client it goes on reading then, and logs
  when a ramp changed and it left it alone (once until the original is back), or cannot be read (rampcheck.py);
- an EnB-Next build whose exe and DLLs name no ramp function (names_in) is taken to set none: beside it a changed ramp
  is the harness client's, and is put back as if that game did not run. (A build that dropped only SetDeviceGammaRamp
  and kept the Direct3D device's SetGammaRamp, which has no name in a program, would be taken for one too.)
- it is no child of the run that started it, and it saves the originals while clients run: when it is killed all the
  same, the next guard puts them back;
- it logs when a ramp cannot be read while a harness client runs, and when it can again (rampcheck.py);
- it ends by itself IDLE s after the last client of those two kinds or ensure().

A harness client is one whose exe lies in a run's client_data or ea_data (machine.py): inst\\NAME\\release or release.
The guard opens no handle on a client but to read its exe's path, and changes nothing in it: no run's result depends on
it. Its files are in %LOCALAPPDATA%\\EnbTestBench: rampguard.log, .beat (its sign of life), .want (the last ensure(),
with the runs' folders), .saved (the originals while clients run).
"""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import clientlock  # noqa: E402
import machine  # noqa: E402

NAMES = ('client.exe', 'enb_transitional_client.exe')
RAMP_FUNCTIONS = (b'SetDeviceGammaRamp', b'SetGammaRamp', b'SetGammaControl', b'D3DKMTSetGammaRamp')
MUTEX = 'Local\\EnbTestBenchRampGuard'
GRACE = 3.0
BURST = 40
RETRY = 1.0
LAST = 30.0
IDLE = 60.0
FRESH = 3.0             # a beat this young is a running guard's
START = 8.0             # ensure() waits this long for a new guard's first beat
SAVED = 86400.0         # a killed guard's originals are used this long
WATCHED = 'another client runs: nothing is written; beside a harness client changes are logged'
ROOT = os.path.join(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir(), 'EnbTestBench')


def plain(r):
    """The plain curve, in either usual spelling (v * 256 or v * 257)."""
    return all(abs((r[c * 256 + i] >> 8) - i) <= 1 for c in range(3) for i in range(256))


def show(r):
    return [r[i] >> 8 for i in (32, 64, 128, 192, 255)]


class Guard:
    """The rules, without Windows: procs(now, ramps, own, other) at each look at the process list, ramps(now, ramps)
    in between. RAMPS is {display: tuple}, read BEFORE the process list was taken: a ramp read with no client in the
    later list is no client's. put(display, ramp): True when the display then reads so, False when refused, None when
    it must not be written now. saved: the originals a killed guard left behind; they are put back first."""

    def __init__(self, put, say, plain=plain, saved=None, now=0.0):
        self.put, self.say, self.plain = put, say, plain
        self.original = dict(saved or {})
        self.idle = None                # the ramps at the last look without a client
        self.active, self.other = bool(saved), False
        self.last = now                 # the last look with a client
        self.writes = {}                # display -> the times of its last writes
        self.next = {}                  # display -> no write before
        self.told = {}                  # display -> the ramp a line already said is not taken
        self.seen = set()               # the displays a line already said were left alone, or unread, beside another client
        self.unread = set()             # the displays a line said cannot be read; one for when they can again is due

    def procs(self, now, ramps, own, other):
        self._again(ramps)
        if other != self.other:
            self.say(WATCHED if other else 'the other client ended')
            self.seen, self.unread = set(), set()   # rampcheck.py starts anew at these lines too
        self.other = other
        for d, r in ramps.items():      # the plain curve is the original at any time
            if r != self.original.get(d) and self.plain(r):
                self._take(d, r)
        if own or other:
            self.idle, self.last = None, now
            if own and not self.active:
                self.active = True
                self.say('a harness client runs: guarding' if self.original else
                         'a harness client runs, but no original ramp was read: nothing is written')
            return self.ramps(now, ramps)
        if self.active:
            wrong = [d for d, r in ramps.items() if r != self.original.get(d, r)]
            if now - self.last <= (LAST if wrong else GRACE):
                return self.ramps(now, ramps)
            self.active = False
            self.writes, self.next = {}, {}
            self.say('no client left: the guard rests' + (f'; NOT put back: {", ".join(wrong)}' if wrong else ''))
        before = self.idle or {}
        for d, r in ramps.items():
            if r == self.original.get(d):
                continue
            if d in self.original and d in before and before[d] != r:
                self._take(d, r)                    # changed between two looks without a client: the user's
            elif self.told.get(d) != r:
                self.told[d] = r
                self.say(f'{d} reads {show(r)}: not taken as the original')
        self.idle = {**before, **ramps}

    def _take(self, d, r):
        self.original[d] = r
        self.say(f'original {d} {show(r)}')

    def _again(self, ramps):
        for d in sorted(self.unread & set(ramps)):
            self.unread.discard(d)
            self.say(f'{d} is read again')

    def _watch(self, ramps):
        for d in {**self.original, **ramps}:
            r = ramps.get(d)
            if r is not None and (r == self.original.get(d) or self.plain(r)):
                self.seen.discard(d)
            elif d not in self.seen:
                self.seen.add(d)
                self.say(f'{d} cannot be read beside another client' if r is None else
                         f'{d} changed to {show(r)}: left alone beside another client')

    def ramps(self, now, ramps):
        if not self.active:
            return
        if self.other:
            return self._watch(ramps)
        self._again(ramps)
        for d in self.original:
            if d not in ramps and d not in self.unread:
                self.unread.add(d)
                self.say(f'{d} cannot be read')
        for d, r in ramps.items():
            o = self.original.get(d)
            if o is None or r == o or self.plain(r) or now < self.next.get(d, now):
                continue
            ok = self.put(d, o)
            if ok is None:                          # another client has just started
                return self._watch({**self.original, d: r})
            self.seen.discard(d)
            w = self.writes[d] = [t for t in self.writes.get(d, []) if now - t < 10] + [now]
            slow = not ok or len(w) >= BURST
            if slow:
                self.next[d] = now + RETRY
            self.say(f'{d} changed to {show(r)}: put back {"ok" if ok else "REFUSED"}'
                     + (f'; again in {RETRY:.0f} s at the earliest' if slow else ''))


def is_ours(path, roots):
    """A harness client's exe: under a root's inst or release folder."""
    p = os.path.normcase(os.path.realpath(path))
    return any(p.startswith(os.path.normcase(os.path.realpath(os.path.join(r, sub))) + os.sep)
               for r in roots if r for sub in ('inst', 'release'))


def names_in(path):
    """The ramp functions a program file names, as an import or to look one up."""
    with open(path, 'rb') as h:
        data = h.read()
    return sorted(n.decode() for n in RAMP_FUNCTIONS if n in data)


def sets_no_ramp(path):
    """An EnB-Next client that names no ramp function, nor does any DLL beside it. Retail never counts: a Direct3D
    device's SetGammaRamp has no name in a program. In doubt False."""
    try:
        if os.path.basename(path).lower() != 'enb_transitional_client.exe':
            return False
        d = os.path.dirname(path)
        dlls = [os.path.join(d, n) for n in os.listdir(d) if n.lower().endswith('.dll')]
        return not any(names_in(f) for f in [path] + dlls)
    except OSError:
        return False


def files(root=None):
    return {k: os.path.join(root or ROOT, 'rampguard.' + k) for k in ('log', 'beat', 'want', 'saved')}


def read_json(path):
    """The file's object, or None."""
    try:
        with open(path, encoding='utf-8') as h:
            return json.load(h)
    except (OSError, ValueError):
        return None


def write_json(path, what):
    """Whole or not at all; False when it could not be written."""
    tmp = f'{path}.{os.getpid()}'
    try:
        with open(tmp, 'w', encoding='utf-8') as h:
            json.dump(what, h)
        os.replace(tmp, path)
        return True
    except OSError:                 # a reader has it open
        return False


def beat(root=None):
    """The running guard's last sign of life, {'pid', 'displays', 'guarded'}, or None."""
    f = files(root)['beat']
    try:
        if abs(time.time() - os.path.getmtime(f)) > FRESH:
            return None
    except OSError:
        return None
    b = read_json(f)
    return b if b and clientlock.pid_alive(b['pid']) else None


def want(root, roots):
    """The mark of a run about to start a client; the folders of all runs' clients are the file's lines."""
    f = files(root)['want']
    have = wanted_roots(f)
    with open(f, 'a', encoding='utf-8') as h:
        h.writelines(r + '\n' for r in roots if r and r not in have)
    os.utime(f)


def wanted_roots(path):
    try:
        with open(path, encoding='utf-8') as h:
            return [x for x in h.read().splitlines() if x]
    except (OSError, ValueError):
        return []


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
    """Starts a guard that outlives this run. A short-lived process in between (--start) starts it, so that its parent
    no longer exists and a tree kill of the run (taskkill /T, a task stop) does not reach it. True when it also left
    this run's job object."""
    kw = dict(cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    argv = [sys.executable, os.path.abspath(__file__), '--start', '--root', root]
    no_window, breakaway = 0x08000000, 0x01000000
    try:
        p = subprocess.Popen(argv, creationflags=no_window | breakaway, **kw)
    except OSError:
        p = subprocess.Popen(argv, creationflags=no_window, **kw)
    return p.wait(START) == 0


def start_guard(root):
    """--start: the guard, detached; 0 when it is out of the job, 3 when the job does not let it go."""
    flags = 0x00000008 | 0x00000200         # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    argv = [sys.executable, os.path.abspath(__file__), '--root', root]
    kw = dict(cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    try:
        subprocess.Popen(argv, creationflags=flags | 0x01000000, **kw)      # CREATE_BREAKAWAY_FROM_JOB
        return 0
    except OSError:
        subprocess.Popen(argv, creationflags=flags, **kw)
        return 3


def ensure(say=print, root=None):
    """Before a client starts: a guard runs, or say() tells why not. Never fails a run."""
    if sys.platform != 'win32':
        return None
    root = os.path.abspath(root or ROOT)
    try:
        os.makedirs(root, exist_ok=True)
        # before the look at the beat: a guard about to end looks at it last
        want(root, [machine.get('client_data'), machine.get('ea_data')])
        b, free = beat(root), True
        if b is None:
            free = spawn(root)
            end = time.monotonic() + START
            while b is None and time.monotonic() < end:
                time.sleep(0.05)
                b = beat(root)
        say(verdict(b) + ('' if free else "; it ends with this run's job"))
        return b
    except Exception as e:                  # a helper for the user's monitor: no reason to stop a run
        say(f'ramp guard: NOT running ({e!r})')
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
    """look() -> (a harness client runs, another client runs that may set a ramp)."""

    def __init__(self, say, want):
        self.say, self.want, self.known = say, want, {}     # known: pid -> ours, or None while its path cannot be read
        self.no_ramp = {}               # pid -> path of the other clients that set no ramp
        self.answer = False, False
        k = self.k = ctypes.WinDLL('kernel32')
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        for f in (k.Process32FirstW, k.Process32NextW):
            f.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.OpenProcess.restype = ctypes.c_void_p
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]

    def pids(self):
        """The clients' PIDs, or None when Windows gives no list."""
        s, e, out = self.k.CreateToolhelp32Snapshot(2, 0), PROCESSENTRY32W(), []
        if s in (None, ctypes.c_void_p(-1).value):
            return None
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
        if pids is None:
            return self.answer
        for p in [p for p in self.known if p not in pids]:
            del self.known[p]
            self.no_ramp.pop(p, None)
            self.say(f'client {p} ended')
        for p in [p for p, path in self.no_ramp.items() if self.path(p) != path]:
            del self.known[p], self.no_ramp[p]     # the PID may be another program's now: looked at anew
        for p in pids:
            if self.known.get(p) is None:
                path = self.path(p)
                new = is_ours(path, wanted_roots(self.want)) if path else None
                if p not in self.known or new is not None:
                    self.say(f'client {p} {"a harness client" if new else "NOT a harness client"}: {path or "?"}')
                self.known[p] = new
                if new is False and sets_no_ramp(path):
                    self.no_ramp[p] = path
                    self.say(f'client {p} names no ramp function: ramps are put back beside it')
        self.answer = any(self.known.values()), any(not ours and p not in self.no_ramp for p, ours in self.known.items())
        return self.answer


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
            try:
                log.write(time.strftime('%m-%d %H:%M:%S', time.localtime(n)) + f'.{int(n % 1 * 1000):03} {t}\n')
                log.flush()
            except OSError:
                pass                        # a full disk: the ramp matters more
        say(f'guard starts, pid {os.getpid()}')
        try:
            watch(f, say, Displays(), Clients(say, f['want']))
            say('guard ends')
        except BaseException as e:
            say(f'guard fails: {e!r}')
            raise


def wanted(path):
    try:
        return 0 <= time.time() - os.path.getmtime(path) + 1 < IDLE
    except OSError:
        return False


def boot_time():
    ticks = ctypes.WinDLL('kernel32').GetTickCount64
    ticks.restype = ctypes.c_uint64         # else negative from the 25th day on
    return time.time() - ticks() / 1000


def left_behind(path, since):
    """The originals of a guard that was killed while clients ran, {display: ramp}; none from before `since`, the
    system's start (which resets the ramps), nor older than SAVED (the user may have set another curve)."""
    try:
        if os.path.getmtime(path) < max(since, time.time() - SAVED):
            return {}
    except OSError:
        return {}
    s = read_json(path)
    if not isinstance(s, dict):
        return {}
    return {d: tuple(r) for d, r in s.items() if isinstance(r, list) and len(r) == 768}


def watch(f, say, displays, clients):
    def put(d, r):
        return None if clients.look()[1] else displays.put(d, r)    # the user's game may have started just now
    saved = left_behind(f['saved'], boot_time())
    if saved:
        say(f'an earlier guard was killed while clients ran: its originals are taken for {", ".join(saved)}')
    guard = Guard(put, say, saved=saved, now=time.monotonic())
    on_disk = saved or None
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
            if own or other or guard.active:
                busy = now
            if guard.active and guard.original != on_disk:
                if write_json(f['saved'], guard.original):
                    on_disk = dict(guard.original)
            elif not guard.active and on_disk is not None and all(r.get(d) == o for d, o in guard.original.items()):
                try:                        # all put back; else the file stays for the next guard
                    os.remove(f['saved'])
                    on_disk = None
                except FileNotFoundError:
                    on_disk = None
                except OSError:
                    pass                    # a reader has it open: at the next look
            if now >= next_beat:
                next_beat = now + 0.5
                write_json(f['beat'], {'pid': os.getpid(), 'displays': len(r),
                                       'guarded': sum(d in guard.original for d in r)})
            if now - busy > IDLE and not wanted(f['want']):
                try:
                    os.remove(f['beat'])
                except OSError:
                    pass                    # gone, or open in a reader: its pid is dead soon
                if not wanted(f['want']):   # an ensure() that marks it from here on finds no beat: a new guard
                    return
        time.sleep(0.004 if guard.active else 0.05)


def main():
    if sys.platform != 'win32':
        return 'rampguard: Windows only'
    root = sys.argv[sys.argv.index('--root') + 1] if '--root' in sys.argv else ROOT
    if 'now' in sys.argv[1:]:
        d = Displays()
        d.refresh()
        for n, r in d.read().items():
            print(f'{n} {show(r)}{" plain" if plain(r) else ""}')
        print(verdict(beat(root)))
        return 0
    if '--start' in sys.argv[1:]:
        return start_guard(root)
    return serve(root)


if __name__ == '__main__':
    sys.exit(main())
