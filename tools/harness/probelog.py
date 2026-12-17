"""Reads the probe lines of fpuwatch.log (D3D8SHOT_FPUWATCH_AT, fpuwatch.c): one record per hit, the memory reads,
x87 registers and stack scan as fields, every float as its bits.

    python tools/harness/probelog.py show LOG|RUN [--at ADDR] [--frames FIRST-LAST] [--field NAME ...]
        one line per hit (and per ':R' return): frame, probe address, the chosen fields (default all) as
        NAME=BITS (decimal); an x87 register as its 80 bits and its exact value
    python tools/harness/probelog.py fields LOG|RUN [--at ADDR]
        the fields each probe logged, and how many hits (a ':C' probe: frames and their summed hits)

RUN: a run folder (its fpuwatch.log is found below it). A probe line is
    frame N at ADDR ecx E args A1 A2 [s1 "T"] [f2 H H H (...)] [m EXPR=BITS (D)]... [z EXPR="T"]...
    [fsw W top T [stN H80 (D)]...] cw ... thread T ... ra R [stack: A+OFF>T ...]
a return line
    frame N ret ADDR eax E edx D [fsw W top T [stN ...]] cw ... thread T ra R
and a ':C' probe's line per frame (kind 'count')
    frame N count C at ADDR [first m EXPR=V last m EXPR=V] callers H
(unit tests: tools/harness/test_probelog.py).
"""
import argparse
import os
import re
import struct
import sys
from fractions import Fraction

HEAD = re.compile(r'^frame (\d+) (at|ret) ([0-9A-F]{8}) ')
# ':C': 'frame N count C at ADDR [first m EXPR=V last m EXPR=V] callers H'
COUNT = re.compile(r'^frame (\d+) count (\d+) at ([0-9A-F]{8})(?: first m (\S+?)=([0-9a-f]{8}) last m \S+?=([0-9a-f]{8}))? callers ([0-9a-f]{8})')
MEM = re.compile(r' m (\S+?)=([0-9a-f]{8}|unreadable)(?: \(([^)]*)\))?')
STR = re.compile(r' z (\S+?)="([^"]*)"')
ST = re.compile(r' (st\d) ([0-9a-f]{20}) \(([^)]*)\)')
REG = re.compile(r' (ecx|eax|edx) ([0-9A-F]{8})')
ARGS = re.compile(r' args ([0-9a-f]{8}) ([0-9a-f]{8})')
FSW = re.compile(r' fsw ([0-9A-F]{4}) top (\d)')
CW = re.compile(r' cw ([0-9A-F]{4}) ')
RA = re.compile(r' ra ([0-9A-F]{8}|-)')
STACK = re.compile(r' stack:((?: [0-9A-F]{8}\+[0-9A-F]+>(?:[0-9A-F]{8}|\?))*)\s*$')


def f32(bits):
    """The float a binary32's bits (8 hex digits) hold."""
    return struct.unpack('<f', struct.pack('<I', int(bits, 16)))[0]


def ext80(bits):
    """The exact value of an x87 80-bit register written as 20 hex digits (sign and exponent first) as a Fraction,
    or a string for the special ones ('inf', '-inf', 'nan')."""
    v = int(bits, 16)
    sign = -1 if v >> 79 else 1
    exp = (v >> 64) & 0x7FFF
    mant = v & ((1 << 64) - 1)
    if exp == 0x7FFF:
        return ('-inf' if sign < 0 else 'inf') if mant & ((1 << 63) - 1) == 0 else 'nan'
    if exp == 0:
        exp = 1             # denormal: no integer bit, the smallest exponent
    return sign * Fraction(mant) * Fraction(2) ** (exp - 16383 - 63)


def ext80_to_f32_bits(bits):
    """The binary32 bits an fstp dword of this 80-bit register stores (round to nearest even)."""
    x = ext80(bits)
    if isinstance(x, str):
        return {'inf': '7f800000', '-inf': 'ff800000'}.get(x, '7fc00000')
    return '%08x' % struct.unpack('<I', struct.pack('<f', _round_f32(x)))[0]


def _round_f32(x):
    """x (a Fraction) rounded to the nearest binary32 (ties to even), as a Python float. Normal range only."""
    if x == 0:
        return 0.0
    sign = -1 if x < 0 else 1
    a = abs(x)
    e = a.numerator.bit_length() - a.denominator.bit_length()
    if Fraction(2) ** e > a:
        e -= 1
    scaled = a / Fraction(2) ** (e - 23)        # in [2^23, 2^24)
    n, rem = divmod(scaled.numerator, scaled.denominator)
    half = Fraction(rem, scaled.denominator)
    if half > Fraction(1, 2) or (half == Fraction(1, 2) and n % 2):
        n += 1
    return sign * float(Fraction(n) * Fraction(2) ** (e - 23))


def parse_line(line):
    """A dict for a probe, return or ':C' line of fpuwatch.log, else None. Keys: frame, kind ('at' / 'ret' /
    'count'), addr, ecx / eax / edx, args, mem {EXPR: bits or None}, str {EXPR: text}, st {stN: 80-bit hex}, fsw, top,
    cw, ra, stack [(addr, off, target or None)]. A 'count' record (a ':C' probe's line for one frame) has frame,
    kind, addr, count (hits that frame), callers (the FNV-1a hex of the hits' return words), line, mem / str / st
    empty and stack [], and when the probe has a ':M': expr (its text), first and last (its bits at the frame's first
    and last hit)."""
    line = line.rstrip('\r\n')
    c = COUNT.match(line)
    if c:
        rec = {'frame': int(c.group(1)), 'kind': 'count', 'count': int(c.group(2)), 'addr': int(c.group(3), 16),
               'callers': c.group(7), 'line': line, 'mem': {}, 'str': {}, 'st': {}, 'stack': []}
        if c.group(4):
            rec['first'], rec['last'], rec['expr'] = c.group(5), c.group(6), c.group(4)
        return rec
    m = HEAD.match(line)
    if not m:
        return None
    rec = {'frame': int(m.group(1)), 'kind': m.group(2), 'addr': int(m.group(3), 16), 'line': line}
    stack = STACK.search(line)
    body = line[:stack.start()] if stack else line
    for name, v in REG.findall(body):
        rec[name] = int(v, 16)
    a = ARGS.search(body)
    if a:
        rec['args'] = (int(a.group(1), 16), int(a.group(2), 16))
    rec['mem'] = {e: (None if v == 'unreadable' else v) for e, v, _ in MEM.findall(body)}
    rec['str'] = dict(STR.findall(body))
    rec['st'] = {n: h for n, h, _ in ST.findall(body)}
    f = FSW.search(body)
    if f:
        rec['fsw'], rec['top'] = int(f.group(1), 16), int(f.group(2))
    c = CW.search(body)
    if c:
        rec['cw'] = int(c.group(1), 16)
    r = RA.search(body)
    if r and r.group(1) != '-':
        rec['ra'] = int(r.group(1), 16)
    rec['stack'] = []
    if stack:
        for ad, off, t in re.findall(r'([0-9A-F]{8})\+([0-9A-F]+)>([0-9A-F]{8}|\?)', stack.group(1)):
            rec['stack'].append((int(ad, 16), int(off, 16), None if t == '?' else int(t, 16)))
    return rec


def log_path(path):
    if os.path.isdir(path):
        for root, _, files in os.walk(path):
            if 'fpuwatch.log' in files:
                return os.path.join(root, 'fpuwatch.log')
        raise SystemExit(f'probelog: no fpuwatch.log under {path}')
    return path


def read(path):
    with open(log_path(path), encoding='latin1') as f:
        return [r for r in map(parse_line, f) if r]


def say(rec, fields=None):
    """'frame addr kind: name=bits (value) ...' for show."""
    out = [f"{rec['frame']} {rec['kind']} {rec['addr']:08X}"]
    if rec['kind'] == 'count':
        if not fields or 'count' in fields:
            out.append(f"count={rec['count']}")
        if 'expr' in rec and (not fields or rec['expr'] in fields):
            out.append(f"{rec['expr']} first={rec['first']} last={rec['last']}")
        if not fields or 'callers' in fields:
            out.append(f"callers={rec['callers']}")
        return ' '.join(out)
    for k in ('ecx', 'eax', 'edx'):
        if k in rec and (not fields or k in fields):
            out.append(f'{k}={rec[k]:08X}')
    for e, v in rec['mem'].items():
        if fields and e not in fields:
            continue
        out.append(f'{e}=unreadable' if v is None else f'{e}={v} ({f32(v):.9g})')
    for e, v in rec['str'].items():
        if not fields or e in fields:
            out.append(f'{e}="{v}"')
    for n, h in rec['st'].items():
        if fields and n not in fields:
            continue
        x = ext80(h)
        out.append(f'{n}={h} ({x if isinstance(x, str) else "%.17g" % float(x)}, as float {ext80_to_f32_bits(h)})')
    return ' '.join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('show')
    s.add_argument('log')
    s.add_argument('--at', help='only this probe address (hex)')
    s.add_argument('--frames', help='FIRST-LAST')
    s.add_argument('--field', action='append', help='only these fields (repeatable: a :M / :Z text, stN, ecx)')
    f = sub.add_parser('fields')
    f.add_argument('log')
    f.add_argument('--at')
    a = ap.parse_args(argv)
    recs = read(a.log)
    if a.at:
        recs = [r for r in recs if r['addr'] == int(a.at, 16)]
    if a.cmd == 'fields':
        seen = {}
        for r in recs:
            d = seen.setdefault((r['addr'], r['kind']), [0, [], 0])
            d[0] += 1
            if r['kind'] == 'count':
                d[2] += r['count']
                keys = ['count'] + ([r['expr']] if 'expr' in r else []) + ['callers']
            else:
                keys = list(r['mem']) + list(r['str']) + list(r['st'])
            for k in keys:
                if k not in d[1]:
                    d[1].append(k)
        for (addr, kind), (n, ks, hits) in sorted(seen.items()):
            if kind == 'count':
                print(f'{addr:08X} count: {n} frame(s), {hits} hit(s); {" ".join(ks)}')
            else:
                print(f'{addr:08X} {kind}: {n} hit(s); {" ".join(ks)}')
        return 0
    lo, hi = 0, 1 << 32
    if a.frames:
        lo, _, hi = a.frames.partition('-')
        lo, hi = int(lo), int(hi or lo)
    for r in recs:
        if lo <= r['frame'] <= hi:
            print(say(r, set(a.field) if a.field else None))
    return 0


if __name__ == '__main__':
    sys.exit(main())
