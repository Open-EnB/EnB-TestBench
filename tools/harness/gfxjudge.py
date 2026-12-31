"""Gate G6's judge of the renderer's test scene (test-plan G6, RD-07): every cell's Direct3D 8 picture against its
SDL_GPU picture, under a limit per cell that comes from the cell's draw state alone and, where gfxpixel.py can calculate
the cell, a smaller one per pixel. The owner accepted the limits on 2026-12-29; gfxlimits.txt holds them, for one cell file
(eleven cells came with contract 1.11, accepted on 2026-12-30).
Another cell file gets no gate verdict, and limits that no longer come out as accepted are refused.

    python tools/harness/gfxjudge.py limits --cells CELLS                 the limit of every cell and what it is made of
    python tools/harness/gfxjudge.py limits --cells CELLS --store         the same in gfxlimits.txt's form
    python tools/harness/gfxjudge.py judge --cells CELLS PICTURES         the verdict per cell and for the scene
    python tools/harness/gfxjudge.py planted --cells CELLS PICTURES RENDER...
                                                                         every planted mistake has to be refused
    python tools/harness/gfxjudge.py own --cells CELLS PICTURES CLEAN RENDER...
                                                                         the same for TestBench's own mistakes
    python tools/harness/gfxjudge.py same --cells CELLS REFERENCE RENDER  two folders of SDL_GPU's pictures, to the byte

CELLS is EnB-Next's tests/gfx/cells.txt ("enb-gfxcells 1"). PICTURES is the folder `enb_gfx_judge judge --out` writes
("enb-gfxjudge 1": index.json and ID.d3d8.bmp, ID.sdl.bmp); the verdicts in its index are EnB-Next's own and are not
used. RENDER is a folder of `enb_gfx_judge render --backend sdl --fault NAME --out` ("enb-gfxscene 1").

A pixel passes when red, green and blue each differ by no more than its limit. Every pixel counts: no average,
no share of allowed misses, no pixel left out.

`planted` needs every kind of mistake in KINDS once, drawn in every cell from the source and on the card of PICTURES.

`own` needs every mistake in OWN_KINDS once, each folder named after its mistake, and CLEAN:
the same program's pictures without one, which must equal SDL_GPU's of PICTURES to the byte.

`same` compares a build of a client with its own earlier pictures (REFERENCE, the store's), the skipped cells too.
It says nothing about whether either is right: `judge` against Direct3D 8 does.

The cells in SKIPPED are not judged. Each is printed with its reason; none counts as passed.

Exit code: 0 every judged cell passes under the accepted limits (planted: every visible mistake but the five
in SEEN is refused; own: but those in OWN_SEEN and OWN_SEEN_BEFORE; same: all are equal), 1 not, 2 the input can't be judged.
"""
import argparse
import collections
import concurrent.futures
import hashlib
import json
import math
import os
import struct
import sys

import numpy as np

import gfxpixel

# The accepted limits: "name R,G,B SUM", SUM over the calculated limits of every pixel and colour ("-": not calculated).
# A change to this file is a change of the oracle: the owner's approval and an integrity review.
ACCEPTED = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gfxlimits.txt')
ACCEPTED_FORMAT = 'enb-gfxlimits 1'
CELLS_FORMAT = 'enb-gfxcells 1'
PICTURES_FORMAT = 'enb-gfxjudge 1'
RENDER_FORMAT = 'enb-gfxscene 1'
AXES = ('prim', 'layout', 'blend', 'atest', 'depth', 'cull', 'fog', 'light', 'misc', 's0', 's0tex', 's0coord',
        's0samp', 's1', 's1tex', 's1coord', 's1samp', 'fogdist', 'lights', 'world', 'bump', 'setup')
# Not judged, by the owner's decision of 2026-12-29: "The other types that are never used in the current client or art
# can be skipped", and equal fog distances are "to be corrected in our scene configurations, no exceptions built for it".
SKIPPED = {
    'cube_map': 'not used by the game or its art (owner, 2026-12-29)',
    'light_spot': 'not used by the client\'s code or the 2004 art (owner, 2026-12-29)',
    'fog_step': 'fog that starts and ends at the same distance is corrected in the scene configurations '
                '(owner, 2026-12-29)',
}
# Pixels of Direct3D 8's picture that lie outside the calculated range, on 2026-12-29. More of them, in any cell, mean
# that the picture is not the cell's drawing.
OUTSIDE = {'log187': 2, 'log377': 2, 'log405': 2}
# The mistakes of EnB-Next's tests/gfx/cells.cpp (faults_of) that the cell file with the accepted limits has.
KINDS = frozenset('''
    atest atest.func atest.ref blend blend.dst blend.src bump.matrix bump.offset bump.scale cull depth depth.bias depth.bias_more
    depth.func depth.write fog fog.range fogdist layout.diffuse layout.nrm layout.specular layout.uv0 layout.uv1
    layout.uv2 light light.amb light.dif light.emi lights lights.missing misc.fill misc.mask misc.spec prim
    s0.alpha.arg1 s0.alpha.arg2 s0.alpha.op s0.color.arg1 s0.color.arg2 s0.color.op s0coord.divide s0coord.matrix
    s0coord.source s0samp.mag s0samp.min s0samp.mip s0samp.u s0samp.v s0tex.bound s0tex.format s0tex.levels
    s1 s1.alpha.arg1 s1.alpha.arg2 s1.alpha.op s1.color.arg1 s1.color.arg2 s1.color.op s1coord.matrix s1coord.source
    s1samp.mag s1samp.min s1samp.mip s1samp.u s1samp.v s1tex.bound s1tex.format s1tex.levels setup.range
    setup.target setup.viewport world'''.split())
# The only planted mistakes that may pass: these pairs of mistake and cell, no more than the pixels and the largest step
# that the owner saw (owner, 2026-12-29). Contract 1.11 (owner, 2026-12-30) carries them over once, to the
# file of 790 cells, which leaves these cells and their limits as they were. The next cell file or other limits end them.
SEEN = {
    ('s1samp.min', 'log582'): (374, 5),
    ('s1samp.min', 'log660'): (545, 3),
    ('misc.spec', 'log341'): (84, 2),
    ('misc.spec', 'scaled_normals'): (29, 1),
    ('s1samp.mag', 'log341'): (5, 1),
}
# TestBench's own mistakes (gfxfaults.h, which says what each one does), chosen and listed before their runs.
OWN_KINDS = frozenset('''
    mat.blend.exchanged mat.blend.lost mat.alpha_test.edge mat.alpha_test.ref mat.depth.equal mat.depth.reversed
    mat.depth.write_lost mat.other.zbias_lost mat.cull.winding mat.fog.color mat.fog.start mat.lighting.ambient
    mat.lighting.color_vertex mat.lighting.diffuse_source mat.lighting.ambient_source
    mat.lighting.emissive_source mat.lighting.specular_source mat.color_write.reversed mat.color_write.lost
    mat.other.fill mat.other.texture_factor mat.other.specular mat.stage0.color_op mat.stage1.color_op
    mat.stage0.color_args mat.stage1.color_args mat.stage0.alpha_op mat.stage1.alpha_op mat.stage0.alpha_args
    mat.stage1.alpha_args mat.stage0.coordinates mat.stage1.coordinates mat.stage0.projected mat.stage0.address
    mat.stage0.wrap mat.stage1.wrap mat.stage0.min_filter mat.stage1.min_filter mat.stage1.min_point
    mat.stage0.mag_filter mat.stage0.mip_filter mat.stage1.mip_filter texm.stage0.transposed
    texm.stage1.transposed texm.stage0.no_move texm.stage1.no_move texm.exchanged lights.type lights.diffuse
    lights.ambient lights.specular lights.position lights.direction lights.range lights.attenuation
    lights.first_lost material.diffuse material.diffuse_alpha material.ambient material.specular
    material.emissive material.power bump.matrix_sign bump.matrix_lost bump.scale bump.offset viewport.y
    viewport.size viewport.min_z viewport.max_z target.frame target.frame_fitted target.lost tex.bgra8 tex.bgrx8
    tex.bgr565 tex.bgra5551 tex.bgrx5551 tex.bgra4444 tex.l8 tex.a8 tex.u8v8 tex.bc1 tex.bc2 tex.bc3 tex.mips
    tex.yuv'''.split())
# They change nothing in any cell, and each has a replacement: mat.color_write.lost and mat.stage1.min_point.
OWN_WITHOUT_EFFECT = frozenset(('mat.color_write.reversed', 'mat.stage1.min_filter'))
# The only ones of them that may pass, like SEEN: "The 20 new mistakes are accepted and pass." (owner, 2026-12-30).
OWN_SEEN = {
    ('mat.stage0.alpha_op', 'bias_range'): (875, 5),
    ('lights.diffuse', 'log022'): (1530, 3),
    ('lights.diffuse', 'log104'): (1441, 7),
    ('lights.diffuse', 'log287'): (907, 5),
    ('lights.diffuse', 'log499'): (1001, 3),
    ('lights.diffuse', 'log564'): (846, 3),
    ('lights.diffuse', 'bias_range'): (631, 11),
    ('lights.ambient', 'bias_range'): (836, 12),
    ('lights.position', 'log341'): (21, 2),
    ('material.diffuse', 'log022'): (1887, 3),
    ('material.diffuse', 'log341'): (17, 2),
    ('material.diffuse', 'log499'): (1299, 3),
    ('material.diffuse', 'bias_range'): (759, 10),
    ('material.diffuse_alpha', 'bias_range'): (875, 5),
    ('material.ambient', 'log341'): (12, 2),
    ('material.ambient', 'bias_range'): (849, 12),
    ('material.emissive', 'bias_range'): (791, 13),
    ('tex.bgr565', 'log341'): (3, 1),
    ('mat.stage1.min_point', 'log341'): (9, 3),
    ('mat.stage1.min_point', 'shadow_redrawn'): (63, 4),
}
# Two mistakes of SEEN as TestBench planted them, in the same cells and no larger than what the owner accepted there on 2026-12-29.
OWN_SEEN_BEFORE = {
    ('mat.other.specular', 'log341'): (2, 1),
    ('mat.other.specular', 'scaled_normals'): (29, 1),
    ('mat.stage1.min_point', 'log582'): (374, 5),
    ('mat.stage1.min_point', 'log660'): (545, 3),
}
# `same`: the SHA-256 of a stored reference's manifest.json, which names every picture and the cell file, and its folder in
# the store's inputs/gfx-refs. Another one needs the owner's approval (test plan 7.2).
REFERENCES = {
    '0ff84036c900b5a939734ab54f85dc95ab2fa3916f51755ef546bf3bb7994aa0': 'next-x64-d14eaa86d',
    '570c2c5f178a3946c0e0bc825c92e6d31aafca7c61ae94f3d2e6fa4a342c9322': 'next-x64-d14eaa86d-warp',
    '419faced3236fb248ae5464ded25f4af5d2d1ffb8032440cdfac8eddf6e47708': 'next-linux-3411dc3eb-lavapipe',
}
SIZE = 64
VISIBLE_PIXELS = 16             # a mistake is caught well when this many pixels are beyond twice the limit
ROUNDING = 1.2                  # Direct3D 12 allows each side 0.6 of a step when it rounds to 8 bits

# What a part of the state adds to E, in steps of 1/255 (gfxjudge.md, "Colour").
FORMAT_565 = 0.7
VERTEX = 0.1                    # the colour's slope / 256: over the patch no colour changes by more than 25 a pixel
LIGHTING = 0.5
SPECULAR = 1.0
FILTER = 2.0
MIPS = 1.0
FOG = 0.5


class Unjudgeable(Exception):
    pass


# --- the cell file --------------------------------------------------------------------------------------------------

def read_cells(path):
    """({id: {axis: text}}, {id: [(x, y, w, h, (r, g, b), steps)]}, sha256)"""
    try:
        with open(path, 'rb') as f:
            raw = f.read()
    except OSError as error:
        raise Unjudgeable(f'{path}: {error.strerror}') from error
    lines = raw.decode('utf-8').split('\n')
    if lines[0].strip() != CELLS_FORMAT:
        raise Unjudgeable(f'{path}: not "{CELLS_FORMAT}"')
    value, cells, expected = {}, {}, collections.defaultdict(list)
    for number, line in enumerate(lines[1:], 2):
        words = line.split()
        if not words:
            continue
        try:
            if words[0] == 'value':
                if words[1] not in AXES:
                    raise ValueError('unknown axis')
                value[words[1], int(words[2])] = line.split(None, 3)[3]
            elif words[0] == 'cell':
                numbers = [int(w) for w in words[3:]]
                if len(numbers) != len(AXES) or words[1] in cells:
                    raise ValueError('a cell needs one number per axis, and its own name')
                cells[words[1]] = {a: value[a, n] if n else '' for a, n in zip(AXES, numbers)}
            elif words[0] == 'expect':
                x, y, w, h = (int(v) for v in words[2:6])
                colour, _, steps = words[6].partition('~')
                if words[1] not in cells or min(x, y) < 0 or min(w, h) < 1 or max(x + w, y + h) > SIZE:
                    raise ValueError('no such cell, or outside the picture')
                expected[words[1]].append((x, y, w, h, tuple(bytes.fromhex(colour)), int(steps or 0)))
            elif words[0] not in ('reason', 'blind'):
                raise ValueError('unknown line')
        except (ValueError, KeyError, IndexError) as error:
            raise Unjudgeable(f'{path}:{number}: {error}') from error
    return cells, dict(expected), hashlib.sha256(raw).hexdigest()


# --- the limit ------------------------------------------------------------------------------------------------------

def _operation(text):
    """'MODULATE2X(TEXTURE,CURRENT)' -> ('MODULATE2X', ['TEXTURE', 'CURRENT'])"""
    name, _, rest = text.strip().partition('(')
    return name, [a for a in rest.rstrip(')').split(',') if a]


def _texture_error(cell, stage, parts):
    texture, sampler = cell[f's{stage}tex'], cell[f's{stage}samp']
    if not texture or texture == 'NO TEXTURE':
        return 0.0
    error = 0.0
    if texture.split()[0] in ('R5G6B5', 'A1R5G5B5', 'X1R5G5B5'):
        error += FORMAT_565
        parts.append(f's{stage} 5-bit format {FORMAT_565}')
    if 'LINEAR' in sampler.split(' mip=')[0] or 'ANISO' in sampler:
        error += FILTER
        parts.append(f's{stage} filter {FILTER:g}')
    if ' mips' in texture and 'mip=LINEAR' in sampler:
        error += MIPS
        parts.append(f's{stage} mip levels {MIPS:g}')
    return error


def _combine(name, a, b, texture, current):
    """The error of a combiner step. a and b: its arguments' errors; texture and current: (colour, alpha) errors."""
    if name == 'SELECTARG1':
        return a
    if name == 'SELECTARG2':
        return b
    if name in ('MODULATE', 'ADD', 'ADDSMOOTH', 'ADDSIGNED', 'SUBTRACT'):
        return a + b
    if name in ('MODULATE2X', 'ADDSIGNED2X'):
        return 2 * (a + b)
    if name == 'BLENDCURRENTALPHA':
        return max(a, b) + current[1]
    if name == 'BLENDTEXTUREALPHA':
        return max(a, b) + texture[1]
    if name == 'MODULATEALPHA_ADDCOLOR':        # a + alpha of a * b
        return a + b + current[1]
    if name == 'DOTPRODUCT3':                   # 4 * the sum of three products of halves
        return 6 * (a + b)
    raise Unjudgeable(f'no rule for the combiner step {name}')


_FACTOR = {'ZERO': 0.0, 'ONE': 0.0, 'SRCCOLOR': 'colour', 'INVSRCCOLOR': 'colour', 'SRCALPHA': 'alpha',
           'INVSRCALPHA': 'alpha'}


def limit_of(cell):
    """(limit for (red, green, blue), the parts). From the state alone: no picture is read."""
    parts, cap, doubled = [], 1, 1
    lit = cell['light'] not in ('', 'off')
    vertex = 'diffuse' in cell['layout']
    diffuse = (LIGHTING if lit else 0.0) + (VERTEX if vertex else 0.0)
    if lit:
        cap += 1
        parts.append(f'lighting {LIGHTING:g}')
    if vertex:
        cap += 1
        parts.append(f'vertex colour {VERTEX:g}')
    specular = SPECULAR if 'spec=1' in cell['misc'] or 'SPECULAR' in cell['s0'] + cell['s1'] else 0.0
    if specular:
        cap += 1
        parts.append(f'specular {SPECULAR:g}')
    current = (diffuse, diffuse)
    filtered = mips = False
    for stage in (0, 1):
        text = cell[f's{stage}']
        if not text or text == 'DISABLE':
            break
        halves = dict(h.strip().split(' ', 1) for h in text.split(';'))
        used = 'TEXTURE' in text or 'BUMPENVMAP' in text
        error = _texture_error(cell, stage, parts) if used else 0.0
        filtered |= any('filter' in p for p in parts)
        mips |= any('mip levels' in p for p in parts)
        texture, was = (error, error), current
        result = []
        for index, half in enumerate(('color', 'alpha')):
            name, arguments = _operation(halves[half])
            if name.startswith('BUMPENVMAP'):   # moves the next stage's coordinates; its own colour is CURRENT
                result.append(was[index])
                continue
            known = {'TEXTURE': texture[index], 'CURRENT': was[index], 'DIFFUSE': diffuse, 'TFACTOR': 0.0,
                     'SPECULAR': specular}
            a, b = (known[x] for x in arguments) if len(arguments) == 2 else (known[arguments[0]],) * 2
            result.append(_combine(name, a, b, texture, was))
            if half == 'color' and name in ('MODULATE2X', 'ADDSIGNED2X'):
                doubled = 2
                parts.append(f's{stage} doubles')
        current = tuple(result)
    error = current[0] + (specular if 'spec=1' in cell['misc'] else 0.0)
    if filtered:
        cap += 2
    if mips:
        cap += 1
    if cell['fog'] not in ('', 'off'):
        cap += 1
        error += FOG
        parts.append(f'fog {FOG:g}')
    source_counts = True
    if cell['blend'] not in ('', 'off'):
        source, target = cell['blend'].split(',')[:2]
        for factor in (source, target):
            if factor not in _FACTOR:
                raise Unjudgeable(f'no rule for the blend factor {factor}')
        of = {'colour': error, 'alpha': current[1], 0.0: 0.0}
        # source * factor + target * factor; the picture behind is a vertex colour of its own
        behind = 0.0 if target == 'ZERO' else VERTEX
        blended = (0.0 if source == 'ZERO' else error + of[_FACTOR[source]]) + behind + of[_FACTOR[target]]
        source_counts = not (source == 'ZERO' and target in ('ZERO', 'ONE'))
        parts.append(f'blend {source},{target}')
        error, cap = blended, cap + 1
    exact = not source_counts or error == 0
    limit = 0 if exact else min(math.floor(error + ROUNDING), cap * doubled)
    parts.append(f'E {error:.1f}, cap {cap * doubled}')
    mask = 15
    for word in cell['misc'].split():
        if word.startswith('mask='):
            mask = int(word[5:])
    return tuple(limit if mask & bit else 0 for bit in (1, 2, 4)), parts


# --- pictures -------------------------------------------------------------------------------------------------------

def read_bmp(folder, name, sha256):
    """The picture as bytes, red, green, blue, top row first."""
    if os.path.basename(name) != name:
        raise Unjudgeable(f'{name}: not a plain file name')
    try:
        with open(os.path.join(folder, name), 'rb') as f:
            raw = f.read()
    except OSError as error:
        raise Unjudgeable(f'{name}: {error.strerror}') from error
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise Unjudgeable(f'{name}: not the file of its index (SHA-256)')
    try:
        offset, = struct.unpack_from('<I', raw, 10)
        width, height, _, bits, packed = struct.unpack_from('<iiHHI', raw, 18)
    except struct.error as error:
        raise Unjudgeable(f'{name}: cut off') from error
    if raw[:2] != b'BM' or width != SIZE or abs(height) != SIZE or bits not in (24, 32) or packed not in (0, 3):
        raise Unjudgeable(f'{name}: not a {SIZE} x {SIZE} bitmap of 24 or 32 bits')
    step, line = bits // 8, (SIZE * bits // 8 + 3) // 4 * 4
    if len(raw) < offset + line * SIZE:
        raise Unjudgeable(f'{name}: cut off')
    out = bytearray(SIZE * SIZE * 3)
    for y in range(SIZE):
        at = offset + line * (SIZE - 1 - y if height > 0 else y)
        row = raw[at:at + SIZE * step]
        for channel in range(3):
            out[y * SIZE * 3 + channel:(y + 1) * SIZE * 3:3] = row[2 - channel::step]
    return bytes(out)


def _index(folder, name, wanted):
    try:
        with open(os.path.join(folder, name), encoding='utf-8') as f:
            index = json.load(f)
    except (OSError, ValueError) as error:
        raise Unjudgeable(f'{folder}: {name}: {error}') from error
    if not isinstance(index, dict) or index.get('format') != wanted:
        raise Unjudgeable(f'{folder}: {name} is not "{wanted}"')
    return index


def _files(folder, entries, cells, kinds):
    """{id: the entry's pictures}, every cell once and each picture under its own name"""
    out = {}
    try:
        for entry in entries:
            name = entry['id']
            if name in out:
                raise Unjudgeable(f'{folder}: {name} twice')
            files = [entry[k] if k else entry for k in kinds]
            for kind, file in zip(kinds, files):
                if file['file'] != (f'{name}.{kind}.bmp' if kind else f'{name}.bmp'):
                    raise Unjudgeable(f'{folder}: {name}: {file["file"]} is not the name of its picture')
            out[name] = tuple(read_bmp(folder, file['file'], file['sha256']) for file in files)
    except (KeyError, TypeError) as error:
        raise Unjudgeable(f'{folder}: an entry of its index is incomplete ({error!r})') from error
    if set(out) != set(cells):
        raise Unjudgeable(f'{folder}: {len(set(cells) - set(out))} cells missing, '
                          f'{len(set(out) - set(cells))} unknown')
    return out


def _made(folder, revision, side, card=True):
    """(revision, card, driver version) of SDL_GPU's pictures: Direct3D 12, on a card. With card=False also from Vulkan
    or a software renderer, for a comparison with a renderer's own pictures; never for a verdict."""
    made = revision, side.get('device'), side.get('driver_version')
    if not all(made):
        raise Unjudgeable(f'{folder}: revision, card or driver version is not in its index')
    if not card:
        return made
    if side.get('driver') != 'direct3d12':
        raise Unjudgeable(f'{folder}: SDL_GPU\'s pictures are not from Direct3D 12')
    if 'Microsoft Basic Render' in made[1]:
        raise Unjudgeable(f'{folder}: not drawn by a card')
    return made


def read_pictures(folder, cells, sha256):
    """({id: (d3d8, sdl)}, (revision, card, driver version)) of a judge's folder: complete, of this cell file, both
    from the same card."""
    index = _index(folder, 'index.json', PICTURES_FORMAT)
    if index.get('cells_sha256') != sha256:
        raise Unjudgeable(f'{folder}: made with another cell file')
    if index.get('modified') is not False:
        raise Unjudgeable(f'{folder}: made from uncommitted source')
    d3d8, sdl = index.get('d3d8') or {}, index.get('sdl') or {}
    runtime = d3d8.get('runtime') or {}
    if runtime.get('system') is not True or runtime.get('hooked_by'):
        raise Unjudgeable(f'{folder}: its Direct3D 8 is not the system\'s own')
    made = _made(folder, index.get('revision'), sdl)
    if (d3d8.get('device'), d3d8.get('driver_version')) != made[1:]:
        raise Unjudgeable(f'{folder}: its two pictures are not from the same card and driver')
    return _files(folder, index.get('cells'), cells, ('d3d8', 'sdl')), made


def pixels(picture):
    return np.frombuffer(picture, np.uint8).reshape(SIZE, SIZE, 3).astype(int)


def calculated(cell):
    """(limits per pixel, what they were calculated from, None) or (None, None, why not). No picture is read."""
    try:
        found = gfxpixel.calculate(cell, sys.modules[__name__], _operation)
    except gfxpixel.NotCovered as reason:
        return None, None, str(reason)
    own = np.array(limit_of(cell)[0])
    return np.minimum(own, np.floor(gfxpixel.errors(found, sys.modules[__name__]) + ROUNDING)).astype(int), found, None


def _stored(work):
    name, cell = work
    smaller = calculated(cell)[0]
    return name, f'{",".join(map(str, limit_of(cell)[0]))} {"-" if smaller is None else int(smaller.sum())}'


def stored_form(cells, jobs):
    """{name: a line of gfxlimits.txt without the name}"""
    if jobs < 2:
        return dict(map(_stored, cells.items()))
    with concurrent.futures.ProcessPoolExecutor(jobs) as pool:
        return dict(pool.map(_stored, cells.items(), chunksize=8))


def accepted(cells, sha256, jobs):
    """None if these judged cells have the accepted limits, else why there is no gate verdict. Limits that differ from
    the accepted ones for the same cell file can't be judged."""
    with open(ACCEPTED, encoding='utf-8') as f:
        lines = f.read().splitlines()
    head = lines[0].split()
    if ' '.join(head[:2]) != ACCEPTED_FORMAT:
        raise Unjudgeable(f'{ACCEPTED}: not "{ACCEPTED_FORMAT}"')
    if head[2] != sha256:
        return 'no limits are accepted for this cell file'
    known = dict(line.split(' ', 1) for line in lines[1:] if line)
    now = stored_form(cells, jobs)
    other = sorted(n for n in known.keys() | now.keys() if known.get(n) != now.get(n))
    if other:
        raise Unjudgeable(f'the limits are not the accepted ones in {len(other)} cells: {", ".join(other[:10])}')
    return None


def limits_of(cell, d3d8):
    """(limit per pixel and colour, None or why the cell's own limit holds everywhere, pixels that keep it)

    gfxpixel.py's errors never raise the cell's limit. Direct3D 8's picture decides one thing only: where it lies
    outside the calculated range, the calculation doesn't describe the drawing and the pixel keeps the cell's limit.
    """
    own = np.broadcast_to(np.array(limit_of(cell)[0]), (SIZE, SIZE, 3))
    smaller, found, reason = calculated(cell)
    if reason:
        return own, reason, SIZE * SIZE
    unlike = gfxpixel.outside(found, pixels(d3d8))
    return np.where(unlike[..., None], own, smaller), None, int(unlike.sum())


def _limits(work):
    name, cell, d3d8 = work
    return name, limits_of(cell, d3d8)


def all_limits(cells, pictures, jobs):
    work = [(name, cell, pictures[name][0]) for name, cell in cells.items()]
    if jobs < 2:
        return dict(map(_limits, work))
    with concurrent.futures.ProcessPoolExecutor(jobs) as pool:
        return dict(pool.map(_limits, work, chunksize=8))


def compare(a, b, limit):
    """(pixels beyond the limit, pixels beyond twice the limit, pixels that differ, largest step). limit: for red, green
    and blue, or those of every pixel"""
    if a == b:
        return 0, 0, 0, 0
    steps, limit = np.abs(pixels(a) - pixels(b)), np.asarray(limit)
    return (int((steps > limit).any(-1).sum()), int((steps > 2 * limit).any(-1).sum()), int(steps.any(-1).sum()),
            int(steps.max()))


def answer_missed(picture, expected):
    """Pixels of a cell with a computed answer that are not the answer."""
    wrong = 0
    for x, y, w, h, colour, steps in expected:
        for row in range(y, y + h):
            for column in range(x, x + w):
                at = (row * SIZE + column) * 3
                wrong += any(abs(picture[at + c] - colour[c]) > steps for c in range(3))
    return wrong


def _span(limit):
    low, high = int(np.max(limit, -1).min()), int(np.max(limit))
    return str(high) if low == high else f'{low} to {high}'


def strayed(limits):
    """{cell: pixels of Direct3D 8's picture outside the calculated range, where there are more than on record}"""
    return {n: out for n, (_, reason, out) in limits.items() if not reason and out > OUTSIDE.get(n, 0)}


def judge_cell(cell, expected, pair, limit=None):
    """(verdict, text): PASS or FAIL. limit: limits_of()'s, if it is known already"""
    if limit is None:
        limit = limits_of(cell, pair[0])[0]
    over, _, differ, most = compare(*pair, limit)
    for name, picture in zip(('Direct3D 8', 'SDL_GPU'), pair):
        wrong = answer_missed(picture, expected)
        if wrong:
            return 'FAIL', f'{name}: {wrong} pixels are not the computed answer'
    seen = f'limit {_span(limit)}: {over} pixels over it, {differ} differ, by at most {most}'
    return ('FAIL' if over else 'PASS'), seen


def judged(cells):
    """(the cells that are judged, the names of the skipped ones)"""
    return {n: c for n, c in cells.items() if n not in SKIPPED}, [n for n in cells if n in SKIPPED]


# --- commands -------------------------------------------------------------------------------------------------------

def command_limits(args):
    cells, _, sha256 = read_cells(args.cells)
    if args.store:
        print(f'{ACCEPTED_FORMAT} {sha256}')
        for name, text in stored_form(judged(cells)[0], args.jobs).items():
            print(name, text)
        return 0
    print(f'# limits, cells {sha256}')
    count = collections.Counter()
    for name, cell in cells.items():
        if name in SKIPPED:
            print(f'{name}\tSKIPPED\t{SKIPPED[name]}')
            continue
        limit, parts = limit_of(cell)
        count[max(limit)] += 1
        print(f'{name}\t{",".join(map(str, limit))}\t{"; ".join(parts)}')
    print('# cells per limit: ' + ', '.join(f'{k}: {v}' for k, v in sorted(count.items())))
    return 0


def command_judge(args):
    cells, expected, sha256 = read_cells(args.cells)
    pictures, made = read_pictures(args.pictures, cells, sha256)
    cells, skipped = judged(cells)
    without = accepted(cells, sha256, args.jobs)
    limits = all_limits(cells, pictures, args.jobs)
    stray = strayed(limits)
    count = collections.Counter()
    print('pictures of EnB-Next %s, %s, driver %s' % made)
    for name in skipped:
        print(f'SKIPPED {name}: {SKIPPED[name]}')
    for name, cell in cells.items():
        verdict, text = judge_cell(cell, expected.get(name, ()), pictures[name], limits[name][0])
        if name in stray:
            text = f'Direct3D 8\'s picture is not the calculated drawing in {stray[name]} pixels; {text}'
            verdict = 'FAIL'
        count[verdict] += 1
        if verdict != 'PASS' or args.all:
            print(f'{verdict} {name}: {text}')
    flat = [n for n, (a, _) in pictures.items() if n in cells and a == a[:3] * (SIZE * SIZE)]
    if flat:
        print(f'one single colour in Direct3D 8\'s picture, so they show little: {", ".join(flat)}')
    kept = collections.Counter(reason for _, reason, _ in limits.values() if reason)
    unlike = {n: count for n, (_, reason, count) in limits.items() if not reason and count}
    print(f'limits per pixel in {len(cells) - sum(kept.values())} cells; the cell\'s own limit in {sum(kept.values())}: '
          + ', '.join(f'{k} {v}' for k, v in kept.most_common()))
    if unlike:
        print('pixels outside the calculated range, which keep the cell\'s limit: '
              + ', '.join(f'{n} {c}' for n, c in unlike.items()))
    good = 0 < count['PASS'] == len(cells)
    word = f'NO GATE VERDICT, {without};' if without else 'PASS' if good else 'FAIL'
    print(f'gfxjudge: {word} {count["PASS"]} of {len(cells)} judged cells pass, {count["FAIL"]} fail; '
          f'{len(skipped)} skipped')
    return 0 if good and not without else 1


def planted_in(work):
    """One RENDER folder: (fault, visible, well refused, [refused cells], [(cell, limit, pixels, step) not refused])"""
    folder, cells, expected, sha256, pictures, limits, made = work
    index = _index(folder, 'manifest.json', RENDER_FORMAT)
    if index.get('cells_sha256') != sha256 or index.get('backend') != 'sdl' or not index.get('fault'):
        raise Unjudgeable(f'{folder}: not SDL_GPU\'s pictures of these cells with a planted mistake')
    if index.get('modified') is not False:
        raise Unjudgeable(f'{folder}: made from uncommitted source')
    if _made(folder, index.get('revision'), index) != made:
        raise Unjudgeable(f'{folder}: not from the revision, card and driver of the pictures')
    return index['fault'], *caught_in(folder, index, cells, expected, pictures, limits)


def caught_in(folder, index, cells, expected, pictures, limits):
    visible, well, refused, passed = 0, 0, [], []
    for name, (wrong,) in _files(folder, index.get('cells'), pictures, ('',)).items():
        if name not in cells:
            continue                            # skipped
        right, clean = pictures[name]
        if wrong == clean:
            continue                            # does not apply to the cell, or changes nothing in it
        visible += 1
        limit = limits[name][0]
        over, twice, _, _ = compare(right, wrong, limit)
        if over or answer_missed(wrong, expected.get(name, ())):
            refused.append(name)
            well += twice >= VISIBLE_PIXELS
        else:
            passed.append((name, _span(limit), *compare(clean, wrong, limit)[2:]))
    return visible, well, refused, passed


def command_planted(args):
    """A mistake is visible in a cell when SDL_GPU's picture with it differs from the one without it at all."""
    cells, expected, sha256 = read_cells(args.cells)
    pictures, made = read_pictures(args.pictures, cells, sha256)
    cells, skipped = judged(cells)
    without = accepted(cells, sha256, args.jobs)
    limits = all_limits(cells, pictures, args.jobs)
    stray = strayed(limits)
    if stray:
        raise Unjudgeable(f'Direct3D 8\'s picture is not the calculated drawing in {", ".join(stray)}')
    print('pictures of EnB-Next %s, %s, driver %s' % made)
    work = [(folder, cells, expected, sha256, pictures, limits, made) for folder in args.renders]
    if args.jobs > 1:
        with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
            results = list(pool.map(planted_in, work))
    else:
        results = [planted_in(w) for w in work]
    kinds = collections.Counter(r[0] for r in results)
    twice = sorted(k for k, n in kinds.items() if n > 1)
    if twice:
        raise Unjudgeable(f'the same mistake twice: {", ".join(twice)}')
    for what, names in (('missing', KINDS - set(kinds)), ('not known', set(kinds) - KINDS)):
        if names:
            print(f'kinds of mistake that are {what}: {", ".join(sorted(names))}')
            without = without or 'the mistakes are not the full set'
    never, seen, caught, passed = set(cells), 0, 0, []
    for fault, visible, well, refused, missed in results:
        never -= set(refused)
        seen += visible
        caught += len(refused)
        passed += [(fault, *m) for m in missed]
        print(f'{fault}: visible in {visible} cells, refused in {len(refused)}, '
              f'{well} of them with {VISIBLE_PIXELS} pixels beyond twice the limit')
    open_ = 0
    for fault, name, limit, pixels_, step in passed:
        seen_pixels, seen_step = SEEN.get((fault, name), (0, 0))
        known = pixels_ <= seen_pixels and step <= seen_step
        open_ += not known
        print(f'NOT REFUSED {fault} in {name}: limit {limit}, the mistake changes {pixels_} pixels by at most {step}'
              + (' (accepted by the owner, 2026-12-29)' if known else ''))
    if never:
        print(f'no mistake is refused in {len(never)} cells: {", ".join(sorted(never))}')
    good = seen > 0 and not open_ and not never
    word = f'NO GATE VERDICT, {without};' if without else 'PASS' if good else 'FAIL'
    print(f'gfxjudge planted: {word} {seen} visible mistakes, {caught} refused, '
          f'{len(passed)} not ({len(passed) - open_} of them accepted), {len(never)} cells without a refusal; {len(skipped)} cells skipped')
    return 0 if good and not without else 1


def own_index(folder, sha256, made):
    """The manifest of a program with gfxfaults.h in it, and that program: (revision, SHA-256)"""
    index = _index(folder, 'manifest.json', RENDER_FORMAT)
    if index.get('cells_sha256') != sha256 or index.get('backend') != 'sdl' or index.get('fault') is not None:
        raise Unjudgeable(f'{folder}: not SDL_GPU\'s pictures of these cells, or with a mistake of EnB-Next')
    if index.get('modified') is not True:
        raise Unjudgeable(f'{folder}: from unchanged source, so without a mistake of TestBench')
    program = index.get('revision'), index.get('runner_sha256')
    if _made(folder, program[0], index)[1:] != made[1:] or not program[1]:
        raise Unjudgeable(f'{folder}: not from the card and driver of the pictures, or from an unnamed program')
    return index, program


def own_drawing(folder, index):
    """What a manifest says was drawn, in any order, the skipped cells too. `own_in` checks it against the files."""
    entries = index.get('cells')
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise Unjudgeable(f'{folder}: manifest.json has no list of cells')
    return frozenset((str(e.get('id')), str(e.get('sha256')).lower()) for e in entries)


def own_in(work):
    folder, cells, expected, sha256, pictures, limits, made, program = work
    index, by = own_index(folder, sha256, made)
    if by != program:
        raise Unjudgeable(f'{folder}: not from the program of the pictures without a mistake')
    return os.path.basename(os.path.normpath(folder)), *caught_in(folder, index, cells, expected, pictures, limits)


def command_own(args):
    """TestBench's own mistakes: every one that shows is refused in a cell, and passes in none but those accepted."""
    cells, expected, sha256 = read_cells(args.cells)
    pictures, made = read_pictures(args.pictures, cells, sha256)
    cells, skipped = judged(cells)
    without = accepted(cells, sha256, args.jobs)
    limits = all_limits(cells, pictures, args.jobs)
    stray = strayed(limits)
    if stray:
        raise Unjudgeable(f'Direct3D 8\'s picture is not the calculated drawing in {", ".join(stray)}')
    index, program = own_index(args.clean, sha256, made)
    clean = _files(args.clean, index.get('cells'), pictures, ('',))
    other = sorted(n for n, (picture,) in clean.items() if picture != pictures[n][1])
    if other:
        raise Unjudgeable(f'{args.clean}: without a mistake {len(other)} pictures differ: {", ".join(other[:10])}')
    names = [os.path.basename(os.path.normpath(folder)) for folder in args.renders]
    twice = sorted(k for k, n in collections.Counter(names).items() if n > 1)
    if twice:
        raise Unjudgeable(f'the same mistake twice: {", ".join(twice)}')
    print('pictures of EnB-Next %s, %s, driver %s' % made)
    print('mistakes drawn by EnB-Next %s with gfxfaults.h, program %s' % program)
    for what, kinds in (('missing', OWN_KINDS - set(names)), ('not known', set(names) - OWN_KINDS)):
        if kinds:
            print(f'mistakes that are {what}: {", ".join(sorted(kinds))}')
            without = without or 'the mistakes are not the full set'
    work = [(folder, cells, expected, sha256, pictures, limits, made, program) for folder in args.renders]
    unchanged = own_drawing(args.clean, index)
    drawn = collections.defaultdict(list)       # only a folder's name says which mistake it has: no two may be one render
    for folder, name in zip(args.renders, names):
        drawn[own_drawing(folder, own_index(folder, sha256, made)[0])].append(name)
    idle = drawn.pop(unchanged, [])
    copies = sorted(', '.join(sorted(same)) for same in drawn.values() if len(same) > 1)
    if copies:
        raise Unjudgeable(f'different mistakes with the same pictures: {"; ".join(copies)}')
    if args.jobs > 1:
        with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
            results = list(pool.map(own_in, work))
    else:
        results = [own_in(w) for w in work]
    seen, caught, known, open_, bad, shown = 0, 0, 0, 0, [], []
    for fault, visible, well, refused, missed in results:
        seen += visible
        caught += len(refused)
        print(f'{fault}: visible in {visible} cells, refused in {len(refused)}, '
              f'{well} of them with {VISIBLE_PIXELS} pixels beyond twice the limit')
        if fault in OWN_WITHOUT_EFFECT:
            if fault not in idle:
                shown.append(fault)             # the gate lets it go uncaught because it changes nothing
        elif not refused:
            bad.append(fault)
        for name, limit, pixels_, step in missed:
            most, largest = {**OWN_SEEN, **OWN_SEEN_BEFORE}.get((fault, name), (0, 0))
            good = pixels_ <= most and step <= largest
            known += good
            open_ += not good
            print(f'NOT REFUSED {fault} in {name}: limit {limit}, the mistake changes {pixels_} pixels by at most {step}'
                  + (' (accepted by the owner)' if good else ''))
    if bad:
        print(f'refused in no cell: {", ".join(sorted(bad))}')
    if shown:
        print(f'listed as without effect, but they change a picture: {", ".join(sorted(shown))}')
    good = seen > 0 and not open_ and not bad and not shown
    word = f'NO GATE VERDICT, {without};' if without else 'PASS' if good else 'FAIL'
    print(f'gfxjudge own: {word} {len(results)} mistakes, {seen} visible pictures, {caught} refused, '
          f'{known + open_} not ({known} of them accepted); {len(skipped)} cells skipped')
    return 0 if good and not without else 1


def own_pictures(folder, cells, sha256):
    """({id: the SHA-256 of its file}, (revision, card, driver version), the graphics interface) of a renderer's pictures
    without a mistake, from a card or a software renderer"""
    index = _index(folder, 'manifest.json', RENDER_FORMAT)
    if index.get('cells_sha256') != sha256 or index.get('backend') != 'sdl' or index.get('fault') is not None:
        raise Unjudgeable(f'{folder}: not SDL_GPU\'s pictures of these cells, or with a planted mistake')
    if index.get('modified') is not False:
        raise Unjudgeable(f'{folder}: made from uncommitted source')
    made = _made(folder, index.get('revision'), index, card=False)
    _files(folder, index.get('cells'), cells, ('',))        # complete, and each file is the one its entry names
    return {entry['id']: entry['sha256'] for entry in index['cells']}, made, index.get('driver')


def command_same(args):
    """Whether a renderer draws every cell as it once did, to the byte. No verdict of gate G6."""
    cells, _, sha256 = read_cells(args.cells)
    before, made, api = own_pictures(args.pictures, cells, sha256)
    with open(os.path.join(args.pictures, 'manifest.json'), 'rb') as f:
        stored = REFERENCES.get(hashlib.sha256(f.read()).hexdigest())
    if not stored:
        raise Unjudgeable(f'{args.pictures}: not a stored reference')
    now, by, now_api = own_pictures(args.render, cells, sha256)
    if by[1:] != made[1:] or now_api != api:
        raise Unjudgeable(f'{args.render}: not from the card and driver of the reference')
    print(f'reference {stored}: ' + 'EnB-Next %s, %s, driver %s' % made)
    print('compared:  EnB-Next %s, %s, driver %s' % by)
    other = sorted(name for name in cells if now[name] != before[name])
    for name in other:
        print(f'DIFFERENT {name}')
    print(f'gfxjudge same: {"DIFFERENT" if other else "SAME"} {len(cells) - len(other)} of {len(cells)} pictures equal '
          'to the byte')
    return 1 if other else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    for name, function in (('limits', command_limits), ('judge', command_judge), ('planted', command_planted),
                           ('own', command_own), ('same', command_same)):
        sub = commands.add_parser(name)
        sub.set_defaults(function=function)
        sub.add_argument('--cells', required=True)
        if name != 'limits':
            sub.add_argument('pictures')
        if name == 'judge':
            sub.add_argument('--all', action='store_true', help='print the cells that pass, too')
        if name == 'own':
            sub.add_argument('clean')
        if name == 'same':
            sub.add_argument('render')
        if name in ('planted', 'own'):
            sub.add_argument('renders', nargs='+')
        if name == 'limits':
            sub.add_argument('--store', action='store_true', help="gfxlimits.txt's form")
        sub.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args(argv)
    try:
        return args.function(args)
    except Unjudgeable as error:
        print(f'gfxjudge: CAN\'T JUDGE: {error}')
        return 2


if __name__ == '__main__':
    sys.exit(main())
