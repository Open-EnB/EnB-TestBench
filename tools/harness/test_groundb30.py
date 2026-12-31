"""groundb30.py: the ground texture of sector 2409 passes by its calculated list, and nothing else does."""
import copy
import json
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import baseline  # noqa: E402
import groundb30  # noqa: E402
import semdraw  # noqa: E402
from test_capture_native import sem_log  # noqa: E402

STORED, OTHER = '162591a3dcead86b', '0c0619117347426a'      # x64: value 0, value 37059
STORED86, OTHER86 = '8ff25d9bb15a2d70', 'da15b826a8a6dde1'
PLANTED = {'texel (100,100) red +1': 'f739ea1381a18657', 'texel (1,0) blue +1': 'f5fb5d07844adfdf',
           'corner (0,0) red +1': 'a896246d8e86b0cf', 'seam (511,510) green -1': 'a0245b1e8c14378b',
           'texel (53,406) blue -1, the other client\'s': OTHER86}


def table(value, **changed):
    """A made-up river4.pld whose six cells are as calculated for VALUE; CHANGED: {table name: (index, new value)}."""
    data, n = groundb30.read_list(), groundb30.SIDE ** 2
    lights = [row for at, row in data['lights'] if at <= value][-1]
    east = dict(zip(('corner', 'seam'), map(groundb30.angle, groundb30.slopes(data['east'], value))))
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
            open(p, 'w').close()
        elif os.path.isfile(p):
            os.remove(p)

    def keep(self, d, raw):
        p = os.path.join(d, 'user', 'cache', 'data', 'client', 'output')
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
        self.assertEqual((None, None), groundb30.settle(groundb30.SCENARIO, a, b, self.dirs))

    def test_another_place(self):
        for layer, stage in (('3d', 1), ('2d', 0)):
            with self.subTest(layer=layer, stage=stage):
                a, b = self.log(STORED), self.log(OTHER)
                for log in (a, b):
                    log['layers'][layer][0]['tex'][stage] = len(log['textures']) - 1
                self.refused(a, b)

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

    def test_a_broken_table(self):
        self.assertIn('unreadable', self.refused(*self.pair(table(37059)[:-5000])))

    def test_a_stored_runs_table_is_looked_at_too(self):
        self.keep(self.dirs[0], table(37059))
        self.assertIn('fit no value', self.refused(self.log(STORED), self.log(OTHER)))


if __name__ == '__main__':
    unittest.main()
