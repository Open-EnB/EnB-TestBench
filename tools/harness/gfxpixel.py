"""A limit per pixel for gfxjudge.py: how far two correct renderers may differ in each pixel of a cell that draws the
scene's patch. For every pixel this calculates the lowest and the highest value each colour can have there, from the
scene's own geometry, textures, lights and draw state (EnB-Next's tests/gfx/scene.cpp), and carries the errors of
gfxjudge.py's rules along with those ranges: a texture whose texels are nearly alike under a pixel can hardly be
filtered wrongly there, and a dark factor makes the other factor's error small.

No picture goes into a range or an error. It can only make a cell's limit smaller. A cell it does not cover raises
NotCovered and keeps the cell's limit (gfxjudge.md lists them).
"""
import functools
import math

import numpy as np

N = 64                          # pixels of a picture's side
SIDE = 5                        # points of the patch's side
DECODE = 1.5 / 255              # a card may round a compressed block's steps between its end colours
LEVEL_MARGIN = 0.1              # and choose the mip level a little differently
FOG_MARGIN = 0.004
ACROSS = (-.25, -.08, .1, .4, 1.5)
BEND = (-.6, -.12, 0, .12, .6)
FIVE_BITS = ('R5G6B5', 'A1R5G5B5', 'X1R5G5B5')


class NotCovered(Exception):
    pass


def _round(value, most):
    return np.floor(np.clip(value, 0, 1) * most + .5)


# --- the patch ------------------------------------------------------------------------------------------------------

@functools.lru_cache(None)
def patch():
    """(positions, normals, colours, texture coordinates, screen x, screen y) of the 25 points"""
    position, normal, colour, uv = [], [], [], []
    for j in range(SIDE):
        for i in range(SIDE):
            u, v, s, t = i / 4, j / 4, ACROSS[i], ACROSS[j]
            x, y, bend, tilt = u * 2 - 1, 1 - v * 2, BEND[i], -BEND[j]
            position.append((x * 1.05, y * 1.05, 3.4 - .4 * (1 - x * x) * (1 - y * y)))
            normal.append((bend, tilt, -math.sqrt(1 - bend * bend - tilt * tilt)))
            colour.append([_round(c, 255) / 255 for c in (1 - .6 * v, .3 + .6 * u, .4 + .5 * v, .25 + .75 * u)])
            uv.append(((s, t), (1 - t, s * .9), (s * .7 + t * .3, t * .8)))
    position, normal, colour, uv = (np.array(a, float) for a in (position, normal, colour, uv))
    scale = N / 2 * 2.6 / position[:, 2]
    return position, normal, colour, uv, N / 2 + scale * position[:, 0], N / 2 - scale * position[:, 1]


def _barycentric(corner, x, y):
    """Weights of a triangle's corners at (x, y). corner: three points of the patch, or an array of them a pixel."""
    sx, sy = patch()[4:]
    a, b, c = np.moveaxis(np.asarray(corner), -1, 0)
    size = (sy[b] - sy[c]) * (sx[a] - sx[c]) + (sx[c] - sx[b]) * (sy[a] - sy[c])
    size = np.where(size == 0, 1, size)
    u = ((sy[b] - sy[c]) * (x - sx[c]) + (sx[c] - sx[b]) * (y - sy[c])) / size
    v = ((sy[c] - sy[a]) * (x - sx[c]) + (sx[a] - sx[c]) * (y - sy[c])) / size
    return np.stack([u, v, 1 - u - v], -1)


@functools.lru_cache(None)
def raster():
    """(the three points of each pixel's triangle, whether there is one). A pixel's centre lies on whole numbers."""
    y, x = np.mgrid[0:N, 0:N].astype(float)
    corners, covered = np.zeros((N, N, 3), int), np.zeros((N, N), bool)
    for j in range(SIDE - 1):
        for i in range(SIDE - 1):
            a, b, c, d = j * SIDE + i, j * SIDE + i + 1, (j + 1) * SIDE + i, (j + 1) * SIDE + i + 1
            for triangle in ((c, a, d), (a, b, d)) if i == 1 else ((a, c, b), (c, d, b)):
                # On an edge Direct3D gives the pixel to the triangle whose left or top edge it is.
                inside = (_barycentric(triangle, x + 1e-6, y + 1e-7).min(-1) >= 0) & ~covered
                covered |= inside
                corners[inside] = triangle
    return corners, covered


def interpolate(values, dy=0, dx=0):
    """The points' values at each pixel, correct in perspective; (dy, dx): its own triangle continued to a neighbour"""
    corners, _ = raster()
    y, x = np.mgrid[0:N, 0:N].astype(float)
    weight = _barycentric(corners, x + dx, y + dy) / patch()[0][:, 2][corners]
    total = weight.sum(-1, keepdims=True)
    weight = weight / np.where(np.abs(total) < 1e-30, 1e-30, total)
    return np.einsum('yxk,yxkc->yxc', weight, np.asarray(values)[corners])


# --- textures -------------------------------------------------------------------------------------------------------

def _texel(x, y, size, level, stage, look, gradient):
    """scene.cpp's wave() or gradient() with level_color(), before the format; x and y may lie outside the level"""
    x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
    if gradient:
        light = np.maximum(x / size - .5, 0)
        texel = np.stack([light, light, light, np.ones_like(light)], -1)
    else:
        u, v, k = x / size * 4.6 + .7 * look, y / size * 4.6 + 1.1 * look, 1.3 if stage else 1.
        fine = np.where((x + y) % 2 != 0, .16, -.16)
        texel = np.stack([.5 + .34 * np.sin(k * u + v) + fine, .5 + .34 * np.cos(k * v) - fine,
                          .5 + .34 * np.sin(v - u) + fine, .5 + .5 * np.cos(u + k * v) + fine], -1)
    if level == 0:
        return texel
    own = np.array([1. if level % 2 else .1, 1. if level // 2 % 2 else .1, 1. if level // 4 % 2 else .2,
                    .9 if level % 2 else .6])
    return np.broadcast_to(own, texel.shape).copy() if gradient else .5 * own + .5 * texel


def _blocks(size, name, texel):
    out = np.zeros((size, size, 4))
    for y in range(0, size, 4):
        for x in range(0, size, 4):
            first, second = texel(x, y), texel(x + 3, y + 2)
            five = [np.array([_round(c[0], 31), _round(c[1], 63), _round(c[2], 31)]) for c in (first, second)]
            a, b = (c / (31, 63, 31) for c in five)
            four = name != 'DXT1' or tuple(five[0]) > tuple(five[1])
            colours = [a, b, (2 * a + b) / 3, (a + 2 * b) / 3] if four else [a, b, (a + b) / 2, np.zeros(3)]
            p, q = _round(first[3], 255), _round(second[3], 255)
            alphas = [p, q] + ([((7 - k) * p + k * q) / 7 for k in range(1, 7)] if p > q else
                               [((5 - k) * p + k * q) / 5 for k in range(1, 5)] + [0, 255])
            for row in range(min(4, size - y)):
                for column in range(min(4, size - x)):
                    if name == 'DXT1':
                        alpha = 1. if four or column < 3 else 0.
                    elif name == 'DXT2':
                        alpha = _round(texel(x + column, y + row)[3], 15) / 15
                    else:
                        alpha = alphas[(column + row) % 8] / 255
                    out[y + row, x + column] = [*colours[column], alpha]
    return out


@functools.lru_cache(None)
def texture(name, mips, stage, look, gradient):
    """The levels' texels as a shader gets them"""
    out = []
    for level in range(6 if mips else 1):
        size = 32 >> level
        texel = functools.partial(_texel, size=size, level=level, stage=stage, look=look, gradient=gradient)
        if name.startswith('DXT'):
            out.append(_blocks(size, name, texel))
            continue
        y, x = np.mgrid[0:size, 0:size]
        t = texel(x, y)
        one = np.ones((size, size, 1))
        if name in ('A8R8G8B8', 'X8R8G8B8'):
            t = _round(t, 255) / 255
        elif name == 'R5G6B5':
            t = _round(t, np.array([31, 63, 31, 1])) / (31, 63, 31, 1)
        elif name in ('A1R5G5B5', 'X1R5G5B5'):
            t = _round(t, np.array([31, 31, 31, 1])) / (31, 31, 31, 1)
        elif name == 'A4R4G4B4':
            t = _round(t, 15) / 15
        elif name == 'L8':
            t = np.repeat(_round(t[..., :3] @ (.3, .6, .1), 255)[..., None] / 255, 4, -1)
        elif name == 'A8':
            t = np.concatenate([np.zeros((size, size, 3)), _round(t[..., 3:], 255) / 255], -1)
        else:
            raise NotCovered(f'format {name}')
        out.append(np.concatenate([t[..., :3], one], -1) if name in ('X8R8G8B8', 'R5G6B5', 'X1R5G5B5', 'L8') else t)
    return out


@functools.lru_cache(None)
def coordinates(text, layout, projector, dy=0, dx=0):
    """scene.cpp's set_coordinates() at each pixel"""
    position, normal, _, uv, *_ = patch()
    source, _, count = text.partition(' ')
    one, nothing = np.ones((SIDE * SIDE, 1)), np.zeros((SIDE * SIDE, 1))
    if source.startswith('uv'):
        own = uv[:, int(source[2])] if source in layout else np.zeros((SIDE * SIDE, 2))
        c = np.hstack([own, one, nothing])
    elif source == 'camera_pos':
        c = np.hstack([position, one])
    elif source == 'camera_normal':
        c = np.hstack([normal if 'nrm' in layout else 0 * normal, one])
    elif source == 'camera_reflect' and 'nrm' in layout:
        eye = position / np.linalg.norm(position, axis=1)[:, None]
        c = np.hstack([eye - 2 * (eye * normal).sum(1)[:, None] * normal, one])
    else:
        raise NotCovered(f'coordinates {source}')
    if count == '':
        m = np.eye(4)
    elif count == 'xform=3P':
        m = np.array([[2.88, .32, 0, 0], [.32, -2.88, 0, 0], [.16, .28, 1, 0], [0, 0, 0, 1]] if projector else
                     [[1, 0, 0, 0], [0, -1, 0, 0], [.5, .5, 1, 0], [0, 0, 0, 1]], float)
    elif count != 'xform=2':
        raise NotCovered(f'coordinates {count}')
    elif source.startswith('uv'):
        m = np.array([[1, .2, 0, 0], [-.2, 1, 0, 0], [-.15, -.12, 0, 0], [0, 0, 0, 1]])
    elif source == 'camera_pos':
        shift = .5 - 2.4 * 3.2
        m = np.array([[.9, .1, 0, 0], [.1, -.9, 0, 0], [.2, .2, 1, 0], [-.48, -.36, 0, 1]] if projector else
                     [[.75, 0, 0, 0], [0, -.75, 0, 0], [2.4, 2.4, 0, 0], [shift, shift, 0, 1]])
    else:
        k = 2.6 if source == 'camera_normal' else 2.
        m = np.array([[k, 0, 0, 0], [0, -k, 0, 0], [0, 0, 0, 0], [.5, .5, 0, 1]])
    at = interpolate(c @ m, dy, dx)
    if count.endswith('P'):
        return at[..., :2] / np.where(at[..., 2:3] == 0, 1e-30, at[..., 2:3])
    return at[..., :2]


@functools.lru_cache(None)
def reached(name, mips, stage, look, gradient, text, layout, sampler, projector):
    """(lowest, highest) of all texels the filter can reach from each pixel"""
    levels = texture(name, mips, stage, look, gradient)
    at = coordinates(text, layout, projector)
    slope = np.stack([coordinates(text, layout, projector, *to) - at for to in ((0, 1), (0, -1), (1, 0), (-1, 0))], 2)
    length = np.maximum(np.hypot(slope[..., 0], slope[..., 1]) * 32, 1e-6)      # texels of level 0 a pixel
    address, mag, reduce, mip = sampler.split()
    wrap = [a == 'WRAP' for a in address.split('/')]
    aniso = reduce == 'min=ANISO'
    largest = length.max(-1)
    # The finest level: an anisotropic filter goes by the short side of a pixel's print, the others by the long one.
    sides = length[..., :2].min(-1), length[..., 2:].min(-1)
    smallest = np.minimum(*sides) if aniso else np.maximum(*sides)
    lowest, highest = np.zeros((N, N, 4)), np.ones((N, N, 4))
    for y, x in zip(*np.nonzero(raster()[1])):
        first = last = 0
        if mip != 'mip=NONE' and len(levels) > 1:
            first = max(0, math.floor(math.log2(smallest[y, x]) - LEVEL_MARGIN))
            last = max(0, math.ceil(math.log2(largest[y, x]) + LEVEL_MARGIN))
        found = []
        for texels in levels[min(first, len(levels) - 1):min(last, len(levels) - 1) + 1]:
            size = len(texels)
            reach = np.abs(slope[y, x]).max(0) * size if aniso and largest[y, x] > 1 else np.zeros(2)
            reach = reach + (.511 if 'POINT' in mag + reduce else .001)
            window = []
            for axis in (0, 1):
                centre = at[y, x, axis] * size - .5
                texel = np.arange(math.floor(centre - reach[axis]), math.floor(centre + reach[axis]) + 2)[:size + 1]
                window.append(texel % size if wrap[axis] else np.clip(texel, 0, size - 1))
            found.append(texels[np.ix_(window[1], window[0])].reshape(-1, 4))
        found = np.concatenate(found)
        lowest[y, x], highest[y, x] = found.min(0), found.max(0)
    if name.startswith('DXT'):
        lowest, highest = np.clip(lowest - DECODE, 0, 1), np.clip(highest + DECODE, 0, 1)
    return lowest, highest


# --- ranges ---------------------------------------------------------------------------------------------------------

class Range:
    """The lowest and highest value, 0 to 1, and the error in steps of 1/255"""

    def __init__(self, low, high, error):
        self.low, self.high = np.asarray(low, float), np.asarray(high, float)
        self.error = np.broadcast_to(np.asarray(error, float), self.low.shape)

    def alpha(self):
        return Range(self.low[..., 3:], self.high[..., 3:], self.error[..., 3:])

    def colour(self):
        return Range(self.low[..., :3], self.high[..., :3], self.error[..., :3])

    def held(self):
        """Held in 0 to 1. What lies outside by more than its error has none left."""
        outside = (self.low - self.error / 255 >= 1) | (self.high + self.error / 255 <= 0)
        return Range(np.clip(self.low, 0, 1), np.clip(self.high, 0, 1), np.where(outside, 0, self.error))

    def times(self, k, plus=0.):
        ends = self.low * k + plus, self.high * k + plus
        return Range(*(ends if k >= 0 else ends[::-1]), abs(k) * self.error)


def add(a, b):
    return Range(a.low + b.low, a.high + b.high, a.error + b.error)


def multiply(a, b):
    return Range(a.low * b.low, a.high * b.high, a.error * b.high + b.error * a.high)


def mix(a, b, t):
    """a t + b (1 - t)"""
    low = np.minimum(a.low * t.low + b.low * (1 - t.low), a.low * t.high + b.low * (1 - t.high))
    high = np.maximum(a.high * t.low + b.high * (1 - t.low), a.high * t.high + b.high * (1 - t.high))
    return Range(low, high, a.error * t.high + b.error * (1 - t.low)
                 + t.error * np.maximum(a.high - b.low, b.high - a.low))


def combine(name, a, b, texel, current):
    if name == 'SELECTARG1':
        out = a
    elif name == 'SELECTARG2':
        out = b
    elif name == 'MODULATE':
        out = multiply(a, b)
    elif name == 'MODULATE2X':
        out = multiply(a, b).times(2)
    elif name == 'ADD':
        out = add(a, b)
    elif name == 'ADDSIGNED':
        out = add(a, b).times(1, -.5)
    elif name == 'ADDSIGNED2X':
        out = add(a, b).times(2, -1.)
    elif name == 'SUBTRACT':
        out = add(a, b.times(-1))
    elif name == 'ADDSMOOTH':
        out = Range(a.low + b.low - a.low * b.low, a.high + b.high - a.high * b.high,
                    a.error * (1 - b.low) + b.error * (1 - a.low))
    elif name == 'BLENDCURRENTALPHA':
        out = mix(a, b, current.alpha())
    elif name == 'BLENDTEXTUREALPHA':
        out = mix(a, b, texel.alpha())
    elif name == 'MODULATEALPHA_ADDCOLOR':
        out = add(a, multiply(a.alpha(), b))
    else:
        raise NotCovered(f'combiner step {name}')
    return out.held()


# --- a cell ---------------------------------------------------------------------------------------------------------

def _flat(colour, width):
    value = np.broadcast_to(np.array(colour, float) / 255, (N, N, width))
    return Range(value, value, 0)


def vertex_light(cell, shadow):
    """The vertices' colour at each pixel: their own, or the light on the scene's material"""
    position, normal, colour, *_ = patch()
    layout = cell['layout'].split('+')
    if cell['light'] == 'off':
        return interpolate(colour) if 'diffuse' in layout else np.ones((N, N, 4))
    if 'nrm' not in layout:
        raise NotCovered('light without normals')
    material = {'dif': (0, 0, 0, 0), 'amb': (0, 0, 0, 0), 'emi': (.1, .1, .1, 0)} if shadow else \
        {'dif': (.9, .7, .8, .9), 'amb': (.5, .9, .7, 1), 'emi': (.05, .1, 0, 0)}
    source = dict(word.split('=') for word in cell['light'].split()[1:])
    of = {}
    for part, value in material.items():
        if source[part] == 'MATERIAL':
            of[part] = np.array(value, float)
        elif source[part] == 'COLOR1' and 'diffuse' in layout:
            of[part] = colour
        else:
            raise NotCovered(f'light from {source[part]}')
    if cell['lights'] not in ('', 'directional', 'point'):
        raise NotCovered(f'lights {cell["lights"]}')
    if cell['world']:
        normal = normal / float(cell['world'].partition('=')[2])
    ambient, shine = np.array([0x30, 0x38, 0x40, 0xFF]) / 255, np.zeros((SIDE * SIDE, 4))
    if cell['lights'] != 'point':
        to = np.array([-.5, .4, -.8])
        shine += np.maximum(normal @ (to / np.linalg.norm(to)), 0)[:, None] * (.7, .75, .6, 0)
        ambient = ambient + (.1, .1, .1, 0)
    if cell['lights'] != 'directional':
        place, lamp = ((-1, -1, 1.5), (.4, .2, .7, 0)) if not cell['lights'] else ((.3, .2, 1.2), (1, .9, .6, 0))
        to = place - position
        distance = np.linalg.norm(to, axis=1)
        shine += (np.maximum((normal * to).sum(1) / distance, 0) / (1 + .3 * distance))[:, None] * lamp
    out = np.broadcast_to(np.clip(of['emi'] + of['amb'] * ambient + of['dif'] * shine, 0, 1), (SIDE * SIDE, 4)).copy()
    out[:, 3] = of['dif'][..., 3]
    return interpolate(out)


def background():
    corner = np.array([[0x60, 0x40, 0x20], [0x20, 0x80, 0x60], [0x40, 0x20, 0x80], [0xA0, 0xA0, 0xA0]]) / 255
    y, x = (a[..., None] / N for a in np.mgrid[0:N, 0:N])
    return np.where(x + y <= 1, corner[0] + x * (corner[1] - corner[0]) + y * (corner[2] - corner[0]),
                    corner[3] + (1 - x) * (corner[2] - corner[3]) + (1 - y) * (corner[1] - corner[3]))


def calculate(cell, rules, operation):
    """(a Range for red, green and blue at each pixel). rules: gfxjudge.py's constants; operation: its reader."""
    setup, layout = cell['setup'], cell['layout']
    shadow = setup.startswith('shadow=')
    if setup and not shadow and not setup.startswith('look='):
        raise NotCovered(f'setup {setup.partition("=")[0]}')
    if cell['prim'] not in ('TRILIST', 'TRISTRIP') or 'xyzrhw' in layout or '!' in layout:
        raise NotCovered('geometry')
    if 'fill=3' not in cell['misc'] or 'spec=1' in cell['misc'] or 'SPECULAR' in cell['s0'] + cell['s1']:
        raise NotCovered('specular light or lines')
    if cell['fogdist']:
        raise NotCovered('fog of its own')
    look = int(setup[5:]) if setup.startswith('look=') else 0
    light = vertex_light(cell, shadow)
    diffuse = Range(light, light, (rules.LIGHTING if cell['light'] != 'off' else 0)
                    + (rules.VERTEX if 'diffuse' in layout else 0))
    current, factor = diffuse, _flat((0x80, 0x40, 0xC0, 0xFF), 4)
    for stage in (0, 1):
        text = cell[f's{stage}']
        if not text or text == 'DISABLE':
            break
        texel = None
        if 'TEXTURE' in text or 'BUMP' in text:
            words, sampler = cell[f's{stage}tex'].split(), cell[f's{stage}samp']
            if words[0] == 'NO' or 'type5' in words or 'BUMP' in text:
                raise NotCovered('no texture, a cube or a bump map')
            mips = words[1] == 'mips'
            if shadow and stage == 0:           # the drawn shadow: anything from black to white
                low, high = np.zeros((N, N, 4)), np.ones((N, N, 4))
                low[..., 3] = 1
            else:
                low, high = reached(words[0], mips, stage, look, shadow, cell[f's{stage}coord'] or 'uv0', layout,
                                    sampler, shadow)
            share = rules.FILTER if 'LINEAR' in sampler.split(' mip=')[0] or 'ANISO' in sampler else 0
            share += rules.MIPS if mips and 'mip=LINEAR' in sampler else 0
            texel = Range(low, high, share * (high - low) + (rules.FORMAT_565 if words[0] in FIVE_BITS else 0))
        halves = dict(half.strip().split(' ', 1) for half in text.split(';'))
        known = {'TEXTURE': texel, 'CURRENT': current, 'DIFFUSE': diffuse, 'TFACTOR': factor}
        result = []
        for half in ('color', 'alpha'):
            name, arguments = operation(halves[half])
            a, b = (known[arguments[0]], known[arguments[-1]])
            result.append(combine(name, a, b, texel, current))
        colour, alpha = result[0].colour(), result[1].alpha()
        current = Range(*(np.concatenate([getattr(colour, k), getattr(alpha, k)], -1)
                          for k in ('low', 'high', 'error')))
    out, alpha = current.colour(), current.alpha()
    if cell['fog'] != 'off':
        position = patch()[0]
        distance = np.linalg.norm(position, axis=1) if 'range=1' in cell['fog'] else position[:, 2]
        share = interpolate(np.clip(3.9 - distance, 0, 1)[:, None])
        share = Range(np.clip(share - FOG_MARGIN, 0, 1), np.clip(share + FOG_MARGIN, 0, 1), rules.FOG)
        out = mix(out, _flat((0x20, 0xC0, 0x60), 3), share)
    if cell['blend'] == 'off':
        return out
    source, target = cell['blend'].split(',')[:2]
    one = Range(np.ones((N, N, 1)), np.ones((N, N, 1)), 0)
    factors = {'ZERO': one.times(0), 'ONE': one, 'SRCCOLOR': out, 'INVSRCCOLOR': out.times(-1, 1.),
               'SRCALPHA': alpha, 'INVSRCALPHA': alpha.times(-1, 1.)}
    if source not in factors or target not in factors:
        raise NotCovered(f'blend {source},{target}')

    def over(behind):
        if (source, target) == ('SRCALPHA', 'INVSRCALPHA'):
            return mix(out, behind, alpha).held()
        if (source, target) == ('INVSRCALPHA', 'SRCALPHA'):
            return mix(behind, out, alpha).held()
        return add(multiply(out, factors[source]), multiply(behind, factors[target])).held()

    behind = background()
    blended = over(Range(behind, behind, rules.VERTEX))
    if 'bias' in cell['depth'] or 'again' in setup:         # the surface, and then the same one over it
        again = over(blended)
        blended = Range(np.minimum(blended.low, again.low), np.maximum(blended.high, again.high),
                        np.maximum(blended.error, again.error))
    return blended


def errors(found, rules):
    """The largest error of a pixel and its eight neighbours: an edge of the patch may lie either side of a pixel."""
    error = np.where(raster()[1][..., None], found.error, rules.VERTEX)
    wide = np.pad(error, ((1, 1), (1, 1), (0, 0)), 'edge')
    return np.max([wide[y:y + N, x:x + N] for y in range(3) for x in range(3)], 0)


def outside(found, picture, steps=2):
    """Pixels where Direct3D 8's picture lies outside the range: there the calculation does not describe the drawing.
    The background may show instead, and the probe drawn last may have moved either a quarter of the way to pink."""
    picture = picture.astype(float)
    behind = background() * 255
    wrong = raster()[1].copy()
    for keep, pink in ((1, 0), (.749, .251 * np.array([0xFF, 0, 0x60]))):
        for low, high in ((found.low * 255, found.high * 255), (behind, behind)):
            wrong &= ((picture < low * keep + pink - steps) | (picture > high * keep + pink + steps)).any(-1)
    return wrong
