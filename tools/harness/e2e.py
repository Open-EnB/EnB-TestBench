r"""End-to-end scenarios for client builds (D237): an input script plus log-event assertions.

    python tools/harness/e2e.py run [NAME...] [--instance ID] [--exe PATH] [--messages] [--keep] [--separate]
    python tools/harness/e2e.py run --retail [NAME...] --instance ID    the same scenarios against the retail client
    python tools/harness/e2e.py --live --db-snapshot run sb_...    live, the character's rows put back afterwards
    python tools/harness/e2e.py compare OURS RETAIL    two runs (folder, folders joined by ',', or a run --manifest
                                                       FILE): per scenario verdicts, packets and shots, SAME / DIFF
    python tools/harness/e2e.py retail [NAME...] [--exe PATH] [--instance BASE] [--retail-run MANIFEST] [--detail]
                                                       ours and retail at once, then compare: one line a scenario
    python tools/harness/e2e.py --binding native --audio --audio-observer run NAME...   an experiment (tools/harness/README.md,
                                                       "Passive mode"): the passive mss32log proxy beside a native client,
                                                       its log audio-observer.jsonl; audiolog.py observer compares it
    python tools/harness/e2e.py --testserver SCN --front antprox[:EXE] run NAME...
                                                       an experiment (RS56, front.py): antprox in front of the test server
    python tools/harness/e2e.py list                       the scenarios, in order, with their expected-fail notes
    python tools/harness/e2e.py check [NAME...]            parse only (no client)
    python tools/harness/e2e.py gadgets RUN_DIR... [--exe PATH | --retail]   gadgets.txt against the lookups a run
                                                       made (its gadgets_*.txt; test-plan C7)

Each scenario is tools/harness/e2e/NAME.scn. A run is ONE client session for all its scenarios: the test server
(--testserver SCENARIO, default `replay`: the recorded playback; antprox for --live) starts the client
(tools/harness/clientrun.py's instance code, tools/testserver/run.py; ours is the tree's one client build,
build/programs/client/client.exe, unless --exe), the first scenario's steps run from
its `include`s (the login), and every later scenario runs only its own steps in the same world; a scenario leaves
the world as it found it (it closes what it opens). After a scenario that fails, the client is stopped and the
rest run in a fresh session (a crash or a window left open must not fail the others); so do they after an XFAIL,
whose stand-in left the world changed. The run stops, the rest
printed FAIL 'not run', when a second crash is at the same place as an earlier one (the same exception code,
address and first return addresses: repeating it tells nothing new), or when two sessions in a row fail before
their first scenario's own steps (the login). --separate gives every
scenario its own client, as before 2026-11-14. Exit 0 only if every scenario passes (an `expected-fail` scenario
that fails as expected counts as passed and is printed XFAIL; one that passes is printed XPASS and fails the
run, so the note gets removed). One line per scenario on stdout; everything else in .work/e2e/<HHMMSS>-<NAME or
'session'>/ (e2e.log, events.log, testserver.log (antprox.out with --live), d3d8shot.log, a copy of stubs.log, result-NAME.json, shots). The
instance is removed at the end (clientrun.py clean) unless --keep.

The format (one step a line, '#' comments, shell-style quoting):
    name: TEXT / expected-fail: REASON / timeout: SECONDS     headers (before the steps)
    tutorial: fresh               header: the instance's tutorial.dat removed before the client starts, so the
                                  first-run tutorial voice lines play (character creation, UI-01)
    frames: F,F,...               header: shots at these frames, draw-logged (D3D8SHOT_FRAMES, unless the environment
                                  sets it): every run of the scenario takes the same ones
    creator-avatar: SLOT DECAL NAME   header: a Character and Starship Creator file for character select's empty
                                  slot SLOT (avatarfile.py: NAME, the ship's decal DECAL) before the client starts, in
                                  the run's own Creator folder (D3D8SHOT_CREATOR_DIR; UI-01: a Creator character)
    expect-crash: PATTERN         header: the client is to crash (a known crash, ui_chardecal_secret's B-42): the
                                  always-on CRASH check passes the scenario at the first CRASH: line matching PATTERN,
                                  wherever it comes (the steps after it are not run), and fails it on any other CRASH:
                                  line or when the steps end with no crash
    db-sql: STATEMENT             header (repeatable; --live --db-snapshot only): one SQL statement on net7_user
                                  after the snapshot's dump, so its restore undoes it (UI-01: a ship's decal)
    include NAME                  NAME.scn's steps here (its headers are not taken)
    wait-event SOURCE PATTERN [within S]   wait until a line of SOURCE matches the regex PATTERN (default 60 s)
    expect-event SOURCE PATTERN [within S] the same; reads as an assertion (default 15 s)
    wait-quiet SOURCE S [within T]  wait until SOURCE has had no new line for S seconds, counted from the later of
                                  its last line and the last input step (default T 30 s): "the loading this step
                                  started is over" where the client logs no "ready" line (the proxy's file opens);
                                  proxy: also the proxy's draws-stable line after the input (README, 'The
                                  draws-stable event'), so a window that opens no file is waited for until drawn
    expect-no SOURCE PATTERN      from here to the scenario's end no line of SOURCE may match (checked continuously)
    expect-no CRASH               short for: expect-no any '^CRASH:' (the d3d8shot proxy's first-chance CRASH: line in
                                  d3d8shot.log, or an older stand-in exe's in stubs.log; every scenario has it from
                                  the start)
    click gadget NAME | click X,Y   rclick ... | move ...    mouse at a gadget of e2e/gadgets.txt or client pixels
                                  (test-plan C7: an entry with '@KEY' is looked up in the running client through the
                                  proxy, uilookup.py; its table point is kept while it lies in the gadget's box, else
                                  the lookup's point; the table's point when the lookup finds nothing)
    click gadget @KEY             a gadget by the client's own names only (uilookup.py: WINDOW/MODEL, WINDOW/TIP,
                                  WINDOW/CLASS), no gadgets.txt entry
                                  ENB_E2E_GADGETS=check: every gadget click first asks which gadget a click at the
                                  entry's point goes to (e2e.log 'gadget-check NAME X,Y: @KEY' and its box)
    gadgets [STEP]                the check: every gadget the input reaches now, probed on a STEP-pixel grid (default
                                  8), and each gadgets.txt entry against it (e2e.log: its key's box, or the gadget
                                  under its point); the answer stays in the run folder as gadgets_*.txt
    down X,Y / up X,Y             the left button pressed at a point / moved there held and let go: a drag (the
                                  client's item windows move an item on the button-up, e.g. into a terminal's slot)
    click X,Y until SOURCE PATTERN [redo K] [every S] [within T]   the click (or key KEYS) again every S seconds (default 0.5)
                                  until the line is seen (default T 60 s): for input the client ignores until it is
                                  ready. redo K: each repeat first posts the K input steps before this one again
                                  (select a slot, then Enter: both are ignored while the screen's opening plays)
    key KEYS                      a key: a VK (decimal or 0x hex), a name (enter, esc, tab, space, backspace, up,
                                  f1..f24, num0..num9, ` and control_keys.ini's other punctuation) or a letter; or a
                                  chord, KEY+KEY...: shift+i, ctrl+i, alt+f1 (each key down in order, up in reverse)
    keydown KEYS / keyup KEYS     those keys only pressed / only let go: held across the steps between (keydown
                                  shift, key i, keyup shift); a scenario lets go of every key it holds (checked
                                  when it is parsed; one that fails between is let go at its end)
                                  The modifiers go as a keyboard sends them (test-plan C6): Shift's, Ctrl's, Alt's
                                  own key-down first, and Alt without Ctrl as WM_SYSKEYDOWN / WM_SYSKEYUP with
                                  lParam's bit 29; the client reads them back through GetKeyState / GetAsyncKeyState
                                  (0x4307A0, 0x430CA0, 0x4314C0), which the proxy answers from the keys it passed on;
                                  d3d8shot.log: 'input: replayed key 0x49 +shift'. A lone Alt and Alt+Space are
                                  refused (the window menu's keyboard mode, the system menu: D69)
    text STRING                   characters
    stand-in PATTERN              the goal is not met while stubs.log shows PATTERN from here on (a stand-in's first
                                  call): checked at the end, so the other steps still run; with `expected-fail` the
                                  scenario is XFAIL, and XPASS once the stand-in is retired
    stray click X,Y|gadget NAME / stray key KEYS the same input UNtagged, as a person's would be (the tag's
                                  self-test: the proxy must drop it and log 'NOT REPLAYED')
    alive S [presenting]          S seconds pass with the client running and no expect-no line matched. presenting:
                                  the client also keeps presenting frames (the frame map's count): none for 5 s, or
                                  none after the S seconds, fails 'client stopped presenting at frame N'; a client
                                  that exits fails with its exit code
    wait-exit [code N] [within S] the client process exits (default 30 s): passes when it has; fails when it still runs
                                  at S, and at any expect-no or CRASH line until then (the standing watches stay on
                                  up to the exit and are read once more after it). The scenario's last step (a
                                  parse error otherwise): the client is gone, so the session ends there and the next
                                  scenario starts a fresh one. Not a crash: a CRASH: line fails it, and so does an
                                  NTSTATUS exit code (0xC0000000 and above) unless the scenario says expect-crash;
                                  `code N` requires exactly that exit code (an unknown one fails). When the server
                                  has ended too, it must have ended by its own quit (exit code 0), else it fails.
                                  The exit code is in e2e.log (a step for a scenario that ends with the client's quit,
                                  as a lost global connection DURING PLAY does; AUTH-02's drop probes at the login
                                  do not end so: retail's client stays up, #119)
    wait-since SOURCE PATTERN S   until S seconds after the newest SOURCE line matching PATTERN in this scenario (a
                                  wait-event's match counts): a shot at a fixed point of a playback, which antreplay
                                  plays at the recorded pace from the sector's LOGIN, whatever the client's load
                                  took; fails when the step starts more than SINCE_LATE past that point
    walk-to X,Y [tol T] [within S]  a starbase: the avatar walks to X,Y (the room's floor plane, units of the
                                  client's camera) in a closed loop on the camera the proxy reports each frame
                                  (D3D8SHOT_CAMERAMAP): turn towards the point (right button drag), hold the walk key,
                                  correct on the way, stop within T (default 2); fails when the avatar does not
                                  move for 2 s (a wall: give a waypoint) or after S (default 30 s)
    face YAW [tol D] [within S]   turn until the camera looks along YAW degrees (default tolerance 2): what a
                                  click on something in the room needs before it (the click is a screen point)
    hold KEY until SOURCE PATTERN [within S]  the key held down until the line is seen (walk on through a door
                                  until the room changes)
    hold KEY for S                the key held down S seconds (flight: thrust, the arrow keys' turn and tilt)
    rdrag X,Y for S               the right button pressed at the window's middle, the pointer held at X,Y for S
                                  seconds, let go back at the middle (flight: the ship's nose follows the pointer)
    pose-mark                     the pose now (camera at rest, at most 3 s) is what expect-pose measures from
    expect-pose KIND MIN          since the pose-mark, the pose went MIN in the KIND direction: forward / back
                                  (units along the marked heading), left / right (yaw degrees), up / down (pitch
                                  degrees), moved (units, any direction); the best of the poses sampled during the
                                  hold / rdrag steps since the mark and the pose now, so a chase camera's lag or an
                                  auto-level after the input does not hide it
    pose                          the avatar's place and heading, written to e2e.log (for writing walk-to steps)
    shot NAME                     the client's own back buffer at the next Present (d3d8shot's D3D8SHOT_TRIGGER)
    db-avatars NAME               --live: the rows (every net7_user avatar table) of each character the test account
                                  has now and did not have when the session started, written to db-NAME.sql in the
                                  run folder (what the server stored from the client's creation request: the look,
                                  the ship); fails when there is none
SOURCE: antprox (antprox.out: antprox, the replay server and the client's stderr), stubs (stubs.log), msg
(messages.log; needs --messages or a 'messages: on' header), proxy (d3d8shot.log without its tick column: the
proxy's log of the client's file opens, CreateFileA, and of the input it passed on; `files` is the same source),
audio (audio.jsonl, needs --audio: each named sound's open / start / stop / end / close as 'start m28 FILE';
Miles opens its streams itself, so the proxy's log has no line for them), any. wait-event / expect-event look at the lines since the last input step (or the start), so an event the step
causes is not missed however fast it comes.
    at N STEP                     STEP (an input step or shot) at frame N, numbered as the shots are
    after N [SOURCE PATTERN] STEP STEP N frames after the last step or wait, or after the newest SOURCE line matching
                                  PATTERN (waited for up to 60 s)

--det (test-plan section 11): a deterministic run in one flag: D3D8SHOT_CLOCK=virtual, the draw log, and the switches
that are addresses in the exe (barriers, no-advance wait, rebase), derived from the exe about to start by
detswitches.py, as for every run under the virtual clock; a variable already set wins.

Frames (framesched.py, test-plan section 11): under D3D8SHOT_CLOCK=virtual (or ENB_E2E_FRAMES=1) input and shots are
not posted when the wait ends but queued for a frame: OFFSET (60) frames after the frame the newest wait was
satisfied at, computed from the proxy's frame stamps, so the same scenario gives the same frames whenever the client
reaches the same state at the same frame. wait-quiet, alive, wait-since and click ... until count frames, not
seconds. The pilot steps (walk-to, face, hold, rdrag, pose) stay live. Off, at / after are ignored.

The exe carries no test code. The d3d8shot proxy (tools/harness/d3d8shot.c, copied beside the instance's exe)
gives the client a virtual cursor and keyboard (D3D8SHOT_INPUT=1), our build and the retail client alike. Input
is posted with the harness's tag (IN_TAG in wParam's high word) and the proxy runs with D3D8SHOT_INPUT_TAG=1:
untagged input, a person's click or keystroke in the test window, is dropped and logged 'input: NOT REPLAYED';
the result line counts such lines.

--retail (D190, D248): the scenarios drive a COPY of the retail client (clientrun.py's Inst(retail=True): the copy
in the instance folder, never the install), through the same proxy and the same tagged input; the terms box's
"I Agree" is clicked for it. No client writes stubs.log now (the one client build has no stand-in; older stand-in exes did), so
a step on the `stubs` source is skipped on retail (noted in e2e.log) and never seen on ours. A crash on either shows
as the d3d8shot proxy's first-chance `CRASH:` line in d3d8shot.log (source `proxy`; a fault the client handles
itself shows too) and 'the client exited'. `compare` then reads two runs' events.log (ours, retail's) and prints, per scenario, the
packets the client sent (antprox.out's 'received NAME' lines between the scenario's marks) where the two differ:
the retail run is the expected result.

--read-only (T4; readonly.py): the read-only install run, for a client that honours the per-user roots
(clientrun.USER_ROOT_KINDS: next-transitional, next-transitional-x64) under --testserver only; refused for retail and client-exact, which
write in place by design (C-PRC-8). The instance's Data junctions lead to a copy of the shared data of its own
(CLIENT_DATA_ROOT\\rodata\\NAME\\Data, synced before the launch; the shared CLIENT_DATA_ROOT\\Data is never denied).
After the harness's last write into the instance (prepare, the proxy, the Mss32.dll swap, the exe DLL overlay, the
mutex rename) and just before the client starts, the instance's release\\ and Data\\ and the copy are denied to the
user's writes (readonly.apply: an inherited deny ACE, journalled first), release\\authlogin.log kept writable (C-PRC-8's
one third-party write). Session.close lifts the deny as soon as the client is dead, before the harness's own cleanup;
main lifts again on any way out (readonly.guard: an error, Ctrl-C, Ctrl-Break), and the next prepare of the instance
or `readonly.py lift` lifts what a crash left. Then RUN\\readonly.json and an e2e.log line, 'read-only: PASS' only
when: the install's snapshot (every file's size, time and SHA-256 under release\\, Data\\ through the junctions, and
the run's ENB_CREATOR_DIR) is the same before and after but for authlogin.log; outfiles (C4) records no instance-leak
FINDING and no removal; no 'write: ... = failed' event; no probe line of a write open into those folders; no
access-denied line in the client's stderr or the DLL's logs\\enb_vfs*.log. A FAIL makes e2e's exit code 1.

stubs.log's 'STUB first call: gen NAME' lines are summarised per scenario: every generated stand-in hit while
it ran, and those hit during its own steps that the session's login had not hit (the queue's score input,
P-M2-6). At each scenario's first own step the harness writes a marker through the proxy ('mark NAME' in the
trigger file -> the exe's exported Stub_Log_Mark, stubs/stub_log.cpp): the stand-ins' first-call flags start
over, so a stand-in an earlier scenario of the session hit is listed again for this one. A build without the
export still runs; its later scenarios then list only what no earlier one hit ('no stand-in marker' in e2e.log).
"""
import argparse
import contextlib
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

import audiolog
import camchan
import detswitches
import framepilot
import framesched
import front
import livequeue
import loadevents
import tail
import userroots
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCN = os.path.join(HERE, 'e2e')
# the session root: --out DIR, else ENB_E2E_OUT, else .work/e2e (baseline.py capture points it into the store's
# .staging); every session folder is named STAMP-NAME, STAMP the local time as %Y%m%d-%H%M%S
OUT = os.environ.get('ENB_E2E_OUT') or os.path.join(ROOT, '.work', 'e2e')
STAMP = '%Y%m%d-%H%M%S'
DEFAULT_TESTSERVER = 'replay'   # the scenario a run with no server named gets (antprox 1.3.0 has no /REPLAY: RS55)
ORDER = ['world_entry', 'starmap', 'options', 'pda_pages', 'cargo', 'chat']
# Scenarios that must run after everything else (one that leaves the world changed where no following scenario may
# use it: it then costs no extra client start). None today.
LAST = []
# The G3 scenarios (test-plan AUTH-01, AUTH-04, WB-01, WB-02) run only when named: tools/harness/README.md, "The G3 scenarios".
# The formation scenarios too: each plays a conversation of its own (baseline.det_server_of). sb_jobs_reply_*: hand-made
# replies, for EnB-Next's clients.
NAMED_ONLY = ('ts_auth_', 'ts_lkey_', 'ts_panels_', 'form_', 'gate_', 'sb_jobs_reply_')
# the same for one scenario by its whole name
NAMED_ONLY_EXACT = ('sb_manufacture_visible',)
STANDIN_HIT = 'stand-in hit:'
SOURCES = ('antprox', 'stubs', 'msg', 'proxy', 'files', 'audio', 'any')
ACTIONS = ('click', 'rclick', 'move', 'down', 'up', 'key', 'keydown', 'keyup', 'text', 'stray')
# the steps that give the client input (a stray one is dropped by the proxy): a result's tick_input is the first one's
INPUT_OPS = tuple(op for op in ACTIONS if op != 'stray') + ('walk-to', 'face', 'hold', 'rdrag')
# the pilot steps in lock-step with the client under the frame schedule (framepilot.py); 0: posted live as before
FRAME_PILOT = os.environ.get('ENB_E2E_FRAMEPILOT', '1') != '0'
WALK_KEY = 0x41         # 'A': the starbase's walk key (the user's recording of 2026-11-15)


def _wrap(deg):
    return (deg + 180.0) % 360.0 - 180.0


def _key_lparam(vk, up=False):
    import clientrun
    return clientrun.key_lparam(vk, up)


class CameraTrack:
    """--camera-track: a thread that reads the proxy's camera channel (D3D8SHOT_CAMERAMAP, published every 2nd Present;
    camchan.py) every 20 ms and appends each new frame's view matrices (its first 4 distinct ones) to camera-track.txt
    as 'TICK T FRAME N' and N times 16 floats (TICK the host's GetTickCount, the clock of d3d8shot.log's file
    opens and audio.jsonl; T seconds since the session's events.log start): the camera's path through a whole
    session, for comparing two clients' camera moves (a landing, a gate jump) where one shot per event only
    samples them. In a starbase the first view is the room camera; in space the first is an orthographic one
    (its projection is the draw log's first) and the second the ship camera. Frames between two reads are lost
    (the channel keeps only the newest), so the track is about every 2nd to 4th frame."""
    EVERY = 0.02

    def __init__(self, camera, path, t0):
        import ctypes
        import threading
        self.tick = ctypes.windll.kernel32.GetTickCount
        self.camera, self.t0, self.last = camera, t0, None
        self.out = open(path, 'w', encoding='utf-8', newline='\n')
        self.stop_ev = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop_ev.wait(self.EVERY):
            ms = [re.match(r'frame (\d+) view \d+ of \d+:(.*)', line) for line in self.camera.read().splitlines()]
            ms = [m for m in ms if m and len(m.group(2).split()) == 16]
            if not ms or ms[0].group(1) == self.last:
                continue
            self.last = ms[0].group(1)
            self.out.write(f'{self.tick() & 0xFFFFFFFF} {time.time() - self.t0:.3f} {self.last} {len(ms)}'
                           + ''.join(m.group(2) for m in ms) + '\n')

    def stop(self):
        self.stop_ev.set()
        self.thread.join(2)
        self.out.close()


class Pilot:
    """The avatar's pose in a starbase from the proxy's camera channel (d3d8shot.c D3D8SHOT_CAMERAMAP: the frame's first
    view matrix is the room's camera, which trails the avatar), and the closed loops that steer by it. Measured on
    the retail client 2026-11-15, in the open hangar: the walk key 'A' and a held right button both walk about
    26 units a second along the camera's heading (0.15 s to start, about 4.5 units of coast after); the right
    button also steers, by the pointer's offset from the window's middle: at TURN from FULL on, less in proportion
    nearer to the middle (71 pulses on the virtual clock, 2026-12-29; the client's 2 radians a second). With the
    pointer in the outer fifth of the width on either side (384 pixels from the middle) it turns in place."""
    TRAIL = 6.4         # the camera's distance behind the avatar (two camera places at one avatar place)
    TURN = 114.6        # degrees a second, the fastest
    FULL = 320          # pixels from the window's middle at which it turns that fast (a quarter of the width)
    LONGEST = 1.0       # s, one press of face() at most: then it looks again
    SHORT = 0.16        # s, the same with the pointer so near the middle that the button walks too
    IN_PLACE = 384      # pixels from the window's middle from which the button only turns (0.3 of the width)
    LAZY = 0.8          # of TURN: a client that turns slower in every press fails (measured: 0.99-1.01 in 54 presses)
    REACH = 560         # the largest offset used (pixels from the window's middle)
    PIVOT = 4.6         # the avatar turns about a point this far ahead of the place pose() gives (169 turns in place: 4.55-4.64)
    COAST = 4.5         # units the avatar still walks after the button or key is let go
    STRIDE = 0.85       # units it walks in a frame at 30 frames a second: COAST holds up to there
    WALK = 26.0         # units a second it walks: a longer way in a frame's time is the client's fault, not a slow frame's
    LATE = 2.0          # frames it still walks on when frames are slower, until the client acts on the release: one for the
                        # camera (in the file every 2nd frame), one for the message (taken by the next frame); of 1, 1.5,
                        # 2 and 2.5 the least with which over 85 of 100 of test_pilot_walk.py's routes arrive at 47 to 100 ms
    CX, CY = 640, 512
    REPEAT = 0.05       # hold VK for S: a key-down every 50 ms

    def __init__(self, hwnd, camera, tick, note, held=None, send=None, short=None):
        import clientrun
        self.send = send or clientrun._poster(hwnd)
        self.hwnd, self.camera, self.tick, self.note = hwnd, camera, tick, note
        self.held = set() if held is None else held     # the session's keys held down (keydown steps)
        self.short = [] if short is None else short     # the session's last presses that turned too little (lazy)

    def _post(self, msg, w, l):
        self.send(msg, w | (0x5043 << 16), l)

    def _mouse(self, msg, w, x, y):
        self._post(msg, w, (int(y) << 16) | (int(x) & 0xFFFF))

    def pose(self, tries=50):
        """{'x', 'y', 'z', 'yaw', 'pitch', 'frame'} of the avatar (x, y: the camera's place moved TRAIL along its
        heading), or None when the proxy published no camera."""
        for _ in range(tries):
            try:
                m = re.match(r'frame (\d+) view 0 of \d+:(.*)', self.camera.read().split('\n', 1)[0])
                v = [float(t) for t in m.group(2).split()]
                if len(v) == 16:
                    break
            except (AttributeError, ValueError):
                pass
            time.sleep(0.02)
        else:
            return None
        r = (v[0:3], v[4:7], v[8:11])
        pos = [-(v[12] * r[i][0] + v[13] * r[i][1] + v[14] * r[i][2]) for i in range(3)]
        look = (-v[2], -v[6], -v[10])
        yaw = math.degrees(math.atan2(look[1], look[0]))
        return {'frame': int(m.group(1)), 'yaw': yaw, 'pitch': math.degrees(math.asin(max(-1.0, min(1.0, look[2])))),
                'x': pos[0] + self.TRAIL * math.cos(math.radians(yaw)),
                'y': pos[1] + self.TRAIL * math.sin(math.radians(yaw)), 'z': pos[2]}

    def say(self, p):
        return f'{p["x"]:.1f},{p["y"]:.1f} yaw {p["yaw"]:.1f} pitch {p["pitch"]:.1f}'

    def still(self, within=20.0):
        """Waits until the camera has not moved for 0.6 s (a room's entry move is over: the client ignores the
        turn drag during it); the pose, or None without a camera."""
        end = time.time() + within
        last, since = None, time.time()
        while True:
            p = self.pose()
            if p is None:
                return None
            if last is None or abs(p['x'] - last['x']) + abs(p['y'] - last['y']) + abs(_wrap(p['yaw'] - last['yaw'])) > 0.05:
                last, since = p, time.time()
            if time.time() - since > 0.6 or time.time() > end or self.tick():
                return p
            time.sleep(0.05)

    def _rdown(self):
        self._mouse(0x200, 0, self.CX, self.CY)
        time.sleep(0.03)
        self._mouse(0x204, 2, self.CX, self.CY)

    def _steer(self, dx):
        self._mouse(0x200, 2, self.CX + max(-self.REACH, min(self.REACH, dx)), self.CY)

    def _rup(self):
        self._mouse(0x200, 2, self.CX, self.CY)
        time.sleep(0.03)
        self._mouse(0x205, 0, self.CX, self.CY)

    def turn_rate(self, dx):
        """Degrees a second the client turns with the pointer DX pixels from the middle."""
        return self.TURN * min(1.0, abs(dx) / self.FULL)

    def face(self, yaw, tol=2.0, within=15.0):
        """Turns to yaw in place, in right-button presses at the full offset, each as long as the turn needs (LONGEST at
        most). The client turns by whole frames, so with slow frames the shortest press can turn further than the
        tolerance is wide and the heading only jumps over the goal: from the third overshoot on, the speed is what two
        frames need for the rest, and the button then walks too, so those presses are short (SHORT). Only when the frames
        counted here are that slow (never under 33 ms): a client that turns too fast at normal frames must go on failing.
        So must one that turns too slowly, which long presses would hide (lazy)."""
        end = time.time() + within
        last, over, first = 0.0, 0, None
        press = None
        while True:
            p = self.still(3.0)
            if p is None:
                return 'no camera from the proxy (run_reference.py build)'
            first = first or (time.time(), p['frame'])
            err = _wrap(yaw - p['yaw'])
            frames = p['frame'] - first[1]
            frame = (time.time() - first[0]) / frames if frames > 0 else 0.0
            slow = frame > max(tol, 4.0) / 120
            if press and 0 < frame <= 0.125:
                fail = self.lazy(math.copysign(1, last) * _wrap(p['yaw'] - press[0]), press[1] * (press[2] - 1.5 * frame))
                if fail:
                    return f'face {yaw:.1f}: {fail}'
            if abs(err) < tol:
                return None
            fail = self.tick()
            if not fail and time.time() > end:
                fail = f'face {yaw:.1f}: at {self.say(p)} after {within:g} s'
            if fail:
                return fail
            if err * last < 0:
                over += 1
            last = err
            reach = self.REACH
            if over > 2 and slow:               # as fast as two frames, the press's least, need for what is left
                two = 2 * (time.time() - first[0]) / frames
                reach = max(self.REACH / 16, min(self.FULL / 2, self.FULL * abs(err) / (self.TURN * two)))
            longest = self.LONGEST if reach >= self.IN_PLACE else self.SHORT
            secs = max(0.04, min(longest, abs(err) / self.turn_rate(reach)))
            held = self._turn(-math.copysign(reach, err), secs, slow)   # a drag to the right turns the heading down
            press = p['yaw'], self.turn_rate(reach), held

    def lazy(self, did, due):
        """What is wrong when two presses in a row, of this turn or an earlier one, turned less than they should have
        (LAZY), or None. DID: degrees turned; DUE: degrees due at least, for the time held less one and a half frames, as
        the client turns by whole ones. One is not enough: a frame over 0.25 s turns nothing, so a hitch spoils a press.
        Only presses with 8 to 150 degrees due count, and none that did nothing: the client ignores some, during a room's
        entry move. face() leaves out frames over 0.125 s on average, where such hitches are common."""
        if not 8 < due < 150 or abs(did) <= 1:
            return None
        self.short[:] = self.short[-1:] + [(did, due)] if did < self.LAZY * due else []
        if len(self.short) < 2:
            return None
        did, due = map(sum, zip(*self.short))
        return f'the client turned {did:.1f} degrees where {due:.1f} were due in two presses'

    def _turn(self, dx, secs, slow):
        """The right button down for SECS with the pointer DX from the middle from the press to the release: in the middle
        it would walk. With SLOW frames it stays down until the client has drawn two more: a press shorter than a frame
        can be missed altogether. The seconds it was down."""
        x = self.CX + dx
        self._mouse(0x200, 0, x, self.CY)
        time.sleep(0.03)
        p = self.pose() if slow else None
        self._mouse(0x204, 2, x, self.CY)
        began = time.time()
        try:
            end = began + secs
            time.sleep(secs)
            while p and time.time() < end + 0.5 and (self.pose() or p)['frame'] < p['frame'] + 2:
                time.sleep(0.005)
        finally:
            self._mouse(0x205, 0, x, self.CY)
        return time.time() - began

    def key(self, vk, down):
        """vk down (again: each a fresh down, no repeat bit; the client's 0x4307A0 drops a repeat outside text entry)
        or up, with the modifiers the session holds (an Alt held makes it WM_SYSKEYDOWN, as a keyboard)."""
        import clientrun
        msg, lp = clientrun.key_message(vk, not down, self.held - {vk})
        self._post(msg, vk, lp)

    def hold_for(self, vk, secs, sample):
        """The key held secs seconds: a down every REPEAT seconds, as the keyboard's auto-repeat, a fixed count of
        them (the client sends a MOVE per down of the thrust keys, so a run's packets compare with another's), the
        pose sampled between them."""
        t0 = time.time()
        try:
            for i in range(max(1, round(secs / self.REPEAT))):
                while time.time() < t0 + i * self.REPEAT:
                    sample(self.pose(5))
                    time.sleep(0.01)
                self.key(vk, True)
                fail = self.tick()
                if fail:
                    return fail
            while time.time() < t0 + secs:
                sample(self.pose(5))
                time.sleep(0.01)
        finally:
            self.key(vk, False)
        return None

    def rdrag(self, x, y, secs, sample):
        """The right button down at the window's middle, the pointer held at x,y for secs seconds (the move posted
        again every frame or so, with MK_RBUTTON), then back to the middle and let go; the pose sampled meanwhile."""
        self._rdown()
        end = time.time() + secs
        try:
            while time.time() < end:
                self._mouse(0x200, 2, x, y)
                sample(self.pose(5))
                fail = self.tick()
                if fail:
                    return fail
                time.sleep(0.03)
        finally:
            self._rup()
        return None

    @staticmethod
    def change(mark, poses, kind):
        """The best change in KIND's direction from mark over poses (see expect-pose), with the pose it came from."""
        ry, rp = math.radians(mark['yaw']), math.radians(mark['pitch'])
        look = (math.cos(rp) * math.cos(ry), math.cos(rp) * math.sin(ry), math.sin(rp))
        best = None
        for p in poses:
            d = (p['x'] - mark['x'], p['y'] - mark['y'], p['z'] - mark['z'])
            v = {'forward': sum(a * b for a, b in zip(d, look)), 'moved': math.sqrt(sum(a * a for a in d)),
                 'left': _wrap(p['yaw'] - mark['yaw']), 'up': p['pitch'] - mark['pitch']}
            v['back'], v['right'], v['down'] = -v['forward'], -v['left'], -v['up']
            if best is None or v[kind] > best[0]:
                best = (v[kind], p)
        return best

    def aim(self, p, x, y, tol=2.0):
        """The turn (degrees) after which a walk straight ahead from pose p passes x, y. The avatar turns about a point
        PIVOT ahead of the pose's place, so a turn moves that place: the bearing taken from the place itself is wrong
        after the turn, near the point by so much that the next turn is as large again."""
        yaw = math.radians(p['yaw'])
        dx, dy = x - p['x'] - self.PIVOT * math.cos(yaw), y - p['y'] - self.PIVOT * math.sin(yaw)
        n = math.hypot(dx, dy)
        if n < tol / 2:                 # the point is where the avatar turns: every heading passes it
            return 0.0
        a = _wrap(math.degrees(math.atan2(dy, dx)) - p['yaw'])
        return _wrap(a + 180) if n < self.PIVOT and abs(a) > 90 else a      # still ahead of the place, if behind the pivot

    def walk_to(self, x, y, tol=2.0, within=30.0):
        """Walks with the right button held, steering by the cursor's offset; lets go a coast's length before the
        point and closes the rest in short pulses of the walk key. With slow frames it lets go earlier, by the way
        the avatar is seen to go in a frame (STRIDE, LATE): else it stops past the point, turns round and does so again.
        A frame's time is the average since the button went down, and the lead never shrinks again within a walk."""
        end = time.time() + within
        holding, pulses = False, 0
        early, seen, first, more = 0.0, None, None, 0.0
        moved_at, moved_from = time.time(), None
        fail = None
        self.still()
        try:
            while True:
                p = self.pose()
                if p is None:
                    return 'no camera from the proxy (run_reference.py build)'
                d = math.hypot(x - p['x'], y - p['y'])
                err = _wrap(math.degrees(math.atan2(y - p['y'], x - p['x'])) - p['yaw'])
                if holding:
                    if seen is None or p['frame'] > seen['frame']:
                        if seen:
                            stride = math.hypot(p['x'] - seen['x'], p['y'] - seen['y']) / (p['frame'] - seen['frame'])
                            frame = min(0.125, (time.time() - first[0]) / (p['frame'] - first[1]))
                            early = max(early, self.LATE * (min(stride, self.WALK * frame) - self.STRIDE))
                        else:
                            first = time.time(), p['frame']
                        seen = p
                    if d < self.COAST + early or (abs(err) > 60 and d < 16):     # arriving, or the point is inside the turn
                        self._rup()
                        holding = False
                        self.still(3.0)
                        continue
                    self._steer(-err * 8.0)
                    if moved_from is None or math.hypot(p['x'] - moved_from[0], p['y'] - moved_from[1]) > 0.5:
                        moved_at, moved_from = time.time(), (p['x'], p['y'])
                    elif time.time() - moved_at > 2.0:
                        fail = f'walk-to {x:g},{y:g}: not moving at {self.say(p)} (a wall? give a waypoint)'
                    time.sleep(0.03)
                elif d < tol:
                    self.note(f'  at {self.say(p)}')
                    return None
                elif abs(self.aim(p, x, y, tol)) > (8 if d > 6 else 20):
                    fail = self.face(p['yaw'] + self.aim(p, x, y, tol), 4.0, max(1.0, end - time.time()))
                elif d >= self.COAST + early + 2:
                    self._rdown()
                    holding, seen = True, None
                    moved_at, moved_from = time.time(), None
                else:
                    pulses += 1
                    if pulses > 12:
                        fail = f'walk-to {x:g},{y:g}: {d:.1f} away at {self.say(p)} after 12 pulses'
                    else:
                        secs = max(0.1, min(0.3, 0.1 + d / 40.0))
                        t_end = time.time() + secs + more
                        while time.time() < t_end:
                            self.key(WALK_KEY, True)
                            time.sleep(0.03)
                        self.key(WALK_KEY, False)
                        q = self.still(3.0)
                        if early and q and math.hypot(q['x'] - p['x'], q['y'] - p['y']) < d / 2:
                            more += frame       # too few of the slow frames saw the key: one more the next time
                fail = fail or self.tick()
                if not fail and time.time() > end:
                    fail = f'walk-to {x:g},{y:g}: at {self.say(p)} after {within:g} s'
                if fail:
                    return fail
        finally:
            if holding:
                self._rup()


class ScenarioError(Exception):
    pass


# ---------------------------------------------------------------- the parser

def load_gadgets(path=None, keys=None):
    """e2e/gadgets.txt: NAME X Y [@KEY] [# evidence] -> {NAME: (X, Y)} (client pixels at 1280x1024); KEY, the
    gadget's name in the client (uilookup.py), goes into the dict keys when one is given."""
    path = path or os.path.join(SCN, 'gadgets.txt')
    g = {}
    if not os.path.exists(path):
        return g
    with open(path, encoding='utf-8') as f:
        text = f.read()
    for n, line in enumerate(text.splitlines(), 1):
        line = re.split(r'(?:^|\s)#', line, 1)[0].strip()     # a comment: '#' at the start or after a blank ('#N' ends a key)
        if not line:
            continue
        parts = line.split()
        if len(parts) not in (3, 4) or (len(parts) == 4 and not parts[3].startswith('@')):
            raise ScenarioError(f'{path}:{n}: NAME X Y [@KEY] expected')
        g[parts[0]] = (int(parts[1]), int(parts[2]))
        if keys is not None and len(parts) == 4:
            keys[parts[0]] = parts[3][1:]
    return g


ENABLED_WITHIN = 5.0        # s, about: a click's wait for a disabled gadget on the real clock (Session._wait_enabled)
GADGET_KEYS = {}        # gadgets.txt's NAME -> its @KEY (the client's name, uilookup.py), filled by load_gadgets


def gadget_report(dump, step=8, gadgets=None, keys=None):
    """Lines: each gadget the dump probed, then each gadgets.txt entry against it (by its @KEY, and the gadget in front
    at its point). Entries whose key is not in this manager and whose point no gadget holds are left out."""
    import uilookup
    gadgets = gadgets if gadgets is not None else load_gadgets(keys=GADGET_KEYS)
    keys = keys if keys is not None else GADGET_KEYS
    out = [f'{g["index"]:3d} {uilookup.describe(g)}' for g in dump['gadgets'] if g['front']]
    for name, (x, y) in gadgets.items():
        key = keys.get(name)
        g = uilookup.find(dump, key) if key else None
        at = uilookup.front_at(dump, x, y, step)
        if g is None and at is None:
            continue
        if g is not None:
            ok = uilookup.inside(g, x, y, step)
            out.append(f'{name} @{key}: {"ok" if ok else "MISMATCH"}: {uilookup.describe(g)}'
                       + ('' if ok else f'; at {x},{y}: {at["key"] if at else "nothing"}'))
        else:
            out.append(f'{name} ({x},{y}): no key; the gadget there: @{at["key"]}')
    return out


def _point(args, gadgets, where):
    if len(args) == 2 and args[0] == 'gadget' and args[1].startswith('@') and len(args[1]) > 1:
        return None, None, args[1]                  # the client's name only: the lookup gives the point
    if len(args) == 2 and args[0] == 'gadget':
        if args[1] not in gadgets:
            raise ScenarioError(f'{where}: no gadget {args[1]!r} in gadgets.txt')
        x, y = gadgets[args[1]]
        return x, y, args[1]
    if len(args) == 1 and re.fullmatch(r'\d+,\d+', args[0]):
        x, y = (int(v) for v in args[0].split(','))
        return x, y, None
    raise ScenarioError(f'{where}: gadget NAME or X,Y expected')


def _within(args, default, where, word='within'):
    if len(args) >= 2 and args[-2] == word:
        try:
            return args[:-2], float(args[-1])
        except ValueError:
            raise ScenarioError(f'{where}: {word} SECONDS')
    return args, default


def _source(name):
    return 'proxy' if name == 'files' else name     # the proxy's log, by its older name


def parse(text, name='?', gadgets=None, loader=None, _depth=0):
    """A scenario's text -> {'name', 'expected_fail', 'timeout', 'messages', 'steps': [dict], 'own': index of the
    first own step (after the includes before it)}. loader(NAME) -> text, for include."""
    gadgets = gadgets if gadgets is not None else {}
    sc = {'name': name, 'expected_fail': None, 'timeout': 300, 'messages': False, 'tutorial_fresh': False,
          'creator_avatar': None, 'db_sql': [], 'frames': [], 'expect_crash': None, 'fault_probe': None,
          'steps': [], 'own': 0}
    seen_step = False
    for n, raw in enumerate(text.splitlines(), 1):
        where = f'{name}:{n}'
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        m = re.match(r'([a-z-]+):\s*(.*)$', line)
        if m and not seen_step:
            key, val = m.groups()
            if key == 'name':
                sc['title'] = val
            elif key == 'expected-fail':
                sc['expected_fail'] = val
            elif key == 'timeout':
                sc['timeout'] = float(val)
            elif key == 'messages':
                sc['messages'] = val.lower() in ('on', 'yes', '1')
            elif key == 'tutorial':
                if val.lower() != 'fresh':
                    raise ScenarioError(f'{where}: tutorial: fresh (the only value)')
                sc['tutorial_fresh'] = True
            elif key == 'creator-avatar':
                parts = val.split()
                if len(parts) != 3 or not re.match(r'-?\d+$', parts[1]) or parts[0] not in ('0', '1', '2', '3', '4'):
                    raise ScenarioError(f'{where}: creator-avatar: SLOT DECAL NAME')
                sc['creator_avatar'] = (int(parts[0]), int(parts[1]), parts[2])
            elif key == 'db-sql':
                sc['db_sql'].append(val.rstrip(';'))
            elif key == 'fault-probe':
                if val not in ('keyfault', 'silent'):
                    raise ScenarioError(f'{where}: fault-probe: keyfault or silent')
                sc['fault_probe'] = val
            elif key == 'expect-crash':
                if not val:
                    raise ScenarioError(f'{where}: expect-crash: PATTERN (the CRASH: line the client is to end on)')
                sc['expect_crash'] = _regex(val, where)
            elif key == 'frames':
                if not re.fullmatch(r'\d+(\s*,\s*\d+)*', val):
                    raise ScenarioError(f'{where}: frames: F,F,...')
                sc['frames'] = [int(f) for f in val.split(',')]
            else:
                raise ScenarioError(f'{where}: unknown header {key!r}')
            continue
        try:
            words = shlex.split(line, comments=True, posix=True)
        except ValueError as e:
            raise ScenarioError(f'{where}: {e}')
        op, args = words[0], words[1:]
        seen_step = True
        sched = None
        if op in ('at', 'after'):
            sched, op, args = _frame_prefix(op, args, where)
        st = {'op': op, 'line': where}
        if sched:
            st['frame'] = sched
        if op == 'include':
            if len(args) != 1 or loader is None or _depth > 4:
                raise ScenarioError(f'{where}: include NAME')
            sub = parse(loader(args[0]), args[0], gadgets, loader, _depth + 1)
            if sub['messages']:
                sc['messages'] = True
            sc['fault_probe'] = sc['fault_probe'] or sub['fault_probe']
            sc['steps'].extend(sub['steps'])
            sc['own'] = len(sc['steps'])
            continue
        if op in ('wait-event', 'expect-event'):
            args, within = _within(args, 60.0 if op == 'wait-event' else 15.0, where)
            if len(args) != 2 or args[0] not in SOURCES:
                raise ScenarioError(f'{where}: {op} SOURCE PATTERN [within S] (SOURCE: {", ".join(SOURCES)})')
            st.update(source=_source(args[0]), pattern=_regex(args[1], where), within=within)
        elif op == 'wait-quiet':
            args, within = _within(args, 30.0, where)
            try:
                if len(args) != 2 or args[0] not in SOURCES or args[0] == 'any':
                    raise ValueError
                st.update(source=_source(args[0]), quiet=float(args[1]), within=within)
            except ValueError:
                raise ScenarioError(f'{where}: wait-quiet SOURCE SECONDS [within S]')
        elif op == 'wait-since':
            try:
                if len(args) != 3 or args[0] not in SOURCES:
                    raise ValueError
                secs = float(args[2])
                if secs < 0:
                    raise ValueError
            except ValueError:
                raise ScenarioError(f'{where}: wait-since SOURCE PATTERN SECONDS (until SECONDS after the newest '
                                    f'line matching PATTERN in this scenario)')
            st.update(source=_source(args[0]), pattern=_regex(args[1], where), seconds=secs)
        elif op == 'stand-in':
            if len(args) != 1:
                raise ScenarioError(f'{where}: stand-in PATTERN (a stubs.log line, e.g. the first call of a stand-in)')
            st.update(source='stubs', pattern=_regex(args[0], where))
        elif op == 'expect-no':
            if args == ['CRASH']:
                args = ['any', '^CRASH:']
            if len(args) != 2 or args[0] not in SOURCES:
                raise ScenarioError(f'{where}: expect-no SOURCE PATTERN | expect-no CRASH')
            st.update(source=_source(args[0]), pattern=_regex(args[1], where))
        elif op in ('click', 'rclick', 'move', 'down', 'up'):
            args, until = _until(op, args, where)
            x, y, g = _point(args, gadgets, where)
            st.update(x=x, y=y, gadget=g, until=until)
        elif op == 'stray':
            if not args or args[0] not in ('click', 'key'):
                raise ScenarioError(f'{where}: stray click X,Y|gadget NAME, or stray key KEYS')
            if args[0] == 'click':
                x, y, g = _point(args[1:], gadgets, where)
                st.update(x=x, y=y, gadget=g, what='click')
            else:
                if len(args) != 2:
                    raise ScenarioError(f'{where}: stray key KEYS')
                st.update(_keys(args[1], where), what='key')
        elif op == 'key':
            args, st['until'] = _until(op, args, where)
            if len(args) != 1:
                raise ScenarioError(f'{where}: key KEYS [until SOURCE PATTERN ...]')
            st.update(_keys(args[0], where))
        elif op in ('keydown', 'keyup'):
            if len(args) != 1:
                raise ScenarioError(f'{where}: {op} KEYS (e.g. {op} shift)')
            st.update(_keys(args[0], where))
        elif op == 'text':
            if len(args) != 1:
                raise ScenarioError(f'{where}: text STRING (quote it when it has spaces)')
            st['text'] = args[0]
        elif op == 'alive':
            if len(args) not in (1, 2) or args[1:] not in ([], ['presenting']):
                raise ScenarioError(f'{where}: alive SECONDS [presenting]')
            st['seconds'] = float(args[0])
            st['presenting'] = len(args) == 2
        elif op == 'wait-exit':
            args, st['within'] = _within(args, 30.0, where)
            st['code'] = None
            if len(args) == 2 and args[0] == 'code':
                try:
                    st['code'] = int(args[1], 0)
                    if not 0 <= st['code'] <= 0xFFFFFFFF:
                        raise ValueError
                except ValueError:
                    raise ScenarioError(f'{where}: wait-exit code N: N a number from 0 to 0xFFFFFFFF')
                args = []
            if args or st['within'] <= 0:
                raise ScenarioError(f'{where}: wait-exit [code N] [within SECONDS] (SECONDS above 0)')
        elif op in ('walk-to', 'face'):
            args, st['within'] = _within(args, 30.0 if op == 'walk-to' else 15.0, where)
            st['tol'] = 2.0
            if len(args) == 3 and args[1] == 'tol':
                st['tol'], args = float(args[2]), args[:1]
            try:
                if len(args) != 1:
                    raise ValueError
                st['to'] = [float(v) for v in args[0].split(',')]
                if len(st['to']) != (2 if op == 'walk-to' else 1):
                    raise ValueError
            except ValueError:
                raise ScenarioError(f'{where}: walk-to X,Y [tol T] [within S] / face YAW [tol D] [within S]')
        elif op == 'hold' and len(args) == 3 and args[1] == 'for':
            try:
                st['vk'], st['secs'] = _one_key(args[0], where), float(args[2])
            except ValueError:
                raise ScenarioError(f'{where}: hold VK for SECONDS')
        elif op == 'hold':
            args, st['within'] = _within(args, 30.0, where)
            if len(args) != 4 or args[1] != 'until':
                raise ScenarioError(f'{where}: hold VK until SOURCE PATTERN [within S] / hold VK for SECONDS')
            st['vk'] = _one_key(args[0], where)
            st['source'], st['pattern'] = _source(args[2]), _regex(args[3], where)
        elif op == 'rdrag':
            if len(args) < 3 or args[-2] != 'for':
                raise ScenarioError(f'{where}: rdrag X,Y|gadget NAME for SECONDS')
            x, y, g = _point(args[:-2], gadgets, where)
            try:
                st.update(x=x, y=y, gadget=g, secs=float(args[-1]))
            except ValueError:
                raise ScenarioError(f'{where}: rdrag X,Y|gadget NAME for SECONDS')
        elif op == 'pose-mark':
            if args:
                raise ScenarioError(f'{where}: pose-mark takes nothing')
        elif op == 'expect-pose':
            kinds = ('forward', 'back', 'left', 'right', 'up', 'down', 'moved')
            try:
                if len(args) != 2 or args[0] not in kinds:
                    raise ValueError
                st.update(kind=args[0], min=float(args[1]))
            except ValueError:
                raise ScenarioError(f'{where}: expect-pose {"|".join(kinds)} MIN')
        elif op == 'pose':
            if args:
                raise ScenarioError(f'{where}: pose takes nothing')
        elif op == 'shot':
            if len(args) != 1 or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', args[0]):
                raise ScenarioError(f'{where}: shot NAME (letters, digits, - and _)')
            st['shot'] = args[0]
        elif op == 'gadgets':
            try:
                if len(args) > 1:
                    raise ValueError
                st['step'] = int(args[0]) if args else 8
                if st['step'] < 1:
                    raise ValueError
            except ValueError:
                raise ScenarioError(f'{where}: gadgets [STEP] (the grid in client pixels, default 8)')
        elif op == 'db-avatars':
            if len(args) != 1 or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', args[0]):
                raise ScenarioError(f'{where}: db-avatars NAME (letters, digits, - and _)')
            st['dump'] = args[0]
        elif op == 'expect-ink':
            try:
                if len(args) not in (3, 4) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}(\+[A-Za-z0-9_-]{1,40})*', args[0]):
                    raise ValueError
                box = [int(v) for v in args[1].split(',')]
                if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
                    raise ValueError
                st.update(shot=args[0], box=box, min=int(args[2]), max=int(args[3]) if len(args) == 4 else None)
                if st['max'] is not None and not 0 <= st['min'] <= st['max']:
                    raise ValueError
            except ValueError:
                raise ScenarioError(f'{where}: expect-ink SHOT[+SHOT...] X,Y,W,H MIN [MAX] (MIN, at most MAX, bright '
                                    f'pixels in the box of the shot taken last under that name; with +, of those '
                                    f'shots together)')
        else:
            raise ScenarioError(f'{where}: unknown step {op!r}')
        sc['steps'].append(st)
    if not sc['steps']:
        raise ScenarioError(f'{name}: no steps')
    _check_held(sc['steps'], name)
    for k, step in enumerate(sc['steps']):
        if step['op'] == 'wait-exit' and k != len(sc['steps']) - 1:
            raise ScenarioError(f'{name}:{step["line"]}: wait-exit ends the session (the client is gone): it must be the last step')
    return sc


def _frame_prefix(op, args, where):
    """'at N STEP' (the step at frame N) or 'after N [SOURCE PATTERN] STEP' (N frames after the last step, or after
    the newest line of SOURCE matching PATTERN), STEP an input step or shot; used when the frame schedule is on
    (framesched.py). -> (the frame spec, the step's op, its args)."""
    usage = f'{where}: at N STEP | after N [SOURCE PATTERN] STEP (STEP: an input step or shot)'
    if not args or not args[0].isdigit():
        raise ScenarioError(usage)
    spec = {'kind': op, 'n': int(args[0])}
    rest = args[1:]
    if op == 'after' and len(rest) > 2 and rest[0] in SOURCES:
        spec.update(source=_source(rest[0]), pattern=_regex(rest[1], where))
        rest = rest[2:]
    if not rest or (rest[0] not in ACTIONS and rest[0] != 'shot'):
        raise ScenarioError(usage)
    return spec, rest[0], rest[1:]


def _keys(spec, where):
    """A key step's KEYS (clientrun.parse_keys: enter, f1, a letter, a VK number, or a chord such as shift+i) ->
    {'keys': [VK...], 'vk': the last one, 'spec': as written back}."""
    import clientrun
    try:
        vks = clientrun.parse_keys(spec)
    except ValueError as e:
        raise ScenarioError(f'{where}: {e}')
    return {'keys': vks, 'vk': vks[-1], 'spec': '+'.join(clientrun.key_name(v) for v in vks)}


def _one_key(spec, where):
    k = _keys(spec, where)['keys']
    if len(k) != 1:
        raise ScenarioError(f'{where}: one key here, not a chord')
    return k[0]


def _check_held(steps, name):
    """Held keys (keydown / keyup) must pair up inside a scenario: a key let go that is not down, a key pressed
    again while down (that is `hold`'s auto-repeat), or a key still down at the end are errors, so no scenario
    leaves the next one of the session a stuck modifier. Alt pressed and let go with no other key between, or Alt
    with Space, are refused: the window procedure turns a lone Alt into the window menu's keyboard mode and
    Alt+Space opens the system menu, a modal menu loop (D69)."""
    held, alt_alone = [], False
    for st in steps:
        op, keys, where = st['op'], st.get('keys'), st['line']
        if op == 'stray' and st.get('what') == 'key':
            op = 'key'
        if op not in ('key', 'keydown', 'keyup', 'hold'):
            continue
        if op == 'hold':
            keys = [st['vk']]
        if (0x12 in held or 0x12 in keys) and 0x20 in keys:
            raise ScenarioError(f'{where}: Alt+Space opens the system menu (a modal menu loop): not allowed')
        if op == 'keyup':
            for vk in keys:
                if vk not in held:
                    raise ScenarioError(f'{where}: keyup 0x{vk:02X}: that key is not down')
                held.remove(vk)
                if vk == 0x12 and alt_alone:
                    raise ScenarioError(f'{where}: Alt pressed and let go alone (the window menu\'s keyboard mode)')
            continue
        for vk in keys:
            if vk in held:
                raise ScenarioError(f'{where}: 0x{vk:02X} is held down already (keyup it first)')
        if op == 'key' and keys[-1] == 0x12:
            raise ScenarioError(f'{where}: Alt pressed and let go with no key after it (the window menu\'s '
                                f'keyboard mode): Alt goes first in a chord, alt+KEY')
        if op == 'keydown':
            held.extend(keys)
        alt_alone = op == 'keydown' and keys[-1] == 0x12
    if held:
        raise ScenarioError(f'{name}: ' + ', '.join(f'0x{vk:02X}' for vk in held)
                            + ' still held at the end (keyup before the scenario ends)')


def _until(op, args, where):
    """Splits `... until SOURCE PATTERN [redo K] [every S] [within T]` off an input step's words (click, key)."""
    if 'until' not in args:
        return args, None
    k = args.index('until')
    rest, within = _within(args[k + 1:], 60.0, where)
    rest, every = _within(rest, 0.5, where, 'every')
    rest, redo = _within(rest, 0, where, 'redo')
    if len(rest) != 2 or rest[0] not in SOURCES:
        raise ScenarioError(f'{where}: {op} ... until SOURCE PATTERN [every S] [within S]')
    return args[:k], {'source': _source(rest[0]), 'pattern': _regex(rest[1], where), 'every': every,
                      'within': within, 'redo': int(redo)}


def _regex(p, where):
    try:
        return re.compile(p)
    except re.error as e:
        raise ScenarioError(f'{where}: bad pattern {p!r}: {e}')


def file_loader(name):
    path = os.path.join(SCN, name + '.scn')
    if not os.path.exists(path):
        raise ScenarioError(f'no scenario {name} ({path})')
    with open(path, encoding='utf-8') as f:
        return f.read()


def load(name, gadgets=None):
    return parse(file_loader(name), name, gadgets if gadgets is not None else load_gadgets(keys=GADGET_KEYS),
                 file_loader)


def scenario_names(live=False):
    """The default set: on the test server every scenario but the live ones; with --live the station ones (sb_*).
    The space ones (sp_*: live, another character in space, avatar 7) and the account screens' (ui_*: live, they
    create and delete characters, --db-snapshot schema) run only when named, and so do the G3 scenarios of the test
    server's own scripts and the formation ones (NAMED_ONLY: ts_auth_*, ts_lkey_*, ts_panels_*, form_*, gate_*: each needs a server scenario of its own, the
    ts_lkey_* ones an hour of virtual time), so that none joins the default set or a det capture's; and
    sb_manufacture_visible and sb_jobs_reply_*, whose messages only a test server variant has (no --live default either)."""
    have = sorted(f[:-4] for f in os.listdir(SCN) if f.endswith('.scn') and not f.startswith(('_', 'sp_', 'ui_') + NAMED_ONLY)
                  and f[:-4] not in NAMED_ONLY_EXACT and f.startswith('sb_') == bool(live))
    return ([n for n in ORDER if n in have] + [n for n in have if n not in ORDER and n not in LAST]
            + [n for n in LAST if n in have])


# ---------------------------------------------------------------- the event stream and the matcher

_MSG_TS_RE = re.compile(r'^(?:\d\d:\d\d:\d\d\.\d+|\d+\.\d+)\s+')
_ASSERT_RE = re.compile(r'^(?:ERROR\s+(?:\S*,)?)?(?:G_ASSERT|FAIL_IF):\s')
_POLL_CHUNK = 1 << 20
_ASSERT_CAP = 2000
# d3d8shot.log's lines for the stub log's own opens (stubs/stub_log.cpp opens it once a line): not the game's
# loading, so they are not 'proxy' lines. Our client tees every assert there and retail has no stub log: in space
# effect_description.cpp asserts hundreds of times a second on both clients (the data), and these opens kept
# 'wait-quiet proxy' from ever seeing quiet on ours (sp_combat, 2026-11-21; README, Quirks)
_OWN_OPEN = re.compile(r'^CreateFileA\("[^"]*stubs\.log"', re.I)
# d3d8shot.c Stable_Present's line: the screen's 2D layer drew the same for a while with no input since; an event,
# not a file open, so it leaves wait-quiet's quiet alone
_STABLE_LINE = re.compile(r'^frame \d+: draws stable ')
# the stamps file: '@N ' the frame a line was logged in; '@N/K ' a line of another thread than the main one
# (d3d8shot.c Log, detclock.h Detclock_Thread_Kind): 'l' the texture loader and 'r' WWAudio's release thread act only
# at frames the barriers fix, 't' is any other thread, stamped when it happened to run (real time: #36)
_STAMP = re.compile(r'^\s*\d+ @(\d+)(?:/([a-z]))? ')
REALTIME_THREADS = ('t',)
_HARNESS_LINE = re.compile(r'^frame \d+: (?:%s)\b' % '|'.join(framesched.EXCLUDED))


def _file_event(line):
    """A load or write line of contract 1.2 section 9.1 (C-EVT-6 (b)): a client that logs one is taken as logging its
    file layer this way (appendix A, interim declaration), by loadevents.binding's own test."""
    return line.startswith(('load: ', 'write: ')) and loadevents.parse_event(line) is not None


def _assert_key(src, text):
    """For repeated G_ASSERT / FAIL_IF lines on msg, stubs or antprox (stderr tee), source + message without timestamp."""
    if src not in ('msg', 'stubs', 'antprox'):
        return None
    body = _MSG_TS_RE.sub('', text, count=1) if src == 'msg' else text
    return (src, body) if _ASSERT_RE.match(body) else None


class _Watch:
    """Active pattern watch registered on Events so long runs never drop an expected/forbidden match."""
    def __init__(self, source, pattern, hit=None):
        self.source = source
        self.pattern = pattern
        self.hit = hit


_LIVE_OP = re.compile(r'(Sending \[0x([0-9a-fA-F]{4})\] via UDP|<SERVER TO CLIENT UDP> -+> ([0-9a-fA-F]{4}) )')
_OPCODES = None


def opcode_names():
    """opcode -> name from docs/data/packet-factory.txt (Net-7's table; the proxy's own 0x2000+ / 0x3000+ are not
    in it and stay numbers)."""
    global _OPCODES
    if _OPCODES is None:
        _OPCODES = {}
        try:
            import machine
            with open(machine.enb('docs', 'data', 'packet-factory.txt'), encoding='utf-8') as f:
                for line in f:
                    m = re.match(r'\s*\d+ 0x([0-9A-F]{4})\s+(\w+)', line)
                    if m:
                        _OPCODES[int(m.group(1), 16)] = m.group(2)
        except OSError:
            pass
    return _OPCODES


def name_live(line):
    """A live antprox (/OPCODES) logs opcodes as numbers: 'Sending [0x0055] via UDP' (the client's, passed on to the
    server) and '<SERVER TO CLIENT UDP> ----> 0054 [003c]'. The line gets the replay server's words appended,
    'received SELECT_TALK_TREE' / 'sent TALK_TREE', so one scenario step matches on the test server and --live."""
    m = _LIVE_OP.search(line)
    if not m:
        return line
    op = int(m.group(2) or m.group(3), 16)
    return f'{line.rstrip()} = {"received" if m.group(2) else "sent"} {opcode_names().get(op, "OP_%04X" % op)}'


AUDIO_EVENT_KINDS = ('open', 'start', 'stop', 'end', 'close')


def audio_event_line(line):
    """The 'audio' source (--audio): an audio.jsonl line as 'EVENT HANDLE SOUND' (start m28 1492_00_303se.mp3) for a
    named sound's open / start / stop / end / close; None for the rest (per-frame volume and position events)."""
    try:
        e = json.loads(line)
    except ValueError:
        return None
    ev = e.get('ev')
    name = e.get('file') if ev == 'open' else e.get('snd')
    if ev not in AUDIO_EVENT_KINDS or not name:
        return None
    return f'{ev} {e.get("h")} {name}'


class GateRows:
    """detnet_gate.txt's rows (FRAMES, T: the syncs that moved bytes; docs/test-server.md section 9), read as detnet
    appends them through one handle (tail.py)."""
    def __init__(self, path):
        self.log = tail.TailLines(path)
        self.rows = []

    def read(self):
        """[(frames, virtual ms)] of every row so far, or None without the file."""
        if not self.log.exists():
            return None
        for line in self.log.lines():
            w = line.split()
            if len(w) > 2 and w[0].isdigit() and w[1].isdigit():
                self.rows.append((int(w[0]), int(w[1])))
        return self.rows

    def close(self):
        self.log.close()


# the DLLs the run's sessions laid over their instances from beside the exe (clientrun.Inst.exe_dlls: what prepare
# copied, [] without an instance): e2e's --manifest names them
RUN_EXE_DLLS = []
# --read-only: each session's verdict (readonly.check_run's 'pass'); a False makes the exit code 1
READONLY_RESULTS = []


class Events:
    """Lines of several growing files, in the order they were read, each (seconds since start, source, text)."""
    def __init__(self, files, clock=time.time, log=None, window=4096, frame=None, roots=()):
        self.files = dict(files)                # source -> path
        # the proxy's load events (contract 1.2 section 9.1) for the scenarios' file patterns: derived from its
        # CreateFileA lines as they are read (loadevents.Live; binding (a)), or the client's own (binding (b)), from
        # the switch file_events below decides (the one decision: Live follows it, to_logged)
        self.loads = loadevents.Live(roots)
        # frame-scheduled runs (framesched.py): frame() the client's frame now; each line's frame (the proxy's from its
        # '@N' stamp, another source's the frame it was read at), per source for wait-quiet, and the stable lines'
        self.frame_fn = frame
        self.line_frames = []                   # parallel to self.lines
        self.src_frames = {}                    # source -> [frame]
        self.stable_frames = []                 # draws-stable lines' frames
        self._frame = 0                         # the frame of the line being emitted
        self.pos = {s: 0 for s in self.files}
        self.part = {s: '' for s in self.files}
        self.tails = {}                         # source -> tail.Tail: each log read through one handle
        self.lines = []                         # bounded sliding window of the last `window` stored tuples
        self.base = 0                           # global index of self.lines[0]
        self.total = 0                          # total stored lines seen (base + len(self.lines))
        self.window = window
        self.clock = clock
        self.t0 = clock()
        self.last = {}                          # source -> the time its newest line was read
        self.stable_at = 0.0                    # the time the newest draws-stable line of the proxy was read
        self.stable_on = False                  # the proxy logs draws-stable lines (D3D8SHOT_STABLE)
        self.last_open = 0.0                    # the time the newest file open (binding (b): load) of the proxy was read
        # the client's file events (contract 1.2 C-EVT-6): 'probes' (binding (a), retail's CreateFileA lines) until the
        # proxy's first `load: ` or `write: ` line, 'load' (binding (b)) from that line on, decided once (appendix A,
        # "File events (interim declaration)"; loadevents.binding reads a whole log the same way)
        self.file_events = 'probes'
        self.file_events_at = None              # (frame, line) of the first load / write line
        self.on_file_events = None              # fn(frame, line) called once, at the switch to 'load' (e2e.log note)
        self.stable_n = -1                      # the event index of the newest draws-stable line
        self.input_n = -1                       # the event index of the newest 'input: replayed' line
        self.tag_hook = False
        self._log = open(log, 'w', encoding='utf-8', newline='\n') if log else None
        self._log_dirty = False
        self._asserts = {}                      # (src, body) -> repeat tracking
        self._assert_epoch = 0
        self._watches = []
        self._listeners = []

    def _write_log(self, t, src, text):
        if self._log is not None:
            self._log.write(f'{t:8.2f} {src:7s} {text}\n')
            self._log_dirty = True

    def _flush_log(self):
        if self._log is not None and self._log_dirty:
            self._log.flush()
            self._log_dirty = False

    def _flush_entry(self, src, entry):
        if entry['repeats'] > 0:
            self._write_log(entry['last_t'], src, f'[repeated {entry["repeats"]}x] {entry["sample"]}')
            entry['repeats'] = 0

    def _emit(self, now, src, text):
        key = _assert_key(src, text)
        if key is not None:
            entry = self._asserts.get(key)
            if entry is not None and entry['last_seq'] >= self._assert_epoch:
                entry['repeats'] += 1
                entry['total'] += 1
                entry['last_t'] = now
                entry['sample'] = text
                return
            if entry is not None:
                self._flush_entry(src, entry)
                entry['last_seq'] = self.total
                entry['total'] += 1
                entry['last_t'] = now
                entry['sample'] = text
            elif len(self._asserts) < _ASSERT_CAP:
                self._asserts[key] = {'last_seq': self.total, 'repeats': 0, 'total': 1,
                                      'last_t': now, 'sample': text}
        item = (now, src, text)
        self.lines.append(item)
        self.line_frames.append(self._frame)
        self.total += 1
        if self.window is not None and len(self.lines) > self.window:
            drop = len(self.lines) - self.window
            del self.lines[:drop]
            del self.line_frames[:drop]
            self.base += drop
        self._write_log(now, src, text)
        if src == 'proxy' and 'tagged input read' in text:
            self.tag_hook = True
        for w in self._watches:
            if w.hit is None and (w.source == 'any' or w.source == src) and w.pattern.search(text):
                w.hit = item
        for fn in self._listeners:
            fn(now, src, text)

    def _tail(self, src, path):
        """The source's tail.Tail for a with: it stays open between polls (closed by close())."""
        log = self.tails.get(src)
        if log is None or log.path != path:
            if log is not None:
                log.close()
            log = self.tails[src] = tail.Tail(path, restarted=lambda src=src: self._restart(src))
            log.pos = self.pos[src]
        return contextlib.nullcontext(log)

    def _restart(self, src):
        """The source's log is read from its start again (truncated): the partial line was the old text's."""
        self.pos[src], self.part[src] = 0, ''

    def poll(self):
        for src, path in self.files.items():
            try:
                with self._tail(src, path) as f:
                    while True:
                        data = f.read(_POLL_CHUNK)
                        if not data:
                            break
                        self.pos[src] += len(data)
                        text = self.part[src] + data.decode('latin1')
                        *done, self.part[src] = text.split('\n')
                        now = self.clock() - self.t0
                        kept = False
                        derived = []
                        for l in done:
                            self._derived(now, src, derived)
                            l = l.rstrip('\r')
                            self._frame = self.frame_fn() if self.frame_fn else 0
                            if src == 'proxy':      # d3d8shot.log: '%10lu ' (GetTickCount) before each line
                                m = _STAMP.match(l)
                                realtime = False
                                if m:               # the stamps file: '@N ' the frame it was logged in
                                    self._frame = int(m.group(1))
                                    realtime = m.group(2) in REALTIME_THREADS
                                l = re.sub(r'^\s*\d+ (?:@\d+(?:/[a-z])? )?', '', l, count=1)
                                if _OWN_OPEN.match(l):      # the harness's open, never the client's: not derived
                                    continue
                                if self.frame_fn and _STABLE_LINE.match(l):
                                    self.stable_frames.append(self._frame)
                                if l.startswith('draws-stable event on'):
                                    self.stable_on = True
                                # the switch on a frame-thread line only: a real-time thread's ('@N/t') frame
                                # varies run to run, and so would the frame binding (b) begins at
                                if self.file_events == 'probes' and not realtime and _file_event(l):
                                    self.file_events, self.file_events_at = 'load', (self._frame, l)
                                    self.loads.to_logged(self._frame, l)
                                    if self.on_file_events:
                                        self.on_file_events(self._frame, l)
                                # binding (a): its load and write lines, if this line made one final (loadevents.Live,
                                # nothing from the switch above on): put after it (_derived)
                                derived = self.loads.feed(self._frame, m.group(2) if m else None, l)
                                probe = l.startswith('CreateFileA(')
                                if self.file_events == 'load':
                                    # binding (b): the load events are the file layer (C-EVT-1, C-EVT-6). The
                                    # CreateFileA lines the shim still logs stay matchable events, but are not
                                    # activity: not wait-quiet's (src_frames, last) and not the loading (last_open).
                                    # Lines before the first load / write line were taken as binding (a)'s and
                                    # stay counted (not rewritten afterwards: a quiet already decided stands)
                                    if _file_event(l):
                                        self.last_open = now
                                    if probe:
                                        self._emit(now, src, l)
                                        continue
                                elif probe:
                                    self.last_open = now
                                if l.startswith('input: replayed'):
                                    self.input_n = self.total
                                if _STABLE_LINE.match(l):       # the proxy's draws-stable event: no loading
                                    self.stable_at, self.stable_n = now, self.total
                                    self._emit(now, src, l)
                                    continue
                            elif src == 'antprox':
                                l = name_live(l)
                            elif src == 'audio':
                                l = audio_event_line(l)
                                if l is None:
                                    continue
                            # wait-quiet's lines: not the harness's own, and not a line another thread logged at a
                            # real moment (its stamp varies run to run, so would the quiet's frame)
                            if self.frame_fn and not (src == 'proxy' and (_HARNESS_LINE.match(l) or realtime)):
                                self.src_frames.setdefault(src, []).append(self._frame)
                            self._emit(now, src, l)
                            kept = True
                        self._derived(now, src, derived)
                        if kept:
                            self.last[src] = now
                        if len(data) < _POLL_CHUNK:
                            break
            except OSError:
                continue
        self._flush_log()
        return self.total

    def _derived(self, now, src, derived):
        """The load and write lines derived from the proxy line just read (binding (a); loadevents.Live), each at
        its lookup's frame: events of the `proxy` source the scenarios' file patterns match (`^load: `, `^write: `),
        never wait-quiet's activity (the CreateFileA lines they come from are that, as before) nor the newest line."""
        if not derived:
            return
        frame = self._frame
        for f, _, text in derived:
            self._frame = f
            self._emit(now, src, text)
        derived.clear()
        self._frame = frame

    def now(self):
        return self.clock() - self.t0

    def add(self, src, text):           # tests, and the harness's own notes
        self._emit(self.clock() - self.t0, src, text)
        self._flush_log()

    def frame_of(self, item):
        """The frame of a stored line (a watch's hit)."""
        for i in range(len(self.lines) - 1, -1, -1):
            if self.lines[i] is item:
                return self.line_frames[i]
        return self.frame_fn() if self.frame_fn else 0

    def find(self, source, pattern, start=0):
        rel = max(0, start - self.base)
        i = find(self.lines, source, pattern, rel)
        return self.lines[i] if i is not None else None

    def watch(self, source, pattern, start=0):
        w = _Watch(source, pattern, self.find(source, pattern, start))
        self._watches.append(w)
        return w

    def unwatch(self, w):
        if w in self._watches:
            self._watches.remove(w)

    def add_listener(self, fn):
        self._listeners.append(fn)

    def remove_listener(self, fn):
        if fn in self._listeners:
            self._listeners.remove(fn)

    def mark_epoch(self):
        self._assert_epoch = self.total

    def flush_repeats(self):
        for (src, _), entry in self._asserts.items():
            self._flush_entry(src, entry)
        self._flush_log()

    def close(self):
        self.flush_repeats()
        for log in self.tails.values():
            log.close()
        if self._log is not None:
            self._log.close()
            self._log = None


STABLE = '30,300,1'     # D3D8SHOT_STABLE: 30 frames and 300 ms of the same 2D-layer draws, no input since
SINCE_LATE = 1.0        # wait-since: a step that starts more than this past its moment fails (the shot would be late)
SINCE_LEAD = 60         # wait-since by the virtual clock: frames before its target at which the target is final


def since_time(ev, matched, source, pattern, start_line):
    """wait-since's line: the time (Events seconds) of the newest line from `start_line` on matching source and
    pattern, among Events' window and the lines this scenario's wait-event / expect-event steps matched (`matched`,
    (t, source, text): a long load pushes a line out of the sliding window); None when there is none."""
    ev.poll()
    t = max((when for when, src, text in matched if (source == 'any' or src == source) and pattern.search(text)),
            default=None)
    rel = max(0, start_line - ev.base)
    for i in range(len(ev.lines) - 1, rel - 1, -1):
        when, src, text = ev.lines[i]
        if (source == 'any' or src == source) and pattern.search(text):
            t = when if t is None else max(t, when)
            break
    return t


def find(lines, source, pattern, start=0):
    """Index of the first line at or after start whose source matches (any: every source) and whose text the
    regex pattern searches, or None."""
    for i in range(start, len(lines)):
        _, src, text = lines[i]
        if (source == 'any' or src == source) and pattern.search(text):
            return i
    return None


def gen_lines(text_lines):
    """The generated stand-ins' first calls, in order: 'STUB first call: gen NAME' -> NAME."""
    out = []
    for l in text_lines:
        m = re.match(r'STUB first call: gen (\S+)', l)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def human_lines(text_lines):
    """The proxy's lines for untagged input it dropped (a person's click or key in the test window)."""
    return [l for l in text_lines if l.startswith('input: NOT REPLAYED')]


# ---------------------------------------------------------------- the runner

class Session:
    """One client under the test server (or antprox, with --live), for one scenario or several in a row."""

    def __init__(self, args, scs):
        import clientrun
        self.cp = clientrun
        self.args = args
        tag = scs[0]['name'] if len(scs) == 1 else 'session'
        # Two runs started in the same second (another instance) must not share a folder: their antprox.out and
        # e2e.log would be one file, and each run would wait on the other's lines.
        base = os.path.join(OUT, time.strftime(STAMP) + '-' + tag)
        self.out, n = base, 1
        while True:
            try:
                os.makedirs(self.out)
                break
            except FileExistsError:
                n += 1
                self.out = f'{base}-{n}'
        self.elog = open(os.path.join(self.out, 'e2e.log'), 'w', encoding='utf-8', newline='\n')
        self.retail = bool(getattr(args, 'retail', False))
        self.binding = getattr(args, 'binding', 'shim') or 'shim'
        # --read-only (readonly.py, T4): the instance's junctions lead to its own data copy, denied with it
        self.read_only = bool(getattr(args, 'read_only', False))
        self.ro_entry = None
        self.ro_result = None
        data_root = None
        if self.read_only:
            import readonly
            if not args.instance:
                raise SystemExit('e2e --read-only: needs --instance')
            data_root = readonly.data_copy(args.instance)
        self.inst = clientrun.Inst(args.instance, args.exe, self.retail, tag=getattr(args, 'tag', None),
                                   data_root=data_root)
        if self.binding == 'native' and (userroots._is_retail_kind(self.inst.window_tag, self.inst.retail)
                                         or clientrun.runs_as_retail(self.inst.src_exe)):
            self.elog.close()
            raise SystemExit('e2e: --binding native refused for retail / client-exact (shim-only binaries)')
        if self.read_only:
            why = readonly.refusal(self.inst, args)
            if why:
                raise SystemExit(f'e2e --read-only: {why}')
            _, problems = readonly.lift_instance(self.inst.name, log=self.note)
            if problems:
                raise SystemExit(f'e2e --read-only: a leftover deny could not be lifted: {"; ".join(problems)}')
            # the copy verified by content against the shared data (a stale or damaged copy would change what loads)
            readonly.sync_copy(readonly.shared_data(), data_root, log=self.note)
        restore = not getattr(args, 'no_restore', False)
        # the per-user roots (userroots.py) live as long as the instance: a restoring prepare removes the instance's
        # record of its last launch's (Inst.USER_ROOTS_FILE); without an instance e2e forgets its own
        self.roots_pointer = (os.path.join(self.inst.base, self.inst.USER_ROOTS_FILE) if self.inst.base
                              else os.path.join(os.path.abspath(OUT), 'release' + userroots.POINTER))
        restore_info = self.inst.prepare(restore=restore)
        if restore and not self.inst.base:
            userroots.forget(self.roots_pointer)
        if restore_info and (restore_info['snapshot'] or restore_info['restored'] or restore_info['deleted']):
            self.note(f'instance {self.inst.name}: snapshot={restore_info["snapshot"]}, '
                      f'restored={len(restore_info["restored"])}, deleted={len(restore_info["deleted"])}')
        if restore_info and restore_info.get('overlay_lifted'):
            self.note(f'exe DLLs of the last run lifted off the instance: {", ".join(restore_info["overlay_lifted"])}')
        if self.inst.exe_dlls:
            self.note('exe DLLs (laid over the instance\'s release folder from beside the exe): '
                      + ', '.join(f'{d["file"]} {d["sha256"]}' for d in self.inst.exe_dlls))
        RUN_EXE_DLLS.extend(d for d in self.inst.exe_dlls if d not in RUN_EXE_DLLS)
        # 'tutorial: fresh': TutorialManagerClass::Read_Completed_File (0x6AD4B0) marks every character-creation
        # tutorial step completed (ClassSelectionIntro ... ShipCreationGeometry ... ChooseShard) while tutorial.dat
        # exists, so none of their voice lines play; without it the client runs as on a first start. Only the
        # instance's copy is removed (prepare copies it back for the next run).
        if any(sc.get('tutorial_fresh') for sc in scs):
            tut = os.path.join(self.inst.dir, 'tutorial.dat')
            if self.inst.name and os.path.exists(tut):
                os.remove(tut)
                self.note(f'tutorial: fresh: {tut} removed')
        # The Creator's Avatar<N>.dat (AvatarFileClass 0x78CEE0 reads one for every empty slot of the server's list;
        # the creation pages write one) live in the machine's Common AppData, shared by every client on the host: a
        # file one run left showed as a character in another run's character select (EnB-TestBench #41). The
        # d3d8shot proxy opens them in the run's own folder instead (D3D8SHOT_CREATOR_DIR), empty at the start;
        # 'creator-avatar' writes its file there.
        self.creator_dir = os.path.abspath(os.path.join(self.out, 'creator'))   # the client's cwd is not ours
        os.makedirs(self.creator_dir, exist_ok=True)
        for sc in scs:
            if sc.get('creator_avatar'):
                import avatarfile
                slot, decal, cname = sc['creator_avatar']
                avatarfile.write(slot, decal, cname, self.creator_dir)
                self.note(f'creator-avatar: {avatarfile.path_of(slot, self.creator_dir)}: {cname}, decal {decal}')
        env = dict(os.environ)
        env['D3D8SHOT_CREATOR_DIR'] = self.creator_dir
        # ENB_USER_ROOT, ENB_TEMP_ROOT, ENB_CREATOR_DIR (contract 1.4 C-PRC-8, section 3): set for a kind that
        # honours them (clientrun.USER_ROOT_KINDS, by the window tag this launch gives) or under --binding native,
        # never passed to retail or client-exact
        env.pop(userroots.OVERRIDE, None)
        for line in userroots.apply(env, self.inst.window_tag, self.inst.retail, clientrun.USER_ROOT_KINDS, self.out,
                                    self.creator_dir, restore, self.roots_pointer,
                                    os.environ.get(userroots.OVERRIDE) or None,
                                    native=(self.binding == 'native')):
            self.note(line)
        # ENB_NET_PROFILE=test (contract C-NET-9, section 3): set for a kind that takes the test profile
        # (clientrun.NET_PROFILE_KINDS: EnB-Next's transitional client), or under --binding native with --testserver;
        # a value the caller set is left alone. The effective value goes into result-*.json and the --manifest ('net_profile')
        native_net = self.binding == 'native' and bool(getattr(args, 'testserver', None))
        for line in userroots.net_profile(env, self.inst.window_tag, self.inst.retail, clientrun.NET_PROFILE_KINDS,
                                          native=native_net):
            self.note(line)
        self.net_profile = env.get(userroots.NET_PROFILE)       # the read-only run's check (readonly.check_run)
        # the roots this launch set (only the harness's own values), for the output-files record at close (C4)
        self.user_roots = (env.get('ENB_USER_ROOT'), env.get('ENB_TEMP_ROOT'))
        self.no_restore = not restore
        if getattr(args, 'det', False):     # --det: the clock layer; use_proxy adds the exe's switches (shim only)
            detswitches.turn_on(env)
        # ENB_BACKBUFFER, ENB_GPU_ADAPTER (contract 1.8 C-HST-1, C-HST-6, C-PRC-8, TB-1, TB-3): default ENB_BACKBUFFER to
        # 1280x1024 for native or USER_ROOT_KINDS under --det (preserving caller values), pass through ENB_GPU_ADAPTER
        # if set, and strip both for retail / client-exact.
        for line in userroots.display_config(env, self.inst.window_tag, self.inst.retail, clientrun.USER_ROOT_KINDS,
                                             det=bool(getattr(args, 'det', False)) or detswitches.virtual(env),
                                             native=(self.binding == 'native')):
            self.note(line)
        # record: a person plays, so untagged input passes (the proxy logs it 'input: untagged ...')
        self.record = bool(getattr(args, 'record', False))
        self.results = []       # the scenarios' results, failed at close by a session-wide finding (the Miles guard)
        self.held = set()       # keys a keydown step holds down (clientrun.post_keys); let go at a scenario's end
        self.short = []         # the pilot's last presses that turned too little (Pilot.lazy)
        if self.binding == 'native':
            self.proxy = self.inst.use_native(env, self.out, input=True, tag=not self.record)
            if getattr(args, 'draw_proxy', False):      # removed at close, as the shim's proxy is
                self.proxy = self.inst.use_draw_proxy(env, self.out)
                self.draw_proxy = {'sha256': clientrun_sha256(self.proxy)}      # in every result and the manifest
                self.note(f'draw proxy: {self.proxy}, sha256 {self.draw_proxy["sha256"]}')
        else:
            self.proxy = self.inst.use_proxy(env, self.out, input=True, tag=not self.record)
        self.clock_virtual = detswitches.virtual(env)    # wait-since by the virtual clock (since_frame)
        self.window_tag = env.get('D3D8SHOT_TITLE_TAG') or None      # the title bar's build tag (clientrun.window_tag)
        if self.inst.det_switches:
            self.note(f'D3D8SHOT_CLOCK={env["D3D8SHOT_CLOCK"]}; {self.inst.det_switches}')
        # test-plan C2: the Miles calls to audio.jsonl (audiolog.py reads it); off unless --audio / ENB_E2E_AUDIO=1
        self.audio = bool(getattr(args, 'audio', False)) or os.environ.get('ENB_E2E_AUDIO') == '1'
        import clientrun
        self.audio_observer = bool(getattr(args, 'audio_observer', False))
        if self.audio_observer and self.binding != 'native':
            self.elog.close()
            raise SystemExit(observer_refusal(args))
        if self.binding == 'native':
            self.audio_proxy, why = self.audio_observer, None       # the observer: the passive proxy, an experiment
            if self.audio:
                env['MSS32LOG_FILE'] = os.path.join(self.out, 'audio.jsonl')     # the client's own log
        else:
            self.audio_proxy, why = audio_proxy_wanted(self.audio, self.clock_virtual, self.inst.name,
                                                       clientrun.AUDIO_PROXY)
        if why:
            self.note(why)
        if self.audio_observer:
            self.inst.use_audio_log(env, os.path.join(self.out, audiolog.OBSERVER_NAME), passive=True)
            self.note(f'AUDIO-OBSERVER: the passive mss32log proxy in the instance, its log {audiolog.OBSERVER_NAME} '
                      f'(MSS32LOG_PASSIVE=1); the client\'s own audio log, with --audio, stays MSS32LOG_FILE; an '
                      f'experiment, never a gate result')
        elif self.audio_proxy:
            self.inst.use_audio_log(env, os.path.join(self.out, 'audio.jsonl') if self.audio else None)
        # test-plan C16: the Bink calls to movie.jsonl (movielog.py reads it); off unless --movie / ENB_E2E_MOVIE=1,
        # and without it no DLL of ours is added
        self.movie = bool(getattr(args, 'movie', False)) or os.environ.get('ENB_E2E_MOVIE') == '1'
        if self.movie:
            if self.binding == 'native':
                raise SystemExit('e2e: --movie is the shim\'s binkw32.dll proxy: no native movie layer yet')
            self.inst.use_movie_log(env, os.path.join(self.out, 'movie.jsonl'))
        miles_env(env, self.out, self.audio_proxy, passive=self.audio_observer)
        self.trigger = os.path.join(self.out, 'trigger.txt')
        # input and shots by frame (framesched.py): under the clock layer, or ENB_E2E_FRAMES=1
        self.sched = None
        self.gadget_waits = []      # [name, seconds, how it ended] of the scenario running (_wait_enabled)
        if framesched.wanted(env) and not self.record:
            self.sched = framesched.Schedule(self.out, env, file_backed=(self.binding == 'native'))
            env.update(self.sched.env())
        # a native client on the real clock: its input goes through its queue too (C-INP-1), at once and never held
        self.live_queue = None
        if not self.sched and self.binding == 'native':
            self.live_queue = livequeue.LiveQueue(self.out)
            env.update(self.live_queue.env())
        # 'alive S presenting' without the frame schedule: the frame map alone (no queue, its limit left 0: no hold)
        self.counter = None
        if not self.sched and not self.live_queue and any(st.get('presenting') for sc in scs for st in sc['steps']):
            self.counter = framesched.Schedule(self.out, env)
            env['D3D8SHOT_FRAMEMAP'] = self.counter.name
        # T-CORE-0 (_det_idle_nomovie): skip the start-up movie natively under --binding native (C-ACT-2, section 14)
        if self.binding == 'native' and any(sc['name'] == '_det_idle_nomovie' for sc in scs):
            if len(scs) > 1:
                raise RuntimeError('_det_idle_nomovie cannot share a session with other scenarios '
                                   '(ENB_NO_MOVIE=1 applies to the whole process; use --separate)')
            env.setdefault('ENB_NO_MOVIE', '1')
            self.note(f'native: ENB_NO_MOVIE={env["ENB_NO_MOVIE"]} (T-CORE-0 _det_idle_nomovie)')
        self.shot_frames = {}           # shot NAME -> the newest frame before its step (expect-ink reads a newer one)
        # under the virtual clock the logs' ticks are virtual: a result bounds its scenario in frames (baseline.py)
        self.virtual = env.get('D3D8SHOT_CLOCK') in ('virtual', 'virtual-fast')
        # the camera channel (camchan.py): shared memory, no file per publication; camera.txt at close
        self.camera = camchan.CameraChannel()
        env.update(self.camera.env())
        # --panels (test-plan C17, minimal: WB-03): the panels' requests answered by a local host of ours on loopback
        # (panelhost.py, panelhost.jsonl), the engine's calls logged by the proxy (d3d8shot_panel.c, panels.jsonl);
        # the proxy refuses the browser engine if it cannot point it there, so no request leaves loopback
        self.panelhost = panel_setup(env, args, self.out)
        if self.panelhost:
            self.note(f'panels: D3D8SHOT_PANELPROXY={env["D3D8SHOT_PANELPROXY"]} (panelhost.jsonl, panels.jsonl)')
        env.update(D3D8SHOT_DRAWLOG='1')    # every shot also writes shot_NAME_<frame>.json, its draw log (test-plan C3)
        # the scenarios' frames: headers (fixed-frame shots), the session's
        frames = sorted({f for sc in scs for f in sc.get('frames') or []})
        if frames and not env.get('D3D8SHOT_FRAMES'):
            env['D3D8SHOT_FRAMES'] = ','.join(map(str, frames))
        env.update(D3D8SHOT_TRIGGER=self.trigger,
                   D3D8SHOT_MAX=str(3000 if self.record else 20 * len(scs) + len(frames)))
        # the draws-stable event wait-quiet proxy waits on (d3d8shot.c Stable_Present); ENB_E2E_STABLE overrides
        env.update(D3D8SHOT_STABLE=os.environ.get('ENB_E2E_STABLE', STABLE))
        if os.environ.get('ENB_E2E_STABLE_TRACE') == '1':
            env.update(D3D8SHOT_STABLE_TRACE=os.path.join(self.out, 'stable.txt'))
        self.messages = args.messages or any(sc['messages'] for sc in scs)
        # --testserver: the 'antprox' source is the test server's log of every message (tools/testserver)
        self.stderr_path = os.path.join(self.out, 'client-stderr.txt')
        # why the client's stderr is not in stderr_path (None: it is): retail and client-exact keep their launch as it
        # was; antprox starts the client with its own handles, so the client's stderr is in antprox.out
        self.stderr_not_ours = None
        self.client_proc = None         # the client's Popen when e2e started it (the test server's launch)
        self.client_handle = None       # else a process handle of our own, for its exit code
        server_log = 'testserver.log' if getattr(args, 'testserver', None) else 'antprox.out'
        files = {'antprox': os.path.join(self.out, server_log), 'stubs': self.inst.log,
                 'proxy': self.sched.stamps if self.sched else os.path.join(self.out, 'd3d8shot.log')}
        if self.messages:
            files['msg'] = os.path.join(self.out, 'messages.log')
        if self.audio:                  # the 'audio' source: named sounds' open / start / stop / end / close
            files['audio'] = os.path.join(self.out, 'audio.jsonl')
        self.note(f'session of {len(scs)}: {", ".join(sc["name"] for sc in scs)}; exe {self.inst.src_exe}, '
                  f'instance {self.inst.name}, binding {self.binding}, out {self.out}')
        client_args = (['-HARNESS'] if self.binding == 'native' else []) + (['-ENABLE_MESSAGES'] if self.messages else [])
        if self.messages:
            self.note(f'message port {clientrun.message_port(env, self.out)} (msgport.txt: the client\'s)')
        if self.read_only:
            self.inst.before_launch = self._deny      # testserver.start calls it after its last write, before launch
        import rampguard
        self.ramp_since = time.time()
        self.ramp_guard = rampguard.ensure(self.note)   # the client writes its gamma ramp to the user's display: put back at once
        if getattr(args, 'testserver', None):
            import importlib.util
            front_fn = front_starter(args, self.out)
            spec = importlib.util.spec_from_file_location(
                'testserver_run', os.path.join(os.path.dirname(HERE), 'testserver', 'run.py'))
            testserver = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(testserver)
            if self.inst.retail:
                # retail and client-exact: no handle given, as before (their stored baselines' launch)
                self.stderr_not_ours = 'retail: its launch is left as it was'
                self.a, self.pid, _ = testserver.start(self.inst, self.out, env, client_args, args.testserver,
                                                       front=front_fn)
            else:
                # the client's stderr (a GUI exe writes there only when it inherits a handle): an early exit's report
                # quotes it (U3a's 'enb: user folder setup failed: ...'). Our copy of the handle closes at once.
                with open(self.stderr_path, 'wb') as stderr:
                    self.a, self.pid, _ = testserver.start(self.inst, self.out, env, client_args, args.testserver,
                                                           stderr=stderr, front=front_fn)
            self.client_proc = getattr(self.a, 'client', None)
            self.front_record = None
            if getattr(self.a, 'front', None):
                self.front_record = front.record(self.a.front)      # the run is an experiment: result-*.json, manifest
                lis = self.a.front.listening
                self.note(f'front antprox pid {self.a.front.pid}: the client\'s DETNET_SERVER {lis["address"]}, global '
                          f'{lis["global"]}, master {lis["master"]}, sector {lis["sector"]} (the test server\'s auth and '
                          f'control ports direct); console antprox.out, logs antprox-logs')
        else:
            if not live_mode(args):
                raise SystemExit('e2e: no server: antprox has no replay server any more (antprox 1.3.0): '
                                 '--testserver SCENARIO (replay is the recorded playback) or --live')
            self.a, self.pid, _ = clientrun.start_antprox(self.inst, self.out, env, client_args, mode=live_mode(args))
        if self.pid and self.client_proc is None:
            # antprox started it: a handle of our own keeps its exit code readable after it ends
            self.client_handle = _open_process(self.pid)
        if not getattr(args, 'testserver', None):
            self.stderr_not_ours = 'antprox'
            self.note('client stderr: in antprox.out, among antprox\'s own lines (antprox starts the client)')
        elif self.stderr_not_ours:
            self.note(f'client stderr: not captured ({self.stderr_not_ours})')
        self.ev = Events(files, log=os.path.join(self.out, 'events.log'),
                         frame=self.sched.frame if self.sched else None,
                         roots=[('exe', self.inst.dir), ('data', os.path.join(os.path.dirname(self.inst.dir), 'Data'))])
        self.ev.on_file_events = self._note_file_events
        self.gate = GateRows(os.path.join(self.out, 'detnet_gate.txt'))
        self.track = (CameraTrack(self.camera, os.path.join(self.out, 'camera-track.txt'), self.ev.t0)
                      if getattr(args, 'camera_track', False) else None)
        self.note(f'{"test server" if getattr(args, "testserver", None) else "antprox"} pid {self.a.pid}, client pid {self.pid}'
                  + (' (the retail client)' if self.retail else '')
                  + f', window tag {self.window_tag or "none"}')
        # the user's desktop (deskguard.py): does the client take the foreground, the focus or the capture, clip the
        # cursor, or show a window on a monitor? one 'desktop:' line a change in e2e.log, the summary at close
        self.desk = None
        if self.pid:
            import deskguard
            self.desk = deskguard.Watch({self.pid}, self.note,
                                        give_back=env.get('D3D8SHOT_DESKTOP', '').lower() == 'off').start()
            # WinMain's own refusal ("already running": its mutex held) is a modal box on the user's screen before
            # any proxy: killed at once, the run fails on the dead client
            clientrun.watch_refused(self.pid, lambda line: (self.note(line), print(line, flush=True)))
        for p in getattr(self.inst, 'stale_killed', []):
            self.note(f'instance {self.inst.name}: a client left running from an earlier run killed (pid {p})')
        if self.retail and self.pid:
            import threading
            threading.Thread(target=clientrun.click_agree,
                             args=(self.pid, 60, env.get('D3D8SHOT_DESKTOP', '').lower() == 'off'),
                             daemon=True).start()
        self.listener = None
        if self.messages and self.pid:
            self.listener = clientrun.start_listener(self.pid, self.out, sum(sc['timeout'] for sc in scs) + 10)
        self.hwnd = None
        self.layout = clientrun.ClientLayout(None)     # the client thread's keyboard layout, once its window is found
        self.mark = 0               # ev.total index of the last input step
        self.mark_time = 0.0
        self.drawn_after = 0        # wait-quiet proxy: a draws-stable line at this event index or later counts
        self.logged_in = False      # a scenario's includes ran in this session
        self.gen_before = []        # the generated stand-ins hit before the first scenario's own steps
        self.marker = None          # does the exe export Stub_Log_Mark? (None: not asked yet)
        self.dead = None
        # db-avatars: the test account's characters before the client could create one
        self.db_start = None
        if live_mode(args) and any(st['op'] == 'db-avatars' for sc in scs for st in sc['steps']):
            self.db_start = set(db_account_avatars(DB_TEST_ACCOUNT))
            self.note(f'db-avatars: account {DB_TEST_ACCOUNT} has avatars {sorted(self.db_start)}')
        self.presents = None        # last: nothing would stop it if this constructor failed after it
        if self.live_queue:
            self.presents = livequeue.Watcher(self.live_queue.frame, self.ev.now,
                                              lambda: self.client_exit_code() is not None).start()

    def _frame_pilot(self, tick, note):
        import clientrun
        client = framepilot.Client(self.sched, self.hwnd, self.camera, tick, self.held, clientrun.key_message)
        return framepilot.FramePilot(client, note, WALK_KEY)

    def _db_avatars(self, name, st):
        """db-avatars: the new characters' rows to db-NAME.sql; the failure text, or None."""
        if self.db_start is None and getattr(self.args, 'testserver', None):
            self.note('  db-avatars: skipped on the test server (its characters are the scenario\'s and the recording\'s)')
            return None
        if self.db_start is None:
            return f'{name}:{st["line"]}: db-avatars needs --live'
        new = sorted(set(db_account_avatars(DB_TEST_ACCOUNT)) - self.db_start)
        if not new:
            return f'{name}:{st["line"]}: db-avatars: account {DB_TEST_ACCOUNT} has no new character'
        path = os.path.join(self.out, f'db-{st["dump"]}.sql')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            for av in new:
                f.write(f'-- avatar {av}\n' + _db_run(db_dump_cmd(av, DB_AVATAR_TABLES)))
        self.note(f'  db-avatars: avatars {new} to {path}')
        return None

    def _note_file_events(self, frame, line):
        """e2e.log, once, when the proxy's first load / write line takes the run as binding (b) (Events.file_events;
        scheduled or not)"""
        self.note(f'  file events: load lines (contract 1.2 C-EVT-6 (b)) from frame {frame} ({line}): CreateFileA '
                  f'lines are no activity from there on')

    def note(self, s):
        self.elog.write(f'{time.strftime("%H:%M:%S")} {s}\n')
        self.elog.flush()

    def alive(self):
        return self.a.poll() is None and bool(self.pid) and _alive(self.pid)

    def client_exit_code(self):
        """The client's exit code, or None while it runs or when it is not known."""
        if self.client_proc is not None:
            return self.client_proc.poll()
        return _exit_code(self.client_handle)

    def exit_report(self):
        """The failure for a session whose client (or server) ended before it expected: the exit code (73 named,
        EnB-Next U3a) and the client's stderr (contract 1.4 C-PRC-8: never a hang or a timeout). Up to
        STDERR_LOG_LIMIT bytes of the stderr go to e2e.log."""
        code = self.client_exit_code()
        if self.client_proc is not None or self.client_handle:
            end = time.monotonic() + EXIT_SETTLE
            while code is None and time.monotonic() < end:     # a client still ending (or a server that ended first)
                time.sleep(0.05)
                code = self.client_exit_code()
        if code is None and self.pid and _alive(self.pid):
            server = 'test server' if getattr(self.args, 'testserver', None) else 'antprox'
            text = f'the {server} exited (exit code {self.a.poll()}); the client still runs'
            self.note(f'EARLY EXIT: {text}')
            return text
        stderr, where, why, cut = None, None, self.stderr_not_ours, False
        if why is None:
            stderr, cut = read_capped(self.stderr_path, STDERR_LOG_LIMIT)
        elif why == 'antprox':
            # the client's lines in antprox.out: those in its own 'enb: ' form (U3a's), from the file's end
            text, _ = read_capped(os.path.join(self.out, 'antprox.out'), STDERR_LOG_LIMIT, tail=True)
            lines = [l for l in text.splitlines() if l.startswith('enb: ')]
            if lines:
                stderr, where = '\n'.join(lines), "its 'enb: ' lines in antprox.out"
            else:
                why = "under antprox it goes to antprox.out, among antprox's own lines; no 'enb: ' line there"
        text = userroots.exit_report(code, stderr, where, why)
        self.note(f'EARLY EXIT: {text}')
        if stderr:
            self.note(f'client stderr ({where or self.stderr_path}):\n' + stderr.rstrip('\n')
                      + (f'\n... (cut at {STDERR_LOG_LIMIT} bytes: the rest in {self.stderr_path})' if cut else ''))
        return text

    def _shots(self, name):
        """[(frame, file)] of the session's shot_NAME_<frame>.bmp|png, by frame."""
        return sorted((int(m.group(1)), f) for f in os.listdir(self.out)
                      for m in [re.match(re.escape(f'shot_{name}_') + r'(\d+)\.(?:bmp|png)$', f)] if m)

    def _ink(self, name, box, seconds=5.0):
        """(bright pixels, path) in BOX (x, y, w, h) of the newest shot_NAME_*.bmp: a pixel counts when its
        brightest channel is at least INK_LEVEL (the UI's text is near white on the dark blue panels). None pixels:
        there is no readable picture."""
        end = time.time() + seconds          # the proxy saves the shot just after it takes the trigger: wait for
        size = -1                             # the file, and for its size to hold still
        while True:
            shots = [x for x in self._shots(name) if x[0] > self.shot_frames.get(name, -1)]   # this step's shot
            path = os.path.join(self.out, shots[-1][1]) if shots else None
            rows = None
            if path:
                try:
                    now = os.path.getsize(path)
                    if now == size:
                        w, h, n, rows = read_shot(path)
                    size = now
                except (OSError, ValueError):
                    rows = None
            if rows is not None:
                break
            if time.time() >= end:
                return None, path
            time.sleep(0.2)
        x0, y0, bw, bh = box
        count = 0
        for y in range(max(0, y0), min(h, y0 + bh)):
            row = rows[y]
            for x in range(max(0, x0), min(w, x0 + bw)):
                if max(row[x * n], row[x * n + 1], row[x * n + 2]) >= INK_LEVEL:
                    count += 1
        return count, path

    def _send(self):
        """How a message reaches the client outside the frame schedule: its queue (native), None: its window."""
        q = getattr(self, 'live_queue', None)
        return q.sender(self.hwnd) if q else None

    def _trigger(self, line, seconds):
        """Writes the proxy's trigger file; True once the proxy took it (deleted it at a Present)."""
        with open(self.trigger + '.tmp', 'w') as f:        # renamed in place: the proxy never reads it half written
            f.write(line + '\n')
        os.replace(self.trigger + '.tmp', self.trigger)
        end = time.time() + seconds
        while time.time() < end and self.alive():
            if not os.path.exists(self.trigger):
                return True
            time.sleep(0.02)
        if os.path.exists(self.trigger):
            os.remove(self.trigger)
            return False
        return True

    def _ui(self):
        """The UI lookup (uilookup.Query) for this session's exe, or None (ENB_E2E_LOOKUP=0, no addresses)."""
        if getattr(self, 'ui', None) is None and os.environ.get('ENB_E2E_LOOKUP', '1') != '0':
            import uilookup
            exe = None if self.retail and not getattr(self.args, 'exe', None) else self.inst.src_exe
            try:
                addr = uilookup.addresses(exe, self.retail)
            except (OSError, RuntimeError) as e:
                self.note(f'gadget lookup off: {e}')
                self.ui = False
                return None
            self.note(f'gadget lookup: KernelClass::Instance {addr["kernel"]:08X}, LoginTaskClass '
                      f'{addr["login"]:08X}, ClientTaskClass {addr["client"]:08X} ({addr["from"]})')
            self.ui = uilookup.Query(self._trigger, self.out, addr, self.alive)
        return self.ui or None

    def _gadget_point(self, st, note):
        try:
            return self._gadget_point_of(st, note)
        except Exception as e:                  # noqa: BLE001 - the lookup must never stop a run: the table's point
            note(f'  gadget {st["gadget"]}: lookup failed ({type(e).__name__}: {e})')
            if st.get('x') is None:
                return st, f'{st["line"]}: gadget {st["gadget"]}: lookup failed, and no gadgets.txt entry'
            return st, None

    def _gadget_point_of(self, st, note):
        """A step naming a gadget -> (the step with its point, failure or None). gadgets.txt's point stays while it
        lies in the looked-up gadget's box (scenarios' expect lines name it); else the lookup's point."""
        import uilookup
        name = st['gadget']
        key = name[1:] if name.startswith('@') else GADGET_KEYS.get(name)
        table = None if name.startswith('@') else (st['x'], st['y'])
        if table and os.environ.get('ENB_E2E_GADGETS') == 'check' and self._ui():
            # the check at every click: the whole manager probed, the entry against it (finds an entry's key)
            dump = self._ui().ask(f'at:{table[0]},{table[1]}', 4, within=60.0)
            at = uilookup.clicked(dump)
            note(f'  gadget-check {name} {table[0]},{table[1]}: ' + (f'@{at["key"]} {uilookup.describe(at)}' if at else
                 'no gadget there' if dump else 'no answer'))
        ui = self._ui() if key else None
        g = None
        if ui:
            g, dump = ui.locate(key)
            if dump is None:
                note(f'  gadget {name}: no answer from the proxy (rebuild it: run_reference.py build)')
            elif g is None:
                note(f'  gadget {name}: no {key!r} among the {len(dump["gadgets"])} gadgets of the '
                     f'{dump["source"]} manager')
            elif not g['front']:
                note(f'  gadget {name}: {uilookup.describe(g)}')
                g = None
            elif not g['enabled'] and not self.sched:
                g = self._wait_enabled(ui, key, name, g, note)
        if g and table and uilookup.inside(g, *table):
            note(f'  gadget {name}: {uilookup.describe(g)}; gadgets.txt\'s {table[0]},{table[1]} inside')
            return st, None
        if g:
            note(f'  gadget {name}: {uilookup.describe(g)}'
                 + (f'; gadgets.txt\'s {table[0]},{table[1]} OUTSIDE it: the lookup\'s point' if table else ''))
            return dict(st, x=g['point'][0], y=g['point'][1]), None
        if table:
            return st, None
        return st, f'{st["line"]}: gadget {name}: not found by the lookup, and no gadgets.txt entry'

    def _wait_enabled(self, ui, key, name, g, note):
        """A disabled gadget takes no click: on the real clock the click waits for it (a page enables its buttons some
        time after it is drawn), about ENABLED_WITHIN s at most, then clicks all the same, as before. Not on scheduled
        frames: there the click's frame is part of the recorded run. The wait is in the result (gadget_waits)."""
        t0, end = time.time(), None
        while end is None:
            if not self.alive():
                end = 'the client or the server ended'
            elif time.time() - t0 >= ENABLED_WITHIN:
                end = 'still disabled'
            else:
                time.sleep(0.1)
                try:
                    now, dump = ui.locate(key)
                except Exception as e:      # noqa: BLE001 - the lookup must never stop a run
                    now, dump, end = None, None, f'lookup failed ({type(e).__name__}: {e})'
                if now and now['front']:
                    g = now
                    end = 'enabled' if g['enabled'] else None
                elif end is None:
                    end = 'no answer from the proxy' if dump is None else 'covered' if now else 'gone'
        seconds = round(time.time() - t0, 1)
        self.gadget_waits.append([name, seconds, end])
        note(f'  gadget {name}: was disabled; {end} after {seconds} s' + ('' if end == 'enabled' else ': clicked all the same'))
        return g

    def _gadgets_check(self, st, note):
        """The gadgets step: the whole manager probed, and every gadgets.txt entry against it."""
        import uilookup
        ui = self._ui()
        try:
            dump = ui.ask('all', st['step'], within=60.0) if ui else None
        except Exception as e:                  # noqa: BLE001 - a check, never a stop
            note(f'  gadgets: lookup failed ({type(e).__name__}: {e})')
            return
        if dump is None:
            note('  gadgets: no answer from the proxy' + ('' if ui else ' (lookup off)'))
            return
        note(f'  gadgets: {os.path.basename(dump["path"])}: {dump["source"]} manager, {len(dump["gadgets"])} '
             f'gadgets, {dump["ms"]} ms')
        for line in gadget_report(dump, st['step']):
            note('    ' + line)

    def run(self, sc):
        ev, cp = self.ev, self.cp
        note = self.note
        fail, standing, standins = None, [], []
        self.gadget_waits = []
        posted = []                 # this scenario's input steps so far (click ... until ... redo K)
        reached_own = False
        start_line = ev.total
        matched = []                # the lines this scenario's waits and expects matched, (t, source, text) (wait-since)
        own_from = 0
        seen = {'stubs': [], 'human': 0, 'marker': False}
        crashed = {'hit': None}     # expect-crash: the expected CRASH: line, once seen

        def on_event(t, src, text):
            if src == 'stubs':
                if text.startswith('MARK '):
                    seen['marker'] = True
                if text.startswith(('STUB first call: ', 'CRASH:')):
                    seen['stubs'].append(text)
            elif src == 'proxy' and text.startswith('input: NOT REPLAYED'):
                seen['human'] += 1
            elif src == 'proxy' and text.startswith('CRASH:'):        # d3d8shot.c Safe_Crash_Log, first chance
                seen['stubs'].append(text)

        ev.flush_repeats()
        ev.mark_epoch()
        ev.add_listener(on_event)
        try:
            first = not self.logged_in
            t_start = ev.now()
            tick_start = gettickcount()
            tick_input = None
            frame_start = None
            if self.sched:                  # scheduled frames, not the frame the client is at: the same every run
                frame_start, self.sched.first = max(self.sched.anchor, self.sched.end), None
            deadline = time.time() + sc['timeout']
            for src in ('stubs', 'proxy'):        # an older stand-in exe's handler; the d3d8shot proxy's (any exe)
                standing.append({'source': src, 'pattern': re.compile('^CRASH:'), 'line': '(always)',
                                 'watch': ev.watch(src, re.compile('^CRASH:'), start_line)})
            note(f'scenario {sc["name"]}' + ('' if first else ' (own steps only: the session is in the world)'))
            ev.add('e2e', f'scenario {sc["name"]}')

            def tick(lease=True):
                """lease=False: a wait that checks its condition first and leases after (framesched.release(seen));
                wait-quiet also sets its cap from the poll before it leases (framesched.wait_cap)"""
                ev.poll()
                if sched and lease:
                    sched.release()     # the hold's limit (framesched.py): inside a wait, the client's frame + lease
                text, hit = standing_check(standing, sc['expect_crash'])
                if hit is not None:
                    crashed['hit'] = hit                # the crash the scenario expects: it ends here, passed
                if text:
                    return text
                if not self.alive():
                    self.dead = self.dead or self.exit_report()
                    return self.dead
                if time.time() > deadline:
                    return f'scenario timeout ({sc["timeout"]:.0f} s)'
                if self.hwnd is None and self.pid:
                    self.hwnd = cp.find_window(self.pid, self.retail)      # retail: not its terms dialog
                    if self.hwnd:
                        note(f'window 0x{self.hwnd:X}')
                    if self.hwnd is not None:
                        self.layout = cp.ClientLayout(self.hwnd)
                        if not self.layout.ready():
                            note(f'keyboard layout: {self.layout.state()}: asked for the US one')
                            return self.layout.ask()
                return None

            sched = self.sched

            def waited(hit):
                if sched:
                    gate = gate_frame(hit) if hit[1] == 'antprox' else None
                    sched.waited(ev.frame_of(hit) if hit[1] == 'proxy' else gate if gate is not None else sched.external())

            def gate_frame(hit, within=2.0):
                """--testserver under the network gate (detnet.c, docs/test-server.md section 9): the last frame the
                client presented before its reads saw a server log line. The line's t= is the virtual ms of the sync
                that served it, and detnet_gate.txt lists each sync that moved bytes as 'FRAMES T ...': the first at
                or after it. None without the file or such a sync (the wait is then rounded as for any other source)."""
                m = re.match(r't=(\d+) ', hit[2])
                if not m or self.gate.read() is None:
                    return None
                t, end = int(m.group(1)), time.time() + within
                while True:                     # detnet writes the sync's line just after the server's answer
                    frames = next((f for f, ms in self.gate.read() if ms >= t), None)
                    if frames is not None or time.time() > end:
                        return frames
                    time.sleep(0.05)

            def since_frame(hit, seconds):
                """wait-since on a test-server line under the network gate: the first frame whose virtual time is
                SECONDS after the line's t= (the virtual ms of the sync that served it), from the newest sync in
                detnet_gate.txt ('FRAMES T ...'): frame FRAMES + k is at the k-th 60 Hz boundary after T. Frames are
                not 1/60 s each everywhere: the loading screen's renders in the packet loop leave the clock
                (detclock.c D3D8SHOT_CLOCK_LOADPRESENT), so counting 60 frames a second from the line would land early
                after a sector entry. None without the file, a t= or the virtual clock (frames counted as before)."""
                m = re.match(r't=(\d+) ', hit[2])
                if hit[1] != 'antprox' or not m or not self.clock_virtual:
                    return None
                rows = self.gate.read()
                if not rows:
                    return None
                return framesched.frame_at_ms(rows[-1][0], rows[-1][1], int(m.group(1)) + seconds * 1000.0)

            def reach(frame, within=600.0):
                """Waits until the client has presented frame FRAME."""
                sched.allow(frame)
                end = time.time() + within
                while sched.frame() < frame:
                    f = tick()
                    if f:
                        return f
                    if time.time() > end:
                        return f'the client did not reach frame {frame} in {within:.0f} s (at {sched.frame()})'
                    time.sleep(0.01)
                return None

            def drain():
                """The scheduled input delivered before a step that reads the client's state."""
                if not sched or not sched.end:
                    return None
                sched.waited(sched.end)     # whether it had to wait or not: the next target must not depend on that
                return reach(sched.end + 2)

            def frame_at(st):
                """A step's own frame ('at', 'after'), None for the default. -> (failure, frame)."""
                spec = st.get('frame')
                if not spec:
                    return None, None
                if not sched:
                    note(f'  {spec["kind"]} {spec["n"]}: no frame schedule, ignored')
                    return None, None
                if spec['kind'] == 'at':
                    return None, spec['n']
                if 'source' not in spec:
                    return None, max(sched.anchor, sched.end) + spec['n']
                end = time.time() + 60
                with sched.waiting():
                    while True:
                        seen = sched.frame()        # before the poll: every line up to it is then read
                        f = tick(lease=False)       # checked first, leased after (as wait_for and wait-quiet)
                        if f:
                            return f, None
                        hit = next((l for l in reversed(ev.lines) if (spec['source'] in ('any', l[1]))
                                    and spec['pattern'].search(l[2])), None)
                        if hit:
                            return None, ev.frame_of(hit) + spec['n']
                        if time.time() > end:
                            return f'{st["line"]}: after: no {spec["source"]} line {spec["pattern"].pattern!r} in 60 s', None
                        sched.release(seen)
                        time.sleep(0.02)

            def wait_for(source, pattern, within, what, watch=None, anchor=True):
                end = time.time() + within
                w = watch or ev.watch(source, pattern, self.mark)
                if sched:
                    sched.enter_wait()
                try:
                    while True:
                        seen = sched.frame() if sched else 0    # before the poll: every line up to it is then read
                        f = tick(lease=False)
                        if f:
                            return f, False
                        if w.hit is not None:
                            note(f'  matched at {w.hit[0]:.1f} s: {w.hit[2][:200]}')
                            matched.append(w.hit)
                            if anchor:
                                waited(w.hit)
                                if sched:
                                    note(f'  anchor frame {sched.anchor} (client at {sched.frame()})')
                            return None, True
                        if time.time() > end:
                            return what, False
                        if sched:
                            sched.release(seen)     # not seen yet: the client may run a lease past what was read
                        time.sleep(0.02)
                finally:
                    if sched:
                        sched.leave_wait()
                    if watch is None:
                        ev.unwatch(w)

            def post(op, st, tag=True, at=None):
                ev.poll()
                self.mark = ev.total
                self.drawn_after = ev.total
                ev.mark_epoch()
                self.mark_time = ev.now()
                if op in ('key', 'keydown', 'keyup'):
                    rest = '+'.join(str(v) for v in st['keys'])
                elif op == 'text':
                    rest = st['text']
                else:
                    rest = f'{st["x"]} {st["y"]}'
                if not sched:
                    cp.post_step(self.hwnd, op, rest, tag=tag, held=self.held, send=self._send())
                    return
                # stray (untagged) too: posted live it would land, and anchor the next wait, at any frame
                target = sched.due(at)
                if sched.late(target):
                    note(f'  LATE: frame {target}, the client at {sched.frame()}: this run\'s frames differ')
                last = sched.input(self.hwnd, cp.plan_step(op, rest, tag, self.held), target)
                note(f'  frames {target}-{last} (client at {sched.frame()})')

            if not self.pid:
                fail = self.dead = 'no client process under antprox'
            steps = sc['steps'] if first else sc['steps'][sc['own']:]
            own_at = sc['own'] if first else 0
            exited = False                  # wait-exit passed: the client is gone, nothing below may ask it for anything
            for k, st in enumerate(steps):
                if fail:
                    break
                if k == own_at:
                    reached_own = True
                    ev.poll()
                    if first and sc['own']:
                        self.gen_before = gen_lines(seen['stubs'])
                        self.logged_in = True
                        note(f'own steps start; {len(self.gen_before)} gen stand-ins hit so far')
                    # the stand-ins' first-call flags start over (the exe's Stub_Log_Mark, through the proxy)
                    if self.marker is not False and self.hwnd is not None:
                        took = self._trigger('mark ' + sc['name'], 5)
                        ev.poll()
                        if self.marker is None:
                            self.marker = took and seen['marker']
                            if not self.marker:
                                note('  no stand-in marker (an exe without Stub_Log_Mark, or a proxy without triggers): '
                                     'later scenarios list only the stand-ins no earlier one hit')
                    own_from = len(seen['stubs'])
                note(f'step {st["line"]}: {st["op"]} {_desc(st)}')
                op = st['op']
                if self.retail and st.get('source') == 'stubs' and op in ('wait-event', 'expect-event', 'expect-no', 'stand-in'):
                    note('  skipped: the retail client writes no stubs.log (a step of ours only)')
                    continue
                if tick_input is None and op in INPUT_OPS:
                    tick_input = gettickcount()
                if op in ('wait-event', 'expect-event'):
                    fail, _ = wait_for(st['source'], st['pattern'], st['within'],
                                       f'{st["line"]}: {op} {st["source"]} {st["pattern"].pattern!r}: not seen within '
                                       f'{st["within"]:.0f} s')
                elif op == 'wait-quiet' and sched:
                    end = time.time() + st['within']
                    src, n = st['source'], framesched.frames_of(st['quiet'])

                    def quiet_so_far():
                        """(the quiet frame from the lines read so far, whether it is drawn)"""
                        at = sched.quiet_frame(ev.src_frames.get(src, ()), n)
                        drawn = src != 'proxy' or not ev.stable_on
                        if not drawn and ev.stable_n >= self.drawn_after:
                            first = next((f for f in ev.stable_frames if f > sched.end), None)
                            if first is not None:
                                drawn, at = True, max(at, first)
                        return at, drawn
                    # drawn: the quiet frame can only move later, so the lease stops short of the step after it
                    # (not before: the draws-stable line needs the client to run on). Each poll decides the quiet
                    # first and sets the cap from it, then leases from the frame decided on (#36's order, leaks):
                    # the limit only rises, so a lease given ahead of the cap could not be taken back
                    ev.poll()
                    at, drawn = quiet_so_far()
                    sched.wait_cap(at if drawn else None)
                    sched.enter_wait()
                    while True:
                        now = sched.frame()             # before the poll: every line up to it is then read
                        fail = tick(lease=False)        # the quiet decided first, the lease after (below)
                        if fail:
                            break
                        at, drawn = quiet_so_far()
                        sched.wait_cap(at if drawn else None)
                        if drawn and now > at:
                            sched.waited(at)
                            note(f'  quiet at frame {at} (client at {now}, last input {sched.end})')
                            break
                        if time.time() > end:
                            fail = (f'{st["line"]}: wait-quiet {src} {st["quiet"]:g}: not quiet within '
                                    f'{st["within"]:.0f} s' + ('' if drawn else ' (no draws-stable line since the input)'))
                            break
                        sched.release(now)              # not quiet yet: a lease past the frame decided on
                        time.sleep(0.01)
                    sched.leave_wait()
                elif op == 'wait-quiet':
                    end = time.time() + st['within']
                    while True:
                        fail = tick()
                        if fail:
                            break
                        since = max(ev.last.get(st['source'], 0.0), self.mark_time)
                        # proxy: also the draws-stable event since the last input (d3d8shot.c Stable_Present), so a
                        # window that opens no file is waited for until it is drawn, not only S seconds
                        drawn = st['source'] != 'proxy' or not ev.stable_on or ev.stable_n >= self.drawn_after
                        if ev.now() - since >= st['quiet'] and drawn:
                            # what ended the wait: the minimum (S after the input), the loading (S after the newest
                            # file open) or the draws-stable event
                            loaded = ev.last_open if st['source'] == 'proxy' else ev.last.get(st['source'], 0.0)
                            ends = {'minimum': self.mark_time + st['quiet'], 'files': loaded + st['quiet']}
                            if st['source'] == 'proxy' and ev.stable_on:
                                ends['drawn'] = ev.stable_at
                            how = max(ends, key=ends.get)
                            if 'drawn' in ends:
                                how += f', drawn at {ev.stable_at:.2f} s'
                            note(f'  quiet at {ev.now():.1f} s (last {st["source"]} line at '
                                 f'{ev.last.get(st["source"], 0.0):.1f} s, input at {self.mark_time:.2f} s; {how})')
                            break
                        if time.time() > end:
                            fail = (f'{st["line"]}: wait-quiet {st["source"]} {st["quiet"]:g}: not quiet within '
                                    f'{st["within"]:.0f} s' + ('' if drawn else ' (no draws-stable line since the input)'))
                            break
                        time.sleep(0.02)
                elif op == 'expect-no':
                    ev.mark_epoch()
                    standing.append(dict(st, watch=ev.watch(st['source'], st['pattern'], self.mark)))
                elif op == 'stand-in':
                    ev.mark_epoch()
                    standins.append(dict(st, watch=ev.watch('stubs', st['pattern'], self.mark)))
                elif op in ACTIONS:
                    if sched and (self.hwnd is None or not self.layout.ready() or not _has_tag_hook(ev)):
                        sched.enter_wait()      # the client's window and the proxy's input hook: the session's start
                        waits = True
                    else:
                        waits = False
                    while self.hwnd is None and not fail:
                        fail = tick()
                        time.sleep(0.02)
                    end = time.time() + 15
                    while not fail and not _has_tag_hook(ev) and time.time() < end:
                        fail = tick()
                        time.sleep(0.02)
                    if not fail and not self.layout.ready():    # asked in tick(): no key before the thread has it
                        end = time.time() + cp.LAYOUT_SECONDS
                        while not fail and not self.layout.ready():
                            fail = tick() or (self.layout.refusal() if time.time() > end else None)
                            time.sleep(0.02)
                        if not fail:
                            note(f'keyboard layout: {self.layout.state()}')
                    if waits:
                        sched.leave_wait()
                    if fail:
                        break
                    if not _has_tag_hook(ev):
                        fail = ('no tagged virtual input (d3d8shot.log has no "tagged input read" line): rebuild the '
                                'proxy, python tools/harness/run_reference.py build')
                        break
                    f, at = frame_at(st)
                    if f:
                        fail = f
                        break
                    if st.get('gadget'):                      # test-plan C7: the point from the client's lookup
                        fail = drain()
                        if fail:
                            break
                        st, f = self._gadget_point(st, note)
                        if f:
                            fail = f
                            break
                    if 'x' in st and 'y' in st:               # a click: inside the client's area?
                        size = _client_size(self.hwnd)
                        if size and (st['x'] >= size[0] or st['y'] >= size[1]):
                            fail = (f'{st["line"]}: {op} at ({st["x"]},{st["y"]}) is outside the client area '
                                    f'{size[0]}x{size[1]}: the scenarios need 1280x1024 (the Render key the client '
                                    f'reads: RenderDeviceWidth / RenderDeviceHeight)')
                            break
                    if op not in ('stray', 'keydown', 'keyup') and not st.get('until'):     # redo K: not a held key
                        posted.append(st)
                    if op == 'stray':                         # a person's input, as the harness's self-test: untagged
                        post('key' if st['what'] == 'key' else 'click', st, tag=False)
                    elif st.get('until') and sched:
                        u = st['until']
                        post(op, st, at=at)
                        end, clicks, step = time.time() + u['within'], 1, framesched.frames_of(u['every'])
                        last_click = sched.end
                        w_until = ev.watch(u['source'], u['pattern'], self.mark)
                        first_mark = self.mark
                        try:
                            while True:
                                due = last_click + step
                                if sched.hold:      # held at the frame before the next click: the line seen or not by then
                                    # The client runs as in a wait, at most LEASE frames past the frame e2e has
                                    # seen, and never past that frame. Allowing due - 1 at once let it run on to
                                    # there when the line came at once, and the limit only rises: past the targets
                                    # of the steps after the match (the anchor is the click, + OFFSET, then + GAP),
                                    # so a step after a shot went out a frame late in every run (sp_nexttarget,
                                    # sp_combat; EnB-TestBench #39). The frames the client draws and gets its input
                                    # at do not change, only how far it may run ahead of e2e.
                                    # The lease alone is not enough under load: the line comes some frames after the
                                    # click and e2e reads it later still, so the client could be 30 past a frame
                                    # well beyond the click + OFFSET the next steps go to (sp_combat's hulk_targeted
                                    # with 10 clients on the host). So the client first stops at the frame before
                                    # those steps (framesched.until_cap) and e2e reads what the frames up to it
                                    # logged (the server is gated on the client's frames: nothing comes while it is
                                    # held) before it lets the client on towards the next click.
                                    cap = min(due - 1, framesched.until_cap(last_click, sched.offset))
                                    for upto in (cap, due - 1):
                                        while w_until.hit is None and sched.frame() < upto and not fail:
                                            sched.lease_to(upto)
                                            fail = tick()
                                            time.sleep(0.01)
                                        if upto == cap < due - 1 and w_until.hit is None and not fail:
                                            settle = time.time() + framesched.SETTLE
                                            while w_until.hit is None and time.time() < settle and not fail:
                                                fail = tick()
                                                time.sleep(0.01)
                                while w_until.hit is None and sched.frame() < due - framesched.LEAD and not fail:
                                    fail = tick()
                                    time.sleep(0.01)
                                if not fail:
                                    fail = tick()
                                if fail or w_until.hit is not None:
                                    break
                                if time.time() > end:
                                    fail = (f'{st["line"]}: {op} until {u["source"]} {u["pattern"].pattern!r}: not seen within '
                                            f'{u["within"]:.0f} s ({clicks} clicks)')
                                    break
                                nxt = due
                                for again in posted[len(posted) - u['redo']:] if u['redo'] else []:
                                    post(again['op'], again, at=nxt)
                                    nxt = sched.end + framesched.frames_of(0.2)
                                post(op, st, at=nxt)
                                last_click = sched.end
                                self.mark = first_mark
                                clicks += 1
                            if w_until.hit is not None:
                                note(f'  matched at {w_until.hit[0]:.1f} s: {w_until.hit[2][:200]}')
                                matched.append(w_until.hit)
                                sched.waited(last_click)     # the click, not when e2e saw its effect
                            note(f'  {clicks} click(s)')
                        finally:
                            ev.unwatch(w_until)
                    elif st.get('until'):
                        u = st['until']
                        post(op, st)
                        first_mark, end, clicks = self.mark, time.time() + u['within'], 1
                        w_until = ev.watch(u['source'], u['pattern'], first_mark)
                        try:
                            while True:
                                self.mark = first_mark
                                f, ok = wait_for(u['source'], u['pattern'], u['every'], None, watch=w_until)
                                if ok or f:
                                    fail = f
                                    break
                                if time.time() > end:
                                    fail = (f'{st["line"]}: {op} until {u["source"]} {u["pattern"].pattern!r}: not seen within '
                                            f'{u["within"]:.0f} s ({clicks} clicks)')
                                    break
                                for again in posted[len(posted) - u['redo']:] if u['redo'] else []:
                                    post(again['op'], again)
                                    time.sleep(0.2)
                                post(op, st)
                                clicks += 1
                            note(f'  {clicks} click(s)')
                        finally:
                            ev.unwatch(w_until)
                    else:
                        post(op, st, at=at)
                elif op in ('pose-mark', 'expect-pose') and sched and FRAME_PILOT:
                    fail = drain()
                    if fail:
                        break
                    fp = self._frame_pilot(tick, note)
                    with sched.manual():
                        fail = fp.start() or fp.still(3.0)
                    if not fail:
                        sched.waited(fp.f)
                        p = fp.pose
                        if op == 'pose-mark':
                            self.pose_mark, self.pose_samples = p, []
                            note(f'  marked at {fp.say(p)} z {p["z"]:.1f} (frame {fp.f})')
                        elif getattr(self, 'pose_mark', None) is None:
                            fail = f'{st["line"]}: expect-pose before any pose-mark'
                        else:
                            v, at = Pilot.change(self.pose_mark, self.pose_samples + [p], st['kind'])
                            note(f'  {st["kind"]} {v:.1f} (min {st["min"]:g}; best at {fp.say(at)} z {at["z"]:.1f}; '
                                 f'now {fp.say(p)} z {p["z"]:.1f}, frame {fp.f})')
                            if v < st['min']:
                                fail = (f'{st["line"]}: expect-pose {st["kind"]} {st["min"]:g}: {v:.1f} '
                                        f'(from {fp.say(self.pose_mark)} to {fp.say(p)})')
                    else:
                        fail = f'{st["line"]}: {op}: {fail}'
                elif op in ('pose-mark', 'expect-pose'):
                    pilot = Pilot(self.hwnd, self.camera, tick, note, self.held, self._send(), self.short)
                    if sched:
                        sched.enter_wait()      # the camera read live: the client runs
                    p = pilot.still(3.0)
                    if sched:
                        sched.leave_wait()
                    if p is None:
                        fail = f'{st["line"]}: {op}: no camera from the proxy (run_reference.py build)'
                    elif op == 'pose-mark':
                        self.pose_mark, self.pose_samples = p, []
                        note(f'  marked at {pilot.say(p)} z {p["z"]:.1f}')
                    elif getattr(self, 'pose_mark', None) is None:
                        fail = f'{st["line"]}: expect-pose before any pose-mark'
                    else:
                        v, at = Pilot.change(self.pose_mark, self.pose_samples + [p], st['kind'])
                        note(f'  {st["kind"]} {v:.1f} (min {st["min"]:g}; best at {pilot.say(at)} z {at["z"]:.1f}; '
                             f'now {pilot.say(p)} z {p["z"]:.1f})')
                        if v < st['min']:
                            fail = (f'{st["line"]}: expect-pose {st["kind"]} {st["min"]:g}: {v:.1f} '
                                    f'(from {pilot.say(self.pose_mark)} to {pilot.say(p)})')
                elif op in ('walk-to', 'face', 'hold', 'pose', 'rdrag') and sched and FRAME_PILOT:
                    fail = drain()              # camera feedback loops, in lock-step with the client (framepilot.py)
                    if fail:
                        break
                    ev.poll()
                    self.mark = ev.total
                    ev.mark_epoch()
                    fp = self._frame_pilot(tick, note)
                    samples = getattr(self, 'pose_samples', None)
                    sample = (lambda p: p is not None and samples is not None and samples.append(p))
                    with sched.manual():
                        fail = fp.start()
                        if not fail and op not in ('hold', 'rdrag', 'pose'):
                            fail = fp.still()
                        if fail:
                            pass
                        elif op == 'rdrag':
                            fail = fp.rdrag(st['x'], st['y'], st['secs'], sample)
                        elif op == 'hold' and 'secs' in st:
                            fail = fp.hold_for(st['vk'], st['secs'], sample)
                        elif op == 'walk-to':
                            fail = fp.walk_to(st['to'][0], st['to'][1], st['tol'], st['within'])
                        elif op == 'face':
                            fail = fp.face(st['to'][0], st['tol'], st['within'])
                        elif op == 'pose':
                            note(f'  pose: {fp.say()} (frame {fp.f})')
                        else:
                            w = ev.watch(st['source'], st['pattern'], self.mark)
                            try:
                                def line_seen(w=w):
                                    ev.poll()
                                    return w.hit is not None
                                fail = fp.hold_until(st['vk'], line_seen, st['within'])
                                if fail:
                                    fail = (f'hold 0x{st["vk"]:X}: no {st["source"]} line {st["pattern"].pattern!r}: '
                                            + fail)
                            finally:
                                ev.unwatch(w)
                    if fail and not fail.startswith(('hold ', 'walk-to', 'face')):
                        fail = f'{st["line"]}: {op}: {fail}'
                    if fp.f is not None:
                        sched.waited(fp.f)
                    self.mark_time = ev.now()
                    ev.poll()
                    self.drawn_after = max(self.mark, ev.input_n + 1)
                elif op in ('walk-to', 'face', 'hold', 'pose', 'rdrag'):
                    fail = drain()              # camera feedback loops: posted live, not by frame
                    if fail:
                        break
                    if sched:
                        sched.enter_wait()      # the client runs while the pilot steers (left below)
                    ev.poll()
                    self.mark = ev.total
                    ev.mark_epoch()
                    pilot = Pilot(self.hwnd, self.camera, tick, note, self.held, self._send(), self.short)
                    samples = getattr(self, 'pose_samples', None)
                    sample = (lambda p: p is not None and samples is not None and samples.append(p))
                    if op not in ('hold', 'rdrag'):
                        pilot.still()
                    if op == 'rdrag':
                        fail = pilot.rdrag(st['x'], st['y'], st['secs'], sample)
                    elif op == 'hold' and 'secs' in st:
                        fail = pilot.hold_for(st['vk'], st['secs'], sample)
                    elif op == 'walk-to':
                        fail = pilot.walk_to(st['to'][0], st['to'][1], st['tol'], st['within'])
                    elif op == 'face':
                        fail = pilot.face(st['to'][0], st['tol'], st['within'])
                    elif op == 'pose':
                        p = pilot.pose()
                        note('  pose: ' + (pilot.say(p) if p else 'no camera from the proxy'))
                    else:
                        w = ev.watch(st['source'], st['pattern'], self.mark)
                        end = time.time() + st['within']
                        try:
                            while w.hit is None and not fail:
                                pilot.key(st['vk'], True)
                                time.sleep(0.03)
                                fail = tick()
                                if not fail and time.time() > end:
                                    fail = (f'hold 0x{st["vk"]:X}: no {st["source"]} line {st["pattern"].pattern!r} '
                                            f'in {st["within"]:g} s')
                        finally:
                            pilot.key(st['vk'], False)
                            ev.unwatch(w)
                    self.mark_time = ev.now()
                    # the step's inputs end before its own end (it waits for the camera to rest): a draws-stable
                    # line after the proxy's newest input line counts (the pointer's moves log none; a pilot step
                    # ends on a button or key line)
                    time.sleep(0.05)
                    ev.poll()
                    self.drawn_after = max(self.mark, ev.input_n + 1)
                    if sched:
                        sched.waited(sched.external())
                        sched.end = max(sched.end, sched.anchor)
                        sched.leave_wait()
                elif op == 'wait-exit':
                    if sched:
                        sched.enter_wait()
                    try:
                        def _check():
                            text, hit = standing_check(standing, sc['expect_crash'])
                            if hit is not None:
                                crashed['hit'] = hit
                            return text, hit
                        def _code():            # a client seen ending gets a moment for its code to be readable
                            end = time.monotonic() + EXIT_SETTLE
                            code = self.client_exit_code()
                            while code is None and (self.client_proc is not None or self.client_handle) \
                                    and time.monotonic() < end:
                                time.sleep(0.05)
                                code = self.client_exit_code()
                            return code
                        fail = wait_exit(st['within'], deadline, ev.poll, _check,
                                         lambda: bool(self.pid) and _alive(self.pid), _code, lambda: self.a.poll(),
                                         lambda: self.dead or self.exit_report(), expect_code=st['code'],
                                         crash_ok=sc['expect_crash'] is not None,
                                         release=(lambda: sched.release()) if sched else None)
                        if fail == 'scenario timeout':
                            fail = f'scenario timeout ({sc["timeout"]:.0f} s)'
                        elif fail and fail.startswith('wait-exit:'):
                            fail = f'{st["line"]}: {fail}'
                    finally:
                        if sched:
                            sched.leave_wait()
                    if fail is None:
                        exited = True
                        self.dead = self.dead or 'the client exited (wait-exit)'
                        note(f'  the client exited (exit code {self.client_exit_code()}), as the step expects')
                elif op == 'alive' and sched:
                    sched.waited(max(sched.anchor, sched.end) + framesched.frames_of(st['seconds']))
                    fail = reach(sched.anchor, st['seconds'] * 3 + 120)
                    if fail and st['presenting'] and fail.startswith('the client did not reach frame'):
                        fail = f'{st["line"]}: client stopped presenting at frame {sched.frame()}'
                elif op == 'alive' and st['presenting']:
                    def running():
                        ev.poll()
                        text, hit = standing_check(standing, sc['expect_crash'])
                        if hit is not None:
                            crashed['hit'] = hit
                        if text:
                            return text
                        if not self.alive():
                            self.dead = self.dead or self.exit_report()
                            return exited_text(st['line'], self.client_exit_code(), self.dead)
                        return tick()
                    fail = alive_presenting(st['seconds'], (self.live_queue or self.counter).frame, running)
                    if fail and fail.startswith('client stopped'):
                        fail = f'{st["line"]}: {fail}'
                elif op == 'alive':
                    end = time.time() + st['seconds']
                    while time.time() < end and not fail:
                        fail = tick()
                        time.sleep(0.05)
                elif op == 'wait-since':
                    fail = tick()
                    if not fail and sched:
                        hit = next((m for m in reversed(matched) if st['source'] in ('any', m[1])
                                    and st['pattern'].search(m[2])), None) or ev.find(st['source'], st['pattern'],
                                                                                   start_line)
                        if hit is None:
                            fail = (f'{st["line"]}: wait-since {st["source"]} {st["pattern"].pattern!r}: no such line '
                                    f'in this scenario')
                        else:
                            by_clock = since_frame(hit, st['seconds'])
                            # a sector entry's free Presents after the newest sync move the target later: computed
                            # again from newer syncs until the client is SINCE_LEAD frames from it (only a load
                            # inside that last stretch could still move it)
                            while by_clock is not None and not fail and sched.frame() < by_clock - SINCE_LEAD:
                                fail = reach(by_clock - SINCE_LEAD)
                                by_clock = since_frame(hit, st['seconds'])
                            # (under the hold reach() lets the client draw up to the frame it waits for, so the
                            # client is held 60 frames before the target while e2e computes it again)
                            sched.waited(by_clock if by_clock is not None
                                         else ev.frame_of(hit) + framesched.frames_of(st['seconds']), exact=True)
                            note(f'  anchor frame {sched.anchor} (client at {sched.frame()})'
                                 + (' by the virtual clock' if by_clock is not None else ''))
                    elif not fail:
                        t = since_time(ev, matched, st['source'], st['pattern'], start_line)
                        if t is None:
                            fail = (f'{st["line"]}: wait-since {st["source"]} {st["pattern"].pattern!r}: no such line '
                                    f'in this scenario')
                        else:
                            late = ev.now() - (t + st['seconds'])
                            if late > SINCE_LATE:
                                fail = (f'{st["line"]}: wait-since {st["seconds"]:g} s: the moment passed {late:.1f} s '
                                        f'ago (the line at {t:.1f} s; a slower step before it)')
                            else:
                                while ev.now() < t + st['seconds'] and not fail:
                                    fail = tick()
                                    time.sleep(0.005)
                                note(f'  at {ev.now() - t:.2f} s after the line at {t:.1f} s')
                elif op == 'gadgets':
                    fail = drain() or tick()
                    if not fail:
                        self._gadgets_check(st, note)
                elif op == 'shot' and sched:
                    fail, at = frame_at(st)
                    if not fail:
                        fail = tick()
                    if not fail:
                        self.shot_frames[st['shot']] = max(self._shots(st['shot']) or [(-1, '')])[0]
                        target = sched.due(at)
                        if sched.late(target):
                            note(f'  LATE: frame {target}, the client at {sched.frame()}: this run\'s frames differ')
                        sched.shot(st['shot'], target)
                        fail = reach(target + 1, 120)
                        if not fail:
                            got = [f for f, _ in self._shots(st['shot']) if f >= target]
                            note(f'  shot {st["shot"]} at frame {target}' if target in got
                                 else f'  shot {st["shot"]}: queued for frame {target}, files {got}')
                elif op == 'shot':
                    fail = tick()
                    if not fail:
                        self.shot_frames[st['shot']] = max(self._shots(st['shot']) or [(-1, '')])[0]
                        if self._trigger(st['shot'], 5):
                            note(f'  shot {st["shot"]} taken')
                        else:
                            note('  shot not taken in 5 s (a proxy without D3D8SHOT_TRIGGER? run_reference.py build)')
                elif op == 'db-avatars':
                    fail = tick()
                    if not fail:
                        fail = self._db_avatars(sc['name'], st)
                elif op == 'expect-ink':
                    n, path, missing = 0, None, None
                    for name in st['shot'].split('+'):      # SHOT+SHOT: the shots' boxes together (a list that
                        k, path = self._ink(name, st['box'])  # may be empty on any one tab, sb_jobs)
                        n += k or 0
                        if k is None:                       # no picture counts as no ink, and must not pass a MAX
                            missing = name
                    most = st.get('max')
                    note(f'  ink {st["shot"]} {",".join(map(str, st["box"]))}: {n} bright pixels (min {st["min"]}'
                         + (f', max {most})' if most is not None else ')'))
                    why = ink_fault(n, st['min'], most, missing)
                    if why:
                        fail = f'{sc["name"]}:{st["line"]}: expect-ink {st["shot"]}: {why} ({path})'
            if not fail and not exited:
                fail = drain()
            if not fail and not exited and self.virtual and sched:     # the frames up to frame_end drawn before anything ends the client
                fail = reach(max(sched.anchor, sched.end), 120)
            if not fail and not exited:
                fail = tick()
            if crashed['hit'] is not None:              # expect-crash: wherever it came, the scenario ends passed
                note(f'  crashed as expected (expect-crash {sc["expect_crash"].pattern!r}): {crashed["hit"][2][:200]}')
            fail = crash_end(sc['expect_crash'], crashed['hit'], fail)
            if not fail:
                for s in standins:
                    hit = s['watch'].hit
                    if hit is not None:
                        fail = f'{STANDIN_HIT} {s["line"]}: {hit[2][:120]}'
                        break
            ev.poll()
            stub_text = seen['stubs']
            gens = gen_lines(stub_text)
            own_text = seen['stubs'][own_from:]
            own = [g for g in gen_lines(own_text) if g not in self.gen_before]
            hand_own = [t[len('STUB first call: POC '):][:80] for t in own_text     # an older stand-in exe's hand ones
                        if t.startswith('STUB first call: POC ') and 'watchdog' not in t]
            crash = [t for t in stub_text if t.startswith('CRASH:')]
            if crash:
                self.dead = self.dead or 'CRASH'
            res = {'name': sc['name'], 'passed': fail is None, 'failure': fail, 'expected_fail': sc['expected_fail'],
                   'gen': gens, 'gen_own': own, 'hand_own': hand_own, 'human_dropped': seen['human'], 'crash': crash[:1],
                   'out': self.out, 'seconds': round(ev.now() - t_start, 1),
                   'tick_start': tick_start, 'tick_input': tick_input, 'tick_end': gettickcount(),
                   'login_failed': fail is not None and first and not reached_own, 'window_tag': self.window_tag,
                   'net_profile': getattr(self, 'net_profile', None),
                   'binding': getattr(self, 'binding', 'shim')}
            if self.gadget_waits:
                res['gadget_waits'] = self.gadget_waits
            if self.virtual:
                res['clock'] = 'virtual'
                if self.sched:
                    res.update(frame_start=frame_start, frame_input=self.sched.first,
                               frame_end=max(self.sched.anchor, self.sched.end))
            if sc['expect_crash']:
                res['expect_crash'] = sc['expect_crash'].pattern
            if crash and self.inst.map and os.path.exists(self.inst.map):
                import symbolize
                syms = symbolize.load(self.inst.map)
                res['crash_at'] = [f'{v:08X} {symbolize.name_of(syms, v)}' for v in symbolize.crash_addrs(crash[0])[:5]]
            if getattr(self, 'front_record', None):
                res['front'] = self.front_record
            if getattr(self, 'audio_observer', False):
                import clientrun
                res['audio_observer'] = audiolog.observer_record(clientrun.AUDIO_PROXY)     # an experiment (baseline.py)
            if getattr(self, 'draw_proxy', None):
                res['draw_proxy'] = self.draw_proxy
            note(f'result: {json.dumps(res)}')
            with open(os.path.join(self.out, f'result-{sc["name"]}.json'), 'w', encoding='utf-8') as f:
                json.dump(res, f, indent=1)
            self.results.append(res)
            return res
        finally:
            if self.held and self.hwnd is not None:      # a scenario that failed between its keydown and keyup
                note('  let go of ' + ', '.join(f'0x{vk:02X}' for vk in sorted(self.held)))
                cp.post_keys(self.hwnd, [(vk, True) for vk in sorted(self.held)], self.held, tag=True,
                             send=self._send())
            for s in standing:
                ev.unwatch(s['watch'])
            for s in standins:
                ev.unwatch(s['watch'])
            ev.remove_listener(on_event)
            ev.flush_repeats()

    def _deny(self):
        """--read-only: the install's snapshot, then the deny (readonly.apply) on the data copy, the instance's
        release\\ and Data\\, authlogin.log allowed. The instance's junctions must all lead into the copy."""
        import readonly
        data = os.path.join(self.inst.base, 'Data')
        bad = readonly.junction_problems(data, self.inst.data_root)
        if bad:
            raise SystemExit(f'e2e --read-only: {"; ".join(bad[:5])}')
        self.ro_protected = [self.inst.data_root, self.inst.dir, data]
        # ENB_CREATOR_DIR is read-only to the client (C-PRC-8): its snapshot and the write-probe check cover it; it is
        # not ACL-denied (the run folder is outside the instance's canonical paths a lost journal is recovered from)
        # the probe check also covers the shared data itself (a write into it, directly or through a junction that
        # leads there at any time): never denied, but never written either
        self.ro_probe_protected = self.ro_protected + [self.creator_dir, readonly.shared_data()]
        self.ro_snap_roots = [('exe', self.inst.dir), ('data', data), ('creator', self.creator_dir)]
        t = time.time()
        self.ro_host_before = readonly.host_state()
        self.ro_before = readonly.snapshot(self.ro_snap_roots)
        self.note(f'read-only: the install snapshot: {len(self.ro_before)} entries ({time.time() - t:.1f} s)')
        # C-PRC-8: release\\authlogin.log is allowed only for an instance that holds authlogin.dll; without it a write
        # of the file is an instance write like any other
        auth = readonly.allowed_files(self.inst.base, self.inst.dir)
        self.ro_entry = readonly.apply(self.inst.name, self.ro_protected, auth, forbid=[readonly.shared_data()],
                                       log=self.note)
        self.note(f'read-only: denied: the data copy, release\\, Data\\ ({readonly.DENY_SPEC}); allowed: '
                  + (f'{readonly.AUTHLOGIN_REL} (C-PRC-8)' if auth else
                     'nothing (the instance holds no authlogin.dll, C-PRC-8)'))

    def _lift(self):
        """--read-only: the install's snapshot after the run (the client dead), then the deny lifted."""
        import readonly
        if self.ro_entry is None:
            return
        if self.pid and _alive(self.pid):
            self.inst.kill_stale()
        try:
            self.ro_after = readonly.snapshot(self.ro_snap_roots)
        except OSError as e:
            self.ro_after = None
            self.note(f'read-only: the snapshot after the run failed ({e})')
        problems = readonly.lift(self.ro_entry, readonly._journal_path(self.inst.name), log=self.note)
        line = ('read-only: the deny lifted' if not problems
                else f'read-only: LIFT INCOMPLETE ({"; ".join(problems)}): python tools/harness/readonly.py lift')
        self.note(line)
        print(line, flush=True)
        self.ro_entry = None
        try:
            self.ro_host_after = readonly.host_state()
        except OSError as e:
            self.ro_host_after = None
            self.note(f'read-only: the host state after the run failed ({e})')
        self.ro_lifted = not problems

    def _repoint(self):
        """--read-only, after the checks: the instance's junctions back on the shared data (--keep, and the next run,
        find it as a normal one). Never before _readonly_check: its write-probe check reads the junctions."""
        if not getattr(self, 'ro_lifted', False):
            return
        try:
            moved = self.cp.repoint_data(self.inst.base)
            self.note(f'read-only: {len(moved)} junction(s) of the instance pointed back at the shared data')
        except (OSError, SystemExit) as e:
            self.note(f'read-only: the junctions not pointed back ({e}); the next prepare does it')

    def _readonly_finish(self):
        """--read-only at close: the checks, then the junctions pointed back (in that order)."""
        try:
            self._readonly_check()
        finally:
            self._repoint()

    def _readonly_check(self):
        """--read-only: the run's checks (readonly.check_run) after the outfiles record; RUN\\readonly.json."""
        import readonly
        if not getattr(self, 'ro_snap_roots', None):
            return
        after = getattr(self, 'ro_after', None)
        res = readonly.check_run(self.out, self.ro_before, after if after is not None else {},
                                 self.inst.dir, self.ro_probe_protected, user_root=self.user_roots[0],
                                 ignore=readonly.snapshot_ignore(self.inst.dir),
                                 host_before=getattr(self, 'ro_host_before', None),
                                 host_after=getattr(self, 'ro_host_after', None),
                                 test_profile=getattr(self, 'net_profile', None) == userroots.NET_PROFILE_VALUE)
        # C-PRC-8's exception: whether authlogin.dll wrote its log through the explicit allow ([size, mtime, sha256])
        res['authlogin_log'] = (after or {}).get('exe/' + readonly.AUTHLOGIN_REL.split('/', 1)[1])
        if after is None:
            res['pass'] = False
            res['snapshot_diff'].insert(0, 'the snapshot after the run was not taken')
        with open(os.path.join(self.out, 'readonly.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(res, f, indent=1)
        self.ro_result = res
        READONLY_RESULTS.append(res['pass'])
        line = readonly.summary(res)
        self.note(line)
        print(line, flush=True)

    def _record_outfiles(self):
        """The output-files record (outfiles.py, test plan C4): what the client wrote under the per-user roots this
        launch set, and what it wrote, changed or removed in the instance against its pristine snapshot, as
        RUN\\outfiles.json with every file it lists (user, temp and instance) copied under RUN\\outfiles\\<root>\\.
        After the client is gone and the harness's own DLLs are back; a failure is noted, never the run's."""
        import outfiles
        user, temp = getattr(self, 'user_roots', (None, None))
        try:
            got = outfiles.snapshot(self.out, user_root=user, temp_root=temp, instance_base=self.inst.base,
                                    exe_dlls=[d['file'] for d in self.inst.exe_dlls],
                                    no_restore=getattr(self, 'no_restore', False),
                                    movie=getattr(self, 'movie', False),
                                    det=bool(getattr(self.args, 'det', False)))
            self.note(outfiles.summary_line(got))
        except Exception as e:      # noqa: BLE001: advisory, never fails the session
            self.note(f'outfiles (C4): not recorded ({type(e).__name__}: {e})')

    def _record_ramp(self):
        """RUN\\ramp.json (rampcheck.py, test plan RD-06): the display's gamma ramp changed while this client ran, and the
        functions for it that the build names. A failure is noted, never the run's."""
        if not self.pid:
            return
        try:
            import rampcheck
            src = self.inst.src_exe
            files = [src] + [os.path.join(os.path.dirname(src), d['file']) for d in self.inst.exe_dlls]
            got = rampcheck.record(self.out, self.pid, self.binding, self.retail, files, self.ramp_guard,
                                   self.ramp_since)
            self.note(f'ramp (RD-06): {rampcheck.judge(got)[1]}')
        except Exception as e:      # noqa: BLE001: a record beside the run, never fails the session
            self.note(f'ramp (RD-06): not recorded ({type(e).__name__}: {e})')

    def close(self):
        if self.track:
            self.track.stop()
        if getattr(self, 'presents', None):
            try:
                got = self.presents.stop(self.out)
                if got and got['first']:
                    self.note(f'presents (livequeue.py): {livequeue.measure(got)}, poll at most {got["poll_ms"]} ms')
            except OSError as e:
                self.note(f'presents (livequeue.py): not written: {e}')
        if getattr(self, 'desk', None):
            line = self.desk.stop()
            self.note(line)
            print(line, flush=True)
        if self.pid:
            subprocess.run(['taskkill', '/F', '/PID', str(self.pid)], capture_output=True)
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(self.a.pid)], capture_output=True)
        front.stop(getattr(self.a, 'front', None))      # --front antprox: by its PID
        # wait for the client to be gone (it can still map d3d8.dll a second after taskkill), at most 15 s
        end = time.time() + 15
        time.sleep(1)
        while self.pid and _alive(self.pid) and time.time() < end:
            time.sleep(0.25)
        if self.client_handle:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self.client_handle))
            self.client_handle = None
        for line in fail_miles_realtime(self.out, self.results):     # the client is dead: its guard file is final
            self.note(line)
            print(line, flush=True)
        if getattr(self, 'audio_observer', None):
            for line in fail_audio_observer_silent(self.out, self.results):
                self.note(line)
                print(line, flush=True)
        if getattr(self, 'draw_proxy', None):
            for line in fail_draw_proxy_silent(self.out, self.results):
                self.note(line)
                print(line, flush=True)
        # --read-only: lifted before any of the harness's own cleanup writes into the instance
        self._lift()
        if getattr(self, 'panelhost', None):
            self.panelhost.close()
        # the client's last camera publication, as the camera.txt the runs keep (baseline.py LOGS)
        self.camera.save(os.path.join(self.out, 'camera.txt'))
        self.camera.close()
        while self.proxy and os.path.exists(self.proxy):
            try:
                os.remove(self.proxy)
            except PermissionError:
                if time.time() >= end:
                    raise
                time.sleep(0.25)
        if self.audio_proxy:
            try:
                self.inst.unuse_audio_log()
            except PermissionError:
                # a client still holds the instance's Mss32.dll: one this session did not start (a relaunch by the
                # Program Compatibility Assistant), or its own not dead yet: killed, then the DLL put back
                stale = self.inst.kill_stale()
                self.note(f'CLOSE: Mss32.dll in use; killed client(s) {stale} of instance {self.inst.name}')
                try:
                    self.inst.unuse_audio_log()
                except PermissionError as e:
                    self.note(f'CLOSE: the real Mss32.dll not put back ({e}); prepare() restores it next run')
        if self.movie:
            try:
                try:
                    self.inst.unuse_movie_log()
                except PermissionError:
                    stale = self.inst.kill_stale()      # as for Mss32.dll above
                    self.note(f'CLOSE: binkw32.dll in use; killed client(s) {stale} of instance {self.inst.name}')
                    self.inst.unuse_movie_log()
            except OSError as e:
                self.note(f'CLOSE: the real binkw32.dll not put back ({e}); prepare() restores it next run')
        if self.inst.name:
            # 90 s: any client.exe starting from the instance that no harness started is killed (relaunch_guard.log)
            self.cp.guard_relaunch(self.inst.base, log=os.path.join(self.out, 'relaunch_guard.log'))
        self.cp.stop_listener(self.listener, self.inst, self.out if self.messages else None)
        self.ev.poll()
        self.note(self.ev.loads.summary())
        self.ev.close()
        self.gate.close()
        if self.sched:
            self.sched.close()
        if getattr(self, 'live_queue', None):
            self.live_queue.close()
        if getattr(self, 'counter', None):
            self.counter.close()
        if os.path.exists(self.inst.log):
            shutil.copyfile(self.inst.log, os.path.join(self.out, 'stubs.log'))
        self._record_outfiles()
        self._record_ramp()
        if self.read_only:
            self._readonly_finish()
        for name in sorted(os.listdir(self.out)):
            if name.endswith('.bmp'):
                import bmp2png
                bmp = os.path.join(self.out, name)
                w, h, rows = bmp2png.read_bmp(bmp)
                bmp2png.write_png(bmp[:-4] + '.png', w, h, rows)
                os.remove(bmp)
        self.elog.close()


def panel_setup(env, args, out):
    """--panels (test-plan C17, minimal): panelhost.py's listener started in OUT and the proxy's two variables set in
    ENV; the Host, or None. Without --panels both variables are taken out of ENV (one inherited from the shell would
    turn the proxy's capture on, and with it its refusal of the browser engine)."""
    if not getattr(args, 'panels', False):
        env.pop('D3D8SHOT_PANELLOG', None)
        env.pop('D3D8SHOT_PANELPROXY', None)
        return None
    import panelhost
    host = panelhost.Host(out, [panelhost.Rule(*r) for r in getattr(args, 'panel_redirect', None) or []])
    port = host.start()
    env.update(D3D8SHOT_PANELLOG='1', D3D8SHOT_PANELPROXY=f'127.0.0.1:{port}')
    return host


def live_mode(args):
    """antprox's arguments for --live (a live server in place of the test server), else None."""
    if not getattr(args, 'live', None):
        return None
    return ['/SERVER:' + args.live, '/NET7BIN:' + args.net7bin, '/OPCODES'] + list(getattr(args, 'antprox_arg', None) or [])



def front_starter(args, out):
    """--front antprox[:EXE]: a function (ready, env) for testserver.start that starts antprox in front of the test
    server and points the client's detnet environment at it (front.py), its Popen returned; None without --front.
    --antprox-arg's switches go to this antprox."""
    value = getattr(args, 'front', None)
    if not value:
        return None
    import clientrun
    exe = front.parse_spec(value) or clientrun.antprox_exe()
    extra = list(getattr(args, 'antprox_arg', None) or [])

    def start(ready, env):
        proc, listening = front.start(exe, ready, out, extra, to_job=clientrun.to_job)
        front.point_client(env, ready, listening)
        return proc
    return start

_REC_INPUT = re.compile(r'input: untagged (?:mouse 0x(20[1-9])|key 0x([0-9A-Fa-f]+))(?: at (-?\d+), (-?\d+))?')
# every button message d3d8shot logs (In_Take: all but WM_MOUSEMOVE): the downs get a shot, the double-clicks
# (0x203 / 0x206 / 0x209) and the ups (0x202 / 0x205 / 0x208: where a drag let go) are rows of their own
_REC_BUTTON = {'201': 'click', '202': 'up', '203': 'dblclick', '204': 'rclick', '205': 'rup', '206': 'rdblclick',
               '207': 'mclick', '208': 'mup', '209': 'mdblclick'}
_REC_PACKET = re.compile(r'\b(received|sent) ([A-Z][A-Z0-9_]{3,})')
_REC_NOISE = re.compile(r'KEEP_?ALIVE|TIME_REQUEST|CLIENT_SET_TIME|DEBUG|PING|STARBASE_AVATAR_CHANGE|OP_[23]')


def record(args):
    """A person plays one session (--live: against a live server). Every button message (down, up, double-click)
    and key-down the proxy logs is a row; a left or right button-down is followed by a back-buffer shot (shot_click_NNNN_*.png). The session is written as
    recorded.txt: each input with the packets that followed it. The source for new scenarios and gadgets.txt."""
    s = Session(args, [{'name': 'record', 'messages': True, 'timeout': 86400}])
    print(f'e2e record: play in the client window; close the client (or Ctrl+C here) to end. Logs: {s.out}',
          flush=True)
    rows = []                                   # [time, input, {(direction, packet): count}, shot name, pose]
    state = {'pose': None, 'pilot': None}
    track = open(os.path.join(s.out, 'track.txt'), 'w', encoding='utf-8', newline='\n')

    def where():
        p = state['pose']
        return f'at {p["x"]:.1f},{p["y"]:.1f} yaw {p["yaw"]:.0f}' if p else ''

    def on_line(t, src, text):
        m = _REC_INPUT.search(text) if src == 'proxy' else None
        if m:
            what = (f'key 0x{m.group(2)}' if m.group(2) else
                    _REC_BUTTON[m.group(1)] + f' {m.group(3)},{m.group(4)}')
            rows.append([t, what, {}, '', where()])
            return
        m = re.search(r'Changing room from (-?\d+) to (-?\d+)', text) if src == 'msg' else None
        if m:
            track.write(f'{t:8.2f} room {m.group(1)} -> {m.group(2)}\n')
            rows.append([t, f'(room {m.group(1)}->{m.group(2)})', {}, '', where()])
            return
        m = _REC_PACKET.search(text) if src == 'antprox' else None
        if m and not _REC_NOISE.search(m.group(2)):
            if not rows:
                rows.append([t, '(start)', {}, '', ''])
            k = (m.group(1), m.group(2))
            rows[-1][2][k] = rows[-1][2].get(k, 0) + 1
    # the input line first: a poll reads the files in order, and a packet must not land on the row before the
    # click that caused it
    s.ev.files = dict(sorted(s.ev.files.items(), key=lambda kv: kv[0] != 'proxy'))
    s.ev.add_listener(on_line)
    shot = 0
    try:
        while s.alive() and s.a.poll() is None:
            n = len(rows)
            if state['pilot'] is None and s.pid and s.camera.raw():
                hwnd = s.cp.find_window(s.pid, s.retail)
                if hwnd:
                    state['pilot'] = Pilot(hwnd, s.camera, lambda: None, s.note, send=s._send())
            if state['pilot'] is not None:
                p, last = state['pilot'].pose(tries=1), state['pose']
                if p and (last is None or math.hypot(p['x'] - last['x'], p['y'] - last['y']) > 1.0
                          or abs(_wrap(p['yaw'] - last['yaw'])) > 3.0):
                    state['pose'] = p
                    track.write(f'{s.ev.now():8.2f} {p["x"]:8.1f} {p["y"]:8.1f} yaw {p["yaw"]:7.1f} pitch {p["pitch"]:6.1f}\n')
            s.ev.poll()
            if len(rows) > n and rows[-1][1].split()[0] in ('click', 'rclick'):
                shot += 1
                rows[-1][3] = f'click_{shot:04d}'
                s._trigger(rows[-1][3], 2)
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        track.close()
        s.close()
    path = os.path.join(s.out, 'recorded.txt')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        for t, what, packets, name, at in rows:
            pk = ' '.join(('<' if d == 'sent' else '>') + n + (f'x{c}' if c > 1 else '')
                          for (d, n), c in packets.items())
            f.write(f'{t:8.2f} {what:18s} {name:11s} {at:28s} {pk}\n')
    print(f'e2e record: {len(rows)} inputs, {shot} shots; {path}  (> the client sent, < the server sent)')
    return 0


def crash_place(res):
    """Where a scenario's CRASH: line says the client faulted: the exception code, the faulting instruction and the
    first four return addresses on the stack (not the data address, which moves from run to run), or None."""
    if not res.get('crash'):
        return None
    m = re.match(r'CRASH: code (\w+) at (\w+) \(address \w+\) stack:((?: \w+)*)', res['crash'][0])
    return (m.group(1), m.group(2)) + tuple(m.group(3).split()[:4]) if m else res['crash'][0][:60]


def gettickcount():
    """GetTickCount (ms; the clock of d3d8shot.log and of the audio log's "tick"), None off Windows. A result's
    tick_start / tick_end bound its scenario in a session's logs, tick_input is its first input step's (baseline.py:
    each scenario's audio is cut at the next scenario's first input). Under the virtual clock those are not the
    logs' ticks: the result then says 'clock': 'virtual' and bounds the scenario in frames (frame_end ...)."""
    try:
        import ctypes
        f = ctypes.windll.kernel32.GetTickCount
        f.restype = ctypes.c_uint32
        return int(f())
    except (AttributeError, OSError):
        return None


def run_all(scs, args, report):
    """Runs the scenarios in as few client sessions as their results allow (one, when all pass); report(res) per
    scenario as it ends. Returns the results in order."""
    results, pending, login_failures, places, stop = [], list(scs), 0, {}, None
    while pending:
        if login_failures >= 2:             # the login is broken: six more clients would only say so again
            stop = f'two sessions in a row failed before the world ({results[-1]["failure"][:80]})'
        if stop:
            for sc in pending:
                res = {'name': sc['name'], 'passed': False, 'expected_fail': sc['expected_fail'], 'gen': [],
                       'gen_own': [], 'hand_own': [], 'human_dropped': 0, 'crash': [], 'out': results[-1]['out'],
                       'seconds': 0, 'failure': 'not run: ' + stop}
                results.append(res)
                report(res)
            break
        group = pending[:1] if args.separate else list(pending)
        sess = Session(args, group)
        try:
            for sc in group:
                res = sess.run(sc)
                results.append(res)
                pending.remove(sc)
                report(res)
                login_failures = login_failures + 1 if res.get('login_failed') else 0
                place = crash_place(res)
                if place is not None and place in places:
                    stop = (f'{sc["name"]} crashed at the same place as {places[place]} '
                            f'({(res.get("crash_at") or [place[1]])[0]})')
                elif place is not None:
                    places[place] = sc['name']
                if not keeps_session(res) or sess.dead:
                    break                   # the rest get a fresh client: this one's state is not trusted
        finally:
            sess.close()
    return results


def _desc(st):
    if st['op'] in ('wait-event', 'expect-event', 'expect-no'):
        return f'{st["source"]} {st["pattern"].pattern!r}'
    if st['op'] in ('click', 'rclick', 'move', 'down', 'up'):
        return ((f'gadget {st["gadget"]} ' if st['gadget'] else '') + f'({st["x"]},{st["y"]})'
                + (f' until {st["until"]["source"]} {st["until"]["pattern"].pattern!r}' if st.get('until') else ''))
    if st['op'] == 'wait-quiet':
        return f'{st["source"]} {st["quiet"]:g}'
    if st['op'] == 'wait-since':
        return f'{st["source"]} {st["pattern"].pattern!r} {st["seconds"]:g}'
    if st['op'] in ('walk-to', 'face'):
        return ','.join(f'{v:g}' for v in st['to']) + f' tol {st["tol"]:g}'
    if st['op'] == 'hold' and 'secs' in st:
        return f'0x{st["vk"]:X} for {st["secs"]:g} s'
    if st['op'] == 'rdrag':
        return (f'gadget {st["gadget"]} ' if st['gadget'] else '') + f'({st["x"]},{st["y"]}) for {st["secs"]:g} s'
    if st['op'] == 'expect-pose':
        return f'{st["kind"]} {st["min"]:g}'
    if st['op'] == 'hold':
        return f'0x{st["vk"]:X} until {st["source"]} {st["pattern"].pattern!r}'
    if st['op'] in ('key', 'keydown', 'keyup') or (st['op'] == 'stray' and st.get('what') == 'key'):
        return st['spec'] + (f' until {st["until"]["source"]} {st["until"]["pattern"].pattern!r}'
                              if st.get('until') else '')
    return str(st.get('vk', st.get('text', st.get('seconds', st.get('shot', '')))))


def _client_size(hwnd):
    """The client area (width, height) of hwnd, or None."""
    import ctypes
    import ctypes.wintypes
    r = ctypes.wintypes.RECT()
    if not hwnd or not ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(r)):
        return None
    return r.right - r.left, r.bottom - r.top


def _has_tag_hook(ev):
    return ev.tag_hook or any(s == 'proxy' and 'tagged input read' in t for _, s, t in ev.lines)


EXIT_SETTLE = 5.0       # exit_report: seconds a client seen ending gets for its exit code to be readable
STDERR_LOG_LIMIT = 65536    # exit_report: the most of the client's stderr read into e2e.log


def read_capped(path, limit, tail=False):
    """(text, cut): at most limit bytes of path (its end when tail), decoded leniently; ('', False) when it cannot
    be read. cut: the file is longer."""
    try:
        with open(path, 'rb') as f:
            if tail:
                size = f.seek(0, 2)
                f.seek(max(0, size - limit))
                return f.read(limit).decode('utf-8', 'replace'), size > limit
            data = f.read(limit + 1)
    except OSError:
        return '', False
    return data[:limit].decode('utf-8', 'replace'), len(data) > limit


def _open_process(pid):
    """A handle on pid (PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE), or None: its exit code stays readable
    after it ends while the handle is open."""
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    return k.OpenProcess(0x1000 | 0x100000, False, pid) or None


def _exit_code(handle):
    """The exit code of the process behind handle; None while it runs, or with no handle."""
    if not handle:
        return None
    import ctypes
    code = ctypes.c_ulong()
    if not ctypes.windll.kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code)):
        return None
    return None if code.value == 259 else code.value      # STILL_ACTIVE


def _alive(pid):
    if os.name != 'nt':
        import msglisten
        return msglisten.pid_alive(pid)
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return code.value == 259                     # STILL_ACTIVE


def sent_packets(run_dir):
    """A run folder's events.log -> {scenario: [packet names the client sent, in order]} ('received NAME 0x..' lines
    of antprox.out between the harness's 'scenario NAME' notes). Keep-alives and time requests are left out: their
    count follows the wall clock, not the scenario. Packets the replay server logs in the same millisecond on
    different connections are put in name order: which of the two antprox reads first is a race (2026-11-19: /stop's
    VERB_REQUEST to the sector and MASTER_JOIN came in either order, on retail and on ours, run to run)."""
    out, cur, stamp = {}, None, {}
    skip = ('KEEP_ALIVE', 'KEEPALIVE', 'REQUEST_TIME', 'DEBUG')
    with open(os.path.join(run_dir, 'events.log'), encoding='utf-8', errors='replace') as f:
        for line in f:
            m = re.match(r'\s*[\d.]+ (\S+)\s+(.*)', line)
            if not m:
                continue
            src, text = m.groups()
            if src == 'e2e' and text.startswith('scenario '):
                cur = text.split()[1]
                out.setdefault(cur, [])
            elif src == 'proxy' and cur and re.search(r': mark (\S+)', text) and text.split(': mark ')[1].split()[0] == cur:
                out[cur] = []           # the scenario's first own step: the session's first scenario drops its includes
            elif src == 'antprox' and cur:
                p = re.search(r'(?:(\d\d:\d\d:\d\d\.\d+) \w+ )?connection #(\d+): received (\w+) 0x[0-9a-f]+, '
                              r'(\d+) bytes', text)
                if p and not p.group(3).startswith(skip):
                    item = f'{p.group(3)} {p.group(4)}'
                    lst, at = out[cur], (p.group(1), p.group(2))
                    prev = stamp.get(cur)
                    if at[0] and prev and prev[0] == at[0] and prev[1] != at[1]:
                        k = len(lst)            # into name order among this millisecond's packets
                        while k > prev[2] and lst[k - 1] > item:
                            k -= 1
                        lst.insert(k, item)
                        stamp[cur] = (at[0], at[1], prev[2])
                    else:
                        lst.append(item)
                        stamp[cur] = (at[0], at[1], len(lst) - 1)
                # --live: 'Sending [0x0027] via UDP = received INVENTORY_MOVE' (name_live's, no size); the walk's
                # STARBASE_AVATAR_CHANGE count follows the pilot's closed loops, not the scenario
                p = None if p else re.search(r'Sending \[0x([0-9a-f]+)\] via \w+ = received (\w+)$', text)
                if p and not p.group(2).startswith(skip + ('STARBASE_AVATAR_CHANGE',)):
                    out[cur].append(p.group(2) if p.group(2) != 'OP_' else 'OP_' + p.group(1))
    return out


def run_dirs(arg):
    """A run as compare reads it: one run folder, several joined by ',' (a run whose failure started a fresh
    session wrote one folder per session), or a run manifest (`run --manifest FILE`: every folder it wrote)."""
    if arg.endswith('.json'):
        with open(arg, encoding='utf-8') as f:
            m = json.load(f)
        dirs = []
        for r in m['scenarios']:
            if r.get('out') and r['out'] not in dirs:
                dirs.append(r['out'])
        return dirs
    return [d for d in arg.split(',') if d]


def run_packets(dirs):
    out = {}
    for d in dirs:
        if os.path.exists(os.path.join(d, 'events.log')):
            out.update({k: v for k, v in sent_packets(d).items() if k not in out or v})
    return out


def run_results(dirs):
    """{scenario: its result-NAME.json} over a run's folders (the last folder that has one wins)."""
    out = {}
    for d in dirs:
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if f.startswith('result-') and f.endswith('.json'):
                with open(os.path.join(d, f), encoding='utf-8') as fh:
                    out[f[7:-5]] = json.load(fh)
    return out


def run_shots(dirs):
    """{scenario: [(shot name, bmp path)]} over a run's folders: e2e.log's 'scenario NAME' and '  shot X taken'
    lines give each shot its scenario; the k-th 'shot X taken' is the k-th shot_X_NNNNN.bmp by frame number (.png
    once the session closed: Session.close converts them, bmp2png)."""
    out = {}
    for d in dirs:
        log = os.path.join(d, 'e2e.log')
        if not os.path.exists(log):
            continue
        files = {}
        for f in os.listdir(d):
            m = re.match(r'shot_(.+)_(\d+)\.(bmp|png)$', f)
            if m:
                files.setdefault(m.group(1), []).append((int(m.group(2)), os.path.join(d, f)))
        for v in files.values():
            v.sort()
        used, cur = {}, None
        with open(log, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                m = re.match(r'\S+ scenario (\S+)', line)
                if m:
                    cur = m.group(1)
                    out.setdefault(cur, [])
                    continue
                m = re.match(r'\S+   shot (\S+) (?:taken|at frame \d+)$', line.rstrip('\n'))   # 'at frame N': scheduled
                if m and cur:
                    k = used.get(m.group(1), 0)
                    used[m.group(1)] = k + 1
                    have = files.get(m.group(1), [])
                    if k < len(have):
                        out[cur].append((m.group(1), have[k][1]))
    return out


def read_bmp(path):
    """A d3d8shot shot (an uncompressed 24- or 32-bit BMP) -> (width, height, bytes per pixel, rows top-down)."""
    import struct
    with open(path, 'rb') as f:
        data = f.read()
    if data[:2] != b'BM':
        raise ValueError(f'{path}: not a BMP')
    off, = struct.unpack_from('<I', data, 10)
    w, h, _, bpp, comp = struct.unpack_from('<iiHHI', data, 18)
    if bpp not in (24, 32) or comp not in (0, 3):
        raise ValueError(f'{path}: {bpp}-bit, compression {comp}')
    n = bpp // 8
    stride = (w * n + 3) & ~3
    rows = [data[off + y * stride: off + y * stride + w * n] for y in range(abs(h))]
    if h > 0:
        rows.reverse()                  # bottom-up
    return w, abs(h), n, rows


def read_png(path):
    """A shot as bmp2png.write_png writes it (8-bit RGB, not interlaced) -> (width, height, 3, rows top-down);
    every filter type is undone (bmp2png writes filter 0 only, the fast path)."""
    import struct
    import zlib
    with open(path, 'rb') as f:
        data = f.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError(f'{path}: not a PNG')
    pos, idat, w = 8, [], None
    while pos < len(data):
        n, tag = struct.unpack_from('>I4s', data, pos)
        body = data[pos + 8: pos + 8 + n]
        if tag == b'IHDR':
            w, h, depth, ctype, _, _, inter = struct.unpack('>IIBBBBB', body)
            if depth != 8 or ctype not in (2, 6) or inter:
                raise ValueError(f'{path}: depth {depth}, colour type {ctype}, interlace {inter}')
            bpp = 3 if ctype == 2 else 4
        elif tag == b'IDAT':
            idat.append(body)
        elif tag == b'IEND':
            break
        pos += 12 + n
    raw = zlib.decompress(b''.join(idat))
    stride = w * bpp
    rows, prev = [], bytes(stride)
    for y in range(h):
        ft, line = raw[y * (stride + 1)], raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)]
        if ft:
            cur = bytearray(line)
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                if ft == 1:
                    v = a
                elif ft == 2:
                    v = b
                elif ft == 3:
                    v = (a + b) >> 1
                else:
                    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                    v = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[i] = (cur[i] + v) & 0xFF
            line = bytes(cur)
        rows.append(line)
        prev = line
    return w, h, bpp, rows


def read_shot(path):
    """A shot (.bmp from the proxy, .png after the session) -> (width, height, bytes per pixel, RGB rows top-down)."""
    if path.lower().endswith('.png'):
        return read_png(path)
    w, h, n, rows = read_bmp(path)
    out = []
    for row in rows:
        rgb = bytearray(row)
        rgb[0::n], rgb[2::n] = row[2::n], row[0::n]
        out.append(bytes(rgb))
    return w, h, n, out


INK_LEVEL = 200        # expect-ink: a pixel is ink when its brightest channel reaches this (0-255)


def ink_fault(n, least, most=None, missing=None):
    """What is wrong with N bright pixels (None: nothing). missing: a shot that has no readable picture, which counts as
    0 pixels and must not pass as 'at most'."""
    if n < least:
        return f'{n} bright pixels in the box, fewer than {least}'
    if most is not None and missing:
        return f'no picture of {missing}'
    if most is not None and n > most:
        return f'{n} bright pixels in the box, more than {most}'
    return None


SHOT_GRID = 16          # the shot compare's cells: GRID x GRID
SHOT_TOL = 16           # a cell differs when its mean |difference| per channel (0-255) is above this
SHOT_STEP = 2           # every STEP-th pixel and row is compared
SHOT_MASK = os.path.join(SCN, 'shot_mask.txt')


def load_shot_mask(path=SHOT_MASK):
    """e2e/shot_mask.txt -> [(shot-name glob, rule)], one line each ('#' comments):
        GLOB X0,Y0-X1,Y1   a region that follows the wall clock on either client (a planet turning), left out of the
                           cell compare (client pixels at 1280x1024); rule (x0, y0, x1, y1)
        GLOB mean T        a shot whose content follows the wall clock all over (a recording's playback: ships and
                           effects move): only the frame's mean brightness is compared, within T of 255; rule ('mean', T)
        GLOB skip          not compared at all (retail differs from retail more than any tolerance); rule ('skip',)
        GLOB cells         the plain cell compare (an exception put before a wider mean / skip line); rule ('cells',)
    The first mean / skip / cells line that matches a shot decides; regions apply to the cell compare."""
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding='utf-8') as f:
        for n, line in enumerate(f, 1):
            line = line.split('#')[0].strip()
            if not line:
                continue
            m = re.match(r'(\S+)\s+(\d+),(\d+)-(\d+),(\d+)$', line)
            if m:
                out.append((m.group(1), tuple(int(v) for v in m.groups()[1:])))
                continue
            m = re.match(r'(\S+)\s+(mean\s+[\d.]+|skip|cells)$', line)
            if not m:
                raise ValueError(f'{path}:{n}: GLOB X0,Y0-X1,Y1 | GLOB mean T | GLOB skip | GLOB cells')
            w = m.group(2).split()
            out.append((m.group(1), ('mean', float(w[1])) if w[0] == 'mean' else (w[0],)))
    return out


def mask_for(shot, mask):
    """-> (the regions to leave out, the shot's mean / skip rule or None: the cell compare)."""
    import fnmatch
    rules = [r for g, r in mask if fnmatch.fnmatchcase(shot, g)]
    rule = next((r for r in rules if len(r) != 4), None)
    return [r for r in rules if len(r) == 4], (None if rule == ('cells',) else rule)


def shot_mean(path, step=4):
    """The frame's mean brightness (0-255, every channel, every STEP-th pixel and row)."""
    w, h, n, rows = read_shot(path)
    tot = cnt = 0
    for y in range(0, h, step):
        r = rows[y]
        for c in range(3):
            v = r[c::n * step]
            tot += sum(v)
            cnt += len(v)
    return tot / max(1, cnt)


def shot_diff(path_a, path_b, grid=SHOT_GRID, tol=SHOT_TOL, step=SHOT_STEP, ignore=()):
    """Two back-buffer shots -> {'cells', 'differ' (cells over tol), 'box' (the differing cells' pixel box or None),
    'mean' (the whole image's mean |difference| per channel)}; {'size': ...} when the sizes differ. A cell that
    overlaps a rectangle of ignore (x0, y0, x1, y1) is not counted (load_shot_mask)."""
    wa, ha, na, ra = read_shot(path_a)
    wb, hb, nb, rb = read_shot(path_b)
    if (wa, ha) != (wb, hb):
        return {'size': f'{wa}x{ha} vs {wb}x{hb}', 'cells': grid * grid, 'differ': grid * grid, 'box': None,
                'mean': 255.0}
    cw, ch = -(-wa // grid), -(-ha // grid)
    sums, counts = [0] * (grid * grid), [0] * (grid * grid)
    xs = range(0, wa, step)
    per_cell_x = [0] * grid
    for x in xs:
        per_cell_x[x // cw] += 3
    total = 0
    for y in range(0, ha, step):
        base = (y // ch) * grid
        for i in range(grid):
            counts[base + i] += per_cell_x[i]
        la, lb = ra[y], rb[y]
        if la == lb and na == nb:
            continue
        for x in xs:
            oa, ob = x * na, x * nb
            d = abs(la[oa] - lb[ob]) + abs(la[oa + 1] - lb[ob + 1]) + abs(la[oa + 2] - lb[ob + 2])
            if d:
                sums[base + x // cw] += d
                total += d
    def masked(i):
        x0, y0 = (i % grid) * cw, (i // grid) * ch
        return any(x0 < r[2] and r[0] < x0 + cw and y0 < r[3] and r[1] < y0 + ch for r in ignore)
    bad = [i for i in range(grid * grid) if counts[i] and sums[i] / counts[i] > tol and not masked(i)]
    box = None
    if bad:
        cx = [i % grid for i in bad]
        cy = [i // grid for i in bad]
        box = (min(cx) * cw, min(cy) * ch, min(wa, (max(cx) + 1) * cw), min(ha, (max(cy) + 1) * ch))
    return {'cells': grid * grid, 'differ': len(bad), 'box': box, 'mean': total / max(1, sum(counts))}


def compare_runs(ours, retail, shots=True, grid=SHOT_GRID, tol=SHOT_TOL):
    """ours, retail: lists of run folders. -> [(name, 'SAME' | 'DIFF' | '-', one-line summary, detail lines)], one
    per scenario our run has, in its order. A scenario differs when its verdicts differ (PASS / FAIL / XFAIL; the
    retail run's own failure is the expected result), when the packets it sent differ (name and size, in order),
    or when a shot both runs took differs in some cell (shot_diff)."""
    import difflib
    pa, pb = run_packets(ours), run_packets(retail)
    va, vb = run_results(ours), run_results(retail)
    sa, sb = (run_shots(ours), run_shots(retail)) if shots else ({}, {})
    mask = load_shot_mask() if shots else []
    names = []                          # the run's order: events.log, then e2e.log, then any other result
    for n in list(pa) + list(sa) + list(va):
        if n not in names:
            names.append(n)
    rows = []
    for name in names:
        if name not in vb and name not in pb:
            rows.append((name, '-', 'not in the retail run', []))
            continue
        what, detail = [], []
        ra_, rb_ = va.get(name), vb.get(name)
        if ra_ and rb_ and verdict(ra_) != verdict(rb_):
            def v(r):
                return verdict(r) + (f' ({r["failure"][:70]})' if r.get('failure') else '')
            what.append(f'ours {v(ra_)}, retail {v(rb_)}')
        a, b = pa.get(name, []), pb.get(name, [])
        if a != b:
            d = [l for l in difflib.unified_diff(b, a, 'retail', 'ours', lineterm='', n=1)][2:]
            first = next((l for l in d if l[:1] in '-+'), '')
            what.append(f'packets ours {len(a)}, retail {len(b)} (first {first.strip()})')
            detail += ['packets (- retail, + ours):'] + ['    ' + l for l in d[:12]]
        alike, total = 0, 0
        shot_bad = []
        if shots:
            left = list(sb.get(name, []))
            for shot, path in sa.get(name, []):
                j = next((i for i, (s, _) in enumerate(left) if s == shot), None)
                if j is None:
                    continue
                other = left.pop(j)[1]
                regions, rule = mask_for(shot, mask)
                if rule and rule[0] == 'skip':
                    continue
                total += 1
                if rule:                        # ('mean', T)
                    ma, mb = shot_mean(path), shot_mean(other)
                    if abs(ma - mb) > rule[1]:
                        shot_bad.append(f'{shot} brightness {ma:.0f} vs {mb:.0f}')
                        detail.append(f'shot {shot}: mean brightness ours {ma:.1f}, retail {mb:.1f} (tolerance '
                                      f'{rule[1]:g}); {path}')
                    else:
                        alike += 1
                    continue
                r = shot_diff(path, other, grid, tol, ignore=regions)
                if r['differ']:
                    box = r.get('size') or (f'{r["box"][0]},{r["box"][1]}-{r["box"][2]},{r["box"][3]}')
                    shot_bad.append(f'{shot} {r["differ"]}/{r["cells"]} cells at {box}')
                    detail.append(f'shot {shot}: {r["differ"]} of {r["cells"]} cells differ, box {box}, '
                                  f'mean {r["mean"]:.1f}; {path}')
                else:
                    alike += 1
            if shot_bad:
                what.append('shots ' + '; '.join(shot_bad[:3]) + (' ...' if len(shot_bad) > 3 else ''))
        summary = f'{len(a)} packets' + (f', shots {alike} of {total} alike' if shots else '')
        rows.append((name, 'DIFF' if what else 'SAME', ('; '.join(what) if what else summary), detail))
    return rows


def compare(ours, retail, shots=True, detail=True, grid=SHOT_GRID, tol=SHOT_TOL):
    """Prints one line per scenario (SAME / DIFF: what / '-' not in the retail run) and, with detail, the first
    packet differences and each differing shot. Exit 1 when any differs."""
    rows = compare_runs(run_dirs(ours), run_dirs(retail), shots, grid, tol)
    for name, st, summary, det in rows:
        print(f'{st:5s} {name}: {summary}')
        if detail:
            for l in det:
                print('        ' + l)
    both = [r for r in rows if r[1] != '-']
    bad = sum(r[1] == 'DIFF' for r in both)
    print(f'compare: {len(both) - bad} of {len(both)} scenarios the same as retail'
          + (' (packets, verdicts, shots)' if shots else ' (packets, verdicts)'))
    return 1 if bad else 0


def retail_check(args):
    """`retail`: our build and the retail client through the same scenarios at once (two instances), then compare;
    --retail-run MANIFEST reuses a retail run instead of running it again."""
    stamp = time.strftime(STAMP)
    me = os.path.abspath(__file__)
    jobs = {}
    sides = [('ours', ['--instance', args.instance + '-ours'] + (['--exe', args.exe] if args.exe else []))]
    if not args.retail_run:
        sides.append(('retail', ['--retail', '--instance', args.instance + '-retail']))
    for side, extra in sides:
        man = os.path.join(OUT, f'retail-{stamp}-{side}.json')
        log = os.path.join(OUT, f'retail-{stamp}-{side}.log')
        cmd = [sys.executable, me, 'run'] + list(args.names) + extra + ['--manifest', man, '--out', OUT] + \
              (['--messages'] if args.messages else []) + ([] if args.tag is None else ['--tag', args.tag]) + \
              ['--testserver', args.testserver]
        jobs[side] = (subprocess.Popen(cmd, stdout=open(log, 'w', encoding='utf-8'), stderr=subprocess.STDOUT,
                                       cwd=ROOT), man, log)
        time.sleep(2)                   # not the same second: the two session folders get distinct names anyway
    for side, (p, man, log) in jobs.items():
        p.wait()
        print(f'retail: {side} run: exit {p.returncode}, log {log}', flush=True)
    ours_man = jobs['ours'][1]
    retail_man = args.retail_run or jobs['retail'][1]
    for m in (ours_man, retail_man):
        if not os.path.exists(m):
            print(f'retail: no manifest {m} (the run stopped early: see its log)')
            return 2
    # runs of different servers are not comparable (a --retail-run from another server, or from before the
    # manifests said which: 'server unknown'); the retail run's own manifest too
    mans = []
    for m in (ours_man, retail_man):
        try:
            with open(m, encoding='utf-8') as f:
                mans.append(json.load(f))
        except (OSError, ValueError) as e:
            print(f'retail: {m}: not a run manifest ({e})')
            return 2
    why = server_mismatch(*mans)
    if why:
        print(f'retail: not compared: {why}')
        return 2
    return compare(ours_man, retail_man, shots=not args.no_shots, detail=args.detail)


def keeps_session(res):
    """Whether the next scenario may run in this client: only after a PASS. An XFAIL's stand-in left its goal unmet
    (browser_credits: the pop-up browser is never destroyed), so the world is not as the scenario found it."""
    return verdict(res) == 'PASS'


NTSTATUS_ERROR = 0xC0000000     # an exit code at or above this is an NTSTATUS error: a crash or a kill, not a quit


PRESENT_STALL = 5.0     # alive S presenting: a client that presents no frame for this long is stopped


def alive_presenting(seconds, frames, check, clock=time.time, sleep=time.sleep, stall=None):
    """The step `alive S presenting`: S seconds in which frames() (the count the client has presented) keeps going up,
    -> (failure text or None). check() is the usual pass (-> failure text or None). It ends only with a frame presented
    after the S seconds; `stall` seconds with none is a stopped client."""
    stall = PRESENT_STALL if stall is None else stall
    end = clock() + seconds
    last, moved = frames(), clock()
    while True:
        fail = check()
        if fail:
            return fail
        now, frame = clock(), frames()
        if frame != last:
            last, moved = frame, now
            if now >= end:
                return None
        elif now - moved >= stall:
            return f'client stopped presenting at frame {frame}'
        sleep(0.05)


def exited_text(line, code, report):
    """`alive S presenting` on a client that is gone: neither alive nor a crash the watches saw, so it says the code."""
    shown = 'unknown' if code is None else f'{code & 0xFFFFFFFF} (0x{code & 0xFFFFFFFF:08X})'
    return f'{line}: the client exited during alive, exit code {shown} (not a hang: record it); {report}'


def wait_exit(within, deadline, poll, check, client_running, client_code, server_code, report, expect_code=None,
              crash_ok=False, clock=time.time, sleep=time.sleep, release=None):
    """The step `wait-exit [code N] [within S]`: until the client process has exited, -> (failure text or None). Every
    pass polls the event streams (poll) and reads the standing watches (check -> (text, hit): standing_check's) first,
    so an expect-no or CRASH line fails the step even when the client exits at the same moment, and the watches are read
    once more after the exit has been seen (the lines it left on its way out). A client that still runs after `within`
    seconds fails it; a test server that ended while the client still runs is the early-exit report's (report), not a
    quit; `deadline` is the scenario's own time-out ('scenario timeout'). release(): the frame schedule's hold, let go
    each pass.

    The exit: client_code() is the client's exit code (None: not known). With expect_code the code must be exactly it
    (an unknown one fails); without, an NTSTATUS error (0xC0000000 and above) fails unless crash_ok (the scenario
    declares expect-crash), since a crash is not a quit. And when the server has ended as well, server_code() (None
    while it runs, else its exit code) must be 0, its own quit: any other end of the server fails the step."""
    end = clock() + within
    while True:
        poll()
        text, hit = check()
        if text:
            return text
        if not client_running():        # gone
            poll()
            text, hit = check()
            if text:
                return text
            code = client_code()
            if expect_code is not None:
                if code is None:
                    return f'wait-exit: the client ended and its exit code is not known (code {expect_code} asked)'
                if code & 0xFFFFFFFF != expect_code & 0xFFFFFFFF:
                    return f'wait-exit: the client exited with code {code & 0xFFFFFFFF} (0x{code & 0xFFFFFFFF:08X}), not {expect_code}'
            elif code is not None and code & 0xFFFFFFFF >= NTSTATUS_ERROR and not crash_ok:
                return (f'wait-exit: the client ended with the NTSTATUS error 0x{code & 0xFFFFFFFF:08X}: a crash, not a quit '
                        f'(a scenario that expects one says expect-crash)')
            ended = server_code()
            if ended is not None and ended != 0:
                return f'wait-exit: the client and the server both ended, and the server with exit code {ended}, not its own quit'
            return None
        if server_code() is not None:
            return report()
        now = clock()
        if now > deadline:
            return 'scenario timeout'
        if now > end:
            return f'wait-exit: the client still runs {within:.0f} s after the step began'
        if release:
            release()
        sleep(0.05)


def standing_check(standing, expect_crash):
    """The standing watches (expect-no, and the always-on CRASH check) -> (failure text or None, the expected crash's
    line or None). The scenario's own expect-no watches come first: a line one of them forbids fails the scenario
    even when it is the crash expect-crash expects. The always-on CRASH check passes the scenario at a CRASH line
    matching EXPECT_CRASH ('expect-crash: LINE', with the line) and fails it at any other."""
    own = [s for s in standing if s['line'] != '(always)']
    always = [s for s in standing if s['line'] == '(always)']
    for s in own + always:
        hit = s['watch'].hit
        if hit is None:
            continue
        if s['line'] == '(always)' and expect_crash is not None and expect_crash.search(hit[2]):
            return f'expect-crash: {hit[2][:160]}', hit
        return f'{s["line"]}: expect-no {s["source"]} {s["pattern"].pattern!r} matched: {hit[2][:160]}', None
    return None, None


def crash_end(expect_crash, crashed, fail):
    """A scenario's failure once its steps are over, under expect-crash: None when the expected crash came (CRASHED,
    its line), the steps' own failure otherwise, and with expect-crash and no failure 'the steps ended with no
    crash'. Without expect-crash FAIL as it is."""
    if crashed is not None:
        return None
    if expect_crash is not None and not fail:
        return f'expect-crash {expect_crash.pattern!r}: the steps ended with no crash'
    return fail


def verdict(res):
    """PASS / FAIL / XFAIL (expected-fail, and it failed only on a `stand-in` step: every other step held) / XPASS
    (expected-fail but passed: the stand-in is gone, remove the note). Any other failure is FAIL, expected-fail or not.
    A recorded real-time Miles call (fail_miles_realtime) or an absent observer (fail_audio_observer_silent) is FAIL
    whatever else the result says."""
    if res.get('miles_realtime') or res.get('audio_observer_silent'):
        return 'FAIL'
    if res['passed']:
        return 'XPASS' if res['expected_fail'] else 'PASS'
    if res['expected_fail'] and (res['failure'] or '').startswith(STANDIN_HIT):
        return 'XFAIL'
    return 'FAIL'


MILES_GUARD_LOG = 'miles_realtime.log'      # mss32log.c's real-time guard (MSS32GUARD_FILE) in a session's folder


MILES_BACKGROUND_LOG = 'miles_background.txt'    # mss32log.c's AIL_background counts (MSS32BACKGROUND_FILE)


def miles_env(env, out, proxy, passive=False):
    """The mss32log proxy's files in a session's folder, when the proxy is loaded: the real-time guard's (written only
    when the client calls a watched export) and AIL_background's counts, which a passive proxy (--audio-observer) does
    not take."""
    for name, file in (('MSS32GUARD_FILE', MILES_GUARD_LOG), ('MSS32BACKGROUND_FILE', MILES_BACKGROUND_LOG)):
        env.pop(name, None)
        if proxy and not (passive and name == 'MSS32BACKGROUND_FILE'):
            env[name] = os.path.join(out, file)


def fail_miles_realtime(out, results):
    """A session in which the client called a real-time Miles getter or callback registration (MILES_GUARD_LOG,
    contract C-AUD-6) is not on the virtual clock: every one of its results fails, on disk too. -> the lines to
    report; nothing, and nothing changed, without the file."""
    try:
        with open(os.path.join(out, MILES_GUARD_LOG), encoding='ascii', errors='replace') as f:
            names = sorted({line.split()[0] for line in f if line.strip()})
    except OSError:
        return []
    if not names:
        return []
    why = f'real-time Miles call(s): {", ".join(names)} ({MILES_GUARD_LOG}, contract C-AUD-6)'
    for res in results:
        res['passed'] = False
        res['miles_realtime'] = names
        res['failure'] = why if not res.get('failure') else f'{res["failure"]}; {why}'
        with open(os.path.join(out, f'result-{res["name"]}.json'), 'w', encoding='utf-8') as f:
            json.dump(res, f, indent=1)
    return [f'MILES: {why}: {len(results)} result(s) of this session fail']


def fail_audio_observer_silent(out, results):
    """An --audio-observer session without the passive proxy's own log (audio-observer.jsonl, its first line with
    "passive": 1): the client did not load the proxy, or it could not write, and then a missing guard file
    (MILES_GUARD_LOG) says nothing about real-time calls. Every result fails, on disk too. -> the lines to report."""
    if not results:
        return []
    try:
        with open(os.path.join(out, audiolog.OBSERVER_NAME), encoding='utf-8', errors='replace') as f:
            head = json.loads(f.readline())
    except (OSError, ValueError):
        head = None
    if isinstance(head, dict) and head.get('ev') == 'log' and head.get('passive') == 1:
        return []
    why = f'--audio-observer: no passive log ({audiolog.OBSERVER_NAME}): the proxy was not loaded or could not write'
    for res in results:
        res['passed'] = False
        res['audio_observer_silent'] = True         # verdict(): never an expected fail
        res['failure'] = why if not res.get('failure') else f'{why}; {res["failure"]}'
        with open(os.path.join(out, f'result-{res["name"]}.json'), 'w', encoding='utf-8') as f:
            json.dump(res, f, indent=1)
    return [f'{why}: {len(results)} result(s) of this session fail']


def fail_draw_proxy_silent(out, results):
    """A --draw-proxy session without the DLL's d3d8log.log: the client did not load the DLL, or it could not write
    (it says nothing then). Every result fails, on disk too. -> the lines to report."""
    if not results or os.path.isfile(os.path.join(out, 'd3d8log.log')):
        return []
    why = '--draw-proxy: no d3d8log.log: the log-only proxy was not loaded or could not write'
    for res in results:
        res['passed'] = False       # the reason first: verdict() reads an expected-fail's stand-in at the start
        res['failure'] = why if not res.get('failure') else f'{why}; {res["failure"]}'
        with open(os.path.join(out, f'result-{res["name"]}.json'), 'w', encoding='utf-8') as f:
            json.dump(res, f, indent=1)
    return [f'{why}: {len(results)} result(s) of this session fail']


def audio_proxy_wanted(audio, clock_virtual, instance, proxy):
    """(load the mss32log proxy?, a note or None). With --audio always (its log written). Otherwise under the
    virtual clock in an instance, without its log, when it is built: the state log's "audio" counts the game's audio
    items whether or not the audio log is written (contract C-STA-1); a missing build is noted, and the proxy then
    notes "no audio reporter" (O-STA-5: the state log not comparable)."""
    if audio:
        return True, None
    if not (clock_virtual and instance):
        return False, None
    if os.path.exists(proxy):
        return True, None
    return False, f'no {proxy} (audiolog.py build): the state log\'s "audio" is not the game\'s count (no audio reporter)'


def summary_line(res):
    v = verdict(res)
    own = res['gen_own']
    gen = f'gen {len(res["gen"])} hit, {len(own)} own' + (f' ({", ".join(own[:6])}{", ..." if len(own) > 6 else ""})'
                                                          if own else '')
    tail = []
    if res['failure']:
        tail.append(res['failure'])
    if res.get('crash_at'):
        tail.append('at ' + res['crash_at'][0])
    if res['expected_fail']:
        tail.append('expected-fail: ' + res['expected_fail'])
    if res['human_dropped']:
        tail.append(f'{res["human_dropped"]} untagged (human) input dropped')
    if res.get('gadget_waits'):
        tail.append('clicks waited for a disabled gadget: ' + ', '.join(f'{n} {t} s ({how})' for n, t, how in res['gadget_waits']))
    if res.get('seconds'):
        tail.append(f'{res["seconds"]:.0f} s')
    return f'{v:5s} {res["name"]}: {gen}' + ('; ' + '; '.join(tail) if tail else '')


def default_exe():
    """Ours (D326): the reconstruction's two-stage exact image (machine.py's enb_root), run as retail is;
    clientrun.py refuses a missing one."""
    import clientrun
    return clientrun.CLIENT_EXE


# --db-snapshot (D270): the live station scenarios change the character (a warhead bought, a job item per accepted
# job, credits). Net-7 writes every change through to MySQL as it happens (SaveManager's queue) and reads the avatar's
# rows at each login (Player::ReadSavedData), but a session that ends by stopping the client leaves the player in the
# server until its link-dead drop, which queues hull, sector and ammo saves of its own (PlayerManager::
# DropPlayerFromSector). So the rows are put back with Net7.exe stopped, then the server is started again.
DB_CONTAINER = 'net7-mysql'
DB_SCHEMA = 'net7_user'
# net7_user's tables keyed by avatar_id that play changes (identity, account, guild and social tables are left alone)
DB_TABLES = ('avatar_ammo', 'avatar_equipment', 'avatar_exploration', 'avatar_faction_level', 'avatar_info',
             'avatar_inventory_items', 'avatar_level_info', 'avatar_mission_progress', 'avatar_position',
             'avatar_recipes', 'avatar_skill_levels', 'avatar_trade_items', 'avatar_vault_items', 'faction_data',
             'missions_completed', 'ship_data', 'ship_info')
# every net7_user table keyed by avatar_id: the whole character, for the store's database state (baseline.py
# inputs --save-db) that must also create the character on a stock database (01_import.sh's)
DB_AVATAR_TABLES = DB_TABLES + ('avatar_data', 'avatar_gm_items', 'friends_lists', 'guild_members', 'ignore_lists',
                                'warning_levels')
DB_TEST_ACCOUNT = 1             # the test account (admin): baseline.py's DB_ACCOUNT
NET7_READY_PORT = 3693          # the last sector port Net7.exe opens ("Port: 3693" in its log, UDP)
NET7_CONTROL_PORT = 3810        # Net7.exe's loopback control port (Net7\Net7\ControlPort.cpp; control_port= in its cfg)


def db_exec(sql_cmd):
    """docker exec argv running SQL_CMD (a shell command line) in the MySQL container; @PW becomes the root
    password from the container's own environment."""
    return ['docker', 'exec', '-i', DB_CONTAINER, 'sh', '-c', sql_cmd.replace('@PW', '-p"$MYSQL_ROOT_PASSWORD"')]


def db_dump_cmd(avatar, tables=DB_TABLES):
    """The argv that prints AVATAR's rows of TABLES as INSERTs only (no CREATE / DROP, no locks)."""
    return db_exec(f'mysqldump -uroot @PW --no-create-info --skip-triggers --complete-insert --skip-add-locks '
                   f'--skip-comments --compact --where="avatar_id={int(avatar)}" {DB_SCHEMA} ' + ' '.join(tables))


def db_restore_cmd():
    return db_exec(f'mysql -uroot @PW {DB_SCHEMA}')


def db_restore_sql(avatar, inserts, tables=DB_TABLES):
    """One transaction: delete AVATAR's rows of TABLES, insert the dumped ones. Nothing else is touched. The
    session's foreign key checks are off (avatar_data, ship_data and ship_info reference avatar_info, ON DELETE
    RESTRICT): the avatar_info row goes back with the same key in the same transaction."""
    head = ['SET FOREIGN_KEY_CHECKS=0;', 'SET autocommit=0;', 'START TRANSACTION;']
    head += [f'DELETE FROM `{t}` WHERE `avatar_id` = {int(avatar)};' for t in tables]
    return '\n'.join(head) + '\n' + inserts.rstrip() + '\nCOMMIT;\nSET FOREIGN_KEY_CHECKS=1;\n'


def _db_run(argv, stdin=None):
    r = subprocess.run(argv, input=stdin, capture_output=True, text=True, encoding='utf-8')
    err = '\n'.join(ln for ln in r.stderr.splitlines() if 'password on the command line' not in ln)
    if r.returncode:
        raise RuntimeError(f'{argv[-1][:60]}...: exit {r.returncode}: {err.strip()[:300]}')
    return r.stdout


DB_SNAPSHOT_SCHEMA = 'schema'


def db_snapshot_arg(text):
    """--db-snapshot's value: an avatar id, or 'schema' (the whole net7_user schema)."""
    if text == DB_SNAPSHOT_SCHEMA:
        return text
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"an avatar id or '{DB_SNAPSHOT_SCHEMA}', not {text!r}")


def db_snapshot_file(what):
    """The file name db_snapshot writes for WHAT (an avatar id or 'schema')."""
    return f'{DB_SCHEMA}.sql' if what == DB_SNAPSHOT_SCHEMA else f'avatar{int(what)}.sql'


def db_schema_snapshot(folder):
    """Dumps the whole net7_user schema into FOLDER/net7_user.sql: every table dropped, created (with its
    AUTO_INCREMENT) and filled again. For a scenario that adds or removes characters (UI-01's character creation
    and deletion: a new avatar_id in every avatar table, faction_data's auto-increment moved on), which an
    avatar's rows cannot put back. One consistent read (--single-transaction). Returns its path."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, db_snapshot_file(DB_SNAPSHOT_SCHEMA))
    sql = _db_run(db_exec(f'mysqldump -uroot @PW --single-transaction --skip-comments --add-drop-table {DB_SCHEMA}'))
    if 'CREATE TABLE `avatar_info`' not in sql:
        raise RuntimeError(f'mysqldump {DB_SCHEMA}: no avatar_info table in the dump')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('SET FOREIGN_KEY_CHECKS=0;\n' + sql.rstrip() + '\nSET FOREIGN_KEY_CHECKS=1;\n')
    return path


def db_snapshot(avatar, folder, tables=DB_TABLES):
    """Dumps AVATAR's rows of TABLES into FOLDER/avatar<N>.sql (the restore script, ready to run: it deletes the
    avatar's rows of TABLES and inserts the dumped ones, so it also creates them where absent). Returns its path.
    AVATAR 'schema': the whole schema instead (db_schema_snapshot)."""
    if avatar == DB_SNAPSHOT_SCHEMA:
        return db_schema_snapshot(folder)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, db_snapshot_file(avatar))
    sql = db_restore_sql(avatar, _db_run(db_dump_cmd(avatar, tables)), tables)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(sql)
    return path


def db_account_avatars(account):
    """The avatar ids of ACCOUNT (net7_user.avatar_info), ascending."""
    out = _db_run(db_exec(f'mysql -uroot @PW -N -B -e "SELECT avatar_id FROM avatar_info WHERE account_id='
                          f'{int(account)} ORDER BY avatar_id" {DB_SCHEMA}'))
    return [int(x) for x in out.split()]


def db_account_snapshot(account, folder):
    """Dumps ACCOUNT's row of net7_user.accounts into FOLDER/account<N>.sql: delete it, insert it (one transaction).
    Returns its path."""
    os.makedirs(folder, exist_ok=True)
    rows = _db_run(db_exec(f'mysqldump -uroot @PW --no-create-info --skip-triggers --complete-insert '
                           f'--skip-add-locks --skip-comments --compact --where="id={int(account)}" {DB_SCHEMA} accounts'))
    sql = ('SET FOREIGN_KEY_CHECKS=0;\nSET autocommit=0;\nSTART TRANSACTION;\n'
           f'DELETE FROM `accounts` WHERE `id` = {int(account)};\n' + rows.rstrip() +
           '\nCOMMIT;\nSET FOREIGN_KEY_CHECKS=1;\n')
    path = os.path.join(folder, f'account{int(account)}.sql')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(sql)
    return path


def _net7_pids(net7bin, name):
    import json
    ps = (f"Get-CimInstance Win32_Process -Filter \"name='{name}'\" | "
          "Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress")
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True)
    rows = json.loads(r.stdout) if r.stdout.strip() else []
    rows = [rows] if isinstance(rows, dict) else rows
    want = os.path.normcase(os.path.abspath(net7bin))
    return [x['ProcessId'] for x in rows
            if not x.get('ExecutablePath') or os.path.normcase(os.path.dirname(x['ExecutablePath'])) == want]


def net7_stop(net7bin):
    """Stops NET7BIN's Net7.exe and the Net7SSL.exe it started (it holds port 443 for the next start)."""
    for name in ('Net7.exe', 'Net7SSL.exe'):
        for pid in _net7_pids(net7bin, name):
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True)


def _udp_bound(port):
    r = subprocess.run(['netstat', '-ano', '-p', 'UDP'], capture_output=True, text=True)
    return any(f':{port} ' in ln for ln in r.stdout.splitlines())


def net7_control_port(net7bin=None):
    """Net7.exe's control port: machine.py `net7_control_port` (env ENB_NET7_CONTROL_PORT) when set, else the
    last `control_port=` line of NET7BIN's Net7Config.cfg (Net7.cpp reads it at start; NET7BIN default machine.py
    net7_bin), else NET7_CONTROL_PORT. 0: the server runs without it."""
    sys.path.insert(0, HERE)
    import machine
    v = machine.get('net7_control_port')
    if v not in (None, ''):
        return int(v)
    port = NET7_CONTROL_PORT
    try:
        with open(os.path.join(net7bin or machine.get('net7_bin'), 'Net7Config.cfg'), encoding='latin1') as f:
            for ln in f:
                k, sep, val = ln.partition('=')
                if sep and k.strip().lower() == 'control_port':
                    try:
                        port = int(val.strip())
                    except ValueError:
                        pass
    except OSError:
        pass
    return port


def net7_control(cmd, timeout=2.0, port=None):
    """Sends CMD to Net7.exe's control port (PORT, default net7_control_port()); its one-line reply, or None (no
    Net7.exe, or one built without the control port: an older build, or control_port=0)."""
    import socket
    port = net7_control_port() if port is None else port
    if not port:
        return None
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(cmd.encode(), ('127.0.0.1', port))
        return s.recv(512).decode(errors='replace')
    except OSError:                 # timeout, or WSAECONNRESET when nothing listens on the port
        return None
    finally:
        s.close()


def net7_status(line):
    """STATUS's reply as a dict: {'state': 'READY'|'STARTING', 'players', 'saves', 'ssl', 'quiesced'} (strings);
    None for no reply. ControlPort.cpp: "READY players=N saves=idle|busy ssl=0|1 quiesced=0|1"."""
    if not line:
        return None
    words = line.split()
    d = {'state': words[0]}
    for w in words[1:]:
        k, sep, v = w.partition('=')
        if sep:
            d[k] = v
    return d


def net7_ready(port=None):
    """True when Net7.exe takes logins: every sector up, Net7SSL registered and no QUIESCE in force (control port
    STATUS: READY, ssl=1, quiesced=0), or, for a build without the control port, its last sector port bound."""
    st = net7_status(net7_control('STATUS', port=port))
    if st is not None:
        return st['state'] == 'READY' and st.get('ssl') == '1' and st.get('quiesced') == '0'
    return _udp_bound(NET7_READY_PORT)


NET7_SAVE_WAIT = 20.0           # s the restart path waits for an idle save queue before it stops Net7.exe


def net7_wait_saves(port=None, within=NET7_SAVE_WAIT):
    """Waits (at most WITHIN s) until STATUS shows the save queue idle (saves=idle) -> (idle, the last STATUS
    line); idle None when Net7.exe does not answer."""
    end = time.time() + within
    while True:
        line = net7_control('STATUS', port=port)
        st = net7_status(line)
        if st is None:
            return None, None
        if st.get('saves') == 'idle':
            return True, line
        if time.time() >= end:
            return False, line
        time.sleep(0.25)


_DETACH_CHILD = r'''
import subprocess, sys
f = subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP
try:
    subprocess.Popen(sys.argv[2:], cwd=sys.argv[1], creationflags=f | subprocess.CREATE_BREAKAWAY_FROM_JOB)
except OSError:
    subprocess.Popen(sys.argv[2:], cwd=sys.argv[1], creationflags=f)
'''


def _spawn_detached(argv, cwd):
    """Starts ARGV in CWD outside the caller's process tree (2026-11-24: stopping a capture task killed the
    Net7.exe it had started). A short-lived Python in between starts it (new console, new process group, out of
    the caller's job object when the job allows it) and exits, so the server's parent is a process that no longer
    exists: a tree kill of the harness or of its shell (taskkill /T, a task stop) does not reach it. Off Windows a
    new session (start_new_session)."""
    if os.name != 'nt':
        subprocess.Popen(argv, cwd=cwd, start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    f = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    cmd = [sys.executable, '-I', '-c', _DETACH_CHILD, cwd] + list(argv)
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    try:
        p = subprocess.Popen(cmd, creationflags=f | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kw)
    except OSError:
        p = subprocess.Popen(cmd, creationflags=f, **kw)
    p.wait(30)


def net7_start(net7bin, within=240, port=None):
    """Starts Net7.exe in its own console (as start_server.bat does) and waits until it is ready (net7_ready; its
    log cannot be read while it runs: it holds the file without sharing). Returns True when ready."""
    port = net7_control_port(net7bin) if port is None else port
    _spawn_detached([os.path.join(net7bin, 'Net7.exe')], net7bin)
    end = time.time() + within
    while time.time() < end:
        if net7_ready(port):
            return True
        time.sleep(0.5)
    return False


def _db_apply(paths):
    """Runs each restore script, one transaction each, in order -> (applied paths, the failed path or None, its
    error). Stops at the first failure: the scripts before it stay applied (each is its own transaction)."""
    done = []
    for p in paths:
        try:
            with open(p, encoding='utf-8') as f:
                _db_run(db_restore_cmd(), f.read())
        except (OSError, RuntimeError) as e:
            return done, p, str(e)
        done.append(p)
    return done, None, None


def _db_failed(tag, paths, done, bad, err):
    return (f'{tag}: restore FAILED at {bad} ({len(done)} of {len(paths)} scripts applied before it, the rest not '
            f'run): {err}')


def db_restore(path, net7bin, log=print, tag='e2e: --db-snapshot', restart=None, info=None):
    """Runs the restore script PATH (or a list of them, in order; one transaction each) and returns True when
    every script applied and Net7.exe is ready again.

    A running Net7.exe with the control port is restored in place, in about a second: QUIESCE (every player
    logged out, the save queue drained, new logins refused), the scripts, RESUME. Player state is read from the
    database at login, so nothing else needs reloading; world state (MOBs, asteroids) carries over from the last
    run. Otherwise, or with RESTART (default: env ENB_NET7_RESTART=1), Net7.exe is stopped for the restore and
    started again (also when the restore fails). A QUIESCE that fails is undone (RESUME) before that restart, and
    the restart waits (NET7_SAVE_WAIT) for STATUS to show the save queue idle before it stops the server.
    INFO (a dict) gets: restore 'in-place' | 'restart', seconds, control_port, status (STATUS after), scripts,
    failed (the script that failed, or None), ok."""
    paths = [path] if isinstance(path, str) else list(path)
    if restart is None:
        restart = os.environ.get('ENB_NET7_RESTART') == '1'
    port = net7_control_port(net7bin)
    info = {} if info is None else info
    info.update(control_port=port, scripts=list(paths), failed=None)
    t0 = time.time()

    def done_(mode, ok, bad):
        info.update(restore=mode, seconds=round(time.time() - t0, 2), failed=bad, ok=bool(ok),
                    status=net7_control('STATUS', port=port))
        return bool(ok)

    st = None
    for _ in range(3):              # a busy main loop (a player being dropped) can miss one 2 s wait (2026-11-24)
        st = net7_control('STATUS', port=port)
        if st is not None or not port:
            break
    if not restart and (st or '').startswith('READY'):
        q = net7_control('QUIESCE', timeout=40, port=port)
        if q == 'QUIESCED':
            try:
                done, bad, err = _db_apply(paths)
            finally:
                r = net7_control('RESUME', timeout=10, port=port)
            log(_db_failed(tag, paths, done, bad, err) if bad else
                f'{tag}: rows restored in place ({", ".join(paths)})')
            ok = r == 'RESUMED' and net7_ready(port)
            log(f'{tag}: Net7.exe ' + (f'ready in {time.time() - t0:.1f} s (no restart)' if ok else
                                       f'not ready after the in-place restore (RESUME: {r!r})'))
            return done_('in-place', ok and not bad, bad)
        r = net7_control('RESUME', timeout=10, port=port)
        log(f'{tag}: QUIESCE failed ({q!r}), RESUME sent ({r!r}); restarting Net7.exe for the restore instead')
    elif not restart:
        log(f'{tag}: no in-place restore: STATUS on port {port} answered {st!r}')
    if net7_status(st) is not None:
        idle, last = net7_wait_saves(port)
        if idle is False:
            log(f'{tag}: the save queue is still busy after {NET7_SAVE_WAIT:.0f} s ({last!r}); stopping anyway')
    log(f'{tag}: stopping Net7.exe to restore {", ".join(paths)}')
    net7_stop(net7bin)
    end = time.time() + 30
    while _udp_bound(NET7_READY_PORT) and time.time() < end:
        time.sleep(1)
    done, bad = [], None
    try:
        done, bad, err = _db_apply(paths)
        log(_db_failed(tag, paths, done, bad, err) if bad else f'{tag}: rows restored')
    finally:
        t1 = time.time()
        ok = net7_start(net7bin, port=port)
        log(f'{tag}: Net7.exe ' + (f'ready in {time.time() - t1:.0f} s' if ok else
                                   'not ready (no READY with ssl=1 quiesced=0 on the control port, or port '
                                   f'{NET7_READY_PORT} not bound)'))
    return done_('restart', ok and not bad, bad)


def gadgets_command(args):
    """e2e.py gadgets RUN_DIR...: gadgets.txt against every probed lookup (gadgets_*.txt) of those runs."""
    sys.path.insert(0, HERE)
    import glob
    import uilookup
    if not args.names:
        print('e2e: gadgets RUN_DIR... (run folders with gadgets_*.txt; --exe PATH or --retail names the tables)')
        return 2
    addr = uilookup.addresses(None if args.retail and not args.exe else (args.exe or default_exe()), args.retail)
    gadgets = load_gadgets(keys=GADGET_KEYS)
    for d in args.names:
        for path in sorted(glob.glob(os.path.join(d, 'gadgets_*.txt')), key=os.path.getmtime):
            dump = uilookup.parse(path, addr)
            if not any(g['probed'] for g in dump['gadgets']):
                continue
            print(f'{path}: {dump["source"]} manager, {len(dump["gadgets"])} gadgets')
            for line in gadget_report(dump, 8, gadgets, GADGET_KEYS):
                print('  ' + line)
    return 0


def default_server(names):
    """The test server scenario a run with no server named gets for the scenarios NAMES (baseline.det_server_of:
    DET_SERVERS' for the ts_* ones, live/NAME for a live scenario's recorded conversation, else the recorded playback
    `replay`; the same one a capture uses). SystemExit with the names when they need different servers (one session,
    one server)."""
    import baseline
    return baseline.det_server(names) if names else DEFAULT_TESTSERVER


def fault_refusal(args):
    """A fault probe (its `fault-probe:` header) or a fault server scenario ([KeyFault] / [Silent]) where it cannot be
    judged: with --live or --front, which put another server or antprox in the path; a silent one also with --det or a
    virtual clock, whose network gate waits for the client to read what it was sent, so a client that closes its socket
    and stops reading fails the run for that and not for what the probe asks; and a [Late] one, which waits in real
    time. -> the refusal's text, or None."""
    if args.command not in ('run', 'record', 'retail'):
        return None
    other = bool(args.live or args.front is not None)
    det = bool(getattr(args, 'det', False)) or os.environ.get('D3D8SHOT_CLOCK') in ('virtual', 'virtual-fast')
    if not other and not det:
        return None
    probes, silent = [], []
    for name in getattr(args, 'names', None) or []:
        try:
            kind = load(name).get('fault_probe')
        except (ScenarioError, OSError):
            continue                    # the run's own load reports it
        if kind:
            probes.append(name)
        if kind == 'silent':
            silent.append(name)
    if args.testserver:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'testserver_run_faults', os.path.join(os.path.dirname(HERE), 'testserver', 'run.py'))
        testserver = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(testserver)
        sections = testserver.fault_sections(args.testserver)
        if sections:
            probes.append(args.testserver)
        if 'silent' in sections:
            silent.append(args.testserver)
        if det and testserver.fault_sections(args.testserver, 'late'):
            return (f'{args.testserver}: a late server ([Late]) waits in real time: not with --det or a virtual clock; '
                    f'run it without')
    if other and probes:
        return (f'{", ".join(probes)}: the fault scenarios run against the test server alone (--testserver), '
                f'not with --live or --front')
    if det and silent:
        return (f'{", ".join(silent)}: the silent scenarios do not run with --det or a virtual clock: the network gate '
                f'waits for the client to read, so one that closed its socket fails for that; run them without')
    return None


def settle_server(args):
    """The server a run gets, in args: antprox 1.3.0 has no replay server (RS55), so a `run`, `record` or `retail` with
    neither --live nor --testserver gets the test server scenario its scenarios have on the det method
    (default_server; the recorded playback `replay` for the default set, which leaves the ts_* ones out). The names
    of a run that need different servers are refused. --front antprox (front.py, an experiment) and --antprox-arg are
    checked here. -> the refusal's text, or None."""
    refusal = fault_refusal(args)
    if refusal:
        return refusal
    if args.front is not None:
        try:
            front.parse_spec(args.front)
        except ValueError as e:
            return str(e)
        if args.live or not args.testserver or args.command != 'run':
            return '--front antprox is for `run` with --testserver SCENARIO (an experiment; not --live)'
    if args.antprox_arg and not (args.live or args.front):
        return '--antprox-arg needs --live or --front antprox (no other run starts antprox)'
    # (--read-only keeps asking for the server by name: readonly.refusal's 'needs --testserver', as before)
    if args.command in ('run', 'record', 'retail') and not args.live and not args.testserver and not args.read_only:
        try:
            args.testserver = default_server(getattr(args, 'names', None) or [])
        except SystemExit as e:
            return str(e).replace('baseline: ', '', 1) + ' (name --testserver)'
        args.testserver_defaulted = True
    return None


def run_server(args):
    """The server of a run, for its --manifest (retail_check refuses to compare runs of different servers):
    {'mode': 'testserver', 'scenario': S} or {'mode': 'live', 'server': SERVER}; the test server wins, as in Session."""
    if args.testserver:
        return {'mode': 'testserver', 'scenario': args.testserver}
    return {'mode': 'live', 'server': args.live}


def run_net_profile(results):
    """The effective ENB_NET_PROFILE of a run, for its --manifest: the value the client's environment carried (the
    harness's own 'test', or one the caller set), or None when it had none (retail, client-exact, a kind that does not
    take it, no scenario ran). A run is one launch environment: the first result that has the key says."""
    for r in results:
        if 'net_profile' in r:
            return r['net_profile']
    return None


def run_audio_observer(args, results):
    """The --manifest's `audio_observer` (audiolog.observer_record) of an --audio-observer run, else None."""
    for r in results:
        if r.get('audio_observer'):
            return r['audio_observer']
    if not getattr(args, 'audio_observer', False):
        return None
    import clientrun
    return audiolog.observer_record(clientrun.AUDIO_PROXY)


def run_draw_proxy(args, results):
    """The --manifest's `draw_proxy` ({'sha256'}) of a --draw-proxy run, else None."""
    for r in results:
        if r.get('draw_proxy'):
            return r['draw_proxy']
    if not getattr(args, 'draw_proxy', False):
        return None
    import clientrun
    return {'sha256': clientrun_sha256(clientrun.DRAW_PROXY)}


def observer_refusal(args):
    """Why --audio-observer is refused, or None. It places the passive proxy beside a native client that writes its own
    audio log (MSS32LOG_FILE): only `run` with --binding native, never the shim binding (whose proxy is the audio log) or
    retail / client-exact (shim-only binaries, which --binding native refuses too)."""
    if not getattr(args, 'audio_observer', False):
        return None
    if args.command != 'run':
        return 'e2e: --audio-observer is for run'
    if args.binding != 'native':
        return ('e2e: --audio-observer needs --binding native (an experiment: the passive proxy beside the native client\'s '
                'own audio log; the shim binding loads the proxy as its audio log, and retail runs only as the shim)')
    if args.retail:
        return 'e2e: --audio-observer refused for retail / client-exact (shim-only binaries)'
    return None


def run_front(args, results):
    """The --manifest's `front` (front.record: exe, sha256, listening) of a --front run, else None."""
    for r in results:
        if r.get('front'):
            return r['front']
    if not args.front:
        return None
    import clientrun
    return front.record(front.parse_spec(args.front) or clientrun.antprox_exe())


def server_mismatch(ours, retail):
    """Why two run manifests (dicts) may not be compared, or None: their servers differ, or one has no `server` (a
    manifest from before RS55 L4: 'server unknown')."""
    a, b = ours.get('server'), retail.get('server')
    if a is None or b is None:
        return 'server unknown: the ' + ' and the '.join(n for n, s in (('ours', a), ('retail', b)) if s is None) + \
            ' manifest has no `server` (an older run); the servers cannot be compared'
    if a != b:
        return f'the servers differ: ours {json.dumps(a, sort_keys=True)}, retail {json.dumps(b, sort_keys=True)}'
    return None


def clientrun_sha256(path):
    import clientrun
    return clientrun._sha256_file(path)


def draw_proxy_refusal(args):
    """Why --draw-proxy cannot be honoured, or None. Retail and client-exact are refused with --binding native
    before this; they are refused here too, whatever the binding."""
    if not getattr(args, 'draw_proxy', False):
        return None
    if args.command != 'run':
        return 'for run only'
    if getattr(args, 'retail', False) or os.path.basename(args.exe or '').lower() == 'client-exact.exe':
        return 'refused for retail / client-exact'
    if args.binding != 'native':
        return 'needs --binding native (the shim binding has the d3d8shot proxy and its own draw logs)'
    if getattr(args, 'audio_observer', False):
        return 'not with --audio-observer (one proxy beside a native client at a time)'
    import clientrun
    if not os.path.exists(clientrun.DRAW_PROXY):
        return f'{clientrun.DRAW_PROXY} missing: python tools/harness/run_reference.py build-log'
    return None


def main(argv=None):
    del RUN_EXE_DLLS[:]                 # this run's own (main may be called more than once in one process)
    del READONLY_RESULTS[:]
    # whole option names only: callers check for some by name (detrun.py refuses --front among the switches it passes
    # on; argparse would take --fro for it, and the experiment would end in an ordinary RES PASS)
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0], allow_abbrev=False)
    ap.add_argument('command', choices=['run', 'list', 'check', 'compare', 'record', 'retail', 'gadgets'])
    ap.add_argument('names', nargs='*')
    ap.add_argument('--instance', default='e2e', help='clientrun.py instance name (default e2e)')
    ap.add_argument('--exe', help='our exe (default: enb_root\'s two-stage exact image, '
                    'build/programs/client-exact/client-exact.exe, run as retail is; D326); another build runs in '
                    'ours-mode, its .map beside it')
    ap.add_argument('--messages', action='store_true', help='-ENABLE_MESSAGES and msglisten (source msg)')
    ap.add_argument('--det', action='store_true',
                    help='a deterministic run: the virtual clock (D3D8SHOT_CLOCK=virtual), the draw log and the '
                         'barrier / no-advance / rebase switches of the exe (detswitches.py; test-plan section 11)')
    ap.add_argument('--audio', action='store_true',
                    help='the mss32log proxy: audio.jsonl in the run folder (test-plan C2; env ENB_E2E_AUDIO=1)')
    ap.add_argument('--movie', action='store_true',
                    help='the binkw32log proxy: movie.jsonl in the run folder (test-plan C16; env ENB_E2E_MOVIE=1)')
    ap.add_argument('--audio-observer', action='store_true',
                    help='an experiment (audiolog.py observer; tools/harness/README.md "Passive mode"), with --binding native '
                         'only: the passive mss32log proxy (MSS32LOG_PASSIVE=1) in the instance beside the native '
                         'client, its log audio-observer.jsonl in the run folder; with --audio the client\'s own '
                         'audio.jsonl as well. Marks the run an experiment: baseline.py capture refuses it')
    ap.add_argument('--tag', metavar='TEXT',
                    help='the window title\'s build tag in place of the one told from the exe ("" for none; '
                         'clientrun.py window_tag)')
    ap.add_argument('--keep', action='store_true', help='keep the instance (default: clientrun.py cleans it at the end)')
    ap.add_argument('--no-restore', action='store_true',
                    help='keep files written by an earlier session in the instance (default: restore from pristine snapshot)')
    ap.add_argument('--separate', action='store_true', help='a client of its own for every scenario (default: one session)')
    ap.add_argument('--retail', action='store_true', help='run a copy of the retail client (needs --instance; D190); with --exe PATH, PATH run as retail is '
                    '(the two-stage exact image: the terms dialog, no stubs.log)')
    ap.add_argument('--live', nargs='?', const='localhost', metavar='SERVER',
                    help='a live server through antprox in place of the test server (default localhost: the local Net-7 server)')
    ap.add_argument('--testserver', metavar='SCENARIO',
                    help='the test server (tools/testserver, docs/test-server.md) with this scenario: the client pointed at it in-process (detnet.c); the antprox event source is its message log. The default when neither --testserver nor --live is given (antprox 1.3.0 has no replay server of its own): the one the scenarios have on the det method (`replay`, the recorded playback, for the default set; baseline.det_server)')
    ap.add_argument('--front', metavar='antprox[:EXE]',
                    help='an experiment (RS56, no gate uses it; tools/harness/front.py): antprox (its /NOCLIENT; EXE, else '
                         'machine.py antprox) in front of the test server, the client\'s global and master connections '
                         'through it, the account login and the network gate\'s control port direct; needs --testserver')
    ap.add_argument('--net7bin', help="--live: antprox's /NET7BIN (default machine.py net7_bin)")
    ap.add_argument('--out', metavar='DIR', help='the session root in place of .work/e2e (env ENB_E2E_OUT)')
    ap.add_argument('--antprox-arg', action='append', metavar='ARG',
                    help='one more antprox argument, with --live or --front (repeatable; an ARG starting with - or / needs --antprox-arg=ARG)')
    ap.add_argument('--db-snapshot', nargs='?', const=6, type=db_snapshot_arg, metavar='AVATAR',
                    help="--live: dump the avatar's rows (default 6) before the run and put them back after it "
                         "(in place through the control port, else Net7.exe restarted); 'schema': the whole "
                         'net7_user schema (a scenario that creates or deletes a character)')
    ap.add_argument('--manifest', metavar='FILE', help="run: write the run (each scenario's verdict and folder) to "
                                                      'FILE as JSON; compare and retail read it')
    ap.add_argument('--no-shots', action='store_true', help='compare / retail: packets and verdicts only')
    ap.add_argument('--detail', action='store_true', help='retail: the packet and shot details under each DIFF')
    ap.add_argument('--retail-run', metavar='MANIFEST', help='retail: reuse this retail run instead of a new one')
    ap.add_argument('--read-only', action='store_true',
                    help='the read-only install run (readonly.py, T4): the instance and its data copy denied to '
                         'writers while the client runs; --testserver and a client that honours the user roots only')
    ap.add_argument('--panels', action='store_true',
                    help="the web panels (test-plan C17, minimal): their requests to a local host on loopback "
                         '(panelhost.py, panelhost.jsonl; nothing is forwarded), the browser engine\'s calls to '
                         'panels.jsonl (d3d8shot_panel.c)')
    ap.add_argument('--panel-redirect', nargs=3, action='append', metavar=('MATCH', 'STATUS', 'LOCATION'),
                    help='--panels: the first request whose URL contains MATCH answered STATUS with Location: '
                         'LOCATION (repeatable)')
    ap.add_argument('--binding', choices=('shim', 'native'), default='shim',
                    help='harness-client binding: shim (d3d8.dll/mss32.dll proxies, default) or native (-HARNESS, '
                         'no proxy DLLs, file-backed framemap; contract 1.8 TB-3)')
    ap.add_argument('--draw-proxy', action='store_true',
                    help='run --binding native only: the log-only d3d8 proxy (run_reference.py build-log) beside the '
                         'exe as d3d8.dll, the client\'s D3D8Log_Frame frames logged to dev_NAME_<frame>.json in the run '
                         'folder; removed at close (README.md)')
    ap.add_argument('--camera-track', action='store_true',
                    help="camera-track.txt: the camera's view matrix about every 2nd frame, the whole session")
    args = ap.parse_args(argv)
    args.record = args.command == 'record'
    why = observer_refusal(args)
    if why:
        print(why)
        return 2
    if getattr(args, 'panel_redirect', None) and not getattr(args, 'panels', False):
        print('e2e: --panel-redirect needs --panels')
        return 2
    why = settle_server(args)
    if why:
        print(f'e2e: {why}')
        return 2
    if getattr(args, 'testserver_defaulted', False) and not args.names and args.command in ('run', 'retail'):
        import baseline                 # the default set as the recorded playback serves it: the ts_* have scripts of their own
        args.names = [n for n in scenario_names(False) if n not in baseline.DET_SERVERS]
    global OUT
    if args.out:
        OUT = os.path.abspath(args.out)
    if args.net7bin is None:
        sys.path.insert(0, HERE)
        import machine
        args.net7bin = machine.get('net7_bin')
    if args.read_only and args.command != 'run':
        print('e2e: --read-only is for run')
        return 2
    if args.read_only and args.retail:
        print('e2e: --read-only refused for retail: it writes in place by design (C-PRC-8)')
        return 2
    if args.binding == 'native' and args.command != 'run':
        print('e2e: --binding native is for run')
        return 2
    if args.record:
        if args.retail and args.instance == 'e2e':
            print('e2e: --retail needs --instance NAME of its own')
            return 2
        if args.exe is None and not args.retail:
            args.exe = default_exe()
        if os.path.basename(args.exe or '').lower() == 'client-exact.exe':
            args.retail = True                  # the exact image runs as retail is (D326)
        os.makedirs(OUT, exist_ok=True)
        sys.path.insert(0, HERE)
        return record(args)
    if args.command == 'gadgets':
        return gadgets_command(args)
    if args.command == 'compare':
        if len(args.names) != 2:
            print('e2e: compare DIR_OURS DIR_RETAIL (two run folders under .work/e2e)')
            return 2
        return compare(args.names[0], args.names[1], shots=not args.no_shots)
    if args.command == 'retail':
        if args.live:
            print('e2e: retail compares test-server runs only')
            return 2
        if args.exe:
            args.exe = os.path.abspath(args.exe)
        if args.instance == 'e2e':
            args.instance = 'cmp'
        os.makedirs(OUT, exist_ok=True)
        return retail_check(args)
    names = args.names or scenario_names(args.live)
    try:
        gadgets = load_gadgets(keys=GADGET_KEYS)
        scs = [load(n, gadgets) for n in names]
    except ScenarioError as e:
        print(f'e2e: {e}')
        return 2
    if args.command in ('list', 'check'):
        for sc in scs:
            print(f'{sc["name"]}: {len(sc["steps"])} steps ({len(sc["steps"]) - sc["own"]} own)'
                  + (f'; expected-fail: {sc["expected_fail"]}' if sc['expected_fail'] else ''))
        return 0
    if args.retail and args.instance == 'e2e':
        print('e2e: --retail needs --instance NAME of its own')
        return 2
    if args.exe is None and not args.retail:
        args.exe = default_exe()
    if os.path.basename(args.exe or '').lower() == 'client-exact.exe':
        args.retail = True                  # the exact image runs as retail is (D326)
    sys.path.insert(0, HERE)
    if args.binding == 'native':
        import clientrun
        if args.retail or clientrun.runs_as_retail(args.exe) or userroots._is_retail_kind(
                clientrun.window_tag(args.exe), args.retail):
            print('e2e: --binding native refused for retail / client-exact (shim-only binaries)')
            return 2
    why = draw_proxy_refusal(args)
    if why:
        print(f'e2e --draw-proxy: {why}')
        return 2
    if args.read_only:
        # refused before anything is lifted, copied or denied: retail, client-exact, another kind, no test server
        import clientrun
        import readonly
        why = readonly.refusal(clientrun.Inst(args.instance, args.exe, args.retail, tag=args.tag), args)
        if why:
            print(f'e2e --read-only: {why}')
            return 2
    os.makedirs(OUT, exist_ok=True)
    snap = None
    if args.db_snapshot is not None:
        if not args.live:
            print('e2e: --db-snapshot needs --live')
            return 2
        snap = db_snapshot(args.db_snapshot, os.path.join(OUT, time.strftime(STAMP) + '-db-snapshot'))
        print(f'e2e: --db-snapshot: ' + ('the schema' if args.db_snapshot == DB_SNAPSHOT_SCHEMA else
                                          f'avatar {args.db_snapshot}') + f' saved to {snap}', flush=True)
    sqls = [q for sc in scs for q in sc.get('db_sql', [])]
    if sqls and args.testserver:
        # the database state a db-sql line sets was the recording's (docs/test-server.md section 12)
        print(f'e2e: {len(sqls)} db-sql line(s) not run: the test server plays what Net-7 sent with them', flush=True)
        sqls = []
    if sqls and snap is None:
        print('e2e: a db-sql header needs --live --db-snapshot (its restore undoes the statement)')
        return 2
    for q in sqls:
        _db_run(db_restore_cmd(), q + ';\n')
        print(f'e2e: db-sql: {q}', flush=True)
    t0 = time.time()
    try:
        if args.read_only:
            import readonly
            import clientrun

            def repoint():
                base = os.path.join(os.path.dirname(clientrun.RELEASE), 'inst', args.instance)
                if os.path.isdir(base):
                    clientrun.repoint_data(base)
            # every way out lifts the deny (and a leftover one first), then points the junctions back
            with readonly.guard(args.instance, after=repoint) as g:
                results = run_all(scs, args, lambda res: print(summary_line(res), flush=True))
            if g.problems:
                print(f'e2e --read-only: LIFT INCOMPLETE: {"; ".join(g.problems)}', flush=True)
                READONLY_RESULTS.append(False)
        else:
            results = run_all(scs, args, lambda res: print(summary_line(res), flush=True))
    finally:
        if snap:
            db_restore(snap, args.net7bin, lambda m: print(m, flush=True))
    bad = sum(verdict(res) in ('FAIL', 'XPASS') for res in results)
    if args.manifest:
        observer, draw_proxy = run_audio_observer(args, results), run_draw_proxy(args, results)
        with open(args.manifest, 'w', encoding='utf-8') as f:
            json.dump({'instance': args.instance, 'retail': bool(args.retail), 'exe': args.exe,
                       'binding': args.binding,
                       'server': run_server(args), 'front': run_front(args, results),
                       **({'audio_observer': observer} if observer else {}),      # only an experiment has the key
                       **({'draw_proxy': draw_proxy} if draw_proxy else {}),
                       'exe_dlls': RUN_EXE_DLLS, 'net_profile': run_net_profile(results),
                       'scenarios': [{'name': r['name'], 'verdict': verdict(r), 'out': r.get('out'),
                                      'failure': r.get('failure'), 'window_tag': r.get('window_tag'),
                                      'net_profile': r.get('net_profile'),
                                      'binding': r.get('binding', args.binding)}
                                     for r in results]}, f, indent=1)
    print(f'e2e: {len(scs) - bad} of {len(scs)} as expected in {time.time() - t0:.0f} s; logs under {OUT}')
    if args.read_only:
        ro_bad = READONLY_RESULTS.count(False) + (not READONLY_RESULTS)
        print(f'e2e --read-only: {READONLY_RESULTS.count(True)} of {len(READONLY_RESULTS)} session(s) PASS'
              + ('' if READONLY_RESULTS else ' (no session checked)'), flush=True)
        bad += ro_bad
    if not args.keep:
        import clientrun
        clientrun.clean(args.instance)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
