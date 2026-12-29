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

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gfxjudge                 # noqa: E402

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
        return self.run_tool('judge', '--cells', self.cells, self.pictures)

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

    def test_fog_without_a_length_is_open(self):
        self.assertIn('owner', self.limit('step')[2])
        self.assertIsNone(self.limit('lit')[2])

    def test_a_state_without_a_rule_is_refused(self):
        cells, _, _ = gfxjudge.read_cells(self.cells)
        for axis, text in (('s0', 'color LERP(TEXTURE,DIFFUSE); alpha SELECTARG1(TEXTURE)'),
                           ('blend', 'DESTALPHA,ONE,op1')):
            with self.assertRaises(gfxjudge.Unjudgeable):
                gfxjudge.limit_of(dict(cells['copy'], **{axis: text}))


class Judge(Folder):
    def test_equal_pictures_leave_only_the_open_cell(self):
        code, out = self.judge()
        self.assertEqual(code, 1)
        self.assertIn('7 of 8 cells pass, 0 fail, 1 open', out)

    def test_proposed_limits_give_no_gate_verdict(self):
        self.assertEqual(gfxjudge.STATUS, 'PROPOSED')
        self.assertIn('NO GATE VERDICT', self.judge()[1])

    def test_one_pixel_one_step_over_fails(self):
        for name, step, good in (('copy', 1, False), ('lit', 3, True), ('lit', 4, False), ('blended', 4, True),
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
        code, out = self.run_tool('judge', '--cells', self.cells, self.pictures)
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
                                 self.render('fog', {'lit': moved(100, 2)}))
        self.assertEqual(code, 1)
        self.assertIn('NOT REFUSED fog in lit: limit 3, the mistake changes 100 pixels by at most 2', out)

    def test_a_cell_no_mistake_reaches_is_named(self):
        code, out = self.planted(self.render('cull', {n: moved(100, 40) if n != 'copy' else scene() for n in CELLS}))
        self.assertEqual(code, 1)
        self.assertIn('no mistake is refused in 1 cells: copy', out)


if __name__ == '__main__':
    unittest.main()
