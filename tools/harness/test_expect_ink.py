"""expect-ink SHOT BOX MIN [MAX] (e2e.py): its parsing and its verdict."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import e2e      # noqa: E402


class ExpectInkTest(unittest.TestCase):
    def step(self, args):
        return e2e.parse(f'name: x\nshot a\nexpect-ink {args}\n', 'x', {}, lambda name: '')['steps'][-1]

    def test_parse(self):
        self.assertEqual((self.step('a 1,2,3,4 5')['min'], self.step('a 1,2,3,4 5')['max']), (5, None))
        self.assertEqual((self.step('a 1,2,3,4 0 0')['min'], self.step('a 1,2,3,4 0 0')['max']), (0, 0))
        for bad in ('a 1,2,3,4', 'a 1,2,3,4 5 4', 'a 1,2,3,4 -1 4', 'a 1,2,3,4 5 x', 'a 1,2,3,4 5 6 7'):
            with self.assertRaises(e2e.ScenarioError, msg=bad):
                self.step(bad)

    def test_verdict(self):
        for n, least, most in ((5, 5, None), (9, 5, None), (5, 5, 5), (0, 0, 0)):
            self.assertIsNone(e2e.ink_fault(n, least, most))
        self.assertIn('fewer than 5', e2e.ink_fault(4, 5))
        self.assertIn('more than 5', e2e.ink_fault(6, 5, 5))

    def test_no_picture_never_passes_a_maximum(self):
        self.assertIn('no picture of a', e2e.ink_fault(0, 0, 0, 'a'))
        self.assertIn('fewer', e2e.ink_fault(0, 5, None, 'a'))


if __name__ == '__main__':
    unittest.main()
