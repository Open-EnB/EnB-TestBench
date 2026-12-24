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

The hold (2026-12-16, builder jitter; ENB_E2E_HOLD=0 turns it off): OFFSET and GAP were not always enough. After a
shot e2e has GAP frames (50 real ms) to queue the next step, after an expect-ink less than reading the shot takes, and
the step went out a frame or more late in some runs (the default set's 1-frame jitter: pda_pages' key y, browser_manual's
key `, play1_windows' tabs). So e2e also writes the last frame the client may draw into the frame map's second word
(d3d8shot.c Hold_Wait: the client waits at the Present before a frame past it):
  - outside a wait: due() - 1, the frame before the earliest the next step can target. The client stops there until
    e2e has queued that step; a lookup's gadget probe is answered there (at a frame the schedule fixes);
  - inside a wait (waiting(): an event, a quiet spell, a click-until's line, a pilot's live input) also the client's
    frame + LEASE (30) at each poll: the client runs while e2e looks, at most LEASE frames past what e2e has seen, so
    a wait seen late still leaves the next target (anchor + OFFSET, OFFSET > 2 * LEASE) ahead of the client. Once
    the wait is satisfied (waited()) the lease is over: the limit is due() - 1 alone until the wait is left. Before
    (2026-12-16, #36's loaded host) waited() took the lease again, from the frame the client had run on to while e2e
    decided (the old limit): with quiet at 509 the client was held at 542, the new limit 572 let it pass the next
    click's 569, and the step went out LATE (2 of 8 runs with 16 CPU burners beside 10 clients);
  - allow(F): reach() lets it draw up to F (a frame the step itself waits for);
  - wait_cap(A): a wait that knows the earliest frame it can be satisfied at caps its lease at A + OFFSET - 1;
  - lease_to(F): a click-until waiting for its line, the client's frame + LEASE but at most F: first until_cap (the
    frame before the steps after a match, held there SETTLE seconds while e2e reads on), then the frame before its
    next click (EnB-TestBench #39: allow(F) at once let the client run past the steps after the match).
The limit only rises. Held, the client's virtual clock stands (nothing the client reads moves); only real time passes.
"""
import contextlib
import itertools
import math
import mmap
import os
import struct
import time

FPS = 60
GAP = 3             # frames between two steps with no wait between them (clientrun's 0.05 s between messages)
LEAD = 15           # a click-until queues its next click this many frames before it is due (without the hold)
LEASE = 30          # the hold: frames the client may run past the frame e2e last saw, while e2e waits
SETTLE = 0.25       # seconds e2e reads on with the client held at a click-until's cap (until_cap) before going on
EXCLUDED = ('gadgets', 'mark', 'trigger')   # 'frame N: <word>' lines e2e's own requests cause at any frame
_serial = itertools.count()     # in the frame map's name: monotonic_ns() alone repeats within a timer tick


def wanted(env):
    v = env.get('ENB_E2E_FRAMES')
    if v in ('0', '1'):
        return v == '1'
    return env.get('D3D8SHOT_CLOCK') in ('virtual', 'virtual-fast')


def frames_of(seconds):
    return int(math.ceil(seconds * FPS - 1e-9))


def frame_at_ms(frame, t_ms, target_ms):
    """Under the virtual clock: the first frame whose virtual time is at least target_ms, from a frame the clock
    is known at (frame FRAME presented, the clock at t_ms whole ms then: a detnet_gate.txt row). Each later Present
    moves the clock to the next 60 Hz boundary (detclock.c), so frame FRAME + k is at the k-th boundary after
    FRAME's own: floor((t_ms * 60 + 59) / 1000), the +59 for the ms t_ms was truncated to. At least FRAME + 1."""
    base = (int(t_ms) * FPS + FPS - 1) // 1000              # the boundary frame FRAME's Present moved the clock to
    k = int(math.ceil(target_ms * FPS / 1000.0 - 1e-9)) - base
    return frame + max(1, k)


def until_cap(click, offset):
    """A click-until's first stop: the frame before the steps after a match go (their anchor is the click: click +
    OFFSET). Held there until e2e has read the frames up to it, the client cannot be past those steps when its line
    turns up late in e2e's reading (EnB-TestBench #39, under load)."""
    return click + offset - 1


class Schedule:
    def __init__(self, out, env=os.environ, file_backed=False):
        self.offset = int(env.get('ENB_E2E_FRAME_OFFSET') or 60)
        self.quantum = int(env.get('ENB_E2E_FRAME_Q') or 60)
        self.queue = os.path.join(out, 'input.queue')
        self.stamps = os.path.join(out, 'd3d8shot_stamps.log')
        self.file_backed = bool(file_backed) or os.name != 'nt'
        self.map_file = None
        if self.file_backed:
            # C-HLD-7 portable binding: 8-byte file mapped shared, D3D8SHOT_FRAMEMAP is its path (with separator)
            self.name = os.path.abspath(os.path.join(out, 'framemap.bin'))
            self.map_file = open(self.name, 'w+b')
            try:
                self.map_file.write(b'\x00' * 8)
                self.map_file.flush()
                self.map = mmap.mmap(self.map_file.fileno(), 8, access=mmap.ACCESS_WRITE)
            except BaseException:
                self.map_file.close()
                raise
        else:
            self.name = f'enb-frame-{os.getpid()}-{time.monotonic_ns()}-{next(_serial)}'
            self.map = mmap.mmap(-1, 8, tagname=self.name)    # the frames presented; the hold's limit (0: none)
        # one handle for the session: an open and close per write made Defender scan the queue each time
        self.queue_file = open(self.queue, 'wb', buffering=0)
        self.hold = env.get('ENB_E2E_HOLD') != '0'
        self.lease = int(env.get('ENB_E2E_LEASE') or LEASE)
        self.limit = 0              # the last frame the client may draw (written to the map); 0 until the first step
        self.waits = 0              # waiting() depth
        self.anchor = 0             # the newest satisfied wait's frame
        self.end = 0                # the last scheduled frame
        self.first = None           # the first input frame since e2e reset it (a result's frame_input)
        self.exact = False          # the next step's target is the anchor itself (wait-since)
        self.locked = False         # manual(): the limit moves only by allow() (framepilot.py's lock-step)
        self.cap = None             # a wait's own bound on the lease (wait_cap), None: the lease alone
        self.settled = False        # the wait being polled is satisfied (waited()): no lease until it is left

    def env(self):
        return {'D3D8SHOT_QUEUE': self.queue, 'D3D8SHOT_STAMPS': self.stamps, 'D3D8SHOT_FRAMEMAP': self.name}

    def frame(self):
        """The frames the client has presented."""
        return struct.unpack('<i', self.map[:4])[0]

    def external(self):
        return (self.frame() // self.quantum + 1) * self.quantum

    def waited(self, frame, exact=False):
        """A wait satisfied at this frame. exact: the next step's target is the anchor itself (wait-since)."""
        self.anchor = max(self.anchor, frame)
        self.exact = exact
        self.settled = True
        self.release()

    def _limit(self, frame):
        if self.hold and frame > self.limit:
            self.limit = frame
            self.map[4:8] = struct.pack('<i', frame)

    def release(self, seen=None, lease=True):
        """The hold's limit for the schedule as it stands: due() - 1, and inside a wait the client's frame + lease.
        seen: the frame a wait's check was made against (read before its poll, so every line up to it was read): the
        lease runs from there, not from where the client got to meanwhile, and a wait leases only after its check
        failed. From the live frame and before the check, a slow e2e (a loaded host) leased from the frame the client
        was held at (541, quiet at 509 read with the client at 520: limit 571, the next click's 569 LATE)."""
        if not self.hold or self.locked:
            return
        lim = self.due() - 1
        if self.waits and not self.settled and lease:
            ahead = (self.frame() if seen is None else seen) + self.lease
            if self.cap is not None:        # wait_cap: never past the step after the wait's earliest frame
                ahead = min(ahead, self.cap)
            lim = max(lim, ahead)
        self._limit(lim)

    def wait_cap(self, anchor):
        """A wait that already knows the earliest frame it can be satisfied at (wait-quiet's quiet frame so far): the
        lease stops at the frame before the next step's target from there, anchor + OFFSET - 1, so the client cannot
        be past that step when e2e decides late (its lines read late under load: sp_land_pld's key after a shot,
        EnB-TestBench #39). None: the lease alone. Cleared when the wait ends."""
        self.cap = None if anchor is None else anchor + self.offset - 1

    def allow(self, frame):
        """Let the client draw up to FRAME (a step waits for it)."""
        self._limit(frame)

    def lease_to(self, frame):
        """A click-until waiting for its line: the client runs LEASE frames past the frame e2e has seen, as in a wait,
        but not past FRAME (the frame before its next click). Allowing FRAME at once let it run there however early
        the line came; the limit only rises, so the steps after the match were late (EnB-TestBench #39)."""
        self._limit(min(frame, self.frame() + self.lease))

    def enter_wait(self):
        """A wait for something the client has yet to do starts: the client runs while e2e polls (release() each
        poll). Paired with leave_wait()."""
        self.waits += 1
        self.settled = False
        self.release(lease=False)       # the wait's first check comes before any lease

    def leave_wait(self):
        self.waits -= 1
        if not self.waits:
            self.cap = None
            self.settled = False
        self.release()

    @contextlib.contextmanager
    def manual(self):
        """The limit moves only by allow() meanwhile: framepilot.py holds the client frame by frame (a step that steers
        by the camera). Afterwards the schedule's own limit again."""
        self.locked = True
        try:
            yield
        finally:
            self.locked = False
            self.release()

    def queue_lines(self, lines, last):
        """Queue lines ('m FRAME HWND MSG WPARAM LPARAM') already made, LAST their last frame (framepilot.py)."""
        if lines:
            self._write(lines)
            self.end = max(self.end, last)
            if self.first is None:
                self.first = int(lines[0].split()[1])
        self.exact = False
        self.release()

    @contextlib.contextmanager
    def waiting(self):
        self.enter_wait()
        try:
            yield
        finally:
            self.leave_wait()

    def due(self, at=None):
        """The next step's target frame. at: the scenario's own frame."""
        if at is not None:
            return at
        if self.exact:
            return max(self.anchor, self.end + 1)
        return max(self.anchor + self.offset, self.end + GAP)

    def late(self, target):
        """The client has passed the Present that posts TARGET's input. Held, it waits at limit's Present until e2e
        raises it: a target past the limit is in time whatever the frame map says."""
        if self.hold and target > self.limit:
            return False
        return target <= self.frame() + 1

    def append(self, lines):
        """Queue lines outside the schedule (livequeue.py: a client on the real clock)."""
        self._write(lines)

    def _write(self, lines):
        # one write (unbuffered): the proxy reads complete lines only
        self.queue_file.write(''.join(l + '\n' for l in lines).encode('ascii'))

    def close(self):
        self.queue_file.close()
        if self.map is not None:
            self.map.close()
        if self.map_file is not None:
            self.map_file.close()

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
        self.release()
        return frame

    def shot(self, name, target):
        self._write([f's {target} {name}'])
        self.end = max(self.end, target)
        self.exact = False
        self.release()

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
