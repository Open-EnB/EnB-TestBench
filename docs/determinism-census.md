# Determinism census, the virtual clock and the frame barrier (test-plan section 11, phases 0-2)

Where the client reads time, sleeps, waits and starts threads; what the clock layer (`tools/harness/detclock.c`,
built into the d3d8shot proxy) does with each; and what two runs under it measure. Retail is the Net-7-era
`client.exe` (249f8524) in an instance copy; "ours" is the EnB tree's `build/programs/client-exact/client-exact.exe`
(D326). Measured 2026-12-15/16 by builder `clock` on branch `det/clock`.

## How to run it

| Environment | Effect |
|---|---|
| `D3D8SHOT_CLOCK` unset | nothing patched, nothing changes (every existing run) |
| `D3D8SHOT_CLOCK=census` | the imports below counted per thread and caller, the real functions answer |
| `D3D8SHOT_CLOCK=census60` | census, and Present paced to 60 a real second (the real clock's control for fixed-frame shots) |
| `D3D8SHOT_CLOCK=virtual` | counted, and answered from the virtual clock (below) |
| `D3D8SHOT_CLOCK=virtual-fast` | virtual, without real sleeps or pacing (e2e misses its first event with it: below) |
| `D3D8SHOT_BARRIER_LOADER=SITE,QUEUE` | the frame barrier for the texture loader (phase 2, below): retail `94A070,C01280`, ours (client-exact of 2026-12-14) `94A080,C00FA0` |
| `D3D8SHOT_BARRIER_EXIT=START,...` | one-shot workers finished at the next Present (below): retail `40C39C`, ours `40561E` (the lightmap worker) |

`python tools/harness/detcensus.py barrier [--exe EXE --map MAP]` prints both for an exe from its code (retail
without a map; ours moves them at every link, so give its map).
| `D3D8SHOT_CLOCK_TRACE=A-B` | every hooked main-thread call of frames A..B to `detclock_calls.txt` |
| `D3D8SHOT_FRAMES=F,...` with e2e | fixed-frame shots, each draw-logged (`shot_frame_NNNNN.json` / `.png`) |

e2e passes the environment through (`env = dict(os.environ)`), so no e2e change is needed:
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
  `WaitForSingleObject` / `WaitForMultipleObjects`, timeout t > 0) by t whatever its result; each **Present** to
  the next 60 Hz boundary (exact, a multiple of 1000 units); a spin guard (+1 ms at the 10000th clock read without
  an advance) never fired in any run. Other threads read it and never move it; their sleeps and waits stay real.
- Values: `timeGetTime` / `GetTickCount` 0x60000000 + elapsed ms; `QueryPerformanceFrequency` 3000000, QPC 50 per
  unit; wall clock 2004-03-16 12:00:00 UTC + elapsed (`GetSystemTime(AsFileTime)`, `GetLocalTime`), time zone UTC
  (`GetTimeZoneInformation` bias 0, TIME_ZONE_ID_UNKNOWN); `GetMessageTime` the virtual ms.
- Real time: the main thread's sleeps and waits still take their real time, and each Present waits until the real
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
| `WaitForSingleObject` | 58359 / 60411 | texture loader 17383, Miles 7658 + 1113, main 31954, Bink 236, WWAudio 15 | loader: `Switch_Thread` <- `LoaderThreadClass::Thread_Function` 0x949FA0 (1 ms each); main: `Switch_Thread` <- `SpaceClientClass::Render` (1 ms, each world frame), Bink polls (0 ms), Miles' mutex mss32+0x12704 / +0x13E9A (INFINITE); Miles' timer thread (1 and 5 ms) | main's timed waits **virtualize** (done); loader **barrier**; Miles **harmless** for draws (audio, phase 5); Bink **harmless** (the movie is frame-exact) |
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
| WWAudio delayed release | `WWAudioThreadsClass::Delayed_Release_Thread_Proc` 0x9FBA30 | `beginthread` <- `Add_Delayed_Release_Object` | **harmless** (frees sounds) |
| system threads (ntdll thread pool, the driver, COM) | ntdll+0x54F80 etc. | Windows | not patched; read the real clock |
| never started in retail | `LandClass::Update_Lightmap_Threaded` 0x46DDD0 (its worker `Lightmap_Thread` 0x46D880, thunk 0x40C39C) and `SettingsStoreClass::Start_Check_Thread` 0x7CB8A0: no reference to either function or to its thunk (0x404958, 0x40D7E7) anywhere in client.exe | - | **harmless** (dead code; the exit barrier below would serve the lightmap worker in a build that calls it) |
| the lkey check | `Check_Thread_Proc` (thunk 0x406E56), created by `SettingsStoreClass::Unknown_7CB6F0`'s CreateThread 0x7CB816, polled with GetExitCodeThread every frame of the login and game tasks | 0x7CB6F0 | first 90 minutes (virtual) after the settings store is made (`NextLKeyCheckTime = now + 5400000`), then every 15-115: no scenario reaches it. **gate** (an HTTP check) and the exit barrier (`D3D8SHOT_BARRIER_EXIT=406E56`) |
| not started in world_entry or play1 | `RenderStateClass` 0x4580D0, `ThreadFactory::startThread` 0x8B52D0 / 0x8B5360, UDP 0x8C1C0C | - | not checked |

play1 (a recorded session in space, census run p1) starts the same six client threads as world_entry and no other.

## Measurements

All retail unless named; run folders under `.work/runs/` of this worktree (not committed).

**The screens before the server, no input** (`_det_idle`: the movie plays unskipped, the login screen, nothing
typed; the only outside input is the version check). 18 fixed frames 30..3000, each draw-logged:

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
main thread until the loader is parked with the queue empty (real time; given up after 2 s, never needed:
`timeouts 0` in every run). Cost: 3-7 waits a run, 25-31 ms in all.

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

## What is left (the census's verdicts)

| Verdict | Sources |
|---|---|
| virtualize: done | every clock read above, the main thread's sleeps and timed waits; Bink's and Miles' clocks |
| barrier (phase 2) | the texture loader: done (`D3D8SHOT_BARRIER_LOADER`, per exe); the lightmap thread and the settings-store thread when a scenario starts them (not started in world_entry or the idle screens) |
| gate (phase 3) | the server's packets: arrival frame, `ServerTimeOffset` (the planet's phase), whatever the server's state starts (the blink's phase: to check) |
| input (phase 4) | e2e's clicks and the trigger shots by frame (the first difference in every world_entry pair) |
| harmless for draws | Miles' threads and its main-thread calls (audio, phase 5), Bink's threads, the WWAudio release thread, system threads |
