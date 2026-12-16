"""Frame-scheduled input and shots for e2e.py (docs/test-plan.md section 11, phase 4).

Off (the default) unless the clock layer is on (D3D8SHOT_CLOCK=virtual or virtual-fast) or ENB_E2E_FRAMES=1;
ENB_E2E_FRAMES=0 turns it off under the layer too. When on, e2e does not post input or shot triggers itself: it
appends them to a queue file with the frame each belongs to, and the d3d8shot proxy releases them at the Present
before that frame (d3d8shot.c D3D8SHOT_QUEUE).

Frames are numbered as the shots are. The target of a step:
    max(anchor + OFFSET, the last scheduled frame + GAP)
where the anchor is the frame at which the newest wait was satisfied:
  - on a proxy line: the frame it was logged in (the proxy's stamps file), the same in every run that reaches it
    at the same frame;
  - wait-quiet: the first frame with no line of the source for SECONDS * 60 frames (and, for the proxy, a
    draws-stable line since the last input): computed from the stamps, not from when e2e sees it;
  - on any other source (antprox.out, messages.log, ...), whose lines carry no frame: the next multiple of
    QUANTUM frames above the frame at which e2e saw it. The same in two runs unless they straddle a multiple:
    the server's side is the network gate's work (phase 3).
OFFSET (ENB_E2E_FRAME_OFFSET, 60) must cover e2e's lag in seeing a wait; a step whose target has passed when it
is queued is reported late (and the proxy logs 'schedule: LATE').

The hold (ENB_E2E_HOLD=0 turns it off): the shared frame map's second word is the last frame the client may
present (d3d8shot.c Schedule_Hold). It starts at OFFSET and, after each poll of e2e's sources, rises to the frame
the client had presented when the poll BEFORE started, plus OFFSET: every line of a frame up to that one had been
read by then, so a line seen for the first time now is of a later frame, and the step scheduled from it (its anchor
+ OFFSET or more) lies past the limit until e2e has queued it. Without it a client that outruns e2e (CPU contention:
several clients at once, 2026-12-16) takes the step at a later frame, a different one in every run.
"""
import math
import mmap
import os
import struct
import time

FPS = 60
GAP = 3             # frames between two steps with no wait between them (clientrun's 0.05 s between messages)
LEAD = 15           # a click-until queues its next click this many frames before it is due
EXCLUDED = ('gadgets', 'mark', 'trigger')   # 'frame N: <word>' lines e2e's own requests cause at any frame


def wanted(env):
    v = env.get('ENB_E2E_FRAMES')
    if v in ('0', '1'):
        return v == '1'
    return env.get('D3D8SHOT_CLOCK') in ('virtual', 'virtual-fast')


def frames_of(seconds):
    return int(math.ceil(seconds * FPS - 1e-9))


class Schedule:
    def __init__(self, out, env=os.environ):
        self.offset = int(env.get('ENB_E2E_FRAME_OFFSET') or 60)
        self.quantum = int(env.get('ENB_E2E_FRAME_Q') or 60)
        self.queue = os.path.join(out, 'input.queue')
        self.stamps = os.path.join(out, 'd3d8shot_stamps.log')
        self.name = f'enb-frame-{os.getpid()}-{time.monotonic_ns()}'
        self.map = mmap.mmap(-1, 8, tagname=self.name)
        open(self.queue, 'w').close()
        self.holding = env.get('ENB_E2E_HOLD', '1') != '0'
        self.limit = 0
        if self.holding:
            self.hold(self.offset)
        self.anchor = 0             # the newest satisfied wait's frame
        self.end = 0                # the last scheduled frame
        self.first = None           # the first input frame since e2e reset it (a result's frame_input)
        self.exact = False          # the next step's target is the anchor itself (wait-since)

    def env(self):
        return {'D3D8SHOT_QUEUE': self.queue, 'D3D8SHOT_STAMPS': self.stamps, 'D3D8SHOT_FRAMEMAP': self.name}

    def frame(self):
        """The frames the client has presented."""
        return struct.unpack('<i', self.map[:4])[0]

    def hold(self, limit):
        """The client presents no frame past limit until it is raised (never lowered)."""
        if limit > self.limit:
            self.limit = limit
            self.map[4:8] = struct.pack('<i', limit)

    def polled(self, frame):
        """Every line of the frames up to frame has been read and acted on: the client may go OFFSET further."""
        self.hold(frame + self.offset)

    def release(self):
        """No hold any more (the session's end)."""
        self.limit = 1 << 30
        self.map[4:8] = struct.pack('<i', 0)

    def external(self):
        return (self.frame() // self.quantum + 1) * self.quantum

    def waited(self, frame):
        """A wait satisfied at this frame."""
        self.anchor = max(self.anchor, frame)
        self.exact = False

    def due(self, at=None):
        """The next step's target frame. at: the scenario's own frame."""
        if at is not None:
            return at
        if self.exact:
            return max(self.anchor, self.end + 1)
        return max(self.anchor + self.offset, self.end + GAP)

    def late(self, target):
        return target <= self.frame() + 1

    def _write(self, lines):
        with open(self.queue, 'ab') as f:           # one write: the proxy reads complete lines only
            f.write(''.join(l + '\n' for l in lines).encode('ascii'))

    def input(self, hwnd, messages, target):
        """messages: [(seconds after the one before, message, wParam, lParam)] as clientrun.post_step sends them;
        queued from frame target on, a pause becoming frames. Returns the last message's frame."""
        frame, lines = target, []
        for k, (pause, msg, wp, lp) in enumerate(messages):
            if k and pause > 0:
                frame += max(1, round(pause * FPS))
            lines.append(f'm {frame} {hwnd:x} {msg:x} {wp & 0xFFFFFFFF:x} {lp & 0xFFFFFFFF:x}')
        if lines:
            self._write(lines)
            self.end = max(self.end, frame)
            if self.first is None:
                self.first = target
        self.exact = False
        return frame

    def shot(self, name, target):
        self._write([f's {target} {name}'])
        self.end = max(self.end, target)
        self.exact = False

    def quiet_frame(self, frames, n):
        """The first frame at or after the anchor with no line of the source (frames: their stamps) in the n frames
        before it, and at least n after the last scheduled input."""
        start = self.end
        at = max(self.anchor, start + n)
        for f in sorted(x for x in frames if x > start):
            if f >= at:
                break
            at = max(self.anchor, f + n)
        return at
