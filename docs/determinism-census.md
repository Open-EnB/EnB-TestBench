# Determinism census, the virtual clock and the frame barrier (test-plan section 2, phases 0-2)

Where the client reads time, sleeps, waits and starts threads; what the clock layer (`tools/harness/detclock.c`,
built into the d3d8shot proxy) does with each; and what two runs under it measure. Retail is the Net-7-era
`client.exe` (249f8524) in an instance copy; "ours" is the EnB tree's `build/programs/client-exact/client-exact.exe`
(D326). Measured 2026-12-15/16 by builder `clock` on branch `det/clock`.

## How to run it

One flag turns the whole layer on: `python tools/harness/e2e.py run SCN --det` (`detrun.py` runs take it by
default). `--det` sets `D3D8SHOT_CLOCK=virtual` and the draw log; every `virtual*` run then gets the
exe-specific switches below (the barriers for the loader, one-shot workers and WWAudio's release thread, no-advance,
rebase, load presents) from `tools/harness/detswitches.py`,
called where `clientrun.py` prepares a client's environment (`use_proxy`: e2e, detrun, `clientrun.py run`, the
test server's `run`). They are derived from the exe about to start (and the .map beside it), cached by their
SHA-256 in `.work/det-switches-cache.json`, and written to the run's output (e2e.log). A variable already set wins
(experiments); an empty one too, which leaves that switch off. The addresses in the table are what was derived on
2026-12-16.

| Environment | Effect |
|---|---|
| `D3D8SHOT_CLOCK` unset | nothing patched, nothing changes (every existing run) |
| `D3D8SHOT_CLOCK=census` | the imports below counted per thread and caller, the real functions answer |
| `D3D8SHOT_CLOCK=census60` | census, and Present paced to 60 a real second (the real clock's control for fixed-frame shots) |
| `D3D8SHOT_CLOCK=virtual` | counted, and answered from the virtual clock (below) |
| `D3D8SHOT_CLOCK=virtual-fast` | virtual, without real sleeps or pacing (e2e misses its first event with it: below) |
| `D3D8SHOT_BARRIER_LOADER=SITE,QUEUE` | the frame barrier for the texture loader (phase 2, below): retail `94A070,C01280`, ours (client-exact of 2026-12-14) `94A080,C00FA0` |
| `D3D8SHOT_BARRIER_EXIT=START,...` | one-shot workers finished at the next Present (below): retail `40C39C`, ours `40561E` (the lightmap worker) |
| `D3D8SHOT_BARRIER_RELEASE=START,SITE,SITE` | virtual only: WWAudio's delayed-release thread passes only at a Present that finds its virtual deadline passed (the release barrier, below): retail `9FBA30,9FBA57,9FBB49`, ours `9FBA40,9FBA67,9FBB59` |
| `D3D8SHOT_CLOCK_NOADVANCE=ADDR,...` | the main thread's timed waits returning (two levels up) to ADDR do not move the virtual clock: the lock spin of `FastCriticalSectionClass::Thread_Safe_Set_Flag`, retail `9CF013`, ours `9CF023` (residue 4 below) |
| `D3D8SHOT_CLOCK_REBASE=FLAG,ORIGIN` | virtual only: Get_Milliseconds' origin (read before the layer loads, on the real clock) set to the virtual clock's start: retail `B72FF8,BE3A6C`, ours `B72FF8,BE3A5C` (the login page, 6 below) |
| `D3D8SHOT_CLOCK_LOADPRESENT=PACKETS,FRAME` | virtual only: a Present made by the loading screen's render in the packet loop (`SpaceClientClass::Process_Packets`) leaves the clock; the frame's own loading render keeps its step: retail and ours `742835,7446FD` (the flight, 7 below) |
| `TZ=UTC0` | set by `clientrun.py` for every `virtual*` run (unless TZ is set): the CRT's time zone, read before the layer loads (residue 5 below) |
| `D3D8SHOT_CLOCK_TRACE=A-B` | every hooked main-thread call of frames A..B to `detclock_calls.txt` (frame, function, caller, caller's caller, argument, virtual ms) |
| `D3D8SHOT_FRAMES=F,...` with e2e | fixed-frame shots, each draw-logged (`shot_frame_NNNNN.json` / `.png`) |
| `D3D8SHOT_TEXLOG=1` | every CreateTexture to `texlog.txt`: Present, thread, size, levels, format, kind, the client's return addresses |

`python tools/harness/detcensus.py barrier [--exe EXE --map MAP]` prints the barriers' and the no-advance addresses
for an exe from its code (retail without a map; ours moves them at every link, so give its map).

e2e passes the environment through (`env = dict(os.environ)`), so the other variables are given to it as they are:
`D3D8SHOT_CLOCK=virtual D3D8SHOT_FRAMES=30,60,... python tools/harness/e2e.py run _det_idle --retail --instance X`.
Output beside the draw logs: `detclock.json` (the census, rewritten every 300 Presents: e2e kills the client),
`detclock_frames.txt` (per Present: virtual ms, the main thread's hooked calls and their hash, its sleep ms, the
spin guard, other threads' calls), `detclock.log` (modules patched, threads created, the watchdog's dumps).
`python tools/harness/detcensus.py show RUN [--map MAP]` names the census (client.py for retail, the map for ours),
`frames A B` finds the first frame two runs part, `shots A B` compares every shot's draw log byte for byte and its
pixels exactly.

## The virtual clock (what `virtual` does)

- Reach: the import tables of client.exe and every module loaded from its folder, now or later (client.exe,
  mss32, authlogin, binkw32, mp3dec.asi, mssds3dh.m3d, mssfast.m3d, BrowserEngine; LoadLibrary* and FreeLibrary
  are hooked in them to follow later loads), and GetProcAddress hands out the hooks. System modules keep the real
  clock. Installed at d3d8.dll's DLL_PROCESS_ATTACH: client.exe loads D3D8.DLL in WW3D::Init inside WinMain; the
  one earlier clock read (WinMain's `StartupTickCount = GetTickCount()`, 0xBDBE4C) is never read back.
- Time: units of 1/60000 s from 0 at install. **The main thread** (the one that loads D3D8.DLL, WinMain's; every
  Present came from it in every run, `present_off_main` 0) moves it: `Sleep(n)` by n; **a finite timed wait** (
  `WaitForSingleObject` / `WaitForMultipleObjects`, timeout t > 0) by t whatever its result (not when Miles calls
  them: its waits for its own timer thread, since 2026-12-16; nor the lock spin's, `D3D8SHOT_CLOCK_NOADVANCE`); each **Present** to
  the next 60 Hz boundary (exact, a multiple of 1000 units); a spin guard (+1 ms at the 10000th clock read without
  an advance) never fired in any run. Other threads read it and never move it; their sleeps and waits stay real.
- Values: `timeGetTime` / `GetTickCount` 0x60000000 + elapsed ms; `QueryPerformanceFrequency` 3000000, QPC 50 per
  unit; wall clock 2004-03-16 12:00:00 UTC + elapsed (`GetSystemTime(AsFileTime)`, `GetLocalTime`), time zone UTC
  (`GetTimeZoneInformation` bias 0, TIME_ZONE_ID_UNKNOWN); `GetMessageTime` the virtual ms.
- The random key seed: the program's own GetDiskFreeSpaceA, GetComputerNameA, GetUserNameA and the\n  GetCurrentProcessId after them answer constants (`SecureRandomClass::Generate_Seed` 0x9E36E0; test-server.md §9).\n- Real time: the main thread's sleeps and waits still take their real time, and each Present waits until the real
  time since install has caught up with the virtual clock (it never runs ahead of the wall clock).

Three calls this needed, each found by a run:
1. **Sleeps stay real** (v1, v2: `virtual-fast`): WinMain sleeps 4000 ms after the splash (0x526DE0+0x4D6); msglisten
   connects to the client's debug channel during it. Returning at once, the client sent 'Server initialized & ready
   to go' before msglisten listened and e2e failed at `_login:10`.
2. **Timed waits move the clock** (v3-v6: hung at world entry, watchdog dump): while the sector initializes,
   `SpaceClientClass::Render` (0x744690) returns before drawing, so no Present comes; the main loop only cycles
   through `ThreadClass::Switch_Thread`'s `WaitForSingleObject(event, 1)` (0x9DF050), and the virtual clock stood
   still: START_ACK never came. Counting the main thread's timed waits fixed it (v7-v10 pass).
3. **Paced to real time**: unpaced, the login screen ran at 1155 frames a real second (19 virtual seconds a second);
   network timeouts and e2e's real-time waits would then see a fast-forwarded client.

## The census (world_entry, the real clock: retail run c1, ours oc1)

Calls over one world_entry session (movie, login, character select, world, 5 s), 22800 Presents retail, 23400 ours
(unthrottled). Callers are the return address and, after `<-`, the first return address above it on the stack (a
scan, not a frame walk: mostly the caller's caller, sometimes a stale word). Ours names the same functions at its
own addresses (`.work/log/oc1-show.txt` style output from `detcensus.py show --map`).

| Source | Calls (retail / ours) | Threads | Top callers (retail) | Verdict |
|---|---|---|---|---|
| `timeGetTime` | 172797 / 176395 | main (all but ~90), Bink thread, WWAudio release thread | `Get_Milliseconds` 0x4A3B40 <- `KernelClass::Run_One_Cycle` (+0x70, +0x270), `LoginTaskClass::Render`, `SpaceClientClass::Do_Frame`, `GadgetSlider::Is_Over`; `AudibleSoundClass::Update_Play_Position` 0x9FDD90; `TextureLoader::Update` 0x949990 <- `WW3D::Begin_Render`; `SoundSceneClass::Collect_Logical_Sounds`; `Sound3DClass::On_Frame_Update` | **virtualize** (done) |
| `GetTickCount` | 10143 / 10136 | main | `SettingsStoreClass::Unknown_7CB6F0` 0x7CB6F0 <- `LoginTaskClass::Run`, `ClientTaskClass::Process_Sector`; `SettingsStoreClass` ctor 0x7C97B0; `SecureRandomClass::Generate_Seed` 0x9E36E0 (once) | **virtualize** (done) |
| `QueryPerformanceCounter` / `Frequency` | 30492 / 31770 | Miles timer thread (mss32+0x1530), main (Bink, Miles), Bink thread | binkw32+0xC376 (Bink's clock, main), mss32+0x20F7 / +0x2157 (Miles' service), QPF once (binkw32+0xC320) | **virtualize** (done: the movie is frame-exact, below). The CPU-speed probes (0x9E76F0 / 0x9D49B0) never ran |
| `GetLocalTime` + `GetSystemTime` | 10103 + 10099 / 9517 + 9513 | main | the CRT's `time()` 0xA2808D (55 callers: `DurationAccessorClass`, `KVTickSecondsClass`, `KVTenthsSecondsClass`, `RateClass`, `CordChannel`/`CordCon`, the login greeting `LoginInterface::Unknown_5ADA50`, `SetClientTimePacketClass`, `MessageTimePacketClass`, chat date stamps) | **virtualize** (done: fixed epoch, UTC) |
| `GetSystemTimeAsFileTime` | 2185 / 2043 | main | the CRT's `ftime()` 0xA2B42F (`Wtime`, `Xtime`: `TCPMgr::pumpWriters`, `CordMgr::Pump_Connections`), `clock()` (`SplineDatabaseClass::Open_Database`) | **virtualize** (done); the network's timers, so also **gate** |
| `GetTimeZoneInformation` | 5 / 4 | main | authlogin (2), `ftime`, `time` | **virtualize** (UTC) |
| `GetMessageTime` | 54 / 54 | main | 0x4314C0, 0x4307A0 (the input path) | **virtualize** (done); when input arrives is phase 4 |
| `Sleep` | 6 / 6 | main only | WinMain 4000 ms (the splash), Miles 1-2 ms (5) | **virtualize** (done, still real) |
| `WaitForSingleObject` | 58359 / 60411 | texture loader 17383, Miles 7658 + 1113, main 31954, Bink 236, WWAudio 15 | loader: `Switch_Thread` <- `LoaderThreadClass::Thread_Function` 0x949FA0 (1 ms each); main: `Switch_Thread` <- `SpaceClientClass::Render` (1 ms, each world frame), Bink polls (0 ms), Miles' mutex mss32+0x12704 / +0x13E9A (INFINITE); Miles' timer thread (1 and 5 ms) | main's timed waits **virtualize** (done); loader **barrier**; Miles **harmless** for draws (audio, phase 5); Bink **harmless** (the movie is frame-exact); the WWAudio release thread's `WaitForSingleObject(event, 2000 + rand() % 1000)` **barrier** (below) |
| `WaitForMultipleObjects` | 196 / 116 | Bink thread (0 ms polls), main and Miles once (INFINITE) | binkw32+0x1DA24 | **harmless** |
| `CreateThread` | 6 / 6 | main | the threads below | - |
| network (WS2_32) | not hooked | main (TCPMgr, UDP) | `SetClientTimePacketClass::Process_Packet` sets `ServerTimeOffset` from the server's stamps and the arrival | **gate** (phase 3) |

Threads (retail and ours alike; `detcensus.py show`, `all_threads`):

| Thread | Start | Created by | Verdict |
|---|---|---|---|
| main | WinMainCRTStartup | - | the clock's owner |
| texture loader | `ThreadClass::Internal_Thread_Function` 0x9DEE60 running `LoaderThreadClass::Thread_Function` 0x949FA0 | `beginthread` <- `ThreadClass::Execute` | **barrier**: v7 / v8 created two texture kinds in the other order (`texture_life.kinds` 17 / 18 swapped); one task per loop, queue root `_BackgroundQueue` at 0xC01280 in retail |
| Miles service / timer | mss32+0x1530, mss32+0x20C30 | mss32 | **harmless** for draws (audio events: phase 5); its QPC reads are virtual |
| Bink I/O (two) | binkw32+0x1D940 | binkw32 | **harmless** (the movie's frames are equal in every virtual run) |
| WWAudio delayed release | `WWAudioThreadsClass::Delayed_Release_Thread_Proc` 0x9FBA30 | `beginthread` <- `Add_Delayed_Release_Object` | **barrier** (`D3D8SHOT_BARRIER_RELEASE`, below). Not harmless, as this table said until 2026-12-16: freeing a 3D sound frees its attached render object (the sound's destructor hands its HLOD to `Release_Later`, SoundSceneObj.cpp:141-142, flushed by the main thread), so the frame its particle emitters leave the scene was the thread's real-time wake |
| system threads (ntdll thread pool, the driver, COM) | ntdll+0x54F80 etc. | Windows | not patched; read the real clock |
| never started in retail | `LandClass::Update_Lightmap_Threaded` 0x46DDD0 (its worker `Lightmap_Thread` 0x46D880, thunk 0x40C39C) and `SettingsStoreClass::Start_Check_Thread` 0x7CB8A0: no reference to either function or to its thunk (0x404958, 0x40D7E7) anywhere in client.exe | - | **harmless** (dead code; the exit barrier below would serve the lightmap worker in a build that calls it) |
| the lkey check | `Check_Thread_Proc` (thunk 0x406E56), created by `SettingsStoreClass::Unknown_7CB6F0`'s CreateThread 0x7CB816, polled with GetExitCodeThread every frame of the login and game tasks | 0x7CB6F0 | first 90 minutes (virtual) after the settings store is made (`NextLKeyCheckTime = now + 5400000`), then every 15-115: no scenario reaches it. **gate** (an HTTP check) and the exit barrier (`D3D8SHOT_BARRIER_EXIT=406E56`) |
| not started in world_entry or play1 | `RenderStateClass` 0x4580D0, `ThreadFactory::startThread` 0x8B52D0 / 0x8B5360, UDP 0x8C1C0C | - | not checked |

play1 (a recorded session in space, census run p1) starts the same six client threads as world_entry and no other.

## Measurements

All retail unless named; run folders under `.work/runs/` of this worktree (not committed).

**The screens before the server, no input** (`_det_idle`: the movie plays unskipped, the login screen, nothing
typed; the only outside input is the version check). 18 fixed frames 30..3000, each draw-logged. **All 18 lie in
the movie** (the login page starts at frame 4605): the table says nothing about the login page, which was not
frame-exact (builder input's finding; the login page below):

| Pair | Clock | Draw logs equal | Pixels equal |
|---|---|---|---|
| i1 / i2, i1 / i3, i2 / i3, i1 / i4 | virtual | 18 / 18 each | 18 / 18 each |
| ip1 / ip2 | census60 (real clock, 60 Hz) | 9 / 18 (frames 200-1200, 2400 differ) | 9 / 18 |
| o1 / o2 (ours) | virtual | 18 / 18 | 18 / 18 |
| i1 / o1 (retail / ours) | virtual | 18 / 18 | 18 / 18 |
| f1 / f2, i1 / f1, f1 / f3 (ours), i1 / bi1 | virtual with the barriers on (the final build, commit c33b1e2's DLL) | 18 / 18 each | 18 / 18 each |

(An unpaced census control, ic1 / ic2, also matched 18 / 18: unthrottled at ~2200 frames a second its frames
30-3000 cover only the first 1.4 s, the splash. census60 is the fair control.) Frame counts: every virtual run has
the same virtual ms at every frame (`detcensus.py frames`: "virtual ms equal in all 3300").

**world_entry** (login, character select, the world; e2e's clicks and its `shot world` trigger are timed in real
time, as today):

- v7 / v8 (virtual): the first difference is input. Frame 39: v8 took the movie-skip click (`GetMessageTime`
  0x4314E9, `timeGetTime` 0x76C53B in the movie task), v7 a frame later (`detclock_calls.txt`). From there the frames
  part, and the trigger shot lands on frame 1081 in one run, 1073 in the other.
- The virtual ms per frame also part in the world runs: v7 / v8 first at frame 933 (19550 against 20150 ms), the
  sector's load, where the main thread's 1 ms `Switch_Thread` waits move the clock as many times as the real load
  takes (the barrier's job: the load's waits counted, not timed).
- v9 / v10 (virtual), fixed frames 1100..1350 in the world: of 170 draws, **all equal in order, textures, render
  and stage states and the view**; what differs is (1) draws 7-9, the planet: its angle moves at the same rate in
  every run (-0.0412 degrees per 50 frames: the virtual clock drives it) with a constant offset per run (0.0165
  degrees, about 20 frames, between v9 and v10); `SetClientTimePacketClass::Process_Packet` sets
  `ServerTimeOffset` from the server's stamps and the packet's arrival: **gate**; (2) one 64x64 quad of the 2D
  layer (draw 167) that blinks with a period of about 200 frames, its phase per run: a timer started at an event
  the network or input places (not checked which); (3) the texture kinds' creation order (loader: **barrier**).
  Pixels: 34000-42000 differ per frame, from these.
- ov1 (ours, virtual) against v10: the planet's angle is equal to v10's at every frame 1100-1400 (the same offset
  by chance of arrival), the blink and the loader order differ the same way.
- c1 / c2 (census, real clock): the same 170 draws in the same order; the planet and the blink differ too.

**The pointer-keyed-container question.** No draw-order difference was seen between any two runs: the world's 170
draws came in the same order in v7, v8, v9, v10, ov1, c1 and c2 (`detcensus.py draws`: "same multiset, equal in
place without the world matrix: 170 of 170"); the login and movie frames' draws too. Heap addresses do differ
between runs (other threads allocate at their own pace), so a container keyed by pointer that orders draws would
show here; none does in these scenes. Not checked: scenes with many objects of one kind (space with ships,
stations with NPCs), where a sort by pointer would first show.

**Main-thread call counts.** Between two virtual runs the main thread's hooked calls differ in about 6 frames of
10 (`frames equal 1139-1293 of 3300`) while every draw log and pixel is equal: the differences are Miles on the
main thread (`WaitForSingleObject` mss32+0x12704 / +0x13E9A INFINITE, its mutex; QPC mss32+0x20F7 / +0x2157) at
frames set by the Miles timer thread: audio, phase 5.

## Phase 2: the frame barrier for the texture loader

The loader (`LoaderThreadClass::Thread_Function` 0x949FA0) pops one task from `_BackgroundQueue` a loop, loads it,
and waits 1 ms in `ThreadClass::Switch_Thread` (0x9DF050); the main thread's `TextureLoader::Update` (each frame)
finishes what it finds done. With `D3D8SHOT_BARRIER_LOADER=SITE,QUEUE` the layer finds the loader's thread by its
wait (SITE: the return address in Thread_Function after the Switch_Thread call, 0x94A070 retail; QUEUE: the
queue's root node, empty when `[QUEUE] == QUEUE`, 0xC01280 retail, read from `mov edi, 0xC01280; cmp [0xC01280],
edi` at 0x949FB7; ours 0x94A080 / 0xC00FA0 from its map and the same pattern), marks it parked while it is in that
wait, and at each Present and before each of the main thread's sleeps and timed waits moves the clock, holds the
main thread until the loader is parked with the queue empty (real time; given up after 2 s then, 10 s since 2026-12-17 (`GIVEUP_MS`); never needed:
`timeouts 0` in every run). Cost: 3-7 waits a run, 25-31 ms in all.

**Parked means at SITE, read between two wake counts (2026-12-17).** Until then any WaitForSingleObject of the
loader's thread marked it parked, and the barrier read Parked before the queue. Two ways the main thread presented
while the loader was mid-task (a lookup's probes stamped in two frames: EnB-Next de9724ac9 runs 1 and 2 of 3,
`afbodytex0700.dds` @21449/@21450 and `jve0108.dds` @28110/@28111, play1_windows DIFF; retail sb_talk
20261217-115710 in the store, `jbar0123.dds` @1727/@1728): (a) a FastCriticalSection spin inside a task
(`Thread_Safe_Set_Flag`'s Switch_Thread, the no-advance return address above the wait) parked the loader with its
task already off the queue: 1-5 such waits a run in every build (`loader_spins` in detclock.json's barrier, each
logged `barrier: the loader waits mid-task at frame F`); (b) a loader leaving its wait between the two reads and
taking the last task looked idle. Now only the wait whose caller's caller is SITE (the return address after `Switch_Thread` in `LoaderThreadClass::Thread_Function`) parks, and the barrier reads the loader's
wake count before and after Parked and the queue. A main-thread no-advance wait (a lock spin) no longer waits at
the barrier either (below, the world's residue 4): its clock does not move, and holding SimpleFileFactoryClass's
CriticalSection in Get_File it waited 10 s for a loader blocked on that CriticalSection (the give-ups at 976 and
28338 of de9724ac9, 26408 of EnB-Next before, 975, 2866, 24019 and 28338 of retail).

Measured on world_entry, the runs aligned at the sector load (the frame with the 601 ms block of 1 ms waits;
`detcensus.py align`), the main thread's sleep ms and the virtual-clock step per frame after it:

| Runs | Barrier | The frame after the load's flush (sleep ms, step) | Aligned frames equal after the load |
|---|---|---|---|
| v7, v8, v9, v10 | off | (17, 33.3), (18, 33.3), (21, 33.3), (18, 33.3): the main thread waits on the loader as long as it takes, and the clock skips a frame | 255-264 of 255-268, differing exactly there |
| b1, b2, b3, fw1, fw2 (retail) | on | (2, 16.7) in all five | b2 against fw1, fw2: 268 of 268; b3 267 of 268 (one frame, a replay packet: 39 calls, +1 wait); b1 242 of 244 (its load took 602 cycles) |
| bo1, bo2 (ours) | on | (2, 16.7) | equal to retail b2 in all 259 / 268 |

b2 and b3 happened to take the clicks at the same frames (the load at frame 933, the trigger shot at 1073 in
both): their world draw logs are **byte-identical at 6 of the 7 fixed frames 1100-1400 and at the trigger shot**,
pixels too; frame 1150 differs only in the planet's matrix (a server time correction: network). The idle scenario
with the barrier on (bi1) is unchanged (18 / 18 against i1). The load itself took 601 one-ms cycles in b2, b3, bo1,
bo2, v8-v10 and 602 in b1 and v7: not attributed (the sector's packets arriving during it, not checked).

**One-shot workers** (`D3D8SHOT_BARRIER_EXIT=START,...`, the address CreateThread is given): such a thread finishes,
as the main thread sees it, at the first Present after its creation; a zero-timeout `WaitForSingleObject` on its
handle in the frame it was created answers WAIT_TIMEOUT without asking (`Update_Lightmap_Threaded` polls right
after CreateThread), and at the next Present the main thread waits for it to exit (10 s bound). Built for the
lightmap worker (retail 40C39C, ours 40561E: both jump to 0x46D880) and the lkey check (406E56); **not exercised**:
no scenario starts either (a 330 s virtual-fast idle run reached 13.9 virtual minutes, not the lkey check's 90).

Not settled by the barrier: the texture kinds 17 (64x64 DXT, 2 levels) and 18 (32x32 A8R8G8B8) are first created in
either order (retail c1, c2, v7, b1-b3 and ours oc1, ov1, bo1 one way; v8-v10 and ours bo2 the other): it varies
with the barrier on, so it is not the loader thread. Every virtual run creates 1825 textures by the world shot, every
census run 1824: one more 64x64 one-level DXT2 texture (5 created against 4, 3 released in both; not checked
which).

## The world's residues (builder clock2, 2026-12-16)

Runs r1, r2 (retail, virtual, barriers on), rc1 (retail, census), t1, t2, ot1 (TZ=UTC0; ot1 ours), p1, p2, p3, op1
(the fixes through clientrun.py, op1 ours) under `.work/runs/` of
`det/clock2`; scripts in its `.work/` (`timesync.py`, `blinkphase.py`). New diagnostics: `D3D8SHOT_TEXLOG=1`
(d3d8shot: every CreateTexture to `texlog.txt` with the Present count, the thread and the client's return addresses)
and the virtual ms as a sixth column of `detclock_calls.txt` (`D3D8SHOT_CLOCK_TRACE`).

### 1. The planet: `ServerTimeOffset` (the spec for the test server and the gate)

How the client computes it (client.exe; the EnB tree's `app/packets/pktime.cpp`, `app/client/cpacket.cpp`):

- The client's clock is `Get_Milliseconds()` (0x4A3B40): `timeGetTime()` minus its first reading (the first call
  returns 0). **That first call comes before d3d8.dll and the layer load** (no run's census holds its first-call read,
  return 0x4A3B4F), so its origin is the host's real tick: under the virtual clock every value is the virtual tick
  minus a random number, unless `D3D8SHOT_CLOCK_REBASE` (below, 6) sets the origin to the virtual clock's start.
- LOGIN carries `TimeSent` = `Get_Milliseconds()` at its Encode. REQUEST_TIME (0x0044, 4 bytes) carries `TimeSent` =
  `Get_Milliseconds()` at Encode (0x8AAEDD); the client sends it from START's handler (`StartPacketClass::Process_Packet`
  0x733440, before START_ACK) and again every 33rd own ADVANCED or FORMATION positional update.
- CLIENT_SET_TIME (0x0034, 12 bytes: `ClientSent`, `ServerReceived`, `ServerSent`, u32 little-endian): the decode
  stamps `ClientReceived` = `Get_Milliseconds()` (0x8AB0CE). The client reads datagrams only when CORD is pumped:
  `CordMgrTask::Get_Interval` is 100 (virtual) ms.
- `SetClientTimePacketClass::Process_Packet` (0x737960): `rtt = (CR - CS) - (SS - SR)` (into `State_Blend_Time`);
  **`ServerTimeOffset = ((SS + SR) - (CS + CR)) / 2`** (`__int64`, truncated); the lag average and its count reset.
  Each CLIENT_SET_TIME replaces the offset; SERVER_HANDOFF sets it to 0.
- Drift (`SimplePositionalUpdatePacketClass` 0x733DC0, `AdvancedPositionalUpdatePacketClass` 0x734130): each update's
  `TimeStamp - ServerTimeOffset` against `CurrentTime` goes into a running average (window 32); once more than 64
  samples and `|average / 32| > 50` ms, the offset moves by `-average / 32` (`ClientClass` 0x728180).
- Use: `MainViewClass::Update` (0x50F1B0) draws the sky (the planet, the sun) at `hours = (CurrentTime +
  ServerTimeOffset) * 2.777778e-07`, `CurrentTime` = `Get_Milliseconds()` at the top of `Do_Frame`; every packet's
  server stamp becomes client time by subtracting the offset.

What antreplay (the /REPLAY server) does today: `ServerReceived = ServerSent = ServerClock.Now` =
`RecordedServerTime` + **real** ms since antreplay started (`Antares.Replay/HomeEntry.cs`, `SectorServer.cs`), for the
entry's CLIENT_SET_TIME (answering LOGIN) and for each REQUEST_TIME; the entry's ship stamps use the same clock. So the
offset is `S - (CS + CR) / 2` with S from the server's real clock and CS, CR from the client's virtual one.

Measured (r1, r2; `timesync.py`: CS and CR from the call trace, S from antreplay's log line 'server time N' plus its
ms to the REQUEST_TIME line): START's REQUEST_TIME went out at frames 964 / 942 and its answer was read 12 frames,
200.0 virtual ms, later in both (two CORD pumps); yet `S - (CS + CR) / 2` was 751798439.0 against 751798406.7: **the
offsets differ by 32 ms with the same arrival**. The difference is antreplay's real clock against the client's
virtual one (the server's ms between its start and the request: +399 ms between the runs, the client's virtual ms
+367). Decisive: p1 and p3 (with the fixes below) took their clicks on the same frames: CS 20266.667 and CR 20466.667
virtual ms in both, the same frames (941, 953), and still `S - (CS + CR) / 2` = 751798462.3 against 751798420.3, 42 ms
apart, all of it S. Their fixed frames 1150-1350 and the world shot differ in draws 7-9's world matrix and nothing
else (the planet), 1100 and 1400 are equal in draw log and pixels. So the offset does not differ only by the arrival
frame: the server's real clock is in it.

**The spec** (what the test server and the gate must do for the offset, so the sky, to repeat):
1. Stamp every CLIENT_SET_TIME with `ServerReceived = ServerSent = ClientSent + K`, K one constant per scenario (e.g.
   the recording's server time minus its CS). Then `ServerTimeOffset = K - (CR - CS) / 2`: no server clock in it.
   The sky's time is then `Get_Milliseconds() + K - (CR - CS) / 2`, so the client's origin must be fixed too: run
   with `D3D8SHOT_CLOCK_REBASE` (without it the origin is the host's tick at start-up and the sky turns with it).
2. The gate delivers the CLIENT_SET_TIME a fixed number of client pumps (100 virtual ms each; frames) after the
   REQUEST_TIME it answers left the client, so `CR - CS` is fixed (today 200 ms). The offset is then `K - 100` in
   every run, and the sky's time `CurrentTime + offset` a function of the virtual clock alone. The LOGIN answer the
   same (its `ClientSent` is LOGIN's `TimeSent`).
3. Every other server stamp (positional updates' `TimeStamp`, the aux data's ramps, the entry's ship stamps) on the
   same clock: the server's time for a message = the client virtual ms it answers or is delivered at, + K; never the
   server's real clock. The drift correction then stays at zero (it fires only on a mean error over 50 ms).
4. Equivalent alternative: the server's clock is the shared virtual clock + K (the stamps of 1 then follow from the
   frame the request is handled at, which 2 fixes); the sky's time is then independent of the client's
   `Get_Milliseconds` origin, as it is with antreplay's real-clock stamps).

### 2. The blinking quad: the chat panel's lag light

Draw 167 (a 64x64 one-level DXT2 at 2D -260.75, 180.5) is the chat panel's lag light (a red broken-cable icon left
of the chat window). `SpaceClientClass::Do_Frame` (0x742B60) reads `Connection->Get_Stats`; its last value is
`CordCon::getStats`' `idle = time(0) - LastReceive_` (seconds); `idle > 15` calls `ChatPanelInterface::Set_Lag_Flag`
(0x56BA40: the light hidden, its timer 0), and while the flag is on the panel's update adds
`WW3D::Get_Frame_Time() * 0.001` and toggles the light every 0.5 s (30 frames): ON when `(frame - flag frame) mod 60`
is in 30..59.

Phase: in all 11 barrier runs (b1, b2, b3, fw1, fw2, bo1, bo2, ov1, v10, r1, r2; `blinkphase.py`) the light is ON
at a fixed frame exactly when `(frame - load frame) mod 60` is in 30..59: the flag goes on at the sector load (or a
multiple of 60 frames from it) and the blink follows the virtual clock. Its residue is the load's frame, that is
input (phase 4). (v9, barrier off, is a frame or two late: the skipped frame after the load.)

Why the flag is on at all: the time zone (5). With it fixed the light never shows in world_entry (t1, t2, ot1: off
at all 7 fixed frames), so the blink is gone with it; the flag's own phase rule above stays for a session whose
server does go quiet for 15 s.

### 3. Texture kinds 17 / 18

The draw log's kinds 17 and 18 (index from 0) are a 64x64 two-level DXT5 and a 32x32 one-level DXT2 (not
A8R8G8B8 as written before). `texlog.txt`: **every** texture of the session is created on the main thread (1824-1826
of 1824-1826 in r1, r2, rc1), these two through the texture loader's finish path (`TextureLoader::Update` ...
0x94A87D, 0x94A340), so no thread races for them. They are created in the movie / login stretch (frames 191-272
virtual), and the order follows the frame e2e's movie-skip click lands on: r2 and rc1 (the click early) create the
DXT5 first, r1 (the click 25 frames later: its first loader texture at 216 against 191, and one more 64x64 A4R4G4B4
at 207) the DXT2 first, both at frame 272. Input (phase 4).

### 4. The load's 601 / 602 cycles

`detclock_calls.txt` of the load frame (r1 964, r2 942, t2 965: 601 one-ms waits): the clock reads fall in steps at
100 virtual ms (r1: 20050 the frame's start, LOGIN sent at 20151, the 22 entry messages read at 20350, then 20451,
20550, START read and its REQUEST_TIME sent at 20650): the CORD pump task (`CordMgrTask`, interval 100) moves the
session one exchange per pump; every one of the 601 waits is `SpaceClientClass::Render`'s `Switch_Thread` (return
0x7446B4), one per main-loop cycle.

t1 (retail, 602) has the same 601 and **one more 1 ms wait from `FastCriticalSectionClass::Thread_Safe_Set_Flag`**
(the `Switch_Thread` at 0x9CF00E, return 0x9CF013), at virtual 20267.667, the cycle after START: the main thread found
a lock (`lock bts`) held by another thread (the texture loader, busy with the sector's textures) and spun. It is a
**thread race**, and its only effect on the frames is that the 1 ms moved the virtual clock. The layer now leaves
such waits out of the clock (`D3D8SHOT_CLOCK_NOADVANCE`, the return address from `detcensus.py barrier`: retail
9CF013, ours 9CF023, the function byte-identical in both): the spin still happens, but the clock moves only by the
program's own pacing waits. Since 2026-12-17 such a wait does not wait at the barrier either (phase 2, "Parked means
at SITE").

### 5. The extra 64x64 DXT2 texture of virtual runs, and the lag light: the time zone

The extra texture is the lag light's: created 29 frames after the load in every virtual run (r1 993 = 964 + 29, r2
971 = 942 + 29: the frame before the light first shows), never in census runs (rc1 ran 2700 frames past its load with
4; c1, c2 and rc1's world shots draw no lag light). The light was on only under the virtual clock because of the
time zone: the virtual wall clock is UTC (`GetLocalTime` = `GetSystemTime`, `GetTimeZoneInformation` bias 0), but
the client's static CRT reads its time zone (`__tzset`, cached) before d3d8.dll and the layer load, so it holds the
host's bias (PST, 8 h). `time()` (local time plus the cached bias) then runs 28800 s ahead of `ftime()` (the UTC
FILETIME), and CORD's `idle = time(0) - LastReceive_` (`LastReceive_` from `Xtime`, that is `ftime`) is past 15 at
once: the lag flag goes on with the first `Do_Frame` that has a connection. Proof: with `TZ=UTC0` in the client's
environment (the CRT takes TZ before asking Windows), retail t1, t2 and ours ot1 never show the light (off at all 7
fixed frames) and create 4 such textures, as census runs do. Fix: `clientrun.py`'s `use_proxy` sets `TZ=UTC0` for
every `D3D8SHOT_CLOCK=virtual*` run unless TZ is set. (A census run keeps the host's zone, consistent with the real
clock.) Through it (p1, p2, p3 retail, op1 ours, TZ not set by hand): the light off at all 7 fixed frames, 1824
textures with 4 of this kind, every load 601 cycles (no lock spin came up in these four: `detclock.log` logs each
`no-advance wait`).

### 6. The login page (after the movie, frame 4605 on)

Builder input found frames 4650 and 4700 of two retail virtual runs draw-log equal and pixel different. Again here
(`_det_login.scn`: `_det_idle` held 85 s; l1, l2 retail, virtual, barriers on, TZ=UTC0; frame 3000 equal, 4650 and
4700 different in 1.28-1.30 M pixels: the red nebula behind the login dialog is turned a little). The draw dump of
frame 4650 (`D3D8SHOT_DUMP=4650`, `.work/vdiff.py`): of 33 draws, draws 2-5 (the nebula's meshes, FVF 0x252, world
matrix identity: the sorting renderer transforms their vertices on the CPU) differ in the vertices' position and
normal (words 0-5) and nothing else (UVs, colour, indices, states equal). `detcensus.py frames`: the virtual ms are
equal at all 5100 frames, and the main thread's first difference that is not Miles is frame 4605, the login page's
first: 1 ms of wait in l1, none in l2. l1's census holds one main-thread wait from the lock spin (`Switch_Thread`
<- 0x9CF013), l2's none: the same race as the load's 602nd cycle (4): the main thread met a lock the texture loader
held while the login page's textures loaded, and the 1 ms moved the virtual clock inside that frame, so the
nebula's meshes started 1 ms apart and stay turned by that much. The layer's fix is the same
(`D3D8SHOT_CLOCK_NOADVANCE`).

That is not all of it. l3, l4 (the same with `D3D8SHOT_CLOCK_NOADVANCE=9CF013`; no spin came up in either): the main
thread's sleep, the virtual ms and the clock reads outside Miles and Bink are equal at every frame 4600-4660, the draw
dump of 4650 is equal in every vertex, index and state, the draw logs of 4650 and 4700 are equal (texture hashes
too), and still 1.27-1.29 M pixels differ: the nebula's cloud pattern is different, the stars and the UI equal. So
the remaining difference is outside what the draw log and the dump record: the candidates are the texture stages'
matrices (draws 0 and 1, the full-screen backdrop quads, and the nebula meshes' stage 1 use
`TEXTURETRANSFORMFLAGS` COUNT2; stage 1 with camera-space reflection), which no log holds. Bink is not it: its
calls end at frame 4605 (the intro movie closing).

**The texture matrices.** `D3D8SHOT_TEXLOG=1` now also writes every `SetTransform(D3DTS_TEXTUREn)` of a draw-logged
frame to `d3d8shot.log` ('frame F texture matrix N: ...'). l5, l6 (frames 3000, 4606, 4620, 4650; no-advance on,
no spin): draw logs equal at all four, pixels different from 4606, the login page's second frame, and the texture
matrices different: the backdrop's UV rotations stand at 0.0495 / 0.0361 rad in l5 and 2.765 / -2.342 rad in l6
at frame 4606, and turn at the same rate in both (+0.00879 rad per 14 frames, 0.0377 rad/s); the stage-1 UV offset
likewise (0.858 against 0.326, both -0.1 a second). Same rate, different start: the W3D texture mappers
(`ww3d2/mapper.cpp`) advance by `WW3D::Get_Sync_Time() - LastUsedSyncTime`, with `LastUsedSyncTime` taken from the
sync time when the mapper is made. l6's start is about 73 s before frame 4606, as if made while the sync time was
still 0 (the first `LoginTaskClass::Render`, 0x767EE0, is the first `WW3D::Sync` and comes at frame 4605); l5's
about 1.3 s. Both runs call that `Sync` the same 496 times (the census).

**The cause: Get_Milliseconds' origin.** `LoginTaskClass::Render` syncs W3D with `Get_Milliseconds()`, which is
`timeGetTime()` minus its first reading (0x4A3B40: the first call stores the tick at 0xBE3A6C and clears the flag byte
0xB72FF8). No run's census holds that first-call read (return 0x4A3B4F): the first call comes before d3d8.dll loads,
on the real clock. So under the virtual clock every `Get_Milliseconds()` is the virtual tick (0x60000000 + elapsed)
minus the host's real tick at start-up: a random origin per run. The mappers start at sync time 0 and first run at
the login page's first sync, so their first step, and their phase, is that random number (mod 2 pi for the angle).
Fix: `D3D8SHOT_CLOCK_REBASE=FLAG,ORIGIN` (retail `B72FF8,BE3A6C`, ours `B72FF8,BE3A5C`; `detcensus.py barrier`
derives both from the code): at install, when the first call has happened, the layer writes the virtual clock's start
into the origin, so `Get_Milliseconds()` is the virtual ms since install in every run (`detclock.log`: 'origin
00BE3A6C was 14AFEBF6 (the real tick), now 60000000').

Proof (all with the barriers, no-advance and rebase on; fixed frames 3000, 4606, 4650, 4700, 5000): retail l7 / l8
**10 of 10 equal** (draw logs and pixels), retail l7 / ours ol1 **10 of 10 equal**. world_entry with the rebase (w1)
passes, the lag light off. The census's 'login screen frame-exact' now holds from the movie through frame 5000.

### 7. The flight: the loading screen's Presents (builder flight, 2026-12-16)

play1 under `--det` failed on every run (`expect-ink play1_p52`, 208 against 250; retail and ours, gate on or off):
at 52 s of sector session 2 the target read 1.73k-1.85k where the real clock reads 3.58k. The virtual shot does have
'Warp target reached' in its chat (test-plan §11 said it had not); what differs is where the player's ship is: the
nameplate sits 35 px lower and 110 px right of the box, and the target panel shows the target from another side.

**Where the runs part.** The test server's log (`.work/detrun/final-gate/retail-1`, against the real-clock run
`.work/wt/seed/.work/runs/P1`, both from the LOGIN of session 2): the real client sent START_ACK 6.8 s after LOGIN,
155 ms after the recording's START (recorded at 6.66 s) went out, so it had been waiting for it; the virtual client
sent it 14.1 s after LOGIN. The recording's own flight starts right after START: the player's warp is WARP_INDEX 1
at 8.2 s, 2 at 12.4 s, -1 (arrived) at 15.0 s. The virtual client entered the world a second before the warp ended
and flew the rest from there. So the flight did not change, the client's entry into it did.

**Why the load took 14 s of virtual time.** 859 frames from LOGIN to START_ACK, every one 16.667 ms (detclock_frames:
no sleeps, no waits): the load is counted in Presents, not in work. `SpaceClientClass::Process_Packets` (0x7427C0,
app/client/sclient.cpp) renders the loading view once per packet while the loading screen is up
(`if (Task->Has_Focus() && LoadingView->IsLoading) LoadingView->Render(true)`, and `UIViewClass::Render` ends in
`WW3D::End_Render`: a Present). The recorded session sends 753 packets before START (CREATEs, AUX_DATA, ITEM_BASE
...); on the real clock each such render costs a millisecond or two (the real run: 670 frames a second), under the
virtual clock each moved the clock a whole 60 Hz frame. The server's syncs show it: 450 packets served at 338616,
then no network read for 329 frames (5.5 s virtual), 553 at 344200 (START among them), then 136 frames. The CORD pump
(`CordMgrTask`, every 100 ms) never ran in between: the client was inside `Process_Packets`, nested in the kernel's
one cycle.

**The fix** (`D3D8SHOT_CLOCK_LOADPRESENT=PACKETS,FRAME`, detclock.c; retail and ours `742835,7446FD`, derived by
`detcensus.py barrier` and set by detswitches.py with the other four): a Present whose nearer return address on the
stack is PACKETS (after `Process_Packets`' call of the loading view's Render) does not move the virtual clock; the
frame's own loading render (FRAME, `SpaceClientClass::Render` 0x744690) keeps its 60 Hz step, as does every Present
in the world. The barrier still runs at each such Present (the texture loader's tasks still finish at a fixed
Present). A packet loop then costs no virtual time, as on a fast machine, and the load is counted in kernel cycles
(16.7 ms + the 1 ms `Switch_Thread` wait each). `detclock_frames.txt` has a ninth column (1 for such a Present) and
`detclock.json` a `load_present` block: the count and the stack depth (words above the Present) at which each return
address was found; one depth for each means no stale copy decided a Present.

Frames are then no longer 1/60 s each across a sector entry, so e2e's `wait-since` on a test-server line under the
gate counts virtual time: the target is the first frame whose virtual ms is the line's `t=` + S
(`framesched.frame_at_ms`, from the newest `detnet_gate.txt` row). Before, it was the frame e2e happened to read the
line at + 60 S: play6's `wait-since` in final-gate anchored at 6546 / 6556 / 6547 for the same line (`t=113950`,
gate frame 6543 in all three runs), and its shots p35 and p27 came 1-12 frames apart (1.1-1.2 M pixels). That was
play6's whole-frame difference.

The first run with the switch (F1) showed why the target must be computed late: `wait-quiet` passed at frame 1821,
mid-load (the loading screen is still), and the target taken from the newest sync then (frame 1880) came 800 free
Presents too early (the shot at 44.4 s). e2e now computes it again from newer syncs until the client is 60 frames
from it (`SINCE_LEAD`).

**Runs** (retail 249f8524, ours client-exact of 2026-12-14; `e2e.py --det --audio --testserver replay`, the client
lock's slots; run folders `.work/runs/` of the det/flight worktree):

| Run | Scenarios | play1 | Sector session 2: LOGIN to START_ACK | Free Presents (depth found) |
|---|---|---|---|---|
| F1 retail | play1 | PASS, 450 bright px, Dist 3.58k, the nameplate in the box; the shot at 83466.667 virtual ms = t=31466 + 52.0 s | 6.9 s (t=31466 to 38366) | 892 (75 / 75; the frame's own 660 at 75) |
| R1, R2 retail | play1, play1_windows, play6 | PASS, 450 / 450 | 6.9 s | |
| O1 ours | the same | PASS, 450 | 6.9 s | |
| P6a, P6b retail | play6 alone | - | - | P6b 990 (75 / 75) |

(the real clock, P1 of 2026-12-16 05:22: 448 px, Dist 3.58k, START_ACK 6.8 s after LOGIN; before the fix under the
virtual clock: 208 px, 1.73-1.85k, 14.1 s.)

- **play1, retail against retail**: F1 / R1 and R1 / R2 4 of 4 shots equal, draw logs and pixels; the virtual ms
  equal at all 6300 frames of the session (F1 / R1): the free Presents fall at the same frames in every run.
  compare-runs R1 / R2: only LOGIN's bytes 96-103 (the client's heap pointers, §11 open item 3).
- **play1, ours against retail**: 3 of 4 shots equal; play1_p52 1 pixel (draw 44's stage-0 texture matrix m[8]
  0.8072481 against 0.8072486: a float in ours, not time); LOGIN bytes 96-98, 100-102, 128 (open items 3, 4).
- **play1_windows and play6 after play1 in one session** (R1 / R2): parted by the 1-frame input jitter (§11 open
  item 1): the virtual ms are equal at every frame to 11619, and the first difference is the UI sound
  `SR_scifielectronic42.wav` at frame 8649 against 8647 (the pda_pages sound), then the shots 1-5 frames apart; ours
  O1 the same against R1. Not the flight. (final-gate, where play1_windows began its own session: 14 of 14 equal.)
- **play6 alone** (P6a / P6b): the runs are 24 frames apart from the login on (`AvatarSelect1.mp3` opened at 219
  against 195; an 899 ms main-thread sleep at frame 976 in one): not the flight, not attributed. Even so the
  sector shot play6_s2_p27 is equal (draw log and pixels, frames 7128 / 7104: the same virtual moment); s1_p35 750
  pixels, home the planet (server time 400 ms apart).

## The one-frame jitter and the slot click (builder jitter, 2026-12-16)

Last night's final battery (`.work/detrun/final-gate` of the main checkout: the default set, `--det --testserver
replay`, retail twice and ours once) left one "1-frame jitter" (test-plan §11, open item 1) and the `ts_account`
slot-click split (open item 2, test-server.md §6). Both are the harness, not the client. Runs of this section under
`.work/detrun/` of the `t3/trace-frame-jitter` worktree (not committed): `ts-base` (ts_account, retail x5: runs 1-2
the proxy before this section, 3-4 with the hold, 5 with the hold and the serial signature), `ts-serial` (ts_account,
retail x5, everything below, `D3D8SHOT_TEXLOG=1`, `ENB_E2E_STABLE_TRACE=1`), `pda` (pda_pages, retail x5), `defset`
(the default set as the final battery).

### 1. The default set's jitter: e2e queued steps after their frame

The first difference of every shifted session is an e2e step noted `LATE` in `e2e.log`, and the proxy's
`schedule: LATE input: frame F+1, not F` at the same step (20 in the final battery's 6 sessions, one to one):

- retail-2, `browser_manual:17` (`key \``, after the shot at 4801): queued for 4804 with the client at 4803; the
  key went in a frame late, the REQUEST_TARGET it sends reached the server one CORD pump later (t=85166 against
  85000), the wait on it anchored 10 frames later, and every later step of the session followed: the
  petition_billing shots at 5464 against 5455, then 6 and 2 frames apart until a wait realigned them. That is the
  sound (`SR_scifielectronic42.wav` at 4879 against 4870, 5905 against 5899 ...) and the planet (draws 7-9: the
  server time at a different frame) in 12 scenarios.
- ours-1, `pda_pages:12` (`key y` after the shot at 2422): queued for 2425, the client at 2424, posted at 2426: the
  pda sound at 2426 against 2425, ours' only difference from retail-1 there.
- play1_windows (all three runs): 5-7 LATE keys after shots, and `move (640,600)` after `expect-ink w_skill_info`
  13 frames late (reading the shot took longer than the 60-frame offset).

Why: a step's target is `max(anchor + 60, end + 3)` (framesched.py) and the client runs on at 60 Hz while e2e works.
After a shot, the next key is due 3 frames (50 real ms) later; e2e's turn-around was 2 or 3 frames. Of the final
battery's 531 queued steps, 483 had 10 frames or more in hand, 28 two, 13 one, 4 none and 3 were 13 frames late: a
coin toss at every shot followed by a key.

Fix (d3d8shot.c `Hold_Wait`, framesched.py, e2e.py): **the hold**. The frame map (`D3D8SHOT_FRAMEMAP`) gets a second
word, the last frame the client may draw; at the Present after which the next frame would pass it, the proxy waits
(real time; the virtual clock stands, so nothing the client reads moves) until e2e raises it. e2e sets it to the
frame before the earliest the next step can target (`due() - 1`) whenever its schedule changes, so a step is always
queued before its frame; inside a wait (an event, a quiet spell, a click-until's line, a pilot) it also lets the
client run 30 frames past the frame e2e last saw (a wait seen late still leaves the next target, anchor + 60, ahead
of the client). A click-until holds at the frame before its next click and decides from the lines up to it.
While held the proxy answers e2e's gadget lookups (only then, while a limit is set: the probe calls the client's
`Is_Over` and so on at a frame the schedule fixes, not at e2e's pace). `hold.txt` lists the holds; the watchdog does
not count one (`Detclock_Hold`). `ENB_E2E_HOLD=0` turns it off. Where nothing was late the hold changes no frame:
ts-base retail-4 (held) and retail-1 (not) are equal in every shot, draw log and audio item.

### 2. ts_account's slot click: the draws-stable signature hashed texture pointers

The two paths part at the proxy's own line, not the client: with the click at 4955-4961 in every run, the file opens
(5017 FE01C-6.w3d, 5078 ABANIM00-46.w3d, 5107 / 5110 the foley sounds) are equal frame for frame, but the
draws-stable line `frame 5031: draws stable 30 frames` comes in one path and not the other, so `wait-quiet proxy 1`
ends at 5077 or at 5109 (the next stable line, 5108) and every later step moves. The stable signature (d3d8shot.c
`Stable_Draw`) summed each 2D-layer draw's hash over its call, primitive type and counts and **the stage-0
texture's pointer**. `stable.txt` (`ENB_E2E_STABLE_TRACE=1`) of a run of each path: the same draw counts at the same
frames, but one more signature change at 5017 in the 5109 path (79 draws, 27 flat, as before it), after which the
frames 5031, 5035, 5040 are new signatures instead of repeats of 4997, 4992, 4988.

`texlog.txt` (now with each texture's object, creation serial and release) at the Present before frame 5017, every
run: the program releases two 2D textures (serials 581, 582) and creates their successors (32x32 and 128x128
A4R4G4B4, serials 584-586) from `TextureBaseClass::TextureBaseClass` (0x94B020) through
`DX8Wrapper::_Create_DX8_Texture` (0x925980) and `D3DXCreateTexture`, on the main thread. Where the D3D runtime puts
the new object is the heap's choice, and the heap is shared with the threads that run on real time (Miles' timer
thread, the loader, BrowserEngine's two, WWAudio's release thread). The 2D draw uses the 128x128 one: in ts-serial
retail-1 to 3 its successor (586) landed at the address of the one it replaces (582: 0EB25B70 in retail-1,
15E38950 in retail-2), and the pointer signature (`ptr` in stable.txt) is the same at 5017 as at 5001: by pointer
nothing changed, 30 frames of 'no change' ended at 5031 (the 5077 path). In the 5109-path runs before the fix (ts-base
retail-3, whose only signature was the pointer one) it changes at 5017: another address, a new signature, and the
count started again. The
program does the same in both runs (its draws, file opens, sounds and every shot within a path are equal); only an
address differs.

Fix (d3d8shot.c `Tex_Serial`): the signature names a texture by its creation serial (the CreateTexture hook's
count; all textures are created on the main thread in an order the frames fix), and the condition `MS` counts the
virtual ms under the virtual clock (before: GetTickCount, the machine's pace; not the cause here, 30 frames took 500
real ms in both paths, but a hold would make it one). Every run now sees the change at 5017 and takes the 5109 path.

### 3. The last 1 ms: Miles' own sleep on the main thread

ts-serial (both fixes, retail x5) took one path in all five runs and four are equal in every shot, draw log and
audio item; retail-1 differs from them in one value: the last shot's (quit_menu, frame 13924) draw 7 texture matrix,
stage 0 m[8], 0.9751145 against 0.9751146 (a UV offset mapper; 3 pixels). `detcensus.py frames`: the virtual ms equal
at all 14400 frame ends, the main thread's in-frame sleep 3 ms against 2 at frame 13192. The census of the five runs
(the main thread's sleeps and waits by caller) differs in one advancing call: `Sleep(1)` at `mss32r.dll+0x219ED`
called from client.exe 0xA03337, `SoundStreamHandleClass::End_Sample` (0xA03320: `Stop_Sample` then
`AIL_close_stream`), in retail-1 only. Miles closing a stream on the main thread waits, in 1 ms sleeps, until its
timer thread (real time) is out of that stream's service: whether it must wait is that thread's timing. The layer
moved the virtual clock by every main-thread Sleep, so from there the frame's clock reads were 1 ms on, and a mapper
that adds each frame's delta rounded once differently. Fix (detclock.c `Miles_Wait`): a main-thread sleep or timed
wait whose caller is in a Miles module (mss32*, the .m3d / .asi / .flt providers) passes the barrier and takes its
real time, and does not move the clock (as the lock spin's, `D3D8SHOT_CLOCK_NOADVANCE`); `detclock.log` logs each
('no-advance wait'). The program's own pacing (KernelClass's Sleep, Switch_Thread's waits) is client.exe's and still
moves it.

### 4. Measured

All retail 249f8524 / ours client-exact of 2026-12-14, `--det`, the gate, `detrun.py` (each run under the client
lock), compared with `baseline.py compare-runs` (exact: shots, draw logs, audio items with their frames, both
packet directions):

| Runs | Fixes | Result |
|---|---|---|
| pda_pages, retail x5 (`pda`) | hold, serial | 10 / 10 pairs SAME (3 shots, 3 draw logs, 224 audio items each); no LATE |
| ts_account, retail x5 (`ts-miles` 1-2, `ts-miles2` 1 and 3, `ts-miles3`) | all three | every run on one path (quiet at 5109); 10 / 10 pairs equal in all 48 shots, draw logs, audio and server lines but **LOGIN bytes 96-103** (the client's heap pointers, open item 3): compare-runs says DIFF for that alone. Three of the five met Miles' close-stream sleep (frames 13189, 13189, 7978), two did not |
| ts_account, retail x5 before (`ts-base`) | 1-2 none, 3-4 hold, 5 hold + serial | 3 / 2 on the two paths; within a path only LOGIN 96-103 |
| the default set, retail x2 (`defset` retail-2, `defset-b`) | all three | **23 / 26 SAME** (the final battery: 11 / 26). play1_windows differs in LOGIN 96-103 only; play1 and play6 in the flight (open item 2, builder flight's) |
| the default set, ours x1 (`defset` ours-1) against either retail | all three | 23 / 26 SAME (22 / 26): play1, play6 (the flight), play1_windows (LOGIN 96-103 and 128, and a few UV-mapper matrix entries some ulps apart, 1-2 pixels, with the virtual ms and main-thread sleeps equal at all 12600 frames: ours' arithmetic, not timing) |

**With flight's fixes** (merged onto `t3/fix-virtual-flight-timing`: `D3D8SHOT_CLOCK_LOADPRESENT` and wait-since by
the virtual clock, section 7 above) and the message masks (`pktmask.py`), `.work/detrun/merged` and `merged-ts`:
the default set retail x2 **26 / 26 SAME** (play1 passes its ink check; play1_windows and play6 equal), ours
against retail 23 / 26 (play1, play1_windows, play6: LOGIN byte 128, open item 4, and UV-mapper matrix entries some
ulps apart, 1-3 pixels); ts_account retail x2 SAME. The two mechanisms meet in two places. wait-since computes its
target again from newer syncs while `reach()` takes the client towards it: under the hold `reach()` lets the client
draw up to the frame it waits for and no further, so the client stands 60 frames before the target while e2e
recomputes, and the step after it is queued in time. The loading screen's per-packet Presents are Presents to the
hold like any other (a frame number each, the virtual clock standing): a hold can come inside the packet loop, which
only stops the client in real time; the stability line's virtual ms do not move over such Presents either, so a
loading flood never reads as 'stable'.

The default set's sessions with the hold: no LATE step in e2e or the proxy; 166 holds a retail run (9.3 s in all,
the longest 235 ms); 618 s a run against the final battery's 615 s. flight's own runs of the same night (worktree
`t3-b7d70bcd...`, `.work/runs/R1`, `R2`, without the hold) part the same way at play1_windows' `key y` after the
`w_entered` shot: queued for 8645 with the client at 8647 in R1 and 8645 in R2, the sound at 8649 against 8647.

### 5. Found on the way

- The final battery ran with the main checkout's `build/mss32log/mss32.dll` of 2026-12-15 15:18, built before
  mss32log answered Miles' position queries from the virtual clock (11c2deb, 2026-12-16 01:24): its audio logs'
  `pause` / `stop` positions differ run to run (sfx_foot_glass_5 1223 / 1223 / 1214 ms at frame 292), where the
  current build gives the sample's length in every run (1254). The checker does not compare positions, so no
  verdict moved, but the client asks Miles for positions and status and could act on them: rebuild
  (`python tools/harness/audiolog.py build`) before the next battery. The same tree's `build/d3d8shot/detclock.c`
  is older than the key-seed fix (0d621bf).

## The release barrier: WWAudio's delayed-release thread (builder wwrelease, 2026-12-16)

**What it was.** `WWAudioThreadsClass::Delayed_Release_Thread_Proc` (retail 0x9FBA30, ours 0x9FBA40; wwaudio
Threads.cpp) is created lazily by the first `Add_Delayed_Release_Object` and loops on
`WaitForSingleObject(m_hDelayedReleaseEvent, 2000 + rand() % 1000)`; each pass (unless `AIL_background()`) frees the
sounds whose release time, `TIMEGETTIME() + delay` taken on the main thread, has passed. The census called it harmless
(frees sounds). It is not: a 3D sound's destructor hands its attached render object to `Release_Later`
(SoundSceneObj.cpp:141-142), the main thread's `Flush_Release_List` (`WWAudioClass::On_Frame_Update`) frees it the
next frame, and with an HLOD its particle emitters die and their buffers leave the scene. The release time was
virtual, but the pass came when the thread woke on the real clock, so the frame those objects left at was each exe's
real speed: play1 under `--det` freed them at frame 3275 in ours and 3269 in EA retail (builder partlife's Frida
trace, `C:\EnBDevelopment\EnB\.work\partlife-20261216`), the LOD optimizer saw 6 empty particle buffers more or
fewer, a particle batch drew 69 more triangles at 3345, and the LOD cascade followed (TestBench PR #11's trace).

**The thread, found.** Its waits are `call ebx` with WaitForSingleObject's import loaded into ebx once at its start
(`mov ebx, [0xC43E78]`), once before the loop and once at its end, each after `add edx, 0x7D0; push edx; mov edx,
[m_hDelayedReleaseEvent]; push edx`: return addresses retail 0x9FBA57 / 0x9FBB49, ours 0x9FBA67 / 0x9FBB59
(`detcensus.py barrier`, the function's start from the map). The thread is created after the layer patched the
imports (by the first delayed release, frame 2805 in play1), so ebx holds the hook. Its other wait, Miles'
`AIL_lock_mutex` inside the pass (mss32r+0x1884 <- 0x9FBA85), is left alone.

**Its rand() is per thread.** client.exe's `rand` (0xA28A31) is the static multithreaded CRT's:
`_getptd()->_holdrand` (+0x14), which `_initptd` (0xA2E19E) sets to 1 in every thread `_beginthread` makes. The
thread's own rand calls are the only ones on it, so its timeouts are 2041, 2467, 2334, 2500, 2169, ... in every run
and both exes: the final-gate censuses (play1 in the default set's sessions, before this barrier) show the first
wait 2041 ms and the next 81 summing to 206015 ms in retail and ours alike, exactly that sequence.

**The barrier (`D3D8SHOT_BARRIER_RELEASE=START,SITE,SITE`, virtual only; detclock.c).** The thread's wait at a SITE
is due at BASE + its timeout in virtual ms. BASE is the clock at its creation for the first wait (read in the
CreateThread hook before the thread can run: `_beginthread`'s `_tiddata` names the start at +0x48) and the clock at
which its last pass was let go for every later one. It waits on its event and on an event of the layer's, in real
time, as long as it takes. At each Present of the main thread, after the clock has moved to the new frame, the layer
lets it go when the clock is at or past its due time and waits (real time, 2 s at most then, 10 s since 2026-12-17; a give-up counted and logged)
until it is parked again (or gone: its own event, End_Delayed_Release_Thread at shutdown, still ends it at once). A
thread created and not yet parked is waited for (bounded) at the next Present, so its first due time is known before
it could be. The pass, its frees and the `Release_Later` it makes thus happen at the same Present in every run and in
every exe; the main thread is the only one moving the clock and is held while the pass runs, so the pass reads one
virtual time. Each pass is a line in `detclock.log` (`release: pass N at frame F, virtual V ms (due D, timeout T
ms): parked again after R ms`); `detclock.json` counts them (`release`); `python tools/harness/detcensus.py releases
RUN RUN...` lists each run's passes and where they part from the first run's.

Deadlocks: the pass takes `m_ListMutex` (taken by the main thread only inside `Add_Delayed_Release_Object` and the
flush, never across a Present) and Miles' mutex (held by Miles' timer thread for its service, which waits on nothing
of ours). The hold and the network gate act after `Detclock_Present` returns, the loader barrier before the clock
moves; none waits on the release thread, and the release thread waits on none of them.

**Measured** (retail 249f8524, ours client-exact of 2026-12-14, `--det --testserver replay`, `detrun --parallel 3`:
three clients at once, so each ran at another real speed than alone; `.work/detrun/wwrel-*` of the wwrelease
worktree):

| Runs | Release passes | Ours against retail |
|---|---|---|
| play1 alone, retail x2 + ours x1, `D3D8SHOT_LODTRACE=3200-3400` | 35 in each run at the same frames, virtual ms and timeouts (`detcensus.py releases`): 321 470 611 ... 3088 3266 3416 ... 6450; the same as an earlier retail run made alone; the thread created by the main thread at frame 199, first due 9341 ms; every pass parked again within 2.1 ms, no give-up | the LOD trace equal at 3276 (NumObjects 116, TotalCost 23829.125: the 6 empty particle buffers are gone) and in every frame 3200-3400 but 3346 (NumObjects 99 in both, TotalCost 23935.0625 against 23866.0625: +69) and 3347 (one object's LOD, its consequence) |
| the default set (26 scenarios, one session), retail x2 + ours x1 | 228 in each session at the same frames, virtual ms and timeouts; 225-250 ms of real waiting in a whole session | retail against retail **26 / 26 SAME**; ours against retail 23 / 26 (play1, play1_windows, play6: LOGIN byte 128 and 1-3 pixels of texture-matrix ulps, below); quit_menu equal in all three |

What is left in ours against retail is not this thread's and not timing: ours repeats it exactly run to run (the
untraced and the draw-traced play1 differ from retail by the same value), retail against retail is equal. A draw trace
of play1 3300-5590 (`D3D8SHOT_DRAWTRACE`, retail and ours, `drawtrace.py diff --at 5584`) shows it: one world-space
particle batch (textures 3b02561b905f5507 128x128 and 75cd7aef055fc33e 64x64, identity world matrix) draws 315
triangles in ours against 246 in retail at frame 3345 only (the LOD trace's +69 at 3346, added outside the
optimizer's array: its TotalCost is the listed objects' costs + 655 against + 586), and from frame 4432 on the same
textures' batch draws 266 against 211 every frame; at 4433 a stage-1 texture offset is 0.90000093 in ours against
0.9; meshes at (-42794, -83151) are drawn more often in retail at 4713-4757, their UV mappers part at 5059 and give
play1_p52's 1 pixel (draw 44, stage 0 m[8] 0.8072486 against 0.8072481). A particle count client-exact gets wrong
(or reads from memory laid out differently): for the EnB client.

## EnB-Next's transitional build (builder tnext, 2026-12-16)

The port's client is built with the current MSVC and links the UCRT statically, so the switches `detcensus.py barrier`
derives by byte patterns needed their own patterns, and two hooks in the layer needed the UCRT's shapes:

- **Its `_ftime` read the wall clock.** The UCRT takes `GetSystemTimePreciseAsFileTime` through `GetProcAddress`,
  which the layer did not hook. `Xtime` (CordMgr's handshake resends) then ran on real time under `--det`: SYN1 went
  again once a real second, `world_entry` took 140 s against retail's 33 s and the sector LOGIN came 98 virtual ms
  late. Hooked now; the same run takes 38 s with retail's server timeline to the ms.
- **The release thread** is recognised from the UCRT's thread block (its start first, not at `_tiddata` +0x48).
- **Its CRT's file opens were not in the event log** (builder wopen). The UCRT's `fopen` calls `CreateFileW`;
  d3d8shot hooked `CreateFileA` only, so the 35 `enb_client.log` and 2 `tutorial.dat` lines of the default set
  were missing, `wait-quiet` saw quiet early and `play1_entered` was taken at frame 19943 (retail 19947).
  `CreateFileW` is hooked now and writes the same line. Retail and client-exact called it 0 times in the default
  set (a diagnostic run), and their lines with the hook are the same multiset as without it (80,318 each; the
  order varies from run to run either way).
- **No one-shot lightmap worker** (`Update_Lightmap_ManualThreaded`): `D3D8SHOT_BARRIER_EXIT=0`.
- **No LOD trace** for it yet (`Optimize_LODs` has no `mov eax, [ObjectArray]` to patch).
- `uilookup.py`'s struct offsets are retail's: it finds no gadget in this build, so compare with
  `ENB_E2E_LOOKUP=0` on both sides.

The default set, retail x2 and transitional x2 (`detrun --parallel 3`): retail 26 / 26 SAME; transitional against
itself 23 / 26 (play1, play1_windows and play6: heap pointers in the LOGIN's unset `Name`); against retail 0 / 26,
from view and world matrices some ulps apart (all 26), particles (play1, play1_windows, play6) and textures.

With the `CreateFileW` hook and EnB-Next 6568256db (the same client with the LOGIN's `Name` zeroed), retail x2 and
transitional x2 (`detrun --parallel 4`): retail 26 / 26 SAME; transitional against itself 26 / 26 SAME; its open
lines retail's 80,318; `play1_entered` at frame 19947 and byte for byte retail's shot. Against retail still
0 / 26: the matrices, particles and, in play1 and play1_windows and play6, the LOGIN's `Name` bytes (retail
sends stale stack there) and play6's `SHIELDH1.WAV` end / stop order.

## Lost devices, the loader's file opens and the file opens per frame (builder leaks, 2026-12-16)

Open-EnB/EnB-TestBench #36 (quiet waits whose anchors moved under a loaded host), #42 (sp_flight's warp end) and
gate G2a (file opens compared per frame). Runs under `.work/leaks/` and `.work/detrun/` of the
`t3/fix-determinism-leaks` worktree; builder live's under `.work/p8/` of `t3/deterministic-live-scenarios`, probe37's
`g3-1` under `.work/detrun/` of `t3/triage-a10`.

### 1. What moved the anchors: a lost D3D device

#36 read the scatter (the login shot at frames 899-976 with 13 clients on the host; sb_talk's talk window at
5126 / 5132 / 5138) as the texture loader's `CreateFileA` lines stamped on real time. It is not. Every scattered run
of builder live's 150 phase-8 runs, and probe37's `g3-1` (play1's later scenarios about 101 frames off), has a
main-thread sleep of 1.7-2.2 s at one frame (`detclock_frames.txt` column 5; the census by caller):

| Caller | What |
|---|---|
| `ThreadClass::Sleep_Ms` <- `DX8Wrapper::End_Scene+0x16A` (retail 0x9249FA), 200 ms | `Present` failed with D3DERR_DEVICELOST; `Unknown_Restore_Device` could not reset yet: "Sleep it not active" (ww3d2 dx8wrapper.cpp) |
| `KernelClass::Run_One_Cycle+0xDC` (0x4438FC), 9-12 calls, 1500-2000 ms | the kernel's task-interval sleep: while the device is lost the focused task's Render is skipped, no Present comes, and the loop sleeps until the next task is due, once a cycle, for as long as the host keeps the device |

Under the virtual clock every such sleep moved the clock, so the frames after it were other virtual moments: the
login page's animation, sounds and the next quiet wait came on other frames (rep3: login shot 956 / 964 / 976 for
967). The extra file opens at the frame after (rep3's 699 lines at @196: comp_bk06, fe_grid, mixfile_art_17 ...) are
the client's reset reloading the login page's textures, not the loader.

The host took the device, not one of the clients: the eight clients running at 20:42 (builder live's rep4 sb_talk
and sp_flight, three each; probe37's `g3-1`, two) show the loss at the same real tick (411165937, the stamps' tick
column), each at its own frame (5030 / 5032 / 5040, 11537 / 11538 / 11546, 21816 / 21863); rep3's 20:34 batch (nine
clients) likewise. What the host did then is not known (no client of these batches changed the display mode or went
fullscreen). It is not load: 16 CPU burners beside 8-10 clients (load-a, below) lost no device.

**The loader's file opens are frame-exact.** The loader barrier holds the main thread at each Present (and before
each clock-moving sleep or wait) until the loader is parked with its queue empty, and it runs before the proxy's
frame count moves; so every open the loader makes for a task queued in frame F is stamped @F. The stamps now mark
the thread (`@F/l` the loader, `@F/r` WWAudio's release thread, `@F/t` any other: d3d8shot.c `Log`, detclock.h
`Detclock_Thread_Kind`): in every run of this section 2405 (sb_talk) and 4292 (sb_buysell) loader lines and no `t`
line, the same per frame in every run.

### 2. What changed

- **The proxy waits a lost device out** (d3d8shot.c `Present_Failed`, `D3D8SHOT_LOSTWAIT`, on under the virtual
  clock): a Present that fails with D3DERR_DEVICELOST polls TestCooperativeLevel (real time, the clock standing,
  the watchdog told) until it no longer answers DEVICELOST, then returns the failure. It logs the loss before the
  wait ('Present failed ... (device lost N): waiting', what detrun counts) and the wait's length after it. The client resets in that
  frame and never sleeps on it. Every failed Present and every Reset is a line in d3d8shot.log.
- **A lost device is still real time let in**: the reset falls at the host's frame, and it changes what follows
  (textures reloaded, texture serials, the stability line). detrun's health counts `device_lost`, so `baseline.py
  capture` runs such a run again.
- `D3D8SHOT_LOSE_AT=FRAME:MS` simulates one in a single client (a real loss strikes every client on the host).
  sb_talk with a 2.5 s loss at frame 196 (the login page's second frame, as rep3's):

| Runs | Loss | Login shot | Quiet anchors |
|---|---|---|---|
| load-a (no loss), 7 | - | 967 | 330 509 609 1406 1822 5138 5315 5551 |
| lose-old, 2 (`D3D8SHOT_LOSTWAIT=0`: the old behaviour) | slept on | 961 | 315 494 603 1400 1816 5025 5217 5437 |
| lose-new, 2 (the wait) | waited out (2515 ms, 123 polls), reset at 196 | 967 | 330 509 609 1406 1822 4988 5191 5390 |

  With the wait nothing moves until the reset's consequences: at frames 197 and 220 the client reloads the login
  page's textures (co0102nw.dds, comp_bk00.dds ...), and from the station on the sounds and the talk window come at
  other frames. So the wait takes the host's real time out of the clock, and the health count takes the run out
  of the comparison.

**The loaded host's other leaks**, found by the same batch (load-a: sb_talk retail x8 at once, 16 CPU burners while
they ran, the proxy of before; 10 of 28 pairs SAME; detrun's health caught each):
- *a late step* (2 runs): `quiet at frame 509` decided with the client at 511, e2e slow, the client ran on to the
  hold's limit 542 before `waited()`, and `waited()` took the lease again from there (542 + 30 = 572), past the
  click's 569. Fixed (framesched.py): once a wait is satisfied the limit is the frame before the next step's, no
  lease until the wait is left.
- *a barrier given up* (1 run): one loader task took more than the barrier's 2 s. The loader and release barriers
  now wait up to 10 s (`GIVEUP_MS`, detclock.c; 30 s for an hour, which made a loader blocked on a lock cost 30 s:
  EnB-Next A13 at Present 26408, retail at 24019, the loader in `FastAllocatorGeneral::Alloc` under the file
  factory's lock), and a give-up writes every thread's stack, the calling (main) thread's too, to detclock.log
  (one dump at a time: the watchdog's threshold is 20 s, past the bound).
- *two clients started in the same second* (one of load-a, one of p37a) both failed at `Server initialized`:
  msglisten found port 10007 for its PID and reached another process's listener there. A FAIL, run again; not
  fixed.

**After the fixes** (the same scenario, the final build):

| Batch | Host | Result |
|---|---|---|
| load-b: sb_talk retail x8 | 16 CPU burners while they ran, other builders' clients beside | 7 passed (one startup port collision): all 21 pairs SAME, the same anchors, no device lost, no `t` line; two late steps (fixed after it: the lease from the frame checked) |
| load-c: sb_talk retail x10 at `--parallel 10` | all 10 slots of the host full (this batch, others' runs), 16 burners | every run's health clean (no late step, no give-up, no lost device); 2 failed (a startup port collision, a later failure); the 8 others **in two paths, 3 and 5**, parted at character select |

load-c's two paths are not #36's: inputs (the queue and the proxy's `input:` lines) and the test server's log are
the same up to the client's own later requests; at frame 1227 (the character select's avatars built) the second
path looks up `AFTBEARD00.w3d` once more (150 lines against 120) and at 1347 `ABANIM04-21.w3d`, and its draws-stable
signature at 1300 counts 115 draws against 95. Every earlier sb_talk run (the store's two, load-a, load-b, lose-*)
took the first path. First seen with ten clients on the host and taken here for a possible #37 kind (heap
addresses); attributed since by builder split (#45): the machine-wide Character Creator folder the client reads at
character select, which other runs on the host wrote to. Per run since PR #48.

### 3. #42: sp_flight's warp end

The same lost device (rep4, the 20:42 event): the three runs slept 1701 ms at frames 11537, 11538 and 11546.
WWAudio's delayed-release pass due at 202220 virtual ms (pass 75) then ran at the first Present past it in each
run's shifted clock, 11537 / 11538 / 11546; that pass freed the voice line `1645_00J_021se.mp3` and
`warpexit_06.wav`, which are the `pause` / `pause` / `close` events at 11538, 11539 and 11547; `expect-pose moved`
saw the ship move at other frames and `warped` came at 11610 / 11636 / 11644 (draw 7's world matrix, the sky at
another virtual time). C-AUD-6 (Miles' status and end-of-sound callbacks on real time) is not the cause and cannot
be in this client: retail imports no `AIL_register_*_callback` and no `*_status` function (its only Miles
callbacks are `AIL_set_file_callbacks`' file functions), and WWAudio ends a sound by its virtual play position
(`AudibleSoundClass::Update_Play_Position`, timeGetTime); mss32log answers position, length and loop-count queries
from the virtual clock.

### 4. Gate G2a: file opens per frame

`disccmp.py` compares the file opens of two sessions per frame as a multiset (`d3d8shot_stamps.log`'s
`CreateFileA("...", ...) = ok|failed` lines; `t` lines apart). The order inside a frame varies (the loader and the
main thread interleave: the default set's two stored retail runs order 80,318 opens differently inside frames
12817, 17797, 19652 ...), which opens a frame has does not:

| Pair | Per-frame multisets |
|---|---|
| stored retail pairs: default (80,318 opens), sb_talk, sp_flight, ts_account | equal at every frame |
| load-a (16 burners, the proxy before): retail-2, 3, 5, 7, 8 against retail-1 | equal (retail-4, the late click at 569: from 572 on) |
| p37b (sb_buysell x4) | equal |
| builder live's rep (client-exact against retail): sb_talk, sp_flight, sp_warp | equal |

**On load events (contract 1.2 section 13.5, 2026-12-17).** G2a now compares the load events first: `disccmp.py`
and `baseline.py compare-runs` / `verify --exact` (each scenario's frames). A binding (a) session's events are derived
from its probe lines (`loadevents.py`); a binding (b) session (one that logs `load:` / `write:` lines) contributes its
own, and its probe layer reads NOT COMPARED (O-EVT-3). For two binding (a) sessions the probe lines above are still
compared, and reported apart. On the store (baselines-det 431e898), `compare-runs` of every stored pair (44 retail
units: run 1 against run 2; transitional default: run 1 against runs 2 and 3) is SAME in every scenario, with both
layers equal. EnB-Next's round 7 (binding (b)) has its load layer equal in all 26 default scenarios: with SRC against
`next-transitional-7658cc59` (`verify --exact`, 26/26 SAME), and by the cross-client key against retail.

## The station's skin draws: ordered by heap addresses (#37, builder leaks, 2026-12-17)

sb_buysell, sb_jobs_accept and sb_vendor draw the station avatars' skins (`DX8SkinFVFCategoryContainer::Render`:
one dynamic vertex buffer of pre-deformed vertices, each draw a DrawIndexedPrimitive of FVF 0x252, stride 44, the
identity world) in one of two orders, with the same server log, inputs, audio, virtual ms per frame and per-frame
file opens (builder live's buy1 retail-1 against retail-2: `disccmp.py` finds the draw order alone). The pixels are
equal. In the `bought` and `sold` shots five draws move: in order A the 58-triangle draw of the body texture
(`4036a224...`) comes with the first avatar's group, in order B with the second's.

Probes (`D3D8SHOT_FPUWATCH_AT`, `.work/leaks/p37a`-`p37d`, sb_buysell retail, 22 runs: 7 of the first 7 order B,
then 6 A against 1 B and 2 A against 4 B in the later batches; which order a batch favours moves with it):
- **The scene's order is fixed.** `LightSceneClass::Customized_Render` (the starbase view's scene) renders its
  RenderList in insertion order (its pointer-keyed `hash_map` is only looked up, for light environments); the
  47 HLODs come in the same order in every run, with the same meshes each.
- **What differs is a category's membership.** `DX8TextureCategoryClass::Add_Render_Task` (ecx the category, the
  polygon renderer, the mesh) shows the first difference at the second avatar's third mesh: in order B its first
  polygon renderer goes into the category the avatar's second mesh opened (same textures, shader and a different
  material object), in order A into a category of its own. The render order then follows (the visible list is
  ordered by each category's first visit).
- **Why.** `DX8FVFCategoryContainer::Insert_To_Texture_Category` puts a renderer into an existing category when the
  textures and shader are the same and `Equal_Material` holds, which compares `VertexMaterialClass::Get_CRC`; retail's
  `Compute_CRC` (0x92ED00) hashes, after the material's fields, **each texture mapper's pointer value**
  (`push esi; push 4; call CRC_Memory` over `Mapper[0..7]` at +0x20; ww3d2 vertmaterial.cpp:190), and caches the
  CRC (+0x68, dirty flag +0x6C). The 1649 `Insert_To_Texture_Category` calls of an A run and a B run are the same
  calls in the same order with the same textures, shaders and pass; they differ only in addresses: at frame 2868
  the B run's material M88 gets a mapper at an address an earlier mapper had (frame 1227), the A run's a fresh
  one. Which category a renderer joins is thus decided by heap addresses, and the heap is shared with the threads
  on real time (Miles, the loader, BrowserEngine, D3D's own).

**Not stabilised in the layer.** A deterministic heap would have to give every allocation of every thread the
same address run to run (the static CRT's small-block heap sub-allocates under its own lock, so hooking HeapAlloc
is not enough), and it would change the memory layout client-exact must share with retail. Instead the exact
compare has one reviewed rule (`baseline.py` `skin_block_reorder`): a contiguous run of skin draws (DIP, FVF 0x252,
stride 44, identity world, at the same places in both logs) may come in another order when it holds the same
draws, each equal in every field and bit. After review (PR #44) a draw counts only when the proxy tagged it as made
from inside `DX8SkinFVFCategoryContainer::Render` (`"skin":1`: a return address into that function on the stack,
`D3D8SHOT_DRAWTAG_SKIN` from `detcensus.py barrier`; retail and client-exact 9797A0-979AC0, EnB-Next's freeze build
69D370-69D660 from its map), in both logs, and when it is also an opaque, Z-writing, Z-tested triangle list under a
3D scene camera (not the 2D layer's view, not the identity); a run ends at any change of view or projection. Logs
written before the tag (every stored run) get no reorder at all. The format alone also matched the sorting
renderer, camera-space particles and 2D UI draws. The tag is a stack scan, so a stale return address can tag a draw
that is not the skin renderer's: in the validation runs (`.work/leaks/tag-buy`, sb_buysell x6, and `tag-warp`,
sp_warp retail and client-exact) the `bought` and `sold` shots carry 37 tagged draws, 11 of them not skins (9
alpha-blended sorted draws, 2 under another camera), the login shot 4 (the nebula's sorted meshes), each space
shot 9; with the predicate the rule matches draws 24-49 of `bought` and `sold`, the avatars' skin block, and
nothing in the login or the space shots. Both are required. `tag-buy2` (sb_buysell retail x6, the tagged proxy, 2026-12-17
01:20): three runs in each order, 15 of 15 pairs SAME, the 9 pairs across the orders with `skin draw order (#37):
bought: 5 skin draws in another order; sold: 5 skin draws in another order`. Everything else in the draw log, and every pixel, is compared as before;
a reorder that changed the picture fails on the pixels. The compare line says when it was used (`skin draw order
(#37): bought: 5 skin draws in another order`). p37d retail-1 (B) against retail-3 (A): SAME with that note.
`disccmp.py` does not apply it (a diagnostic: it shows the reorder).

**Capture** (`baseline.py capture sb_buysell sb_jobs_accept sb_vendor --runs 2`, 2026-12-17 00:37, the branch at
a9d82a5): no unit stored. sb_buysell and sb_jobs_accept: one run of each pair took the other character-select path
(section "Lost devices", load-c: `AFTBEARD00.w3d` looked up 120 / 150 times at frame 1227, then every anchor a frame
apart), so the walk's positions differ. sb_vendor: its two runs equal, skin rule unused, but both on the second
path, where every live unit stored on 2026-12-16 is on the first; kept out of the store
(`.staging/20261217-003700/sb_vendor-not-committed`). With the split attributed (#45, PR #48), builder split stored the three (store d68c1ae).

## Character select's fourth avatar: the Creator's file (#45, builder split, 2026-12-17)

load-c's two paths (section "Lost devices", 2) were not the client's: they were another run's file. Character select
(`AvatarSelectionInterface::Update_Avatars`, ui_avsel.cpp 0x55E370) builds an avatar for every slot whose
`CharacterInfoClass::ID` is not 0, and the login task fills each slot the server's `GLOBAL_AVATAR_LIST` leaves empty
from the Character and Starship Creator's file (`LoginTaskClass::Unknown_768CB0` 0x768CB0 ->
`AvatarFileClass::Load_Avatar` 0x78D480): `<Common AppData>\Westwood Studios\Earth and Beyond\Character and Starship
Creator\Avatar<slot+1>.dat`, ID -1 when its checksum holds. That folder is the machine's, one for every client on the
host, and the harness writes it: `ui_charcreator`'s `creator-avatar: 3 -1 Swatchy` (avatarfile.py) put a valid
`Avatar4.dat` there for the length of its run (and restored the old one at its end), `ui_charcreate` /
`ui_charname`'s Delete_Avatar (0x78DAF0) opens it read-write with OPEN_ALWAYS (an empty file where there was none).

- **The paths are the file.** live/sb_talk lists three characters (Zanor, Elanor, Zinith), so slots 3 and 4 read
  `Avatar4.dat` and `Avatar5.dat` at frame 1030 (every load-c run: `Avatar4.dat ... = ok`, `Avatar5.dat ... =
  failed`). When `Avatar4.dat` held another run's Creator character (Elanor's look: AFT, hair 09, ear 03; no beard,
  no head weights), `Update_Avatars` built a fourth avatar at 1227: one more `lexicon00.ini` (its NLP) and one more
  `AFTBEARD00.w3d` search (30 lines: 150, not 120), three `Avatar Morphing: Encountered bad head scale values`
  (avatar.cpp 1379, `Apply_Head_Morph` with zero head weights), 115 draws against 95 at 1300, its animation file at
  1347, and the rest a frame apart. load-c: the five runs on the 150 path have the three messages, the three on the
  120 path none (messages.log). The stored live units were captured while the file was empty or absent (their
  stamps: `Avatar4.dat ... = ok` in most, `failed` in sp_land_cam7, ui_charcreate and some others), the 120 path.
- **Why a full host.** With ten slots another builder's `ui_charcreator` ran beside the batch more often; nothing
  in the client's clock or threads was involved (the opens are the main thread's, the inputs and server logs equal).
  Issue #20 (TB-2: creator-avatar scenarios not exclusive) is the same shared file seen from the other side.

**The fix (layer).** `D3D8SHOT_CREATOR_DIR=DIR` (d3d8shot.c and `creator_path.h`; one mechanism since PR #48, builder phase8b with split's delete redirect): the program's `CreateFileA`, `DeleteFileA` and
`GetFileAttributesA` of any path with `\Character and Starship Creator\` in it go to `DIR\<name>`; the event log keeps
the program's path (the run's opens read as before, only an empty folder's `Avatar4.dat` now `failed` where the
machine had an empty file). e2e.py sets it for every session to the run folder's `creator` (empty at the start;
`Session.creator_dir`), and e2e's `creator-avatar` header writes its file there (`avatarfile.write(..., folder)`),
so no run sees another's and nothing is restored. The registry key the client checks first
(`HKLM\SOFTWARE\Westwood Studios\Earth and Beyond\Character and Starship Creator`) and its `Make_Folder` calls on the
machine's folder are unchanged. `avatarfile.py write/restore` without `--folder` are still the machine's (a client
started by hand).

**Measured** (the fix at 6f1ac91; `.work/split` of builder split's worktree):

| Batch | Host | Result |
|---|---|---|
| cause: ts_charselect retail, and the same with `creator-avatar: 3 -1 Elanor` (a scratch scenario), one run each | slots of a full host | with the file in the run's folder: `Avatar4.dat ... = ok`, `AFTBEARD00.w3d` 30 more lines at character select (785), three bad-head-scale messages; without: `Avatar4.dat ... = failed`, none. The machine's folder was empty meanwhile, so the client read the run's |
| full: sb_talk retail x10 at `--parallel 10` | all 10 slots (`ENB_CLIENT_SLOTS=10`, others' runs among them), 16 CPU burners while they ran | every run's health clean; **45 of 45 pairs SAME**; every run 120 `AFTBEARD00.w3d` lines, no bad-head-scale message; each `verify --exact` against the store: SAME (52 packets, 3 shots, 3 draw logs, 651 audio items) |
| ts_charselect (cause's run without the file) | | `verify --exact`: SAME |
| smoke, the one mechanism (ddb9156: phase8b's `D3D8SHOT_CREATOR_DIR` and the DeleteFileA redirect): the cause pair again | slots | with the file: `Avatar4.dat ... = ok`, `AFTBEARD00.w3d` 120 lines (90 + 30), three messages; without: `failed`, 90, none, and `verify --exact` SAME; the proxy hooked the program's DeleteFileA in both |

What a stored unit's event log holds of these opens differs from a new run's (`Avatar4.dat ... = ok` against
`failed`, the machine's empty file against the run's empty folder): `verify` compares no file opens, and the G2a
per-frame multiset (`disccmp.py`) shows that line alone.

**The #37 units stored** (`baseline.py capture sb_buysell sb_jobs_accept sb_vendor --runs 2 --parallel 6`, all 10 slots,
the fix at 6f1ac91; store commit d68c1ae): sb_buysell, sb_jobs_accept and sb_vendor, 2 runs each, every pair exact,
every run on the 120 path; the skin-order rule was not needed (each pair drew the skins in one order). One attempt
(sb_vendor-1) failed at `Server initialized` (the startup port collision, section "Lost devices" 2) and was run
again. The manifests' `testbench.dirty` is this section's edit, uncommitted then; tools/ was clean.

## The x87 control word (builder fpuwatch, 2026-12-16)

`D3D8SHOT_FPUWATCH=1` (tools/harness/fpuwatch.c) logs the main thread's x87 control word. world_entry, retail and
EnB-Next's transitional A2, identical in both: `027F` (53-bit precision) at the proxy's load; `007F` (24-bit) after
`CreateDevice` (D3D8 sets single precision unless `D3DCREATE_FPU_PRESERVE`; retail 0x921F97
`DX8Wrapper::Create_Device+0xA7`); back to `027F` at frame 3, when Miles loads its codec
(`LoadLibraryA("mp3dec.asi")`, returning to `mss32r.dll+0x2A06D`); `027F` from then on (to frame 1550 at least). A retail
fact: the game's float arithmetic after frame 3 runs at 53-bit precision, not D3D8's 24-bit, so a client that keeps
24-bit precision (or never loads the codec) computes differently from retail. The transitional build's first
divergence (proj[5] at frame 250, Open-EnB/EnB-Next#35) is not the precision state but VC6's excess precision:
retail keeps `tan(hfov/2)` on the x87 stack in `CameraClass::Set_View_Plane`, the modern compiler (`/fp:precise`)
rounds the float local first.

## Load events from retail's probes (step 0)

C-EVT-2 asks a client for every `CreateFileA` probe in retail's search order; EnB-Next's port logs one semantic
event per file-factory lookup instead. `tools/harness/loadevents.py` turns retail's probe lines into those events,
and `loadevents_proof.py` measures it on the store (91 runs: 44 retail units x 2, `next-transitional-7658cc59`
default x 3; read only; detail in `.work/loadevents/`; exit status 1 when any check below fails). The grammar
(contract 1.2, section 9.1):

```
load: NAME = ok SRC SIZE HASH        SRC exe:PATH | data:PATH | mix:ARCHIVE | creator:NAME | abs:PATH (fallback)
load: NAME = missing                 SIZE decimal, HASH FNV-1a 64 of the whole resource, 16 lowercase hex
write: TARGET = ok|failed            one per W or RW open, TARGET tagged as SRC
```

**The rules found.** Per thread kind (the loader's `/l` probes interleave with the main thread's), a lookup starts at
a `.\NAME` probe and takes the probes `SEARCH-ENTRY + NAME` that follow, at most one per entry of the list (15:
`.\`, `client\art`, `avatar`, `Font`, `htmldocs`, `ini`, `movie`, `sound`, `sound\talktree\eng`, `common`,
`common\heightfields`, `client`, `client\output` three times; C-EVT-2's prose puts `Font` second, the logs `art`). It
ends at the first `= ok` (a loose file, opened 3 to 5 times in all: the further opens are that load), at the
`.mix` opens after the first 14 probes failed (every mix lookup: `client\output` twice, then 3 to 5 opens of one
archive), or with all 15 failed (`= missing`: the third `client\output` probe comes only when no archive has the
name). Each probe must be the next entry + NAME (a probe out of that order is reported, `!probe-order`: 0 in the
store). The fold (section 9.1, Folds): an open of the path the thread's last lookup resolved `= ok` (`.\NAME` too,
for an exe-folder hit; its archive again), with no other open on that thread in between, is part of it; any other
open ends the fold, a write and a `.th6` mount included, and a later open of that path is a direct load of its own.
An archive open that does not follow exactly 14 failed probes is no lookup's (`!archive-outside-lookup` for a
`.mix`: 0). A load line takes the frame and the place of the lookup's resolution, the walk's last probe or its first
archive open (where a client logs it); folds never move it, and non-open lines never end a fold. HASH is computed
offline from the game data (client_data; the store's `data.id` and every run's `settings.ini` hash match it today),
never from the run; its cache key holds offset and size (two archives have a 0-byte entry at the next entry's
offset: `mixfile_art_01.mix` `bst30a-1.w3d`, `mixfile_art_18.mix` `PLogo_01_P3.w3d`).

| CreateFileA lines (2,682,024) became | Lookups / lines | Lines |
|---|---|---|
| `mix-ok`: 14 failed probes, then archive opens | 116,447 | 2,098,993 |
| `missing`: 15 failed probes, no open | 25,448 | 381,720 |
| `loose-ok`: probes to the first `= ok`, its reopens | 19,206 | 199,037 |
| `exe-ok` (`.\NAME = ok`) | 0 | 0 |
| direct: an R open outside a series or fold (NAME the path as opened) | 220 ok, 256 missing | 476 |
| write | 1,616 | 1,616 |
| mount: `global.th6`, twice at frame 1 in every run, no probes before it | 182 | 182 (not translated, reported) |
| unclassified, unparsed, any `!` anomaly | 0 | 0 |

The direct opens: `tutorial.dat` (174 ok, 18 missing), the Creator's `Avatar<N>.dat` (8 ok, 218 missing; NAME
`creator:Avatar<N>.dat`), the heightfields' `..\data\common\heightfields\X_256.pgm` and
`..\data\client\output\X_256.pld` (38 ok: their lookups resolved the same paths earlier, but other opens came
between, so the folds had ended), and the options writer's existence check: after a full failed series it opens `..\data\client\output\X` once more, then
writes it (20: `player<N>_options.ini`, `cam<N>.ini`). `.th6` is a texture-header cache (`THU6`: name, size, format
per texture); no lookup ever opened one, so a `.th6` open never joins a series.

**a. wait-quiet's active frames.** The frames with a line wait-quiet counts (e2e.py `Events.poll`: not
`_HARNESS_LINE`, not a real-time kind, not `_OWN_OPEN`, not draws-stable), before and after the replacement: **91 of
91 runs identical**. No lookup spans two frames in the store as it stands (baselines-det 431e898). The earlier sb_talk
run 20261217-115710 had one (the loader's second `jbar0123.dds` lookup, probes 1 to 11 at 1727, 12 to 14 and the
archive opens at 1728): the loader barrier race, below.

**b. Self-exact.** Per frame, the multiset of (NAME casefolded, ok / missing, SIZE, HASH) and (TARGET, result);
between clients (the default) a writable root's load (`data:client\output\`, `creator:`) is (NAME, ok / missing)
only and an `abs:` SRC or TARGET counts by its last component; with SRC (within a client) SRC and the writable
roots' SIZE and HASH are compared too:

| Pair | Result |
|---|---|
| 44 retail units, run 1 against run 2 | 44 equal; with SRC 44 (sb_talk as recaptured in baselines-det 431e898; see below) |
| transitional default, 3 pairs | 3 equal; with SRC 3 |
| transitional default (3 runs) against retail default (2 runs), 6 pairs | equal, with SRC too (4,671 load lines each): the transitional build probes the same files in the same order |

`loadevents_proof.py` exits 0 on the store at 431e898. The first stored sb_talk pair (20261217-113958, 20261217-115710)
differed at 1727 / 1728: the load above resolved at 1728 in 115710 and at 1727 in 113958, and the raw probe lines
differed there too, the loader thread having crossed a frame point mid-lookup in one run. Placed at the first probe
(this translator's first rule) both runs gave 1727 and the pair looked equal; placed at resolution, the rule section 9.1
adopts, it showed. Cause: the loader barrier race (EnB-TestBench #61, detclock.c): any wait on the loader thread
counted as parked, including a lock spin mid-task, and "parked" and "queue empty" were read separately. Fixed in #61;
sb_talk recaptured under it (baselines-det 431e898; a scan of all 91 stored runs found no other split loader series),
the translator unchanged.

**c. Mix loads.** All 116,447 name an entry of the archive they opened, and exactly one archive in the data holds
it. The lookup rule: NAME's basename, case-insensitive (47,954 differ in case from the entry; none has a folder
part). The brief's example is not what happens: `..\AMTEAR00.w3d` and `AMTEAR00.w3d` are both `= missing` (the
avatar part is in no archive), the archive opens after them belong to the next lookup.

**d. Lookups with no open** (25,448; none names a file the data has: in no archive, no loose file at any entry):

| Class | Lookups | Names | Examples |
|---|---|---|---|
| missing-file: a real extension, not in the data | 23,070 | 368 | `..\data\input.ini`, `WWAudio.ini`, `Data\WWAudio.ini`, `font_small11.dds`, `bg01.dds` then `bg01.tga`, `light_sector1309.ini`, `server_rsa_keyset.dat`, `..\AMTEAR00.w3d` |
| variant: a generated `#base!hNsNvN` name | 1,472 | 290 | `#plt17a!0.w3d`, `..\#shld_psy02a!1H60S0V0.w3d` |
| not-a-file: no extension any data file has | 874 | 42 | `AMDEFAULTSKEL.ABANIM00-46` (a skeleton's animation, satisfied in memory) |
| written-by-run: a file the same run writes | 32 | 7 | `player73950665_options.ini`, `cam150995008.ini`, `river4.pld` |
| unexplained | 0 | | |

**e. Scenario patterns.** 33 patterns in 95 steps of `tools/harness/e2e/*.scn` matched CreateFileA lines (the
`^input:` ones do not). Each rewrite matches at exactly the frames the old pattern matched, in every stored run where
either matches (0 differ); a pattern no stored run exercises keeps the same rule. The scenarios now hold the
rewrites (EnB-TestBench PR "scenarios-load-patterns"; `loadevents_proof.py` keeps the old patterns as
`OLD_PATTERNS` and checks both the frames and that no CreateFileA pattern is left), and e2e derives the load lines
from a probe-line client's log as it reads it (`loadevents.Live`). **f.** fed one line at a time, that live
derivation gives the batch translation's load and write lines in the same order and at the same frames in 91 of 91
stored runs, so each step matches at the frame it matched before:

| Old pattern (steps) | Rewrite |
|---|---|
| `NAME", R, disposition 3\) = ok` (24 patterns, 77 steps: `fc_jweb01\.ini` 12, `fa_hsi01a\.ini` 11, ...) | `^load: .*NAME = ok ` (`(?i)` kept: `fa_jweb00\.ini`) |
| `ini.fc_map_load00[.]ini.*= ok` (6) | `^load: .*fc_map_load00[.]ini = ok data:client\\ini\\` |
| `fa_ce02a\.ini` (3), `fa_fe01a\.ini`, `fa_opt01a\.ini` (`expect-no`), `player117440576_options\.ini` | `^load: .*NAME = ` |
| `AMDEFAULTSKEL\.ABANIM00-46` (2), `fc_map_load00` | `^load: .*NAME` |
| `mixfile_sound_01\.mix` (`until`) | `^load: .* = ok mix:.*mixfile_sound_01\.mix ` |
| `player\d+_options\.ini", W` (2) | `^write: .*player\d+_options\.ini = ` |

**What the derivation does not settle:**

- **Content the run wrote.** 981 loads read `data:client\output\`; 207 of them come after the same run wrote the
  file, so the offline HASH (client_data's copy) is not what the game read, and 56 loads have no content in the data
  at all (`? ?`, reported as `writable-content-unknown`: new characters' `player<N>_options.ini` / `cam<N>.ini`, the
  Creator's `Avatar4.dat`). Between clients these writable roots are compared by (NAME, ok / missing) only; within
  a client both sides hash the same offline copy.
- **Absolute paths.** The Creator's files are `creator:` (NAME and SRC). An absolute path under the run's exe folder
  or data root (its instance's `release` and `Data`) takes that root's tag in SRC (`exe:rfull.txt`), matched
  case-insensitively after normalising `..` and slashes; NAME stays as opened. `abs:` is left only for paths outside
  every known root, and every one is reported (`!abs`: 0 in the store; the store has no other absolute opens, so no
  number above changed).
- **Direct opens.** Their NAME is the path as opened, `..\data\` prefix included: a native client must log those
  opens with the same string, not as a factory lookup of the basename.
- **Mounts.** `global.th6`'s two opens are not load events; they are left out and counted. wait-quiet does not notice
  (frame 1 has other lines). If the contract wants them, they need a line of their own (`mount: mix:...`).
- **Reopens.** A found file's further opens (3 to 5 opens in all) and an archive's 3 to 5 opens are one load.
- **A client's own lines.** A stamps file that holds a client's logged `load:` / `write:` lines passes them through
  (`translate --logged keep`) or leaves them out (`drop`); `compare --logged-vs-translated RUN` compares a run's own
  lines with the translation of its CreateFileA lines, and `compare --use logged|translated` picks either side for
  two runs. No stored run has logged lines yet.

## What is left (the census's verdicts)

| Verdict | Sources |
|---|---|
| virtualize: done | every clock read above, the main thread's sleeps and timed waits; Bink's and Miles' clocks |
| barrier (phase 2) | the texture loader: done (`D3D8SHOT_BARRIER_LOADER`, per exe); WWAudio's delayed-release thread: done (`D3D8SHOT_BARRIER_RELEASE`, per exe, 2026-12-16); the lightmap thread and the settings-store thread when a scenario starts them (not started in world_entry or the idle screens) |
| layer fix (flight) | the loading screen's per-packet Presents out of the clock (`D3D8SHOT_CLOCK_LOADPRESENT`: play1's sector entry, 7 above) and e2e's `wait-since` by the virtual clock |
| layer fixes (clock2) | the time zone (`TZ=UTC0` from clientrun.py: the lag light and its texture); the lock spin's wait out of the clock (`D3D8SHOT_CLOCK_NOADVANCE`: the 602nd cycle, the login page's 1 ms); Get_Milliseconds' origin (`D3D8SHOT_CLOCK_REBASE`: the login backdrop, and every W3D sync time) |
| gate (phase 3): done | the server's packets: arrival frame; `ServerTimeOffset` (the planet's phase). Built as the network gate (test-server.md §9, 2026-12-16): three test-server scenarios, three runs each on retail and on ours, equal in shots, draw logs and every server `t=` within one path of `ts_account`'s slot click (two paths, not the gate's: the proxy's draws-stable signature, fixed 2026-12-16, above) |
| input (phase 4) | e2e's clicks and the trigger shots by frame (the first difference in every world_entry pair); the texture kinds' creation order (the movie-skip frame); the sector load's frame, which the lag light's phase followed. The hold (2026-12-16): e2e's steps can no longer go out after their frame (the default set's 1-frame jitter); the draws-stable line on virtual ms and texture serials (ts_account's slot-click split) |
| harmless for draws | Miles' threads and its main-thread calls (audio, phase 5), Bink's threads, system threads. Except Miles' own main-thread sleeps (AIL_close_stream waiting for its timer thread): out of the virtual clock since 2026-12-16 (Miles_Wait, above) |
