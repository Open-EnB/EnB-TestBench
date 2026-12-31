"""The live pilot's walk_to(): it must also reach a point when the client's frames are slow. The client here is a model of
the avatar's own rule (EnB-Next avatar.cpp): by whole frames, 75 units a second faster or slower each second up to 25, 2
radians a second of turn; it reads the input once a frame and shows its camera every second one. No game needed."""
import math
import random
import unittest
from unittest import mock

import e2e
from test_pilot_face import Clock


class Walker(e2e.Pilot):
    START = 0.15        # s from the first frame with the button down to the first step (the start of the walk's animation)
    EVERY = 2           # frames for each camera in the file (d3d8shot.c, Frame_Present; EnB-Next camera_channel.cpp)
    SHOWN = 0.5          # of a frame, until a frame's camera is in the file

    def __init__(self, clock, frame, x, y, yaw, seed, fast=1.0):
        self.fast = fast
        self.clock, self.rnd, self.mean = clock, random.Random(seed), frame
        self.px, self.py, self.heading, self.speed, self.since = x, y, yaw, 0.0, None      # the point it turns about
        self.button, self.vk, self.dx, self.inbox = False, False, 0.0, []
        self.short, self.held, self.notes, self.turns = [], set(), [], 0
        self.sent = []                  # every message: when, which, with what
        self.frames, self.at, self.next = 0, clock.t, clock.t + self.length()
        self.shown = self.drawn = self.look()

    def length(self):
        return self.mean * self.rnd.uniform(0.8, 1.25)

    def look(self):
        a = math.radians(self.heading)
        return {'yaw': self.heading, 'pitch': 0.0, 'x': self.px - self.PIVOT * math.cos(a),
                'y': self.py - self.PIVOT * math.sin(a), 'z': 0.0, 'frame': self.frames}

    def run(self):
        """The frames up to now; each takes the messages posted before it began."""
        while self.next <= self.clock.t:
            dt, began = self.next - self.at, self.at
            while self.inbox and self.inbox[0][0] <= began:
                _, name, value = self.inbox.pop(0)
                setattr(self, name, value)
            if self.button and self.dx:
                self.heading = e2e._wrap(self.heading - math.copysign(114.6 * min(1.0, abs(self.dx) / 320) * dt, self.dx))
            forward = self.vk or self.button and abs(self.dx) < self.IN_PLACE
            self.since = (began if self.since is None else self.since) if forward else None
            if forward and began - self.since >= self.START or not forward:
                self.speed = min(25.0 * self.fast, self.speed + 75 * dt) if forward else max(0.0, self.speed - 75 * dt)
                self.px += math.cos(math.radians(self.heading)) * self.speed * dt
                self.py += math.sin(math.radians(self.heading)) * self.speed * dt
            self.frames += 1
            if self.frames % self.EVERY == 0:
                self.shown, self.drawn = self.drawn, self.look()
            self.at, self.next = self.next, self.next + self.length()

    def _mouse(self, msg, keys, x, y):
        self.run()
        self.sent.append((self.clock.t, msg, keys, x, y))
        self.inbox.append((self.clock.t, 'dx', x - self.CX))
        if msg in (0x204, 0x205):
            self.inbox.append((self.clock.t, 'button', msg == 0x204))
            self.turns += msg == 0x204 and abs(x - self.CX) >= self.IN_PLACE

    def key(self, vk, down):
        self.run()
        self.sent.append((self.clock.t, vk, down))
        self.inbox.append((self.clock.t, 'vk', down))

    def pose(self, tries=50):
        self.run()
        late = self.frames % self.EVERY == 0 and self.clock.t < self.at + self.SHOWN * (self.next - self.at)
        return dict(self.shown if late else self.drawn)

    def tick(self):
        return None

    def note(self, text):
        self.notes.append(text)


class Short(Walker):
    """From the button's release on it stands LEFT units before (30, 0), and each short press brings it SHARE of the rest nearer."""

    def __init__(self, frame, share, left=5.0):
        self.left, self.share, self.released = left, share, False
        self.down, self.presses = None, []          # the start of the short press now down, the length of each one
        super().__init__(Clock(), frame, 0.0, 0.0, 0.0, 1)

    def run(self):
        super().run()
        if self.released:
            self.px, self.py, self.heading, self.speed = 30 - self.left + self.PIVOT, 0.0, 0.0, 0.0
            self.shown = self.drawn = self.look()

    def _mouse(self, msg, keys, x, y):
        super()._mouse(msg, keys, x, y)
        self.released = self.released or msg == 0x205

    def key(self, vk, down):
        super().key(vk, down)
        if down:
            self.down = self.clock.t if self.down is None else self.down
        else:
            self.presses.append(self.clock.t - self.down)
            self.down, self.left = None, self.left * (1 - self.share)

    def walk(self):
        with mock.patch.object(e2e, 'time', self.clock):
            return self.walk_to(30, 0)


LEGS = ((60, 3), (60, -1), (50, -5))        # _whole_route's three walks in the station


def walks(frame, n=60, legs=LEGS, fast=1.0):
    """N times the walks one after the other from random places of the room's entry: (routes that failed, seconds of each walk, the models)."""
    failed, took, models = 0, [], []
    for seed in range(n):
        clock, rnd = Clock(), random.Random(-seed - 1)
        with mock.patch.object(e2e, 'time', clock):
            w = Walker(clock, frame, rnd.uniform(0, 45), rnd.uniform(-15, 15), 0.0, seed, fast)
            for x, y in legs:
                began = clock.t
                fail = w.walk_to(x, y)
                took.append(clock.t - began)
                if fail:
                    failed += 1
                    break
        models.append(w)
    return failed, took, models


def before():
    """The steering before STRIDE and LATE: the walk is let go at COAST, whatever the frames."""
    return mock.patch.object(e2e.Pilot, 'LATE', 0.0)


class WalkTest(unittest.TestCase):
    def test_walks_arrive_at_slow_frames(self):
        """Routes of 100 that arrive, by the share of a frame until its camera is in the file. Measured: all at 1/60;
        at the slow frames 98 to 100 (0.3) and 88 to 93 (0.5). The others came near the point and ran out of the 30 s."""
        for shown, least in ((0.3, 95), (0.5, 85)):
            for frame in (0.047, 0.066, 0.082, 0.1):
                with self.subTest(shown=shown, frame=frame), mock.patch.object(Walker, 'SHOWN', shown):
                    self.assertGreaterEqual(100 - walks(frame, 100)[0], least)
        for shown in (0.3, 0.5, 0.9):
            with self.subTest(shown=shown), mock.patch.object(Walker, 'SHOWN', shown):
                self.assertEqual(walks(1 / 60, 100)[0], 0)

    def test_the_former_steering_failed_at_slow_frames_only(self):
        """The model shows what the real client did: it walked to and fro past the point until the 30 s were over."""
        with before():
            self.assertEqual(walks(1 / 60)[0], 0)
            for frame in (0.066, 0.082, 0.1):
                with self.subTest(frame=frame):
                    self.assertGreater(walks(frame)[0], 50)     # of 60

    def test_a_client_that_walks_much_too_fast_fails_at_slow_frames(self):
        """WALK bounds the help. At 1.15 times the speed it is no check: 2, 19 and 46 of 100 arrive at 66, 82 and 100 ms."""
        for fast, frames in ((1.5, (0.066, 0.082, 0.1)), (2.5, (0.066, 0.082, 0.1)), (1.3, (0.066, 0.082))):
            for frame in frames:
                with self.subTest(fast=fast, frame=frame):
                    self.assertEqual(100 - walks(frame, 100, fast=fast)[0], 0)
        self.assertLessEqual(100 - walks(0.1, 100, fast=1.3)[0], 5)     # 2; with WALK = 33 it is 14

    def test_twelve_short_presses_at_most(self):
        for frame in (1 / 60, 0.082):
            with self.subTest(frame=frame):
                w = Short(frame, 0.0)
                self.assertIn('after 12 pulses', w.walk())
                self.assertEqual(len(w.presses), 12)

    def test_a_short_press_gets_a_frame_longer_when_it_moved_too_little(self):
        w = Short(0.082, 0.0)
        w.walk()
        self.assertAlmostEqual((w.presses[-1] - w.presses[0]) / 11, 0.082, delta=0.01)
        w = Short(0.082, 0.45)              # less than half the rest: 5, 2.75, 1.5 units
        self.assertIsNone(w.walk())
        self.assertGreater(w.presses[1], w.presses[0])
        w = Short(0.082, 0.55)              # more than half: 5, 2.25, 1.0 units
        self.assertIsNone(w.walk())
        self.assertEqual(len(w.presses), 2)
        self.assertLess(w.presses[1], w.presses[0] - 0.03)
        w = Short(1 / 60, 0.0)              # normal frames: never
        w.walk()
        self.assertLess(max(w.presses) - min(w.presses), 0.001)

    def test_it_stands_inside_the_tolerance(self):
        """A walk that says it arrived; 58 of these 60 do."""
        arrived = 0
        for seed in range(60):
            clock = Clock()
            with mock.patch.object(e2e, 'time', clock):
                w = Walker(clock, 0.078, 0.0, 0.0, 0.0, seed)
                if w.walk_to(60, 3):
                    continue
                arrived += 1
                p = w.still()
            self.assertLess(math.hypot(p['x'] - 60, p['y'] - 3), 2.0)
        self.assertGreater(arrived, 55)

    def test_normal_frames_get_the_same_input(self):
        """At 60 frames a second and faster every message is the former one, at the same time."""
        for frame in (1 / 60, 1 / 200):
            with self.subTest(frame=frame):
                now = [w.sent for w in walks(frame)[2]]
                with before():
                    then = [w.sent for w in walks(frame)[2]]
                self.assertTrue(now == then, 'the input differs')        # assertEqual's text of these lists takes minutes

    def test_a_client_that_walks_too_fast_gets_no_help(self):
        """At normal frames its longer way in a frame is no slow frame's."""
        now = walks(1 / 60, fast=2.5)
        with before():
            then = walks(1 / 60, fast=2.5)
        self.assertTrue([w.sent for w in now[2]] == [w.sent for w in then[2]], 'the input differs')


if __name__ == '__main__':
    unittest.main()
