"""The pilot steps by frame (docs/test-server.md section 12, phase 8): e2e.py's walk-to, face, hold, rdrag, pose,
pose-mark and expect-pose under the frame schedule (framesched.py), so a run that steers by the camera repeats.

e2e.py's Pilot steers on real time: it reads the proxy's camera file while the client runs and posts its input at
once, so where a decision lands depends on the host's pace. FramePilot runs the same loops in lock-step with the
client: the client is held at an even frame F (the hold: framesched.Schedule.manual), the camera file then holds F's
view (d3d8shot.c writes it at every even Present, before the hold), the loop decides from that pose, its input is
queued for frame F + 1 and the client let go to the next even frame it must see. Every duration is a count of
frames (60 a second, the virtual clock's), so the decisions are a function of the frames the client drew: two runs of
one client make the same ones, and another client meets the same rules.

The client's messages log (source 'msg', -ENABLE_MESSAGES) has no frame stamp: a hold-until on it reads it with the
client held, after a short settle (SETTLE seconds of real time, the client sends nothing meanwhile).
"""
import math
import re
import time

FPS = 60
TAG = 0x5043 << 16          # d3d8shot.c's IN_TAG (clientrun.TAG)
WM_MOUSEMOVE, WM_RBUTTONDOWN, WM_RBUTTONUP = 0x200, 0x204, 0x205
MK_RBUTTON = 2
SETTLE = 0.05


def frames(seconds):
    return max(1, int(round(seconds * FPS)))


def wrap(deg):
    return (deg + 180.0) % 360.0 - 180.0


def parse_camera(text):
    """(frame, the first view's 16 floats) of a camera file's text, or None."""
    m = re.match(r'frame (\d+) view 0 of \d+:(.*)', text.split('\n', 1)[0])
    if not m:
        return None
    v = m.group(2).split()
    if len(v) != 16:
        return None
    try:
        return int(m.group(1)), [float(t) for t in v]
    except ValueError:
        return None


def pose_of(frame, v, trail):
    """e2e.Pilot.pose's pose from a view matrix: the camera's place moved TRAIL along its heading."""
    r = (v[0:3], v[4:7], v[8:11])
    pos = [-(v[12] * r[i][0] + v[13] * r[i][1] + v[14] * r[i][2]) for i in range(3)]
    look = (-v[2], -v[6], -v[10])
    yaw = math.degrees(math.atan2(look[1], look[0]))
    return {'frame': frame, 'yaw': yaw, 'pitch': math.degrees(math.asin(max(-1.0, min(1.0, look[2])))),
            'x': pos[0] + trail * math.cos(math.radians(yaw)),
            'y': pos[1] + trail * math.sin(math.radians(yaw)), 'z': pos[2]}


class Client:
    """What FramePilot needs from a run: the schedule, the window, the camera file, a liveness check and the keys
    held. Tests give a fake."""

    def __init__(self, sched, hwnd, camera, tick, held, key_message):
        self.sched, self.hwnd, self.camera, self.tick, self.held = sched, hwnd, camera, tick, held
        self.key_message = key_message

    def read_camera(self):
        try:
            with open(self.camera) as f:
                return f.read()
        except OSError:
            return ''


class FramePilot:
    TRAIL = 6.4
    RATE = 0.43
    REACH = 560
    COAST = 4.5
    CX, CY = 640, 512
    STEP = 2                # frames between two looks (the camera file is written at every 2nd Present)
    STILL = 36              # frames without a move that make the avatar still (0.6 s)
    MIN_PULSE = 4           # frames: face's shortest turn pulse

    def __init__(self, client, note, walk_key=0x41):
        self.c, self.note, self.walk_key = client, note, walk_key
        self.f = None               # the frame the client is held at (even)
        self.pose = None            # its pose there

    # ---- the lock-step ----
    def start(self, within=60.0):
        """The client held at the first even frame at or after the schedule's limit; its pose. None or a failure."""
        s = self.c.sched
        f = max(s.limit, s.frame())
        return self._to(f + (f & 1), within)

    def _to(self, frame, within=60.0):
        """Lets the client draw up to FRAME (even) and waits for the camera file to show it there."""
        s = self.c.sched
        s.allow(frame)
        end = time.time() + within
        while True:
            fail = self.c.tick()
            if fail:
                return fail
            if s.frame() >= frame:
                got = parse_camera(self.c.read_camera())
                if got and got[0] == frame:
                    self.f, self.pose = frame, pose_of(got[0], got[1], self.TRAIL)
                    return None
                if got and got[0] > frame:
                    return f'the client passed frame {frame} (camera at {got[0]}): the hold did not hold it'
            if time.time() > end:
                return f'frame {frame}: no camera view of it in {within:.0f} s (client at {s.frame()})'
            time.sleep(0.002)

    def step(self, n=None):
        """The client let go n frames (STEP by default, even); its pose there."""
        n = n or self.STEP
        return self._to(self.f + n + (n & 1))

    def send(self, messages):
        """[(frames after the one before, msg, wParam, lParam)] queued from frame f + 1 (wParam tagged); the last
        message's frame."""
        frame, lines = self.f + 1, []
        for k, (gap, msg, wp, lp) in enumerate(messages):
            if k:
                frame += gap
            lines.append(f'm {frame} {self.c.hwnd:x} {msg:x} {(wp | TAG) & 0xFFFFFFFF:x} {lp & 0xFFFFFFFF:x}')
        self.c.sched.queue_lines(lines, frame)
        return frame

    def after(self, last):
        """Steps until the frame after LAST (an input's last frame) has been drawn: the input is in."""
        target = max(self.f + self.STEP, last + 1)
        return self._to(target + (target & 1))

    def say(self, p=None):
        p = p or self.pose
        return f'{p["x"]:.1f},{p["y"]:.1f} yaw {p["yaw"]:.1f} pitch {p["pitch"]:.1f}'

    # ---- input ----
    @staticmethod
    def _lp(x, y):
        return (int(y) << 16) | (int(x) & 0xFFFF)

    def rdown(self):
        lp = self._lp(self.CX, self.CY)
        return self.send([(0, WM_MOUSEMOVE, 0, lp), (2, WM_RBUTTONDOWN, MK_RBUTTON, lp)])

    def steer(self, dx, dy=0):
        x = self.CX + max(-self.REACH, min(self.REACH, dx))
        return self.send([(0, WM_MOUSEMOVE, MK_RBUTTON, self._lp(x, self.CY + dy))])

    def point(self, x, y):
        return self.send([(0, WM_MOUSEMOVE, MK_RBUTTON, self._lp(x, y))])

    def rup(self):
        lp = self._lp(self.CX, self.CY)
        return self.send([(0, WM_MOUSEMOVE, MK_RBUTTON, lp), (2, WM_RBUTTONUP, 0, lp)])

    def key(self, vk, down):
        msg, lp = self.c.key_message(vk, not down, self.c.held - {vk})
        return self.send([(0, msg, vk, lp)])

    # ---- the loops (e2e.Pilot's, in frames) ----
    def still(self, within=20.0):
        """Steps until the pose has not moved for STILL frames (or within seconds of frames)."""
        budget, since, last = frames(within), 0, self.pose
        used = 0
        while since < self.STILL and used < budget:
            fail = self.step()
            if fail:
                return fail
            used += self.STEP
            p = self.pose
            if abs(p['x'] - last['x']) + abs(p['y'] - last['y']) + abs(wrap(p['yaw'] - last['yaw'])) > 0.05:
                last, since = p, 0
            else:
                since += self.STEP
        return None

    def face(self, yaw, tol=2.0, within=15.0):
        budget = frames(within)
        start = self.f
        while True:
            fail = self.still(3.0)
            if fail:
                return fail
            err = wrap(yaw - self.pose['yaw'])
            if abs(err) < tol:
                return None
            if self.f - start > budget:
                return f'face {yaw:.1f}: at {self.say()} after {within:g} s'
            self.rdown()
            fail = self.after(self.f + 2)
            if fail:
                return fail
            # Pilot's pulse: the full offset for up to 0.16 s; under MIN_PULSE frames the offset shrinks instead
            # (a frame is the shortest pulse here: 4 degrees at the full offset)
            secs = min(0.16, abs(err) / (self.RATE * self.REACH))
            hold = max(self.MIN_PULSE, frames(secs))
            offset = min(self.REACH, abs(err) / (self.RATE * hold / FPS))
            last = self.steer(-math.copysign(offset, err))
            fail = self.after(last + hold)
            if fail:
                return fail
            fail = self.after(self.rup())
            if fail:
                return fail

    def walk_to(self, x, y, tol=2.0, within=30.0):
        budget = frames(within)
        start = self.f
        holding, pulses = False, 0
        moved_at, moved_from = self.f, None
        fail = self.still()
        try:
            while not fail:
                p = self.pose
                d = math.hypot(x - p['x'], y - p['y'])
                err = wrap(math.degrees(math.atan2(y - p['y'], x - p['x'])) - p['yaw'])
                if holding:
                    if d < self.COAST or (abs(err) > 60 and d < 16):
                        fail = self.after(self.rup())
                        holding = False
                        fail = fail or self.still(3.0)
                        continue
                    self.steer(-err * 8.0)
                    if moved_from is None or math.hypot(p['x'] - moved_from[0], p['y'] - moved_from[1]) > 0.5:
                        moved_at, moved_from = self.f, (p['x'], p['y'])
                    elif self.f - moved_at > frames(2.0):
                        return f'walk-to {x:g},{y:g}: not moving at {self.say()} (a wall? give a waypoint)'
                    fail = self.step()
                elif d < tol:
                    self.note(f'  at {self.say()} (frame {self.f})')
                    return None
                elif abs(err) > (8 if d > 6 else 20):
                    fail = self.face(p['yaw'] + err, 4.0, max(1.0, (budget - (self.f - start)) / FPS))
                elif d >= self.COAST + 2:
                    fail = self.after(self.rdown())
                    holding = True
                    moved_at, moved_from = self.f, None
                else:
                    pulses += 1
                    if pulses > 12:
                        return f'walk-to {x:g},{y:g}: {d:.1f} away at {self.say()} after 12 pulses'
                    n = frames(max(0.1, min(0.3, 0.1 + d / 40.0)))
                    for _ in range(0, n, 2):           # a key-down every 2 frames (Pilot: every 30 ms)
                        self.key(self.walk_key, True)
                        fail = fail or self.step()
                    fail = fail or self.after(self.key(self.walk_key, False))
                    fail = fail or self.still(3.0)
                if not fail and self.f - start > budget:
                    fail = f'walk-to {x:g},{y:g}: at {self.say()} after {within:g} s'
            return fail
        finally:
            if holding and self.f is not None:
                self.after(self.rup())

    def hold_for(self, vk, secs, sample):
        """vk down every 3 frames (Pilot's 50 ms auto-repeat: round(secs / 0.05) downs, the client sends a MOVE per
        down of the thrust keys) from frame f + 1, the pose sampled at every look until secs of frames are over, then
        up."""
        n = max(1, round(secs / 0.05))
        downs = []
        for k in range(n):
            msg, lp = self.c.key_message(vk, False, self.c.held - {vk})
            downs.append((3 if k else 0, msg, vk, lp))
        last = self.send(downs)
        end = max(last, self.f + frames(secs))
        try:
            while self.f < end:
                fail = self.step()
                if fail:
                    return fail
                sample(self.pose)
        finally:
            self.after(self.key(vk, False))
        return None

    def hold_until(self, vk, seen, within):
        """vk down every 2 frames until seen() (checked with the client held, after SETTLE), then up. A failure or
        None."""
        budget, start = frames(within), self.f
        try:
            while True:
                self.key(vk, True)
                fail = self.step()
                if fail:
                    return fail
                time.sleep(SETTLE)
                if seen():
                    self.note(f'  seen at frame {self.f}')
                    return None
                if self.f - start > budget:
                    return f'not seen in {within:g} s of frames'
        finally:
            self.after(self.key(vk, False))

    def rdrag(self, x, y, secs, sample):
        self.after(self.rdown())
        end = self.f + frames(secs)
        try:
            while self.f < end:
                self.point(x, y)
                fail = self.step()
                if fail:
                    return fail
                sample(self.pose)
        finally:
            self.after(self.rup())
        return None
