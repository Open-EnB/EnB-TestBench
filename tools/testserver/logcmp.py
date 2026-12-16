"""Compares the test server's message logs of runs (testserver.log): every message in and out, in order, with
the virtual time column left out unless --time (with --pace wall it is the host's pace, not the client's).

    python tools/testserver/logcmp.py RUN_A RUN_B [RUN_C ...] [--time]

A RUN is a run folder (its testserver.log) or the log itself. Prints SAME or the first differing line of each run
against the first; exit code 0 when all are the same.
"""
import argparse
import os
import re
import sys


def lines(path, keep_time):
    if os.path.isdir(path):
        path = os.path.join(path, 'testserver.log')
    out = []
    for line in open(path, encoding='utf-8', errors='replace'):
        line = line.rstrip('\n')
        if not keep_time:
            line = re.sub(r'^t=\d+ ', '', line)
        out.append(line)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--time', action='store_true')
    a = ap.parse_args()
    if len(a.runs) < 2:
        raise SystemExit('two runs or more')
    base = lines(a.runs[0], a.time)
    same = True
    for run in a.runs[1:]:
        other = lines(run, a.time)
        for i, (x, y) in enumerate(zip(base, other)):
            if x != y:
                print(f'{run}: DIFF at line {i + 1}\n  {a.runs[0]}: {x[:200]}\n  {run}: {y[:200]}')
                same = False
                break
        else:
            if len(base) != len(other):
                print(f'{run}: DIFF: {len(base)} lines against {len(other)}')
                same = False
            else:
                print(f'{run}: SAME ({len(other)} lines)')
    return 0 if same else 1


if __name__ == '__main__':
    sys.exit(main())
