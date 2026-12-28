"""The live pilot's face(): it must also reach a heading when the client's frames are slow. The client here is a model:
it turns by whole frames, by the drag offset it sees at the frame, as the real one does. Left out: the walking while it
turns, the coasting after it and any dead zone of the drag. No game needed."""
import math
import random
import unittest
from unittest import mock

import e2e


class Clock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Model(e2e.Pilot):
    def __init__(self, clock, frame, yaw, seed, fast=1.0):
        self.clock, self.yaw, self.rnd, self.mean = clock, yaw, random.Random(seed), frame
        self.down, self.dx, self.at, self.pulses, self.offsets = False, 0.0, clock.t, 0, []
        self.next, self.frames, self.fast = clock.t + self.length(), 0, fast

    def length(self):
        return self.mean * self.rnd.uniform(0.7, 1.5)

    def run(self):
        while self.next <= self.clock.t:
            if self.down:
                self.yaw = e2e._wrap(self.yaw - self.dx * self.RATE * self.fast * (self.next - self.at))
            self.frames += 1
            self.at, self.next = self.next, self.next + self.length()

    def _mouse(self, msg, keys, x, y):
        self.run()
        self.dx = x - self.CX
        if msg == 0x204:
            self.down, self.pulses = True, self.pulses + 1
        elif msg == 0x205:
            self.down = False
        elif keys == 2 and self.dx:
            self.offsets.append(abs(self.dx))

    def still(self, within=20.0):
        self.clock.sleep(0.65)
        self.run()
        return {'yaw': self.yaw, 'pitch': 0.0, 'x': 0.0, 'y': 0.0, 'z': 0.0, 'frame': self.frames}

    def tick(self):
        return None


def turns(frame, tol, n=60, within=12.2, fast=1.0):
    """How many of N turns from random headings arrive, and the models."""
    done, models = 0, []
    for seed in range(n):
        clock = Clock()
        with mock.patch.object(e2e, 'time', clock):
            m = Model(clock, frame, random.Random(-seed - 1).uniform(-180, 180), seed, fast)
            fail = m.face(0.0, tol, within)
        done += fail is None
        models.append((m, fail))
    return done, models


class FaceTest(unittest.TestCase):
    def test_slow_frames(self):
        for frame, least in ((0.045, 60), (0.073, 59), (0.1, 54)):     # with the full offset only: 59, 53, 44
            with self.subTest(frame=frame):
                self.assertGreaterEqual(turns(frame, 4.0)[0], least)

    def test_the_heading_it_reports_is_inside_the_tolerance(self):
        for m, fail in turns(0.073, 4.0)[1]:
            self.assertEqual(fail is None, abs(m.yaw) < 4.0)

    def finer(self, models):
        return sum(set(m.offsets) - {m.REACH} != set() for m, _ in models)

    def test_normal_frames_keep_the_full_offset(self):
        """At a normal rate every turn is made as before, at walk-to's tolerance and at face's own (2)."""
        for tol, least, within in ((4.0, 60, 12.2), (2.0, 55, 15.0)):
            with self.subTest(tol=tol):
                done, models = turns(1 / 60, tol, within=within)
                self.assertGreaterEqual(done, least)
                self.assertEqual(self.finer(models), 0)

    def test_a_client_that_turns_too_fast_still_fails(self):
        """A wrong turn rate at normal frames is the client's fault: no finer turn may hide it."""
        for tol, within in ((4.0, 12.2), (2.0, 15.0)):
            for fast in (2.0, 3.0):
                with self.subTest(tol=tol, fast=fast):
                    done, models = turns(1 / 60, tol, within=within, fast=fast)
                    self.assertLess(done, 20)
                    self.assertEqual(self.finer(models), 0)

    def test_a_client_that_does_not_turn_still_fails(self):
        clock = Clock()
        with mock.patch.object(e2e, 'time', clock):
            m = Model(clock, 0.073, 90.0, 1)
            m._mouse = lambda *a: None
            self.assertIn('after 5 s', m.face(0.0, 4.0, 5.0))


class AimTest(unittest.TestCase):
    """aim(): the turn before a walk. The avatar turns about a point PIVOT ahead of the place pose() gives."""
    def after(self, p, turn):
        a, b = math.radians(p['yaw']), math.radians(p['yaw'] + turn)
        r = e2e.Pilot.PIVOT
        return {'x': p['x'] + r * (math.cos(a) - math.cos(b)), 'y': p['y'] + r * (math.sin(a) - math.sin(b)),
                'yaw': p['yaw'] + turn}

    def poses(self):
        rnd = random.Random(1)
        for _ in range(2000):
            yield ({'x': 0.0, 'y': 0.0, 'yaw': rnd.uniform(-180, 180)}, rnd.uniform(-25, 25), rnd.uniform(-25, 25))

    def ahead(self, p, x, y):
        """How far x, y lies ahead of the pose, and how far beside its heading."""
        a, dx, dy = math.radians(p['yaw']), x - p['x'], y - p['y']
        return dx * math.cos(a) + dy * math.sin(a), abs(dy * math.cos(a) - dx * math.sin(a))

    def test_one_turn_is_enough(self):
        pilot = e2e.Pilot.__new__(e2e.Pilot)
        for p, x, y in self.poses():
            on, beside = self.ahead(self.after(p, pilot.aim(p, x, y)), x, y)
            self.assertGreater(on, 0.0)
            self.assertLess(beside, 1.0)

    def test_the_turn_stays_once_it_is_made(self):
        pilot = e2e.Pilot.__new__(e2e.Pilot)
        for p, x, y in self.poses():
            self.assertAlmostEqual(pilot.aim(self.after(p, pilot.aim(p, x, y)), x, y), 0.0, places=6)

    def test_the_walk_of_the_failed_runs(self):
        """From 61.5,3.0 to 60,-1: the bearing from the place itself asks for a second large turn, the aim does not."""
        p = {'x': 61.53, 'y': 3.05, 'yaw': 1.28}
        bearing = lambda q: e2e._wrap(math.degrees(math.atan2(-1 - q['y'], 60 - q['x'])) - q['yaw'])
        self.assertGreater(abs(bearing(self.after(p, bearing(p)))), 20)
        pilot = e2e.Pilot.__new__(e2e.Pilot)
        self.assertLess(abs(bearing(self.after(p, pilot.aim(p, 60, -1)))), 1e-6)


class Walker(Model):
    """The model on its feet: it walks along its heading while the button is down near the middle or the walk key is
    held, and turns about a point PIVOT ahead of the place pose() gives. No coasting."""
    SPEED = 26.0        # units a second

    def __init__(self, clock, frame, x, y, yaw, seed):
        super().__init__(clock, frame, yaw, seed)
        a = math.radians(yaw)
        self.x, self.y = x + self.PIVOT * math.cos(a), y + self.PIVOT * math.sin(a)
        self.walks, self.faces = False, 0

    def run(self):
        while self.next <= self.clock.t:
            dt = self.next - self.at
            if self.walks or self.down and abs(self.dx) < 0.3 * 2 * self.CX:
                self.x += self.SPEED * dt * math.cos(math.radians(self.yaw))
                self.y += self.SPEED * dt * math.sin(math.radians(self.yaw))
            if self.down:
                self.yaw = e2e._wrap(self.yaw - self.dx * self.RATE * dt)
            self.frames += 1
            self.at, self.next = self.next, self.next + self.length()

    def pose(self, tries=50):
        self.run()
        a = math.radians(self.yaw)
        return {'x': self.x - self.PIVOT * math.cos(a), 'y': self.y - self.PIVOT * math.sin(a), 'z': 0.0,
                'yaw': self.yaw, 'pitch': 0.0, 'frame': self.frames}

    def still(self, within=20.0):
        self.clock.sleep(0.65)
        return self.pose()

    def key(self, vk, down):
        self.run()
        self.walks = down

    def note(self, text):
        pass

    def face(self, *a):
        self.faces += 1
        return super().face(*a)


class WalkTest(unittest.TestCase):
    def test_a_walk_turns_seldom(self):
        """The walk of the failed runs, 61.5,3.0 to 60,-1: with the bearing from the place itself 45 and 42 of 60
        arrive, with 6.4 and 5.6 turns a walk."""
        for frame, least, most in ((1 / 60, 57, 3.5), (0.05, 54, 3.5)):
            with self.subTest(frame=frame):
                done = faces = 0
                for seed in range(60):
                    clock = Clock()
                    with mock.patch.object(e2e, 'time', clock):
                        m = Walker(clock, frame, 61.53, 3.05, 1.28, seed)
                        done += m.walk_to(60.0, -1.0, 2.0, 30.0) is None
                    faces += m.faces
                self.assertGreaterEqual(done, least)
                self.assertLess(faces / 60, most)


if __name__ == '__main__':
    unittest.main()
