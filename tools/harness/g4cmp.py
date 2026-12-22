"""G4 cross-binding equivalence comparers (docs/client-contract.md 1.8 §14, C-FRM-4, C-HLD-5, C-CLK-12, C-BGW-5, C-UI-2).

Compares two runs (typically --binding native vs --binding shim) on the contract's binding-independent columns:
  - detclock_frames.txt: (N, virtual_ms) exact at every shared frame (shim hook-diagnostic columns 2-8 ignored);
    when both run folders hold complete e2e.log with identical scenario ranges, frame numbers must be contiguous
    1..len and reach max(frame_end), every shared frame (including shared exit-tail frames) must match exactly,
    and only excess post-bound kill-timing tail frames may differ in count (same kill-tail rule as statelog O-STA-4)
  - hold.txt: (N, L) exact (real_ms wall time and '#' comments ignored)
  - detclock.json (+ detclock_frames.txt col 5 for shim): spin_advances and per-frame spin counts
  - gadgets_*.txt: window (W, H, frame, cursor; ms is wall-clock probe duration, validated but not compared), root source,
    and gadget non-pointer columns (INDEX, LIST, ID, BITS2C, ROBJNAME, TIPNAME, TIPTEXT, LABEL, FRONT, HIT;
    PTR/VT/IFACE/IFACEVT/ROBJVT excluded)
  - detnet_gate.txt: (frame, virtual_ms, cumulative_sent_bytes, answer_t, protocol, per-connection_byte_counts,
    in_bytes) with OS-assigned ephemeral local ports normalized to first-seen per-protocol IDs (t#1, t#2, u#1, ...)

    python tools/harness/g4cmp.py RUN_A RUN_B
"""
import argparse
import json
import os
import re
import sys
from typing import NamedTuple


class Result(NamedTuple):
    ok: bool
    summary: str
    diffs: tuple = ()


def _resolve(path, filename):
    return os.path.join(path, filename) if os.path.isdir(path) else path


# ---------------------------------------------------------------- frames (detclock_frames.txt)

def _read_frames(path):
    rows = []
    with open(path, encoding='latin1') as f:
        for lineno, line in enumerate(f, 1):
            s = line.strip()
            if not s or s.startswith('#'):
                continue
            parts = s.split()
            if len(parts) < 2:
                raise ValueError(f'{path}:{lineno}: expected "N virtual_ms ...", got {s!r}')
            try:
                frame = int(parts[0])
            except ValueError as e:
                raise ValueError(f'{path}:{lineno}: non-integer frame {parts[0]!r}') from e
            rows.append((frame, parts[1]))
    return rows


def _e2e_frame_bound(run_a, run_b):
    """If both runs are directories with e2e.log, derive the shared scenario frame_end bound (O-STA-4).
    Returns (bound_or_None, error_or_None). Fails if either e2e.log is incomplete or their scenario ranges differ."""
    if not (os.path.isdir(run_a) and os.path.isdir(run_b)):
        return None, None
    ea, eb = os.path.join(run_a, 'e2e.log'), os.path.join(run_b, 'e2e.log')
    if not (os.path.isfile(ea) and os.path.isfile(eb)):
        return None, None
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import statelog
    probs = statelog.sessions_complete(ea) + statelog.sessions_complete(eb)
    if probs:
        return None, f'incomplete session in e2e.log: {probs[0]}'
    ra_sc, rb_sc = statelog.scenario_ranges(ea), statelog.scenario_ranges(eb)
    if not ra_sc or not rb_sc:
        return None, 'e2e.log has no scenario frame ranges'
    if ra_sc != rb_sc:
        return None, f'scenario frame ranges differ: A={ra_sc} vs B={rb_sc}'
    bound = max(end for _, _, end in ra_sc)
    if bound <= 0:
        return None, f'invalid frame_end bound {bound} in e2e.log'
    return bound, None


def _check_contiguous_frames(rows, side):
    """Require frame numbers 1, 2, ..., len(rows) without gaps, duplicates, or out-of-order rows."""
    for idx, (frame, _) in enumerate(rows, 1):
        if frame != idx:
            return f'{side} row {idx}: expected contiguous frame {idx}, got {frame}'
    return None


def compare_frames(run_a, run_b):
    """Compare detclock_frames.txt (N, virtual_ms) exact at every frame.
    When both runs are directories with complete e2e.log and identical scenario ranges, require contiguous 1..len
    frames reaching max(frame_end), compare every shared frame (1..min(len_a, len_b)) strictly, and allow only
    excess post-bound kill-tail frames to differ in count."""
    pa, pb = _resolve(run_a, 'detclock_frames.txt'), _resolve(run_b, 'detclock_frames.txt')
    for side, p in (('A', pa), ('B', pb)):
        if not os.path.isfile(p):
            return Result(False, f'missing detclock_frames.txt in {side}', (f'{p}: missing',))
    try:
        ra, rb = _read_frames(pa), _read_frames(pb)
    except (OSError, ValueError) as e:
        return Result(False, f'parse error: {e}', (str(e),))
    if not ra and not rb:
        return Result(False, '0 frames in both runs', ('no frames in detclock_frames.txt',))
    bound, bound_err = _e2e_frame_bound(run_a, run_b)
    if bound_err:
        return Result(False, f'DIFF ({bound_err})', (bound_err,))
    tail_note = ''
    if bound is not None:
        for side, rows in (('A', ra), ('B', rb)):
            err = _check_contiguous_frames(rows, side)
            if err:
                return Result(False, f'DIFF ({err})', (err,))
            if len(rows) < bound:
                msg = f'{side} ended at frame {len(rows)} before e2e bound {bound}'
                return Result(False, f'DIFF ({msg})', (msg,))
        tail_a, tail_b = len(ra) - bound, len(rb) - bound
        shared = min(len(ra), len(rb))
        diffs = []
        for i in range(shared):
            if ra[i] != rb[i]:
                diffs.append(f'row {i + 1}: A=({ra[i][0]}, {ra[i][1]}) vs B=({rb[i][0]}, {rb[i][1]})')
                if len(diffs) >= 5:
                    break
        if diffs:
            return Result(False, f'DIFF ({diffs[0]})', tuple(diffs))
        if tail_a or tail_b:
            shared_tail = shared - bound
            tail_note = (f' (1..{bound}; exit tail {tail_a} vs {tail_b} frames after bound {bound}, '
                         f'{shared_tail} shared tail equal)')
        return Result(True, f'{bound} frames equal{tail_note}')
    diffs = []
    n = min(len(ra), len(rb))
    for i in range(n):
        if ra[i] != rb[i]:
            diffs.append(f'row {i + 1}: A=({ra[i][0]}, {ra[i][1]}) vs B=({rb[i][0]}, {rb[i][1]})')
            if len(diffs) >= 5:
                break
    if len(ra) != len(rb):
        diffs.append(f'frame count {len(ra)} vs {len(rb)}')
    if diffs:
        return Result(False, f'DIFF ({diffs[0]})', tuple(diffs))
    return Result(True, f'{len(ra)} frames equal')


# ---------------------------------------------------------------- holds (hold.txt)

def _read_holds(path):
    rows = []
    with open(path, encoding='latin1') as f:
        for lineno, line in enumerate(f, 1):
            s = line.strip()
            if not s or s.startswith('#'):
                continue
            parts = s.split()
            if len(parts) < 2:
                raise ValueError(f'{path}:{lineno}: expected "N L [real_ms]", got {s!r}')
            try:
                rows.append((int(parts[0]), int(parts[1])))
            except ValueError as e:
                raise ValueError(f'{path}:{lineno}: non-integer (N, L) in {s!r}') from e
    return rows


def compare_holds(run_a, run_b):
    """Compare hold.txt (N, L) exact, ignoring real_ms wall time and '#' comment lines."""
    pa, pb = _resolve(run_a, 'hold.txt'), _resolve(run_b, 'hold.txt')
    for side, p in (('A', pa), ('B', pb)):
        if not os.path.isfile(p):
            return Result(False, f'missing hold.txt in {side}', (f'{p}: missing',))
    try:
        ra, rb = _read_holds(pa), _read_holds(pb)
    except (OSError, ValueError) as e:
        return Result(False, f'parse error: {e}', (str(e),))
    diffs = []
    n = min(len(ra), len(rb))
    for i in range(n):
        if ra[i] != rb[i]:
            diffs.append(f'hold {i + 1}: A={ra[i]} vs B={rb[i]}')
            if len(diffs) >= 5:
                break
    if len(ra) != len(rb):
        diffs.append(f'hold count {len(ra)} vs {len(rb)}')
    if diffs:
        return Result(False, f'DIFF ({diffs[0]})', tuple(diffs))
    return Result(True, f'{len(ra)} holds equal')


# ---------------------------------------------------------------- spins (detclock.json + detclock_frames.txt)

def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _read_spins(run):
    """Extract (total_spin_advances, {frame: count}, binding_kind) from a run directory or detclock.json path."""
    jp = _resolve(run, 'detclock.json')
    if not os.path.isfile(jp):
        raise FileNotFoundError(f'{jp}: missing')
    with open(jp, encoding='latin1') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f'{jp}: not a JSON object')
    total = data.get('spin_advances')
    if not _is_int(total) or total < 0:
        raise ValueError(f'{jp}: invalid spin_advances {total!r}')
    if data.get('binding') == 'native':
        raw_sf = data.get('spin_frames')
        if not isinstance(raw_sf, list):
            raise ValueError(f'{jp}: native detclock.json missing "spin_frames" list')
        per_frame = {}
        for idx, item in enumerate(raw_sf):
            if not (isinstance(item, list) and len(item) == 2 and _is_int(item[0]) and _is_int(item[1])
                    and item[0] >= 1 and item[1] >= 0):
                raise ValueError(f'{jp}: invalid spin_frames[{idx}]={item!r}')
            frame, count = item
            if frame in per_frame:
                raise ValueError(f'{jp}: duplicate frame {frame} in spin_frames')
            if count > 0:
                per_frame[frame] = count
        if sum(per_frame.values()) != total:
            raise ValueError(f'{jp}: spin_advances ({total}) != sum(spin_frames) ({sum(per_frame.values())})')
        return total, per_frame, 'native'
    fp = os.path.join(os.path.dirname(os.path.abspath(jp)), 'detclock_frames.txt')
    if not os.path.isfile(fp):
        raise FileNotFoundError(f'{fp}: missing (needed for shim per-frame spin counts)')
    per_frame = {}
    with open(fp, encoding='latin1') as f:
        for lineno, line in enumerate(f, 1):
            s = line.strip()
            if not s or s.startswith('#'):
                continue
            parts = s.split()
            if len(parts) < 6:
                raise ValueError(f'{fp}:{lineno}: shim detclock_frames.txt needs >=6 columns for spin count')
            frame, count = int(parts[0]), int(parts[5])
            if count > 0:
                per_frame[frame] = count
    if sum(per_frame.values()) != total:
        raise ValueError(f'{jp}: spin_advances ({total}) != sum(detclock_frames.txt col 5) ({sum(per_frame.values())})')
    return total, per_frame, 'shim'


def compare_spins(run_a, run_b):
    """Compare spin_advances and per-frame spin counts across any combination of shim and native runs."""
    try:
        ta, fa, ba = _read_spins(run_a)
        tb, fb, bb = _read_spins(run_b)
    except (OSError, ValueError) as e:
        return Result(False, f'error: {e}', (str(e),))
    diffs = []
    if ta != tb:
        diffs.append(f'spin_advances total: A={ta} ({ba}) vs B={tb} ({bb})')
    for frame in sorted(set(fa) | set(fb)):
        ca, cb = fa.get(frame, 0), fb.get(frame, 0)
        if ca != cb:
            diffs.append(f'frame {frame}: A={ca} ({ba}) vs B={cb} ({bb})')
            if len(diffs) >= 6:
                break
    if diffs:
        return Result(False, f'DIFF ({diffs[0]})', tuple(diffs))
    return Result(True, f'spin_advances={ta} ({len(fa)} spin frame(s), {ba} vs {bb}) equal')


# ---------------------------------------------------------------- gadgets (gadgets_*.txt)

# Tab-separated gadget row columns (d3d8shot_ui.c):
#   0:gadget  1:INDEX  2:LIST  3:PTR  4:VT  5:ID  6:BITS2C  7:IFACE  8:IFACEVT  9:ROBJVT
#   10:ROBJNAME  11:TIPNAME  12:TIPTEXT  13:LABEL  14:FRONT  15:HIT
GADGET_COMPARED_COLS = (
    (1, 'INDEX'),
    (2, 'LIST'),
    (5, 'ID'),
    (6, 'BITS2C'),
    (10, 'ROBJNAME'),
    (11, 'TIPNAME'),
    (12, 'TIPTEXT'),
    (13, 'LABEL'),
    (14, 'FRONT'),
    (15, 'HIT'),
)


def _read_gadgets(path):
    window = None
    root_source = None
    at_row = None
    gadgets = []
    with open(path, encoding='latin1') as f:
        for lineno, raw in enumerate(f, 1):
            line = raw.rstrip('\r\n')
            if not line or line.startswith('#'):
                continue
            parts = line.split('\t')
            tag = parts[0]
            if tag == 'window':
                # window\tW\tH\tframe\tF\tcursor\tX\tY\tms\tT
                if len(parts) < 10 or parts[3] != 'frame' or parts[5] != 'cursor' or parts[8] != 'ms':
                    raise ValueError(f'{path}:{lineno}: malformed window line: {line!r}')
                if not (parts[9].isascii() and parts[9].isdigit()):
                    raise ValueError(f'{path}:{lineno}: invalid window.ms {parts[9]!r}')
                window = {
                    'W': parts[1],
                    'H': parts[2],
                    'frame': parts[4],
                    'cursor': (parts[6], parts[7]),
                    'ms': parts[9],
                }
            elif tag == 'root':
                # root\tkernel\tK\ttask\tP\tVT\tsource\tSRC\tmanager\tM
                if 'source' not in parts:
                    raise ValueError(f'{path}:{lineno}: malformed root line (no source): {line!r}')
                idx = parts.index('source')
                if idx + 1 >= len(parts):
                    raise ValueError(f'{path}:{lineno}: malformed root line (missing source value): {line!r}')
                root_source = parts[idx + 1]
            elif tag == 'at':
                if len(parts) < 4:
                    raise ValueError(f'{path}:{lineno}: malformed at line: {line!r}')
                at_row = tuple(parts[1:4])
            elif tag == 'gadget':
                if len(parts) != 16:
                    raise ValueError(f'{path}:{lineno}: gadget row has {len(parts)} columns, need exactly 16')
                gadgets.append(tuple(parts[i] for i, _ in GADGET_COMPARED_COLS))
            else:
                raise ValueError(f'{path}:{lineno}: unknown record tag {tag!r}')
    if window is None:
        raise ValueError(f'{path}: missing window line')
    if root_source is None:
        raise ValueError(f'{path}: missing root line')
    return window, root_source, at_row, gadgets


def compare_gadgets(file_a, file_b):
    """Compare gadgets_*.txt on window (W/H/frame/cursor; ms is wall-clock probe duration, d3d8shot_ui.c:337),
    root source, optional at row, and gadget non-pointer columns
    (INDEX, LIST, ID, BITS2C, ROBJNAME, TIPNAME, TIPTEXT, LABEL, FRONT, HIT)."""
    for side, p in (('A', file_a), ('B', file_b)):
        if not os.path.isfile(p):
            return Result(False, f'missing gadget file in {side}', (f'{p}: missing',))
    try:
        wa, sa, ata, ga = _read_gadgets(file_a)
        wb, sb, atb, gb = _read_gadgets(file_b)
    except (OSError, ValueError) as e:
        return Result(False, f'parse error: {e}', (str(e),))
    diffs = []
    for k in ('W', 'H', 'frame', 'cursor'):
        if wa[k] != wb[k]:
            diffs.append(f'window.{k}: A={wa[k]!r} vs B={wb[k]!r}')
    if sa != sb:
        diffs.append(f'root.source: A={sa!r} vs B={sb!r}')
    if ata != atb:
        diffs.append(f'at: A={ata!r} vs B={atb!r}')
    n = min(len(ga), len(gb))
    for i in range(n):
        if ga[i] != gb[i]:
            for col_idx, (_, col_name) in enumerate(GADGET_COMPARED_COLS):
                if ga[i][col_idx] != gb[i][col_idx]:
                    diffs.append(f'gadget[{i}].{col_name}: A={ga[i][col_idx]!r} vs B={gb[i][col_idx]!r}')
                    break
            if len(diffs) >= 6:
                break
    if len(ga) != len(gb):
        diffs.append(f'gadget count: A={len(ga)} vs B={len(gb)}')
    if diffs:
        return Result(False, f'DIFF ({diffs[0]})', tuple(diffs))
    return Result(True, f'{len(ga)} gadgets equal (frame {wa["frame"]}, {wa["W"]}x{wa["H"]}, source {sa})')


# ---------------------------------------------------------------- network gate (detnet_gate.txt)

_GATE_LINE = re.compile(r'^(\d+)\s+(\d+)\s+(\d+)\s+t=(\d+)(?:\s+out=(\S*))?\s+in=(\d+)\s*$')
_GATE_CONN = re.compile(r'^([tu])(\d+):(\d+)$')


def _read_net_gate(path):
    """Parse detnet_gate.txt, normalizing ephemeral local ports to first-seen per-protocol IDs (t#1, u#1, ...)."""
    rows = []
    seen = {'t': {}, 'u': {}}
    with open(path, encoding='latin1') as f:
        for lineno, raw in enumerate(f, 1):
            s = raw.strip()
            if not s or s.startswith('#'):
                continue
            m = _GATE_LINE.match(s)
            if not m:
                raise ValueError(f'{path}:{lineno}: malformed gate line: {s!r}')
            frame, vms, sent, ans_t = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
            out_spec = m.group(5) or ''
            in_bytes = int(m.group(6))
            conns = []
            if out_spec:
                for tok in out_spec.split(','):
                    cm = _GATE_CONN.match(tok)
                    if not cm:
                        raise ValueError(f'{path}:{lineno}: malformed out entry {tok!r}')
                    proto, port, nbytes = cm.group(1), int(cm.group(2)), int(cm.group(3))
                    pmap = seen[proto]
                    if port not in pmap:
                        pmap[port] = len(pmap) + 1
                    conns.append((proto, pmap[port], nbytes))
            conns.sort(key=lambda c: (c[0], c[1]))
            norm_out = tuple((f'{proto}#{idx}', nbytes) for proto, idx, nbytes in conns)
            rows.append((frame, vms, sent, ans_t, norm_out, in_bytes))
    return rows


def compare_net_gate(run_a, run_b):
    """Compare detnet_gate.txt structurally, normalizing ephemeral local ports to first-seen per-protocol IDs."""
    pa, pb = _resolve(run_a, 'detnet_gate.txt'), _resolve(run_b, 'detnet_gate.txt')
    for side, p in (('A', pa), ('B', pb)):
        if not os.path.isfile(p):
            return Result(False, f'missing detnet_gate.txt in {side}', (f'{p}: missing',))
    try:
        ra, rb = _read_net_gate(pa), _read_net_gate(pb)
    except (OSError, ValueError) as e:
        return Result(False, f'parse error: {e}', (str(e),))
    diffs = []
    n = min(len(ra), len(rb))
    for i in range(n):
        if ra[i] != rb[i]:
            diffs.append(f'entry {i + 1}: A={ra[i]} vs B={rb[i]}')
            if len(diffs) >= 5:
                break
    if len(ra) != len(rb):
        diffs.append(f'gate entry count {len(ra)} vs {len(rb)}')
    if diffs:
        return Result(False, f'DIFF ({diffs[0]})', tuple(diffs))
    return Result(True, f'{len(ra)} gate entries equal')


# ---------------------------------------------------------------- CLI

_GADGET_SEQ = re.compile(r'^gadgets_\d{6}_(\d+)\.txt$')


def _gadget_files(run_dir):
    """Map canonical gadget key -> full path, plus list of duplicate-key errors.
    Timestamped uilookup.py dumps (gadgets_HHMMSS_N.txt) are keyed by sequence index ('gadgets_#NNNN') so two runs
    started at different wall-clock seconds pair deterministically; other gadgets_*.txt keep their exact filename."""
    if not os.path.isdir(run_dir):
        return {}, []
    out, dups = {}, []
    for f in sorted(os.listdir(run_dir)):
        if not (f.startswith('gadgets_') and f.endswith('.txt')):
            continue
        m = _GADGET_SEQ.match(f)
        key = f'gadgets_#{int(m.group(1)):04d}' if m else f
        full = os.path.join(run_dir, f)
        if key in out:
            dups.append((key, f'duplicate gadget sequence {key}: {os.path.basename(out[key])} and {f}'))
            continue
        out[key] = full
    return out, dups


ALL_CHECKS = ('frames', 'holds', 'spins', 'gadgets', 'net_gate')
_CHECK_ALIASES = {'gate': 'net_gate'}


def _parse_checks(checks):
    if checks is None:
        return ALL_CHECKS
    out = []
    for raw in checks:
        c = _CHECK_ALIASES.get(raw.strip(), raw.strip())
        if c not in ALL_CHECKS:
            raise ValueError(f'unknown check {raw!r} (expected one of {", ".join(ALL_CHECKS)})')
        if c not in out:
            out.append(c)
    return tuple(out)


def _missing_result(what, allow_missing):
    if allow_missing:
        return Result(True, f'NOT COMPARED ({what} missing in both runs; allowed)')
    return Result(False, f'NOT COMPARED ({what} missing in both runs)', (f'{what}: missing in both runs',))


def compare_runs(run_a, run_b, checks=None, allow_missing=False):
    """Run G4 cross-binding checks between RUN_A and RUN_B -> [(check_name, Result)].
    Missing check files in both runs are reported NOT COMPARED and fail unless allow_missing=True
    (or omitted via checks)."""
    selected = _parse_checks(checks)
    results = []
    for check in selected:
        if check == 'frames':
            results.append(('frames', compare_frames(run_a, run_b)))
        elif check == 'holds':
            if os.path.isfile(_resolve(run_a, 'hold.txt')) or os.path.isfile(_resolve(run_b, 'hold.txt')):
                results.append(('holds', compare_holds(run_a, run_b)))
            else:
                results.append(('holds', _missing_result('hold.txt', allow_missing)))
        elif check == 'spins':
            if os.path.isfile(_resolve(run_a, 'detclock.json')) or os.path.isfile(_resolve(run_b, 'detclock.json')):
                results.append(('spins', compare_spins(run_a, run_b)))
            else:
                results.append(('spins', _missing_result('detclock.json', allow_missing)))
        elif check == 'gadgets':
            ga, dups_a = _gadget_files(run_a)
            gb, dups_b = _gadget_files(run_b)
            for key, msg in dups_a:
                results.append((key, Result(False, f'duplicate in A ({msg})', (msg,))))
            for key, msg in dups_b:
                results.append((key, Result(False, f'duplicate in B ({msg})', (msg,))))
            if not ga and not gb and not dups_a and not dups_b:
                results.append(('gadgets', _missing_result('gadgets_*.txt', allow_missing)))
            else:
                for name in sorted(set(ga) | set(gb)):
                    if name not in ga:
                        results.append((name, Result(False, 'missing in A', (f'{name}: only in B',))))
                    elif name not in gb:
                        results.append((name, Result(False, 'missing in B', (f'{name}: only in A',))))
                    else:
                        results.append((name, compare_gadgets(ga[name], gb[name])))
        elif check == 'net_gate':
            if os.path.isfile(_resolve(run_a, 'detnet_gate.txt')) or os.path.isfile(_resolve(run_b, 'detnet_gate.txt')):
                results.append(('net_gate', compare_net_gate(run_a, run_b)))
            else:
                results.append(('net_gate', _missing_result('detnet_gate.txt', allow_missing)))
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description='G4 cross-binding equivalence comparer (native vs shim)')
    ap.add_argument('run_a', help='first run folder')
    ap.add_argument('run_b', help='second run folder')
    ap.add_argument('--allow-missing', action='store_true',
                    help='allow checks whose files are absent in both runs (still printed as NOT COMPARED)')
    ap.add_argument('--checks', help='comma-separated subset of checks: frames,holds,spins,gadgets,net_gate')
    args = ap.parse_args(argv)
    selected = [x for x in args.checks.split(',') if x.strip()] if args.checks else None
    try:
        checks = compare_runs(args.run_a, args.run_b, checks=selected, allow_missing=args.allow_missing)
    except ValueError as e:
        print(f'g4cmp: error: {e}')
        return 2
    failed = []
    for name, res in checks:
        if res.summary.startswith('NOT COMPARED'):
            print(f'g4cmp {name}: {res.summary}')
        else:
            status = 'PASS' if res.ok else 'FAIL'
            print(f'g4cmp {name}: {status} {res.summary}')
        if not res.ok:
            failed.append(name)
            for d in res.diffs[:5]:
                print(f'  {d}')
    passed = len(checks) - len(failed)
    if failed:
        print(f'RES FAIL g4cmp {passed}/{len(checks)} failed={",".join(failed)}')
        return 1
    print(f'RES PASS g4cmp {passed}/{len(checks)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
