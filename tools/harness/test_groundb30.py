"""groundb30.py: the ground texture of sector 2409 passes by its calculated list, and nothing else does."""
import contextlib
import copy
import io
import json
import os
import re
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import baseline  # noqa: E402
import bmp2png  # noqa: E402
import detrun  # noqa: E402
import groundb30  # noqa: E402
import semdraw  # noqa: E402
from test_capture_native import sem_log  # noqa: E402

STORED, OTHER = '162591a3dcead86b', '0c0619117347426a'      # x64: value 0, value 37059
STORED86, OTHER86 = '8ff25d9bb15a2d70', 'da15b826a8a6dde1'
PLANTED = {'texel (100,100) red +1': 'f739ea1381a18657', 'texel (1,0) blue +1': 'f5fb5d07844adfdf',
           'corner (0,0) red +1': 'a896246d8e86b0cf', 'seam (511,510) green -1': 'a0245b1e8c14378b',
           'texel (53,406) blue -1, the other client\'s': OTHER86}


def table(value, client='x64', **changed):
    """A made-up river4.pld whose six cells are as calculated for VALUE; CHANGED: {table name: (index, new value)}."""
    data, n = groundb30.read_list(), groundb30.SIDE ** 2
    lights = [row for at, row in data['lights'] if at <= value][-1]
    single = data['clients'][client]['single_product']
    east = {k: groundb30.angle(s, single) for k, s in zip(('corner', 'seam'), groundb30.slopes(data['east'], value))}
    t = {name: [7] * n for name, _ in groundb30.pldcheck.TABLES}
    for (cell, kind), light in zip(groundb30.CELLS, lights):
        i = groundb30.index_of(cell)
        t['table_1EC'][i] = east[kind]
        for name, v in zip(groundb30.LIGHTS, light):
            t[name][i] = v
    for name, (i, v) in changed.items():
        t[name][i] = v
    return struct.pack('<I', n) + b''.join(struct.pack(f'<{n}{"H" if size == 2 else "B"}', *t[name])
                                           for name, size in groundb30.pldcheck.TABLES) + bytes(256 * 12)


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dirs = [os.path.join(tmp.name, x) for x in 'ab']
        data = copy.deepcopy(groundb30.read_list())
        rest = groundb30.rest_sha256(groundb30.table_of(table(0)))      # the made-up table's own sum
        for c in data['clients'].values():
            c['table_rest_sha256'] = rest
        patch = mock.patch.object(groundb30, 'read_list', lambda: data)
        patch.start()
        self.addCleanup(patch.stop)
        for d in self.dirs:
            os.makedirs(d)
            self.stored(d)

    def stored(self, d, yes=True):
        p = os.path.join(d, 'manifest.json')
        if yes:
            with open(p, 'w', encoding='utf-8') as f:
                json.dump({'method': 'det', 'files': {'sem_x_00001.json': {}}}, f)
        elif os.path.isfile(p):
            os.remove(p)

    def keep(self, d, raw, under='user'):
        p = os.path.join(d, under, 'cache', 'data', 'client', 'output')
        os.makedirs(p, exist_ok=True)
        with open(os.path.join(p, 'river4.pld'), 'wb') as f:
            f.write(raw)

    def log(self, hashed, shot=groundb30.SHOT, **texture):
        """A native log whose 3D draws have the ground in stage 0."""
        log = json.loads(sem_log(shot=shot))
        log['textures'].append(dict(id=len(log['textures']), hash=hashed, **{**groundb30.TEXTURE, **texture}))
        for dr in log['layers']['3d']:
            dr['tex'] = [len(log['textures']) - 1, 1]
        log['layers']['2d'][0]['tex'] = [1, 0]          # every texture has two uses: a test may take one away
        semdraw.validate(log)
        return log

    def diff(self, a, b, scenario=groundb30.SCENARIO, notes=True):
        """(what baseline says differs, its notes) of two logs written into the two run folders."""
        paths, said = [], [] if notes else None
        for d, log in zip(self.dirs, (a, b)):
            paths.append(os.path.join(d, 'sem_x_00001.json'))
            with open(paths[-1], 'w', encoding='utf-8') as f:
                json.dump(log, f)
        return baseline.semlog_exact_diff(*paths, scenario, said), said

    def refused(self, a, b, **kw):
        d, said = self.diff(a, b, **kw)
        self.assertIn('differ', d or 'nothing')         # a real difference, not a log that cannot be read
        self.assertNotIn('NOT COMPARABLE', d)
        self.assertFalse(said)
        return d


class List(unittest.TestCase):
    def test_every_value_has_one_hash_and_no_hash_two_clients(self):
        data = groundb30.read_list()
        seen = []
        for name, c in data['clients'].items():
            starts = [a for a, _ in c['hashes']]
            self.assertEqual((0, sorted(set(starts))), (starts[0], starts))
            self.assertLess(starts[-1], 65536)
            seen += [h for _, h in c['hashes']]
            self.assertEqual((0, starts[1] - 1), groundb30.values_of(data, name, c['hashes'][0][1]))
        self.assertEqual((28, 28), (len(seen), len(set(seen))))
        self.assertEqual({'x64', 'x86'}, set(data['clients']))
        self.assertFalse({h for k, h in PLANTED.items() if 'other client' not in k} & set(seen))


class Settle(Case):
    def test_two_listed_hashes_pass_and_are_named(self):
        for a, b, name in ((STORED, OTHER, 'x64'), (OTHER, STORED, 'x64'), (STORED86, OTHER86, 'x86')):
            d, said = self.diff(self.log(a), self.log(b))
            self.assertIsNone(d)
            self.assertEqual(1, len(said))
            self.assertTrue(said[0].startswith(f'{baseline.LISTED} {name}: {a} (values '))
            self.assertIn(b, said[0])
            self.assertNotIn(', ', said[0])             # the summary is split there

    def test_equal_logs_say_nothing(self):
        self.assertEqual((None, []), self.diff(self.log(STORED), self.log(STORED)))

    def test_only_where_baseline_asks_for_it(self):
        self.refused(self.log(STORED), self.log(OTHER), notes=False)

    def test_planted_faults(self):
        for what, h in PLANTED.items():
            with self.subTest(what):
                self.refused(self.log(STORED), self.log(h))
                self.refused(self.log(h), self.log(STORED))

    def test_the_clients_lists_do_not_mix(self):
        self.refused(self.log(STORED), self.log(STORED86))

    def test_another_scenario_or_shot(self):
        self.refused(self.log(STORED), self.log(OTHER), scenario='sp_land')
        self.refused(self.log(STORED, shot='surface_3679'), self.log(OTHER, shot='surface_3679'))

    def test_another_texture(self):
        for k, v in (('w', 256), ('h', 256), ('form', 'bc3'), ('src', 'a.tga')):
            with self.subTest(k):
                self.refused(self.log(STORED, **{k: v}), self.log(OTHER, **{k: v}))
        a, b = self.log(STORED), self.log(OTHER)
        for log in (a, b):
            log['textures'][-1]['raw'] = {'format': 21, 'hash': STORED}         # the shim's log, never a native one
        self.assertEqual((None, None), groundb30.settle(groundb30.SCENARIO, a, b,
                                                       [os.path.join(d, 'sem_x_00001.json') for d in self.dirs]))

    def test_another_place(self):
        for layer, stage in (('3d', 1), ('2d', 0)):
            with self.subTest(layer=layer, stage=stage):
                a, b = self.log(STORED), self.log(OTHER)
                for log in (a, b):
                    log['layers'][layer][0]['tex'][stage] = len(log['textures']) - 1
                self.refused(a, b)

    def test_a_recorded_copy_of_it(self):
        a, b = self.log(STORED), self.log(OTHER)
        for log in (a, b):
            log['ops'] = [{'at': 0, 'op': 'copy', 'source': len(log['textures']) - 1, 'from': None, 'target': None, 'to': None}]
        paths = [os.path.join(d, 'sem_x_00001.json') for d in self.dirs]
        self.assertEqual((None, None), groundb30.settle(groundb30.SCENARIO, a, b, paths))
        for log in (a, b):
            log['ops'] = []
        self.assertTrue(groundb30.settle(groundb30.SCENARIO, a, b, paths)[0])

    def test_what_is_not_this_rules_case(self):
        paths = [os.path.join(d, 'sem_x_00001.json') for d in self.dirs]
        good = self.log(STORED), self.log(OTHER)
        self.assertTrue(groundb30.settle(groundb30.SCENARIO, *copy.deepcopy(good), paths)[0])

        def shim(log):                      # the shim's log by another texture: the ground's own entry is as it should be
            log['textures'][0]['raw'] = {'format': 21, 'hash': STORED}

        def shot(log):
            log['shot'] = 'surface_3679'

        def key(log):
            log['textures'][-1]['new'] = 1
        for change in (shim, shot, key):
            for which in ((0,), (1,), (0, 1)):
                with self.subTest(change.__name__, logs=which):
                    logs = copy.deepcopy(good)
                    for i in which:
                        change(logs[i])
                    self.assertEqual((None, None), groundb30.settle(groundb30.SCENARIO, *logs, paths))
        self.assertEqual((None, None), groundb30.settle(groundb30.SCENARIO, good[0], copy.deepcopy(good[0]), paths))

    def test_two_such_textures(self):
        a, b = self.log(STORED), self.log(OTHER)
        for log in (a, b):
            log['textures'].append(dict(log['textures'][-1], id=len(log['textures']), hash=STORED))
            log['layers']['3d'][0]['tex'][1] = len(log['textures']) - 1
        self.refused(a, b)

    def test_one_shot_of_another_name(self):
        self.refused(self.log(STORED), self.log(OTHER, shot='surface_3679'))
        self.refused(self.log(STORED, shot='surface_3679'), self.log(OTHER))

    def test_a_second_difference(self):
        def prims(log):
            log['layers']['3d'][0]['prims'] += 1

        def texture(log):
            log['textures'][0]['hash'] = STORED

        def frame(log):
            log['frame'] += 1

        def second(log):
            log['textures'].append(dict(log['textures'][-1], id=len(log['textures'])))
            log['layers']['3d'][0]['tex'][1] = len(log['textures']) - 1
        for change in (prims, texture, frame, second):
            with self.subTest(change.__name__):
                b = self.log(OTHER)
                a = copy.deepcopy(b)
                a['textures'][-1]['hash'] = STORED
                self.assertIsNone(self.diff(a, b)[0])                           # the same pair passes without it
                change(b)
                self.refused(a, b)


class Tables(Case):
    def pair(self, raw):
        self.stored(self.dirs[1], False)
        if raw is not None:
            self.keep(self.dirs[1], raw)
        return self.log(STORED), self.log(OTHER)

    def test_a_table_that_fits(self):
        for value in (35975, 37059, 39514):             # the first, one and the last value of OTHER
            d, said = self.diff(*self.pair(table(value)))
            self.assertIsNone(d)
            self.assertIn('its table fits', said[0])
            self.stored(self.dirs[1])

    def test_a_new_run_without_its_table(self):
        self.assertIn('no river4.pld', self.refused(*self.pair(None)))

    def test_a_table_of_another_value(self):
        for value in (0, 35974, 39515):
            self.assertIn('fit no value', self.refused(*self.pair(table(value))))
            self.stored(self.dirs[1])

    def test_one_changed_entry(self):
        corner, seam, beside = 0, 510 * 512, 1
        for name, i, v, said in (('table_1EC', beside, 8, 'outside'), ('table_1F0', beside, 8, 'outside'),
                                 ('table_1E8', corner, 8, 'outside'), ('normal_index_1E4', corner, 8, 'outside'),
                                 ('table_1EC', corner, 8, 'fit no value'), ('table_1EC', seam, 8, 'fit no value'),
                                 ('table_1F4', corner, 8, 'fit no value'), ('table_1F8', seam, 8, 'fit no value')):
            with self.subTest(name, i=i):
                self.assertIn(said, self.refused(*self.pair(table(37059, **{name: (i, v)}))))
                self.stored(self.dirs[1])

    def test_every_kept_table_is_looked_at(self):
        a, b = self.pair(table(37059))
        for under in ('outfiles', '.hidden', 'zlast'):
            with self.subTest(under):
                self.keep(self.dirs[1], table(0), under)
                self.assertIn('fit no value', self.refused(a, b))
                self.keep(self.dirs[1], table(37059), under)
                self.assertIsNone(self.diff(a, b)[0])

    def test_only_a_stored_runs_manifest_waives_the_table(self):
        a, b = self.pair(None)
        for man in ('', '[]', '{}', '{"method": "det", "files": {}}', '{"method": "real", "files": {"sem_x_00001.json": {}}}'):
            with self.subTest(man):
                with open(os.path.join(self.dirs[1], 'manifest.json'), 'w', encoding='utf-8') as f:
                    f.write(man)
                self.assertIn('no river4.pld', self.refused(a, b))

    def test_the_clients_own_rounding_of_the_angle(self):
        # 31105: only the rounded product gives x64's angle; 32066: a double arctangent gives neither client's
        for value, other in ((31105, True), (32066, True), (31000, False)):
            with self.subTest(value):
                self.assertEqual(other, table(value) != table(value, 'x86'))
        h = {c: next(h for a, h in reversed(groundb30.read_list()['clients'][c]['hashes']) if a <= 31105)
             for c in ('x64', 'x86')}
        for client, stored in (('x64', STORED), ('x86', STORED86)):
            for made_by in ('x64', 'x86'):
                with self.subTest(client=client, made_by=made_by):
                    self.stored(self.dirs[1], False)
                    self.keep(self.dirs[1], table(31105, made_by))
                    d, _ = self.diff(self.log(stored), self.log(h[client]))
                    self.assertEqual(client == made_by, d is None, d)

    def test_a_broken_table(self):
        self.assertIn('unreadable', self.refused(*self.pair(table(37059)[:-5000])))

    def test_a_stored_runs_table_is_looked_at_too(self):
        self.keep(self.dirs[0], table(37059))
        self.assertIn('fit no value', self.refused(self.log(STORED), self.log(OTHER)))


class Named(Case):
    """What passes by the list is said by every command that compares runs, down to the RES line."""

    def run_dir(self, parent, name, h, stored=False, frame=9, prims=0):
        d = os.path.join(parent, name)
        os.makedirs(d)
        shot = f'shot_{groundb30.SHOT}_{frame:05d}.png'
        bmp2png.write_png(os.path.join(d, shot), 8, 8, [bytes(24)] * 8)
        log = self.log(h)
        log['frame'] = frame
        log['layers']['3d'][0]['prims'] += prims
        sc = groundb30.SCENARIO
        for n, x in ((shot.replace('shot_', 'sem_').replace('.png', '.json'), log),
                     ('contract.json', {'contract': '1.8', 'binding': 'native', 'client': 'next-transitional', 'build': 'x',
                                        'profiles': ['draw'], 'file_events': 'load', 'deviations': []}),
                     (f'result-{sc}.json', {'name': sc, 'passed': True, 'expected_fail': None, 'tick_end': 500})):
            baseline.write_json(os.path.join(d, n), x)
        with open(os.path.join(d, 'e2e.log'), 'w', encoding='utf-8') as f:
            f.write(f'00:00:00 scenario {sc}\n00:00:01   shot {groundb30.SHOT} taken\n')
        baseline.write_json(os.path.join(d, 'packets.json'), {sc: ['A 4']})
        with open(os.path.join(d, 'd3d8shot_stamps.log'), 'w', encoding='utf-8') as f:
            f.write('  1 @1 load: \\\\a.ini = ok exe:a.ini 4 0123456789abcdef\n')
        if stored:
            baseline.write_json(os.path.join(d, 'manifest.json'), {
                'schema': 1, 'scenario': sc, 'verdict': 'PASS', 'method': 'det', 'client': {'name': 'x-00000000'},
                'env': 'box-8x8', 'shots': [[groundb30.SHOT, shot]], 'drawlogs': [], 'audio': None,
                'files': {n: {'sha256': baseline.sha256_file(os.path.join(d, n)), 'bytes': os.path.getsize(os.path.join(d, n))}
                          for n in sorted(os.listdir(d))}})
        elif h == OTHER:
            self.keep(d, table(37059))
        return d

    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(list(argv))
        return rc, out.getvalue()

    def store(self, *hashes, root='store', **kw):
        root = os.path.join(self.tmp, root)
        unit = os.path.join(root, 'runs', 'x-00000000', 'box-8x8', groundb30.SCENARIO)
        for n, h in enumerate(hashes):
            self.run_dir(unit, f'20261230-00000{n}', h, stored=True, **kw)
        return root, unit

    def setUp(self):
        super().setUp()
        self.tmp = os.path.dirname(self.dirs[0])
        self.line = rf'(?m)^{groundb30.SCENARIO}: SAME.*{re.escape(baseline.LISTED)} x64: '

    def test_compare_runs(self):
        a, b = self.run_dir(self.tmp, 'r1', STORED, stored=True), self.run_dir(self.tmp, 'r2', OTHER)
        rc, out = self.cli('compare-runs', '--exact', a, b)
        self.assertEqual(0, rc, out)
        self.assertRegex(out, self.line)
        self.assertIn(f'baseline compare-runs: {baseline.LISTED} in 1 scenario(s): {groundb30.SCENARIO}', out)
        rc, out = self.cli('compare-runs', '--exact', a, a)
        self.assertEqual(0, rc, out)
        self.assertNotIn('calculated list', out)

    def test_verify(self):
        for name, hashes, prims, rc_want in (('one', (STORED,), 0, 0), ('another stored run', (OTHER, STORED), 0, 0),
                                             ('a difference beside it', (STORED,), 1, 1)):
            with self.subTest(name):
                root, _ = self.store(*hashes, root=name)
                mine = self.run_dir(self.tmp, 'mine ' + name, OTHER, prims=prims)
                rc, out = self.cli('verify', '--exact', '--store', root, '--run', mine, '--client', 'x-00000000',
                                   '--allow-stale')
                self.assertEqual(rc_want, rc, out)
                if rc_want:             # it does not pass, so the list let nothing pass
                    self.assertNotIn('calculated list', out)
                    self.assertNotIn('listed-b30', out)
                    continue
                self.assertRegex(out, self.line if len(hashes) == 1 else self.line.replace('SAME.*', 'SAME.*against .*'))
                self.assertIn(f'baseline verify --exact --run: {baseline.LISTED} in 1 scenario(s): ', out)
                self.assertRegex(out, r'(?m)^RES  ?PASS .* listed-b30=1$')

    def test_verify_with_a_difference_in_another_layer(self):
        root, _ = self.store(STORED)
        mine = self.run_dir(self.tmp, 'mine', OTHER)
        bmp2png.write_png(os.path.join(mine, f'shot_{groundb30.SHOT}_00009.png'), 8, 8, [bytes(24)] * 7 + [b'\1' * 24])
        with open(os.path.join(mine, 'contract.json'), encoding='utf-8') as f:
            con = json.load(f)
        for d in [mine] + [os.path.join(p, x) for p, ds, _ in os.walk(root) for x in ds if x.startswith('2026')]:
            baseline.write_json(os.path.join(d, 'contract.json'), dict(con, profiles=['draw', 'pixels']))
        rc, out = self.cli('verify', '--exact', '--store', root, '--run', mine, '--client', 'x-00000000', '--allow-stale')
        self.assertEqual(1, rc, out)
        self.assertRegex(out, rf'(?m)^{groundb30.SCENARIO}: DIFF shot .*{re.escape(baseline.LISTED)}')
        self.assertRegex(out, r'(?m)^RES  ?FAIL .* listed-b30=1$')

    def test_the_stored_pairs(self):
        """capture and resummarize print print_diffs(write_exact(folder)); the store's list reads exact.json."""
        root, unit = self.store(STORED, OTHER)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, baseline.print_diffs('u', baseline.write_exact(unit)))
        self.assertRegex(out.getvalue(), rf'(?m)^baseline: u .* vs .*: {re.escape(baseline.LISTED)} x64: ')
        self.assertIn(baseline.LISTED, baseline.read_json(os.path.join(unit, baseline.EXACT_FILE))['rule'])
        self.assertIn(f'every pair exact, 1 {baseline.LISTED}', self.cli('list', '--store', root)[1])
        self.assertEqual('u: 2 runs, every pair exact', baseline.stored_line('u', 2, []))
        self.assertEqual(f'u: 2 runs, every pair exact, 1 {baseline.LISTED}',
                         baseline.stored_line('u', 2, baseline.write_exact(unit)))

    def test_check_recapture(self):
        for name, new, old in (('against the stored', (OTHER,), (STORED,)), ('its own runs', (STORED, OTHER), (STORED,))):
            with self.subTest(name):
                units = [self.store(*h, root=name + side)[1] for h, side in ((new, 'new'), (old, 'old'))]
                _, out = self.cli('check-recapture', *units)
                self.assertRegex(out, rf'(?m)^.*{groundb30.SCENARIO}: SAME.*{re.escape(baseline.LISTED)}')
                self.assertEqual(len(new) == 2, "the re-capture's runs" in out, out)

    def test_the_battery(self):
        note = f'draw logs equal, {baseline.LISTED} x64: a / b'
        rows = [('s', 'ours-1 vs ours-2', 'SAME', note), ('s', 'ours-1 vs ours-3', 'SAME', '1 draw logs equal')]
        self.assertRegex(detrun.res_summary(rows, 0, {'ours-1': 0}, [], 'o'), r' listed-b30=1$')
        self.assertNotIn('listed', detrun.res_summary(rows[1:], 0, {'ours-1': 0}, [], 'o'))
        text = detrun.format_table(['s'], [], ['ours-1', 'ours-2'], {('ours-1', 'ours-2'): {'s': ('SAME', note)}})
        self.assertIn('1 by the calculated list (B-30)', text.splitlines()[-1])


if __name__ == '__main__':
    unittest.main()
