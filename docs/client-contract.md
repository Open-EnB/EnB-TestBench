# The harness-client contract

**Version 1.15 (2027-01-01; 1.14 without what only EnB-Next's 32-bit client and Direct3D 8 needed; changes in section 15's changelog).** Owned by EnB-TestBench,
changed only by a TestBench PR paired with EnB-Next's (section 15). Normative: MUST, MUST NOT, SHOULD and MAY as in RFC 2119. EnB-Next's side
is governed by its charter, `EnB-Next/docs/port-plan.md`.

**Marks in this version:** *owner, 2026-12-28*: the owner's yes to the name `next-transitional-x64`. *owner, 2026-12-29*: the owner's answers to the four questions of
TestBench #184, and the owner's yes to version 1.10 as a whole. *owner, 2026-12-23*: a decision the owner confirmed by accepting 1.9 (section 15, "The owner's
decisions"; Qn is its number there); *gap*: not known yet. "Proposed" keeps its meaning: agreed text, not built.

## 0. What this is, and why

The deterministic test bed (test-plan section 2) controls everything the client takes from outside: its time, its
input, its network, its background threads. It also records what the client produces: shots, draw logs, audio
events and messages. Today all of that reaches the client by impersonating two DLLs that the retail client and
client-exact load:

- **the d3d8 proxy**: `tools/harness/d3d8shot.c`, with `detclock.c`, `detnet.c` and `d3d8shot_ui.c` compiled in;
- **the Miles proxy**: `tools/harness/mss32log.c`.

EnB-Next's portable client (SDL3, SDL_GPU, 64-bit, Windows, Linux and macOS) loads neither DLL. This document states
what the proxies do as behaviour at the client's boundary:

- what the client reads as time;
- when a frame ends;
- when input arrives;
- when background work becomes visible;
- what the client writes, and when.

Two implementations then meet the same contract:

- **the shim**: the proxies, kept as the contract's binding for binaries we cannot change (retail 249f8524 and
  client-exact). Appendix A has the mechanisms, the per-exe addresses and the shim-only switches.
- **the native test layer**: EnB-Next's test platform layer beside its SDL platform layer, turned on by a
  command-line flag (section 3).

The harness talks to either one through the same files, shared words and ports, and reads their output with the same
tools. The harness here means e2e.py, framesched.py, detrun.py, `baseline.py compare-runs` / `verify --exact` and the
test server. The scenario runner and the comparisons stay as they are. The few launch-side changes the native binding
needs are listed in appendix C.

**How obligations are written.** Each obligation has:

- an ID (`C-CLK-9`), never reused;
- a profile (section 2);
- the shim's status, which is either **shim** with the implementing code (`file:Function`), or **proposed** (not yet
  implemented by the shim). A proposed obligation is part of v1 for a native client that declares its profile.

Rationale is in prose and the obligations are in tables. The measurements behind a rule are in
`docs/determinism-census.md`, `docs/test-server.md` and `docs/test-status.md`; this document cites them only where they
decide a rule. Where EnB-Next's side holds a fact (the pin, the phase table, the rules for its `src/`, the owner and
the reversal), that is its decision record 0003, and this document links to it instead of restating it.

## 1. Terms

| Term | Meaning |
|---|---|
| frame N | The client's N-th presented frame, counted from 1. |
| frame point N | The moment frame N ends: one per present, on the main thread. The shim's frame point is its N-th `IDirect3DDevice8::Present` (d3d8shot.c `Hook_Present`). The native binding renders to an offscreen target with no swapchain (section 12), so its frame point is the **present-equivalent**: the end of frame N's GPU submission, where a present would be. |
| the frame being drawn | N + 1 between frame points N and N + 1. Stamps, audio events and input targets are numbered with it. |
| main thread | The thread that presents. |
| virtual clock | The client's only time (section 5): units of 1/60000 s, 0 at activation. |
| virtual ms | floor(units / 60). |
| real time | The host's clocks. Real time may decide how fast frames come, never what a frame contains. |
| run folder | The folder named by `D3D8SHOT_DIR`, where the client writes every file of sections 6, 9 and 10. |
| observable | What the client's game code can read or act on. |

## 2. Profiles and the declaration

The portable client will meet the contract in stages. Each stage is a **profile**. The client declares its profiles
at start-up, and the harness compares only the declared layers.

| Profile | Obligations | What the harness compares when it is declared |
|---|---|---|
| core | C-DCL, C-ACT, C-FRM, C-CLK, C-HLD, C-BGW, C-INP, C-UI, C-EVT, C-CAP, C-PRC, C-HST | scenario verdicts; the frame record; the event log's events by frame, the load events among them (O-EVT); the health counters (late steps, given-up holds, barrier timeouts); shots taken at their frames (but not their pixels) |
| network | C-NET | both message directions byte-exact, by the masks (O-NET) |
| state | C-STA | the state log, per frame (O-STA) |
| draw | C-DRW | the draw log (O-DRW) |
| audio | C-AUD | the audio items with their frames (O-AUD-1); their values (O-AUD-2). From 1.9 a native client may declare it (C-AUD-7) |
| pixels | C-CAP-1 images | shot pixels (O-PIX) |

The movie log (section 10.6) and the camera channel (C-CAP-7) are in no profile.

The portable client is expected to grow in the table's order. The shim declares core, network, draw (in its device
form, C-DRW-1), audio and pixels, and state, without the optional `rng`, for retail and client-exact through the
retail state hook (C-STA-3). A client the shim binds that writes its own lines through the `D3D8Shot_State` export
(C-STA-4) declares state itself, and only once it meets C-STA-1: until the declaration (C-DCL-1, C-DCL-2) is
implemented, by the gate request that asks for its state layer to be compared, recorded in test-status.md.

| ID | Obligation | Shim |
|---|---|---|
| C-DCL-1 | At activation, before its first frame, the client writes `contract.json` to the run folder: `{"contract": "1.15", "binding": "native" or "shim", "client": <title tag>, "build": <its version or commit>, "profiles": [...]}`, with the optional `"deviations"` (C-DCL-5) and the optional `"file_events"` (`"probes"` or `"load"`: C-EVT-6's binding (a) or (b); absent, `"probes"`). `contract` is the version it implements, as `MAJOR.MINOR`. | proposed |
| C-DCL-2 | It writes one event-log line before its first frame: `contract: 1.9 profiles core,network,...`. | proposed |
| C-DCL-3 | A client declares a profile only when it meets every obligation in it. core is a precondition of every other profile. Exception for the shim (appendix A): until its obligations marked proposed are implemented (among them C-DCL-1/2), it declares its profiles minus those obligations, as appendix A lists them; a native client gets no such exception. | - |
| C-DCL-4 | (Harness) A layer the client did not declare is reported **NOT DECLARED**, never SAME. A declared layer with nothing on disk is reported NOTHING COMPARED, as `baseline.py` does today for files it did not read (`unread_files`). The harness refuses a declared major version it does not know; any minor version of a known major is accepted. | built (harness: TestBench #132) |
| C-DCL-5 | A client that differs from retail on purpose in bytes it sends declares each such deviation in `contract.json`, under `"deviations": [...]` (optional; absent or empty: none). An entry has exactly these keys: `message` (the message's name), `opcode` (`"0x0002"`), `size` (the payload's wire size), `field` (its name), `bytes` (`[offset, length]` in the payload), `rule` (what the build sends: `zeroed_after_nul`, zeros after a string field's first NUL; or `zeroed`, the named bytes are zero), `against` (some of `retail`, `client-exact`) and `reference` (the client's own record of the deviation: its migration ledger row and the commit). The harness refuses an entry that is not of this form, says so, and leaves its difference a DIFF. A new rule is a minor version (section 15). Applied and reported as O-0.6 says. | a native client's; the shim writes none (appendix A has the interim table). The harness reads it: `deviations.py:run_build` |

A declaration is not a mask. A mask (O-NET-2) says neither client wrote the bytes. A deviation says one client writes
something else there on purpose, so it is declared by that client, applies only against the clients it names, and is
still reported.

**Why it is never silent.** A comparison that skipped a layer must say so. Otherwise a client without a draw log
would read SAME on draws it never wrote. This is the rule `compare-runs` already follows for its NOTHING COMPARED lines.

## 3. Activation and configuration (core)

| ID | Obligation | Shim |
|---|---|---|
| C-ACT-1 | The contract is off unless it is activated. Off, the client behaves exactly as it would without the test layer. | shim: `detclock.c:Detclock_Init` returns unless `D3D8SHOT_CLOCK` is set; every feature of `d3d8shot.c:Init` is off unless its variable is set; `detnet.c:Detnet_Init` is off unless `DETNET_SERVER` is set; `mss32log.c:Open_Log` logs nothing without `MSS32LOG_FILE` |
| C-ACT-2 | The native client is activated by `-HARNESS` on its command line (the single-dash style of the client's other arguments: `-PROTOCOL UDP`, `-ENABLE_MESSAGES`). Without the flag it ignores every key below. No proxy DLL runs in its process for a result that counts (1.15: the exception for the log-only proxy ended with C-DRW-4). | proposed (native) |
| C-ACT-3 | Configuration comes from the keys of the table below, read from the environment under their v1 names, in both bindings. The native client MAY also accept `-HARNESS_CONFIG FILE` (a JSON object keyed by the same names). The environment wins over the file. | shim: environment only |
| C-ACT-4 | The layer is active before the client's first clock read, window, file open or socket. | shim: partial. detclock installs when the renderer loads d3d8.dll (WW3D::Init, inside WinMain), and the shim covers the reads before it (`TZ`, `D3D8SHOT_CLOCK_REBASE`, and mss32log's early window and dialog hooks: appendix A). Native: MUST |
| C-ACT-5 | A value the client cannot use is logged and leaves its feature off. It never stops the client, with two exceptions: the user-file roots, whose setup failure, or the loss of the user-folder presence lock (C-PRC-5; proposed (client: EnB-Next Phase 3 step A2)), stops it with exit code 73 and C-PRC-8's one line on its channel (the inherited standard error and `OutputDebugStringA`); and, under the test profile, a refused server URL, which stops it with exit code 78 (C-NET-9; proposed (client: EnB-Next Phase 3 step A2)). | shim: e.g. `d3d8shot.c:Schedule_Read` ("schedule: bad queue line"), `detclock.c:Detclock_Init` ("rebase: ... not readable") |

The v1 key names are today's environment variables. They keep the harness unchanged, because e2e passes its
environment through to the client (`env = dict(os.environ)`). Aliases with a neutral prefix can come in a later minor
version (section 15).

| Key (v1 name) | Value | Set by | Profile | Meaning |
|---|---|---|---|---|
| `D3D8SHOT_CLOCK` | `virtual` | e2e `--det` (`detswitches.turn_on`), detrun | core | The virtual clock (section 5). `census`, `census60` and `virtual-fast` are shim diagnostics. |
| `D3D8SHOT_DIR` | folder | `clientrun.Inst.use_proxy` | core | The run folder. A client that honours the user-file roots and is run without `ENB_USER_ROOT` lays its files out under a fresh `D3D8SHOT_DIR\user\`, which must not exist when it mounts (C-PRC-8's fallback). |
| `D3D8SHOT_STAMPS` | file | `framesched.Schedule.env` | core | The stamped event log (C-EVT-1). |
| `D3D8SHOT_QUEUE` | file | framesched | core | Input and shots by frame (C-INP-2). |
| `D3D8SHOT_FRAMEMAP` | v1 on Windows: a mapping name; proposed: a file path | framesched | core | The control words (C-HLD-1, C-HLD-7). |
| `D3D8SHOT_HOLD_MAX` | ms, default 300000 | (unset) | core | The hold's bound (C-HLD-4). |
| `D3D8SHOT_TRIGGER` | file | e2e `Session` | core | Shot, mark and gadget requests (C-CAP-4, C-UI-1). |
| `D3D8SHOT_FRAMES` | up to 64 frame numbers, comma-separated | scenario or command line | core | Fixed-frame shots (C-CAP-2). |
| `D3D8SHOT_MAX` | count, default 200 | e2e (20 a scenario) | core | At most this many shots. |
| `D3D8SHOT_DRAWLOG` | `1` | `--det` | draw | Each shot is draw-logged (C-DRW). |
| `D3D8LOG_DIR` | folder | - | none | Withdrawn in 1.15, with C-DRW-4. |
| `D3D8SHOT_STABLE` | `FRAMES,MS,KIND`; e2e sends `30,300,1` | e2e | core | The draws-stable event (C-EVT-3). |
| `D3D8SHOT_INPUT`, `D3D8SHOT_INPUT_TAG` | `1` | `use_proxy` | core | Virtual input only, tagged input only (C-INP). |
| `D3D8SHOT_DESKTOP` | `off` | `use_proxy` | core | The desktop rules (C-PRC-1 to C-PRC-3). |
| `D3D8SHOT_TITLE_TAG` | text | `use_proxy` (`clientrun.window_tag`) | core | The title tag (C-PRC-7). |
| `D3D8SHOT_CAMERAMAP` | v1 on Windows: a mapping name | e2e `Session` | none; pilot scenarios only | View matrices (C-CAP-7, section 10.5). |
| `MSS32LOG_FILE` | file | `Inst.use_audio_log` (`--audio`); e2e for the native binding | audio | The audio log (C-AUD). A native client reads it only under `-HARNESS` (C-ACT-2, C-AUD-7). |
| `ENB_DECLARE_AUDIO` | `1` | the caller's environment, for a native client | audio | EnB-Next's client declares `audio` only with it (C-AUD-7). |
| `ENB_DATA_ROOT` | folder | the launcher | core | The game data root, read-only (C-PRC-8). Proposed (native). |
| `ENB_USER_ROOT` | folder | the launcher; e2e `Session`, for the client kinds the harness lists as honouring the roots, decided before launch by the client's kind (`clientrun.window_tag`), from a list in the harness's build and kind configuration that test-status.md records (`clientrun.USER_ROOT_KINDS`, today `next-transitional` and `next-transitional-x64`; `contract.json` is written after launch, so it cannot decide this): `userroots.py` (T1, PR #82), appendix C 1. Retail's and client-exact's launch environment is unchanged: an inherited `ENB_USER_ROOT`, `ENB_TEMP_ROOT` or `ENB_CREATOR_DIR` is not passed to them, nor to any kind not listed | core | The user and output root: settings, logs, chat, crash reports and every other file the client writes (C-PRC-8). Required for a native client (proposed (native)); a shim-bound client MAY honour it. e2e gives it a fresh, empty folder outside the instance, with the instance's lifetime: a launch that restores a pristine instance (`clientrun.Inst.prepare(restore=True)`, the default, `--separate` included, where each scenario is a launch of its own) gets fresh roots (`RUN\user`, `RUN\temp`); where the instance carries over (`--no-restore`), so do the roots, named in the instance's `.user_roots.json`, because the user root is the instance's writable state. |
| `ENB_TEMP_ROOT` | folder | as `ENB_USER_ROOT` | core | The temporary-files root (C-PRC-8). Required for a native client (proposed (native)); a shim-bound client MAY honour it. Fresh, with the same lifetime as `ENB_USER_ROOT`. |
| `ENB_CREATOR_DIR` | folder | the launcher; e2e `Session`, for the client kinds `ENB_USER_ROOT` names | core | The folder the client reads the Character and Starship Creator's `Avatar<N>.dat` from, in place of the Creator's own folder; read-only to the client, never an output destination (C-PRC-8). Optional for a native client (proposed (native)); a shim-bound client MAY honour it. e2e sets it per launch, whatever the roots' lifetime, to the same folder as `D3D8SHOT_CREATOR_DIR`, where a scenario with a `creator-avatar` header has its file written. |
| `D3D8SHOT_CREATOR_DIR` | folder | e2e `Session` | core | The shim's redirect of the program's opens and deletes of the Creator's files into the run's own folder (C-PRC-11, `creator_path.h`). |
| `ENB_BACKBUFFER` | `WxH` | the launcher; e2e / `clientrun.py` (`TB-1`, `TB-3`) | core | The back buffer's pixel size (C-HST-1); overrides `settings/client.ini` `[Display]` under the harness. Proposed (harness / client: EnB-Next Phase 4). |
| `ENB_GPU_ADAPTER` | adapter name or index | the launcher; e2e / `clientrun.py` (`TB-1`, `TB-3`) | core | The GPU adapter (C-HST-6); overrides `settings/client.ini` `[Display]` under the harness. Proposed (harness / client: EnB-Next Phase 4). |
| `ENB_DIAG_LOG` | file path | the caller's environment (optional; e2e passes it through) | core | Optional diagnostic log path outside `d3d8shot.log`, keeping the event log strictly within appendix B.2's vocabulary (C-EVT-1). Proposed (client: EnB-Next Phase 4). |
| `D3D8SHOT_MSGPORT` | TCP port (or `0`) | `clientrun.py:137-148` for `-ENABLE_MESSAGES` runs (`TB-3` for native) | core | Per-launch TCP port for `msgserv` (C-EVT-4): under the shim, `detnet.c:Mg_bind` redirects `INADDR_ANY` binds to this port (falling back to `0` on collision) and publishes the actual bound port to `<D3D8SHOT_DIR>\msgport.txt`; a native client binds on this port (or `0` on collision) and publishes `msgport.txt` directly. Built (shim: `detnet.c:Msgport_Init`); proposed (native: EnB-Next Phase 4). |
| `D3D8SHOT_MSGWAIT` | real ms (`clientrun.MSG_WAIT_MS` = 30000; unset = no wait) | `clientrun.py:143-144` for `-ENABLE_MESSAGES` runs (`TB-3` for native) | core | When `> 0`, `msgserv` defers `listen()` until the first Present and waits up to this many real ms (outside the virtual clock) for `msglisten.py` to connect (C-EVT-4); unset or `0` disables the wait. Built (shim: `detnet.c:Msgport_Present`); proposed (native: EnB-Next Phase 4). |
| `ENB_NO_MOVIE` | `1` | the movie-free control scenario | core | The start-up movie is not played (T-CORE-0). Proposed (native). |
| `ENB_NET_PROFILE` | `test` | `e2e.py` / `run.py:point_client`, for the client kinds the harness lists as taking the test profile (`clientrun.NET_PROFILE_KINDS`, today `next-transitional`, TestBench #126, and `next-transitional-x64`), decided before launch by kind as for `ENB_USER_ROOT`; never for retail or client-exact, whose sign-in is the shim's (C-NET-2) and for which C-PRC-11's check needs it unset | network | Sign in through the harness's test profile (C-NET-9, C-NET-10). Built (harness: TestBench #126; client: `next-transitional`, Phase 3 G3 met); proposed (native). |
| `DETNET_SERVER` | IPv4 address | `run.py:point_client` | network | The test server's address. Under the test profile the server URL is `http://` on it, so it is a loopback address (IPv4 for the transitional client) (C-NET-9). |
| `DETNET_AUTH_PORT`, `DETNET_GLOBAL_PORT`, `DETNET_MASTER_PORT` | port (the shim's defaults 3800, 3805, 3801) | `run.py:point_client` | network | Its ports. The defaults are the shim's only: under the test profile a missing one of these or of `DETNET_SERVER` has no default and is a refused URL, exit 78 (C-NET-9 (b)); `DETNET_CONTROL_PORT` and `DETNET_GATE` never are. |
| `DETNET_CONTROL_PORT` | port | `run.py` start, when the gate is on | network | The gate (C-NET-4). |
| `ENB_NET_TIMEOUT_MS` | real ms | the scenario, through the caller's environment (e2e passes it through), only for AUTH-01's timeout cases; the harness sets it for nothing else | network | A cap, under the test profile only: each HTTP request's total deadline becomes the smaller of its built-in value (EnB-Next's server interface 0.1, section 1: 5 s for `ServerInfo`, 30 s for the others) and this value (C-NET-9). Ignored without `ENB_NET_PROFILE=test`. Proposed (native); the transitional client from its Phase 3 step A2 (proposed (client)). |
| `ENB_INSTANCE_LOCK` | name | (none) | core | Withdrawn in 1.6: a client that honours the user-file roots has no single-instance stop: it holds a shared lock on `enb.lock` for life and cleans up only while it can take it exclusively (C-PRC-5). In 1.5: the single-instance check's name for this launch (proposed; never implemented). |
| `ENB_STATE_LOG` | `A-B` | the caller's environment (e2e passes it through; it sets none) | state | The state log's frame range (C-STA-2). |

Command-line arguments, the same for both bindings: `-PROTOCOL UDP` (`run.py` start), and `-ENABLE_MESSAGES` for
scenarios with `messages: on` (C-EVT-4).

## 4. Frames and the frame point (core)

| ID | Obligation | Shim |
|---|---|---|
| C-FRM-1 | Frames are numbered from 1. Frame N's draws end at frame point N. Event stamps, audio `f`, input targets and shot names use one numbering, and between frame points N and N + 1 the frame being drawn is N + 1. | shim: `d3d8shot.c` `Presented`, `D3d8shot_Frame` (exported for mss32log) |
| C-FRM-2 | Every present is a frame, including a present nested inside other work (retail's loading screen renders once per network message inside `SpaceClientClass::Process_Packets`). There is one frame point per present (per present-equivalent in the native binding), on the main thread, whether or not it moves the clock (C-CLK-14). Batching below the frame point is the renderer's business and does not change the count. | shim: `d3d8shot.c:Hook_Present`; `detclock.c:Detclock_Present` (the main thread is re-chosen if the first present comes from another thread) |
| C-FRM-3 | A frame point does these steps in this order: (a) the background barriers and the clock step (C-BGW, C-CLK-9); (b) frame N's captures: the draw log, then the shot (C-CAP); (c) N is published on the control channel (C-HLD-1); (d) the hold (C-HLD-2); (e) the queue is read: input for frame N + 1 is delivered and shots of N + 1 are armed (C-INP-3); (f) the real present. | shim: `Hook_Present` calls `Frame_Present` (which calls `Detclock_Present` first), writes `FrameMap[0]`, calls `Hold_Wait`, then `Schedule_Present`, then the real Present |
| C-FRM-4 | The frame record: one line per frame point in `detclock_frames.txt`, starting `N virtual_ms`, with the ms to three decimals. More columns MAY follow. Lines starting `#` are comments. | shim: `Detclock_Present` (nine columns; `detcensus.py frames` compares them) |

**Why the order matters.** Step (d) comes before step (e). That is what makes the hold work: e2e appends a step to the
queue and only then raises the limit, so the step is read at the frame point the client was held at, and is never
late. Step (b) comes after step (a): a shot of frame N is taken after the clock has moved to N + 1's start, but
nothing in the shot depends on that.

## 5. The virtual clock (core)

### 5.1 Units and values

| ID | Obligation | Shim |
|---|---|---|
| C-CLK-1 | The clock counts units of 1/60000 s from 0 at activation. A millisecond read is floor(units / 60). | shim: `detclock.c` `Now`, `U_PER_MS`, `Virtual_Ms` |
| C-CLK-2 | The client's game millisecond clock (the one its timers, animations and network stamps use; retail's `Get_Milliseconds` 0x4A3B40) reads the virtual ms since the **game-clock origin**. The game-clock origin is renderer initialization: the point inside WinMain where retail's renderer starts (WW3D::Init), which is where the shim is activated, so in the shim the origin is virtual 0. A native client is activated earlier (C-ACT-4), so its origin is the virtual time at its renderer's initialization. The virtual clock SHOULD NOT move between activation and the origin. Under the network profile, LOGIN's `TimeSent` and the W3D sync times MUST equal retail's at the same frame, which needs this origin. | shim: `Virtual_Ms`, plus `D3D8SHOT_CLOCK_REBASE` (`Detclock_Init`). Retail takes `Get_Milliseconds`' origin before the shim loads, so the shim writes the virtual start into it (census residue 6) |
| C-CLK-3 | Raw millisecond ticks read 0x60000000 + virtual ms. A native client's raw tick API returns a fixed offset + virtual ms. | shim: `H_timeGetTime`, `H_GetTickCount` |
| C-CLK-4 | The high-resolution counter has a frequency of 3,000,000 Hz and a value of 50 x units. | shim: `H_QueryPerformanceFrequency`, `H_QueryPerformanceCounter` |
| C-CLK-5 | The wall clock is 2004-03-16 12:00:00 UTC + the virtual elapsed time, at 100 ns resolution. | shim: `Virtual_FileTime`, `H_GetSystemTime`, `H_GetSystemTimeAsFileTime`, `H_GetLocalTime` |
| C-CLK-6 | The time zone is UTC with no daylight saving, and local time is UTC. This includes any zone a C runtime caches. | shim: `H_GetTimeZoneInformation`, plus `TZ=UTC0` from `clientrun.Inst.use_proxy` (the CRT reads its zone before the shim loads; census residue 5) |
| C-CLK-7 | Input event timestamps are virtual ms. | shim: `H_GetMessageTime` |
| C-CLK-8 | Entropy from the host is constant. The machine name, user name, disk free space and process id that the client mixes into a seed (`SecureRandom`) read these exact constants (`detclock.c:1273-1311`): `GetDiskFreeSpaceA` returns `spc=8`, `bps=512`, `free_clusters=0x00100000`, `total=0x00200000`; `GetComputerNameA` returns `"DETCLOCK"` zero-filled to the buffer size (`*size = 8`, NUL not counted); `GetUserNameA` returns `"detclock"` zero-filled to the buffer size (`*size = 9`, NUL counted); `GetCurrentProcessId` returns `1000` for the seed call immediately following `GetUserNameA` on the same thread. A native client also seeds every other random source it uses from a fixed value, including an OS crypto source. | shim: `Patch_Seed` (`H_GetDiskFreeSpaceA`, `H_GetComputerNameA`, `H_GetUserNameA`, and `H_GetCurrentProcessId` for the call after them). Native: proposed |

### 5.2 What moves it

| ID | Obligation | Shim |
|---|---|---|
| C-CLK-9 | At frame point N the clock moves to the next frame boundary: the next multiple of 1000 units strictly above its value. A frame is therefore at most 1/60 s, plus what a sleep or wait added in the frame. | shim: `Detclock_Present` |
| C-CLK-10 | A main-thread sleep of n ms (the program's own pacing) adds n ms when it starts. It still takes its real time (C-CLK-17). | shim: `H_Sleep` and `H_SleepEx` (non-alertable) through `Main_Sleep`; INFINITE is excluded |
| C-CLK-11 | A main-thread timed wait with a finite timeout t > 0 adds t ms, whatever the wait returns. | shim: `H_WaitForSingleObject`, `H_WaitForMultipleObjects` through `Main_Wait_Ex` |
| C-CLK-12 | The spin guard: the main thread's 10,000th clock read since the clock last moved adds 1 ms (`Now += U_PER_MS`) and resets the read counter (`SpinReads = 0`). The counter resets to `0` on every advancing frame point (C-CLK-9), on every main-thread sleep that is not `INFINITE` (`Sleep(0)` included, C-CLK-10), and on every advancing main-thread finite timed wait (`ms > 0`, C-CLK-11); it does **not** reset on a non-advancing loading-screen present (C-CLK-14) or a no-advance wait (C-CLK-15). A native client SHOULD have no loop that polls the clock without sleeping or presenting; while game code still triggers it (both `retail-249f8524` and `next-transitional-401f72e0` record `spin_advances = 22` across 37,500 frames in the default set, from `client.exe` main-thread clock reads), this exact rule applies and native `-HARNESS` reports its total and per-frame counts in `detclock.json` (C-BGW-5). | shim: `Count_Locked` (`SPIN = 10000`, `detclock.c:487-493, 657, 815, 1972-1977`) |

### 5.3 What must not move it

| ID | Obligation | Shim |
|---|---|---|
| C-CLK-13 | Other threads read the same clock and never move it. Their sleeps and waits stay real. | shim: `Main_Sleep` and `Main_Wait_Ex` act on `MainTid` only |
| C-CLK-14 | A present that is not the frame's own does not move the clock, although it is a frame (C-FRM-2). Example: a present made while the client works through a batch of network messages, such as retail's loading-screen render inside `Process_Packets`. | shim: `Load_Present` (`D3D8SHOT_CLOCK_LOADPRESENT`, per exe). Without it, play1's sector entry took 14.1 virtual s instead of 6.9 (census residue 7) |
| C-CLK-15 | A wait whose count is another thread's timing does not move the clock. This covers a main-thread wait on a lock another thread holds (retail's `FastCriticalSectionClass::Thread_Safe_Set_Flag` spin), and a sleep or wait inside middleware waiting for its own threads (Miles' `AIL_close_stream`). | shim: `No_Advance` (`D3D8SHOT_CLOCK_NOADVANCE`, per exe); `Miles_Wait` (any caller in mss32*, .m3d, .asi or .flt) |
| C-CLK-16 | The hold, the barriers and the gate do not move the clock. | shim: `Hold_Wait` uses the proxy's own `Sleep` import; `Barrier`, `Release_Parked_Wait` and `Dn_Gate` use the real `Sleep` |
| C-CLK-17 | Pacing: at each frame point, if the virtual time since activation is ahead of the real time since activation, the main thread sleeps in real time until real time catches up. SHOULD. It changes no virtual value; it keeps real-time waits (e2e's `within` limits, the debug channel's connection) meaningful. | shim: `Detclock_Present` |

### 5.4 The native rule

| ID | Obligation | Shim |
|---|---|---|
| C-CLK-18 | Every time source the client reads is the virtual clock. That includes the game clock, frame deltas, the high-resolution counter, the wall clock and time zone, input event timestamps, network timeouts and retransmit timers, audio playback position and status, and every seed taken from time. In SDL3 terms: `SDL_GetTicks` / `SDL_GetTicksNS`, `SDL_GetPerformanceCounter` / `Frequency`, `SDL_GetCurrentTime`, event `timestamp`s, `SDL_Delay*`, and every timed wait; also the C and C++ clocks (`time`, `clock`, `std::chrono`). The one exception (1.6): the HTTP deadlines of the sign-in under the test profile (C-NET-9 (c): `ServerInfo`, `AuthLogin`, the renewal) run in real ms, on a system timer. They stay deterministic in frame and virtual time, because the main thread waits for each request without a timeout (INFINITE), so no frame passes and the virtual clock does not move while it is out; only a timeout's wall-clock duration varies. | shim: every import listed in `detclock.c`'s header, in the program and in each module loaded from its folder. System modules keep the real clock |
| C-CLK-19 | No thread's observable work depends on real time. Real time may decide only how fast frames come. | shim: C-CLK-13 to C-CLK-15 and the barriers (C-BGW), per measured thread (the census) |
| C-CLK-20 | On the main thread, only the frame point and the program's own pacing sleeps move the clock. A native client SHOULD have no other timed waits on its main thread. | - |

**Why the main thread alone moves time.** Time is the main thread's to move because that thread decides what a frame
contains. If a sleep, wait or present on another thread could move the clock, then how many of them happen between
two frames would be scheduling, and the frames would part. The exceptions above (C-CLK-14, C-CLK-15) are each a
measured case where the count of main-thread calls was itself another thread's timing.

## 6. The control channel and the hold (core)

| ID | Obligation | Shim |
|---|---|---|
| C-HLD-1 | The control words are two signed 32-bit little-endian words. W0 is the number of frames presented, written by the client at each frame point. W1 is the hold limit, written by the harness; 0 means no limit. | shim: `d3d8shot.c:Init` (`D3D8SHOT_FRAMEMAP`), `Hook_Present`; `framesched.Schedule` |
| C-HLD-2 | The hold: at frame point N, after publishing N, while W1 > 0 and N + 1 > W1, the client waits in real time and re-reads W1 at least every millisecond. The virtual clock stands and no game code runs. | shim: `Hold_Wait` |
| C-HLD-3 | While held, the client answers `gadgets` and `mark` requests on the trigger file (C-UI). While a limit is set, it answers `gadgets` only while held, so the answer belongs to a frame the schedule fixed. Shot requests wait for a frame that draws. | shim: `Hold_Trigger`; `Frame_Present` defers `gadgets` while `HOLDING()` |
| C-HLD-4 | A hold longer than `D3D8SHOT_HOLD_MAX` (300,000 ms by default) ends. The client draws on and logs `schedule: hold after frame N given up after M ms (limit L)`. | shim: `Hold_Wait`. detrun counts these as leaks (`detrun.py:run_health`) |
| C-HLD-5 | `hold.txt` in the run folder gets one line per hold: `N L real_ms`. It is not written to the event log, whose lines count as activity (C-EVT-1). | shim: `Hold_Wait` |
| C-HLD-6 | A held stretch is not a hang to any watchdog of the client's test layer. | shim: `Detclock_Hold` (detclock's watchdog) |
| C-HLD-7 | Transport. The v1 Windows binding is an 8-byte pagefile-backed shared memory block named by `D3D8SHOT_FRAMEMAP` (a 4-byte block means an older harness, with no hold). The portable binding, the native binding on every OS: when `D3D8SHOT_FRAMEMAP` contains a path separator, it names an 8-byte file that both sides map shared (`CreateFileMapping` on the file, or `mmap(MAP_SHARED)`), with the same layout. Each word is aligned and read and written whole; the client reads W1 with acquire ordering at each poll and writes W0 with release ordering (C-HLD-8). The queue and the trigger stay files; there is no socket. | shim: the named block. The file form is built in framesched (TestBench #129) and proposed for the shim |
| C-HLD-8 | W0 is written with release ordering, after every capture of that frame is complete on disk: a file of its own (a shot, a draw log) written, flushed and closed; a line the client appends to a file it keeps open (the frame record's, C-FRM-4; the state log's, C-STA-4) written and flushed. A harness that reads W0 = N may then read frame N's files. | shim: `Hook_Present` stores W0 after `Frame_Present`, whose `Save_Back_Buffer` and `Write_Draw_Log` close their files and whose `Detclock_Present` flushes the frame record's line through the one handle it keeps (PR #70: e2e ends a session with `taskkill /F`, which skips the DLL's detach, and the buffer flushed every 300 frame points before it lost the session's last frames); a state line is written and flushed under the state lock, which the frame point takes before it publishes N (`State_Frame_Begin`). The store is an aligned volatile 32-bit write on x86, ordered after the earlier writes by the processor |

**Why shared words for the hold.** The hold is checked at every frame point, at 60 frames a second or more under
pacing and faster in menus, and it must cost one memory load when nothing is held. A socket would cost a round trip
per frame. The queue and the trigger are files already, so they work on every OS as they are. Only the word pair
needs a binding per OS, and a file-backed mapping works on all three: Python's `mmap` takes a file on each of them.

## 7. Background work at frame points (core)

**The rule.** Background work becomes visible to game code only at frame points. Which frame point it becomes visible
at is a function of the frame number and the virtual clock alone, never of how fast a thread ran. The shim enforces
this with three barriers, one for each kind of thread the census found in retail. A native client meets it by design,
or by the same three shapes.

| ID | Obligation | Shim |
|---|---|---|
| C-BGW-1 | The results of background work are observed only at frame points. The frame point at which a result is observed depends only on the frame number and the virtual clock. | the barriers below |
| C-BGW-2 | A queue worker: every task queued before frame point N (or before a main-thread sleep or wait that moves the clock) is finished before the clock moves. The main thread waits for it in real time. | shim: `detclock.c:Barrier` (`D3D8SHOT_BARRIER_LOADER=SITE,QUEUE`: retail's texture loader) |
| C-BGW-3 | A one-shot worker started in frame N looks unfinished to every poll in frame N, and is finished at frame point N. The main thread waits for it to exit. | shim: `Worker_Early`, `Workers_Finish` (`D3D8SHOT_BARRIER_EXIT`: the lightmap worker; built, but not exercised by any scenario) |
| C-BGW-4 | A periodic worker with timed waits counts its waits in virtual ms from a base: its creation's clock for the first wait, then the clock of its last pass. It runs a pass only at a frame point that finds it due, after the clock has moved. The main thread waits until the worker is parked again, so the pass reads one virtual time. Its random sequence is fixed per thread. | shim: `Release_Wait`, `Release_Pass`, `H_CreateThread` (`D3D8SHOT_BARRIER_RELEASE`: WWAudio's delayed-release thread) |
| C-BGW-5 | A frame-point wait that gives up is a health failure, never silent. The bounds are the loader 10 s, a one-shot worker 10 s and the release pass 10 s (`GIVEUP_MS`; 2 s for the loader and the release pass until 2026-12-17). A give-up dumps every thread's stack to detclock.log. A native client writes `detclock.json` in the native schema `{"binding": "native", "barrier": {"timeouts": n, "worker_timeouts": n}, "spin_advances": total, "spin_frames": [[N, count], ...]}`, distinguished from the shim's full census schema by `"binding": "native"`: `detrun.py:run_health` reads `barrier.timeouts` and `barrier.worker_timeouts`, and cross-binding G4 checks compare `spin_advances` and `spin_frames` against the shim's `detclock.json` `spin_advances` and `detclock_frames.txt` column 5 (0-based). | shim: `Barrier`, `Workers_Finish`, `Release_Pass`; `Write_Census` |
| C-BGW-6 | No observable output depends on heap or object addresses. That covers draw order, iteration order, signatures, and message bytes beyond the masked fields. Addresses depend on real-time threads that share the heap. | shim: cannot enforce for retail (no pointer-ordered draws seen: census, "pointer-keyed-container question"). The shim's own pointer use was fixed (`Stable_Draw` names textures by `Tex_Serial`). Native: MUST |
| C-BGW-7 | A middleware thread on real time (an audio mixer, a decoder, the OS's own threads) is allowed only when nothing game code observes depends on its timing. For audio, section 10.3 says how. | shim: Miles' and Bink's threads, measured harmless for draws (census); audio positions as in C-AUD-5 |
| C-BGW-8 | No observable output depends on the host's CPU core count or on how many worker threads run. Work split across threads merges its results in a fixed order (by task index, never by completion order). This extends C-BGW-6. | shim: retail starts the same six client threads on every host (census); its dependence on core count was not measured. Native: MUST |

**Why it is not harmless by default.** The census once judged WWAudio's release thread harmless, and it was not:
freeing a 3D sound releases an attached render object, so the frame at which particle emitters left the scene was
each exe's real speed (census, "The release barrier"). For native code the safe default is: background results are
collected at a frame point, and if one is not ready there the main thread waits for it. It never skips it.

## 8. Input and lookups (core)

### 8.1 Input

| ID | Obligation | Shim |
|---|---|---|
| C-INP-1 | The client reads keyboard and mouse only from the harness's queue. It never reads the OS's cursor position, key state or the window's real input. | shim: `Hook_Input` (`D3D8SHOT_INPUT=1`): `GetMessageA`, `PeekMessageA`, `GetCursorPos`, `GetMessagePos`, `SetCursorPos`, `GetForegroundWindow`, `GetActiveWindow`, `GetKeyState`, `GetAsyncKeyState`, `ClipCursor` |
| C-INP-2 | The queue file (`D3D8SHOT_QUEUE`) is read at each frame point after the hold. Only complete lines are taken, in file order, and nothing is lost or reordered when the client's buffer is full. The grammar is in appendix B.1. | shim: `Schedule_Read` |
| C-INP-3 | Delivery. An `m F ...` entry is delivered at frame point F - 1, so frame F's input processing sees it first. Entries for one frame keep their file order. An entry read late (F <= N at frame point N) is delivered at once and logged `schedule: LATE input: frame N+1, not F`. A delivery that fails is retried at the next frame point. | shim: `Schedule_Present` |
| C-INP-4 | Encoding. Each entry is a Win32 message: its number (`WM_MOUSEMOVE` 0x200 and the button messages, `WM_KEYDOWN`/`UP`, `WM_SYSKEYDOWN`/`UP`, `WM_CHAR`), its wParam (the virtual key or `MK_` flags; harness input carries `IN_TAG` 0x5043 in the high word) and its lParam (mouse: client-area x in the low word and y in the high word; keys: scan code in bits 16-23, the extended bit 24, the previous-state bit 30). A native client translates these into its own events and ignores the HWND field. | shim: messages posted to the window (`PostMessageA`), read by `In_Take` |
| C-INP-5 | The virtual cursor is at the last mouse message's coordinates; before the first mouse message it is at client (0, 0). Moving the cursor moves only the virtual cursor. The virtual keyboard: a key is down from its down message to its up message; the toggle bit flips on each down transition; left and right Shift are told apart by scan code 0x36, right Ctrl and Alt by the extended bit; the mouse buttons are down between their messages. | shim: `In_Take`, `In_Side`, `In_GetKeyState`, `In_GetAsyncKeyState`, `In_SetCursorPos`; `In_Device` knows the window from CreateDevice, so the cursor answers client (0, 0) from before the first frame (PR #68; before it, the host's position of the window) |
| C-INP-6 | Tagged only: with `D3D8SHOT_INPUT_TAG=1`, an untagged mouse or key message is dropped and logged `input: NOT REPLAYED (dropped) ...` (moves are not logged). A native client has no OS input path under the contract, so it meets this by construction. | shim: `In_Take` |
| C-INP-7 | The client's own "is my window active" questions answer yes. | shim: `In_GetForegroundWindow`, `In_GetActiveWindow` |

**Why Win32 messages in v1.** The queue is written by `framesched.Schedule.input` from `clientrun.post_step`'s
messages, the same messages the real-clock runs post. Keeping that encoding keeps e2e unchanged. A native client
needs a small table from message numbers, virtual keys and lParam bits to its own events. A neutral encoding is a
v2 matter (appendix D, 3: EnB-Next accepts the translation for v1).

### 8.2 Lookups and marks

| ID | Obligation | Shim |
|---|---|---|
| C-UI-1 | The trigger file (`D3D8SHOT_TRIGGER`) is looked at every 8th frame point. Its first line is a request: `NAME` (a shot, C-CAP-4), `mark NAME`, or `gadgets ID KERNEL LOGINVT CLIENTVT PROBE [STEP]`. The client deletes the file when it has taken the request. A file that cannot be read yet, or whose line is empty, is read again later. | shim: `Frame_Present`, `Hold_Trigger` |
| C-UI-2 | `gadgets`: the client writes `gadgets_ID.txt` (written as `.tmp`, then renamed) in the format of `d3d8shot_ui.c`'s header. It lists the window, the root (task, source, manager), then one `gadget` row per gadget the input reaches, with its index, list, identity, tooltip name and text, model name, label, FRONT box and HIT box. FRONT is the box where this gadget is the first, in the input order, to take a click; HIT is every point where it would. KERNEL, LOGINVT and CLIENTVT are retail addresses: a native client ignores them and answers from its own UI tree, giving retail's names (tooltip names, `CONTAINER.MESH` model names, `FontSys` labels) so `uilookup.py` and `gadgets.txt` find the same gadgets. Hover state the probe changes is restored as the next frame would see it. | shim: `d3d8shot_ui.c:Ui_Request` (via `Ui_Manager`, `Ui_Collect`, `Ui_Front`) |
| C-UI-3 | `mark NAME`: the client logs `frame N: mark NAME`. A client that exports a mark hook MAY pass NAME to it (ours: `Stub_Log_Mark`). | shim: `Trigger_Mark` |

## 9. The event logs the harness waits on (core)

Each e2e wait reads a source, and two of those sources are the client's. The scenarios use them heavily. Counted over
`tools/harness/e2e/*.scn`: more than 600 `wait-quiet proxy` steps, ten `wait-event proxy`, many `expect-event proxy`,
and 21 `wait-event msg`.

| ID | Obligation | Shim |
|---|---|---|
| C-EVT-1 | The event log is two files with the same lines: `d3d8shot.log` (`%10lu TEXT`) and the stamps file (`D3D8SHOT_STAMPS`: `%10lu @F TEXT`, where F is the frame being drawn when the line was logged). The first column is real ms and is not compared. Every line is an event of e2e's `proxy` source, and `wait-quiet` counts every line as activity except the draws-stable lines, `frame N: gadgets`, `frame N: mark` and `frame N: trigger` (`framesched.EXCLUDED`), and opens of the client's own `stubs.log` (e2e.py `_OWN_OPEN`); for a client that logs load events (C-EVT-6 (b)), its `CreateFileA` lines too (harness: e2e's `Events`, PR #62). So the client writes only the vocabulary of appendix B.2 there, C-EVT-6's lines included; its diagnostics go to other files. Each line is flushed when written. | shim: `d3d8shot.c:Log` |
| C-EVT-2 | **Withdrawn in 1.2; replaced by C-EVT-6.** In 1.1: every probe and open of a game file as a `CreateFileA(...)` line, in retail's search order. That behaviour is C-EVT-6's binding (a). | - |
| C-EVT-3 | The draws-stable event. At each frame point the client takes a signature of the frame's 2D-layer draws: draws under a view with identity rotation and a non-zero z translation, which is the UI. The signature is the sum over those draws of FNV-1a 32 of (call kind, primitive type, primitive count, vertex count, stage-0 texture's creation serial), xor the number of such draws. A signature that is not among the last 16 seen since the last delivered input starts the count again. When the signature has been unchanged or known for FRAMES frames (and MS ms; under the virtual clock MS is 0), the client logs `frame N: draws stable F frames M ms (D draws, U flat, sig S, K known)` once. It logs `draws-stable event on (...)` once at start. | shim: `Stable_Draw`, `Stable_View`, `Stable_Present`; `Init` sets `StableMs = 0` under the virtual clock |
| C-EVT-4 | The debug message channel: with `-ENABLE_MESSAGES` the client serves its messages on the first free TCP port of 9999-10009, in the protocol described in `msglisten.py`'s header. This is the client's own feature, not the shim's. The harness gives each launch a port of its own via `D3D8SHOT_MSGPORT` and `D3D8SHOT_MSGWAIT` (`clientrun.py:137-148`, set at lines 143-144): under the shim, `detnet.c` redirects `INADDR_ANY` `bind` calls to that port (falling back to `0` on collision), publishes the actual bound port to `<D3D8SHOT_DIR>\msgport.txt`, and when `D3D8SHOT_MSGWAIT > 0` defers `listen()` until the first Present and waits up to `D3D8SHOT_MSGWAIT` real ms (outside the virtual clock) for `msglisten.py` to connect (test-server.md section 11). A native client under `-HARNESS` implements `D3D8SHOT_MSGPORT`, `D3D8SHOT_MSGWAIT`, `msgport.txt`, and the first-Present listener wait directly (`TB-3` passes both keys). Scenarios start with `wait-event msg 'Server initialized & ready to go'`. | the client (retail's `msgserv.cpp`); shim port/sync: `detnet.c:Msgport_Init`, `Msgport_Present`; native: proposed |
| C-EVT-5 | The signature values of C-EVT-3 need only be consistent within one client: a native client's signatures need not equal retail's, but its 2D layer and its texture creation serials MUST be deterministic, so the line falls on the same frame in every run. Which frame it falls on, compared with retail, is a frame-equivalence matter (appendix D, 1). | - |
| C-EVT-6 | File events. The client logs its file layer to the event log in one of two bindings, and declares which (C-DCL-1's `"file_events"`; under the shim, appendix A): (a) **probe lines**, one `CreateFileA("PATH", ACCESS, disposition D) = ok` or `= failed` line for every probe and open it makes for a game file, in retail's search order (section 9.1), PATH as retail names it (relative to the exe's folder, backslashes); or (b) **load events**, the `load:` and `write:` lines of section 9.1. The harness derives (b) from (a), so both bindings are compared on one layer, the load events (section 13.5). | shim: (a) `Hook_CreateFileA` (the program's `CreateFileA` and `CreateFileW` imports, one line format). (b) a client's lines through the proxy's `D3D8Shot_Event` export (appendix A). The derivation: `tools/harness/loadevents.py translate` |

### 9.1 Load events

```
load: NAME = ok SRC SIZE HASH
load: NAME = missing
write: TARGET = ok
write: TARGET = failed
```

Parsing: NAME ends at the first ` = `. On an `ok` line SIZE and HASH are the last two space-separated tokens and SRC is
everything between `= ok ` and them, so NAME and SRC may hold spaces. TARGET is everything between `write: ` and the
last ` = `.

| Item | Rule |
|---|---|
| A lookup | One `load:` line per request the game makes of its file layer for a named resource: every such request, repeats not merged, however the layer finds the file (retail and the transitional client walk a search list; a native VFS may use an index, and logs the same requests). Not a lookup, and no line: a hit in a cache above the file layer (the game's own asset caches), and a request that folds into an earlier lookup (Folds, below). In retail's log a lookup is a probe series, `.\NAME` first. Logged when the request resolves (found or missing), on the calling thread, so its stamp is the frame being drawn at that moment (C-EVT-1); the derivation stamps it with the frame of the walk's last probe or archive open; a folded re-open, however much later, never moves it (only another open or file request ends a fold, so a fold may come frames later, after other event-log lines). Under the loader barrier (C-BGW) a request never crosses a frame point, so the frame it starts on and the frame it resolves on are the same; a request that crosses one is a leak of that barrier and shows as a DIFF, not as a rule to mask. |
| Folds | Some requests belong to the lookup before them and get no line of its own. Only a lookup that resolved `= ok` takes them, and only while no other file request or open has happened on that thread since (names and paths match case-insensitively, after the normalisation SRC uses: `.\X` is `X` relative to the exe's folder, `/` is `\`, `..` resolved, an absolute path under a known root taken relative to it). They are defined by operation, so a native indexed VFS reproduces them: (1) a **re-open**, any open by the caller of the path the lookup just returned (the file layer's own re-opens of a found file; `ArgvClass::Load_File`'s `fopen` of the resolved path: `subtitle.txt` is five consecutive `..\data\client\ini\subtitle.txt = ok` opens after its probes, and one load line; `INIClass::Load`'s re-open of the settings file `INIClass(name)` just looked up); (2) a **re-request through a single-directory factory** whose one path is the one just returned (retail's writing factory before a save: `INIClass::Save` on `login.ini`, `player*_options.ini`, `shortcut.ini`; the `write:` line is still logged). A re-request through the game's main file factory walks the search list again in retail and is a lookup of its own, with its line, even for the same name. The one exception follows the log: a name the main factory finds in the exe's folder (`.\NAME = ok`, the first entry) is re-requested with the same single open, which the log cannot tell from a re-open, so that re-request folds (a client logs it as the derivation sees it: one line). A re-open that fails is not a re-open of the found file: it is a direct open with its own `= missing` line. Any other file request or open on the thread ends a fold, also one that logs no line (a MIX index read; the `.th6` thumbnail open after a `Get_File` that logs no line): a client that makes no such open (a native VFS) still ends the fold at that point of that operation; a new case of either kind is added by a contract change. A `= missing` lookup takes no fold but includes, as part of itself, exactly one failed open of the path its last search directory names (`..\data\client\output\NAME` in retail's form), on the same thread right after the walk with no other open between: retail's file object for a missing name is opened once more, so every missing lookup in the store ends with this third `client\output\` open (5,837 of 5,837 in 20 retail runs; never a fourth), and it gets no line (`ArgvClass::Load_File`'s `fopen` of the returned name on a miss is this open). Any later open after a missing lookup is a direct open with its own line (`INIClass::Save`'s writing-factory lookup of a new settings file: `load: ..\data\client\output\X = missing`). Under binding (a) the derivation applies these as: a new `.\NAME` probe starts a lookup; an open of the resolved path before any other open folds; after a missing walk, one failed open of the last directory's path folds. EnB-Next's step-1 builds agree with it: b8a7c2c69 differed from retail's derived events on 11 of 891 default-set frames, exactly re-requests it then folded and a `global.th6` load (not an event: below); its round 7, bd2b4dea3, under the fixed loader barrier (EnB-TestBench #61): in each of three default-set runs its 4,721 logged events equal the derivation of its own probe lines and of both stored retail runs on all 891 frames (`loadevents.py compare`, SRC too within the client), every layer SAME against the frozen transitional baseline, its file opens identical. |
| Retail's search order | Measured in every stored run (step 0, below): `.\`, then under `..\data\`: `client\art\`, `client\avatar\`, `client\Font\`, `client\htmldocs\`, `client\ini\`, `client\movie\`, `client\sound\`, `client\sound\talktree\eng\`, `common\`, `common\heightfields\`, `client\`, then `client\output\` three times; the archives are opened after the first fourteen probes fail, and the third `client\output\` probe comes only when no archive holds the name. Binding (a) logs these probes; binding (b) is free in how it finds a file (appendix D, 6). |
| A direct open | An open the game makes by path, or through a single-directory factory or a factory given a full path, that is not a walk of the main factory's search list: `tutorial.dat`, the heightfields' `..\data\common\heightfields\X_256.pgm` and `..\data\client\output\X_256.pld`, files named on the command line, `ArgvClass`'s fallback `fopen(fname)` after a missing lookup, the options writer's existence check after a lookup of X found nothing (an open of `..\data\client\output\X` before it writes X), and the Creator's `Avatar<N>.dat`. It is a load of its own, NAME the path exactly as retail opens it, unless it folds: an open of the path the thread's last lookup just resolved `= ok`, on the same thread, before any other file request or open (Folds, above). A direct open starts no fold: two consecutive direct opens of `tutorial.dat` are two lines. An `= ok` open where a missing walk's absorbed open would come (its last directory's path after the walk, found) is not absorbed: the walk closes `= missing` and the open is a direct load of its own (the derivation reports it, `!ok-after-walk`). |
| NAME | The string the game passed to the file layer, in retail's form: backslashes, case kept, relative parts kept (`..\AMTEAR00.w3d`, `#plt17a!0.w3d`, `AMDEFAULTSKEL.ABANIM00-46`). Compared case-insensitively. The Character and Starship Creator's files, which retail opens by an absolute host path (`<Common AppData>\Westwood Studios\Earth and Beyond\Character and Starship Creator\Avatar<N>.dat`), are named `creator:Avatar<N>.dat` (the folder's root tag and the path relative to it), in the derivation and natively alike, so no absolute host path reaches a compared NAME. The one exception is a direct open of a file named on the command line, whose NAME is the path as given and may be an absolute host path (section 13.5). |
| SRC | Where the content came from, as a root tag and a path, normalised (`art\..\X` is `X`), backslashes; a path given absolute takes the tag of the known root it lies under (compared case-insensitively), so SRC does not depend on how the caller spelled the path: `exe:PATH` (the exe's folder); `data:PATH` (the data root, retail's `..\data` from the exe's folder); `mix:PATH` (an archive entry, PATH the archive relative to the data root, as `mix:client\mixfiles\X.mix`; the entry is NAME's last component, looked up case-insensitively); `creator:NAME` (the Character and Starship Creator's folder, NAME relative to it); `abs:PATH` only as a fallback, for content outside every known root. SRC is compared only within one client (section 13.5): another client may serve a name from another place. SRC, NAME and a write's TARGET never hold a per-user host path: a file a client keeps under `ENB_USER_ROOT` (or the `D3D8SHOT_DIR\user\` fallback, C-PRC-8) or reads from `ENB_CREATOR_DIR` takes retail's logical form (root tag and path in SRC and TARGET, retail's NAME as the NAME row and Writable roots say), and the per-user roots are not known roots for this rule. Per-user host paths appear only in probe lines, which are not compared for a client that logs load events (O-EVT-3). |
| SIZE, HASH | SIZE is the content's length in bytes, decimal. HASH is FNV-1a 64 (offset basis 0xcbf29ce484222325, prime 0x100000001b3) of the whole content as delivered to the game, 16 lowercase hex digits. Both are computed from bytes the client already holds, or by a path that adds no probe or open line to the event log: never by opening the file again through the program's file imports. The derivation of binding (a) computes them offline from the game data. |
| Writable roots | `data:client\output\...` and `creator:`. The run writes these files, so what a load reads there is the run's. A load from a writable root is compared by (NAME, ok or missing) only between clients and between bindings (a) and (b). SIZE and HASH are compared only between two runs of one client under binding (b). Under binding (a) the derivation writes `? ?` for them (proposed: `loadevents.py` hashes the game data's copy today) and they are not compared. So no check compares `?` with `?` and passes vacuously, and no SIZE or HASH that a run wrote differs falsely from a copy it did not read. Their content is the output-files diff's (test plan C4). Any client logs retail's root tags in SRC and TARGET, and retail's form in NAME (a root tag only for `creator:Avatar<N>.dat`, as the NAME row says; never a per-user host path), for what it keeps under `ENB_USER_ROOT` (or the `D3D8SHOT_DIR\user\` fallback) or reads from `ENB_CREATOR_DIR` (C-PRC-8), whatever its own layout there: `exe:enb_client.log`, `exe:chat.log`, `data:client\output\...`, `creator:Avatar<N>.dat`, so that this rule and O-EVT-1 recognise them. |
| A write | `write: TARGET = ok` or `= failed`: one line per logical request to open a file for writing or to save it, logged at the request (not when the bytes reach the disk), on the calling thread. TARGET is the file in retail's form with its root tag: `exe:enb_client.log`, `data:client\output\login.ini`, `creator:Avatar4.dat`. The derivation of binding (a) writes one per open with `W` or `RW` access. |
| Not events | Every open of a `client\mixfiles\*.th6` file (the texture-header caches: `global.th6` twice at frame 1 with no lookup before it, and the others), an archive's index read, and an archive opened outside a lookup (a mount). None is a load line; each ends a pending fold (Folds, above). The derivation leaves them out and counts them (an archive open outside a lookup under binding (a) is reported, `!archive-outside-lookup`); a client under binding (b) does not log them. |

**Step 0: the evidence.** `loadevents.py` derived these events from the 91 runs of the baseline store
(determinism-census.md, "Load events from retail's probes (step 0)"; PR #59). Every one of 2,682,024 `CreateFileA`
lines was classified, none unexplained. Replacing the probe lines by the load lines left `wait-quiet`'s active frames
unchanged in 91 of 91 runs. Every retail and transitional pair was equal on the load events, SRC included, and the
transitional default set equalled retail's. A native client logging (b) need not reproduce one probe.

**The scenarios' file patterns.** Under 1.1 nine scenario steps matched failed probes, two of them
(`AMDEFAULTSKEL\.ABANIM00-46`) with no `= ok` open at all, so the probe lines had to stay part of the contract. Step
0 rewrote every file pattern of `tools/harness/e2e/*.scn` (33 patterns in 95 steps, those nine included) onto
`load:` and `write:` lines, each matching at exactly the frames the old one matched in every stored run (that census
section, its table e; the two `ABANIM00-46` steps match its `= missing` load line). The scenarios were moved to
those patterns, and e2e derives load lines as the probe lines come, in PRs #62 and #65 (appendix C, 5).

## 10. Captures

### 10.1 Shots (core; pixels compared under pixels)

| ID | Obligation | Shim |
|---|---|---|
| C-CAP-1 | A shot is the frame's colour buffer at the frame point (the present, or the native present-equivalent), read from the client's own buffer and never from the screen. It is the frame **before any display-calibration pass** (gamma, brightness), and under the contract that pass is neutral. It **excludes native overlays** (web panels and any other surface composited outside the game's frame). The stored 8-bit values are written as the buffer holds them, with **no colour-space conversion**, also when the swapchain or target is sRGB. It is written as a 24-bit BMP (`BI_RGB`, bottom-up rows padded to 4 bytes, BGR) at the buffer's size. 32-bit formats drop alpha; 16-bit formats are widened by bit replication. The harness converts shots to PNG (`bmp2png`, in e2e's session close and `clientrun.convert_shots`). | shim: `Save_Back_Buffer` reads the D3D8 back buffer before Present, with no conversion. Whether retail draws anything (a gamma ramp, BrowserEngine's panels) outside the back buffer was not checked |
| C-CAP-2 | Fixed frames: for each frame F in `D3D8SHOT_FRAMES`, with the draw log and the clock on, the client writes `shot_frame_FFFFF.bmp` and its draw log `shot_frame_FFFFF.json` (F zero-padded to 5 digits). Without them it writes `frame_FFFFF.bmp`. | shim: `Frame_Present` (`Listed`, `Wanted`) |
| C-CAP-3 | A queued shot `s F NAME` captures frame F as `shot_NAME_FFFFF.bmp`, with `.json` when the draw log is on. The draw log is started at frame point F - 1. While another frame's draw log is pending, the entry waits in the queue and is logged `LATE` when it is taken. | shim: `Schedule_Present` |
| C-CAP-4 | A trigger shot (`NAME` on the trigger file, cut at the first character outside `[A-Za-z0-9_-]`, `shot` when empty): with the draw log on, frame N + 1 is logged and shot, and the file is deleted at that frame point. Without the draw log, frame N is shot at once. | shim: `Frame_Present` |
| C-CAP-5 | At most `D3D8SHOT_MAX` shots are written (200 by default). | shim: `Listed`, `Wanted` |
| C-CAP-6 | A composed capture (the frame with calibration and overlays, as a player would see it) is a later, optional capture with its own file names. It is in no v1 profile. | proposed (v1.x) |

### 10.2 The draw log (draw)

| ID | Obligation | Shim |
|---|---|---|
| C-DRW-1 | Device form, shim only (and, until 1.15, the log-only proxy's, C-DRW-4). `shot_NAME_FFFFF.json` with `"format": "d3d8shot-drawlog 2"` (appendix B.5; format 1, without the exact bits, is still read): the D3D8 draw calls of the shot's frame with textures by content hash, views, projections, world matrices, 34 render states, 13 stage states for stages 0-1, and texture matrices. `baseline.py:drawlog_exact_diff` compares it. | shim: `Log_Draw`, `Write_Draw_Log`, `Hash_Texture`, `Log_Tex_Matrices`, `Tex_Life` |
| C-DRW-2 | Semantic form, both bindings: `sem_NAME_FFFFF.json` with `"format": "enb-semdraw 1"`, defined in section 13.3 so that it can be derived from the device form and also emitted natively above SDL_GPU. The file format in full is `tools/harness/semdraw.md`. | derivation and comparison: TestBench #137 (`semdraw.py`, merged). Native logs: EnB-Next's transitional clients of both widths write them (read here since 2026-12-29) |
| C-DRW-3 | Floats are logged exactly: every float in the semantic form is its IEEE-754 binary32 bits as 8 hex digits, with a decimal MAY alongside. The device form writes the bits beside its `%.7g` decimals from format 2 on (O-DRW-3). | device form: built (PR #18); semantic form: TestBench #137 (merged) |
| C-DRW-4 | **Withdrawn in 1.15: EnB-Next has no client left that draws through Direct3D 8.** Its text until then: **The log-only proxy (1.9; proposed, to build).** A second DLL named `d3d8.dll`, built from the d3d8 proxy's source, that the harness may place beside a native `-HARNESS` build. It is the only proxy that may run in one process with `-HARNESS` for a result that counts. It passes every Direct3D call on and writes the device draw log (C-DRW-1's form), under names of its own, into `D3D8LOG_DIR`; without that variable it does nothing. It has no clock, network, input, hold, safety or import hooks and none of the `D3D8Shot_*` exports. Under `-HARNESS` the client calls its export `void __cdecl D3D8Log_Frame(int frame, const char *name)`, when present, on the render thread before the first draw of each frame that is to be logged: the frames of its native semantic log or, without such a log, of its shots. `frame` is C-FRM-1's number. The DLL's own number is the Presents it has seen plus 1; if the two disagree it writes an error and no log. Every shot of the run must have its log: a shot without one, also when it is missing in both runs, reads NOT COMPARABLE. It tags no skinned draws, so no order is excepted in its logs. **Its verdicts count only after** (1) one native build run with and without it is equal in every layer, and (2) its logs of P3b's scenes have been compared with P3b's stored draw logs (once test plan 7.2's P3b reference is stored) and every difference attributed. | a DLL of its own beside the shim: proposed, to build. The client's call: proposed (native) |

### 10.3 The audio log (audio)

| ID | Obligation | Shim |
|---|---|---|
| C-AUD-1 | JSON lines go to `MSS32LOG_FILE`. Line 0 is the header (`ev` `log`). Keys come in a fixed order: `i`, `t`, `tick`, `f`, `ev`, then the event's fields. `t` and `tick` are never compared: they are real time in a native client's log. `f` is the frame being drawn and is present on every line. | shim: `mss32log.c:Line_Start`, `Header` |
| C-AUD-2 | Handles are ids by kind in creation order (`d` driver, `p` 3D provider, `f` filter, `l` listener, `s` 2D sample, `t` 3D sample, `m` stream, `u` unseen). Sounds are named by content: a memory sample as `hash:size` (FNV-1a 64 of the loaded bytes; a 3D sample's size is its RIFF length), a stream by its file name. Events that start, stop or change a sound carry `snd`. The events and their fields are listed in `tools/harness/README.md`, "Audio log". | shim: `Kv_New`, `Kv_H`, `Kv_Content`, `Kv_Snd` |
| C-AUD-3 | Only the game's own audio calls are logged, not the middleware's internal ones. | shim: `From_Exe`, `Want` |
| C-AUD-4 | The harness cuts the log per scenario by `f` against the result's `frame_end` and `frame_input` (`baseline.py:audio_slices`). It compares the **items**, `open`, `start`, `stop`, `end`, `pause`, `resume` and `close`, exactly, each with handle kind, sound, the loop count at a start, and frame (`audio_exact_items`, `audio_exact_diff`). It also compares the **values** the game sets and reads, with their frames: the position and length an item reports (`pos_ms` and `len_ms`, or a 3D sample's `pos` and `len`); the integer settings `volume`, `pan`, `rate`, `loop`, `loop_block`, `seek` and `seek_ms`, each as its changes per handle and sound (a value repeated on the same handle for the same sound is not a new value); and the 3D floats (`position`, `orientation`, `velocity`, `distances`, `cone`, and `effects`, the 3D sample's effects (reverb) level) by a digest per frame. Values are deterministic under the virtual clock (C-CLK, C-AUD-5). A stored summary that keeps no values (schema 1) gives NOTHING COMPARED for them, never SAME (C-DCL-4): the scenario reads `SAME (audio values NOTHING COMPARED)`. | the harness: items and values built (`baseline.py`: the store's audio summary schema 2, `audio_values_diff`, in `verify --exact` and `compare-runs`; PR #81, issue #77) |
| C-AUD-5 | The playback state game code reads (position, length, loops left) is a function of the virtual clock, the sound's length, its rate and its loop count, never of the device. **The model is normative (1.9):** the positions in a log are those of the model written below the table, which is the proxy's, and not what a sound library answers. A native client computes them by it, on any backend. The remaining loops follow the same model, but they are answers to the game code: no log line holds them, so only a unit check or the game's behaviour can test them. Lengths, formats, native rates and which sounds are refused are facts of the sound as Miles 6.1a answers them, not of the model, except as O-AUD-3 lists. | shim: `Pos_Read`, `Virt_Progress`, `Virt_Transition` under `D3D8SHOT_CLOCK=virtual*` (sample and stream ms position, 3D sample offset and length, loop count) |
| C-AUD-6 | No playback status or end-of-sound that game code observes comes from real time. A client meets this in one of two ways: (a) it asks for none (it calls no status query, registers no end-of-sound callback and reads no other real-time playback state), and its game code derives the end of a sound from the virtual clock and the sound's length; or (b) what it asks for is computed from the virtual clock and delivered at frame points. **A client on another library than Miles** meets it by (a) or steps the library's mixer from the virtual clock at frame points only, and shows by a static or unit check of its own that no playback state of the library reaches game code: TestBench's check sees Miles only. | (a), as far as measured: the import tables of retail, client-exact and EnB-Next's transitional client hold no Miles status function and no `AIL_register_*`. TestBench #139 (merged) has the static check `milesimports.py` and a run-time guard in the proxy, which fails a run that calls one. With #144 merged (`AIL_background` answered, C-AUD-8), `milesimports.py` reads PASS for all three (2026-12-23: retail 249f8524, client-exact 6eba65b1, transitional e01f512a). **Limits:** the guard sees calls from the main exe only; neither sees a read of Miles' own structures. To build: the check over the DLLs a build brings beside its exe (`clientrun.exe_dlls`). The proxy still forwards those functions unchanged |
| C-AUD-7 | **Native audio log (1.9).** A native client MAY write the log itself, to `MSS32LOG_FILE`, only under `-HARNESS`, at the interface through which its game code reaches the sound library, and then declares `audio`. It declares `audio` only in a run in which it writes the log, with the virtual clock on (EnB-Next's client also needs `ENB_DECLARE_AUDIO=1`); otherwise the layer reads NOT DECLARED (C-DCL-4). The log meets C-AUD-1 to C-AUD-6 and C-AUD-8. **Text form**, because the 3D floats are compared as printed: the events' keys and their order are `mss32log.c`'s; a float is C's `%.9g` as VC6 prints it: an exact half is rounded away from zero (today's C libraries round it to even), and an exponent has at least three digits (`1e-005`); a non-finite float is the string `"nan"`, `"inf"` or `"-inf"`, and a negative zero is `0` (below). The header has `mss32log.c`'s keys `version`, `real`, `exe`, `frames`, `missing`; `real` names the sound library (`Mss32.dll` or `mss32r.dll` for Miles). **Not compared**, may be absent and may differ: `startup`, `shutdown`, `preference`, every `driver_*` and `provider_*` line and its id, `speaker_type`, filter lines. None of them is an item or a value of C-AUD-4, so the harness compares them for no client. Listener, sample and stream ids follow C-AUD-2; the listener's and the 3D samples' ids are part of the compared 3D lines. | native; met in evidence by EnB-Next's M3 build (below). The harness accepts the declaration today (`baseline.py:CONTRACT_PROFILES`). To build: a declared `audio` whose log holds no audio event reads NOTHING COMPARED; today two such runs read SAME with 0 items |
| C-AUD-8 | **The mixer's busy state (1.9; measured on 2026-12-23, section 15).** For a client whose sound library can be asked whether its background service is running (`AIL_background`): under the virtual clock the answer is no (0); on the real clock the library answers. A client whose library has no such question has nothing to do. | shim: TestBench #144, merged (the call is still made and its non-zero answers counted). Measured: retail and the held transitional build, each twice on the default set with the answer fixed at 0: every run equals its stored reference and its run with Miles' own answer (26/26); Miles said busy in 2 to 4 of 228 calls per run. Native: EnB-Next's M3 answers no at its seam |

**The position model (C-AUD-5).** Its executable form is `mss32log.c`'s state machine: `Reset_Virt`, `Virt_Set_Meta`,
`Virt_Sample_Meta`, `Virt_3D_Meta`, `Virt_Start`, `Virt_Resume`, `Virt_Setter`, `Virt_Transition`, `Virt_Progress` and
`Pos_Read` (which events log a position). EnB-Next measured real Miles 6.1a against it (its `docs/engineering/phase-5-miles-semantics.md`, "Where TestBench's proxy
differs"):

| Case | The model (normative) | Real Miles, as EnB-Next measured it |
|---|---|---|
| Position | elapsed virtual ms, truncated | steps of 8 ms, a few ms ahead |
| 3D offset | smooth, rounded down to an even byte | steps of 16,384 bytes |
| Byte rate of a 3D sample without a readable header | twice its native rate | not measured |
| A byte seek on a 2D sample whose byte rate is unknown (an MP3) | the position before the last start or seek, counted on from now | not measured |
| Rate changed while playing | elapsed time is scaled, the length stays | PCM: the millisecond scale itself changes |
| Rate 0 | counts as normal speed | stands still |
| At the end | 0 loops remain (not logged) | 1 |
| A start | returns to 0 | a stream keeps its sought position |
| A seek past the end | clamped to the length | not clamped |
| A tagged MP3's start; an MP3 loop's length | 0; the reported length | 131 ms; the decoded length |

A client that logged real Miles' values would therefore read DIFF. According to EnB-Next no game decision reads these
values: they reach the log, not play.

**What the audio log cannot see.** It is written where the game asks for a sound. What the sound library then does is not
in it: silence, a wrong decode, a wrong pitch, volume, pan or 3D effect all read SAME. While Miles plays, the library is
retail's own. Once a client plays through another one, only that client's own tests and listening cover this (test plan
AU-05).

**Why a negative zero is written `0`.** `mss32log.c` is built with VC6, whose `printf` writes -0.0 as `0` (a VC6 build of
the logger over a stub library reproduces it). So every stored reference has lost that sign, and a log that kept it
would differ from them in the listener's orientation. The sign of a zero in a 3D float is therefore not observable in
this layer, for any client. The value a client passes to its sound library keeps its sign.

**Why the busy state is answered no.** `AIL_background` returns a process-wide counter that, read from Miles'
disassembly, is non-zero while its service thread runs. WWAudio's delayed-release thread skips a pass while it is
non-zero (`wwaudio/Threads.cpp:220`), and a pass frees sound objects, which can release attached render objects (section
7, "Why it is not harmless by default"). So the frame of a release can depend on real time, which C-CLK-19 forbids.

**Evidence for C-AUD-7 (EnB-Next's M3).**

- Build m3c-ceac8038f, native, its own log: `verify --exact` against `next-transitional-6de744a8` reads 26/26 in each of
  three runs, audio declared, `draw` NOT DECLARED.
- An earlier build of the same step (m3-d47507891), with TestBench's passive proxy (#147) logging the real Miles calls
  in the same run: three local runs by TestBench's coordinator on 2026-12-22, recorded in
  test-status.md (#147, since merged, says that no client was run for it). Compared in order: login 204 of 205 lined-up events equal,
  `world_entry` with `play1` 93,668 of 96,971, `sp_combat` 57,935 of 61,534. In each run one event differs,
  `driver_open`'s `api`; the rest (0, 3,302 and 3,598) differ only by -0 against 0. The passive log has no frames, and the
  values of positions and lengths were not compared, because Miles' own are not the model's. Events only one log has:
  the kinds C-AUD-7 lists and, in `sp_combat`, some of the observer's last lines.

### 10.4 The state log (state)

The state log records, per frame, what the player sees of the game: the task and view, the ship as drawn, the target,
the open windows, the focus, the cursor and the sounds started. Under the shim it is written for retail and
client-exact by the retail state hook (C-STA-3), and for a client the shim binds through the `D3D8Shot_State` export
(C-STA-4), both through the export's one write path; `tools/harness/statelog.py` checks and compares it.

| ID | Obligation | Shim |
|---|---|---|
| C-STA-1 | `state.jsonl` gets one JSON object a frame, for the frames C-STA-2 names: `{"f": N, "ms": virtual ms, "task": ..., "view": ..., "ship": ..., "target": ..., "ui": {"windows": [...], "focus": ..., "cursor": [x, y]}, "audio": ...}`, optionally with `"rng": {...}`: exactly the keys of the fields table below, `rng` the only optional one. Floats are hex bits (C-DRW-3). | shim: the export's write path (`d3d8shot.c:D3D8Shot_State`, `State_Vel`) and the retail hook (`d3d8shot_state.c:Sh_Present`); `rng` is not written by the hook |
| C-STA-2 | It is sampled at frame point N, before input for N + 1 is delivered: the state that frame N drew. `ms` is the virtual ms the game reads during frame N: the clock as it stands after frame point N - 1's clock step (C-CLK-9, C-FRM-3 (a)), before any main-thread sleep or wait of frame N adds to it (C-CLK-10, C-CLK-11); for frame 1, the clock at activation. The retail hook (C-STA-3), the shim's export (C-STA-4) and a native client stamp this same value. The frames written are those of `ENB_STATE_LOG=A-B` and the frames listed for shots ahead of time (`D3D8SHOT_FRAMES`, and e2e's frame-scheduled shots, `s F NAME` in the queue, C-CAP-3). A trigger shot (C-CAP-4), which is decided inside the frame point, gets a state line only when its frame is in the range. | shim: `State_Frame_Point`, `State_Wanted`, `State_Shot`; `ms` from `detclock.c:Detclock_Step_Ms` |
| C-STA-3 | The retail source is a proxy hook that reads retail's objects, and client-exact's, at each Present's entry, before the frame point begins (where the transitional client makes its own call), and writes its line through C-STA-4's path, so `f`, `ms`, the frames written, `ship.vel` and `audio` are the export's. It only reads: no game function is called, and nothing in the program is written. A read that faults is noted in `state_diag.txt` (which makes a comparison NOT COMPARABLE, O-STA-5), and what it was reading is written as far as it got: a scalar field null, `ui.windows` the windows read before the fault (a partial list), `focus` null. It reads by addresses taken from client-exact's map and checked in the exe: client-exact's code and vtables sit at retail's addresses, so the map gives retail's code and vtable addresses, but its `.data` and `.bss` do not yet (EnB#703), so the hook's statics are translated into the exe by matching the relocations that reference them; every member offset is checked in the exe's code first, and any failure leaves the hook off. A program that calls `D3D8Shot_State` itself turns the hook off at its first call. | shim: `d3d8shot_state.c` (PR #73), on when `D3D8SHOT_STATEHOOK` names the file `tools/harness/statehook.py derive` writes for the exe (`detswitches.apply` sets it under the virtual clock; in a live run that asks for a state log, `clientrun.live_state_hook`, TestBench #96, C-STA-5) and the run asks for state frames (`ENB_STATE_LOG`, `D3D8SHOT_FRAMES` or `D3D8SHOT_QUEUE`) |
| C-STA-4 | Transport under the shim, so that a client the shim binds (EnB-Next's transitional client) writes the state log before its arithmetic first moves from retail's (test plan G5 (b)). The d3d8 proxy exports `void __cdecl D3D8Shot_State(const char *json)`. The client calls it once a frame, after the frame's game update and before its present, with one JSON object holding C-STA-1's fields other than `f` and `ms`. The proxy writes it as one line of `state.jsonl` in the run folder, with `f` (the frame being drawn, C-FRM-1) and `ms` (C-STA-2's value, which the shim records at frame point N - 1's clock step, not the clock at the call) put first, and `ship.vel` and `audio` replaced by its own (the fields table below): a client's values there are ignored. It does so only for C-STA-2's frames; any other call returns at once, without parsing. A second call in a frame is refused and the first line stands. It never writes the event log, whose every line `wait-quiet` counts as activity (C-EVT-1). Looked up as `D3D8Shot_Event` is (appendix A). | shim: `D3D8Shot_State` (PR #64; `ship.vel` PR #75; `audio` in 1.3); its refusals and notes go to `state_diag.txt` |
| C-STA-5 | Live runs (optional; the shim's harness mode, in no deterministic gate). Without the clock layer (`D3D8SHOT_CLOCK` unset, as in `e2e.py --live`) a writer MAY write the state log on the real clock: `ms` is the real ms since activation as the client's raw millisecond tick reads them (`timeGetTime`), taken at each frame point for the next frame, so frame 1's is 0, and `ship.vel` follows from it by its row's rule. With `ENB_STATE_LOG` set it also writes `state_clock.json` beside `state.jsonl`, once, at activation: `{"timeGetTime":N,"wall":"YYYY-MM-DD HH:MM:SS.mmm"}`, both clocks at that moment, `wall` the local time. The lines keep C-STA-1's form. With the clock layer on, none of this applies: no side file, and `ms` is C-STA-2's. It is not a client obligation, and no gate compares a live run's state log exactly. `statelog.py check --live` checks it: `ms` never decreases, frame 1's is 0, and the side file is there and well formed. | shim: `d3d8shot.c:State_Real_Ms`, `State_Clock_File`, for the export and the retail hook alike (TestBench #93; the hook in live runs, #96) |

**The fields (C-STA-1).** Under the shim the retail hook reads each from retail's objects as written below; a
client that writes its own lines gives the same meaning from its own objects. Every writer meets each row, including
a writer that does not go through the shim's proxy (a native client): it computes `ship.vel` by its row's rule and
counts `audio` by its row's rule itself.

| Field | Meaning |
|---|---|
| `f`, `ms` | The frame and the virtual ms of C-STA-2, first in the object, in that order. |
| `task` | `"login"` while the kernel's current task is the login task, `"client"` while it is the game's client task, else `"none"`. |
| `view` | Which of these views is current: in the login task `"CharacterViewClass"` (its character view); in the client task the client's current view, one of `"MainViewClass"`, `"MenuViewClass"`, `"StarbaseViewClass"`, `"Movie3DViewClass"`, `"ScriptedMovieViewClass"` or `"LoadingViewClass"`. These names are fixed, not derived: the class-name rule below does not apply to `view`. Any other view, no view, no task, or a writer that cannot tell: `"none"`. |
| `ship` | The player's ship as drawn: `{"pos": [x, y, z], "rot": [9 floats, row-major], "vel": [x, y, z]}`, `pos` and `rot` from its render object's transform (`rot` the 3x3, `pos` the translation column). **null** outside the main view (any task but the client task, or another view current, or none); during a sector handoff (the client initialising a sector); whenever the loading view is drawn, which is decided as drawn, not as simulated: while the loading view is loading, retail's `SpaceClientClass::Render` draws only it, so the null stretch starts at the first loading-screen frame (checked against frame shots); and while the avatar or its render object does not exist. |
| `ship.vel` | Per axis, (pos − the pos of the previous line written) / Δms, in units per virtual ms. Δms is the integer difference of this line's `ms` and that line's, converted once to binary32 (exact, below 2^24). The difference of the positions is the IEEE-754 binary32 difference of the two binary32 values, and the result is the correctly rounded binary32 quotient of it and Δms (round to nearest even). The result is `00000000` on the first line written; on the first line after a line whose ship was null, absent or malformed; when `ms` did not move, went backwards or moved by 2^24 or more; when either position is not finite; when the result is not finite; and for a component of magnitude below 2^-126, or −0 (a subnormal is not reproduced bit for bit everywhere: a native client may flush it, FTZ / DAZ). The shim computes the difference and the quotient at 53-bit precision and rounds each once to binary32, which gives the correctly rounded results (at 24-bit precision the x87 would round a quotient at the subnormal boundary twice). **Only written lines count**: a sparse capture (`D3D8SHOT_FRAMES` alone, or a range that starts after frame 1) gets 0 on its first ship line and, after a gap, the average over the gap. Under the shim the proxy computes it (`D3D8Shot_State`, `State_Vel`) for every writer, the retail hook and a client the shim binds alike: such a client sends three hex floats there, whose value is ignored (the hook sends zeros). A ship that is not exactly null or an object whose `pos` and `vel` are three hex floats each is malformed: it keeps the `vel` it was passed, is noted in `state_diag.txt`, and the next ship starts afresh. A writer that does not go through the proxy computes `vel` itself by this rule. Retail logs written before PR #75, whose hook tracked every Present, differ from it on `vel` wherever the capture was sparse. **Logs written through the proxy before TestBench #148** can be one bit off in a component: VC6 dropped the rounding of the difference (8 of 36,416 moving components in the P3b `sp_*` logs). The rule is unchanged, and a native writer that follows it is right. Affected: a comparison of such a log with a natively written one, or with one from a proxy that has #148. Two logs from the old proxy carry the same error and still compare equal. `statelog.py vel` (#148, merged) recomputes the field from a log's own positions. |
| `target` | The game object id of the main view's current target (`MainViewClass::Get_Target_Object`); null without one, or without a client task. |
| `ui.windows` | The current view's active interface objects, in its list order (`ViewClass::Process`'s), each by its class name (below). |
| `ui.focus` | The gadget with the keyboard focus (`TextGadgetClass::_ActiveUI`), else the gadget holding the left button (`LeftStuckOn`): its tooltip name, or its class name (below) when it has none or an empty one; null without either. |
| Class names | In `ui.windows` and `ui.focus`: a class is named as its compiler-decorated name gives it, outermost scope first, joined by `::` (`Outer::Name`). A class whose decorated name is not that simple form (a template, an anonymous namespace), and an object whose class the writer cannot tell, are the name `"?"`. null keeps its own meaning, none (no focus); it is never a name in `ui.windows`. Under the shim the hook names a class by its vtable, from client-exact's map (C-STA-3), so a template's vtable, which it does not name, gives `"?"`. |
| `ui.cursor` | `[x, y]`: the virtual cursor in client pixels (C-INP-5; `[0, 0]` before the first mouse message). A shim run without the virtual input (`D3D8SHOT_INPUT` unset, which no `--det` run is) gets the host's real cursor in the client pixels of the device's top-level window, `[0, 0]` when it cannot be read: host state, which C-INP-1 forbids, so such a run's `cursor` is not deterministic. |
| `audio` | The number of the game's own audio item calls (C-AUD-3: `open`, `start`, `stop`, `end`, `pause`, `resume` and `close`, the items C-AUD-4 compares) whose frame is this line's `f`: each item is attributed to the frame being drawn when its call is made (C-AUD-1's `f`), so the count holds the calls made between the previous frame's frame point (its Present) and this frame's. It counts those calls whether or not the audio log is written, and it is compared exactly (O-STA-1). **Under the shim the proxy writes it for every writer**, as it writes `ship.vel`: mss32log reports each item with its frame (`D3d8shot_Audio_Item`, appendix A), also with no `MSS32LOG_FILE`; `D3D8Shot_State` replaces the value of the line's `audio` member with that frame's count, so an export client's own value is ignored (the hook sends 0), and a line without the member is written without it and noted. e2e loads mss32log in every virtual-clock run in an instance; a line written while no reporter is loaded is noted `no audio reporter` in `state_diag.txt`. The count is taken when the frame's line is written, so an item another thread reports for that frame afterwards is missing from it: the proxy notes it in `state_diag.txt`. Both notes make a comparison NOT COMPARABLE (O-STA-5). A writer that does not go through the proxy counts the calls itself, attributing each to the frame being drawn when it is made, and notes an item it attributes to a frame whose line is already written, with the same effect. |
| `rng` | Optional: `{SOURCE: count, ...}`, the number of values each random source gave during the frame, SOURCE named by retail's generator (`RandomClass`, `Vector3Randomizer::Randomizer`) so that the names agree between clients. The retail hook does not write it. |

### 10.5 Diagnostics (in no profile)

These are shim-only or optional, and no comparison relies on them:

- the draw trace (`D3D8SHOT_DRAWTRACE`; `Trace_Draw` documents the format, `drawtrace.py` reads it);
- the LOD trace (`D3D8SHOT_LODTRACE`);
- the census (`detclock.json`, `detclock_calls.txt` with `D3D8SHOT_CLOCK_TRACE`);
- the texture log (`D3D8SHOT_TEXLOG`);
- the draw dump (`D3D8SHOT_DUMP`);
- the draws-stable trace (`D3D8SHOT_STABLE_TRACE`).

The camera channel (`D3D8SHOT_CAMERAMAP`; the block's layout is `tools/harness/camchan.py`'s, its text
`frame N view K of M: 16 floats` lines, published every 2nd frame point before the hold) serves e2e's pilot steps
(`walk-to`, `face`, `pose`): live, or by frame in lock-step (`framepilot.py`). No file is written at a frame point
(a file rewritten every other frame was scanned by the host's on-access scanner each time); e2e writes `camera.txt`,
the last publication, when the session closes.

| ID | Obligation | Shim |
|---|---|---|
| C-CAP-7 | The camera channel is optional and in no profile. A native client that runs pilot scenarios MUST publish the same block under `D3D8SHOT_CAMERAMAP` (1.8 said so without an ID). For a client that does not, a pilot scenario is NOT RUN: it is named in the report, never counted as a pass, and never replaced by another client's result. | built. The harness's NOT RUN: to build. Native: EnB-Next's M3 builds before m3c-ceac8038f published none, and the scenarios that walk could not run on them; m3c runs `sb_talk`, `sp_flight`, `sp_warp` and `sp_dock` |

### 10.6 The movie log (in no profile; proposed)

Test plan C16, MV-01 and MV-02. The log records which movie frame the player sees at which client frame.

| ID | Obligation | Shim |
|---|---|---|
| C-MOV-1 | Native form. Under `-HARNESS` the client writes `movie.jsonl` in the run folder, created when it first opens a movie: one JSON object a line. The first is the header, `{"i":0,"ev":"log","name":"native","version":1}`, without `f`. Each later line has `i` (counting from 1), `f` (the frame being drawn, C-FRM-1), `ev` and the event's fields. `open`: `file` (base name, lower case), `ok` and, when it opened, `w`, `h`, `frames`, `rate`, `rate_div`. `frame`: `n` (the movie's frame, from 1), `hash`. `volume`: `v`. `close`: `n`, the last frame presented, 0 if none; a movie that did not open gets an `open` with `ok` 0 and no `close`. A run without the file tried to open no movie. | another form, C-MOV-3 (its header's `name` is `binkw32log`, with `exports` and `missing`) |
| C-MOV-2 | A `frame` line is written at a present whose movie frame number or picture is another than at the last present. A frame decoded and never presented gets no line. `hash` is FNV-1a 64 of the visible picture in RGB565, little endian, rows top-down, no padding: `rgb565` of `bikref.py`'s manifest. | - |
| C-MOV-3 | Shim form: `binkw32log.c` (`e2e.py` / `detrun.py --movie`, off by default) forwards every export of the game's `binkw32.dll` and logs the calls (`open`, `wait`, `do_frame`, `next_frame`, `copy` with its hash, `close` and others); its head comment has the schema. | built: TestBench #141 (merged); no retail run yet |

## 11. Network (network)

| ID | Obligation | Shim |
|---|---|---|
| C-NET-1 | The server's address and ports come from harness configuration (`DETNET_SERVER`, `DETNET_AUTH_PORT`, `DETNET_GLOBAL_PORT`, `DETNET_MASTER_PORT`), never from host state. Nothing is written to the host for them. | shim: `detnet.c:Dn_CreateFileA` serves retail's two configuration files from memory with the keys replaced (`Dn_Rewrite`, `Dn_Fill_Values`; appendix A) |
| C-NET-4 | The gate. The client keeps one TCP connection to `SERVER:DETNET_CONTROL_PORT` (`TCP_NODELAY`). Before it observes network input at virtual ms T (a receive, a readiness poll, or a pending-byte query), and only when T differs from the last sync's T, it sends `sync T N\n`, where N is every byte it has sent to the server on all its sockets since start. It reads one line back: `t=T out=tPORT:BYTES,...,uPORT:BYTES in=R`. It then holds that observation until, for each of its server sockets, bytes received plus bytes pending reach BYTES for the socket's local port (`t` for TCP, `u` for UDP; a port it no longer has is skipped). The wait is bounded at 2 s real; anything missing after that is counted lost and logged `... counted lost` in `detnet.log`. The sign-in's HTTP requests are outside this accounting: they are not counted in N and the gate does not hold them, retail's login (C-NET-2: "the login is not gated") and the test profile's `ServerInfo`, `AuthLogin` and renewal requests (C-NET-9, C-NET-10) alike. | shim: `Dn_Gate`, `Dn_All_In`; `Dn_send` and `Dn_sendto` count N; `Dn_recv`, `Dn_recvfrom`, `Dn_select` and `Dn_ioctlsocket` call the gate. The HTTP requests stay outside because they run in system modules whose sockets detnet does not hook (appendix A): retail's in WinINet, the transitional client's in WinHTTP (from EnB-Next's Phase 3 step A2, proposed (client)) |
| C-NET-5 | A connect to the server returns only once the connection is made, so the next poll sees it in every run. | shim: `Dn_connect` |
| C-NET-6 | `detnet_gate.txt` gets one line per sync that moved bytes: `FRAMES T SENT ANSWER`, where FRAMES is the frames presented. e2e anchors server-log waits on it (`framesched.frame_at_ms`). | shim: `Dn_Gate` |
| C-NET-7 | If the control port refuses or stops answering, the gate goes off and this is logged. The run is then not deterministic, and the health counters show it. | shim: `Dn_Control_Open`, `Dn_Gate` |
| C-NET-8 | The client speaks its own protocol: the global server over TCP, the master and the sector over EA-UDP with `-PROTOCOL UDP`. The sector's address comes from the server (`SERVER_REDIRECT`). | the client |
| C-NET-9 | Sign-in. Under the network profile the native client, and a shim-bound client that has left retail's login path (EnB-Next's transitional client from its Phase 3 step A2), signs in through a harness-selected test profile (`ENB_NET_PROFILE=test`), and the test server issues the ticket. Under it: (a) **One server URL for the process**, `http://DETNET_SERVER:DETNET_AUTH_PORT/`, with the global server's port from `DETNET_GLOBAL_PORT` and the master's from `DETNET_MASTER_PORT` (C-NET-1). They win over the command line (`-SERVER`), the player's settings and anything a server sends: a reply's address keys (`ServerInfo`'s `GlobalServer` and `MasterPort`, C-NET-10) are ignored, whatever they say. A URL a reply names is never a refused URL and never stops the client: under the test profile one that is not on loopback (a non-loopback `https://` `LKeyUrl`, `PanelGrant` or `Panel.*`) is an invalid value, ignored with a log line, and its default applies (EnB-Next's server interface 0.1, section 3): `LKeyUrl` falls back to `<URL>misc/touchsession.jsp`, a `Panel.*` is unavailable, and `PanelGrant`, which has no default, leaves panel passes unavailable (panels load without a session: a plain GET; EnB-Next's server interface 0.1, sections 3 and 6, and Phase 3 design, section 7.4). The test server's replies name only loopback URLs. The master's host still comes from the galaxy entry and the sector's address from `SERVER_REDIRECT` (C-NET-8). The client reads neither `network.ini` nor `auth.ini` (C-PRC-11). (b) **A refused URL stops the client** at start-up with exit code **78** (C-ACT-5's second exception). Only the configured server URL can be refused (under the test profile, the one `DETNET_*` gives; otherwise `-SERVER` or the player's `server.ini`), never a URL a reply names (a): one of C-NET-1's four keys (`DETNET_SERVER`, `DETNET_AUTH_PORT`, `DETNET_GLOBAL_PORT`, `DETNET_MASTER_PORT`) missing or malformed (never `DETNET_CONTROL_PORT` or `DETNET_GATE`, which are the gate's, C-NET-4, and which the client never reads), or a URL the client's own URL rules refuse (EnB-Next's server interface 0.1, section 1: `http://` only to a loopback host; for the transitional client, no IPv6 literal until its Phase 4). Under the harness (under `ENB_USER_ROOT` or the fallback, C-PRC-8) it shows no window and writes one line, `enb: server url refused: <reason>`, to the inherited standard error (when it is valid), as one buffer ending in `\r\n`, and also to `OutputDebugStringA`, as C-PRC-8's line is written. Informative, outside the contract (C-ACT-1): a player sees a message box naming the reason, then the client also exits 78. (c) **The HTTP deadlines** are capped by `ENB_NET_TIMEOUT_MS` (section 3), in real ms: they are the HTTP layer's (WinHTTP's on Windows), on a system thread-pool timer on the real clock, the cap included. This is the stated exception to C-CLK-18 for the sign-in's HTTP requests, and it is non-deterministic in real time only, deterministic in frame and virtual time: while a request is out the main thread waits for it without a timeout (INFINITE), so no frame passes and the virtual clock does not move; this holds for the blocking `ServerInfo` and `AuthLogin`, and for the renewal, which under the harness waits at its frame point (C-BGW-1). A timeout's result therefore appears at the same frame and virtual ms in every run; only its wall-clock duration varies. The requests are outside the gate's accounting (C-NET-4). (d) The client then speaks the game protocol from `GLOBAL_CONNECT` on. The sign-in step is compared by what the server receives (account name, service id, version: the fields of the test server's `/AuthLogin` log line, `GET` and `POST` alike, test-server.md), not by its bytes (O-NET-1). Retail's own login path (authlogin.dll's HTTP request, the registry's registration state) is shim-only: C-NET-2 and C-NET-3 in appendix A. EnB-Next's charter ships no original HTTP, authlogin or registry code; its compatibility logins go through a provider. | proposed (native); the transitional client: met (`next-transitional`, Phase 3 G3, EnB-Next `b3-83a8804e8`). The harness: `ENB_NET_PROFILE` set by kind, built (TestBench #126); early-exit report naming 78, built (`userroots.py`); the test server's `POST` sign-in, built (TestBench #91) |
| C-NET-10 | Discovery. Under the test profile the client sends `GET <URL>ServerInfo` before it first opens a global connection, and again only after a transient failure, and reads the answer as EnB-Next's server interface 0.1 says (section 3, with section 2's grammar). A 200 or a 404 (a legacy server, whose defaults apply) is kept for the process; a timeout, an unreachable server or any other status is transient. Under the test profile the answer's address keys yield to `DETNET_*` (C-NET-9). The request is outside the gate's accounting (C-NET-4). Within one client it is compared as every line of the test server's log is (O-NET-1); between clients it is part of the sign-in and, since retail sends none, is reported, not compared (O-NET-1). | proposed (native); the transitional client: met (`next-transitional`, Phase 3 G3, EnB-Next `b3-83a8804e8`). The test server answers it on its own route, apart from `/AuthLogin`, or 404s it (test-server.md, the account server's routes; built, TestBench #91) |

The server's half is the test server's: with `--pace gate` its clock moves only by syncs, it reads until the N bytes
have arrived, serves everything at T, and answers. That half is specified in `docs/test-server.md` section 9. Every
server stamp is then a function of the client's virtual ms, which is the census's `ServerTimeOffset` spec,
alternative 4.

## 12. Process, desktop and host (core)

### 12.1 Process and desktop

| ID | Obligation | Shim |
|---|---|---|
| C-PRC-1 | The client never takes the foreground or the keyboard focus. Its windows are non-activating from creation, and showing or placing them never activates them. If focus reaches the client anyway, it hands the foreground back to the window that had it. On Windows: `WS_EX_NOACTIVATE`; `SW_SHOWNOACTIVATE`, `SW_SHOWNA` or `SW_SHOWMINNOACTIVE` instead of activating show commands; `SWP_NOACTIVATE`; `SetFocus` gives the foreground back; and the launcher's STARTUPINFO uses `SW_SHOWNOACTIVATE`. Elsewhere the client uses the platform's equivalent (in SDL3, for example, a non-focusable window and no activation when shown). | shim: `mss32log.c:Early_Dialogs` installs the `Early_*` hooks at the first instruction (Miles is a static import, loaded before WinMain); `d3d8shot.c:Hook_Desktop` (`Dk_*`); `deskguard.launch_flags` (`run.py` start). Non-Windows: proposed |
| C-PRC-2 | The client never captures, clips or warps the real mouse. | shim: `Dk_SetCapture`, `Dk_ReleaseCapture`, `In_ClipCursor`, `In_SetCursorPos`, `In_NoSetCursorPos` |
| C-PRC-3 | No window shows on any monitor. The shim moves top-level windows right by the virtual screen's right edge + 64 px, so that no part of them is on a monitor; rendering and shots are unaffected, because shots read the back buffer. The native binding meets this by never showing a window: it renders to an offscreen target of the configured size (`ENB_BACKBUFFER`) with no swapchain, because SDL3 gives no swapchain for a hidden window, Wayland cannot position windows and macOS clamps them to the screen. (Unproven until EnB-Next's Phase 6 renderer spike.) **1.15:** the bounded provision for `next-transitional` (owner decision D7) has ended with that client. A kept 32-bit build, run as a tool, is measured by the version it declares, that provision included. **`next-transitional-x64` (1.10; *owner, 2026-12-29*):** as the one exception to never showing a window, and for this client only, `next-transitional-x64` on Windows may place its non-activating window off-monitor too, capturing from its offscreen frame target; `deskguard` must still read untouched. Reason: it is the 64-bit build of the window code for which D7 was given, without D3D8, so D7's end does not fit it. It ends when that client is retired, at the latest at Phase 8 exit. | shim: `Dk_CreateWindowExA`, `Dk_SetWindowPos`, `Dk_MoveWindow`, `Dk_Move_Existing`, `Early_*` |
| C-PRC-4 | No modal dialog shows. Every message box or dialog is answered with its default (OK) unseen, and logged: in the event log, or in `early_dialogs.log` before the event log exists. | shim: `Early_DialogBoxParamA`, `Early_MessageBoxA`; `Safe_DialogBoxParamA`, `Safe_MessageBoxA` (`Hook_Safety`, the exe's imports, as before); in `authlogin.dll`, when it is loaded at the proxy's Init, those two and `Safe_MessageBoxW`, `Safe_MessageBoxExA`, `Safe_MessageBoxIndirectA` (`Safety_Patch_Module`, TestBench #99; one loaded later is not patched, and the log says which). `D3D8SHOT_DIALOGS=1` shows them, for debugging |
| C-PRC-5 | No single-instance stop. A client that honours the user-file roots (C-PRC-8) and has given up the named mutex (every native client; EnB-Next's transitional client from its Phase 3 step A2) never stops because another instance runs. **Two locks in its Settings base**: a **gate G** and **presence P** (on Windows both byte ranges of `enb.lock`; on POSIX, P on `enb.lock` and G on the Settings directory). A client tries P exclusive, or switches P between exclusive and shared, only while it holds G, so no client can take P exclusive during another's switch and nobody holds P exclusive outside G. G is held only for the check, the cleanup or the rotation. A client never runs without holding P shared, and opens its own session files (diagnostics log, client log) only once it holds P shared. **Start-up**, at mount, before anything changes its user folders: (1) take G exclusive (blocking); (2) try P exclusive (non-blocking); (3) if that succeeded, clean up (stale `*.enbtmp`, its diagnostics log, crash-report and connection-log retention), release P and take P shared; if it failed for contention, take P shared (immediate, since only a G holder holds P exclusive) and skip the cleanup; (4) release G. P stays shared for the process's life and is released by the OS when the process ends (a crash or kill included). **Rotation** of the client log: (1) take G; (2) release P shared; (3) try P exclusive (non-blocking); (4) if that succeeded, rotate and release P exclusive; in either case take P shared; (5) release G. (Windows' `LockFileEx` cannot convert a lock in place, so P is released before it is taken in the other mode, here and at start-up.) A client that skips cleanup or rotation runs normally (no window, no line, no exit code). A lock error other than contention during rotation skips the rotation, and the client keeps or retakes P shared before it releases G, so P shared is never released except under G. If it cannot hold P shared, it stops with exit 73 (C-ACT-5: the loss of the presence lock), writing C-PRC-8's line on its channel, `enb: user folder setup failed: <Settings folder>: <os error code> <text>`. **Windows:** `enb.lock` opened with `GENERIC_READ|GENERIC_WRITE`, share `FILE_SHARE_READ|FILE_SHARE_WRITE`, `OPEN_ALWAYS`, no delete-on-close; G is byte 0 and P byte 1, both by `LockFileEx`; a try uses `LOCKFILE_FAIL_IMMEDIATELY`, and contention is `ERROR_LOCK_VIOLATION`. With these share flags a second instance never gets a sharing violation. **POSIX:** P is `flock` on `enb.lock`, opened `O_RDWR|O_CREAT|O_CLOEXEC|O_NOFOLLOW` and never unlinked; G is `flock` on the Settings directory's fd (`O_RDONLY|O_DIRECTORY|O_CLOEXEC`); a try is `LOCK_EX|LOCK_NB`, contention is `EWOULDBLOCK`, `EINTR` is retried, and the exclusive-to-shared conversion happens under G. **Exit 73** (C-PRC-8), at start-up and mount: a Settings base that can't be set up; an `enb.lock` that can't be opened or created; on POSIX, the Settings directory's fd for G that can't be opened; a lock or unlock call that fails for any reason other than contention (any `LockFileEx` error but `ERROR_LOCK_VIOLATION` on a try, any `UnlockFileEx` error, any `flock` errno but `EWOULDBLOCK` on a `LOCK_NB` try or any on `LOCK_UN`, after retrying `EINTR`). Every wait is a blocking lock call, never a finite `WaitForSingleObject`, so C-CLK-18 is unaffected. `enb.lock` stays on disk after exit on every platform; it is the client's own output file, which the output-files diff ignores (test plan C4). Under the harness each instance's roots are its own (section 3), so each instance always cleans up. A client that keeps its named mutex (retail, client-exact, the transitional client before A2) has it made per launch by the harness. In 1.5 the check's name came from `ENB_INSTANCE_LOCK` (withdrawn, section 3). | shim: retail and client-exact on disk, not in-process: `clientrun.Inst._own_mutex` renames `enb_mutex_lock` in the instance's copy of the exe at every launch (a copy without the name is left alone). `enb.lock`: met (`next-transitional`, Phase 3 G3, EnB-Next `b3-83a8804e8`); the output-files diff ignoring `settings/enb.lock`: built (`outfiles.py:112,325`). Native: proposed |
| C-PRC-6 | Process ownership. The harness puts the client and its test server in a kill-on-close job (Windows `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`: `clientrun.job`, `to_job`). The client MUST NOT leave the job: no breakaway, no relaunch of itself, no detached child process. On Linux and macOS the harness uses a process group or a session it kills at exit, and the client MUST NOT `setsid` or daemonize. | shim: a harness property (`run.py` start, `clientrun.Inst.kill_stale`, `guard_relaunch`). Non-Windows: proposed |
| C-PRC-7 | The title tag: when `D3D8SHOT_TITLE_TAG` is set, the title bar reads `<title> [<tag>]` (the tag alone for an empty title), set without running game code and absent from shots. The tags are `client-exact`, `retail-ea`, `retail-net7`, `next-transitional`, `next-transitional-x64` and `next-portable` (`clientrun.window_tag`). `next-transitional-x64` is EnB-Next's transitional client built for 64 bit, on any system and processor; `next-transitional` stays the 32-bit one (1.10; *owner, 2026-12-28*), which EnB-Next removes (1.15); the name stays for its stored recordings and kept builds. Which of the two it is, 32 or 64 bit, the harness reads from the program's own header, never from its name or folder; that it is EnB-Next's transitional client at all, it knows from those. | shim: `Title_Window`, `Title_Apply` (`DefWindowProcW(WM_SETTEXT)` directly) |
| C-PRC-8 | The host is left as it was. There are no registry or system writes. Output goes only into the instance's own folders or, when set, `ENB_USER_ROOT` and `ENB_TEMP_ROOT` (section 3), never the host profile; when `ENB_CREATOR_DIR` is set it is read-only to the client (the Creator's files are only read from it, never written there) (measured for a client writing in place, as retail and client-exact do: `enb_client.log` and `chat.log` in its folder; `login.ini`, `shortcut.ini` and `player*_options.ini` in `Data\client\output`). The client reads its settings only from the instance and from what it wrote under `ENB_USER_ROOT` while the instance lasted (section 3); the harness restores the instance to its pristine state before each start unless told not to (`clientrun.Inst.prepare`). A native client takes its roots from configuration and touches no other folder: `ENB_DATA_ROOT` (the game data, read-only), `ENB_USER_ROOT` (settings, logs, chat and every other file it writes), `ENB_TEMP_ROOT` (temporary files) and `ENB_CREATOR_DIR` (the Creator's files, read only). A shim-bound client MAY honour `ENB_USER_ROOT`, `ENB_TEMP_ROOT` and `ENB_CREATOR_DIR`. When it does, it puts what it writes under `ENB_USER_ROOT` and `ENB_TEMP_ROOT`, reads the Creator's files only from `ENB_CREATOR_DIR` (never the host's Common AppData), and logs its load and write events under retail's logical names, wherever the file lands (section 9.1). **The fallback** (EnB-Next U3, the step of its phase-2 user-files design, section 9, that ends in-place writes): a harness run of such a client with `D3D8SHOT_*` set and no `ENB_USER_ROOT` gets the same layout under `D3D8SHOT_DIR\user\` (`settings`, `data`, `cache`, `logs`, `crashes`, `temp`; that design, section 3), with Temp `ENB_TEMP_ROOT` and the Creator's folder `ENB_CREATOR_DIR` when they are set, never the host profile and never the instance. `D3D8SHOT_DIR\user\` MUST NOT exist when the client mounts: if anything is there (a folder from an earlier run, a file, a link), the client leaves it alone, reads nothing from it and writes nothing anywhere, and stops as below, with the already-exists error for a folder (183 on Windows), or the OS error that refused a file or link there. It is a safety net; e2e setting the roots is the primary path (section 3, appendix C 1). There is no legacy in-place mode: a shim-bound client that honours the roots never writes in place under the harness. **A setup failure stops the client** (EnB-Next U3a, the follow-up step that defines this exit): a failed mount, or a required writable user base (under `ENB_USER_ROOT`, `ENB_TEMP_ROOT` or the fallback) that cannot be resolved, created or written at setup, is never a fallback to the instance or the host profile. The client checks at start-up in every mode (a player, `ENB_USER_ROOT`, the fallback) and, under the harness, shows no window (C-ACT-5's exception). It exits with code **73**, after writing one line, `enb: user folder setup failed: <folder>: <os error code> <text>`, to the inherited standard error handle (when it is valid), as one buffer ending in `\r\n`, and also to `OutputDebugStringA`. `<folder>` is UTF-8 and, when it names a folder, ends in a separator. It is one of: the first required base that failed (for example `<ENB_USER_ROOT>\settings\`), never the user root alone; the fallback's `D3D8SHOT_DIR\user\` when it is not fresh (reported through `enb_vfs_user_check`, as a base's failure); the exe or data root a failed mount could not open; `(none)` for a base with no folder at all (no `D3D8SHOT_DIR`), `(not known)` when a failed mount recorded no folder, or `(too long to show)` when the folder does not fit the client's buffer. `<os error code>` is decimal, 0 when no OS error decided it. `<text>` is the system's message for that error without its final period, else a description of what decided it (`no folder was found for the Settings files`), else `unknown error`; the line never ends in a space. This excludes the optional, read-only Creator base (an unset or missing `ENB_CREATOR_DIR` means avatar reads find nothing) and write errors after setup, which are failed writes (`write: TARGET = failed`). Informative, outside the contract (C-ACT-1): in player mode the client shows a message box naming the same folder and error, then also exits with code 73; the code is not the harness's alone. **Temporaries:** at mount the client (one that holds `enb.lock`: only under the gate, while it holds the presence lock exclusive, C-PRC-5) deletes leftover `*.enbtmp` files from each of the game's own writable bases (Settings, Data, Cache, Logs and Crashes) and from the Temp base only when it is the game's own (`ENB_TEMP_ROOT`; `temp\` under `ENB_USER_ROOT` or under the fallback's `D3D8SHOT_DIR\user\`; `%TEMP%\Earth & Beyond\`). It skips any shared base, so a shared system temp is never swept, and it never follows a link. **The harness** (T1, PR #82; `userroots.py`), three separate rules: (1) e2e sets the roots only for the listed kinds (section 3, appendix C 1), and strips an inherited `ENB_USER_ROOT`, `ENB_TEMP_ROOT` or `ENB_CREATOR_DIR` for retail, client-exact and every unlisted kind; (2) the handles: retail and client-exact (e2e's `inst.retail`) launch with no handle redirection, as before, while every other client e2e starts under `--testserver`, unlisted kinds included, gets its stderr in a file of the run's, `RUN\client-stderr.txt`, with stdin and stdout on NUL (under antprox the client inherits antprox's handles, so its stderr is in `antprox.out`, whose `enb: ` lines e2e quotes); (3) e2e reports a client's early exit at once as a clear failure with its exit code (73 named `user folder setup failed`) and its stderr text, at most 64 KiB, never as a hang or a timeout. Measured (TestBench's validation run of EnB-Next #88 under `ENB_USER_ROOT`): under fresh roots every layer read SAME against the same client writing in place; the events kept `data:client\output\...` and `exe:chat.log`; the install and `ClientPOC\Data` stayed byte-for-byte unchanged. Measured (TestBench's gate of u3-ae72e7339, EnB-Next U3, merged 353ad9f41, after U3a's on u3a-2d2a8fbe7, merged 46b805a5f): under e2e's roots the default set, three runs, read every layer SAME, audio values included, and the instance gained only `release\authlogin.log` and the harness's own files; the fallback launch (no `ENB_USER_ROOT`) left the instance hash-identical and wrote nothing in the host profile; with `D3D8SHOT_DIR\user\` already there the client exited 73 with error 183 and the line verbatim. **Post-registry configuration (`settings/client.ini`, EnB-Next Phase 4, owner decision D2).** Once registry reads (`Render\`, `Render\DMap`, `Sound\`, `WWAudio\Disabled`) are retired, `settings/client.ini` is a reserved client-owned file in the Settings base (`ENB_USER_ROOT\settings\client.ini`), excluded from the game VFS (never emits `load:` or `write:` events). It is read once at start-up and **never auto-created on read** (so a fresh `ENB_USER_ROOT` stays clean for `outfiles.py` unless settings are explicitly saved). When absent, built-in defaults apply — equivalent to `next-transitional-401f72e0`'s recorded `Render\` and `Sound\` values (`1280x1024`, windowed, `32`-bit color/texture depth, `PolyBudget=30000`, `StarBudget=2000`, `LandPolyBudget=28000`, `LandLOD=7`, `TextureReduction=0`, `TextureFilter=2`, `volumes 100` and, while the client plays through Miles (Q5: *owner, 2026-12-23*), `44100 Hz / 16-bit / stereo`, where `WWAudio` clamps `401f72e0`'s recorded `cinematic volume=24800` to the same `1.0` as `100`) — and under the harness `ENB_BACKBUFFER` (C-HST-1) and `ENB_GPU_ADAPTER` (C-HST-6) override `[Display]` while `WindowMode` defaults to `windowed`. **Audio settings (1.9; EnB-Next Phase 5 step M5, its decision 0009, accepted 2026-12-21, with D9: it drops the sample width, `[Sound] Bits`, and slates `Stereo`, `Hertz`, `SpeakerType` and Miles' `DeviceName` for removal; confirmed: Q5, *owner, 2026-12-23*):** from the step at which the client leaves Miles, the sample rate, the sample width, stereo and `SpeakerType` are no longer settings: they are neither used, written nor shown, and an old file that holds them still loads. `DeviceName` names an output of the new backend, empty (the default) for the system default, and a stored Miles provider name counts as empty (EnB-Next's Phase 5 design, section 3.5; Q5, *owner, 2026-12-23*). Volumes and enable keys keep their meaning. **One known third-party write:** retail's `authlogin.dll`, which the transitional client loads until EnB-Next's Phase 3 step A2 removes it, writes `release\authlogin.log` into the instance. It is ignored for testing, and the read-only run (T4, built: `readonly.py`, `e2e.py` / `detrun.py --read-only`) allows that one file, write-only, for a client that loads `authlogin.dll`. The exception is the transitional client's, not retail's: retail and client-exact write in place by design, and the read-only run refuses them. It ends with A2: for a build that no longer loads `authlogin.dll`, a write of `release\authlogin.log` is an instance write like any other (proposed (harness): the read-only run allows the file today for every client it runs; the allow is to be kept only for an instance whose copy holds `authlogin.dll`). Retail keeps `Data\client\output` through the instance copy. | shim: `D3D8SHOT_NOREGISTER` (the program's `GetProcAddress("DllRegisterServer")` gets a no-op: `No_Register_Server`); detnet's registration key. The user-file roots: the client's (EnB-Next's transitional client from its PR #88; the fallback, the stop on a setup failure and the Temp sweep from U3a and U3). e2e's setting of the roots and the early-exit report: the harness's (`userroots.py`, e2e `Session`; T1, PR #82), appendix C 1. The read-only run: built (harness), T4 (TestBench #86: `readonly.py`, `e2e.py` / `detrun.py --read-only`); its allow of `release\authlogin.log` kept to a client that loads `authlogin.dll`: proposed (harness) |
| C-PRC-9 | A first-chance fault is logged in the event log as `CRASH: code C at A (address X) stack: ...` followed by `CRASH regs: ...`. Scenarios assert `expect-no CRASH`. | shim: `Safe_Crash_Log` |
| C-PRC-10 | The harness kills the client by pid; the client is not asked to exit. Every log is usable at any moment: lines are flushed as written, and cumulative files are rewritten periodically. | shim: `Log` flushes each line; `Write_Census` runs every 300 presents; mss32log writes each line with `WriteFile` |
| C-PRC-11 | A client that takes `network.ini` and `auth.ini` off the program's `CreateFileA` (into a file layer of its own, where the shim no longer sees the opens) first takes its servers from harness configuration (C-NET-1, C-NET-9). A client that takes the Character and Starship Creator's files off it first reads them from `ENB_CREATOR_DIR`, and keeps its other user files under `ENB_USER_ROOT` (C-PRC-8). The two halves are independent. Until then those opens stay on the program's `CreateFileA`, where the shim serves them. When EnB-Next's transitional client moves them is its decision record 0003's phase table. Harness (proposed): under the network profile, a shim run that relies on the shim's rewrite (no `ENB_NET_PROFILE=test`, and its servers not read natively from harness configuration, C-NET-1, C-NET-9) is refused when its `detnet.log` does not show both files `served from memory`. A shim-bound client that has moved to harness configuration is not refused. The harness tells the two apart by what it launched: it sets `ENB_NET_PROFILE=test` itself for a client it runs under the test profile (section 3), so a run with it set is never refused, and a network-profile run without it is refused when its `detnet.log` lacks the rewrite of both files (proposed, harness). Under the test profile the client reads neither file (C-NET-9): met by `next-transitional` (Phase 3 G3, EnB-Next `b3-83a8804e8`), which meets this obligation's first half. The read-only run (T4) today requires `network.ini` served from memory in every run, and `auth.ini` only when the run opened it; under the test profile it is to assert instead that neither file is opened (proposed (harness)). | shim: detnet's rewrite (C-NET-1 (shim), appendix A) and `D3D8SHOT_CREATOR_DIR` reach only the program's imports. A Creator path the redirect cannot map fails closed (`d3d8shot.c:Creator_Path`); an open that bypasses the program's imports is not seen at all, which is why the client moves first. `creator_path.h`'s `Creator_Map` maps only a path that holds `\Character and Starship Creator\`; any other path passes through unchanged. So with `ENB_CREATOR_DIR` set (section 3) the client's own Creator opens, which name that folder, bypass the redirect; e2e points both variables at one folder, so they reach the same files. A client that honours the user-file roots opens its per-user files through the program's `CreateFileW`, logged as probe lines (C-EVT-6) and outside detnet's rewrite, which stays on `CreateFileA`; `network.ini` and `auth.ini` are never written, so their reads stay on `CreateFileA` |

### 12.2 Host independence

Nothing the client draws, sends or logs may depend on the machine it runs on. The shim inherits retail's behaviour
here and was measured on one machine; for a native client these are core obligations.

| ID | Obligation | Shim |
|---|---|---|
| C-HST-1 | The back buffer's pixel size comes from configuration (`ENB_BACKBUFFER=WxH`), never from the display. | shim: fixed by the instance's restored settings, not by a key; the store records it as the env's `WxH` |
| C-HST-2 | DPI scaling and content scale are 1.0: logical size equals pixel size. | shim: not checked |
| C-HST-3 | The locale is `C`, and the language and keyboard layout are fixed (the game's English data, a US layout). Nothing locale-dependent reads the host's preferences (in SDL3, for example, `SDL_GetPreferredLocales` and `SDL_GetDateTimeLocalePreferences`). | shim: the host's locale is not controlled; harness input is posted as virtual keys and characters, so the host's keyboard layout is not consulted for it |
| C-HST-4 | Fonts come from the game's own data, never from the host's installed fonts. | shim: not checked |
| C-HST-5 | No observable output depends on the CPU's core count or the number of worker threads (C-BGW-8). | see C-BGW-8 |
| C-HST-6 | The GPU adapter is chosen by configuration (`ENB_GPU_ADAPTER`), never by the host's default or by load. | shim: the program's own choice; `Hook_Create_Device` logs the adapter (one adapter on the test machine) |
| C-HST-7 | The client's arithmetic is its own and deterministic: every value that reaches a compared layer (messages, state, draws, audio, load events, the frame record) is bit-identical on every platform the client is built for (operating system and CPU architecture, and, until its removal, the x86 transitional build for the portable code it compiles), so one self-exact baseline serves them all. The build rules that give this are EnB-Next's (decision record 0003, "Rules for portable code"). A client built for one platform meets it trivially. **1.10, exception (*owner, 2026-12-29*):** the 32-bit transitional client (x87 arithmetic) and `next-transitional-x64` need not agree in floats, nor in what follows from a float alone; each has its own baseline. Every such difference is reported and attributed, and the exception sets no limit to its size. Any other difference is a DIFF. Between 64-bit platforms the rule is unchanged. | shim: retail and client-exact are each one x86 build |

## 13. The oracle layers

The portable client is compared with retail layer by layer, and with itself exactly. These rules hold throughout
(O-0.3 is withdrawn):

- **O-0.1** No oracle is weakened to get a pass. A difference is attributed and fixed, or it stays a DIFF.
- **O-0.2** Against its own earlier runs, and against other clients of the same build (`detrun --parallel`), every
  declared layer is exact.
- **O-0.3** Withdrawn in 1.2; replaced by O-0.7 and O-0.8. In 1.1: against retail a layer was exact unless a
  tolerance was a property of a different implementation, kept as reviewed reference data.
- **O-0.4** An undeclared layer reads NOT DECLARED (C-DCL-4).
- **O-0.5** Cross-client layers pair the two runs by frame number, which assumes present-for-present frames
  (appendix D, 1). The alternative pairing is by scenario step: each step's anchor frame and `frame_input` on both
  sides, with the frames in between taken relative to it, as `baseline.py:audio_slices` already cuts audio by
  `frame_input`. Self-comparison (conformance) always pairs by frame.
- **O-0.6** Declared deviations. A difference a build declares (C-DCL-5) is neither a DIFF nor a SAME:
  1. **Declared by the build, never by the harness.** It comes from the client's `contract.json`; for the transitional
     client's 32-bit builds that write none, from the reviewed table of appendix A. A scenario, a command line or a comparison
     cannot declare one.
  2. **Between clients only.** It applies to the declaring build (`next-transitional`, `next-transitional-x64`, `next-portable`) against retail
     or client-exact, whichever its `against` names. Never to a build against itself or between two runs of one build
     (O-0.2 stays exact), never to client-exact (it matches retail's layout byte for byte), never to retail against
     retail. It covers only the named bytes, only in messages the client sends, and only while the declaring run's
     bytes are what the rule says. Under `zeroed_after_nul` the field's text and NUL must be equal in both runs, so a
     different name is still a DIFF.
  3. **Reported, never plain SAME.** A scenario whose only differences are declared reads `SAME (N declared
     deviation(s))`, N the entries that covered a difference. Its line and the run's totals count the bytes and
     messages and show each entry's reference, and `detrun` counts these verdicts apart from SAME. A DIFF line shows
     what was declared beside what still differs.
  4. **Reviewed like a mask row.** Adding or changing an entry goes through the same review as `pktmask.MASKS`
     (O-NET-2), with the client's ledger evidence: what it sends, why that is right, and that nothing reads the
     difference.
- **O-0.7** Against retail, a client whose arithmetic or renderer is its own (every client but client-exact, which
  must equal retail in every layer) is compared exactly only on the discrete layers: message bytes, with float fields
  by O-NET-4; discrete state (O-STA-2); load and write events (O-EVT-1); audio event names and frames (O-AUD-1) and integer values (O-AUD-2); draw
  counts, states, textures and draw order (O-DRW-4). Floats and pixels differ by design (C-HST-7). They carry no tolerance fitted to the observed deltas:
  where one is compared against retail or another renderer at all (O-NET-4, O-PIX-3; O-PIX-4: *owner, 2026-12-23*), its tolerance is derived from how the
  implementations differ, reviewed, and kept as reference data in the store, never in this contract or a scenario.
- **O-0.8** Every discrete difference against retail is fixed or attributed. Different arithmetic can flip a float
  decision (a frustum, LOD or distance test, a depth sort) and so change a discrete result. Such an attribution names
  the function, its operands and both results, and is a row of the client's ledger (EnB-Next's
  `docs/migration/ledger.md`). A class explanation such as "float drift" is never an attribution. An attributed
  difference is still reported, with its reference.

### 13.1 Network messages (network)

| ID | Rule | Today |
|---|---|---|
| O-NET-1 | Both directions are compared byte-exact and in order, from the test server's log (`baseline.py:exact_packets_dir`, `_testserver_item`). Run to run and between clients of one build, that is every line the log holds. Between different clients (a client under the test profile against retail or client-exact) the byte-exact comparison starts at the game protocol, `GLOBAL_CONNECT` onward, float fields by O-NET-4; the sign-in before it is compared by what the server received (account name, service id, version, from a `GET` or a `POST`), not by its HTTP bytes (C-NET-9), and a `ServerInfo` request (C-NET-10), which retail never sends, is reported, not compared. Between two builds of one client across a change to its sign-in (EnB-Next's Phase 3 step A2 against `next-transitional-c70ae740`), this layer's comparison is split at each run's first `GLOBAL_CONNECT` the client sends: from it on the game protocol's lines are byte-exact (SAME required); the lines before it are listed, not judged, and accepted only as a test-plan section 7.2 re-baseline of that part (test plan G2); and the sign-in's HTTP lines (`AuthLogin` on the auth connection, `ServerInfo`, the renewal, `GET` or `POST`: a pre-A2 build's `GET` touch, C-NET-2, and A2's `POST` to `LKeyUrl`) are listed, not judged, wherever they fall, since a second login or a renewal brings them after the first `GLOBAL_CONNECT`. A run with no `GLOBAL_CONNECT` from the client has no split point and is NOT COMPARABLE, never SAME. The split is this layer's only: every other layer is compared over the whole run as before (test plan G2 names the one re-baselined event pair). The AUTH-01 cases that never reach `GLOBAL_CONNECT` (rejected, timeout) are judged by their scenarios' own assertions, not by this split. Against retail, such a build's sign-in and `ServerInfo` are compared as above (by fields; reported), and each other discrete difference is attributed under O-0.8 in the client's ledger; none is a declared deviation, which covers only bytes of game messages the client sends (C-DCL-5). | `compare-runs`, `verify --exact` (every line today); the split comparison is built (`verify --exact --split-at GLOBAL_CONNECT`, `splitgc.py`, TestBench #100: the first `GLOBAL_CONNECT`, the lines before it listed, NOT COMPARABLE without one); the HTTP lines listed wherever they fall, the cross-client start, the sign-in fields and the `ServerInfo` report are proposed (harness) |
| O-NET-2 | The only bytes left out are those in `pktmask.MASKS`: by message, at its wire size, by field and rule (`after_nul`, `pointer_pair`). A row needs both kinds of evidence: the retail client never wrote the bytes, and no server reads them. Masked bytes are counted on every line. A native client's bytes in a masked field are not compared either. A build's declared deviations are not masks: they are compared, and reported (O-0.6). | `pktmask.py`; test-server.md section 10 |
| O-NET-3 | The server's `t=` per line (the virtual ms of the sync that served it) is compared by `logcmp.py --time`, not by `compare-runs`. | `tools/testserver/logcmp.py` |
| O-NET-4 | Floats on the wire. Against retail and client-exact, a float field is compared by its value, field by field, under a reviewed per-field rule keyed by message and field like `pktmask.MASKS` (for example within a stated number of ulps, or a bound derived from the field's arithmetic), kept as reviewed reference data with its evidence and never fitted to the observed deltas (O-0.7). Every other byte of the message stays byte-exact, and a float field with no reviewed rule is compared byte-exact, so its difference stays a DIFF until a rule is reviewed. Run to run and between clients of one build, every byte, float fields included, stays exact. | proposed (no rule exists) |
| O-NET-5 | **The gate record's end (1.9; proposed; Q2: *owner, 2026-12-23*).** `detnet_gate.txt` (section 14) is compared up to the last common frame L, found and reported as O-EVT-4's steps say. A row's FRAMES counts the frames presented when the sync was sent, so the row belongs to frame FRAMES + 1 and is compared when FRAMES < L. The messages themselves (O-NET-1) are not bounded. | `g4cmp.py` compares every row today; the bound is proposed (harness) |

### 13.2 Game state (state)

| ID | Rule |
|---|---|
| O-STA-1 | The fields of C-STA-1 are compared per frame. Integers and names are compared equal, floats bit-equal. |
| O-STA-2 | Against retail: the discrete fields (task, view, windows, focus, target), integers and names are bit-exact. Float fields are bit-exact against the client's own runs and builds; against retail they are not compared exactly (O-0.7), only within reviewed reference data where the store holds it, because the client's arithmetic is its own (C-HST-7). Once a client's arithmetic parts from retail's, the state log is the main retail oracle (test plan G5 (b)). |
| O-STA-3 | `rng` (optional in C-STA-1): each source's count is compared exactly where both runs log that source, against retail too; a source one run does not log is reported NOT COMPARED for it. |
| O-STA-4 | A state-log comparison covers the frames up to the last scenario's `frame_end` in each run (its e2e results), paired as O-0.5 says. The frames after it are drawn while the harness ends the session (`taskkill /F`, C-PRC-10), and how many there are, and what they hold, depends on that timing: they are neither compared nor reported missing, and how many each run has is reported. A run whose session did not give a result for every scenario it started is NOT COMPARABLE: the bound would silently cut it short. `statelog.py compare --e2e` applies both; without `--e2e`, `--to` gives the bound. |
| O-STA-5 | The writer's own notes are part of the comparison. A read that faulted (C-STA-3), an audio item reported for a frame after that frame's line was written, and a line written with no audio reporter (C-STA-1 `audio`), each up to O-STA-4's bound, make the comparison NOT COMPARABLE, with the reason. Under the shim the notes are `state_diag.txt` beside each `state.jsonl`, each line stamped with its frame (`frame N:`; the hook's `(a fault)` notes, the late-item notes, `no audio reporter`; the hook's counts at detach, unstamped, are read only when no stamped note is there); these notes are written past the file's 200-note cap. `statelog.py compare` reads them. |

### 13.3 The semantic draw log (draw, proposed)

This section is the rule. `tools/harness/semdraw.md` (TestBench #137, merged) describes the file with a worked example, as
#137's reader takes it today. Where the two differ, this section is what 1.9 asks and the reader is to be changed in a
follow-up PR after #137; each such place says **to build**.

The device draw log identifies a draw by D3D8 state, which only a D3D8 client has. The semantic log identifies what was
drawn, by content, so that a log from retail through the proxy and a log emitted natively above SDL_GPU can be compared
directly. A native client emits it where its renderer receives a draw from the game's scene layer (mesh, material,
transforms), before any backend translation and before batching. The shim derives it from the device form (format 2,
whose floats are exact) plus one addition, the `rgba8` texture hash.

One object for each draw, in submission order, grouped by layer:

| Field | Meaning | From retail's device log |
|---|---|---|
| `layer` | `2d` when the view has identity rotation and a non-zero z translation (C-EVT-3's rule), else `3d` | `view` |
| `topo`, `prims`, `verts` | `point_list`, `line_list`, `line_strip`, `tri_list`, `tri_strip` or `tri_fan`; the primitive count; the draw's vertex count, which can be larger than the number of vertices its indices use | `prim` (1-6), `prims`, `verts` |
| `layout` | Vertex attributes in a canonical order (`pos3`, `pos4t`, `nrm3`, `col0`, `col1`, `uvN:dims`). A bump basis is three sets after the texture coordinates, `uv1:3`, `uv2:3`, `uv3:3` when there is one coordinate set: the vectors S, T and SxT, in that order (EnB-Next's `src/gfx/gfx.h`, `Layout::basis`, written by `src/gfx/semdraw.cpp:layout_text`; the bump shaders declare the same order, `transitional/wwshade/shd8bumpdiff.cpp`) (to build) | `fvf` |
| `mesh` | `{"name": the asset name (`CONTAINER.MESH`) or null, "hash": 16 lower-case hex digits}`. A native writer MUST write `hash` (**the mesh hash**, below); null only when it could not read the data, and that keeps the verdict from SAME | `name`: none; `hash`: null (not compared against retail, reported only) |
| `world`, `view`, `proj` | The matrices the game set, in D3D's convention (row vectors, left-handed, clip z in [0, 1]), as hex bits | `world`, `views[view]`, `projections[proj]` (their exact bits, format 2) |
| `tex` | Per stage, the texture's id in the log's texture table: `{"w", "h", "form", "hash", "src": the asset name or null}`, and `"kind": "cube"` for a cube texture (absent: 2D). `form` and what `hash`, an FNV-1a 64, runs over: **`bc1`** (DXT1), **`bc2`** (DXT2, DXT3), **`bc3`** (DXT4, DXT5): level 0's compressed blocks, row of blocks by row. **`v8u8`**: level 0's stored bytes, row by row. **`rgba8`**: every other uncompressed format (1.9: the 32-bit ones too), level 0 decoded to R, G, B, A bytes, rows top-down; narrow channels widen by bit replication, no alpha reads 255. No padding enters any of them. A cube texture's hash is one running hash over level 0 of its six faces, in the order +X, -X, +Y, -Y, +Z, -Z. `form` and `hash` are null for what the writer cannot read. `raw` `{format, hash}` is the shim's only: the D3D format and the device's own hash | `tex` and `textures[]`. The proxy hashes block formats and most uncompressed ones; the `rgba8` hash is TestBench #137, and no stored log holds it. It reads no size and no level of a cube or volume texture (`w`, `h`, `form`, `hash` null, no `raw`) and has no hash for V8U8 or a palette format: null, so such a draw reads INCOMPLETE, never equal |
| `texm` | Per transformed stage: `{"s", "count" (1 to 4), "projected", "src": "uv0".."uv7" or "camera_normal" or "camera_pos" or "camera_reflect", "m": 16 hex}` | `texm` (`ttf`, `tci`, `m`) |
| `mat` | The material, with every value as the game set it, also where the device ignores it: blend (`src,dst,op` or `off`), alpha test (`func,ref` or `off`), depth (`func,write` or `off`), cull, fog (`mode,start,end,color` or `off`), lighting and material sources, colour write mask, and per stage colour and alpha op and args, address modes and filters; and `other` (1.9): fill, shade, z bias, texture factor, stencil, specular, dither, normalized normals | `rs` and `ts` (the names in `render_states` and `stage_states`) |
| `i`; `null` | `i` is the draw's place in the frame over both layers. `null` means not captured and never counts as equal, except a `mesh.name` or `src` under O-DRW-5 | - |

**The mesh hash.** FNV-1a 64 over the draw's corners in drawing order: for each index the draw consumes, or each vertex of
a draw without indices, the fields that `layout` names, in `layout`'s order, of the vertex it fetches.

- A float enters as its 4 little-endian bytes as submitted; -0 and NaN are not changed. A colour enters as the four bytes
  R, G, B, A.
- The number of corners follows from `topo` and `prims`.
- Positions are the submitted ones: after skinning on the CPU, before the world matrix.
- Index values, buffer offsets, strides, padding and fields that `layout` does not name do not enter.

**To build**, after #137: the forms `bc1`, `bc2`, `bc3` and `v8u8` (its reader knows `bc` and `rgba8`), `kind`, the mesh
hash, the bump basis, and `sort` removed. EnB-Next's writer already uses the forms, `kind` and the basis, so #137's reader
finds its log NOT COMPARABLE until then.

**The all-state keys (1.10; proposed).** A native writer adds these six keys to every draw of a log, or to none (EnB-Next:
`ENB_SEMDRAW=2`). `mesh.hash` above and the last five
are the six fields O-PIX-4 names; `program` is written beside them and is `"fixed"` in every log so far, so it proves
nothing yet. Every value is the one in
force at that draw, as the game last set it, also where the draw does not use it (an unlit draw can carry the lights of
an earlier one). A float is written as its
bits, a colour as four floats R, G, B, A, a vector as three.

| Field | Meaning |
|---|---|
| `program` | The name of the shading program: `"fixed"` for the fixed function, else the program's own name. Never null |
| `lights` | The lights that are switched on, by rising number: `n` its number, 0 to 3, `type` 1 point, 2 spot, 3 directional (D3DLIGHTTYPE), `diffuse`, `specular`, `ambient`, `position` and `direction` (world space), `range`, `falloff`, `attenuation` (constant, linear, quadratic), `theta`, `phi` (radians): D3DLIGHT8's members. `[]` when none is on |
| `material` | `diffuse`, `ambient`, `specular`, `emissive`, `power`: D3DMATERIAL8's members |
| `bump` | Always two entries, stages 0 and 1, also without bump mapping: `m`, the matrix as M00, M01, M10, M11, `lscale`, `loffset`: D3DTSS_BUMPENVMAT00 to 11, BUMPENVLSCALE, BUMPENVLOFFSET |
| `viewport` | `x`, `y`, `w`, `h` in pixels of the target, as whole numbers; `min_z`, `max_z` as floats |
| `target` | `"frame"` for the frame's own picture, else the texture drawn into: `w`, `h`, `form` (as in `tex`). *Limit:* two textures of one size and form look alike here. A target the writer does not know is an error of the writer's, never `"frame"` |

Compared: all of them, bit for bit, run to run and between two renderers (O-DRW-1). A log that has them against one
that has not is INCOMPLETE, never SAME. No proxy records them; against retail a native log is written without them.

**What the log does not hold (1.10; proposed).** It records what goes into the renderer, not what comes out. And these reach
the picture without being a draw: the detailed sky and its bloom (`draw_sky`, `draw_sky_bloom`), clears, copies between
textures, and movie frames written into a texture. For a scene to count under O-PIX-4 (4), clears and copies are in the
log, and the others are switched off in both compared runs.

So that this can be read from the log and not from a setting, a native writer that writes the all-state keys also writes
three keys beside `layers`, all three or none:

| Key | Meaning | Compared |
|---|---|---|
| `unlogged` | `{"sky", "sky_bloom", "movie"}`: how often each was drawn, or written straight into a texture, while the log was open. Counted at the call | A number above 0 in either log: never SAME |
| `ops` | Clears and copies in order, `[]` when there is none. `at` is the `i` of the next draw (the number of draws after the last). `clear`: `target` and `viewport` as in a draw, `color` and `z`, null for a part that was not cleared. `copy`: `source` and `target` with level, face and rectangle | Exactly, in order |
| `errors` | What the writer could not name, as texts, `[]` when there is none; an unknown target is one, and its `target` is null | An entry in either log: NOT COMPARABLE |

A log without them can still be compared as before, but it does not count for O-PIX-4 (4); one with them against one
without is INCOMPLETE. The reader is TestBench #186; the writer is to build.

*Limit:* when part of a texture's level 0 was last written by the renderer (a clear, a copy, a draw or a movie frame) and
not uploaded, its hash is that renderer's output and may differ between two renderers by rounding. Such a texture gets
the mark `"drawn": true` in the table. The mark excepts
nothing: a different hash stays a DIFF, and the verdict line counts these textures and how many differ.
A scene in which it happens can't meet O-PIX-4 (4). **1.14, one named exception** (*owner, 2026-12-31:* "2. Approved."): the ship's shadow, one
64x64 texture, in 14 pictures: `sp_land` `launchpad_target` and `surface`; `sp_land_cam7` `pland_1s`, `pland_2s5` and
`surface`; `sp_land_pld` `surface`; `sp_land_pld_all` `surface_1309`, `_1493`, `_2290`, `_2295`, `_2409`, `_3595`, `_3679` and `_4195`. Each counts
because the shadow's hash is equal there between the two 32-bit builds of EnB-Next's `d14eaa86d`, which differ in the renderer alone (O-PIX-4). The 64-bit client's recording of the
same commit has another hash in 9 of them: `sp_land` `launchpad_target` and `surface`; `sp_land_cam7` `pland_2s5` and `surface`; `sp_land_pld` `surface`; `sp_land_pld_all`
`surface_1493`, `_2290`, `_3595` and `_4195`. The owner accepted these on 2026-12-30, at the sizes in test-status.md. The exception holds for these recordings only, picture by picture.
A picture in which the shadow differs between the two 32-bit builds, or in which another texture is drawn by the client, loses it, and its scene then can't meet O-PIX-4 (4).

| ID | Rule |
|---|---|
| O-DRW-1 | Run to run and between EnB-Next builds, the semantic log is exact: every field, every draw, in order. So too between two backends of one build (1.10: what that means where no shipping build has two, O-PIX-4). **1.10, exception (*owner, 2026-12-29*):** between the 32-bit and the 64-bit transitional client the float fields and `mesh.hash` need not be equal; every draw that differs in one is reported, with its largest difference both as a value and in units in the last place, and attributed; no size is set above which it fails. `mesh.hash` covers a mesh's colours and texture coordinates too, so a difference in it is attributed from the vertices, not from the hash. A difference in any other field is a DIFF and passes only as a deviation the owner has accepted (O-0.6). Two reviewed exceptions of the device comparison apply **only where a log is derived by the shim**: the texture-matrix columns the device never reads (`drawmask.py`) and the skin block's order (rule #37), the second not for the log-only proxy's logs (C-DRW-4). Between two native logs there is no exception; `semdraw.py --exact` applies the first only where one of the two logs is derived by the shim, the second only to draws that both logs mark as `skin`. **1.13, exception (*owner, 2026-12-30*):** one ground texture of `sp_land_pld_all` is compared with a calculated list, below this table. |
| O-DRW-2 | Withdrawn in 1.2; replaced by O-DRW-4. In 1.1: draws paired in order within a layer against retail, floats within reviewed reference data. |
| O-DRW-3 | Floats are compared as bits. The device form's `%.7g` gives 7 significant digits, while a binary32 needs 9 to round-trip: two floats one ulp apart can print the same (one of play1's differences was a stage-1 offset of 0.90000093 against 0.9). So the device form writes the bits beside its decimals (format 2, PR #18). |
| O-DRW-4 | Against retail, draws are paired in submission order within a layer (the semantic log is emitted at the scene layer before any batching). Counts, order, states, layouts, materials and textures compare exactly, and so does how the two layers interleave (*proposed; to build:* #137's reader names it as an omission today). Float fields (matrices, texture matrices, fog and material floats) and the mesh hash are not compared (O-0.7). A multiset per layer is a diagnostic fallback that says where an ordered pairing first parts; it never turns a DIFF into SAME. **1.9 removes 1.8's exception for depth-sorted draws**, with its `sort: depth` mark. One order is excepted (*owner, 2026-12-23*): within one block of skin draws (rule #37), under that rule's own preconditions, the draws may come in another order when they are the same draws, each equal in every field this row compares, with no required field null. A block is a run of consecutive skin draws, marked in both logs at the same places, under one view and projection. The verdict line says how many moved. The order of the blocks, and of every other draw, stays exact. Both logs must mark the block (`skin`, which only the full shim writes): a log without the mark, a native client's or the log-only proxy's, gets no exception. |
| O-DRW-5 | **Verdicts (1.9; proposed).** `SAME` (exit 0): everything compared and equal. `DIFF` (1): something differs. `NOT COMPARABLE` (2): a log is missing, malformed or foreign, or holds no draw; 1.10, proposed: or its `errors` has an entry. `INCOMPLETE` (2): nothing differs, but a required field (`layout`; a texture's `w`, `h`, `form` or `hash`; 1.10: the all-state keys, when one log alone has them) was null; 1.10, proposed: or `unlogged` is above 0, or one log alone has `unlogged`, `ops` and `errors`. `PARTIAL` (3): nothing differs, and only expected omissions were not compared; the last line names each. **Between two native logs:** a `mesh.name` or a texture's `src` that is null on both sides counts as equal when that mesh's or texture's hash is present and equal on both sides, because the hash identifies the content and the name is a label (to build). Null against a value is a DIFF. A mesh hash null on both sides gives PARTIAL. **Against a log the shim derived** the expected omissions are `mesh.name`, `mesh.hash` and `src`, and against retail also the floats; such a comparison never reads SAME. The verdict line prints how many names were null on both sides (to build). Only SAME passes a gate, with the exceptions below, the first for a log a proxy derived. The log-only proxy's log (C-DRW-4) is such a log. PARTIAL against such a log (retail's, P3b's or the log-only proxy's) counts (Q1: *owner, 2026-12-23*), but only with exactly the omissions listed here for that log, shown as `PARTIAL` with their list, and only while the client's own runs are exact (O-DRW-1). INCOMPLETE never counts, except a shot whose only null fields are ones the proxy cannot read and whose draws the owner has accepted, listed by shot and draw (gate G5 (a); *owner, 2026-12-23*). **1.14, for one client only** (*owner, 2026-12-31:* "2. Approved."): for gate G6 the comparison of EnB-Next's `d14eaa86d` (the 64-bit client's recordings; for the job board scenes `sb_jobs_accept` and `sb_jobs_fixed` those of `76a03f7ad`) with the original counts by the table `docs/g6-differences.md` (closed with the gate's verdict), in place of O-DRW-4's demand for equal draws. Only the verdicts DIFF and INCOMPLETE are excepted, and only for what a row of the table names; the tools go on saying them. A row counts only with the owner's acceptance of it, up to its size, and only for the stored recordings at the store commit the table names. A difference without a row, or larger than its row, fails. No later build may use the table (test plan G6). NOT COMPARABLE still fails, and so does INCOMPLETE because `unlogged` is above 0. NOT COMPARABLE is about a pair: a shot that both clients took and whose log is missing or broken on one side. A picture that only one client's scenario takes forms no pair; it is not compared, and needs a row that names it. **A stated exception to O-0.7, for the same rows:** the discrete layers O-DRW-4 covers need not be exact there. **A stated exception to O-0.8 and gate G2** (*owner, 2026-12-31:* "yes to all three"; the first of the three questions was "May your acceptance count where the cause isn't proven?"): both ask for an attributed cause, and a row whose cause is "unknown" or "probable" has none. For those rows of the table, for gate G6 only, the owner's acceptance stands in its place, if the owner was told that the cause isn't proven. For every other client all these rules hold unchanged. No proxy computes a mesh hash yet, so a native one is checked only between native logs (the hash in the log-only proxy, once to build, is withdrawn with C-DRW-4 in 1.15). |

**1.13, one calculated list in O-DRW-1 (*owner, 2026-12-30:* "Yes to all six small differences").** One texture is compared with a calculated
list instead of one hash: the ground of sector 2409 (scenario `sp_land_pld_all`, picture `surface_2409`), when the client works out its horizon
table itself. The client then reads one 16-bit value that is never written, a defect of the 2002 game that is kept (EnB-Next's B-30). It reaches
six points on the edge of the ground texture, by at most one step of 256 in each colour.

- The list holds the result for each of the 65,536 values, with every other input unchanged: 14 hashes for the 64-bit client and 14 others for
  the 32-bit clients. It is the file `tools/harness/groundb30.json` with the SHA-256
  `618aaf2fa69d8d0ba9d3126ace8c6eb7ba9df0a7bf0340f8ccc20dafc02a6998` and no other; the file comes with TestBench #204. It was calculated for
  EnB-Next `d14eaa86d` and holds for `76a03f7ad`, whose height and light code is the same.
- The texture passes if both hashes are on the list of the same client. The verdict then names both and says that it is SAME by the
  list. Every other field of the log and the picture are compared as before.
- A new run must have the table it worked out. The table must fit one value, and that value must give the hash in the log. Otherwise the run
  fails. Only a stored run whose folder keeps no table is excused from this.
- *How far it is proven:* all 14 hashes of the 64-bit client came out of a running client, one found and 13 with the value set by a debugger. Of
  the 32-bit list one was seen; 13 are calculated only.

No other texture, field or picture is covered, and nothing against retail. The list changes only with the owner's approval. A client whose height
or light code changes needs it calculated and approved again.

**Evidence for removing the depth-sort exception.** The client turns the engine's sorter off
(`WW3D::Enable_Sorting(false)`, `main_client.cpp`). In the default set, 18,252 draws of retail and
`next-transitional-6de744a8`, paired by position, are the same draws in the same order. In the wide set, retail against
EnB-Next's P3b build, 241 shot pairs taken at the same frame show none reordered. The 19 scenarios whose other 99 pairs
were taken at different frames ran again. 17 of them, with P3b on retail's input schedule where its own differed, give
129 pairs at the same frame. In 7 of these, the five draws of one skin block come in another order (`sb_buysell` 2,
`sb_jobs` 1, `sb_jobs_fixed` 3, `sb_vendor` 1); no other draw moved. 19 other pairs of the 129 differ, not in order but in
their draws (`login_typed` 17 times, 40 draws against 38; `sb_rooms`' `term_web`, 50 against 52) or in a texture's form
(`sp_combat`'s `fighting`). That order is attributed (O-0.8): the engine puts
skin meshes into a texture category by a checksum that hashes heap addresses, so retail itself draws them in one of two
orders, with equal pixels ([determinism census](determinism-census.md), "The station's skin draws"). It is no depth
sort: the draws are opaque and write depth. `sb_manufacture` and `sb_manufacture_make` ran with P3b's manufacturing
fault fixed (`431bb0017`). `ts_account` and `ui_account` cannot run on retail's schedule, because P3b has no account
pages. On schedules of their own (48 shots, evidence for order alone) no draw that both clients make moved, but for the
code and registration pages, which P3b lacks.

### 13.4 Pixels (pixels) and audio (audio)

| ID | Rule |
|---|---|
| O-PIX-1 | Shots are compared exact to the pixel, run to run and between clients of one build (`baseline.py:shot_exact_diff`, with `shot_mask.txt`'s rectangles only). **1.10, proposed (stricter):** two runs of one client (the same name, whatever the build) are compared without the rectangles; these count only between two different clients, and where a run does not say which client it is of (TestBench #191, merged). |
| O-PIX-2 | Withdrawn in 1.2; replaced by O-PIX-3. In 1.1: against retail, the store's spread metrics (`noise.json`, `ssim.py`) learned from retail's own runs. |
| O-PIX-3 | Against retail, a client whose renderer or arithmetic is its own differs in pixels by design (O-0.7). Its shots are judged only once its draw log's discrete fields are exact against the same reference, with per-scene tolerances that are reviewed, attributed (rasterization rules, filtering, gamma) and kept as reference data in the store, never fitted to make a scene pass (test plan G6). The old method's metrics (`noise.json`, `ssim.py`) may serve as such reference data only under that review. **1.9:** unchanged for a client that draws through D3D8 with arithmetic of its own. For a client with a renderer of its own it holds until O-PIX-4's conditions are met. **1.10, in plain words (no change of meaning):** until then the game pictures of such a client, `next-transitional-x64` included, **are judged** by this row. No tolerance is stored for them, so today none can pass. A table of picture differences is information, never a pass. |
| O-PIX-4 | (The scene as the main pixel comparison, Q4, and that game pictures are then never judged, Q6: *owner, 2026-12-23*.) A client with a renderer of its own is compared in pixels with the D3D8 renderer of the same client on a controlled test scene, cell by cell (test plan G6 and RD-07 have the rules). It takes O-PIX-3's place only once the semantic draw log carries `mesh.hash`, `lights`, `material`, `bump`, `viewport` and `target`, and they are compared. That is met only when a later contract version defines each field; null in a native log keeps the verdict from SAME; coverage uses the native logs too. From then on that client's gameplay shots are compared exactly with its own runs (O-PIX-1) and, against retail, through the draw log (O-DRW-4); their pixels against retail are reported, not judged. **1.10 (proposed): the conditions one by one.** (1) Each field is defined: `mesh.hash` in 1.9, the others in section 13.3. (2) The client under test writes them. (3) `semdraw.py` compares them. (4) The gameplay scenes' logs are SAME between the two renderers, the 64-bit client's own logs of the same scenes agree with them under O-DRW-1 (its exception included), the verdict line says the all-state keys were in both, what the log does not hold is accounted for (section 13.3), and gate G6's coverage was judged from such logs. **1.13 (*owner, 2026-12-30*):** for the two recordings of the frozen client, small differences may be named by their size, under the named exception below this table. (5) The 64-bit client's own renderer, as it ships, has drawn every cell of the scene, and its captures pass G6's thresholds against the D3D8 captures, seeded faults included. The log cannot replace (5), because a fault inside the renderer leaves it unchanged. All five must be met and recorded in test-status.md; this text meets only (1). **The two renderers of one build (*owner, 2026-12-29*):** EnB-Next's 32-bit client has only D3D8 and its 64-bit client only SDL_GPU. So the pair is two 32-bit builds of one revision, with one compiler and the same options, that differ in the renderer alone: the client as it ships, and a test build with SDL_GPU, linked from the same object files but for the renderer's, made for this comparison and never shipped or stored as a reference. That build must first show that it runs and writes the log; until then condition (4) cannot be met. The 64-bit client is compared with that test build, as part of (4): the discrete fields exact; the float fields and `mesh.hash` reported, and each draw that differs in them attributed (O-DRW-1's exception). The owner's word of 2026-12-25, that the 32-bit client gets no new renderer, stands: this test build is a tool, never a client for players. It ends with the 32-bit client and D3D8. Later renderer changes are then judged by the client's own exact baselines and by the stored D3D8 captures of the cells. **1.15 (*owner, 2027-01-01*):** EnB-Next removes the 32-bit client, that test build and the D3D8 renderer. From the merge of that removal on (its date is in test-status.md) no new pair is made. The stored D3D8 captures are EnB-Next's `tests/gfx/d3d8_pictures`, 790 pictures whose `manifest.json`, as committed, has the SHA-256 `463fd0e5935b73404aee25b0baa5af27b525ec4596a2d0d21b53666c8d712044`. They stay as protected evidence. Adding, changing, replacing or removing a picture or an entry of the manifest needs the owner's approval and a TestBench integrity review; so does changing a stored cell so that its picture no longer applies. **What later builds are held to** is the 64-bit client's own stored pictures of the cells (test plan G6, the extra reference), on a new driver of the same card too (*owner, 2027-01-01*, asked by name: "May the new renderer's own pictures become the reference for later versions?" "yes"). On another card neither set gives a verdict; what judges there is open. A picture that differs fails until its cause is found, and it is then repaired or accepted by the owner (test plan section 7.2). To build: today `gfxjudge.py same` refuses another driver version and `gfx.sdl.stored_d3d8` is skipped there. Until that is built, a new driver has no verdict, and that is reported as not judged, never as passed. That shows that nothing changed, not that a picture is right. **What Direct3D 8's pictures can still say:** they are used beside it where they can give a verdict, and a miss there is a failure too. They give one only for pictures from the card and driver in their manifest (GeForce RTX 3060 Ti, 32.0.16.1088). On any other the comparison is information, never a pass. `gfxjudge.py judge`, `planted` and `own` need both renderers' pictures from one program, so they can't judge a later build until `gfxjudge.py` can read this set beside that build's pictures (to build, with its own integrity review). Until then EnB-Next's `gfx.sdl.stored_d3d8` compares, with its limit of one step, also in the cells that gate G6 calls exact (on that card and driver the comparison to the byte with the client's own pictures covers those), and TestBench checks its output. That is no new verdict of gate G6. **A new cell** has no D3D8 capture. It is exact where its answer follows from Direct3D 8's written rules. Otherwise it is reported as not judged by Direct3D 8 and never counted among the cells that pass G6; the owner may accept its picture as the client's own reference (test plan section 7.2). To build: until the tools accept a cell without a Direct3D 8 picture, and compare the older cells of a changed cell file, no cell is added. **`next-portable`**, and any other client for which no pair of builds as above was compared: how it meets condition (4) is open and needs a later version. Until then it does not pass by this row. `next-transitional-x64` met condition (4) through that pair (gate G6, 2026-12-31); a later build of it is judged as said above. |
| O-AUD-1 | The C-AUD-4 items are compared exact, with their frames, in every comparison. |
| O-AUD-2 | The C-AUD-4 values are compared exact, with their frames, within one client: run to run and against its own earlier baseline (O-0.2). Against retail, the integer settings and an item's position and length are discrete results of the client's arithmetic, so a difference is fixed or attributed (O-0.8); the 3D floats are not compared exactly against retail (O-0.7). Built: the store's audio summary schema 2 (PR #81); a declaring build (`next-transitional`, `next-portable`) against retail or client-exact has its 3D floats left out and said so (`baseline.py:floats_across_clients`), while client-exact against retail, and a client against itself, compare them. The stored references `next-transitional-c70ae740` and `retail-249f8524` hold the values (re-captured, `baselines-det` 51dbc67). |
| O-AUD-3 | **Intended audio differences (1.9; proposed).** Sounds that a client plays differently from retail on purpose once it no longer plays through Miles. Each is an entry in a reviewed table (O-0.6, 4), under the rules and groups below. A covered difference is reported, never plain SAME. Every other difference stays a DIFF. |

**1.13, named exception to O-PIX-4 (4): small differences named by their size.** O-DRW-1 asks for a cause for each draw whose float fields
or `mesh.hash` differ. The exception is for one pair of recordings, the 32-bit SDL_GPU test build and the 64-bit client, both of EnB-Next
`d14eaa86d`. Of their 76,709 draws 38,568 differ in a float field or `mesh.hash`; in 34,499 of these the matrices or the mesh differ, in the
other 4,069 only light, texture matrix or material. Every discrete field is equal, except the content hash of one texture in each of 14 of the
437 logs, which 215 draws use. The owner accepted these separately, and this exception does not cover them: the ship's picture in
`starmap_open` (*owner, 2026-12-29:* "Yes to all, start the recording tonight") and the ground, the ship's shadow and a hidden digit in 13 logs
of `sp_gate` and the landing scenes (*owner, 2026-12-30:* "Yes to both"). "Shift" is the distance on the screen between the two clients' corners of the same number.

- (a) *Up to one pixel* (*owner, 2026-12-30:* "Yes to all six small differences"). Draws whose corners shift by at most one pixel may be given
  the cause "rounding" by that size instead of by tracing: 32,406 draws. Half of the measured draws shift by less than 0.001 pixel, 61 by more than 0.5.
- (b) *Above one pixel,* these eleven draws and no other:

  | Scene, log | Draws | What | Shift | Cause | Owner |
  |---|---|---|---|---|---|
  | `sp_dock`, `at_station_03678` | 101 | one draw of ice particles; 14 of its corners shift by more than one pixel | 2.5 px | taken as rounding, not traced | 2026-12-30, the same answer |
  | `sp_dock`, `at_station_03678` | 62, 64 | the station's hull; 6 corners each | 1.05 px | taken as rounding, not traced | the same answer |
  | `sb_rooms`, `aim_analyze_07950` | 133 | a name label, set to whole pixels | 1 px (1.000003) | rounding | 2026-12-30: "The contract is approved" |
  | `default`, `w_symbolchat_closed_29496` | 176 | an engine trail whose corners come in another order | measured 1.7 px; 0.85 px to the nearest corner | the order; not shifted | the same approval |
  | `default`, `play6_s2_p27_36194` | 121, 122, 123, 124, 126, 128 | the wormhole's sparks | 49, 209, 72, 359, 997, 2,530 px | **not traced, and not called rounding**: they stand at other places | 2026-12-29: "Yes, the wormhole sparks may stay"; the sizes: the same approval |

  The sparks' numbers are no visible way of a spark. A corner is compared with the corner of the same number, also when that one is
  outside the picture (draw 128 has one corner on the screen). All shifts here count the corners on the 64-bit client's screen; with those on
  either client's screen draw 126 has 2,243 instead of 997.

  Five more draws of engine trails, all in `default`, have their corners in another order, as draw 176 has: `w_skill_info_27671` draw 206,
  `w_skill_info_closed_27776` draw 220, `w_equip_details_28653` draws 255 and 566, `w_symbolchat_29328` draw 155. 42 of their corners are on the
  screen in one client only and have no shift; the nearest corner of the other client is at most 0.86 pixel away. They count under (a) (*owner, 2026-12-30:* "The contract is approved").
- (c) *What the shift does not measure* (*owner, 2026-12-30:* "The contract is approved"). It says nothing about depth, light, texture matrix, material and the
  colours, directions and texture coordinates of a mesh, neither in the 4,069 draws nor in the others. Differences in them may be given the cause
  "rounding" up to these limits, the largest that were measured, rounded up:

  | Field | In the 4,069 draws | In the 34,499 draws |
  |---|---|---|
  | depth on the screen (0 to 1) | equal | 0.00023; the ice of (b) 0.0004; the sparks of (b) not limited (up to 0.32) |
  | light, direction | 9.0e-8 | 0.0002 |
  | light, position (game units) | 0.016 | 0.016 |
  | light, colour (1 = full) | equal | 0.0002 |
  | texture matrix | 7.4e-6 | 0.00025; one draw 0.999999, a coordinate that wraps at 1 (`sb_rooms`, `launched_30614`, draw 89) |
  | material, colour (1 = full) | 6.0e-8 | 9.0e-8 |
  | mesh, colour of a corner | equal | 3 steps of 255 (147 draws: ice particles and water) |
  | mesh, direction of a corner | equal | 0.00044; in 25 draws up to 1, all with lighting off, so it has no effect |
  | mesh, texture coordinate | equal | 2.0e-6; the name label of (b) 0.0079 |

*What stays unknown.* 2,082 of the 34,499 draws have no corner on the screen, so their shift on the screen is unknown. The exception covers
them as untraced, not as rounding (*owner, 2026-12-30, the same answer*). And a real fault that moves a draw by less than one pixel would
not be noticed by (a).

*The logs.* The 64-bit logs are those of `next-transitional-x64-b052ad3d`, but for `sp_flight`: its steering follows the frames, so the
64-bit client ran it again on the input times of the 32-bit run. That run and the logs of the SDL_GPU test build are not in the store. They
are kept on the test PC in `C:\EnBDevelopment\baselines-kept\o-drw-1-d14eaa86d`, with the list of all differing draws. Its checksum list
`SHA256SUMS-logs.txt` has the SHA-256 `b902173e85e15deb62de2067b13958708ab08feecdeafd8ae7bf462918082ab3`.
**1.15:** these logs (725 MB with the list and the vertex data) existed once, on the test PC. A second copy, checked against the folder's checksum lists, is made before the code is removed: the logs, the list and the checksum lists in the private store (*owner, 2027-01-01*: "yes"), the vertex data, which are the game's own shapes, on a second machine of the owner's and in no repository.

*Later builds.* **1.15: this paragraph has ended with the 32-bit client;** later builds are compared with the 64-bit client's own stored recordings (O-DRW-1). Until then: the exception also holds for a later build of the same client if both the 64-bit client and the 32-bit SDL_GPU test build of
that revision give, in every scene, logs equal to these in every field. The ground texture of `sp_land_pld_all`'s `surface_2409` counts as
equal here if it is on O-DRW-1's calculated list for that client. For the two scenes recorded again because of the job board's repair
(`sb_jobs_accept` and `sb_jobs_fixed`), "these" are the logs of EnB-Next `76a03f7ad`, kept in the same folder. In them only the log
`jobs_accepted` is new. One of its draws differs between the two clients, in the last bit of two depth numbers, and no corner shifts.

It covers no other recording, build or scene, and no discrete field. A new recording needs its causes traced, or the owner's word again.

**The groups of O-AUD-3.** Groups 1 to 3 are Q4, group 4 is Q12, group 5 the owner's later answer (section 15): *owner,
2026-12-23*.

| Group | Applies only when | What may differ | What the client's log must show |
|---|---|---|---|
| 1. 12 float WAV files that Miles refuses | the reference's log shows the sound refused | the items and values of a sound that plays, which the reference does not have | the entry's length and native rate, and the model's positions |
| 2. Three variable-rate MP3 files (`a51_t000_mix_1`, `a51_a000_mix_1`, `a51_b000_mix_1`) | the reference holds Miles' length from the entry | the length, the positions, and the frame of its `end`, `stop` and `close` | the entry's decoded length exactly. Acceptance and rate may not differ |
| 3. `tadao_laugh_sound` (`ad_tada_tag.mp3` at pitch 0.75) | the reference logged rate 0 | the rate and the positions. Its end may not move: the length is the same | the entry's rate for pitch 0.75 exactly |
| 4. Exact seeks in an MP3 | - | nothing: EnB-Next reports that it changes no logged value | as the reference. The difference is only heard |

**Group 5. Slowed sounds play to their end** (*owner, 2026-12-23*; EnB-Next #144). Applies only when the client is an
EnB-Next build from #144 on, through whatever sound library it plays, and its log shows the sound at a rate below its
native rate for at least part of the time. The group is defined by the rate, not by a list of files.
- What may differ from retail: the frame of the sound's natural `end`, with the `stop` and `close` that follow from it,
  and the position logged there; and the position the sound is sought to when it gets a voice back or resumes after a
  pause.
- What the log must show: the sound's own position is the sum of virtual time x min(1, rate / native rate) over its
  stretches of constant rate. The natural end comes at the first sound update at which that position is greater than the
  length. A new rate counts from the last sound update before the change, so the end may lie off the exact sum by at most
  one frame for each change of rate; the time lost is rounded up to a whole ms. A sound never slowed ends as in retail.
- While a sound has no voice its rate is not in the log. Such a sound is checked again from its next logged seek on.
- A sound that repeats for ever has no natural end; for it only the seeks may differ. This includes `tadao_laugh_sound`,
  whose end stays as group 3 says.
- Not covered, but attributed (O-0.8): what follows from the later end, such as another sound's voice, a slowed sound
  that gets a voice back after the point where it was over before (its extra `open` and `start`), a room's loops and
  loads, queued sounds, and the state log's `audio` count.

Two more intended differences of EnB-Next have no group: Master Audio off silences every sound at once, and a spoken line
that nobody can hear runs on and ends in time (EnB-Next's ledger, 2026-12-23). Where a scenario reaches one, it is
attributed under O-0.8.

The rules for the groups:

- **An entry** (groups 1 to 4; group 5 is a rule and has none) names the sound's content `hash:size`, its logged name, its group, the expected values, the reference clients
  it holds against (retail, client-exact) and the ledger row. A value other than the expected one is a DIFF.
- **Positions and ends.** Every position equals C-AUD-5's model computed from the entry's length and rate and the logged
  start, seeks and loops (group 5: from its own rule). **For retail, client-exact and EnB-Next builds before #144, the natural end uses the length alone, not the rate:** the game ends a sound itself, at the
  first sound update at which the virtual time since its start (paused time left out; from the sought position, once per loop) is past the
  length (EnB-Next's `transitional/wwaudio/AudibleSound.cpp`, `Update_Play_Position`). So a slowed sound ends before its
  last sample, with a logged position below its length. Retail does the same: in 39 of its logs, all 257 pitched 2D
  sounds and streams that were not cut short, and for which the two rules differ by at least 60 ms, ended on the length
  (working runs, 9 files). Where the natural end moved, the `stop` and `close` that follow from it must fall on
  the frame this rule gives; any other frame is a DIFF. Where it did not move, a different frame is attributed. (Group 5
  keeps its tolerance of one frame for each change of rate.)
- **Which client may use it:** groups 1 to 4, only one whose log header names a library other than Miles (`real`, C-AUD-7). A build that
  plays through Miles, and client-exact, never can. Group 5 names its own clients.
- **Never between builds of one client** (O-0.2; O-0.6, 2): a baseline that plays such a sound is re-baselined (test plan
  7.2).
- **Fails closed.** A stream is logged by file name (C-AUD-2), so the harness checks that file's content in the game data
  against the entry. Without the game data, or without the log line an entry needs, the comparison is NOT COMPARABLE.
- **Other pitched MP3s.** EnB-Next's M5 plays every pitched MP3, and its notes call `tadao_laugh_sound` retail's only one.
  The entry is for that file at that pitch alone. Any other is a DIFF to attribute.
- **What follows from a covered difference** is not covered: another sound that loses its voice, or the state log's
  `audio` count in those frames. It is attributed (O-0.8).
- The counts 12, 3 and 1 are EnB-Next's; TestBench has not recorded a check of its own. The table's hashes come from game
  files and are kept in the private store.

### 13.5 Load events (core)

| ID | Rule |
|---|---|
| O-EVT-1 | Load and write events are compared per frame, as multisets: (NAME casefolded, ok or missing, SIZE, HASH) for each `load:` line and (TARGET casefolded, ok or failed) for each `write:` line, run to run and between clients alike, against retail too. A NAME may be an absolute host path only for a direct open of a file named on the command line (section 9.1, NAME); such a NAME, an `abs:` SRC and an `abs:` TARGET are compared by their last path component, and every such occurrence is reported. A load from a writable root is compared as section 9.1 says. A client logging probe lines (C-EVT-6 (a)) is compared on the events the harness derives from them (`loadevents.py`). Where a session's last scenario ends: O-EVT-4. |
| O-EVT-2 | Within one client (run to run, and between builds of one client; `next-transitional` and `next-transitional-x64` are one client here), SRC is compared too: the same multisets with SRC added. |
| O-EVT-3 | A client that logs load events (C-EVT-6 (b)) has its probe layer reported NOT COMPARED: its `CreateFileA` lines, which the shim still logs, are neither compared nor derived into events. Which binding a client logs is its declaration (C-DCL-1 `"file_events"`); a binary under the shim writes none, so the harness takes it from the run's event log (appendix A, "File events (interim declaration)"): the transitional client's step-1 build, which logs through `D3D8Shot_Event`, is binding (b). |
| O-EVT-4 | **The end of a session's last scenario (1.9; proposed; Q2: *owner, 2026-12-23*).** A scenario's load and write events are those stamped from its `frame_start` up to the next scenario's `frame_start`. The last scenario, also the only one of a session, has no next one; today it runs on into the frames the client draws while the harness kills it. It ends at **the last common frame L**: an event stamped with frame F is compared when F <= L, and a difference there is a DIFF, also after `frame_end`. L is the smaller of the two runs' last frame-record rows and never less than the last `frame_end`. The events after L are reported, not compared. How L is found, and when it is not used: below. |

**How the end is found (O-EVT-4, O-NET-5).** The steps are taken in this order; the first that applies decides.

1. **Expected crash.** Both sessions ended in the crash their last scenario expects (`expect-crash`), and every earlier
   scenario gave a result: nothing is bounded.
2. **The frame records are sound.** The record is `detclock_frames.txt` (C-FRM-4), whose rows are written and flushed one
   per frame point. A complete row ends with a newline and starts with N and `virtual_ms` to three decimals; the shim's
   has all nine columns. The rows count 1, 2, ... without a gap. One cut-off last line is ignored and reported if it comes
   after the last `frame_end`. Anything else: NOT COMPARABLE.
3. **Both runs are complete.** Each run gave a result for every scenario it started, and its last row is not below its own
   last `frame_end`. Else: NOT COMPARABLE.
4. **The runs had not parted.** Their scenario frame ranges are equal, and so is `virtual_ms` in every row up to L. Else:
   DIFF, naming the first such scenario or frame, and every event is compared without a bound.
5. **What lies after L.** Each such event has L < F <= its own run's last row + 1 (the frame being drawn when the client
   died), and the stamps never go back in the file. For the gate record, L <= FRAMES <= its own run's last row, and FRAMES
   never goes back. These are reported: the verdict line gives L, each run's last row and each run's count. A stamp that
   breaks this rule is a DIFF; it is never dropped.

"Nothing is bounded" and "without a bound" mean that every event is compared as in 1.8. The same end holds for the probe
lines of two clients that log them (C-EVT-6 (a)) and for the derivation's `!` findings: up to L as in 1.8, after L
reported. Events of real-time threads (`/t` stamps) have no dependable frame and are never bounded. A comparison without
`e2e.log` (`loadevents.py compare` on two files) has no bound. **Never bounded:** health (barrier timeouts, given-up holds,
late steps, lost gate bytes) and `CRASH` lines.

**Why the last scenario needs an end.** The harness ends a session with `taskkill /F` (C-PRC-10), and each run draws a
different number of frames before it dies. In one pair of `sb_talk` (m3c-ceac8038f, `frame_end` 6838), run 1 reached
frame 6897 and logged a load at 6891; run 2 was killed at 6869. That read DIFF. In the default set (`frame_end` 37558) a
gate row at FRAMES 37596 is in a run that reached frame 37604 and not in one that died at 37571.

In both cases the shorter run never drew the frame in question.

**What the bound could hide.** Only what a run did after the last frame both presented, a few dozen frames at the end of a
session. That includes a client that hangs right after `frame_end`: what it did in the frame it never finished is
reported with its count, but it does not fail the run.

**Evidence.** Measured for this version on 107 pairs of EnB-Next's working runs (67 native, 40 through the shim): in the
7,640 frames both runs drew after `frame_end`, the 93 load events and the 78 gate rows are all equal. The only
differences after `frame_end`, in one pair for the load events and three for the gate rows, lie past L. In 44 retail pairs
(most of them stored) the 665 common frames after `frame_end` hold 18 probe lines, all equal, and no gate row.

A trial of the five steps on 124 stored and working pairs (load-event stamps and frame records): 116 are bounded, 2 end in
the expected crash, 2 had parted (ranges; `virtual_ms`), and 4 are NOT COMPARABLE. In all 241 runs the stamps never go back
and none lies past the last row + 1. The 4 are the pairs of two superseded references, `next-transitional-7658cc59` and
`next-transitional-6658b8dc`: their frame records stop at 37,500, below `frame_end` 37,558, because the proxy did not yet
flush each row (PR #70).

**The alternative (Q2)** is to end the last scenario at its `frame_end`, as O-STA-4 does for the state log. It is simpler
and hides more: every difference after the last step, also in frames both runs drew. No known case needs it.

**Why the state log keeps `frame_end` in 1.9.** O-STA-4 is an approved rule that no known case asks to change, and its
bound also covers the writer's notes (O-STA-5) and matches the audio log's cut (C-AUD-4). Moving it to L would be
stricter, and the measurements favour it: the state lines are equal in all 7,640 common frames above. But for retail only
five pairs with a state log, 35 common frames, could be measured (equal too). Recommended: measure more retail pairs, then
move O-STA-4 to L in a later version, with the audio cut looked at in the same step.

### 13.6 Movies (in no profile; proposed)

| ID | Rule |
|---|---|
| O-MOV-1 | Between runs of one client, and between its builds, the movie logs are exact: every line in order, with its client frame, movie frame number, hash and fields (`i` left out). A run asked for this comparison without a log is NOT COMPARABLE. **When it is a gate** (proposed; Q9: *owner, 2026-12-23*): for a build with a movie player of its own (EnB-Next's Phase 5 step M6) always. A build that still plays through Bink is judged by O-MOV-2 and O-MOV-3 (gate G5 (d)); a difference between two of its runs is a DIFF, reported and explained, because Bink's own clock is real. |
| O-MOV-2 | **The picture.** Every logged hash equals the `rgb565` hash of the same movie frame in the manifest of an offline decode by the game's own Bink (`bikref.py`, TestBench #142, merged). The `open` line's `w`, `h`, `frames`, `rate` and `rate_div` equal the manifest's. No tolerance, for another decoder too: FFmpeg's planes equal Bink's, and Bink's colour rule is known in integers for all 2^24 inputs. This replaces the test plan's PSNR. |
| O-MOV-3 | **The schedule against retail.** The sequence of (client frame, movie frame) at each change of the presented picture equals retail's, which is derived from the shim form: at each present, the last `copy` of that client frame that answered 0, as (`n`, `hash`), and an entry only when it is another than at the last present. A `copy` that failed is no picture and is reported. |
| O-MOV-4 | **The last frame. *Gap:*** whether retail ever shows the movie's last frame is being checked and is not decided here. EnB-Next's M3 presents frames 1 to 1,151 of 1,152 and closes with `n` 1151. Its movie notes say the last frame was never shown; for retail that is unproven. Until retail's log exists, nobody claims O-MOV-3 at the movie's end. Also not observed on retail: a movie that fails to open. |
| O-MOV-5 | **The sound** is not in this log, nor in the audio log or the state log's `audio` count (Bink plays it outside Miles), so what the player hears of a movie in the game is checked by no log. FFmpeg's decode is accepted as faithful to Bink's although some samples differ (Q4: *owner, 2026-12-23*). A client's decode is checked offline, as 32-bit float samples. **On one platform:** equal, sample for sample, to a reference recorded on that platform with the same FFmpeg version, which is recorded with it. Each recorded reference states its largest and mean difference from Bink's own decode. A new FFmpeg version whose figures are larger needs the owner's approval. **Between platforms** (Q10: *owner, 2026-12-23*): the same number of samples and offset 0 exactly, and no sample further apart than 1/64 of a 16-bit step. EnB-Next measured at most 1/128 (0.0078) on macOS arm64 against the other builds, and supposes that Apple's `sin` and `cos` in FFmpeg's tables cause it, unproven. **The bound was chosen after that measurement**, so it does not test the measurement; it only catches something worse later. |

**Harness state.** `bikref.py` is built. `movielog.py` (#141, merged) reads the shim form only: reading the native form,
O-MOV-3's derivation and a native `check` are to build.

**Evidence, and a difference between equal runs.** Read for this version from the logs of EnB-Next's native builds, which
still play through Bink: in `_det_idle` of m3c-ceac8038f all 1,151 pictures equal the offline decode, and both runs give
the same frames. In two runs of m3c-ceac8038f (`sb_talk` run 1 and `ts_account` run 2) movie frames 2 to 4 still show
frame 1's picture and frames 6 to 8 frame 5's; the other run of each pair does not. The movie frame numbers and their
client frames are equal in both pairs. That is 2 of the 94 logs read for this version; TestBench's coordinator confirmed the
same two among 101.

*Supposed cause, not proven; retail to be checked:* Bink decodes on its own real clock and, when it is late under load,
leaves out the picture but not the count (EnB-Next's explanation). So the movie logs of a build that still plays through
Bink can differ between runs that are otherwise equal. Nothing is allowed for it: such a pair reads DIFF. Whether
retail's log shows the same, with Bink's clock virtual under the shim, is not known; no retail movie log was read. If it
does, O-MOV-3's reference needs an answer of its own before it is used.

## 14. Conformance

A client claims contract v1 with a set of profiles when it passes the checks of those profiles. Each run uses
`--det` and its own instance. "Exact" means `baseline.py compare-runs` reads SAME for every scenario with no layer
NOT DECLARED or NOTHING COMPARED (no declared deviation can apply between runs of one build, O-0.6), and `detrun`'s health line reads no barrier timeout, no gate byte lost, no late step
and no given-up hold. For the native client the command is
`python tools/harness/detrun.py SCENARIOS --retail 0 --ours 3 --exe <portable exe> [--testserver SCN]`
(three runs compared pairwise, `detrun.py:comparison_pairs`).

T-CORE-1 to T-CORE-3 play the start-up movie (`_det_input` waits through it for the login page), so a client without
movies starts at T-CORE-0. **How the movie is skipped.** Retail has no argument or setting for it: WinMain adds the
movie task unless it takes the purchase path, which also leaves out the debug message server (the EnB
reconstruction's `app/main/main_client.cpp`), and the only skip is a click 3000 ms or more into the movie
(`MovieTaskClass::Handle_Input` 0x76C5A0), which `_login.scn` repeats until the version check. A native client skips
it with `ENB_NO_MOVIE=1`: the movie task is not added (proposed). The scenario file is not added in this version: it
needs a client that can run it (the shim can only skip by a click, which T-CORE-3's input covers), so it is written
with EnB-Next's first core run.

| ID | Profile | Scenarios | Pass |
|---|---|---|---|
| T-CORE-0 | core | `_det_idle_nomovie` (written, TestBench #129): the login page with no input and no start-up movie: `wait-event msg 'Server initialized & ready to go'`, then `wait-event proxy` on the login page's `load: fa_fe01a.ini = ok ...` line, then `alive` past fixed frames (`D3D8SHOT_FRAMES`) on the login page | As T-CORE-1. The control for a client without movies (EnB-Next has no Bink before its Phase 5) |
| T-CORE-1 | core | `_det_idle` with `D3D8SHOT_FRAMES` at its census frames (30 ... 3000) | The frame record is equal at every frame. The event logs are equal (tick column removed). The shots are taken at their frames. |
| T-CORE-2 | core | `_det_login` (fixed frames 3000, 4606, 4650, 4700, 5000) | As T-CORE-1, through the login page. |
| T-CORE-3 | core | `_det_input` (queued clicks, keys and shots on the login and account pages) | As T-CORE-1, and the `@F input:` lines of the stamps file are equal. |
| T-CORE-4 | core | the scenarios of T-CORE-1 to T-CORE-3 and T-NET-1, four at once (`--parallel 4`) | Each run is exact against the serial runs. `deskguard` reads untouched (no foreground, focus, capture or clip, and no window on a monitor). |
| T-NET-1 | network | `ts_charselect`, `ts_charcreate`, `ts_account` (`--testserver`, gate on), 3 runs each | Exact, including every message both ways (masks only), and `logcmp.py --time` equal. |
| T-NET-2 | network | the default set (26 scenarios) on `--testserver replay`, 3 runs | Exact, every pair. |
| T-STA-1 | state | T-NET-1 and T-NET-2 with `ENB_STATE_LOG` | The state logs are exact. |
| T-DRW-1 | draw | T-CORE and T-NET runs | The draw logs are exact (the semantic form for a native client). |
| T-AUD-1 | audio | T-CORE-2, T-NET-1, T-NET-2 with `--audio`; for a native client with its own log (C-AUD-7) | The audio items are exact, with frames; their values exact within the client (O-AUD-2). |
| T-PIX-1 | pixels | every run above | The shots are exact. |
| T-HST-1 | core (C-HST-7) | T-CORE-1 to T-CORE-3 and T-NET-1, one build run on two of its platforms | Exact against each other in every declared layer. Proposed: it needs a second platform (test plan C18). |

The shim's own record for retail and client-exact meets core, network, draw (device form), audio and pixels:

- retail against retail is 26 / 26 SAME on the default set, serial and with four clients at once;
- `ts_*` are exact within one path;
- `_det_idle` and `_det_login` are equal;
- the measurements are in determinism-census.md and test-server.md section 11 (the current figures: test-status.md).

Comparison with retail is not part of conformance. It is the oracle layers' report (section 13); its current figures
for each client are in test-status.md.

**G4 dual-binding equivalence on `next-transitional` (Phase 4).** Before SDL3 replaces Win32 clocks, input or the
window, the same x86 transitional binary is launched in two clean modes — `--binding shim` (no `-HARNESS`, proxies
copied in) and `--binding native` (`-HARNESS`, **no** proxy DLLs copied in; the two are never mixed in one process, the log-only proxy of C-DRW-4 was the only exception until 1.15) —
across `T-CORE-1..4` and `T-NET-1..2` (`T-CORE-0` / `_det_idle_nomovie` is a native-only 3-run self-exactness check,
since the shim has no `ENB_NO_MOVIE` switch). In Phase 4, native declares `core`, `network`, `state` and `pixels`
(`draw` and `audio` are omitted and report `NOT DECLARED`, C-DCL-4; from 1.9 it may declare `audio`, C-AUD-7). For 1:1
parity across bindings:

- **Load-event emission start:** `-HARNESS` config, user-root confinement and the virtual clock initialize at process
  entry (C-ACT-4), while native `load:` / `write:` event-log emission starts at `WW3D::Init` (matching the shim's
  `D3D8Shot_Event` resolution point).
- **Compared columns / fields:** `detclock_frames.txt` compares `(N, virtual_ms)` only (shim hook-diagnostic columns
  2–8 are excluded; the end of a session below); `hold.txt` is checked in each run, not compared (below);
  `detclock.json` compares native `spin_advances` and `spin_frames` against shim `detclock.json` `spin_advances` and
  `detclock_frames.txt` column 5 (0-based); `gadgets_ID.txt` compares `INDEX`, `LIST`, `ID`, `BITS2C`, `ROBJNAME`,
  `TIPNAME`, `TIPTEXT`, `LABEL`, `FRONT` and `HIT` (excluding pointer/vtable columns `PTR`, `VT`, `IFACE`, `IFACEVT`,
  `ROBJVT`); `detnet_gate.txt` compares `(frame, virtual_ms, cumulative_sent_bytes, protocol, per-connection_byte_counts)`
  with OS-assigned ephemeral local ports normalized to first-seen per-protocol connection IDs, up to O-NET-5's bound.
- **The end of the frame record (1.9; EnB-TestBench#135, built in PR #134).** When both runs are complete and their
  scenario frame ranges are equal, `detclock_frames.txt` must number its frames 1, 2, ... without a gap and reach the last
  `frame_end` in both. Every frame both runs hold is compared, those after `frame_end` included. Only the number of frames
  past the shorter run's last may differ, and it is reported. A session that ended in its expected crash, a cut-off last
  line and an incomplete run are treated as in O-EVT-4's steps (to build: `g4cmp.py` has no case for the crash and reads
  DIFF where those steps read NOT COMPARABLE). Q7: *owner, 2026-12-23* (PR #134's text
  records an earlier approval, of 2026-12-21).
- **`hold.txt` (1.9; proposed; EnB-TestBench#135; Q3: *owner, 2026-12-23*).** In 1.8
  `(N, L)` was compared between the runs. TestBench's gates before 1.9 left this check out (`g4cmp.py --checks` without
  `holds`): an omission of those gates, not a change of the rule. That comparison cannot hold, even for one client: the harness raises the limit in real time, so whether the client waits at a frame
  point, and which limit it reads when it goes on, depends on the host. Three runs of m3c-ceac8038f that are equal in
  every other compared layer hold 193, 197 and 201 times; runs 1 and 2 share 151 of those frames and read another limit
  at 17 of them. Instead each run is checked alone: every row is well formed with a whole `real_ms` >= 0, N rises strictly from
  row to row and is between 1 and the frame record's last row, the limit is one that releases frame N + 1 (L <= 0 or
  N + 1 <= L, C-HLD-2), and there is no given-up hold and no late step. A run that never held may have no file. That a hold changes
  nothing the client computes (C-CLK-16) is shown by the frame record and the other layers being equal.

## 15. Versioning

- **The version** is `MAJOR.MINOR`. This document is 1.15, and the declaration's `contract` field is the version as
  a string (`"1.15"`, C-DCL-1; a client that declares `"1.9"`, `"1.10"`, `"1.11"`, `"1.12"`, `"1.13"` or `"1.14"` still conforms). The two parts are whole numbers: 1.10 is the
  minor version after 1.9.
- **A change** is made by a TestBench PR that edits this document and its changelog below, in lockstep with EnB-Next
  (below). IDs are never reused. A changed meaning gets a new ID, and the old ID
  is marked withdrawn, with the version in which it was withdrawn (except a refinement in place, next).
- **A refinement in place.** An obligation may be refined in place, keeping its ID, in a minor version when no client
  under test (those test-status.md lists) that declares its profile can fail the refinement: none of them declares
  the profile, or each that does is shown to meet it. The changelog records each refinement and why.
- **A minor version** (1.1) adds optional keys, obligations or profiles, refines in place (above), or clarifies wording. Every client under test (those test-status.md
  lists) that conforms to the previous version still conforms. A **major version** (2) is any other change a conforming client under test (those test-status.md lists) could fail, for a
  profile it declares. The harness accepts
  every minor version of a major it knows and refuses unknown majors (C-DCL-4).
- A shim obligation moving from proposed to implemented is not a version change. It is noted in the changelog.

**Lockstep and pinning.** A change to this document follows the lockstep procedure in the test plan's G0 row, its
one home: paired PRs with EnB-Next's decision record 0003, each given an independent review (gate G0 names the reviewer) and the owner's
approval. The pin in the other direction already exists: TestBench pins EnB-Next as the submodule `tools/testserver/external/EnB-Next`.
EnB-Next is a private repository, so a public TestBench user cannot fetch that submodule (and cannot build the test
server); this document and the harness's readers do not need it.

**Changelog.**

- 1.0 (2026-12-16): first version, extracted from the shim at main 4e54e1b, with the EnB-Next coordinator's first
  review (mechanism-neutral obligations, a portable transport, profiles, a declaration, the oracle wording, a draw log
  above the renderer) and its review of PR #15: the network profile without retail's login path (C-NET-9; C-NET-2 and
  C-NET-3 shim-only), floats on the wire (O-NET-4), the shot's definition (C-CAP-1, C-CAP-6), host independence
  (C-HST, C-BGW-8), the three folder roots (C-PRC-8), the declared `MAJOR.MINOR` (C-DCL-1), W0's release ordering
  (C-HLD-8), texture identity by form (section 13.3), the game-clock origin (C-CLK-2), the present-equivalent, the
  movie-free control (T-CORE-0), and appendix D's questions resolved; and declared deviations (C-DCL-5, O-0.6, the
  interim table of appendix A), agreed with the EnB-Next coordinator.
- 1.1 (2026-12-17): the harness changes of the night of 2026-12-16, each a TestBench commit that edited this document
  after the `contract-v1.0` tag:
  - C-BGW-5: the loader and the release pass give up after 10 s, as a one-shot worker does (2 s before), and a give-up
    dumps every thread's stack to detclock.log (bcfcd19).
  - C-EVT-4: the harness gives each launch a debug-message port of its own through a proxy, and holds the first
    Present until a listener is connected (f284756). The client's side (the first free port of 9999-10009) is
    unchanged.
  - The camera channel (section 10, among the optional outputs): `D3D8SHOT_CAMERA`'s file, rewritten every 2nd frame
    point, is replaced by the shared-memory block named by `D3D8SHOT_CAMERAMAP` (`camchan.py`); e2e writes
    `camera.txt` at the session's close (c14ffc7, 2e87208).

  **Not a strict minor version.** The camera change does not keep the promise above that a 1.0 client still conforms:
  a native client that writes 1.0's camera file and does not publish the block cannot run the pilot scenarios
  (`walk-to`, `face`, `pose`). It is versioned as minor because the channel is optional, no comparison reads it, and
  no native client implemented it when 1.1 was tagged. A change of this kind after a native client exists is a major
  version.

  **Stores captured under 1.1.** Every run in `Open-EnB/baselines-det` at its commit 65eddb0 was captured under this
  document before it was tagged: retail `retail-249f8524` (88 runs, harness eaff00d, store 65eddb0) and EnB-Next's
  transitional freeze `next-transitional-7658cc59` (3 runs, harness 1d4e1d5, store 79dcffe). Their manifests record
  `"version": "1.0"`, `"tag": "contract-v1.0"` and `"document_matches_tag": false`, because `builds.CONTRACT_VERSION`
  was bumped only with this tag; read those runs as 1.1.
- 1.2 (2026-12-17): the file layer and the arithmetic set at the player's experience, by the owner's direction
  (EnB-Next's decision record 0003, revised in the paired PR), and the first change made in lockstep (test plan G0;
  the CI check `tools/test_contract_lockstep.py`):
  - **C-EVT-2 withdrawn; C-EVT-6 and section 9.1, the file events.** A client logs either retail's probe lines (1.1's
    C-EVT-2; the shim) or `load:` and `write:` lines, and the harness derives the second from the first, so both are
    compared on one layer (section 13.5, O-EVT-1 to O-EVT-3; a client that logs events has its probe layer NOT
    COMPARED). Evidence: step 0, determinism-census.md "Load events from retail's probes (step 0)" and
    `tools/harness/loadevents.py` (PR #59): every probe line of the store's 91 runs classified, `wait-quiet`'s active
    frames unchanged in all 91, every pair self-exact on the events, and the 95 scenario steps that match file lines
    rewritten onto them at the same frames. The fold rule is defined by operation (a re-open of the path a lookup just
    returned `= ok`; a single-directory factory's re-request of it; a missing lookup's one closing open of its last
    directory's path), so a native indexed VFS reproduces it; EnB-Next's step-1 round 7 (bd2b4dea3) logs 4,721 events
    equal to the derivation of its own probes and of retail's on all 891 default-set frames. The parsing rule lets NAME and SRC hold
    spaces. The search order in the prose is corrected from the logs (`art` second,
    not `Font`). The transport through the shim is the proxy's `D3D8Shot_Event` export (main 5c4e457, PR #57;
    appendix A, B.2). C-EVT-1's vocabulary sentence and section 9's table of the steps that matched failed probes
    follow; C-DCL-1 gains the optional `"file_events"`.
  - **Appendix D, 6 rewritten**: EnB-Next's position is the load-event layer, the VFS free in mechanism.
  - **C-PRC-11**: a client that takes `network.ini`, `auth.ini` or the Creator's files off the program's
    `CreateFileA` first takes its servers from harness configuration and its user files from `ENB_USER_ROOT`; the
    harness's refusal of a network-profile shim run that relies on detnet's rewrite and lacks it (proposed; appendix C,
    1). A native client logs retail's root tags for its files under `ENB_USER_ROOT` (section 9.1).
  - **Floats.** C-HST-7: the client's arithmetic bit-identical across its platforms (the build rules are 0003's),
    with T-HST-1. O-0.3 withdrawn for O-0.7 (against retail only the discrete layers exact; no tolerance fitted to
    observed deltas) and O-0.8 (every discrete difference fixed or attributed, a float decision by its function,
    operands and both results, with a ledger row). O-DRW-2 withdrawn for O-DRW-4 (order compared only where no depth
    sort intervenes), O-PIX-2 for O-PIX-3 (G6's reviewed per-scene tolerances); O-NET-4 extended (float fields by
    field under reviewed rules; byte-exact without one); O-STA-2's wording and appendix D, 11 follow.
  - **State earlier.** C-STA-4, the proxy's `D3D8Shot_State` export writing `state.jsonl` (proposed), so the
    transitional client writes the state log through the shim before its first arithmetic re-baseline; C-STA-2
    defines `ms` and the frames written once for every binding; C-STA-1 gains the optional `rng` counts (O-STA-3).
  - Appendix D's positions recorded here only, 0003 linking to them; the lockstep procedure's one home is the test
    plan's G0 row (this section links to it).
  - test-status.md named by its current name.

  **Why it is minor.** A client that conforms to 1.1 still conforms. Its probe lines are C-EVT-6's binding (a), and
  the harness compares them as before, now through the derived events. C-PRC-11 binds only a client that moves those
  opens off `CreateFileA`, which no 1.1 client did. The new oracle rules compare
  against retail fewer things exactly, never more, and run-to-run comparison stays exact in every layer. `"file_events"`,
  `rng` and `D3D8Shot_State` are optional or proposed. The withdrawn IDs (C-EVT-2, O-0.3, O-DRW-2, O-PIX-2) keep
  their numbers, never reused.

  **Not a strict minor version.** C-HST-7 is a new obligation in the core profile, which a client could fail: one
  built for several platforms whose results differ between them. It is versioned as minor only because no native
  client exists yet, and every client under test (retail, client-exact, the transitional client) is one x86 build,
  which meets it trivially. A change of this kind after a multi-platform native client exists is a major version.
- 1.3 (2026-12-18): the state log as built, refined in place under section 15's rule for refinements, and the
  shim's statuses brought up to date. The shim declares the state profile for retail and client-exact from this
  version (section 2).
  - **Refinements in place** (section 15). The state refinements bind a profile no client declared under 1.2 (it
    was proposed in both bindings, and the shim wrote it only since PRs #64 and #73). Two are in core, which the
    shim declares: C-HLD-8's, which relaxes a line's completeness (flushed, not closed) and adds the state line,
    which every client under test meets, and C-INP-5's, which the shim meets:
    - C-STA-1: the fields defined (section 10.4's fields table, as the retail state hook writes them, PR #73): `f`,
      `ms` and `rng` given rows; `task`, and `view` as a fixed list of names with `"none"` for a writer that cannot
      tell; `ship` null outside the main view, during a sector handoff and whenever the loading view is drawn (as
      drawn, not as simulated); class names in `ui.windows` and `ui.focus`, with `"?"` for one the writer cannot
      give and null kept for none; `ui.cursor` without the virtual input. Why: 1.2 named the fields without defining
      them, and two writers (the hook and the transitional client) had to agree.
    - C-STA-1 `ship.vel`: one rule, correctly rounded binary32 over written lines only, Δms converted once, a
      component below 2^-126 or −0 written 0, with its zero cases; under the shim the proxy computes it for every
      writer, at 53-bit precision rounded once, and a client's value is ignored (PR #75). Why: one arithmetic for every writer, reproducible on every platform. Sparse retail
      logs written before #75 differ on `vel`.
    - C-STA-1 `audio`: the game's own item calls, each attributed to the frame being drawn when it is made,
      counted whether or not the audio log is written, compared exactly; under the shim the proxy writes it for
      every writer (C-STA-4) and notes a late item or a missing reporter. Why: a count that read 0 without
      `--audio` compared a harness switch, not the game, and one count for every writer is compared exactly.
    - C-STA-3 rewritten: the hook exists for retail and client-exact (PR #73), reading by client-exact's map with
      its statics translated by relocations while client-exact's `.data` and `.bss` differ from retail's
      (EnB#703); a fault's partial result described as written. C-STA-4: the proxy replaces `ship.vel` and `audio`.
      Why: they described a hook that did not exist.
    - C-HLD-8: an appended line (the frame record's, the state log's) is complete when written and flushed; a file
      of its own when also closed. Why: a line cannot be closed; the frame record is flushed at each frame point
      since PR #70.
    - C-INP-5: before the first mouse message the virtual cursor is at client (0, 0). The shim meets it since PR #68
      (before it the shim answered the host's position of the window, so the program's first cursor reads, and the
      state log's `cursor`, were host state); no native client exists.
  - **New harness rules**: O-STA-4 (a state-log comparison bounded by the last scenario's `frame_end`, every started
    scenario's result required) and O-STA-5 (the writer's notes read: a faulting hook read, a late audio item or no
    audio reporter, up to the bound, makes it NOT COMPARABLE); `statelog.py compare` applies both. Section 15 gains
    the rule for refinements in place.
  - **mss32log in every virtual-clock run.** For `audio`, e2e loads mss32log in every virtual-clock run in an
    instance, its log written only with `--audio`. In a run without `--audio` that also turns on its virtual audio
    positions (C-AUD-5) and its early window and dialog hooks (C-PRC-1, C-PRC-4), which such a run lacked before. No
    reference changes: every run in `Open-EnB/baselines-det` (0c5ef6e: retail-249f8524's 88,
    next-transitional-7658cc59's 3 and next-transitional-6658b8dc's 3) was captured with `--audio`, so with
    mss32log loaded; each manifest records its mss32log build and an audio log.
  - Proposed to implemented (no version change by itself, section 15, recorded here): the frame record flushed at
    each frame point (C-HLD-8, PR #70); the state hook and the `D3D8Shot_State` export (C-STA-1 to C-STA-4, PRs #64,
    #73, #75) and `ENB_STATE_LOG`, which e2e passes through rather than sets (section 3); the state log's reader and
    comparer (`statelog.py`); e2e's load events and the scenarios' file patterns on load lines (C-EVT-1, appendix
    C 5, PRs #62, #65); the load events compared per frame (appendix C 3, PR #63); the file events' interim
    declaration (appendix A). Appendix A lists `D3D8SHOT_STATEHOOK` and mss32log's `D3d8shot_Audio_Item`.

  **Why it is minor.** Every change binding a client is a refinement in place under section 15's rule: it binds a
  profile no client declared, relaxes an obligation, or binds one the declaring client is shown to meet. The new
  O-STA rules are the harness's.
- 1.4 (2026-12-19): the user-file roots for a shim-bound client (EnB-Next's steps U3 and U3a and TestBench's task
  T6 in EnB-Next's phase-2 user-files design, sections 2, 3, 7, 8, 9 and 10, which EnB-Next reviewed against this
  text) and the audio values (issue #77). Reviewed by Gemini (PR #80).
  - **Refinements in place** (section 15):
    - C-PRC-8: output goes into the instance's folders or, when set, `ENB_USER_ROOT` and `ENB_TEMP_ROOT`, never the
      host profile; `ENB_CREATOR_DIR`, when set, is read-only to the client. A shim-bound client MAY honour
      the three. Retail's `authlogin.dll` writing `release\authlogin.log` into the instance is a known third-party
      write, ignored for testing and allowed in the read-only run, until the retail login library is removed. Why:
      EnB-Next's transitional client honours the roots from its PR #88, and 1.3 allowed only the instance. It relaxes
      the obligation: a client that writes only into the instance still conforms, and the one client that honours the
      roots meets the rest today (TestBench's validation run of EnB-Next #88 under `ENB_USER_ROOT`: every layer SAME
      against the same client writing in place, the events under their logical names, the install and
      `ClientPOC\Data` byte-for-byte unchanged).
    - C-PRC-8, proposed (client: EnB-Next U3, U3a), so binding no client yet: without `ENB_USER_ROOT`, a harness run of
      such a client uses a fresh `D3D8SHOT_DIR\user\` (a safety net; legacy in-place mode ends with U3); a failed
      mount, or a writable user base that cannot be resolved, created or written at setup, stops the client with a
      non-zero exit code and no window, the output channel to be decided (C-ACT-5 gains the exception). Player-mode
      behaviour is informative (C-ACT-1).
    - Section 9.1: "Writable roots" says "any client", with `ENB_CREATOR_DIR` and the fallback; SRC, NAME and TARGET
      never hold a per-user host path (the per-user roots are not known roots), which appear only in probe lines
      (O-EVT-3).
    - C-PRC-11: its two halves separated (servers from harness configuration; the Creator's files from
      `ENB_CREATOR_DIR`, other user files under `ENB_USER_ROOT`).
    - C-AUD-4: the values (an item's position and length, the integer settings as changes per handle and sound, the 3D floats,
      `effects` among them, by a digest per frame) are compared too; a stored summary without them gives NOTHING
      COMPARED. Why: issue #77, where five scenarios' volume and rate changed (EnB-Next #75) and `verify --exact`
      read SAME. C-AUD-4 is the harness's row and binds no client: values are deterministic under C-CLK and C-AUD-5,
      which every client under test already meets. The values part is proposed (harness) until the summary's schema
      2 lands in a separate PR; until then a gate claims no SAME on values from `verify --exact` or `compare-runs`
      alone (it reports them as not compared, or diffs `audio.jsonl` ignoring `t` and `tick`). Re-captures for the
      new field follow test-plan section 7.2.
  - **New**: the key `ENB_CREATOR_DIR` (section 3, optional, per launch), with `ENB_USER_ROOT` and `ENB_TEMP_ROOT` set
    by e2e for the client kinds the harness lists as honouring them (today `next-transitional`), decided by kind
    before launch, their lifetime the instance's (fresh with a restored instance, carried over with `--no-restore`;
    proposed (harness)); retail's launch environment unchanged; `D3D8SHOT_CREATOR_DIR` listed in section 3 and
    `D3D8SHOT_DIR`'s row naming the fallback; the harness's early-exit report (C-PRC-8, proposed (harness)); O-AUD-2,
    the harness's rule for the values (within one client exact; against retail the integer values under O-0.8, the
    3D floats not exactly, O-0.7; proposed (harness)); O-0.7 lists the integer audio values (O-AUD-2) among the
    discrete layers; section 2's audio line and T-AUD-1 name the values; C-PRC-11's shim note on `creator_path.h`
    and on `CreateFileW` and detnet; appendix C 1 widened to the client that honours the roots, and appendix C 3
    gains the audio values. C-DCL-1, C-DCL-2 and appendix B.2's examples say 1.4.

  **Why it is minor.** Every change binding a client relaxes an obligation (C-PRC-8, section 9.1), binds only a
  client that honours the new roots and is proposed for it (U3, U3a), or adds an optional key. The audio rows, the
  early-exit report and the kind list are the harness's. A client that conforms to 1.3 still conforms.
- 1.5 (2026-12-19): the user-file roots and the audio values as built, on both sides: TestBench's T1 (PR #82, merged
  a2c9b74) and T2 (PR #84, merged a8f9431), the audio summary's schema 2 (PR #81, merged 49ced24, issue #77) with the
  owner-approved re-capture (2026-12-19), and EnB-Next's user-files steps U3a (EnB-Next #89, merged 46b805a5f) and U3
  (EnB-Next #92, merged 353ad9f41). Paired with EnB-Next's decision record 0003, revised to pin this version.
  - **Refinements in place** (section 15). Each binds only a shim-bound client that honours the user-file roots, and
    the one client under test that does, EnB-Next's transitional client, is shown to meet it: TestBench's gates of
    u3a-2d2a8fbe7 (U3a) and u3-ae72e7339 (U3) (the latter: the default set, three runs under e2e's roots: every layer SAME,
    audio values included; the instance gained only `release\authlogin.log` and the harness's files; the fallback
    launch left the instance hash-identical and nothing in the host profile; with `D3D8SHOT_DIR\user\` already
    there, exit 73 with error 183 and the line verbatim). Retail and client-exact honour no root, so none binds them.
    - C-PRC-8, the stop on a setup failure, proposed (client: EnB-Next U3a) in 1.4, is met, and its output channel,
      "to be decided" in 1.4, is fixed: exit code 73 and one line, `enb: user folder setup failed: <folder>: <os error
      code> <text>`, written to the inherited standard error as one buffer ending in `\r\n` and also to
      `OutputDebugStringA`, with the
      rules for `<folder>` (a required base, the fallback that is not fresh, the exe or data root a failed mount
      could not open, `(none)`, `(not known)`, `(too long to show)`), the code and the text; no window under the
      harness; the check runs at start-up in every mode; in player mode the client also exits 73, after its
      message box (informative). C-ACT-5's exception names the code. Why: 1.4 left the channel open until U3a and T1 agreed; they have
      (`userroots.EXIT_MEANING`, and the report tests in `test_userroots.py`, quote this line).
    - C-PRC-8, the fallback, proposed (client: EnB-Next U3) in 1.4, is met and made precise: `D3D8SHOT_DIR\user\`
      with its six bases, Temp and Creator taken from `ENB_TEMP_ROOT` and `ENB_CREATOR_DIR` when set; the folder must
      not exist at mount, and if it does the client reads nothing from it, writes nothing anywhere and exits 73
      with the already-exists error for a folder (183 on Windows), or the OS error that refused a file or link
      there. The legacy in-place mode it replaced is gone (U3), and the text that described it is removed; section
      3's `D3D8SHOT_DIR` row follows. Why: 1.4 said "fresh" without saying what a client does when it is not.
    - C-PRC-8 records the client's sweep: at mount, leftover `*.enbtmp` files are deleted from each of the game's
      own writable bases (Settings, Data, Cache, Logs, Crashes) and from Temp only when it is the game's own
      (`ENB_TEMP_ROOT`; `temp\` under `ENB_USER_ROOT` or the fallback's `D3D8SHOT_DIR\user\`;
      `%TEMP%\Earth & Beyond\`); a shared base, so a shared system temp, is never swept, and no link is followed
      (EnB-Next `src/vfs/filesystem.cpp`). Why: a sweep of a shared temp could delete another program's files.
    - C-PRC-8's opening says whose in-place writes it measured: a client writing in place, as retail and
      client-exact do.
  - **Proposed (harness) to built** (no version change by itself, section 15; recorded here):
    - Section 3's `ENB_USER_ROOT`, `ENB_TEMP_ROOT` and `ENB_CREATOR_DIR` rows, C-PRC-8's early-exit report and
      appendix C 1's T1: e2e sets the roots for `clientrun.USER_ROOT_KINDS` (`next-transitional`) by window tag
      before launch, fresh for each restoring launch (`--separate` included) and carried over under `--no-restore`
      through the instance's `.user_roots.json`, `ENB_CREATOR_DIR` per launch equal to `D3D8SHOT_CREATOR_DIR`;
      inherited roots stripped for retail, client-exact and unlisted kinds; separately, retail and client-exact
      (`inst.retail`) launched with no handle redirection, as before, and every other client e2e starts under
      `--testserver`, unlisted kinds included, given `RUN\client-stderr.txt` for its stderr and NUL for stdin and
      stdout (under antprox, `antprox.out`, its `enb: ` lines quoted); an early exit reported at once with its exit code (73 named) and its
      stderr text, at most 64 KiB (`userroots.py`, e2e `Session`, `tools/harness/README.md`).
    - Appendix C 1's T2 and the test plan's C4 / G2a: the output-files diff, `outfiles.py` (the whole tree by
      relative path within one client, by leaf name on retail's logical locations between clients; per-user files
      mapped back by the user-files design's section 2 rules; an instance write by a client given the roots a
      FINDING; timestamps exact by default). A command of its own, not part of `verify --exact`, because the stored
      runs hold no output files.
    - C-AUD-4's values and O-AUD-2: compared by `verify --exact` and `compare-runs` from the summary's schema 2
      (`audio_values_diff`), the 3D floats left out between a declaring build and retail or client-exact
      (`floats_across_clients`). The interim rule that a gate must not claim SAME on audio values is removed; a
      schema-1 reference still reads NOTHING COMPARED for them (C-DCL-4). `next-transitional-c70ae740` and
      `retail-249f8524` are re-captured with values (`baselines-det` 51dbc67). Section 2's audio line, T-AUD-1 and
      appendix C 3 follow.
  - **Still proposed:** the read-only run of the instance (T4), named in C-PRC-8 and appendix C 1.
  - C-DCL-1, C-DCL-2 and appendix B.2's examples say 1.5; a client may declare 1.4 or 1.5 (C-DCL-4).

  **Why it is minor.** The refinements bind only the client that honours the user-file roots, which meets them
  (above); a client that conforms to 1.4 and honours no root is untouched. The rest is the harness's, built as 1.4
  proposed it.
- 1.6 (2026-12-19): EnB-Next's Phase 3 sign-in for its transitional client (its Phase 3 design, sections 2, 3, 6
  and 11, and its server interface 0.1), proposed (client: EnB-Next Phase 3 step A2); TestBench's read-only run (T4)
  built; the state log's live mode. Paired with EnB-Next's decision record 0003, revised to pin this version.
  - **Refinements in place** (section 15). The first six bind only a client under the test profile
    (`ENB_NET_PROFILE=test`) or a client that gives up the named mutex for `enb.lock`, and are
    proposed (client: EnB-Next Phase 3 step A2) for the one client under test that will, the transitional client,
    so they bind no client yet (as 1.4 did for U3 and U3a); their being met is recorded in a later version, after
    TestBench's gate of A2. Retail and client-exact read none of the test profile's keys and keep their named mutex,
    so none binds them. The last two change what the harness allows or what a live run writes, and bind no
    deterministic run:
    - C-NET-9: the test profile made precise for a shim-bound client too: one server URL for the process,
      `http://DETNET_SERVER:DETNET_AUTH_PORT/`, the global and master ports from `DETNET_*`, winning over `-SERVER`,
      the player's settings and anything a server sends; a reply's address keys ignored, and a reply URL not on
      loopback an invalid value, ignored with a log line, its default applied (`LKeyUrl` to
      `<URL>misc/touchsession.jsp`, a `Panel.*` unavailable, an ignored `PanelGrant` panel passes unavailable (panels
      load without a session)), never exit 78; the master's host from the galaxy entry and the sector's address from
      `SERVER_REDIRECT` (C-NET-8, unchanged); neither INI file read. A refused URL (only the configured server URL:
      one of C-NET-1's four keys missing or malformed, never `DETNET_CONTROL_PORT` or `DETNET_GATE`, which the client
      never reads, or a URL the client's rules refuse) stops the client with exit code 78 and one line, `enb: server
      url refused: <reason>`, on C-PRC-8's channel (the inherited standard error and `OutputDebugStringA`, one buffer
      ending in `\r\n`), with no window under the harness. `ENB_NET_TIMEOUT_MS` caps each HTTP deadline (the smaller
      of the built-in value and it, in real ms), set by a scenario only for AUTH-01's timeout cases; the deadlines run
      on the real clock, the stated exception to C-CLK-18 for the sign-in's HTTP requests, non-deterministic in real
      time only and deterministic in frame and virtual time (the main thread waits without a timeout, so a timeout's
      result falls at the same frame and virtual ms in every run). The sign-in's fields are read from the test
      server's `GET` or `POST` `/AuthLogin` line. Why: EnB-Next's Phase 3 removes `authlogin.dll`, the INI reads and
      the mutex from the transitional client (its design, section 11).
    - C-ACT-5: a second exception, exit code 78 for a refused server URL (C-NET-9).
    - C-CLK-18: one exception, the sign-in's HTTP deadlines under the test profile (C-NET-9 (c)), in real ms;
      deterministic in frame and virtual time, since the main thread's INFINITE wait lets no frame pass.
    - C-NET-4: the sign-in's HTTP requests (`ServerInfo`, `AuthLogin`, the renewal) stay outside the gate's
      accounting, as retail's WinINet login does (C-NET-2). The shim already leaves them out: they run in WinHTTP,
      whose sockets detnet does not hook.
    - C-PRC-5: there is no single-instance stop for a client that honours the user-file roots and gives up the named
      mutex: it never stops because another instance runs. It takes an exclusive lock on `enb.lock` in its Settings
      base at mount, before changing its user folders; the lock decides only who tidies up (the start-up `*.enbtmp`
      deletion, its own diagnostics log, old crash and connection logs), and a later instance that finds it held
      skips that and runs normally, with no window, no line and no special exit (a setup failure is still exit 73).
      `enb.lock` is an output file the output-files diff ignores (gone after exit on Windows, kept on POSIX;
      refined in 1.7: a shared lock for life, cleanup only under an exclusive lock, kept on every platform). A
      client that keeps the named mutex (retail, client-exact, the transitional client before A2) has it renamed
      per launch by the harness, as before. The obligation's meaning, N clients side by side, is unchanged.
      `ENB_INSTANCE_LOCK`, proposed and never implemented, is withdrawn (section 3).
    - C-PRC-11: under the test profile the client reads neither `network.ini` nor `auth.ini`, which meets its first
      half; the read-only run asserts that such a run opens neither (proposed (harness)), in place of today's
      check that `network.ini` (always) and `auth.ini` (when opened) are served from memory.
    - C-PRC-8: the `release\authlogin.log` exception is the transitional client's while it loads `authlogin.dll`,
      and ends with A2 (proposed (harness): the read-only run keeps the allow only for an instance that holds the
      DLL).
    - C-STA-1 `ship.vel`: "so always without the clock layer" removed: since the live mode (C-STA-5) a run without
      the clock layer has a moving `ms`.
  - **New**: C-NET-10, discovery (`GET ServerInfo` before the first global connection and again only after a
    transient failure, a 200 or 404 kept for the process, under the test profile; proposed
    (native), proposed (client: A2); the test server's route built, TestBench #91); the key `ENB_NET_TIMEOUT_MS`
    (section 3, optional); C-STA-5, the state log's live mode (optional, the shim's harness mode; built, TestBench
    #93 and #96; `statelog.py check --live`); O-NET-1 reports a `ServerInfo` request between clients, reads the
    sign-in's fields from a `POST` too, and splits its own layer's comparison across a sign-in change at each run's
    first client `GLOBAL_CONNECT` (the game protocol byte-exact from it on; the lines before it listed for a
    section 7.2 re-baseline; the sign-in's HTTP lines listed wherever they fall; no `GLOBAL_CONNECT`, NOT
    COMPARABLE; every other layer over the whole run; against retail, each other discrete difference attributed
    under O-0.8, none a declared deviation; test plan G2): the split built (TestBench #100), the HTTP lines wherever
    they fall and the rest proposed (harness). Section 3's `ENB_NET_PROFILE` row: set by the
    harness only for the kinds it lists as taking the test profile (proposed (harness): today it sets it for none,
    though 1.5's row named `run.py:point_client`); `DETNET_SERVER` is a loopback address under the test profile; the
    `DETNET_*_PORT` defaults are the shim's only (a missing value under the test profile is a refused URL).
  - **Proposed (harness) to built** (no version change by itself, section 15; recorded here): the read-only run of
    the instance (T4; TestBench #86, `readonly.py`, `e2e.py` / `detrun.py --read-only`), named in C-PRC-8 and
    appendix C 1.
  - **The shim's records brought up to date** (no version change by themselves): `Hook_Safety` also patches
    `authlogin.dll` when it is loaded at Init: its `MessageBoxA` and `DialogBoxParamA` and, there only,
    `MessageBoxW`, `MessageBoxExA` and `MessageBoxIndirectA` (the exe's set is unchanged), each line naming its type
    flags and calling module (TestBench #99; C-PRC-4, appendix A,
    appendix B.2); C-STA-3's hook also runs in a live run that asks for a state log (#96).
  - **Still proposed (harness):** setting `ENB_NET_PROFILE` by kind, the output-files diff ignoring `enb.lock`, the
    early-exit report naming 78, the read-only run's two changes (above), O-NET-1's cross-client start, sign-in
    fields and `ServerInfo` report, and the same-client split's HTTP lines listed wherever they fall (appendix C
    1, 3). Built since the draft: the same-client split at the first `GLOBAL_CONNECT` (TestBench #100).
  - C-DCL-1, C-DCL-2 and appendix B.2's examples say 1.6; a client may declare any minor version of 1 (C-DCL-4).

  **Why it is minor.** Every change that binds a client binds only one under the test profile, or one that gives up
  the named mutex for `enb.lock`, and is proposed for the one client that will (EnB-Next's transitional
  client, from A2): no client under test binds it today. C-ACT-5 and C-NET-4 are relaxed or clarified, not
  tightened, for every other client. C-NET-10 and C-STA-5 bind no client that does not take the test profile or the
  live mode. The withdrawn key was proposed and never implemented. A client that conforms to 1.5 still conforms.
- 1.7 (2026-12-19): C-PRC-5 refined in place: the single-instance check of 1.6 (an exclusive lock, with contention
  running without cleanup) becomes a shared lock for life with cleanup only under an exclusive lock; `enb.lock` kept
  on every platform. The protocol is exact (Gemini's review of #105, EnB-Next's text): two locks in the Settings base,
  a gate G held only for the check, the cleanup or the rotation, and presence P, held shared for the client's life and
  tried exclusive or switched only under G; the start-up and rotation sequences (P released before it is retaken in
  the other mode; a non-contention error in rotation skips it and retakes P shared under G; if P shared cannot be
  held, exit 73, which C-ACT-5's exception now also covers as the loss of the presence lock); the Windows
  (`LockFileEx` on bytes 0 and 1) and POSIX (`flock` on `enb.lock` and on the Settings directory) calls; exit 73 at
  start-up and mount for any lock, unlock or open error but contention; every wait a blocking lock call (C-CLK-18
  unaffected). Substance owner-approved 2026-12-19 (never clean up under a running client). Proposed (client: EnB-Next
  Phase 3 step A2). C-PRC-8's `*.enbtmp` sweep and section 3's `ENB_INSTANCE_LOCK` row follow. C-DCL-1, C-DCL-2 and
  appendix B.2's examples say 1.7.

  **Why it is minor.** C-PRC-5's lock, and C-ACT-5's widened exception with it, bind no client yet (proposed for
  A2), so no client under test can fail them
  (section 15's refinement in place); a client that conforms to 1.6 still conforms. Section 15 has no patch level:
  the version is `MAJOR.MINOR`, and a refinement in place is a minor version.
- 1.8 (2026-12-21): EnB-Next's Phase 4 platform layer and native `-HARNESS` core/network/state/pixels binding (EnB-Next
  #112, `docs/engineering/phase-4-design.md`, owner decisions D1–D9), plus Phase 3 G3 status rollovers. Paired with
  EnB-Next's decision record 0003, revised to pin this version.
  - **Refinements in place** (section 15). Each refines an obligation for the native `-HARNESS` binding (which no
    client declares yet) or documents exact behaviour already met by retail, client-exact and `next-transitional`:
    - `C-CLK-8`: pinned exact host-entropy constants from `detclock.c:1273-1311` (`GetDiskFreeSpaceA`
      `8/512/0x00100000/0x00200000`, `GetComputerNameA` `"DETCLOCK"` zero-filled, `GetUserNameA` `"detclock"`
      zero-filled, `GetCurrentProcessId` `1000` for the `SecureRandom` seed call).
    - `C-CLK-12` & `C-BGW-5`: removed the stale *"It never fired in a measured run"* note (both `retail-249f8524` and
      `next-transitional-401f72e0` record `spin_advances = 22` across 37,500 frames, from `client.exe` main-thread
      clock reads); documented the exact `SpinReads` reset rule (`detclock.c:487-493, 657, 815, 1972-1977`: resets on
      advancing Present, on every non-`INFINITE` main-thread sleep including `Sleep(0)`, and on every advancing
      finite timed wait `ms > 0`; not on `LOADPRESENT` or no-advance waits), and specified the native `detclock.json`
      schema (`{"binding": "native", "barrier": {"timeouts": n, "worker_timeouts": n}, "spin_advances": total,
      "spin_frames": [[N, count], ...]}`) so G4 compares native `spin_frames` against shim `detclock_frames.txt`
      column 5.
    - `C-PRC-8` & section 3 (`ENB_BACKBUFFER`, `ENB_GPU_ADAPTER`): documented post-registry `settings/client.ini`
      reserved file semantics (never auto-created on read; built-in defaults equivalent to `next-transitional-401f72e0`;
      `ENB_BACKBUFFER` and `ENB_GPU_ADAPTER` overrides under the harness; no `load:`/`write:` events; owner decision D2).
    - `C-PRC-3`: added one bounded `next-transitional`-only provision (owner decision D7) permitting an off-monitor
      non-activating D3D8 `HWND` + `Present` (T-CORE-4 `deskguard` check untouched), withdrawn at Phase 6 exit when
      D3D8 is retired, without weakening `next-portable`. (No `C-HST-4` font exception: owner decision D4 retains
      bitmap `FontSys`/`Font32Bit` fonts natively.)
    - `C-EVT-4` & section 3: documented `D3D8SHOT_MSGPORT`, `D3D8SHOT_MSGWAIT`, `<D3D8SHOT_DIR>\msgport.txt`, and
      first-Present listener sync for native `-HARNESS` (already built in shim `detnet.c:956-1061` and
      `clientrun.py:137-148`).
    - Section 14 (G4 dual-binding equivalence): specified the two-mode launch rule (`--binding shim` vs `--binding
      native` with no proxies, never mixed), `WW3D::Init` native load-event emission start, `T-CORE-0` as native-only
      self-exactness, and exact cross-binding compared columns for `detclock_frames.txt`, `hold.txt`, `detclock.json`,
      `gadgets_ID.txt` and `detnet_gate.txt` (ephemeral local ports normalized to first-seen per-protocol connection
      IDs).
  - **New optional key:** `ENB_DIAG_LOG` (section 3, core, optional: diagnostic log path outside `d3d8shot.log`,
    keeping `C-EVT-1` strictly within appendix B.2's vocabulary; Phase 3 backlog).
  - **Status rollovers (met / built since 1.7):** `C-NET-9`, `C-NET-10`, `C-PRC-5` (`enb.lock`) met by
    `next-transitional` (Phase 3 G3, EnB-Next `b3-83a8804e8`); `ENB_NET_PROFILE` by kind built
    (`clientrun.NET_PROFILE_KINDS`, TestBench #126); `outfiles.py` `settings/enb.lock` ignore built
    (`outfiles.py:112,325`); `ST-03` (ROC / `-MENU`) retired for EnB-Next in `docs/test-plan.md` (owner decision D3).
  - C-DCL-1, C-DCL-2 and appendix B.2's examples say 1.8.

  **Why it is minor.** Every change either adds an optional key (`ENB_DIAG_LOG`), documents keys and exact shim
  behaviour already met by all clients under test (`D3D8SHOT_MSGPORT`/`MSGWAIT`, `C-CLK-8`, `C-CLK-12`), adds a
  bounded relaxation for `next-transitional` (`C-PRC-3`), or refines obligations for the native `-HARNESS` binding
  (which no client declares yet). A client that conforms to 1.7 still conforms.
- 1.9 (2026-12-23, accepted by the owner on that date): EnB-Next's Phase 5 (audio, movies) and the draw and pixel rules its Phase
  6 needs, with the follow-ups of EnB-TestBench#135. Paired with a revision of EnB-Next's decision record 0003. The
  evidence stands beside each rule.
  - **Native audio** (C-AUD-7, new; C-AUD-1, C-AUD-5 clarified; section 2). Why: the client no longer loads the proxies,
    so its audio had no evidence. References: none changes.
  - **C-AUD-6 refined in place**: no client under test asks Miles for status or end-of-sound, by its import table. Shown
    met: with #139 and #144 merged the static check passes for all three clients. References: none changes.
  - **C-AUD-8, new** (`AIL_background`). The client no longer skips a release pass because Miles happened to be busy. That
    could move the frame in which a sound object is freed and, with it, an attached render object: draws, particles and
    the random sequence after them, load events, `stop` and `close` items. Measured on 2026-12-23,
    #139 (forwards and counts) against #144 (answers 0): retail and the held transitional build, twice each on the default
    set. Every run equals its stored reference (`verify --exact`) and its run on the other proxy (`compare-runs`), 26 of
    26. Miles said busy in 2 to 4 of 228 calls per run, at other frames in each run, so the changed answer was exercised.
    References: none changes. An indirect sign: m3c-ceac8038f answers 0 and equals the reference on the default set.
  - **Semantic draw log** (sections 10.2, 13.3; O-DRW-5, new) as #137 has it; C-DRW-1, C-DRW-3, O-DRW-3 and appendix B.5
    now name the device log's format 2, built since PR #18. References: the stored device logs have no `rgba8` hash, so a
    semantic comparison with them reads INCOMPLETE at best, never SAME.
  - **The mesh hash and the texture forms** (section 13.3, agreed with EnB-Next) go beyond #137: to build. No log holds
    them yet.
  - **C-DRW-4, new**: the log-only proxy, with the key `D3D8LOG_DIR` (section 3). The only proxy beside `-HARNESS` whose
    result counts. To build. References: none changes.
  - **O-DRW-4 refined in place**: the depth-sort exception removed (stricter), the layers' interleaving compared, and the order within a
    block of skin draws excepted (rule #37, which O-DRW-1 already has; owner, 2026-12-23). No client declares a semantic
    log. References: none changes.
  - **The movie log** (C-MOV-1 to C-MOV-3, O-MOV-1 to O-MOV-5, new), in no profile. References: none holds a movie log.
  - **C-CAP-7, new ID** for 1.8's sentence on the camera channel. References: none changes.
  - **The end of a session's last scenario** (O-EVT-4, O-NET-5, new): the last frame both runs presented. References:
    stored runs are not touched, and a stored pair that is equal stays equal, the expected crash included, with one
    exception: the pairs of two superseded references whose frame records stop early read NOT COMPARABLE (13.5).
  - **`ship.vel`**: no rule changes; a note on logs from before #148. References: no stored reference holds a state log
    (PR #148's finding).
  - **O-AUD-3, new** (intended audio differences, five groups); **C-PRC-8**: the audio settings that go. References: the transitional
    reference keeps Miles' behaviour. Not yet searched: whether a stored or wide scenario plays one of these sounds, and
    which stored shots show the settings that go; such shots are re-baselined under test plan 7.2.
  - **O-PIX-4, new** (the controlled scene). O-PIX-3 stays, also for a client on D3D8 with its own arithmetic. References:
    retail's shots stay stored, and stay exact for retail and client-exact.
  - **Section 14**: the frame record's end (built), `hold.txt` checked per run (EnB-TestBench#135).
  - **Status only**: C-DCL-4 (#132), C-HLD-7 in framesched (#129) and T-CORE-0's scenario (#129) are built.
  - C-DCL-1, C-DCL-2 and appendix B.2's examples say 1.9.

  **Why it is minor**. The new obligations bind a native client that declares `audio` or runs
  pilot scenarios, or are proposed for the shim, whose proposed obligations are excepted (C-DCL-3): C-AUD-6's evidence and
  C-AUD-8 among them. No client that test-status.md lists declares `audio` natively or a semantic draw log under 1.8, so
  none can fail the rules for them; a native client that had done so with another model or a printed -0 would. The rest adds optional logs,
  relaxes a comparison or clarifies. A client that conforms to 1.8 still conforms.

  **Local measurements.** The figures marked with a build name in this version (26/26 in three runs, the tail pairs, the
  draw pairs, the movie logs, the `hold.txt` counts, the runs with #147) come from working runs of 2026-12-22 on
  TestBench's machine. They are recorded in test-status.md, "Local measurements behind contract 1.9".

  **The owner's decisions.** The owner accepted 1.9 on 2026-12-23, after reviewing it and EnB-Next #138: "I've reviewed
  contract 1.9 and PR138. I accept the contract." That accepts the recommendation given with each question (the numbers
  are those of TestBench #150 and EnB-Next #138):
  - **Q1.** `PARTIAL` counts at a gate against a log derived by a proxy (retail's, P3b's or the log-only proxy's), only with
    exactly the omissions listed for it (O-DRW-5), shown as `PARTIAL` with their list, and only while the client's own
    runs are exact (O-DRW-1). INCOMPLETE never counts, except a shot whose only null fields are ones the proxy cannot
    read and whose draws the owner has accepted, listed by shot and draw (gate G5 (a)). (The exception: the owner's
    second answer below. No draw is accepted yet.)
  - **Q2.** A session's last scenario ends at the last frame both runs presented (O-EVT-4, O-NET-5).
  - **Q3.** `hold.txt` is checked per run, not compared (section 14).
  - **Q4.** The relayed decisions are confirmed: the 12 float WAV files, the three MP3 files and `tadao_laugh_sound`
    (O-AUD-3); FFmpeg's movie sound (O-MOV-5); that provisional baselines are allowed (test plan 7.2); the controlled
    scene as the main pixel comparison (O-PIX-4); that the client never changes the display's gamma (RD-06).
  - **Q5.** The sample rate, sample width, stereo and speaker type go (EnB-Next's decision 0009). `DeviceName` names an
    output of the new library, empty for the system default; a stored Miles provider name counts as empty (C-PRC-8).
  - **Q6.** The new renderer's game pictures are reported, never judged (O-PIX-4), but only once the draw log carries the
    six fields O-PIX-4 names. The owner's written acceptance of the reported differences is required for Phase 6 exit
    (gate G6).
  - **Q7.** The end of the frame record is as section 14 says.
  - **Q8.** New captures may be stored as test plan 7.2 lists them, after TestBench #137 has merged and `AIL_background`
    has been measured.
  - **Q9.** Gate G5's proofs are due later: (a) before a rendering change merges, judged by the log-only proxy's log, (c)
    before Miles is removed, (d) before Bink is removed, with the checks G5 names.
  - **Q10.** macOS movie sound may differ between platforms by up to 1/64 of a 16-bit step (O-MOV-5).
  - **Q11.** The detailed rules for provisional baselines are those of test plan 7.2.
  - **Q12.** Exact MP3 seeks are intended (O-AUD-3, group 4).
  - **Q13.** Claude Opus reviews contract changes too (test plan, gate G0). Asked in both PRs; the recommendation is
    EnB-Next #138's. The authors are Claude models too, so this reviewer is less independent than Gemini was.

  **The owner's later answers.** Three texts were added after that acceptance, because they change what a rule means. The
  owner answered on 2026-12-23: "Yes to all three contract questions." They are: (1) O-AUD-3's group 5; (2) the exception
  for INCOMPLETE in O-DRW-5 and Q1, which G5 (a) already had. It accepts no draw by itself: the owner wants to see each
  one side by side first, and in the 1,293 device logs scanned that day no draw needs it; (3) in O-AUD-3, the frame on
  which `stop` and `close` must fall once a natural end has moved.

- 1.10 (accepted by the owner, 2026-12-29; the name: *owner, 2026-12-28*): EnB-Next's 64-bit transitional client gets a name of its own.
  Paired with a revision of EnB-Next's decision record 0003.
  - **C-PRC-7**: the tag `next-transitional-x64`. Why: until now the harness gave that client no tag or the 32-bit one's,
    so its recordings could not be told from the 32-bit client's by name. `next-portable` stays free for the client in
    `src/`. Told by the program's header.
  - **O-0.6 (2)**, section 3 (`ENB_USER_ROOT`, `ENB_NET_PROFILE`): the new name stands beside `next-transitional`, so the
    client keeps its user folder, its test profile and its declarations. It has no row in appendix A's interim table: it
    writes a `contract.json`, which is what counts.
  - **O-EVT-2**: the 32-bit and the 64-bit transitional client count as one client for SRC, as they did while they
    had one name. Without this the new name would have dropped a comparison.
  - **Section 13.3**: the six all-state keys of the semantic draw log are defined, as O-PIX-4 asks.
  - **O-PIX-3, O-PIX-4**: in plain words, that a new renderer's game pictures stay judged until five listed conditions
    are met. New in them: the 64-bit renderer itself passes the cells, and what the log does not hold is accounted for.
  - **O-PIX-4** (*owner, 2026-12-29*): the 32-bit test build with SDL_GPU is one of "the two renderers of one build".
  - **O-DRW-1, C-HST-7** (*owner, 2026-12-29*): the exception for floats between the 32-bit and the 64-bit transitional
    client. It **loosens** 1.9.
  - **C-PRC-3** (*owner, 2026-12-29*): the off-monitor window is allowed for `next-transitional-x64` too. It asks less of
    that client than 1.9.
  - **Gates G1 and G8** (test plan; *owner, 2026-12-28*): two retail runs per scenario instead of three, and no equality
    of a rebuilt 2002 program with retail.
  - **Gate G6** (test plan): a cell whose rounding Direct3D 8 leaves open is judged by a threshold, not exactly. It may
    ask less than 1.9 (*owner, 2026-12-29*).
  - **O-PIX-1**: two runs of one client are compared without `shot_mask.txt`'s rectangles. Stricter than 1.9.
    Its code is TestBench #191, which waits for this version.
  - `client` in `contract.json` is the tag the harness gives (C-DCL-1, unchanged), `build` the client's own; an older
    64-bit build may name `next-transitional` in `build`. Nothing requires the two to be equal.
  - References: none changes. No stored run is of this client but the sound list, which carries no tag.

  **Why it is minor.** It adds a name, optional keys and conditions for a gate, and exceptions that ask less, each named above. Every client under test that conforms to 1.9 still conforms.
- 1.11 (2026-12-30; accepted by the owner that day): the picture test's rules (gate G6) come under a version. No obligation of a client is added, removed or changed.
  Paired with a revision of EnB-Next's decision record 0003.
  - **Gate G6, repaired in form** (test plan). TestBench #187 changed that row on 2026-12-29, after 1.10 was tagged, without
    the pair that the lockstep rule asks for. The words are the ones merged then, but for those on the file of 790 cells (next three points): the limits are the owner's although they were
    set with the results known and on one card, and five planted mistakes may pass, each named with its cell. The owner had
    agreed to both that day; this version is what was missing.
  - **Gate G6, the scene file of 790 cells** (test plan). The accepted limits now belong to this file instead of the one of
    778 cells. The 778 older cells, their limits and the three skipped cells are unchanged, and their 1,556 pictures are the
    same to the byte from EnB-Next `ddc9f87a4` over `d14eaa86d` (the frozen client) to `3411dc3eb`, the revision of this file.
    - `fog_wide` (fog over a wide distance) may differ by at most 1 step in each colour (*owner, 2026-12-29*). Its pictures
      already existed when the limit was calculated, on one card.
    - Eleven cells for states of the game that no cell had: `ship_base` 1, `recolored` 7, `recolored_smooth` 14, `recolored_add` 11, `lights_two` 1, `lights_point_two` 1, `lights_four` 1, `depth_near` 1, `depth_slice` 1, `depth_far` 3, `bias_range` 14 (most steps in each colour).
      *Owner, 2026-12-30: accepted,* with the coverage exception and the one card named as weak spots. They were calculated by the same
      rule, unchanged, and written down before anything of these cells was drawn; later only `depth_far`'s background changed. The gate asks for that; for the older
      cells it was not so. The rule itself was made with the older cells' results known, and there is still one card.
  - **Gate G6, the five accepted planted mistakes are carried over** (test plan). By the text merged with #187 they end with
    the next cell file. 1.11 carries them over once, to the file of 790 cells (*owner, 2026-12-30*). Evidence: on
    `3411dc3eb` the same five pass, with the same pixels and steps, and no other. Another cell file or other limits end them.
  - **Gate G6, five more kinds of planted mistake**: a light left out, a wrong depth range, a depth offset one step too large, a wrong target size, a
    viewport moved by one pixel. In the 790 cells all are refused wherever they show. This asks more of a renderer, not less.
  - **Gate G6, the coverage exception**: not every combination of draw states the game uses has a cell. Four axes are the
    listed exception: the set of lights, the depth range, the world's scale and the fog's distances. Reasons, checks and what
    is not checked are in TestBench's `tools/harness/gfxjudge.md` (Coverage); *owner, 2026-12-30*, told of it as a weak spot.
  - **O-PIX-1**, a remark: the rectangles of `shot_mask.txt` also count where a run does not say which client it is of. #191 works that way; 1.10 did not say so.
  - **C-DRW-2, O-DRW-1**, status remarks: native draw logs exist, and `semdraw.py` applies the texture-matrix exception only
    where a log is derived by the shim. Both rows still said the opposite.
  - References: none changes.

  **Why it is minor.** No client has to do anything it did not have to do under 1.10. A client that declares `"1.10"` still
  conforms, so the frozen client of 2026-12-29 goes on declaring that.
- 1.12 (2026-12-30): 20 more named exceptions in gate G6, and one more reference. No obligation of a client is added, removed or changed.
  Paired with a revision of EnB-Next's decision record 0003.
  - **Gate G6, TestBench's own planted mistakes** (test plan). G6 asks TestBench to choose mistakes of its own. There are 87, in
    `tools/harness/gfxfaults.h`, listed before their runs and drawn by the 64-bit client's renderer in the 790 cells. 85 of them show, each
    refused in at least one cell: 17,441 visible pictures, 17,417 refused, 24 not. 2 change nothing and have a
    replacement.
  - **20 of the 24 were new, and may pass** (*owner, 2026-12-30:* "The 20 new mistakes are accepted and pass."). The owner
    had seen a sheet with the 20. Each exception is one pair of mistake and cell, up to the
    number of pixels and the largest step on that sheet. The list is in `tools/harness/gfxjudge.md`, and the judge
    (`gfxjudge.py own`) enforces it: a pair that is not listed, or a listed one with more pixels or a larger step, fails.
    Another cell file or other limits end them.
  - **The other 4** are two of the five mistakes accepted on 2026-12-29, planted a second time by TestBench, in the same cells and no
    larger. They are listed with their own sizes.
  - No limit changes. The exceptions of 1.11 stay as they are.
  - **References: one is added, none changes.** The frozen 64-bit client's own pictures of the 790 cells may be stored as an extra
    reference, compared to the byte (`gfxjudge.py same`) with those of a later build on the same card and driver (*owner,
    2026-12-30:* "You may store the 790 image reference."). It stands beside Direct3D 8's pictures, which stay and go on giving G6's
    verdict. It shows that a build draws as before, not that it draws right.

  **Why it is minor.** No client has to do anything it did not have to do under 1.11, and a client that declares `"1.10"` or
  `"1.11"` still conforms.
- 1.13 (2026-12-30): one named exception for small differences between the 64-bit and the 32-bit client, one calculated list for a ground texture, and
  new recordings of two scenes. No obligation of a client is added, removed or changed. Paired with a revision of EnB-Next's decision record 0003.
  - **O-PIX-4, condition (4)** (*owner, 2026-12-30:* "Yes to all six small differences"; passed on by EnB-Next's coordinator). Between the two recordings of
    the frozen client, 32-bit SDL_GPU and 64-bit, shifts of up to one pixel may be named rounding by their size; the larger ones are named draw by
    draw. The owner was told the ice particles' 2.5 pixels and the hull's 1.05 (501 pixels over 8 steps in the picture, the largest step 105), that an error
    below one pixel goes unnoticed, and that 2,082 draws have no measure. Part (c) has limits for depth, light, texture
    matrix, material and mesh colours, which a shift does not measure; (b) gives the sparks' sizes and names five more engine trails, the name label and the
    first engine trail (*owner, 2026-12-30:* "The contract is approved"; asked together whether these differences may stay, with their sizes, causes and
    the weak point, and whether this text is approved; passed on by EnB-Next's coordinator). The exception carries over to a
    later build only if its logs are equal to the kept ones.
  - **O-DRW-1** (*owner, the same answer*). The ground texture of sector 2409 may have one of 14 calculated hashes per client. The owner was told that
    13 of the 32-bit ones are calculated only. The checker is `tools/harness/groundb30.py` (TestBench #204).
  - **References: two scenes are recorded again, nothing else changes** (*owner, 2026-12-30:* "Yes, the job board repair may go ahead"). Net-7
    leaves the status out of its reply to Accept Job. The frozen client took that as accepted; the original does not, and neither does the repaired client.
    `sb_jobs_accept` and `sb_jobs_fixed` are recorded with EnB-Next `76a03f7ad` as `next-transitional-x64-13991573` and `next-transitional-be06b189`
    (`baselines-det` #15). Every other scene keeps `next-transitional-x64-b052ad3d` and `next-transitional-910d9713`. The old recordings of the two
    scenes stay in the store, marked as replaced, and the tools refuse them as a reference (TestBench #205).

  **Why it is minor.** No client has to do anything it did not have to do under 1.12, and a client that declares `"1.10"`, `"1.11"` or `"1.12"`
  still conforms.
- 1.14 (2026-12-31): one named exception for the ship's shadow, and a table of accepted differences from the original for one frozen client, closed with gate G6's verdict. No
  obligation of a client is added, removed or changed. Paired with a revision of EnB-Next's decision record 0003.
  - **Section 13.3, drawn textures** (*owner, 2026-12-31:* "2. Approved."). The owner was asked whether "14 landing pictures count even though the game
    draws the ship's shadow itself". The 14 are named, for the frozen client's recordings only and picture by picture.
  - **O-DRW-5** (the same answer; asked: "For this frozen client only, the list of differences you accept replaces 'must be identical to the original'").
    For gate G6 the comparison with the original counts by `docs/g6-differences.md`, a stated exception to O-0.7 and O-DRW-4 for its rows. No comparator, tolerance or deviation changes.
  - **Causes that are not proven** (*owner, 2026-12-31:* "yes to all three"; asked: "May your acceptance count where the cause isn't proven?", with O-DRW-5's sentence quoted). For the rows of that table whose cause is "unknown" or "probable",
    and for gate G6 only, the owner's acceptance stands in place of the attribution that O-0.8 and G2 ask for, if the owner was told that the cause isn't proven.
  - **Test plan G6** ("2. Approved." again; asked: "Three spotlight settings stay untested, because no spotlight appears in any of our 2,654 recordings").

  **Why it is minor.** No client has to do anything it did not have to do under 1.13, and a client that declares `"1.13"` still conforms.
- 1.15 (2027-01-01): what only EnB-Next's 32-bit client and its Direct3D 8 renderer needed ends with them. Retail, client-exact and
  their shim are not touched. No reference, tolerance, deviation or comparator changes. Paired with a revision of EnB-Next's decision record 0003. The owner wishes both removed, and
  TestBench checked what they gave: their recordings are stored, except the logs behind 1.13's named exception (O-PIX-4's exception, "The logs"). The owner approved this version on 2027-01-01
  after a summary in plain words of what changes and what is lost; they were told they needn't read the text itself ("Do you approve the rule change as described?" "yes"; passed on by EnB-Next's coordinator, like the
  other answers of that day).
  - **C-DRW-4 and `D3D8LOG_DIR` withdrawn**, and with them the exception in C-ACT-2: only a client on Direct3D 8 could load the log-only proxy.
  - **C-PRC-3**: the bounded provision for `next-transitional` is taken out; it was to end with D3D8. The one for `next-transitional-x64` stays as it was.
  - **O-PIX-4**: no new pair of 32-bit builds. Direct3D 8's 790 pictures stay, protected. New: what they can still say, what it takes to change them, what a new cell needs, and that the way for
    `next-portable` is open. Later builds are held to the 64-bit client's own stored pictures (*owner, 2027-01-01*, asked by name: "yes"). Until the tools named there are built, a new driver has no verdict and no cell is added. EnB-Next's removal plan (`docs/engineering/phase-6-d3d8-removal.md`) let these pictures go; the paired PR corrects it. The client's own pictures
    are what later builds are held to, and stand beside Direct3D 8's, which are kept and not overwritten by them.
  - **Lost, and not replaced:** a verdict against Direct3D 8 after a change of the card or its driver, and on another card any verdict on the cells; new runs of `gfxjudge.py`'s `judge`, `planted` and `own` on a later build; a Direct3D 8
    picture of a new cell; the 32-bit client as a tool for questions about drawing and the rules engine, but for its kept builds.
  - **The named exception of 1.13**: its paragraph on later builds ends, since it needs a new 32-bit build. Later builds are held to the 64-bit client's own recordings.
  - **C-PRC-7, C-HST-7**: the name `next-transitional` stays for the stored recordings and the kept builds. Those are tools; each is measured by the version it declares.
  - **Test plan**: G2's swap rule moves to the 64-bit client. G5 (a): what judges a later change of the drawing, without the log-only proxy. G4 and G6 point here. G8: removing the 32-bit
    client is not the retirement it guards, and meets no part of it. The owner was asked both by name on 2027-01-01. G5 (a), "May the client's own drawing log judge
    later drawing changes?": "yes"; they were told that the independent second log needs Direct3D 8. G8, whether the 32-bit client may go before that checklist is finished: "yes, remove the 32-bit client and Direct3D 8";
    they were told that G8 still has to be met before `transitional/` as a whole goes.
  - **Test plan, the owner's review of the gates** (2027-01-01; asked point by point). Some of this asks for less than before, and the owner was told so:
    - **G8** freezes `next-portable`: its own P0 baselines are needed, and the transitional client's do not stand in for them.
    - **RD-07**: the comparison of Direct3D 8 with SDL_GPU made for G6 is the result and is not repeated. Later builds are compared with the 64-bit client's own pictures.
    - **LY-02**: the packet types still in use, on `next-portable`, each held to bytes that the VC6 build writes. Types that appear unused go out one by one, each after the check that the test plan describes. Before, the rule asked for all 263 on 32 and 64 bit; only recorded messages were checked.
    - **G8, cases** (added after the independent review, not part of the owner's answers above): a baseline counts only after its comparisons have passed, and a case for a part that `next-portable` lacks stays open until the owner takes it out by name.
    - **G7**: runs on the project's own Windows, Linux and macOS machines take the place of hosted CI. What has to pass is the same. The transitional client named there is the 64-bit one.

  **Why it is minor.** The one client that could fail a changed line is the 32-bit one. With this version test-status.md no longer lists it as a client under test; its kept builds are tools. `next-transitional-x64` loads no proxy, and its own provision
  in C-PRC-3 is unchanged, so it has nothing to do that it did not have to do under 1.14; a client that declares `"1.14"` still conforms.

## Appendix A. The shim binding for retail and the exact image

**Reach.** The shim patches import tables only, so the client's code and data are unchanged.

- **detclock** patches the imports of the program and of every module loaded from the program's folder, now or later
  (binkw32, Mss32, authlogin, BrowserEngine, and the Miles providers). It follows `LoadLibrary*` and `FreeLibrary`,
  and `GetProcAddress` hands out its hooks. System modules keep the real clock.
- **d3d8shot**, **detnet** and **d3d8shot_ui** patch the program's own imports, plus authlogin's WinINet imports (detnet) and its dialog and message box imports (d3d8shot, when authlogin.dll is loaded at the proxy's Init; TestBench #99).
- **mss32log** is the program's static `Mss32.dll` import, loaded before WinMain. The instance's real DLL becomes
  `mss32r.dll` (`clientrun.Inst.use_audio_log`). e2e installs it with `--audio`, and in every virtual-clock run in an
  instance without its log (no `MSS32LOG_FILE`), where it still counts the audio items for C-STA-1's `audio`.

**When it loads.** d3d8.dll is loaded by the renderer inside WinMain (WW3D::Init). Before that load the program has
already:

- created its mutex (0x526E3D);
- read `Trial` (0x526E68);
- made its first `Get_Milliseconds` call;
- run the CRT's `__tzset`.

The shim covers each of these: the mutex is renamed on disk per launch, `TZ=UTC0` is set, the clock is rebased, and
mss32log handles windows and dialogs from the first instruction.

**Shim-only obligations.** Retail's login path, kept for the binaries we cannot change. A native client does not implement these (C-NET-9 replaces them), and neither does a shim-bound client under the test profile (EnB-Next's transitional client from its Phase 3 step A2, proposed (client)): it leaves C-NET-1 (shim), C-NET-2 and C-NET-3, per C-NET-9.

| ID | Obligation | Shim |
|---|---|---|
| C-NET-2 | The account login is plain HTTP to the server's auth port, `GET /AuthLogin?username=..&password=..&serviceID=..&version=..`, answered `Valid=TRUE\r\nTicket=...`, with no TLS. The keep-alive is `http://SERVER:AUTH/misc/touchsession.jsp?lkey=%s`. The login is not gated. | shim: `Dn_InternetConnectA`, `Dn_HttpOpenRequestA`, `Dn_InternetSetOptionA` (in authlogin.dll's imports) |
| C-NET-3 | The registration state is fixed: registered, not a trial. It is never read from or written to the host. | shim: `Dn_RegOpenKeyExA` and the other `Dn_Reg*` hooks (`Registered` reads 1, `Trial` 0, writes are dropped and logged) |
| C-NET-1 (shim) | Retail reads its servers from two configuration files: `network.ini` (`[MasterServer]` and `[GlobalServer_Client]` Name and Port, and Name in nine other sections) and `auth.ini` (`[General]` `AAIUrl` and `LKeyUrl`). A read-only open of either is answered with the real file's bytes, those keys replaced, held in memory; nothing on disk changes. | shim: `Dn_CreateFileA`, `Dn_ReadFile` and the other four file hooks, `Dn_Rewrite` |

**Client exports.** The d3d8 proxy exports two functions by name, undecorated, for a client the shim binds
(EnB-Next's transitional client). The client looks each up once at start-up,
`GetProcAddress(GetModuleHandleA("d3d8.dll"), NAME)`, and does without it when it is absent (retail's d3d8.dll, an
older proxy):

- `void __cdecl D3D8Shot_Event(const char *line)` (main 5c4e457, PR #57): C-EVT-6 (b)'s lines into the event log
  through the proxy's `Log()`, with the same tick, lock and stamps (`@F`, `@F/k`) as the proxy's own lines, from any
  thread. Only lines starting `load: ` or `write: ` are logged; trailing CR and LF are stripped and one newline added,
  an inner CR or LF becomes a space, and a line over 1024 characters is cut there and ends ` (truncated)`. NULL or any
  other line logs `D3D8Shot_Event: refused (REASON)`. Before the proxy's Init, or with no log open, it does nothing.
- `void __cdecl D3D8Shot_State(const char *json)` (main b27d5c0, PR #64; `ship.vel` PR #75; `audio` in 1.3): C-STA-4. Its rules in
  full are `d3d8shot.c`'s header and `tools/harness/README.md`, "Client state log".

Two more exports serve mss32log, not a client: `D3d8shot_Frame` (the frame being drawn, C-FRM-1) and
`void __stdcall D3d8shot_Audio_Item(unsigned long frame)` (each audio item with its `f`, for C-STA-1's `audio`).

**File events (interim declaration).** A binary under the shim writes no `contract.json`, so the harness takes a run
whose event log holds a `load: ` or `write: ` line as logging C-EVT-6 (b), and any other run as logging (a)
(e2e's `Events`, `loadevents.py`, `baseline.py`; PRs #62, #63).

**Declared deviations (interim).** A binary under the shim writes no `contract.json`. For the transitional client,
whose `contract.json` does not exist yet, `tools/harness/deviations.json` stands in for it: entries of C-DCL-5's form,
keyed by build kind (the window tag e2e logs) and exe file name, changed only by a reviewed TestBench PR (O-0.6, 4).
A run's `contract.json`, once the client writes one, replaces the table. Retail and client-exact never have an entry.

| Build | Entry | Reference |
|---|---|---|
| `next-transitional`, `enb_transitional_client.exe` | LOGIN (0x0002, 137 bytes), `Name`, bytes `[68, 65]`, `zeroed_after_nul`, against retail and client-exact | EnB-Next 6568256db, `docs/migration/ledger.md` row "LOGIN name bytes": without `-GM_NAME` retail sends stale stack after the empty name; nothing reads past the NUL |

**Per-exe switches.** These are addresses in the exe, derived from its code (and its map, for client-exact) by
`detcensus.py barrier`. `detswitches.py` caches them by the exe's SHA-256 and sets them in `clientrun.Inst.use_proxy`
for every `virtual*` run. A variable already set wins, and an empty one turns its switch off.

| Variable | Retail 249f8524 | client-exact of 2026-12-14 | Contract obligation |
|---|---|---|---|
| `D3D8SHOT_BARRIER_LOADER=SITE,QUEUE` | `94A070,C01280` | `94A080,C00FA0` | C-BGW-2 |
| `D3D8SHOT_BARRIER_EXIT=START,...` | `40C39C` | `40561E` | C-BGW-3 |
| `D3D8SHOT_BARRIER_RELEASE=START,SITE,SITE` | `9FBA30,9FBA57,9FBB49` | `9FBA40,9FBA67,9FBB59` | C-BGW-4 |
| `D3D8SHOT_CLOCK_NOADVANCE=ADDR,...` | `9CF013` | `9CF023` | C-CLK-15 |
| `D3D8SHOT_CLOCK_REBASE=FLAG,ORIGIN` | `B72FF8,BE3A6C` | `B72FF8,BE3A5C` | C-CLK-2 |
| `D3D8SHOT_CLOCK_LOADPRESENT=PACKETS,FRAME` | `742835,7446FD` | `742835,7446FD` | C-CLK-14 |
| `D3D8SHOT_LODTRACE_AT` | (from the exe) | (from the map) | section 10.5 |
| `D3D8SHOT_STATEHOOK=FILE` | the file `statehook.py derive` writes from the exe and client-exact's map | the same | C-STA-3 |

**Shim-only and harness-side variables.**

- `D3D8SHOT_CLOCK=census`, `census60` and `virtual-fast`: diagnostics.
- `D3D8SHOT_CLOCK_TRACE`, `D3D8SHOT_TEXLOG`, `D3D8SHOT_DUMP`, `D3D8SHOT_DRAWTRACE`, `D3D8SHOT_DRAWTRACE_FILE`,
  `D3D8SHOT_LODTRACE`, `D3D8SHOT_LODTRACE_FILE`, `D3D8SHOT_STABLE_TRACE`, `D3D8SHOT_EVERY`: diagnostics
  (section 10.5).
- `D3D8SHOT_CURSOR=off`: the real-clock runs' cursor guard.
- `D3D8SHOT_NOREGISTER`: retail's BrowserEngine COM registration.
- `D3D8SHOT_DIALOGS`: debugging.
- `BINKW32LOG_FILE`: the movie proxy's log (C-MOV-3; TestBench #141, merged).
- `MSS32LOG_PASSIVE`, `MSS32OBSERVER_FILE`: the passive Miles logger beside a native client (TestBench #147, merged): an
  experiment, never a gate result, so no exception to C-ACT-2's rule.
- `TZ=UTC0`: set by `use_proxy`.
- `DETNET_GATE=0`: `run.py`'s switch for the gate.
- The harness's own: `ENB_E2E_*` (frames, offset, quantum, hold, lease, stable, audio), `ENB_OWN_MUTEX`,
  `ENB_AUDIO_PROXY`, `ENB_CLIENT_SLOTS`.

**What the shim does not cover:**

- Miles' status queries and end-of-sound callbacks, which no client under test calls, are forwarded and run on real
  time (C-AUD-6; the guard of TestBench #139 fails a run that calls one);
- `AIL_background` answers 0, not what Miles' real-time service says (C-AUD-8; TestBench #144);
- logged positions and remaining loops are the model's, not Miles' (C-AUD-5's table), and the sign of a zero is lost
  (C-AUD-7);
- system modules and system threads read the real clock;
- Miles' and Bink's threads run on real time, measured harmless for draws;
- reads before d3d8.dll loads are covered only by the cases listed above.

## Appendix B. Formats

**B.1 The queue** (`D3D8SHOT_QUEUE`; written by `framesched.Schedule._write` in one write per step). One entry per
line, released in file order:

- `m FRAME HWND MSG WPARAM LPARAM`: a message for frame FRAME. FRAME is decimal; the other fields are hex.
- `s FRAME NAME`: a shot of frame FRAME.

**B.2 The event-log vocabulary** (C-EVT-1, C-EVT-6). These are the lines e2e and the scenarios match, each in the
form below after the `%10lu [@F ]` prefix:

| Line | From |
|---|---|
| `CreateFileA("PATH", R, disposition D) = ok` (access `R`, `W` or `RW`; `= failed`): C-EVT-6 (a) | `Hook_CreateFileA` |
| `load: NAME = ok SRC SIZE HASH`, `load: NAME = missing`, `write: TARGET = ok`, `write: TARGET = failed`: C-EVT-6 (b), section 9.1 | the client: through `D3D8Shot_Event` under the shim (appendix A), natively otherwise |
| `D3D8Shot_Event: refused (REASON)` | `D3D8Shot_Event` |
| `input: replayed key 0xVK[ +shift][ +ctrl][ +alt][ sys][ repeat]`, `input: replayed key-up 0xVK[ sys]`, `input: replayed mouse 0xMSG at X, Y`, `input: window H`, `input: NOT REPLAYED (dropped) ...` | `In_Take` |
| `draws-stable event on (...)`, `frame N: draws stable F frames M ms (D draws, U flat, sig S, K known)` | `Init`, `Stable_Present` |
| `schedule: LATE input: frame A, not B`, `schedule: [LATE ]shot NAME at frame F`, `schedule: hold after frame N given up after M ms (limit L)`, `schedule: bad queue line: ...` | `Schedule_Present`, `Hold_Wait`, `Schedule_Read` |
| `frame N: mark NAME`, `frame N: trigger NAME ...`, `frame N: saved PATH (WxH, format F)`, `frame N: draw log PATH: ...` | `Trigger_Mark`, `Frame_Present`, `Save_Back_Buffer`, `Write_Draw_Log` |
| `CRASH: ...`, `CRASH regs: ...` | `Safe_Crash_Log` |
| `API("CAPTION", "TEXT", type 0xT) from MODULE: not shown (D69), IDOK returned` (API `MessageBoxA`, `MessageBoxW`, `MessageBoxExA` or `MessageBoxIndirectA`; MODULE the calling module, TestBench #99), `DialogBoxParamA(...): not shown (D69), IDOK returned` | `Safe_Box_Log`, `Safe_DialogBoxParamA` |
| `contract: 1.9 profiles ...` | proposed (C-DCL-2) |

The shim also logs set-up lines at start (`input: hooked ...`, `desktop: ...`, `schedule: frame map ...`). Those come
before any wait is anchored. A native client MAY log its own set-up lines before its first frame.

**B.3 The trigger** (C-UI-1): a first line of `NAME`, `mark NAME`, or
`gadgets ID KERNEL LOGINVT CLIENTVT PROBE [STEP]`. The gadgets answer is described in `d3d8shot_ui.c`'s header.
e2e writes the file as `.tmp` and renames it into place (`e2e.py` `_trigger`).

**B.4 The control channel and the gate.**

- The control words (C-HLD-1): `<i` presented, `<i` limit.
- `hold.txt`: `# frame (presented) limit (when released) real_ms`, then `N L MS`.
- `detclock_frames.txt`: `# frame virtual_ms main_calls main_hash main_sleep_ms spin_advances other_calls
  barrier_waits load`; the first two columns are the contract's.
- The gate: client to server `sync T N\n`; server to client `t=T out=tPORT:BYTES,...,uPORT:BYTES in=R\n`.
- `detnet_gate.txt`: `FRAMES T SENT ANSWER`.

**B.5 The device draw log** (C-DRW-1; `Write_Draw_Log`).

- Top-level keys: `format` (`"d3d8shot-drawlog 2"`), `texture_matrices`, `shot`, `frame`.
- `counts`: `draws`, `DIP`, `DP`, `DPUP`, `DIPUP`, `views`, `projections`, `textures`, `lost`.
- `texture_life`: `created`, `released`, `live`, `untracked`, `kinds_lost`, `kinds[]`.
- `render_states[34]` and `stage_states[13]`: the names.
- `textures[]`: `id`, `type`, `w`, `h`, `format`, `levels`, `usage`, `pool`, and `hash` (FNV-1a 64 of level 0's rows
  with the X bits masked).
- `views[]`, `projections[]`: 16 floats each.
- `sets[]`: `{draw, view or proj: index}`.
- `draws[]`: `i`, `call`, `prim`, `prims`, `verts`, `stride`, `fvf`, `tex[2]`, `view`, `proj`, `world[16]`, `rs[34]`,
  `ts[2][13]`, and `texm[]` of `{s, ttf, tci, m[16]}`.
- Floats are `%.7g`, with `null` for a non-finite value, and from format 2 on also their binary32 bits as 8 hex digits,
  which are what is compared.

**B.6 The audio log**: `tools/harness/README.md`, "Audio log" (the schema), and `baseline.py:audio_summary` (the
stored form).

## Appendix C. Harness work for the native binding (proposed)

e2e.py, detrun.py and the comparisons keep their logic. The launch code and a few readers need these changes:

1. `clientrun.Inst.use_proxy` and `use_audio_log`, and `run.py` start: for a native client (window tag
   `next-portable`, or a `contract.json` with `"binding": "native"`), copy no proxy DLL, run no `detswitches.apply`
   (its addresses are a 32-bit exe's), add `-HARNESS` to the arguments, and set the native keys (`ENB_NET_PROFILE`,
   the roots `ENB_DATA_ROOT`, `ENB_USER_ROOT`, `ENB_TEMP_ROOT` and `ENB_CREATOR_DIR`, `ENB_BACKBUFFER`,
   `ENB_GPU_ADAPTER`). For a shim-bound client that honours the user-file roots (C-PRC-8; decided before launch by its
   kind from the harness's list that test-status.md records, today the transitional client, window tags
   `next-transitional`, from EnB-Next's PR #88, and `next-transitional-x64`) or takes the Creator's
   files off the program's `CreateFileA` (C-PRC-11), set `ENB_USER_ROOT` and `ENB_TEMP_ROOT` to fresh, empty folders
   of the run's own outside the instance, and `ENB_CREATOR_DIR` per launch to the folder `D3D8SHOT_CREATOR_DIR` names
   (T1, TestBench's task in EnB-Next's phase-2 user-files design, section 7; built, PR #82, `userroots.py`); the roots' lifetime as section 3 says (fresh with a restored instance, carried over with `--no-restore`); report a client's early exit as a clear failure with its exit code and its stderr text (C-PRC-8; built with T1); retail's and client-exact's launch environment stays unchanged; the output-files diff (test plan C4) then reads the client's files from `ENB_USER_ROOT` (T2, the output-files task of the same section; built, PR #84, `outfiles.py`, a command of its own and not part of `verify --exact`, because the stored runs hold no output files); the read-only run of the instance (T4) is built (TestBench #86, `readonly.py`), its `release\authlogin.log` allow to be kept to an instance that holds `authlogin.dll` and its check of `network.ini` (always) and `auth.ini` (when opened) served from memory to become, under the test profile, an assertion that neither file is opened (C-PRC-8, C-PRC-11; proposed); for a client kind that takes the test profile (C-NET-9; decided before launch by kind from `clientrun.NET_PROFILE_KINDS`, as for the roots), set `ENB_NET_PROFILE=test`, have the output-files diff ignore `settings/enb.lock` (C-PRC-5) and name exit code 78 in the early-exit report (built: TestBench #126, `outfiles.py`, `userroots.py`); under the network profile, refuse a shim run that relies on the shim's rewrite (no `ENB_NET_PROFILE=test`,
   no harness configuration read natively) and whose `detnet.log` does not show `network.ini` and `auth.ini` served
   from memory (C-PRC-11); never one that has moved to harness configuration.
2. `framesched.Schedule`: the file-backed control words (C-HLD-7) on every OS for a native client, and as an option
   for the shim on Windows.
3. `baseline.py compare-runs` and `verify --exact`: read `contract.json` and report NOT DECLARED (C-DCL-4; its
   `"deviations"` they already read, O-0.6); for a
   cross-client pair, compare messages byte-exact from `GLOBAL_CONNECT` on, the sign-in by its fields and a `ServerInfo` request reported, not compared (O-NET-1),
   float fields by O-NET-4's reviewed rules; the step-anchored pairing (O-0.5); the state log (today
   `statelog.py compare`, on its own); for two builds of one client across a sign-in change, the sign-in's HTTP lines listed wherever they fall (O-NET-1). The same-client split at the first `GLOBAL_CONNECT` (O-NET-1, test plan G2) is built (`verify --exact --split-at GLOBAL_CONNECT`, PR #100). The load events per frame (section 13.5) are built (PR #63), and so are the audio values (C-AUD-4, O-AUD-2: the summary's schema 2, PR #81).
4. A reader and comparer for `sem_*.json` (TestBench #137, merged); its follow-up (section 13.3, "To build"; O-DRW-1,
   O-DRW-4, O-DRW-5).
5. `_det_idle_nomovie` (T-CORE-0) is written (TestBench #129). The scenarios' file patterns on `load:` and
   `write:` lines and e2e's load events (derived as the lines come, or a binding (b) client's own, its `CreateFileA`
   lines left out of the waits and of `wait-quiet`) are built (PRs #62, #65).
6. The shim:
   - write `contract.json` and the `contract:` line;
   - the `rgba8` hash (section 13.3; TestBench #137, merged); hex floats in the device draw log are built (PR #18);
   - the guard on Miles' real-time functions (C-AUD-6; TestBench #139, merged) and `AIL_background`'s answer (C-AUD-8;
     #144, merged).
7. Non-Windows equivalents of the job object, `deskguard.py` and the client lock (`clientlock.py`'s paths).
8. Withdrawn in 1.15: the log-only proxy (C-DRW-4).
9. Comparator changes 1.9 proposes, each its own PR with an integrity review: the end of the last scenario for load
   events and gate rows (O-EVT-4, O-NET-5) and `g4cmp.py` aligned with it (section 14); `hold.txt` checked per run
   (section 14); a pilot scenario named NOT RUN (C-CAP-7); an empty declared audio log as NOTHING COMPARED (C-AUD-7); the table of intended audio
   differences (O-AUD-3); the native movie log and retail's schedule (section 13.6); the marking of a provisional
   baseline (test plan 7.2).

## Appendix D. Resolutions of the open design questions

Each item is **EnB-Next's position**, recorded here and only here; EnB-Next's decision record 0003 links to this
appendix at the pinned tag. Where a position changes an obligation, the body above already says so.

1. **Frames.** The goal is present for present: the game loop is ported, including the loading screen's present per
   message and WinMain's splash sleep; batching happens below the frame point (C-FRM-2). Per-step alignment (each
   step's anchor and `frame_input`, as `audio_slices` cuts audio) is allowed as an alternative pairing for
   cross-client oracles (O-0.5). Core conformance is self-exactness (section 14).
2. **Clock origin.** The virtual clock's 0 is activation (C-ACT-4). The game-clock origin is renderer initialization,
   the point where retail's `Get_Milliseconds` is measured from under the shim (C-CLK-2), so LOGIN's `TimeSent` and
   the W3D sync times can equal retail's; under the network profile they must.
3. **Input.** Translating Win32 messages is accepted for v1 (C-INP-4). A neutral encoding is v2.
4. **Control words.** The file-backed 8-byte mapping is accepted, with W0 written with release ordering (C-HLD-7,
   C-HLD-8). The queue and the trigger stay files; there is no socket.
5. **No windows.** SDL3 gives no swapchain for a hidden window, Wayland cannot position windows, and macOS clamps
   them to the screen. So the native binding renders to an offscreen target of the configured size with no
   swapchain. Its frame point is the present-equivalent, the end of the frame's submission (section 1, C-FRM-2,
   C-CAP-1), and it meets C-PRC-3 by never showing a window. Unproven until EnB-Next's Phase 6 renderer spike.
6. **Names and file events.** EnB-Next's position is the load-event layer (C-EVT-6, section 9.1): which content the
   game asked for, what it got, and the frame it reached the game. That is what a player can be affected by, and it
   is compared exactly, against retail too (O-EVT-1). The VFS is free in mechanism: open counts, probe order, packing
   and caching below the file layer. Retail's probe lines are one binding of C-EVT-6, from which the harness derives
   the events. The scenarios match load and write lines (section 9). Gadget names come from the game data and carry
   over (C-UI-2). In 1.1 this item kept the probe lines (C-EVT-2, withdrawn in 1.2).
7. **Draw matching.** The semantic log is emitted at the scene layer before batching, in submission order, so it is
   compared in order within a layer, with a per-layer multiset as a diagnostic fallback (O-DRW-4; O-DRW-2 in 1.1; the
   exception for depth-sorted draws removed in 1.9, EnB-Next having withdrawn its request for it). `mesh` carries
   both the asset name and a content hash of the canonicalized attributes. Textures by form, per section 13.3.
8. **Draws-stable.** EnB-Next emits it, with a 2D layer and creation serials in a deterministic order; the signature
   needs only to be self-consistent (C-EVT-5).
9. **The message server.** EnB-Next implements `msgserv` (C-EVT-4), so no ready line is needed; if a later minor version adds one,
   the client emits both.
10. **Audio.** OpenAL Soft through a loopback device. Position, status and end-of-sound come from a virtual-clock
    model (C-AUD-5, C-AUD-6); the game asks the device for none of them. Sounds are named by a hash of the exact MIX bytes
    before decode, matching Miles' `hash:size` (C-AUD-2).
11. **Floats.** The client's arithmetic is its own, deterministic and bit-identical across its platforms (C-HST-7);
    the build rules are EnB-Next's decision record 0003's. Against retail only the discrete layers are compared
    exactly (O-0.7): floats and pixels differ by design, with no tolerance fitted to observed deltas, and every
    discrete difference is fixed or attributed to the specific float decision (O-0.8). Floats on the wire are compared
    by field under reviewed rules (O-NET-4). Reproducing VC6's x87 arithmetic is not a goal. In 1.1 this item made the
    transitional client, built `/arch:IA32` (x87), the bit-level comparator for retail.
12. **Movies.** From Phase 5: FFmpeg's Bink decoder with Bink's own colour rule, compared by section 13.6. No Bink in the
    portable client before that. Core gets a movie-free control, T-CORE-0 (`_det_idle_nomovie`,
    proposed), skipped natively by `ENB_NO_MOVIE`; retail has no such switch (section 14).
