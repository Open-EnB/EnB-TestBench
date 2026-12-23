"""mileslen.py's offline parts: classification by header, the repeatable pick and the candidate formulas, on
synthetic sounds (no game data, no Miles)."""
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mileslen  # noqa: E402


def frame(ver=3, kbit=64, rate_index=0, mono=True):
    """One layer III frame with a zeroed body."""
    bi = mileslen._BITRATES[1 if ver == 3 else 2].index(kbit)
    head = bytes([0xFF, 0xE0 | ver << 3 | 1 << 1 | 1, bi << 4 | rate_index << 2, 0xC0 if mono else 0x00])
    length = mileslen.frame_at(head, 0)[0]
    return head + bytes(length - 4)


def id3v2(n=1014):
    return b'ID3\x03\x00\x00' + bytes([0, 0, n >> 7 & 0x7F, n & 0x7F]) + bytes(n)


ID3V1 = b'TAG' + bytes(125)


def wav(tag=1, bits=16, ch=1, rate=22050, data=b'\0' * 4410):
    align = ch * bits // 8
    fmt = struct.pack('<HHIIHH', tag, ch, rate, rate * align, align, bits)
    body = b'WAVEfmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', len(data)) + data
    return b'RIFF' + struct.pack('<I', len(body)) + body


class Classify(unittest.TestCase):
    def test_tagged_cbr_mpeg1(self):
        data = id3v2() + frame() * 10 + ID3V1
        cats, info = mileslen.classify('a.mp3', data)
        self.assertEqual(cats, ['mp3-id3', 'mp3-mpeg1'])
        m = info['mp3']
        self.assertEqual((m['id3v2'], m['id3v1'], m['frames'], m['tail'], m['vbr'], m['bitrates']),
                         (1024, 128, 10, 0, False, [64]))

    def test_vbr_mpeg2_and_25_named_wav(self):
        data = frame(2, 64) * 3 + frame(2, 32) * 3
        self.assertEqual(mileslen.classify('a.mp3', data)[0], ['mp3-mpeg2', 'mp3-vbr'])
        data = frame(0, 24) * 3 + frame(0, 16) * 3
        self.assertEqual(mileslen.classify('a.wav', data)[0], ['mp3-mpeg2.5', 'mp3-vbr', 'mp3-named-wav'])

    def test_xing_frame_is_not_audio(self):
        head = bytearray(frame())
        head[21:25] = b'Xing'
        head[25:29] = struct.pack('>I', 1)
        head[29:33] = struct.pack('>I', 4)
        cats, info = mileslen.classify('a.mp3', bytes(head) + frame() * 4)
        self.assertIn('mp3-vbr', cats)
        self.assertEqual((info['mp3']['xing'], info['mp3']['xing_frames'], info['mp3']['frames']), ('Xing', 4, 4))

    def test_a_xing_tag_cut_by_the_end_of_the_file(self):
        for keep in (25, 27, 29, 31):                   # inside the flags, and inside the frame count
            head = bytearray(frame())
            head[21:25] = b'Xing'
            head[25:29] = struct.pack('>I', 1)
            info = mileslen.mp3_info(bytes(head[:keep]))
            self.assertEqual(info and info.get('xing_frames'), None, keep)

    def test_wav_kinds(self):
        self.assertEqual(mileslen.classify('a.wav', wav())[0], ['wav-pcm16'])
        self.assertEqual(mileslen.classify('a.wav', wav(bits=8))[0], ['wav-pcm8'])
        self.assertEqual(mileslen.classify('a.mp3', wav())[0], ['pcm-named-mp3', 'wav-pcm16'])
        self.assertEqual(mileslen.classify('a.wav', wav(tag=3, bits=32))[0], ['wav-float32'])
        self.assertEqual(mileslen.classify('a.wav', b'nothing')[1], {'format': 'other'})


class Pick(unittest.TestCase):
    def test_repeatable_and_independent_of_order_and_case(self):
        names = [f'{i}.wav' for i in range(20)]
        a = mileslen.pick({'c': names}, 4)['c']
        self.assertEqual(a, mileslen.pick({'c': list(reversed(names))}, 4)['c'])
        self.assertEqual([n.upper() for n in a], mileslen.pick({'c': [n.upper() for n in names]}, 4)['c'])
        self.assertEqual(len(a), 4)


class NoCopiesLeft(unittest.TestCase):
    def test_a_failure_after_the_copy_removes_the_game_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, out = os.path.join(tmp, 'data'), os.path.join(tmp, 'out')
            os.makedirs(data)
            with open(os.path.join(data, 'a.wav'), 'wb') as f:
                f.write(wav())
            seen = []

            def boom(*args, **kwargs):
                seen.append(os.listdir(os.path.join(out, 'files')))
                raise OSError('the helper would not start')
            with mock.patch.object(mileslen, 'build_helper', return_value='helper.exe'), \
                 mock.patch.object(mileslen.subprocess, 'run', side_effect=boom), \
                 self.assertRaises(OSError):
                mileslen.main(['--data', data, '--out', out, '--mss', 'none.dll'])
            self.assertEqual(seen, [['a.wav']])
            self.assertFalse(os.path.exists(os.path.join(out, 'files')))

    def test_the_helper_is_built_before_any_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'out')

            def fail(out_dir):
                self.assertFalse(os.path.exists(os.path.join(out_dir, 'files')))
                raise SystemExit('no compiler')
            with mock.patch.object(mileslen, 'build_helper', side_effect=fail), self.assertRaises(SystemExit):
                mileslen.main(['--data', tmp, '--out', out, '--mss', 'none.dll'])
            self.assertFalse(os.path.exists(os.path.join(out, 'files')))


class Formulas(unittest.TestCase):
    def test_mp3_rounds_the_whole_file_at_the_first_bitrate(self):
        row = {'size': 92476, 'mp3': {'first_bitrate': 64, 'bitrates': [64], 'id3v2': 1024, 'id3v1': 128,
                                      'first_frame': 1024, 'frame_bytes': 91324, 'frames': 437, 'kbit_sum': 437 * 64,
                                      'samples_per_frame': 1152, 'rate': 44100}}
        got = mileslen.formulas(row)
        self.assertEqual(got['mp3: round(size*8/first_kbit)'], 11560)      # 11559.5
        self.assertEqual(got['mp3: size*8//first_kbit'], 11559)

    def test_halves_to_even_beside_half_up(self):
        row = {'size': 85, 'mp3': {'first_bitrate': 16, 'id3v2': 0, 'id3v1': 0, 'first_frame': 0,
                                   'frame_bytes': 85, 'frames': 0, 'kbit_sum': 0, 'samples_per_frame': 576,
                                   'rate': 11025}}                                        # 85 * 8 / 16 = 42.5
        got = mileslen.formulas(row)
        self.assertEqual((got['mp3: round(size*8/first_kbit)'], got['mp3: round-even(size*8/first_kbit)']), (43, 42))
        self.assertEqual((mileslen.half_even(87 * 8, 16), mileslen.half_even(7, 3), mileslen.half_even(8, 3)),
                         (44, 2, 3))
        self.assertNotIn('mp3: round(size*8/mean_kbit)', got)            # no frame: no mean

    def test_the_mean_bitrate_counts_each_frame(self):
        data = frame(2, 64) * 9 + frame(2, 16) * 1
        m = mileslen.classify('a.mp3', data)[1]['mp3']
        self.assertEqual((m['frames'], m['kbit_sum']), (10, 9 * 64 + 16))
        got = mileslen.formulas({'size': len(data), 'mp3': m})
        self.assertEqual(got['mp3: round(size*8/mean_kbit)'], mileslen.half_up(len(data) * 8 * 10, 592))
        self.assertNotEqual(got['mp3: round(size*8/mean_kbit)'], mileslen.half_up(len(data) * 8, 40))

    def test_malformed_wav_headers_divide_by_nothing(self):
        for bad in ({'rate': 0}, {'ch': 0}, {'bits': 0}, {'bits': 4}):
            info = mileslen.classify('a.wav', wav(**bad))[1]
            mileslen.formulas(dict(info, size=100))

    def test_score_leaves_out_what_miles_refused(self):
        row = {'size': 8, 'wav': {'tag': 1, 'bits': 16, 'channels': 1, 'rate': 1000, 'data_present': 2000,
                                  'block_align': 2}}
        rows = [dict(row, sample={'ok': True, 'ms': 1000}), dict(row, sample={'ok': False, 'ms': -1})]
        self.assertEqual({(h, n) for _, h, n in mileslen.score(rows, 'sample')}, {(1, 1)})


if __name__ == '__main__':
    unittest.main()
