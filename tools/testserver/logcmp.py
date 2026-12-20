"""Compares the test server's message logs of runs (testserver.log): every message in and out, in order, with
the virtual time column left out unless --time (with --pace wall it is the host's pace, not the client's), and the
server's own loopback address (each run picks the first free one) masked.

    python tools/testserver/logcmp.py RUN_A RUN_B [RUN_C ...] [--time] [--max N]

A RUN is a run folder (its testserver.log) or the log itself. Each run is compared with the first: SAME, or every
differing line (at most --max, default 20) with the payload byte ranges that differ ('bytes 64-67') when the two
lines differ only in their hex payload. Exit code 0 when all are the same.
"""
import argparse
import os
import re
import sys


def lines(path, keep_time):
    """The log's lines, masked (see mask)."""
    if os.path.isdir(path):
        path = os.path.join(path, 'testserver.log')
    with open(path, encoding='utf-8', errors='replace') as f:
        return mask(f, keep_time)


# the messages whose payload holds the server's address: only there are its bytes masked (a recorded payload, a
# vendor's ITEM_BASE in sb_vendor, can hold the same four bytes by chance: 04 00 00 7f in an item's data)
ADDRESS_CARRIERS = re.compile(r'\b(GLOBAL_AVATAR_LIST|CLIENT_REDIRECT)\b')


def _mask_bytes(payload, packed):
    """PAYLOAD (hex) with every byte-aligned PACKED (hex) written xxxxxxxx."""
    out, i = [], 0
    while True:
        j = payload.find(packed, i)
        while j >= 0 and j % 2:
            j = payload.find(packed, j + 1)
        if j < 0:
            return ''.join(out) + payload[i:]
        out.append(payload[i:j] + 'x' * len(packed))
        i = j + len(packed)


def mask(log, keep_time):
    """A server log's lines; the server's own loopback address (its first line names it: each run picks the first free
    one) is written ADDR, and its little-endian bytes in a payload (the galaxy entry, CLIENT_REDIRECT) xxxxxxxx."""
    out, address, packed = [], None, None
    for line in log:
        line = line.rstrip('\r\n')
        if address is None:
            m = re.search(r'listening on (\d+)\.(\d+)\.(\d+)\.(\d+)', line)
            if m:
                address = '.'.join(m.groups())
                packed = bytes(int(x) for x in reversed(m.groups())).hex()
        if 'listening on' in line: # the panel listener's port (127.0.0.1, the OS picks it) is each run's own
            line = re.sub(r', panel (127\.0\.0\.1):\d+', r', panel \1:PORT', line)
        if address:
            head, bar, payload = line.partition(' | ')
            if ADDRESS_CARRIERS.search(head):
                payload = _mask_bytes(payload, packed)
            line = head.replace(address, 'ADDR') + bar + payload
        if not keep_time:
            line = re.sub(r'^t=\d+ ', '', line)
        out.append(line)
    return out


def byte_ranges(a, b):
    """'bytes 64-67, 120' where hex payloads a and b differ (a longer one's tail counted as differing)."""
    n = max(len(a), len(b)) // 2
    diff = [i for i in range(n) if a[2 * i:2 * i + 2] != b[2 * i:2 * i + 2]]
    ranges, start = [], None
    for k, i in enumerate(diff):
        if start is None:
            start = i
        if k + 1 == len(diff) or diff[k + 1] != i + 1:
            ranges.append(f'{start}' if start == i else f'{start}-{i}')
            start = None
    return 'bytes ' + ', '.join(ranges)


def describe(x, y):
    if ' | ' in x and ' | ' in y:
        hx, px = x.split(' | ', 1)
        hy, py = y.split(' | ', 1)
        if hx == hy:
            return f'{hx[:120]}: {byte_ranges(px, py)}'
    return f'\n    A: {x[:200]}\n    B: {y[:200]}'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--time', action='store_true')
    ap.add_argument('--max', type=int, default=20)
    a = ap.parse_args()
    if len(a.runs) < 2:
        raise SystemExit('two runs or more')
    base = lines(a.runs[0], a.time)
    same = True
    for run in a.runs[1:]:
        other = lines(run, a.time)
        diffs = [(i, x, y) for i, (x, y) in enumerate(zip(base, other)) if x != y]
        if not diffs and len(base) == len(other):
            print(f'{run}: SAME ({len(other)} lines)')
            continue
        same = False
        print(f'{run}: DIFF, {len(diffs)} of {min(len(base), len(other))} lines'
              + ('' if len(base) == len(other) else f'; {len(base)} lines against {len(other)}'))
        for i, x, y in diffs[:a.max]:
            print(f'  line {i + 1}: {describe(x, y)}')
    return 0 if same else 1


if __name__ == '__main__':
    sys.exit(main())
