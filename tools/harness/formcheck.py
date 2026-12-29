"""formcheck.py: two rules of EnB-Next's server interface 1.2, checked in a finished run's logs. Both need a real clock.

    python tools/harness/formcheck.py steps RUN|testserver.log --token|--no-token [--kinds turn,tilt,move,warp]
                                            [--min N] [--updates N] [--near MS] [--max N]
    python tools/harness/formcheck.py clock KEEPS_DIAGLOG SHIFTS_DIAGLOG [--min N]

`steps`, the token `input-steps` (section 12 there). The messages TURN, TILT, MOVE and WARP of the test server's log:
with --token each is 4 bytes longer than without, and the number at its end is a step of the own ship: a whole number of
100 ms from the TimeStamp of an ADVANCED_POSITIONAL_UPDATE sent for that ship on that connection, and within --near ms
(default 300) of where that update's time has got to. Which update the ship flies by is not in the log: the last --updates
(default 3) may be it, the newest being still under way, and so may the last ones before an input that the later ones had
not heard of yet (their MovementID is no higher: the client may drop them). So a step that is wrong by a whole number of steps
and less than --near is not seen, and a made-up one passes about 1 time in 100 for each such update: --min (default 10)
judged inputs are asked for, and at least one judged of every kind in --kinds. A ship whose last position message was a
FORMATION_POSITIONAL_UPDATE, or that has had none, has no course of its own: its steps are counted, not judged. With
--no-token every message has its old length. Needs a server log with payloads (a conversation, or LogFormat=antreplay),
and TimeStamps on the clock that the server answers with (RebaseAdvTime=1): recorded ones lag it, by 400 ms and more.

`clock`, the token `keeps-clock` (section 13). The client's ENB_DIAG_LOG lines

    CLOCK: server-client <S> ms, change <C> ms, by <answer|left-out|updates|handoff>

S is the server's clock minus the client's after the event, C what the event added to it; a handoff sets S to 0. Two runs
of the same scenario with late updates, the first with the token, the second without: no line `by updates` in the first,
one that moved the clock in the second. The second shows that the updates were late enough, so the first alone proves
nothing. In both there must be --min answers (default 1), a left-out answer changes nothing, and each S is the one before
it (at first 0) plus C.

Exit code 0 PASS, 1 FAIL, 2 the log cannot be judged (nothing to read, a line of a form it does not know).
"""
import argparse
import os
import re
import sys

STEP_MS = 100
OWN_SHIP = 0x40000000                   # the ship's game id is the character's id with this bit
ADVANCED, FORMATION = 0x3e, 0x41
STEERING = {0x12: 'turn', 0x13: 'tilt', 0x14: 'move', 0x9b: 'warp'}
PLAIN_SIZE = {'turn': 8, 'tilt': 8, 'move': 5}

LINE = re.compile(r't=(\d+) #\d+ (.+?): (received|sent) \S+ 0x([0-9a-f]{4}), (\d+) bytes\b(.*)$')
OTHER_FORM = re.compile(r't=\d+ #\d+ .+? (?:<-|->) \S+ \(0x[0-9a-f]{4}\)')
CLOCK = re.compile(r'^\s*\d+ CLOCK: server-client (-?\d+) ms, change (-?\d+) ms, by (answer|left-out|updates|handoff)$')


class Unreadable(Exception):
    pass


def u32(b, at):
    return int.from_bytes(b[at:at + 4], 'little')


def signed(n):
    """A difference of two 32-bit times: they wrap."""
    n &= 0xffffffff
    return n - (1 << 32) if n >= 1 << 31 else n


def messages(lines):
    """(line number, ms, connection, from the client, opcode, payload) of each steering and position message."""
    for no, line in enumerate(lines, 1):
        m = LINE.match(line.rstrip('\r\n'))
        if not m:
            if OTHER_FORM.match(line):
                raise Unreadable(f'line {no}: the log is not in the form of a conversation (LogFormat=antreplay)')
            continue
        if ' NOT SENT' in m.group(6).rpartition(' | ')[0]:
            continue
        op, size = int(m.group(4), 16), int(m.group(5))
        client = m.group(3) == 'received'
        if op not in STEERING if client else op not in (ADVANCED, FORMATION):
            continue
        try:
            payload = bytes.fromhex(m.group(6).rpartition(' | ')[2])
        except ValueError:
            payload = b''
        if len(payload) != size:
            raise Unreadable(f'line {no}: {size} bytes announced, {len(payload)} in the line')
        yield no, int(m.group(1)), m.group(2), client, op, payload


def plain_size(kind, payload):
    """The message's length without a step."""
    if kind != 'warp':
        return PLAIN_SIZE[kind]
    return 6 + 4 * int.from_bytes(payload[4:6], 'little')


class Course:
    """The updates that the own ship may be flying by: [(ms, TimeStamp)]."""

    def __init__(self, updates):
        self.updates, self.last, self.taken, self.movement, self.pending = updates, [], [], 0, False

    def update(self, ms, stamp, movement):
        self.last = (self.last + [(ms, stamp)])[-self.updates:]
        if self.pending and signed(movement - self.movement) <= 0:
            return                      # older than an input: the client drops it (a ship at rest: also as old as one)
        self.taken, self.movement, self.pending = self.last, movement, False

    def input(self):
        self.movement, self.pending = self.movement + 1, True

    def candidates(self):
        return self.taken + [u for u in self.last if u not in self.taken]


def check_steps(lines, token, kinds=(), least=10, updates=3, near=300):
    """(faults, summary) of a test server log's lines."""
    faults, free, seen, judged = [], 0, {}, {}
    courses = {}                        # (connection, ship): Course; none in a formation
    for no, ms, conn, client, op, payload in messages(lines):
        if not client:
            if len(payload) < (42 if op == ADVANCED else 8):
                raise Unreadable(f'line {no}: a position message of {len(payload)} bytes')
            if op == FORMATION:
                courses.pop((conn, u32(payload, 0)), None)
            else:
                key = conn, u32(payload, 2)
                courses.setdefault(key, Course(updates)).update(ms, u32(payload, 6), u32(payload, 38))
            continue
        kind = STEERING[op]
        seen[kind] = seen.get(kind, 0) + 1
        want = plain_size(kind, payload) + (4 if token else 0)
        if len(payload) != want:
            faults.append(f'line {no}: {kind} has {len(payload)} bytes, not {want}')
            continue
        course = courses.get((conn, u32(payload, 0) | OWN_SHIP))
        if token and not course:
            free += 1
            continue
        judged[kind] = judged.get(kind, 0) + 1
        if not token:
            continue
        step, known = u32(payload, len(payload) - 4), course.candidates()
        course.input()
        gone = [signed(step - stamp) for _, stamp in known]
        if not any(g % STEP_MS == 0 and abs(g - (ms - sent)) <= near for g, (sent, _) in zip(gone, known)):
            faults.append(f'line {no}: {kind} names step {step}, {", ".join(f"{g:+d}" for g in gone)} ms from the '
                          f'last updates, sent {", ".join(str(ms - sent) for sent, _ in known)} ms before')
    for kind in kinds:
        if not judged.get(kind):
            faults.append(f'no {kind} was judged')
    total = sum(judged.values())
    if total < least:
        faults.append(f'{total} inputs judged, {least} needed')
    counts = ' '.join(f'{k}={judged.get(k, 0)}/{seen[k]}' for k in STEERING.values() if k in seen) or 'none'
    return faults, f'judged of sent {counts}, without a course of their own {free}'


def check_clock(lines, keeps, least=1):
    """(faults, summary) of a client's ENB_DIAG_LOG lines."""
    faults, count, moved, before = [], dict.fromkeys(('answer', 'left-out', 'updates', 'handoff'), 0), 0, 0
    for no, line in enumerate(lines, 1):
        if 'CLOCK:' not in line:
            continue
        m = CLOCK.match(line.rstrip('\r\n'))
        if not m:
            raise Unreadable(f'line {no}: a CLOCK line of another form')
        now, change, why = int(m.group(1)), int(m.group(2)), m.group(3)
        count[why] += 1
        if why == 'handoff' and now:
            faults.append(f'line {no}: a handoff left the clock at {now} ms')
        if now - change != before:
            faults.append(f'line {no}: {before} ms and {change} ms do not make {now} ms: a change without a line')
        if why == 'left-out' and change:
            faults.append(f'line {no}: a left-out answer moved the clock by {change} ms')
        if why == 'updates':
            moved += change != 0
            if keeps:
                faults.append(f'line {no}: late updates moved the clock by {change} ms')
        before = now
    if not sum(count.values()):
        raise Unreadable('no CLOCK line')
    if count['answer'] < least:
        faults.append(f'{count["answer"]} answers, {least} needed')
    if not keeps and not moved:
        faults.append('late updates never moved the clock')
    return faults, ', '.join(f'{k} {n}' for k, n in count.items())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('steps')
    s.add_argument('log')
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument('--token', action='store_true')
    g.add_argument('--no-token', action='store_true')
    s.add_argument('--kinds', default='', help='comma-separated, each must occur: ' + ','.join(STEERING.values()))
    s.add_argument('--min', type=int, default=10)
    s.add_argument('--updates', type=int, default=3)
    s.add_argument('--near', type=int, default=300)
    c = sub.add_parser('clock')
    c.add_argument('log', help='of the run with keeps-clock')
    c.add_argument('shifts', help='of the same scenario without it')
    c.add_argument('--min', type=int, default=1)
    for p in (s, c):
        p.add_argument('--max', type=int, default=10, help='fault lines printed')
    a = ap.parse_args(argv)
    if a.min < 1 or (a.cmd == 'steps' and (a.updates < 1 or a.near < 0)):
        ap.error('--min and --updates are at least 1, --near at least 0')
    kinds = [k for k in getattr(a, 'kinds', '').split(',') if k]
    if set(kinds) - set(STEERING.values()):
        ap.error('--kinds: ' + ','.join(STEERING.values()))
    path = os.path.join(a.log, 'testserver.log') if a.cmd == 'steps' and os.path.isdir(a.log) else a.log
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            if a.cmd == 'steps':
                faults, summary = check_steps(f, a.token, kinds, a.min, a.updates, a.near)
            else:
                faults, summary = check_clock(f, True, a.min)
        if a.cmd == 'clock':
            with open(a.shifts, encoding='utf-8', errors='replace') as f:
                more, other = check_clock(f, False, a.min)
            faults = [f'with the token, {t}' for t in faults] + [f'without it, {t}' for t in more]
            summary = f'with the token {summary}; without it {other}'
    except (OSError, Unreadable) as e:
        print(f'NOT JUDGED {a.cmd}: {e}')
        return 2
    for text in faults[:a.max]:
        print('  ' + text)
    if len(faults) > a.max:
        print(f'  and {len(faults) - a.max} more')
    print(f'{"FAIL" if faults else "PASS"} {a.cmd}: {summary}')
    return 1 if faults else 0


if __name__ == '__main__':
    sys.exit(main())
