"""What the state log's `ui.windows` shows after a server-log line (AUTH-02: after a dropped master or sector connection the
client does not sign in again (retail's recorded behaviour, #119), so the login screen does not come back). Opt-in post-run check; the scenario language
cannot read the state log, so the e2e probes `_ts_drop_master` and `_ts_drop_sector` name this command in their headers.

    python tools/harness/uiafter.py check RUN_DIR --after PATTERN [--until PATTERN] [--no-window TEXT]... [--window TEXT]...

PATTERN is a regex searched in testserver.log (the first line that matches; `t=N` is its virtual ms). The frames of
state.jsonl whose `ms` is at or after N, and with --until PATTERN at or before the time of the first line after it that
matches PATTERN, are the ones read: with the virtual clock (`--det`) under the network gate the
server's `t=` is the client's `ms` (docs/test-server.md section 9), the one clock both logs are on. Without it the two
are not on one clock and the check says NOT COMPARABLE: a state log whose every `ms` is 0 (no clock layer), or live
`ms` (`--live`: state_clock.json is the real clock's), is refused. Items, one each:

  no-window:TEXT   no frame from then on has a class in `ui.windows` containing TEXT (case ignored)
  window:TEXT      some frame from then on has one

Coverage: with --until the state log must hold a frame at or after the --until line's time (it covers the whole window
the check speaks for), else NOT COMPARABLE; without it the window is open-ended (every frame to the log's end, however
far it reaches) and the RES line says `coverage: open-ended`.

NOT COMPARABLE (exit 2, never a pass): testserver.log or state.jsonl missing, no line matches PATTERN (or --until's), no
frame after it, no frame at or after --until's line,
state.jsonl with no virtual `ms`, no --no-window or --window given, or a `state_clock.json` beside the state log (the
real clock). The last line, `RES PASS|FAIL <clean>/<items> exit=N fail=[...] run=RUN_DIR`, is resline.py's shape.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import noregistration  # noqa: E402  (find, windows_by_frame: one reader of the run folder and the state log)
import resline  # noqa: E402


def read_frames(path):
    """[(frame, ms, [window names])] of state.jsonl lines with a ui.windows list and an integer ms."""
    import json
    out = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            ui = obj.get('ui') if isinstance(obj, dict) else None
            windows = ui.get('windows') if isinstance(ui, dict) else None
            if isinstance(windows, list) and isinstance(obj.get('ms'), (int, float)):
                out.append((obj.get('f'), obj['ms'], [w for w in windows if isinstance(w, str)]))
    return out


def line_time(path, pattern, until=None):
    """(the virtual ms in `t=N` of the first line matching pattern, the line, the `t=` of the first later line matching
    until, that line) or (None, None, None, None) when pattern matches no line; the until fields None when no until is
    given or no later line matches it."""
    rx = re.compile(pattern)
    ux = re.compile(until) if until else None
    t, line, ut, uline = None, None, None, None
    with open(path, encoding='utf-8', errors='replace') as f:
        for text in f:
            text = text.rstrip('\r\n')
            if line is None:
                if rx.search(text):
                    m = re.match(r't=(\d+) ', text)
                    t, line = (int(m.group(1)) if m else None), text
                    if not ux:
                        break
            elif ux.search(text):
                m = re.match(r't=(\d+) ', text)
                ut, uline = (int(m.group(1)) if m else None), text
                break
    return t, line, ut, uline


def check(run_dir, after, no_window=(), window=(), until=None):
    """(verdict, clean, checked, fail items, notes): PASS, FAIL or NOT-COMPARABLE."""
    logs, states = noregistration.find(run_dir, 'testserver.log'), noregistration.find(run_dir, 'state.jsonl')
    missing = [f'missing:{n}' for n, found in (('testserver.log', logs), ('state.jsonl', states)) if not found]
    if missing:
        return 'NOT-COMPARABLE', 0, 0, missing, []
    if not no_window and not window:
        return 'NOT-COMPARABLE', 0, 0, ['no-window-asked'], []
    if any(os.path.isfile(os.path.join(os.path.dirname(p), 'state_clock.json')) for p in states):
        return 'NOT-COMPARABLE', 0, 0, ['real-clock-state-log'], ['(state_clock.json: ms is the real clock, not the server\'s)']
    t, line, ut, uline = None, None, None, None
    for p in logs:
        t, line, ut, uline = line_time(p, after, until)
        if line is not None:
            break
    if line is None:
        return 'NOT-COMPARABLE', 0, 0, ['no-line-matches'], [f'pattern {after!r}']
    if t is None:
        return 'NOT-COMPARABLE', 0, 0, ['line-has-no-time'], [f'"{line[:160]}"']
    if until and uline is None:
        return 'NOT-COMPARABLE', 0, 0, ['no-until-line'], [f'no line matching {until!r} after the --after line']
    if until and ut is None:
        return 'NOT-COMPARABLE', 0, 0, ['until-line-has-no-time'], [f'"{uline[:160]}"']
    frames = [fr for p in states for fr in read_frames(p)]
    if not any(ms > 0 for _, ms, _ in frames):
        return 'NOT-COMPARABLE', 0, 0, ['no-virtual-ms'], ['(every ms is 0: no clock layer)']
    if until and not any(ms >= ut for _, ms, _ in frames):
        return 'NOT-COMPARABLE', 0, 0, ['state-log-ends-before-until'], [
            f'--until line at t={ut}, last frame ms {max(ms for _, ms, _ in frames)}']
    later = [fr for fr in frames if fr[1] >= t and (ut is None or fr[1] <= ut)]
    if not later:
        return 'NOT-COMPARABLE', 0, 0, ['no-frame-after'], [f'line at t={t}, last frame ms {max(ms for _, ms, _ in frames)}']
    seen = [w for _, _, ws in later for w in ws]
    fails, notes = [], []
    for text in no_window:
        hit = next(((f, w) for f, _, ws in later for w in ws if text.lower() in w.lower()), None)
        if hit:
            fails.append(f'no-window:{text}')
            notes.append(f'frame {hit[0]}: window {hit[1]}')
    for text in window:
        if not any(text.lower() in w.lower() for w in seen):
            fails.append(f'window:{text}')
    total = len(no_window) + len(window)
    notes.insert(0, f'after t={t}' + (f' until t={ut}' if until else '') + f' ({len(later)} frames)')
    if not until:
        notes.insert(1, 'coverage: open-ended')
    return ('FAIL' if fails else 'PASS'), total - len(fails), total, fails, notes


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help="the state log's ui.windows from the first server-log line matching --after on")
    c.add_argument('run')
    c.add_argument('--after', required=True, help='a regex for the testserver.log line the frames are read from')
    c.add_argument('--until', help='a regex for the testserver.log line (after --after\'s) the frames are read up to; the state '
                   'log must reach it. Without it the check is open-ended (`coverage: open-ended` on the RES line)')
    c.add_argument('--no-window', action='append', default=[], help='a class-name substring no frame may hold')
    c.add_argument('--window', action='append', default=[], help='a class-name substring some frame must hold')
    a = ap.parse_args(argv)
    if not os.path.isdir(a.run):
        print(f'RES NOT-COMPARABLE 0/0 exit=2 fail=[no-run-folder] run={a.run}')
        return 2
    verdict, clean, checked, fails, notes = check(a.run, a.after, a.no_window, a.window, a.until)
    if verdict == 'NOT-COMPARABLE':
        print(f'RES NOT-COMPARABLE {clean}/{checked} exit=2 fail=[{",".join(fails)}] run={a.run}' + ''.join(f' {n}' for n in notes))
        return 2
    rc = 0 if verdict == 'PASS' else 1
    print(resline.res_line(rc, clean, checked, fails, a.run, notes))
    return rc


if __name__ == '__main__':
    sys.exit(main())
