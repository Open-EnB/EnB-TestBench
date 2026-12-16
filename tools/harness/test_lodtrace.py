"""Unit tests for lodtrace.py (the d3d8shot proxy's LOD trace compared; no game)."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lodtrace  # noqa: E402

HEAD = '# d3d8shot-lodtrace 1 3300 3350 0096f180 0096f4b5 00c07540 00c07548 00c0754c\n'


def f(x):
    import struct
    return f'{struct.unpack("<I", struct.pack("<f", x))[0]:08x}/{x:.9g}'


def objline(kind, i, ptr, lod, cost, value, post='0'):
    return f'{kind} {i} {ptr:08x} 00b00000 {lod} 3 {f(cost)} {f(value)} {f(float(post))}\n'


def call(frame, k, objs, after=None, total=100.0, end=90.0, max_cost=95.0):
    """objs: [(ptr, lod, cost, value)]; after: the same for the A lines (default: objs)."""
    s = f'O {frame} {k} 00744700 {f(max_cost)} {f(total)} {len(objs)}\n'
    s += ''.join(objline('B', i, *o) for i, o in enumerate(objs))
    s += ''.join(objline('A', i, *o) for i, o in enumerate(after if after is not None else objs))
    return s + f'E {frame} {k} {f(end)} {len(objs)}\n'


OBJS = [(0x1000, 2, 40.0, 0.5), (0x2000, 1, 30.0, 0.25), (0x3000, 0, 30.0, 0.125)]


class Diff(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def trace(self, name, body):
        p = os.path.join(self.tmp.name, name)
        with open(p, 'w', newline='\n') as fh:
            fh.write(HEAD + body)
        return p

    def diff(self, a, b):
        lines = []
        return lodtrace.diff(self.trace('a.txt', a), self.trace('b.txt', b), out=lines.append), lines

    def test_equal_but_for_addresses(self):
        moved = [(p + 0x40000, lod, c, v) for p, lod, c, v in OBJS]
        r, lines = self.diff(call(3300, 0, OBJS) + call(3301, 0, OBJS), call(3300, 0, moved) + call(3301, 0, moved))
        self.assertIsNone(r)
        self.assertEqual(lines[-1], 'no difference')

    def test_same_values_another_order(self):
        r, lines = self.diff(call(3300, 0, OBJS) + call(3301, 0, OBJS),
                             call(3300, 0, OBJS) + call(3301, 0, [OBJS[1], OBJS[0], OBJS[2]]))
        self.assertEqual(r, (3301, 0, 'order'))
        self.assertTrue(any("A's [0] is at B's [1]" in x for x in lines))

    def test_values_before(self):
        other = [OBJS[0], (0x2000, 1, 31.0, 0.25), OBJS[2]]
        self.assertEqual(self.diff(call(3300, 0, OBJS), call(3300, 0, other))[0], (3300, 0, 'before'))

    def test_values_after_only(self):
        after = [(0x1000, 1, 20.0, 0.75), OBJS[1], OBJS[2]]
        r, lines = self.diff(call(3300, 0, OBJS), call(3300, 0, OBJS, after=after))
        self.assertEqual(r, (3300, 0, 'after'))
        self.assertTrue(any('[0] before' in x for x in lines))

    def test_args_and_end_total(self):
        self.assertEqual(self.diff(call(3300, 0, OBJS), call(3300, 0, OBJS, max_cost=96.0))[0], (3300, 0, 'args'))
        self.assertEqual(self.diff(call(3300, 0, OBJS), call(3300, 0, OBJS, end=91.0))[0], (3300, 0, 'after'))

    def test_count_and_calls(self):
        self.assertEqual(self.diff(call(3300, 0, OBJS), call(3300, 0, OBJS[:2]))[0], (3300, 0, 'args'))
        self.assertEqual(self.diff(call(3300, 0, OBJS), call(3300, 0, OBJS) + call(3300, 1, OBJS))[0],
                         (3300, 1, 'calls'))

    def test_early_return_and_torn_line(self):
        body = f'O 3300 0 00744700 {f(95.0)} {f(0.0)} 0\n' + call(3301, 0, OBJS) + 'B 0 0000'
        cs = list(lodtrace.calls(self.trace('t.txt', body)))
        self.assertEqual([(c.frame, c.count, c.after is None) for c in cs], [(3300, 0, True), (3301, 3, False)])

    def test_null_entry(self):
        body = f'O 3300 0 00744700 {f(95.0)} {f(0.0)} 1\nB 0 00000000\nA 0 00000000\nE 3300 0 {f(0.0)} 1\n'
        c = next(lodtrace.calls(self.trace('n.txt', body)))
        self.assertIsNone(c.before[0].lod)

    def test_not_a_trace(self):
        p = os.path.join(self.tmp.name, 'x.txt')
        with open(p, 'w') as fh:
            fh.write('# d3d8shot-drawtrace 1 1 2\n')
        with self.assertRaises(SystemExit):
            list(lodtrace.calls(p))


if __name__ == '__main__':
    unittest.main()
