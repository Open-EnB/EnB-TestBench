"""builds.hold / install_held: a held folder's builds go in place only when they were built from the tree's sources."""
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


class Held(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        t = lambda *p: os.path.join(self.tmp, *p)  # noqa: E731
        write(t('src', 'a.c'), b'int a;')
        write(t('src', 'b.h'), b'#define B')
        write(t('build', 'd3d8.dll'), b'old proxy')
        self.tgts = {'d3d8': (t('build', 'd3d8.dll'), [t('src', 'a.c'), t('src', 'b.h')])}
        self.srcs = builds.files_hash((os.path.basename(s), s) for s in self.tgts['d3d8'][1])
        self.root = t('held')
        self.t = t

    def held(self, data=b'held proxy', sources=None, legacy=False):
        folder = self.t('held', 'h1')
        write(os.path.join(folder, 'd3d8.dll'), data)
        sha = builds.sha256_file(os.path.join(folder, 'd3d8.dll'))
        write(os.path.join(folder, 'SHA256SUMS'), f'{sha} *d3d8.dll\n'.encode())
        src = sources or self.srcs
        if legacy:
            write(os.path.join(folder, 'README.txt'),
                  f'TestBench x, builds.py:\nd3d8        {sha[:16]}  sources {src[:16]}  current\n'.encode())
        else:
            write(os.path.join(folder, 'builds.json'),
                  json.dumps({'d3d8': {'sha256': sha, 'sources_sha256': src}}).encode())
        return folder, sha

    def install(self, folder):
        return builds.install_held(folder, root=self.root, tgts=self.tgts, tree={'testserver': {}})

    def test_installs_with_sources_beside_and_keeps_the_old(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                shutil.rmtree(self.root, ignore_errors=True)
                write(self.tgts['d3d8'][0], b'old proxy')
                folder, sha = self.held(legacy=legacy)
                self.install(folder)
                self.assertEqual(builds.sha256_file(self.tgts['d3d8'][0]), sha)
                self.assertEqual(builds.copied_build(*self.tgts['d3d8'])['stale'], [])
                kept = [d for d in os.listdir(self.root) if d.startswith('replaced-')]
                self.assertEqual(len(kept), 1)

    def test_other_sources_refused_and_nothing_changed(self):
        folder, _ = self.held(sources='0' * 64)
        with self.assertRaises(SystemExit) as e:
            self.install(folder)
        self.assertIn('rebuild instead', str(e.exception))
        with open(self.tgts['d3d8'][0], 'rb') as f:
            self.assertEqual(f.read(), b'old proxy')

    def test_a_file_that_does_not_match_its_sums_is_refused(self):
        folder, _ = self.held()
        write(os.path.join(folder, 'd3d8.dll'), b'tampered')
        with self.assertRaises(SystemExit) as e:
            self.install(folder)
        self.assertIn('SHA256SUMS', str(e.exception))

    def test_hold_refuses_stale_and_records_current(self):
        stale_builds = {'d3d8': {'sha256': 'x', 'sources_sha256': 'y', 'stale': ['why']}}
        with self.assertRaises(SystemExit):
            builds.hold('h2', root=self.root, builds=stale_builds, tgts=self.tgts)
        sha = builds.sha256_file(self.tgts['d3d8'][0])
        ok = {'d3d8': {'sha256': sha, 'sources_sha256': self.srcs, 'stale': []}}
        folder = builds.hold('h2', root=self.root, builds=ok, tgts=self.tgts)
        self.assertEqual(builds.held_record(folder)['d3d8']['sha256'], sha)
        self.assertIn('d3d8.dll', builds._sums(folder))


if __name__ == '__main__':
    unittest.main()
