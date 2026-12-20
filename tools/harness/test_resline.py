"""resline.res_line and detrun.res_summary: the runner's one line restates the tool's verdict (docs/runner.md)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import detrun  # noqa: E402
import resline  # noqa: E402


class ResLine(unittest.TestCase):
    def test_pass_and_fail_follow_the_exit_code_only(self):
        self.assertEqual(resline.res_line(0, 26, 26, [], 'out'), 'RES PASS 26/26 exit=0 fail=[] run=out')
        # a run with antprox in front (e2e --front) is an experiment: never PASS or FAIL, the exit code the same
        self.assertEqual(resline.res_line(0, 26, 26, [], 'out', experiment=True),
                         'RES EXPERIMENT 26/26 exit=0 fail=[] run=out')
        self.assertEqual(resline.res_line(1, 25, 26, ['a'], 'out', ['x'], experiment=True),
                         'RES EXPERIMENT 25/26 exit=1 fail=[a] run=out x')
        self.assertEqual(resline.res_line(1, 26, 26, [], 'out', ['missed=2']),
                         'RES FAIL 26/26 exit=1 fail=[] run=out missed=2')

    def test_detrun_summary(self):
        rows = [('starmap', 'ours-1 vs retail-1', 'SAME', ''),
                ('cargo', 'ours-1 vs retail-1', 'SAME (1 declared deviation)', ''),
                ('chat', 'ours-1 vs retail-1', 'DIFF', 'frame 3')]
        line = detrun.res_summary(rows, 1, {'retail-1': 0, 'ours-1': 2}, ['ours-1'], 'o')
        self.assertEqual(line, 'RES FAIL 2/3 exit=1 fail=[chat(ours-1~retail-1),exit:ours-1] run=o leak=ours-1')

    def test_a_leak_alone_does_not_turn_a_pass(self):
        # the health counts are reported, never a verdict of their own: detrun's exit code is unchanged
        line = detrun.res_summary([('a', 'ours-1 vs ours-2', 'SAME', '')], 0, {'ours-1': 0}, ['ours-2'], 'o')
        self.assertTrue(line.startswith('RES PASS 1/1 exit=0 ') and line.endswith(' leak=ours-2'))


if __name__ == '__main__':
    unittest.main()
