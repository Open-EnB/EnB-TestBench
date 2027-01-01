#!/usr/bin/env python3
"""The judge of a run on a bad line (docs/test-server.md, "A bad line"; the server's [Line], src/line.h).

    python tools/testserver/line.py check CLEAN RUN [RUN2]

CLEAN: the run folder of the same scene and client on `line_clean` (no fault, the same numbered lines). RUN: one on a
bad line. RUN2: a second one of the same seed; the two must then be the same (the line's own log here; every layer by
`baseline.py compare-runs --exact RUN RUN2`, which this runs too).

What must hold of CLEAN (rule `clean`): it passed, its line had no fault, its typed lines are all of the
scene file's, and `down` holds of it. RUN's settings must ask for a fault, and RUN2 must be another run.
What must hold of RUN:
  passed    the scene passed and no real time leaked into the run (detrun.run_health)
  line      line.log shows that each fault the settings ask for happened, in each direction
  up        the client's chat messages (the typed lines `/up N` among them) reached the server's reliable channel once
            each and in order: the same as on the clean line
  down      every chat line the server sent, its numbered ones (`line SESSION.N`) among them, is in the client's
            chat.log once and in order; only lines of the last TAIL_MS may still be on their way
  end       the game ends where it does on the clean line: as many connections, and the last state.jsonl record's
            task, view, windows and target, the ship there or not and at rest or not
A message lost or repeated above the connection's resends breaks `up` or `down`: the line_1_* lines plant one each.
A hint, not a proof:
  swelling  the client sends large datagrams as seldom as on the clean line (SWOLLEN). Each of them asks for many
            datagrams again; a client that goes on asking has a channel stuck on one it already has. Its messages still
            arrive, so the rules above hold, until the channel refuses everything some 4,096 records later. The
            requests themselves are encrypted and are not read.
Exit code 0: all hold; 1: one does not; 2: a file is missing; 3: all hold, but the hint says to look.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.join(os.path.dirname(HERE), 'harness')
END_MS = 2000           # two runs' last datagrams: a connection at rest sends about one a second
TAIL_MS = 3000          # the longest a line may take: several resends on line_3
LARGE = 120             # bytes of a client's datagram that is more than a message and its acknowledgements
SWOLLEN = 10            # so many more of them in any 10 s than on the clean line; healthy runs of 2027-01-01 had at most 4
CHAT = ('CLIENT_CHAT', 'CLIENT_CHAT_REQUEST')     # a typed /command, and the chat panel's own requests
_MESSAGE = re.compile(r'^t=(\d+) #\d+ (.+?): (received|sent) ([A-Z_0-9]+) 0x[0-9a-f]+, \d+ bytes(.*?)(?: \| ([0-9a-f]*))?$')
_LINE = re.compile(r'^t=(\d+) (lost|in|out) dir=(up|down) svc=(\w+) port=(\w+) n=(\d+) size=(\d+)(.*)$')


class Missing(Exception):
    pass


def read(path):
    try:
        with open(path, encoding='latin-1') as f:
            return f.read()
    except OSError as e:
        raise Missing(str(e)) from None


def messages(log):
    """[(t, connection, 'received' | 'sent', name, payload)] of a testserver.log's text."""
    out = []
    for line in log.splitlines():
        m = _MESSAGE.match(line)
        if m:
            out.append((int(m[1]), m[2], m[3], m[4], bytes.fromhex(m[6] or '')))
    return out


def chat_requests(msgs):
    """The client's chat messages, in order, without the first 4 bytes (a player id the client has not set yet before it
    is in the world)."""
    return [p[4:] for _, _, way, name, p in msgs if way == 'received' and name in CHAT]


def typed(requests):
    """The typed lines `/up N` in them, in order."""
    return [int(m[1]) for m in (re.search(rb'/up (\d+)', p) for p in requests) if m]


def scene_typed(run):
    """The words of the `/up` lines the run's scene types, in order, from its file."""
    names = [os.path.basename(p)[len('result-'):-len('.json')] for p in glob.glob(os.path.join(glob.escape(run), 'result-*.json'))]
    return [w for n in names for w in re.findall(r"(?m)^text '/up (\w+)'", read(os.path.join(HARNESS, 'e2e', n + '.scn')))]


def check_typed(requests, want):
    """What is wrong with a clean run's typed lines: they are the scene's, at least `/up 1` and then `/up end`."""
    words = [m[1].decode('latin-1') for m in (re.search(rb'/up (\w+)', p) for p in requests) if m]
    if words != want or len(want) < 2 or want[-1] != 'end':
        return [f'typed {words}, the scene {want}']
    return []


def server_lines(msgs):
    """[(t, text)] of every MESSAGE_STRING the server sent: {u16 length, u8 colour, text, NUL}."""
    return [(t, p[3:].split(b'\0')[0].decode('latin-1').strip()) for t, _, way, name, p in msgs
            if way == 'sent' and name == 'MESSAGE_STRING']


def chat_lines(chat_log):
    """The texts of the MESSAGE_STRINGs in a chat.log, in order: '  (COLOUR):HH:MM: S  TEXT'."""
    return [m[1].strip() for m in re.finditer(r'(?m)^[ *]*\(\d+\): ?\d+:[ \d]\d:[ \d]\d  (.*?)\r?$', chat_log)]


def check_down(sent, seen, end):
    """What is wrong with the lines seen in the chat window, given those sent [(t, text)] and the run's last time."""
    texts = [s for _, s in sent]
    known = set(texts)
    # the window also holds the client's own lines; a numbered one the server never sent is wrong
    got = [s for s in seen if s in known or re.fullmatch(r'line \d+\.\d+( .*)?', s)]
    if not any(s.startswith('line ') for s in got):
        return ['no numbered line in the chat window']
    n = 0
    while n < len(got) and n < len(texts) and got[n] == texts[n]:
        n += 1
    if n < len(got):
        if n and got[n] in texts[:n]:
            return [f'"{got[n][:40]}" came again, after "{got[n - 1][:40]}"']
        want = texts[n] if n < len(texts) else 'nothing'
        return [f'"{got[n][:40]}" came where "{want[:40]}" was next']
    late = [f'"{s[:40]}" (sent at {t} ms) never came' for t, s in sent[n:] if t <= end - TAIL_MS]
    return late[:1]


def line_events(log):
    return [(int(m[1]), m[2], m[3], m[4], m[5], int(m[6]), m[8], int(m[7])) for m in map(_LINE.match, log.splitlines()) if m]


def line_counts(events):
    """{'up' | 'down': {lost, doubled, overtaken, delayed, all}}; doubled: both copies came out."""
    out = {}
    for way in ('up', 'down'):
        mine = [e for e in events if e[2] == way]
        entered = {(e[3], e[4], e[5]): e[0] for e in mine if e[1] == 'in'}
        copies, last, overtaken, delayed = {}, {}, 0, 0
        for t, what, _, svc, port, n, *_ in mine:
            if what != 'out':
                continue
            copies[svc, port, n] = copies.get((svc, port, n), 0) + 1
            overtaken += n < last.get((svc, port), 0)
            last[svc, port] = max(n, last.get((svc, port), 0))
            delayed += t > entered.get((svc, port, n), t)
        out[way] = {'all': len(entered) + sum(e[1] == 'lost' for e in mine), 'lost': sum(e[1] == 'lost' for e in mine),
                    'doubled': sum(c == 2 for c in copies.values()), 'overtaken': overtaken, 'delayed': delayed}
    return out


def settings(log):
    """The [Line] the server ran with: line.log's first line."""
    first = log.split('\n', 1)[0]
    if not first.startswith('line seed='):
        raise Missing('line.log does not begin with the settings')
    return dict(w.split('=', 1) for w in first.split()[1:])


FAULTS = (('loss', 'lost'), ('double', 'doubled'), ('reorder', 'overtaken'), ('delay', 'delayed'))


def asked(spec):
    """The faults the settings ask for."""
    return [(key, what) for key, what in FAULTS if spec[key] not in ('0', '0-0')]


def check_line(spec, counts):
    bad = [] if asked(spec) else ['the settings ask for no fault: such a run proves nothing']
    ways = ('up', 'down') if spec['direction'] == 'both' else (spec['direction'],)
    for way in ways:
        for key, what in asked(spec):
            if not counts[way][what]:
                bad.append(f'{way}: no datagram {what}')
    return bad


def swelling(events):
    """The most large datagrams the client sent one service's data port in any 10 s, and when those began."""
    large = {}
    for t, what, way, svc, port, _, _, size in events:
        if way == 'up' and port == 'data' and what in ('in', 'lost') and size >= LARGE:
            large.setdefault(svc, []).append(t)
    most, when = 0, 0
    for times in large.values():
        first = 0
        for i, t in enumerate(times):
            while times[first] <= t - 10000:
                first += 1
            if i - first + 1 > most:
                most, when = i - first + 1, times[first]
    return most, when


def check_swelling(clean, run):
    """What hints at a stuck channel in the client, or None."""
    (usual, _), (most, when) = (swelling(line_events(read(os.path.join(d, 'line.log')))) for d in (clean, run))
    if usual > SWOLLEN:
        return f'the clean run itself has {usual} datagrams of {LARGE} bytes or more from the client in some 10 s'
    if most <= usual + SWOLLEN:
        return None
    return (f'{most} datagrams of {LARGE} bytes or more from the client in the 10 s from {when} ms, on the clean line '
            f'at most {usual}: its channel may be stuck')


def last_state(run):
    lines = read(os.path.join(run, 'state.jsonl')).splitlines()
    for line in reversed(lines):        # the last one may be cut off by the client's end
        try:
            s = json.loads(line)
        except ValueError:
            continue
        ship = s.get('ship')
        still = ship and all(v in ('00000000', '80000000') for v in ship.get('vel', ()))
        return {'task': s.get('task'), 'view': s.get('view'), 'target': s.get('target'),
                'windows': s.get('ui', {}).get('windows'), 'ship': bool(ship), 'at rest': bool(still)}
    raise Missing(f'{run}: no state')


def sessions(msgs):
    return sum(way == 'received' and name == 'LOGIN' for _, _, way, name, _ in msgs)


def chat_log(run):
    return read(os.path.join(run, 'user', 'settings', 'Chat Logs', 'chat.log'))


def check_passed(run):
    import detrun
    bad = []
    results = glob.glob(os.path.join(glob.escape(run), 'result-*.json'))
    if not results:
        raise Missing(f'{run}: no result')
    for path in results:
        r = json.loads(read(path))
        if not r.get('passed'):
            bad.append(f'the scene failed: {r.get("failure")}')
    # run_health reads a run's sessions: this one alone is in its folder (detrun's ours-N)
    health = {k: v for k, v in detrun.run_health(os.path.dirname(os.path.abspath(run))).items() if v and k != 'sessions'}
    return bad + [f'{k} {v}' for k, v in health.items()]


def check_clean(clean, msgs):
    log = read(os.path.join(clean, 'line.log'))
    bad = check_passed(clean) + check_typed(chat_requests(msgs), scene_typed(clean))
    bad += check_down(server_lines(msgs), chat_lines(chat_log(clean)), messages_end(clean))
    bad += [f'its line has {key}' for key, _ in asked(settings(log))]
    return bad + (['it has a planted fault'] if re.search(r'(?m)\bfault dir=', log) else [])


def check(clean, run):
    """{rule: [what is wrong]} of a run on a bad line, and the line's counts."""
    log = read(os.path.join(run, 'line.log'))
    spec, counts = settings(log), line_counts(line_events(log))
    good, mine = (messages(read(os.path.join(d, 'testserver.log'))) for d in (clean, run))
    bad = {'clean': check_clean(clean, good), 'passed': check_passed(run), 'line': check_line(spec, counts)}
    want, got = chat_requests(good), chat_requests(mine)
    bad['up'] = []
    if got != want:
        bad['up'].append(f'{len(got)} chat messages, typed {typed(got)}; on the clean line {len(want)}, typed {typed(want)}')
    end = messages_end(run)
    bad['down'] = check_down(server_lines(mine), chat_lines(chat_log(run)), end)
    a, b = last_state(clean), last_state(run)
    bad['end'] = [f'{k}: {b[k]}, on the clean line {a[k]}' for k in a if a[k] != b[k]]
    if sessions(mine) != sessions(good):
        bad['end'].append(f'{sessions(mine)} sector logins, on the clean line {sessions(good)}')
    return bad, counts


def messages_end(run):
    """The last virtual time the server was told of: the last sync the client made."""
    times = re.findall(r'(?m)^t=(\d+) ', read(os.path.join(run, 'line.log')) + '\n' + read(os.path.join(run, 'testserver.log')))
    return max(map(int, times), default=0)


def same_line(a, b):
    """Whether the line did the same in two runs, as far as both ran: the client is stopped a few frames earlier or
    later, so the last moment of the shorter one, and what comes after it, is left out. None, or what is wrong."""
    a, b = (read(os.path.join(d, 'line.log')).splitlines() for d in (a, b))
    time = [[int(m[1]) if (m := re.match(r't=(\d+) ', s)) else 0 for s in log] for log in (a, b)]
    ends = [max(t, default=0) for t in time]
    if abs(ends[0] - ends[1]) > END_MS:
        return f'one ended at {ends[0]} ms, the other at {ends[1]} ms'
    a, b = ([s for s, t in zip(log, ts) if t < min(ends)] for log, ts in zip((a, b), time))
    for x, y in zip(a, b):
        if x != y:
            return f'"{x}" in one, "{y}" in the other'
    return None if len(a) == len(b) else f'{len(a)} lines in one, {len(b)} in the other'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='command', required=True)
    p = sub.add_parser('check')
    p.add_argument('clean')
    p.add_argument('run')
    p.add_argument('run2', nargs='?')
    a = ap.parse_args(argv)
    sys.path.insert(0, HARNESS)
    rc = 0
    hints = []
    if a.run2 and os.path.realpath(a.run) == os.path.realpath(a.run2):
        ap.error('RUN2 is RUN: give another run of the same seed')
    try:
        for run in filter(None, (a.run, a.run2)):
            bad, counts = check(a.clean, run)
            for way, c in counts.items():
                print(f'  {way}: ' + ', '.join(f'{v} {k}' for k, v in c.items()))
            for rule, what in bad.items():
                print(f'{"FAIL" if what else "ok  "} {rule}' + (': ' + '; '.join(what) if what else ''))
            rc |= any(bad.values())
            hint = check_swelling(a.clean, run)
            print(f'HINT swelling: {hint}' if hint else 'ok   swelling')
            hints += [hint] if hint else []
        if a.run2:
            differs = same_line(a.run, a.run2)
            print(f'FAIL the line did not do the same twice: {differs}' if differs else 'ok   the line did the same twice')
            r = subprocess.run([sys.executable, os.path.join(HARNESS, 'baseline.py'), 'compare-runs', '--exact', a.run, a.run2],
                               capture_output=True, text=True, encoding='utf-8', errors='replace')
            print(('ok  ' if r.returncode == 0 else 'FAIL') + ' the two runs: ' + ((r.stdout + r.stderr).strip().splitlines() or ['?'])[-1])
            rc |= bool(differs) or r.returncode != 0
    except Missing as e:
        print(f'line: {e}')
        return 2
    print('FAIL' if rc else 'HINT' if hints else 'PASS')
    return int(rc) or (3 if hints else 0)


if __name__ == '__main__':
    sys.exit(main())
