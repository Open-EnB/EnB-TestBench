"""semdraw.py on synthetic logs, and d3d8shot_rgba8.h against its Python definition (compiled with VC6 where the
machine has it; skipped elsewhere)."""
import contextlib
import copy
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import baseline                 # noqa: E402
import machine                  # noqa: E402
import semdraw                  # noqa: E402


def bits(values):
    return [struct.pack('>f', v).hex() for v in values]


IDENT = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
VIEW_2D = IDENT[:14] + [-320, 1]
VIEW_3D = [0, 0, 1, 0, 0, 1, 0, 0, -1, 0, 0, 0, 5, 0, 9, 1]
RS = {name: 0 for name in sorted(semdraw.MAT_STATES)}
TS = sorted(semdraw.STAGE_STATES)


def device_draw(view=1, fvf=0x112, tex=(0, -1), prims=2, **kw):
    d = {'i': 0, 'call': 'DIP', 'prim': 4, 'prims': prims, 'verts': 4, 'stride': 32, 'fvf': fvf, 'tex': list(tex),
         'view': view, 'proj': 0, 'world': IDENT, 'world_bits': bits(IDENT), 'rs': [RS[n] for n in sorted(RS)],
         'rs_bits': {'FOGSTART': '00000000', 'FOGEND': '3f800000'}, 'ts': [[0] * len(TS), [0] * len(TS)]}
    d.update(kw)
    return d


def device_log(draws=None, rgba8=True):
    draws = [device_draw(), device_draw(view=0, tex=(1, -1))] if draws is None else draws
    for n, d in enumerate(draws):
        d['i'] = n
    texs = [{'id': 0, 'type': 3, 'w': 64, 'h': 64, 'format': 0x35545844, 'levels': 7, 'usage': 0, 'pool': 1,
             'hash': '1111111111111111'},
            {'id': 1, 'type': 3, 'w': 8, 'h': 8, 'format': 26, 'levels': 1, 'usage': 0, 'pool': 1,
             'hash': '2222222222222222'}]
    if rgba8:
        texs[1]['rgba8'] = '3333333333333333'
    return {'format': 'd3d8shot-drawlog 2', 'texture_matrices': 1, 'shot': 's', 'frame': 7,
            'counts': {'draws': len(draws), 'lost': 0}, 'render_states': sorted(RS), 'stage_states': TS,
            'textures': texs, 'views': [VIEW_2D, VIEW_3D], 'views_bits': [bits(VIEW_2D), bits(VIEW_3D)],
            'projections': [IDENT], 'projections_bits': [bits(IDENT)], 'sets': [], 'draws': draws}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.n = 0

    def write(self, obj, name='x.json'):
        self.n += 1
        d = os.path.join(self.tmp.name, str(self.n))
        os.makedirs(d)
        p = os.path.join(d, name)
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(obj if isinstance(obj, str) else json.dumps(obj))
        return p

    def derive(self, log):
        out = semdraw.derive(self.write(log))
        semdraw.validate(out)
        return out

    def compare(self, a, b, exact):
        pa, pb = self.write(semdraw.dump(a)), self.write(semdraw.dump(b))
        res, _ = semdraw.compare_paths(pa, pb, exact)
        return res

    def named(self, log):
        """Every field a log derived from the device form lacks, filled: what a native writer can emit."""
        for t in log['textures']:
            t['src'] = 'a.tga'
        for dr in log['layers']['3d'] + log['layers']['2d']:
            dr['mesh'] = {'name': 'C.M', 'hash': '4444444444444444'}
        return log


class Derive(Case):
    def test_fields(self):
        log = self.derive(device_log())
        self.assertEqual({'draws': 2, '3d': 1, '2d': 1}, log['counts'])
        a, b = log['layers']['3d'][0], log['layers']['2d'][0]
        self.assertEqual((0, 1), (a['i'], b['i']))
        self.assertEqual(['pos3', 'nrm3', 'uv0:2'], a['layout'])
        self.assertEqual(('tri_list', 'off', {'name': None, 'hash': None}), (a['topo'], a['mat']['blend'], a['mesh']))
        self.assertEqual(bits(VIEW_3D), a['view'])
        dxt, converted = log['textures']
        self.assertEqual(('bc', '1111111111111111', None), (dxt['form'], dxt['hash'], dxt['src']))
        self.assertEqual(('rgba8', '3333333333333333'), (converted['form'], converted['hash']))
        self.assertEqual({'format': 26, 'hash': '2222222222222222'}, converted['raw'])

    def test_log_without_rgba8_is_null_not_guessed(self):
        log = self.derive(device_log(rgba8=False))
        self.assertIsNone(log['textures'][1]['hash'])
        self.assertEqual(1, semdraw.not_derived(log)['tex.hash'])

    def test_texm_and_mat(self):
        flags = TS.index('TEXTURETRANSFORMFLAGS')
        ts = [[0] * len(TS), [0] * len(TS)]
        ts[1][flags] = 259
        d = device_draw(ts=ts, texm=[{'s': 1, 'ttf': 259, 'tci': 0x20000, 'm': IDENT, 'm_bits': bits(IDENT)}])
        d['rs'] = [1 if n in ('ALPHABLENDENABLE', 'FOGENABLE') else 0 for n in sorted(RS)]
        dr = self.derive(device_log([d]))['layers']['3d'][0]
        self.assertEqual([{'s': 1, 'count': 3, 'projected': True, 'src': 'camera_pos', 'm': bits(IDENT)}], dr['texm'])
        self.assertEqual({'src': 0, 'dst': 0, 'op': 0}, dr['mat']['blend'])
        self.assertEqual('3f800000', dr['mat']['fog']['end'])

    def test_refused(self):
        lost = device_log()
        lost['counts']['lost'] = 1
        other = device_log()
        other['render_states'] = other['render_states'][1:]
        nobits = device_log()
        del nobits['draws'][0]['world_bits']
        for log in (dict(device_log(), format='d3d8shot-drawlog 1'), {'format': 'x'}, '[]', '{', lost, other, nobits,
                    device_log([device_draw(view=-1)]), device_log([device_draw(tex=(9, -1))])):
            with self.assertRaises(semdraw.Bad):
                semdraw.derive(self.write(log))

    def test_skin_mark_is_the_reviewed_rule(self):
        d = device_draw(fvf=0x252, stride=44, skin=1)
        d['rs'] = [1 if n in ('ZENABLE', 'ZWRITEENABLE') else 0 for n in sorted(RS)]
        self.assertTrue(self.derive(device_log([d]))['layers']['3d'][0]['skin'])
        self.assertNotIn('skin', self.derive(device_log([dict(d, stride=32)]))['layers']['3d'][0])

    def test_rgba8_key_leaves_the_device_comparison_alone(self):
        old, new = (baseline.load_drawlog(self.write(device_log(rgba8=r))) for r in (False, True))
        self.assertIsNone(baseline.drawlog_exact_diff(old, new))


class Compare(Case):
    def test_shim_logs_are_partial_never_same(self):
        a = self.derive(device_log())
        res = self.compare(a, a, True)
        self.assertEqual(('PARTIAL', 2), (res.verdict(), res.draws))
        self.assertEqual({'mesh.name', 'mesh.hash', 'tex0.src'}, set(res.not_compared))

    def test_complete_logs_are_same_and_discrete_never_is(self):
        a = self.named(self.derive(device_log()))
        self.assertEqual('SAME', self.compare(a, a, True).verdict())
        res = self.compare(a, a, False)
        self.assertEqual(('PARTIAL', {'floats'}), (res.verdict(), set(res.not_compared)))

    def test_one_ulp(self):
        a = self.named(self.derive(device_log()))
        b = copy.deepcopy(a)
        b['layers']['3d'][0]['world'][0] = '3f800001'
        self.assertEqual({'world'}, set(self.compare(a, b, True).diffs))
        self.assertEqual('PARTIAL', self.compare(a, b, False).verdict())

    def test_every_discrete_field_differs(self):
        a = self.named(self.derive(device_log()))
        changes = {
            'topo': lambda d, t: d.update(topo='tri_strip'),
            'verts': lambda d, t: d.update(verts=5),
            'layout': lambda d, t: d.update(layout=['pos3']),
            'mesh.name': lambda d, t: d['mesh'].update(name='C.N'),
            'mesh.hash': lambda d, t: d['mesh'].update(hash='5' * 16),
            'tex0': lambda d, t: d.update(tex=[None, None]),
            'tex0.hash': lambda d, t: t[0].update(hash='5' * 16),
            'tex0.form': lambda d, t: t[0].update(form='rgba8'),
            'tex0.w': lambda d, t: t[0].update(w=32),
            'mat.cull': lambda d, t: d['mat'].update(cull=3),
            'mat.blend': lambda d, t: d['mat'].update(blend={'src': 5, 'dst': 6, 'op': 1}),
            'mat.other.texture_factor': lambda d, t: d['mat']['other'].update(texture_factor=9),
            'mat.stages[1].color_op': lambda d, t: d['mat']['stages'][1].update(color_op=4),
        }
        for field, change in changes.items():
            b = copy.deepcopy(a)
            change(b['layers']['3d'][0], b['textures'])
            for exact in (True, False):
                res = self.compare(a, b, exact)
                self.assertEqual(('DIFF', {field}), (res.verdict(), set(res.diffs)), field)

    def test_count_and_file_differences(self):
        a = self.derive(device_log())
        b = self.derive(device_log([device_draw(), device_draw(), device_draw(view=0, tex=(1, -1))]))
        self.assertIn('3d draws', self.compare(a, b, False).diffs)
        one, two = os.path.join(self.tmp.name, 'one'), os.path.join(self.tmp.name, 'two')
        for d, names in ((one, ('sem_a.json', 'sem_b.json')), (two, ('sem_a.json',))):
            os.makedirs(d)
            for n in names:
                with open(os.path.join(d, n), 'w') as fh:
                    fh.write(semdraw.dump(a))
        res, done = semdraw.compare_paths(one, two, False)
        self.assertEqual(('DIFF', 1, {'missing log'}), (res.verdict(), done, set(res.diffs)))

    def test_texture_without_rgba8_falls_back_to_the_device_hash(self):
        old = self.derive(device_log(rgba8=False))
        new = self.derive(device_log())
        res = self.compare(old, new, False)
        self.assertNotIn('tex0.hash', res.not_compared)
        other = copy.deepcopy(new)
        other['textures'][1]['raw']['hash'] = '9' * 16
        self.assertIn('tex0.hash', self.compare(old, other, False).diffs)
        native = copy.deepcopy(new)             # a native writer has no raw: nothing to compare an old log by
        del native['textures'][1]['raw']
        res = self.compare(old, native, False)
        self.assertEqual((set(), 1), (set(res.diffs), res.not_compared['tex0.hash']))

    def test_unread_texm_columns(self):
        a = self.derive(device_log())
        a['layers']['3d'][0]['texm'] = [{'s': 0, 'count': 2, 'projected': False, 'src': 'uv0', 'm': bits(IDENT)}]
        b = copy.deepcopy(a)
        b['layers']['3d'][0]['texm'][0]['m'][3] = 'deadbeef'        # column 3: never read under COUNT2
        self.assertNotIn('texm0.m', self.compare(a, b, True).diffs)
        b['layers']['3d'][0]['texm'][0]['m'][1] = 'deadbeef'        # column 1: read
        self.assertIn('texm0.m', self.compare(a, b, True).diffs)

    def three(self):
        """Three 3d draws that differ in prims."""
        return self.derive(device_log([device_draw(prims=n) for n in (1, 2, 3)]))

    @staticmethod
    def swap(log, i, j):
        d = log['layers']['3d']
        d[i], d[j] = dict(d[j], i=d[i]['i']), dict(d[i], i=d[j]['i'])
        return log

    def test_order_is_compared_unless_a_log_marks_a_depth_sort(self):
        a = self.three()
        b = self.swap(self.three(), 0, 1)
        self.assertIn('prims', self.compare(a, b, False).diffs)
        for d in b['layers']['3d'][:2]:
            d['sort'] = 'depth'
        res = self.compare(a, b, False)
        self.assertEqual(('PARTIAL', 3), (res.verdict(), res.draws))
        self.assertEqual(2, res.notes['of those, in another order'])
        self.assertEqual('DIFF', self.compare(a, b, True).verdict())        # exact: order and the mark count
        b['layers']['3d'][0]['prims'] = 9                                   # not the same multiset
        self.assertEqual('DIFF', self.compare(a, b, False).verdict())
        c = self.swap(b, 0, 2)                                              # outside the run: order counts
        self.assertEqual('DIFF', self.compare(a, c, False).verdict())

    def test_skin_reorder(self):
        a = self.three()
        b = self.swap(self.three(), 0, 1)
        for log in (a, b):
            for d in log['layers']['3d'][:2]:
                d['skin'] = True
        res = self.compare(a, b, True)
        self.assertEqual((set(), 2), (set(res.diffs), res.notes['skin draws in another order (#37)']))

    def test_not_comparable(self):
        good = self.derive(device_log())
        bad = []
        for change in (lambda x: x.update(format='enb-semdraw 2'), lambda x: x.pop('textures'),
                       lambda x: x.update(extra=1), lambda x: x['counts'].update(draws=3),
                       lambda x: x['layers']['3d'][0]['world'].pop(),
                       lambda x: x['layers']['3d'][0].update(world=[1.0] * 16),
                       lambda x: x['layers']['3d'][0].update(view=bits(VIEW_2D)),
                       lambda x: x['layers']['3d'][0].update(tex=[7, None]),
                       lambda x: x['layers']['3d'][0].update(i=5),
                       lambda x: x['layers']['3d'][0]['mat'].pop('cull'),
                       lambda x: x['textures'][0].update(hash='12')):
            x = copy.deepcopy(good)
            change(x)
            bad.append(json.dumps(x))
        bad += [json.dumps(device_log()), '', '[1]']
        empty = self.derive(device_log([]))
        bad.append(semdraw.dump(empty))
        g = self.write(semdraw.dump(good))
        for text in bad:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(2, semdraw.main(['compare', '--exact', self.write(text), g if '"draws":0' not in text
                                                  else self.write(text)]), text[:80])
            self.assertIn('NOT COMPARABLE exact', out.getvalue())
        folder = os.path.join(self.tmp.name, 'none')
        os.makedirs(folder)
        with self.assertRaises(semdraw.Bad):
            semdraw.compare_paths(folder, folder, True)

    def test_command_line(self):
        src = os.path.dirname(self.write(device_log(), 'shot_s_00007.json'))
        out = os.path.join(self.tmp.name, 'out')
        with contextlib.redirect_stdout(io.StringIO()) as text:
            self.assertEqual(0, semdraw.main(['derive', src, '--out', out]))
            self.assertEqual(3, semdraw.main(['compare', '--discrete', out, out]))
            self.assertEqual(2, semdraw.main(['derive', src, '--out', os.path.join(src, 'in')]))
        self.assertTrue(os.path.isfile(os.path.join(out, 'sem_s_00007.json')))
        self.assertIn('PARTIAL discrete: 1 logs', text.getvalue())


# -- the C conversion ------------------------------------------------------------------------------------------------

_VC6 = os.path.isdir(r'C:\EnBDevelopment\Tools\VC6')
_PROBE = r'''#include <stdio.h>
#include "d3d8shot_rgba8.h"
int main(void)
{
	static const int formats[] = { 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 50, 51, 52 };
	static unsigned char row[65536 * 4];
	int i, k, f;
	for (i = 0; i < 14; i++) {
		unsigned bpp;
		unsigned __int64 h = 0xcbf29ce484222325ui64;
		f = formats[i];
		bpp = Rgba8_Bpp(f);
		for (k = 0; k < 65536; k++) {
			unsigned v = bpp == 1 ? k & 255 : bpp == 2 ? k : k * 2654435761u;
			unsigned b;
			for (b = 0; b < bpp; b++) row[k * bpp + b] = (unsigned char)(v >> (8 * b));
		}
		h = Rgba8_Fnv(h, f, row, 65536);
		printf("%d %u %016I64x\n", f, bpp, h);
	}
	return 0;
}
'''


@unittest.skipUnless(_VC6, 'no VC6 on this machine')
class Header(unittest.TestCase):
    def test_header_matches_the_definition(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'probe.c'), 'w') as fh:
                fh.write(_PROBE)
            code = ('import sys; sys.path.insert(0, sys.argv[1]); import vc6; vc6.run_bat([sys.argv[2], sys.argv[3], '
                    'sys.argv[4]])')
            r = subprocess.run([sys.executable, '-c', code, machine.enb('tools', 'vc6'), f'cd /d "{d}"',
                                f'cl /nologo /MT /O2 /W3 /I"{HERE}" probe.c > build.log 2>&1',
                                '.\\probe.exe > out.txt'],
                               env=dict(os.environ, ENB_VC6_LOCAL='1'), capture_output=True, text=True)
            out = os.path.join(d, 'out.txt')
            self.assertTrue(os.path.isfile(out), r.stdout + r.stderr)
            with open(out) as fh:
                lines = fh.read().split('\n')[:-1]
            with open(os.path.join(d, 'build.log'), encoding='latin1') as fh:
                detail = r.stdout + r.stderr + fh.read()
        self.assertEqual(14, len(lines), detail)
        for line in lines:
            fmt, bpp, got = line.split()
            fmt, bpp = int(fmt), int(bpp)
            values = (k & 255 if bpp == 1 else k if bpp == 2 else k * 2654435761 for k in range(65536))
            row = b''.join((v & (256 ** bpp - 1)).to_bytes(bpp, 'little') for v in values)
            self.assertEqual(semdraw.rgba8_hash(fmt, [row]), got, f'format {fmt}')


class Document(Case):
    def test_the_worked_example(self):
        with open(os.path.join(HERE, 'semdraw.md'), encoding='utf-8') as fh:
            text = fh.read().split('```json\n')[1].split('```')[0]
        res, _ = semdraw.compare_paths(self.write(text), self.write(text), True)
        self.assertEqual(('PARTIAL', {'mesh.hash': 1, 'mesh.name': 1, 'tex0.src': 1}),
                         (res.verdict(), dict(res.not_compared)))


class Rule(unittest.TestCase):
    def test_texels(self):
        t = semdraw.rgba8_texel
        self.assertEqual((3, 2, 1, 4), t(21, bytes([1, 2, 3, 4])))
        self.assertEqual((3, 2, 1, 255), t(22, bytes([1, 2, 3, 4])))
        self.assertEqual((255, 0, 0, 255), t(23, b'\x00\xf8'))
        self.assertEqual((0, 130, 0, 255), t(23, b'\x00\x04'))
        self.assertEqual((0x22, 0x33, 0x44, 0x11), t(26, b'\x34\x12'))


if __name__ == '__main__':
    unittest.main()
