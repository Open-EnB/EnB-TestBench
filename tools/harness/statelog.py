"""The state log, state.jsonl (docs/client-contract.md C-STA-1, C-STA-2; written under the shim by the d3d8 proxy's
D3D8Shot_State export, C-STA-4): read it and check its lines.

One JSON object a line:
  {"f": N, "ms": M, "task": "login"|"client"|"none", "view": NAME,
   "ship": {"pos": [3 floats], "rot": [9 floats, row-major], "vel": [3 floats]} or null,
   "target": an object id (integer) or null,
   "ui": {"windows": [names, in order], "focus": a name or null, "cursor": [x, y]},
   "audio": a count, and optionally "rng": {SOURCE: count, ...}}
"f" and "ms" come first (the proxy puts them there). Floats are hex bits (C-DRW-3): a string of exactly 8 hex digits,
the IEEE-754 binary32 bits. The checks:
  - every line parses as one JSON object, with C-STA-1's keys and no other;
  - "f" increases strictly from line to line, "ms" never decreases, frame 1's "ms" is 0 (the clock at activation);
  - with the clock layer's per-frame records (detclock_frames.txt, one line per frame point: 'N MS ...', MS the
    virtual clock after that point's step), each line's "ms" is C-STA-2's: floor(MS) of frame point f - 1;
  - with the frames the run asked for (ENB_STATE_LOG's range, D3D8SHOT_FRAMES, the queue's shot frames), no line is
    for another frame.

  python tools/harness/statelog.py check RUN\\state.jsonl [--clock RUN\\detclock_frames.txt] [--range A-B]
      [--frames 1,2,...]
"""
import argparse
import json
import math
import re
import sys

KEYS = ('f', 'ms', 'task', 'view', 'ship', 'target', 'ui', 'audio')
OPTIONAL = ('rng',)
TASKS = ('login', 'client', 'none')
HEX = re.compile(r'[0-9a-fA-F]{8}\Z')


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_hex_float(v):
    """A float as C-DRW-3 logs it: its binary32 bits, 8 hex digits."""
    return isinstance(v, str) and bool(HEX.match(v))


def read(path):
    """[(line number, object or None, error or None)] for each non-empty line of PATH."""
    out = []
    with open(path, encoding='utf-8') as f:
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
    if 'view' in obj and not isinstance(obj['view'], str):
        p.append(f'"view" is not a name: {obj["view"]!r}')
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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help='check a state.jsonl')
    c.add_argument('file')
    c.add_argument('--clock', help="the run's detclock_frames.txt: check each ms against C-STA-2")
    c.add_argument('--range', help="ENB_STATE_LOG's A-B")
    c.add_argument('--frames', help='other frames asked for, comma-separated (D3D8SHOT_FRAMES, queued shots)')
    a = ap.parse_args(argv)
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
    frames = [o['f'] for _, o, e in lines if not e and _int(o.get('f'))]
    span = f', frames {frames[0]}..{frames[-1]}' if frames else ''
    print(f'{len(lines)} lines{span}: {"OK" if not probs else f"{len(probs)} problems"}')
    return 1 if probs else 0


if __name__ == '__main__':
    sys.exit(main())
