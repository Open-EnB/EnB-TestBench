"""Does a test client touch the user's desktop? A watcher for one run, and the launch that keeps it from doing so.

    python tools/harness/deskguard.py watch PID [PID ...] [--seconds N] [--out FILE]
    python tools/harness/deskguard.py now

The user works at the machine while clients run (several at once under detrun.py --parallel): a client must never
take the foreground window, the keyboard focus or the mouse capture, clip the cursor, or sit on the screen in front
of the user's windows. The client's own reads of the cursor, keyboard and foreground are the proxy's
(d3d8shot.c, D3D8SHOT_INPUT=1); what this module checks is the system's side, from outside the client:

- Watch(pids).start() polls every 50 ms: the foreground window's process (GetForegroundWindow), the focus and the
  capture of the foreground thread (GetGUIThreadInfo), the cursor clip (GetClipCursor against the virtual screen),
  and each visible top-level window of the watched processes: where it is and whether any of it is on a monitor.
  Each change is a line in its log ('desktop: ...'); summary() counts the samples in which a watched process held
  the foreground, the focus or the capture, clipped the cursor, or had a window on screen.
- Watch(pids, give_back=True) also hands the foreground back to the window that had it (or to the desktop) when a
  watched process gets it (an off-screen run: whatever the user types would go to the client). The samples still count: the run's summary says
  TOUCHED. e2e.py asks for it only when the client is kept off the desktop (D3D8SHOT_DESKTOP=off), never when
  somebody uses the client's window.
- launch_flags() is what clientrun's and run.py's Popen of a client pass: STARTUPINFO with SW_SHOWNOACTIVATE (the
  first ShowWindow of the program does not activate it) and, with the proxy's D3D8SHOT_NOACTIVATE=1, the
  program's later ShowWindow / SetWindowPos / SetFocus / SetCapture / ReleaseCapture / MoveWindow calls keep it
  inactive and off the screen (d3d8shot.c Hook_Desktop).
"""
import argparse
import ctypes
import subprocess
import sys
import threading
import time
from ctypes import wintypes

SW_SHOWNOACTIVATE = 4
STARTF_USESHOWWINDOW = 0x1


def launch_flags():
    """Popen keyword arguments for a client that must not take the foreground: {'startupinfo': ...}."""
    if sys.platform != 'win32':
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= STARTF_USESHOWWINDOW
    si.wShowWindow = SW_SHOWNOACTIVATE
    return {'startupinfo': si}


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD), ('hwndActive', wintypes.HWND),
                ('hwndFocus', wintypes.HWND), ('hwndCapture', wintypes.HWND), ('hwndMenuOwner', wintypes.HWND),
                ('hwndMoveSize', wintypes.HWND), ('hwndCaret', wintypes.HWND), ('rcCaret', wintypes.RECT)]


def _user32():
    u = ctypes.WinDLL('user32', use_last_error=True)
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    u.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
    u.GetClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.IsIconic.argtypes = [wintypes.HWND]
    u.IsWindow.argtypes = [wintypes.HWND]
    u.GetShellWindow.restype = wintypes.HWND
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    u.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
    u.MonitorFromRect.restype = wintypes.HANDLE
    u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    return u


def window_pid(u, hwnd):
    if not hwnd:
        return 0
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def virtual_screen(u):
    """(left, top, right, bottom) of all monitors together."""
    x, y = u.GetSystemMetrics(76), u.GetSystemMetrics(77)         # SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN
    return (x, y, x + u.GetSystemMetrics(78), y + u.GetSystemMetrics(79))


def windows_of(u, pids):
    """[(hwnd, pid, (l, t, r, b), on_screen)] of the visible top-level windows of pids; on_screen: some of it is
    on a monitor and it is not minimized."""
    out = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        p = window_pid(u, h)
        if p in pids and u.IsWindowVisible(h):
            r = wintypes.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            on = (not u.IsIconic(h)) and r.right > r.left and r.bottom > r.top \
                and bool(u.MonitorFromRect(ctypes.byref(r), 0))           # MONITOR_DEFAULTTONULL
            out.append((h, p, (r.left, r.top, r.right, r.bottom), on))
        return True
    u.EnumWindows(proc(cb), 0)
    return out


def users_window(u, hwnd):
    """hwnd can take the foreground as the user's: it exists, is visible, not minimized and on a monitor. The window of
    another off-screen client (a parallel run's) is off every monitor, so it is never one."""
    if not hwnd or not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
        return False
    r = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    return bool(u.MonitorFromRect(ctypes.byref(r), 0))             # MONITOR_DEFAULTTONULL


def hand_back(u, client, to):
    """The foreground goes from a client's window to the window to. True when no window of that client has it."""
    me = ctypes.windll.kernel32.GetCurrentThreadId()
    tid = u.GetWindowThreadProcessId(client, None)
    joined = bool(u.AttachThreadInput(me, tid, True))     # Windows lets the foreground's own thread pass it on
    try:
        u.SetForegroundWindow(to)
    finally:
        if joined:
            u.AttachThreadInput(me, tid, False)
    fg = u.GetForegroundWindow()
    return bool(fg) and window_pid(u, fg) != window_pid(u, client)


def sample(u, pids):
    """One look at the desktop: a dict of what the watched pids hold."""
    fg = u.GetForegroundWindow()
    fg_pid = window_pid(u, fg)
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(GUITHREADINFO)
    tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
    focus = capture = 0
    if tid and u.GetGUIThreadInfo(tid, ctypes.byref(info)):
        focus, capture = info.hwndFocus or 0, info.hwndCapture or 0
    clip = wintypes.RECT()
    u.GetClipCursor(ctypes.byref(clip))
    clip_t = (clip.left, clip.top, clip.right, clip.bottom)
    wins = windows_of(u, pids)
    return {
        'foreground': fg_pid in pids,
        'fg': fg or 0,
        'fg_pid': fg_pid,
        'focus': window_pid(u, focus) in pids,
        'capture': window_pid(u, capture) in pids,
        'clipped': clip_t != virtual_screen(u),
        'clip': clip_t,
        'windows': [(f'0x{h:X}', p, r, on) for h, p, r, on in wins],
        'on_screen': any(on for _, _, _, on in wins),
    }


COUNTED = ('foreground', 'focus', 'capture', 'clipped', 'on_screen')


class Watch:
    """Polls the desktop in a thread while a run's clients live; pids is a set (add to it as clients start)."""

    def __init__(self, pids, log=None, interval=0.05, give_back=False):
        self.pids = set(pids)
        self.log = log              # a callable taking one line, or None
        self.interval = interval
        self.give_back = give_back  # hand the foreground back when a watched process gets it
        self._user_fg = 0           # the last foreground window that was the user's
        self._tries = 0             # this incident's samples
        self._said = None           # and the last result logged for it
        self.counts = dict.fromkeys(COUNTED, 0)
        self.samples = 0
        self.first = {}             # what -> the first sample's wall time it was seen
        self._stop = threading.Event()
        self._thread = None
        self._last = None
        self.error = None

    def _say(self, line):
        if self.log:
            self.log(line)

    def _foreground(self, u, s):
        """One sample's foreground, after it is counted and logged: remembered while it is the user's, handed back when
        a client has it (to the desktop when the user's window is gone). A refusal is tried again at the next four
        samples, then once a second."""
        if not s['foreground']:
            if users_window(u, s['fg']):
                self._user_fg = s['fg']
            self._tries, self._said = 0, None
            return
        if not self.give_back:
            return
        self._tries += 1
        if self._tries > 5 and self._tries % max(1, round(1 / self.interval)):
            return
        to, what = self._user_fg, f'0x{self._user_fg:X}'
        if not users_window(u, to):
            to, what = u.GetShellWindow(), 'the desktop (no window of the user known)'
        try:
            said = 'done' if hand_back(u, s['fg'], to) else 'refused'
        except Exception as e:      # noqa: BLE001 - the watching goes on, the run is TOUCHED already
            said = f'failed: {e!r}'
        if said != self._said and not self._stop.is_set():      # after stop() the log may be closed
            self._say(f'desktop: a client had the foreground; handing it back to {what}: {said}')
            self._said = said

    def _run(self):
        try:
            u = _user32()
            while not self._stop.is_set():
                s = sample(u, self.pids)
                self.samples += 1
                for k in COUNTED:
                    if s[k]:
                        self.counts[k] += 1
                        self.first.setdefault(k, time.time())
                state = (s['fg_pid'] if s['foreground'] else 0, s['focus'], s['capture'], s['clip'] if s['clipped']
                         else None, tuple((h, r, on) for h, _, r, on in s['windows']))
                if state != self._last:
                    flags = [k for k in COUNTED if s[k]]
                    self._say(f'desktop: {", ".join(flags) if flags else "untouched"}; windows '
                              + (' '.join(f'{h}@{r[0]},{r[1]},{r[2]},{r[3]}{"" if on else " off-screen"}'
                                          for h, _, r, on in s['windows']) or 'none'))
                    self._last = state
                self._foreground(u, s)      # last: it may wait on the client; this sample is counted and logged
                self._stop.wait(self.interval)
        except Exception as e:      # noqa: BLE001 - a watcher's failure is reported, never fatal to the run
            self.error = repr(e)
            self._say(f'desktop: watcher failed: {e!r}')

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(2)
            if self._thread.is_alive() and not self.error:
                self.error = 'still waiting on a window after 2 s'
        return self.summary()

    def summary(self):
        """One line: 'desktop: untouched in N samples' or what a client held and in how many samples."""
        held = [f'{k} {self.counts[k]}' for k in COUNTED if self.counts[k]]
        if self.error:
            return (f'desktop: watcher failed ({self.error}) after {self.samples} samples'
                    + (f'; TOUCHED ({", ".join(held)})' if held else ''))
        if not held:
            return f'desktop: untouched in {self.samples} samples'
        return f'desktop: TOUCHED ({", ".join(held)} of {self.samples} samples)'

    def touched(self):
        return any(self.counts.values())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    w = sub.add_parser('watch')
    w.add_argument('pids', nargs='+', type=int)
    w.add_argument('--seconds', type=float, default=60)
    w.add_argument('--out')
    sub.add_parser('now')
    a = ap.parse_args(argv)
    if a.cmd == 'now':
        s = sample(_user32(), set())
        print(s)
        return 0
    f = open(a.out, 'a', encoding='utf-8') if a.out else None

    def say(line):
        line = time.strftime('%H:%M:%S ') + line
        print(line, flush=True)
        if f:
            f.write(line + '\n')
            f.flush()
    watch = Watch(set(a.pids), say).start()
    time.sleep(a.seconds)
    say(watch.stop())
    return 1 if watch.touched() else 0


if __name__ == '__main__':
    sys.exit(main())
