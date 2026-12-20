"""AUTH-04: the session touch's schedule, read from a run's test server log (testserver.log).

    python tools/testserver/touchcheck.py RUN --case soft|hard|retry|hard_retry [--path REGEX] [--slack-ms N]

RUN is a run folder (its testserver.log) or the log itself. The scenarios ts_lkey_soft, ts_lkey_hard, ts_lkey_retry and
ts_lkey_hard_retry (tools/harness/e2e/) run on the server scenarios lkey_soft, lkey_hard, lkey_retry and
lkey_hard_retry (tools/testserver/scenarios/), whose `[Clock] Marks=` make the server log `clock mark MS` when its
clock, which `--pace gate` moves with the client's virtual clock (docs/test-server.md section 9), reaches MS. The
scenarios wait for those lines and act; this tool judges the touches (`POST <LKeyUrl>` of EnB-Next's client, or
retail's `GET .../touchsession.jsp`) by the log's own times, in the client's virtual ms:

  soft        a sector change before 90 min sends nothing; the one after the mark at 91 min sends one touch (the soft
              deadline's, checked on a sector change), answered Success, and no other; none before 90 min, and none
              at 115 min (the hard deadline's) in the run
  hard        no sector change after the early one, so the soft deadline is never looked at: one touch, at the hard
              deadline, 115 min or later, answered Success, none before
  retry       the first touch (91 min, FailFirst=1) is answered Failed; a sector change at 98 min (the retry is not due)
              sends nothing; one at 107 min, 15 minutes after the failure or later, sends the retry, answered Success
  hard_retry  the first touch (at 115 min, no sector change, FailFirst=1) is answered Failed; a sector change at 118
              min sends nothing (the failed hard touch moved the soft deadline 15 minutes on and cleared the soft
              retry); the retry follows without one, 15 minutes after the failure or later, answered Success

A time is the server's `t=` column. The client counts from its settings store's creation at start-up, a moment after
the clock's origin, so a deadline cannot come before its figure, and a touch may follow it by the start-up time.
`--slack-ms` (default 300000) bounds how long after its trigger (a mark, the previous touch plus 15 min, a deadline) a
touch may come: the sector change group of the scenario takes some virtual seconds. Exit 0 PASS, 1 FAIL, 2 NOT
COMPARABLE (no log, a mark missing: the run did not reach it).
"""
import argparse
import os
import re
import sys

SOFT_MS = 90 * 60000
HARD_MS = 115 * 60000
RETRY_MS = 15 * 60000

# per case: the marks the server scenario gives, the answers of its touches in order, and where each may fall
CASES = {
    'soft': {'marks': [91 * 60000], 'answers': ['Success']},
    'hard': {'marks': [116 * 60000], 'answers': ['Success']},
    'retry': {'marks': [91 * 60000, 98 * 60000, 107 * 60000], 'answers': ['Failed', 'Success']},
    'hard_retry': {'marks': [116 * 60000, 118 * 60000], 'answers': ['Failed', 'Success']},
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
    """([(t, seq, method, path, answer)], {mark ms: seq}) of the log's rows: the touch requests (their answer is the
    next `-> 200 ...` line of the same connection) and the clock marks."""
    marks, touches, open_by_conn = {}, [], {}
    for t, seq, conn, arrow, text in rows:
        if arrow == '--' and text.startswith('clock mark '):
            marks[int(text.split()[2])] = int(seq)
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


def check(rows, case, path_re=re.compile(r'touchsession\.jsp'), slack_ms=300000):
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
            lines.append(f'NOT COMPARABLE: the log has no `clock mark {m}` (the run did not reach {m // 60000} min, or '
                         f'the server scenario is not lkey_{case})')
            return lines, 2
    want = spec['answers']
    verdict(len(touches) == len(want), f'{len(touches)} touch(es), {len(want)} expected: '
            + (', '.join(f'{t} ms {meth} {ans}' for t, _, meth, _, ans in touches) or 'none'))
    for i, (t, seq, meth, path, ans) in enumerate(touches[:len(want)]):
        verdict(ans == want[i], f'touch {i + 1} answered {ans}, expected {want[i]}')
    if len(touches) < len(want):
        return lines + [f'FAIL: {bad} check(s) failed'], 1
    t1, seq1 = touches[0][0], touches[0][1]
    if case == 'soft':
        m = spec['marks'][0]
        verdict(seq1 > marks[m], f'the touch ({t1} ms) follows the mark at {m} ms in the log: it rode the sector change')
        verdict(SOFT_MS <= t1 < HARD_MS, f'the touch is at the soft deadline ({SOFT_MS} ms) or after, before the hard one ({HARD_MS} ms)')
        verdict(t1 - m <= slack_ms, f'the touch is within {slack_ms} ms of the mark')
    elif case == 'hard':
        m = spec['marks'][0]
        verdict(t1 >= HARD_MS, f'the touch ({t1} ms) is at the hard deadline ({HARD_MS} ms) or after: no soft touch without a sector change')
        verdict(seq1 < marks[m] and t1 <= m and t1 - HARD_MS <= slack_ms,
                f'the touch is before the mark at {m} ms (in the log and by its time), within {slack_ms} ms of the deadline')
    elif case == 'retry':
        t2, seq2 = touches[1][0], touches[1][1]
        verdict(SOFT_MS <= t1 < HARD_MS and seq1 > marks[spec['marks'][0]], f'touch 1 ({t1} ms) is the soft deadline\'s, after the mark at 91 min')
        verdict(seq2 > marks[spec['marks'][2]], f'touch 2 ({t2} ms) follows the mark at 107 min in the log: not the 98 min sector change')
        verdict(t2 - t1 >= RETRY_MS, f'touch 2 is {t2 - t1} ms after touch 1: at least {RETRY_MS}')
        verdict(t2 < HARD_MS, f'touch 2 ({t2} ms) is before the hard deadline ({HARD_MS} ms): the retry rides a sector change')
        verdict(t2 - max(spec['marks'][2], t1 + RETRY_MS) <= slack_ms, f'touch 2 is within {slack_ms} ms of its trigger')
    else:
        t2, seq2 = touches[1][0], touches[1][1]
        verdict(t1 >= HARD_MS, f'touch 1 ({t1} ms) is at the hard deadline ({HARD_MS} ms) or after')
        verdict(seq2 > marks[spec['marks'][1]], f'touch 2 ({t2} ms) follows the 118 min sector change in the log: it sent none')
        verdict(t2 - t1 >= RETRY_MS, f'touch 2 is {t2 - t1} ms after touch 1: at least {RETRY_MS}')
        verdict(t2 - (t1 + RETRY_MS) <= slack_ms, f'touch 2 is within {slack_ms} ms of the retry\'s due time')
    lines.append(f'{"PASS" if not bad else "FAIL"}: {case}, {bad} check(s) failed')
    return lines, 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('run')
    ap.add_argument('--case', required=True, choices=sorted(CASES))
    ap.add_argument('--path', default=r'touchsession\.jsp', help='regex for the touch URL path (default: retail\'s and the default LKeyUrl)')
    ap.add_argument('--slack-ms', type=int, default=300000)
    a = ap.parse_args(argv)
    try:
        rows = read_log(a.run)
    except OSError as e:
        print(f'NOT COMPARABLE: {e}')
        return 2
    lines, code = check(rows, a.case, re.compile(a.path), a.slack_ms)
    print('\n'.join(lines))
    return code


if __name__ == '__main__':
    sys.exit(main())
