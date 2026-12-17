"""disccmp.py: discrete layers of two sessions and the regression check. python -m unittest discover -s tools/harness"""
import contextlib
import io
import json
import os
import tempfile
import unittest

import disccmp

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

    def test_file_opens_per_frame_multiset(self):
        def stamps(d, lines):
            with open(os.path.join(d, 'd3d8shot_stamps.log'), 'w') as f:
                f.write(''.join(f'  4106800{i:02d} {x}\n' for i, x in enumerate(lines)))
        a_ = 'CreateFileA("a.dds", R, disposition 3) = ok'
        b_ = 'CreateFileA("b.dds", R, disposition 3) = failed'
        c_ = 'CreateFileA("c.mix", R, disposition 3) = ok'
        stamps(self.retail, [f'@195 {a_}', f'@195/l {b_}', f'@195 {c_}', '@195 input: replayed mouse 0x201 at 1, 2',
                             '@196 CreateFileA(".\\\\stubs.log", W, disposition 4) = ok', f'@197/t {a_}'])
        same = make(self.root, 'same', [draw(), draw(tex=(1,))], BASE_AUDIO)
        # another order inside frame 195 (the loader's interleaving), the real-time thread's open elsewhere
        stamps(same, [f'@195 {c_}', f'@195/l {b_}', f'@195 {a_}', f'@199/t {a_}'])
        res = disccmp.compare(same, self.retail)
        self.assertIsNone(res['files'])
        self.assertEqual(res['files_realtime'], (1, 1))
        moved = make(self.root, 'moved', [draw(), draw(tex=(1,))], BASE_AUDIO)
        stamps(moved, [f'@195 {a_}', f'@196/l {b_}', f'@195 {c_}', f'@195 {c_}'])
        res = disccmp.compare(moved, self.retail)
        self.assertEqual(res['files']['frames'], {195: ([c_], [b_]), 196: ([b_], [])})
        self.assertEqual(res['files']['counts'], (4, 3))
        self.assertIn('2 frame(s) differ', disccmp.files_text(res))

    def _stamps(self, d, lines):
        with open(os.path.join(d, 'd3d8shot_stamps.log'), 'w') as f:
            f.write(''.join(f'  4106800{i:02d} {x}\n' for i, x in enumerate(lines)))

    def test_file_opens_missing_is_never_equal(self):
        ours = make(self.root, 'nostamps', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(self.retail, ['@195 CreateFileA("a.dds", R, disposition 3) = ok'])
        res = disccmp.compare(ours, self.retail)
        self.assertEqual(res['files'], {'missing': ['ours']})
        self.assertEqual(disccmp.files_text(res), 'file opens: NOTHING COMPARED (no d3d8shot_stamps.log in ours)')
        self._stamps(ours, ['@195 CreateFileA("a.dds", R, disposition 3) = ok'])
        res = disccmp.compare(ours, self.retail)
        self.assertEqual(disccmp.files_text(res), 'file opens: every frame the same multiset (1 opens in 1 frames)')

    def test_regression_fails_on_file_opens(self):
        a_ = 'CreateFileA("a.dds", R, disposition 3) = ok'
        self._stamps(self.retail, [f'@195 {a_}'])
        old = make(self.root, 'old_f', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(old, [f'@195 {a_}'])
        moved = make(self.root, 'moved_f', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(moved, [f'@196 {a_}'])
        realtime = make(self.root, 'rt_f', [draw(), draw(tex=(1,))], BASE_AUDIO)
        self._stamps(realtime, [f'@195 {a_}', f'@197/t {a_}'])
        nostamps = make(self.root, 'none_f', [draw(), draw(tex=(1,))], BASE_AUDIO)
        for new, line in ((moved, 'new: file opens: 2 frame(s) [195, 196]'),
                          (realtime, 'new: file opens on a thread on real time: 1 more'),
                          (nostamps, 'new: file opens: NOTHING COMPARED (no d3d8shot_stamps.log in ours)')):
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
