"""EnB-Next's client never changes the display's gamma ramp (test plan RD-06; contract Q4).

    python tools/harness/rampcheck.py CLIENT.exe ...    the build: the exe and the DLLs beside it name no such function
    python tools/harness/rampcheck.py RUN ...           native runs (e2e, detrun or capture folders), by their ramp.json

Two looks, because neither is enough alone. The build's names cover the player's own path too, which a -HARNESS run does
not take; the Direct3D device's SetGammaRamp has no name in a program. The ramp guard (rampguard.py) sees a changed curve
of the real display at its next read, some 4 ms later, whatever function set it. It does not see a client that writes
the curve already there, or one undone before the next read.

e2e.py writes ramp.json into each session's folder at close (record()). A change while no other client ran is this
client's. One beside other clients is theirs or this one's: it fails when the runs of ALL of them are given, else that
run is NOT JUDGED. So is a change that may be left over from before, a run without a guard for every display, one whose
client the guard did not know as a harness client, and a session without a ramp.json. Beside a client that is no harness
client (the user's game, a unit test's) the guard only watches: a run is judged when no ramp changed or stood changed
then, and NOT JUDGED else. Another program that changes the ramp (f.lux) looks like the client: repeat without it.
Retail, client-exact and the shim binding do write the ramp and are not judged.

Prints a line per exe or session. Exit 0: all pass; 1: one fails; 2: none fails, but one is not judged or nothing found.
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rampguard  # noqa: E402

FILE = 'ramp.json'
NAMES = (b'SetDeviceGammaRamp', b'SetGammaRamp', b'SetGammaControl', b'D3DKMTSetGammaRamp')
LATE = 0.5      # s: the guard lists the processes every 0.2 s: a new client's first change can precede its line, and a
#                 change read before a client's end is logged after it
UNKNOWN = '?'   # beside: the change may be nobody's of the listed clients
_LINE = re.compile(r'(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d\.\d+) (.*)')
_CLIENT = re.compile(r'client (\d+) (a|NOT a) harness client: ')
_ENDED = re.compile(r'client (\d+) ended$')
_CHANGE = re.compile(r'(\S+) changed to .*: (?:put back (ok|REFUSED)|left alone beside another client)')
_UNREAD = re.compile(r'(\S+) cannot be read beside another client$')
_ORIGINAL = re.compile(r'original (\S+) ')
_LEFT = ('the other client ended', 'an earlier guard was killed')      # a ramp may be left over from here on


def names_in(path):
    """The ramp functions a program file names, as an import or to look one up."""
    with open(path, 'rb') as h:
        data = h.read()
    return sorted(n.decode() for n in NAMES if n in data)


def build_names(files):
    """{file name: its ramp functions}, only the files that name one."""
    got = {os.path.basename(f): names_in(f) for f in files if os.path.isfile(f)}
    return {f: n for f, n in got.items() if n}


def build_files(exe):
    """The exe and the DLLs of its own that a run takes from beside it (clientrun.exe_dlls)."""
    import clientrun
    return [exe] + list(clientrun.exe_dlls(exe))


def _when(m, near):
    """The time of a log line, which has no year: the one nearest to `near`."""
    year = time.localtime(near).tm_year
    at = [time.mktime((y, int(m[1]), int(m[2]), int(m[3]), int(m[4]), 0, 0, 0, -1)) + float(m[5])
          for y in (year - 1, year, year + 1)]
    return min(at, key=lambda t: abs(t - near))


def changes(lines, pid, since, until=float('inf')):
    """What the guard's log says of the client with this PID that started from `since` to `until`: {'seen', 'gap', 'changes':
    [{'what', 'beside': [the other PIDs it may be, or UNKNOWN]}]}. gap: for a while nothing was seen: the guard was
    restarted, did not take this client for a harness client, or could not read a ramp; or a guard older than WATCHED
    ran beside another client; or a ramp stood changed there already."""
    out = {'seen': False, 'gap': False, 'changes': []}
    running, ended = set(), {}          # ended: PID -> when
    blocked, recent = False, []
    changed = set()                     # the displays whose ramp stands changed or unread beside another client
    left, known = {}, None              # display -> who may have left its ramp; known: the displays put right since _LEFT
    for line in lines:
        m = _LINE.match(line)
        if not m:
            continue
        t, text = _when(m, since), m[6]
        c, e, ch, o = _CLIENT.match(text), _ENDED.match(text), _CHANGE.match(text), _ORIGINAL.match(text)
        if c:
            p = int(c[1])
            if p == pid and since <= t <= until and not out['seen']:
                out.update(seen=True, gap=blocked or bool(changed) or c[2] != 'a')
            elif p != pid and p not in running:
                for t0, change in recent:
                    if 0 <= t - t0 <= LATE and p not in change['beside']:
                        change['beside'].append(p)
            running.add(p)
            ended.pop(p, None)
        elif e:
            running.discard(int(e[1]))
            ended[int(e[1])] = t
        elif text.startswith('guard starts'):
            out['gap'] = out['gap'] or (out['seen'] and pid in running)
            running, ended, blocked, changed = set(), {}, False, set()
        elif text == rampguard.WATCHED:
            changed = set()
        elif text.startswith('another client runs'):
            blocked = True
            out['gap'] = out['gap'] or (out['seen'] and pid in running)
        elif _UNREAD.match(text):
            changed.add(_UNREAD.match(text)[1])
            out['gap'] = out['gap'] or (out['seen'] and pid in running)
        elif ch or o:
            who = running | {p for p, t0 in ended.items() if 0 <= t - t0 <= LATE}
            d = (ch or o)[1]
            if ch and not ch[2]:
                changed.add(d)
            elif ch and ch[2] == 'ok':
                changed.discard(d)
            maybe = who | left.get(d, set())
            if o or (known is not None and d not in known):
                maybe = maybe | {UNKNOWN}
            if out['seen'] and pid in who:
                change = {'what': text, 'beside': sorted(maybe - {pid}, key=str)}
                out['changes'].append(change)
                recent.append((t, change))
            if ch and (ch[2] != 'ok' or 'again in' in text):     # a pause: the next change may be older
                left[d] = maybe
            else:
                left.pop(d, None)
                if known is not None:
                    known.add(d)
        if text.startswith(_LEFT) or 'not taken as the original' in text or 'NOT put back' in text:
            known = set()
            if text.startswith('the other client ended'):
                blocked, changed = False, set()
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


def record(out, pid, binding, retail, files, first, since, root=None):
    """RUN\\ramp.json of a session whose client is gone. first, since: ensure()'s beat and the time before it started."""
    until = time.time()
    got = {'pid': pid, 'since': since, 'until': until, 'binding': binding, 'retail': bool(retail), 'names': build_names(files),
           'guard': whole(first) and whole(rampguard.beat(root)), **changes(log_lines(root), pid, since, until)}
    with open(os.path.join(out, FILE), 'w', encoding='utf-8') as h:
        json.dump(got, h, indent=1)
    return got


def judge(rec, given=()):
    """(True, False or None for not judged; why). given: the PIDs of all the native runs judged together."""
    if rec is None:
        return None, f'no {FILE}: an older run, or the record failed (e2e.log)'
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
        return None, 'the ramp changed, but another client or an earlier one may have done it: give its run too, or run alone'
    if not rec['guard'] or not rec['seen'] or rec['gap']:
        return None, 'the ramp guard did not watch every display for the whole run'
    return True, 'no change'


def _read(path):
    rec = rampguard.read_json(path)
    keys = ('pid', 'since', 'until', 'binding', 'retail', 'names', 'guard', 'seen', 'gap', 'changes')
    return rec if isinstance(rec, dict) and all(k in rec for k in keys) else None


def records(top):
    """{session folder: its record, or None without a whole one} under a run folder."""
    return {d: _read(os.path.join(d, FILE)) for d, _, names in os.walk(top) if FILE in names or 'e2e.log' in names}


def judge_all(recs):
    """{folder: judge()'s}, each beside the native runs of recs that ran at the same time."""
    native = [r for r in recs.values() if r and r['binding'] == 'native' and not r['retail']]
    return {d: judge(r, {o['pid'] for o in native if r and o['since'] <= r['until'] and r['since'] <= o['until']})
            for d, r in recs.items()}


def is_program(path):
    with open(path, 'rb') as h:
        return h.read(2) == b'MZ'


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
                rows.append((a, (None, 'no session in it')))
        elif os.path.isfile(a) and is_program(a):
            names = build_names(build_files(a))
            rows.append((a, judge({'retail': False, 'binding': 'native', 'names': names, 'changes': []})
                         if names else (True, 'names no ramp function')))
        else:
            rows.append((a, (None, 'neither a program nor a run folder')))
    rows += judge_all(recs).items()
    for what, (ok, why) in rows:
        print(f'{"PASS" if ok else "NOT JUDGED" if ok is None else "FAIL"} {what}: {why}')
    verdicts = [ok for _, (ok, _) in rows]
    return 1 if False in verdicts else 2 if None in verdicts else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
