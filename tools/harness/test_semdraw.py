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
        self.assertEqual(('bc3', '1111111111111111', None), (dxt['form'], dxt['hash'], dxt['src']))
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
        for t in a['textures']:
            del t['raw']                    # the semantic fields alone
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

    def test_texture_without_rgba8_is_never_same(self):
        old, new = (self.named(self.derive(device_log(rgba8=r))) for r in (False, True))
        res = self.compare(old, old, False)
        self.assertEqual(('INCOMPLETE', ['tex0.hash'], 1),
                         (res.verdict(), res.required(), res.relaxed['raw fallback']))
        self.assertEqual('INCOMPLETE', self.compare(old, old, True).verdict())
        self.assertEqual('INCOMPLETE', self.compare(old, new, False).verdict())
        self.assertEqual({'tex0.hash'}, set(self.compare(old, new, True).diffs))     # one side null in --exact
        other = copy.deepcopy(new)
        other['textures'][1]['raw']['hash'] = '9' * 16
        self.assertIn('tex0.hash', self.compare(old, other, False).diffs)           # the fallback still sees bytes
        native = copy.deepcopy(new)             # a native writer has no raw: nothing to compare an old log by
        del native['textures'][1]['raw']
        res = self.compare(old, native, False)
        self.assertEqual(('INCOMPLETE', set(), 0), (res.verdict(), set(res.diffs), res.relaxed['raw fallback']))

    def test_palette_and_unknown_formats_have_no_form(self):
        for fmt in (40, 41, 0, 999):
            src = device_log()
            src['textures'][1].update(format=fmt)
            log = self.named(self.derive(src))
            t = log['textures'][1]
            self.assertEqual((None, None), (t['form'], t['hash']), fmt)
            for exact in (True, False):
                res = self.compare(log, log, exact)
                self.assertEqual(('INCOMPLETE', ['tex0.form', 'tex0.hash'], 0),
                                 (res.verdict(), res.required(), res.relaxed['raw fallback']), fmt)
        bad = self.derive(device_log())
        bad['textures'][1]['raw']['format'] = 41                                    # form rgba8 of a palette
        with self.assertRaises(semdraw.Bad):
            semdraw.validate(bad)

    def test_exact_compares_the_device_format_and_bytes(self):
        a = self.named(self.derive(device_log()))
        self.assertEqual({'format': 0x35545844, 'hash': '1' * 16}, a['textures'][0]['raw'])
        b = copy.deepcopy(a)
        b['textures'][0]['raw']['format'] = 0x34545844                              # DXT4 against DXT5
        self.assertEqual({'tex0.raw.format'}, set(self.compare(a, b, True).diffs))
        res = self.compare(a, b, False)
        self.assertEqual(('PARTIAL', 1), (res.verdict(), res.relaxed['block format']))
        out = []
        semdraw.report(res, 1, 'discrete', out.append)
        self.assertIn('device block formats of one form differ (section 13.3): 1', out[-1])
        b = copy.deepcopy(a)
        b['textures'][1]['raw']['format'] = 21                              # rgba8 of two device formats: no block
        self.assertEqual(0, self.compare(a, b, False).relaxed['block format'])
        b = copy.deepcopy(a)
        b['textures'][1]['raw']['hash'] = '9' * 16
        self.assertEqual({'tex0.raw.hash'}, set(self.compare(a, b, True).diffs))
        b['textures'][1]['raw']['hash'] = None
        self.assertEqual({'tex0.raw.hash'}, set(self.compare(a, b, True).diffs))
        res = self.compare(b, b, True)
        self.assertEqual(('INCOMPLETE', ['tex0.raw.hash']), (res.verdict(), res.required()))
        del b['textures'][1]['raw']
        self.assertEqual({'tex0.raw'}, set(self.compare(a, b, True).diffs))

    def test_null_in_exact_and_shim_native(self):
        shim = self.derive(device_log())
        native = self.named(copy.deepcopy(shim))
        for t in native['textures']:
            t.pop('raw', None)
        self.assertEqual({'mesh.name', 'mesh.hash', 'tex0.src', 'tex0.raw'}, set(self.compare(shim, native, True).diffs))
        res, _ = semdraw.compare_paths(self.write(semdraw.dump(shim)), self.write(semdraw.dump(native)), True, True)
        self.assertEqual(('PARTIAL', set()), (res.verdict(), set(res.diffs)))
        native['layers']['3d'][0]['layout'] = None                                  # not a name: still a difference
        native['textures'][0]['hash'] = None
        res, _ = semdraw.compare_paths(self.write(semdraw.dump(shim)), self.write(semdraw.dump(native)), True, True)
        self.assertEqual({'layout', 'tex0.hash'}, set(res.diffs))
        with self.assertRaises(semdraw.Bad):
            semdraw.compare_paths(self.write(semdraw.dump(shim)), self.write(semdraw.dump(shim)), False, True)

    def test_required_null_on_both_sides_is_incomplete(self):
        for change, field in ((lambda x: x['layers']['3d'][0].update(layout=None), 'layout'),
                              (lambda x: x['textures'][0].update(w=None), 'tex0.w'),
                              (lambda x: x['textures'][0].update(h=None), 'tex0.h'),
                              (lambda x: x['textures'][0].update(form=None, hash=None, raw={'format': 0, 'hash': None}),
                               'tex0.form')):
            a = self.named(self.derive(device_log()))
            change(a)
            for exact in (True, False):
                res = self.compare(a, a, exact)
                self.assertEqual('INCOMPLETE', res.verdict(), field)
                self.assertIn(field, res.required())
            p = self.write(semdraw.dump(a))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(2, semdraw.main(['compare', '--discrete', p, p]))
            self.assertIn('REQUIRED BUT NULL: ', out.getvalue())

    def test_floats_fog_and_interleaving_are_recorded(self):
        d = device_draw()
        d['rs'] = [1 if n == 'FOGENABLE' else 0 for n in sorted(RS)]
        a = self.named(self.derive(device_log([d, device_draw(view=0, tex=(1, -1))])))
        self.assertEqual(2 * 3 * 16 + 2, self.compare(a, a, False).not_compared['floats'])
        for key in ('start', 'end'):
            b = copy.deepcopy(a)
            b['layers']['3d'][0]['mat']['fog'][key] = '40000000'
            self.assertEqual({f'mat.fog.{key}'}, set(self.compare(a, b, True).diffs))
            self.assertEqual(set(), set(self.compare(a, b, False).diffs))
        b = copy.deepcopy(a)
        b['layers']['3d'][0]['i'], b['layers']['2d'][0]['i'] = 1, 0
        self.assertEqual({semdraw.INTERLEAVE}, set(self.compare(a, b, False).diffs))
        self.assertNotIn(semdraw.INTERLEAVE, self.compare(a, a, False).not_compared)
        self.assertEqual({'i'}, set(self.compare(a, b, True).diffs))

    def test_texm_fields_and_head(self):
        a = self.named(self.derive(device_log()))
        a['layers']['3d'][0]['texm'] = [{'s': 0, 'count': 2, 'projected': False, 'src': 'uv0', 'm': bits(IDENT)}]
        for key, value in (('count', 3), ('projected', True), ('src', 'uv1')):
            b = copy.deepcopy(a)
            b['layers']['3d'][0]['texm'][0][key] = value
            for exact in (True, False):
                self.assertEqual({f'texm0.{key}'}, set(self.compare(a, b, exact).diffs), key)
        b = copy.deepcopy(a)
        b['layers']['3d'][0]['texm'] = []
        self.assertEqual({'texm0'}, set(self.compare(a, b, False).diffs))
        self.assertEqual({'texm0'}, set(self.compare(b, a, False).diffs))
        for key, value in (('shot', 't'), ('frame', 8)):
            b = copy.deepcopy(a)
            b[key] = value
            self.assertEqual({key}, set(self.compare(a, b, False).diffs))
        b = copy.deepcopy(a)
        b['layers']['3d'][0]['tex'] = [0, 0]                                        # stage 1
        self.assertEqual({'tex1'}, set(self.compare(a, b, False).diffs))

    def test_texm_count_and_flags_in_derivation(self):
        flags = TS.index('TEXTURETRANSFORMFLAGS')

        def log(stage_flags, ttf):
            ts = [[0] * len(TS), [0] * len(TS)]
            ts[0][flags] = stage_flags
            return device_log([device_draw(ts=ts, texm=[{'s': 0, 'ttf': ttf, 'tci': 0, 'm': IDENT,
                                                         'm_bits': bits(IDENT)}])])
        self.derive(log(2, 2))
        for bad in (log(3, 2), log(5, 5), log(256, 256), log(9, 9)):
            with self.assertRaises(semdraw.Bad):
                semdraw.derive(self.write(bad))
        good = self.derive(log(2, 2))
        for count in (0, 5):
            x = copy.deepcopy(good)
            x['layers']['3d'][0]['texm'][0]['count'] = count
            with self.assertRaises(semdraw.Bad):
                semdraw.validate(x)

    def test_unread_texm_columns(self):
        a = self.named(self.derive(device_log()))
        a['layers']['3d'][0]['texm'] = [{'s': 0, 'count': 2, 'projected': False, 'src': 'uv0', 'm': bits(IDENT)}]
        b = copy.deepcopy(a)
        b['layers']['3d'][0]['texm'][0]['m'][3] = 'deadbeef'        # column 3: never read under COUNT2
        res = self.compare(a, b, True)
        self.assertEqual('SAME', res.verdict())
        out = []
        semdraw.report(res, 1, 'exact', out.append)
        self.assertIn('draw-log masked: texm unread columns 8 elements of 1 record in 1 draw log (1 differed)', out[-1])
        b['layers']['3d'][0]['texm'][0]['m'][1] = 'deadbeef'        # column 1: read
        self.assertIn('texm0.m', self.compare(a, b, True).diffs)

    def three(self, prims=(1, 2, 3), **kw):
        """3d draws that differ in prims."""
        return self.named(self.derive(device_log([device_draw(prims=n, **kw) for n in prims])))

    def skins(self, prims=(1, 2, 3)):
        d = {'fvf': 0x252, 'stride': 44, 'skin': 1,
             'rs': [1 if n in ('ZENABLE', 'ZWRITEENABLE') else 0 for n in sorted(RS)]}
        return self.three(prims, **d)

    @staticmethod
    def swap(log, i, j):
        d = log['layers']['3d']
        d[i], d[j] = dict(d[j], i=d[i]['i']), dict(d[i], i=d[j]['i'])
        return log

    def test_order_is_compared_and_the_depth_mark_is_gone(self):
        a = self.three()
        b = self.swap(self.three(), 0, 1)
        for exact in (True, False):
            self.assertIn('prims', self.compare(a, b, exact).diffs)
        for d in b['layers']['3d'][:2]:                                     # 1.8's mark: no key of the format since 1.9
            d['sort'] = 'depth'
        with self.assertRaises(semdraw.Bad):
            self.compare(a, b, False)

    def test_matching_is_not_greedy(self):
        # a[0] matches either draw of b (its mesh name is null); a[1] only b[0]: taking b[0] for a[0] would fail a[1]
        a = self.skins((1, 1))
        b = copy.deepcopy(a)
        a['layers']['3d'][0]['mesh']['name'] = None
        b['layers']['3d'][0]['mesh']['name'] = 'C.ONE'
        a['layers']['3d'][1]['mesh']['name'] = 'C.ONE'
        b['layers']['3d'][1]['mesh']['name'] = 'C.TWO'
        res = self.compare(a, b, False)
        self.assertEqual((set(), 1, 1), (set(res.diffs), res.relaxed['skin'], res.not_compared['mesh.name']))
        # full matches first: with a free choice the pair with nothing null is taken
        for d in a['layers']['3d']:
            d['mesh']['name'] = 'C.M'
        b['layers']['3d'][0]['mesh']['name'], b['layers']['3d'][1]['mesh']['name'] = None, 'C.M'
        res = self.compare(a, b, False)
        self.assertEqual((set(), 1), (set(res.diffs), res.not_compared['mesh.name']))
        one = semdraw._match(semdraw.Result(False), a['layers']['3d'], a['textures'], b['layers']['3d'],
                             b['textures'], range(2))
        self.assertEqual(1, one[0][0])

    def test_skin_reorder(self):
        a = self.skins()
        b = self.swap(self.skins(), 0, 1)
        res = self.compare(a, b, True)
        self.assertEqual(('SAME', 2), (res.verdict(), res.relaxed['skin']))
        out = []
        semdraw.report(res, 1, 'exact', out.append)
        self.assertIn('skin draw order (#37): 2 skin draws in another order in 1 logs', out[-1])
        res = self.compare(a, b, False)                                     # O-DRW-4 (contract 1.9)
        self.assertEqual(('PARTIAL', 2, 3), (res.verdict(), res.relaxed['skin'], res.draws))
        out = []
        semdraw.report(res, 1, 'discrete', out.append)
        self.assertIn('skin draw order (#37): 2 skin draws in another order in 1 logs', out[-1])
        self.assertEqual(0, self.compare(a, self.skins(), False).relaxed['skin'])
        one = self.swap(self.skins(), 0, 1)                                 # marked in one log only
        for d in one['layers']['3d']:
            del d['skin']
        for pair in ((a, one), (one, a)):
            res = self.compare(*pair, False)
            self.assertEqual(('DIFF', 0), (res.verdict(), res.relaxed['skin']))
        for log in (a, b):                                                  # the same draws, unmarked
            for d in log['layers']['3d']:
                del d['skin']
        for exact in (True, False):
            self.assertEqual('DIFF', self.compare(a, b, exact).verdict())

    def test_skin_block_must_hold_the_same_draws(self):
        """O-DRW-4: another order in the block passes, another content of it never does."""
        def missing(log):
            log['layers']['3d'].pop()
            log['counts'] = {'draws': 2, '3d': 2, '2d': 0}

        def doubled(log):                       # as many draws, one twice, one gone
            d = log['layers']['3d']
            d[2] = dict(copy.deepcopy(d[0]), i=d[2]['i'])

        def one(change):
            return lambda log: change(log['layers']['3d'][0], log)

        def state(d, log):
            d['mat']['cull'] = 9

        def stage(d, log):
            d['mat']['stages'][1]['color_op'] = 7

        def texture(d, log):
            n = len(log['textures'])
            log['textures'].append(dict(copy.deepcopy(log['textures'][0]), id=n, hash='5' * 16))
            d['tex'][0] = n

        def no_texture(d, log):
            d['tex'][0] = None
        def null_hash(d, log):                  # a null is never equal
            texture(d, log)
            log['textures'][-1]['hash'] = None
        for change in (missing, doubled, one(state), one(null_hash), one(stage), one(texture), one(no_texture),
                       one(lambda d, log: d.update(verts=99)), one(lambda d, log: d.update(prims=99)),
                       one(lambda d, log: d.update(layout=['pos3', 'nrm3', 'uv0:2']))):
            a, b = self.skins(), self.swap(self.skins(), 0, 1)
            change(b)
            for exact in (True, False):
                self.assertEqual('DIFF', self.compare(a, b, exact).verdict())
        for exact in (True, False):             # a partial matching is none: one of the two draws fits
            self.assertEqual('DIFF', self.compare(self.skins((1, 1)), self.skins((3, 1)), exact).verdict())

    def test_skin_count_with_equal_draws(self):
        for exact in (True, False):
            res = self.compare(self.skins((1, 1, 2)), self.skins((2, 1, 1)), exact)
            self.assertEqual((set(), 2), (set(res.diffs), res.relaxed['skin']))

    def test_skin_mark_alone_is_not_enough(self):
        for change in (lambda d: d.update(topo='tri_strip'), lambda d: d.update(layout=['pos3']),
                       lambda d: d['mat'].update(blend={'src': 5, 'dst': 6, 'op': 1}),
                       lambda d: d['mat'].update(depth='off'),
                       lambda d: d['mat']['depth'].update(write=0),
                       lambda d: d['world'].__setitem__(12, '40000000'),
                       lambda d: d.update(view=bits(IDENT))):
            a, b = self.skins(), self.swap(self.skins(), 0, 1)
            for log in (a, b):
                for d in log['layers']['3d']:
                    change(d)
            for exact in (True, False):
                self.assertEqual('DIFF', self.compare(a, b, exact).verdict())

    def test_skin_draw_that_leaves_its_block(self):
        a, b = self.skins(), self.skins()
        for log in (a, b):                      # the last draw is no skin draw: the block is the first two
            del log['layers']['3d'][2]['skin']
        self.assertEqual('PARTIAL', self.compare(a, self.swap(copy.deepcopy(b), 0, 1), False).verdict())
        self.assertEqual('DIFF', self.compare(a, self.swap(copy.deepcopy(b), 1, 2), False).verdict())

    def test_skin_blocks_change_order(self):
        def two_blocks(order):
            """Four skin draws, the prims in ORDER; the first two under one camera, the last two under another."""
            log = self.skins(order)
            for d in log['layers']['3d'][2:]:
                d['proj'] = bits([2] + IDENT[1:])
            return log
        a = two_blocks((1, 2, 3, 4))
        self.assertEqual('PARTIAL', self.compare(a, two_blocks((2, 1, 4, 3)), False).verdict())
        for order in ((3, 4, 1, 2), (1, 3, 2, 4)):
            for exact in (True, False):
                self.assertEqual('DIFF', self.compare(a, two_blocks(order), exact).verdict())
        # under one camera nothing in the logs parts them: one block by its definition
        res = self.compare(self.skins((1, 2, 3, 4)), self.skins((3, 4, 1, 2)), False)
        self.assertEqual(('PARTIAL', 4), (res.verdict(), res.relaxed['skin']))

    def test_skin_block_ends_where_either_log_says(self):
        def camera(field):
            def change(log):
                m = log['layers']['3d'][0][field]
                for d in log['layers']['3d'][1:]:
                    d[field] = m[:12] + bits([9]) + m[13:]
            return change

        def gap(log):
            for d in log['layers']['3d'][1:]:
                d['i'] += 1
            two = self.derive(device_log([device_draw(view=0)]))['layers']['2d'][0]
            log['layers']['2d'] = [dict(two, i=1, mesh={'name': 'C.M', 'hash': '4' * 16}, tex=[0, None])]
            log['counts'] = {'draws': 4, '3d': 3, '2d': 1}
        for change in (camera('view'), camera('proj'), gap):
            for where in ((0,), (1,), (0, 1)):
                logs = [self.skins(), self.swap(self.skins(), 0, 1)]
                for n in where:
                    change(logs[n])
                res = self.compare(*logs, False)
                self.assertEqual(('DIFF', 0), (res.verdict(), res.relaxed['skin']), where)

    def test_skin_run_ends_at_a_camera_change_and_a_gap(self):
        def two_cameras(log):
            log['layers']['3d'][1]['proj'] = bits([2] + IDENT[1:])
            return log

        def gap(log):
            log['layers']['3d'][1]['i'], log['layers']['3d'][2]['i'] = 2, 3
            return log
        a, b = two_cameras(self.skins()), two_cameras(self.skins())
        self.swap(b, 0, 1)                      # the same draws, moved across the camera change
        for exact in (True, False):
            self.assertEqual('DIFF', self.compare(a, b, exact).verdict())
        d = self.skins()
        e = self.swap(self.skins(), 0, 1)
        for log in (d, e):
            gap(log)
            log['layers']['2d'] = [dict(self.derive(device_log([device_draw(view=0)]))['layers']['2d'][0], i=1,
                                        mesh={'name': 'C.M', 'hash': '4' * 16}, tex=[0, None])]
            log['counts'] = {'draws': 4, '3d': 3, '2d': 1}
        for exact in (True, False):
            self.assertEqual('DIFF', self.compare(d, e, exact).verdict())

    def test_empty_log_in_a_folder(self):
        full, empty = self.derive(device_log()), self.derive(device_log([]))
        folder = os.path.join(self.tmp.name, 'mixed')
        os.makedirs(folder)
        for name, log in (('sem_a.json', full), ('sem_b.json', empty)):
            with open(os.path.join(folder, name), 'w') as fh:
                fh.write(semdraw.dump(log))
        with self.assertRaises(semdraw.Bad):
            semdraw.compare_paths(folder, folder, True)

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


class Native(Case):
    """Logs a native client writes (contract 1.9, section 13.3, O-DRW-1, O-DRW-5): no raw, no skin."""

    def native(self, state=False, **kw):
        log = self.named(self.derive(device_log(**kw)))
        for t in log['textures']:
            t.pop('raw', None)
        if state:
            f = bits([1, 2, 3, 4])
            for d in log['layers']['3d'] + log['layers']['2d']:
                light = dict(n=1, type=1, diffuse=f, specular=f, ambient=f, position=f[:3], direction=f[:3], range=f[0],
                             falloff=f[0], attenuation=f[:3], theta=f[0], phi=f[0])
                d.update(program='fixed', lights=[light, dict(light, n=3, type=3)],
                         material=dict(diffuse=f, ambient=f, specular=f, emissive=f, power=f[0]),
                         bump=[dict(m=f, lscale=f[0], loffset=f[1])] * 2,
                         viewport=dict(x=0, y=0, w=640, h=480, min_z=f[0], max_z=f[1]), target='frame')
        return json.loads(json.dumps(log))

    def test_forms_and_kind(self):
        a = self.native()
        for form in semdraw.FORMS:
            a['textures'][0]['form'] = form
            self.assertEqual('SAME', self.compare(a, a, True).verdict(), form)
        cube = copy.deepcopy(a)
        cube['textures'][0]['kind'] = 'cube'
        self.assertEqual('SAME', self.compare(cube, cube, True).verdict())
        for pair in ((a, cube), (cube, a)):
            for exact in (True, False):
                self.assertEqual({'tex0.kind'}, set(self.compare(*pair, exact).diffs))
        for key, value in (('form', 'bc'), ('form', 'dxt1'), ('kind', '2d'), ('kind', None)):
            bad = copy.deepcopy(a)
            bad['textures'][0][key] = value
            with self.assertRaises(semdraw.Bad):
                semdraw.validate(bad)

    def test_the_shims_block_formats_and_cubes(self):
        for n, form in zip('12345', ('bc1', 'bc2', 'bc2', 'bc3', 'bc3')):
            src = device_log()
            src['textures'][0]['format'] = int.from_bytes(f'DXT{n}'.encode(), 'little')
            log = self.derive(src)
            self.assertEqual((form, '1' * 16), (log['textures'][0]['form'], log['textures'][0]['hash']))
            log['textures'][0]['form'] = 'bc3' if form == 'bc1' else 'bc1'          # not the form of that format
            with self.assertRaises(semdraw.Bad):
                semdraw.validate(log)
        for kind, want in ((5, 'cube'), (4, None)):                                 # a volume texture has no kind
            src = device_log()
            src['textures'][0]['type'] = kind
            t = self.derive(src)['textures'][0]
            self.assertEqual((want, None, None, None), (t.get('kind'), t['w'], t['form'], t['hash']))

    def test_layout_order_and_the_bump_basis(self):
        a = self.native()
        d = a['layers']['3d'][0]
        for good in (['pos3', 'nrm3', 'col0', 'uv0:2', 'uv1:3', 'uv2:3', 'uv3:3'], ['pos4t', 'col0', 'col1'], ['pos3']):
            d['layout'] = good
            semdraw.validate(a)
        for bad in (['nrm3', 'pos3'], ['pos3', 'col0', 'nrm3'], ['pos3', 'uv1:3'], ['pos3', 'uv0:2', 'uv0:2'],
                    ['pos3', 'pos3'], ['pos3', 'uv0:2', 'col0']):
            d['layout'] = bad
            with self.assertRaises(semdraw.Bad):
                semdraw.validate(a)

    def test_no_exception_between_native_logs(self):
        """O-DRW-1: a column the device never reads counts, unless one of the logs is the shim's"""
        a = self.native()
        a['layers']['3d'][0]['texm'] = [{'s': 0, 'count': 2, 'projected': False, 'src': 'uv0', 'm': bits(IDENT)}]
        b = copy.deepcopy(a)
        b['layers']['3d'][0]['texm'][0]['m'][3] = 'deadbeef'
        self.assertEqual({'texm0.m'}, set(self.compare(a, b, True).diffs))
        shim = copy.deepcopy(b)
        shim['textures'][0]['raw'] = {'format': 0x35545844, 'hash': '1' * 16}
        self.assertEqual({'tex0.raw'}, set(self.compare(a, shim, True).diffs) - {'tex1.raw'})
        with self.assertRaises(semdraw.Bad):
            semdraw.compare_paths(self.write(semdraw.dump(a)), self.write(semdraw.dump(b)), True, True)

    def test_names_null_on_both_sides(self):
        """O-DRW-5: equal where the hash is known and equal; null against a value stays a difference"""
        a = self.native()
        for d in a['layers']['3d'] + a['layers']['2d']:
            d['mesh']['name'] = None
        for t in a['textures']:
            t['src'] = None
        res = self.compare(a, a, True)
        self.assertEqual(('SAME', {'mesh.name': 2, 'tex0.src': 2}), (res.verdict(), dict(res.nulls)))
        out = []
        semdraw.report(res, 1, 'exact', out.append)
        self.assertIn('; names null on both sides: 4; all-state keys in neither (1); ', out[-1])
        for exact in (True, False):
            self.assertEqual({'mesh.name', 'tex0.src'}, set(self.compare(a, self.native(), exact).diffs))
        b = copy.deepcopy(a)
        b['layers']['3d'][0]['mesh']['hash'] = '5' * 16
        self.assertEqual({'mesh.hash'}, set(self.compare(a, b, True).diffs))
        for d in a['layers']['3d']:                                                 # the data could not be read
            d['mesh']['hash'] = None
        res = self.compare(a, a, True)
        self.assertEqual(('PARTIAL', {'mesh.name': 1, 'mesh.hash': 1}), (res.verdict(), dict(res.not_compared)))
        a['textures'][0]['hash'] = None
        self.assertEqual('INCOMPLETE', self.compare(a, a, True).verdict())

    def test_all_state_keys(self):
        a = self.native(True)
        self.assertEqual('SAME', self.compare(a, a, True).verdict())
        res = self.compare(a, a, False)
        self.assertEqual(('PARTIAL', {'floats'}), (res.verdict(), set(res.not_compared)))
        one = '40400001'
        floats = {'lights': lambda d: d['lights'][1].update(range=one), 'material': lambda d: d['material'].update(power=one),
                  'bump': lambda d: d['bump'][1]['m'].__setitem__(2, one), 'viewport': lambda d: d['viewport'].update(max_z=one)}
        others = {'program': lambda d: d.update(program='bump'), 'viewport': lambda d: d['viewport'].update(w=9),
                  'target': lambda d: d.update(target={'w': 64, 'h': 64, 'form': 'rgba8'}),
                  'lights': lambda d: d['lights'][0].update(type=2)}
        gone = {'lights': lambda d: d['lights'].pop()}
        for changes, discrete in ((floats, False), (others, True), (gone, True)):
            for key, change in changes.items():
                b = copy.deepcopy(a)
                change(b['layers']['3d'][0])
                for pair in ((a, b), (b, a)):
                    self.assertEqual({key}, set(self.compare(*pair, True).diffs))
                    self.assertEqual({key} if discrete else set(), set(self.compare(*pair, False).diffs), key)

    def test_all_state_keys_in_one_log_are_never_equal(self):
        a, b = self.native(True), self.native()
        for pair in ((a, b), (b, a)):
            for exact in (True, False):
                res = self.compare(*pair, exact)
                self.assertEqual(('INCOMPLETE', ['all-state keys']), (res.verdict(), res.required()))
        shim = self.derive(device_log())
        res, _ = semdraw.compare_paths(self.write(semdraw.dump(shim)), self.write(semdraw.dump(a)), True, True)
        self.assertEqual('INCOMPLETE', res.verdict())

    def test_all_state_keys_malformed(self):
        d3 = lambda x: x['layers']['3d'][0]
        for change in (lambda x: d3(x).pop('bump'), lambda x: [d3(x).pop(k) for k in semdraw.ALL_STATE],
                       lambda x: x['textures'][0].update(raw={'format': 0x35545844, 'hash': None}),
                       lambda x: d3(x).update(skin=True), lambda x: d3(x).update(program=''),
                       lambda x: d3(x)['lights'].reverse(), lambda x: d3(x)['lights'][0].update(type=0),
                       lambda x: d3(x)['lights'][0].update(range=1.0), lambda x: d3(x)['lights'][0]['position'].pop(),
                       lambda x: d3(x)['material'].pop('power'), lambda x: d3(x)['bump'].pop(),
                       lambda x: d3(x)['viewport'].update(w=-1), lambda x: d3(x).update(target='screen'),
                       lambda x: d3(x).update(target={'w': 1, 'h': 1, 'form': None})):
            x = self.native(True)
            change(x)
            with self.assertRaises(semdraw.Bad):
                semdraw.validate(x)


class Record(Case):
    """Clears, copies, unlogged drawing and the writer's errors (contract 1.10, section 13.3; proposed)."""

    native = Native.native

    def recorded(self):
        log = self.native(True)
        view = copy.deepcopy(log['layers']['3d'][0]['viewport'])
        place = dict(level=0, face=0, x=0, y=0, w=8, h=8)
        log.update(unlogged=dict(sky=0, sky_bloom=0, movie=0), errors=[], ops=[
            dict(at=0, op='clear', target='frame', viewport=view, color=0, z='3f800000'),
            dict(at=1, op='copy', source=0, **{'from': place}, target=dict(w=8, h=8, form='rgba8'), to=dict(place)),
            dict(at=log['counts']['draws'], op='clear', target='frame', viewport=view, color=None, z='3f800000')])
        return json.loads(json.dumps(log))

    def test_equal(self):
        a, out = self.recorded(), []
        res = self.compare(a, a, True)
        semdraw.report(res, 1, 'exact', out.append)
        self.assertEqual('SAME', res.verdict())
        self.assertIn('; clears and copies in both (1); relaxed', out[-1])
        res = self.compare(a, a, False)
        self.assertEqual(('PARTIAL', {'floats'}), (res.verdict(), set(res.not_compared)))

    def test_ops_differ(self):
        for change, discrete in ((lambda o: o.pop(), True), (lambda o: o[0].update(color=1), True),
                                 (lambda o: o[0].update(color=None), True), (lambda o: o[0].update(z=None), True),
                                 (lambda o: o[0].update(z='3f000000'), False), (lambda o: o[0].update(at=1), True),
                                 (lambda o: o[0]['viewport'].update(w=9), True),
                                 (lambda o: o[0]['viewport'].update(max_z='3f000000'), False),
                                 (lambda o: o[1].update(source='frame'), True), (lambda o: o[1]['to'].update(x=1), True),
                                 (lambda o: o[1]['from'].update(face=1), True), (lambda o: o[1].update(target='frame'), True),
                                 (lambda o: o.reverse() or [x.update(at=0) for x in o], True)):
            a, b = self.recorded(), self.recorded()
            change(b['ops'])
            for pair in ((a, b), (b, a)):
                self.assertEqual({'ops'}, set(self.compare(*pair, True).diffs))
                self.assertEqual({'ops'} if discrete else set(), set(self.compare(*pair, False).diffs))

    def test_a_copys_source_is_its_texture_not_its_number(self):
        a = self.recorded()
        a['textures'].append(dict(a['textures'][0], id=len(a['textures']), hash='7' * 16))
        b = copy.deepcopy(a)
        a['ops'].append(dict(a['ops'][1], at=a['counts']['draws'], source=len(a['textures']) - 1))
        b['ops'].append(dict(a['ops'][-1], source=0))
        b['ops'][1]['source'] = len(b['textures']) - 1
        self.assertEqual({'tex(copied).hash'}, set(self.compare(a, b, True).diffs))
        for x in (a, b):
            x['textures'][-1]['hash'] = x['textures'][0]['hash']
        self.assertEqual('SAME', self.compare(a, b, True).verdict())
        b['textures'][-1]['src'] = None                                             # O-DRW-5: a name in one log only
        for exact in (True, False):
            self.assertEqual({'tex(copied).src'}, set(self.compare(a, b, exact).diffs))

    def test_unlogged_drawing_is_never_the_same(self):
        for key in ('sky', 'sky_bloom', 'movie'):
            a, b = self.recorded(), self.recorded()
            a['unlogged'][key] = 1
            for exact in (True, False):
                for pair in ((a, b), (b, a)):
                    self.assertEqual({f'unlogged.{key}'}, set(self.compare(*pair, exact).diffs))
                res = self.compare(a, a, exact)
                self.assertEqual(('INCOMPLETE', ['unlogged drawing']), (res.verdict(), res.required()))

    def test_an_error_is_not_comparable(self):
        a, b = self.recorded(), self.recorded()
        b['errors'] = ['unknown target']
        b['layers']['3d'][0]['target'] = b['ops'][0]['target'] = None
        semdraw.validate(b)
        for pair in ((a, b), (b, a), (b, b), (b, self.native(True))):
            for exact in (True, False):
                with self.assertRaisesRegex(semdraw.Bad, 'frame .* unknown target'):
                    self.compare(*pair, exact)

    def test_in_one_log_only(self):
        a, b = self.recorded(), self.native(True)
        a['textures'][0]['drawn'] = True
        for pair in ((a, b), (b, a)):
            for exact in (True, False):
                res = self.compare(*pair, exact)
                self.assertEqual(('INCOMPLETE', ['the record of clears and copies']), (res.verdict(), res.required()))

    def test_drawn_textures_are_named_not_excepted(self):
        a = self.recorded()
        a['textures'][0]['drawn'] = True
        res = self.compare(a, a, True)
        self.assertEqual('SAME', res.verdict())
        self.assertGreater(res.drawn['uses'], 0)
        b = copy.deepcopy(a)
        b['textures'][0]['hash'] = '7' * 16
        b['ops'] = a['ops'] = []
        res, out = self.compare(a, b, True), []
        semdraw.report(res, 1, 'exact', out.append)
        self.assertEqual({'tex0.hash'}, set(res.diffs))
        self.assertRegex(out[-1], r'textures drawn into: (\d+) uses, \1 with another hash')
        self.assertIn('tex0.drawn', self.compare(a, dict(self.recorded(), ops=[]), True).diffs)

    def test_malformed(self):
        def first(x):
            return x['ops'][0]
        for change in (lambda x: x['textures'].append(dict(x['textures'][0], id=len(x['textures']))),
                       lambda x: x.pop('ops'), lambda x: x.pop('errors'), lambda x: x['unlogged'].pop('sky'),
                       lambda x: x['unlogged'].update(sky=-1), lambda x: x.update(errors=['']),
                       lambda x: first(x).update(op='present'), lambda x: first(x).update(target=None),
                       lambda x: first(x).update(z=1.0), lambda x: first(x).update(color=-1),
                       lambda x: first(x).update(at=2), lambda x: x['ops'][2].update(at=99),
                       lambda x: x['ops'][1].update(source=99), lambda x: x['ops'][1]['to'].pop('face'),
                       lambda x: x['textures'][0].update(drawn=False), lambda x: x['layers']['3d'][0].update(target=None),
                       lambda x: [d.pop(k) for l in x['layers'].values() for d in l for k in semdraw.ALL_STATE]):
            x = self.recorded()
            semdraw.validate(x)
            change(x)
            with self.assertRaises(semdraw.Bad):
                semdraw.validate(x)
        x = self.native(True)
        x['textures'][0]['drawn'] = True                                            # without the three keys
        with self.assertRaises(semdraw.Bad):
            semdraw.validate(x)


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
        self.assertEqual(('SAME', {}, {'mesh.name': 1, 'tex0.src': 1}),
                         (res.verdict(), dict(res.not_compared), dict(res.nulls)))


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
