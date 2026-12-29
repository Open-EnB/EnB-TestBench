"""gfxjudge.py on a small cell file and pictures made here."""
import contextlib
import hashlib
import io
import json
import os
import struct
import sys
import tempfile
import unittest
import unittest.mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gfxjudge                 # noqa: E402
import gfxpixel                 # noqa: E402

VALUES = {
    'prim': ['TRILIST'], 'layout': ['xyzrhw+uv0:2', 'xyz+nrm+diffuse+uv0:2+uv1:2'],
    'blend': ['off', 'SRCALPHA,INVSRCALPHA,op1', 'ZERO,ONE,op1', 'ZERO,SRCCOLOR,op1'], 'atest': ['off'],
    'depth': ['off'], 'cull': ['NONE'], 'fog': ['off', 'table=NONE,vertex=LINEAR,range=1'],
    'light': ['off', 'on dif=MATERIAL amb=MATERIAL emi=MATERIAL normalize=0'],
    'misc': ['shade=2 fill=3 dither=0 spec=0 stencil=0 mask=15', 'shade=2 fill=3 dither=0 spec=0 stencil=0 mask=5'],
    's0': ['color SELECTARG1(TEXTURE); alpha SELECTARG1(TEXTURE)',
           'color MODULATE2X(TEXTURE,DIFFUSE); alpha MODULATE(TEXTURE,DIFFUSE)',
           'color MODULATE(TEXTURE,DIFFUSE); alpha MODULATE(TEXTURE,DIFFUSE)'],
    's0tex': ['A8R8G8B8 1level', 'R5G6B5 1level', 'A8R8G8B8 mips'], 's0coord': ['uv0'],
    's0samp': ['WRAP/WRAP mag=POINT min=POINT mip=NONE', 'WRAP/WRAP mag=LINEAR min=LINEAR mip=NONE',
               'WRAP/WRAP mag=LINEAR min=ANISO mip=LINEAR'],
    's1': ['DISABLE'], 'fogdist': ['3.3..3.3', '2..4'],
}
COPY = dict(prim=1, layout=1, blend=1, atest=1, depth=1, cull=1, fog=1, light=1, misc=1, s0=1, s0tex=1, s0coord=1,
            s0samp=1, s1=1)
CELLS = {
    'copy': COPY,
    'lit': dict(COPY, layout=2, light=2, s0=3, s0samp=2),
    'lit_twice': dict(COPY, layout=2, light=2, s0=2, s0samp=3, s0tex=3),
    'blended': dict(COPY, blend=2, s0samp=2),
    'behind': dict(COPY, blend=3, s0samp=2),
    'narrow': dict(COPY, s0tex=2),
    'masked': dict(COPY, misc=2, s0samp=2),
    'step': dict(COPY, layout=2, fog=2, fogdist=1),
    'light_spot': COPY,
}


def cell_file(cells=None, more=()):
    lines = ['enb-gfxcells 1']
    lines += [f'value {a} {n} {text}' for a, texts in VALUES.items() for n, text in enumerate(texts, 1)]
    lines += [f'cell {name} source ' + ' '.join(str(state.get(a, 0)) for a in gfxjudge.AXES)
              for name, state in (cells or CELLS).items()]
    return '\n'.join([*lines, *more, '']).encode()


def bmp(rgb, bits=32, top_down=True):
    size, step = gfxjudge.SIZE, bits // 8
    rows = []
    for y in range(size) if top_down else reversed(range(size)):
        row = b''.join(bytes(reversed(rgb[(y * size + x) * 3:(y * size + x) * 3 + 3])) + b'\xff' * (step - 3)
                       for x in range(size))
        rows.append(row + b'\0' * (-len(row) % 4))
    data = b''.join(rows)
    return b'BM' + struct.pack('<IHHI', 54 + len(data), 0, 0, 54) + struct.pack(
        '<IiiHHIIiiII', 40, size, -size if top_down else size, 1, bits, 0, len(data), 0, 0, 0, 0) + data


def scene():
    size = gfxjudge.SIZE
    return bytearray(v for y in range(size) for x in range(size) for v in (3 * x + 20, 3 * y + 30, x + y + 40))


class Folder(unittest.TestCase):
    def setUp(self):
        hold = tempfile.TemporaryDirectory()
        self.addCleanup(hold.cleanup)
        self.root = hold.name
        self.cells = os.path.join(self.root, 'cells.txt')
        self.pictures = os.path.join(self.root, 'pictures')
        self.write_cells(cell_file())
        self.limits = os.path.join(self.root, 'limits.txt')
        self.accept()
        change = unittest.mock.patch.object(gfxjudge, 'ACCEPTED', self.limits)
        change.start()
        self.addCleanup(change.stop)

    def accept(self):
        """The limits of the cell file as it is become the accepted ones."""
        with open(self.limits, 'w', encoding='utf-8') as f:
            f.write(self.run_tool('limits', '--cells', self.cells, '--store', '--jobs', '1')[1])

    def write_cells(self, raw):
        with open(self.cells, 'wb') as f:
            f.write(raw)
        self.sha256 = hashlib.sha256(raw).hexdigest()

    def put(self, folder, name, picture, **how):
        os.makedirs(folder, exist_ok=True)
        raw = bmp(picture, **how)
        with open(os.path.join(folder, name), 'wb') as f:
            f.write(raw)
        return {'file': name, 'sha256': hashlib.sha256(raw).hexdigest()}

    def judge(self, changed=None, left_out=(), **index):
        """Runs `judge` with SDL_GPU's picture of the cells in `changed` replaced."""
        entries = []
        for name in CELLS:
            if name not in left_out:
                sdl = (changed or {}).get(name, scene())
                entries.append({'id': name, 'd3d8': self.put(self.pictures, name + '.d3d8.bmp', scene()),
                                'sdl': self.put(self.pictures, name + '.sdl.bmp', sdl, bits=24, top_down=False)})
        head = {'format': 'enb-gfxjudge 1', 'cells_sha256': self.sha256, 'modified': False,
                'd3d8': {'runtime': {'system': True, 'hooked_by': ''}}, 'cells': entries}
        with open(os.path.join(self.pictures, 'index.json'), 'w', encoding='utf-8') as f:
            json.dump({**head, **index}, f)
        return self.run_tool('judge', '--jobs', '1', '--cells', self.cells, self.pictures)

    def run_tool(self, *words):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = gfxjudge.main(list(words))
        return code, out.getvalue()


def moved(pixels, step, channel=0):
    picture = scene()
    for p in range(pixels):
        picture[p * 3 + channel] += step
    return picture


class Limits(Folder):
    def limit(self, name):
        cells, _, _ = gfxjudge.read_cells(self.cells)
        return gfxjudge.limit_of(cells[name])

    def test_from_the_state(self):
        for name, limit in (('copy', 0), ('behind', 0), ('narrow', 1), ('lit', 3), ('lit_twice', 8), ('blended', 4)):
            with self.subTest(name):
                self.assertEqual(self.limit(name)[0], (limit,) * 3)

    def test_masked_channel_is_exact(self):
        self.assertEqual(self.limit('masked')[0], (3, 0, 3))

    def test_fog_without_a_length_has_no_rule_of_its_own(self):
        self.assertEqual(self.limit('step')[0], (1,) * 3)

    def test_a_skipped_cell_gets_no_limit(self):
        self.assertIn('light_spot\tSKIPPED\t', self.run_tool('limits', '--cells', self.cells)[1])

    def test_a_state_without_a_rule_is_refused(self):
        cells, _, _ = gfxjudge.read_cells(self.cells)
        for axis, text in (('s0', 'color LERP(TEXTURE,DIFFUSE); alpha SELECTARG1(TEXTURE)'),
                           ('blend', 'DESTALPHA,ONE,op1')):
            with self.assertRaises(gfxjudge.Unjudgeable):
                gfxjudge.limit_of(dict(cells['copy'], **{axis: text}))


class PerPixel(Folder):
    """gfxpixel.py: a smaller limit where the calculated colours say so."""

    def setUp(self):
        super().setUp()
        self.known, _, _ = gfxjudge.read_cells(self.cells)

    def calculate(self, name, **state):
        return gfxpixel.calculate(dict(self.known[name], **state), gfxjudge, gfxjudge._operation)

    def drawn(self, found, away=0):
        """The middle of every range over the background, as a renderer could have drawn it"""
        value = np.where(gfxpixel.raster()[1][..., None], (found.low + found.high) / 2, gfxpixel.background()) * 255
        value[32, 32] += away
        return np.clip(np.round(value), 0, 255).astype(np.uint8).tobytes()

    def test_never_above_the_cells_own(self):
        for name in self.known:
            own = np.array(gfxjudge.limit_of(self.known[name])[0])
            with self.subTest(name):
                self.assertTrue((gfxjudge.limits_of(self.known[name], bytes(scene()))[0] <= own).all())

    def test_smaller_where_the_drawing_is_as_calculated(self):
        found = self.calculate('lit')
        limit, reason, kept = gfxjudge.limits_of(self.known['lit'], self.drawn(found))
        self.assertIsNone(reason)
        self.assertEqual(kept, 0)
        self.assertLess(limit[gfxpixel.raster()[1]].mean(), 3)

    def test_a_pixel_outside_the_range_keeps_the_cells_limit(self):
        found = self.calculate('lit')
        limit, _, kept = gfxjudge.limits_of(self.known['lit'], self.drawn(found, away=120))
        self.assertEqual(kept, 1)
        self.assertEqual(limit[32, 32].tolist(), [3, 3, 3])

    def test_sdl_gpus_picture_decides_nothing(self):
        pair = self.drawn(self.calculate('lit')), bytes(len(scene()))
        self.assertEqual(gfxjudge.judge_cell(self.known['lit'], (), pair)[0], 'FAIL')

    def test_what_is_not_calculated_keeps_the_cells_limit(self):
        for name, state in (('copy', {}), ('lit', {'setup': 'plane=128x16'}), ('lit', {'lights': 'spot'}),
                            ('lit', {'s0tex': 'A8R8G8B8 1level type5'}), ('lit', {'prim': 'TRIFAN'})):
            with self.subTest(name=name, state=state):
                cell = dict(self.known[name], **state)
                limit, reason, _ = gfxjudge.limits_of(cell, bytes(scene()))
                self.assertTrue(reason)
                self.assertEqual(limit[5, 5].tolist(), list(gfxjudge.limit_of(cell)[0]))

    def test_every_pixel_of_the_patch_has_one_triangle(self):
        corners, covered = gfxpixel.raster()
        sx, sy = gfxpixel.patch()[4:]
        self.assertEqual(corners[32, 32].tolist().count(12), 1)          # the middle point, exactly on the pixel
        inside = [(x, y) for y in range(64) for x in range(64)
                  if sx[10] < x < sx[14] and sy[2] < y < sy[22] and 8 < x < 56 and 8 < y < 56]
        self.assertTrue(all(covered[y, x] for x, y in inside))

    def test_ranges(self):
        a, b, half = (gfxpixel.Range(np.full((1, 1, 4), low), np.full((1, 1, 4), high), 1.)
                      for low, high in ((.2, .4), (.5, .5), (.5, .5)))
        both = gfxpixel.multiply(a, b)
        self.assertEqual((both.low[0, 0, 0], both.high[0, 0, 0], both.error[0, 0, 0]), (.1, .2, .9))
        mixed = gfxpixel.mix(b, b, half)
        self.assertEqual((mixed.low[0, 0, 0], mixed.error[0, 0, 0]), (.5, 1.))
        self.assertEqual(gfxpixel.Range([1.2], [1.4], 5).held().error.tolist(), [0])        # white either way
        self.assertEqual(gfxpixel.Range([.99], [1.4], 5).held().error.tolist(), [5])


class Judge(Folder):
    def test_equal_pictures_pass(self):
        code, out = self.judge()
        self.assertEqual(code, 0)
        self.assertIn('8 of 8 judged cells pass, 0 fail; 1 skipped', out)

    def test_the_skipped_cells(self):
        self.assertEqual(sorted(gfxjudge.SKIPPED), ['cube_map', 'fog_step', 'light_spot'])
        self.assertTrue(all('owner, 2026-12-29' in why for why in gfxjudge.SKIPPED.values()))

    def test_a_skipped_cell_is_named_and_neither_passes_nor_fails(self):
        code, out = self.judge({'light_spot': moved(100, 40)})
        self.assertEqual(code, 0)
        self.assertIn('SKIPPED light_spot: ', out)
        self.assertIn('8 of 8 judged cells pass, 0 fail; 1 skipped', out)

    def test_nothing_judged_is_no_pass(self):
        self.write_cells(cell_file({'light_spot': COPY}))
        self.assertEqual(self.judge(left_out=[n for n in CELLS if n != 'light_spot'])[0], 1)

    def test_another_cell_file_gets_no_gate_verdict(self):
        self.assertIn('gfxjudge: PASS 8 of 8', self.judge()[1])
        self.write_cells(cell_file(more=[f'expect copy 0 0 1 1 {bytes(scene()[:3]).hex()} the corner']))
        code, out = self.judge()
        self.assertEqual(code, 1)
        self.assertIn('NO GATE VERDICT, no limits are accepted for this cell file; 8 of 8', out)

    def test_limits_that_moved_are_not_judged(self):
        for name, value in (('ROUNDING', 2.2), ('LIGHTING', 0.4), ('FILTER', 1.0)):
            with self.subTest(name), unittest.mock.patch.object(gfxjudge, name, value):
                code, out = self.judge()
                self.assertEqual(code, 2)
                self.assertIn('the limits are not the accepted ones', out)

    def test_an_accepted_cell_can_not_go_missing(self):
        with unittest.mock.patch.dict(gfxjudge.SKIPPED, {'lit': 'planted'}):
            code, out = self.judge()
        self.assertEqual(code, 2)
        self.assertIn('not the accepted ones in 1 cells: lit', out)

    def test_one_pixel_one_step_over_fails(self):
        for name, step, good in (('copy', 1, False), ('lit', 1, True), ('lit', 2, False), ('blended', 4, True),
                                 ('blended', 5, False)):
            with self.subTest(name=name, step=step):
                self.assertEqual(f'FAIL {name}:' not in self.judge({name: moved(1, step)})[1], good)

    def test_the_masked_channel(self):
        self.assertNotIn('FAIL', self.judge({'masked': moved(1, 3)})[1])
        self.assertIn('FAIL masked', self.judge({'masked': moved(1, 1, channel=1)})[1])

    def test_planted_by_hand(self):
        size = gfxjudge.SIZE * 3
        right = scene()
        swapped = bytearray(right)
        swapped[0::3], swapped[2::3] = right[2::3], right[0::3]
        wrong = {'black': bytearray(len(right)), 'one pixel to the side': right[-3:] + right[:-3],
                 'one line down': right[-size:] + right[:-size], 'red and blue swapped': swapped,
                 'half as bright': bytearray(v // 2 for v in right)}
        for what, picture in wrong.items():
            with self.subTest(what):
                self.assertIn('FAIL copy', self.judge({'copy': picture})[1])

    def test_a_computed_answer_binds_both(self):
        colour = bytes(scene()[:3]).hex()
        self.write_cells(cell_file(more=[f'expect copy 0 0 1 1 {colour} the corner']))
        self.assertNotIn('FAIL', self.judge()[1])
        self.write_cells(cell_file(more=['expect copy 0 0 1 1 FF00FF~1 the corner']))
        self.assertIn('FAIL copy: Direct3D 8: 1 pixels are not the computed answer', self.judge()[1])

    def test_what_cannot_be_judged(self):
        for why, how in (('missing', dict(left_out=['lit'])), ('another cell file', dict(cells_sha256='0')),
                         ('uncommitted', dict(modified=True)), ('not "enb-gfxjudge 1"', dict(format='x')),
                         ('not the system', dict(d3d8={'runtime': {'system': True, 'hooked_by': 'x.dll'}}))):
            with self.subTest(why):
                code, out = self.judge(**how)
                self.assertEqual(code, 2)
                self.assertIn(why, out)

    def test_a_changed_picture_file(self):
        self.judge()
        self.put(self.pictures, 'lit.sdl.bmp', moved(1, 1))
        code, out = self.run_tool('judge', '--jobs', '1', '--cells', self.cells, self.pictures)
        self.assertEqual(code, 2)
        self.assertIn('SHA-256', out)


class Planted(Folder):
    def render(self, fault, pictures):
        folder = os.path.join(self.root, fault)
        entries = [{'id': n, **self.put(folder, n + '.bmp', p)} for n, p in pictures.items()]
        with open(os.path.join(folder, 'manifest.json'), 'w', encoding='utf-8') as f:
            json.dump({'format': 'enb-gfxscene 1', 'cells_sha256': self.sha256, 'backend': 'sdl', 'fault': fault,
                       'cells': entries}, f)
        return folder

    def planted(self, *folders):
        self.judge()
        return self.run_tool('planted', '--jobs', '1', '--cells', self.cells, self.pictures, *folders)

    def test_all_refused(self):
        code, out = self.planted(self.render('blend.src', {n: moved(100, 40) for n in CELLS}))
        self.assertEqual(code, 0)
        self.assertIn('8 refused, 8 of them with', out.replace('refused in 8,', '8 refused,'))

    def test_a_mistake_within_the_limit_is_named(self):
        code, out = self.planted(self.render('cull', {n: moved(100, 40) for n in CELLS}),
                                 self.render('fog', {'lit': moved(100, 1)}))
        self.assertEqual(code, 1)
        self.assertIn('NOT REFUSED fog in lit: limit 1 to 3, the mistake changes 100 pixels by at most 1', out)

    def test_a_cell_no_mistake_reaches_is_named(self):
        code, out = self.planted(self.render('cull', {n: moved(100, 40) if n != 'copy' else scene() for n in CELLS}))
        self.assertEqual(code, 1)
        self.assertIn('no mistake is refused in 1 cells: copy', out)


if __name__ == '__main__':
    unittest.main()
