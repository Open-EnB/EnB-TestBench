"""builds.hold / install_held: a held folder's builds go in place only when they were built from the tree's sources."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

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

    def test_a_legacy_stale_line_is_no_record(self):
        folder, sha = self.held(legacy=True)
        with open(os.path.join(folder, 'README.txt'), 'w') as f:
            f.write(f'd3d8        {sha[:16]}  sources {self.srcs[:16]}  STALE\n')
        with self.assertRaises(SystemExit) as e:
            self.install(folder)
        self.assertIn('no record', str(e.exception))

    def test_a_short_prefix_is_no_record(self):
        folder, sha = self.held()
        with open(os.path.join(folder, 'builds.json'), 'w') as f:
            json.dump({'d3d8': {'sha256': sha[:4], 'sources_sha256': self.srcs}}, f)
        with self.assertRaises(SystemExit) as e:
            self.install(folder)
        self.assertIn('no record', str(e.exception))

    def test_an_unknown_or_absent_key_refuses_everything(self):
        folder, _ = self.held()
        for only in ({'d3d8', 'bogus'}, {'d3d8', 'testserver'}):
            with self.subTest(only=only), self.assertRaises(SystemExit):
                builds.install_held(folder, only=only, root=self.root, tgts=dict(self.tgts, testserver=(self.t('ts.exe'), None)),
                                    tree={'testserver': {}})
        with open(self.tgts['d3d8'][0], 'rb') as f:
            self.assertEqual(f.read(), b'old proxy')

    def ts_folder(self, enb_next):
        folder = self.t('held', 'ts')
        write(os.path.join(folder, 'testserver.exe'), b'server')
        sha = builds.sha256_file(os.path.join(folder, 'testserver.exe'))
        write(os.path.join(folder, 'SHA256SUMS'), f'{sha} *testserver.exe\n'.encode())
        rec = {'sha256': sha, 'sources_sha256': 'a' * 64}
        if enb_next:
            rec['enb_next'] = enb_next
        write(os.path.join(folder, 'builds.json'), json.dumps({'testserver': rec}).encode())
        return folder, sha

    def test_the_test_server_needs_the_same_clean_enb_next(self):
        tgts = {'testserver': (self.t('ts', 'testserver.exe'), None)}
        stamp = self.t('ts', 'testserver.sources.json')
        for rec_commit, tree_commit, ok in (('abc', 'abc', True), ('abc', 'def', False),
                                            ('abc-dirty', 'abc-dirty', False), (None, None, False)):
            with self.subTest(rec=rec_commit, tree=tree_commit):
                shutil.rmtree(self.t('held'), ignore_errors=True)
                folder, sha = self.ts_folder(rec_commit)
                tree = {'testserver': {'sources_sha256': 'a' * 64, 'enb_next': tree_commit}}
                run = lambda: builds.install_held(folder, only={'testserver'}, root=self.root, tgts=tgts,  # noqa: E731
                                                  tree=tree, stamp=stamp)
                if ok:
                    run()
                    with open(stamp, encoding='utf-8') as f:
                        self.assertEqual(json.load(f), dict(tree['testserver'], exe_sha256=sha))
                else:
                    self.assertRaises(SystemExit, run)

    def test_a_legacy_test_server_is_left_alone_unless_named(self):
        folder, _ = self.held(legacy=True)
        write(os.path.join(folder, 'testserver.exe'), b'server')
        tgts = dict(self.tgts, testserver=(self.t('ts', 'testserver.exe'), None))
        lines = builds.install_held(folder, root=self.root, tgts=tgts, tree={'testserver': {}}, stamp=self.t('st.json'))
        self.assertTrue(any('testserver: left as it is' in line for line in lines))
        self.assertFalse(os.path.exists(self.t('ts', 'testserver.exe')))

    def test_hold_refuses_a_dirty_or_unknown_enb_next(self):
        write(self.t('ts.exe'), b'server')
        tgts = {'testserver': (self.t('ts.exe'), None)}
        for commit in (None, 'abc-dirty'):
            b = {'testserver': {'sha256': 'x', 'sources_sha256': 'y', 'enb_next': commit, 'stale': []}}
            with self.subTest(commit=commit), self.assertRaises(SystemExit):
                builds.hold('h3', root=self.root, builds=b, tgts=tgts)

    def test_hold_records_current(self):
        sha = builds.sha256_file(self.tgts['d3d8'][0])
        ok = {'d3d8': {'sha256': sha, 'sources_sha256': self.srcs, 'stale': []}}
        folder = builds.hold('h2', root=self.root, builds=ok, tgts=self.tgts)
        self.assertEqual(builds.held_record(folder)['d3d8']['sha256'], sha)
        self.assertTrue(builds.held_record(folder)['d3d8']['sources_current'])
        self.assertIn('d3d8.dll', builds._sums(folder))


class MovieProxy(Held):
    """binkw32log, the optional build (test-plan C16)."""

    def with_movie(self):
        return dict(self.tgts, binkw32log=(self.t('build', 'binkw32.dll'), [self.t('src', 'a.c')]))

    def test_hold_says_not_built(self):
        b = {'d3d8': {'sha256': 'x', 'stale': []}}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            builds.hold('h9', root=self.root, builds=dict(b, d3d8=dict(b['d3d8'], sources_sha256=self.srcs)),
                        tgts=self.with_movie())
        self.assertIn('binkw32log: not built, not held', out.getvalue())
        missing = {'binkw32log': {'sha256': None, 'sources_sha256': None, 'stale': ['not built']}}
        with mock.patch.object(builds, 'all_builds', return_value=missing) as ask, \
                mock.patch.object(builds, 'movie_built', return_value=False), \
                mock.patch.object(builds, 'draw_log_built', return_value=False):
            with self.assertRaises(SystemExit) as e:
                builds.hold('h10', root=self.root, tgts=self.with_movie(), only={'binkw32log'})
        self.assertIn('not built: binkw32log', str(e.exception))
        ask.assert_called_once_with(movie=True, draw_log=False)

    def older_reference(self, only=None, recorded=()):
        """A held folder whose two builds are of other sources; the reference records d3d8's (and RECORDED)."""
        folder, sha = self.held(sources='0' * 64)
        write(os.path.join(folder, 'binkw32log.dll'), b'held movie proxy')
        movie = builds.sha256_file(os.path.join(folder, 'binkw32log.dll'))
        with open(os.path.join(folder, 'SHA256SUMS'), 'a') as f:
            f.write(f'{movie} *binkw32log.dll\n')
        with open(os.path.join(folder, 'builds.json')) as f:
            rec = json.load(f)
        rec['binkw32log'] = {'sha256': movie, 'sources_sha256': '0' * 64}
        write(os.path.join(folder, 'builds.json'), json.dumps(rec).encode())
        manifest = dict({'d3d8': sha}, **{k: '1' * 64 for k in recorded})
        return builds.install_held(folder, only=only, root=self.root, tgts=self.with_movie(),
                                   tree={'testserver': {}}, reference='ref1', manifests=[('m', manifest)])

    def test_an_older_reference_without_the_movie_proxy(self):
        lines = self.older_reference()
        self.assertTrue(any('binkw32log: left as it is' in x for x in lines), lines)
        self.assertFalse(os.path.exists(self.t('build', 'binkw32.dll')))
        with open(self.tgts['d3d8'][0], 'rb') as f:
            self.assertEqual(f.read(), b'held proxy')

    def test_named_or_recorded_it_is_still_checked(self):
        for kw in ({'only': {'d3d8', 'binkw32log'}}, {'recorded': ('binkw32log',)}):
            with self.subTest(kw=kw):
                shutil.rmtree(self.root, ignore_errors=True)
                with self.assertRaises(SystemExit):
                    self.older_reference(**kw)


if __name__ == '__main__':
    unittest.main()
