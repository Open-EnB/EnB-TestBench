"""groundb30_make.py: calculate groundb30.json, the results the ground texture of sector 2409 can have (B-30).

    python tools/harness/groundb30_make.py --land LAND2409.ini --heights RIVER4.PGM --colour lm01.tga \\
        --client x64|x86 TABLE.pld TEXTURE.rgba [--client ...] --revision COMMIT [--write]

The client reads heights[Count], one 16-bit number behind the height map that nothing writes, when it works out the
horizon table of river4 itself. This goes through all 65,536 values of it, with every other input unchanged. TABLE and
TEXTURE (512 x 512 RGBA8, the rows as hashed) are one run's own table and ground texture. They and the game's files
stay on the PC: the list holds sums of them and results, never their bytes. Without --write it says whether the list in
the repository is the calculated one. Needs numpy; the calculation follows the client's LandClass source, in its order
and roundings (binary32, or double precision where a 32-bit client keeps it).

What is taken from the run and what is calculated: the sun's share of a texel's light comes from the west horizon, which
does not depend on the value. It is read from the other texels with the same normal, and has to be ONE number for all of
them. Every other byte of the table and
the texture is the run's. The six cells' tables and texels are calculated; the run's own six have to come back for one value."""
import argparse
import hashlib
import json
import math
import os
import re
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import groundb30  # noqa: E402

f = np.float32
SKY = (121, 90, 41)         # the sky light's colour, read from the texture: client_list() refuses a wrong one
BYTE = struct.unpack('<f', bytes.fromhex('8080803b'))[0]     # the client's 1/255, rounded down
LIT = 35500                 # below this west angle a cell has the whole sun
DX = [f(v) for v in (.70710677, .29289323, -.29289323, -.70710677, -.70710677, -.29289323, .29289323, .70710677)]
DY = [f(v) for v in (.29289323, .70710677, .70710677, .29289323, -.29289323, -.70710677, -.70710677, -.29289323)]
STRETCH = (f(1.0823922), f(2.613126), f(2.613126), f(1.0823922))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pgm(raw):
    """(side, heights as a list of rows' numbers) of a square PGM."""
    head, p = [], 0
    while len(head) < 4:
        while raw[p:p + 1].isspace():
            p += 1
        if raw[p:p + 1] == b'#':
            p = raw.index(b'\n', p)
            continue
        q = p
        while not raw[q:q + 1].isspace():
            q += 1
        head.append(raw[p:q])
        p = q
    side = int(head[1])
    if head[0] == b'P2':
        v = np.array(re.sub(rb'#[^\n]*', b'', raw[p:]).split()[:side * side], dtype=np.int64)
    else:
        v = np.frombuffer(raw, '>u2' if int(head[3]) > 255 else 'u1', side * side, p + 1).astype(np.int64)
    return side, v.reshape(side, side)


def ini_of(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r'\s*(\w+)\s*=\s*([^;\r\n]*)', line)
        if m:
            out.setdefault(m[1].upper(), m[2].strip())
    return out


def slope8(s):
    return 0x7F if s >= 248 else 0 if s <= .00390625 else ((groundb30.bits(float(s)) >> 19) - 0x770) & 255


class Land:
    """The height map and what the client makes of it near the six cells."""

    def __init__(self, ini, raw):
        self.side, h = pgm(raw)
        if ini.get('FLIP_PGM', '0').lower() in ('1', 'true', 'yes'):
            h = h[::-1].copy()
        self.h, self.last, self.top = h.reshape(-1).tolist(), self.side - 1, int(h.max())
        ratio = f(f(float(ini['VSCALE']) / self.top) / f(float(ini['HSCALE']) / self.side))
        self.scale = f(ratio + ratio)
        self.steps = min(self.side, 128) * 2
        self.rec = [f(1) / f(i + 1) for i in range(1024)]
        self.heights = []                       # slope code -> 8 directions' share of the sky
        for i in range(256):
            slope = struct.unpack('<f', struct.pack('<I', ((i + 0x770) << 19 | 0x7FFFF)))[0]
            a = f(float(f(math.pi / 2)) - math.atan(slope))
            s = f(math.sin(float(a)))
            area = f((float(a) - math.sin(float(f(a + a))) * .5) * float(f(1 / (2 * math.pi))))
            self.heights.append([(area * DX[d], area * DY[d], s * s * f(.125)) for d in range(8)])

    def rows(self, y):
        return y * self.side, ((y + 1) & self.last) * self.side

    def total(self, y, x):
        r0, r1 = self.rows(y)
        j = (x + 1) & self.last
        return self.h[r1 + j] + self.h[r0 + j] + self.h[r1 + x] + self.h[r0 + x]

    def east(self, y, x, behind, single=False):
        """The 16-bit slope to the east; BEHIND is heights[Count]. SINGLE: every product in binary32 (x64), else in double
        precision (the 32-bit clients). The first step, the only one that reads BEHIND, is one product: the same in both."""
        r0, r1 = self.rows(y)
        n = self.side * self.side
        c, sc = self.total(y, x) * .25, float(self.scale)
        rise, best, d, k, x = (self.top - c) * sc, .05, 1., 1, x + 1
        while k < self.steps and d * best < rise:
            a, b = (behind if i == n else self.h[i] for i in (x + r1, x + r0))
            rise_here = f((a + b) * .5 - c)
            best = max(best, float(f(rise_here * self.rec[k - 1]) * self.scale) if single
                       else float(rise_here) * float(self.rec[k - 1]) * sc)
            x, d, k = (x + 1) & self.last, d + 2, k + 2
        return groundb30.slope16(best)

    def west(self, y, x):
        r0, r1 = self.rows(y)
        c = f(self.total(y, x) * .25)
        rise, best, d, k = (f(self.top) - c) * self.scale, f(.05), f(1), 1
        while k < self.steps and d * best < rise:
            best = max(best, (f((self.h[x + r1] + self.h[x + r0]) * .5) - c) * self.rec[k - 1] * self.scale)
            d, x, k = d + f(2), (x - 1) & self.last, k + 2
        return groundb30.slope16(float(best))

    def column(self, y, x, down):
        """Three 8-bit slopes along the column: diagonal left, straight, diagonal right."""
        r0, r1 = self.rows(y)
        h, m, j, n = self.h, self.last, (x + 1) & self.last, self.side * self.side - 1
        c, best, left, right, o = f(self.total(y, x) * .25), [f(.05)] * 3, x, j, r0 if down else r1
        diagonal = self.scale * f(.7071068)
        for k in range(12):
            row = (f(h[(left & m) + o]), f((h[o + j] + h[x + o]) * .5), f(h[(right & m) + o]))
            for i, (v, by) in enumerate(zip(row, (diagonal, self.scale, diagonal))):
                best[i] = max(best[i], (v - c) * by * self.rec[2 * k])
            left, right, o = left - 1, right + 1, (o + (-self.side if down else self.side)) & n
        return [slope8(v) for v in best]

    def around(self, cells):
        """The eight 8-bit horizons of a vertex between CELLS; [1], the east one, is filled in per value."""
        down, up = ([self.column(y, x, way) for y, x in cells] for way in (True, False))

        def mean(rows, i):
            return sum(r[i] for r in rows) // len(cells)
        return [sum(self.west(y, x) for y, x in cells) // len(cells) >> 8, None, mean(down, 1), mean(up, 1),
                mean(down, 0), mean(up, 2), mean(up, 0), mean(down, 2)]

    def sky(self, horizon, n, colour):
        """The table's three light bytes of a vertex with the normal N and the ground's COLOUR."""
        d = [horizon[i] for i in (1, 5, 3, 6, 0, 4, 2, 7)]
        for i in range(4):
            x, y = DX[i + 2], DY[i + 2]
            v = x * n[1] - y * n[0]
            j = i + 4 if v <= 0 else i
            d[j] = max(d[j], slope8(abs(v) / (abs(n[2] * y) * STRETCH[i])))
        s = [f(0)] * 3
        for i in range(8):
            s = [a + b for a, b in zip(s, self.heights[d[i]][i])]
        sky = s[1] * n[1]
        sky += s[2] * n[2]
        sky += s[0] * n[0]
        out = []
        for c in colour:
            r = max(sky / (f(1) - (f(1) - sky) * c), f(.00195314))
            out.append(((groundb30.bits(float(r + f(32768))) & 255) - 1) & 255)
        return out


def east_of(land):
    """groundb30's few numbers for the two east slopes, proven equal to the walk along the row for every value."""
    m, n = land.last, land.side * land.side
    out = {'scale': float(land.scale)}
    for name, cell, others in (('corner', (m, m), [(0, 0), (0, m), (m, 0)]), ('seam', (m - 1, m), [(m - 1, 0)])):
        r0, r1 = land.rows(cell[0])
        beside = next(land.h[i] for i in (r0 + m + 1, r1 + m + 1) if i != n)
        rest, x = .05, 1
        c = land.total(*cell) * .25
        for k in range(3, land.steps, 2):
            rest = max(rest, ((land.h[x + r1] + land.h[x + r0]) * .5 - c) * float(land.rec[k - 1]) * float(land.scale))
            x = (x + 1) & m
        fixed = [land.east(*o, 0) for o in others]
        if fixed != [land.east(*o, 0, True) for o in others]:
            raise SystemExit(f'{name}: the slopes beside it depend on the client\'s precision')
        out[name] = {'others': fixed, 'beside': beside, 'centre': c, 'rest': rest}
    for g in range(65536):
        for single in (False, True):
            want = [(sum(out['corner']['others']) + land.east(m, m, g, single)) >> 2,
                    (out['seam']['others'][0] + land.east(m - 1, m, g, single)) >> 1]
            if list(groundb30.slopes(out, g)) != want:
                raise SystemExit(f'heights[Count] {g}: the short form gives {groundb30.slopes(out, g)}, the walk {want}')
    return out


def fnv(texture, changes):
    """FNV-1a 64 of the texture for each of CHANGES ({byte offset: value}), in one pass."""
    at = {}
    for j, change in enumerate(changes):
        for i, v in change.items():
            at.setdefault(i, np.zeros(len(changes), 'u8'))[j] = v
    h, prime = np.full(len(changes), 0xcbf29ce484222325, 'u8'), np.uint64(0x100000001b3)
    number = [np.uint64(v) for v in range(256)]
    for i, v in enumerate(texture):
        h ^= at[i] if i in at else number[v]
        h *= prime
    return ['%016x' % int(v) for v in h]


def client_list(name, land, east, colour, table_raw, texture):
    """(lights, the client's entry) from one run's table and texture."""
    side, m = land.side, land.last
    t = groundb30.table_of(table_raw)
    index = np.frombuffer(t['normal_index_1E4'], 'u1').astype(int)
    west = np.frombuffer(t['table_1E8'], '<u2').astype(int)
    rgb = np.stack([np.frombuffer(t[k], 'u1').astype(int) for k in groundb30.LIGHTS], 1)
    normals = np.frombuffer(t['normals_1FC'], '<f4').reshape(256, 3)
    ground = colour.reshape(-1, 3)[:, ::-1].astype(int)         # R, G, B
    texels = np.frombuffer(texture, 'u1').reshape(-1, 4).astype(int)
    corners = [(0, 0), (0, m), (m, 0), (m, m)]
    around = {'corner': land.around(corners), 'seam': land.around([(m - 1, 0), (m - 1, m)])}
    six = [groundb30.index_of(c, side) for c, _ in groundb30.CELLS]
    if (west[six] >= LIT).any():
        raise SystemExit('one of the six cells is not in the full sun: its light cannot be read from other cells')
    base, sun = rgb * SKY >> 8, {}
    for n in set(index[six].tolist()):
        like = np.setdiff1d(np.where((index == n) & (west < LIT))[0], six)
        found = []
        for c in range(3):
            light = np.minimum(base[like, c] + np.arange(256)[:, None], 255) * ground[like, c] >> 8
            fits = np.where((light == texels[like, c]).all(1))[0]
            if not len(like) or not len(fits):
                raise SystemExit(f'normal {n}: no one light fits its {len(like)} other cells')
            found.append(fits.tolist())
        sun[n] = found

    def lights(g):
        s = dict(zip(('corner', 'seam'), groundb30.slopes(east, g)))
        out = []
        for i, (_, kind) in zip(six, groundb30.CELLS):
            horizon = list(around[kind])
            horizon[1] = s[kind] >> 8
            col = [f(int(v)) * f(BYTE) for v in ground[i]]
            out.append(land.sky(horizon, normals[index[i]], col))
        return out

    def change(rows):
        out = {}
        for i, row in zip(six, rows):
            for c in range(3):
                v = {int(min((row[c] * SKY[c] >> 8) + s, 255) * ground[i, c] >> 8) for s in sun[index[i]][c]}
                if len(v) != 1:
                    raise SystemExit(f'cell {i}: more than one texel fits')
                out[i * 4 + c] = v.pop()
        return out

    seen, ranges = {}, []                       # the light depends on the slopes' high bytes only
    for g in range(65536):
        key = tuple(s >> 8 for s in groundb30.slopes(east, g))
        if key not in seen:
            seen[key] = lights(g)
        if not ranges or ranges[-1][1] != seen[key]:
            ranges.append([g, seen[key]])
    changes = [change(rows) for _, rows in ranges]
    hashes = fnv(texture, changes)
    out = []
    for (g, _), h in zip(ranges, hashes):
        if not out or out[-1][1] != h:
            out.append([g, h])
    if len({h for _, h in out}) != len(out):
        raise SystemExit('one hash has two ranges of values')
    entry = {'single_product': name == 'x64', 'hashes': out, 'table_rest_sha256': groundb30.rest_sha256(t)}
    sums = {'table': sha(table_raw), 'texture': sha(texture)}
    own, = fnv(texture, [{}])
    if own not in hashes:
        raise SystemExit(f'the texture given ({own}) is none of the calculated ones')
    why = groundb30.table_problem({'east': east, 'lights': ranges, 'clients': {'x': entry}}, 'x', own, table_raw)
    if why:
        raise SystemExit(f'the table given does not fit its texture: {why}')
    return ranges, entry, sums


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    for name in ('land', 'heights', 'colour', 'revision'):
        ap.add_argument('--' + name, required=True)
    ap.add_argument('--client', nargs=3, action='append', required=True, metavar=('NAME', 'TABLE', 'TEXTURE'))
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)

    def read(p):
        with open(p, 'rb') as fh:
            return fh.read()
    raw = {k: read(getattr(a, k)) for k in ('land', 'heights', 'colour')}
    land = Land(ini_of(raw['land'].decode('latin-1')), raw['heights'])
    if land.side != groundb30.SIDE:
        raise SystemExit(f'{land.side} cells a side, not {groundb30.SIDE}')
    tga = raw['colour']
    if tga[2] != 2 or struct.unpack_from('<HH', tga, 12) != (land.side, land.side) or tga[16] != 24:
        raise SystemExit('the colour map is not an uncompressed 24-bit TGA of the map\'s size')
    colour = np.frombuffer(tga, 'u1', land.side ** 2 * 3, 18 + tga[0]).reshape(land.side, land.side, 3)
    out = {'about': 'B-30: calculated by groundb30_make.py; do not edit by hand', 'client_revision': a.revision,
           'inputs_sha256': {k: sha(v) for k, v in raw.items()}, 'east': east_of(land), 'lights': None, 'clients': {}}
    for name, table, texture in a.client:
        lights, entry, sums = client_list(name, land, out['east'], colour, read(table), read(texture))
        if out['lights'] not in (None, lights):
            raise SystemExit(f'{name}: other light values than the first client')
        out['lights'], out['clients'][name] = lights, entry
        out['inputs_sha256'].update({f'{name} {k}': v for k, v in sums.items()})
        print(f'{name}: {len(entry["hashes"])} hashes, {len(lights)} light rows')
    if a.write:
        rows = json.dumps(out, indent=1)
        rows = re.sub(r'\[[^\[\]{}]*\]', lambda m: ' '.join(m[0].split()), rows)        # innermost lists on one line
        with open(groundb30.LIST, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(rows + '\n')
        return 0
    same = json.loads(json.dumps(out)) == groundb30.read_list()
    print('the list in the repository is the calculated one' if same else 'DIFFERENT from the list in the repository')
    return 0 if same else 1


if __name__ == '__main__':
    sys.exit(main())
