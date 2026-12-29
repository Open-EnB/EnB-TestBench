"""The semantic draw log "enb-semdraw 1" (client contract C-DRW-2, C-DRW-3, section 13.3, O-DRW-1, O-DRW-4; test-plan
gate G5 (a)). The format, with a worked example: semdraw.md beside this file.

    python tools/harness/semdraw.py derive IN --out DIR         a device draw log, or a folder of them: sem_*.json
                                                                (shot_*.json, and the log-only proxy's dev_*.json)
    python tools/harness/semdraw.py compare --exact A B         one client, run to run (O-DRW-1)
    python tools/harness/semdraw.py compare --discrete A B      against retail (O-DRW-4): floats are not compared

A and B are two sem_*.json files, or two folders whose sem_*.json files are paired by file name. The last line is the
verdict, and the exit code says it too:

    SAME (0)            everything in the logs was compared and is equal
    DIFF (1)            something differs
    NOT COMPARABLE (2)  a log is missing, malformed or of another format, or there is nothing to compare
    INCOMPLETE (2)      nothing compared differs, but a field the mode must compare was null (the line names it)
    PARTIAL (3)         nothing compared differs, and only what the mode is expected to leave out was (EXPECTED): not
                        a SAME (C-DCL-4). A discrete comparison never compares floats, and no log derived from the
                        device form holds a mesh or an asset name, so neither can read SAME.

The last line also says what passed by a rule, how many names were null on both sides, and whether the logs hold the
all-state keys (ALL_STATE). The two exceptions of --exact (the texture matrices' unread columns, the skin block's
order) apply only where a log is derived by the shim; between two native logs there is none.
--shim-native, with --exact, is for a shim-derived log against a native one: a mesh or asset name that only one of
them holds is then not compared instead of a difference.
"""
import argparse
import collections
import glob
import gzip
import json
import os
import re
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import baseline                 # noqa: E402  (load_drawlog's validation, the skin rule #37)
import drawmask                 # noqa: E402  (the texture matrices' unread columns, #38)

FORMAT = 'enb-semdraw 1'
DEVICE_FORMAT = 'd3d8shot-drawlog 2'
LAYERS = ('3d', '2d')
TOPOLOGIES = ('point_list', 'line_list', 'line_strip', 'tri_list', 'tri_strip', 'tri_fan')    # D3DPRIMITIVETYPE 1-6
BLOCK_FORMS = {0x00545844 | (ord(n) << 24): form                                             # DXT1..DXT5
               for n, form in (('1', 'bc1'), ('2', 'bc2'), ('3', 'bc2'), ('4', 'bc3'), ('5', 'bc3'))}
FORMS = ('bc1', 'bc2', 'bc3', 'v8u8', 'rgba8')
CUBE = 5                                                                                    # D3DRTYPE_CUBETEXTURE
TCI_SOURCES = {1: 'camera_normal', 2: 'camera_pos', 3: 'camera_reflect'}

# mat (section 13.3): key -> the device log's render state. Every state of the device log is in one of these, so that
# a difference the device comparison sees in a state is a difference here (derive() refuses a log with another one)
MAT_LIGHTING = {'on': 'LIGHTING', 'color_vertex': 'COLORVERTEX', 'diffuse_source': 'DIFFUSEMATERIALSOURCE',
                'ambient_source': 'AMBIENTMATERIALSOURCE', 'emissive_source': 'EMISSIVEMATERIALSOURCE',
                'specular_source': 'SPECULARMATERIALSOURCE', 'ambient': 'AMBIENT'}
MAT_OTHER = {'fill': 'FILLMODE', 'shade': 'SHADEMODE', 'zbias': 'ZBIAS', 'texture_factor': 'TEXTUREFACTOR',
             'stencil': 'STENCILENABLE', 'specular': 'SPECULARENABLE', 'dither': 'DITHERENABLE',
             'normalize_normals': 'NORMALIZENORMALS'}
MAT_BLEND = {'src': 'SRCBLEND', 'dst': 'DESTBLEND', 'op': 'BLENDOP'}
MAT_ALPHA_TEST = {'func': 'ALPHAFUNC', 'ref': 'ALPHAREF'}
MAT_DEPTH = {'func': 'ZFUNC', 'write': 'ZWRITEENABLE'}
MAT_FOG = {'table_mode': 'FOGTABLEMODE', 'vertex_mode': 'FOGVERTEXMODE', 'range': 'RANGEFOGENABLE',
           'color': 'FOGCOLOR', 'start': 'FOGSTART', 'end': 'FOGEND'}
MAT_SWITCHES = ('ALPHABLENDENABLE', 'ALPHATESTENABLE', 'ZENABLE', 'FOGENABLE', 'CULLMODE', 'COLORWRITEENABLE')
MAT_STATES = set(MAT_SWITCHES).union(*(m.values() for m in (MAT_LIGHTING, MAT_OTHER, MAT_BLEND, MAT_ALPHA_TEST,
                                                            MAT_DEPTH, MAT_FOG)))
MAT_STAGE = {'color_op': 'COLOROP', 'color_arg1': 'COLORARG1', 'color_arg2': 'COLORARG2', 'alpha_op': 'ALPHAOP',
             'alpha_arg1': 'ALPHAARG1', 'alpha_arg2': 'ALPHAARG2', 'texcoord_index': 'TEXCOORDINDEX',
             'address_u': 'ADDRESSU', 'address_v': 'ADDRESSV', 'mag_filter': 'MAGFILTER', 'min_filter': 'MINFILTER',
             'mip_filter': 'MIPFILTER'}
# the keys a native writer adds to every draw of a log, all or none (EnB-Next: ENB_SEMDRAW=2; proposed, gate G6 needs
# them; the contract is to define them field by field, O-PIX-4). The proxy has none of them
ALL_STATE = ('program', 'lights', 'material', 'bump', 'viewport', 'target')
_LIGHT = {'diffuse': 4, 'specular': 4, 'ambient': 4, 'position': 3, 'direction': 3, 'range': 0, 'falloff': 0,
          'attenuation': 3, 'theta': 0, 'phi': 0}               # name -> how many floats (0: one, not a list)
_SURFACE = {'diffuse': 4, 'ambient': 4, 'specular': 4, 'emissive': 4, 'power': 0}
_BUMP = {'m': 4, 'lscale': 0, 'loffset': 0}
# what happened beside the draws, written with ALL_STATE, all three or none (contract 1.10, section 13.3; proposed)
RECORD = ('unlogged', 'ops', 'errors')
_UNLOGGED = ('sky', 'sky_bloom', 'movie')
_PLACE = ('level', 'face', 'x', 'y', 'w', 'h')
STAGE_STATES = set(MAT_STAGE.values()) | {'TEXTURETRANSFORMFLAGS'}       # the last one is texm's count / projected


class Bad(ValueError):
    """A log that cannot be derived from, or a sem log that cannot be compared."""


# -- the rgba8 rule (d3d8shot_rgba8.h): the definition a native writer follows -------------------------------------

_BPP = {20: 3, 21: 4, 22: 4, 23: 2, 24: 2, 25: 2, 26: 2, 27: 1, 28: 1, 29: 2, 30: 2, 50: 1, 51: 2, 52: 1}


def rgba8_texel(fmt, texel):
    """One source texel (its bytes, D3DFORMAT FMT) as (R, G, B, A)."""
    v = int.from_bytes(texel[:_BPP[fmt]], 'little')

    def bits(shift, n):
        x, out, got = (v >> shift) & ((1 << n) - 1), 0, 0
        while got < 8:                              # bit replication
            out, got = (out << n) | x, got + n
        return out >> (got - 8)
    if fmt in (20, 21, 22):
        return texel[2], texel[1], texel[0], texel[3] if fmt == 21 else 255
    if fmt == 23:
        return bits(11, 5), bits(5, 6), bits(0, 5), 255
    if fmt in (24, 25):
        return bits(10, 5), bits(5, 5), bits(0, 5), bits(15, 1) if fmt == 25 else 255
    if fmt in (26, 30):
        return bits(8, 4), bits(4, 4), bits(0, 4), bits(12, 4) if fmt == 26 else 255
    if fmt in (27, 29):
        return bits(5, 3), bits(2, 3), bits(0, 2), bits(8, 8) if fmt == 29 else 255
    if fmt == 28:
        return 0, 0, 0, v
    if fmt == 50:
        return v, v, v, 255
    if fmt == 51:
        return v & 255, v & 255, v & 255, v >> 8
    return bits(0, 4), bits(0, 4), bits(0, 4), bits(4, 4)      # 52 A4L4


def rgba8_hash(fmt, rows):
    """The form "rgba8" hash of level 0: FNV-1a 64 over its texels as RGBA8, ROWS (bytes, no pitch padding) top-down."""
    h = 0xcbf29ce484222325
    for row in rows:
        for x in range(0, len(row), _BPP[fmt]):
            for c in rgba8_texel(fmt, row[x:x + _BPP[fmt]]):
                h = ((h ^ c) * 0x100000001b3) & 0xffffffffffffffff
    return f'{h:016x}'


# -- derivation ----------------------------------------------------------------------------------------------------

def layout_of(fvf):
    """The vertex attributes of an FVF code in canonical order, or None where the list cannot say them (blend
    weights, point size, a vertex shader handle)."""
    pos = {0x002: 'pos3', 0x004: 'pos4t'}.get(fvf & 0x400E)
    ntex = (fvf >> 8) & 0xF
    if pos is None or fvf & (0x001 | 0x020 | 0x1000 | 0x2000 | 0x8000) or ntex > 8:
        return None
    out = [pos] + [name for bit, name in ((0x010, 'nrm3'), (0x040, 'col0'), (0x080, 'col1')) if fvf & bit]
    return out + [f'uv{i}:{(2, 3, 4, 1)[(fvf >> (16 + 2 * i)) & 3]}' for i in range(ntex)]


def layer_of(view_bits):
    """C-EVT-3's rule on the view's bits: no rotation and moved along z is the 2D layer."""
    m = [baseline.float_of_bits(h) for h in view_bits]
    flat = [m[k] for k in (0, 1, 2, 4, 5, 6, 8, 9, 10)] == [1, 0, 0, 0, 1, 0, 0, 0, 1] and m[14] != 0
    return '2d' if flat else '3d'


def texture_of(t):
    """A device log's texture entry -> (the sem texture without its id). Null hash: not in the device log."""
    out = {'w': t['w'], 'h': t['h'], 'form': None, 'hash': None, 'src': None}
    if t['type'] != 3:          # a volume or cube texture: the proxy reads no size and no level of it
        out['w'] = out['h'] = None
        if t['type'] == CUBE:
            out['kind'] = 'cube'
        return out
    if t['format'] in BLOCK_FORMS:
        out['form'], out['hash'] = BLOCK_FORMS[t['format']], t['hash']
    elif t['format'] in _BPP:
        out['form'], out['hash'] = 'rgba8', t.get('rgba8')
    # else a palette, V8U8 or unknown format: no form and no hash, the proxy cannot say what its texels are
    out['raw'] = {'format': t['format'], 'hash': t['hash']}
    return out


def mat_of(rs, fog_bits, stages):
    def pick(names):
        return {k: rs[v] for k, v in names.items()}
    fog = 'off'
    if rs['FOGENABLE']:
        fog = pick(MAT_FOG)
        fog['start'], fog['end'] = fog_bits['FOGSTART'], fog_bits['FOGEND']
    return {'blend': pick(MAT_BLEND) if rs['ALPHABLENDENABLE'] else 'off',
            'alpha_test': pick(MAT_ALPHA_TEST) if rs['ALPHATESTENABLE'] else 'off',
            'depth': pick(MAT_DEPTH) if rs['ZENABLE'] else 'off',
            'cull': rs['CULLMODE'], 'fog': fog, 'lighting': pick(MAT_LIGHTING),
            'color_write': rs['COLORWRITEENABLE'], 'other': pick(MAT_OTHER),
            'stages': [{k: s[v] for k, v in MAT_STAGE.items()} for s in stages]}


def texm_of(entry, bits):
    ttf, tci = entry['ttf'], entry['tci']
    if ttf & ~0x1FF:
        raise Bad(f'texture transform flags {ttf}: unknown bits')
    gen = tci >> 16
    if gen:
        if gen not in TCI_SOURCES:
            raise Bad(f'texture coordinate index {tci:#x}: unknown generation')
        src = TCI_SOURCES[gen]
    else:
        if tci > 7:
            raise Bad(f'texture coordinate index {tci}: no such set')
        src = f'uv{tci}'
    if not 1 <= ttf & 0xFF <= 4:
        raise Bad(f'texture transform flags {ttf}: not 1 to 4 coordinates')
    return {'s': entry['s'], 'count': ttf & 0xFF, 'projected': bool(ttf & 0x100), 'src': src, 'm': list(bits)}


def derive(path):
    """A device draw log -> the sem log (a dict). Raises Bad on a log that does not hold what the form needs."""
    try:
        with open(path, encoding='utf-8') as fh:
            d = json.load(fh)
        if not isinstance(d, dict) or d.get('format') != DEVICE_FORMAT:
            got = d.get('format', 'd3d8shot-drawlog 1') if isinstance(d, dict) else type(d).__name__
            raise Bad(f'{got!r} is not {DEVICE_FORMAT!r} (format 1 holds no float bits: nothing to derive from)')
        if os.path.basename(path).startswith('dev_') and any('skin' in dr for dr in d['draws']):
            raise Bad('a skin mark in a dev_ log: the log-only proxy writes none (contract C-DRW-4)')
        loaded = baseline.load_drawlog(path)        # checks every float's bits
        return _derive(d, loaded)
    except Bad as e:
        raise Bad(f'{path}: {e}') from None
    except SystemExit as e:
        raise Bad(str(e)) from None
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        raise Bad(f'{path}: not a readable device draw log ({type(e).__name__}: {e})') from None


def _derive(d, loaded):
    if d['counts']['lost'] or not d.get('texture_matrices'):
        raise Bad('the log lost matrices or textures, or has no texture matrices')
    if d['counts']['draws'] != len(d['draws']):
        raise Bad(f'counts say {d["counts"]["draws"]} draws, the log holds {len(d["draws"])}')
    rsn, tsn = d['render_states'], d['stage_states']
    if set(rsn) != MAT_STATES or set(tsn) != STAGE_STATES:
        raise Bad(f'other states than this tool maps: {sorted(set(rsn) ^ MAT_STATES)} {sorted(set(tsn) ^ STAGE_STATES)}')

    def pick(lst, i):
        if not (isinstance(i, int) and 0 <= i < len(lst)):
            raise Bad(f'index {i!r} outside a table of {len(lst)}')
        return lst[i]
    textures = [dict(id=n, **texture_of(t)) for n, t in enumerate(d['textures'])]
    layers = {k: [] for k in LAYERS}
    for n, dr in enumerate(d['draws']):
        rs = dict(zip(rsn, dr['rs'], strict=True))
        stages = [dict(zip(tsn, s, strict=True)) for s in dr['ts']]
        entries = dr.get('texm') or []
        for s, st in enumerate(stages):
            flags = next((e['ttf'] for e in entries if e['s'] == s), 0)
            if flags != st['TEXTURETRANSFORMFLAGS']:
                raise Bad(f'draw {n}: stage {s} transform flags {st["TEXTURETRANSFORMFLAGS"]}, texm {flags}')
        view = pick(d['views_bits'], dr['view'])
        layer = layer_of(view)
        if not 1 <= dr['prim'] <= 6:
            raise Bad(f'draw {n}: primitive type {dr["prim"]}')
        tex = [None if i == -1 else pick(textures, i)['id'] for i in dr['tex']]
        out = {'i': n, 'layer': layer, 'topo': TOPOLOGIES[dr['prim'] - 1], 'prims': dr['prims'], 'verts': dr['verts'],
               'layout': layout_of(dr['fvf']), 'mesh': {'name': None, 'hash': None},
               'world': list(dr['world_bits']), 'view': list(view), 'proj': list(pick(d['projections_bits'], dr['proj'])),
               'tex': tex, 'texm': [texm_of(e, e['m_bits']) for e in entries],
               'mat': mat_of(rs, dr['rs_bits'], stages)}
        if baseline._skin_draw(loaded['draws'][n]):     # the reviewed rule's own test (#37), from the device's fields
            out['skin'] = True
        layers[layer].append(out)
    return {'format': FORMAT, 'shot': d['shot'], 'frame': d['frame'],
            'counts': {'draws': len(d['draws']), **{k: len(layers[k]) for k in LAYERS}},
            'textures': textures, 'layers': layers}


def dump(log):
    """The sem log as text: one line per texture and draw."""
    def j(x):
        return json.dumps(x, separators=(',', ':'))

    def block(items):
        return '[\n' + ',\n'.join(j(x) for x in items) + ']'
    return (f'{{"format":{j(log["format"])},"shot":{j(log["shot"])},"frame":{j(log["frame"])},\n'
            f'"counts":{j(log["counts"])},\n"textures":{block(log["textures"])},\n'
            '"layers":{' + ',\n'.join(f'{j(k)}:{block(log["layers"][k])}' for k in LAYERS) + '}'
            + ''.join(f',\n{j(k)}:{block(log[k]) if k == "ops" else j(log[k])}' for k in RECORD if k in log) + '}\n')


def not_derived(log):
    """What this log holds as null, {field: how many}."""
    out = collections.Counter()
    for t in log['textures']:
        out.update(f'tex.{k}' for k in ('form', 'hash', 'src') if t[k] is None)
    for k in LAYERS:
        for dr in log['layers'][k]:
            out.update(f'mesh.{x}' for x in ('name', 'hash') if dr['mesh'][x] is None)
            if dr['layout'] is None:
                out['layout'] += 1
    return out


# -- validation ----------------------------------------------------------------------------------------------------

_HEX8, _HEX16 = re.compile(r'[0-9a-f]{8}\Z'), re.compile(r'[0-9a-f]{16}\Z')
_ATTR = re.compile(r'(pos3|pos4t|nrm3|col0|col1|uv[0-7]:[1-4])\Z')
_SRC = re.compile(r'(uv[0-7]|camera_normal|camera_pos|camera_reflect)\Z')


def _need(ok, what):
    if not ok:
        raise Bad(what)


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool) and x >= 0


def _keys(x, required, optional, what):
    _need(isinstance(x, dict), f'{what}: not an object')
    have = set(x)
    _need(set(required) <= have <= set(required) | set(optional),
          f'{what}: keys {sorted(have)}, wanted {sorted(required)}')


def _floats(x, what, n=16):
    _need(isinstance(x, list) and len(x) == n and all(isinstance(h, str) and _HEX8.match(h) for h in x),
          f'{what}: not {n} floats as 8 hex digits')


def _float_fields(x, names, what, more=()):
    """X holds the float fields NAMES ({name: how many, 0 for one outside a list}) and the keys MORE."""
    _keys(x, (*names, *more), (), what)
    for k, n in names.items():
        _floats(x[k] if n else [x[k]], f'{what}.{k}', n or 1)


def _hash(x, what):
    _need(x is None or (isinstance(x, str) and _HEX16.match(x)), f'{what}: not a 16-digit hash or null')


def _name(x, what):
    _need(x is None or (isinstance(x, str) and x), f'{what}: not a name or null')


def _ints(x, keys, what, floats=()):
    _keys(x, keys, (), what)
    for k, v in x.items():
        if k in floats:
            _need(isinstance(v, str) and _HEX8.match(v), f'{what}.{k}: not a float\'s bits')
        else:
            _need(_int(v), f'{what}.{k}: not a whole number')


def validate(log):
    """Raise Bad unless LOG is a well-formed enb-semdraw 1 log."""
    _need(isinstance(log, dict) and log.get('format') == FORMAT,
          f'not an {FORMAT!r} log (format {log.get("format") if isinstance(log, dict) else None!r})')
    _keys(log, ('format', 'shot', 'frame', 'counts', 'textures', 'layers'), RECORD, 'log')
    recorded = [k for k in RECORD if k in log]
    _need(len(recorded) in (0, len(RECORD)), f'the keys {", ".join(RECORD)}: not all of them, or none')
    _need(isinstance(log['shot'], str) and _int(log['frame']), 'shot / frame')
    _need(isinstance(log['textures'], list), 'textures: not a list')
    for n, t in enumerate(log['textures']):
        what = f'textures[{n}]'
        _keys(t, ('id', 'w', 'h', 'form', 'hash', 'src'), ('raw', 'kind', 'drawn'), what)
        _need('drawn' not in t or (t['drawn'] is True and recorded), f'{what}: drawn')
        _need(t.get('kind', 'cube') == 'cube', f'{what}: kind {t.get("kind")!r}')
        _need(t['id'] == n, f'{what}: id {t["id"]!r} is not its place')
        _need(all(t[k] is None or _int(t[k]) for k in ('w', 'h')), f'{what}: w / h')
        _need(t['form'] in (*FORMS, None), f'{what}: form {t["form"]!r}')
        _need(t['form'] is not None or t['hash'] is None, f'{what}: a hash without its form')
        _hash(t['hash'], what)
        _name(t['src'], f'{what}.src')
        if 'raw' in t:
            _keys(t['raw'], ('format', 'hash'), (), f'{what}.raw')
            _need(_int(t['raw']['format']), f'{what}.raw.format')
            _hash(t['raw']['hash'], f'{what}.raw')
            fmt = t['raw']['format']
            _need(t['form'] in (None, 'rgba8' if fmt in _BPP else BLOCK_FORMS.get(fmt, 'none')),
                  f'{what}: form {t["form"]} of device format {t["raw"]["format"]}')
    _keys(log['layers'], LAYERS, (), 'layers')
    _keys(log['counts'], ('draws',) + LAYERS, (), 'counts')
    seen, held = [], set()
    for layer in LAYERS:
        draws = log['layers'][layer]
        _need(isinstance(draws, list) and log['counts'][layer] == len(draws), f'counts.{layer} is not the layer\'s length')
        last = -1
        for n, dr in enumerate(draws):
            what = f'{layer}[{n}]'
            _keys(dr, ('i', 'layer', 'topo', 'prims', 'verts', 'layout', 'mesh', 'world', 'view', 'proj', 'tex', 'texm',
                       'mat'), ('skin', *ALL_STATE), what)
            _need(_int(dr['i']) and dr['i'] > last, f'{what}: i is not increasing: not submission order')
            last = dr['i']
            seen.append(last)
            _need(dr['layer'] == layer, f'{what}: layer {dr["layer"]!r} in {layer}')
            _need(dr['topo'] in TOPOLOGIES, f'{what}: topo {dr["topo"]!r}')
            _need(_int(dr['prims']) and _int(dr['verts']), f'{what}: prims / verts')
            _need(dr['layout'] is None or (isinstance(dr['layout'], list) and dr['layout']
                  and all(isinstance(a, str) and _ATTR.match(a) for a in dr['layout'])
                  and _canonical(dr['layout'])), f'{what}: layout')
            _keys(dr['mesh'], ('name', 'hash'), (), f'{what}.mesh')
            _name(dr['mesh']['name'], f'{what}.mesh.name')
            _hash(dr['mesh']['hash'], f'{what}.mesh.hash')
            for m in ('world', 'view', 'proj'):
                _floats(dr[m], f'{what}.{m}')
            _need(layer_of(dr['view']) == layer, f'{what}: its view puts it in the other layer (C-EVT-3)')
            _need(isinstance(dr['tex'], list) and len(dr['tex']) == 2
                  and all(i is None or (_int(i) and i < len(log['textures'])) for i in dr['tex']), f'{what}: tex')
            _need(isinstance(dr['texm'], list), f'{what}: texm')
            stage = -1
            for e in dr['texm']:
                _keys(e, ('s', 'count', 'projected', 'src', 'm'), (), f'{what}.texm')
                _need(_int(e['s']) and stage < e['s'] < 8 and _int(e['count']) and 1 <= e['count'] <= 4
                      and isinstance(e['projected'], bool)
                      and isinstance(e['src'], str) and _SRC.match(e['src']), f'{what}.texm')
                stage = e['s']
                _floats(e['m'], f'{what}.texm[{stage}].m')
            _validate_mat(dr['mat'], f'{what}.mat')
            _need(dr.get('skin', True) is True, f'{what}: skin')
            held.add(tuple(k for k in ALL_STATE if k in dr))
            if all(k in dr for k in ALL_STATE):
                _validate_state(dr, what, bool(log.get('errors')))
    _need(held <= {()} or held == {ALL_STATE}, f'the keys {", ".join(ALL_STATE)}: not all of them in every draw, or none')
    _need(held <= {()} or not shim_derived(log), 'a native client\'s keys beside the shim\'s raw or skin')
    _need(sorted(seen) == list(range(len(seen))) and log['counts']['draws'] == len(seen),
          'i is not 0..draws-1 over the two layers, or counts.draws is not their number')
    if recorded:
        _need(held <= {ALL_STATE}, f'the keys {", ".join(RECORD)} without {", ".join(ALL_STATE)}')
        _need(not shim_derived(log), 'a native client\'s keys beside the shim\'s raw or skin')
        _validate_record(log)
        used = {i for k in LAYERS for dr in log['layers'][k] for i in dr['tex']} | {op.get('source') for op in log['ops']}
        _need(all(t['id'] in used for t in log['textures']), 'a texture that no draw and no copy uses')


def _validate_record(log):
    """The RECORD keys of a log."""
    _ints(log['unlogged'], _UNLOGGED, 'unlogged')
    _need(isinstance(log['errors'], list) and all(isinstance(e, str) and e for e in log['errors']), 'errors')
    _need(isinstance(log['ops'], list), 'ops: not a list')
    at = 0
    for n, op in enumerate(log['ops']):
        what = f'ops[{n}]'
        _need(isinstance(op, dict) and op.get('op') in ('clear', 'copy'), f'{what}.op')
        if op['op'] == 'clear':
            _keys(op, ('at', 'op', 'target', 'viewport', 'color', 'z'), (), what)
            _validate_viewport(op['viewport'], what)
            _need(op['color'] is None or _int(op['color']), f'{what}.color')
            _need(op['z'] is None or (isinstance(op['z'], str) and _HEX8.match(op['z'])), f'{what}.z')
        else:
            _keys(op, ('at', 'op', 'source', 'from', 'target', 'to'), (), what)
            _need(op['source'] == 'frame' or (_int(op['source']) and op['source'] < len(log['textures'])),
                  f'{what}.source')
            _ints(op['from'], _PLACE, f'{what}.from')
            _ints(op['to'], _PLACE, f'{what}.to')
        _validate_target(op['target'], what, bool(log['errors']))
        _need(_int(op['at']) and at <= op['at'] <= log['counts']['draws'], f'{what}.at: not a place in order')
        at = op['at']


def _canonical(layout):
    """One position, then nrm3, col0, col1 as present, then uv0, uv1, ... without a gap."""
    rest = layout[1:]
    uv = [a for a in rest if a.startswith('uv')]
    return (layout[0].startswith('pos') and [a[2] for a in uv] == [str(n) for n in range(len(uv))]
            and rest == [a for a in ('nrm3', 'col0', 'col1') if a in rest] + uv)


def _validate_viewport(v, what):
    _float_fields(v, {'min_z': 0, 'max_z': 0}, f'{what}.viewport', ('x', 'y', 'w', 'h'))
    _need(all(_int(v[k]) for k in 'xywh'), f'{what}.viewport')


def _validate_target(t, what, unknown=False):
    """UNKNOWN: the log names an error, so a target may be null."""
    if t != 'frame' and not (t is None and unknown):
        _keys(t, ('w', 'h', 'form'), (), f'{what}.target')
        _need(_int(t['w']) and _int(t['h']) and t['form'] in FORMS, f'{what}.target')


def _validate_state(dr, what, unknown=False):
    """The ALL_STATE keys of a draw."""
    _need(isinstance(dr['program'], str) and dr['program'], f'{what}.program')
    _need(isinstance(dr['lights'], list), f'{what}.lights: not a list')
    last = -1
    for l in dr['lights']:
        _float_fields(l, _LIGHT, f'{what}.lights', ('n', 'type'))
        _need(_int(l['n']) and l['n'] > last and l['type'] in (1, 2, 3) and _int(l['type']), f'{what}.lights: n / type')
        last = l['n']
    _float_fields(dr['material'], _SURFACE, f'{what}.material')
    _need(isinstance(dr['bump'], list) and len(dr['bump']) == 2, f'{what}.bump: not two stages')
    for b in dr['bump']:
        _float_fields(b, _BUMP, f'{what}.bump')
    _validate_viewport(dr['viewport'], what)
    _validate_target(dr['target'], what, unknown)


def shim_derived(log):
    """Whether the log shows that the shim's device log is its source: `raw` and `skin` are the shim's alone."""
    return (any('raw' in t for t in log['textures'])
            or any('skin' in dr for k in LAYERS for dr in log['layers'][k]))


def _validate_mat(m, what):
    _keys(m, ('blend', 'alpha_test', 'depth', 'cull', 'fog', 'lighting', 'color_write', 'other', 'stages'), (), what)
    for key, names in (('blend', MAT_BLEND), ('alpha_test', MAT_ALPHA_TEST), ('depth', MAT_DEPTH)):
        if m[key] != 'off':
            _ints(m[key], names, f'{what}.{key}')
    if m['fog'] != 'off':
        _ints(m['fog'], MAT_FOG, f'{what}.fog', floats=('start', 'end'))
    _ints(m['lighting'], MAT_LIGHTING, f'{what}.lighting')
    _ints(m['other'], MAT_OTHER, f'{what}.other')
    _need(_int(m['cull']) and _int(m['color_write']), f'{what}: cull / color_write')
    _need(isinstance(m['stages'], list) and len(m['stages']) == 2, f'{what}.stages: not two stages')
    for s, st in enumerate(m['stages']):
        _ints(st, MAT_STAGE, f'{what}.stages[{s}]')


def has_all_state(log):
    """Whether the log's draws hold the all-state keys (section 13.3; the client's ENB_SEMDRAW=2)."""
    return any('program' in dr for k in LAYERS for dr in log['layers'][k])


def load(path):
    """A validated sem log; a stored run's is gzipped (.json.gz)."""
    try:
        with (gzip.open(path, 'rt', encoding='utf-8') if path.endswith('.gz') else open(path, encoding='utf-8')) as fh:
            log = json.load(fh)
        validate(log)
    except Bad as e:
        raise Bad(f'{path}: {e}') from None
    except (OSError, EOFError, zlib.error, ValueError, TypeError, KeyError) as e:
        raise Bad(f'{path}: not readable ({type(e).__name__}: {e})') from None
    return log


# -- comparison ----------------------------------------------------------------------------------------------------

# What each mode is expected not to compare (PARTIAL). Anything else not compared is a required field that was null
# (INCOMPLETE). semdraw.md, "Verdicts", says the same.
INTERLEAVE = 'layer interleaving'       # compared since contract 1.9 (O-DRW-4); --exact has it in `i`
_NAMES = ('mesh.name', 'mesh.hash', 'tex0.src', 'tex1.src')     # no log derived from the device form holds them
EXPECTED = {'exact': _NAMES, 'discrete': _NAMES + ('floats',)}
EXIT = {'SAME': 0, 'DIFF': 1, 'NOT COMPARABLE': 2, 'INCOMPLETE': 2, 'PARTIAL': 3}


class Result:
    def __init__(self, exact, native=False):
        self.exact, self.native = exact, native     # native: --shim-native, exact only
        self.diffs = collections.Counter()      # field -> draws (or places) that differ
        self.first = {}                         # field -> the first such difference's text
        self.logs = collections.defaultdict(list)   # field -> the logs that differ in it (folders)
        self.not_compared = collections.Counter()
        self.relaxed = collections.Counter()    # what a rule let pass: relaxations() words it
        self.mask = drawmask.new_report()       # the texture matrices' unread columns (#38)
        self.draws = 0                          # draws paired
        self.recorded = False                   # both logs hold the RECORD keys (compare_logs)
        self.shim = False                       # one of the two logs is derived by the shim (compare_logs)
        self.nulls = collections.Counter()      # names null on both sides -> how many
        self.states = collections.Counter()     # logs with the ALL_STATE keys on both sides / one / neither
        self.records = collections.Counter()    # the same for the RECORD keys
        self.drawn = collections.Counter()      # uses of textures drawn into: 'uses', 'other hash'

    def new(self):
        out = Result(self.exact, self.native)
        out.shim, out.recorded = self.shim, self.recorded
        return out

    def diff(self, field, text, n=1):
        self.diffs[field] += n
        self.first.setdefault(field, text)

    def add(self, other, name=''):
        for field, n in other.diffs.items():
            self.diff(field, f'{name}: {other.first[field]}' if name else other.first[field], n)
            if name:
                self.logs[field].append(name)
        self.not_compared += other.not_compared
        self.relaxed += other.relaxed
        self.nulls += other.nulls
        self.states += other.states
        self.records += other.records
        self.drawn += other.drawn
        drawmask.add(self.mask, other.mask)
        self.draws += other.draws

    def required(self):
        """The fields not compared that this mode must compare."""
        expected = EXPECTED['exact' if self.exact else 'discrete']
        return sorted(k for k, n in self.not_compared.items() if n and k not in expected)

    def verdict(self):
        if self.diffs:
            return 'DIFF'
        if not self.draws:
            return 'NOT COMPARABLE'
        if self.required():
            return 'INCOMPLETE'
        return 'PARTIAL' if sum(self.not_compared.values()) else 'SAME'

    def relaxations(self):
        """What passed by a rule, as the last line says it."""
        r, out = self.relaxed, []
        if drawmask.report_text(self.mask):
            out.append(drawmask.report_text(self.mask))
        if r['skin']:
            out.append(f'{baseline.SKIN_NOTE}: {r["skin"]} skin draws in another order in {r["skin logs"]} logs')
        if r['raw fallback']:
            out.append(f'raw-hash fallback (no rgba8 hash): {r["raw fallback"]} texture uses')
        if r['block format']:
            out.append(f'device block formats of one form differ (section 13.3): {r["block format"]} texture uses')
        return out


def _optional(res, field, a, b, where, content=(None, None)):
    """A value that may be null. CONTENT: for a name, the two hashes of what it names: between two native logs a name
    null on both sides is equal when they are known and equal (O-DRW-5). --exact: null against a value is a difference
    (but for a name a native writer has and the shim has not, under --shim-native). A name between two
    native logs so in both modes. Any other null on both sides, or on one in --discrete, is not compared."""
    if a is None or b is None:
        one_sided = (a is None) != (b is None)
        if one_sided and ((res.exact and not (res.native and field in _NAMES))
                          or (field in _NAMES + ('tex(copied).src',) and not res.shim and not res.native)):
            res.diff(field, f'{where}: {a} vs {b}')
        elif a is not None or b is not None or res.shim or content[0] is None or content[0] != content[1]:
            res.not_compared[field] += 1
        if a is None and b is None and field.endswith(('.name', '.src')):
            res.nulls[field] += 1
    elif a != b:
        res.diff(field, f'{where}: {a} vs {b}')


def _compare_texture(res, a, b, where, stage):
    f = f'tex{stage}'
    if a is None or b is None:
        if a is not b:
            res.diff(f, f'{where}: {"no texture" if a is None else "a texture"} vs '
                        f'{"no texture" if b is None else "a texture"}')
        return
    if a.get('kind') != b.get('kind'):
        res.diff(f'{f}.kind', f'{where}: {a.get("kind", "2D")} vs {b.get("kind", "2D")}')
    if res.recorded and a.get('drawn') != b.get('drawn'):
        res.diff(f'{f}.drawn', f'{where}: drawn into in one log only')
    if a.get('drawn') or b.get('drawn'):        # its hash is the renderer's own output: named, never excepted
        res.drawn['uses'] += 1
        res.drawn['other hash'] += a['hash'] != b['hash']
    for k in ('w', 'h', 'form'):
        _optional(res, f'{f}.{k}', a[k], b[k], where)
    _optional(res, f'{f}.src', a['src'], b['src'], where, (a['hash'], b['hash']))
    ra, rb = a.get('raw'), b.get('raw')
    if res.exact:               # one client: the device's own format and bytes too
        if ra and rb:
            if ra['format'] != rb['format']:
                res.diff(f'{f}.raw.format', f'{where}: {ra["format"]} vs {rb["format"]}')
            _optional(res, f'{f}.raw.hash', ra['hash'], rb['hash'], where)
        elif (ra or rb) and not res.native:
            res.diff(f'{f}.raw', f'{where}: in one log only')
    elif a['form'] == b['form'] and a['form'] in BLOCK_FORMS.values() and ra and rb and ra['format'] != rb['format']:
        res.relaxed['block format'] += 1
    if a['hash'] is not None and b['hash'] is not None:
        if a['form'] == b['form'] and a['hash'] != b['hash']:       # two forms: already a form difference
            res.diff(f'{f}.hash', f'{where}: {a["hash"]} vs {b["hash"]}')
        return
    _optional(res, f'{f}.hash', a['hash'], b['hash'], where)        # a side without its hash: never equal
    # the same convertible device format and bytes give the same RGBA8: a difference shows, equality proves nothing
    # about a field that is null
    if ra and rb and ra['hash'] and rb['hash'] and ra['format'] == rb['format'] and ra['format'] in _BPP:
        res.relaxed['raw fallback'] += 1
        if ra['hash'] != rb['hash']:
            res.diff(f'{f}.hash', f'{where}: device-format hash {ra["hash"]} vs {rb["hash"]}')


def _compare_mat(res, a, b, where, path='mat'):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in a:
            _compare_mat(res, a[k], b[k], where, f'{path}.{k}')
    elif isinstance(a, list):
        for n, (x, y) in enumerate(zip(a, b)):
            _compare_mat(res, x, y, where, f'{path}[{n}]')
    elif path in ('mat.fog.start', 'mat.fog.end') and not res.exact:
        res.not_compared['floats'] += 1
    elif a != b:
        res.diff(path, f'{where}: {a} vs {b}')


def _leaves(x, path):
    """{path: value} of the numbers and texts in a draw's ALL_STATE value; a light by its number."""
    if isinstance(x, dict):
        pairs = [(f'{path}.{k}', v) for k, v in x.items()]
    elif isinstance(x, list):
        pairs = [(f'{path}[{v["n"] if isinstance(v, dict) and "n" in v else n}]', v) for n, v in enumerate(x)]
    else:
        return {path: x}
    return {k: v for p, y in pairs for k, v in _leaves(y, p).items()}


def _compare_state(res, a, b, where):
    """The ALL_STATE keys. In one log only: a required field that is null, never equal."""
    if ('program' in a) != ('program' in b):
        res.not_compared['all-state keys'] += 1
    if 'program' not in a or 'program' not in b:
        return
    for key in ALL_STATE:
        la, lb = _leaves(a[key], key), _leaves(b[key], key)
        told = False                            # one difference a key and draw, as for a matrix
        for p in sorted(set(la) | set(lb)):
            x, y = la.get(p), lb.get(p)
            if key not in ('program', 'target') and x is not None and y is not None and isinstance(x, str) \
                    and not res.exact:
                res.not_compared['floats'] += 1
            elif x != y and not told:
                res.diff(key, f'{where}: {p}: {x} vs {y}')
                told = True


def _compare_record(res, a, b):
    """The RECORD keys of two logs. In one log only: a required field that is null, never equal."""
    has = ['ops' in a, 'ops' in b]
    res.records['in both' if all(has) else 'in one log only' if any(has) else 'in neither'] += 1
    for name, log in (('first', a), ('second', b)):
        if log.get('errors'):
            raise Bad(f'the {name} log ({log["shot"]}, frame {log["frame"]}) names {len(log["errors"])} errors of its '
                      f'writer: {log["errors"][0]}')
        res.not_compared['unlogged drawing'] += sum(log.get('unlogged', {}).values())
    if not all(has):
        res.not_compared['the record of clears and copies'] += any(has)
        return
    res.recorded = True
    for k in _UNLOGGED:
        if a['unlogged'][k] != b['unlogged'][k]:
            res.diff(f'unlogged.{k}', f'{a["unlogged"][k]} vs {b["unlogged"][k]}')
    if len(a['ops']) != len(b['ops']):
        res.diff('ops', f'{len(a["ops"])} vs {len(b["ops"])} clears and copies')
    for n, (x, y) in enumerate(zip(a['ops'], b['ops'])):
        if x['op'] == y['op'] == 'copy' and 'frame' not in (x['source'], y['source']):
            _compare_texture(res, a['textures'][x['source']], b['textures'][y['source']], f'ops[{n}]', '(copied)')
            x, y = dict(x, source=None), dict(y, source=None)       # an id is only a place in its own log's table
        la, lb = _leaves(x, 'ops'), _leaves(y, 'ops')
        for p in sorted(set(la) | set(lb)):
            if p.endswith(('.z', '.min_z', '.max_z')) and not res.exact and la.get(p) and lb.get(p):
                res.not_compared['floats'] += 1
            elif p not in la or p not in lb or la[p] != lb[p]:
                res.diff('ops', f'ops[{n}]: {p}: {la.get(p)} vs {lb.get(p)}')
                break


def _compare_floats(res, field, a, b, where, unread=frozenset()):
    if not res.exact:
        res.not_compared['floats'] += 16
        return
    drawmask.count(res.mask, unread, a, b)
    for i, (x, y) in enumerate(zip(a, b)):
        if i not in unread and x != y:
            res.diff(field, f'{where}: [{i}] {x} vs {y}')
            return


def compare_draw(res, a, ta, b, tb, where):
    """Draw A (its textures TA) against draw B, into RES."""
    for k in ('topo', 'prims', 'verts') + (('i',) if res.exact else ()):
        if a.get(k) != b.get(k):
            res.diff(k, f'{where}: {a.get(k)} vs {b.get(k)}')
    _optional(res, 'layout', a['layout'], b['layout'], where)
    for k in ('name', 'hash'):
        _optional(res, f'mesh.{k}', a['mesh'][k], b['mesh'][k], where,
                  (a['mesh']['hash'], b['mesh']['hash']) if k == 'name' else (None, None))
    for k in ('world', 'view', 'proj'):
        _compare_floats(res, k, a[k], b[k], where)
    for s in range(2):
        xa, xb = a['tex'][s], b['tex'][s]
        _compare_texture(res, None if xa is None else ta[xa], None if xb is None else tb[xb], where, s)
    ma, mb = {e['s']: e for e in a['texm']}, {e['s']: e for e in b['texm']}
    for s in sorted(set(ma) | set(mb)):
        if s not in ma or s not in mb:
            res.diff(f'texm{s}', f'{where}: transformed in the {"first" if s in ma else "second"} only')
            continue
        x, y = ma[s], mb[s]
        for k in ('count', 'projected', 'src'):
            if x[k] != y[k]:
                res.diff(f'texm{s}.{k}', f'{where}: {x[k]} vs {y[k]}')
        same = (x['count'], x['projected']) == (y['count'], y['projected'])
        unread = drawmask.texm_unread(x['count']) if res.shim and same and not x['projected'] else frozenset()
        _compare_floats(res, f'texm{s}.m', x['m'], y['m'], where, unread)
    _compare_mat(res, a['mat'], b['mat'], where)
    _compare_state(res, a, b, where)


def _identity(dr, textures):
    """A draw's discrete fields as text (O-DRW-4's identity, and texm's discrete fields): for the count diagnostic."""
    mat = dict(dr['mat'], fog=dr['mat']['fog'] if dr['mat']['fog'] == 'off'
               else {k: v for k, v in dr['mat']['fog'].items() if k not in ('start', 'end')})
    tex = []
    for i in dr['tex']:
        t = None if i is None else textures[i]
        tex.append(None if t is None else [t.get('kind'), t['w'], t['h'], t['form'],
                                           t['hash'] or (t.get('raw') or {}).get('hash')])
    return json.dumps([dr['topo'], dr['prims'], dr['verts'], dr['layout'], tex, mat,
                       [[e['s'], e['count'], e['projected'], e['src']] for e in dr['texm']]], sort_keys=True)


def _is_skin(dr):
    """Rule #37's preconditions (baseline.py _skin_draw) as far as the sem form says them; the call and stride are
    checked where the mark is made (derive)."""
    def floats(name):
        return tuple(baseline.float_of_bits(h) for h in dr[name])
    if not dr.get('skin'):
        return False
    mat = dr['mat']
    if (dr['topo'] != TOPOLOGIES[baseline.SKIN_PRIM - 1] or dr['layout'] != layout_of(baseline.SKIN_FVF)
            or mat['blend'] != 'off' or mat['depth'] == 'off' or mat['depth']['write'] != 1):
        return False
    view = floats('view')
    return (floats('world') == baseline._IDENTITY and view != baseline._IDENTITY
            and any(view[k] != baseline._IDENTITY[k] for k in baseline._ROTATION))


def _skin_reorder(res, a, ta, b, tb):
    """B's layer with each run of skin draws (in both logs at the same places, consecutive in the frame, one camera)
    put in A's order when the run holds the same draws: baseline.py's rule #37, on the sem draws. The same draws:
    --exact, equal in every field and bit; --discrete (O-DRW-4), a one-to-one matching of the whole run without a
    difference in any field that mode compares, and with none of its required fields null. Without one the run stays
    as it is, and its places differ. A run is the block: the logs hold no other mark of where one block ends."""
    if len(a) != len(b):
        return b
    def key(dr, textures):
        return json.dumps([{k: v for k, v in dr.items() if k not in ('i', 'tex')},
                           [None if i is None else {k: v for k, v in textures[i].items() if k != 'id'}
                            for i in dr['tex']]], sort_keys=True)

    def camera(n):
        return a[n]['view'], a[n]['proj'], b[n]['view'], b[n]['proj']
    out, i = list(b), 0
    while i < len(a):
        j = i
        while (j < len(a) and _is_skin(a[j]) and _is_skin(b[j]) and camera(j) == camera(i)
               and (j == i or (a[j]['i'] == a[j - 1]['i'] + 1 and b[j]['i'] == b[j - 1]['i'] + 1))):
            j += 1
        if j > i and not res.exact:
            moved = 0
            for n in range(i, j):
                here = res.new()
                compare_draw(here, a[n], ta, b[n], tb, '')
                moved += bool(here.diffs)
            matched = _match(res, a, ta, b, tb, range(i, j)) if moved else {}
            if len(matched) == j - i and not any(pair.required() for _, pair in matched.values()):
                for n, (m, _) in matched.items():
                    out[n] = dict(b[m], i=b[n]['i'])
                res.relaxed['skin'] += moved
        elif j > i:
            ka, kb = [key(x, ta) for x in a[i:j]], [key(x, tb) for x in b[i:j]]
            if ka != kb and sorted(ka) == sorted(kb):
                left = list(range(i, j))
                for n in range(i, j):
                    m = next(m for m in left if kb[m - i] == ka[n - i])
                    left.remove(m)
                    out[n] = dict(b[m], i=b[n]['i'])
                res.relaxed['skin'] += sum(x != y for x, y in zip(ka, kb))
        i = max(j, i + 1)
    return out


def _match(res, a, ta, b, tb, places):
    """A largest one-to-one matching of A's and B's draws at PLACES that do not differ: {place of A: (place of B, the
    pair's Result)}. A draw's full matches are tried before those that leave a null uncompared, its own place first."""
    edges = {}
    for n in places:
        found = []
        for m in places:
            if any(a[n][k] != b[m][k] for k in ('topo', 'prims', 'verts')):
                continue
            trial = res.new()
            compare_draw(trial, a[n], ta, b[m], tb, '')
            if not trial.diffs:
                found.append((sum(trial.not_compared.values()), m != n, m, trial))
        edges[n] = {m: trial for *_, m, trial in sorted(found, key=lambda e: e[:3])}
    owner = {}                                      # place of B -> place of A
    for start in places:                            # augmenting paths, breadth first
        came, queue, seen = {}, [start], set()
        for n in queue:
            free = None
            for m in edges[n]:
                if m in seen:
                    continue
                seen.add(m)
                came[m] = n
                if m not in owner:
                    free = m
                    break
                queue.append(owner[m])
            if free is not None:
                mine = {v: k for k, v in owner.items()}
                while free is not None:
                    n = came[free]
                    owner[free], free = n, mine.get(n)
                break
    return {n: (m, edges[n][m]) for m, n in owner.items()}


def _compare_layer(res, layer, a, b, ta, tb):
    b = _skin_reorder(res, a, ta, b, tb)
    if len(a) != len(b):
        ca = collections.Counter(_identity(x, ta) for x in a)
        cb = collections.Counter(_identity(x, tb) for x in b)
        res.diff(f'{layer} draws', f'{len(a)} vs {len(b)} (as a multiset of discrete fields, a diagnostic: '
                                   f'{sum((ca - cb).values())} only in the first, {sum((cb - ca).values())} only in '
                                   'the second)')
    for n in range(min(len(a), len(b))):
        compare_draw(res, a[n], ta, b[n], tb, f'{layer}[{n}]')
        res.draws += 1


def compare_logs(a, b, exact, native=False):
    """Two validated sem logs -> Result."""
    res = Result(exact, native)
    res.shim = shim_derived(a) or shim_derived(b)
    if native and not res.shim and all(any(dr['mesh']['hash'] for k in LAYERS for dr in log['layers'][k])
                                       for log in (a, b)):
        raise Bad('--shim-native of two native logs: nothing is relaxed between those (O-DRW-1)')
    states = [has_all_state(log) for log in (a, b)]
    res.states['in both' if all(states) else 'in one log only' if any(states) else 'in neither'] += 1
    _compare_record(res, a, b)
    for k in ('shot', 'frame'):
        if a[k] != b[k]:
            res.diff(k, f'{a[k]} vs {b[k]}')
    for layer in LAYERS:
        _compare_layer(res, layer, a['layers'][layer], b['layers'][layer], a['textures'], b['textures'])
    if not exact:
        def mix(log):
            return [k for _, k in sorted((dr['i'], k) for k in LAYERS for dr in log['layers'][k])]
        ma, mb = mix(a), mix(b)
        if ma != mb and all(a['counts'][k] == b['counts'][k] for k in LAYERS):     # else a count differs already
            n = next(n for n, (x, y) in enumerate(zip(ma, mb)) if x != y)
            res.diff(INTERLEAVE, f'draw {n}: {ma[n]} vs {mb[n]}')
    res.mask['logs'] = 1 if res.mask['records'] else 0
    res.relaxed['skin logs'] = 1 if res.relaxed['skin'] else 0
    return res


def _error_files(path):
    """The refused frames' files (the log-only proxy's dev_*.error, derive's sem_*.error) under a folder, or beside a
    log file under its name."""
    if os.path.isdir(path):
        return sorted(p for pat in ('dev_*.error', 'sem_*.error')
                      for p in glob.glob(os.path.join(glob.escape(path), '**', pat), recursive=True))
    beside = os.path.splitext(path)[0] + '.error'
    return [beside] if os.path.isfile(beside) else []


def _error_line(path):
    with open(path, encoding='utf-8', errors='replace') as fh:
        return fh.readline().strip()


def _sem_files(path):
    """{file name: path} of a folder's sem logs (any depth); a stored run's .json.gz under the name without .gz."""
    out = {}
    for p in sorted(p for pat in ('sem_*.json', 'sem_*.json.gz')
                    for p in glob.glob(os.path.join(glob.escape(path), '**', pat), recursive=True)):
        name = os.path.basename(p).removesuffix('.gz')
        if name in out:
            raise Bad(f'{path}: two files named {name}: compare one run\'s folder at a time')
        out[name] = p
    if not out:
        raise Bad(f'{path}: no sem_*.json')
    return out


def compare_paths(a, b, exact, native=False):
    """Two sem logs or two folders of them -> (Result, how many logs were compared). Raises Bad."""
    if native and not exact:
        raise Bad('--shim-native goes with --exact')
    for p in _error_files(a) + _error_files(b):
        raise Bad(f'{p}: a frame with no log: {_error_line(p)}')
    if os.path.isdir(a) != os.path.isdir(b):
        raise Bad('compare two files or two folders')
    if not os.path.isdir(a):
        pairs = [('', a, b)]
    else:
        fa, fb = _sem_files(a), _sem_files(b)
        pairs = [(n, fa.get(n), fb.get(n)) for n in sorted(set(fa) | set(fb))]
    res, done = Result(exact, native), 0
    for name, pa, pb in pairs:
        if pa is None or pb is None:
            res.diff('missing log', f'{name} is only in {a if pb is None else b}')
            continue
        one = compare_logs(load(pa), load(pb), exact, native)
        if not one.draws and not one.diffs:
            raise Bad(f'{pa}: no draw in either log: nothing to compare')
        res.add(one, name)
        done += 1
    return res, done


def report(res, done, mode, out=print):
    for field in sorted(res.diffs):
        out(f'DIFF {field}: {res.diffs[field]}: first {res.first[field]}')
        if res.logs.get(field):
            out(f'  in {len(res.logs[field])} logs: {", ".join(res.logs[field])}')
    skipped = ', '.join(f'{k} ({n})' for k, n in sorted(res.not_compared.items()) if n)
    line = (f'{res.verdict()} {mode}: {done} logs, {res.draws} draws paired, {len(res.diffs)} fields differ; '
            f'NOT COMPARED: {skipped or "nothing"}')
    if res.required():
        line += f'; REQUIRED BUT NULL: {", ".join(res.required())}'
    line += f'; names null on both sides: {sum(res.nulls.values())}'
    line += f'; all-state keys {", ".join(f"{k} ({n})" for k, n in sorted(res.states.items()))}'
    line += f'; clears and copies {", ".join(f"{k} ({n})" for k, n in sorted(res.records.items()))}'
    if res.drawn['uses']:
        line += f'; textures drawn into: {res.drawn["uses"]} uses, {res.drawn["other hash"]} with another hash'
    out(line + f'; relaxed: {"; ".join(res.relaxations()) or "nothing"}')


# -- command line --------------------------------------------------------------------------------------------------

def _asks_dev_logs(folder, names):
    """Whether the run in FOLDER (its file NAMES) had the log-only proxy: its files, or the run's own record."""
    if any(n == 'd3d8log.log' or (n.startswith('dev_') and n.endswith(('.json', '.error'))) for n in names):
        return True
    for n in names:
        if n.startswith('result-') and n.endswith('.json'):
            try:
                with open(os.path.join(folder, n), encoding='utf-8') as fh:
                    rec = json.load(fh)
            except (OSError, ValueError):
                continue
            if isinstance(rec, dict) and rec.get('draw_proxy'):
                return True
    return False


def _shots_without_log(src):
    """The shots (their paths) of every run with the log-only proxy under SRC that have neither a dev log nor an
    .error: contract C-DRW-4, every shot of such a run must have its log."""
    out = []
    for folder, _, names in os.walk(src):
        if _asks_dev_logs(folder, names):
            have = {os.path.splitext(n)[0][len('dev_'):] for n in names
                    if n.startswith('dev_') and n.endswith(('.json', '.error'))}
            shots = {os.path.splitext(n)[0]: n for n in sorted(names)
                     if n.startswith('shot_') and n.endswith(('.bmp', '.png'))}
            out += [os.path.join(folder, n) for stem, n in shots.items() if stem[len('shot_'):] not in have]
    return sorted(out)


def derive_cmd(args):
    src = os.path.abspath(args.input)
    shots = []
    if os.path.isdir(src):
        files = sorted(p for pat in ('shot_*.json', 'dev_*.json')
                       for p in glob.glob(os.path.join(glob.escape(src), '**', pat), recursive=True))
        errors = [p for p in _error_files(src) if os.path.basename(p).startswith('dev_')]
        shots = _shots_without_log(src)
        top = src
    elif src.endswith('.error'):
        files, errors, top = [], [src], os.path.dirname(src)
    else:
        files, errors, top = [src], _error_files(src), os.path.dirname(src)
    out_top = os.path.abspath(args.out)
    if os.path.normcase(out_top + os.sep).startswith(os.path.normcase(top + os.sep)):
        print('NOT DERIVED: --out is inside the input: nothing is written beside a run or into the store')
        return 2
    # an earlier derive's logs would stand in for frames this run does not have
    if any(glob.glob(os.path.join(glob.escape(out_top), '**', pat), recursive=True)
           for pat in ('sem_*.json', 'sem_*.error')):
        print(f'NOT DERIVED: {out_top} already holds sem_ logs: derive into an empty folder')
        return 2
    if not files and not errors and not shots:
        print(f'NOT DERIVED: {src}: no shot_*.json or dev_*.json')
        return 2

    def sem_path(p):
        rel = os.path.relpath(p, top)
        stem = os.path.splitext(os.path.basename(rel))[0]
        stem = stem.split('_', 1)[1] if stem.startswith(('shot_', 'dev_')) else stem
        return os.path.join(out_top, os.path.dirname(rel), f'sem_{stem}')

    def put(dst, ext, text):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst + ext, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(text)

    failed = set()

    def refuse(p, why):
        """No log for this frame: its .error in the output makes a compare of it NOT COMPARABLE."""
        why = why.splitlines()[0] if why else 'no reason given'
        dst = sem_path(p)
        if dst not in failed:       # the first reason stays
            put(dst, '.error', why + '\n')
        failed.add(dst)
        print(f'NOT DERIVED: {p}: {why}')

    for p in errors:
        refuse(p, _error_line(p))
    for p in shots:
        refuse(p, 'a shot without its log (no dev_ log; contract C-DRW-4)')
    by_name = collections.defaultdict(list)
    for p in files:
        by_name[sem_path(p)].append(p)
    missing, derived = collections.Counter(), 0
    for dst, paths in by_name.items():
        if dst in failed:
            continue
        if len(paths) > 1:
            refuse(paths[0], 'a shot_ and a dev_ log of one name: derive them apart')
            continue
        try:
            log = derive(paths[0])
            validate(log)
        except Bad as e:
            refuse(paths[0], str(e))
            continue
        put(dst, '.json', dump(log))
        derived += 1
        missing += not_derived(log)
    nulls = ', '.join(f'{k} ({n})' for k, n in sorted(missing.items()))
    print(f'derived {derived} of {len(files)} logs into {out_top}; null, not in the device log: {nulls or "none"}'
          + (f'; {len(failed)} refused frame(s) (.error)' if failed else ''))
    return 2 if failed else 0


def compare_cmd(args):
    mode = 'exact' if args.exact else 'discrete'
    if args.shim_native:
        mode += ' shim-native'
    try:
        res, done = compare_paths(args.a, args.b, args.exact, args.shim_native)
    except Bad as e:
        print(f'NOT COMPARABLE {mode}: {e}')
        return 2
    report(res, done, mode)
    return EXIT[res.verdict()]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    d = sub.add_parser('derive')
    d.add_argument('input')
    d.add_argument('--out', required=True)
    d.set_defaults(fn=derive_cmd)
    c = sub.add_parser('compare')
    g = c.add_mutually_exclusive_group(required=True)
    g.add_argument('--exact', action='store_true')
    g.add_argument('--discrete', action='store_true')
    c.add_argument('--shim-native', action='store_true',
                   help='--exact of a shim-derived log against a native one: one-sided mesh / asset names allowed')
    c.add_argument('a')
    c.add_argument('b')
    c.set_defaults(fn=compare_cmd)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())
