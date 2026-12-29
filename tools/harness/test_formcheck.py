"""formcheck.py: the named steps and the clock lines, on made-up logs (no game data)."""
import contextlib
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import formcheck as fc  # noqa: E402

SHIP = 0x40000007


def le(n, size=4):
    return (n & (1 << 8 * size) - 1).to_bytes(size, 'little')


def line(ms, verb, name, op, payload, conn='Sector connection #1'):
    return f't={ms} #9 {conn}: {verb} {name} 0x{op:04x}, {len(payload)} bytes on channel 1 | {payload.hex()}\n'


def update(ms, stamp, ship=SHIP, movement=0, **kw):
    return line(ms, 'sent', 'ADVANCED_POSITIONAL_UPDATE', 0x3e,
                b'\x29\0' + le(ship) + le(stamp) + bytes(28) + le(movement) + bytes(4), **kw)


def formation(ms, ship=SHIP):
    return line(ms, 'sent', 'FORMATION_POSITIONAL_UPDATE', 0x41, le(ship) + le(0x40000008) + bytes(12))


def move(ms, step=None, **kw):
    return line(ms, 'received', 'MOVE', 0x14, le(SHIP) + b'\0' + (b'' if step is None else le(step)), **kw)


def turn(ms, step=None, op=0x12):
    return line(ms, 'received', 'TURN', op, le(SHIP) + bytes(4) + (b'' if step is None else le(step)))


def warp(ms, step=None, navs=2):
    return line(ms, 'received', 'WARP', 0x9b,
                le(7) + le(navs, 2) + bytes(4 * navs) + (b'' if step is None else le(step)))


def steps(lines, token=True, least=1, **kw):
    return fc.check_steps(lines, token, least=least, **kw)[0]


class Steps(unittest.TestCase):
    def test_a_whole_number_of_steps_passes_for_every_kind(self):
        log = [update(1000, 5037), move(1300, 5337), turn(1310, 5437), turn(1320, 5337, op=0x13), warp(1400, 5437)]
        self.assertEqual(steps(log, kinds=('turn', 'tilt', 'move', 'warp'), least=4), [])

    def test_between_two_steps_fails(self):
        for off in (1, 50, 99):
            self.assertEqual(len(steps([update(1000, 5037), move(1300, 5337 + off)])), 1, off)

    def test_before_the_update(self):
        self.assertEqual(steps([update(1000, 5037), move(1010, 4937)]), [])

    def test_the_update_before_the_newest_still_counts_but_not_an_old_one(self):
        log = [update(1000, 5037), update(1100, 5150), update(1200, 5261)]
        self.assertEqual(steps(log + [move(1210, 5337)]), [])
        self.assertEqual(len(steps(log + [update(1205, 5272), move(1210, 5337)])), 1)
        self.assertEqual(len(steps(log + [move(1210, 5337)], updates=1)), 1)

    def test_far_from_now_fails(self):
        for step, bad in ((5600, 0), (5700, 1), (5000, 0), (4900, 1)):
            self.assertEqual(len(steps([update(1000, 5000), move(1300, step)])), bad, step)
        self.assertEqual(steps([update(1000, 5000), move(1300, 5700)], near=400), [])
        self.assertEqual(len(steps([update(1000, 5000), move(1310, 5000)])), 1)     # always the update's own time
        self.assertEqual(len(steps([update(1000, 5000), move(1300, 5000 + 0x7fffffa8)])), 1)

    def test_the_time_wraps(self):
        self.assertEqual(steps([update(1000, 0xffffffce), move(1300, 0xffffffce + 300)]), [])
        self.assertEqual(steps([update(1000, 20), move(1010, 20 - 100)]), [])
        self.assertEqual(len(steps([update(1000, 0xffffffce), move(1300, 300)])), 1)

    def test_updates_older_than_an_input_are_dropped_by_the_client(self):
        log = [update(1000, 5037, movement=4), move(1010, 5037)]
        late = [update(1000 + 50 * i, 5037 + 53 * i, movement=4) for i in range(1, 6)]
        self.assertEqual(steps(log + late + [move(1260, 5337)]), [])
        self.assertEqual(len(steps(log + late + [move(1260, 5338)])), 1)
        # the update that knows the input is taken; then the old ones go
        heard = [update(1300 + 50 * i, 5355 + 53 * i, movement=6) for i in range(3)]
        self.assertEqual(steps(log + late + heard + [move(1410, 5461)]), [])
        self.assertEqual(len(steps(log + late + heard + [move(1410, 5437)])), 1)

    def test_updates_as_old_as_an_input_and_a_warp(self):
        for first, movement in ((turn(1010, 5037), 5), (warp(1010, 5037), 4)):
            log = [update(1000, 5037, movement=4), first]
            log += [update(1000 + 50 * i, 5037 + 53 * i, movement=movement) for i in range(1, 6)]
            self.assertEqual(steps(log + [turn(1260, 5337)]), [])
            self.assertEqual(len(steps(log + [turn(1260, 5338)])), 1)

    def test_an_update_that_was_not_sent_is_none(self):
        gone = update(1000, 5037).replace(' on channel 1 |', ' on channel 1 NOT SENT |')
        self.assertEqual(steps([gone, move(1300, 5337)]), ['0 inputs judged, 1 needed'])

    def test_the_other_log_form_is_not_judged(self):
        with self.assertRaises(fc.Unreadable):
            steps(['t=1300 #9 Sector connection #1 <- MOVE (0x0014) 9 bytes | 07000040\n'])

    def test_a_short_position_message_is_not_judged(self):
        with self.assertRaises(fc.Unreadable):
            steps([line(1000, 'sent', 'ADVANCED_POSITIONAL_UPDATE', 0x3e, bytes(41))])

    def test_a_long_warp_list(self):
        self.assertEqual(steps([update(1000, 5037), warp(1300, 5337, navs=257)]), [])

    def test_another_ship_or_connection_is_no_course(self):
        faults, summary = fc.check_steps([update(1000, 5037, ship=0x187c5), move(1300, 1)], True, least=1)
        self.assertEqual(faults, ['0 inputs judged, 1 needed'])
        self.assertIn('without a course of their own 1', summary)
        other = 'Sector connection #2'
        self.assertEqual(steps([update(1000, 5037), move(1300, 1, conn=other)]), ['0 inputs judged, 1 needed'])

    def test_in_a_formation_until_the_next_update(self):
        log = [update(1000, 5037), formation(1100), move(1200, 1)]
        self.assertEqual(steps(log), ['0 inputs judged, 1 needed'])
        self.assertEqual(steps(log + [update(1300, 5338), move(1400, 5438)]), [])
        self.assertEqual(len(steps(log + [update(1300, 5338), move(1400, 5437)])), 1)

    def test_lengths(self):
        plain = [update(1000, 5037), move(1300), turn(1300), turn(1300, op=0x13), warp(1300), warp(1300, navs=0)]
        self.assertEqual(steps(plain, token=False, least=5), [])
        self.assertEqual(len([f for f in steps(plain) if 'bytes, not' in f]), 5)
        named = [update(1000, 5037), move(1300, 5337), turn(1300, 5337), warp(1300, 5337)]
        self.assertEqual(len([f for f in steps(named, token=False) if 'bytes, not' in f]), 3)

    def test_too_few_or_a_kind_missing_fails(self):
        log = [update(1000, 5037), move(1300, 5337)]
        self.assertEqual(steps(log, least=2), ['1 inputs judged, 2 needed'])
        self.assertEqual(steps(log, kinds=('move', 'warp')), ['no warp was judged'])
        free = [warp(900, 5)] + log
        self.assertEqual(steps(free, kinds=('move', 'warp')), ['no warp was judged'])
        self.assertTrue(fc.check_steps([], True)[0])
        self.assertTrue(fc.check_steps([], False)[0])

    def test_a_cut_line_is_not_judged(self):
        for bad in (move(1300, 5337)[:-3] + '\n', move(1300, 5337).split(' | ')[0] + '\n'):
            with self.assertRaises(fc.Unreadable):
                steps([update(1000, 5037), bad])


def clock(*rows):
    return [f'{1000 + i:10d} CLOCK: server-client {s} ms, change {c} ms, by {why}\n' for i, (s, c, why) in enumerate(rows)]


class Clock(unittest.TestCase):
    def check(self, rows, keeps, least=1):
        return fc.check_clock(['      1000 SDL_GPU: vulkan\n'] + clock(*rows), keeps, least)[0]

    def test_answers_only(self):
        rows = (-1284, -1284, 'answer'), (-1284, 0, 'left-out'), (-1280, 4, 'answer')
        self.assertEqual(len(self.check(((10, 10, 'answer'), (5, -5, 'left-out')), True)), 1)
        self.assertEqual(self.check(rows, True, 2), [])
        self.assertEqual(self.check(rows, False), ['late updates never moved the clock'])
        self.assertEqual(self.check(rows, True, 3), ['2 answers, 3 needed'])

    def test_updates(self):
        rows = (-1284, -1284, 'answer'), (-1336, -52, 'updates')
        self.assertEqual(self.check(rows, False), [])
        self.assertEqual(len(self.check(rows, True)), 1)
        still = (-1284, -1284, 'answer'), (-1284, 0, 'updates')
        self.assertEqual(len(self.check(still, True)), 1)
        self.assertEqual(self.check(still, False), ['late updates never moved the clock'])

    def test_a_change_without_a_line(self):
        self.assertEqual(len(self.check(((10, 10, 'answer'), (30, 5, 'answer')), True)), 1)
        self.assertEqual(len(self.check(((10, 10, 'answer'), (30, 20, 'left-out')), True)), 1)

    def test_the_first_line_starts_from_nothing(self):
        self.assertEqual(len(self.check(((500, 3, 'answer'),), True)), 1)

    def test_a_handoff_starts_anew(self):
        rows = (10, 10, 'answer'), (0, -10, 'handoff'), (0, 0, 'left-out'), (30, 30, 'answer')
        self.assertEqual(self.check(rows, True, 2), [])
        self.assertEqual(len(self.check(((10, 10, 'answer'), (30, 30, 'answer')), True)), 1)
        self.assertEqual(len(self.check(((10, 10, 'answer'), (4, -6, 'handoff')), True)), 1)

    def test_not_judged(self):
        with self.assertRaises(fc.Unreadable):
            fc.check_clock(['      1000 SDL_GPU: vulkan\n'], True)
        with self.assertRaises(fc.Unreadable):
            fc.check_clock(['      1000 CLOCK: server-client +5 ms\n'], True)


class Main(unittest.TestCase):
    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = fc.main(list(argv))
        return code, out.getvalue()

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as run:
            log = os.path.join(run, 'testserver.log')
            with open(log, 'w', encoding='utf-8') as f:
                f.writelines([update(1000, 5037), move(1300, 5337), move(1400, 5438)])
            code, out = self.run_main('steps', run, '--token', '--min', '1')
            self.assertEqual(code, 1)
            self.assertIn('names step 5438, +401 ms', out)
            self.assertTrue(out.splitlines()[-1].startswith('FAIL steps: judged of sent move=2/2'))
            self.assertEqual(self.run_main('steps', os.path.join(run, 'none.log'), '--token')[0], 2)
            with open(log, 'w', encoding='utf-8') as f:
                f.writelines([update(1000, 5037), update(1100, 5150), move(1300, 5337), move(1310, 5337)])
            for code, options in ((0, '--token --min 2 --kinds move'), (1, '--token'), (1, '--no-token --min 2'),
                                  (1, '--token --min 3'), (1, '--token --min 2 --kinds move,warp'),
                                  (1, '--token --min 2 --updates 1'), (1, '--token --min 2 --near 5')):
                self.assertEqual(self.run_main('steps', log, *options.split())[0], code, options)

    def test_the_clock_needs_both_runs(self):
        with tempfile.TemporaryDirectory() as run:
            paths = {}
            for name, rows in (('keeps', [(5, 5, 'answer')]), ('shifts', [(5, 5, 'answer'), (-50, -55, 'updates')]),
                               ('none', [])):
                paths[name] = os.path.join(run, name)
                with open(paths[name], 'w', encoding='utf-8') as f:
                    f.writelines(clock(*rows))
            for code, a, b in ((0, 'keeps', 'shifts'), (1, 'keeps', 'keeps'), (1, 'shifts', 'shifts'),
                               (1, 'shifts', 'keeps'), (2, 'none', 'shifts'), (2, 'keeps', 'none')):
                self.assertEqual(self.run_main('clock', paths[a], paths[b])[0], code, (a, b))
            self.assertEqual(self.run_main('clock', paths['keeps'], paths['shifts'], '--min', '2')[0], 1)


if __name__ == '__main__':
    unittest.main()
