# E&B Test Plan

The project's test plan: how the clients of Earth & Beyond are proven to behave as the retail client does, for the
life of the project. It covers the port (EnB-Next's transitional and portable clients) and the harness that compares
them (this repository).

This document holds what stays true. Status that changes run by run lives elsewhere:

- [`test-status.md`](test-status.md): the current status, the dated measurements, the order of work;
- [`client-contract.md`](client-contract.md): what a client must expose to be tested (normative, versioned);
- [`determinism-census.md`](determinism-census.md): where the retail client reads time, randomness and threads, and
  how each source was brought under control;
- [`test-server.md`](test-server.md): the test server, the network gate, the masks, parallel runs;
- `tools/harness/README.md`: every tool's usage;
- GitHub issues: the bugs (section 5).

Case IDs (UI-xx, SP-xx, AU-xx and the rest), bug IDs (B-xx) and tool IDs (C1-C7) are stable and never reused. The old
plan's section numbers moved: appendix A maps them.

## 1. Principles

- **Retail is the truth.** An expected result comes from the retail `client.exe` wherever the client's behaviour can be
  observed. A test whose expected result comes from one of our builds says so (base O in section 4). Retail is either
  image (D287): the Net-7-era install (249f8524) or EA's shipped one; a run names which, and over which data.
- **Exact, not tolerated.** The harness controls everything the client takes from outside (its time, input, network
  and background threads), so two runs of one client are equal: every message byte, draw, audio event and pixel. A
  difference between two clients is then behaviour. No difference is settled by widening a tolerance or adding a mask.
  A mask needs evidence that retail never wrote the bytes and no server reads them (`pktmask.py`). A client whose
  arithmetic or renderer is its own (EnB-Next's) is compared with retail exactly on the discrete layers only; its
  floats and pixels differ by design, never under a tolerance fitted to the observed deltas, and every discrete
  difference is fixed or attributed (contract O-0.1, O-0.7, O-0.8).
- **Never silent.** A comparison names what it did not compare: NOTHING COMPARED for a layer with no data, NOT
  DECLARED for a layer the client does not provide, NOT COMPARABLE for runs taken differently. A SAME over nothing is a
  harness bug.
- **Driven, not replayed.** A test drives the client with a player's input against a server scripted for the test.
  Recordings are conformance data for the test server (what a real server sent) and the carrier of EA's own server
  content; they are not how the client's answers are tested.
- **One contract for every client.** Every client under test exposes the same observations through the harness-client
  contract: the shim (the proxies) for binaries we cannot change, a native test layer for EnB-Next. Every oracle states
  how it is observed under the contract, so it survives the port.
- **Capture once, keep the baseline.** Baselines live in the private store `Open-EnB/baselines-det` with a manifest that
  names the client's image, the data, the settings, the machine, the harness commit, the proxies' builds and the
  contract version. Each baseline is three runs (retail's: two), exact against each other.
- **Usable on any device.** No tool holds a machine's paths (`machine.py`'s config). Comparing a run against the store
  needs neither the retail client nor Windows. The harness itself is made cross-platform for the portable client
  (section 6).
- **Target the risk.** A P0 or P1 case names the risky code it reaches (`docs/data/not-exact.md` in EnB: the functions
  that are field-offset, functional or shape).
- **Two repositories, both in git.** Tools, scenarios, the test server and this plan live here (public). Everything
  that comes from running the game lives in `Open-EnB/baselines-det` (private): baselines, manifests, recordings,
  database snapshots. (The older `Open-EnB/baselines` holds the real-clock runs and is to be deleted.) The game's files go in neither: each device supplies its install and the tools check it by SHA-256.

### The layers of evidence

A function is proven the client's by the lowest layer that can see it. Byte-exact code needs nothing above L0. A
function that is not byte-exact is covered only when an L3 or L4 case reaches it with an oracle that would show its
difference.

| Layer | What it compares | Tool | What it cannot see |
|---|---|---|---|
| L0 | **Bytes.** Each function against the client's, and the whole linked image section by section | EnB: `verify.py`, `pairs_cmp.py`, `tools/re/imagediff.py`, `peidentity.py` | Which object a relocated field names; anything not exact |
| L1 | **Static audits.** Relocation targets, argument slots, field offsets, constants, read against the client's code | EnB: `relocaudit.py`, `behaudit.py`, `layoutdiff.py`, `seedcheck.py` | What the reader did not think to compare |
| L2 | **Trace programs.** One subsystem driven with recorded input | EnB `tools/tests`: udpreplay, auxreplay, kerneltest, clienttest; EnB-Next's library tests | The UI, the renderer, sound |
| L3 | **Recorded playback.** The whole client against the test server playing a recording, paced by the client's frames | `e2e.py --det --testserver replay` (the default set) | Anything the recording's server did not send; answers to the client's own input |
| L4 | **Driven scenarios.** The whole client against the test server scripted for the test | `e2e.py --det --testserver SCENARIO`, `detrun.py` | Server behaviour the test server does not script yet |

Until a scenario moves to the test server, L3 and L4 run by the old method (section 2.6): antprox `/REPLAY` and the
local Net-7 server, on the real clock, judged against the spread of stored retail runs. Those verdicts are weaker and
say so (section 4's legend).

## 2. The method: the deterministic test bed

### 2.1 Why

Measured against itself on the real clock, retail does not reproduce: one retail control read 1 of 26 default
scenarios SAME against the store, and a stored run against the other four 19 to 21 of 26. The causes were not noise to
measure but inputs the harness did not control: the clock (a planet turns with `timeGetTime`, every `RandomClass`
advances with the frames), the recording's own pace, the frame pacing of the capture, random sample picks, background
threads on real time, and the host's state. A tolerance learned from a few runs taken one way fails runs taken another
way. The test bed removes the variation instead: the client's time advances only when the harness says, and everything
from outside reaches it at a fixed frame. Retail against retail is then exactly equal, and a difference between two
clients on a discrete layer is behaviour (a client with arithmetic of its own differs in floats and pixels by design:
contract O-0.7).

### 2.2 What the harness controls

| Input | How (shim for retail and client-exact) | Contract |
|---|---|---|
| Time | A virtual clock (`detclock.c`): a fixed start, 1/60 s per frame at each Present, the main thread's own sleeps and timed waits added at once, a fixed wall clock (2004-03-16 UTC) and time zone; every clock the program and its modules read, by import patching | C-CLK |
| Presents that are not the frame's own | The loading screen's per-message Presents leave the clock (`D3D8SHOT_CLOCK_LOADPRESENT`) | C-CLK-14 |
| Waits on other threads | Lock spins and Miles' own sleeps leave the clock (`D3D8SHOT_CLOCK_NOADVANCE`, `Miles_Wait`) | C-CLK-15 |
| Background threads | Three barriers, one per kind of thread the census found: the texture loader's queue (loader), a one-shot worker (exit), WWAudio's delayed-release thread (release). Their results become visible only at frame points fixed by the frame number and the virtual clock | C-BGW |
| Seeds | The host's entropy (disk space, machine and user names, process id) reads constants; seeds taken from time repeat with the clock | C-CLK-8 |
| Input | Keyboard and mouse only from the harness's queue, delivered at a named frame; the virtual cursor and key state | C-INP |
| The harness's own pace | The hold: the client waits at a frame point until the harness has queued everything for the next frame, so no step is late, whatever the host's load | C-HLD |
| Network | The test server (C++, `tools/testserver/`) speaks the client's own protocol with no proxy, runs on the client's virtual clock through the network gate, and is scripted per test; the client is pointed at it in-process (`detnet.c`), nothing on disk or in the registry changes | C-NET, test-server.md |
| Audio | Miles' position, length and loop answers from the virtual clock (`mss32log.c`); no client under test asks Miles for status or end-of-sound (C-AUD-6); `AIL_background` answers 0 (C-AUD-8; #144; measured, no reference changes) | C-AUD-5, C-AUD-6, C-AUD-8 |
| Start state | Each session from the instance's pristine files (`clientrun.Inst.prepare`) | C-PRC-8 |
| The desktop | No window on a monitor, never the foreground, no mouse capture; dialogs answered unseen; a mutex name per launch; every client in a kill-on-close job | C-PRC |

The census (determinism-census.md) lists every source of time, randomness and threads in `client.exe` and each one's
treatment. A new source found later gets a census row and a treatment before any verdict depends on it.

### 2.3 A run

- `e2e.py --det` turns the whole layer on (`detswitches.py` sets each exe's per-exe switches from its SHA-256);
  `--testserver SCENARIO` starts the test server (`replay` for the recorded default set, or a scripted scenario).
- `detrun.py SCENARIOS --retail N --ours M [--exe PATH] [--parallel K]` runs N retail and M other runs, compares them
  pairwise with `baseline.py compare-runs`, and prints each run's health: barrier timeouts, gate bytes lost, late
  steps, given-up holds. A run with any of them is not deterministic and no verdict is drawn from it.
- `--parallel K` runs up to K clients at once, each in a slot of the host-wide client lock (`clientlock.py`), with its
  own instance, mutex name and test server. Parallel runs are exact against serial ones.
- Pilot steps (`walk-to`, `face`, `pose`) still run on the real clock; scenarios that use them are not deterministic
  until they are rewritten by frame.

### 2.4 Verdicts

- **Exact** for every declared layer (section 3.1): `baseline.py compare-runs` (two runs) and `verify --exact` (a run
  against the store). Shots are exact to the pixel, between two different clients, or when a build can't be named, outside `shot_mask.txt`'s rectangles; messages byte-exact outside
  `pktmask.MASKS`, each masked byte counted on its line.
- A scenario reads SAME only when every declared layer it has data for is equal; a layer with no data reads NOTHING
  COMPARED; a layer the client does not declare reads NOT DECLARED (contract C-DCL-4).
- Retail against retail is the control. A scenario whose control is not exact has no verdict for any other client
  until the control's cause is found and removed.
- Between different clients the pairing is by frame (present for present). Where a client's frames legitimately
  differ (a different game loop), the pairing is by scenario step (contract O-0.5).

### 2.5 Phases of the test bed

The phase numbers are cited across the harness (code comments, census, test-server.md). Their status is in the status
doc.

| # | Work | Exit |
|---|---|---|
| 0 | Census: each source of time, randomness and threads counted per thread and caller | every source has a treatment: virtualize, barrier, gate or harmless |
| 1 | The virtual clock and fixed epoch | two retail runs of the screens before the server give identical draw logs and frame counts at every shot |
| 2 | The frame barriers (loader, one-shot worker, release) | background work done at the same frame on every run |
| 3S | The test server: launch, login, character select and create, deterministic and scriptable | UI-01 and UI-02's paths: retail three times identical, then ours |
| 3R | The test server's recorded playback, paced by the client | the recorded default set exact, retail against retail |
| 4 | Input and shots by frame; the hold | the default set's shots at the same frame every run |
| 5 | Audio from the virtual clock | audio event logs equal across retail runs, sample ends included; no status or end-of-sound from real time (contract C-AUD-6, C-AUD-8) |
| 6 | The store captured again under `--det`; `verify --exact` against it | retail 26 / 26 SAME against the store three runs in a row; then each client |
| 7 | M4, the hook layer: the contract met by a native test layer, proven on a D3D8 build to give the shim's logs | contract conformance (contract section 14) on EnB-Next's transitional client, both bindings on one binary (gate G4) |
| 8 | The live scenarios driven on the test server (station entry and its terminals, space, combat, the account and creation screens), replacing Net-7 and antprox | each live set's control exact under `--det`; the old store's run for it retired |

### 2.6 The old method, and what it got wrong

Until 2026-12-15 every L3 and L4 case ran on the real clock through antprox (`/REPLAY` for recordings, a proxy in
front of the local Net-7 server for live sets), and a verdict was SAME when a run of ours fell inside the spread of
3 to 5 stored retail runs (`noise.json`, `ssim.py`, `audio3d.py`, `camtrack.py`). The store's runs of 2026-12-14 / 15
remain the baseline for every scenario not yet moved (section 4), read-only.

These assumptions of that method are known to be wrong. A conclusion that rests on one of them is re-checked under
`--det` before it is relied on (issue-migration.md applies this to the old bug ledger):

| Wrong assumption | What it did | Found |
|---|---|---|
| Real-clock timing and frame jitter are noise | Shots, draws and audio landed at different frames run to run; the spread absorbed real differences | the census; retail control 1 / 26 |
| A stored run may be compared with a spread that includes itself | A run matched itself and read SAME | fixed in 27b2029 (leave-one-out) |
| antprox places every client's input alike | Ours' inputs were placed by the wire's estimate, retail's at its own frames: ours "jumped" at a warp's start (B-31) | 2026-11-28; antprox-rs RS25 (D322) |
| Net-7's state and timing are fixed | Server-side randomness, database drift between runs, the job board, mob death distance and tick timing changed results | B-08, SP-11, SP-13 |
| RETAIL-UNSTABLE means retail varies | Most were the harness: e2e steps queued after their frame (LATE), a draws-stable signature hashing texture pointers, WWAudio's release thread on real time, Miles' sleep moving the clock | the jitter and release-barrier work, 2026-12-16 |
| Bytes a client sends are all its behaviour | Some are uninitialised heap or stack bytes no server reads (LOGIN 96-103, name leftovers); they differ run to run | `pktmask.py`, test-server.md section 10 |
| The proxies in a tree are current | A battery ran with an mss32log and a d3d8shot older than their fixes | 2026-12-16; rebuilt, and manifests must record them (section 3.2, C1) |

## 3. Oracles and tools

### 3.1 Oracles

Each oracle is a layer of the contract (contract section 13). Run to run and between clients of one build every layer
is exact.

| Oracle | Retail source | Compared by | Against retail | Profile | State |
|---|---|---|---|---|---|
| Network messages, both directions | the test server's log | `compare-runs`, `verify --exact`, `logcmp.py --time`, `pktmask.py` | exact, masks only; float fields by reviewed per-field rules (contract O-NET-4); a native client from `GLOBAL_CONNECT` on, sign-in by its fields | network | built; float rules and cross-client start to build |
| Frame record | `detclock_frames.txt` | `detcensus.py frames` | exact where frames are present for present; the end of a session by contract section 14 | core | built |
| Event log: load events, input lines, marks | `d3d8shot.log`, the stamps file; load events derived from the probe lines (`loadevents.py`) or logged by the client (contract C-EVT-6) | e2e waits; `loadevents.py compare`; compared per frame in `compare-runs` (gate G2a), the last scenario's end by contract O-EVT-4 (to build) | exact (writable roots by name and result) | core | waits built on probe lines; derivation and comparison built (PR #63); the new end to build |
| Draw log, device form | the d3d8 proxy | `drawlog_exact_diff` | exact for client-exact; another arithmetic: counts, states, textures and draw order exact, floats not (contract O-0.7, O-DRW-4) | draw | built (format 2: every float as its exact bits, compared by bits; format 1 files by `%.7g`) |
| Draw log, semantic form | derived from the device form; native above SDL_GPU | `semdraw.py` (TestBench #137, merged) | discrete fields and order exact; floats not compared exactly (contract O-DRW-4); the verdict is at best `PARTIAL` (O-DRW-5; it passes a gate only as the contract's Q1 says) | draw | built (derived and native form) |
| Game state | a proxy hook reading retail's objects (contract C-STA-3); the transitional client through the shim's `D3D8Shot_State` (contract C-STA-4) | `statelog.py compare` (to the last scenario's `frame_end`, O-STA-4); in `compare-runs` to build | discrete fields and random-draw counts exact; floats not compared exactly (contract O-STA-2) | state | built (the hook, PR #73; the export, PRs #64, #75); `rng` from the hook and the comparison in `compare-runs` to build |
| Audio events and values | `mss32log`; a native client's own log (contract C-AUD-7) | `audio_exact_diff`; the values from the summary's schema 2, `audio_values_diff` (contract C-AUD-4, O-AUD-2) | exact for client-exact; another arithmetic: items with frames, positions and integer settings exact (O-0.8), the 3D floats not compared (O-0.7) | audio | built (values: PR #81, references re-captured in `baselines-det` 51dbc67); the guard on Miles' real-time functions built (TestBench #139) |
| Pixels | the back buffer before Present | `shot_exact_diff` | exact for retail and client-exact; another arithmetic by contract O-PIX-3. Another renderer against D3D8 on the controlled scene (gate G6, RD-07), its gameplay shots against retail then reported only (contract Q4, Q6: *owner, 2026-12-23*) | pixels | built; the scene's judge is `gfxjudge.py` (#187), its limits accepted (G6) |
| Output files and settings | the instance's `release\` and `Data\client\{ini,output}` against its pristine snapshot; settings read-only | `outfiles.py compare` (C4), on its own, not in `verify --exact` | exact, by leaf name on retail's logical locations | core | built (T2, PR #84); the stored runs keep no output files yet |
| Movie frames | a binkw32 logging proxy; an offline decode by the game's Bink | `movielog.py` (TestBench #141, merged), `bikref.py` (built) | frame index and picture exact, for another decoder too (contract O-MOV-1 to O-MOV-3); the last frame is a gap (O-MOV-4) | none | partly built |

**Particles and shared randomness.** The client's particle systems draw from one shared random generator
(`Vector3Randomizer::Randomizer`), and a buffer consumes values when it first renders. So a one-frame visibility
flip anywhere, for example a frustum test decided by one float ulp, shifts every random particle after it (EnB-Next
#37b: a jet trail hidden for one frame at play6's frame 4714 moved the generator by 60 values). Against retail,
particle draws after such a flip are not compared exactly and are never given a tolerance: they are compared up to
the first attributed flip, or aligned on the generator's position (its seed and index, which the proxy's probes can
read, and the state log's `rng` counts, contract C-STA-1), and the rest is reported as attributed to that flip, which
names the function, its operands and both results (contract O-0.8). Run to run and between clients of one build they
stay exact. This matters for every EnB-Next client once its arithmetic is its own (`enb::det`, not VC6's x87), which
meets different knife-edges.

### 3.2 Tools and their state

Built means usable today and covered by `tools/test_*.py`. What is left is named in the row. Usage is in
`tools/harness/README.md`.

| ID | Tool | State | What is left |
|---|---|---|---|
| C1 | **Baseline store and manifest** (`baseline.py capture / verify / list / compare-runs / verify --exact`, `builds.py`, `machine.py`) | built: `capture` runs `--det` against the test server, stores only runs that are exact against each other, and records the contract version, the harness commit, every build and the event log's probe lines; no noise.json (`exact.json`); stale builds refused | a second retail data set (EA's); the live sets as they reach the test server |
| C2 | **Audio log**: the MSS32.DLL proxy (`mss32log.c`, `audiolog.py`) | built; positions, lengths and loops on the virtual clock | the guard on Miles' real-time functions (C-AUD-6; TestBench #139, merged); `AIL_background` (C-AUD-8; #144, merged); the table of intended audio differences (O-AUD-3) |
| C3 | **Draw and camera log per shot** (`D3D8SHOT_DRAWLOG`) | built, with texture matrices and every float's exact bits (format 2) | the `rgba8` texture hash and the semantic draw log (C-DRW-2; TestBench #137, merged); the log-only proxy (C-DRW-4; withdrawn in contract 1.15) |
| C4 | **Settings and output files** (`outfiles.py`) | built (T2, PR #84): e2e records each session's output files (`RUN\outfiles.json` and a copy of each file); `outfiles.py compare` diffs two runs, the whole tree by relative path within one client, by leaf name on retail's logical locations between clients, per-user files mapped back by EnB-Next's user-files design's section 2 rules, an instance write by a client given the per-user roots a FINDING, timestamps exact by default; the settings are also read into each manifest | the stored runs keep their output files; then C4 in `verify --exact` (it is a command of its own because the stored runs hold none) |
| C5 | **Frame-time log** | partly: the virtual frame record (`detclock_frames.txt`) | real frame times per fixed scene, for performance (RD-05) |
| C6 | **Modifier keys and chords** in the scenario language and the proxy | built | |
| C7 | **UI layout query** (`d3d8shot_ui.c`, `uilookup.py`, `gadgetkeys.py`) | built | |
| C8 | **The clock layer** (`detclock.c`): virtual clock, epoch, rebase, load-present, no-advance, Miles' waits, seeds, the three barriers | built | the contract declaration (`contract.json`, the `contract:` line) |
| C9 | **Frame schedule and hold** (`framesched.py`, the proxy's queue and hold) | built | the file-backed control words for non-Windows hosts (C-HLD-7) |
| C10 | **The test server** (`tools/testserver/`) | partly: login, character select and create, master and sector over EA-UDP, recorded playback with handoffs, the network gate, scripted INI scenarios, station and space entry from recordings | station and space content driven (terminals, vendors, jobs, manufacturing, combat, landing and gate cameras), the camera-control messages Net-7 never sends (B-01), fault answers for AUTH-01..04, reconnect; Linux and macOS builds |
| C11 | **The exact checker** (`compare-runs`, `verify --exact`, `pktmask.py`, `logcmp.py`, `loadevents.py`) | built | NOT DECLARED from `contract.json`; cross-client message comparison from `GLOBAL_CONNECT`, float fields by reviewed rules; step-anchored pairing; the load events per frame (G2a); state and semantic-draw readers |
| C12 | **The deterministic runner** (`detrun.py`, `--parallel`, `clientlock.py`, `deskguard.py`, the kill-on-close job, per-launch mutex, relaunch guard, `hostload.py`) | built on Windows | process groups, the desktop guard and the client lock on Linux and macOS |
| C13 | **Window title tags** (`D3D8SHOT_TITLE_TAG`) | built | |
| C14 | **Diagnostics**: the draw trace, the LOD trace, the census, the draw dump, the texture log, `dumpquads.py`; debuggers (cdb / WinDbg, Frida) under the README's rules | built | |
| C15 | **State log** for retail and client-exact (a hook, C-STA-3) and for the transitional client (`D3D8Shot_State`, C-STA-4) | built: `d3d8shot_state.c`, `statehook.py`, `statelog.py` (PRs #64, #73, #75) | the `rng` counts from retail's generators; client-exact's statics without the relocation translation once its `.data` and `.bss` match retail's (EnB#703) |
| C16 | **Movie oracle**: a binkw32.dll logging proxy (`binkw32log.c`, `movielog.py`) and the offline decode with its frame-hash manifest (`bikref.py`) | partly: `bikref.py` built (TestBench #142); the proxy built (#141) | the proxy's client runs; the native movie log and retail's schedule (contract section 13.6) |
| C17 | **Web panel capture**: a BrowserEngine.dll COM proxy logging each panel's name, rectangle, address and bridge calls | partly (minimal, for WB-03): `d3d8shot_panel.c` hooks client.exe's `CoCreateInstance` of the engine (registered to the install's DLL, so no proxy DLL) and logs `IFEBrowserEngine2`'s calls and the game interface's bridge calls (`panels.jsonl`); `panelhost.py` answers the panels' requests on loopback through a per-process proxy, name lookups refused (`e2e.py --panels`) | WB-01 to WB-03, as retail reference only (EnB-Next removes the browser): scenario assertions on the log, the PIT panel's trigger (a starbase web terminal), the `IFEBrowserInstance2` calls from the page side, the navigation events |
| C18 | **Cross-platform harness** (contract appendix C) | to build | native launch (`-HARNESS`, no proxy copy, the native keys); the runner, lock and desktop guard off Windows; the test server on Linux and macOS |
| C19 | **CI** | the unit tests are hosted; the rest runs by hand on the project's own machines (gate G7) | section 8 |

The old method's tools stay for the old store and become reference-data tools for another renderer: `noise.json`,
`ssim.py` (RD-02), `audio3d.py` (AU-02), `camtrack.py` (SP-01 to SP-03), `pldcheck.py` (SP-12), `texlife.py`.

### 3.3 Still to build, in the order the gates need it

1. The load events compared per frame (C11; gate G2a), and the scenarios' file patterns on load lines (built); the
   output-files diff (C4; built, T2): the stored runs keeping their output files.
2. The contract's harness side: `contract.json` in the shim, NOT DECLARED, the native launch (C8, C11, C18; gate G4).
3. Test-server scripts for authentication faults and reconnect (C10; gate G3).
4. The guard on Miles' real-time functions and `AIL_background` (C2); the movie oracle (C16) (gate G5).
5. The semantic draw log (C3) (gate G5, before a change to rendering merges: contract Q9, *owner, 2026-12-23*); the scene's metric
   and thresholds (gate G6: contract Q4, *owner, 2026-12-23*).
6. The live sets driven on the test server (C10, phase 8).
7. The cross-platform harness and CI (C18, C19; gate G7).

## 4. Test cases

### 4.1 Legend

**Case**: `yes` written and passing on retail; `part` some of its steps or aspects are written; `no` not written;
`out` out of reach in retail (no caller in client.exe); `unit` a unit check, not a scenario.

**Baseline**: how retail's expected result is held today.

- `D`: `--det` on the test server; retail against retail measured exact (serial and parallel). Not yet in the store
  (phase 6).
- `S`: the old store: five retail runs of 2026-12-14 / 15 (antprox-rs RS25-RS27), real clock, spread verdicts.
- `W`: retail runs only in a working folder, not stored.
- `E`: EnB's own tools (bytes, static checks); no scenario.
- `-`: none.

**Server**: `RP` recorded playback (the test server's for `D`, antprox `/REPLAY` for `S`); `TS` driven on the test
server; `N7` live on the local Net-7 server through antprox.

**Base**: `R` retail is the expected result; `O` our build is (no retail oracle).

Priorities: P0 before the port starts; P1 before the phase that needs it; P2 when convenient. Per-run verdicts of ours
and EnB-Next's clients against retail are in the status doc, not here.

Out of reach in retail (no caller in client.exe, `client.py callers`): AVI capture, DirectDraw (Prep_Direct_Draw,
Set_Video_Mode), `AIL_open_3D_listener` (0xA03A50) and the GDI HTML viewer with its GIF decode (HtmlFileLoaderClass's
vtable 0xB043F0, HTMLViewer 0x76FFD0). The petition terminal (ui_pterm 0x5DDCA0) is never built. No case is written
for them.

### 4.2 UI screens with rewritten functions

| ID | Pri | Scenario | Risky code reached | Oracle | Base | Scenario files | Case | Baseline |
|---|---|---|---|---|---|---|---|---|
| UI-01 | P0 | Create a character: race, profession, every appearance tab, Random Appearance, ship customisation, name, confirm; the server's stored character compared | ui_avatr (0x557290, 0x5594B0), ui_shipcust / ui_ship_cust (7), avatar 0x781EA0 / 0x782200 | Messages, shot per tab, draw log, stored character | R | `ui_charcreate`, `ui_charname`, `ui_charcreator`, `ui_chardecal_swatch`, `ui_chardecal_secret` (N7); `ts_charcreate` (TS, a shortened path) | yes | S; `ts_charcreate` D; the `ui_*` D (test server); `ui_chardecal_secret` D (an expected crash, B-42) |
| UI-02 | P0 | Registration and account screens: server list, slot select, every back-out path | ui_registration 0x5FA0B0, 0x5FBD30, 0x5F00C0 | Messages, shots | R | `ui_account` (N7); `ts_account` (TS, the same steps) | yes | S; `ts_account` D |
| UI-03 | P0 | Starbase: enter, walk every room, change rooms, open every terminal, name tags, leave | ui_starbase (9 functions) | Shots and draw log per room, camera pose, messages | R | `sb_rooms` (N7, pilot steps) | yes | W |
| UI-04 | P0 | Vault: Shift+I, deposit, withdraw, sort | ui_vault (3) | Messages, shots | R | `sb_vault`, `sb_vault_ops` (N7) | yes | W |
| UI-05 | P1 | PDA cargo and equipment: move, stack, equip, unequip, the Credits line | ui_pda_cargo (4), ui_pda_equip 0x5D2210, ship_equip_pip | Messages, shots | R | `ui_cargo_equip` (N7); `cargo` (RP) | part (no equipment-pip drag) | S; `cargo` D |
| UI-06 | P1 | PDA faction page | pda_faction | Shot | R | `pda_faction` (RP) | yes | D, S |
| UI-07 | P1 | Skills, slot data and slot info windows | ui_skills 0x62D730, ui_slot_data, ui_slot_info 0x630070 | Shots | R | `play1_windows` (RP: skill info) | part | D, S |
| UI-08 | P1 | Chat: tabs, channels, scroll-back, long lines, symbol chat; saved channels' rejoin; the chat panel dragged by its back | chatgadg (4), ui_chat_panel 0x5689D0 / 0x56B700, ui_option_channel 0x5C9580 / 0x5C9740, SClient 0x749ED0, ui_symbolchat 0x64A9B0 | Messages (payload bytes), shots | R | `chat`, `chat_windows` (RP); `ui_chat_rejoin` (N7) | part (no drag step) | D, S; `ui_chat_rejoin` W |
| UI-09 | P1 | The screens scenarios do not reach yet: ui_manu_util, ui_avatar_dialog, ui_interrupt, ui_skill_info, ui_dynamicwindow, ui_scan, ui_shard | ui_scan 0x60D8D0, ui_shard 0x616220 and others | Shots, messages | R | `play1_windows` (skill info, symbol chat), `_play4` (the interrupt display) | part | D, S; `_play4` W |
| UI-10 | P1 | Text rendering: every font, word wrap, clipping, proportional fonts, colour codes, a font with Scale != 1 | fontsys Update_Text 0x6D64C0, Get_Obj_Space_Bounding_Box, font32bit | Shots of a text test window | R | | no | - |
| UI-11 | P1 | In-game HTML with GIFs | html/image/gifload | Shot; GIF decode hash | R/O | | out | - |
| UI-12 | P2 | A subscription request with an empty first parameter: its bytes equal retail's | 0x7D4E30 (SubsRequestClass) | Messages, byte for byte | R | | no | - |
| UI-13 | P2 | The guild list's order with names differing in the second letter and of odd and even length | ui_guild 0x81AEB0 | Shots, the rows in order | R | | no | - |

### 4.3 Space, cameras and world

| ID | Pri | Scenario | Risky code reached | Oracle | Base | Scenario files | Case | Baseline |
|---|---|---|---|---|---|---|---|---|
| SP-01 | P0 | Stargate jump | camctrl_stargate 0x795C80, camctrl_entersector 0x793740 | Camera pose per frame, messages | R | `sp_gate` (N7, camera track); `_play10` (RP) | yes | S; `_play10` - |
| SP-02 | P0 | Planet landing and take-off | camctrl_land 0x793CE0, camctrl_pland 0x794A90, camctrl_takeoff | Camera pose, messages | R | `sp_land` (N7, state 5); `sp_land_cam7` (N7 with a server change, state 7) | part (state 9 unreachable, B-02) | S, D; `sp_land_cam7` D (recorded with the change) |
| SP-03 | P0 | Dock and undock at a station, with pose checks | camctrl_dock 0x792750 | Camera pose, messages | R | `sp_dock` (N7) | yes | S |
| SP-04 | P1 | Tractor beam on loot; rescue | camctrl_tractor 0x797570 / 0x797770 | Camera pose, messages | R | | no | - |
| SP-05 | P1 | Galaxy map and starmap: zoom, pan, select, plot a route | galaxy_map_render (5), starmap_pip 0x7C2060, nav_list_line_draw 0x7B9DC0, 0x466B20 | Draw log, shots, texture lifetimes | R | `sp_starmap`, `sp_galaxymap` (N7); `starmap` (RP) | yes | S; `starmap` D |
| SP-06 | P1 | Combat with debris, explosions, camera shake | debrsint (2), cameraeffects, frameint 0x53EB00 | Draw log, shots, pose | R | `sp_combat` (N7) | yes | S |
| SP-07 | P1 | Planet view render mode | mainview Render_Planet_Mode 0x50E6E0, 0x512400; enbscene Apply_Projectors | Draw log, shots | R | `play1` (RP) | part | D, S |
| SP-08 | P1 | Ship decals and environment maps on several hulls | shiputils 0x80EAF0, 0x80EFF0, 0x812390; env_map_manager | Draw log (textures per mesh) | R | | no | - |
| SP-09 | P2 | Scripted in-game movie: none shipped in the live game, a load-and-step check of the path | mclient (2), mv3dsnd (2) | Shots, audio log | R | | unit, no | - |
| SP-10 | P2 | Recordings as scenarios | broad | Messages, alive | R | `play1`, `play6` (RP, default set); `_play3`, `_play4`, `_play5`, `_play8`, `_play9`, `_play10`, `_play3_dump` (named); `_wip_play2` (crashes retail too) | yes | `play1`, `play6` D, S; the rest W |
| SP-11 | P1 | Next Target after a kill: the first press picks the hulk iff its centre is within ~218 of our ship, else our own ship; a rule per run, not a rate | TargetingClass 0x7C61F0 / 0x7C62B0, TargetFindClass 0x7C3FF0 / 0x7C4530 / 0x7C4E30, 0x7E6130 | Messages (SET_TARGET) against the hulk's and our positions | R | `sp_nexttarget` (N7) | yes | W |
| SP-12 | P1 | The land's horizon tables on every planet surface, as the client writes them (.pld) | LandClass::Load_Assets 0x4691D0, Compute_Horizons 0x46E670, 0x46F120, 0x473290, 0x470F80, 0x472F80, Save_PLD 0x46ECF0 | The .pld tables against retail's, its heap-garbage cells (B-30) left out | R | `sp_land_pld`, `sp_land_pld_all` (N7, `pldcheck.py`) | yes | W; D (both, on the test server) |
| SP-13 | P2 | The ship's position at a warp's start: the warp packet's position update against the client's ship | ADVANCED_POSITIONAL_UPDATE 0x734130, 0x717290, CameraController02 0x7981B0 | Camera track, audio log | R | `sp_flight` (N7) | yes | S (its old measurement was antprox's input placement, B-31: to measure again on the test server) |

### 4.4 Audio, movies, input and settings

| ID | Pri | Test | Oracle | Base | Scenario files | Case | Baseline |
|---|---|---|---|---|---|---|---|
| AU-01 | P0 | The audio event log for every scenario: samples, themes and streams started and stopped, in order | Audio items with frames, exact | R | every scenario with `--audio` | yes | D (the default set, ts_*), S |
| AU-02 | P0 | 3D sound: engine, weapons and explosions at known positions | Position, volume, listener per start | R | `sp_combat`, `sp_flight` (N7, `audio3d.py`) | yes | S |
| AU-03 | P1 | Music manager: theme changes by sector and combat, silence tails, Load_INI | Audio items | R | | no | - |
| AU-04 | P1 | Bridge and sector ambient sounds | Audio items | R | | no | - |
| AU-05 | P1 | The sounds EnB-Next's client plays differently on purpose once it leaves Miles: 12 float WAV files, three variable-rate MP3 files, `tadao_laugh_sound` (contract O-AUD-3), exact MP3 seeks (contract Q4, Q12: *owner, 2026-12-23*) | Audio items and values against the table's expected values, by content hash; the same files in any other use as retail. What is heard is in no log: EnB-Next's loopback tests, and listening | O | | no | - |
| MV-01 | P0 | The start-up movie (`eb_sizzle.bik`) played in full: frames at fixed frame numbers, length, audio stream | Frame index and picture hash, exact for another decoder too (C16, contract O-MOV-1 to O-MOV-4). The audio stream: MV-02 checks its decode; its playback in the game is in no log | R | `_det_idle` (the movie's frames, no frame index) | part | D |
| MV-02 | P1 | Every `.bik` decoded offline by retail Bink and by FFmpeg | Frame hashes, exact; the sound by contract O-MOV-5 (FFmpeg's sound: contract Q4; between platforms: Q10; *owner, 2026-12-23*) | R | `bikref.py` (no scenario) | part | - |
| IN-01 | P1 | Modifier keys, chords, key repeat, every hot key with modifiers | Messages, shots | R | `hot_keys` (RP); `sb_vault` (N7: Shift+I, Ctrl+I) | part | D, S |
| IN-02 | P2 | Joystick path with a virtual device | Pose, messages | R | | no | - |
| ST-01 | P1 | Options: change every setting, quit, restart, check each is kept | Settings and output-file diff (C4), shots | R | `options`, `option_pages`, `option_control`, `options_combo` (RP) | part (no restart, no diff) | D, S |
| ST-02 | P1 | First run with no settings: the defaults written | Settings diff (C4) | R | | no | - |
| ST-03 | P1 | The start-up dialogs: the ROC / demo EULA (0x847D20) and the -MENU dialog (0x846C90), accepted and cancelled | The dialog log and an IDCANCEL switch in the shim | R | | no (retired for EnB-Next: ROC and -MENU dropped in Phase 4, owner decision D3, 2026-12-21) | - |
| ST-04 | P1 | Logout and a second login in one process: nothing kept from the first character | Panel log, messages of both logins | R | `ts_account` (TS: Quit to Login, a second login) | part (no panel log) | D |

### 4.5 Web panels (BrowserEngine.dll)

The retail behaviour of the eight panels (`PIT`, `HELP`, `CREDITS`, `PRIVACY`, `HTMLDIALOG`, `RNW`, `SUPPORT`, `BUG`)
is reference evidence only: EnB-Next ships no original browser or HTTP code and replaces the bridge (its charter), so
WB-03 to WB-08 become EnB-Next's own isolation and grant tests. Retail is the baseline for where a panel sits and when
it opens.

| ID | Pri | Test | Oracle | Base | Scenario files | Case | Baseline |
|---|---|---|---|---|---|---|---|
| WB-01 | P0 | Open and close each panel from its real trigger | Opened, name, rectangle, address (C17) | R | `browser_credits`, `browser_manual`, `browser_petition_*`, `browser_selfhelp`, `help_windows`, `petition` (RP: shots only); `ts_panels_*` (EnB-Next's client against the server's panel routes, named only; PIT's trigger not covered) | part | D, S |
| WB-02 | P0 | The rectangle follows its UI element at each resolution | Rectangle per resolution | R | `ts_panels_*` and `panelrect.py` (retail's `panels.jsonl` against our open and closed shots, one resolution a run: no selector until RD-04) | part | - |
| WB-03 | P0 | The script bridge: `window.external.AudioInfo`, the query data each panel sends | Bridge log (C17) | R (old) / O (new) | | no | - |
| WB-04 | P1 | Input to a panel, focus back to the game, hot keys off while a field has focus | Page-side event log, messages | O | | no | - |
| WB-05 | P1 | Navigation rules | Navigation log | O | | no | - |
| WB-06 | P1 | A slow server, a 404, no network | What the panel shows; the game responsive | R | | no | - |
| WB-07 | P1 | The game cursor over a panel | Composed capture (C-CAP-6) | O | | no | - |
| WB-08 | P2 | A standards conformance page on all three engines | The page's own results | O | | no | - |

### 4.6 Login and authentication

Every case runs against the test server with synthetic values: never live credentials or a public endpoint. Retail
runs its own login path through the shim (contract C-NET-2, C-NET-3); EnB-Next's client (the transitional client from
its Phase 3 step A2, then the native client) signs in through its test profile (C-NET-9, C-NET-10) against the same
scripts (gate G3).

| ID | Pri | Case | Needs | Base | Case | Baseline |
|---|---|---|---|---|---|---|
| AUTH-01 | P1 | Ticket rejected, error, timeout, renewal | the test server's fault answers | R | part (`ts_auth_*`, eight faults, EnB-Next's client only, named only; retail's boxes are `_auth_probe*`'s; written, not yet run) | - |
| AUTH-02 | P1 | login, global, master, sector, then reconnect after a dropped connection | a drop and reconnect in the test server | R | no | - |
| AUTH-03 | P2 | Registration is absent in EnB-Next's client (removed at its Phase 3 step A3): on a clean machine the client reaches the login screen with no registration screen first, and the test server's log shows no registration request (retail's registration POST, completion and cancel are not scripted: C-NET-3 fixes it as registered) | an A3-era login scenario: the test server's log, and the scenario's UI checks or the state log's `ui.windows` | O | no | - |
| AUTH-04 | P2 | The LKey touch at 90 / 115 min, the 15-minute retry | the virtual clock (built) and an LKey endpoint | R | part (`ts_lkey_soft`, `_hard`, `_retry`, `_hard_retry`, named only, judged by `touchcheck.py`; the server's `[Renewal]` and `[Clock]` options; written, not yet run) | - |

### 4.7 Rendering fidelity

| ID | Pri | Test | Oracle | Base | Case | Baseline |
|---|---|---|---|---|---|---|
| RD-01 | P0 | The draw and camera log at every shot | Draw log, exact; semantic form across renderers | R | yes (every scenario) | D, S |
| RD-02 | P0 | Frames compared by an image metric, per-scene thresholds from reviewed reference data | Pixels: exact for retail and client-exact. Another renderer is judged on RD-07, not on these frames, once contract O-PIX-4's conditions are met (gate G6; contract Q4, Q6: *owner, 2026-12-23*) | R | yes (`ssim.py`) | S |
| RD-03 | P1 | One scene per fixed-function feature: fog, specular, alpha test and blend modes, texture stage combiners, environment and bump maps (each `wwshade` shader), lighting | Pixels and draw log | R | no | - |
| RD-04 | P1 | Resolutions and aspect ratios: 1024x768, 1280x1024, 1920x1080 | Shots, layout query (C7) | R | no | - |
| RD-05 | P2 | Frame time for fixed scenes (C5) | Median and p95 within a budget | R | no | - |
| RD-06 | P2 | Gamma. Retail: the options slider's SetGammaRamp arrays. EnB-Next's client (from its Phase 6) never changes the display's ramp; its brightness setting is a pass of its own after the captured frame (contract Q4: *owner, 2026-12-23*) | Retail: the ramps logged, as reference evidence only. EnB-Next: no ramp call; the pass's curve against retail's ramps in a unit check; captures stay SDR and before the pass (contract C-CAP-1) | R / O | no | - |
| RD-07 | P0 | The controlled test scene: EnB-Next's own shapes and textures, one cell per draw state seen or reachable, and small composed scenes. The D3D8 and the SDL_GPU renderer of one client were compared for gate G6 (contract Q4: *owner, 2026-12-23*): that comparison and its stored pictures are this case's result against Direct3D 8 and are not repeated. A later build, `next-portable` too, is compared with the 64-bit client's own stored pictures (*owner, 2027-01-01*), as contract O-PIX-4 says: Direct3D 8's pictures still count where they can give a verdict, and how `next-portable` meets its condition (4) is open | Pixels per cell under thresholds set before results; exact where the answer can be computed | O | done for the frozen 64-bit client (gate G6); `next-portable`: no | EnB-Next's `tests/gfx/d3d8_pictures`; the 64-bit client's in the store's `inputs/gfx-refs` |

### 4.8 Build identity (bytes)

Withdrawn (*owner, 2026-12-28*): the 2002 program is not rebuilt byte for byte. The number stays free.

### 4.9 Our-build tests (no retail oracle)

| ID | Pri | Test | Oracle | Base | Case | Baseline |
|---|---|---|---|---|---|---|
| LY-01 | P0 | Packet layout: size and every field offset of each packet and aux struct asserted at compile time | `pklayout.py` | O | yes | E |
| LY-02 | P0 | Serialization round trip, on `next-portable`, of every packet type still in use (*owner, 2027-01-01*). **In use:** the client sends it, its handler does more than assert, a stored conversation holds it, or Net-7, EnB-Server or TestBench's test server sends it. Any other type of the packet factory's 263 stays in until a list in this repository names it with the evidence, checked in the original's source too, and an independent TestBench review has passed it. In doubt it is in | Bytes equal to the VC6 build's: EnB's build writes each type once, with a different non-zero value in each field where its type allows, and the bytes are stored | O | part (recorded messages, udpreplay `--conn`; EnB-Next's 64-bit tests cover the types too, but against bytes written out by hand from the old source) | E |
| LY-03 | P1 | The CORD handshake's frame lengths (4 / 16 / 20 / 12) | `udpreplay.py` | R | yes | E |
| UT-01 | P1 | wwmath against golden values | Float tolerance | O | EnB-Next's library tests | - |
| UT-02 | P1 | wwlib: strings, hash lists, INI, chunk I/O, RC4, CRC, mix files | Golden values | O | EnB-Next's library tests | - |
| UT-03 | P1 | ww3d2 loaders: every W3D, DDS and TGA parsed and hashed | Hash of the parsed result | O | EnB-Next's library tests | - |
| UT-04 | P1 | wwsaveload round trip | Bytes | O | no | - |
| UT-05 | P2 | The HTML parser and GIF decoder on synthetic files | Golden output | O | out (no caller in retail; EnB-Next removes them) | - |

### 4.10 Contract conformance

The conformance cases are defined in the contract (section 14) and run on every client that declares a profile:
T-CORE-0 to T-CORE-4, T-NET-1, T-NET-2, T-STA-1, T-DRW-1, T-AUD-1, T-PIX-1, and T-HST-1 (one build on two of its
platforms, exact against each other; it needs a second platform, C18). Their scenarios are `_det_idle`,
`_det_login`, `_det_input` (D for retail and client-exact), `ts_charselect`, `ts_charcreate`, `ts_account` (D) and the
default set (D); `_det_idle_nomovie` (T-CORE-0) is EnB-Next's native clients' only.

### 4.11 The scenario files

Every file in `tools/harness/e2e/` (93), by group. A scenario file can serve several cases.

| Group | Files | Server | Baseline | Note |
|---|---|---|---|---|
| The default set (26) | `browser_credits`, `browser_manual`, `browser_petition_billing`, `browser_petition_bug`, `browser_petition_faq`, `browser_selfhelp`, `cargo`, `chat`, `chat_windows`, `group_looking`, `group_windows`, `help_windows`, `hot_keys`, `option_control`, `option_pages`, `options`, `options_combo`, `pda_faction`, `pda_pages`, `petition`, `play1`, `play1_windows`, `play6`, `quit_menu`, `starmap`, `world_entry` | RP | D, S | the smoke set; retail exact serial and in parallel |
| Determinism controls (3) | `_det_idle`, `_det_login`, `_det_input` | none | D | T-CORE-1 to T-CORE-3 |
| Test server, measured exact (3) | `ts_charselect`, `ts_charcreate`, `ts_account` | TS | D | T-NET-1; UI-01, UI-02 paths |
| Test server, passing, exactness not measured (3) | `ts_enter`, `ts_world`, `ts_station` | TS | - | station and space entry from recordings |
| Live station sets (12) | `sb_buysell`, `sb_dismantle`, `sb_emote`, `sb_jobs`, `sb_jobs_accept`, `sb_manufacture`, `sb_refinery`, `sb_talk`, `sb_vendor`, `sb_emote_dock`, `sb_manufacture_make`, `_sb_manufacture_exit` | TS (`live/NAME`: a recorded conversation) | D (9); S | phase 8 (test-server.md section 12): retail exact and stored but `sb_buysell`, `sb_jobs_accept`, `sb_vendor` (the station avatars' draw order: a client leak); client-exact SAME, `sb_emote_dock` LOGIN byte 128 |
| Live space sets (9) | `sp_chat_private`, `sp_flight`, `sp_galaxymap`, `sp_warp`, `sp_combat`, `sp_dock`, `sp_gate`, `sp_land`, `sp_starmap` | TS (`live/NAME`) | D (9); S | phase 8: all stored (`sp_combat` after the click-until's bounded lease, #39; `sp_land` with the unread texture-matrix columns masked, `drawmask.py`, #38); client-exact SAME or LOGIN byte 128; the pilot steps by frame (`framepilot.py`) |
| Live creation and account screens (6) | `ui_account`, `ui_cargo_equip`, `ui_charcreate`, `ui_charcreator`, `ui_chardecal_swatch`, `ui_charname` | TS (`live/NAME`) for three; N7 | D (6); S | all stored under D; creation (`ui_charcreate`, `ui_charname`, `ui_charcreator`) with the global side recorded too (antprox-rs RS28's `/DUMP` of the login connections, the test server's `session global`) and the Creator's files one folder per run (`D3D8SHOT_CREATOR_DIR`); `ts_*` cover UI-01 / UI-02's paths under D |
| Live, written later, stored in phase 8 (10) | `sb_rooms`, `sb_vault`, `sb_vault_ops`, `sb_jobs_fixed`, `sp_land_cam7`, `sp_land_pld`, `sp_land_pld_all`, `sp_nexttarget`, `ui_chardecal_secret`, `ui_chat_rejoin` | TS (`live/NAME`) for seven; N7 | D (10) | all stored under D (test-server.md section 12, "The remainder"): `sb_vault_ops` (the withdraw rests on the vault slot, #40), `sp_land_pld` (`drawmask.py`, #38), `sp_nexttarget` (#39), `sp_land_cam7` (recorded with the B-01 build's `landing_camera=1`), `sp_land_pld_all` (recorded at admin level 90), `ui_chardecal_secret` (`expect-crash`: every client crashes at retail's address, B-42) |
| Recordings, named only (8) | `_play3`, `_play4`, `_play5`, `_play8`, `_play9`, `_play10`, `_play3_dump`, `_wip_play2` | RP | W (`_wip_play2` crashes retail too) | the test server holds the recordings; not yet run under `--det` |
| Probes (4) | `_faction_rows`, `_gadgets`, `_sb_dock`, `_sb_emote_all` | RP / N7 | - | tools, not cases |
| Shared includes (9) | `_login`, `_login_live`, `_login_live_account`, `_login_live_relogin`, `_login_live_type`, `_login_space`, `_login_ts`, `_login_ts_relogin`, `_sb_home` | | | not run alone |

Totals (2026-12-16): 32 scenarios with a `D` baseline (retail exact under `--det`), and 23 more of the live sets from phase 8 (test-server.md section 12, store d76f33d); 27 with only an `S` baseline; 3 passing on the
test server without an exactness measure; 18 with retail runs only in working folders (`W`); 13 probes and includes.
Of the 68 case IDs (2026-12-16): 22 written (`yes`), 12 partly, 29 not written, 2 out of reach, 3 covered by
EnB-Next's library tests (UT-01 to UT-03).

## 5. Bugs: how one is validated and where it is tracked

The bug ledger moved to GitHub issues (2026-12-16; the migration is `docs/issue-migration.md`). This plan tracks no
bug; the old ledger's B-xx numbers stay as the issues' titles' prefix and in the cases that cite them.

### 5.1 Validation

A bug is a difference between a client and retail that a player or a server could observe. It is validated layer by
layer:

1. **Found** by an audit (L1), by a case, or by a person playing.
2. **Reproduced** under `--det`: retail's control exact, the other client's run differing, the first differing frame,
   message or file named. A difference seen only on the real clock, through antprox or on Net-7 is a lead, not a bug,
   until it is reproduced this way or shown from the client's code (L0 / L1). A gap a person found is reproduced on
   the test server; while the test server cannot serve it, on the local Net-7 server, marked so.
3. **Attributed** to code: the client's address (retail's and the other client's), and why it differs. A difference
   the harness causes is a test-bed bug, not a client bug.
4. **Fixed** in the client's own code (EnB: the address in the commit, no pair lost; EnB-Next: its ledger entry).
5. **Kept**: the case that reproduced it joins its set as the regression case. A fix no case reaches is *fixed, not
   exercised* and its issue stays open, naming the case it waits for. A fix whose effect no oracle can show (no
   visible, message, state or bit-level effect) is closed on its L0 / L1 evidence and says so.

Retail's own bugs that a faithful client keeps are recorded too (label `faithful`), so a port can decide on each.

### 5.2 Where

| Bug in | Repository | Labels |
|---|---|---|
| The reconstruction (client-exact, EnB's libraries) | `Open-EnB/EnB` | `bug` plus `behaviour` (a function's behaviour) or `client-exact` (the exact image's layout, link or data); `faithful` for retail's own bugs kept; `needs-case` while not exercised |
| EnB-Next's transitional or portable client | `Open-EnB/EnB-Next` (private) | EnB-Next's own; the issue cites the scenario, run and frame |
| The harness, the test server, the store | `Open-EnB/EnB-TestBench` | `bug` plus `test-bed`; `needs-case` for a missing case; `det` for a determinism leak |

### 5.3 Linking a case to a bug

- A scenario that reproduces or guards a bug names the issue in its header (`# issue: Open-EnB/EnB#N`, the old B-xx
  beside it while it exists).
- The issue names the scenario, the client and image (title tag and SHA-256), the run folder and the first differing
  frame, message or file; for EnB-Next, its ledger entry.
- A TestBench issue may track a difference attributed to another repository's issue ("DIFF attributed to
  Open-EnB/EnB-Next#N") until it is fixed.
- A case's row in section 4 does not list bugs; the issue tracker's search by scenario name does.

## 6. Porting the harness

The harness reached retail and client-exact by impersonating two DLLs. The portable client loads neither, so the
observations are stated at the client's boundary and met twice:

- **The contract** (`client-contract.md`, owned here, changed in lockstep with EnB-Next as gate G0 says): the clock, frames, the hold, background work, input, the event logs,
  captures, network, process and host rules, the oracle layers and the conformance cases. The client declares its
  profiles (core, network, state, draw, audio, pixels) and the harness compares only declared layers.
- **The shim**: the d3d8 and Miles proxies, kept as the contract's binding for retail and client-exact (and EnB-Next's
  transitional client while it keeps D3D8 and Miles). They also capture every retail baseline, which the portable
  client is compared against through the format-neutral logs.
- **The native test layer**: EnB-Next's test platform layer beside its SDL platform layer, turned on by `-HARNESS`
  (EnB-Next Phase 4). It is proven on a build both bindings drive before the shim stops reaching the client (gate G4):
  this is M4, the hook layer.
- **The cross-platform harness**: e2e, detrun and the comparisons keep their logic; the launch side, the control words
  (file-backed), the runner, the lock and the desktop guard get Linux and macOS forms; the test server builds there
  (contract appendix C; C18).
- **EnB's trace programs** (udpreplay, auxreplay, kerneltest, clienttest) stay in EnB `tools/tests`; EnB-Next brings
  forward what it needs with provenance.
- **Recordings** need no antprox: the test server plays them. Live sets move to the test server (phase 8); nothing
  depends on Net-7 or antprox after that, and both stay as they are (Net-7 under git, unchanged for the tests).

## 7. Clients under test and baselines

### 7.1 The clients

| Tag | Client | Image | Binding | Role |
|---|---|---|---|---|
| `retail-net7`, `retail-ea` | Retail `client.exe` over Net-7's data or EA's final data | 249f8524 (and EA's shipped image, D287) | shim | the expected result |
| `client-exact` | EnB's two-stage exact image, "ours" (D326) | `build/programs/client-exact` | shim | the reconstruction, a tool for finding causes; equality with retail is no goal of this project (*owner, 2026-12-28*) |
| `next-transitional` | EnB-Next's x86 MSVC client (`transitional/`); removed from EnB-Next (contract 1.15; the date is in test-status.md), the name stays for its stored recordings and kept builds | kept builds | shim, then both (G4) | proves each step of the transition; exact against its own previous baseline, against retail on the discrete layers |
| `next-transitional-x64` | EnB-Next's transitional client built for 64 bit (`transitional/`; SDL3, SDL_GPU) | EnB-Next builds | native | today's client for players; the guard while the game moves into `src/` |
| `next-portable` | EnB-Next's portable client (SDL3, SDL_GPU, 64-bit) | EnB-Next builds | native | the port's deliverable |

The one-stage link (`build/programs/client`) is a link check, not a test target. A verdict names the client by its tag
and its image's SHA-256 (the run's manifest); the title bar shows the tag (C13).

### 7.2 Baselines

- **Retail** is captured under `--det` into the store (phase 6, gate G1): two runs of every scenario that runs on
  the test server, exact against each other, for each retail data set kept as its own reference. The real-clock runs
  are in the old store, `Open-EnB/baselines`, not comparable with exact runs; it is to be deleted, and no tool reads it
  unless named.
- **client-exact** is compared against retail's baseline, never stored as a baseline itself. A difference blocks nothing here.
- **next-transitional** gets its own baseline under `--det` (gate G2): three runs exact against each other, each
  difference from retail attributed in EnB-Next's migration ledger as a bug or an intended change. Each later change
  to the transitional client is compared exactly against the previous transitional baseline, and against retail on
  the discrete layers (contract O-0.7, O-0.8).
- **next-transitional-x64** is compared against its own earlier runs exactly. Against the 32-bit `next-transitional`
  (1.15: for the frozen client's stored recordings only; a later build is compared with the 64-bit client's own)
  the discrete layers are compared exactly, and a difference is fixed, or accepted by the owner as a declared deviation
  (contract O-0.6). Against retail they are compared exactly, and each difference is fixed or attributed (O-0.7, O-0.8; for gate G6 see contract O-DRW-5).
  Its float differences are reported. Its game pictures are judged under O-PIX-3 until O-PIX-4's conditions are met. Its first baseline is stored only with the owner's approval (7.2).
- **next-portable** is compared against its own earlier runs exactly, and against retail and the transitional client
  layer by layer (contract section 13): the discrete layers exact, float fields on the wire by reviewed per-field
  rules, pixels on the controlled scene (gate G6; contract Q4: *owner, 2026-12-23*), never a tolerance fitted to observed deltas. Once it passes, its runs on lavapipe (Linux) and WARP (Windows) become self-exact baselines for
  runs on those drivers, by hand or hosted, and the retail-derived logs are kept.

Every case records which baseline it compares against, so a case moves to a new baseline on its own once it passes.

**Deliberate re-baselines.** A change meant to move a client's results (EnB-Next's `enb::det` replacing x87 or library
arithmetic, for example) re-baselines that client in a commit of its own. The commit names its cause, shows the
discrete layers against retail unchanged or attributes each difference (contract O-0.8), and adds a row to the
client's ledger. A re-baseline never carries a behaviour change with it. Before the first re-baseline that changes
arithmetic, the client writes the state log (gate G5 (b)).

**Provisional baselines** (contract 1.9, Q4 and Q11: *owner, 2026-12-23*). When a change is meant to move results in many
places at once (EnB-Next's new renderer or audio backend), work may go on against a provisional baseline before the owner
approves a re-baseline:

1. It is marked provisional in its name and its manifest, and every comparison against it ends in `RES PROVISIONAL`, never
   `RES PASS`. It lies beside the reference and never replaces or removes it.
2. It meets the same capture rules as a reference: three runs exact against each other, clean health, held builds.
3. It comes with an attribution report that lists every difference from the current reference and, on the discrete layers,
   from retail, each with its cause to the standard of contract O-0.8. An independent TestBench integrity review passes the
   report before anything is stored. An unexplained difference stops the lane: nothing is stored, and no work builds on it.
4. Each later change is also compared with the last approved reference. A new difference from that reference stops the
   lane until it is fixed or attributed in the same way. A provisional baseline is never built on another one.
5. A SAME against a provisional baseline meets no gate and no phase exit.
6. Only the owner promotes one to a reference. It is deleted when it is superseded, or at the phase's exit if it was not
   promoted; it does not become the reference by age or use.

The name, the manifest field and the `RES` word are to build; until then no provisional baseline is stored.

**Re-captures for a stored field.** When the store's summary of a layer gains a field (the audio summary's schema 2,
contract C-AUD-4, PR #81), a reference that lacks it may be re-captured from the same image, data and
harness settings once the code that writes the field has landed, and only with the owner's approval. The new runs
must equal the stored ones exactly on every field both hold. By default they replace the old runs, named in the
commit, and the reference keeps its name. If both are kept, the new field is compared only against the runs that
hold it, and the other fields against all of them. It is not a re-baseline: nothing in the client changed. Until a
reference holds the field, a comparison against it reports the field as NOTHING COMPARED, never SAME (contract
C-DCL-4), and until the comparer for a new field exists no gate claims SAME on it.

*Approved with contract 1.9 (Q8: owner, 2026-12-23).* The draw logs gain the `rgba8` texture hash
(contract section 13.3), which no stored run holds. Two captures, both only after TestBench #137 has merged and the
`AIL_background` measurement (contract C-AUD-8) is done, so that the proxies are rebuilt once with a known effect:

- **a re-capture under this rule** of `retail-249f8524` and `next-transitional-6de744a8`;
- **a new reference**, which is not a re-capture: EnB-Next's P3b build (exe f81e616d), the last one the shim can drive.

The captures stay out of the store until the owner approves.

## 8. Where tests run

| Job | Where | Inputs |
|---|---|---|
| Harness unit tests (`tools/test_*.py`), the test server's build and self-test | any machine, by hand on Windows, Linux and macOS for gate G7; the unit tests also hosted (`unit-tests.yml`) | none from the game |
| The `--det` suite on retail, client-exact and the 64-bit transitional client | the Windows machine with the retail install, run by hand (no self-hosted runners: the user, 2026-12-17) | the install, the store (private) |
| Contract conformance on the portable client | Windows first, then Linux and macOS (C18) | synthetic fixtures where possible; game data on trusted runners only |
| Comparison against the store | any device with a clone of the store | the store |

Private data (the store, recordings, the install) never reaches unreviewed code or a forked PR's workflow, and no
hosted job reads it.

## 9. Gates and the freeze

Agreed with the EnB-Next coordinator on 2026-12-16. Each gate names what TestBench must establish and the EnB-Next
phase (its charter, `EnB-Next/docs/port-plan.md`) it must precede. A blocking gate stops that phase; an advisory one
is reported at the phase's handoff. Their state is in the status doc.

| Gate | What must be established | Before | Kind |
|---|---|---|---|
| **G0** Contract pinned | The current version, `client-contract.md` 1.15 (approved by the owner on a summary in plain words, 2027-01-01: "yes"; the wording after independent reviews), merged and tagged `contract-v1.15`; EnB-Next's decision record 0003 pins it and lists the obligation IDs per phase. **Lockstep** (this row is the procedure's one home) applies to any change to the contract, to this plan's gate definitions (section 9) and the rules they cite (section 7.2), and to 0003's pin, phase table and rules for `src/`; other edits of this plan (scenario tables, tool state, status pointers) and 0003's history or editorial edits are ordinary single PRs. A lockstep change is a pair of PRs on one branch name in TestBench and EnB-Next, each linking the other; the contract's PR raises the version and its merge commit is tagged `contract-vX.Y`; 0003's PR pins that commit; both get an independent review (by a fresh Claude Opus reviewer that has not seen the work, with the skill `testbench-integrity`; contract Q13, *owner, 2026-12-23*; Gemini in 1.8) and the owner's approval, and they merge back to back; neither merges alone. CI checks that the version, the tag, `builds.py` and this row agree (`tools/test_contract_lockstep.py`); EnB-Next's `tools/enb.py verify` checks the pin | now | blocking |
| **G1** Retail reference under `--det` | The store captured under `--det` (phase 6): two runs per scenario that runs on the test server, retail against retail exact, each retail data set its own reference; retail is recorded again only for something no stored recording has, with its reason named first (*owner, 2026-12-28*); manifests naming the image, the data, the harness commit, every proxy's and the test server's build, the contract version, and whether the event log's probe lines were captured | the first Phase 2 change to the transitional client | blocking |
| **G2** Transitional baseline under `--det` | The transitional client three times exact against itself (the default set, `ts_*`, `_det_*`; health clean); its frame record against retail's (present for present tested on the same game loop); every difference from retail attributed in EnB-Next's migration ledger (1.14, *owner, 2026-12-31:* "yes to all three": for gate G6 only, the rows of `docs/g6-differences.md` whose cause isn't proven are excepted, as contract O-DRW-5 says). **The swap rule:** each portable library that replaces a transitional code path is linked into the x86 transitional client, and the result stays exact against the previous transitional baseline or is re-baselined as section 7.2 says. 1.15: once the 32-bit client is removed, the library is linked into `next-transitional-x64` instead, and the same rule holds against that client's stored baseline. **No blind window:** SDL clocks, input and window never merge into the transitional client before the native core layer drives that build. **A sign-in change** (EnB-Next's Phase 3 step A2), against the previous transitional baseline (`next-transitional-c70ae740`): the network layer is split at each run's first client `GLOBAL_CONNECT` (contract O-NET-1; a run without one is NOT COMPARABLE), the game protocol SAME from it on, with the lines before it listed and accepted only as a section 7.2 re-baseline, and the sign-in's HTTP lines (`AuthLogin`, `ServerInfo`, the renewal, `GET` or `POST`) listed wherever they fall; the two `load:` events of `network.ini` and `auth.ini`, which go, are re-baselined under section 7.2 wherever they fall (a pre-A2 build re-reads `auth.ini` at every ticket fetch, after `GLOBAL_CONNECT` in a scenario with a second login); every other event, and every other layer, stays SAME for the whole run. Against retail, the sign-in and `ServerInfo` are compared by O-NET-1, and each other discrete difference is attributed under contract O-0.8 in EnB-Next's ledger section "Phase 3, step A2", as section 7.2 asks. The split comparison is built (`baseline.py verify --exact --split-at GLOBAL_CONNECT`, TestBench #100); listing the HTTP lines after the first `GLOBAL_CONNECT` is proposed (harness). AUTH-01's rejected and timeout cases, which never reach `GLOBAL_CONNECT`, are judged by their scenarios' assertions (G3) | any Phase 2 work lands | blocking |
| **G2a** Load events compared | `compare-runs` compares the load events (contract C-EVT-6, O-EVT-1 to O-EVT-4) per frame, derived by `loadevents.py` from the probe lines of a client that logs them; a client that logs events has its probe layer NOT COMPARED. The transitional baseline holds them, so the portable VFS is checked on what it delivers and when, not on its probes. Advisory with it: the client's output files (`login.ini`, `shortcut.ini`, `player*_options.ini`) diffed at a scenario's end (C4), read from the instance or, for a client that honours the user-file roots, from the run's `ENB_USER_ROOT` (contract C-PRC-8): run to run within one client the whole tree by relative path, between clients retail's output files against it by leaf name. It is `outfiles.py compare` (T2), a command of its own and not part of `verify --exact`, because the stored runs hold no output files | the portable VFS goes in (Phase 2) | blocking (the output-files diff advisory) |
| **G3** Network and authentication on the test server | Test-server scripts for AUTH-01, AUTH-02 and AUTH-04 (rejection, error, timeout, renewal, drop and reconnect, the LKey touch's two tiers and their retries), driven; retail's behaviour recorded through its shim-only login path; EnB-Next's client's test sign-in profile (contract C-NET-9, C-NET-10; the transitional client from EnB-Next's Phase 3 step A2) exercised against the same scripts; cross-client comparison from `GLOBAL_CONNECT` and the sign-in by its fields (O-NET-1). AUTH-03 is, for EnB-Next's client, "registration is absent" (registration is removed at its Phase 3 step A3; A2 only stops reading `Registered` and `Trial`): an A3-era login scenario asserts that the test server's log shows no registration request and that the client reaches the login screen on a clean machine with no registration screen first (the scenario's UI checks or the state log's `ui.windows`); retail's registration is not scripted | Phase 3 exit | blocking |
| **G4** The native core layer (M4 for core) | The native core layer (`-HARNESS`) lands on the x86 transitional client **before** SDL3 replaces Win32 clocks, input or the window, so one binary is driven in two clean modes (`--binding shim` with proxies copied in, vs `--binding native` with `-HARNESS` and **no** proxy DLLs — never mixed in one process, but for contract C-DRW-4's log-only proxy, until 1.15) and gives exact parity on every declared layer (`core`, `network`, `state`, `pixels`; `draw` and `audio` omitted → `NOT DECLARED`, C-DCL-4) across `T-CORE-1..4` and `T-NET-1..2` (contract section 14); `T-CORE-0` (`_det_idle_nomovie`) written and passing natively (3 runs self-exact); the harness's native launch, file-backed control words (`C-HLD-7`) and `NOT DECLARED` (`C-DCL-4`, contract appendix C 1-3) done on Windows first. `next-transitional` keeps one bounded provision for `C-PRC-3` (off-monitor non-activating D3D8 `HWND` + `Present` until Phase 6 `SDL_GPU`, without weakening `next-portable`); 1.15: it has ended. Once G4 passes, SDL3 hosts the D3D8 window, input and clocks on that build under proven `-HARNESS` | Phase 4 replaces clocks, input or the window | blocking |
| **G5** Per-layer oracles with a retail source | Each proven on the D3D8 transitional client while the library it replaces is still in it. **1.9:** the shim no longer drives that client (since its Phase 4; the last build it drives is P3b), so 1.8's proof on one binary (the native log equal to the shim-derived one) is no longer possible for (c) and (d). In its place retail and P3b are recorded through the shim, and the native log of a build that has not yet changed the layer is held against them. For (a) the proof on one binary stays, through the log-only proxy (contract C-DRW-4). (a) The semantic draw log (contract section 13.3): the shim-derived logs of retail and P3b compared. A change meant to draw exactly the same (EnB-Next's Phase 6 step 8 adds the native log and moves the drawing onto `src/gfx` together) is judged by the log-only proxy's log (contract C-DRW-4: proposed, to build) against the build before it, default and wide set, with `semdraw.py compare --exact`. Vertex data is in neither log; the shots of the two builds, exact as always within one client (contract O-0.2), are what covers it. The native log must agree with the log-only proxy's log of the same build and the same run before it judges anything, and no renderer without the proxy is judged by it earlier. A shot that reads INCOMPLETE only because the proxy cannot read a texture is listed by shot and draw. It does not pass until the proxy hashes it or the owner accepts the listed draw. 1.15: the log-only proxy's part in (a) ends with C-DRW-4; its last use was the comparison of 2026-12-23 (28 of 28 draw sets equal). A later change to the drawing is judged by the native semantic log and the shots, both exact against the 64-bit client's stored recordings (contract O-DRW-1, O-PIX-1), and by the stored cells as O-PIX-4 says. This replaces the demand above that the native log first agree with the proxy's log of the same build, which no later build can meet. The owner allowed it, asked by name (*owner, 2027-01-01*: "May the client's own drawing log judge later drawing changes?" "yes"), knowing that the independent second log needs Direct3D 8 and that without the yes no later change to the drawing could pass. Nor was it ever a proof of the mesh hash: no proxy computed one (contract O-DRW-5). (b) The state hook on retail and client-exact, and the transitional client's state log through the shim (contract C-STA-4). (c) No playback state from real time (contract C-AUD-6, C-AUD-8): the static check and the run-time guard pass for retail and the transitional client's last Miles build, `AIL_background` is measured, and the native audio log (C-AUD-7), with Miles still playing, equals the stored reference and the wide recordings (P3b's wide set, exe f81e616d). (d) The movie oracle (contract section 13.6), in two parts. **(i)** Before Bink is removed: retail's movie log is exact in two runs; the last frame is settled (O-MOV-4); the offline manifest exists; and a native build that still plays through Bink meets O-MOV-2 and O-MOV-3. The sequence of (client frame, movie frame) always equals retail's. Only a hash may differ, only where it is that of an earlier frame of the same movie, and only if a separate retail run shows the same; TestBench reviews the list. **(ii)** The build that removes Bink (step M6) meets O-MOV-1 to O-MOV-3 and O-MOV-5 | (a) a change to rendering merges to EnB-Next's `main`; (b) the first re-baseline that changes arithmetic (section 7.2); (c) Miles is removed; (d) (i) Bink is removed, (ii) M6 merges. (In 1.8: (a) Phase 6 starts; (c), (d) Phase 5 starts. The later points: contract Q9, *owner, 2026-12-23*) | blocking |
| **G6** Pixel evidence for another renderer | (1.9. The scene as the main pixel comparison, contract Q4, and that game pictures are then never judged, Q6: *owner, 2026-12-23*.) **Condition:** until the semantic draw log carries `mesh.hash`, `lights`, `material`, `bump`, `viewport` and `target`, and they are compared, game pictures stay judged under contract O-PIX-3. 1.10, proposed: the 64-bit client's own renderer must pass the cells too (O-PIX-4 (5)). The condition is met only when a later contract version defines each field (1.10 does) and O-PIX-4's other conditions hold; null in a native log keeps the verdict from SAME; coverage uses the native logs too. **The scene** (RD-07): the client's D3D8 renderer against its SDL_GPU renderer, both reading one cell file. EnB-Next owns the scene and its runner; TestBench owns the captures, the metric, the thresholds, their storage and the verdict on coverage. **Cells:** once thresholds are set, a change to the cell file or the runner needs a TestBench integrity review, and the changed cells get new thresholds before new results are seen. A failure counts per cell, never averaged. A cell whose answer can be computed is exact. 1.10 (*owner, 2026-12-29*): the computed answer follows from Direct3D 8's written rules alone; where they leave the rounding open, the cell is not an exact one and gets a threshold. A calculated picture fitted to one card's output (EnB-Next's card profile) is a tool for finding causes: it is no computed answer, no known-good renderer and no source of a threshold, and the verdict compares the two renderers' own pictures without it. **Thresholds** are set per cell before any result is seen, each from a stated cause (rasterization, filtering, rounding) and the spread between known-good D3D8 renderers, then reviewed and stored; EnB-Next does not send its own tolerances or results first. A threshold is not raised after a result has been seen without the owner's approval and a cause shown on other hardware or another driver. **A known-good D3D8 renderer** is a vendor's D3D8 driver on real hardware, or Microsoft's own software device, that gives the right answer in every exact cell; never a wrapper of a third party. *Gap:* only one graphics card is available, so the source of that spread is not settled; without it no threshold is set, except the limits of TestBench #187, which the owner accepted knowing that they were set with the results known and on one card (*owner, 2026-12-29*). 1.11: they belong to the scene file of 790 cells (SHA-256 `8dd61793…`, whole in `tools/harness/gfxlimits.txt`). Three cells are skipped, neither passed nor accepted: `cube_map`, `light_spot` and `fog_step` (*owner, 2026-12-29*). Of the file's twelve cells more, `fog_wide` may differ by at most 1 step in each colour (*owner, 2026-12-29*; calculated by the same rule, its pictures already existed, on one card). The other eleven (*owner, 2026-12-30*): `ship_base` 1, `recolored` 7, `recolored_smooth` 14, `recolored_add` 11, `lights_two` 1, `lights_point_two` 1, `lights_four` 1, `depth_near` 1, `depth_slice` 1, `depth_far` 3, `bias_range` 14 steps, calculated by the same rule and written down before anything of them was drawn. **Coverage** is judged from the state actually drawn, by whole combinations: every distinct combination of draw states in the stored logs and the native logs has a cell or a listed, reviewed exception. **Seeded faults:** TestBench chooses the faults, at least one per field of `mat`, `texm`, `lights`, `material`, `bump`, `viewport` and `target`, and per texture form, and records them before the run. One that is not caught fails the gate, unless it is shown to change nothing in that cell's state and is replaced by one that does. 1.14 (*owner, 2026-12-31:* "2. Approved."): `falloff`, `theta` and `phi` are fields of a spot light only. The game draws none in any stored log (2,654 logs, counted 2026-12-31), and the cell `light_spot` is skipped (*owner, 2026-12-29*), so no fault is planted in them as long as that is so. The reason ends when a log holds one. **Five named exceptions** (*owner, 2026-12-29*, who saw the pictures: a subtle difference in the first two, none in the others): the second texture reduced by single points in `log582` and `log660`, a highlight colour that should be off in `log341` and `scaled_normals`, and the second texture enlarged in blocks in `log341`. Each holds for that pair of mistake and cell, up to the pixels and the step the owner saw, under the limits of that day (`tools/harness/gfxjudge.md`) and the file of 778 cells or, carried over once by 1.11 (*owner, 2026-12-30*), that of 790; another cell file or other limits end them. **Twenty more named exceptions** (1.12; *owner, 2026-12-30:* "The 20 new mistakes are accepted and pass."), among TestBench's own 87 mistakes (`tools/harness/gfxfaults.h`): seven in `bias_range`, five in `log341`, two each in `log022` and `log499`, one each in `log104`, `log287`, `log564` and `shadow_redrawn`. `tools/harness/gfxjudge.md` lists each pair of mistake and cell with its pixels and its largest step, and each holds up to that size only, for the file of 790 cells and its limits. Two of the five above, planted again by TestBench, may pass in the same four cells, no larger. Any other miss fails. **An extra reference** (1.12; *owner, 2026-12-30:* "You may store the 790 image reference."): the frozen 64-bit client's own pictures of the 790 cells are stored too, and a later build's, on the same card and driver, are compared with them to the byte (`gfxjudge.py same`). A difference is reported and its cause found. It gives no verdict of this gate: Direct3D 8's pictures stay and do that. 1.15: this gate's verdict for the frozen client stands on them. Once EnB-Next's Direct3D 8 renderer is gone, a later build or a new driver on the same card is held to the 64-bit client's own stored pictures: one that differs fails until its cause is found, and it is then repaired or accepted by the owner (section 7.2; *owner, 2027-01-01*, asked by name: "yes"). Direct3D 8's pictures are kept and used beside them where they can still give a verdict (contract O-PIX-4). To build: `gfxjudge.py same` refuses another driver version today; until then a new driver has no verdict, reported as not judged, never as passed. Replacing the stored pictures is a re-baseline (section 7.2). **Gameplay** is judged by the draws: the semantic log exact between the two renderers of one build (contract O-DRW-1; which two builds: O-PIX-4) and against retail (O-DRW-4; for one frozen client by the table named at the end of this row) before any pixel is judged. Gameplay shots stay exact within one client; against D3D8's and retail's they are reported. The owner's written acceptance of the reported differences is required for Phase 6 exit. Captures are SDR and before the brightness pass (RD-06). Self-exact baselines on lavapipe and WARP. **Against the original, for one client only** (1.14; *owner, 2026-12-31:* "2. Approved."): this part of the gate counts when every difference and everything not compared between the original and EnB-Next's 64-bit client `d14eaa86d` (`76a03f7ad` for the job board scenes only) has a row in `docs/g6-differences.md`: where, how large, its cause or "unknown", and the owner's acceptance of that row. A row whose cause is "unknown" or "probable" has no attribution; it counts, by contract O-DRW-5's stated exception to O-0.8 and G2 (*owner, 2026-12-31:* "yes to all three"), only if the owner was told, for the row or its group, that the cause isn't proven. The size is the row's own measure (pixels off, texture points, draws, or the named pictures), for the 64-bit client unless the row says 32-bit. The rows "not compared" are in the table because the owner's answer named them (*owner, 2026-12-31:* "The 10 items you listed may stay too"); like a row "not measured", they hold only for the stored files at the store commit that the table names. A difference in those stored recordings without a row, or larger than its row, fails the gate. Until the verdict, a row is added, or its pictures, size, cause or acceptance changed, only by a PR with an independent review and the owner's words for it. After the verdict nothing changes. No later build may use it: a later build is compared with the frozen client's own recordings (O-DRW-1), and an intended change there is a new baseline under section 7.2. If a later build is compared with the original, O-DRW-4 holds in full | Phase 6 exit | blocking |
| **G7** Cross-platform harness and CI | Conformance runnable on Windows, Linux and macOS (C18); the harness tests, the test server's self-test and T-CORE on the portable client with synthetic fixtures, each passed on all three systems on the project's own machines, run by hand, all on one commit with a clean tree. test-status.md names the commit, machine, system, command, the counts of passed, failed and skipped tests, and where the log is. Each skip is named with its reason; a required test that is skipped is not a pass. Hosted CI is not asked for: progress must not hang on GitHub's paid minutes (*owner, 2027-01-01*); where it runs anyway it is an extra. The `--det` suite on retail, client-exact and the 64-bit transitional client run by hand on the Windows machine with the retail install (no self-hosted runners). This gate stays apart from G8 (*owner, 2027-01-01*) | Phase 7 (advisory before Phase 6 exit) | blocking |
| **G8** The freeze | every behaviour row in `behaviour.tsv`, committed in the EnB repository (*owner, 2027-01-01*), closed, and what stays not exact is codegen only or has a case that reaches it; no P0 issue fixed but not exercised; every P0 case under `--det` with a baseline in the store (three runs; retail's: two). **The client that this gate freezes is `next-portable`,** the one built wholly from C++20 in EnB-Next's `src/` (*owner, 2027-01-01*): the P0 baselines are its own, beside retail's; recordings of `next-transitional` or `next-transitional-x64` are what it is compared with and do not stand in for them. Such a baseline counts only once its comparison with retail and with the 64-bit client has passed under section 7.2 and the contract, each difference fixed, attributed or accepted as those rules say. A P0 case that is no `--det` scenario (LY-01, LY-02, RD-07) counts by a stored result of `next-portable` itself that has passed; the frozen 64-bit client's RD-07 result does not stand in for it. A case for a part that `next-portable` does not have is open until the owner has taken it out by name. Rebuilding the 2002 program byte for byte is no part of it (*owner, 2026-12-28*) | Phase 8, and before retiring the reference or `transitional/`. 1.15: removing EnB-Next's 32-bit client and its Direct3D 8 renderer is neither, as long as the 64-bit client from `transitional/`, every stored reference and the builds kept for them stay. It meets no part of G8, which still comes before the 64-bit client is retired. The owner, asked by name whether both may go before this gate is met: "yes, remove the 32-bit client and Direct3D 8" (*owner, 2027-01-01*) | blocking |

EnB-Next's Phase 0B exit evidence is, in these terms: three runs per scenario, retail against retail exact under
`--det`, manifests per G1; the development baseline exits with G1 and G2.

## 10. Where decisions are recorded

- Decisions about the reconstruction, the harness's place and the clients under test: EnB's decision log (the
  D-numbers in EnB `docs/progress.md`; among them D287 retail's two images, D322 antprox's input placement, D324 and
  D327 the test server, D325 the harness's home, D326 the clients under test).
- Decisions about what a client exposes: the contract and its changelog.
- Decisions about the port: EnB-Next's decision records.
- This plan's own changes: its git history.

Open questions for the user are in the status doc.

## Appendix A. Where the old sections went

Draft 5 of this plan (2026-11-24, last at bc8eb9d) had eleven sections. Code comments and other documents cite them.

| Old | Now |
|---|---|
| §1 Principles, the five layers | §1 |
| §2 What exists today | §3.2 (tools), §4 (cases) |
| §3 Capture tools C1-C7 | §3.2 (same IDs) |
| §4 New test cases | §4 (same IDs; status columns added) |
| §5 Bugs and the ledger B-01 to B-43 | §5 (policy); the entries: `issue-migration.md` and GitHub issues |
| §6 Porting the harness | §6 |
| §7 This week's order and status, the P0 status table | `test-status.md` (what is still current); git history for the rest |
| §8 Three baselines | §7 |
| §9 Milestones M1-M4 and the freeze | §9 (gates G0-G8; M4 is G4 and G5, phase 7) |
| §10 Decisions and open questions | §10 (pointers); the open questions in the status doc |
| §11 The deterministic test bed: why, design, phases | §2 (phases keep their numbers 0-7, phase 8 added) |
| §11's table of where client.exe reads time | `determinism-census.md` |
| §11's status, measurements and open items | `test-status.md` |
| §11 "Several clients at once" | §2.3; `test-server.md` section 11 |
