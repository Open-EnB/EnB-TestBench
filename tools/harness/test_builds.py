"""builds.py: reference-exact identity, hold build by build, install-held for a reference run (fake binaries)."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import builds  # noqa: E402


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.t = lambda *p: os.path.join(self.tmp, *p)  # noqa: E731
        write(self.t('src', 'a.c'), b'int a;')
        write(self.t('build', 'd3d8.dll'), b'reference proxy')
        write(self.t('build', 'ts.exe'), b'server')
        self.tgts = {'d3d8': (self.t('build', 'd3d8.dll'), [self.t('src', 'a.c')]),
                     'testserver': (self.t('build', 'ts.exe'), None)}
        self.sha = builds.sha256_file(self.tgts['d3d8'][0])
        self.root = self.t('held')

    def b(self, d3d8_stale=True, sha=None):
        return {'d3d8': {'sha256': sha or self.sha, 'sources_sha256': 'x', 'stale': ['d3d8: other sources'] if d3d8_stale else []},
                'testserver': {'sha256': builds.sha256_file(self.tgts['testserver'][0]), 'sources_sha256': 'y',
                               'enb_next': 'abc', 'stale': []}}

    def store(self, recorded, run='r1'):
        """A fake store with reference 'ref1' whose run RUN's manifest records RECORDED builds."""
        write(self.t('store', 'runs', 'ref1', 'env', 'scn', run, 'manifest.json'),
              json.dumps({'builds': {k: {'sha256': v} for k, v in recorded.items()}}).encode())
        return self.t('store')


class Identity(Base):
    def test_stale_and_reference_exact_is_allowed(self):
        hashes = builds.reference_manifests('ref1', self.store({'d3d8': self.sha}))
        problems, exact, man = builds.gate(self.b(), 'ref1', hashes)
        self.assertEqual((problems, exact, man), ([], {'d3d8': 'ref1'}, 'env/scn/r1/manifest.json'))

    def test_stale_and_hash_mismatch_is_refused(self):
        hashes = builds.reference_manifests('ref1', self.store({'d3d8': '0' * 64}))
        problems, exact, _ = builds.gate(self.b(), 'ref1', hashes)
        self.assertEqual((problems, exact), (['d3d8: other sources'], {}))

    def test_another_builds_hash_does_not_count(self):
        hashes = builds.reference_manifests('ref1', self.store({'mss32log': self.sha}))
        self.assertEqual(builds.gate(self.b(), 'ref1', hashes)[0], ['d3d8: other sources'])

    def test_capture_or_no_reference_is_refused(self):
        problems, exact, _ = builds.gate(self.b())      # no reference: today's rule, the sha does not matter
        self.assertEqual((problems, exact), (['d3d8: other sources'], {}))

    def test_current_build_needs_nothing(self):
        self.assertEqual(builds.gate(self.b(d3d8_stale=False)), ([], {}, None))

    def test_unbuilt_is_refused_even_for_a_reference(self):
        b = self.b()
        b['d3d8'].update(sha256=None, stale=['d3d8: not built'])
        hashes = builds.reference_manifests('ref1', self.store({'d3d8': self.sha}))
        self.assertEqual(builds.gate(b, 'ref1', hashes)[0], ['d3d8: not built'])

    def test_a_mix_of_two_manifests_is_refused(self):
        """d3d8 is of run r1's manifest, the (stale) test server of r2's: no run used both."""
        ts = builds.sha256_file(self.tgts['testserver'][0])
        self.store({'d3d8': self.sha, 'testserver': '1' * 64}, run='r1')
        store = self.store({'d3d8': '2' * 64, 'testserver': ts}, run='r2')
        b = self.b()
        b['testserver']['stale'] = ['testserver: other sources']
        manifests = builds.reference_manifests('ref1', store)
        problems, exact, man = builds.gate(b, 'ref1', manifests)
        self.assertEqual((exact, man), ({}, None))
        self.assertEqual(len(problems), 2)
        # one manifest that records both is accepted, and names itself
        store = self.store({'d3d8': self.sha, 'testserver': ts}, run='r3')
        self.assertEqual(builds.gate(b, 'ref1', builds.reference_manifests('ref1', store))[2], 'env/scn/r3/manifest.json')

    def test_a_current_build_differing_from_the_manifest_is_accepted(self):
        self.store({'d3d8': self.sha, 'testserver': '1' * 64})       # the (current) test server is another binary
        problems, exact, man = builds.gate(self.b(), 'ref1', builds.reference_manifests('ref1', self.t('store')))
        self.assertEqual((problems, exact, man), ([], {'d3d8': 'ref1'}, 'env/scn/r1/manifest.json'))

    def test_unknown_reference_or_without_builds_exits(self):
        store = self.store({'d3d8': self.sha})
        for ref in ('nope', '..', ''):
            with self.subTest(ref=ref), self.assertRaises(SystemExit):
                builds.reference_manifests(ref, store)
        write(os.path.join(store, 'runs', 'bare', 'm', 'manifest.json'), b'{"method": "det"}')
        with self.assertRaises(SystemExit):
            builds.reference_manifests('bare', store)


class Hold(Base):
    def test_hold_a_single_key(self):
        folder = builds.hold('h1', root=self.root, builds=self.b(d3d8_stale=False), tgts=self.tgts, only={'d3d8'})
        self.assertEqual(sorted(os.listdir(folder)), ['SHA256SUMS', 'builds.json', 'd3d8.dll'])
        self.assertEqual(list(builds.held_record(folder).keys() - {'testbench'}), ['d3d8'])

    def test_hold_of_a_stale_build_is_recorded_stale_with_its_own_sources(self):
        """No copy beside the DLL: the sources it was built from are unknown (null), not the tree's 'x'."""
        folder = builds.hold('h2', root=self.root, builds=self.b(), tgts=self.tgts, only={'d3d8'})
        rec = builds.held_record(folder)['d3d8']
        self.assertEqual((rec['sha256'], rec['sources_sha256'], rec['sources_current']), (self.sha, None, False))

    def test_hold_of_a_stale_build_records_the_copies_beside_it(self):
        write(self.t('build', 'a.c'), b'int old;')
        folder = builds.hold('h2', root=self.root, builds=self.b(), tgts=self.tgts, only={'d3d8'})
        self.assertEqual(builds.held_record(folder)['d3d8']['sources_sha256'],
                         builds.files_hash([('a.c', self.t('build', 'a.c'))]))

    def test_hold_of_a_stale_test_server_records_its_stamp_not_the_tree(self):
        sha = builds.sha256_file(self.tgts['testserver'][0])
        b = self.b()
        b['testserver'].update(stale=['s'], enb_next='tree-commit', sources_sha256='tree')
        for stamp, want in (({'exe_sha256': sha, 'sources_sha256': 'own', 'enb_next': 'own-commit'}, ('own', 'own-commit')),
                            ({'exe_sha256': '0' * 64, 'sources_sha256': 'own', 'enb_next': 'c'}, (None, None))):
            with self.subTest(want=want):
                write(self.t('st.json'), json.dumps(stamp).encode())
                shutil.rmtree(self.root, ignore_errors=True)
                folder = builds.hold('h', root=self.root, builds=b, tgts=self.tgts, only={'testserver'},
                                     stamp=self.t('st.json'))
                rec = builds.held_record(folder)['testserver']
                self.assertEqual((rec.get('sources_sha256'), rec.get('enb_next')), want)
                self.assertFalse(rec['sources_current'])

    def test_hold_refuses_unknown_unbuilt_and_dirty_server(self):
        with self.assertRaises(SystemExit):
            builds.hold('h3', root=self.root, builds=self.b(), tgts=self.tgts, only={'mss32log'})
        b = self.b()
        b['testserver']['enb_next'] = 'abc-dirty'
        with self.assertRaises(SystemExit):
            builds.hold('h4', root=self.root, builds=b, tgts=self.tgts)
        os.remove(self.tgts['d3d8'][0])
        with self.assertRaises(SystemExit):
            builds.hold('h5', root=self.root, builds=self.b(), tgts=self.tgts, only={'d3d8'})

    def test_listing_finds_the_held_folder(self):
        builds.hold('h6', root=self.root, builds=self.b(), tgts=self.tgts, only={'d3d8'})
        self.assertEqual(builds.held_matches('d3d8', self.sha, root=self.root), ['h6'])
        self.assertEqual(builds.held_matches('d3d8', '0' * 64, root=self.root), [])


class InstallHeld(Base):
    def setUp(self):
        super().setUp()
        self.folder = self.t('held', 'h1')
        write(os.path.join(self.folder, 'd3d8.dll'), b'held proxy')
        self.held_sha = builds.sha256_file(os.path.join(self.folder, 'd3d8.dll'))
        write(os.path.join(self.folder, 'SHA256SUMS'), f'{self.held_sha} *d3d8.dll\n'.encode())
        self.tree_src = builds.files_hash([('a.c', self.t('src', 'a.c'))])
        self.record(sources='f' * 64)
        write(self.t('build', 'a.c'), b'int a;')        # a copy beside the installed proxy

    def record(self, **kw):
        rec = {'sha256': self.held_sha, 'sources_sha256': kw.get('sources', self.tree_src)}
        if 'current' in kw:
            rec['sources_current'] = kw['current']
        write(os.path.join(self.folder, 'builds.json'), json.dumps({'d3d8': rec}).encode())

    def install(self, **kw):
        return builds.install_held(self.folder, only={'d3d8'}, root=self.root, tgts={'d3d8': self.tgts['d3d8']},
                                   tree={'testserver': {}}, **kw)

    def test_refuses_a_sources_mismatch_and_installs_nothing(self):
        with self.assertRaises(SystemExit):
            self.install()
        with open(self.tgts['d3d8'][0], 'rb') as f:
            self.assertEqual(f.read(), b'reference proxy')

    def test_refuses_a_reference_run_with_another_hash(self):
        manifests = builds.reference_manifests('ref1', self.store({'d3d8': self.sha}))
        with self.assertRaises(SystemExit):
            self.install(reference='ref1', manifests=manifests)

    def test_reference_run_installs_the_exact_build_and_stays_stale(self):
        manifests = builds.reference_manifests('ref1', self.store({'d3d8': self.held_sha}))
        lines = self.install(reference='ref1', manifests=manifests)
        self.assertTrue(any('reference-exact (ref1, env/scn/r1/manifest.json)' in line for line in lines))
        self.assertEqual(builds.sha256_file(self.tgts['d3d8'][0]), self.held_sha)
        # no copy of the tree's source claims it was built from them: the listing still calls it stale
        self.assertTrue(builds.copied_build(*self.tgts['d3d8'])['stale'])

    def test_held_stale_is_refused_even_when_the_sources_match_the_tree(self):
        self.record(current=False)           # held while stale, recorded with (wrongly) the tree's sources
        with self.assertRaises(SystemExit):
            self.install()
        with open(self.tgts['d3d8'][0], 'rb') as f:
            self.assertEqual(f.read(), b'reference proxy')

    def test_held_stale_with_reference_installs_as_exact_never_current(self):
        self.record(current=False)
        manifests = builds.reference_manifests('ref1', self.store({'d3d8': self.held_sha}))
        self.install(reference='ref1', manifests=manifests)
        self.assertTrue(builds.copied_build(*self.tgts['d3d8'])['stale'])
        self.record(current=False)
        with self.assertRaises(SystemExit):   # and the hash must match
            self.install(reference='ref1', manifests=[('m', {'d3d8': '0' * 64})])

    def test_install_mixing_two_manifests_is_refused(self):
        """The held proxy is r1's, the held test server r2's."""
        write(os.path.join(self.folder, 'testserver.exe'), b'held server')
        ts = builds.sha256_file(os.path.join(self.folder, 'testserver.exe'))
        write(os.path.join(self.folder, 'SHA256SUMS'),
              f'{self.held_sha} *d3d8.dll\n{ts} *testserver.exe\n'.encode())
        write(os.path.join(self.folder, 'builds.json'), json.dumps({
            'd3d8': {'sha256': self.held_sha, 'sources_sha256': 'f' * 64},
            'testserver': {'sha256': ts, 'sources_sha256': 'e' * 64, 'enb_next': 'x'}}).encode())
        tgts = dict(self.tgts)
        tree = {'testserver': {'sources_sha256': 'tree', 'enb_next': 'tc'}}
        run = lambda man: builds.install_held(self.folder, root=self.root, tgts=tgts, tree=tree,  # noqa: E731
                                              stamp=self.t('st.json'), reference='ref1', manifests=man)
        with self.assertRaises(SystemExit):
            run([('r1', {'d3d8': self.held_sha, 'testserver': '1' * 64}), ('r2', {'d3d8': '2' * 64, 'testserver': ts})])
        lines = run([('r1', {'d3d8': '2' * 64}), ('r3', {'d3d8': self.held_sha, 'testserver': ts})])
        self.assertTrue(any('testserver: reference-exact (ref1, r3)' in line for line in lines))
        # the stamp does not claim the tree's sources or the tree's EnB-Next
        with open(self.t('st.json')) as f:
            st = json.load(f)
        self.assertNotEqual(st['sources_sha256'], 'tree')

    def test_reference_exact_server_ignores_enb_next(self):
        write(os.path.join(self.folder, 'testserver.exe'), b'held server')
        ts = builds.sha256_file(os.path.join(self.folder, 'testserver.exe'))
        write(os.path.join(self.folder, 'SHA256SUMS'), f'{ts} *testserver.exe\n'.encode())
        for enb in (None, 'x-dirty', 'other'):
            with self.subTest(enb=enb):
                write(os.path.join(self.folder, 'builds.json'), json.dumps({'testserver': {
                    'sha256': ts, 'sources_sha256': 'e' * 64, 'enb_next': enb, 'sources_current': False}}).encode())
                lines = builds.install_held(self.folder, only={'testserver'}, root=self.root,
                                            tgts={'testserver': self.tgts['testserver']}, stamp=self.t('st.json'),
                                            tree={'testserver': {'sources_sha256': 'tree', 'enb_next': 'tc'}},
                                            reference='ref1', manifests=[('r1', {'testserver': ts})])
                self.assertTrue(any('reference-exact' in line for line in lines))


    def test_reference_exact_server_stamp_claims_no_sources(self):
        # a legacy held record whose sources are tree A's: installed reference-exact, the stamp must not carry them,
        # so going back to tree A cannot make the server current
        write(os.path.join(self.folder, 'testserver.exe'), b'held server')
        ts = builds.sha256_file(os.path.join(self.folder, 'testserver.exe'))
        write(os.path.join(self.folder, 'SHA256SUMS'), f'{ts} *testserver.exe\n'.encode())
        write(os.path.join(self.folder, 'builds.json'), json.dumps({'testserver': {
            'sha256': ts, 'sources_sha256': 'a' * 64, 'enb_next': 'ca'}}).encode())
        stamp = self.t('st.json')
        builds.install_held(self.folder, only={'testserver'}, root=self.root,
                            tgts={'testserver': self.tgts['testserver']}, stamp=stamp,
                            tree={'testserver': {'sources_sha256': 'b' * 64, 'enb_next': 'cb'}},
                            reference='ref1', manifests=[('r1', {'testserver': ts})])
        with open(stamp, encoding='utf-8') as f:
            data = json.load(f)
        self.assertIsNone(data['sources_sha256'])
        self.assertIsNone(data['enb_next'])
        self.assertEqual(data['reference_exact'], 'ref1')
        self.assertEqual(data['exe_sha256'], ts)

if __name__ == '__main__':
    unittest.main()
