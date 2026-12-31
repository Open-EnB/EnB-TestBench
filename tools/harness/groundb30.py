"""groundb30.py: the one ground texture that is compared against a calculated list (B-30). No tolerance, no field left out.

When the client works out the horizon table of river4 (sector 2409) itself, it reads one 16-bit number behind the height
map, heights[Count], that nothing ever writes. The original does the same. The number reaches six cells of the table and
their six texels in the ground texture. groundb30.json holds the texture's hash for each of the 65,536 values, with
every other input unchanged, for each client (groundb30_make.py calculates it).

settle() is asked only about two logs that differ. It passes them if the hash of that one texture is their ONLY difference
and both hashes are in the same client's list. A run's own table, where it was kept, must fit too: every byte outside
the six cells as in the run the client's list was made from, and the six as they are for ONE value, which must also be a value that gives
the logged hash. What passes is always named (baseline.LISTED)."""
import copy
import functools
import glob
import hashlib
import json
import math
import os
import struct

import baseline
import pldcheck
import semdraw

LIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'groundb30.json')
SCENARIO, SHOT = 'sp_land_pld_all', 'surface_2409'
SIDE = 512
TEXTURE = {'w': SIDE, 'h': SIDE, 'form': 'rgba8', 'src': None}
CELLS = [((0, 0), 'corner'), ((511, 0), 'corner'), ((0, 510), 'seam'), ((511, 510), 'seam'), ((0, 511), 'corner'),
         ((511, 511), 'corner')]                # (x, y): the cells that take their east slope from heights[Count]
EAST, LIGHTS = 'table_1EC', ('table_1F0', 'table_1F4', 'table_1F8')
TABLE = '**/river4.pld'


def index_of(cell, side=SIDE):
    return cell[1] * side + cell[0]


def bits(v):
    return struct.unpack('<I', struct.pack('<f', v))[0]


def slope16(s):
    """The client's 16-bit form of a slope."""
    return 0x7FFF if s >= 255.96875 else 0 if s <= .00390625 else ((bits(s) >> 11) - 0x7000) & 0xFFFF


def f32(v):
    return struct.unpack('<f', struct.pack('<f', v))[0]


def angle(slope, single):
    """The table's 16-bit angle of a 16-bit slope, at the map's edge. The client keeps the arctangent as a binary32;
    SINGLE: it rounds the product too (x64: mulss; the 32-bit clients multiply in double precision)."""
    a = f32(math.atan(struct.unpack('<f', struct.pack('<I', (slope + 0x77000) << 11 | 0x7FF))[0])) * 41720.875
    return int(f32(a) if single else a)


def slopes(east, g):
    """(corner, seam): the two east slopes for heights[Count] = G."""
    out = []
    for name in ('corner', 'seam'):
        e = east[name]
        own = slope16(max(e['rest'], ((g + e['beside']) * .5 - e['centre']) * east['scale']))
        out.append((sum(e['others']) + own) // (len(e['others']) + 1))
    return tuple(out)


@functools.lru_cache(maxsize=1)
def read_list():
    with open(LIST, encoding='utf-8') as f:
        return json.load(f)


def client_of(data, h):
    """The client whose list holds the hash, or None."""
    return next((name for name, c in data['clients'].items() if any(x == h for _, x in c['hashes'])), None)


def values_of(data, client, h):
    """(first, last) value of heights[Count] that gives the hash."""
    rows = data['clients'][client]['hashes'] + [[65536, None]]
    return next((a, b - 1) for (a, x), (b, _) in zip(rows, rows[1:]) if x == h)


def table_of(raw):
    """A river4.pld; raises pldcheck.PldError."""
    t = pldcheck.parse(raw)
    if t['count'] != SIDE * SIDE:
        raise pldcheck.PldError(f'{t["count"]} cells')
    return t


def rest_sha256(t):
    """The sum of everything in the table that heights[Count] does not reach."""
    t = {k: bytearray(v) if isinstance(v, bytes) else v for k, v in t.items()}
    for cell, _ in CELLS:
        i = index_of(cell)
        t[EAST][2 * i:2 * i + 2] = bytes(2)
        for k in LIGHTS:
            t[k][i] = 0
    return hashlib.sha256(b''.join(struct.pack('<I', v) if k == 'count' else bytes(v) for k, v in t.items())).hexdigest()


def table_problem(data, client, h, raw):
    """Why the run's own table does not fit the hash its log has, or None."""
    try:
        t = table_of(raw)
    except pldcheck.PldError as e:
        return f'unreadable ({e})'
    if rest_sha256(t) != data['clients'][client]['table_rest_sha256']:
        return 'differs outside the six cells'
    east = pldcheck.values(t[EAST], 2)
    angles = [east[index_of(c)] for c, _ in CELLS]
    lights = [[t[k][index_of(c)] for k in LIGHTS] for c, _ in CELLS]
    first, last = values_of(data, client, h)
    rows = data['lights'] + [[65536, None]]
    for (a, row), (b, _) in zip(rows, rows[1:]):
        if row != lights:
            continue
        for g in range(max(a, first), min(b - 1, last) + 1):
            of = {k: angle(s, data['clients'][client]['single_product']) for k, s in
                  zip(('corner', 'seam'), slopes(data['east'], g))}
            if angles == [of[kind] for _, kind in CELLS]:
                return None
    return f'its six cells fit no value that gives {h}'


def _texture(log):
    """The log's one texture the list is about, or None: used in stage 0 of 3D draws and nowhere else, no copy either."""
    found = [i for i, t in enumerate(log['textures'])
             if set(t) == {'id', 'hash', *TEXTURE} and all(t[k] == v for k, v in TEXTURE.items())]
    if len(found) != 1:
        return None
    places = {(layer, stage) for layer in semdraw.LAYERS for dr in log['layers'][layer]
              for stage, i in enumerate(dr['tex']) if i == found[0]}
    copied = any(op.get('source') == found[0] for op in log.get('ops') or [])
    return found[0] if places == {('3d', 0)} and not copied else None


def _tables(folder):
    return sorted(glob.glob(os.path.join(glob.escape(folder), TABLE), recursive=True, include_hidden=True))


def _stored(path):
    """Whether the log is a stored deterministic run's, whose folder keeps no table: its manifest lists the log."""
    folder, name = os.path.split(path)
    try:
        with open(os.path.join(folder, 'manifest.json'), encoding='utf-8') as f:
            man = json.load(f)
        return man['method'] == 'det' and name in man['files']
    except (OSError, ValueError, KeyError, TypeError):
        return False


def settle(scenario, a, b, paths):
    """(note, None): the two loaded logs differ in that one hash only and the list has both; (None, why): one of the runs'
    tables contradicts it; (None, None): not this rule's case. PATHS: the two logs', in their runs' folders, for the runs' tables."""
    if scenario != SCENARIO or a['shot'] != SHOT or b['shot'] != SHOT or any(map(semdraw.shim_derived, (a, b))):
        return None, None
    ia, ib = _texture(a), _texture(b)
    if ia is None or ib is None:
        return None, None
    ha, hb, data = a['textures'][ia]['hash'], b['textures'][ib]['hash'], read_list()
    client = client_of(data, ha)
    if client is None or client != client_of(data, hb) or ha == hb:
        return None, None
    same = copy.deepcopy(b)
    same['textures'][ib]['hash'] = ha
    if semdraw.compare_logs(a, same, True).verdict() != 'SAME':
        return None, None                       # something else differs too
    said = []
    for h, path in ((ha, paths[0]), (hb, paths[1])):
        tables = _tables(os.path.dirname(path))
        if not tables and not _stored(path):
            return None, f'B-30: {h} is in the list, but the run has no river4.pld of its own'
        for p in tables:
            with open(p, 'rb') as f:
                why = table_problem(data, client, h, f.read())
            if why:
                return None, f'B-30: {h} is in the list, but the run\'s river4.pld {why}'
        said.append('%s (values %d..%d; %s)' % (h, *values_of(data, client, h),
                                                'its table fits' if tables else 'stored without its table'))
    return f'{baseline.LISTED} {client}: ' + ' / '.join(said), None
