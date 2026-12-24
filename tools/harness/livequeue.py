"""EnB-Next's client on the real clock: input through its queue, and the times of its frames.

    python tools/harness/livequeue.py RUN [--from REGEX --to REGEX] [--within S]

A -HARNESS client reads its keyboard and mouse only from the harness's queue file (contract C-INP-1): a message posted
to its window is lost. Without --det there is no frame schedule (framesched.py: input by frame number, which says
nothing about time here), so e2e sends each message at its own time through this queue: LiveQueue. No frame is ever
held: the frame map's limit stays 0.

Gaps watches the frame map's count, about every millisecond, and writes presents.json: every gap between two frames
over GAP_MS, and the frames of each tenth of a second. Its times are events.log's. The report gives the longest gap,
the gaps over 33 and over 100 ms and the frames a second, of the whole run or of the spans between a line of
events.log that matches --from and the next one that matches --to (e.g. the test server's `late Sector: answer held`
and `answer sent`). A loaded PC makes gaps of its own: `poll` is the longest time the watcher itself was not run, and
a gap is known only to that.
"""
import argparse
import json
import os
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import framesched  # noqa: E402

FILE = 'presents.json'
GAP_MS = 25.0
SLOT = 0.1              # s: the frame counts' step
AHEAD = 2               # frames from the one presented to the one that reads a message


class LiveQueue:
    """The queue and the frame map of one session."""

    def __init__(self, out):
        self.sched = framesched.Schedule(out, file_backed=True)
        self.frame = self.sched.frame

    def env(self):
        return {'D3D8SHOT_QUEUE': self.sched.queue, 'D3D8SHOT_FRAMEMAP': self.sched.name}

    def sender(self, hwnd):
        """send(message, wParam, lParam) for clientrun.post_step / post_keys, in PostMessageW's place."""
        def send(msg, w, l):
            frame, w, l = self.frame() + AHEAD, w & 0xFFFFFFFF, l & 0xFFFFFFFF
            self.sched.append([f'm {frame} {hwnd or 0:x} {msg:x} {w:x} {l:x}'])
        return send

    def close(self):
        self.sched.close()


class Gaps:
    """The rules, without a thread: look(t, frame) at each poll."""

    def __init__(self):
        self.first = self.last = None   # (t, frame) of the first and the newest frame seen
        self.poll, self.polled = 0.0, None
        self.gaps, self.slots = [], {}

    def look(self, t, frame):
        if self.last is not None and frame != self.last[1]:
            ms = (t - self.last[0]) * 1000
            if ms > GAP_MS:
                self.gaps.append([round(self.last[0], 4), round(ms, 1), self.last[1]])
            k = int(t / SLOT)
            self.slots[k] = self.slots.get(k, 0) + frame - self.last[1]
        if self.polled is not None and self.last is not None:
            self.poll = max(self.poll, t - self.polled)
        self.polled = t
        if frame and (self.last is None or frame != self.last[1]):
            self.last = (t, frame)
            self.first = self.first or self.last

    def record(self, end):
        """end: the last look. A gap still open there counts up to it."""
        gaps = list(self.gaps)
        if self.last and (end - self.last[0]) * 1000 > GAP_MS:
            gaps.append([round(self.last[0], 4), round((end - self.last[0]) * 1000, 1), self.last[1]])
        return {'first': self.first, 'end': end, 'poll_ms': round(self.poll * 1000, 1), 'slot': SLOT, 'gaps': gaps,
                'slots': sorted(self.slots.items())}


class Watcher:
    """Gaps in a thread. now(): events.log's clock."""

    def __init__(self, frame, now):
        self.gaps, self.frame, self.now = Gaps(), frame, now
        self.stopped = threading.Event()
        self.end = now()
        self.thread = threading.Thread(target=self._run, daemon=True)

    @staticmethod
    def _timer(call):
        if sys.platform == 'win32':
            import ctypes
            getattr(ctypes.WinDLL('winmm'), call)(1)

    def start(self):
        self._timer('timeBeginPeriod')
        self.thread.start()
        return self

    def _run(self):
        while not self.stopped.is_set():
            self.end = self.now()
            self.gaps.look(self.end, self.frame())
            time.sleep(0.001)

    def stop(self, out):
        """Before the client is ended: afterwards the count stands still. -> the record, None the second time."""
        if self.stopped.is_set():
            return None
        self.stopped.set()
        self.thread.join(5)
        self._timer('timeEndPeriod')
        got = self.gaps.record(self.end)
        with open(os.path.join(out, FILE), 'w', encoding='utf-8') as h:
            json.dump(got, h)
        return got


def measure(rec, a=None, b=None):
    """{'seconds', 'fps', 'longest_ms', 'over33', 'over100'} between two times (default: the whole run). A gap that
    reaches into the span counts with its part inside."""
    a = rec['first'][0] if a is None else a
    b = rec['end'] if b is None else b
    inside = [(min(b, t + ms / 1000) - max(a, t)) * 1000 for t, ms, _ in rec['gaps']]
    inside = [ms for ms in inside if ms > 0]
    n = 0.0
    for k, frames in rec['slots']:
        lo, hi = k * rec['slot'], (k + 1) * rec['slot']
        n += frames * max(0.0, min(b, hi) - max(a, lo)) / rec['slot']
    return {'seconds': round(b - a, 2), 'fps': round(n / (b - a), 1) if b > a else 0.0,
            'longest_ms': round(max(inside), 1) if inside else 0.0,       # 0: none over GAP_MS
            'over33': sum(ms > 33 for ms in inside), 'over100': sum(ms > 100 for ms in inside)}


def spans(lines, first, last):
    """[(from, to, the from line's text)] of events.log's lines; a span with no end is (from, None, text)."""
    out, at = [], None
    for line in lines:
        m = re.match(r'\s*(\d+\.\d+) (.*)', line)
        if not m:
            continue
        if at is None and re.search(first, m[2]):
            at = (float(m[1]), m[2])
        elif at is not None and re.search(last, m[2]):
            out.append((at[0], float(m[1]), at[1]))
            at = None
    return out + ([(at[0], None, at[1])] if at else [])


def report(folder, first=None, last=None, within=0.0, out=print):
    """One session's lines; 1 when there is nothing to measure."""
    with open(os.path.join(folder, FILE), encoding='utf-8') as h:
        rec = json.load(h)
    out(f'{folder}: watcher poll at most {rec["poll_ms"]} ms')
    if not rec['first']:
        out('  no frame seen')
        return 1
    rows = [('whole run', None, None)]
    if first:
        with open(os.path.join(folder, 'events.log'), encoding='utf-8', errors='replace') as h:
            rows = [(text[:70], a, None if b is None else b + within)
                    for a, b, text in spans(h.read().splitlines(), first, last)]
        if not rows:
            out('  no line matches --from')
            return 1
    for text, a, b in rows:
        m = measure(rec, a, b)
        longest = m['longest_ms'] or f'under {GAP_MS:g}'
        out(f'  {text}: {m["seconds"]} s, {m["fps"]} frames/s, longest gap {longest} ms, '
            f'{m["over33"]} over 33 ms, {m["over100"]} over 100 ms' + (' (no end line)' if first and b is None else ''))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run')
    ap.add_argument('--from', dest='first')
    ap.add_argument('--to', dest='last')
    ap.add_argument('--within', type=float, default=0.0, help='count this many seconds after each span too')
    args = ap.parse_args(argv)
    if bool(args.first) != bool(args.last):
        ap.error('--from and --to go together')
    found = sorted(d for d, _, names in os.walk(args.run) if FILE in names)
    if not found:
        print(f'no {FILE} under {args.run}')
        return 2
    return max([report(d, args.first, args.last, args.within) for d in found])


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
