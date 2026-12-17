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
