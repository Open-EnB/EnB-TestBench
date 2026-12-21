"""framesched.py and e2e's 'at' / 'after' steps, without a client."""
import mmap
import os
import struct
import tempfile
import unittest
from unittest import mock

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
        s.close()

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
        self.s.close()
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

    def test_a_click_until_then_a_shot_then_a_click_is_never_late(self):
        """sp_nexttarget 2026-12-16 (#39): a key until its line (every 1.5 s, the click at 2236), the line at once, a
        wait anchored at 2262, the shot at 2322 and a click-until at 2325, with the client already at 2325: allow(due
        - 1) had let it run to the frame before the next key, 2325. Leased, it runs 30 past what e2e saw."""
        self.s.waited(2176)
        self.s.input(0x1234, clientrun.plan_step('key', '69', True), 2236)
        due = 2236 + framesched.frames_of(1.5)
        for at in (2236, 2240, 2245):                       # the line comes at 2245: seen there
            self.client_at(at)
            self.s.lease_to(due - 1)
        self.assertEqual(self.limit(), 2275)
        self.s.waited(2236)                                 # the until's anchor: the key
        with self.s.waiting():                              # the wait-event, seen at 2262
            self.client_at(2262)
            self.s.release()
            self.s.waited(2262)
        self.s.shot('mob_targeted', self.s.due())
        self.assertEqual(self.s.end, 2322)
        self.client_at(2323)                                # the shot's reach(target + 1)
        self.assertFalse(self.s.late(self.s.due()))         # 2325, past the limit (2324): in time
        self.client_at(2240)
        self.s.lease_to(2400)
        self.assertLessEqual(self.limit(), 2400)

    def test_until_cap_then_the_next_click(self):
        """sp_combat with 10 clients on the host (#39): the key at 4711, its line read with the client 30 past a
        frame beyond 4740, the shot at 4771 and the next click at 4774 with the client at 4776. Capped first at the
        frame before the steps after a match, the client stops at 4770 until e2e has read the frames up to it."""
        self.s.waited(4645)
        self.s.input(0x1234, clientrun.plan_step('key', '78', True), 4708)
        last_click = self.s.end
        cap = framesched.until_cap(last_click, self.s.offset)
        self.assertEqual(cap, 4770)
        for at in (4711, 4730, 4745, 4760, 4770):            # e2e slow: each poll 15 frames on
            self.client_at(at)
            self.s.lease_to(min(last_click + 90 - 1, cap))
        self.assertEqual(self.limit(), 4770)
        self.s.waited(last_click)                           # the line read at last: the anchor is the click
        self.s.shot('hulk_targeted', self.s.due())
        self.assertEqual(self.s.end, 4771)
        self.client_at(4772)                                # the shot's reach(target + 1)
        self.assertFalse(self.s.late(self.s.due()))         # 4774, past the limit: in time

    def test_wait_cap(self):
        """sp_land_pld with 10 clients (#39): a wait-quiet whose quiet frame (3363) e2e read with the client far past
        it let the client run to 3427, past the key after the next shot (3426). Capped at the quiet frame so far."""
        with self.s.waiting():
            self.client_at(3340)
            self.s.release()
            self.assertEqual(self.limit(), 3370)
            self.s.wait_cap(3363)                           # drawn, quiet from 3363 unless a line comes
            for at in (3380, 3400, 3420):
                self.client_at(at)
                self.s.release()
            self.assertEqual(self.limit(), 3422)            # 3363 + 60 - 1: not 3450
            self.s.waited(3363)
        self.assertIsNone(self.s.cap)                       # cleared with the wait
        self.s.shot('planet_target', self.s.due())
        self.assertEqual(self.s.end, 3423)
        self.client_at(3422)
        self.assertFalse(self.s.late(self.s.due()))
        with self.s.waiting():
            self.s.wait_cap(None)                           # not drawn yet: the lease alone
            self.client_at(3500)
            self.s.release()
            self.assertEqual(self.limit(), 3530)

    def test_wait_cap_set_before_the_lease_moves(self):
        """The poll where the quiet frame turns drawn (#48's review): the cap must be set from that poll before the
        lease is given, or the limit (which only rises) passes quiet + OFFSET - 1 for good. e2e's wait-quiet polls
        with tick(lease=False), sets the cap, then leases (release(now)); a quiet frame already drawn caps the wait's first
        lease (wait_cap before enter_wait)."""
        with self.s.waiting():
            self.client_at(3340)
            self.s.release()                                # not drawn yet: the lease alone
            self.assertEqual(self.limit(), 3370)
            self.client_at(3400)                            # the transition poll: drawn, quiet at 3363
            self.s.wait_cap(3363)
            self.s.release()
            self.assertEqual(self.limit(), 3422)            # released first, it would have been 3430
            self.s.waited(3363)
        self.assertLess(self.limit(), self.s.due() + 3)     # the step after the next shot (3426) still ahead

        s = framesched.Schedule(self.dir.name, {})
        s.map[0:4] = struct.pack('<i', 3400)
        s.wait_cap(3363)                                    # drawn before the wait begins
        s.enter_wait()                                      # (#36: no lease at the entry, due() - 1 only)
        self.assertEqual(struct.unpack('<i', s.map[4:8])[0], 59)
        s.release(seen=3400)                                # the first check failed: its lease, capped
        self.assertEqual(struct.unpack('<i', s.map[4:8])[0], 3422)     # not 3430
        s.leave_wait()
        self.assertIsNone(s.cap)
        del s.map

    def test_lease_to_stops_at_its_frame(self):
        self.client_at(100)
        self.s.lease_to(110)
        self.assertEqual(self.limit(), 110)
        self.s.lease_to(500)
        self.assertEqual(self.limit(), 130)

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

    def test_two_schedules_made_at_once_are_apart(self):
        with mock.patch('time.monotonic_ns', return_value=1):       # both within one timer tick
            with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
                one, two = framesched.Schedule(a, {}), framesched.Schedule(b, {})
                self.addCleanup(one.map.close)
                self.addCleanup(two.map.close)
                self.assertNotEqual(one.name, two.name)
                one.map[0:4] = struct.pack('<i', 7)
                self.assertEqual((one.frame(), two.frame()), (7, 0))
                one.close()
                two.close()

    def test_off(self):
        s = framesched.Schedule(self.dir.name, {'ENB_E2E_HOLD': '0'})
        s.waited(100)
        with s.waiting():
            s.release()
        self.assertEqual(struct.unpack('<i', s.map[4:8])[0], 0)
        s.map[0:4] = struct.pack('<i', 159)
        self.assertTrue(s.late(160))
        s.close()
        del s.map


class FileBackedFrameMapTest(unittest.TestCase):
    """C-HLD-7 portable 8-byte file-backed D3D8SHOT_FRAMEMAP."""

    def test_file_backed_creates_zeroed_file_and_shares_words(self):
        with tempfile.TemporaryDirectory() as out:
            s = framesched.Schedule(out, {}, file_backed=True)
            try:
                path = s.env()['D3D8SHOT_FRAMEMAP']
                self.assertTrue(s.file_backed)
                self.assertIn(os.sep, path)
                self.assertEqual(path, os.path.abspath(os.path.join(out, 'framemap.bin')))
                self.assertEqual(os.path.getsize(path), 8)
                with open(path, 'rb') as f:
                    self.assertEqual(f.read(), b'\x00' * 8)
                self.assertEqual(s.frame(), 0)

                # Second independent mmap acting as the client process
                with open(path, 'r+b') as peer_file:
                    with mmap.mmap(peer_file.fileno(), 8, access=mmap.ACCESS_WRITE) as peer:
                        self.assertEqual(struct.unpack('<ii', peer[:8]), (0, 0))
                        # Client publishes W0 (frames presented)
                        peer[0:4] = struct.pack('<i', 42)
                        self.assertEqual(s.frame(), 42)
                        # Harness writes W1 (hold limit)
                        s.waited(100)
                        self.assertEqual(struct.unpack('<i', peer[4:8])[0], 159)
                        s.allow(250)
                        self.assertEqual(struct.unpack('<i', peer[4:8])[0], 250)
            finally:
                s.close()
            # Calling close() again is idempotent; handles are released so TemporaryDirectory cleanup succeeds on Windows
            s.close()

    def test_non_windows_defaults_to_file_backed(self):
        with tempfile.TemporaryDirectory() as out:
            with mock.patch.object(framesched.os, 'name', 'posix'):
                s = framesched.Schedule(out, {})
            try:
                self.assertTrue(s.file_backed)
                path = s.env()['D3D8SHOT_FRAMEMAP']
                self.assertIn(os.sep, path)
                self.assertTrue(os.path.isfile(path))
                self.assertEqual(os.path.getsize(path), 8)
            finally:
                s.close()

    @unittest.skipUnless(os.name == 'nt', 'Windows named pagefile-backed block')
    def test_windows_default_preserves_named_block(self):
        with tempfile.TemporaryDirectory() as out:
            s = framesched.Schedule(out, {})
            try:
                self.assertFalse(s.file_backed)
                self.assertIsNone(s.map_file)
                name = s.env()['D3D8SHOT_FRAMEMAP']
                self.assertNotIn(os.sep, name)
                self.assertNotIn('/', name)
                self.assertTrue(name.startswith('enb-frame-'))
                self.assertFalse(os.path.exists(os.path.join(out, 'framemap.bin')))
                with mmap.mmap(-1, 8, tagname=name) as peer:
                    peer[0:4] = struct.pack('<i', 17)
                    self.assertEqual(s.frame(), 17)
                    s.allow(99)
                    self.assertEqual(struct.unpack('<i', peer[4:8])[0], 99)
            finally:
                s.close()

    def test_file_backed_resets_stale_nonzero_file(self):
        with tempfile.TemporaryDirectory() as out:
            stale = os.path.join(out, 'framemap.bin')
            with open(stale, 'wb') as f:
                f.write(struct.pack('<ii', 777, 888) + b'extra')
            s = framesched.Schedule(out, {}, file_backed=True)
            try:
                self.assertEqual(os.path.getsize(stale), 8)
                self.assertEqual(s.frame(), 0)
                with open(stale, 'rb') as f:
                    self.assertEqual(f.read(), b'\x00' * 8)
            finally:
                s.close()


class SchedTest(unittest.TestCase):
    def test_main(self):
        main()


if __name__ == '__main__':
    main()
