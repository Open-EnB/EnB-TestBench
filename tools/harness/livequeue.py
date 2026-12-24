"""EnB-Next's client on the real clock: input through its queue, and the times of its frames.

    python tools/harness/livequeue.py RUN [--from REGEX --to REGEX] [--before S] [--within S]

A -HARNESS client reads its keyboard and mouse only from the harness's queue file (contract C-INP-1): a message posted
to its window is lost. Without --det there is no frame schedule (framesched.py: input by frame number, which says
nothing about time here), so e2e sends each message at its own time through this queue: LiveQueue. No frame is ever
held: the frame map's limit stays 0.

Gaps watches the frame map's count, about every millisecond, and writes presents.json. The report gives the longest
gap between two frames, the gaps over 33 and over 100 ms and the frames a second, of the whole run or of the spans
between a line of events.log that matches --from and the next one that matches --to.

What the numbers are:
- A gap counts with the time the count was SEEN standing still, so a pause of the watcher itself (a loaded PC, e2e's
  own work) is never the client's. A gap that may have been over 33 ms, but was not seen to be, is `unsure`.
- A gap that touches a span counts in full. events.log's times are when e2e read a line: after it was written, by
  20-50 ms in a wait and by seconds while a text step types. --before widens each span at its start,
  --within at its end.
- Only what was watched is measured, from the first frame the watcher saw to the end of the watch or of the client; a
  span outside it is `NOT MEASURED` (exit 1), one partly outside says how much is missing (exit 1).
"""
import argparse
import bisect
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
GAP_MS = 25.0           # shorter gaps are not kept
STEP = 0.01             # s: the frame count is kept this often
EXIT_ASK = 0.1          # s: how often the watcher asks whether the client has ended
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
        self.first = self.last = None   # (t, frame): the first frame seen; when the newest one was first seen
        self.polled = self.before = None    # the last look; the last one before the newest frame was seen
        self.poll = 0.0
        self.gaps, self.samples = [], []

    def _gap(self, t):
        """[start, ms seen still, ms at most, frame] of the gap from the newest frame to a change (or the end) at t."""
        since, frame = self.last
        return [round(since, 4), round((self.polled - since) * 1000, 1), round((t - self.before) * 1000, 1), frame]

    def look(self, t, frame):
        if not frame and self.last is None:
            return
        if self.last is None or frame != self.last[1]:
            if self.last is not None:
                self.poll = max(self.poll, t - self.polled)
                gap = self._gap(t)
                if gap[2] > GAP_MS:
                    self.gaps.append(gap)
                    bisect.insort(self.samples, tuple(self.last))       # the count's two edges, exactly
                    self.samples += [(self.polled, self.last[1]), (t, frame)]
            self.before = self.polled if self.last is not None else t   # the change came after this look
            self.last = (t, frame)
            if self.first is None:
                self.first = self.last
        else:
            self.poll = max(self.poll, t - self.polled)
        self.polled = t
        if not self.samples or t - self.samples[-1][0] >= STEP:
            self.samples.append((t, frame))

    def record(self, exited=False):
        """A gap still open at the last look counts up to it, also when the client had ended by then (exited): whether
        it stood still before it ended or ended at once is not known to less than EXIT_ASK."""
        gaps, samples = list(self.gaps), sorted(self.samples)
        if self.last:
            gap = self._gap(self.polled)
            if gap[2] > GAP_MS:
                if exited:
                    gap[1] = round(max(0.0, gap[1] - EXIT_ASK * 1000), 1)
                gaps.append(gap)
                bisect.insort(samples, tuple(self.last))
            samples = [s for s in samples if s[0] < self.polled] + [(self.polled, self.last[1])]
            samples = [(round(t, 4), frame) for t, frame in samples]
        return {'schema': 1, 'first': self.first, 'end': self.polled, 'exited': exited,
                'poll_ms': round(self.poll * 1000, 1), 'gaps': gaps, 'samples': samples}


class Watcher:
    """Gaps in a thread. now(): events.log's clock, read once (its steps are the PC's time setting); ended(): the
    client is gone."""

    def __init__(self, frame, now, ended=lambda: False):
        self.gaps, self.frame, self.ended = Gaps(), frame, ended
        self.offset = now() - time.perf_counter()
        self.stopped = threading.Event()
        self.exited = False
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
        asked = 0.0
        while not self.stopped.is_set():
            t = time.perf_counter()
            self.gaps.look(t + self.offset, self.frame())
            if t - asked > EXIT_ASK:
                asked = t
                if self.ended():
                    self.exited = True
                    return
            time.sleep(0.001)

    def stop(self, out):
        """Before the client is ended: afterwards the count stands still. -> the record, None the second time."""
        if self.stopped.is_set():
            return None
        self.stopped.set()
        self.thread.join(5)
        self._timer('timeEndPeriod')
        self.exited = self.exited or bool(self.ended())
        got = self.gaps.record(self.exited)
        with open(os.path.join(out, FILE), 'w', encoding='utf-8') as h:
            json.dump(got, h)
        return got


def measure(rec, a=None, b=None):
    """What was watched between two times (default: all of it), None when nothing was:
    {'seconds', 'fps', 'longest_ms', 'at_most_ms', 'over33', 'over100', 'unsure', 'unsure100', 'missing'}.
    longest_ms: 0 when no gap was seen over GAP_MS; at_most_ms: what the longest may have been; unsure, unsure100: gaps
    that may have been over 33 and over 100 ms; missing: the span's seconds that were not watched."""
    if not rec['first']:
        return None
    lo, hi = rec['first'][0], rec['end']
    a, b = lo if a is None else a, hi if b is None else b
    missing, a, b = max(0.0, lo - a) + max(0.0, b - hi), max(a, lo), min(b, hi)
    if b <= a:
        return None
    times = [t for t, _ in rec['samples']]

    def count(t):
        return rec['samples'][max(0, bisect.bisect_right(times, t) - 1)][1]
    gaps = [g for g in rec['gaps'] if g[0] < b and g[0] + g[2] / 1000 > a]
    seen = [g[1] for g in gaps]
    return {'seconds': round(b - a, 2), 'fps': round((count(b) - count(a)) / (b - a), 1),
            'longest_ms': max((ms for ms in seen if ms > GAP_MS), default=0.0),
            'at_most_ms': max((g[2] for g in gaps), default=0.0),
            'over33': sum(ms > 33 for ms in seen), 'over100': sum(ms > 100 for ms in seen),
            'unsure': sum(g[2] > 33 >= g[1] for g in gaps), 'unsure100': sum(g[2] > 100 >= g[1] for g in gaps),
            'missing': round(missing, 2)}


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


def report(folder, first=None, last=None, before=0.0, within=0.0, out=print):
    """One session's lines; 1 when something asked for was not measured."""
    with open(os.path.join(folder, FILE), encoding='utf-8') as h:
        rec = json.load(h)
    ended = ', the client ended by itself' if rec['exited'] else ''
    out(f'{folder}: watcher poll at most {rec["poll_ms"]} ms{ended}')
    rows, bad = [('whole run', None, None, False)], 0
    if first:
        try:
            with open(os.path.join(folder, 'events.log'), encoding='utf-8', errors='replace') as h:
                lines = h.read().splitlines()
        except OSError:
            out('  no events.log: no spans')
            return 1
        found = spans(lines, first, last)
        rows = [(text[:70], a - before, None if b is None else b + within, b is None) for a, b, text in found]
        stamped = [line.split(None, 1)[1] for line in lines if re.match(r'\s*\d+\.\d+ \S', line)]
        starts = sum(1 for text in stamped if re.search(first, text))
        if starts > len(rows):
            out(f'  {starts - len(rows)} --from line(s) inside another span: not reported by themselves')
        if not rows:
            out('  no line matches --from')
            return 1
    for text, a, b, open_end in rows:
        m = measure(rec, a, b)
        if m is None:
            out(f'  {text}: NOT MEASURED (no frame was watched then)')
            bad = 1
            continue
        longest = f'{m["longest_ms"]} ms' if m['longest_ms'] else f'under {GAP_MS:g} ms'
        if m['at_most_ms'] > max(GAP_MS, m['longest_ms'] + 5):
            longest = f'seen {longest}, at most {m["at_most_ms"]} ms'
        out(f'  {text}: {m["seconds"]} s, {m["fps"]} frames/s, longest gap {longest}, '
            f'{m["over33"]} over 33 ms, {m["over100"]} over 100 ms'
            + (f', unsure: {m["unsure"]} over 33, {m["unsure100"]} over 100' if m['unsure'] or m['unsure100'] else '')
            + (f' ({m["missing"]} s of it NOT WATCHED)' if m['missing'] else '')
            + (' (no end line)' if open_end else ''))
        bad = bad or int(m['missing'] > 0 and bool(first))
    return bad


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run')
    ap.add_argument('--from', dest='first')
    ap.add_argument('--to', dest='last')
    ap.add_argument('--before', type=float, default=0.0, help='start each span this many seconds earlier')
    ap.add_argument('--within', type=float, default=0.0, help='end each span this many seconds later')
    args = ap.parse_args(argv)
    if bool(args.first) != bool(args.last):
        ap.error('--from and --to go together')
    found = sorted(d for d, _, names in os.walk(args.run) if FILE in names)
    if not found:
        print(f'no {FILE} under {args.run}')
        return 2
    return max([report(d, args.first, args.last, args.before, args.within) for d in found])


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
