"""AUTH-04: the session touch's schedule, read from a run's test server log (testserver.log).

    python tools/testserver/touchcheck.py RUN --case soft|hard|retry|hard_retry [--path REGEX]
            [--sector-slack-ms N] [--start-ms N] [--poll-ms N]

RUN is a run folder (its testserver.log) or the log itself. The scenarios ts_lkey_soft, ts_lkey_hard, ts_lkey_retry and
ts_lkey_hard_retry (tools/harness/e2e/) run on the server scenarios lkey_soft, lkey_hard, lkey_retry and
lkey_hard_retry (tools/testserver/scenarios/), whose `[Clock] Marks=` make the server log `clock mark MS` when its
clock, which `--pace gate` moves with the client's virtual clock (docs/test-server.md section 9), reaches MS. The
scenarios wait for those lines and act; this tool judges the touches (`POST <LKeyUrl>` of EnB-Next's client, or
retail's `GET .../touchsession.jsp`) by the log's own times and order, in the client's virtual ms. Every case brackets
each figure: a sector change just before it that must send nothing, one just after it that must send the touch.

  soft        a sector change group at 88.5 min sends nothing (the soft deadline is 90 min); the one after the mark at 91
              min sends one touch, answered Success; a success resets both deadlines, so nothing follows by the mark at
              117 min (without the reset the hard deadline, 115 min, would have fired). Exactly one touch
  hard        one early group at the start, then no sector change: the soft deadline passes unseen and the touch goes out
              by itself at the hard deadline, 115 min, answered Success, before the mark at 116 min. Exactly one touch
  retry       the touch after the mark at 91 min is answered Failed; the group at 104.5 min, 13 to 15 min after the
              failure (the retry is due at 15), sends nothing; the one after the mark at 107 min sends the retry,
              answered Success, 15 min after the failure or later and before the hard deadline. Exactly two touches
  hard_retry  the touch at the hard deadline (no sector change) is answered Failed; a group at 118 min sends nothing (the
              failed hard touch moved the soft deadline 15 min on and cleared the soft retry); the retry follows by itself
              15 min after the failure, answered Success. Exactly two touches

The windows are FRAME-EXACT in principle (the clock stands while a request is out, the poll is every frame) and the
figures below are PROVISIONAL until calibrated on the first real run, which should replace them with what it shows:
  --sector-slack-ms 30000  how long after its trigger a touch that rides a sector change may come (a mark, or the
                           retry's due time): the scenario queues its input 60 frames (1 s) after the mark is seen, then
                           `alive 1` (1 s), a few chat keys and the server's hand-off: about 5 s, 30 s allowed
  --start-ms 20000         a deadline counts from the settings store's creation at start-up, a moment after the clock's
                           origin, so a touch that rides a deadline comes that much after its figure, never before
  --poll-ms 1000           a touch due by the clock goes out at the next poll (a frame, 17 ms); a second for the
                           log's rounding and the retry's own timer
Exit 0 PASS, 1 FAIL, 2 NOT COMPARABLE (no log, a mark missing: the run did not reach it).
"""
import argparse
import os
import re
import sys

SOFT_MS = 90 * 60000
HARD_MS = 115 * 60000
RETRY_MS = 15 * 60000
MIN = 60000

# per case: the marks the server scenario gives (minutes * 60000, as the ini says) and the touches' answers in order
CASES = {
    'soft': {'marks': [5310000, 5460000, 7020000], 'answers': ['Success']},
    'hard': {'marks': [6960000], 'answers': ['Success']},
    'retry': {'marks': [5460000, 6270000, 6420000], 'answers': ['Failed', 'Success']},
    'hard_retry': {'marks': [6960000, 7080000], 'answers': ['Failed', 'Success']},
}

# the server's two log formats (msglog.cpp): `t=N #n CONN <- TEXT` (also -> and --), and under [Replay]
# LogFormat=antreplay (the lkey_* scenarios are replay.ini's) `t=N #n CONN: received TEXT` (sent), `CONN: TEXT` an event
LINE = re.compile(r'^t=(\d+) #(\d+) (\S+) (<-|->|--) (.*)$')
LINE_ANTREPLAY = re.compile(r'^t=(\d+) #(\d+) ([^:\s]+): (?:(received|sent) )?(.*)$')


def parse_line(line):
    """(t, seq, connection, arrow, text) of a log line in either format, or None; arrow is <-, -> or --."""
    m = LINE.match(line)
    if m:
        return m.groups()
    m = LINE_ANTREPLAY.match(line)
    if m:
        t, seq, conn, verb, text = m.groups()
        return t, seq, conn, {'received': '<-', 'sent': '->', None: '--'}[verb], text
    return None


def read_log(path):
    if os.path.isdir(path):
        path = os.path.join(path, 'testserver.log')
    with open(path, encoding='utf-8', errors='replace') as f:
        return [r for r in (parse_line(line.rstrip('\r\n')) for line in f) if r]


def touches_and_marks(rows, path_re):
    """([(t, seq, method, path, answer)], {mark ms: (seq, t)}) of the log's rows: the touch requests (their answer is
    the next `-> 200 ...` line of the same connection) and the clock marks."""
    marks, touches, open_by_conn = {}, [], {}
    for t, seq, conn, arrow, text in rows:
        if arrow == '--' and text.startswith('clock mark '):
            marks[int(text.split()[2])] = (int(seq), int(t))
        elif arrow == '<-':
            m = re.match(r'(GET|POST) (\S+)', text)
            if m and path_re.search(m.group(2)):
                open_by_conn[conn] = [int(t), int(seq), m.group(1), m.group(2), None]
                touches.append(open_by_conn[conn])
        elif arrow == '->' and conn in open_by_conn and open_by_conn[conn][4] is None:
            m = re.match(r'200 (Success|Failed)\b', text)
            if m:
                open_by_conn[conn][4] = m.group(1)
    return [tuple(x) for x in touches], marks


def check(rows, case, path_re=re.compile(r'touchsession\.jsp'), sector_slack_ms=30000, start_ms=20000, poll_ms=1000):
    """-> (lines, exit code)."""
    spec = CASES[case]
    touches, marks = touches_and_marks(rows, path_re)
    lines, bad = [], 0

    def verdict(ok, text):
        nonlocal bad
        lines.append(('ok   ' if ok else 'FAIL ') + text)
        bad += not ok

    for m in spec['marks']:
        if m not in marks:
            lines.append(f'NOT COMPARABLE: the log has no `clock mark {m}` (the run did not reach {m / MIN:g} min, or '
                         f'the server scenario is not lkey_{case})')
            return lines, 2
    want = spec['answers']
    verdict(len(touches) == len(want), f'{len(touches)} touch(es), {len(want)} expected: '
            + (', '.join(f'{t} ms {meth} {ans}' for t, _, meth, _, ans in touches) or 'none'))
    for i, (t, seq, meth, path, ans) in enumerate(touches[:len(want)]):
        verdict(ans == want[i], f'touch {i + 1} answered {ans}, expected {want[i]}')
    if len(touches) < len(want):
        return lines + [f'FAIL: {bad} check(s) failed (windows provisional)'], 1
    (t1, seq1), mk = (touches[0][0], touches[0][1]), spec['marks']
    deadline_window = start_ms + poll_ms
    if case == 'soft':
        verdict(seq1 > marks[mk[1]][0], f'the touch ({t1} ms) follows the mark at {mk[1]} ms in the log: the group at '
                                        f'{mk[0]} ms (before the 90 min deadline) sent none')
        verdict(t1 >= SOFT_MS, f'the touch is at the soft deadline ({SOFT_MS} ms) or after')
        verdict(t1 - marks[mk[1]][1] <= sector_slack_ms, f'the touch is within {sector_slack_ms} ms of the mark (it rode the sector change)')
        verdict(seq1 < marks[mk[2]][0], f'no touch follows it up to the mark at {mk[2]} ms: the success reset both deadlines '
                                         f'(the unreset hard deadline, {HARD_MS} ms, passed)')
    elif case == 'hard':
        verdict(t1 >= HARD_MS, f'the touch ({t1} ms) is at the hard deadline ({HARD_MS} ms) or after: no soft touch without a sector change')
        verdict(seq1 < marks[mk[0]][0] and t1 <= mk[0] and t1 - HARD_MS <= deadline_window,
                f'the touch is before the mark at {mk[0]} ms and within {deadline_window} ms of the deadline')
    elif case == 'retry':
        t2, seq2 = touches[1][0], touches[1][1]
        verdict(seq1 > marks[mk[0]][0] and seq1 < marks[mk[1]][0] and t1 >= SOFT_MS and t1 - marks[mk[0]][1] <= sector_slack_ms,
                f'touch 1 ({t1} ms) is the soft deadline\'s: after the mark at {mk[0]} ms, within {sector_slack_ms} ms of it')
        gap = marks[mk[1]][1] - t1
        verdict(13 * MIN <= gap < RETRY_MS, f'the group at {mk[1]} ms is {gap} ms after the failure: 13 to 15 min, the retry '
                                           f'was not due (and it sent none)')
        verdict(seq2 > marks[mk[2]][0], f'touch 2 ({t2} ms) follows the mark at {mk[2]} ms in the log')
        verdict(t2 - t1 >= RETRY_MS, f'touch 2 is {t2 - t1} ms after touch 1: at least {RETRY_MS}')
        verdict(t2 < HARD_MS, f'touch 2 ({t2} ms) is before the hard deadline ({HARD_MS} ms): the retry rides a sector change')
        trigger = max(marks[mk[2]][1], t1 + RETRY_MS)
        verdict(t2 - trigger <= sector_slack_ms, f'touch 2 is within {sector_slack_ms} ms of its trigger ({trigger} ms)')
    else:
        t2, seq2 = touches[1][0], touches[1][1]
        verdict(t1 >= HARD_MS and t1 - HARD_MS <= deadline_window,
                f'touch 1 ({t1} ms) is at the hard deadline ({HARD_MS} ms), within {deadline_window} ms of it')
        verdict(seq2 > marks[mk[1]][0], f'touch 2 ({t2} ms) follows the 118 min group in the log: it sent none')
        verdict(t2 - t1 >= RETRY_MS, f'touch 2 is {t2 - t1} ms after touch 1: at least {RETRY_MS}')
        verdict(t2 - (t1 + RETRY_MS) <= poll_ms, f'touch 2 is within {poll_ms} ms of the retry\'s due time')
    lines.append(f'{"PASS" if not bad else "FAIL"}: {case}, {bad} check(s) failed (windows provisional until calibrated)')
    return lines, 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('run')
    ap.add_argument('--case', required=True, choices=sorted(CASES))
    ap.add_argument('--path', default=r'touchsession\.jsp', help='regex for the touch URL path (default: retail\'s and the default LKeyUrl)')
    ap.add_argument('--sector-slack-ms', type=int, default=30000)
    ap.add_argument('--start-ms', type=int, default=20000)
    ap.add_argument('--poll-ms', type=int, default=1000)
    a = ap.parse_args(argv)
    try:
        rows = read_log(a.run)
    except OSError as e:
        print(f'NOT COMPARABLE: {e}')
        return 2
    lines, code = check(rows, a.case, re.compile(a.path), a.sector_slack_ms, a.start_ms, a.poll_ms)
    print('\n'.join(lines))
    return code


if __name__ == '__main__':
    sys.exit(main())
