"""framesched.py and e2e's 'at' / 'after' steps, without a client."""
import os
import struct
import tempfile
import unittest

import clientrun
import e2e
import framesched


def check(name, got, want):
    if got != want:
        raise SystemExit(f'FAIL {name}: {got!r}, expected {want!r}')


def main():
    check('wanted off', framesched.wanted({}), False)
    check('wanted census', framesched.wanted({'D3D8SHOT_CLOCK': 'census'}), False)
    check('wanted virtual', framesched.wanted({'D3D8SHOT_CLOCK': 'virtual'}), True)
    check('forced off', framesched.wanted({'D3D8SHOT_CLOCK': 'virtual', 'ENB_E2E_FRAMES': '0'}), False)

    # wait-since by the virtual clock (a detnet_gate.txt row: frame 19660 presented, the clock at 332566 ms, its
    # Present at 332566.667; play1, 2026-12-16): 52 s after t=332566 is frame 22780 (384566.667 ms)
    check('since: 52 s', framesched.frame_at_ms(19660, 332566, 332566 + 52000), 22780)
    check('since: a row mid-frame', framesched.frame_at_ms(20532, 347100, 332566 + 52000), 22780)
    check('since: on a boundary', framesched.frame_at_ms(10, 1000, 2000), 70)
    check('since: already past', framesched.frame_at_ms(500, 9000, 100), 501)

    with tempfile.TemporaryDirectory() as out:
        s = framesched.Schedule(out, {})
        s.waited(100)
        check('after a wait', s.due(), 160)
        last = s.input(0x1234, clientrun.plan_step('click', '10 20', True), s.due())
        check('a click: move, 3 frames, down, 3 frames, up', last, 166)
        check('the next step with no wait between', s.due(), 169)
        s.waited(300)
        s.exact = True
        check('wait-since: the anchor itself', s.due(), 300)
        s.shot('a', 360)
        with open(s.queue) as f:
            lines = f.read().split('\n')
        check('queue', [l.split()[:2] for l in lines if l], [['m', '160'], ['m', '163'], ['m', '166'], ['s', '360']])
        check('the tag and point', lines[1].split()[4:], ['50430001', '14000a'])

        s.end, s.anchor = 100, 0
        check('quiet: no lines', s.quiet_frame([], 30), 130)
        check('quiet: lines then a gap', s.quiet_frame([101, 110, 139, 170], 30), 169)
        check('quiet: no gap before the last', s.quiet_frame([101, 129, 150, 179], 30), 209)
        check('quiet: the order of the stamps does not matter', s.quiet_frame([139, 101, 170, 110], 30), 169)
        s.anchor = 500
        check('quiet: never before the anchor', s.quiet_frame([101], 30), 500)
        check('quiet: a line just before the anchor', s.quiet_frame([490], 30), 520)
        del s.map

    sc = e2e.parse('at 500 click 1,2\nafter 30 shot x\nafter 5 proxy "a b" key tab\nwait-quiet proxy 1\n')
    check('at', sc['steps'][0]['frame'], {'kind': 'at', 'n': 500})
    check('after', sc['steps'][1]['frame'], {'kind': 'after', 'n': 30})
    check('after a line', (sc['steps'][2]['frame']['source'], sc['steps'][2]['frame']['pattern'].pattern,
                           sc['steps'][2]['op']), ('proxy', 'a b', 'key'))
    for bad in ('at x click 1,2', 'at 5 wait-quiet proxy 1', 'after 5'):
        try:
            e2e.parse(bad + '\n')
        except e2e.ScenarioError:
            continue
        raise SystemExit(f'FAIL: {bad!r} parsed')
    print('framesched: ok')


class HoldTest(unittest.TestCase):
    """The hold (framesched.py): the limit the client may draw up to, as e2e's steps move it."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = framesched.Schedule(self.dir.name, {})

    def tearDown(self):
        del self.s.map
        self.dir.cleanup()

    def client_at(self, frame):
        self.s.map[0:4] = struct.pack('<i', frame)

    def limit(self):
        return struct.unpack('<i', self.s.map[4:8])[0]

    def test_no_limit_before_the_first_step(self):
        self.assertEqual(self.limit(), 0)

    def test_outside_a_wait_the_frame_before_the_next_target(self):
        self.s.waited(100)
        self.assertEqual(self.limit(), 159)                 # due() 160
        self.s.input(0x1234, clientrun.plan_step('click', '10 20', True), self.s.due())
        self.assertEqual(self.limit(), 168)                 # the click ends at 166, the next step at 169
        self.s.shot('a', self.s.due())
        self.assertEqual(self.limit(), 171)

    def test_a_shot_then_a_key_is_never_late(self):
        """pda_pages 2026-12-16: shot at 2422, key at 2425 queued with the client at 2424 (LATE, one frame on)."""
        self.s.waited(2362)
        self.s.shot('pda_character', 2422)
        self.client_at(2424)                                # held there: the limit is 2424
        self.assertEqual(self.limit(), 2424)
        self.assertFalse(self.s.late(self.s.due()))         # 2425 > the limit: posted at the held Present
        self.assertTrue(self.s.late(2424))                  # within the limit and passed: late

    def test_inside_a_wait_the_client_runs_a_lease_past_what_e2e_saw(self):
        self.s.waited(100)
        with self.s.waiting():
            self.client_at(150)
            self.s.release()
            self.assertEqual(self.limit(), 180)
            self.client_at(175)
            self.s.release()
            self.assertEqual(self.limit(), 205)
            self.s.waited(190)                              # seen at 190: the client is at most at 205
        self.assertGreater(self.s.due(), self.limit())       # the next target (250) ahead of the client
        self.assertEqual(self.limit(), 249)

    def test_no_lease_once_the_wait_is_satisfied(self):
        """sb_talk under a loaded host (2026-12-16, #36): quiet at 509 decided with the client at 511; e2e slow, the
        client ran on to the limit 542 before waited(); the lease from there (572) let it pass the click's 569"""
        self.s.waited(330)
        with self.s.waiting():
            self.client_at(511)
            self.s.release()
            self.assertEqual(self.limit(), 541)
            self.client_at(541)                             # held at the limit while e2e decides
            self.s.waited(509)
            self.assertEqual(self.limit(), 568)             # due() - 1, not 541 + 30
            self.s.release()                                # a poll after it, still inside the wait
            self.assertEqual(self.limit(), 568)
        self.assertFalse(self.s.late(self.s.due()))
        with self.s.waiting():                              # the next wait leases again
            self.client_at(568)
            self.s.release()
            self.assertEqual(self.limit(), 598)

    def test_the_lease_runs_from_the_frame_checked(self):
        """load-b (2026-12-16): quiet at 509 read with the client at 520, the client then held at 541 (the lease of
        511) while e2e polled; leasing from the live frame gave 571, past the click's 569. A wait checks first and
        leases from the frame it read before its poll"""
        self.s.waited(330)
        self.s.enter_wait()
        self.assertEqual(self.limit(), 389)                 # no lease at the wait's entry: due() - 1 only
        self.client_at(511)
        self.s.release(seen=511)                            # not quiet yet
        self.assertEqual(self.limit(), 541)
        self.client_at(541)                                 # held there while e2e polls
        self.s.waited(509)                                  # the check (read up to 520) found it: no lease first
        self.assertEqual(self.limit(), 568)
        self.s.leave_wait()
        self.assertFalse(self.s.late(self.s.due()))
        self.s.enter_wait()
        self.client_at(568)
        self.s.release(seen=560)
        self.assertEqual(self.limit(), 590)                 # from the frame checked, not the live 568

    def test_the_limit_never_falls(self):
        with self.s.waiting():
            self.client_at(500)
            self.s.release()
        self.assertEqual(self.limit(), 530)
        self.s.waited(10)
        self.assertEqual(self.limit(), 530)

    def test_wait_since_targets_the_anchor_itself(self):
        self.s.end = 50
        self.s.waited(300, exact=True)
        self.assertEqual(self.s.due(), 300)
        self.assertEqual(self.limit(), 299)

    def test_allow(self):
        self.s.waited(100)
        self.s.allow(162)
        self.assertEqual(self.limit(), 162)

    def test_off(self):
        s = framesched.Schedule(self.dir.name, {'ENB_E2E_HOLD': '0'})
        s.waited(100)
        with s.waiting():
            s.release()
        self.assertEqual(struct.unpack('<i', s.map[4:8])[0], 0)
        s.map[0:4] = struct.pack('<i', 159)
        self.assertTrue(s.late(160))
        del s.map


class SchedTest(unittest.TestCase):
    def test_main(self):
        main()


if __name__ == '__main__':
    main()
