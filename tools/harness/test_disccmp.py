"""disccmp.py: discrete layers of two sessions and the regression check. python -m unittest discover -s tools/harness"""
import contextlib
import io
import json
import os
import tempfile
import unittest

import disccmp
import loadevents

disccmp.CONTENT = loadevents.NoContent()     # no game data read

TEX = [{'id': 0, 'hash': 'aaaa'}, {'id': 1, 'hash': 'bbbb'}]


def draw(prims=2, tex=(0,), rs=(1, 2), world=1.0):
    return {'call': 'DIP', 'prim': 4, 'prims': prims, 'verts': prims + 2, 'stride': 44, 'fvf': 594, 'tex': list(tex),
            'rs': list(rs), 'ts': [[1, 2]], 'world': [world] * 16}


def make(root, name, draws, audio):
    d = os.path.join(root, name)
    os.makedirs(d)
    with open(os.path.join(d, 'shot_w_entered_00100.json'), 'w') as f:
        json.dump({'textures': TEX, 'draws': draws}, f)
    with open(os.path.join(d, 'audio.jsonl'), 'w') as f:
        for e in audio:
            f.write(json.dumps(e) + '\n')
    return d


def ev(i, f, kind, **kw):
    return dict({'i': i, 't': f * 16, 'tick': 1000 + i, 'f': f, 'ev': kind, 'h': 't1'}, **kw)


BASE_AUDIO = [ev(0, 10, 'start'), ev(1, 10, 'position', x=1.5), ev(2, 11, 'volume', v=9), ev(3, 12, 'stop', pos=4)]


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.retail = make(self.root, 'retail', [draw(), draw(tex=(1,))], BASE_AUDIO)

    def tearDown(self):
        self.tmp.cleanup()

    def test_floats_ignored(self):
        audio = [dict(e) for e in BASE_AUDIO]
        audio[1]['x'] = 1.25                                 # a position differs: not discrete
        audio[0]['tick'] = 5                                 # so do ticks and indices
        ours = make(self.root, 'ours', [draw(world=2.0), draw(tex=(1,), world=3.0)], audio)
        res = disccmp.compare(ours, self.retail)
        self.assertEqual(res['draws'], {})
        self.assertEqual(res['audio'], {'events': [], 'volume_pan_rate': []})

    def test_discrete_differences(self):
        audio = [dict(e) for e in BASE_AUDIO]
        audio[3]['f'] = 13                                   # the stop one frame late
        audio[2]['v'] = 8                                    # a volume step
        ours = make(self.root, 'ours', [draw(prims=1), draw(tex=(0,))], audio)
        res = disccmp.compare(ours, self.retail)
        self.assertEqual(res['draws'], {'w_entered': {'draws': {0: ['prims', 'verts'], 1: ['tex']}}})
        self.assertEqual(res['audio'], {'events': [12, 13], 'volume_pan_rate': [11]})

    def _stamps(self, d, lines):
        with open(os.path.join(d, 'd3d8shot_stamps.log'), 'w') as f:
            f.write(''.join(f'  4106800{i:02d} {x}\n' for i, x in enumerate(lines)))

    def test_probe_lines_per_frame_multiset(self):
        """two binding (a) sessions: the probe lines per frame (order inside a frame not compared; the stub log's own
        opens and a real-time thread's left out) and their load events; both reported"""
        a_ = 'CreateFileA("a.dds", R, disposition 3) = ok'
        b_ = 'CreateFileA("b.dds", R, disposition 3) = failed'
        c_ = 'CreateFileA("c.dat", R, disposition 3) = ok'
        self._stamps(self.retail, [f'@195 {a_}', f'@195/l {b_}', f'@195 {c_}', '@195 input: replayed mouse 0x201 at 1, 2',
                                   '@196 CreateFileA(".\\\\stubs.log", W, disposition 4) = ok', f'@197/t {a_}'])
        same = make(self.root, 'same', [draw(), draw(tex=(1,))], BASE_AUDIO)
        # another order inside frame 195 (the loader's interleaving), the real-time thread's open elsewhere; no
        # stubs.log open: the retail session's is the harness's, neither a probe line nor a write event (C-EVT-1)
        self._stamps(same, [f'@195 {c_}', f'@195/l {b_}', f'@195 {a_}', f'@199/t {a_}'])
        res = disccmp.compare(same, self.retail)
        self.assertIsNone(res['files'])
        self.assertIsNone(res['probes'])
        self.assertEqual(res['files_realtime'], (1, 1))
        self.assertEqual(res['binding'], ('derived', 'derived'))
        moved = make(self.root, 'moved', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(moved, [f'@195 {a_}', f'@196/l {b_}', f'@195 {c_}', f'@195 {c_}'])
        res = disccmp.compare(moved, self.retail)
        # the probe lines: c.dat twice is two opens; and two load events: a direct open starts no fold (section 9.1)
        self.assertEqual(res['probes']['frames'], {195: ([c_], [b_]), 196: ([b_], [])})
        self.assertEqual(res['probes']['counts'], (4, 3))
        self.assertEqual(set(res['files']['frames']), {None, 195, 196})
        text = disccmp.files_text(res)
        self.assertIn('probe lines: 2 frame(s) differ', text)
        self.assertIn('load events: 3 frame(s) differ', text)

    def test_binding_b_probe_layer_not_compared(self):
        """a session that logs load events: its own lines are its load events, equal to retail's derived ones; its
        probe lines are NOT COMPARED, and said so"""
        probes = [f'@20 CreateFileA("{e}x.ini", R, disposition 3) = {"ok" if i == 5 else "failed"}'
                  for i, e in enumerate(loadevents.SEARCH[:6])]
        self._stamps(self.retail, probes)
        ours = make(self.root, 'logged', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(ours, probes[:2] + ['@20 load: x.ini = ok data:client\\ini\\x.ini ? ?'])
        res = disccmp.compare(ours, self.retail)
        self.assertEqual(res['binding'], ('logged', 'derived'))
        self.assertIsNone(res['files'])
        self.assertIn('not_compared', res['probes'])
        self.assertIn('probe lines: NOT COMPARED (binding (b) in the first run', disccmp.files_text(res))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(disccmp.main(['--against', self.retail, ours, ours]), 0)
        self.assertIn('probe lines: NOT COMPARED, neither new nor fixed', out.getvalue())
        self.assertNotIn('new: probe lines', out.getvalue())

    def _mixed(self):
        """retail; OLD a binding (a) session whose probe lines differ from retail's at frame 20 (a re-open
        of the found file: a fold, no other load event); NEW a binding (b) session with retail's events"""
        walk = [f'@20 CreateFileA("{e}x.ini", R, disposition 3) = {"ok" if i == 5 else "failed"}'
                for i, e in enumerate(loadevents.SEARCH[:6])]
        self._stamps(self.retail, walk)
        old = make(self.root, 'old_a', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(old, walk + ['@20 CreateFileA("..\\data\\client\\ini\\x.ini", R, disposition 3) = ok'])
        new = make(self.root, 'new_b', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(new, walk[:1] + ['@20 load: x.ini = ok data:client\\ini\\x.ini ? ?'])
        return old, new

    def test_against_mixed_bindings_probe_layer_not_compared(self):
        """--against with OLD binding (a) and NEW binding (b), and the other way round: the probe layer is NOT
        COMPARED in one compare, so its frames are neither fixed nor new"""
        old, new = self._mixed()
        self.assertIsNotNone(disccmp.compare(old, self.retail)['probes'])     # OLD's probe lines differ from retail's
        for o, n in ((old, new), (new, old)):
            res = disccmp.regression(disccmp.compare(o, self.retail), disccmp.compare(n, self.retail))
            self.assertEqual((res['new']['probes'], res['fixed']['probes']), ([], []))
            self.assertIn('binding (b) in the first run', res['not_compared']['probes'])
            self.assertIsNone(res['not_compared']['files'])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = disccmp.main(['--against', self.retail, o, n])
            self.assertNotIn('fixed: probe lines', out.getvalue())
            self.assertNotIn('new: probe lines', out.getvalue())
            self.assertIn('probe lines: NOT COMPARED, neither new nor fixed', out.getvalue())
            self.assertEqual(code, 0, out.getvalue())       # the fold re-open is no new load event either way

    def test_session_problems_are_never_equal(self):
        """a stamps file in one session only, or a Git LFS pointer: DIFF; none in either, an empty one, or one without
        a file event: NOTHING COMPARED"""
        ours = make(self.root, 'nostamps', [draw(), draw(tex=(1,))], BASE_AUDIO)
        res = disccmp.compare(ours, self.retail)
        self.assertEqual(res['files'], {'problem': 'no d3d8shot_stamps.log in either run', 'state': 'nothing'})
        self.assertEqual(disccmp.files_text(res), 'file layers: NOTHING COMPARED (no d3d8shot_stamps.log in either run)')
        self._stamps(self.retail, ['@195 CreateFileA("a.dds", R, disposition 3) = ok'])
        res = disccmp.compare(ours, self.retail)
        self.assertEqual(res['files']['state'], 'diff')
        self.assertEqual(disccmp.files_text(res), 'file layers: DIFF: d3d8shot_stamps.log missing in the ours run')
        for text, want in (('', 'NOTHING COMPARED (no file event in the ours run\'s session)'),
                           ('  1 @5 input: replayed click\n', 'NOTHING COMPARED (no file event in the ours run\'s session)'),
                           ('version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 9\n',
                            'DIFF: d3d8shot_stamps.log of the ours run is a Git LFS pointer, not the file: run git lfs pull')):
            with open(os.path.join(ours, 'd3d8shot_stamps.log'), 'w') as f:
                f.write(text)
            self.assertEqual(disccmp.files_text(disccmp.compare(ours, self.retail)), 'file layers: ' + want)
        self._stamps(ours, ['@195 CreateFileA("a.dds", R, disposition 3) = ok'])
        res = disccmp.compare(ours, self.retail)
        self.assertEqual(disccmp.files_text(res), 'load events: every frame the same multiset (1, cross-client key)\n'
                                                  'probe lines: every frame the same multiset (1)')

    def test_anomalies_differ_and_abs_is_reported(self):
        """a derivation anomaly (a `!` class) makes the load layer differ; each `abs:` occurrence is reported (O-EVT-1),
        derived or logged, compared by its last component"""
        a_ = '@5 CreateFileA("a.dds", R, disposition 3) = ok'
        self._stamps(self.retail, [a_, '@6 CreateFileA("C:\\Other\\x.txt", R, disposition 3) = ok'])
        ours = make(self.root, 'anom', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(ours, [a_, '@6 CreateFileA("C:\\Else\\x.txt", R, disposition 3) = ok',
                            '@7 CreateFileA("..\\data\\client\\mixfiles\\m.mix", R, disposition 3) = ok'])
        res = disccmp.compare(ours, self.retail)
        self.assertIsNone(res['files'])                     # the events themselves equal: x.txt by its last component
        self.assertEqual(len(res['anomalies']['failing']), 1)
        self.assertIn('!archive-outside-lookup', res['anomalies']['failing'][0])
        self.assertEqual(len(res['anomalies']['abs']), 2)
        text = disccmp.files_text(res)
        self.assertIn('load event anomalies: 1 (the layer differs): ours: frame 7: !archive-outside-lookup', text)
        self.assertIn('abs: ours: frame 6: !abs load: C:\\Else\\x.txt = ok abs:C:\\Else\\x.txt ? ?', text)
        self.assertIn('abs: theirs: frame 6: !abs', text)
        logged = make(self.root, 'logged_abs', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(logged, ['@5 load: a.dds = ok exe:a.dds ? ?', '@6 load: C:\\Else\\x.txt = ok abs:C:\\Else\\x.txt ? ?'])
        res = disccmp.compare(logged, self.retail)
        self.assertIsNone(res['files'])
        self.assertEqual(res['anomalies']['failing'], [])
        self.assertIn('ours: frame 6: !abs load: C:\\Else\\x.txt', res['anomalies']['abs'][0])
        old = make(self.root, 'clean', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(old, [a_, '@6 CreateFileA("C:\\Other\\x.txt", R, disposition 3) = ok'])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(disccmp.main(['--against', self.retail, old, ours]), 1)
        self.assertIn('new: load event anomaly: ours: frame 7: !archive-outside-lookup', out.getvalue())

    def test_src(self):
        """--src: SRC compared too (one client): the same name served from another place differs only with it"""
        self._stamps(self.retail, ['@5 load: a.ini = ok exe:a.ini 4 0123456789abcdef'])
        ours = make(self.root, 'src', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(ours, ['@5 load: a.ini = ok data:client\\ini\\a.ini 4 0123456789abcdef'])
        self.assertIsNone(disccmp.compare(ours, self.retail)['files'])
        res = disccmp.compare(ours, self.retail, src=True)
        self.assertEqual(list(res['files']['frames']), [5])
        self.assertIn('with SRC', disccmp.files_text(res))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            disccmp.main([ours, self.retail, '--src'])
        self.assertIn('load events: 1 frame(s) differ (1 / 1, with SRC)', out.getvalue())

    def test_writable_size_hash_only_logged_with_src(self):
        """a writable root's SIZE / HASH: compared only with --src between two logged (binding (b)) sessions, never
        when either side is derived"""
        w = '@5 load: opts.ini = ok data:client\\output\\opts.ini {} {}'
        self._stamps(self.retail, [w.format(4, '0123456789abcdef')])
        ours = make(self.root, 'wr', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(ours, [w.format(5, 'fedcba9876543210')])
        self.assertIsNone(disccmp.compare(ours, self.retail)['files'])
        self.assertEqual(list(disccmp.compare(ours, self.retail, src=True)['files']['frames']), [5])
        derived = make(self.root, 'wr_a', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(derived, [f'@5 CreateFileA("{e}opts.ini", R, disposition 3) = {"ok" if i == 12 else "failed"}'
                               for i, e in enumerate(loadevents.SEARCH[:13])])
        res = disccmp.compare(derived, self.retail, src=True)
        self.assertEqual(res['binding'], ('derived', 'logged'))
        self.assertIsNone(res['files'])                     # SRC equal, SIZE / HASH left out: one side derived

    def test_regression_fails_on_file_layers(self):
        a_ = 'CreateFileA("a.dds", R, disposition 3) = ok'
        self._stamps(self.retail, [f'@195 {a_}'])
        old = make(self.root, 'old_f', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(old, [f'@195 {a_}'])
        moved = make(self.root, 'moved_f', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(moved, [f'@196 {a_}'])
        realtime = make(self.root, 'rt_f', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(realtime, [f'@195 {a_}', f'@197/t {a_}'])
        nostamps = make(self.root, 'none_f', [draw(), draw(tex=(1,))], BASE_AUDIO)
        for new, line in ((moved, 'new: load events: 2 frame(s) [195, 196]'),
                          (moved, 'new: probe lines: 2 frame(s) [195, 196]'),
                          (realtime, 'new: probe lines on a thread on real time: 1 more'),
                          (nostamps, 'load events: NOT COMPARED, neither new nor fixed (NEW: d3d8shot_stamps.log '
                                     'missing in the ours run)')):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = disccmp.main(['--against', self.retail, old, new])
            self.assertEqual(code, 1, out.getvalue())
            self.assertIn(line, out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(disccmp.main(['--against', self.retail, old, old]), 0)

    def test_regression(self):
        old = make(self.root, 'old', [draw(prims=1), draw(tex=(1,))], BASE_AUDIO[:3] + [dict(BASE_AUDIO[3], f=13)])
        new = make(self.root, 'new', [draw(), draw(tex=(0,))], BASE_AUDIO)
        res = disccmp.regression(disccmp.compare(old, self.retail), disccmp.compare(new, self.retail))
        self.assertEqual(res['new']['draws'], {'w_entered': {'draws': [1]}})
        self.assertEqual(res['fixed']['draws'], {'w_entered': {'draws': [0]}})
        self.assertEqual(res['new']['audio']['events'], [])
        self.assertEqual(res['fixed']['audio']['events'], [12, 13])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = disccmp.main(['--against', self.retail, old, new])
        self.assertEqual(code, 1)
        self.assertIn('new: shot w_entered: draws [1]', out.getvalue())


if __name__ == '__main__':
    unittest.main()
