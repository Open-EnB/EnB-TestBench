"""probelog.py's reading of fpuwatch.log probe lines: python -m unittest discover -s tools/harness"""
import contextlib
import io
import os
import tempfile
import unittest
from fractions import Fraction

import probelog

# lines as fpuwatch.c writes them (a probe with :M, :X; one with :Z, :K; a ':R' return)
AT = ('frame 2400 at 0072AFF0 ecx 1301E0C4 args 10f0ab18 00000000 m edi=12b98010 (1.17067112e-027)'
      ' m ebp-34=40c38800 (6.11035156) m edi+60=3f7e84dd (0.994214833) m ecx+99=unreadable'
      ' fsw 3927 top 7 st0 3ffefe85823a29c77800 (0.994224681) cw 027F pc 53 rc nearest thread 41308 (main)'
      ' ra 5AEAF240 (no module)\n')
AT_K = ('frame 4714 at 0097E530 ecx 1D2E0F00 args 0019fb28 0019fb18 z ecx+E8="JTtrail_001" m ecx+8C=00000032 (7e-44)'
        ' cw 027F pc 53 rc nearest thread 13284 (main) ra 0097E3F6 (client.exe+0x57E3F6)'
        ' stack: 0097E3F6+0>? 00401120+18>00401000\n')
RET = ('frame 31931 ret 009F15E0 eax 12345678 edx 00000000 fsw 0000 top 0 cw 027F pc 53 rc nearest thread 13284'
       ' ra 009F8F7A (client.exe+0x5F8F7A)\n')


class ParseTests(unittest.TestCase):
    def test_probe_line(self):
        r = probelog.parse_line(AT)
        self.assertEqual((r['frame'], r['kind'], r['addr'], r['ecx']), (2400, 'at', 0x72AFF0, 0x1301E0C4))
        self.assertEqual(r['args'], (0x10f0ab18, 0))
        self.assertEqual(r['mem'], {'edi': '12b98010', 'ebp-34': '40c38800', 'edi+60': '3f7e84dd', 'ecx+99': None})
        self.assertEqual(r['st'], {'st0': '3ffefe85823a29c77800'})
        self.assertEqual((r['fsw'], r['top'], r['cw'], r['ra']), (0x3927, 7, 0x27F, 0x5AEAF240))
        self.assertEqual(r['stack'], [])

    def test_string_and_stack(self):
        r = probelog.parse_line(AT_K)
        self.assertEqual(r['str'], {'ecx+E8': 'JTtrail_001'})
        self.assertEqual(r['mem'], {'ecx+8C': '00000032'})
        self.assertEqual(r['stack'], [(0x97E3F6, 0, None), (0x401120, 0x18, 0x401000)])

    def test_return_line(self):
        r = probelog.parse_line(RET)
        self.assertEqual((r['kind'], r['addr'], r['eax'], r['edx'], r['ra']), ('ret', 0x9F15E0, 0x12345678, 0, 0x9F8F7A))

    def test_count_line(self):
        r = probelog.parse_line('frame 19621 count 2181 at 00A28A36 first m eax+14=b0344819 last m eax+14=61c4f53c'
                                ' callers 9fbadf2d\n')
        self.assertEqual((r['kind'], r['frame'], r['count'], r['addr']), ('count', 19621, 2181, 0xA28A36))
        self.assertEqual((r['expr'], r['first'], r['last'], r['callers']), ('eax+14', 'b0344819', '61c4f53c', '9fbadf2d'))
        r = probelog.parse_line('frame 5 count 3 at 00401000 callers 00000001\n')
        self.assertEqual((r['count'], r['callers']), (3, '00000001'))
        self.assertNotIn('first', r)

    def test_other_lines(self):
        self.assertIsNone(probelog.parse_line('probe 009F15E0: patched\n'))
        self.assertIsNone(probelog.parse_line('frame 50 cw 027F pc 53 rc nearest\n'))


class FloatTests(unittest.TestCase):
    def test_ext80_exact(self):
        self.assertEqual(probelog.ext80('3fff8000000000000000'), 1)
        self.assertEqual(probelog.ext80('bffe8000000000000000'), Fraction(-1, 2))
        self.assertEqual(probelog.ext80('7fff8000000000000000'), 'inf')
        self.assertEqual(probelog.ext80('00000000000000000000'), 0)

    def test_ext80_rounds_to_float_bits(self):
        # 0.5 + 2^-25 lies halfway between two floats: ties to the even one (0.5); a hair above rounds up
        self.assertEqual(probelog.ext80_to_f32_bits('3ffe8000008000000000'), '3f000000')
        self.assertEqual(probelog.ext80_to_f32_bits('3ffe8000008000000001'), '3f000001')
        self.assertEqual(probelog.ext80_to_f32_bits('3ffefe85823a29c77800'), '3f7e8582')

    def test_f32(self):
        self.assertEqual(probelog.f32('3f800000'), 1.0)


class ShowTests(unittest.TestCase):
    def test_show_filters(self):
        with tempfile.TemporaryDirectory() as d:
            run = os.path.join(d, 'retail-1', 'S')
            os.makedirs(run)
            with open(os.path.join(run, 'fpuwatch.log'), 'w', encoding='latin1') as f:
                f.write('probe 0072AFF0: patched\n' + AT + AT_K + RET)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                probelog.main(['show', d, '--frames', '2400-4714', '--field', 'edi+60', '--field', 'st0'])
            lines = out.getvalue().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn('edi+60=3f7e84dd (0.994214833)', lines[0])
            self.assertIn('as float 3f7e8582', lines[0])
            self.assertNotIn('ebp-34', lines[0])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                probelog.main(['fields', d])
            self.assertIn('0072AFF0 at: 1 hit(s); edi ebp-34 edi+60 ecx+99 st0', out.getvalue())

    def test_show_and_fields_on_count_lines(self):
        count = ('frame 19621 count 2181 at 00A28A36 first m eax+14=b0344819 last m eax+14=61c4f53c callers 9fbadf2d\n'
                 'frame 19622 count 6 at 00A28A36 first m eax+14=61c4f53c last m eax+14=0029e2c0 callers 00000001\n'
                 'frame 19623 count 3 at 00401000 callers 0badf00d\n')
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'fpuwatch.log'), 'w', encoding='latin1') as f:
                f.write('probe 00A28A36: patched\n' + count)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                probelog.main(['show', d, '--frames', '19621-19623'])
            lines = out.getvalue().splitlines()
            self.assertEqual(lines[0], '19621 count 00A28A36 count=2181 eax+14 first=b0344819 last=61c4f53c callers=9fbadf2d')
            self.assertEqual(lines[2], '19623 count 00401000 count=3 callers=0badf00d')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                probelog.main(['show', d, '--at', 'A28A36', '--field', 'count'])
            self.assertEqual(out.getvalue().splitlines(), ['19621 count 00A28A36 count=2181', '19622 count 00A28A36 count=6'])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                probelog.main(['fields', d])
            text = out.getvalue()
            self.assertIn('00A28A36 count: 2 frame(s), 2187 hit(s); count eax+14 callers', text)
            self.assertIn('00401000 count: 1 frame(s), 3 hit(s); count callers', text)


if __name__ == '__main__':
    unittest.main()
