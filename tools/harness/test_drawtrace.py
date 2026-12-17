"""drawtrace.py: two synthetic traces of the proxy's D3D8SHOT_DRAWTRACE."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest

import drawtrace

PLANET = ('DIP', 4, 218, 156, 0, 1, 'aa', (10.0, 20.0, 0.0))
SPARK = ('DIP', 4, 92, 69, 1, 1, 'bb', (500.0, -30.0, 8.0))
HUD = ('DP', 5, 2, 4, 2, -1, 'cc', (0.0, 0.0, -320.0))


def draw(frame, i, what, s0='-', view='v1'):
    call, prim, prims, verts, t0, t1, world, pos = what
    return (f'D {frame} {i} {call} {prim} {prims} {verts} 32 274 {t0} {t1} {world} {view} '
            f'{pos[0]:.9g} {pos[1]:.9g} {pos[2]:.9g} {s0} -\n')


def offset(u, v):
    return f'2:{u},{v}:0,0:12345678'


def trace(frames_, ids=(0, 1, 2)):
    """A trace of {frame: [(what, s0, view)]}; ids: the run's own texture ids of the three textures."""
    out = ['# d3d8shot-drawtrace 1 1 9\n']
    for k, h in zip(ids, ('h0', 'h1', 'h2')):
        out.append(f'T {k} {h} 64 64 22 7\n')
    for n, draws in frames_.items():
        for i, (what, s0, view) in enumerate(draws):
            what = what[:4] + tuple(ids[t] if t >= 0 else -1 for t in what[4:6]) + what[6:]
            out.append(draw(n, i, what, s0, view))
        out.append(f'F {n} {len(draws)}\n')
    return ''.join(out)


class DrawTraceTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, 'w') as f:
            f.write(text)
        return path

    def test_reads_textures_by_content_whatever_their_ids(self):
        frames_ = {1: [(PLANET, offset('3f000000', '00000000'), 'v1'), (HUD, '-', 'v2')]}
        a = self.write('a', trace(frames_))
        b = self.write('b', trace(frames_, ids=(7, 3, 9)))
        found, compared = drawtrace.first_differences(a, b)
        self.assertEqual((found, compared), ({}, [1]))
        (n, draws), = drawtrace.frames(a)
        self.assertEqual((n, draws[0].tex0, draws[0].tex1, draws[1].tex1), (1, 'h0/64x64', 'h1/64x64', '-'))

    def test_a_frame_without_its_F_line_is_left_out(self):
        text = trace({1: [(PLANET, '-', 'v1')]}) + draw(2, 0, PLANET)
        self.assertEqual([n for n, _ in drawtrace.frames(self.write('a', text))], [1])

    def test_first_differences(self):
        base = [(PLANET, offset('3f000000', '00000000'), 'v1'), (SPARK, offset('00000000', '3b8d0000'), 'v1')]
        a = {1: base, 2: base, 3: base, 4: base}
        b = {1: base,
             2: [base[1], base[0]],                                         # the order
             3: [base[0]],                                                  # a draw missing
             4: [(PLANET, offset('3f000001', '00000000'), 'v1'), (SPARK, offset('00000000', '3b8d0000'), 'v9')]}
        found, compared = drawtrace.first_differences(self.write('a', trace(a)), self.write('b', trace(b)))
        self.assertEqual(compared, [1, 2, 3, 4])
        self.assertEqual({k: v[0] for k, v in found.items()}, {'order': 2, 'presence': 3, 'offset': 4, 'camera': 4})
        self.assertEqual([d.verts for d in found['presence'][1]['only_a']], [69])
        self.assertEqual(found['presence'][1]['only_b'], [])

    def test_counts_the_mesh_at_any_place(self):
        other = PLANET[:6] + ('dd', (900.0, 0.0, 0.0))
        p = (PLANET, offset('3f000000', '00000000'), 'v1')
        o = (other, offset('3f000000', '00000000'), 'v1')
        a, b = self.write('a', trace({1: [p], 2: [p]})), self.write('b', trace({1: [p, o], 2: [p]}))
        key = drawtrace.obj(next(drawtrace.frames(a))[1][0])
        r = drawtrace.follow(a, b, {key: None})[key]
        self.assertEqual((r['only_a'], r['only_b'], r['mesh_a'], r['mesh_b']), ([], [], [], [1]))

    def test_a_mesh_under_two_views_is_paired_by_view(self):
        a = {1: [(PLANET, offset('3f000000', '00000000'), 'v1'), (PLANET, offset('3f000000', '00000000'), 'v2')]}
        b = {1: [a[1][1], a[1][0]]}
        found, _ = drawtrace.first_differences(self.write('a', trace(a)), self.write('b', trace(b)))
        self.assertNotIn('camera', found)

    def test_follows_the_objects_that_differ(self):
        p = lambda u: (PLANET, offset(u, '00000000'), 'v1')
        spark = (SPARK, offset('00000000', '3b8d0000'), 'v1')
        a = {1: [spark], 2: [p('3f000000'), spark], 3: [p('3f100000')], 4: [p('3f200000')]}
        b = {1: [spark], 2: [spark], 3: [p('3f100001')], 4: [p('3f200001')]}
        a, b = self.write('a', trace(a)), self.write('b', trace(b))
        pairs = drawtrace.differing_at(a, b, 4)
        self.assertEqual([x.verts for x, _ in pairs], [156])
        key = drawtrace.obj(pairs[0][0])
        r = drawtrace.follow(a, b, {key: None})[key]
        self.assertEqual((r['first_a'], r['first_b'], r['frames_a'], r['frames_b']), (2, 3, 3, 2))
        self.assertEqual((r['only_a'], r['only_b']), ([2], []))
        self.assertEqual(r['s0'], (3, ['3f100000,00000000'], ['3f100001,00000000']))
        self.assertIsNone(r['s1'])
        self.assertEqual((r['mesh_a'], r['mesh_b']), ([2], []))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(drawtrace.main(['diff', a, b, '--at', '4']), 0)
        self.assertIn('first difference in presence (a draw only one has): frame 2', out.getvalue())
        self.assertIn('first s0 offset difference: frame 3', out.getvalue())

    def test_vertex_hashes(self):
        """D3D8SHOT_DRAWTRACE_VERTS's v: field: the first frame a paired draw reads other positions or colours."""
        def vtrace(rows):
            out = ['# d3d8shot-drawtrace 1 1 9\n', 'T 0 h0 64 64 22 7\n', 'T 1 h1 64 64 22 7\n']
            for n, vs in rows.items():
                for i, v in enumerate(vs):
                    out.append(f'D {n} {i} DIP 4 4 12 44 594 {i % 2} -1 w v 0 0 0 - - {v}\n')
                out.append(f'F {n} {len(vs)}\n')
            return ''.join(out)
        a = {1: ['v:aa:c1:ii:12', 'v:bb:c2:ii:12'], 2: ['v:aa:c1:ii:12', 'v:bb:c2:ii:12'],
             3: ['v:aa:c1:ii:12', 'v:bb:c2:ii:12']}
        b = {1: ['v:aa:c1:ii:12', 'v:bb:c2:ii:12'], 2: ['v:aa:c9:ii:12', 'v:bb:c2:ii:12'],
             3: ['v:ab:c1:ii:12', 'v:-']}
        a, b = self.write('a', vtrace(a)), self.write('b', vtrace(b))
        (n, draws), _, _ = drawtrace.frames(a)
        self.assertEqual(draws[0].vx, 'v:aa:c1:ii:12')
        first, counts, unhashed = drawtrace.vertex_differences(a, b)
        self.assertEqual({k: v[0] for k, v in first.items()}, {'col': 2, 'pos': 3})
        self.assertEqual([x.i for x, _ in first['col'][1]], [0])
        self.assertEqual((counts[1], counts[2], counts[3], unhashed), ((2, 0, 0, 0), (2, 0, 1, 0), (2, 1, 0, 0), 1))
        first, _, _ = drawtrace.vertex_differences(a, b, keep=lambda d: d.tex0 == 'h1/64x64')
        self.assertEqual(first, {})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(drawtrace.main(['verts', a, b, '--tex', 'h0']), 0)
        self.assertIn('first difference in vertex colours: frame 2, 1 of 1 paired draws', out.getvalue())
        self.assertIn('first difference in vertex positions: frame 3', out.getvalue())

    def test_lines_without_the_vertex_field_read_as_before(self):
        (n, draws), = drawtrace.frames(self.write('a', trace({1: [(PLANET, '-', 'v1')]})))
        self.assertEqual(draws[0].vx, '')
        self.assertIsNone(drawtrace.vfields(draws[0]))

    def test_peeks_first_difference(self):
        def ptrace(rows):
            out = ['# d3d8shot-drawtrace 1 1 9\n']
            for n, vals in rows.items():
                out += [f'M {n} 00c40840 {v}\n' for v in vals]
                out.append(f'F {n} 0\n')
            return ''.join(out)
        a = self.write('a', ptrace({1: ['0100', 'aa'], 2: ['0200', 'aa'], 3: ['0300', 'ab']}))
        b = self.write('b', ptrace({1: ['0100', 'aa'], 2: ['0201', 'aa'], 3: ['0301', 'ab']}))
        self.assertEqual(drawtrace.peeks(a)[2], ['0200', 'aa'])
        lines = []
        self.assertEqual(drawtrace.report_peek(a, b, say=lines.append), 0)
        self.assertIn('peek 0: first differs at frame 2: A 0200 B 0201; frame 1: A 0100 B 0100; 2 frames differ', lines)
        self.assertIn('peek 1: equal in every frame', lines)
        self.assertEqual([n for n, _ in drawtrace.frames(a)], [1, 2, 3])


if __name__ == '__main__':
    unittest.main()
