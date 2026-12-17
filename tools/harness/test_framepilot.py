"""framepilot.py against a simulated avatar: the loops arrive, and two runs queue the same input at the same frames."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import framepilot  # noqa: E402

KEYDOWN, KEYUP = 0x100, 0x101


def key_message(vk, up, held):
    return (KEYUP if up else KEYDOWN), 1


class Sim:
    """A starbase avatar as e2e.Pilot measured the retail one: the right button held walks up to 26 units a second
    (about half a unit in the first 0.15 s: a lag of 0.5 s up) and turns at 0.43 degrees a second per pixel of offset
    from the middle; the walk key walks while a down came in the last 4 frames; let go, it coasts about 4.5 units (a
    lag of 0.17 s down). The schedule half: queued
    lines play at their frames, allow(F) runs the avatar to F, the camera file is written at every even frame."""
    SPEED = 26.0 / 60

    def __init__(self, x=0.0, y=0.0, yaw=0.0):
        self.x, self.y, self.yaw = x, y, yaw
        self.n, self.limit, self.queue, self.lines = 0, 0, [], []
        self.rb, self.cursor, self.key_at, self.v = False, (640, 512), -99, 0.0
        self.camera_text = ''
        self._camera()

    # schedule
    def frame(self):
        return self.n

    def allow(self, f):
        self.limit = max(self.limit, f)
        while self.n < self.limit:
            self.n += 1
            for line in [q for q in self.queue if int(q.split()[1]) == self.n]:
                self._message(line)
            self._move()
            if self.n % 2 == 0:
                self._camera()

    def queue_lines(self, lines, last):
        for line in lines:
            assert int(line.split()[1]) > self.n, f'{line}: late, the sim is at {self.n}'
        self.queue += lines
        self.lines += lines

    # the client
    def _message(self, line):
        _, _, _, msg, wp, lp = line.split()
        msg, lp = int(msg, 16), int(lp, 16)
        if msg == 0x200:
            self.cursor = (lp & 0xFFFF, lp >> 16)
        elif msg == 0x204:
            self.rb = True
        elif msg == 0x205:
            self.rb = False
        elif msg == KEYDOWN:
            self.key_at = self.n

    def _move(self):
        if self.rb:
            self.yaw += -(self.cursor[0] - 640) * 0.43 / 60
        walking = self.rb or self.n - self.key_at <= 4
        target = self.SPEED if walking else 0.0
        self.v += (target - self.v) / (60 * (0.5 if walking else 0.17))
        if self.v < 1e-3 and not walking:
            self.v = 0.0
        self.x += self.v * math.cos(math.radians(self.yaw))
        self.y += self.v * math.sin(math.radians(self.yaw))

    def _camera(self):
        c, s = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        pos = (self.x - framepilot.FramePilot.TRAIL * c, self.y - framepilot.FramePilot.TRAIL * s, 0.0)
        r = [[-s, 0, -c], [c, 0, -s], [0, 1, 0]]
        t = [-sum(r[i][j] * pos[i] for i in range(3)) for j in range(3)]
        v = [r[0][0], r[0][1], r[0][2], 0, r[1][0], r[1][1], r[1][2], 0, r[2][0], r[2][1], r[2][2], 0,
             t[0], t[1], t[2], 1]
        self.camera_text = f'frame {self.n} view 0 of 1: ' + ' '.join(f'{x:.5f}' for x in v) + '\n'


class FakeClient(framepilot.Client):
    def __init__(self, sim):
        super().__init__(sim, 0x1234, None, lambda: None, set(), key_message)
        self.sim = sim

    def read_camera(self):
        return self.sim.camera_text


def run_walk(points):
    sim = Sim(0.0, 0.0, 0.0)
    fp = framepilot.FramePilot(FakeClient(sim), lambda s: None)
    assert fp.start() is None
    results = [fp.walk_to(x, y, 2.0, 60.0) for x, y in points]
    return sim, fp, results


class FramePilotTest(unittest.TestCase):
    def test_pose_round_trip(self):
        sim = Sim(12.0, -7.0, 33.0)
        frame, v = framepilot.parse_camera(sim.camera_text)
        p = framepilot.pose_of(frame, v, framepilot.FramePilot.TRAIL)
        self.assertAlmostEqual(p['x'], 12.0, places=3)
        self.assertAlmostEqual(p['y'], -7.0, places=3)
        self.assertAlmostEqual(p['yaw'], 33.0, places=3)

    def test_walk_arrives(self):
        sim, fp, results = run_walk([(60, 3), (84, 0), (40, 40)])
        self.assertEqual(results, [None, None, None])
        self.assertLess(math.hypot(sim.x - 40, sim.y - 40), 2.0)
        self.assertEqual(fp.f % 2, 0)

    def test_same_input_every_run(self):
        a, _, _ = run_walk([(60, 3), (30, -20)])
        b, _, _ = run_walk([(60, 3), (30, -20)])
        self.assertEqual(a.lines, b.lines)
        self.assertGreater(len(a.lines), 10)

    def test_face(self):
        sim = Sim(0.0, 0.0, 0.0)
        fp = framepilot.FramePilot(FakeClient(sim), lambda s: None)
        self.assertIsNone(fp.start())
        self.assertIsNone(fp.face(-120.0, 3.0, 30.0))
        self.assertLess(abs(framepilot.wrap(sim.yaw + 120.0)), 3.0)

    def test_hold_for_counts_downs(self):
        sim = Sim()
        fp = framepilot.FramePilot(FakeClient(sim), lambda s: None)
        fp.start()
        poses = []
        self.assertIsNone(fp.hold_for(0x41, 1.5, poses.append))
        downs = [l for l in sim.lines if int(l.split()[3], 16) == KEYDOWN]
        ups = [l for l in sim.lines if int(l.split()[3], 16) == KEYUP]
        self.assertEqual(len(downs), 30)                # round(1.5 / 0.05), as Pilot.hold_for posts
        self.assertEqual(len(ups), 1)
        at = [int(l.split()[1]) for l in downs]
        self.assertEqual([b - a for a, b in zip(at, at[1:])], [3] * 29)     # a down every 3 frames
        self.assertTrue(poses)

    def test_hold_until(self):
        sim = Sim()
        fp = framepilot.FramePilot(FakeClient(sim), lambda s: None)
        fp.start()
        framepilot.SETTLE, keep = 0.0, framepilot.SETTLE
        try:
            self.assertIsNone(fp.hold_until(0x41, lambda: sim.x > 10, 10.0))
        finally:
            framepilot.SETTLE = keep
        self.assertGreater(sim.x, 10)


if __name__ == '__main__':
    unittest.main()
