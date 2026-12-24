"""The state log, state.jsonl (docs/client-contract.md C-STA-1, C-STA-2; written under the shim by the d3d8 proxy's
D3D8Shot_State export, C-STA-4): read it and check its lines.

One JSON object a line:
  {"f": N, "ms": M, "task": "login"|"client"|"none", "view": NAME,
   "ship": {"pos": [3 floats], "rot": [9 floats, row-major], "vel": [3 floats]} or null,
   "target": an object id (integer) or null,
   "ui": {"windows": [names, in order], "focus": a name or null, "cursor": [x, y]},
   (a class the writer cannot name is the name "?"; null is "none": no focus)
   "audio": a count, and optionally "rng": {SOURCE: count, ...}}
"f" and "ms" come first (the proxy puts them there). Floats are hex bits (C-DRW-3): a string of exactly 8 hex digits,
the IEEE-754 binary32 bits. The checks:
  - every line parses as one JSON object, with C-STA-1's keys and no other;
  - "f" increases strictly from line to line, "ms" never decreases, frame 1's "ms" is 0 (the clock at activation);
  - with the clock layer's per-frame records (detclock_frames.txt, one line per frame point: 'N MS ...', MS the
    virtual clock after that point's step), each line's "ms" is C-STA-2's: floor(MS) of frame point f - 1;
  - with the frames the run asked for (ENB_STATE_LOG's range, D3D8SHOT_FRAMES, the queue's shot frames), no line is
    for another frame.

  python tools/harness/statelog.py check RUN\\state.jsonl [--clock RUN\\detclock_frames.txt | --live] [--range A-B]
      [--frames 1,2,...]

--live (harness-only; NOT a contract claim until contract 1.6, which docs/client-contract.md does not state yet): a
live run, where the clock layer is off. The proxy then stamps "ms" as the real ms since activation, from
timeGetTime() (frame 1 is 0), and writes state_clock.json beside state.jsonl at activation:
  {"timeGetTime": N, "wall": "YYYY-MM-DD HH:MM:SS.mmm"}
both clocks at that moment (the wall clock local time, from GetSystemTimePreciseAsFileTime, else
GetSystemTimeAsFileTime). A side file keeps state.jsonl's lines exactly as C-STA-1 defines them. check --live takes no
--clock (there are no per-frame records to check "ms" against): "ms" never decreases, frame 1's is 0, and
state_clock.json is there and well formed; the rest checks as without it. --live refuses a folder that holds
detclock_frames.txt (a stale state_clock.json must not stand in for the per-frame check), and a check without --live
or --clock refuses a folder that holds state_clock.json, saying which mode to use. The run needs ENB_STATE_LOG=A-B (the side
file is written for that range only), which e2e.py --live passes through; the run folder keeps both files.

compare: two runs' state logs field by field, frame by frame (O-STA-1: names and integers equal, floats bit-equal,
hex digits in either case), over the frames --from / --to bound (default: all). Exit 0 SAME, 1 DIFF, 2 NOT
COMPARABLE: a line that does not parse, a frame given twice, a frame in the bounds one log lacks, scenarios that do
not pair, a scenario longer in one run, or nothing compared; never SAME then. Each field that differs is reported with the number of frames
it differs in, the first one and a sample of both values; "ship" is compared as null or not, then ship.pos, ship.rot
and ship.vel where both have a ship; "rng" by the sources both log; one only one logs is reported NOT COMPARED (O-STA-3). With --e2e (each run's e2e.log),
the scenarios' frame ranges (their results' frame_start .. frame_end) are compared first; when they differ, frames
are paired per scenario from its start instead of by number. Either way no frame after the last scenario's frame_end is
compared or reported missing (O-STA-4: those frames are drawn while the harness kills the client, so how many there
are is its timing); how many each log has after it is printed; --to lowers that bound, never raises it. An e2e.log
whose sessions did not give a result for every scenario they started (the 'session of N: ...' notes) is NOT
COMPARABLE: the bound would cut a run that stopped early. state_diag.txt beside each state.jsonl, when there, is read
(O-STA-5): a faulting read of the retail state hook, an audio item logged for a frame after its line, or no audio
reporter (mss32log not loaded), each up to the bound by its frame, makes the comparison NOT COMPARABLE, with the
reason.

  python tools/harness/statelog.py compare A\\state.jsonl B\\state.jsonl [--from F] [--to L]
      [--e2e A\\e2e.log B\\e2e.log] [--samples N]

vel: each line's ship.vel recomputed from the log's own pos and ms by C-STA-1's rule in exact arithmetic, whoever wrote
it (the d3d8 proxy or a native client). Exit 0 all right, 1 a wrong one, 2 nothing to check (no line whose ship moved)
or a line it cannot use (no JSON object, f or ms not an integer, no ship, a malformed one). Opt-in: check does not call it.

  python tools/harness/statelog.py vel RUN\\state.jsonl
"""
import argparse
import datetime
import gzip
import json
import math
import os
import re
import struct
import sys
from fractions import Fraction

KEYS = ('f', 'ms', 'task', 'view', 'ship', 'target', 'ui', 'audio')
OPTIONAL = ('rng',)
TASKS = ('login', 'client', 'none')
# C-STA-1's view: a fixed list, "none" for any other or when the writer cannot tell
VIEWS = ('CharacterViewClass', 'MainViewClass', 'MenuViewClass', 'StarbaseViewClass', 'Movie3DViewClass',
         'ScriptedMovieViewClass', 'LoadingViewClass', 'none')
WALL = re.compile(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}\Z')
HEX = re.compile(r'[0-9a-fA-F]{8}\Z')


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_hex_float(v):
    """A float as C-DRW-3 logs it: its binary32 bits, 8 hex digits."""
    return isinstance(v, str) and bool(HEX.match(v))


def read(path):
    """[(line number, object or None, error or None)] for each non-empty line of PATH (.gz: a stored run's, gzipped)."""
    out = []
    with (gzip.open(path, 'rt', encoding='utf-8') if path.endswith('.gz') else open(path, encoding='utf-8')) as f:
        for i, line in enumerate(f, 1):
            line = line.rstrip('\r\n')
            if not line.strip():
                out.append((i, None, 'empty line'))
                continue
            try:
                obj = json.loads(line, object_pairs_hook=_pairs)
            except ValueError as e:
                out.append((i, None, f'not JSON: {e}'))
                continue
            if not isinstance(obj, dict):
                out.append((i, None, 'not a JSON object'))
                continue
            out.append((i, obj, None))
    return out


class _Dup(dict):
    pass


def _pairs(pairs):
    d = _Dup()
    d.order = [k for k, _ in pairs]
    d.dups = sorted({k for k in d.order if d.order.count(k) > 1})
    d.update(pairs)
    return d


def _floats(v, n):
    return isinstance(v, list) and len(v) == n and all(is_hex_float(x) for x in v)


def check_object(obj):
    """C-STA-1's shape of one line: [problem, ...]."""
    p = []
    for where, o in (('', obj), ('ship.', obj.get('ship')), ('ui.', obj.get('ui')), ('rng.', obj.get('rng'))):
        dups = getattr(o, 'dups', [])
        if dups:
            p.append(f'key given twice: {", ".join(where + k for k in dups)}')
    order = getattr(obj, 'order', list(obj))
    if order[:2] != ['f', 'ms']:
        p.append(f'"f" and "ms" are not first ({order[:2]})')
    missing = [k for k in KEYS if k not in obj]
    if missing:
        p.append(f'missing: {", ".join(missing)}')
    extra = [k for k in obj if k not in KEYS and k not in OPTIONAL]
    if extra:
        p.append(f'not in C-STA-1: {", ".join(extra)}')
    if 'f' in obj and not (_int(obj['f']) and obj['f'] >= 1):
        p.append(f'"f" is not a frame number: {obj["f"]!r}')
    if 'ms' in obj and not (_int(obj['ms']) and obj['ms'] >= 0):
        p.append(f'"ms" is not a whole ms count: {obj["ms"]!r}')
    if 'task' in obj and obj['task'] not in TASKS:
        p.append(f'"task" is not one of {"/".join(TASKS)}: {obj["task"]!r}')
    if 'view' in obj and obj['view'] not in VIEWS:
        p.append(f'"view" is not one of C-STA-1\'s views or "none": {obj["view"]!r}')
    if 'ship' in obj and obj['ship'] is not None:
        s = obj['ship']
        if not isinstance(s, dict) or sorted(s) != ['pos', 'rot', 'vel']:
            p.append(f'"ship" is not null or {{pos, rot, vel}}: {s!r}')
        else:
            for k, n in (('pos', 3), ('rot', 9), ('vel', 3)):
                if not _floats(s[k], n):
                    p.append(f'"ship.{k}" is not {n} hex floats: {s[k]!r}')
    if 'target' in obj and obj['target'] is not None and not _int(obj['target']):
        p.append(f'"target" is not an object id or null: {obj["target"]!r}')
    if 'ui' in obj:
        u = obj['ui']
        if not isinstance(u, dict) or sorted(u) != ['cursor', 'focus', 'windows']:
            p.append(f'"ui" is not {{windows, focus, cursor}}: {u!r}')
        else:
            if not (isinstance(u['windows'], list) and all(isinstance(w, str) for w in u['windows'])):
                p.append(f'"ui.windows" is not a list of names: {u["windows"]!r}')
            if u['focus'] is not None and not isinstance(u['focus'], str):
                p.append(f'"ui.focus" is not a name or null: {u["focus"]!r}')
            if not (isinstance(u['cursor'], list) and len(u['cursor']) == 2 and all(_int(c) for c in u['cursor'])):
                p.append(f'"ui.cursor" is not [x, y]: {u["cursor"]!r}')
    if 'audio' in obj and not (_int(obj['audio']) and obj['audio'] >= 0):
        p.append(f'"audio" is not a count: {obj["audio"]!r}')
    if 'rng' in obj:
        r = obj['rng']
        if not (isinstance(r, dict) and all(isinstance(k, str) and _int(v) and v >= 0 for k, v in r.items())):
            p.append(f'"rng" is not {{SOURCE: count}}: {r!r}')
    return p


def clock_steps(path):
    """detclock_frames.txt -> {N: floor(virtual ms after frame point N's step)}. C-FRM-4: each line starts
    'N virtual_ms'; lines starting '#' (detclock.c writes a header) and blank lines are comments."""
    steps = {}
    with open(path, encoding='latin1') as f:
        for i, line in enumerate(f, 1):
            w = line.split()
            if not w or w[0].startswith('#'):
                continue
            if len(w) < 2:
                raise ValueError(f'{path}:{i}: not "N virtual_ms ...": {line.rstrip()!r}')
            steps[int(w[0])] = math.floor(float(w[1]))
    return steps


def expected_ms(f, steps):
    """C-STA-2: frame 1, the clock at activation (0); frame f, the clock after frame point f - 1's step (None:
    no record of it)."""
    return 0 if f == 1 else steps.get(f - 1)


def check_clock_file(path):
    """[problem] for state_clock.json (--live): one JSON object with exactly 'timeGetTime' (an integer, 0 .. 2^32 - 1)
    and 'wall' ('YYYY-MM-DD HH:MM:SS.mmm', a real date and time)."""
    try:
        with open(path, encoding='utf-8') as f:
            text = f.read()
    except OSError as e:
        return [f'{path}: not readable ({e.strerror or e})']
    try:
        o = json.loads(text)
    except ValueError as e:
        return [f'{path}: not JSON ({e})']
    if not isinstance(o, dict):
        return [f'{path}: not a JSON object']
    probs = []
    if set(o) != {'timeGetTime', 'wall'}:
        probs.append(f'{path}: keys {sorted(o)}, want [\'timeGetTime\', \'wall\']')
    t = o.get('timeGetTime')
    if not _int(t) or not 0 <= t < 2 ** 32:
        probs.append(f'{path}: "timeGetTime" {t!r} is not an integer in 0 .. 2^32 - 1')
    w = o.get('wall')
    if not isinstance(w, str) or not WALL.match(w):
        probs.append(f'{path}: "wall" {w!r} is not YYYY-MM-DD HH:MM:SS.mmm')
    else:
        try:
            datetime.datetime.strptime(w[:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            probs.append(f'{path}: "wall" {w!r} is not a real date and time')
    return probs


def parse_range(text):
    m = re.fullmatch(r'\s*(\d+)\s*-\s*(\d+)\s*', text or '')
    if not m or not 1 <= int(m.group(1)) <= int(m.group(2)):
        raise ValueError(f'not A-B with 1 <= A <= B: {text!r}')
    return int(m.group(1)), int(m.group(2))


def check(lines, steps=None, allowed=None):
    """[(line number, problem)] over read()'s lines. STEPS: clock_steps(); ALLOWED: a set of frame numbers or a
    predicate, the frames that may have a line."""
    probs = []
    last_f = last_ms = None
    for i, obj, err in lines:
        if err:
            probs.append((i, err))
            continue
        probs += [(i, x) for x in check_object(obj)]
        f, ms = obj.get('f'), obj.get('ms')
        if not (_int(f) and _int(ms)):
            continue
        if last_f is not None and f <= last_f:
            probs.append((i, f'"f" {f} does not increase (the line before: {last_f})'))
        if last_ms is not None and ms < last_ms:
            probs.append((i, f'"ms" {ms} goes back (the line before: {last_ms})'))
        if f == 1 and ms != 0:
            probs.append((i, f'frame 1\'s "ms" is {ms}, not 0 (the clock at activation)'))
        if steps is not None and f > 1:
            want = expected_ms(f, steps)
            if want is None:
                probs.append((i, f'no clock record of frame point {f - 1}'))
            elif ms != want:
                probs.append((i, f'"ms" {ms}, not {want} (the clock after frame point {f - 1}\'s step)'))
        if allowed is not None and not (allowed(f) if callable(allowed) else f in allowed):
            probs.append((i, f'frame {f} was not asked for'))
        last_f, last_ms = f, ms
    return probs


FIELDS = ('ms', 'task', 'view', 'ship', 'ship.pos', 'ship.rot', 'ship.vel', 'target', 'ui.windows', 'ui.focus',
          'ui.cursor', 'audio')


def fields(obj):
    """{field: value} of one line, the ship's parts only with a ship, "rng" by source."""
    ship, ui = obj.get('ship'), obj.get('ui') or {}
    out = {'ms': obj.get('ms'), 'task': obj.get('task'), 'view': obj.get('view'),
           'ship': 'null' if ship is None else 'ship', 'target': obj.get('target'),
           'ui.windows': ui.get('windows'), 'ui.focus': ui.get('focus'), 'ui.cursor': ui.get('cursor'),
           'audio': obj.get('audio')}
    if isinstance(ship, dict):
        for k in ('pos', 'rot', 'vel'):     # hex bits compared as bits: case is not a difference
            v = ship.get(k)
            out['ship.' + k] = [x.lower() if isinstance(x, str) else x for x in v] if isinstance(v, list) else v
    for k, v in (obj.get('rng') or {}).items():
        out['rng.' + k] = v
    return out


def scenario_ranges(e2e_log):
    """[(name, frame_start, frame_end)] of an e2e.log's results, in order."""
    out = []
    with open(e2e_log, encoding='utf-8', errors='replace') as f:
        for line in f:
            i = line.find(' result: {')
            if i < 0:
                continue
            try:
                r = json.loads(line[i + len(' result: '):])
            except ValueError:
                continue
            if _int(r.get('frame_start')) and _int(r.get('frame_end')):
                out.append((r.get('name'), r['frame_start'], r['frame_end']))
    return out


SESSION = re.compile(r' session of (\d+): (.*?); exe ')
FAULT = re.compile(r'state hook: .*\(a fault\)')
NOTE_FRAME = re.compile(r'^\s*\d+ frame (\d+): ')
NO_REPORTER = re.compile(r'no audio reporter')
FAULTS = re.compile(r'state hook: \d+ lines, (\d+) faulting reads')
LATE = re.compile(r'an audio item logged for frame (\d+) ')
LATE_TOTAL = re.compile(r'audio: (\d+) audio items logged for a frame after its line \(the earliest frame (\d+)\)')


def sessions_complete(e2e_log):
    """[problem]: each 'session of N: a, b, ...' note's scenarios, in order, against the results with frame ranges
    (scenario_ranges): a session that stopped before its last result leaves the bound (O-STA-4) cutting it short."""
    planned = []
    with open(e2e_log, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = SESSION.search(line)
            if m:
                planned += [x.strip() for x in m.group(2).split(',')][:int(m.group(1))]
    got = [x[0] for x in scenario_ranges(e2e_log)]
    if planned != got:
        missing = [n for n in planned if n not in got]
        return [f'{e2e_log}: {len(got)} of {len(planned)} scenarios gave a frame range'
                + (f' (none for {", ".join(missing[:5])}{" ..." if len(missing) > 5 else ""})' if missing else
                   ' (another order)')]
    return []


def diag_problems(state_path, hi=None):
    """[problem] from state_diag.txt beside a state.jsonl (O-STA-5): the retail hook's faulting reads (each kind's
    note carries its frame: up to frame hi; the count at detach, which has none, only when no note does), audio items
    logged for a frame after its line (up to frame hi), and no audio reporter loaded. No file: none."""
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(state_path)), 'state_diag.txt')
    if not os.path.exists(path):
        return []
    faults, noted, counted, late, reporter = 0, False, 0, [], False
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            at = NOTE_FRAME.match(line)
            inside = not at or hi is None or int(at.group(1)) <= hi
            m = FAULTS.search(line)
            if m:
                counted = max(counted, int(m.group(1)))
            elif FAULT.search(line):
                noted = True
                faults += 1 if inside else 0
            if NO_REPORTER.search(line) and inside:
                reporter = True
            m = LATE.search(line) or LATE_TOTAL.search(line)
            if m:
                frame = int(m.group(m.lastindex))
                if hi is None or frame <= hi:
                    late.append(frame)
    out = []
    if faults or (counted and not noted):
        out.append(f'{path}: the state hook\'s reads faulted ({faults or counted}): fields written null (O-STA-5)')
    if reporter:
        out.append(f'{path}: no audio reporter (mss32log not loaded): "audio" is not the game\'s count (O-STA-5)')
    if late:
        out.append(f'{path}: audio items logged after their frame\'s line (frame {min(late)} first): "audio" short '
                   f'of the audio log (O-STA-5)')
    return out


def pairs(a, b, lo=None, hi=None, ranges=None):
    """([(fa, fb)], [problem]): the frames to compare. Without ranges, the frames both logs have; with ranges ((A's,
    B's), each scenario_ranges()), per scenario from its start. Problems: scenarios that do not pair (another count
    or name), and the frames of a scenario one run drew and the other did not (a longer scenario's tail)."""
    inside = lambda f: (lo is None or f >= lo) and (hi is None or f <= hi)  # noqa: E731
    if not ranges:
        return [(f, f) for f in sorted(set(a) & set(b)) if inside(f)], []
    ra, rb = ranges
    out, probs = [], []
    if [x[0] for x in ra] != [x[0] for x in rb]:
        probs.append(f'scenarios differ: A {len(ra)} ({", ".join(str(x[0]) for x in ra)}), '
                     f'B {len(rb)} ({", ".join(str(x[0]) for x in rb)})')
    for (na, sa, ea), (nb, sb, eb) in zip(ra, rb):
        if ea - sa != eb - sb:
            probs.append(f'{na}: {ea - sa} frames in A, {eb - sb} in B: the last {abs((ea - sa) - (eb - sb))} of '
                         f'the longer one not compared')
        for k in range(1, min(ea - sa, eb - sb) + 1):
            fa, fb = sa + k, sb + k
            if not inside(fa):
                continue
            if fa in a and fb in b:
                out.append((fa, fb))
            else:
                probs.append(f'{na}: frame {fa} (B {fb}) is in {"neither log" if fa not in a and fb not in b else "one log only"}')
    return out, probs


def compare(a, b, frame_pairs, samples=1):
    """({field: {'count', 'first': (fa, fb), 'samples': [(fa, fb, va, vb)]}} for each field that differs, {field:
    frames} of the fields one side lacks where the other has them: rng's sources (O-STA-3: NOT COMPARED). The ship's
    parts are compared where both have a ship (where one has none, "ship" differs)."""
    diff, one_sided = {}, {}
    for fa, fb in frame_pairs:
        xa, xb = fields(a[fa]), fields(b[fb])
        for k in set(xa) ^ set(xb):
            if k.startswith('rng.'):
                one_sided[k] = one_sided.get(k, 0) + 1
        for k in sorted(set(xa) & set(xb), key=lambda k: (FIELDS.index(k) if k in FIELDS else len(FIELDS), k)):
            if xa[k] != xb[k]:
                d = diff.setdefault(k, {'count': 0, 'first': (fa, fb), 'samples': []})
                d['count'] += 1
                if len(d['samples']) < samples:
                    d['samples'].append((fa, fb, xa[k], xb[k]))
    return diff, one_sided


def by_frame(path):
    """({f: object}, [problem]): a line that is not one JSON object with a frame number, and a frame given twice
    (the later line dropped), are problems."""
    out, probs = {}, []
    for i, o, e in read(path):
        if e or not _int(o.get('f')):
            probs.append(f'{path}:{i}: {e or "no frame number"}')
        elif o['f'] in out:
            probs.append(f'{path}:{i}: frame {o["f"]} given twice')
        else:
            out[o['f']] = o
    return out, probs


def compare_main(a):
    """Exit 0 SAME, 1 DIFF, 2 NOT COMPARABLE (a bad line, frames one log lacks, scenarios that do not pair, or
    nothing compared): never SAME unless every frame asked for was compared."""
    (la, pa), (lb, pb) = by_frame(a.a), by_frame(a.b)
    probs = pa + pb
    ranges = None
    bounds = (a.hi, a.hi)       # each run's last compared frame (O-STA-4)
    if a.e2e:
        ra, rb = scenario_ranges(a.e2e[0]), scenario_ranges(a.e2e[1])
        same = [(x[0], x[1], x[2]) for x in ra] == [(x[0], x[1], x[2]) for x in rb]
        print(f'scenarios: {len(ra)} and {len(rb)}; frame ranges {"the same" if same else "DIFFER"}')
        if not ra or not rb:
            probs.append('an e2e.log with no scenario result')
        probs += sessions_complete(a.e2e[0]) + sessions_complete(a.e2e[1])
        if not same:
            for x, y in zip(ra, rb):
                if x != y:
                    print(f'  {x[0]}: {x[1]}..{x[2]} against {y[0]}: {y[1]}..{y[2]}')
            ranges = (ra, rb)
        if ra and not ranges:
            # O-STA-4: the frames after the last scenario's frame_end are the session's kill, not a scenario's
            end = max(x[2] for x in ra)
            if a.hi is None or a.hi > end:
                print(f'frames bounded by the last scenario\'s frame_end, {end} (O-STA-4)')
                a.hi = end
    fp, more = pairs(la, lb, a.lo, a.hi, ranges)
    if a.e2e:
        if ranges:
            # each run's own last frame_end; with --to, A's is at most it and B's the last frame paired with it
            end_a, end_b = (max((x[2] for x in r), default=None) for r in ranges)
            if a.hi is not None:
                end_a = a.hi if end_a is None else min(end_a, a.hi)
                end_b = max((fb for fa, fb in fp), default=end_b if end_b is None else min(end_b, a.hi))
            bounds = (end_a, end_b)
        else:
            bounds = (a.hi, a.hi)
        for side, log, end in (('A', la, bounds[0]), ('B', lb, bounds[1])):
            if end is not None:
                print(f'  {side}: {sum(1 for f in log if f > end)} frames after the bound ({end}) not compared')
    for path, end in zip((a.a, a.b), bounds):
        probs += diag_problems(path, end)
    probs += more
    if not ranges:
        inside = lambda f: (a.lo is None or f >= a.lo) and (a.hi is None or f <= a.hi)  # noqa: E731
        only_a = sorted(f for f in set(la) - set(lb) if inside(f))
        only_b = sorted(f for f in set(lb) - set(la) if inside(f))
        for side, fs in (('A', only_a), ('B', only_b)):
            if fs:
                probs.append(f'{len(fs)} frames in {side} only (the first {fs[0]}, the last {fs[-1]})')
    if not fp:
        probs.append('nothing compared')
    diff, one_sided = compare(la, lb, fp, a.samples)
    print(f'{len(fp)} frames compared ({fp[0][0]}..{fp[-1][0]})' if fp else '0 frames compared')
    for k, d in diff.items():
        print(f'  {k}: {d["count"]} frames differ, the first {d["first"][0]}'
              + (f' (B {d["first"][1]})' if d['first'][1] != d['first'][0] else ''))
        for fa, fb, va, vb in d['samples']:
            print(f'    frame {fa}: A {json.dumps(va)}')
            print(f'    frame {fb}: B {json.dumps(vb)}')
    for k, n in sorted(one_sided.items()):
        print(f'  {k}: NOT COMPARED (one log has it, in {n} frames; O-STA-3)')
    for p in probs[:20]:
        print(f'  problem: {p}')
    if len(probs) > 20:
        print(f'  ... {len(probs) - 20} more problems')
    if probs:
        print(f'NOT COMPARABLE ({len(probs)} problems)' + (f'; DIFF in {len(diff)} fields' if diff else ''))
        return 2
    print('SAME' if not diff else f'DIFF in {len(diff)} fields')
    return 1 if diff else 0


# ---- ship.vel recomputed (C-STA-1) ----

def _f32(bits):
    return struct.unpack('>f', bytes.fromhex(bits))[0]


def _round32(x):
    """The Fraction X correctly rounded to binary32 (to nearest, ties to even) as hex bits; None past its range."""
    if not x:
        return '00000000'
    sign, x = (0x80000000, -x) if x < 0 else (0, x)
    e = x.numerator.bit_length() - x.denominator.bit_length()
    if Fraction(2) ** e > x:
        e -= 1
    e = max(e, -126)
    q = x / Fraction(2) ** (e - 23)
    n, r = divmod(q.numerator, q.denominator)
    if 2 * r > q.denominator or (2 * r == q.denominator and n & 1):
        n += 1
    v = ((e + 126) << 23) + n if n else 0       # a carry out of n raises the exponent by itself
    return None if v >= 0x7F800000 else f'{sign | v:08x}'


def vel_of(pos, ms, last):
    """The vel C-STA-1 gives a line's ship at POS and MS; LAST: (pos, ms) of the line before, None without a ship."""
    zero = ['00000000'] * 3
    dt = ms - last[1] if last else 0
    if not 0 < dt < 1 << 24 or not all(math.isfinite(_f32(p)) for p in pos + last[0]):
        return zero
    out = []
    for a, b in zip(pos, last[0]):
        diff = _round32(Fraction(_f32(a)) - Fraction(_f32(b)))
        v = _round32(Fraction(_f32(diff)) / dt) if diff else None
        out.append(v if v and int(v, 16) & 0x7F800000 else '00000000')      # not finite, subnormal or a zero: 0
    return out


def _vel_line(o):
    """Why check_vel cannot use the object O (f, ms, ship as C-STA-1 has them), None when it can."""
    if not _int(o.get('f')) or not _int(o.get('ms')):
        return 'f or ms is not an integer'
    if 'ship' not in o:
        return 'no "ship"'
    ship = o['ship']
    if ship is not None and not (isinstance(ship, dict) and all(
            isinstance(ship.get(k), list) and len(ship[k]) == 3 and all(is_hex_float(v) for v in ship[k])
            for k in ('pos', 'vel'))):
        return 'ship is not null or an object with pos and vel of three hex floats'
    return None


def check_vel(lines):
    """(components that moved, [(frame, axis, logged, right)], [(line number, why)] not read) of read()'s LINES."""
    last, moved, wrong, bad = None, 0, [], []
    for i, o, err in lines:
        why = err or _vel_line(o)
        if why:
            bad.append((i, why))
        ship = None if why else o['ship']
        if ship is None:
            last = None
            continue
        want = vel_of(ship['pos'], o['ms'], last)
        for k, (have, right) in enumerate(zip(ship['vel'], want)):
            moved += right != '00000000'
            if have.lower() != right:
                wrong.append((o['f'], 'xyz'[k], have, right))
        last = (ship['pos'], o['ms'])
    return moved, wrong, bad


def vel_main(path):
    moved, wrong, bad = check_vel(read(path))
    for f, axis, have, right in wrong[:10]:
        print(f'{path}: frame {f}: ship.vel {axis} {have}, C-STA-1 gives {right}')
    for i, e in bad[:3]:
        print(f'{path}:{i}: {e}')
    print(f'ship.vel: {moved} moving components, {len(wrong)} wrong'
          + (f', {len(bad)} lines not read' if bad else '') + ('' if moved or wrong else ': NOTHING CHECKED'))
    return 1 if wrong else 2 if bad or not moved else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help='check a state.jsonl')
    c.add_argument('file')
    c.add_argument('--clock', help="the run's detclock_frames.txt: check each ms against C-STA-2")
    c.add_argument('--live', action='store_true',
                   help='a live run (clock layer off; harness-only): state_clock.json beside the file, no --clock')
    c.add_argument('--range', help="ENB_STATE_LOG's A-B")
    c.add_argument('--frames', help='other frames asked for, comma-separated (D3D8SHOT_FRAMES, queued shots)')
    m = sub.add_parser('compare', help='two state logs, field by field')
    m.add_argument('a')
    m.add_argument('b')
    m.add_argument('--from', dest='lo', type=int)
    m.add_argument('--to', dest='hi', type=int)
    m.add_argument('--e2e', nargs=2, metavar=('A_E2E', 'B_E2E'), help="the runs' e2e.log: pair frames per scenario")
    m.add_argument('--samples', type=int, default=1)
    v = sub.add_parser('vel', help='recompute every ship.vel from the log (C-STA-1)')
    v.add_argument('file')
    a = ap.parse_args(argv)
    if a.cmd == 'vel':
        return vel_main(a.file)
    if a.cmd == 'compare':
        return compare_main(a)
    if a.live and a.clock:
        ap.error('--live and --clock exclude each other: a live run has no virtual clock records')
    lines = read(a.file)
    steps = clock_steps(a.clock) if a.clock else None
    allowed = None
    if a.range or a.frames:
        lo, hi = parse_range(a.range) if a.range else (0, -1)
        listed = {int(x) for x in a.frames.split(',') if x.strip()} if a.frames else set()
        allowed = lambda f: lo <= f <= hi or f in listed  # noqa: E731
    probs = check(lines, steps, allowed)
    for i, p in probs:
        print(f'{a.file}:{i}: {p}')
    folder = os.path.dirname(os.path.abspath(a.file))
    side_path = os.path.join(folder, 'state_clock.json')
    misuse = []
    if a.live:
        if os.path.exists(os.path.join(folder, 'detclock_frames.txt')):
            misuse.append(f'{folder}: detclock_frames.txt is there: a deterministic run, not a live one; '
                          'use --clock detclock_frames.txt, not --live')
        misuse += check_clock_file(side_path)
    elif not a.clock and os.path.exists(side_path):
        misuse.append(f'{side_path} is there: a live run; use --live (a deterministic run: --clock detclock_frames.txt)')
    for p in misuse:
        print(p)
    probs = probs + [(0, p) for p in misuse]
    frames = [o['f'] for _, o, e in lines if not e and _int(o.get('f'))]
    span = f', frames {frames[0]}..{frames[-1]}' if frames else ''
    print(f'{len(lines)} lines{span}: {"OK" if not probs else f"{len(probs)} problems"}')
    return 1 if probs else 0


if __name__ == '__main__':
    sys.exit(main())
