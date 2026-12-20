"""The split point of `baseline.py verify --exact --run RUN --split-at GLOBAL_CONNECT`: where a run's sign-in ends.

An opt-in comparison for a change that touches only what comes before the client's GLOBAL_CONNECT (EnB-Next phase 3
A2: the sign-in becomes a POST and a ServerInfo request, two `load:` events go). The network and the events layers
are cut there; every other layer is compared as it always was, the whole scenario.

The split point of a run (one session folder: testserver.log, detclock_frames.txt, d3d8shot_stamps.log beside each
other) comes from its test server log, which every run of the deterministic method keeps (DET_LOGS):

  - the line: the first message the client sent that is a GLOBAL_CONNECT, found with the network comparison's own
    parser (baseline._testserver_parts: `received GLOBAL_CONNECT` of the replay format, `<- GLOBAL_CONNECT` of the
    message log, the message's WHAT anchored, never a substring of another line), its number `#N` and its `t=` (the
    TestClock's virtual ms, the same in every run of a deterministic session, test-server.md section 4); events.log
    must hold that message too;
  - the frame F: the first frame whose virtual ms (C-STA-2: frame f runs at the clock after frame point f - 1's step,
    floor; frame 1 at 0, detclock_frames.txt, one record per frame from 1 through F, no gap) has reached that `t`. F is the frame the message was read in;
    it is reported, nothing is cut by it.

Network layer: the messages before the line are the pre-split ones, listed (the server log's lines before it, masked as
logcmp.py masks them, the `t=` and `#N` columns left out, a line diff); the line and everything after it are compared as
before (the per-scenario message lists, the lines' numbers decide). Events layer (load events, probe lines, anomalies):
no cut; the whole run is judged as before, but for exactly two kinds of event, listed instead of judged wherever they
fall: the `load:` events of network.ini and auth.ini (loadevents.SPLIT_EXEMPT, matched by base name, case-insensitive,
only as `load:` events, on either side; a pre-A2 build re-reads auth.ini on every ticket fetch, so a second login puts
one after the GLOBAL_CONNECT). The frame F is only reported. Every other layer is compared whole.

The sign-in's HTTP lines are listed too, wherever they fall (contract O-NET-1): every line of the server log on an `auth#N`
connection (connected, received, sent, closed: AuthLogin GET or POST, ServerInfo, the renewal), matched by the log's anchored
line form (the connection name `auth#<n>` right after the `#N` column, followed by the direction or `:`), never a substring
of another connection's text. After the split they are cut out of the judged messages and listed (a line diff of the auth
connections' lines after the GLOBAL_CONNECT, counted in `pre=`); a message on any other connection is judged as before.

A run without a GLOBAL_CONNECT message, a server log, an events.log holding it, a complete clock record, or a clock that
never reached its `t`, has no split point: the comparison is NOT COMPARABLE, never SAME.
"""
import difflib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.append(os.path.join(os.path.dirname(HERE), 'testserver'))
import logcmp                                   # noqa: E402
import statelog                                 # noqa: E402  (clock_steps: detclock_frames.txt, C-FRM-4)

POINTS = ('GLOBAL_CONNECT',)
_LINE = re.compile(r'^t=(\d+) #(\d+) (.*)$')


class Point:
    """number: the server log line's #N; index: its place in the masked log; t: its virtual ms; frame: F."""

    def __init__(self, number, index, t, frame):
        self.number, self.index, self.t, self.frame = number, index, t, frame

    def __repr__(self):
        return f'Point(#{self.number}, t={self.t}, frame {self.frame})'


def first_frame_at(steps, t):
    """(F, None), or (None, why): the first frame f whose clock (C-STA-2: frame f runs at steps[f - 1]; frame 1 at 0) has
    reached T, when the clock file holds one record for every frame from 1 through F with no gap (an empty file, a gap
    before F, a T the clock never reaches: no frame; T = 0 is frame 1 only with frame 1's own record)."""
    if not steps:
        return None, 'is empty (no frame record)'
    n = 1
    while n in steps:
        if t <= 0 and n == 1:
            return 1, None
        if steps[n] >= t:
            if n + 1 in steps:
                return n + 1, None
            return None, f'has no record of frame {n + 1}, the GLOBAL_CONNECT\'s frame'
        n += 1
    if any(k > n for k in steps):
        return None, f'has a gap: no record of frame {n}'
    return None, f'never reaches t={t}, the GLOBAL_CONNECT\'s virtual ms'


def server_lines(folder):
    """The masked server log's lines of a session folder, the `t=` column kept (logcmp.mask), or None."""
    path = os.path.join(folder, 'testserver.log')
    return logcmp.lines(path, True) if os.path.isfile(path) else None


_GC_WHAT = re.compile(r'GLOBAL_CONNECT(?=[ (,]|$)')


def find_point(folder, parts_of, messages_of):
    """(Point, None) of the session folder, or (None, why) when the run has none (fail closed: NOT COMPARABLE).
    PARTS_OF(text after the line's number) is the message parser (baseline._split_parts: the network comparison's, with the
    connection anchored to the server log's real line form); the line must be a message the client RECEIVED whose WHAT
    starts with GLOBAL_CONNECT, never a substring of another line. MESSAGES_OF(folder): {number: text} of the messages
    events.log holds inside a scenario; it must hold this one, the same message (number, kind, connection, WHAT), else
    the messages cannot be cut."""
    lines = server_lines(folder) if folder else None
    if lines is None:
        return None, 'has no testserver.log'
    index = number = t = want = None
    for i, line in enumerate(lines):
        m = _LINE.match(line)
        parts = parts_of(m.group(3)) if m else None
        if parts and parts[0] == 'received' and _GC_WHAT.match(parts[2]):
            index, number, t, want = i, int(m.group(2)), int(m.group(1)), parts[:3]
            break
    if index is None:
        return None, 'has no client GLOBAL_CONNECT message in testserver.log'
    held = messages_of(folder).get(number)
    got = parts_of(held) if held is not None else None
    if got is None or got[:3] != want:
        return None, (f'has an events.log without the GLOBAL_CONNECT message (#{number}) inside a scenario: '
                      'empty, unparseable, cut, or another message')
    clock = os.path.join(folder, 'detclock_frames.txt')
    if not os.path.isfile(clock):
        return None, 'has no detclock_frames.txt (the frame of the GLOBAL_CONNECT is unknown)'
    try:
        steps = statelog.clock_steps(clock)
    except (OSError, ValueError) as e:
        return None, f'has an unreadable detclock_frames.txt ({e})'
    frame, why = first_frame_at(steps, t)
    if frame is None:
        return None, f'has a detclock_frames.txt that {why}'
    return Point(number, index, t, frame), None


def network_pre(folder_a, folder_b, pa, pb, names=('first', 'second')):
    """[line] of the line diff of the two server logs before their GLOBAL_CONNECT: '- ' only in the first run, '+ ' only
    in the second (in order; the loopback address, the `t=` and `#N` columns left out)."""
    def pre(folder, p):
        return [re.sub(r'^t=\d+ #\d+ ', '', x) for x in server_lines(folder)[:p.index]]
    a, b = pre(folder_a, pa), pre(folder_b, pb)
    out = []
    for x in difflib.unified_diff(a, b, n=0, lineterm=''):
        if x.startswith(('---', '+++', '@@')):
            continue
        out.append(f'network {"only in the " + names[0] if x[0] == "-" else "only in the " + names[1]} run: {x[1:][:240]}')
    return out


# the server log's line form after its `t=` and `#N` columns, on an auth connection (msglog.cpp: `auth#N <-|->|-- WHAT`,
# the replay format's `auth#N: received|sent|EVENT`); anchored at the line's start, so `global#1 <- ... auth#1 <- x` is not
_AUTH_LINE = re.compile(r'auth#\d+(?: (?:<-|->|--)(?: |$)|:(?: |$))')


def auth_line(text):
    """Is TEXT (a server log line after its `#N` column) a line of an `auth#N` connection?"""
    return _AUTH_LINE.match(text) is not None


def auth_numbers(folder):
    """(numbers, why): {#N} of the server log's auth-connection lines of a session folder (empty for no log). A `#N` on more
    than one line of the log, one of them an auth line, is ambiguous (the messages are looked up by number): (None, why),
    NOT COMPARABLE; a number that is not unique is never exempted."""
    seen, auth = {}, set()
    for line in server_lines(folder) or []:
        m = _LINE.match(line)
        if not m:
            continue
        n = int(m.group(2))
        seen[n] = seen.get(n, 0) + 1
        if auth_line(m.group(3)):
            auth.add(n)
    for n in sorted(auth):
        if seen[n] > 1:
            return None, f'has duplicate line number #{n} in testserver.log (an auth line shares it)'
    return auth, None


def auth_after(folder, point):
    """[line] of the auth-connection lines of the server log after the split line (`t=` and `#N` columns left out)."""
    out = []
    for line in (server_lines(folder) or [])[point.index + 1:]:
        m = _LINE.match(line)
        if m and auth_line(m.group(3)):
            out.append(m.group(3))
    return out


def http_after(folder_a, folder_b, pa, pb, names=('first', 'second')):
    """[line] of the line diff of the two runs' auth-connection lines after their GLOBAL_CONNECT: listed, not judged."""
    out = []
    for x in difflib.unified_diff(auth_after(folder_a, pa), auth_after(folder_b, pb), n=0, lineterm=''):
        if x.startswith(('---', '+++', '@@')):
            continue
        out.append(f'network (auth connection, after the split) only in the {names[0] if x[0] == "-" else names[1]} run: {x[1:][:240]}')
    return out


def post_items(numbered, point, skip=frozenset()):
    """The scenario's message items (number, text) from the split line on: the items before the line are cut away, and the
    items whose line number is in SKIP (the auth connection's lines, listed instead). An item without a number cannot be
    placed, so it stays (never left out)."""
    return [item for n, item in numbered if n is None or (n >= point.number and n not in skip)]
