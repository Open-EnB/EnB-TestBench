"""AUTH-04: the session touch's schedule, read from a run's test server log (testserver.log).

    python tools/testserver/touchcheck.py RUN --case soft|hard|retry|hard_retry [--path REGEX]
            [--sector-slack-ms N] [--start-ms N] [--poll-ms N] [--max-bracket-min N]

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

The marks are the server scenario's (`[Clock] Marks=` in lkey_*.ini; the scenario waits on the same figures), read from the
log, not kept here: after the calibration run the groups move closer to the figures by editing the ini and the scenario's
`wait-event ... 'clock mark MS'` lines, with no change to this tool. TODAY the soft deadline is bracketed by the groups at 88.5 and
91 min (-1.5/+1.0 min) and the soft retry by 104.5 min (about -1.5 min: 13.5 min after the failure) and 107 min (about +1.0 min):
a group is about a minute long and must END before its figure, so these are what the group length allows now. The output says
so on its verdict line ("soft figures bracketed to -a/+b min, provisional") and `--max-bracket-min` (default 3) refuses a looser
one. After the calibration run, once the first run has shown how long a group really is, the groups move to about 30 s either side:
89.5 and 90.5 min for the soft deadline, t1 + 14.5 and t1 + 15.5 min (about 105.6 and 106.6 min) for the retry.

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

# per case: how many marks the server scenario gives (read from the log, in order) and the touches' answers in order
CASES = {
    'soft': {'marks': 3, 'answers': ['Success']},
    'hard': {'marks': 1, 'answers': ['Success']},
    'retry': {'marks': 3, 'answers': ['Failed', 'Success']},
    'hard_retry': {'marks': 2, 'answers': ['Failed', 'Success']},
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


def check(rows, case, path_re=re.compile(r'touchsession\.jsp'), sector_slack_ms=30000, start_ms=20000, poll_ms=1000,
          max_bracket_min=3.0):
    """-> (lines, exit code)."""
    spec = CASES[case]
    touches, marks = touches_and_marks(rows, path_re)
    lines, bad = [], 0
    ordered = sorted(marks)

    def verdict(ok, text):
        nonlocal bad
        lines.append(('ok   ' if ok else 'FAIL ') + text)
        bad += not ok

    if len(ordered) != spec['marks']:
        lines.append(f'NOT COMPARABLE: the log has {len(ordered)} `clock mark` line(s), {case} needs {spec["marks"]} (the run did not '
                     f'reach them, or the server scenario is not lkey_{case})')
        return lines, 2
    want = spec['answers']
    verdict(len(touches) == len(want), f'{len(touches)} touch(es), {len(want)} expected: '
            + (', '.join(f'{t} ms {meth} {ans}' for t, _, meth, _, ans in touches) or 'none'))
    for i, (t, seq, meth, path, ans) in enumerate(touches[:len(want)]):
        verdict(ans == want[i], f'touch {i + 1} answered {ans}, expected {want[i]}')
    if len(touches) < len(want):
        return lines + [f'FAIL: {bad} check(s) failed (windows provisional)'], 1
    t1, seq1 = touches[0][0], touches[0][1]
    mk = [(m, marks[m][0], marks[m][1]) for m in ordered]       # (ms asked for, log line, server time)
    deadline_window = start_ms + poll_ms
    bracket = ''

    def bracketed(below, above, what):
        """The figure's bracket, in min: reported on the verdict line, refused when looser than max_bracket_min."""
        nonlocal bracket
        bracket = f'; {what} figures bracketed to -{below / MIN:.1f}/+{above / MIN:.1f} min, provisional until calibrated'
        verdict(0 < below <= max_bracket_min * MIN and 0 < above <= max_bracket_min * MIN,
                f'{what} bracket -{below / MIN:.1f}/+{above / MIN:.1f} min is inside the {max_bracket_min:g} min allowed')

    if case == 'soft':
        (m0, _, mt0), (m1, mseq1, mt1), (m2, mseq2, mt2) = mk
        verdict(mt0 < SOFT_MS <= mt1 < HARD_MS < mt2, f'the marks ({m0}, {m1}, {m2} ms) stand either side of the 90 min deadline, '
                                                       f'before the 115 min one, and after it')
        bracketed(SOFT_MS - mt0, mt1 - SOFT_MS, 'soft')
        verdict(seq1 > mseq1, f'the touch ({t1} ms) follows the mark at {m1} ms in the log: the group at {m0} ms (before the 90 min '
                              f'deadline) sent none')
        verdict(t1 >= SOFT_MS, f'the touch is at the soft deadline ({SOFT_MS} ms) or after')
        verdict(t1 - mt1 <= sector_slack_ms, f'the touch is within {sector_slack_ms} ms of the mark (it rode the sector change)')
        verdict(seq1 < mseq2, f'no touch follows it up to the mark at {m2} ms: the success reset both deadlines '
                              f'(the unreset hard deadline, {HARD_MS} ms, passed)')
    elif case == 'hard':
        (m0, mseq0, mt0), = mk
        verdict(mt0 > HARD_MS, f'the mark ({m0} ms) is after the hard deadline ({HARD_MS} ms)')
        verdict(t1 >= HARD_MS, f'the touch ({t1} ms) is at the hard deadline ({HARD_MS} ms) or after: no soft touch without a sector change')
        verdict(seq1 < mseq0 and t1 <= mt0 and t1 - HARD_MS <= deadline_window,
                f'the touch is before the mark at {m0} ms and within {deadline_window} ms of the deadline')
    elif case == 'retry':
        t2, seq2 = touches[1][0], touches[1][1]
        (m0, mseq0, mt0), (m1, mseq1, mt1), (m2, mseq2, mt2) = mk
        verdict(mt0 >= SOFT_MS and seq1 > mseq0 and seq1 < mseq1 and t1 >= SOFT_MS and t1 - mt0 <= sector_slack_ms,
                f'touch 1 ({t1} ms) is the soft deadline\'s: after the mark at {m0} ms, within {sector_slack_ms} ms of it, before {m1} ms')
        gap = mt1 - t1
        verdict(0 < gap < RETRY_MS, f'the group at {m1} ms is {gap} ms after the failure: the retry (15 min) was not due, and it sent none')
        bracketed(RETRY_MS - gap, mt2 - (t1 + RETRY_MS), 'soft retry')
        verdict(seq2 > mseq2, f'touch 2 ({t2} ms) follows the mark at {m2} ms in the log')
        verdict(t2 - t1 >= RETRY_MS, f'touch 2 is {t2 - t1} ms after touch 1: at least {RETRY_MS}')
        verdict(t2 < HARD_MS, f'touch 2 ({t2} ms) is before the hard deadline ({HARD_MS} ms): the retry rides a sector change')
        trigger = max(mt2, t1 + RETRY_MS)
        verdict(t2 - trigger <= sector_slack_ms, f'touch 2 is within {sector_slack_ms} ms of its trigger ({trigger} ms)')
    else:
        t2, seq2 = touches[1][0], touches[1][1]
        (m0, mseq0, mt0), (m1, mseq1, mt1) = mk
        verdict(mt0 > HARD_MS and t1 >= HARD_MS and t1 - HARD_MS <= deadline_window,
                f'touch 1 ({t1} ms) is at the hard deadline ({HARD_MS} ms), within {deadline_window} ms of it, before the mark at {m0} ms')
        verdict(mt1 - t1 < RETRY_MS and seq2 > mseq1, f'the group at {m1} ms is {mt1 - t1} ms after the failure, and touch 2 ({t2} ms) '
                                                       f'follows it in the log: the group sent none')
        verdict(t2 - t1 >= RETRY_MS, f'touch 2 is {t2 - t1} ms after touch 1: at least {RETRY_MS}')
        verdict(t2 - (t1 + RETRY_MS) <= poll_ms, f'touch 2 is within {poll_ms} ms of the retry\'s due time')
    lines.append(f'{"PASS" if not bad else "FAIL"}: {case}, {bad} check(s) failed (windows provisional until calibrated){bracket}')
    return lines, 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('run')
    ap.add_argument('--case', required=True, choices=sorted(CASES))
    ap.add_argument('--path', default=r'touchsession\.jsp', help='regex for the touch URL path (default: retail\'s and the default LKeyUrl)')
    ap.add_argument('--sector-slack-ms', type=int, default=30000)
    ap.add_argument('--start-ms', type=int, default=20000)
    ap.add_argument('--poll-ms', type=int, default=1000)
    ap.add_argument('--max-bracket-min', type=float, default=3.0)
    a = ap.parse_args(argv)
    try:
        rows = read_log(a.run)
    except OSError as e:
        print(f'NOT COMPARABLE: {e}')
        return 2
    lines, code = check(rows, a.case, re.compile(a.path), a.sector_slack_ms, a.start_ms, a.poll_ms, a.max_bracket_min)
    print('\n'.join(lines))
    return code


if __name__ == '__main__':
    sys.exit(main())
