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


D3D8 = {'driver': 'd.dll', 'device': 'card', 'driver_version': '1', 'runtime': {'system': True, 'hooked_by': ''}}
SDL = {'driver': 'direct3d12', 'device': 'card', 'driver_version': '1'}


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
        # The pictures made here are no drawings of the cells.
        change = unittest.mock.patch.object(gfxjudge, 'OUTSIDE', dict.fromkeys(CELLS, 4096))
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

    def judge(self, changed=None, left_out=(), edit=None, **index):
        """Runs `judge` with SDL_GPU's picture of the cells in `changed` replaced. edit: changes the index's entries"""
        entries = []
        for name in CELLS:
            if name not in left_out:
                sdl = (changed or {}).get(name, scene())
                entries.append({'id': name, 'd3d8': self.put(self.pictures, name + '.d3d8.bmp', scene()),
                                'sdl': self.put(self.pictures, name + '.sdl.bmp', sdl, bits=24, top_down=False)})
        head = {'format': 'enb-gfxjudge 1', 'cells_sha256': self.sha256, 'modified': False, 'revision': 'r1',
                'd3d8': D3D8, 'sdl': SDL, 'cells': entries}
        if edit:
            edit(entries)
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
    def unknown(self):
        return {'id': 'x', **{k: self.put(self.pictures, f'x.{k}.bmp', scene()) for k in ('d3d8', 'sdl')}}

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

    def test_every_colour_counts(self):
        for channel in range(3):
            with self.subTest(channel):
                self.assertIn('FAIL copy', self.judge({'copy': moved(1, 1, channel=channel)})[1])

    def test_a_direct3d_8_picture_of_something_else_fails(self):
        with unittest.mock.patch.object(gfxjudge, 'OUTSIDE', {}):
            code, out = self.judge()
        self.assertEqual(code, 1)
        self.assertIn('FAIL lit: Direct3D 8\'s picture is not the calculated drawing in ', out)
        self.assertNotIn('FAIL copy', out)              # not calculated

    def test_the_verdict_names_what_was_judged(self):
        self.assertIn('pictures of EnB-Next r1, card, driver 1\n', self.judge()[1])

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

    def test_a_computed_answer_binds_sdl_gpu(self):
        # Within the cell's limit of 3, so only the answer can refuse it.
        self.write_cells(cell_file(more=[f'expect lit 0 0 1 1 {bytes(scene()[:3]).hex()} the corner']))
        self.assertIn('FAIL lit: SDL_GPU: 1 pixels are not the computed answer', self.judge({'lit': moved(1, 1)})[1])

    def test_what_cannot_be_judged(self):
        for why, how in (('missing', dict(left_out=['lit'])), ('another cell file', dict(cells_sha256='0')),
                         ('uncommitted', dict(modified=True)), ('not "enb-gfxjudge 1"', dict(format='x')),
                         ('not the system', dict(d3d8={**D3D8, 'runtime': {'system': True, 'hooked_by': 'x.dll'}})),
                         ('not the system', dict(d3d8={**D3D8, 'runtime': {'system': False, 'hooked_by': ''}})),
                         ('same card and driver', dict(d3d8={**D3D8, 'device': 'other'})),
                         ('same card and driver', dict(d3d8={**D3D8, 'driver_version': '2'})),
                         ('not from Direct3D 12', dict(sdl={**SDL, 'driver': 'vulkan'})),
                         ('not from Direct3D 12', dict(sdl=D3D8)),
                         ('not drawn by a card', dict(sdl={**SDL, 'device': 'Microsoft Basic Render Driver'})),
                         ('revision, card or driver', dict(revision='')),
                         ('copy twice', dict(edit=lambda e: e.append(e[0]))),
                         ('0 cells missing, 1 unknown', dict(edit=lambda e: e.append(self.unknown()))),
                         ('not the name of its picture', dict(edit=lambda e: e[1].update(d3d8=e[0]['d3d8']))),
                         ('not the name of its picture', dict(edit=lambda e: e[1].update(sdl=e[1]['d3d8']))),
                         ('incomplete', dict(edit=lambda e: e[1].pop('sdl'))),
                         ('incomplete', dict(cells=None))):
            with self.subTest(why):
                code, out = self.judge(**how)
                self.assertEqual(code, 2)
                self.assertIn(why, out)

    def test_no_cell_file(self):
        self.assertEqual(self.run_tool('limits', '--cells', self.cells + '.no')[0], 2)

    def test_a_picture_outside_the_folder(self):
        with self.assertRaisesRegex(gfxjudge.Unjudgeable, 'not a plain file name'):
            gfxjudge.read_bmp(self.root, os.path.join('pictures', 'copy.sdl.bmp'), '')

    def test_the_form_of_the_accepted_limits(self):
        with open(self.limits, encoding='utf-8') as f:
            text = f.read()
        with open(self.limits, 'w', encoding='utf-8') as f:
            f.write(text.replace('enb-gfxlimits 1', 'enb-gfxlimits 2'))
        self.assertIn('not "enb-gfxlimits 1"', self.judge()[1])

    def test_a_changed_picture_file(self):
        self.judge()
        self.put(self.pictures, 'lit.sdl.bmp', moved(1, 1))
        code, out = self.run_tool('judge', '--jobs', '1', '--cells', self.cells, self.pictures)
        self.assertEqual(code, 2)
        self.assertIn('SHA-256', out)


class Pinned(unittest.TestCase):
    def test_the_cells_and_kinds_the_owner_s_yes_covers(self):
        self.assertEqual(gfxjudge.OUTSIDE, {'log187': 2, 'log377': 2, 'log405': 2})
        self.assertEqual(gfxjudge.KINDS, set('''
            atest atest.func atest.ref blend blend.dst blend.src bump.matrix bump.offset bump.scale cull
            depth depth.bias depth.bias_more depth.func depth.write fog fog.range fogdist layout.diffuse layout.nrm
            layout.specular layout.uv0 layout.uv1 layout.uv2 light light.amb light.dif light.emi lights lights.missing
            misc.fill misc.mask misc.spec prim s0.alpha.arg1 s0.alpha.arg2 s0.alpha.op s0.color.arg1
            s0.color.arg2 s0.color.op s0coord.divide s0coord.matrix s0coord.source s0samp.mag s0samp.min
            s0samp.mip s0samp.u s0samp.v s0tex.bound s0tex.format s0tex.levels s1 s1.alpha.arg1
            s1.alpha.arg2 s1.alpha.op s1.color.arg1 s1.color.arg2 s1.color.op s1coord.matrix s1coord.source
            s1samp.mag s1samp.min s1samp.mip s1samp.u s1samp.v s1tex.bound s1tex.format s1tex.levels
            setup.range setup.target setup.viewport world'''.split()))


class Planted(Folder):
    def setUp(self):
        super().setUp()
        change = unittest.mock.patch.object(gfxjudge, 'KINDS', {'cull', 'fog'})
        change.start()
        self.addCleanup(change.stop)

    def render(self, kind, pictures, at='', edit=None, **head):
        """A folder with the mistake in the cells of `pictures`; the others are as they should be."""
        folder = os.path.join(self.root, kind + at)
        entries = [{'id': n, **self.put(folder, n + '.bmp', pictures.get(n, scene()))} for n in CELLS]
        if edit:
            edit(entries)
        with open(os.path.join(folder, 'manifest.json'), 'w', encoding='utf-8') as f:
            json.dump({'format': 'enb-gfxscene 1', 'cells_sha256': self.sha256, 'backend': 'sdl', 'fault': kind,
                       'modified': False, 'revision': 'r1', **SDL, 'cells': entries, **head}, f)
        return folder

    def all(self):
        return self.render('cull', {n: moved(100, 40) for n in CELLS})

    def planted(self, *folders):
        self.judge()
        return self.run_tool('planted', '--jobs', '1', '--cells', self.cells, self.pictures, *folders)

    def test_all_refused(self):
        code, out = self.planted(self.all(), self.render('fog', {'copy': moved(100, 1), 'blended': moved(100, 5)}))
        self.assertEqual(code, 0)
        self.assertIn('gfxjudge planted: PASS 10 visible mistakes, 10 refused', out)
        self.assertIn('refused in 8, 8 of them with', out)
        self.assertIn('refused in 2, 1 of them with', out)          # 5 is not beyond twice the limit of 4

    def test_the_full_set_of_mistakes(self):
        code, out = self.planted(self.all())
        self.assertEqual(code, 1)
        self.assertIn('kinds of mistake that are missing: fog\n', out)
        self.assertIn('NO GATE VERDICT, the mistakes are not the full set;', out)
        code, out = self.planted(self.all(), self.render('fog', {}), self.render('new', {}))
        self.assertEqual(code, 1)
        self.assertIn('kinds of mistake that are not known: new\n', out)

    def test_what_cannot_be_judged(self):
        for why, how in (('with a planted mistake', dict(backend='d3d8')), ('with a planted mistake', dict(fault='')),
                         ('with a planted mistake', dict(cells_sha256='0')), ('uncommitted', dict(modified=True)),
                         ('not from the revision', dict(revision='r2')), ('not from the revision', dict(device='b')),
                         ('not from Direct3D 12', dict(driver='vulkan')),
                         ('1 cells missing', dict(edit=lambda e: e.pop())),
                         ('copy twice', dict(edit=lambda e: e.append(e[0]))),
                         ('not the name', dict(edit=lambda e: e[1].update(file=e[0]['file'], sha256=e[0]['sha256'])))):
            with self.subTest(why, how=how):
                code, out = self.planted(self.all(), self.render('fog', {}, **how))
                self.assertEqual(code, 2)
                self.assertIn(why, out)

    def test_the_same_mistake_twice(self):
        code, out = self.planted(self.all(), self.render('fog', {}), self.render('fog', {}, at='2'))
        self.assertEqual(code, 2)
        self.assertIn('the same mistake twice: fog', out)

    def test_only_under_the_accepted_limits(self):
        folders = self.all(), self.render('fog', {})
        with unittest.mock.patch.object(gfxjudge, 'ROUNDING', 0.):
            self.assertEqual(self.planted(*folders)[0], 2)
        with open(self.limits, 'w', encoding='utf-8') as f:
            f.write('enb-gfxlimits 1 0\n')
        code, out = self.planted(*folders)
        self.assertEqual(code, 1)
        self.assertIn('NO GATE VERDICT, no limits are accepted for this cell file;', out)

    def test_a_direct3d_8_picture_of_something_else(self):
        with unittest.mock.patch.object(gfxjudge, 'OUTSIDE', {}):
            self.assertEqual(self.planted(self.all(), self.render('fog', {}))[0], 2)

    def test_a_mistake_within_the_limit_is_named(self):
        code, out = self.planted(self.all(),
                                 self.render('fog', {'lit': moved(100, 1)}))
        self.assertEqual(code, 1)
        self.assertIn('NOT REFUSED fog in lit: limit 1 to 3, the mistake changes 100 pixels by at most 1', out)

    def test_the_five_the_owner_saw(self):
        self.assertEqual(gfxjudge.SEEN, {
            ('s1samp.min', 'log582'): (374, 5), ('s1samp.min', 'log660'): (545, 3), ('misc.spec', 'log341'): (84, 2),
            ('misc.spec', 'scaled_normals'): (29, 1), ('s1samp.mag', 'log341'): (5, 1)})

    def test_an_accepted_miss_is_one_pair_and_no_larger(self):
        for seen, good in (({('fog', 'lit'): (100, 1)}, True), ({('fog', 'lit'): (99, 1)}, False),
                           ({('fog', 'lit'): (100, 0)}, False), ({('fog', 'blended'): (100, 1)}, False),
                           ({('cull', 'lit'): (100, 1)}, False)):
            with self.subTest(seen), unittest.mock.patch.object(gfxjudge, 'SEEN', seen):
                code, out = self.planted(self.all(), self.render('fog', {'lit': moved(100, 1)}))
                self.assertEqual(code, 0 if good else 1)
                self.assertIn(f'1 not ({int(good)} of them accepted)', out)
                self.assertEqual('by at most 1 (accepted by the owner, 2026-12-29)' in out, good)

    def test_an_accepted_miss_excuses_no_other(self):
        with unittest.mock.patch.object(gfxjudge, 'SEEN', {('fog', 'lit'): (100, 1)}):
            code, out = self.planted(self.all(), self.render('fog', {'lit': moved(100, 1), 'blended': moved(9, 1)}))
        self.assertEqual(code, 1)
        self.assertIn('2 not (1 of them accepted)', out)

    def test_a_cell_no_mistake_reaches_is_named(self):
        code, out = self.planted(self.render('cull', {n: moved(100, 40) for n in CELLS if n != 'copy'}),
                                 self.render('fog', {}))
        self.assertEqual(code, 1)
        self.assertIn('no mistake is refused in 1 cells: copy', out)


class Own(Folder):
    """`own` on three mistakes: one that is refused, one that may pass in `lit`, one without effect."""
    render = Planted.render
    NAMES = frozenset(('seen', 'small', 'idle'))

    def setUp(self):
        super().setUp()
        for name, value in (('OWN_KINDS', self.NAMES), ('OWN_WITHOUT_EFFECT', frozenset(('idle',))),
                            ('OWN_SEEN', {('small', 'lit'): (100, 1)}),
                            ('OWN_SEEN_BEFORE', {})):
            patch = unittest.mock.patch.object(gfxjudge, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def one(self, kind, pictures, **head):
        return self.render(kind, pictures, **{**dict(fault=None, modified=True, revision='r2', runner_sha256='p'), **head})

    def own(self, small=None, seen=None, idle=None, clean=None, more=(), **head):
        self.judge()
        folders = [self.one('none', clean or {}), self.one('seen', {'copy': moved(100, 40)} if seen is None else seen),
                   self.one('small', {'lit': moved(100, 1), 'copy': moved(100, 40)} if small is None else small, **head),
                   self.one('idle', idle or {}), *more]
        return self.run_tool('own', '--jobs', '1', '--cells', self.cells, self.pictures, *folders)

    def test_the_accepted_miss_passes_and_is_named(self):
        code, out = self.own()
        self.assertEqual(code, 0, out)
        self.assertIn('NOT REFUSED small in lit: limit 1 to 3, the mistake changes 100 pixels by at most 1 (accepted', out)
        self.assertIn('gfxjudge own: PASS 3 mistakes, 3 visible pictures, 2 refused, 1 not (1 of them accepted)', out)

    def test_a_miss_outside_the_list_or_larger_fails(self):
        caught = {'copy': moved(100, 40)}
        for why, how in (('one pixel more', dict(small={**caught, 'lit': moved(101, 1)})),
                         ('another cell', dict(small={**caught, 'blended': moved(100, 1)})),
                         ('one more cell', dict(small={**caught, 'lit': moved(100, 1), 'blended': moved(1, 1)})),
                         ('another mistake', dict(seen={**caught, 'lit': moved(1, 1)})),
                         ('one without effect', dict(idle={**caught, 'lit': moved(1, 1)}))):
            with self.subTest(why):
                code, out = self.own(**how)
                self.assertEqual(code, 1)
                self.assertIn('gfxjudge own: FAIL', out)
        with unittest.mock.patch.object(gfxjudge, 'OWN_SEEN', {('small', 'lit'): (100, 0)}):
            self.assertEqual(self.own()[0], 1)                      # a larger step than listed

    def test_every_mistake_is_refused_somewhere(self):
        for how in (dict(small={'lit': moved(100, 1)}), dict(seen={})):
            with self.subTest(how=list(how)):
                code, out = self.own(**how)
                self.assertEqual(code, 1)
                self.assertIn(f'refused in no cell: {next(iter(how))}\n', out)

    def test_one_render_does_not_stand_for_two_mistakes(self):
        caught = {'copy': moved(100, 40)}
        code, out = self.own(small=caught, seen=caught)
        self.assertEqual(code, 2, out)
        self.assertIn('different mistakes with the same pictures: seen, small', out)
        with unittest.mock.patch.object(gfxjudge, 'OWN_WITHOUT_EFFECT', frozenset(('idle', 'small'))):
            self.assertEqual(self.own(small={})[0], 0)              # two that change nothing are equal, and may be

    def test_one_listed_as_without_effect_that_shows_fails(self):
        for why, cell in (('in a judged cell', 'copy'), ('in a skipped cell', 'light_spot')):
            with self.subTest(why):
                code, out = self.own(idle={cell: moved(100, 41)})
                self.assertEqual(code, 1, out)
                self.assertIn('listed as without effect, but they change a picture: idle\n', out)
                self.assertIn('gfxjudge own: FAIL', out)

    def test_the_full_set(self):
        self.judge()
        code, out = self.run_tool('own', '--jobs', '1', '--cells', self.cells, self.pictures, self.one('none', {}),
                                  self.one('seen', {'copy': moved(100, 40)}))
        self.assertEqual(code, 1)
        self.assertIn('mistakes that are missing: idle, small\n', out)
        self.assertIn('NO GATE VERDICT, the mistakes are not the full set;', out)
        code, out = self.own(more=[self.one('new', {'copy': moved(100, 42)})])
        self.assertEqual(code, 1)
        self.assertIn('mistakes that are not known: new\n', out)

    def test_what_cannot_be_judged_as_ours(self):
        for why, how in (('with a mistake of EnB-Next', dict(fault='cull')), ('from unchanged source', dict(modified=False)),
                         ('not from the program', dict(runner_sha256='q')), ('not from the program', dict(revision='r3')),
                         ('unnamed program', dict(runner_sha256=None)), ('not from the card', dict(device='b')),
                         ('without a mistake 1 pictures differ: lit', dict(clean={'lit': moved(1, 1)}))):
            with self.subTest(why, how=how):
                code, out = self.own(**how)
                self.assertEqual(code, 2)
                self.assertIn(why, out)


class Same(Folder):
    """`same`: a renderer's pictures against its own earlier ones."""
    render = Planted.render
    stored = True
    head = {}                   # what drew the reference

    def same(self, pictures, before=None, **head):
        old = self.render('before', before or {}, **{'fault': None, **self.head})
        with open(os.path.join(old, 'manifest.json'), 'rb') as f:
            stored = {hashlib.sha256(f.read()).hexdigest(): 'ours'} if self.stored else {}
        with unittest.mock.patch.object(gfxjudge, 'REFERENCES', stored):
            return self.run_tool('same', '--cells', self.cells, old,
                                 self.render('now', pictures, **{'fault': None, **head}))

    def test_equal(self):
        code, out = self.same({}, revision='another')
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r'gfxjudge same: SAME (\d+) of \1 pictures equal to the byte')

    def test_one_step_in_one_pixel_is_different(self):
        code, out = self.same({'lit': moved(1, 1)})             # far below the limit of `judge`
        self.assertEqual(code, 1)
        self.assertIn('DIFFERENT lit\n', out)
        self.assertIn('gfxjudge same: DIFFERENT', out)

    def test_the_reference_is_the_stored_one(self):
        self.stored = False
        code, out = self.same({})
        self.assertEqual(code, 2, out)
        self.assertIn('not a stored reference', out)
        self.assertEqual(gfxjudge.REFERENCES, {
            '0ff84036c900b5a939734ab54f85dc95ab2fa3916f51755ef546bf3bb7994aa0': 'next-x64-d14eaa86d',
            '570c2c5f178a3946c0e0bc825c92e6d31aafca7c61ae94f3d2e6fa4a342c9322': 'next-x64-d14eaa86d-warp',
            '419faced3236fb248ae5464ded25f4af5d2d1ffb8032440cdfac8eddf6e47708': 'next-linux-3411dc3eb-lavapipe'})

    def test_a_software_renderer_against_itself_only(self):
        warp = dict(device='Microsoft Basic Render Driver', driver_version='10.0.1')
        lavapipe = dict(device='llvmpipe', driver='vulkan', driver_version='Mesa 1')
        for name, head in (('warp', warp), ('lavapipe', lavapipe)):
            with self.subTest(name):
                self.head = head
                self.assertEqual(self.same({}, **head)[0], 0)
                self.assertEqual(self.same({'lit': moved(1, 1)}, **head)[0], 1)
                for other in ({}, {**head, 'driver_version': 'newer'}, {**head, 'driver': 'metal'}):
                    code, out = self.same({}, **other)
                    self.assertEqual(code, 2, out)
                    self.assertIn('not from the card and driver of the reference', out)

    def test_what_cannot_be_compared(self):
        for why, head in (('with a planted mistake', dict(fault='cull')), ('uncommitted source', dict(modified=True)),
                          ('not from the card', dict(device='b')), ('not from the card', dict(driver_version='9')),
                          ('not SDL_GPU', dict(backend='null')), ('not SDL_GPU', dict(cells_sha256='0'))):
            with self.subTest(why, head=head):
                code, out = self.same({}, **head)
                self.assertEqual(code, 2, out)
                self.assertIn(why, out)


class OwnPinned(unittest.TestCase):
    def test_the_mistakes_are_those_of_the_source(self):
        with open(os.path.join(HERE, 'gfxfaults.h'), encoding='utf-8') as f:
            names = [line.split('"')[1] for line in f if line.startswith('{"')]
        self.assertEqual(len(names), 87)
        self.assertEqual(len(set(names)), 87)
        self.assertEqual(gfxjudge.OWN_KINDS, set(names))
        self.assertEqual(gfxjudge.OWN_WITHOUT_EFFECT, {'mat.color_write.reversed', 'mat.stage1.min_filter'})

    def test_the_twenty_the_owner_accepted(self):
        self.assertEqual(gfxjudge.OWN_SEEN, {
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
        })

    def test_the_four_accepted_before_are_no_larger(self):
        self.assertEqual(gfxjudge.OWN_SEEN_BEFORE, {
            ('mat.other.specular', 'log341'): (2, 1), ('mat.other.specular', 'scaled_normals'): (29, 1),
            ('mat.stage1.min_point', 'log582'): (374, 5), ('mat.stage1.min_point', 'log660'): (545, 3)})
        same = {'mat.other.specular': 'misc.spec', 'mat.stage1.min_point': 's1samp.min'}
        for (mistake, cell), size in gfxjudge.OWN_SEEN_BEFORE.items():
            self.assertTrue(all(a <= b for a, b in zip(size, gfxjudge.SEEN[same[mistake], cell])))


if __name__ == '__main__':
    unittest.main()
