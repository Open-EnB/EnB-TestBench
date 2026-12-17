"""Name a drawn texture: the .dds file whose mip level has the content hash the d3d8 proxy logged.

    python tools/harness/texname.py HASH[:WxH[:FORMAT]] ... [--trace RUN|FILE] [--data DIR] [--all-sizes]

The proxy hashes level 0 of each texture it logs (d3d8shot.c Hash_Texture: FNV-1a 64 over the rows, pitch padding
left out, X8R8G8B8's X byte and X1R5G5B5 / X4R4G4B4's X bits zeroed): the draw trace's `T ID HASH W H FORMAT LEVELS`
lines and the draw log's `tex0.hash`. This tool hashes every mip level of every .dds under DIR (default machine.py
client_data's Data: loose files and the entries of its MIX1 mix files) the same way and prints the files whose level
matches. A level is hashed only when its size (and its D3D format, when given; DXT2 and DXT3 alike, DXT4 and DXT5
alike: the same block layout; a DXT1 file's level is also hashed as the DXT2 texture the client makes of it, an
opaque alpha block before each colour block) is one asked for, so give WxH: a HASH
alone is looked up in --trace's T lines (a run folder's drawtrace.txt, or the file), a 16-digit HASH or a prefix of
one; without a size, --all-sizes hashes every level (slow). Level N > 0 matching means the texture was created
without the file's top N levels. Matches are cached in .work/texture-names.json.
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from audiolog import _mix_entries  # noqa: E402

NAMES = os.path.join(HERE, '..', '..', '.work', 'texture-names.json')

FOURCC = {b'DXT1': 0x31545844, b'DXT2': 0x32545844, b'DXT3': 0x33545844, b'DXT4': 0x34545844, b'DXT5': 0x35545844}
BLOCK = {0x31545844: 8, 0x32545844: 16, 0x33545844: 16, 0x34545844: 16, 0x35545844: 16}
# (bits, r, g, b, a masks) -> D3DFORMAT
MASKS = {
    (32, 0xff0000, 0xff00, 0xff, 0xff000000): 21, (32, 0xff0000, 0xff00, 0xff, 0): 22,
    (24, 0xff0000, 0xff00, 0xff, 0): 20, (16, 0xf800, 0x7e0, 0x1f, 0): 23,
    (16, 0x7c00, 0x3e0, 0x1f, 0): 24, (16, 0x7c00, 0x3e0, 0x1f, 0x8000): 25,
    (16, 0xf00, 0xf0, 0xf, 0xf000): 26, (16, 0xf00, 0xf0, 0xf, 0): 30, (8, 0, 0, 0, 0xff): 28,
}
BPP = {21: 4, 22: 4, 20: 3, 23: 2, 24: 2, 25: 2, 26: 2, 30: 2, 28: 1}


def fnv64_level(data, fmt):
    """Hash_Texture's FNV-1a 64 of one level's packed rows."""
    if fmt == 22:
        data = bytes(c if (i & 3) != 3 else 0 for i, c in enumerate(data))
    elif fmt in (24, 30):
        m = 0x7F if fmt == 24 else 0x0F
        data = bytes(c & m if (i & 1) else c for i, c in enumerate(data))
    x = 0xcbf29ce484222325
    for b in data:
        x = ((x ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return f'{x:016x}'


def dds_levels(blob):
    """[(level, width, height, format, offset, size)] of a .dds file's main surface; [] if not one we read."""
    if len(blob) < 128 or blob[:4] != b'DDS ':
        return []
    h, w = struct.unpack_from('<II', blob, 12)
    mips = struct.unpack_from('<I', blob, 28)[0] or 1
    pf_flags, fourcc, bits, rm, gm, bm, am = struct.unpack_from('<I4sIIIII', blob, 80)
    if pf_flags & 4:
        fmt = FOURCC.get(fourcc)
        if fmt is None:
            return []
    else:
        if not pf_flags & 1:
            am = 0
        fmt = MASKS.get((bits, rm, gm, bm, am))
        if fmt is None:
            return []
    out, off = [], 128
    for lv in range(mips):
        lw, lh = max(1, w >> lv), max(1, h >> lv)
        if fmt in BLOCK:
            size = ((lw + 3) // 4) * ((lh + 3) // 4) * BLOCK[fmt]
        else:
            size = lw * lh * BPP[fmt]
        if off + size > len(blob):
            break
        out.append((lv, lw, lh, fmt, off, size))
        off += size
    return out


def dds_files(data_dir):
    """Yield (name, reader) for every .dds under data_dir, loose or in a MIX1 mix; reader() gives the bytes."""
    for top, _, files in os.walk(data_dir):
        for fn in sorted(files):
            p = os.path.join(top, fn)
            low = fn.lower()
            if low.endswith('.dds'):
                yield os.path.relpath(p, data_dir).replace('\\', '/'), (lambda p=p: open(p, 'rb').read())
            elif low.endswith('.mix'):
                try:
                    ents = _mix_entries(p)
                except (OSError, struct.error, IndexError):
                    continue
                for nm, off, sz in ents:
                    if nm.lower().endswith('.dds'):
                        def rd(p=p, off=off, sz=sz):
                            with open(p, 'rb') as f:
                                f.seek(off)
                                return f.read(sz)
                        yield f'{os.path.basename(p)}:{nm}', rd


def fmt_class(fmt):
    """Formats whose level bytes are laid out alike: a DXT2 texture can hold a DXT3 file's blocks (DXT4 / DXT5 too)."""
    return {0x32545844: 0x33545844, 0x34545844: 0x35545844}.get(fmt, fmt)


def dxt1_as_dxt2(level, punch):
    """A DXT1 level as the DXT2 blocks the client creates from it (an explicit 4-bit alpha block before each colour
    block): every alpha 15, or with punch, 0 where a 3-colour block (c0 <= c1) uses index 3, its transparent one."""
    out = bytearray()
    for i in range(0, len(level), 8):
        blk = level[i:i + 8]
        c0, c1, idx = struct.unpack('<HHI', blk)
        if not punch or c0 > c1:
            out += b'\xff' * 8
        else:
            a = bytearray(8)
            for px in range(16):
                if (idx >> (2 * px)) & 3 != 3:
                    a[px // 2] |= 15 << (4 * (px & 1))
            out += a
        out += blk
    return bytes(out)


def level_hashes(blob, off, size, fmt, want_fmts):
    """[(hash, as_format)] of one level: as stored, and a DXT1 level also as DXT2 when DXT2 is wanted."""
    lvl = blob[off:off + size]
    out = [(fnv64_level(lvl, fmt), fmt)]
    if fmt == 0x31545844 and (not want_fmts or 0x33545844 in want_fmts):
        for punch in (False, True):
            out.append((fnv64_level(dxt1_as_dxt2(lvl, punch), 0x32545844), 0x32545844))
    return out


def find(wanted, data_dir, all_sizes=False):
    """{hash: [(name, level, 'WxH', format)]} for wanted {hash: (w, h, fmt) or None}."""
    sizes = {(v[0], v[1]) for v in wanted.values() if v}
    fmts = {fmt_class(v[2]) for v in wanted.values() if v and v[2]}
    found = {}
    for name, rd in dds_files(data_dir):
        blob = rd()
        for lv, w, h, fmt, off, size in dds_levels(blob):
            if not all_sizes and (w, h) not in sizes:
                continue
            for k, as_fmt in level_hashes(blob, off, size, fmt, fmts):
                if k in wanted and (all_sizes or not fmts or fmt_class(as_fmt) in fmts):
                    hit = (name, lv, f'{w}x{h}', fmt)
                    if hit not in found.get(k, []):
                        found.setdefault(k, []).append(hit)
    return found


def trace_textures(path):
    """{hash: (w, h, fmt)} from a draw trace's T lines (a run folder or the file)."""
    if os.path.isdir(path):
        path = os.path.join(path, 'drawtrace.txt')
    out = {}
    with open(path, encoding='latin1') as f:
        for line in f:
            if line.startswith('T '):
                p = line.split()
                if len(p) >= 6 and p[2] != '-':
                    out[p[2]] = (int(p[3]), int(p[4]), int(p[5]))
    return out


def parse_wanted(args, trace):
    wanted = {}
    known = trace_textures(trace) if trace else {}
    for a in args:
        p = a.split(':')
        h = p[0].lower()
        if len(p) > 1:
            w, hh = (int(x) for x in p[1].lower().split('x'))
            wanted[h] = (w, hh, int(p[2]) if len(p) > 2 else 0)
            continue
        hits = [k for k in known if k.startswith(h)]
        if len(hits) == 1:
            wanted[hits[0]] = known[hits[0]]
        elif len(hits) > 1:
            raise SystemExit(f'texname: {h} is a prefix of {len(hits)} hashes in the trace: {", ".join(hits)}')
        elif len(h) == 16:
            wanted[h] = None
        else:
            raise SystemExit(f'texname: {h} is not in the trace (give 16 digits, or HASH:WxH)')
    return wanted


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('hashes', nargs='+')
    ap.add_argument('--trace')
    ap.add_argument('--data')
    ap.add_argument('--all-sizes', action='store_true')
    a = ap.parse_args(argv)
    wanted = parse_wanted(a.hashes, a.trace)
    if not a.all_sizes and any(v is None for v in wanted.values()):
        raise SystemExit('texname: a hash without a size needs WxH, --trace or --all-sizes')
    data = a.data
    if not data:
        import machine
        data = os.path.join(machine.get('client_data'), 'Data')
    try:
        cache = json.load(open(NAMES, encoding='utf-8'))
    except (OSError, ValueError):
        cache = {}
    left = {k: v for k, v in wanted.items() if k not in cache}
    if left:
        for k, v in find(left, data, a.all_sizes).items():
            cache[k] = v
        os.makedirs(os.path.dirname(NAMES), exist_ok=True)
        with open(NAMES, 'w', encoding='utf-8') as f:
            json.dump(cache, f, indent=0, sort_keys=True)
    for k, v in wanted.items():
        size = f' {v[0]}x{v[1]} format {v[2]}' if v else ''
        hits = cache.get(k)
        if not hits:
            print(f'{k}{size}: no .dds level matches')
        for name, lv, wh, fmt in hits or []:
            print(f'{k}{size}: {name} level {lv} ({wh}, format {fmt})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
