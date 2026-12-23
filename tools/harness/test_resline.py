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

    def test_nothing_compared_is_never_a_pass(self):
        # one run in the batch: no pair, so no comparison (contract C-DCL-4)
        self.assertEqual(detrun.batch_rc([], {'retail-1': 0}), 2)
        self.assertEqual(detrun.res_summary([], 2, {'retail-1': 0}, [], 'o'),
                         'RES NOT COMPARED 0/0 exit=2 fail=[nothing-compared] run=o')
        line = detrun.res_summary([], 2, {'ours-1': 0}, ['ours-1'], 'o')
        self.assertTrue(line.startswith('RES NOT COMPARED 0/0 exit=2 ') and line.endswith(' leak=ours-1'), line)
        # the single run's own failure still reads FAIL
        self.assertEqual(detrun.batch_rc([], {'ours-1': 3}), 1)
        self.assertEqual(detrun.res_summary([], 1, {'ours-1': 3}, [], 'o'),
                         'RES FAIL 0/0 exit=1 fail=[exit:ours-1] run=o')
        # an experiment stays one
        self.assertEqual(detrun.res_summary([], 2, {'ours-1': 0}, [], 'o', experiment=True),
                         'RES EXPERIMENT 0/0 exit=2 fail=[nothing-compared] run=o')
        # no caller gets a PASS over 0 items
        self.assertEqual(resline.res_line(0, 0, 0, [], 'o'), 'RES FAIL 0/0 exit=0 fail=[] run=o')
        # NOT COMPARED is exit 2 only: any other code with 0/0 is a FAIL, whatever the fail item says
        for rc in (0, 1, 3):
            self.assertEqual(resline.res_line(rc, 0, 0, [resline.NOTHING_COMPARED], 'o'),
                             f'RES FAIL 0/0 exit={rc} fail=[nothing-compared] run=o')

    def test_batch_rc_with_comparisons(self):
        same = ('a', 'ours-1 vs ours-2', 'SAME', '')
        self.assertEqual(detrun.batch_rc([same], {'ours-1': 0, 'ours-2': 0}), 0)
        self.assertEqual(detrun.batch_rc([same], {'ours-1': 0, 'ours-2': 1}), 1)
        self.assertEqual(detrun.batch_rc([('a', 'ours-1 vs ours-2', 'DIFF', 'x')], {'ours-1': 0}), 1)


if __name__ == '__main__':
    unittest.main()
