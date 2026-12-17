"""symbolize.py's reading of d3d8shot.log lines: python -m unittest discover -s tools/harness"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

import symbolize

MAP = """
 0001:00000000       _Draw                      00401000 f   dx8wrapper.obj
 0001:00000100       _Render                    00401100 f   charview.obj
"""
# a 'stackat' line as d3d8shot.c writes it: the hook's caller, a word after a direct call of _Draw
LINE = (' 395059515 stackat frame 250 draw 6 set 0 (after draw 5, is the draw\'s world):'
        ' 00401010+0>? 00401120+18>00401000\n')


class StackAtTests(unittest.TestCase):
    def test_line_read(self):
        head, frames = symbolize.stackat_line(LINE)
        self.assertEqual(head, "stackat frame 250 draw 6 set 0 (after draw 5, is the draw's world):")
        self.assertEqual(frames, [(0x401010, 0, None), (0x401120, 0x18, 0x401000)])

    def test_probe_line_read(self):
        line = ('frame 4714 at 0097E530 ecx 1D2E0F00 args 0019fb28 0019fb18 z ecx+E8="JTtrail" m ecx+8C=00000032 (7e-44)'
                ' cw 027F pc 53 rc nearest thread 13284 (main) ra 0097E3F6 (client.exe+0x57E3F6)'
                ' stack: 0097E3F6+0>? 00401120+18>00401000\n')
        head, frames = symbolize.stackat_line(line)
        self.assertEqual(head, 'frame 4714 at 0097E530')
        self.assertEqual(frames, [(0x97E3F6, 0, None), (0x401120, 0x18, 0x401000)])

    def test_other_lines_are_not_stacks(self):
        self.assertIsNone(symbolize.stackat_line(' 395059515 stackat frame 250 draw 6: 1 world set(s) shown\n'))
        self.assertIsNone(symbolize.stackat_line(' 395059515 frame 250 texture matrix 0: 1 0\n'))

    def test_log_named_with_the_map(self):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for name, text in (('a.map', MAP), ('d3d8shot.log', LINE)):
                paths.append(os.path.join(d, name))
                with open(paths[-1], 'w', encoding='latin1') as f:
                    f.write(text)
            out = io.StringIO()
            with mock.patch.object(sys, 'argv', ['symbolize.py'] + paths), contextlib.redirect_stdout(out):
                symbolize.main()
        lines = out.getvalue().splitlines()
        self.assertIn('_Draw+0x10 (dx8wrapper.obj)   [indirect call]', lines[1])
        self.assertIn('_Render+0x20 (charview.obj)   [after call _Draw+0x0 (dx8wrapper.obj)]', lines[2])


if __name__ == '__main__':
    unittest.main()
