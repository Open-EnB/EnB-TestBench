"""bikref's manifest check, ffmpeg's failures, figures and Bink's rule (test-plan C16, MV-02) on synthetic data: no
game files, no decoder. The figures and the rule need numpy and skip without it."""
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
import bikref       # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None


def manifest():
    return {'format': bikref.FORMAT, 'version': 1, 'width': 4, 'height': 2, 'frame_count': 2, 'rate': 15,
            'rate_div': 1,
            'frames': [{'n': n, 't': (n - 1) / 15, 'y': f'y{n}', 'u': f'u{n}', 'v': f'v{n}', 'rgb565': f'r{n}',
                        'bgrx': f'b{n}', 'audio_bytes': 4} for n in (1, 2)],
            'audio': {'rate': 44100, 'channels': 2, 'bits': 16, 'format': 's16le', 'samples': 2, 'sha256': 'aa'}}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class Check(Tmp):
    def run_main(self, ref, cand):
        paths = []
        for name, m in (('ref', ref), ('cand', cand)):
            paths.append(os.path.join(self.tmp, name))
            with open(paths[-1], 'w') as f:
                json.dump(m, f)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = bikref.main(['check'] + paths)
        return code, out.getvalue()

    def expect(self, code, text, cand):
        got, out = self.run_main(manifest(), cand)
        self.assertEqual(got, code, out)
        self.assertIn(text, out)

    def changed(self, **kw):
        return dict(manifest(), **kw)

    def test_same(self):
        self.expect(0, 'MANIFEST SAME', manifest())

    def test_one_frame_differs(self):
        cand = manifest()
        cand['frames'][1]['rgb565'] = 'x'
        self.expect(1, 'rgb565: 1 of 2 frames differ, first 2', cand)

    def test_another_frame_count(self):
        self.expect(1, 'frames: 2 != 1', self.changed(frame_count=1, frames=manifest()['frames'][:1]))

    def test_other_frame_numbers(self):
        cand = manifest()
        cand['frames'][1]['n'] = 3
        self.expect(1, 'other frame numbers', cand)

    def test_another_header_value(self):
        self.expect(1, 'rate: 15 != 30', self.changed(rate=30))

    def test_each_header_field_is_needed(self):
        for k in bikref.HEAD_FIELDS:
            cand = manifest()
            del cand[k]
            self.expect(2, f'header without {k}', cand)

    def test_timestamps_format_and_bits(self):
        cand = manifest()
        cand['frames'][1]['t'] = 0.5
        self.expect(1, 't: 1 of 2 frames differ', cand)
        for k, v in (('format', 'f32le'), ('bits', 8)):
            cand = manifest()
            cand['audio'][k] = v
            self.expect(1, f'audio.{k}', cand)

    def test_lacking_fields_are_named(self):
        cand = manifest()
        del cand['audio']
        for f in cand['frames']:
            del f['bgrx'], f['t']
        self.expect(0, 'NOT COMPARED=t,bgrx,audio.rate', cand)

    def test_a_field_on_some_frames_only(self):
        cand = manifest()
        del cand['frames'][0]['y']
        self.expect(1, 'y: only 1 of 2 frames have it', cand)

    def test_no_pixel_field(self):
        self.expect(2, 'no pixel field', self.changed(frames=[{'n': 1}, {'n': 2}]))

    def test_no_frames(self):
        self.expect(2, 'no frames', self.changed(frames=[]))

    def test_not_objects(self):
        for cand in ([1], 'x', None, self.changed(frames=[1, 2]), self.changed(audio=[1])):
            got, out = self.run_main(manifest(), cand)
            self.assertEqual(got, 2, out)
            with self.assertRaises(bikref.NotComparable):       # check() itself, not main's catch
                bikref.check(manifest(), cand)


class FakeFfmpeg:
    def __init__(self, data, code=0, said=b''):
        self.stdout, self.code, self.said = io.BytesIO(data), code, said

    def __call__(self, bik, pix_fmt, err):
        err.write(self.said)
        return self

    def wait(self):
        return self.code

    def kill(self):
        pass


class Ffmpeg(Tmp):
    """against_ffmpeg over a stand-in decode of 3 frames and a stand-in ffmpeg of 4-byte frames."""

    def run_pass(self, ff):
        seen = []

        def decode(exe, dll, bik, work, on_frame):
            for n in (1, 2, 3):
                on_frame(n, b'565', b'bgrx', b'planes')
            return (2, 1, 3, 15, 1, [])

        with mock.patch.object(bikref, 'ffmpeg_raw', ff), mock.patch.object(bikref, 'decode', decode):
            bikref.against_ffmpeg('e', 'd', 'b', self.tmp, 'yuv420p', 4, lambda n, data, *bink: seen.append(n))
        return seen

    def test_whole(self):
        self.assertEqual(self.run_pass(FakeFfmpeg(bytes(12))), [1, 2, 3])

    def refused(self, why, *a, **kw):
        with self.assertRaises(bikref.NotComparable) as e:
            self.run_pass(FakeFfmpeg(*a, **kw))
        self.assertIn(why, str(e.exception))

    def test_a_short_frame(self):
        self.refused('frame 3 is 2 bytes of 4', bytes(10))

    def test_more_frames_than_binks(self):
        self.refused('more than Bink', bytes(16))

    def test_a_failed_exit(self):
        self.refused('exit 1', bytes(12), code=1)

    def test_a_complaint_with_exit_0(self):
        self.refused('corrupt packet', bytes(12), said=b'corrupt packet\n')

    def test_audio(self):
        def run(out, code=0, said=b''):
            done = mock.Mock(returncode=code, stdout=out, stderr=said)
            with mock.patch.object(bikref.subprocess, 'run', return_value=done):
                return bikref.ffmpeg_audio('b', 2, 3)

        self.assertEqual(len(run(bytes(24))), 24)
        self.assertEqual(len(run(bytes(32))), 32)          # longer: a figure of the report
        for args in ((bytes(16),), (bytes(27),), (bytes(24), 1), (bytes(24), 0, b'oops')):
            with self.assertRaises(bikref.NotComparable):
                run(*args)

    def test_packet_count(self):
        bikref.check_packets([0, 1], 2)
        for pts in ([0], [0, 1, 2]):
            with self.assertRaises(bikref.NotComparable):
                bikref.check_packets(pts, 2)


class Header(Tmp):
    def test_size(self):
        path = os.path.join(self.tmp, 'a.bik')
        with open(path, 'wb') as f:
            f.write(b'BIKi' + bytes(16) + (800).to_bytes(4, 'little') + (600).to_bytes(4, 'little'))
        self.assertEqual(bikref.bik_size(path), (800, 600))


@unittest.skipUnless(np, 'numpy not installed')
class Rule(unittest.TestCase):
    def rgb(self, y, u, v):
        return [int(c) for c in bikref.bink_rgb(np.array(y, np.uint8), np.array(u, np.uint8), np.array(v, np.uint8))]

    def test_values(self):
        self.assertEqual(self.rgb(0, 128, 128), [0, 0, 0])
        self.assertEqual(self.rgb(17, 128, 128), [1, 1, 1])
        self.assertEqual(self.rgb(235, 128, 128), [254, 254, 254])
        self.assertEqual(self.rgb(236, 128, 128), [255, 255, 255])
        self.assertEqual(self.rgb(2, 123, 138)[0], 15)          # the luma term is clamped before the chroma
        self.assertEqual(self.rgb(255, 70, 128)[2], 161)        # 278 - 117: not clamped at 235, and 117 not 116
        self.assertEqual(self.rgb(16, 244, 128)[2], 234)        # |U - 128| = 116: 234, not 233
        self.assertEqual(self.rgb(255, 128, 0)[0], 74)          # 278 - 204: truncated toward zero
        self.assertEqual(self.rgb(128, 129, 129)[1], 130)       # G's two terms truncate apart: each is 0
        self.assertEqual(bikref.to565(np.array(255), np.array(3), np.array(7)).item(), 0xF800)
        self.assertEqual([x.item() for x in bikref.expand565(np.array(0xFFFF))], [255, 255, 255])

    def test_each_layout_sends_every_triple(self):
        for layout in bikref.LAYOUTS:
            seen = np.zeros(1 << 24, bool)
            for n in range(bikref.synth_frames(800, 600)):
                y, u, v = bikref.synth_planes(layout, n, 800, 600)
                u2, v2 = bikref.upsample(u, False), bikref.upsample(v, False)
                seen[(y.astype(np.int32) << 16) | (u2.astype(np.int32) << 8) | v2] = True
            self.assertTrue(seen.all(), layout)

    def test_prove_finds_one_wrong_pixel(self):
        def convert(y, u, v, off=0):
            r, g, b = bikref.bink_rgb(y, bikref.upsample(u, False), bikref.upsample(v, False))
            bgrx = np.stack([b, g, r, np.zeros_like(r)], axis=2).astype(np.uint8)
            words = bikref.to565(r, g, b).astype(np.uint16)
            bgrx[3, 5, 1] ^= off
            return words, bgrx

        got = bikref.prove(convert, 16, 8, frames=2)
        self.assertEqual((got['mismatch_32'], got['mismatch_565'], got['pixels']), (0, 0, 16 * 8 * 2 * 4))
        got = bikref.prove(lambda *p: convert(*p, off=1), 16, 8, frames=1)
        self.assertEqual((got['mismatch_32'], len(got['first'])), (4, 4))

        def words_off(y, u, v):
            words, bgrx = convert(y, u, v)
            words[0, 0] ^= 1
            return words, bgrx

        self.assertEqual(bikref.prove(words_off, 16, 8, frames=1)['mismatch_565'], 4)


@unittest.skipUnless(np, 'numpy not installed')
class Figures(unittest.TestCase):
    def test_errors(self):
        a = np.zeros((2, 2), np.uint8)
        self.assertEqual(bikref.error(a, a), (None, 0))
        self.assertEqual(bikref.error(a, a + 255), (0.0, 255))
        s = bikref.summarize([{'r': [None, 0]}, {'r': [40.0, 3]}, {'r': [30.0, 5]}])['r']
        self.assertEqual((s['exact_frames'], s['min_psnr'], s['mean_psnr'], s['max_abs']), (1, 30.0, 35.0, 5))

    def test_upsample(self):
        c = np.array([[0, 8]], np.uint8)
        self.assertEqual(bikref.upsample(c, False).tolist(), [[0, 0, 8, 8], [0, 0, 8, 8]])
        self.assertEqual(bikref.upsample(c, True).tolist(), [[0, 2, 6, 8], [0, 2, 6, 8]])

    def noise(self, n):
        return np.random.default_rng(1).integers(-3000, 3000, (n, 2)).astype(np.int16)

    def test_audio(self):
        a = self.noise(20000)
        r = bikref.audio_compare(a, a.astype(np.float32), 1000)
        self.assertEqual((r['offset'], r['snr_db'], r['differ'], r['silent']), (0, None, 0, False))
        late = np.concatenate([np.zeros((7, 2)), a]).astype(np.float32)
        late[5007] += 100
        r = bikref.audio_compare(a, late, 1000)
        self.assertEqual((r['offset'], r['other_samples'] - r['bink_samples'], r['max_abs'], r['over_one_step']),
                         (7, 7, 100, 2))
        self.assertEqual(r['over_one_step_seconds'], [[5.0, 5.0]])

    def test_a_short_clip(self):
        a = self.noise(5)
        for n in (1, 2, 5):
            r = bikref.audio_compare(a[:n], a[:n].astype(np.float32), 1000)
            self.assertEqual((r['offset'], r['compared'], r['differ']), (0, n, 0))

    def test_silent_tracks(self):
        z = np.zeros((100, 2), np.int16)
        r = bikref.audio_compare(z, z.astype(np.float32), 1000)
        self.assertEqual((r['offset'], r['snr_db'], r['silent'], r['differ']), (0, None, True, 0))
        r = bikref.audio_compare(z, z.astype(np.float32) + 3, 1000)
        self.assertEqual((r['snr_db'], r['silent'], r['max_abs']), (None, True, 3))
        r = bikref.audio_compare(self.noise(100), z.astype(np.float32), 1000)
        self.assertEqual((r['offset'], r['silent'], r['snr_db']), (0, False, 0.0))

    def test_empty_or_other_channels(self):
        z = np.zeros((4, 2), np.int16)
        for other in (np.zeros((0, 2), np.float32), np.zeros((4, 1), np.float32)):
            with self.assertRaises(bikref.NotComparable):
                bikref.audio_compare(z, other, 1000)


if __name__ == '__main__':
    unittest.main()
