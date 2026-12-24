"""EnB-Next's client never changes the display's gamma ramp (test plan RD-06; contract Q4).

    python tools/harness/rampcheck.py CLIENT.exe ...    the build: the exe and the DLLs beside it name no such function
    python tools/harness/rampcheck.py RUN ...           native runs (e2e, detrun or capture folders), by their ramp.json

Two looks, because neither is enough alone. The build's names cover the player's own path too, which a -HARNESS run does
not take; the Direct3D device's SetGammaRamp has no name in a program. The ramp guard (rampguard.py) sees every change
of the real display while a client runs, whoever calls what, but only what that run does.

e2e.py writes ramp.json into each session's folder at close (record()). A change while no other client ran is this
client's. One beside other clients is theirs or this one's: it fails when the runs of ALL of them are given, else that
run is NOT JUDGED. So is a run without a guard for every display, or beside the user's own game. Another program that
changes the ramp (f.lux) looks like the client: repeat without it. Retail, client-exact and the shim binding do write
the ramp and are not judged.

Prints a line per exe or session. Exit 0: all pass; 1: one fails; 2: none fails, but one is not judged or nothing found.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rampguard  # noqa: E402

FILE = 'ramp.json'
NAMES = (b'SetDeviceGammaRamp', b'SetGammaRamp', b'SetGammaControl', b'D3DKMTSetGammaRamp')
LATE = 0.5      # s: the guard lists the processes every 0.2 s, so a new client's first change can precede its line
_LINE = re.compile(r'(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d\.\d+) (.*)')
_CLIENT = re.compile(r'client (\d+) (?:a|NOT a) harness client: ')
_ENDED = re.compile(r'client (\d+) ended$')


def names_in(path):
    """The ramp functions a program file names, as an import or to look one up."""
    with open(path, 'rb') as h:
        data = h.read()
    return sorted(n.decode() for n in NAMES if n in data)


def build_names(files):
    """{file name: its ramp functions}, only the files that name one."""
    got = {os.path.basename(f): names_in(f) for f in files if os.path.isfile(f)}
    return {f: n for f, n in got.items() if n}


def beside(exe):
    """The exe and the DLLs in its folder."""
    d = os.path.dirname(os.path.abspath(exe))
    return [exe] + [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith('.dll')]


def _seconds(m):
    return ((int(m[1]) * 31 + int(m[2])) * 24 + int(m[3])) * 3600 + int(m[4]) * 60 + float(m[5])


def changes(lines, pid):
    """What the guard's log says of the last client with this PID: {'seen', 'gap', 'changes': [{'what', 'beside':
    [PIDs]}]}. gap: for a while nothing was watched (another client ran, or the guard was restarted)."""
    out = {'seen': False, 'gap': False, 'changes': []}
    running, blocked, ended, recent = set(), False, False, []
    for line in lines:
        m = _LINE.match(line)
        if not m:
            continue
        t, text = _seconds(m), m[6]
        c, e = _CLIENT.match(text), _ENDED.match(text)
        if c:
            p = int(c[1])
            if p == pid and (ended or not out['seen']):
                out, ended, recent = {'seen': True, 'gap': blocked, 'changes': []}, False, []
            elif p != pid and p not in running:
                for t0, change in recent:
                    if 0 <= t - t0 <= LATE:
                        change['beside'].append(p)
            running.add(p)
        elif e:
            running.discard(int(e[1]))
            ended = ended or int(e[1]) == pid
        elif text.startswith('guard starts'):
            running, blocked = set(), False
            out['gap'] = out['gap'] or (out['seen'] and not ended)
        elif text.startswith('another client runs'):
            blocked = True
            out['gap'] = out['gap'] or pid in running
        elif text.startswith('the other client ended'):
            blocked = False
        elif ' changed to ' in text and pid in running:
            change = {'what': text, 'beside': sorted(running - {pid})}
            out['changes'].append(change)
            recent.append((t, change))
    return out


def log_lines(root=None):
    f, out = rampguard.files(root)['log'], []
    for p in (f + '.old', f):
        try:
            with open(p, encoding='utf-8', errors='replace') as h:
                out += h.read().splitlines()
        except OSError:
            pass
    return out


def whole(b):
    """A beat whose guard has every display."""
    return bool(b and b['displays'] and b['guarded'] == b['displays'])


def record(out, pid, binding, retail, files, first, root=None):
    """RUN\\ramp.json of a session whose client is gone. first: ensure()'s beat before it started."""
    got = {'pid': pid, 'binding': binding, 'retail': bool(retail), 'names': build_names(files),
           'guard': whole(first) and whole(rampguard.beat(root)), **changes(log_lines(root), pid)}
    with open(os.path.join(out, FILE), 'w', encoding='utf-8') as h:
        json.dump(got, h, indent=1)
    return got


def judge(rec, given=()):
    """(True, False or None for not judged; why). given: the PIDs of all the native runs judged together."""
    if rec['retail'] or rec['binding'] != 'native':
        return None, 'not EnB-Next\'s native client'
    why = []
    if rec['names']:
        why.append('names ' + '; '.join(f'{f}: {", ".join(n)}' for f, n in sorted(rec['names'].items())))
    alone = [c for c in rec['changes'] if not c['beside']]
    if alone:
        why.append(f'the ramp changed {len(alone)} time(s) while only this client ran: {alone[0]["what"]}')
    elif any(set(c['beside']) <= set(given) for c in rec['changes']):
        why.append('the ramp changed while only this client and others of these runs ran')
    if why:
        return False, ', and '.join(why)
    if rec['changes']:
        return None, 'the ramp changed while a client of another run ran too: give that run as well, or run alone'
    if not rec['guard'] or not rec['seen'] or rec['gap']:
        return None, 'the ramp guard did not watch every display for the whole run'
    return True, 'no change'


def records(top):
    """{session folder: its record} under a run folder."""
    return {d: rec for d, _, names in os.walk(top) if FILE in names
            for rec in [rampguard.read_json(os.path.join(d, FILE))] if rec}


def judge_all(recs):
    given = {r['pid'] for r in recs.values() if r['binding'] == 'native' and not r['retail']}
    return {d: judge(r, given) for d, r in recs.items()}


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return 0 if argv else 2
    rows, recs = [], {}
    for a in argv:
        if os.path.isdir(a):
            got = records(a)
            recs.update(got)
            if not got:
                rows.append((a, (None, f'no {FILE}')))
        elif os.path.isfile(a):
            names = build_names(beside(a))
            rows.append((a, judge({'retail': False, 'binding': 'native', 'names': names, 'changes': []})
                         if names else (True, 'names no ramp function')))
        else:
            rows.append((a, (None, 'not found')))
    rows += judge_all(recs).items()
    for what, (ok, why) in rows:
        print(f'{"PASS" if ok else "NOT JUDGED" if ok is None else "FAIL"} {what}: {why}')
    verdicts = [ok for _, (ok, _) in rows]
    return 1 if False in verdicts else 2 if None in verdicts else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
