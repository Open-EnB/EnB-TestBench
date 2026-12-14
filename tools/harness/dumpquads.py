"""Lists the camera-space point-group quads of d3d8shot draw dumps: each quad's size and colour (2026-12-14, _play3's tint).

    python tools/harness/dumpquads.py DIR... [--min SIZE] [--all]

A DIR is a run or shot folder holding draws_NNNNN.bin (D3D8SHOT_DUMP; an e2e 'shot dump_NAME' step). WW3D's point
groups (ParticleBufferClass -> PointGroupClass, QUADS mode) draw with the dynamic FVF XYZ | NORMAL | DIFFUSE | TEX2
(0x252, stride 44), world and view identity, 4 vertices a point: the point plus or minus its size in camera x and y.
For each such draw: the draw number, the quads' count, texture 0's size, the blend, then per quad its half size (from
vertex 0 and 2) and its first vertex's ARGB. A draw is printed when a quad's size is SIZE (default 1e6) or more,
or with --all. The last line per folder counts the oversized quads: a quad of 1e21 covers the screen
(the tint of play3_s2_p120).
"""
import argparse
import glob
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drawdump as D  # noqa: E402

FVF_DYNAMIC = 0x252


def quads(r):
    """(half size, ARGB) per quad of a 0x252 quad draw, or None when the draw isn't one."""
    if r['fvf'] != FVF_DYNAMIC or r['stride'] != 44 or r['count'] % 4 or r['prims'] * 2 != r['count']:
        return None
    out = []
    for q in range(r['count'] // 4):
        a = struct.unpack_from('<3f', r['verts'], 4 * q * 44)
        c = struct.unpack_from('<3f', r['verts'], (4 * q + 2) * 44)
        argb = struct.unpack_from('<I', r['verts'], 4 * q * 44 + 24)[0]
        out.append((abs(c[0] - a[0]) / 2, argb))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('dirs', nargs='+')
    ap.add_argument('--min', type=float, default=1e6)
    ap.add_argument('--all', action='store_true')
    a = ap.parse_args(argv)
    for d in a.dirs:
        files = sorted(glob.glob(os.path.join(d, 'draws_*.bin')))
        if not files:
            print(f'{d}: no draws_*.bin')
            continue
        big = 0
        for r in D.read(files[0]):
            qs = quads(r)
            if not qs:
                continue
            n = sum(1 for s, _ in qs if s >= a.min)
            big += n
            if n or a.all:
                t0 = r['tex'][0]
                print(f"{os.path.basename(d)} #{r['n']} quads {len(qs)} tex0 {t0[1]}x{t0[2]} blend "
                      f"{r['states'].get('SRCBLEND')}/{r['states'].get('DESTBLEND')}: "
                      + ' '.join(f'{s:.3g}:{c:08X}' for s, c in qs[:8]))
        print(f'{os.path.basename(d)}: {big} quad(s) of size {a.min:g} or more')


if __name__ == '__main__':
    main()
