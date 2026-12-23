"""bikref's figures and manifest check (test-plan C16, MV-02) on synthetic data: no game files, no decoder."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bikref       # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None


def manifest():
    return {'format': bikref.FORMAT, 'version': 1, 'width': 4, 'height': 2, 'frame_count': 2, 'rate': 15,
            'rate_div': 1,
            'frames': [{'n': n, 'y': f'y{n}', 'u': f'u{n}', 'v': f'v{n}', 'rgb565': f'r{n}', 'bgrx': f'b{n}',
                        'audio_bytes': 4} for n in (1, 2)],
            'audio': {'rate': 44100, 'channels': 2, 'samples': 2, 'sha256': 'aa'}}


class Check(unittest.TestCase):
    def test_same(self):
        bad, compared, missing = bikref.check(manifest(), manifest())
        self.assertEqual((bad, missing), ([], []))
        self.assertIn('rgb565', compared)

    def test_one_frame_differs(self):
        other = manifest()
        other['frames'][1]['rgb565'] = 'x'
        self.assertEqual(bikref.check(manifest(), other)[0], ['rgb565: 1 of 2 frames differ, first 2'])

    def test_lacking_fields_are_named_and_a_partial_field_differs(self):
        other = manifest()
        del other['audio']
        for f in other['frames']:
            del f['bgrx']
        bad, _, missing = bikref.check(manifest(), other)
        self.assertEqual(bad, [])
        self.assertIn('bgrx', missing)
        self.assertIn('audio.samples', missing)
        del other['frames'][0]['y']
        self.assertTrue(bikref.check(manifest(), other)[0])

    def test_nothing_compared(self):
        for other in ({'format': 'x'}, dict(manifest(), frames=[]),
                      dict(manifest(), frames=[{'n': 1}, {'n': 2}])):
            with self.assertRaises(bikref.NotComparable):
                bikref.check(manifest(), other)

    def test_main(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        other = manifest()
        other['frames'][0]['y'] = 'x'
        paths = []
        for name, m in (('a', manifest()), ('b', other), ('c', {})):
            paths.append(os.path.join(tmp, name))
            with open(paths[-1], 'w') as f:
                json.dump(m, f)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            codes = [bikref.main(['check', paths[0], p]) for p in paths]
        self.assertEqual(codes, [0, 1, 2], out.getvalue())


@unittest.skipUnless(np, 'numpy not installed')
class Figures(unittest.TestCase):
    def test_bink_conversion(self):
        y = np.array([0, 16, 17, 235, 236, 255, 2], np.uint8)
        u = np.array([128, 128, 128, 128, 128, 70, 123], np.uint8)
        v = np.array([128, 128, 128, 128, 128, 128, 138], np.uint8)
        r, g, b = bikref.bink_rgb(y, u, v)
        self.assertEqual(r.tolist(), [0, 0, 1, 254, 255, 255, 15])      # the luma term is clamped below 16 only
        self.assertEqual(b.tolist()[:5], [0, 0, 1, 254, 255])
        self.assertEqual(b.tolist()[5], 161)                            # 278 - 117: not clamped at 235 first
        self.assertEqual(bikref.to565(np.array(255), np.array(3), np.array(7)).item(), 0xF800)
        self.assertEqual([x.item() for x in bikref.expand565(np.array(0xFFFF))], [255, 255, 255])

    def test_errors(self):
        a = np.zeros((2, 2), np.uint8)
        self.assertEqual(bikref.error(a, a), (None, 0))
        psnr, worst = bikref.error(a, a + 255)
        self.assertEqual((psnr, worst), (0.0, 255))
        s = bikref.summarize([{'r': [None, 0]}, {'r': [40.0, 3]}, {'r': [30.0, 5]}])['r']
        self.assertEqual((s['exact_frames'], s['min_psnr'], s['mean_psnr'], s['max_abs']), (1, 30.0, 35.0, 5))

    def test_upsample(self):
        c = np.array([[0, 8]], np.uint8)
        self.assertEqual(bikref.upsample(c, False).tolist(), [[0, 0, 8, 8], [0, 0, 8, 8]])
        self.assertEqual(bikref.upsample(c, True).tolist(), [[0, 2, 6, 8], [0, 2, 6, 8]])

    def test_audio(self):
        rng = np.random.default_rng(1)
        a = rng.integers(-3000, 3000, (20000, 2)).astype(np.int16)
        r = bikref.audio_compare(a, a.astype(np.float32), 1000)
        self.assertEqual((r['offset'], r['snr_db'], r['differ']), (0, None, 0))
        late = np.concatenate([np.zeros((7, 2)), a]).astype(np.float32)
        late[5007] += 100
        r = bikref.audio_compare(a, late, 1000)
        self.assertEqual((r['offset'], r['other_samples'] - r['bink_samples'], r['max_abs'], r['over_one_step']),
                         (7, 7, 100, 2))
        self.assertEqual(r['over_one_step_seconds'], [[5.0, 5.0]])


class Header(unittest.TestCase):
    def test_size(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = os.path.join(tmp, 'a.bik')
        with open(path, 'wb') as f:
            f.write(b'BIKi' + bytes(16) + (800).to_bytes(4, 'little') + (600).to_bytes(4, 'little'))
        self.assertEqual(bikref.bik_size(path), (800, 600))


if __name__ == '__main__':
    unittest.main()
