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

    def store(self, recorded):
        """A fake store with reference 'ref1' whose run manifest records RECORDED builds."""
        write(self.t('store', 'runs', 'ref1', 'env', 'scn', 'r1', 'manifest.json'),
              json.dumps({'builds': {k: {'sha256': v} for k, v in recorded.items()}}).encode())
        return self.t('store')


class Identity(Base):
    def test_stale_and_reference_exact_is_allowed(self):
        hashes = builds.reference_hashes('ref1', self.store({'d3d8': self.sha}))
        problems, exact = builds.gate(self.b(), 'ref1', hashes)
        self.assertEqual((problems, exact), ([], {'d3d8': 'ref1'}))

    def test_stale_and_hash_mismatch_is_refused(self):
        hashes = builds.reference_hashes('ref1', self.store({'d3d8': '0' * 64}))
        problems, exact = builds.gate(self.b(), 'ref1', hashes)
        self.assertEqual((problems, exact), (['d3d8: other sources'], {}))

    def test_another_builds_hash_does_not_count(self):
        hashes = builds.reference_hashes('ref1', self.store({'mss32log': self.sha}))
        self.assertEqual(builds.gate(self.b(), 'ref1', hashes)[0], ['d3d8: other sources'])

    def test_capture_or_no_reference_is_refused(self):
        problems, exact = builds.gate(self.b())      # no reference: today's rule, the sha does not matter
        self.assertEqual((problems, exact), (['d3d8: other sources'], {}))

    def test_current_build_needs_nothing(self):
        self.assertEqual(builds.gate(self.b(d3d8_stale=False)), ([], {}))

    def test_unbuilt_is_refused_even_for_a_reference(self):
        b = self.b()
        b['d3d8'].update(sha256=None, stale=['d3d8: not built'])
        hashes = builds.reference_hashes('ref1', self.store({'d3d8': self.sha}))
        self.assertEqual(builds.gate(b, 'ref1', hashes)[0], ['d3d8: not built'])

    def test_unknown_reference_or_without_builds_exits(self):
        store = self.store({'d3d8': self.sha})
        for ref in ('nope', '..', ''):
            with self.subTest(ref=ref), self.assertRaises(SystemExit):
                builds.reference_hashes(ref, store)
        write(os.path.join(store, 'runs', 'bare', 'm', 'manifest.json'), b'{"method": "det"}')
        with self.assertRaises(SystemExit):
            builds.reference_hashes('bare', store)


class Hold(Base):
    def test_hold_a_single_key(self):
        folder = builds.hold('h1', root=self.root, builds=self.b(d3d8_stale=False), tgts=self.tgts, only={'d3d8'})
        self.assertEqual(sorted(os.listdir(folder)), ['SHA256SUMS', 'builds.json', 'd3d8.dll'])
        self.assertEqual(list(builds.held_record(folder).keys() - {'testbench'}), ['d3d8'])

    def test_hold_of_a_stale_build_is_recorded_stale(self):
        folder = builds.hold('h2', root=self.root, builds=self.b(), tgts=self.tgts, only={'d3d8'})
        rec = builds.held_record(folder)['d3d8']
        self.assertEqual((rec['sha256'], rec['sources_sha256'], rec['sources_current']), (self.sha, 'x', False))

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
        write(os.path.join(self.folder, 'builds.json'),
              json.dumps({'d3d8': {'sha256': self.held_sha, 'sources_sha256': 'f' * 64}}).encode())
        write(self.t('build', 'a.c'), b'int a;')        # a copy beside the installed proxy

    def install(self, **kw):
        return builds.install_held(self.folder, only={'d3d8'}, root=self.root, tgts={'d3d8': self.tgts['d3d8']},
                                   tree={'testserver': {}}, **kw)

    def test_refuses_a_sources_mismatch_and_installs_nothing(self):
        with self.assertRaises(SystemExit):
            self.install()
        with open(self.tgts['d3d8'][0], 'rb') as f:
            self.assertEqual(f.read(), b'reference proxy')

    def test_refuses_a_reference_run_with_another_hash(self):
        hashes = builds.reference_hashes('ref1', self.store({'d3d8': self.sha}))
        with self.assertRaises(SystemExit):
            self.install(reference='ref1', ref_hashes=hashes)

    def test_reference_run_installs_the_exact_build_and_stays_stale(self):
        hashes = builds.reference_hashes('ref1', self.store({'d3d8': self.held_sha}))
        lines = self.install(reference='ref1', ref_hashes=hashes)
        self.assertTrue(any('reference-exact (ref1)' in line for line in lines))
        self.assertEqual(builds.sha256_file(self.tgts['d3d8'][0]), self.held_sha)
        # no copy of the tree's source claims it was built from them: the listing still calls it stale
        self.assertTrue(builds.copied_build(*self.tgts['d3d8'])['stale'])


if __name__ == '__main__':
    unittest.main()
