# EnB-TestBench harness tools

The shared harness for Earth & Beyond clients: the e2e scenarios (`e2e.py`, `e2e/*.scn`), the client runner
(`clientrun.py`), the baseline store and its comparison (`baseline.py`, `battery.py`), the per-machine config
(`machine.py`), the d3d8 and MSS32 logging proxies (`d3d8shot.c`, `mss32log.c`) and the checks over their logs. It
moved here from `Open-EnB/EnB`'s `tools/harness` on 2026-12-15 and lives only here.

**The client tree.** The harness tests a client it does not contain. `machine.py`'s `enb_root` (`ENB_ROOT`, the
machine config, default `<base>/EnB`: a checkout of `Open-EnB/EnB` beside this one) names the reconstruction's tree:
the default exes (`build/programs/client/client.exe`, `client-exact`), `docs/data` (`symbols.json`,
`packet-factory.txt`) and `tools/vc6`, which builds the proxies. `--exe PATH` runs any other client. Paths such as
`docs/...`, `app/...`, `build/programs/...` or `tools/vc6/...` below name files of that tree; `tools/harness/...` and
`docs/test-plan.md` are this repository's. The runners of EnB's own test programs (clienttest, udpreplay, kerneltest,
movietest, auxreplay, vidtest) stay in EnB's `tools/tests/` and import this folder's shared modules.

## Other harness programs (index)

Each script has its usage in its docstring; `python tools/harness/X.py --help` where it has argparse.

| Script | What | Needs |
|---|---|---|
| `battery.py` | (the old method: real clock, Net-7; run it with `ENB_BASELINES` naming a store of such runs) the e2e battery: every stored retail baseline set on one client (`retail`, `ours`, `exact`: the two-stage exact image through `e2e.py --retail --exe`), each from the stored database state, then `baseline.py verify --run` against the stored retail runs; `.work/e2e/TAG` | the local Net-7 server, the store |
| `clientrun.py` | runs our client, the one client build (`build/programs/client/client.exe`, `client.map` beside it, linked from every library with no stand-in: `tools/vc6/build.py link --program client`; a worktree's own `build/` in a worktree; `--exe PATH` another), or a copy of retail. The runtime data stays outside git in `CLIENT_DATA_ROOT`, `C:\EnBDevelopment\ClientPOC` (the user's folder, its name kept): `run` copies the exe and its map into its `release` folder and starts it there (windowed or full screen is the registry's; `--fullscreen` has no effect), kills it by PID after `--seconds`, and digests `_except.txt` (and a `stubs.log` when an older stand-in exe wrote one: repeats folded, the first `CRASH:` line named from `client.map`); `log` digests the last run. `run --shots N,M` saves the client's own back buffer at those Present calls through the d3d8shot proxy (`build/d3d8shot/d3d8.dll`, copied beside the exe for the run and deleted after it; never a screen grab, D69) as `.work/poc/shots/HHMMSS/frame_NNNNN.png` with the proxy's `d3d8shot.log`. The login screen presents thousands of frames a second (frame 120000 is about 25 s in), so pick large numbers. Each run's first failure goes in `.work/poc/runs.md`. **Several at once:** `--instance NAME` runs in `CLIENT_DATA_ROOT\inst\NAME\release` beside its own `inst\NAME\Data` (`client\ini` and `client\output` copied once, every other folder a junction to `CLIENT_DATA_ROOT\Data`'s: antprox `/REPLAY` rewrites `auth.ini`'s AAIUrl / LKeyUrl at each start, and with one shared `auth.ini` the first-started client sent its account login to the other replay server; own `_except.txt`, proxy, shots `.work/poc/shots/NAME-HHMMSS`; prints `client pid N`), `--exe PATH` runs another tree's link output, e.g. `<worktree>\build\programs\client\client.exe` (must exist), and, for a non-retail build with `--instance`, also every `*.dll` beside it (EnB-Next's `enb_vfs.dll`; not `d3d8.dll`, `Mss32.dll` or `mss32r.dll`, whose proxies win; laid over the instance's release folder after its pristine snapshot and lifted off before the next restore (the instance's `.exe_dlls.json` records them), so the snapshot always describes the release folder without any exe DLL; a DLL with a release file's name (`binkw32.dll`) shadows that file for the run only, and the overlay is reported as such (prepare's `overlay` / `overlay_lifted`), never as restored or deleted; e2e.log names each with its SHA-256), `replay --input FILE [--seconds N] [--shots N,M]` runs the same against antprox `/REPLAY` (antprox is machine.py's `antprox`, the Rust port `AntaresProxy-Rust\target\release\antprox-rs.exe` since 2026-11-24, the C# 1.0.0 release before; `ANTPROX_EXE` overrides it with another build; the client is the child of that antprox; its output goes in the shot folder; CLIENT ARGS after `--` become `/CLIENTOP:` switches); `--messages` (run, replay) adds `-ENABLE_MESSAGES` and `msglisten.py` (`<shots dir>\messages.log`); the instance's copy of the exe gets its own mutex name and the proxy's `D3D8SHOT_CURSOR=off` stops the cursor warp (below). `clean --instance NAME | --all | --older HOURS` deletes instances (junctions into `CLIENT_DATA_ROOT\Data` unlinked, never followed; a running client's instance kept): each builder its own before reporting, the coordinator `--all` at handoff. **`replay` also prints the client's exit** (D191: antprox.out's "Client exited" against the last input's time, or "still running when this run killed it"). **`--ea`** (with `--instance`, D200) runs the instance in `EA_DATA_ROOT\inst\NAME` (`C:\EnBDevelopment\ClientPOC_EA`) over that folder's `Data` and DLLs, EA's final data (P-EA1-1; local, never committed); the exe stays the tree's client, `--exe`'s or `--retail`'s, and `clean` covers both folders' instances. **`replay --retail`** (D190; needs `--instance` and `--shots`) runs a copy of `INSTALL\release\client.exe` in the instance folder under the d3d8shot proxy with `D3D8SHOT_INPUT=1` (`Hook_Input` in d3d8shot.c patches the client's user32 imports to read the posted messages, as it does for ours; rebuild the proxy with `run_reference.py build` for it) and posts BM_CLICK to the terms box's "I Agree"; the same `--input` file as ours; character select needs frames in the hundreds to few thousands (`--shots 300,1000,3000`), not the login screen's 100000s. `dumpcmp.py A B` compares two draw dumps (`D3D8SHOT_DUMP=N` in the environment) draw by draw. A dump on an event: with `D3D8SHOT_DUMP=0` in the environment (buffers shadowed from the start, no frame listed), an e2e `shot dump_NAME` step also dumps the frame after the shot (`draws_NNNNN.bin` and its `tex_*` in the run folder; e2e/sp_galaxymap.scn). It writes `*.th6` thumbnails beside the mixes in `CLIENT_DATA_ROOT\Data\client\mixfiles` (as the client does) | every library built, `mkauthlogin.py`, pool VM for the link |
| `e2e.py` | end-to-end scenarios for client builds (D237): `tools/harness/e2e/*.scn`, one client session for all of them, event-driven steps, tagged input through the proxy, shots on events, the gen stand-ins per scenario (section below) | the linked client (`build.py link --program client`, every library and binkmovie built at that tree's head), antprox, a current proxy |
| `gadgetkeys.py` | the `@KEY`s of `e2e/gadgets.txt` from runs with `ENB_E2E_GADGETS=check`: per entry the keys its clicks found, a verdict (`key`, `same`, `differs`, `several`, `generic`, `none`) and the entries whose point lies outside the found gadget's box; `--apply` writes the single-key ones (section below, "The UI layout query") | run folders |
| `dumpquads.py` | lists the WW3D point-group quads (FVF 0x252, camera space) of draw dumps: each quad's half size and colour, the draws with a quad of `--min` (1e6) or more, a count per folder (`dumpquads.py DIR... [--all]`). 2026-12-14: `_play3`'s tinted p120 shots are one 3-particle emitter's quad of size 1e21-1e29 drawn over the screen, retail included (`_play3_dump.scn` reproduces it with `D3D8SHOT_DUMP=0`) | a dump (`shot dump_*`) |
| `texname.py` | names a drawn texture: the .dds (loose or in a MIX1 mix) whose mip level has the content hash a draw trace or draw log gives, a DXT1 file also as the client's DXT2 (`texname.py HASH... --trace RUN`; "Naming a drawn texture" below) | the client's Data |
| `mss32log.c`, `audiolog.py`, `tools/test_audiolog.py`, `test_audio_observer.py` | the audio event log (test-plan C2): a logging MSS32.DLL proxy, its build and its log's reader (below, "Audio log") | a pool VM for the build; an instance (`e2e.py --audio`) |
| `milesimports.py`, `test_milesimports.py` | gate G5(c), contract C-AUD-6: `check EXE...` reads each exe's import and delay-load tables and fails (exit 1, the names listed) when it imports a real-time Miles getter or callback registration (the explicit list `REALTIME`: status queries, `AIL_register_*`, the positions, counts and clocks the proxy does not answer from the virtual clock), imports from mss32 by ordinal, or holds such a name as a string (a `GetProcAddress` by name). `AIL_set_file_callbacks` and the virtual-clock getters are reported, not failed. Every other forwarded export is in `NOT_WATCHED` with its reason (a test fails on one in no list). `AIL_background` reads a real-time value and retail imports it: under the virtual clock the proxy answers the exe 0 (it is with the virtual getters; `UNDECIDED` is empty). The proxy still makes the call and counts the exe's calls, Miles' non-zero answers and the first ten of their frames in the session's `miles_background.txt`; detrun prints them per run and, when any answer was non-zero, a `background=LABEL:N/CALLS` note on the RES line, never a verdict. An exe that imports no mss32, or whose PE image is cut short, has data directories outside the optional header or a bound import without an original thunk, is `NOT-COMPARABLE` (exit 2), never a pass. One `RES` line. The same list is the audio proxy's run-time guard: a call of a listed export from the main exe (by import or `GetProcAddress`) is written to the session's `miles_realtime.log`, every result of the session fails, and detrun's health names `miles_realtime`; a run that makes none writes nothing. A proxy built before the guard records none | the exe |
| `machine.py`, `machine.example.json` | the per-machine config: every path outside the tree (below, "Machine config and the baseline store") | nothing |
| `baseline.py`, `tools/test_baseline.py` | the baseline store `Open-EnB/baselines-det`: capture runs under `--det` with manifests (retail, or with `--exe` another build), verify them (no game needed), compare a run (below) | the store's checkout; capture: retail or `--exe`'s build, the builds below |
| `builds.py`, `test_builds.py`, `test_builds_held.py` | the d3d8 proxy's, mss32log's and the test server's SHA-256 and whether each is current with its sources (issue #21); a stale build is listed with the held folder that has its exact binary. `hold NAME [KEYS]` holds the named builds, stale or not (builds.json: sha256, the sources_sha256 and EnB-Next it was really built from - null when unknown, never the tree's for a stale build - and sources_current); `install-held DIR [KEYS] [--reference REF]` refuses a build of other sources (or held stale) unless the install is for the reference REF and the stale builds taken are, key for key, those of one run of REF (sha256 alone; it installs as reference-exact, never current). A stored reference records each build's full sha256 in its runs' manifest.json (`builds`): `detrun.py --reference REF` accepts a stale-sources build when the stale builds taken are, key for key among themselves, those of one run's manifest of REF (current builds are judged by their sources), and reports it `reference-exact` naming the run; captures and runs not compared against a reference need current sources | the builds, the store (read) |
| `mileslen.py`, `mileslen_helper.c`, `test_mileslen.py` | the lengths Miles itself reports, as a 2D sample and as a stream, for a repeatable sample of the client data's sounds (by header category, the names with the smallest SHA-256), with the audio log's keys: an independent check for a decoder that replaces Miles. Its summary scores candidate formulas, exact halves rounded up and to even; the default sample could not tell the two apart. A 32-bit helper (built with the local MSVC) loads the install's `mss32.dll` and loads each sound without starting it; the table goes to `.work/mileslen` (game-derived: never committed) | the game data, the install's mss32.dll, MSVC x86 |
| `splitgc.py` | `baseline.py verify --exact --run RUN --split-at GLOBAL_CONNECT` (test `SplitAtGlobalConnect`, tools/test_baseline.py): a run's split point (its test server log's first client GLOBAL_CONNECT and the clock's frame for it) and the network layer's pre-split line diff; with `loadevents.compare_files(exempt=)` and `exempt_differences` (below, "The split comparison") | nothing |
| `deviations.py`, `deviations.json` | declared deviations in the exact comparison: a build's `contract.json`, or its entry in the table, says where it differs from retail on purpose; `SAME (N declared deviation(s))`, only between that build and retail or client-exact (docs/test-server.md §10). A table entry is reviewed like a `pktmask.MASKS` row | none |
| `msglisten.py` | listens to a running client's debug-message server (the client's `-ENABLE_MESSAGES`: app/shared/message/msgserv.cpp's MsgServer on the first free TCP port of 9999-10009, bound to every interface by the client's own code, so run it on this host only). `msglisten.py [--pid PID | --port P] [--port-file F] [--out FILE] [--seconds N] [--levels MASK] [--modules A,B] [--files F,G] [--prefix TEXT] [--raw]`: `--pid` finds that client's port with netstat (several clients each get their own) and waits for it; it sends one filter record (`S` name `` ` `` levels `` ` `` modules `` ` `` files `` ` `` prefix, `\0`-ended, empty fields as ' ') and prints each `M` record (level `` ` `` [sender,]category `` ` `` file `` ` `` line `` ` `` x `` ` `` y `` ` `` sec.usec `` ` `` text, `\0`-ended) as `HH:MM:SS.uuuuuu LEVEL category: text  file(line)`. The client drops messages while no listener is connected and accepts one at most once a second in the server's run (the kernel task, every 200 ms, and after each error report), so start-up asserts before WinMain's 'adding message server to kernel' never arrive. `clientrun.py run|replay --messages` starts the client with `-ENABLE_MESSAGES` (replay: antprox `/CLIENTOP:`) and msglisten beside it into `<shots dir>\messages.log`. The harness gives each launch a port of its own (`clientrun.message_port`, the d3d8shot proxy's `detnet.c` section 5) and `--port-file` names the run's `msgport.txt`; the client's splash waits for the listener, so no start-up report is lost on a loaded host. | a client started with `-ENABLE_MESSAGES` |
| `ssim.py`, `test_ssim.py` | RD-02: every shot of a run against the store's runs of its scenario by SSIM (luma at every 2nd pixel, 8 x 8 windows), the thresholds per window from retail's own runs by leave-one-out: `compare RUN [--json OUT]` (SAME / DIFF per shot, the low windows' box), `pair A B`. Its noise needs 3 stored runs; with 3 it is thin (a stored run's own leave-one-out against 4 others: station 28 / 33 SAME, the job board's server content and 3 more; space 13 / 14; sp_combat 15 / 15) | the store |
| `audio3d.py` | AU-02: each 3D sample start's position, volume, distances and the listener's place and facing (`spatial` in audio-NAME.json, written by `baseline.audio_summary` since 2026-11-27); `compare RUN` matches starts by (sound, k-th start) against the stored runs that carry it, within retail's spread per start; `show LOG` | the store, runs captured after 2026-11-27 |
| `formcheck.py`, `test_formcheck.py` | two rules of EnB-Next's server interface 1.2 in a finished real-clock run: `steps RUN --token\|--no-token` (test server log: with `input-steps` TURN, TILT, MOVE and WARP are 4 bytes longer and name a whole 100 ms step from the TimeStamp of one of the ship's last updates; without it the old lengths), `clock KEEPS_DIAGLOG SHIFTS_DIAGLOG` (the client's `CLOCK:` lines in the ENB_DIAG_LOGs of two runs, with `keeps-clock` and without: late updates move the clock only in the second; needs a client that writes them). Exit 2: the log can't be judged |
| `loadevents.py`, `test_loadevents.py`, `loadevents_proof.py` | the event log's CreateFileA probe lines as one `load: NAME = ok SRC SIZE HASH` / `= missing` line per file-factory lookup and `write:` lines (contract 1.2 section 9.1): `translate RUN [--loads]`, `compare A B [--src] [--use auto|logged|translated]` (per-frame multisets), `compare --logged-vs-translated RUN` (a client's own load lines against its probes' translation); exit 1 on a difference or a `!` anomaly; `loadevents_proof.py` measures it on the store (docs/determinism-census.md, "Load events from retail's probes") | the game data (client_data) for SIZE / HASH; the store for the proof |
| `statelog.py`, `statehook.py`, `test_statelog.py`, `test_shim_state.py`, `test_statehook.py` | the state log, `state.jsonl` (contract C-STA-1, C-STA-2; written through the proxy's `D3D8Shot_State` export, C-STA-4, by the client or by the retail state hook, C-STA-3): `check FILE [--clock detclock_frames.txt | --live] [--range A-B] [--frames LIST]` (keys, hex floats, `f`/`ms` order, `ms` per C-STA-2, the frames asked for; `--live`: the real-clock mode below); `compare A B` (field by field; exit 0 SAME, 1 DIFF, 2 NOT COMPARABLE); `check` exits 1 on a problem. `statehook.py derive` writes the hook's file for an exe (`D3D8SHOT_STATEHOOK`) | client-exact's map (statehook.py) |
| `pldcheck.py`, `test_pldcheck.py` | the land's horizon tables as the client writes them (.pld, Save_PLD 0x46ECF0; test-plan SP-12, B-29): `run` deletes an instance's .pld files and runs `sp_land_pld` / `sp_land_pld_all` live, `compare` retail run to run, then ours, table by table outside retail's spread (`--table normal_index_1E4`: B-29's verdict) (below, "The land's horizon tables") | the local Net-7 server, the live lock |
| `antprox_frames_patch.py` | **retired 2026-12-14 (D322)**: antprox-rs RS25 places every build's inputs from the wire and RS27's `/DUMP:` logs payloads, so the patch's three switches have no use; kept as the record of B-31's runs. It was a diagnostic antprox-rs for live runs (SP-13, B-31; local build only, never committed to AntaresProxy-Rust): patches a clone at the store's antprox-rs commit. `ANTPROX_DUMP_OPCODES=0012,003e,...` appends each listed opcode's payload hex to the verbose send and receive lines; `ANTPROX_NO_CLIENT_FRAMES=1` places retail's inputs by the wire's estimate as for an unknown build; `ANTPROX_OURS_FRAMES=1` reads our one client build's frame tick and MovementID (RS21) at the addresses `--map` gives, so its inputs are placed as retail's (good for that client.exe only). The docstring says how to build and run it | a clone of AntaresProxy-Rust, cargo, our `client.map` |
| `run_reference.py`, `d3d8shot.c`, `d3d8shot_ui.c`, `drawdump.py`, `dumpcmp.py`, `symbolize.py`, `bmp2png.py` | the d3d8 proxy (`run_reference.py build`: VC6 through the EnB tree's tools/vc6), an original D3D8 program run through it, its draw dumps, crash-log naming and BMP to PNG; EnB's vidtest runners use them (EnB `tools/tests/README.md`, "vidtest") | VC6 (the EnB tree) |
| `gfxjudge.py`, `gfxpixel.py`, `gfxlimits.txt`, `gfxfaults.h`, `gfxjudge.md`, `test_gfxjudge.py` | gate G6's judge of the renderer's test scene (RD-07), Direct3D 8 against SDL_GPU under a limit per cell, smaller per pixel where it can be calculated. The limits hold for one cell file (owner, 2026-12-29; eleven of them 2026-12-30, contract 1.11). `gfxfaults.h`: TestBench's own planted mistakes. `same`: a renderer's pictures against its own earlier ones, to the byte, no verdict. A picture verdict, not the whole gate | none |
| `semdraw.py`, `semdraw.md`, `test_semdraw.py` | the semantic draw log `enb-semdraw 1` (contract 13.3; G5 (a)): `derive` it from device draw logs, `compare --exact` (run to run) or `--discrete` (against retail); SAME / DIFF / NOT COMPARABLE / PARTIAL (format: semdraw.md) | none (VC6 for the header test) |
| `groundb30.py`, `groundb30.json`, `groundb30_make.py`, `test_groundb30.py` | the one ground texture (sector 2409) compared against a calculated list, because the client reads one number that nothing writes (B-30); every result it lets pass is named `SAME by the calculated list (B-30)`; `groundb30_make.py` calculates the list from the game's own files and one run | none (numpy and the game's files to calculate) |
| `detrun.py`, `clientlock.py`, `deskguard.py`, `hostload.py` | the deterministic battery (test-plan section 2): retail and ours runs of e2e scenarios under `--det`, then `baseline.py compare-runs` pairs in a SAME / DIFF table. A batch with one run makes no comparison: `RES NOT COMPARED 0/0`, exit 2, never a pass (a failed run is still `FAIL`, exit 1). `--parallel N` runs up to N clients at once (docs/test-server.md §11): each in a slot of the client lock, an instance of its own (`NAME-LABEL`; NAME defaults to `dr-XXXX`, a hash of the batch's `--out` folder, so two batches started at once never share an instance and kill each other's clients; its copy of the exe with its own mutex name, retail's too when the test server starts it) and a test server of its own (its own random loopback address, serving that client only); per run it prints the loader barrier's timeouts and the gate's lost bytes (each 0 in a sound run), and the host's load (`hostload.py`: available memory, CPU, the clients' share; `hostload.csv`). `clientlock.py` is the host-wide client lock (`C:\EnBDevelopment\EnB\.work\coord`, installed there from this file): `ID -- CMD` alone on the machine, `ID --slot -- CMD` one of `ENB_CLIENT_SLOTS` (4) slots for runs that need no screen (virtual input, own instance, own test server); waiters go in order (a ticket each), a live holder is never taken over, holders keep their time fresh. `deskguard.py` watches the user's desktop during every e2e session (`desktop:` lines in e2e.log, a summary at its end: the foreground, focus, mouse capture, cursor clip and whether a client window is on a monitor); with replayed input `D3D8SHOT_DESKTOP=off` keeps the client from activating a window or capturing the mouse, makes its top-level windows WS_EX_NOACTIVATE and puts them past the right edge of the virtual screen, from WinMain on (the audio proxy mss32log's early hooks, which also answer the terms box and WinMain's message boxes unseen) and from the d3d8 proxy's load (`Hook_Desktop`); `D3D8SHOT_DESKTOP=on` keeps the window on screen. Every launch through the test server gets a fresh mutex name (`Inst.own_mutex`), the instance's leftover clients are killed first (`Inst.kill_stale`), the client and server sit in the harness's kill-on-close job (`clientrun.job`), a client showing WinMain's 'Error:' box is killed (`watch_refused`), and a detached guard kills for 90 s any non-harness client.exe starting from the instance after its session (`guard_relaunch`; docs/test-server.md §7, the compatibility assistant) | the proxy, mss32log, the test server |
| `rampguard.py`, `test_rampguard.py` | the displays' gamma ramps: a windowed client writes its own to the real display and leaves it there when killed; one guard per machine, started by `e2e.py` and `clientrun.py` before a client, puts the original back while harness clients run and ends by itself; it writes nothing beside another client that may set a ramp (the user's game: retail, an older EnB-Next), but beside a harness client it logs that a ramp changed there; beside an EnB-Next build that names no ramp function it puts the original back as always. `rampguard.py now` shows the ramps | nothing |
| `livequeue.py`, `test_livequeue.py` | a native client on the real clock (below, "A native client on the real clock"): its input through its queue, and `presents.json`, the gaps between its frames: `livequeue.py RUN [--from REGEX --to REGEX] [--within S]` gives the longest gap, the gaps over 33 and 100 ms and the frames a second | nothing |
| `errbox.py`, `test_errbox.py` | no Windows error box for a crash of a native client: the harness sets its own error mode before the start, and the client inherits it. Not covered: the shim binding (so retail and client-exact), and `e2e.py --live`, where antprox starts the client | nothing |
| `rampcheck.py`, `test_rampcheck.py` | EnB-Next's client never changes the display's gamma ramp (test plan RD-06): the exe and its DLLs name no function for it, and the ramp guard saw no changed curve while the client ran (`ramp.json`, written by `e2e.py` into each session). FAIL, PASS or NOT JUDGED; retail and the shim binding are not judged. detrun's RES names the runs that FAIL as `ramp-written=`; its absence is no PASS (a run may be NOT JUDGED) | nothing |
| `userroots.py`, `test_userroots.py` | the per-user roots e2e gives a client kind that honours them, and the early-exit report's text (below, "The per-user roots") | nothing |
| `nolegacy.py`, `test_nolegacy.py` | the no-legacy-browser check (AUTH-03 / G3; opt-in, nothing calls it, no comparator default changes): `check RUN_DIR [--instance DIR] [--kind KIND] [--allow NAME]` fails (exit 1) when EnB-Next's client (kind `next-transitional`, from the run's `result-NAME.json` `window_tag` or `e2e.log`, or `--kind`) loaded `BrowserEngine.dll` or `authlogin.dll` (detclock.log `module NAME` lines, d3d8shot.log and detnet.log lines naming it, as the module doc lists) or its instance folder holds either file; `RES NA` (exit 2) for retail, client-exact and any other kind; `RES NOT-COMPARABLE` (exit 2) when a DLL has no conclusive load evidence: only detclock's module tracker (a `--det` run's detclock.log) shows a DLL was not loaded, so the proxies' `not loaded at init` lines and a clean instance folder (its own `present:` item, `instance=clean` on the line) never stand in for it; `--allow authlogin.dll` for the transitional client before it drops it. One `RES` line | the run folder |
| `e2e/_ts_drop_global.scn`, `_ts_drop_master.scn`, `_ts_drop_sector.scn` (the new e2e step `wait-exit [code N] [within S]`, the scenario's last step: the client process exits; an NTSTATUS exit code fails unless `expect-crash`, `code N` requires exactly N, a server that ended with the client must have quit itself, exit code 0) | AUTH-02's client side, one probe per drop point (`_` probes: run only when named, out of every default set), each against its test server scenario (`drop_global_connect`, `drop_master_join`, `drop_sector_login`: `[Drop] When=before`, docs/test-server.md section 4). Expected, as recorded on retail (2026-12-20, #119): a global drop at GLOBAL_CONNECT sends nothing more and the client stays up (it neither reconnects nor quits); a master drop gives `master#2`, MASTER_JOIN again, CLIENT_REDIRECT and the sector, with no new sign-in; a sector drop gives `global#2` through VERSION_RESPONSE, with no new sign-in. The assertions are the server's log lines and observable behaviour only (no `AuthLogin` request after the drop; the global one holds the client up for 60 s, the master one 30 s). `uiafter.py check RUN_DIR --after PATTERN [--until PATTERN] --no-window TEXT` is the state log's half (after the first `testserver.log` line matching PATTERN, up to the first later line matching `--until`, on the virtual clock under the gate: no `ui.windows` class containing TEXT; NOT COMPARABLE without a virtual `ms`, or when the state log does not reach the `--until` line; without `--until` the RES line says `coverage: open-ended`) | the test server |
| `e2e/_whole_route.scn`, `make_route.py`, `route_check.py`, `test_route_check.py` | the whole route in one client process, on the real clock (EnB-Next, Phase 7; a `_` scenario: only when named): `make_route.py` joins the stored conversations it plays, `route_check.py RUN_DIR [--prove]` is its verdict (docs/test-server.md, "The whole route in one client process") | the test server, the stored conversations; the checker only a run folder |
| `route_run.py`, `test_route_run.py` | runs one scenario (made for `_whole_route`) in one native client on macOS or Linux, where e2e.py cannot run: the steps are carried out and judged by e2e.py's own `Session.run`, only the start and the end differ; it refuses a scenario with a step, source or key it does not have (exit 2, no result file). Every run has its own copy of the client (on macOS the whole `.app`), because the client works in its program's folder: `--files` go there, at the end the system is asked which program ran and where, and another one, or no answer about a client that is there, fails the run (in an x86-64 container on an ARM Mac Linux names only the emulator, Rosetta; there the run's copy must be mapped to be executed, and e2e.log names the emulator). It takes a build with the libraries beside the program or an `.app`, not a package with `bin/` and `lib/`. `--start PROGRAM` (off Windows) starts the client through a script that becomes it by `exec` (a hidden start); the client's whole process group is ended with the run. The verdict on a route is `route_check.py`'s. Windows belongs to e2e.py; `--windows-proof` runs it there for a comparison, under `clientlock.py --slot`, with the ramp guard and the focus guard. Each such run leaves one line (its folder) in the guard's shared `rampguard.want` |
| `noregistration.py`, `test_noregistration.py`, `e2e/_ts_noregistration.scn` | AUTH-03 (G3), EnB-Next's client at its Phase 3 step A3 and later (registration removed; retail's is not scripted, C-NET-3, so a retail run proves nothing): the probe scenario `_ts_noregistration` (a `_` probe: out of e2e's and baseline.py's default sets) reaches the login screen against `charselect_two` with `expect-no` lines on the test server's log (a request to the account server that is not `/AuthLogin`, `/ServerInfo` or `touchsession.jsp`; `regdata`, `regserver`, `registrat`) and the proxy's log (`rg_regdata`, `RegistrationInterface`); `check RUN_DIR [--login TEXT] [--registration TEXT]` is the post-run half: the same server-log patterns, and the state log's `ui.windows` (run with `ENB_STATE_LOG=1-100000`): no class containing `Registration` in any frame, one containing `Login` in some. G3's record for AUTH-03 needs both this check's PASS and the scenario's (its `expect-no proxy 'rg_regdata|RegistrationInterface'` and `expect-no antprox` lines). The server-log item is left out of the count and reported `server-log=NOT-COMPARABLE` unless `--server-routed`, which is accepted only when the run shows it was under the test profile (readonly.py's check, #108: detnet.log is evidence and neither `network.ini` nor `auth.ini` was opened), else the whole check is NOT COMPARABLE; accepted, the RES line says `server-log=routed` (nothing routes retail's `rg_regdata.ini` `regserverurl` to the test server; a hit is always a FAIL; a registration request sent to the built server is in the log and fires the check: `tools/test_testserver.py`). One `RES` line, exit 2 NOT COMPARABLE when `testserver.log` or `state.jsonl` is missing | the run folder |
| `outfiles.py`, `test_outfiles.py` | the output-files diff (test plan C4, G2a, advisory; T2): `collect --run RUN [--instance NAME] [--user-root R --temp-root T]`, `show RUN`, `compare A B [--within \| --between] [--normalise-timestamps] [--json OUT]` (below, "The output files") | nothing |
| `readonly.py`, `test_readonly.py` | the read-only install run (T4; EnB-Next's phase-2 user-files design section 8, section 11 item 1): `e2e.py --read-only` / `detrun.py --read-only` deny the instance and its data copy to writers while the client runs; `readonly.py lift [--instance NAME] [--force]`, `status` (below, "The read-only install run") | nothing (icacls) |
| `camchan.py`, `tail.py`, their tests | the camera channel's reader (the proxy's `D3D8SHOT_CAMERAMAP` shared memory) and a growing log read through one handle (README, "Defender and file churn") | nothing |
| `d3d8shot_panel.c`, `d3d8shot_panel_guard.h` (in the proxy), `panelhost.py`, `test_panelhost.py` | the web panel capture (test-plan C17, minimal: WB-03). `e2e.py --panels` starts `panelhost.py`'s listener on 127.0.0.1 in the session (`panelhost.jsonl`: each request's line, headers in order, body, form fields raw and decoded; answered by itself, a CONNECT 502, nothing forwarded; a request it cannot frame 400, a body over its limit 413, each closed; `--panel-redirect MATCH STATUS LOCATION` (needs `--panels`) redirects the first matching request once) and sets `D3D8SHOT_PANELPROXY` / `D3D8SHOT_PANELLOG` for the proxy (without `--panels` both are taken out of the launch environment). The proxy hooks client.exe's `CoCreateInstance` of BrowserEngine.dll's FEBrowserEngine2 (registered to the install's DLL, so no proxy DLL can stand in), logs `IFEBrowserEngine2`'s CreateBrowser (name, URL, rectangle, options, querydata verbatim), DestroyBrowser, Navigate, SetUpdateRate and the URL / cursor properties, and the game interface's GetIDsOfNames / Invoke (the bridge) to `panels.jsonl`. **Fail-closed:** either variable present turns it on, and the engine is then refused (REGDB_E_CLASSNOTREG, logged) unless the proxy is a strict `127.A.B.C:PORT`, the guard is in place, urlmon's session proxy is set (this process only; loopback direct, since it is the whole process's WinINet, authlogin's too) and the engine's own vtable and WinINet `InternetOpenA` are hooked. The guard is on wininet.dll's WS2_32 imports: `getaddrinfo` / `GetAddrInfoExW` refuse any name but `localhost` or a strict `127.A.B.C` (no best-fit folding of UTF-16 names), `connect` and the ConnectEx `WSAIoctl` hands out refuse any address outside 127.0.0.0/8 and ::1 (WSAEACCES); every refusal is logged. **Outside the guard:** transports that are not WinINet (WinHTTP, the system's name service, SMB) and a client that does not import `CoCreateInstance`. `panelhost.py summary RUN` digests both logs. Without either variable nothing changes, and a panel's request goes to its real host | the proxy |
| `panelrect.py`, `test_g3_scenarios.py` | WB-02 by a check: retail's panel rectangle (`panels.jsonl` of an `e2e.py --panels --retail` run, C17) against a client with no browser engine, by the pixels: `rects RUN`, `check --retail RUN --size WxH NAME=OPEN,CLOSED ...`, `relate ...` (below, "The G3 scenarios") | nothing |
| `../testserver/touchcheck.py` | AUTH-04: the session touch's schedule (soft 90 min on a sector change, hard 115 min, the 15-minute retries) judged from a run's `testserver.log`: `touchcheck.py RUN --case soft\|hard\|retry\|hard_retry` (below) | nothing |
| `detnet.c` (in the proxy), `../testserver/run.py` | the client pointed at the test server in-process (`DETNET_SERVER`: its ini reads served from memory, authlogin.dll on plain HTTP); `e2e.py --testserver SCENARIO` runs a session against the server in place of antprox (`docs/test-server.md`) | VC6 (the proxy), MSVC + CMake (the server) |

## End-to-end scenarios (`e2e.py`, D237)

`python tools/harness/e2e.py run [NAME...] [--instance ID] [--exe PATH] [--messages] [--separate]` runs a client
build through scenarios against the test server's recorded playback (`--testserver replay`, the default when no server
is named; `--live` for Net-7 through antprox; antprox 1.3.0 has no `/REPLAY` of its own, RS55; world login included) and prints one line per scenario
(`PASS` / `FAIL` / `XFAIL` / `XPASS`, the generated stand-ins hit, the failure, its seconds); exit 0 only if every
one is as expected (`XFAIL`: a scenario marked `expected-fail: REASON` ran every step and failed only on its
`stand-in` step; `XPASS`, the stand-in no longer hit, fails the run so the stale note is removed; any other failure
is `FAIL`). `list` and `check` parse only. `--exe` defaults to this tree's `build/programs/client/client.exe`
(a worktree's own link; missing: the run stops and says so); the instance (default `e2e`) is clientrun.py's, removed at
the end (`clientrun.py clean`) unless `--keep`.

**One client session for the whole run (2026-11-14):** the first scenario runs its `include`s (the start-up movie,
login, character select, the world); every later scenario runs only its own steps in the same world, so a scenario
must leave the world as it found it (close what it opens). After a scenario that fails, the client is stopped and
the rest run in a fresh session (a crash or a window left open does not fail the others); after an `XFAIL` too
(2026-11-14: its stand-in left the world changed, e.g. the pop-up browser never destroyed). The run ends early, the
rest printed `FAIL ... not run`, when a second crash is at the same place as an earlier one (the same exception
code, instruction and first return addresses) or when two sessions in a row fail before the world. `--separate` gives every
scenario its own client. Logs in `.work/e2e/YYYYMMDD-HHMMSS-session/` (`YYYYMMDD-HHMMSS-NAME` for a single scenario; `--out DIR` or `ENB_E2E_OUT` moves the root): `e2e.log`
(each step, each match), `events.log` (every line of antprox.out, stubs.log, messages.log and d3d8shot.log with
its time, written as lines arrive with repeated identical `G_ASSERT` / `FAIL_IF` lines folded to counts), `result-NAME.json`, `stubs.log`, `antprox.out`, `d3d8shot.log`, the shots.

**`ENB_NET_PROFILE` by client kind (contract section 3, C-NET-9; `userroots.net_profile`):** e2e sets
`ENB_NET_PROFILE=test` for a client kind listed in `clientrun.NET_PROFILE_KINDS`, decided before launch by the same
window tag as the roots, never for retail or client-exact. The table is `('next-transitional', 'next-transitional-x64')` (contract 1.7:
EnB-Next's transitional client under every `--testserver` run; `next-portable` is not listed), so e2e sets it for that
kind and no other. A value already in the environment is the caller's and is left alone, whatever it is. The effective
value (the value, or null) is recorded in each `result-NAME.json` (`net_profile`), in e2e's `--manifest` (`net_profile`,
and per scenario) and in a stored run's `manifest.json` (`net_profile`; a run stored before the field has none and
loads and compares as before). The read-only run reads the run's value (below).

**The per-user roots (contract 1.4 C-PRC-8, section 3, appendix C 1; T1; `userroots.py`):** for a client kind that
honours them, `clientrun.USER_ROOT_KINDS` (today `next-transitional` and `next-transitional-x64`; decided before launch by the window tag the run
gives the client, `--tag` included, never from `contract.json`), the session sets `ENB_USER_ROOT` and `ENB_TEMP_ROOT`
to empty folders outside the instance and `ENB_CREATOR_DIR` to the run's `creator` folder, the one
`D3D8SHOT_CREATOR_DIR` names (per launch). Their lifetime is the instance's: a launch that restores the instance (the
default, `--separate` included) gets fresh `RUN\user` and `RUN\temp`; under `--no-restore` the launch takes the roots
the instance's last launch used (named in the instance's `.user_roots.json`, beside its `release` folder: harness
state kept out of the pristine snapshot, removed by a restoring `prepare` and by `clientrun.py clean` with the
instance), fresh when there are none or it does not name two absolute folders. The roots are absolute paths (the
client's working directory is the instance's). e2e.log has one `user
roots` line with the three values. Retail, client-exact and every kind not listed get none, and an `ENB_USER_ROOT`,
`ENB_TEMP_ROOT` or `ENB_CREATOR_DIR` in e2e's own environment is not passed to them (named in e2e.log, never its
value); for a listed kind e2e's values replace it. e2e still passes the rest of its environment to the client as
before, and writes no value into its logs but those it sets. `ENB_E2E_USER_ROOT=PATH` (test only) gives the client
PATH as its user root, as given (a path under an existing file checks the setup-failure report below).

**A client's early exit:** when e2e starts the client (`--testserver`) and it is not retail or client-exact, the
client's stderr goes to `RUN\client-stderr.txt` and its stdin and stdout to NUL (`tools/testserver/run.py`
`launch_client`; given stderr alone, CPython would hand the client e2e's own stdin and stdout, detrun's pipe among
them). Retail and client-exact keep their launch as it was: no handle given, so none inherited, and no
`client-stderr.txt`. Under antprox the client inherits antprox's handles, so its stderr is in `antprox.out` among
antprox's own lines. A client that ends before the session expects fails the scenario at the next liveness check
(every wait polls it: no hang, no timeout) with `the client exited (exit code N[: meaning]); its stderr: ...` — 73
is `user folder setup failed` (EnB-Next U3a, whose line is `enb: user folder setup failed: <folder>: <os error
code> <text>`; under antprox the report quotes `antprox.out`'s `enb: ` lines), 78 is `server URL refused (C-NET-9
(b))` (its line is `enb: server url refused: <reason>`; both in `userroots.EXIT_MEANING`) — and an `EARLY EXIT:` line in e2e.log
with up to 64 KiB of the stderr (the rest stays in the file). The exit code comes from the client's process object
(the test server's launch) or from a handle e2e opens once antprox has started it; a client seen ending gets up to
5 s for its code to be readable. Under antprox a client that ends before antprox's process scan first sees it
(every 0.5 s) is reported as `no client process under antprox`, without its code.

**The read-only install run (T4; `readonly.py`; EnB-Next's phase-2 user-files design, section 8 "The read-only
test" and section 11 item 1; contract 1.4 C-PRC-8, appendix C 1; test plan G2a):** `e2e.py --read-only` (and
`detrun.py --read-only`, which passes it to every run) runs a client that honours the per-user roots
(`clientrun.USER_ROOT_KINDS`: next-transitional, next-transitional-x64) with the instance's exe and data folders denied to writers. Refused
for retail and client-exact (they write in place by design, C-PRC-8), for any other kind, without an instance, with
`--ea`, and without `--testserver` named (under `--live` antprox starts the client and rewrites `ini\auth.ini` at that
start: there is no point between its last write and the launch; e2e's default `replay` server does not apply to
`--read-only`, which keeps asking for the server by name, `detrun.py` always names it).

- **What is denied.** The instance's `release\` and `Data\`, and its data copy `CLIENT_DATA_ROOT\rodata\NAME\Data`, a
  copy of `CLIENT_DATA_ROOT\Data` synced and **verified by content** before each session (`readonly.sync_copy`: every
  file of the copy hashed and compared with the shared file's SHA-256, the shared hashes cached by size and time in
  `rodata\shared-hashes.json`; a differing file is copied again and checked; anything else in the copy, a link, a
  folder where a file belongs or the other way, is removed without being followed; the manifest's digest in e2e.log).
  `Inst(data_root=...)` points the instance's junctions at the copy for the session, and `clientrun.repoint_data`
  points them back at the shared data after the lift (in `Session.close`, and on every way out of e2e's main), so a
  `--keep` instance is a normal one again.
- **The shared `CLIENT_DATA_ROOT\Data` is never denied.** icacls does not propagate an ACE through a junction, and a
  write through one is checked against the target's ACL, so the target must be a folder of the run's own (proved in
  `test_readonly.py`); but icacls given a junction as its root writes onto the target. So `apply`, whoever calls it,
  always forbids `shared_data()`, compares canonical paths (`os.path.realpath`: junctions, symbolic links, chains,
  relative links, `subst`, 8.3 names, `\\?\` and `\\.\` resolved; case folded), refuses a root given as a UNC or
  device path (`\\localhost\C$\...`, `\\?\UNC\...`, `\\.\...`) or that is itself a link, and refuses any link
  below a root that does not resolve inside one of the roots. Fixture tests refuse each of those.
- **The deny.** One ACE for the user's SID, `(OI)(CI)(WD,AD,WEA,WA,DE,DC)` (SDDL `DCLCRPDTCRSD`): write, append, add
  file or folder, write attributes and EAs, delete, delete child (rename and time changes fail too). Not
  `FILE_GENERIC_WRITE` (its `SYNCHRONIZE` would fail every open); `WRITE_DAC` stays, so the user can always lift it.
  No elevation, no change of owner. Before it, every entry below a root must carry only inherited ACEs and no protected
  DACL (an explicit allow would beat the inherited deny); after it, every entry must hold the deny (`icacls /save`,
  read back), or it is lifted and the run stops.
- **authlogin.log** (C-PRC-8's one known third-party write: retail's `authlogin.dll`, which the transitional client
  loads, writes `release\authlogin.log`), **only for an instance whose `release\` holds `authlogin.dll`**
  (`readonly.holds_authlogin`; for any other, the file is an instance write like any other, a diff and a leak): created empty before the deny with an explicit allow ACE of
  `(WD,AD,WEA,WA)` only (no delete: authlogin.dll writes the file in place; the real runs show it written). It must be a
  regular file, not a link, inside a denied folder. Explicit ACEs come before inherited ones, so that file alone stays
  writable; no new file can be created beside it, and it cannot be deleted or renamed. The allow is removed with the
  deny; the file is the harness's, out of the pristine snapshot, deleted by the next restoring prepare.
  `readonly.json` records what it held after the run.
- **Order.** The harness's own writes all come first: prepare (restore, the exe and map copies, the exe DLL overlay),
  the proxy, the Mss32.dll swap, `tutorial: fresh`, the creator avatar, and the test server's mutex rename of the exe
  copy (`testserver/run.py start` calls `inst.before_launch` after it, just before the launch). Then the install's
  snapshot, the host state and the deny. `Session.close` lifts as soon as the client is dead (after the snapshot of the
  install), before the proxy is removed, Mss32.dll put back and the outfiles record taken.
- **Lifted on every path.** The journal `CLIENT_DATA_ROOT\rodata\journal\NAME.json` (the roots, the allowed file,
  the SID, the PID; flushed to disk; its fields validated when read) is written before any ACE. `lift` removes every
  ACE first, then checks every root (no deny for the SID at or below it) and the allowed file (no explicit allow
  left); the journal goes only then. e2e's `main` refuses retail, client-exact, other kinds and a run without
  `--testserver` before anything else, then runs the sessions in `readonly.guard` (lifts a leftover on the way in, and
  on every way out: an error, Ctrl-C, Ctrl-Break). `Inst.prepare` (not for `--ea`) lifts the instance's leftover before
  it writes. `clientrun.py clean` lifts before it removes an instance and its data copy (`--all` and `--instance` also
  sweep copies left without an instance; the copies' size counts in the freed total). **A journal whose owner PID
  still runs is never lifted unless forced:** `prepare` refuses, `clean` keeps the instance as busy, `lift` skips it
  without `--force`. **A lost or malformed journal:** `lift --instance NAME`, `prepare` and `clean` scan the instance's
  canonical folders (the copy, `release\`, `Data\`, `authlogin.log`) for this user's deny with our rights and allow
  ACEs and remove them, the shared-data refusal kept. By hand: `python tools/harness/readonly.py lift [--instance
  NAME] [--force]` (`status` shows the journals and their ACEs).
- **The checks** (`RUN\readonly.json`, an e2e.log and console line `read-only: PASS` or `FAIL: ...`; a FAIL makes e2e's
  exit code 1). Never a PASS over nothing: an empty snapshot, a missing or empty `events.log`, no d3d8shot log or no
  `CreateFile` probe line, or no `client-stderr.txt` is listed under `not_checked` and fails the run (`event_count`
  and `probe_count` recorded):
  - the install's snapshot (size, write time and SHA-256 of every file and folder under `release\`, `Data\` through
    its junctions, and the run's `ENB_CREATOR_DIR`) the same before and after, `release\authlogin.log` apart when
    the instance holds `authlogin.dll`;
  - no instance-leak FINDING or removal in the outfiles record (C4);
  - no `write: ... = failed` event;
  - no probe line (`CreateFileA/W`) of a write access or a creating disposition whose path lies in the denied folders,
    `ENB_CREATOR_DIR` or the shared data: compared lexically (a path through the instance's `Data` junctions counts
    wherever they lead) and canonically (where the open landed). `Session.close` runs these checks before it points
    the junctions back at the shared data;
  - no access-denied line (`Access is denied`, `access denied`, `Permission denied`, error 5) in the client's stderr or
    the DLL's `logs\enb_vfs*.log`;
  - for a client under the test profile (`ENB_NET_PROFILE=test` in the run's environment, C-NET-9 (a), C-PRC-11): neither
    `network.ini` nor `auth.ini` is opened (no `served from memory` line in `detnet.log`, no probe or event line naming
    either, nor any other `detnet.log` line that names one: the `no free slot; the real file is read` line included), and
    the file fails the run when it is. A `detnet.log` that is missing, empty or unreadable, lacks `detnet: hooks installed`
    or says the program lacks the file imports is `not_checked` ("no evidence"), which fails: an absence is no
    evidence. Every other run keeps the check below exactly;
  - `detnet.log` shows `network.ini` served from memory (C-PRC-11; read at every start), and `auth.ini` served from
    memory whenever the client opened it: when no probe or event line names `auth.ini` (an idle login page reads
    none) it is recorded as not read, never as served; opened and not served fails;
  - the host (design section 8): `Documents\My Games\Earth & Beyond` and `%LOCALAPPDATA%\Earth & Beyond` absent
    after the run (the known folders through `SHGetKnownFolderPath`, never the environment), and
    `%LOCALAPPDATA%\VirtualStore` unchanged (every entry's size and time). No host path is written.
- **Scope.** `ENB_CREATOR_DIR` (in the run folder) is snapshotted and covered by the write-probe check, not ACL-denied:
  the run folder lies outside the instance's canonical paths, from which a lost journal is recovered. The design's
  "three default-set captures" are run by the caller (`detrun.py --read-only`, `--ours 3`); one session is checked at a
  time.

**The output files (test plan C4, G2a, advisory; contract 1.4 C-PRC-8, section 9.1 "Writable roots"; T2;
`outfiles.py`):** at a session's end (`Session.close`, after the client is gone and the audio proxy is lifted) e2e
records what the client wrote: `RUN\outfiles.json` (no host path in it; whether the run was `--det`), a copy of every
file it lists under `RUN\outfiles\<root>\` (so a later `--no-restore` run writing on in the same user root changes
nothing recorded; a compare checks each copy's SHA-256), and an `outfiles (C4):` line in e2e.log naming any FINDING
and unexpected removal. For a client given the per-user roots, every file under `ENB_USER_ROOT` (and `ENB_TEMP_ROOT`,
apart), each given retail's logical location by the location rules of EnB-Next's phase-2 user-files design, section
2, as its `src/vfs/user_layout.cpp` classifies them (`settings\login.ini` is `data:client\output\login.ini`,
`settings\Chat Logs\chat.log` `exe:chat.log`, `logs\enb_client.log` `exe:enb_client.log`, ...); for every client, the
instance's own files (`release\`, `Data\client\ini`, `Data\client\output`; the other `Data` folders are junctions
to the shared data and are not read) against its pristine snapshot, so only what the run wrote, changed or removed
counts. Excluded and listed: `release\authlogin.log` (C-PRC-8's third-party write; only when the instance's `release\` holds
`authlogin.dll`, else it is listed and a FINDING like any instance write), `settings\enb.lock` under
`ENB_USER_ROOT` only (C-PRC-5, the client's own lock file; an `enb.lock` anywhere else is a FINDING), the harness's own files
(`client.exe`, `client.map`, `d3d8.dll`, `stubs.log`, `d3d8shot.log`, `stderr.txt`, `Mss32.dll`, `mss32r.dll`, the exe
DLL overlay its `.exe_dlls.json` names), `Data\client\ini\auth.ini` (antprox rewrites it), `.user_roots.json` and
`.exe_dlls.json` in the instance's base, and `*.enbtmp`. FINDING, failing wherever it appears and whatever its bytes
compare as: a per-user file no rule puts there, a rule-11 file, `logs\enb_vfs.log`, `logs\vfs_shadow.log`, any file
left in `ENB_TEMP_ROOT`, a file in the instance's base outside `release\` and `Data\`, and, for a client given the
per-user roots, every instance file it wrote or changed that is not excluded (C-PRC-8). REMOVED, failing: a pristine
instance file a run removed, unless the harness did (`tutorial: fresh`). `outfiles.py compare A B` compares two runs:
of one client (`--within`, the default when both have the same layout) every root's tree by relative path, the first
differing line of a text file given; of two clients (`--between`, the default otherwise) by the leaf name of retail's
logical location (test plan G2a). Timestamps are compared exactly (under `--det` the virtual clock fixes them:
C-CLK-5, C-CLK-6); `--normalise-timestamps`, refused (and said) unless both runs are known to be without `--det`,
replaces only `enb_client.log`'s `TAG: MM/DD/YY HH:MM:SS:` line prefix and `chat.log`'s `Log Started at: <asctime>` and
`(TYPE):HH:MM:SS` (`SAME*`). Between clients, `exe:chat.log` that the instance held and the run appended to is
compared, against a fresh one (never a rewritten one), on what the run appended (`KNOWN`; no other file); a per-user file with no retail
counterpart read (`hidden_avatars.ini`, an `enb_client.<N>.log` rotation, a rule-7 `.th6` or a `.pld` outside
`client\output`, a rule-9 debug connection log) is `KNOWN`. Exit 0 SAME, 1 DIFF (a difference, a FINDING, a REMOVED, a
file on one side only without an attribution), 2 NOT COMPARABLE (a run unreadable, its copies not the bytes recorded,
or its instance not read) or NOTHING COMPARED (no two files' bytes compared: one-sided `KNOWN` rows alone). It is not part of `verify --exact` or `compare-runs`: the stored
baselines hold no output files.

**The G3 scenarios (2026-12-20; test-plan AUTH-01, AUTH-04, WB-01, WB-02; gate G3).** Named only (`e2e.NAMED_ONLY`:
`ts_auth_*`, `ts_lkey_*`, `ts_panels_*` are in neither the default set nor a det capture's), each against a server scenario of its
own, for EnB-Next's transitional client under its test profile (`ENB_NET_PROFILE=test`, set by the harness for its kind). The
coordinator runs and calibrates them; none has run yet, so every wait pattern and text below is the design's, not a
recording. `NAME` is the instance. `clientrun.NET_PROFILE_KINDS` lists `next-transitional` and `next-transitional-x64`, so e2e sets `ENB_NET_PROFILE=test` for
it (a value already in e2e's environment is left alone); the run's manifest records the effective value (`net_profile`).

| Scenario | Server scenario (`tools/testserver/scenarios/`) | What it asserts | Run, and judge |
|---|---|---|---|
| `ts_auth_refuse`, `ts_auth_hang`, `ts_auth_http500`, `ts_auth_no_valid`, `ts_auth_redirect302`, `ts_auth_valid_false`, `ts_auth_valid_false_code`, `ts_auth_valid_false_reason` | `auth_<fault>` | the sign-in request reaches the server (not `refuse`); the proxy logs the box with the text of EnB-Next's phase-3-design section 3.3 (INV-300 for `refuse` and `hang`, INV-301 for `http500`, `no_valid`, `redirect302`, "The account name or password was not accepted." for `valid_false` and `valid_false_reason`, the server's `Message` "Account suspended" for `valid_false_code`); no crash; a second login click makes a second sign-in (the login screen is back), and for the five faults that are not `Valid=FALSE` a second box | `e2e.py --testserver auth_<fault> --instance NAME run ts_auth_<fault>`; `hang` takes 30 s a try unless `ENB_NET_TIMEOUT_MS=3000` is in e2e's environment. The run sends no `GLOBAL_CONNECT`: `verify --exact --split-at GLOBAL_CONNECT` is NOT COMPARABLE for it (contract O-NET-1), the scenario is the judge |
| `ts_lkey_soft` | `lkey_soft` | a sector change group (`/play 1`, `/stop`) in the first minutes and another at 88.5 min send nothing; at 91 virtual minutes another sends the soft touch; nothing follows by 117 min (the success reset both deadlines: unreset, the hard one fires at 115) | `D3D8SHOT_CLOCK=virtual-fast e2e.py --det --testserver lkey_soft --instance NAME run ts_lkey_soft`, then `touchcheck.py RUN --case soft` |
| `ts_lkey_hard` | `lkey_hard` | no sector change after the early one: the touch goes out by itself at 115 min | the same with `lkey_hard`, `--case hard` |
| `ts_lkey_retry` | `lkey_retry` (`FailFirst=1`) | the 91 min touch is answered Failed; the group at 104.5 min (13 to 15 min after it: touchcheck requires the gap) sends nothing; the one at 107 min sends the retry (Success) | the same with `lkey_retry`, `--case retry` |
| `ts_lkey_hard_retry` | `lkey_hard_retry` (`FailFirst=1`) | the 115 min touch is Failed; the group at 118 min sends nothing; the retry follows by itself at 130 min | the same with `lkey_hard_retry`, `--case hard_retry` |
| `ts_panels_rnw`, `_support`, `_bug`, `_help`, `_credits` | `panels_mixed` | the panel's window opens from its trigger and closes with its close box; RNW asks the test server for `GET /panel/rnw` (on its panel listener, `panel#N`, 127.0.0.1: see below), the others ask for no page; shots `panels_NAME_open` / `_closed` (what the view says and where it sits are `panelrect.py`'s, below) | one session: `e2e.py --det --testserver panels_mixed --instance NAME run ts_panels_rnw ts_panels_support ts_panels_bug ts_panels_help ts_panels_credits`; retail's rectangles and shots: the same with `--retail --panels` (its `panels.jsonl`); then `panelrect.py check`, `content` (both default to requiring the five) and `relate` |

The renewal's clock: the test server's clock is the client's virtual clock under `--det` (`--pace gate`), and the server
scenario's `[Clock] Marks=` makes it log `clock mark MS` at each figure, so the scenarios wait on virtual time by events and a
real second is not a unit (`docs/test-server.md` section 4). The client counts the deadlines from its settings store's creation at
start-up, so each fires a few virtual seconds after its figure. Every case brackets its figure (a group just before it that must send nothing, one just after that must send the touch), and the groups must END before the figure they stay under (about a minute of virtual time each: `/play 1` to `/stop`). `touchcheck.py`'s windows are frame-exact in principle and **provisional** until the first run: `--sector-slack-ms 30000` (a touch riding a sector change: the scenario queues its input 60 frames after the mark, then `alive 1`, a few keys and the hand-off, about 5 s), `--start-ms 20000` (a deadline counts from the settings store's creation at start-up) and `--poll-ms 1000` (a touch due by the clock goes out at the next poll, a frame); the first calibration run replaces them with what it shows.
**The soft figures are bracketed only to about ±1–2 min today** (groups at 88.5 and 91 min for the 90 min deadline; 104.5 and 107 min
around the retry's 15 min, about 13.5 min after the failure): a group is about a minute long and must end before its figure.
`touchcheck.py` reads the marks from the log, prints "soft figures bracketed to -a/+b min, provisional until calibrated" (and "soft
retry ...") on its verdict line, and `--max-bracket-min` (3) refuses a looser one. After the calibration run the groups move to about
30 s either side: 89.5 and 90.5 min, and t1 + 14.5 and t1 + 15.5 min (about 105.6 and 106.6 min); that is an edit of the server
scenario's `[Clock] Marks=` and of the scenario's `wait-event ... 'clock mark MS'` lines, not of code. Idling costs real time: plain `virtual` paces to the wall clock
(90 to 132 minutes), `virtual-fast` does not (about 2.5 virtual minutes a real one on a movie-idle run, `docs/determinism-census.md`
"One-shot workers"; the lkey check was never reached by a scenario before these), and `--det` leaves a `D3D8SHOT_CLOCK` already in
the environment alone (`detswitches.turn_on`). A client that polls the renewal only in the game task does so inside the world,
which is where these scenarios idle (`replay`'s empty Jupiter, no turning planet).

The panels: a client with a route (`panels_mixed`'s RNW) shows a page the test server serves at `/panel/NAME`, so the request
is an event of the same server log the other scenarios wait on, and no port has to be told to the server (`@PANELHOST@`).
The route points at 127.0.0.1 and a port the OS picks, not at the server's own random 127.x.y.z (`@SERVER@`): EnB-Next's panels
are WebView2 views, and WebView2's sandboxed network service reaches loopback only at 127.0.0.1 (any other 127/8 address
is `ERR_CONNECTION_RESET` or `_REFUSED`), so the server opens a second listener there, for the panel pages only (every
other request is a 404; `docs/test-server.md` section 4). The log line stays `received GET /panel/rnw`, on a `panel#N`
connection instead of `auth#N`. Retail
has no use for that route (its URLs are compiled in); `--panels` is how retail's panel calls reach `panels.jsonl`. The
transitional client logs no rectangle (no browser engine call), so WB-02 is the pixels: `panelrect.py check --retail RUN --size
1280x1024 RNW=OPEN.png,CLOSED.png ...` takes retail's rectangle from `panels.jsonl` and requires, for every panel of `--require` (the five), retail's own pair of shots
(`--retail-shots`; without them or without a panel the verdict is NOT COMPARABLE, never a pass), that at least `--min-coverage`
(0.9) of the rectangle differs between our open and closed shots, and judges the window's own **frame region**, the ring
around the rectangle as wide on each side as the frame is there (`--frame-band`, or by default measured per side from retail: the
columns and rows beside that side that retail changed over at least half of it, in an unbroken run, the widest over retail's panels
with that rectangle; the title bar is far taller than the other sides). Each client's open shot is compared with its OWN closed shot,
and the two are at other frames, so the scene behind and below the window (a planet, the animated ship, the HUD) differs in both:
what changed beyond the frame region is **scene**, excluded from both sides and counted on the `frame region` line (a count, not a
judgment). The frame itself animates a little where it is translucent: **unstable** pixels, those of the ring that differ between
retail's open shot of this panel and its open shot of any other panel with the same rectangle (another frame of the same window;
`--unstable-threshold`, default any difference), are dropped from retail's frame mask and from the ring comparison, and counted. So
`--retail-shots` must give every retail panel of the run, not only the ones of `--ours`; without a second shot of the window, with
a frame 0 px wide on a side, an empty mask, or more than `--max-unstable` (0.2) of retail's frame pixels unstable, the verdict is
NOT COMPARABLE with the share printed (never a pass on '0 of 0'). In the region what ours changed must match what retail changed
(stable pixels), each pixel within `--tolerance` (4) of one of the other's in both directions (a shifted or missing frame fails);
retail's stable frame pixels must be the same in our open shot (`frame`: at most `--frame-differ` (0.0) of them may differ by more
than `--threshold`: a view drawn over the frame fails); the window must not be bigger than retail's (`window size`: the same
per-side rule applied to ours' changes may reach at most the tolerance beyond retail's width: a window or panel drawn bigger, its
extra part in what would be scene, changes a whole side's length, a planet or the HUD beside it does not); and the box of ours'
changes inside the rectangle plus its unmatched ones in the region has each of its four edges within the tolerance of retail's
rectangle. Coverage and edges assume the window leaves its browser box open to the scene behind it (the first run shows whether it
does). All of these figures are **provisional** until calibrated. The frame mask is what retail's open shot changed against its closed one: where the closed shot looks like the frame (the title bar of SUPPORT and BUG against the Help window behind it) those pixels are not in that panel's mask. `--require` defaults to the G3 set (RNW, SUPPORT, BUG, HELP, CREDITS);
an explicit subset prints `NOT G3: subset` on the verdict line. `panelrect.py content` is WB-01's "what it says": no log or state field the harness reads
carries the panel's text (the client writes its ServerInfo "ignored" lines to the debugger only), so BUG, HELP
and SUPPORT ("This page is not available on this server."; SUPPORT's non-loopback route is dropped by EnB-Next's client while it
reads ServerInfo (account layer, debugger-only log), so the panel's own route_blocked view is never reached in the game and the
view is the ordinary no-route one), CREDITS (the local credits view) and RNW (the test server's fixed page at `/panel/rnw`) are compared with **stored reference crops** of retail's whole
rectangle, so the reason line is in them and not only the headline: `REFDIR/not_available_WxH.png` (BUG, HELP, SUPPORT), `credits_WxH.png` and `rnw_page_WxH.png`, made by `panelrect.py crop` from a shot the owner has accepted, after checking in the full shot that the
view sits where retail's does (a crop cannot show that); without them the verdict is NOT COMPARABLE (none are stored yet). SUPPORT's refusal is: refused at ServerInfo,
shown as no route; not separately evidenced (beyond that view and the server's log having no request for it; a log line a run
keeps, `ENB_DIAG_LOG`, is EnB-Next's to add, contract 1.8 backlog); `relate --rect NAME --same A=SHOT,B=SHOT` / `--differ ...` compare the panel pixels of two
shots (no route against no route equal, SUPPORT included; against the credits view different). **Not covered:** PIT (its trigger is a starbase
web terminal no scenario has a gadget for), panel passes (SSO), and a resolution other than the run's (`e2e.py` has no resolution
selector until RD-04: one pair of runs per resolution). Unit tests: `python -m unittest tools/test_g3_scenarios.py`.

**Scenarios** are `tools/harness/e2e/NAME.scn`, in the order world_entry, starmap, options, pda_pages, cargo, chat,
then the rest by name (2026-11-14: the chat panel's windows chat_windows, group_windows, help_windows, petition,
option_pages, options_combo, option_control, quit_menu; group_looking; hot_keys; pda_faction; the pop-up browser's
items browser_credits, browser_selfhelp, browser_manual, browser_petition_faq / _bug / _billing). e2e.py's `LAST`
names scenarios that must run after everything else (none today). The browser items load live pages (the URLs are client.exe's
strings in the settings store's table, settings_store.cpp 0x7C97B0); a scenario asserts the window
(fc_jweb01.ini), never the page, so a dead URL passes too. `_wip_NAME.scn` crashes the client today (its header
names the fault) and runs only when named (`_wip_play2`, below). The recorded session has two scenarios in the default set: play1 (`/play 1` on
Broadcast, the loading screen, the recording's starbase and sector 4505, `/stop`, the hand-off home) and
play1_windows (inside sector 4505: the PDA's Skills and Faction tabs, a skill's information window, missions,
equipment, cargo, the item details of a right-click and, on the group member the recording names, the symbol chat
menu, 2026-12-14). Data windows belong inside a playback: the home sector has no skills, missions or
items to show. play6 (`/play 6`, 2026-12-14: Zanor's Net-7 capture of 2026-10-19, sector 4520 for 52.9 s and
4510 for 32.2 s, a shot at a fixed point of each, about 120 s with the login) plays a short recording to its end
and is in the default set too: its last session ends in the recording's own SERVER_HANDOFF, so antreplay logs
'the recording's last sector session handed off; the next login gets Jupiter: end of the recording' and sends
no hand-off of its own (the home login's line, 'Karen's entry into Jupiter', is the one both endings log). The
default set (and the per-landing smoke set) is these 26 scenarios. Three more, named-only
(the `_` prefix: not in the default set), play a recording to its end, no `/stop` (2026-11-14): `_play8`
(`/play 8`, two sector sessions, about 380 s), `_play9` (`/play 9`, three, about 340 s) and `_play10` (`/play 10`,
six, about 260 s); `_play7` (about 6400 s, mostly idle) was retired on 2026-12-14 (D324: replays are the smoke check
and EA's content, anything a server must answer is tested live); each waits on every session's playback line, then antreplay's 'end of the recording; back to' and the
home connection's START_ACK, and passes when the client is back in the home sector and alive. A session that
starts docked logs no 'Render: Frame Rate' on either client: its entry waits on ui_starbase.cpp's 'Changing room
from -1' instead. The EA recordings (2026-12-14; reconstructed: real messages, a synthesised 20 ms
pace) are named-only too: `_play5` (`/play 5`, Ace, three sessions, starbase 10601 / sector 1060 / starbase
10601, to its end, about 350 s), `_play3` (`/play 3`, five of its fourteen sessions, `/stop` 21 s into the fifth's
starbase 45151, about 350 s) and `_play4` (`/play 4`, seven of ten, `/stop` 300 s into the seventh, sector
1060, about 510 s): `_play3`'s session 7 crashes retail and ours alike (HLodClass::Add_Sub_Object_To_Bone
0x98E4DE under StarbaseViewClass::Init) and `_play4`'s session 8 faults retail (LoungeNPCPacketClass's
constructor 0x897CE1), so both stop before; `_wip_play2` (`/play 2`, Heidl) crashes both clients as its first
session's starbase loads (StarbaseInterface::One_Time 0x634140: the starbase has no avatar with the client's
AvatarID, Karen's from the home login: a replay-server matter). Sessions shorter than the client's load (6-25 s
after the LOGIN) get no shot. Run them by name, `e2e.py run _play8 _play9 _play10 [--retail --instance X]`
(and `_play3 _play4 _play5`), at a handoff and after landings in starbase or packet code. Two runs at once (retail and ours, other instances) may
start in the same second: the second's folder is `YYYYMMDD-HHMMSS-NAME-2`.

**No timed waits where an event exists:** steps advance on events (the replay server's `VERSION_RESPONSE`,
`GLOBAL_AVATAR_LIST`, `GLOBAL_TICKET_REQUEST`, `START_ACK`). Where the client logs nothing at "ready", two steps
stand in for the old `alive N` waits: `wait-quiet proxy S` (the screen's loading is over when its file opens stop:
the login screen, character select's avatars, the world, a window's model; and, since 2026-12-14, the proxy's
draws-stable event after the step's input, below) and `click ... until EVENT` (the click
is repeated until its effect shows: the movie's 3000 ms guard, character select's opening, during which the slot
and Enter are ignored, hence `redo 1`). `wait-since SOURCE PATTERN S` (2026-11-25) waits until S seconds after the
newest line matching PATTERN in the scenario (a wait-event's match counts, even after the line left the event
window): antreplay plays a sector session at the recorded pace from the client's LOGIN however long the client takes
to load (6-25 s after it on retail and ours), so a shot S seconds after the playback line is at one point of the
recording, where `wait-quiet` plus `alive 20` landed in its flight or its rest by load time; the step fails when it
starts more than 1 s past its point. `alive S` remains as an assertion (the client runs, no `expect-no` line
appears), not as a wait. Gadget names come from `e2e/gadgets.txt` (NAME X Y [@KEY] at 1280x1024, each with the
replay or the tooltip in a shot that found it).

**The UI layout query (test-plan C7, 2026-12-14; `uilookup.py`, d3d8shot_ui.c):** the proxy walks the gadgets the
client's input goes to, in the client's process: `KernelClass::Instance` (0xBDADBC; our build's and the exact image's
from the `.map` beside the exe, e2e's instance copy; the retail install's from symbols.json) -> the focused task
(+0x04) -> LoginTaskClass +0x10's view +0x2C, or ClientTaskClass +0x78's SpaceClientClass +0x1278: the
GadgetListManager, its GroupLists walked as GadgetListIteratorClass does. For each gadget it gives its table, window
(+0x08), its model's W3D name (As_RObjGadget, RObj +0x30, Get_Name), its tooltip name (+0x24) and text (+0x14), and,
probed, the box of client pixels where it is the first gadget whose `Is_Over` answers (where a click lands on it:
Process_Input 0x65F780's order) with a point inside. A gadget's key is the client's own names:
`WINDOW/CONTAINER.MESH` ('PDAInterface/TSI14A.OPTIONS_BUT'), else `WINDOW/TOOLTIPNAME`
('ChatPanelInterface/UI_COMBO_BOX_Chat_0'), else the model's or the gadget's class name, '#N' on repeats.
A gadgets.txt entry with `@KEY` is looked up at its click: the table's point is kept while it lies in the gadget's
box (the scenarios' `expect-event ... at X, Y` lines name it), else the lookup's point is clicked and e2e.log says
`OUTSIDE`; a key the lookup cannot find, or a gadget under no point, falls back to the table's point. `click gadget
@KEY` names a gadget by its key alone. The check: a `gadgets [STEP]` step (e2e/_gadgets.scn: the login screen,
character select, the HUD, the options window) logs every gadget's key and box and each gadgets.txt entry against
them (`ok` / `MISMATCH`, or the key of the gadget at an unkeyed entry's point); `ENB_E2E_GADGETS=check` asks at
every gadget click which gadget a click at the entry's point goes to (`gadget-check NAME X,Y: @KEY`: the proxy's
`at:X,Y` probe, the first gadget in the manager's order whose `Is_Over` answers there), and `e2e.py gadgets RUN_DIR... [--exe PATH | --retail]` prints
it again from a run's `gadgets_*.txt`; `python tools/harness/gadgetkeys.py RUN_DIR... [--apply]` collects a run's gadget-check lines into the table's keys. `ENB_E2E_LOOKUP=0` turns the lookup off. On the real clock a click on a gadget that is still disabled waits about 5 s at most for it, then clicks all the same (e2e.log, the result's `gadget_waits` and the summary line say so; the verdict stays); with the frame schedule on (the default under `--det`) it never waits. Probing runs `Is_Over` inside
Present on the client's thread (about 80-140 ms for the HUD's 150 gadgets on an 8-pixel grid); the overrides that
keep hover state are asked once more at the virtual cursor afterwards. Reading is checked with VirtualQuery first,
so no first-chance exception reaches the crash log. `python tools/harness/uilookup.py show FILE` lists an answer. A 64-bit client is loaded
elsewhere each time: the answer's focused task gives the shift from its map (`load_shift`).

**The draws-stable event (2026-12-14):** a window that opens no file let `wait-quiet proxy S` pass on its minimum, S
seconds after the input, whether it was drawn or not. e2e runs the proxy with `D3D8SHOT_STABLE=30,300,1` (e2e.py
`STABLE`; `ENB_E2E_STABLE` overrides): each frame's 2D layer (the draws under a view without rotation moved back
along z: the windows and HUD at z -320, the cursor at -1; the identity view is the client's camera-relative effects,
not it) gives a signature, the sum of each draw's hash of its call, primitive type and count, vertex count and
stage-0 texture (a sum: alpha-sorted draws reorder as the scene moves). When no new signature has come for 30 frames
and 300 ms (one of the last 16 seen since the input is no change: the world's HUD flips between two every few
frames on retail) and no replayed input since, the proxy logs `frame N: draws stable F frames M ms (D draws, U flat,
sig S, K known)`, once per stable stretch; a replayed input (a pointer move too) starts the count again. `wait-quiet
proxy` then also waits for such a line after the step's input (after the proxy's newest input line for the pilot
steps, walk-to / face / hold / rdrag, which end on the camera's rest), and its line in e2e.log says what ended
it: `minimum`, `files` (S after the newest file open) or `drawn`, with the event's time. These lines are no file
opens: they leave the quiet alone. `ENB_E2E_STABLE_TRACE=1` writes every signature change to the run's
`stable.txt` (tick, frame, draws, 2D draws, the three signatures, `new`, `input`).

**Writing a scenario:** a `stand-in` step watches stubs.log only from its own line on: put it before the step that
hits the stand-in. A minimized client window stops taking the harness's posted input (the client does not come back
well from the tray): check for it before blaming the harness. Write each wait against a line a run has actually
logged (antreplay logs no START_ACK for a playback connection). Window behaviour the scenarios met: a window's
fa_*.ini opens again when it closes; chat-panel drop-down items act on mouse-down; chat-panel requests queue while a
window is open (an Esc during the options window opens the quit menu after it closes); the chat panel's browser items
do nothing while the settings store's +0x34 is set.

**Modifier keys, chords and held keys (test-plan C6, 2026-11-25):** `key KEYS` takes a VK as before (decimal or 0x
hex), a key's name (`enter`, `esc`, `tab`, `space`, `backspace`, the arrows, `home` ... `pgdn`, `f1`-`f24`,
`num0`-`num9`, control_keys.ini's punctuation) or a letter, and chords joined by `+`: `key shift+i`, `key ctrl+i`,
`key alt+f1` (each key down in order, up in reverse). `keydown KEYS` / `keyup KEYS` press or let go only, so a key
stays down across the steps between (`keydown shift`, `key i`, `keyup shift`); `hold KEY` takes the names too.
`clientrun.py`'s `--input` files take the same (`T key shift+i`, `T keydown shift`). They are posted as a keyboard
sends them (`clientrun.key_message`): the modifier's own key-down first, its scan code in lParam, Alt held without
Ctrl as WM_SYSKEYDOWN / WM_SYSKEYUP with lParam's context bit 29 (Alt's own key-up with it clear), a key-down of a
key already down as an auto-repeat (bit 30); a plain key's messages are exactly the old `key VK`'s. client.exe reads
the modifiers only through user32, no DirectInput or GetKeyboardState: its key handler 0x4307A0 (w32kbd.cpp, for
WM_KEYDOWN / WM_KEYUP / WM_SYSKEYDOWN / WM_SYSKEYUP) asks `GetKeyState(VK_SHIFT / VK_CONTROL / VK_MENU)` while
it handles the key, the key test 0x430CA0 `GetAsyncKeyState`, the mouse's 0x4314C0 `GetKeyState`, and ToAscii
(0x42EB80) gets a key state built from the event's flags. The proxy answers GetKeyState / GetAsyncKeyState from the
key messages it passed on (`In_Keys`; the left / right Shift, Ctrl and Alt too) and logs the modifiers down at
each key-down, `input: replayed key 0x49 +shift` (`+ctrl`, `+alt`, ` sys` for WM_SYSKEYDOWN, ` repeat`), and each
key-up, `input: replayed key-up 0x49`; a plain key's line is unchanged. A scenario must let go of every key it
holds (parse error otherwise; a failure between is let go at the scenario's end), and a lone Alt or Alt+Space is
refused (the window menu's keyboard mode, the system menu's modal loop: D69). The client drops an auto-repeat
key-down outside text entry (0x4307A0: lParam bit 30 without bit 31), so `hold`'s downs stay fresh downs without
bit 30, as before (a keyboard's held key would reach the client once). `sb_vault` (live) opens the Vault with
Shift+I (control_keys.ini `[Vault] PSW_1=$I`; plain I is `[Equipment]`) and closes it with the held form, then
toggles Ctrl+I (`[Toggle Ping]`) on and off. Unit tests: `python -m unittest tools/harness/test_keys.py`.

**Always the US layout (C-HST-3, 2027-01-01):** keys and `text` come from `clientrun.py`'s own US tables; Windows is
not asked, since it answers by the active layout (on a Spanish one `/` was Shift+7, and that Shift turned the client's
camera: a wrong picture with no fault in the client). The client turns keys into text by its own thread's layout, which
starts as the session's. When that is not the US one, the harness asks the client's window for it
(WM_INPUTLANGCHANGEREQUEST) before an input step and waits. Nothing is loaded or activated, and no other window is
asked, so the person's layout should stay. Not yet shown: a session on another layout, and a real client that started on
one (tried with a stand-in and, in a session on the US layout, with a window of our own). e2e.log has `keyboard layout:`
lines with the client's layout and that of the window in front, before and after. If the US layout is not loaded or not
taken, the run fails with `keyboard layout: ... No result`: run it again with the US layout active.

**The exe carries no test code (2026-11-14):** the stand-in build's input and multi-instance hooks are gone. The
d3d8shot proxy, copied beside the instance's exe for every run, gives the client its virtual cursor and keyboard
(`D3D8SHOT_INPUT=1`, d3d8shot.c `Hook_Input`: the exe's user32 imports), exactly as it does for the retail
client (the e2e runs), so one scenario can drive both. e2e posts with `0x5043` in wParam's high
word and sets `D3D8SHOT_INPUT_TAG=1`: the proxy strips the tag, logs each button / key-down as `input: replayed
...`, and drops untagged mouse and key messages (`input: NOT REPLAYED (dropped) ...`): a person's click or the
real cursor crossing the test window does not reach the client, and the result line counts the dropped ones.
(`clientrun.py replay`, which posted untagged, is gone with antprox's `/REPLAY`.) The window the input belongs to is known from
CreateDevice on (the device's top-level window, `input: window H (the device's, before any input)`, a set-up line
before the first frame; d3d8shot.c `In_Device`; a later device's window replaces it while no message has been
posted since, or once the window is destroyed), so before the first posted message the cursor is the window's client
(0, 0) and GetForegroundWindow / GetActiveWindow answer that window (C-INP-5, C-INP-7): until 2026-12-17 they were the
screen origin, which the client's ScreenToClient turned into minus the window's host position (past the right edge of
the host's monitors under `D3D8SHOT_DESKTOP=off`), and NULL. `D3D8SHOT_CURSORLOG=N` (diagnostic) writes the first N
GetCursorPos answers to `cursor.txt` in the run folder, in screen and client coordinates. Several instances at once: `Inst.prepare()`
gives the instance's COPY of the exe its own mutex name (the string `enb_mutex_lock` rewritten in the copy, same
length), and without virtual input the proxy's `D3D8SHOT_CURSOR=off` makes SetCursorPos / ClipCursor no-ops. The
one client build has no stand-in layer either (the stand-in build's read-only registry and its `CRASH:` line went with
it): a crash shows as the client's exit and its `_except.txt`, as on retail.

**The retail client as the expected result (D190, D248):** `e2e.py run [NAME...] --retail --instance NAME` drives a
COPY of the retail client (in the instance folder, never the install) through the same scenarios: the same proxy,
the same tagged input, its terms box's "I Agree" clicked for it. It writes no stubs.log, so steps on the `stubs`
source are ours only and are skipped there (e2e.log says so); a retail crash shows as 'the client exited'.
`e2e.py compare DIR_OURS DIR_RETAIL` (two run folders) prints per scenario whether the two clients SENT the same
packets (antprox.out's 'received NAME, N bytes' lines between the scenarios' marks; keep-alives, time requests
and DEBUG left out: they follow the wall clock) and the first differences. First use, 2026-11-14: world_entry,
options, cargo, chat, group_looking: retail 5 of 5 in 46 s, and all five SAME.

**The retail check (2026-11-19, E2):** `e2e.py retail [NAME...] [--exe PATH] [--instance BASE] [--retail-run
MANIFEST] [--detail] [--no-shots]` runs our build (instance BASE-ours, default `cmp-ours`) and the retail client
(BASE-retail) through the same scenarios at once, then compares them: one line per scenario, `SAME NAME: N packets,
shots K of K alike` or `DIFF NAME: what` (the verdicts when they differ, ours vs retail's; the packets' counts and
first difference; each differing shot with its cells and box), and a count line; exit 1 on any DIFF. `--detail`
adds the packet diff and each shot's path under a DIFF; `--retail-run` reuses a retail run's manifest (it varies
less than ours changes) instead of running retail again, but only one of the same scenario list: a scenario's
packets and shots depend on what ran before it in the session (play1 play1_windows alone against the 25-set's
retail run: a CLIENT_CHAT_REQUEST and five home cells differed that the paired run has equal). `_faction_rows`
(named only) hovers and clicks the Faction tab's first row: the probe that showed retail's rows are off too
(no tooltip, no selection), yet drawn. Both runs' logs and manifests are
`.work/e2e/retail-YYYYMMDD-HHMMSS-{ours,retail}.{log,json}`. `run --manifest FILE` writes any run's manifest (each scenario's
verdict and session folder: a run whose failure started a fresh session has several), and `compare` takes a
manifest, a folder, or folders joined by `,` on each side, shots included (`--no-shots`: packets and verdicts).
**Shots:** the same `shot` step's back buffer from both clients (D69), paired by name in scenario order (.bmp, or
.png after the session's close), cut into 16x16 cells, every 2nd pixel and row; a cell differs when its mean
|difference| per channel is over 16 of 255. `e2e/shot_mask.txt` (its header has the rules) leaves out regions
that follow the wall clock on either client (the home sector's turning planet, the pop-up browser's live page),
compares a playback's shots (play1, play1_windows, the `_play` sessions) by the frame's mean brightness only (ships
and effects move: retail differs from retail in up to 207 of 256 cells) and skips w_entered. Packets the replay
server logs in the same millisecond on two connections are put in name order (/stop's VERB_REQUEST and MASTER_JOIN
came in either order on both clients). Calibrated 2026-11-19 at c7a92fe7f: retail vs retail and ours vs ours 25 of
25 SAME; ours vs retail (two pairs, each ~5 minutes, 25 of 25 PASS on both) 22 of 25 SAME, the same three DIFF both
times: pda_faction (ours draws no panel behind the six faction rows) and play1 / play1_windows (sector 4505 about 10
of 255 darker on ours in every in-sector shot; the home sector equal).

**No registry write (D249):** the client calls BrowserEngine.dll's `DllRegisterServer` at every start (the DLL's own
COM keys, the server path being the registering copy's). Every harness run sets `D3D8SHOT_NOREGISTER=1`: the proxy
hands the client's `GetProcAddress(.., "DllRegisterServer")` a no-op (d3d8shot.log: `DllRegisterServer: not
called`), and the browser opens through the registration the install made.

**Stand-ins per scenario:** stubs.log lists a stand-in's first call only. At each scenario's first own step e2e
writes `mark NAME` through the proxy's trigger file; the proxy calls the exe's exported `Stub_Log_Mark`
(stubs/stub_log.cpp), which writes `MARK NAME` and clears every first-call flag, so the stand-ins a later
scenario hits are listed again for it. `gen` is every generated stand-in hit while the scenario ran, `gen_own`
those hit in its own steps that the session's login had not hit (the queue's score input, P-M2-6). A build
without the export still runs (`no stand-in marker` in e2e.log; later scenarios then list only new ones).

**Client file events (`D3D8Shot_Event`, 2026-12-17):** the proxy exports `void __cdecl D3D8Shot_Event(const char
*line)` by name, undecorated, so a client (EnB-Next's transitional build) can write its own semantic file events into
`d3d8shot.log` with the same tick, lock and frame stamps (`@F` / `@F/k` in the `D3D8SHOT_STAMPS` file) as the proxy's
lines: the line goes through the proxy's `Log()`. Only lines starting `load: ` or `write: ` are logged (the provisional
C-EVT-6 vocabulary); trailing CR/LF is stripped and one newline added (an inner CR or LF becomes a space); a line over
1024 characters is cut there and ends ` (truncated)`. NULL or any other line logs `D3D8Shot_Event: refused (REASON)`.
Any thread may call it; before the proxy's Init, or with no log open, it does nothing. The client looks it up once at
start-up, `GetProcAddress(GetModuleHandleA("d3d8.dll"), "D3D8Shot_Event")`, and logs nothing when it is absent
(retail's d3d8.dll, a proxy built before this export). `run_reference.py build` prints whether the export is there.

**Client state log (`D3D8Shot_State`, 2026-12-17; contract C-STA-1, C-STA-2, C-STA-4):** the proxy also exports
`void __cdecl D3D8Shot_State(const char *json)`, looked up the same way. The client calls it once a frame, after its
update and before its Present, with one JSON object of C-STA-1's fields other than `f` and `ms`. The proxy writes one
line of `state.jsonl` in the run folder (`D3D8SHOT_DIR`): `{"f":N,"ms":M,` then the client's text after its `{`
(`{"f":N,"ms":M}` for `{}`). N is the frame being drawn at the call (the stamps file's `@F`); M is the virtual ms the
clock step of frame point N - 1 left (detclock.c records it at the step, `Detclock_Step_Ms`), not the clock at the
call: a sleep in frame N does not change it. Frame 1 has 0; without the clock layer every M is 0.
- **Which frames:** `ENB_STATE_LOG=A-B` (inclusive, read once at Init; absent or malformed: no range),
  `D3D8SHOT_FRAMES`, and the queue's shot frames (`s F NAME`) read by frame point F - 1. The proxy decides at each
  frame point whether the next frame's call is written. Any other call reads two ints and returns: no lock, no
  allocation, nothing read of its text. A trigger shot's frame gets a line only inside the range.
- **What is refused:** NULL; more than 16384 characters of leading whitespace, or of text after it (neither is read
  further); text that does not start with `{` and end with `}` once trailing whitespace is dropped; a second call in
  a frame (the first line stands). Nothing else is checked. Inner CR and LF become spaces, so each frame is one line. A refusal is counted and noted in
  `state_diag.txt`, which is opened at the first refusal; it holds at most 200 notes and the counts at detach.
- **Live runs: the real-clock state log (TB3, 2026-12-19; harness-only, not a contract claim until contract 1.6;
  `docs/client-contract.md` does not state it).** With the clock layer off (`D3D8SHOT_CLOCK` unset, as in
  `e2e.py --live`), `ms` is the real ms since activation from `timeGetTime()`, the clock the client reads, taken at
  each frame point for the next frame (frame 1 is 0), by the export and the retail hook alike. With `ENB_STATE_LOG=A-B`
  the proxy also writes `state_clock.json` beside `state.jsonl` at activation:
  `{"timeGetTime":N,"wall":"YYYY-MM-DD HH:MM:SS.mmm"}`, both clocks at that moment (the wall clock local time, from
  `GetSystemTimePreciseAsFileTime`, else `GetSystemTimeAsFileTime`, both by `GetProcAddress`), so `state.jsonl`'s line
  format stays as C-STA-1 defines it. With the clock layer on nothing changes: no side file, `ms` from the virtual
  clock. `statelog.py check FILE --live` (no `--clock`) checks `ms` never goes back, frame 1 is 0 and that
  `state_clock.json` is there and well formed. `e2e.py --live` starts the client with the caller's environment, so
  `ENB_STATE_LOG=1-100000 python tools/harness/e2e.py --live ...` leaves both files in the run folder.
- **`ship.vel` is the proxy's** (2026-12-18), whatever the caller passed, so the program's lines and the retail state
  hook's share one arithmetic (`State_Vel`): a bounded scan finds `"ship"`, and a ship whose `pos` and `vel` are three
  hex floats each gets vel = (pos - the previous written line's pos) / (this line's `ms` - that line's `ms`) per
  axis. **Only written lines count:** a frame without a line is not seen, so a sparse capture (`D3D8SHOT_FRAMES`
  alone, or `ENB_STATE_LOG=A-B` with A > 1) gets 0 on its first ship line and, after a gap, the average over the
  gap; a sparse retail log written before this (#75: the hook then tracked every Present) differs from it on vel.
  The arithmetic is the correctly rounded binary32 one whatever the caller's x87 state: 53-bit precision, round to
  nearest even, every exception masked, the difference stored as a float and the quotient as a double, then rounded
  once to a float (at 24-bit precision the x87 rounded a quotient at the subnormal boundary twice: 013FFFFF / 3 gave
  00800000, not 007FFFFF), the caller's x87 state saved and restored around it; the `ms` difference is the integer
  one, converted once (exact below 2^24). vel is
  `00000000` on the first line; on the first line after a ship that is null, absent or malformed; when the `ms` stood
  (so always without the clock layer), went backwards or moved by 2^24 or more; when either position is not finite;
  when the result is not; and for a component whose exponent bits are 0, -0 or a subnormal (2026-12-18: a native
  client may flush it, FTZ / DAZ), so the bits are the same everywhere. A `ship` that is not exactly `null` or an object whose `pos`
  and `vel` are three hex floats (an array, `nope`, an object without them) keeps the vel it was passed, is noted
  and counted at detach, and the next ship starts afresh. Contract 1.3's C-STA-1 (its fields table) states this rule.
- **`audio` is the proxy's** (2026-12-18), whatever the caller passed: the value of the line's own `audio` member is
  replaced by the count of the game's audio items mss32log reported for that frame (`D3d8shot_Audio_Item`), as for
  the retail hook, which writes 0 there. A line without the member is written without it and noted. If no audio
  reporter is loaded at the first line written (mss32log, recognised by its `mss32r.dll` or a report), `no audio
  reporter` is noted; an item reported for a frame whose line is already written is noted when it is reported (the
first 100 one by one, from `D3d8shot_Audio_Item`, ShAudioLock released first), and their total is noted at detach
for every writer, the hook's lines and an export client's alike. Both make `statelog.py
  compare` NOT COMPARABLE (contract O-STA-5), and both, with the hook's fault notes, are written past the 200-note
  cap. e2e loads mss32log in every virtual-clock run in an instance, without its log unless `--audio`; in a run
  without `--audio` that also turns on its virtual audio positions and early window and dialog hooks, which such a
  run lacked before. Every stored run of `baselines-det` was captured with `--audio`, so none of them changes.
- **Ordering:** the frame point clears the decision under the state lock before it counts frame N and writes it to
  the frame map, and sets N + 1's decision and `ms` under the lock at its end. A call writes only under the lock,
  for the frame it was called in, with the `ms` read there. So a line of frame N is complete before N is published
  (C-HLD-8) and never carries N + 1's `ms`.
- **Never the event log:** nothing goes to `d3d8shot.log` or the stamps file, because `wait-quiet` counts every line
  there as activity (C-EVT-1).
- **The file:** opened at the first accepted call (LF line ends), held through one handle, flushed after each line,
  and closed under its lock at detach (the top-level README, "Defender and file churn": no reopen per write). A run
  whose client never calls the export and has no state hook writes no `state.jsonl`. Before Init and after detach the
  call does nothing.

**The retail state hook (`D3D8SHOT_STATEHOOK`, 2026-12-17; contract C-STA-3):** retail's client.exe and client-exact
write no state log, so the proxy reads their objects itself (`d3d8shot_state.c`) and calls `D3D8Shot_State` with the
same object EnB-Next's transitional client builds (`statelog_source.cpp`, field by field), at each Present's entry
before the frame point begins: `f`, `ms` and the frames written are the export's. It only reads (no game function is
called; a vtable slot's `As_Login_Task` answer is read from its code), every read under `__try` with the crash log
told to keep out of that read alone; a field it cannot read is written null and noted in `state_diag.txt` (once per
kind; the counts at detach), and an object whose class no vtable of the file names is the name `"?"` (null is "none",
contract C-STA-1). It reads nothing on a frame that gets no line. It writes the ship's `vel` as
`00000000` and the export puts its own there, as for every writer (above). EnB-Next's client divides by
`ClientClass::CurrentTime`, which agrees with the lines' `ms` on all 31871 ship lines of retail's default set. An audio item stamped with a frame after that frame's line was written is noted too. `audio` is written 0 and the export puts the proxy's count there (above): mss32log calls the proxy's
`D3d8shot_Audio_Item(f)` for each open, start, stop, end, pause, resume and close the exe's calls make, logged or not
(without `MSS32LOG_FILE` it writes nothing but still counts them). `rng` is not written (O-STA-3:
NOT COMPARED). The hook is on when `D3D8SHOT_STATEHOOK` names its file and the run asks for state frames
(`ENB_STATE_LOG`, `D3D8SHOT_FRAMES` or `D3D8SHOT_QUEUE`, as the client's own log); a program that calls the export
itself turns it off at its first call.
- **The file:** `python tools/harness/statehook.py derive [--exe EXE]` (`show` prints the checks): the statics
  (`KernelClass::Instance`, `TextGadgetClass::_ActiveUI`, `LeftStuckOn`) and every vtable's class, from
  client-exact's map (`build/programs/client-exact/client-exact.map` in the EnB tree). client-exact's `.text` and
  `.rdata` sit at retail's addresses but its `.data` / `.bss` do not yet (`_ActiveUI` 0xBE6678 there, 0xBE66C0 in
  retail), so each address is translated into the exe by a vote of the places client-exact's `.reloc` says hold it.
  Only references from code vote, and only for an address in the exe's section of the same kind; a vtable whose
  first slot is not code in the exe, or two vtables translated to one address, are left unnamed. Every member offset
  the hook reads is checked in the exe's own code first (`CHECKS`, each function's patterns in order and within the
  function), the task vtables' slots (`SLOTS`), and each static where a function of client-exact's references it
  (`STATIC_REFS`); any failure: no file, the hook off. Another build with a map beside it (EnB-Next's) gets none. `detswitches.apply` sets the variable under
  the virtual clock, the file cached in `.work/state-hook` by the exe's, the map's and the tool's SHA-256; one set
  in the environment wins (empty: off).

`python tools/harness/statelog.py check RUN\state.jsonl [--clock RUN\detclock_frames.txt] [--range A-B]
[--frames 1,2]` reads the file. It checks C-STA-1's keys (and no others), hex floats (8 hex digits, C-DRW-3), that
`f` and `ms` come first, that `f` increases strictly and `ms` never decreases, and that frame 1's `ms` is 0. With
`--clock` it checks each `ms` against C-STA-2 (floor of frame point f - 1's record). With a range or list it checks
that no line is for a frame nobody asked for. `statelog.py compare A B [--from F] [--to L] [--e2e A_E2E B_E2E]`
compares two logs field by field (O-STA-1), reporting each differing field's count, first frame and a sample; with
`--e2e` it pairs frames per scenario when the runs' scenario frame ranges differ, and compares no frame after the last
scenario's `frame_end` (contract O-STA-4: the frames after it are drawn while e2e kills the client, so their number is
that timing; `--to` lowers the bound, never raises it). A window whose class the hook cannot name (a template's vtable)
is `"?"` in `ui.windows`; `check` requires every window name to be a string, so a null there is a problem (C-STA-1). Exit 0 SAME, 1 DIFF, 2 NOT
COMPARABLE (a bad line, a frame twice, a frame in the bounds one log lacks, scenarios that do not pair, a scenario
longer in one run, nothing compared; with `--e2e`, a session that gave no result for a scenario it started, and,
from the `state_diag.txt` beside each log, a faulting read of the hook or an audio item logged for a frame after its
line, or no audio reporter, each up to the bound by its note's `frame N:`: contract O-STA-4, O-STA-5). `check` also
requires `task` to be login / client / none and `view` one of C-STA-1's fixed names or `none`. An `rng` source one log lacks is reported NOT COMPARED (O-STA-3). Tests: `test_statelog.py`
(synthetic lines), `test_shim_state.py` (the proxy's source, as `test_shim_event.py` does) and `test_statehook.py`
(the derivation, on synthetic PE images and, when present, on retail and client-exact; the hook's source).

**Shots on events:** `shot NAME` writes the proxy's trigger file (`D3D8SHOT_TRIGGER`, d3d8shot.c: looked at every
8th Present); the next frame is saved as `shot_NAME_NNNNN.png` from the client's own back buffer (D69). The proxy
in `build/d3d8shot/` must be current: `python tools/harness/run_reference.py build` after any change to
d3d8shot.c (a proxy of 2026-11-04 ignored the trigger, and every shot step waited out its 15 s). A trigger file
the proxy cannot open yet, or reads empty, is read again at a later Present (2026-11-25: taken at once it was
saved as `shot_shot_N`, the shot's name lost, while e2e still logged it taken).
**Draw log per shot (test-plan C3):** e2e sets `D3D8SHOT_DRAWLOG=1` for every session, so each shot is taken one
frame after the trigger was seen (the trigger file stays until then) and that frame's draw calls go to
`shot_NAME_NNNNN.json` beside the image (written before it): every draw (call, primitive type and count, vertices,
stride, FVF, the textures of stages 0 and 1, the world matrix, 34 render states, 13 stage states of stages 0 and
1), the frame's distinct view and projection matrices with the order they were set in, and each texture drawn
(creation parameters and an FNV-1a 64 hash of level 0's contents at that frame). The schema is above
d3d8shot.c's `Log_Draw`. Without the variable nothing changes (the shot in the trigger's own frame, no JSON).
**Format 2: floats as bits (client contract C-DRW-1, C-DRW-3, O-DRW-3, `docs/client-contract.md`):** the format is
`d3d8shot-drawlog 2`. Every float is written twice: its `%.7g` decimal for reading (format 1's text: 7 digits do not
round-trip a binary32, so two floats one ulp apart can print the same) and its IEEE-754 bits as 8 lower-case hex
digits in a field named after it: `views_bits`, `projections_bits`, each draw's `world_bits`, its `texm`'s `m_bits`,
and `rs_bits` `{"FOGSTART": ..., "FOGEND": ...}` for the two float render states. -0 is `80000000` and a NaN keeps its
payload. `baseline.py` (and `detcensus.py draws`) compares the **bits** when both logs have them: `compare-runs` and
`verify --exact` bit for bit, a difference printed as `draw 2 world[12]: 0.70710677 (3f3504f3) vs 0.70710677
(3f3504f4)`; the tolerant compares (`verify --run`, the noise measures) keep their tolerances and measure them from
the bits' values, and a float render state differs when its bits do. When either log is format 1 (the runs stored
before), both are read by their decimals, as before. A format 2 log that lacks a float's bits, or an unknown format,
is an error, never a silent fall back.
A texture that is not block-compressed or palettized also has `rgba8` (FNV-1a 64 of level 0 as RGBA8, `d3d8shot_rgba8.h`); the exact comparison does not read it, `semdraw.py` does ([semdraw.md](semdraw.md)).
**Who set a draw's world matrix:** `D3D8SHOT_STACK_AT=FRAME:DRAW[,FRAME:DRAW...]` in the environment, FRAME a
draw-logged frame (`D3D8SHOT_FRAMES`) and DRAW the draw's `i` there: `d3d8shot.log` gets `stackat` lines with the
`SetTransform(D3DTS_WORLD)` calls before that draw and each one's return addresses (a stack scan: the first is the
caller, the rest may hold stale words), and `symbolize.py MAPFILE d3d8shot.log` names them with what each direct call
had called, which shows the words that fit the chain. Off by default.

**Draw trace over a range of frames:** `D3D8SHOT_DRAWTRACE=FIRST-LAST` in the environment (frames numbered as the
shots are) writes one line per draw call of those frames to `drawtrace.txt` in the run folder
(`D3D8SHOT_DRAWTRACE_FILE=PATH` another file): call, primitive type and counts, FVF, the textures of stages 0 and 1
(content hashes), world and view matrix hashes, the world translation, and each stage's texture-transform offsets
(`m[8]`, `m[9]` as bits and decimals) when its transform is on. The line format is above d3d8shot.c's `Trace_Draw`.
It is buffered and closed at frame LAST (about 200 MB for play1's frames 1800-5584 at 400 draws a frame); off, the
proxy does nothing for it. `python tools/harness/drawtrace.py diff A B [--at FRAME]` (A, B: run folders or files)
compares two runs under the same virtual clock (`e2e.py --det`, retail against ours): the first frame whose draws
differ in presence, order, camera or texture offset, and, for each object whose offsets differ at FRAME, the frames
it was drawn in, the frames its mesh was drawn a different number of times at any place (instances of a mesh share
its material, so its offset depends on all of them) and the first frame its offsets differ (unit tests:
`tools/harness/test_drawtrace.py`).
**Vertex hashes and memory peeks in the draw trace (2026-12-16, EnB-Next #36-#38):** with the draw trace on,
`D3D8SHOT_DRAWTRACE_VERTS=1` adds a field `v:pos:col:idx:n` to each `D` line: FNV-1a 32 of what the draw reads of its
vertices' positions (12 bytes, 16 for XYZRHW), of their diffuse colours (`-` without D3DFVF_DIFFUSE) and of its
indices (`-` for DP / DPUP), and the vertex count. DIP and DP read the stream's shadow buffer (it shadows the buffers
from the start, as `D3D8SHOT_DUMP=0`), the UP calls the program's pointers; `v:-` when a buffer has no shadow.
`python tools/harness/drawtrace.py verts A B [--fvf N] [--prims N] [--verts N] [--tex HASH]` prints the first frame
where a draw drawn in both traces (paired by call, counts, format and textures, in order) reads other positions,
colours or indices, and the frames that differ (`--fvf 594 --tex 4ebfe8` follows one emitter's point-group quads).
`D3D8SHOT_DRAWTRACE_PEEK=ADDR:LEN[,...]` (hex address from the exe's map, up to 64 bytes, at most 8) writes an
`M frame addr hex` line per peek at the end of each traced frame, e.g. a random generator's state
(`Vector3Randomizer::Randomizer`: retail `C40B10:8`; client-exact's map gives C40840, its `.data` is laid out otherwise); `drawtrace.py peek A B` gives each peek's first differing
frame (each exe's own addresses, in the same order). Both off by default; lines without them read as before.
**Naming a drawn texture (`texname.py`, 2026-12-16):** `python tools/harness/texname.py HASH... --trace RUN` names
the .dds behind a draw trace's (or draw log's) texture hash: it hashes every mip level of every .dds in
`CLIENT_DATA_ROOT\Data` (loose and inside the MIX1 mixes) as the proxy does, and a DXT1 file also as the DXT2
texture the client makes of it (an opaque alpha block before each colour block). A prefix is resolved through the
trace's T lines; `HASH:WxH[:FORMAT]` without one. No match means the client changed the content: a texture recoloured
at load (`ENBAssetManager` HSV shift, `ddsfile.cpp`) keeps its source's DXT index bits, so a dump's `.dds` (below)
compared block by block finds the source. Matches are cached in `.work/texture-names.json`
(`tools/harness/test_texname.py`). A draw dump (`D3D8SHOT_DUMP`) now also saves each DXT1-5 texture a dumped frame
draws as `tex_<frame>_<pointer>.dds` (a DDS header and level 0 as the program sees it), beside the 32-bit ones' .bmp.
**An entry probe's arguments (`D3D8SHOT_FPUWATCH_AT=ADDR=BYTES:S1:F2`, with `D3D8SHOT_FPUWATCH=1`):** a probe
(fpuwatch.c) with `:Sn` logs stack argument n as a string, with `:Fn` the three floats it points to (bits and
decimals: a `const Vector3 &`), at every hit up to 5000 lines, in `fpuwatch.log`. E.g. the HSV shift of each
recoloured texture at `ENBAssetManager::Find_Texture(name, &hsv)`: retail `48CF90=6aff681b4caa0064a100000000:S1:F2`.
**Probes anywhere, with member reads, x87 registers, callers and returns (2026-12-16, EnB-Next #37):** each
`D3D8SHOT_FPUWATCH_AT` probe (`ADDR=BYTES`, with `D3D8SHOT_FPUWATCH=1`) takes more `:` options, all off unless
written; any of them logs every hit (up to 20000 lines a probe, 16 probes, 32 `:M`/`:Z` reads each), in `fpuwatch.log`:
`:WFIRST-LAST` only in those frames (numbered as audio.jsonl's `f`); `:MEXPR` a DWORD as its bits and as a float,
EXPR a base and `+HEX`/`-HEX` offsets each added then read through (`a1+60` = [arg1+0x60], `ecx+10+2C` =
[[ecx+0x10]+0x2C], `esp+24` with esp as at the probed instruction, `ebp-14`, `esi` the register itself, `#BFAE3C+0`
= [0xBFAE3C]); `:ZEXPR` the C string EXPR points to (an object's name); `:X` the x87 status word and each valid
ST(i) as its 80 bits and value (what an `fcom` there compares); `:K` a stack scan of the callers (the word at esp,
then the words above it that look like returns into the exe, `ADDR+OFF>TARGET` as `D3D8SHOT_STACK_AT`'s, named by
`symbolize.py MAPFILE fpuwatch.log`); `:R` (at a function's entry) a `frame N ret ADDR eax .. edx .. st0 ..` line
when it returns. ADDR need not be an entry: the stub saves the flags, the registers and the whole FPU/SSE state
(FXSAVE, FNINIT for its own use, FXRSTOR), so a probe between two x87 instructions changes nothing; its BYTES must be
whole position-independent instructions (no relative jump or call) that no other code jumps into past ADDR. E.g.
retail's `WWAudioClass::Get_3D_Sample` compare of a playing sound's priority, with the candidates' priorities:
`9F1752=d8542414dfe0:W31925-31935:Mesi:Mesp+10:Mesp+14:Mesp+24:Mesi+60:Mesi+64:X`.
`python tools/harness/probelog.py show RUN [--at ADDR] [--frames A-B] [--field EXPR]` lists the hits (an 80-bit
register's exact value and the float an `fstp dword` would store), `probelog.py fields RUN` what each probe logged. Two more options (2026-12-16, A10 triage): `:C` writes one line per
frame instead of one per hit, the main thread's hits only (`frame N count C at ADDR first m EXPR=V last m EXPR=V callers
H`: the first `:M`'s value at the frame's first and last hit, and a hash of the return addresses, which differs between
exes), e.g. the first frame two exes' CRT `rand()` sequences part (retail `A28A36=8b481469c9fd430300:C:Meax+14`, the
per-thread seed); `:QEXPR=HEX` (up to 4) logs only the hits where EXPR's DWORD equals HEX, e.g. one colour's input
inside a function called thousands of times. `probelog.py` reads both
(unit tests: `tools/harness/test_probelog.py`). Off, nothing is patched. Two detrun batches at once need
`--instance` names of their own: the same name kills the other batch's clients.
**Discrete layers only (`disccmp.py`, 2026-12-16, EnB-Next #37):** a camera an ulp off makes every float of two
sessions differ, so `compare-runs` stops at the first matrix. `python tools/harness/disccmp.py OURS RETAIL` compares
only the discrete layers: packets per scenario (the test server's log), each shot's draw log as draw signatures
(call, primitive type and counts, stride, FVF, texture content hashes, integer render and stage states) and
audio.jsonl's events per frame without their float fields (volume/pan/rate apart). Gate G2a compares the file
layers per frame as multisets (contract 1.2 section 13.5; the order inside a frame is the texture loader's
interleaving with the main thread and is not compared, which events a frame has is):
- **Load events**: derived by `loadevents.py` for a binding (a) session (retail, client-exact), the session's own
  `load:` / `write:` lines for binding (b). The default is the cross-client key; `--src` adds SRC (O-EVT-2: within
  one client).
- **Probe lines** (two binding (a) sessions only): `d3d8shot_stamps.log`'s `CreateFileA("...", ...) = ok|failed`
  lines. Lines of a thread on real time, `@N/t`, are counted apart and not compared. A binding (b) session's probe
  layer reads `NOT COMPARED` (O-EVT-3).

The stub log's own opens (`stubs.log`) are the harness's (C-EVT-1): neither probe lines nor load or write events. A
derivation anomaly (`loadevents.py`'s `!` classes) is listed and makes the load layer differ; each `abs:` occurrence
(`!abs`) is listed and compared by its last component (O-EVT-1). A stamps file in one session only, or a Git LFS
pointer, reads `file layers: DIFF`; none in either session, or a session without one file event (an empty stamps
file, a client that logged none), reads `file layers: NOTHING COMPARED`, never "equal". `--against` fails on new
load-event frames, new anomalies, new probe-line frames and new real-time-thread opens, and when the load layer is
not compared in either compare. A layer that either compare left out (a session problem; a binding (b) session's
probe lines, OLD's or NEW's) is neither new nor fixed: it reads `NOT COMPARED, neither new nor fixed`.
`disccmp.py --against RETAIL OLD NEW` is the regression check of a primitive change: what NEW newly differs in that
OLD did not (exit 1), and what it newly matches (unit tests: `tools/harness/test_disccmp.py`).
**LOD trace over a range of frames (2026-12-16):** `D3D8SHOT_LODTRACE=FIRST-LAST` writes every call of
`PredictiveLODOptimizerClass::Optimize_LODs` (ww3d2 predlod.cpp) in those frames to `lodtrace.txt` in the run folder
(`D3D8SHOT_LODTRACE_FILE=PATH` another file): at its entry the max_cost argument, TotalCost and NumObjects, then for
each object of its ObjectArray, in array order, its pointer, vtable, LOD level and count, Get_Cost, Get_Value and
Get_Post_Increment_Value (floats as bits and decimals); the same again where its inlined `Clear()` starts (after the
optimization, the objects still referenced), and TotalCost there. The proxy patches those two places (the same 5-byte
`mov eax, [ObjectArray]` in both exes, checked before patching) with a jump to a stub that saves the registers and
the FPU; it calls only the objects' const getters. The addresses come from `D3D8SHOT_LODTRACE_AT=ENTRY,EXIT,OBJECTS,
COUNT,COST`, which `detcensus.py barrier` finds in an exe's code and `detswitches.py` sets under the virtual clock
(`e2e.py --det`; retail `96F180,96F4B5,C07540,C07548,C0754C`, client-exact of 2026-12-14
`96F190,96F4C5,C07260,C07268,C0726C`); without it the trace is off. The line format is above d3d8shot.c's
`Lod_Hook`. Off, nothing is patched. `python tools/harness/lodtrace.py diff A B` (run folders or files) prints the
first call where the two runs differ: a frame with another number of calls, the arguments, the same objects in another
array order, or an object's values before or after the optimization (pointers and vtables are printed, not compared);
`lodtrace.py show A --frame N` lists one frame's calls (unit tests: `tools/harness/test_lodtrace.py`).
**Textures created against released (2026-11-26, CS8; test-plan SP-05, B-12):** with the draw log the proxy also
hooks IDirect3DDevice8::CreateTexture (slot 20) and the texture vtable's Release (patched once per vtable), and each
draw log carries `texture_life`: every texture created since the device's creation and every one whose last Release
returned 0, in total and per kind (size, levels, format, usage, pool), plus a `textures created N, released M, live
L` line in d3d8shot.log. A leak is a kind whose created - released grows over cycles that should give it back.
`python tools/harness/texlife.py DIR [--kind WxH[:FORMAT]] [--all]` prints, shot by shot in frame order, the totals
and each kind whose counts moved since the shot before (unit tests: `tools/harness/test_texlife.py`). Draw logs from
an older proxy have no counts ('no counts'); `baseline.py`'s draw-log compare does not read the key.
`expect-ink SHOT X,Y,W,H MIN [MAX]` (2026-11-21; MAX 2026-12-30, a missing picture fails it) asserts on that shot: at least MIN and at most MAX pixels in the box whose brightest
channel reaches 200 (`INK_LEVEL`; the UI's text is near white on the dark blue panels), so a scenario checks that a list
was filled, not only that its packets went (sb_refinery's ore rows, sb_manufacture's second category level). `expect-ink
A+B+C BOX MIN` (2026-12-14) counts the box in each of those shots together: sb_jobs' three tabs, any of which the
random board may leave empty. Lists checked so (2026-12-14, retail first): the vendor list (sb_vendor, sb_buysell: the
cost lines of its first or second and its fifth row), the job board (sb_jobs: the three tabs' rows; sb_jobs_accept:
the selected job's description, the selected row itself being drawn dim), the target's nameplate in space (play1,
`play1_p52`) and the scanner's interrupt display (ui_interrupt, which Net-7 never shows: `_play4`'s
`play4_s7_int_power` and `play4_s7_int_done` at +191.8 / +193.5 of session 7, the recording's own SET_TARGET on an
'Infiniti - Stop Bot' powering up 'Mass Field', then 'Skill Activated!'; no input targets it: antreplay answers no
REQUEST_TARGET, the recording's SET_TARGETs pick the target; retail, ours and the exact image 393 / 570-573 ink).

**Station operations on a live server (2026-11-15):** `e2e.py --live [SERVER] [--retail] --instance NAME run
sb_vendor sb_talk` (options before `run`: `--live` takes an optional SERVER, so `--live run` would read `run` as
the server) runs the `sb_*` scenarios (and only those; the default set leaves them out) against a real Net-7
server through antprox `/SERVER:SERVER /NET7BIN:DIR /OPCODES` instead of the test server. SERVER defaults to
`localhost`, `--net7bin` to the user's local 2010 server (`C:\EnBDevelopment\Net7\bin_local`, account admin /
admin, safe for any scenario). `--antprox-arg ARG` (repeatable; `--antprox-arg=ARG` when ARG starts with `-`)
appends ARG to antprox's command line (with `--live`, or with `--front antprox`, below; refused otherwise: no other
run starts antprox). The proxy is machine.py's `antprox`. Both clients run live: the retail copy (`--retail`) and ours (`--exe`, default
this tree's build), which the C# dev publish launched unmodified on EA-UDP since it cannot patch an unknown build
(not re-checked with antprox-rs). The login (`_login_live.scn`) clicks the username field twice (the login screen
swallows the first click) and clears each field (End, 14 Backspaces) before typing, since the client remembers
the last name. Live antprox logs opcode numbers; e2e appends the names (`... = sent TALK_TREE` is the server's,
`= received NAME` the client's), so steps match on names as in replay.
- **Putting the character back (`--db-snapshot [AVATAR]`, 2026-11-18, D270):** the `sb_*` scenarios leave state on
  the character (a warhead per sb_buysell, a Deploy Satellite job item per accepted job, components, credits).
  `e2e.py --live --db-snapshot run sb_...` first dumps AVATAR's (default 6) rows of the play tables (`DB_TABLES`:
  inventory, vault, trade, equipment, ammo, level info with the credits, missions, recipes, skills, factions,
  exploration, position, avatar_info, ship_data / ship_info) from the `net7-mysql` container into
  `.work/e2e/<YYYYMMDD-HHMMSS>-db-snapshot/avatar<N>.sql`, a ready restore script (one transaction: `DELETE ... WHERE
  avatar_id = N` per table, the dumped INSERTs; foreign key checks off in that session only, since avatar_data and
  ship_* reference avatar_info). After the run, also when it fails or is interrupted, it restores the rows in place (next bullet; before 2026-11-24 it stopped Net7.exe (and
  Net7SSL.exe), runs the script, and starts Net7.exe again in its own console, ready when UDP port 3693 is bound
  (~100 s; the server log cannot be read while Net7.exe runs) and started it again). The stop was needed: Net-7 writes each change through
  as it happens and reads the rows at login, but a killed client stays in the server until its link-dead drop,
  which queues hull, sector and ammo saves of its own (`PlayerManager::DropPlayerFromSector`). Nothing outside the
  avatar's rows is touched; to undo by hand, pipe the script into `docker exec -i net7-mysql sh -c 'mysql -uroot
  -p"$MYSQL_ROOT_PASSWORD" net7_user'` with the server stopped.
- **The account screens (`ui_*`, test-plan UI-01 / UI-02, 2026-11-26, CS6):** `ui_charcreate` creates a character
  (every class, every avatar tab, Random Appearance on the head and body tabs, the ship pages, the name, the server
  list, Play Game) and deletes it from character select; `ui_account` walks the login screen's Account Management
  menu (Edit Account's No, Register Account's notice and second page, Add Gametime Code's Back), every slot, every
  Previous out of creation, a relogin, the world and Quit to Login. Named only, live only:
  `e2e.py --live --retail --instance X --audio --db-snapshot schema --antprox-arg=/NOPATCHES run ui_charcreate`.
  `--db-snapshot schema` dumps the whole `net7_user` schema (DROP / CREATE with each AUTO_INCREMENT, one consistent
  read) and puts it back in place after the run (0.9 s): a created character takes a new avatar_id in every avatar
  table and moves faction_data's auto-increment, which an avatar's rows cannot undo. `/NOPATCHES`: antprox-rs
  patches the retail client for Net-7 (class names and flags, tattoo save) and never ours (an unknown build), and
  the patched retail stores another character for the same clicks (prof 1 against 2): retail is captured unpatched,
  as ours runs (`baseline.py capture --antprox-arg=/NOPATCHES`, recorded in the manifest's `server.antprox_args`).
  The header `tutorial: fresh` removes the instance's tutorial.dat: while it exists
  `TutorialManagerClass::Read_Completed_File` (0x6AD4B0) marks every creation step done and no creation voice line
  plays; without it retail plays 1492_90_001Se at login, 328se on the class page, 347se on the avatar page and the
  ship page's 300se..303se in a row (about 38 s; a ship-tab click before 303se starts clears the queue). The
  `audio` source (`--audio`) gives each named sound's `open` / `start` / `stop` / `end` / `close` as
  `start m28 FILE`, so a step can wait on a voice line. The step `db-avatars NAME` writes the rows of the characters
  the account gained since the session started to `db-NAME.sql`: avatar_data (parts, colours, the blend pulls
  height_weight_0..4), ship_data, faction_data, as the server stored the creation request. Random Appearance draws
  from a generator that repeats run to run: the stored character is the same on every unpatched retail run and on
  ours, column for column; `baseline.py verify --run` compares each `db-NAME.sql` of the run with the stored runs'
  (`db_dump_verdict`: the rows of every table equal to one stored run's, the server's wall-clock columns last_login /
  last_logout / last_logout_t left out; a dump the stored runs have and the run lacks, or other rows: DIFF). The narrator's gesture on the login screen follows the returning-user line
  (`ReturningUser%d`, `time(NULL) % 3`, 0x5ADA50): login-screen shots compare only between runs that played the
  same 323Se / 324Se / 325Se. Character select's and the creation pages' buttons take a click only after their
  turn-in (about 3 s after a page change) and the login screen's Account Management only after the pointer
  rested on it. Each return to the login screen picks `ReturningUser%d` again and 0x5ADA50 marks only 0 and 1
  done, so ReturningUser2 (324Se) plays again whenever the clock lands on 2 (at reg_cancelled in one run, at
  code_back in another): the narrator's state at a later login-screen shot follows the clock twice over, and her
  head look (AvatarClass 0x7854B0: a random yaw of -10..10 degrees on K_Head, GlobalRandom) moves her eyes
  against the parts below them by up to 0.2 in the draw log's rotations.
- **Character creation's other paths (UI-01, 2026-12-14, HB1):** `ui_charname` sends GLOBAL_CREATE_CHARACTER with
  names Net-7 refuses (too short 10, a letter three times 12, no lower-case vowel 11, taken 8: its code + 7) and
  waits on each answer's narrator line (ui_shard's 0x616A10: 370Se, 371Se, 367Se, 363Se), shoots the OK box and
  clicks its OK (`dialog.ok`), then creates and deletes Csixname. Net-7 never sends 9 (NameWithNumbers: no
  character test) and sends 13 (NameRestricted) only for a `forbidden_names` row (the local table is empty) and
  17 (no line) for a forbidden ship name. `ui_charcreator` plants a Character and Starship Creator file for the
  empty fourth slot (header `creator-avatar: SLOT DECAL NAME`, `avatarfile.py`; AvatarFileClass 0x78CEE0 reads
  `<Common AppData>\Westwood Studios\Earth and Beyond\Character and Starship Creator\Avatar<slot+1>.dat` while
  that registry key exists; the proxy serves that folder from the run folder's `creator`, `D3D8SHOT_CREATOR_DIR`, set
  for every session by e2e.py, and the header writes there, #45): Enter on it goes straight to the name page and
  Play Game stores the Creator's look and ship as they are (its decal -1 in `db-created.sql`). No click reaches a
  swatch (a negative decal index) or a secret decal (1000 and up): the ship page's rows step through
  decal_textures.ini and a Creator character skips the page. The server's DECAL packet does: `ui_chardecal_swatch`
  / `ui_chardecal_secret` set Elanor's ship_data.decal (header `db-sql: STATEMENT`, run after `--db-snapshot`'s
  dump so its restore undoes it) and log in in space. The swatch draws as retail's; 1000 crashes retail and client-exact at
  Get_Decal_Material+0x165 (retail 0x75CC75: the secret array is empty, the shipped file's only section being
  Decal0124 where the loader starts at Decal0000, and the FAIL_IF lets 1000 through), a FAIL the scenario expects.
  EnB-Next's client refuses 1000 (B-42): `ui_chardecal_refused` checks that, on the test server only.
- **Restoring in place (control port, 2026-11-24):** Net7.exe has a loopback UDP control port (`Net7/Net7/ControlPort.cpp`):
  `e2e.net7_control_port` takes machine.py `net7_control_port` (`ENB_NET7_CONTROL_PORT`) when set, else the last
  `control_port=` line of `<net7_bin>\Net7Config.cfg` (the server reads it at start), else 3810; 0 is off. Commands:
  `STATUS` (`READY players=N saves=idle|busy ssl=0|1 quiesced=0|1`, or `STARTING`), `QUIESCE` (logs every player out,
  drains the save queue, refuses logins; `QUIESCED`, or `ERROR timeout` after 30 s) and `RESUME`. `net7_ready` is
  `READY` with `ssl=1` and `quiesced=0` (a server left quiesced refuses logins). `e2e.db_restore` (--db-snapshot and
  baseline.py's database step) uses them when STATUS says READY: QUIESCE, the scripts, RESUME, 0.4-0.8 s, no restart (a
  client still logged in, or link-dead, is dropped by the QUIESCE, so no late save overwrites the rows: checked 70 s after
  a sb_buysell run). Without the control port, after a failed QUIESCE (undone with a RESUME first), or with
  `ENB_NET7_RESTART=1` / `restart=True`, it stops Net7.exe, restores and starts it (`e2e.net7_start`): 5-6 s since the
  start-up rework (was ~80-100 s); a server that answers is first given up to `NET7_SAVE_WAIT` (20 s) for STATUS to show
  `saves=idle`, so the kill does not cut a save. Each script is its own transaction, applied in order; a failure stops
  there, names the script (`restore FAILED at PATH (N of M scripts applied before it ...)`) and makes db_restore return
  False (the server is still resumed or started). Its `info` dict records the mode (`in-place` | `restart`), the seconds,
  the port, the STATUS line after and the failed script. Not reset by an in-place restore: the server's world state (MOBs
  killed or created, asteroids mined or `/create`d, the job board's generated jobs), which is why a
  space set (`sp_*`: `sp_combat` creates and kills a MOB) is captured with a restart before each run (baseline.py
  `--restart`, its default for a list with an `sp_` scenario); the `sb_*` station scenarios do not depend on it.
  The server also caches the guild roster at startup (`guild_members` joined to `avatar_data`; the Net-7 server's
  author, 2026-11-24): a scenario that changes guild membership or rank, or a restore that changes those rows, needs
  the restart mode. Accounts, avatar lists and player state are read from the database at each login, and no late
  save can land on avatars 6-8 after `QUIESCED`. `net7_start` starts Net7.exe outside the harness's process tree (a
  short-lived Python in between, a new console and process group, out of the caller's job when it allows): stopping
  a capture task or tree-killing its shell leaves the server running (2026-11-24: it killed it before).
- **Where the avatar is:** `D3D8SHOT_CAMERAMAP=NAME` makes the proxy publish the frame's first view matrices into the
  named shared memory block NAME (every 2nd Present; the camera channel, `camchan.py`; e2e sets it for every session
  and writes the last publication to `camera.txt` when the session closes). The first is the room camera; the avatar is 6.4 units ahead of it. Each room has its own
  coordinates; the room changes show in messages.log (`Changing room from A to B`).
- **The camera's whole path (`--camera-track`, 2026-11-25):** a thread reads that channel every 20 ms and appends each
  new frame's views to `camera-track.txt` (`TICK T FRAME N` and N times 16 floats; TICK is GetTickCount, the clock
  of d3d8shot.log, T the events.log clock): about every 2nd to 4th frame of the session. In space the frame's
  first view is an orthographic one (its projection is the draw log's first) and the second the ship camera; in a
  starbase the first is the room camera. For camera moves a shot per event only samples (a landing, a gate jump:
  `_play10`; test-plan SP-01 / SP-02). The camera controllers draw on one generator of a fixed seed (0xBDB1C0,
  0x1105), so where a camera holds still (the dock, warp and room cameras) is the same place on every run, to the
  tenth of a unit on retail: compare those plateaus, not single frames.
- **Walking steps:** `walk-to X,Y [tol T] [within S]`, `face YAW [tol D] [within S]`, `hold VK until SOURCE
  PATTERN [within S]` (walk through a door until the room changes), `pose` (logs it). They are closed loops on
  the pose, not timed input, since the avatar starts on a random pad of the hangar. Measured on retail: 'A' and a
  held right button both walk about 26 units a second with about 4.5 units of coast; the right button steers by
  the pointer's offset from the window's middle: 114.6 degrees a second (2 radians, the client's own rate) from 320
  pixels on, less in proportion nearer to it, however short the press, and nothing in a frame over 0.25 s. From 384
  pixels on it turns in place, which `face` does; with slow frames its last fine turns are short presses nearer in, which
  walk a little. A client that turns at under 0.8 of that rate in two presses in a row fails the step (one can be a hitch) (the `--det` pilot, `framepilot.py`, keeps its older pulses and rate:
  its inputs belong to the stored references). With frames slower than 33 ms (the average since the button went down)
  `walk-to` lets go of the button earlier, by how far it sees the avatar go in a frame, and makes a short press longer when
  the avatar moved too little (live pilot only; the tolerance and the time limit stay). So a passed `walk-to` at frames slower
  than 33 ms does not show that the walking speed is right: a client at half the speed or a little too fast passes more
  often than before. Uneven frames (2/77/2 ms) gain nothing. Turning is ignored during the hangar's entry
  camera move. A wall stops a walk: give a waypoint. `_sb_home.scn` logs in (`_login_live.scn`) and walks from
  any pad to room 1's middle; every `sb_*` scenario starts and ends there.
- **Recording a person's session:** `e2e.py record --live --retail --instance NAME` starts the same session with
  the input tag off, so the user plays. It writes `recorded.txt` (time, each key and every button message: the
  downs (`click`, `rclick`, `mclick`, each with a back-buffer shot), the double-clicks (`dblclick`, ...) and the
  ups (`up`, `rup`, `mup`: where a drag let go; before 2026-11-18 only the downs were kept), the pose, the
  packets both ways until the next input) and `track.txt` (the walk and the room
  changes). A scenario is written from it by hand: poses become `walk-to` / `face`, clicks keep their
  coordinates, the packets become the events to wait for.
- **State:** GM chat commands put back what a scenario spends (`/createcredits N`, `/createitem ID COUNT`).
- **Space (`sp_*`, 2026-11-20):** a second character, Elanor (avatar 7, slot 1: Terran Enforcer, 50/50/50, hull
  upgrade 6, every Enforcer skill at its cap; set in the DB by hand, `.work/elanor_max.sql`), who logs in in space in
  Jupiter more than 5,000 units from Jove's Fury, so `/createmob ID` (GM: `mob_base.mob_id`; the server uses the
  mob's own level and refuses within 5,000 of a station) works where she appears. `_login_space.scn` is
  `_login_live_account.scn` (the account part of `_login_live`, split out) and `select.slot1`, clicked until the
  client takes it (its selection sound's mixfile_sound_01.mix), then Enter alone until LOGIN and Elanor's
  `player117440576_options.ini` asserted (2026-11-25: `redo 1` re-clicked the slot while the screen still turned and
  logged Zanor in docked). The `sp_*` scenarios
  are in neither default set: name them, and pass the avatar to the snapshot, `e2e.py --live --retail
  --db-snapshot 7 --instance space run sp_combat`. `sp_combat` (from `.work/e2e/223904-record`): `/createmob 1993`
  (Renegade Progen Tribuni, level 45), E ([Target Near Enemy]; repeated with `key VK until ...`, since right after the
  CREATE the client may not know the mob yet), the hotbar's slots 4 and 5 clicked (SKILL_ABILITY each, then the
  server's answer; the number keys sent nothing: the recording's Rally and Repair Equipment, on the store's rows of
  2026-11-24 Biocessation and Enrage Group, which the server answers on the Progen mob with a PRIORITY_MESSAGE and no
  OBJECT_EFFECT: the scenario's wait for an effect failed on retail every time until 2026-11-25), F (ACTION) until POINT_EFFECT and the hulk's CREATE, N until the
  hulk is the target (a one-verb VERB_UPDATE, its Loot: Next Target's list is by sphere distance, our own ship
  always at 0, the hulk at 0 only when the mob died within the two radii of us, about 218 between the centres, and
  then first by the object list's order; farther out our ship comes first, a VERB_UPDATE without verbs: CS4, 37
  runs, `sp_nexttarget` cuts sp_combat there and shoots the target window after each of two presses; ITEM_BASE
  comes only for loot bases the client has not seen), its loot button (LOOT_HULK_PERMISSION) and the loot window's first row until OPEN_INTERFACE (the hulk empty;
  the loot is random, so the number of takes varies). Retail passes, 65 s (149 s with the restore). The recording
  dragged a skill from the PDA's list to the hotbar; a replayed drag found the list scrolled elsewhere (the list
  keeps no fixed start). **The effects (2026-11-25 evening, CS2):** the hotbar is not in the database: it is the
  client data's `Data\client\output\shortcut.ini` (`[117440576_Skills]`: `<3/><Biorepression/><Biocessation/>`,
  `<22/><Enrage/><Enrage Group/>`; ClientPOC's, 2026-11-21, which every instance copies afresh). Each skill answer
  now gets 1 s (`wait-since`) before its shot. Then the PDA (96,918), its Skills page (71,258), the list's down arrow
  (322,805) 30 times to its end (fixed: Elanor's 19 skills end Reactor Tech, Repair Equipment, Shield Tech, Terran
  Culture; entries without abilities are half height) and its up arrow (322,593) once: Rally on top, its rank-1
  ability at 50,632, Repair Equipment's at 50,785. A click there uses nothing (no SKILL_ABILITY); `down` / `up`
  drags them onto slots 4 and 5 (the client loads skill_rally.dds), the PDA's X (322,258) closes it, and each slot
  is clicked until SKILL_ABILITY and the server's OBJECT_EFFECT (Net-7 ARally: the buff's effect 333 on our ship;
  ARepairEquipment: 170 on our ship, a mob target defaulting to self, then repair ticks): shots `pda_skills`,
  `pda_dragged`, `skill_rally`, `skill_repair`. Retail passes, 93 s.
- **Flight (`sp_flight`, 2026-11-21):** every flight input, each a `pose-mark`, the input, its packet (MOVE: thrust;
  TURN: yaw; TILT: pitch) and `expect-pose` on the camera: the thrust gadget's upper half (640,878: forward, again
  stops) and lower half (640,968: reverse, again stops), A and Z held (`hold VK for S`), the four arrow keys, the
  right button held with the pointer left / right / above / below (`rdrag X,Y for S`: the nose follows it), then W
  (the nearest nav point, Jupiter Path the First, too close: the server answers Q with a MESSAGE_STRING), the
  target panel's >> twice (1248,987: Nav Group Shrine, 54.95k) and Q: WARP, WARP_INDEX about 19 s later, about
  50k on. Retail and ours pass (~250 s with the restore) with the SAME 201 packets. New steps for it (e2e.py's
  docstring): `hold VK for S` (a down every 50 ms, a fixed count: each thrust down sends a MOVE), `rdrag`,
  `pose-mark`, `expect-pose forward|back|left|right|up|down|moved MIN` (the best of the poses sampled during the
  input, since the chase camera lags and the ship coasts). Left raises the pose's yaw, up its pitch.
- **Private channels (`sp_chat_private`, 2026-11-21):** Chat -> Private Channel -> Join -> New sends
  CLIENT_CHAT_REQUEST type 4 and the local server answers nothing (its CCE_INSERT_CHANNEL branch is empty), so no
  window follows and the chat panel's request flag stays set; Join -> Existing's box takes digits only (edit flags
  0xC4, stredit's 4: 'ab12' shows '12'), and its Confirm then prints 'Another request is pending' and sends nothing.
  Retail and ours alike (the scenario's header has the coordinates and the client's functions).
- **Gate, landing, dock with the camera's path (`sp_gate`, `sp_land`, `sp_dock`; test-plan SP-01 to SP-03,
  2026-11-26, CS5):** Elanor from her login place: `sp_gate` warps to the Sector Gate to Saturn (W, >> four times,
  Q) and clicks its verb (1238,672): Net-7 opens the gate, sends CAMERA_CONTROL 4 5.8 s later, the client's
  stargate camera draws two or three frames, the client's own ACTION about 0.3 s later, the hand-off to Saturn;
  `sp_land` wormholes to Endriago (GM `/wormhole 2210`), warps to the planet (W, >> twice, Q) and clicks Land:
  the client's Land verb (ui_verb.cpp: ACTION 0x1D, camera request 8) runs the landing camera (state 5,
  camctrl_land.cpp 0x793CE0), which holds one place about 4 s while the ship flies its spline (shots `land_1s`,
  `land_2s5` hold the ship's place in their draw logs), then the surface and its Launchpad (W, the verb):
  CAMERA_CONTROL 4 there runs the stargate camera (state 3) as at a gate in space; `sp_dock` warps to Jove's Fury
  (W, >> three times, Q) and docks: CAMERA_CONTROL 5 (request 10) runs the docking camera (state 6,
  camctrl_dock.cpp 0x792750) about 5 s; then it walks to the hangar's ship as `sb_rooms` does and launches. Not
  reachable on the local Net-7: the planet-landing camera (state 7, camctrl_pland.cpp 0x794A90; CAMERA_CONTROL 1,
  which Net-7 never sends; GM `/ccamera 1` beside the planet changed nothing) and the take-off camera (state 9,
  camctrl_takeoff.cpp; the cockpit's warp button in view mode 1, ui_cpit.cpp 0x583250: clicks at 640,922, 640,912
  and 690,920 on Endriago's surface changed nothing, as R10 found on the replay). Run each with `--camera-track
  --db-snapshot 7`; the store's runs come from `baseline.py capture sp_gate sp_land sp_dock --live --db-snapshot 7
  --camera-track` (`--camera-track` stores camera-track.txt). **Restart Net-7 before every run of either client**
  (baseline.py capture does for `sp_*`; for ours `ENB_NET7_RESTART=1 baseline.py inputs --apply-db` first): the
  server's time since its start moves the planets (the space shots: Jupiter in front of the sun or beside it) and
  turns a planet surface's first view (a top-down one); on a server up for half an hour ours' shots differed from
  the store's by 55 cells where retail's own runs differ by 1-2. The gate warp's end has two kinds on both clients
  even so: the warp camera (0x797B50) cuts to its exit place either 4.1-4.2 s or 3.0-3.6 s before the server's
  WARP_INDEX, 1000-1400 units apart (retail 5 and 3 of 8 runs, ours 3 and 6 of 9; `sp_gate`'s later anchors follow
  it), so a run is compared with retail runs of its own kind: `camtrack.py`'s `warp_kind` (early / late by the cut's
  time) and `ANCHOR_KINDS` (warp_end, gate_verb, gate_verb_offset, stargate_camera, stargate_offset compared per
  kind; the output names each run's kind and cut; a kind of ours with no retail run: NO RETAIL OF ITS KIND); the
  store holds both kinds since 2026-11-26 (CS7). `camtrack.py compare --retail
  DIR... --ours DIR... --scenario sp_land` compares each 3-D view of the track around the scenario's moments
  (SCENARIOS): the held places to 0.1 unit, the path by place (time-free) and the angle at the same time from the
  anchor give or take 0.1 s, the tolerance retail's own spread at that time plus each run's frame-to-frame shake;
  `%rel` anchors compare a camera that a cut puts beside the ship by its offset (the ship's own place at the
  server's CAMERA_CONTROL follows the server's timing). `camtrack.py ship ... --shots land_1s land_2s5 --ref
  surface` compares the ship's place under the held landing camera. Windows end before the scenario's next input
  (a camera move after it follows the harness's timing). Unit tests: `python -m unittest
  tools/harness/test_camtrack.py`.
- **The maps, the cargo and the manufacturing exit (test-plan SP-05, UI-05, item 11; 2026-11-26, CS8):**
  `sp_starmap` (Elanor): the route to Nav Group Shrine (W, >> twice), the navigation map (its 'Dest:' line), '=' /
  '-' held ([Zoom Map In] / [Zoom Map Out]), a left drag (pan), two close / open cycles, the galaxy map (the window's
  SECTOR_BTTN 142,252; LABEL 172,252 is left alone: it cycles the label setting), two left clicks (the system, then
  the sector under the pointer: its gate spokes labelled), two right clicks (out, full out), '=' held, back, then
  `/wormhole 2210` and the map in Endriago: the draw logs' `texture_life` (above) shows the map pictures (B-12) made
  at the first opening and the zoom and given back at the sector change. `ui_cargo_equip` (Elanor): O and I (the
  cargo window and the equipment window beside it; I closes both), the cargo's shield dragged onto the Shields slot
  and back (a swap each, INVENTORY_MOVE), `/resetship`'s YES_NO query (Yes 486,578, No 800,578) with the shield
  dropped into space meanwhile (B-06: no dump query, nothing sent), No, the swap twice more (sent), the cargo one
  column right (236,740; left 35,740), 600 of a 1200 stack into the empty slot and back: a stack of more than one
  asks the number on gd_selct.cpp's quantity bar (placed at the pointer; digits typed then Enter, or a click on the
  bar; until then every other transaction is refused). `_sb_manufacture_exit` (Zanor, named only so the station
  set keeps its stored runs): sb_manufacture's walk to the Vesta 4P with the components in hold, the Manufacture
  label lit by 0x5B2480 (`expect-ink`), the pointer on the exit gadget, its click. Each passes on retail first time;
  run each in a client of its own after a Net-7 restart (`sp_starmap` leaves Elanor in Endriago until the
  `--db-snapshot 7` restore).
- **The land's horizon tables (`sp_land_pld`, `sp_land_pld_all`, `pldcheck.py`; test-plan SP-12, bug B-29, 2026-11-26,
  CS9):** a planet surface's LandClass::Load_Assets (0x4691D0) reads its horizon tables from the height map's .pld when
  that is newer than the .pgm, the colour map and the ini, and otherwise computes them (Compute_Horizons 0x46E670; its
  normal step 0x46F120 fills the normal-index table +0x1E4 through Nearest_Normal 0x46F0A0) and writes them through
  the writing file factory into `Data\client\output` (Save_PLD 0x46ECF0: the count, +0x1E4, +0x1E8, +0x1EC, +0x1F0,
  +0x1F4, +0x1F8, the 256 normals). CLIENT_DATA_ROOT's output folder holds a .pld for every planet (2022) and an
  instance copies it, so on a plain run 0x46F120 never runs. `pldcheck.py run --instance NAME [--retail | --exe PATH]
  --runs N --out DIR [--scenario S] [--admin-level 90]` deletes the .pld files of the instance's own folders
  (release, Data\client, its output copy; never a junction) before each run, runs `e2e.py --live --db-snapshot 7
  --keep ... run S` and copies each .pld the client wrote into DIR/run-K with run.json. `sp_land_pld` (the default) is
  sp_land's flow to Endriago's surface (endriago_256, about 100 s); `sp_land_pld_all` wormholes from one surface
  sector to the next through the eight LANDnnnn.ini maps the data has (2295 endriago, 1309 nostrandvor, 3595 primus,
  3679 asheroth1930, 4195 swooping, 2409 river4 (512 x 512), 1493 zwiehander, 2290 RISCO; about 160 s): Net-7 refuses
  /wormhole out of a sector that is not space unless the avatar's admin level is exactly 90 (PlayerConnection.cpp
  Player::HandleWormholeRequest; avatar_info.admin, read at login; the store has 100), so run it with `--admin-level
  90`, which sets Elanor's level before each run and puts the old one back after it. A surface's launchpad is no way
  out after a wormhole (W targets a nav point, no gate verb). `pldcheck.py compare --retail DIR... --ours DIR...
  [--table normal_index_1E4]` checks retail run to run first, then ours against retail's first, table by table, the
  entries where retail's own runs differ left out (the retail spread) and the rest named with their grid x / y.
  **Retail's own spread:** +0x1EC (all six) and +0x1F0 / +0x1F4 / +0x1F8 (some) at six edge cells, x 0 and 255 of
  rows 0, 254 and 255, differ run to run on 6 of the 8 maps (primus and river4 stable), on retail and on ours alike;
  +0x1E4 and +0x1E8 are equal run to run everywhere. The file is the client's own dump: nothing reads or writes the
  process. No Net-7 restart is needed (the tables depend on the map and the ini only). Unit tests: `python -m
  unittest tools/harness/test_pldcheck.py`.
- **Extended keys (2026-11-21):** the client's keyboard code (w32kbd.cpp) reads lParam's scan code and extended
  bit; an arrow key posted with lParam 1 is the numpad's and nothing happens. `clientrun.key_lparam` gives every
  posted key its scan code and, for the arrows, Insert / Delete / Home / End / PgUp / PgDn, the extended bit, as a
  keyboard does (the user's recording: Left 0x014B0001). The default set still passes 25 / 25 with it.
- First results: `sb_vendor` (room 2, a vendor's talk tree and trade window, back) and `sb_talk` (an NPC's
  two-page talk tree) pass on retail in one session, 224 s.
- 2026-11-18 (H1): `sb_buysell` (room 2's Miyoshi Basho: a vendor row and Buy, a cargo slot and Sell, each an
  INVENTORY_MOVE; selling below the price paid asks 'You will take significant losses on this sale' Yes / No first;
  a vendor refuses to buy back what she sells, Vila Mosj and Miyoshi alike: a warhead is bought, an Iron from
  sb_refinery sold) and `sb_jobs` (room 3's job terminal: JOB_LIST,
  the Combat / Trade / Explore tabs, the close box). The 2010 server listed no jobs (SectorManager::RefreshJobs
  found no mission with a job category: JOB_LIST 8 bytes); since 2026-11-18 the server and DB have them (below). The buy / sell clicks of the recordings miss their double-clicks: the
  recorder logs only button-downs (0x201 / 0x204 / 0x207), not 0x203 or the button-ups. Results: retail and ours
  (this tree's stand-in build at run/2026-11-18 1a45b1d78) pass all four `sb_*` in one session each (ours 417 s);
  `e2e.py compare` reads live runs too (packet names only: the live log has no sizes; the walk's
  STARBASE_AVATAR_CHANGE count follows the pilot, so it is left out), and sb_buysell, sb_jobs (4),
  sb_vendor (7) and sb_talk (5) send the SAME packets on both.
- 2026-11-18 (H1, phase 2): `sb_refinery` (room 1's refinery terminal at -29.7,-7.1: 'Choose resource to create'
  lists what the cargo's ores make; Iron, then Refine 1 takes 5 Iron Ore and 92 credits, MANUFACTURE_ACTION; the
  Iron reaches the cargo at the next login; `/createitem 2842 5` puts the ore back: a slash command goes out as
  CLIENT_CHAT, not CLIENT_CHAT_REQUEST, and the chat entry does not open while a terminal window is up) and
  `sb_manufacture` (room 1's manufacturing terminal at -43.4,40.6: the category tree, each node a
  MANUFACTURE_ACTION, to a leaf's item list, MANUFACTURE_ITEM_CATAGORY, and its item, MANUFACTURE_ITEM_ID; the
  server names the components '(missing)' and refuses; Manufacture stays disabled) and `sb_dismantle` (room 1's
  dismantling terminal at -52.9,34.4: a Vesta 4P dragged onto 'Place Item Here', INVENTORY_MOVE on the button-up,
  the parts listed, '<<Inv' takes it back, MANUFACTURE_ACTION; ammunition and ore do not dismantle and send
  nothing; the Vesta was put in cargo column 2 row 2 once with `/createitem 3246 1`). New steps for it: `down
  X,Y` and `up X,Y` (the left button pressed / moved there held and let go: a drag; the item windows move an item
  on the button-up). `compare` now counts each scenario's packets from its own first step (the proxy's `mark
  NAME`), so a session's first scenario no longer includes the login.
  `sb_manufacture_visible` (2026-12-22, test server only, named only: `live/sb_manufacture_visible`, a variant of
  sb_manufacture's recording with some categories hidden, test-server.md section 12, 'Variants of a recording'): the
  tree again with a shot after each step, clicks on visible and on hidden buttons; only Reactor, Shield and
  Projectile may be asked of the server. Retail 2 of 2, the runs equal (2026-12-22).
  Results: retail passes all seven `sb_*`; ours (wt/H1 after its ui_manu / sbaseview / ui_analyze fixes) passes
  all seven with no stand-in hit, and every scenario sends the SAME packets as retail (sb_buysell 9, sb_jobs 4,
  sb_manufacture 7, sb_refinery 8, sb_dismantle 5, sb_vendor 7, sb_talk 5). Before the fixes ours crashed
  opening the dismantling terminal (0x69F8F0 case 6 built a stand-in in place of UIAnalyzeClass 0x5435D0) and hit
  generated stand-ins for the manufacturing window's sort scope (0x541980 / 0x6E18B0).
- 2026-11-18 (H1, phase 3; the coordinator's Net7.exe and job missions 422 / 425-427, Joves Fury's terminal at
  level 10: the board fills on RefreshJobs' 5-minute refresh after the server starts, 5-9 random jobs): the room-3
  terminal is the one with the jobs. `sb_jobs_accept`: each tab and its first row (a tab alone sends nothing; a row
  sends STARBASE_REQUEST 7, the server's JOB_DESCRIPTION), Accept Job on the Explore tab's first job (action 8,
  JOB_ACCEPT_REPLY and the job item's ITEM_BASE), the close box (action 9; the server answers JOB_ACCEPT_REPLY too),
  then the PDA's missions (U): the new third mission, its Forfeit (603,356), Yes on 'Are you sure you want to
  forfeit this mission?' (500,405): MISSION_FORFEIT. A board without an Explore job fails it: rerun after the next
  refresh. Leftover: the Deploy Satellite job's item stays in the cargo (a stack, column 2 row 4) after the forfeit.
  The local Net-7 never sends JOB_DELETE (the server's notes). `sb_manufacture_make`: the Vesta 4P's three components by GM
  (`/createitem 1381 1`, `1399 1`, `1435 1`: BlackBox CoreCage, Evolver PowR-Prison, Vortex Dielectric
  Micro-Plates; net7 item_base), the tree to the Vesta 4P, Manufacture (MANUFACTURE_ACTION; about 3 s later the
  server's PRIORITY_MESSAGE 'NAME manufactured a 200% Vesta 4P', 'Attempt Succeeded', the Vesta in cargo column 2
  row 3), then the Vesta sold at Miyoshi Basho (PRIORITY_MESSAGE 'You have gained N credits'), so the cargo comes
  back as it was (a spare set of components from failed tries stays in column 3). Retail and ours (wt/H1B) pass
  both with no stand-in hit and the SAME packets (sb_jobs_accept 9, sb_manufacture_make 23).
- **A character saved in space** (the local server sometimes keeps the undocked place: the login ends beside
  Jove's Fury and `_sb_home` fails at its first walk-to, pose ~116000,-224000): `e2e.py --live localhost
  --retail --instance NAME run _sb_dock` (named only) logs in, targets the station (641,1009, SET_TARGET) and
  docks (the target panel's right verb, 1238,672, until SERVER_HANDOFF); then run the `sb_*` set again.
- **The Vault and the rooms (test-plan UI-04 and UI-03, 2026-11-25):** `sb_vault_ops` opens the Vault with
  Shift+I, drags cargo column 1 row 1 onto the vault's row 2 column 1 and back (INVENTORY_MOVE each, the server's
  AUX_DATA), then the Sort button (821,300) three times with the left button (the sort key, 0x657DA0 false) and
  twice with the right (the reverse flag: 'BUTTON01' is two gadgets on one mesh, button masks 5 and 0x50), each an
  INVENTORY_SORT, and its exit box (866,331). Net-7 sorts at most once in 10 s (`Player::HandleInventorySort`, else
  'Cargo sort machine resetting'), so each later sort waits `alive 10.5`. The cargo ends as it began (the database's
  slots too); the vault ends sorted by the client's starting key (the server keeps that order in memory: after
  an `sb_*` run's database restore the first run shows the stored order again). `sb_rooms` walks
  Jove's Fury's four rooms (0 hangar, 1 main deck, 2 bazaar, 3 lounge: net7 `starbase_rooms` 41-44), a `pose` and a
  shot (with its draw log) per spot, opens and closes every terminal (`starbase_terminals`: room 1's analyze,
  manufacturing and refining, room 3's jobs and Intergalactic Net, whose JWEB00 window loads a live page from the
  internet; close box 1259,215), an `aim_` shot of each terminal's view before its click, the NPC name tags in the
  room shots, and leaves: the hangar's ship clicked (770,284 at 50,-5 facing -124: room 0 -> -1, STARBASE_REQUEST,
  the hand-off to space), docked again as `_sb_dock` and walked home (~470 s on retail). Two traps of the walk: a
  turn in place drifts the avatar a few units, so each terminal is approached on a heading close to its `face`
  (manufacturing from the dismantling spot: from -47,30 the turn left the terminal off its screen point); and a
  terminal is lit (its tooltip, the click taken) only with the avatar in reach, the refinery's edge at camera y
  about -5.0 (-4.8 refused on retail and ours alike), so its last leg aims past it (-5.5 tol 2.5) against the walk's
  2.5-4.2 units of coast. Retail's own spread over three runs: the terminal shots identical (0 cells, the same draw
  logs; the job board's rows are the server's random jobs), the vault and cargo windows identical, the room shots
  up to 95 of 256 cells (ambient avatars, animated models, the arrival pose). Ours at a9fa08ee3 (2026-11-25): both
  pass with the SAME packets and the same server answers (AUX_DATA lengths) to every move and sort, the vault and
  cargo windows identical to retail's after every step, every terminal shot identical, the room shots inside
  retail's spread. The live compare reads packet names only; the server's answers stand in for the payloads.

**Smoke set (D237):** a landing that changes the client's behaviour runs `e2e.py run --exe <its worktree's
build\programs\client\client.exe> --instance <name>` and lands only with every line as expected.

`EnB's tools/tests/vidtest_e2e.py` and `EnB's tools/tests/vidtest_exitcodes.py` stay two scripts: one reproduces E&BConfig's launch
(ctypes `CreateProcessA`, the working directory trick, the results.ini reader) and one drives
many cases by posting window messages; they share no code worth extracting.

### Input and shots by frame (`framesched.py`; test-plan section 2, phase 4)

On under `D3D8SHOT_CLOCK=virtual` / `virtual-fast` or `ENB_E2E_FRAMES=1` (`ENB_E2E_FRAMES=0`: off under the layer too;
`record` never). e2e then appends its input and shots to `input.queue` in the run folder, one entry a line with its
frame, and the proxy posts each at the Present before that frame, in file order (`d3d8shot.c` `D3D8SHOT_QUEUE`).
The proxy also writes `d3d8shot_stamps.log` (the log's lines with `@FRAME`: e2e's `proxy` source then) and keeps the
frame count in shared memory (`D3D8SHOT_FRAMEMAP`). Under the clock layer a line another thread than the main one
logged reads `@FRAME/K` (2026-12-16): `l` the texture loader and `r` WWAudio's release thread, which act only at
frames the barriers fix (the loader's file opens are stamped with the frame whose barrier waits for them, the same
in every run), and `t` any other thread, stamped when it happened to run: `wait-quiet` does not count `t` lines. In
sb_talk, sb_buysell and the default set (retail, client-exact, EnB-Next A13; 2026-12-16/17) none has come up:
every open is the main thread's or the loader's. `framesched.py`'s header says how a step's frame is derived;
`at N` / `after N` in a scenario give one (e2e.py's header). A step queued after its frame is noted `LATE` in
`e2e.log` and `schedule: LATE` in the proxy's log: that run's frames differ from the others.

**The hold** (2026-12-16; `ENB_E2E_HOLD=0` turns it off): e2e also writes into the frame map the last frame the
client may draw, and the proxy holds the client at the Present before a frame past it (real time only: the virtual
clock stands) until e2e raises it. Outside a wait the limit is the frame before the earliest the next step can
target, so a step is queued before its frame whatever e2e's own pace (the default set's 1-frame jitter of
2026-12-16 was such LATE steps: a key 3 frames after a shot, a move after an expect-ink); inside a wait it runs 30
frames past what e2e has seen: the frame a wait read before its poll (every line up to it read), leased only after
its check failed, and no lease once it is satisfied (from then on the limit is the frame before the next step's). A
loaded host showed both: leased from the live frame, the client held at 541 got 571 while the quiet at 509 was being
read, and the next click's 569 went out LATE (2026-12-16, #36). Held, the proxy answers gadget lookups (and only then: the probe's frame is the
schedule's). `hold.txt` in the run folder lists each hold (frame, the limit that released it, real ms);
`D3D8SHOT_HOLD_MAX` (ms, default 300000) bounds one. The draws-stable line under the virtual clock counts virtual ms
and names textures by their creation serial, not their pointer (the slot-click split of `ts_account`:
docs/determinism-census.md, "The one-frame jitter").

**A native client on the real clock** (2026-12-24, `livequeue.py`). A `-HARNESS` client reads its input only from
`input.queue` (contract C-INP-1); a message posted to its window is lost. Without `--det` e2e therefore writes each
message into the queue at the time it would have posted it, for the frame after next, and holds no frame (the frame
map's limit stays 0). Retail and client-exact get window messages as before. A thread reads the frame count about every
millisecond and writes `presents.json` at the run's end. `livequeue.py RUN` reports the longest gap between two frames,
the gaps over 33 and 100 ms and the frames a second, of the whole run or, with `--from` / `--to`, between two lines of
events.log. A gap counts with the time the frame count was seen standing still, so the thread's own pauses are never the
client's; a gap that may have been over 33 ms but was not seen to be is `unsure`. A gap that touches a span counts in
full. events.log gives the time e2e read a line, 20-50 ms late in a wait and seconds late during a text step:
`--before S` and `--within S` widen the spans. A span nobody watched is NOT MEASURED (exit 1). A loaded PC slows the
client itself: take timing numbers on a quiet one.

**The clock layer's calls per module (2026-12-17).** Every module of the program's folder that detclock patches, not
client.exe alone, is counted by the caller's module. Retail's DLLs (binkw32, Mss32, authlogin, BrowserEngine, the Miles
providers) are among them, and so is EnB-Next's `enb_vfs.dll` once it sits beside the exe. detclock.json's
`per_module` lists each module with its hooked calls per function, every module with its total (0 too), and the calls
from outside the patched modules apart. detclock.log repeats it every 3000 Presents and at exit (`calls at Present N
from MODULE: TOTAL (...)`). `python tools/harness/detcensus.py modules RUN --module enb_vfs.dll --expect-zero` is the
gate "0 calls from enb_vfs.dll": it exits 1 on a call, on a `calls` or `dynamic` entry whose `ra_where` names the
module, on an unpatched module, or on a census without `per_module`. `ra_where` is `MODULE+0xOFFSET` for every
module, the offset counted from the module's load base, so it is the same under ASLR; a `dynamic` entry keeps its
caller's module from the moment it asked, so it is still named after an unload.

detclock treats a call from a second module exactly as one from client.exe (detclock.c's header):
- **Decisions.** Every decision is made by thread (main, loader, release) or by an exact return address, never by
  module. The one exception is Miles' own waits, which go by module name.
- **The frame hash.** `detclock_frames.txt`'s hash names client.exe's callers by file VA (`ra - ExeDelta`, equal to
  `ra` when un-relocated and identical across ASLR bases) and any other module's by the module's identity (its name's
  FNV-1a) and the RVA, so a module relocated by ASLR or a clash hashes the same in every run. Retail's DLLs hash
  differently from runs before 2026-12-17; no comparison reads the hash (`verify --exact` does not read the file, and
  `detcensus.py frames` compares two runs of one proxy).
- **ASLR rebasing for `client.exe` switches (#113).** `detclock.c` and `d3d8shot.c` compute `ExeDelta = loaded_exe_base
  - disk_ImageBase` from `GetModuleHandleA(NULL)` and the exe's on-disk PE `OptionalHeader.ImageBase`, logging the
  delta when nonzero, and rebase every `client.exe` virtual-address switch (`D3D8SHOT_BARRIER_LOADER`,
  `D3D8SHOT_BARRIER_EXIT`, `D3D8SHOT_BARRIER_RELEASE`, `D3D8SHOT_CLOCK_NOADVANCE`, `D3D8SHOT_CLOCK_REBASE`,
  `D3D8SHOT_CLOCK_LOADPRESENT`, `D3D8SHOT_LODTRACE_AT`, `D3D8SHOT_DRAWTAG_SKIN`, `D3D8SHOT_DRAWTRACE_PEEK`, and the
  `D3D8SHOT_STATEHOOK` statics and vtables in `d3d8shot_state.c`). When `ExeDelta == 0` (non-ASLR retail, client-exact,
  or `/DYNAMICBASE:NO` builds), every address is bit-identical to before.
- **`relocated`** in `per_module` compares the module's base with the ImageBase in its file on disk. ASLR rewrites the
  in-memory header's to the random base, so the header in memory cannot tell.
- **The real test.** `test_detclock_modules.py` runs `modprobe.exe` (`tools/harness/modprobe.c`), a D3D8 program
  built with the proxy by `run_reference.py build`, under the proxy on the virtual clock. Its DLL `modprobe_dll.dll`
  calls GetTickCount and Sleep. The DLL is loaded three ways: at its file's base, relocated by a reservation of that
  base, and with the DYNAMIC_BASE bit set (ASLR). All three show the DLL's calls in `per_module` and by `ra_where`,
  and the same frame hashes. The test is skipped without the build.

Two runs compare with `python tools/harness/detcensus.py shots A B` (every shot's draw log and pixels) and their
`input:` lines of `d3d8shot_stamps.log` without the tick column. `_det_input.scn` is the control (login screen and
account pages). The first login page's backdrop picture differs run to run with equal draw logs (frames 4650 / 4700,
schedule on or off; 2026-12-16, not attributed), so its pixels do not compare there yet:

    D3D8SHOT_CLOCK=virtual D3D8SHOT_BARRIER_LOADER=94A070,C01280 python tools/harness/e2e.py run _det_input --retail --instance X

Exact for waits on the proxy's own lines and, with `--testserver` (the network gate, docs/test-server.md section 9),
on the test server's log: such a wait is anchored at the last frame the client presented before its reads saw the
line (detnet_gate.txt). A wait on antprox.out or messages.log is rounded up to a multiple of `ENB_E2E_FRAME_Q` (60)
frames: antprox's answers are not held to a frame.

## Movie decoders (`bikref.py`, `bikdump.c`; test-plan C16, MV-02)

`bikref.py compare` decodes every `.bik` through the game's binkw32.dll (read in place; the 32-bit helper
`bikdump.c`, built with MSVC x86 into `build/bikdump/`) and through ffmpeg, and writes a report and a frame-hash
manifest into `.work/movie/` (not committed). `bikref.py check REFERENCE CANDIDATE` holds a native decoder's
manifest (the same JSON; the module's docstring has it) against Bink's with no Bink present. Needs numpy for
`compare`. The report sets no threshold.

**Measured (2026-12-22, ffmpeg 9.0.1, binkw32.dll `8a7afe9b…f647`),** `EB_Sizzle.bik` (1152 frames) and
`eb_ws_logo.bik` (91), both 800x600 at 15 fps:

- ffmpeg's decoded Y, U and V planes equal Bink's own on every frame; frame counts equal; packet times are n/15.
- Bink's 32-bit output is one function of (Y, U, V), chroma replicated over its 2x2 block, no dither. In integers,
  with `T(x)` = x / 32768 truncated toward zero, each chroma term on its own (`bikref.bink_rgb`):
  `yt = (max(0, Y-16) * 38154) >> 15` (no clamp at 235), `R = yt + T(52299 (V-128))`,
  `G = yt - T(12837 (U-128)) - T(26639 (V-128))`, `B = yt + T(66101 (U-128))`, each clamped to 0..255. 565 is its
  truncation (`R>>3, G>>2, B>>3`), which is what the client uploads. The planes of this DLL lie Y, Cr, Cb.
  `bikref.py prove` drives the DLL's converter over synthetic planes: equal in 32-bit and 565 for all 2^24
  (Y, U, V), in four layouts (every Y at each place of the 2x2 block). Proven for the path this DLL takes on this
  machine (MMX); the tables `_YUV_init` also builds have the same constants but clamp luma at 235.
- ffmpeg's own `bgra` / `rgb565le` output is not Bink's (worst frame 44.1 dB, up to 19 of 255; 565 34.51 dB (`EB_Sizzle.bik`)).
- Audio (RDFT, 44.1 kHz stereo): Bink 3386880 samples a channel, ffmpeg the same, offset 0, SNR 70.96 dB after
  rounding to 16 bits; 61 samples (at 51.59 s) differ by more than one step, up to 951. `eb_ws_logo.bik`: ffmpeg
  268800 samples against Bink's 267540 (1260 more at the end), offset 0, SNR 66.01 dB, 28 over one step, up to 1229.

## Machine config and the baseline store (`machine.py`, `baseline.py`; test-plan C1)

**`machine.py`** holds every path the harness reads outside the tree: `client_data` (ClientPOC), `ea_data`
(ClientPOC_EA), `retail_install`, `antprox_dir` (the proxy's folder: the store's `tools/antprox`, default
`<baselines>/tools/antprox`), `antprox` (the proxy of `--live` runs and of the `--front antprox` experiment:
`<antprox_dir>/antprox-rs.exe`; without the folder it falls back to AntaresProxy-Rust's `target\release`, and
machine.py's printout says so; the keys `antprox_replay` and `antreplay` of the `/REPLAY` runs are retired with
antprox 1.3.0, RS55: an old machine.json that names them is read and ignored), `net7_bin`,
`baselines` (the store's checkout), `n7trace` (the build that decodes a capture for `tools/testserver/replay_from_trace.py`
and `world_from_trace.py`: `<baselines>/tools/n7trace/n7trace.exe`, the retired C# AntaresProxy's build, needs the .NET 10
runtime; `N7TRACE` names another; an old `captures` key in a machine.json is read and ignored), `recordings` (the recordings folder:
the test server's replay scenarios are built from it; default `<baselines>/inputs/captures`, the store's copy of the
replay set), and `label` (this
machine's name in the store, default a slug of the GPU's name). Each key: its environment variable
(`ENB_CLIENT_DATA`, `ENB_EA_DATA`, `ENB_RETAIL_INSTALL`, `ENB_ANTPROX_DIR`, `ANTPROX_EXE`, `ENB_NET7_BIN`,
`ENB_BASELINES`, `N7TRACE`, `ENB_RECORDINGS`, `ENB_MACHINE_LABEL`), else the config file (`ENB_MACHINE`, else `~/.enb/machine.json`; `machine.example.json`;
relative paths are relative to the file), else a default beside the main checkout (a worktree's `.git` file is
followed to it). `python tools/harness/machine.py` prints each resolved path, its source and whether it exists.
clientrun.py, e2e.py and run_reference.py take their paths from it. (`tools/re/roots.py` still names the
build-side roots: EA, SDK, references.)

**`baseline.py`** keeps retail runs (the oracle), and frozen builds of a reimplementation beside them, in the private store `Open-EnB/baselines-det` (README there: layout, LFS, the
rule: observations and run inputs only, never the game's files). Its runs are taken under `--det` against the test
server and are exact. The older `Open-EnB/baselines` holds real-clock runs (Net-7, antprox), which are not comparable
with them; no tool reads it unless `--store` or `ENB_BASELINES` names it.

```
python tools/harness/baseline.py capture --set default --alone _det_idle _det_login _det_input ts_charselect ts_charcreate ts_account --parallel 10
python tools/harness/baseline.py capture NAME... [--runs 2] [--parallel N] [--retries 1] [--instance bl] [--allow-dirty]
python tools/harness/baseline.py capture --exe PATH NAME... | --set SET      # another build, in ours-mode
python tools/harness/baseline.py capture --exe PATH --binding native --undeclared draw --set SET      # a native client
python tools/harness/baseline.py verify [NAME...]            # every stored file against its SHA-256; exact.json
python tools/harness/baseline.py verify --exact --run RUN [--set SET] [--client C] [--env E]    # a run against the store
python tools/harness/baseline.py verify --exact --run RUN --set SET --client C --split-at GLOBAL_CONNECT   # the network layer split, network.ini / auth.ini loads listed (below)
python tools/harness/baseline.py list
python tools/harness/baseline.py inputs [SET...] [--write] [--save-db] [--apply-db]   # the run inputs
```

**`capture` (the deterministic method, gate G1).** Build first (`run_reference.py build`, `audiolog.py build`,
`tools/testserver/run.py build`) and commit the harness: `capture` refuses a build that is older than its sources or
missing (`builds.py`, which `python tools/harness/builds.py` prints; issue #21) and an uncommitted `tools/`. It runs
`e2e.py --det --audio --retail --testserver S` (with `capture --exe PATH`: `--exe PATH` in place of `--retail`) for every run, S from `DET_SERVERS` (the default set and `_det_*`:
`replay`; `ts_charselect`, `ts_charcreate`: `charselect_two`; `ts_account`: `jupiter_karen`), and the fixed frames of
a scenario's `frames:` header. A unit is one scenario, or with `--set` a set's scenarios in one client session a run
(none named: e2e's default set without the `ts_*` scenarios, the 26 the recorded playback serves;
`SESSION_OWN` scenarios are units of their own). Up to `--parallel` runs go at once,
each in a slot of the client lock with an instance and a test server of its own. A run that did not PASS in one
session, or that let real time in (detrun's health counts), or whose draw logs are not format 2, is not used and is run
again (`--retries`; the manifest's `reruns` names each). The runs of a unit are compared with zero tolerance, every pair; only when all are SAME are they
stored, and the stored copies are compared again. **A difference is reported and nothing of that unit is stored**; the
runs stay in `<store>/.staging/` to be read.

**`capture --exe PATH`** stores a build other than retail, under the same rules: the build is compared with itself,
so no declared deviation applies. The exe must be one `clientrun.window_tag` names (client-exact, next-transitional, next-transitional-x64,
next-portable; not retail), its det switches must derive (`detswitches.py`, from the `.map` beside it), and a
`REVISION.txt` beside it is recorded, and so is every DLL beside it (below, `client`). **The client id** is `<kind>-<first 8 hex of the exe's SHA-256>` for an exe with no DLL beside it, as it always was; with DLLs, the first 8 hex of the SHA-256 of `exe <sha>` and one `<name, lower case> <sha>` line per DLL in name order (`baseline.client_id_hash`), so a rebuilt `enb_vfs.dll` beside an unchanged exe is another client. `verify --exact` reads the stored client's `client.dlls` and the run's (e2e.log's `exe DLLs` note): when they differ it says `DLLS DIFFER` (first line and summary); the build guard prints the DLLs beside the exe and reads `STALE BUILD` when they are not the ones the run laid. **Comparing:** without `--client`, `verify` compares with the retail baselines
only (none: `no stored retail baseline; give --client`), a stored run of a build of ours as `--run` too (only a
stored retail run's own client is taken from its manifest); a stored build is compared with when named
(`--client next-transitional-<8 hex>`). Declared deviations (`deviations.py`) apply between a stored build of ours
and retail or client-exact as between two runs, never between a build and itself.

**`capture --exe PATH --binding native`** stores a client that runs without the proxies (`-HARNESS`). Its layers are the
ones its `contract.json` declares (contract C-DCL-1), and an undeclared layer is never compared, so a run is usable only
when it declares every layer (`baseline.STORED_LAYERS`) but those named with `--undeclared`, a named one is really left
out, and a declared state or audio log is there. (EnB-Next's client declares `audio` only with `ENB_DECLARE_AUDIO=1` in
the environment; without it the run is refused, not stored with a layer less.) Unless `draw` is named with
`--undeclared`, the capture sets `ENB_SEMDRAW=2`, and every shot and fixed frame must have its semantic draw log
(`sem_NAME_FFFFF.json`, contract C-DRW-2): of that shot and frame, whole, with at least one draw, the all-state keys and
the record beside them (`unlogged`, `ops`, `errors`). A run with a gap is refused, and so is one with a scenario that
takes no shot (fixed frames count only for a session of one scenario). The logs are stored gzipped (`.json.gz`) and compared by `semdraw.py`'s exact
rule; only its SAME passes (its INCOMPLETE and PARTIAL read NOT COMPARABLE here), and against device draw logs the layer reads `draw: NOT COMPARED`. One texture's hash may differ
and still be SAME: the ground of `surface_2409`, only between two hashes of one client's calculated list, and never silently (`groundb30.py`). The capture sets `ENB_STATE_LOG=1-1000000`
itself: without it only the shots' frames get a line, and a run whose state log lacks a frame from 1 to the last
scenario's `frame_end` is refused. So is one without the files its health is read from (`detclock.json` with the barrier
counts, `detclock_frames.txt`, `detnet.log`, `d3d8shot.log`, `testserver.log`), or with one of them empty, and runs whose binding or layers are not those of the runs
the store already holds for that client and scenario or set (the folder does not name the binding). Only the test server's build must be
current: no proxy is loaded. To compare a later run with a stored one, set `ENB_STATE_LOG=1-1000000` for it too. A
declared state log is stored as
`state.jsonl.gz` (29 MB become 0.5 MB) and compared like the raw one. No det switches are derived: the client has its own
clock.

A stored run is `runs/<client>/<env>/<scenario or set>/<UTC YYYYMMDD-HHMMSS>/` (`<client>` `<kind>-<8 hex of the
exe's SHA-256>`, kind `retail`, `client-exact`, `next-transitional`, `next-transitional-x64` or `next-portable`; `<env>` `<label>-<W>x<H>` from the shots): e2e.log, events.log, testserver.log, d3d8shot.log,
d3d8shot_stamps.log (each proxy line with its frame), detclock.json, detclock.log, detclock_frames.txt, detnet.log,
camera.txt, messages.log, contract.json (a client that writes one), state.jsonl.gz (a native run that declares `state`), sem_*.json.gz (one that declares `draw`), audio-NAME.json, result-NAME.json, the shots and their draw logs, packets.json and
`manifest.json`:

| Key | What |
|---|---|
| `method` | `det` |
| `client` | the tag and the exe's SHA-256; with `--exe` also `file`, `map_sha256`, `revision` (REVISION.txt's text, null without one or when it is blank) and `dlls`: `[{file, sha256}]` of every DLL beside the exe that the run copied into its instance (`clientrun.exe_dlls`; `[]` for none), so a stored run names every binary it ran |
| `native` | `--binding native` only: `declared` and `undeclared`, the layers of the runs' `contract.json`, and `state_range`, the capture's `ENB_STATE_LOG` (null: `state` not declared). Its `health.device_lost` is a count only when the client's d3d8shot.log says `device loss: logged`; without that line the build does not log a lost device, and the key is null (not measured). Such a run has no `event_log` and no `det.switches` (the proxies' notes), and `det.drawlog_format` is `enb-semdraw 1` when it declares `draw`, else null |
| `renderer` | `--binding native` only, for information, compared by nothing: `driver` (`direct3d12`, `vulkan`), `card` and `version` as the client names them in its `ENB_DIAG_LOG` (`SDL_GPU: ...`; capture sets the key and does not store the log); `unknown` when it does not, or when its lines differ |
| `reruns` | what was wrong with each run of the unit that was run again (empty: none) |
| `data` | the data id: a hash over (path, size) of the data root plus the content of files up to 16 KB |
| `contract` | `version` (1.1), `tag` (`contract-v1.1`), `tag_commit`, `document_matches_tag` |
| `testbench` | the harness commit and dirty flag |
| `builds` | `d3d8`, `mss32log`, `testserver`: the binary's and its sources' SHA-256 (the test server's also the EnB-Next commit); a native run: `testserver` alone, it loads no proxy |
| `proxy` | `d3d8_sha256`, `mss32log_sha256`, `testserver_sha256` |
| `server` | `mode` testserver, the server `scenario` and its file's SHA-256, the recordings set's hash |
| `det` | the switches line, the fixed `frames`, `drawlog_format`, the run's `health` counts (all 0), `parallel` |
| `event_log` | `file_probes`: whether the log holds the proxy's `CreateFileA` probe lines, with their count and the failed ones |
| `settings`, `machine`, `resolution`, `enb` | the registry and ini hashes, the GPU, driver and OS, the EnB commit |
| `scenario_files`, `files` | SHA-256 of the scenario's files and of every stored file |

**How many at once: 10** on the development machine (RTX 3060 Ti, measured 2026-12-16). The lock's default is 4
slots, so set `ENB_CLIENT_SLOTS=10` in the environment of every process that takes the lock (all holders must agree
on N) and pass `--parallel 10`. At N=8 and N=10, 14 runs (the default set twice and twelve short ones) took 599 s of
wall time, the length of the longest run; the clients' working sets together stayed under 1.2 GB with 10 GB or more
free, the machine's CPU averaged 21-29 % (peaks to 100 %), and no run had a barrier timeout, a lost gate byte, a late
step or a given-up hold. Nothing above 10 was tried. Watch detrun's and capture's health lines: a count above 0 means
real time got in, so go back to the last N that was clean.

**One reorder the exact compare accepts (#37, 2026-12-17):** the skin renderer's block of a draw log (consecutive
draws the proxy tagged `"skin":1`, made from inside `DX8SkinFVFCategoryContainer::Render`, `D3D8SHOT_DRAWTAG_SKIN`;
each also an opaque, Z-writing DIP triangle list of FVF 0x252, stride 44, the identity world, under one 3D scene
camera) may hold its draws in another order when they are the same draws, each equal in every field and bit
(`skin_block_reorder`; untagged logs, every stored run among them, get no reorder): the client puts a skin mesh's polygons into a
texture category by a material CRC that hashes heap pointers, so the station avatars' skins come in one of two
orders. The line says so (`skin draw order (#37): bought: 5 skin draws in another order`); pixels are exact as ever.
A change to the rule goes through the same review as `pktmask.MASKS` (docs/determinism-census.md, "The station's
skin draws").

**The client's key exchanges** (contract O-NET-1; 2027-01-01): the test server logs the bytes of each one
(`key exchange done`, the global connection's; `handshake done`, a master's or sector's), but not as a message, so until then a
wrong key byte passed the exact comparison. `key_exchange_diff` compares them per scenario: number, order, connection and every
byte, no mask. The DIFF line names the byte positions, never the bytes. The summary says `N key exchanges equal`, or `key exchanges:
NOT COMPARED` with the reason: no `testserver.log` or no `events.log`, a server that logged no key bytes, or exchanges that
differ (the note says how) between sessions that ran other scenarios before this one: the client's random draws follow the
session's clock. Only completed exchanges are compared: the server's other `--` lines (waiting for a handshake, a rejected
datagram, a failed exchange) are no messages either and stay uncompared, as before. `compare-runs --exact` and
`verify --exact` both do it; with `--split-at` the exchanges before the split are listed with the other lines there.

**No noise.json.** An exact run has no spread to learn, so a tolerance over it would only hide a difference. In its
place each `--det` folder has `exact.json`: every stored run against every other, per scenario, with the compare's
line. `verify` fails when it is missing, does not cover the stored runs or holds a difference, so a retail run that
stopped reproducing shows without the game. `verify --run` on a `--det` store compares exactly (`verify --exact`); a run
that was not taken under `--det` reads NOT COMPARABLE.

**Recordings that are no reference any more.** When a store PR replaces some scenarios of a client under another client name, the
old folder keeps its runs and gets a `replaced.json`: `{"by": "<client>", "why": "<cause>"}`. `verify --run` then refuses that
folder for every run (NOT COMPARABLE, exit 2, naming the new client), so a build that lost the change cannot pass against
the old recording; `ssim.py compare` and `audio3d.py compare` refuse it too. A mark in a set's folder refuses the whole set. `verify`
without `--run` checks that the store holds the folder named in `by`. `list` shows the mark, `compare-runs` still reads the runs. A mark that cannot be read refuses too.

**The split comparison (`verify --exact --run RUN --split-at GLOBAL_CONNECT`).** An opt-in for a change that only touches what
comes before the client's GLOBAL_CONNECT (EnB-Next phase 3 A2: the sign-in is a POST and a ServerInfo request, two `load:`
events go). It is not a full comparison, and its RES line says so: `... run=<folder> split=GLOBAL_CONNECT pre=<n>`, `n` the most
differences listed against any one stored run. Without the option every output is as it was. Only `verify --exact --run` takes it
(not `compare-runs`, not `verify` without `--exact`).
- **The network layer is split.** The split point of a run (`splitgc.py`; one session folder) is the first message in its
  `testserver.log` that the client received as GLOBAL_CONNECT, found with the network comparison's own parser (anchored on the
  message, never a substring of a diagnostic line), its line number `#N` and its virtual ms `t=` (the TestClock's, the same in
  every run of a deterministic session). Messages before line `#N` are listed, not judged: the server log's lines up to it, address
  masked as `logcmp.py` masks it, `t=` and `#N` left out, a line diff. The line and everything after it are judged as always (the
  scenarios' messages from `#N` on, by each run's own line numbers; same masks and declared deviations).
- **The events layer is judged whole** (load events, probe lines, anomalies, by absolute frame, no cut), but for exactly two kinds
  of event, listed instead of judged wherever they fall: the `load:` events of `network.ini` and `auth.ini` (the INI reads A2
  removes; a pre-A2 build re-reads `auth.ini` on every ticket fetch, so a scenario with a second login has one after the
  GLOBAL_CONNECT). They are matched by the file's base name, case-insensitive, only as `load:` events, on either side
  (`loadevents.SPLIT_EXEMPT`); a probe line of those files, or any other event, is judged, and a differing frame of any other
  event is a DIFF.
- **The sign-in's HTTP lines are listed wherever they fall** (contract O-NET-1: a second login or a renewal brings them after the
  GLOBAL_CONNECT): every line of the server log on an `auth#N` connection (connected, received, sent, closed; `AuthLogin` GET or POST,
  `ServerInfo`, the renewal), matched by the log's anchored line form (`auth#<n>` right after the `#N` column, then `<-`, `->`, `--`
  or `:`; `splitgc.auth_line`), never by substring: a line on another connection that merely contains `auth#1` is judged. After the
  split they are cut out of the judged messages and listed as a line diff of the two runs' auth lines (`network (auth connection,
  after the split) only in the ...`), in the same `split-pre-<ref>.txt`, counted in `pre=` (no separate `http=`). A message on
  any other connection after the split is judged exactly as before. A `#N` that appears on more than one server-log line, when any
  of them is an auth line, makes the scenario NOT COMPARABLE (`duplicate line number #N`): a number that is not unique is never exempted.
- **Every other layer** (shots, draw logs, audio, database, verdict, crash) is compared over the whole scenario as always.
- **The split frame F** is the first frame whose clock has reached `t` (C-STA-2: frame f runs at the clock after frame point f - 1's
  step, `detclock_frames.txt`, floor ms; one record per frame from 1 through F, no gap). It is only reported on each line (`at frame
  F (the reference G)`); nothing is cut by it.
- **Listed, not a DIFF:** the lists go in `<run folder>/split-pre-<reference run>.txt` with the two split points and the count, and
  a line in the output. The file is never written into the store (a destination that resolves into the store's checkout or
  `machine.py` baselines, through `..`, a manifest or a junction, goes to `.work/split-at/` instead).
- **NOT COMPARABLE, never SAME:** a run (or the reference) without a `testserver.log`, a client GLOBAL_CONNECT message in it, an
  `events.log` that holds that message, or a `detclock_frames.txt` that is whole up to F. The scenario line reads `NOT COMPARABLE
  split=GLOBAL_CONNECT: <why>`, the RES line `exit=2` and `fail=[<scenario>:NOT-COMPARABLE]`.

**What a line names.** A DIFF line names every layer that differs from the stored run it reports against, every shot and
draw log that differs (the first in full, the others by name; the first difference inside each layer or file), and the
layers and audio values that were not compared. Pixels that differ under `e2e/shot_mask.txt`'s rectangles are not judged, but never silent:
the scenario's line, SAME too, says `masked pixels differ (shot_mask.txt; not judged): shot browser_credits 32552 px in
80,256-1200,896`, a total line names the scenarios, and `verify --exact`'s RES line has `masked-pixels=<scenarios>`. A difference under the
mask against another stored run than the reported one is said with that run (`against RUN: ...`), and so is a shot that differs from it. The rectangles count only between
two different clients, or when the harness can't name a run's build. Between two runs of one client (the same kind in both:
`retail-ea` and `retail-net7` are one) every pixel is judged.

**The file layers (contract 1.2 section 13.5).** `verify --exact` and `compare-runs` compare each scenario's file
events too (`baseline.file_layers`, `loadevents.compare_files`). A scenario's frames run from its result line's
`frame_start` in e2e.log (the schedule's frame when it began, the previous scenario's `frame_end`) to the next
scenario's; a scenario without one (its client died, or no frame schedule) starts at the first frame its steps fixed
(an input's `frames N-`, an anchor, a quiet, a shot, a frame pilot's mark or pose). The session's first scenario starts
at frame 0 and also takes the real-time threads' frame-less loads. Two layers:
- **Load events** (O-EVT-1): per frame, as multisets. A binding (a) run's events are derived from its CreateFileA
  lines (`loadevents.py`, SIZE and HASH from the game data). A binding (b) run, one whose log holds a `load: ` or
  `write: ` line, contributes its own lines. SRC is compared when both runs are one build kind (`retail`,
  `client-exact`, `next-transitional`; its 32-bit and 64-bit builds count as one: O-EVT-2); otherwise the cross-client key is used.
- **Probe lines**: for two binding (a) runs, the CreateFileA lines per frame as well. This is stricter (retail's
  search order) and is reported apart. For a binding (b) run the line reads `probe lines NOT COMPARED (binding (b)
  ...: O-EVT-3)`.

A difference in either layer makes the scenario DIFF. The SAME line names both layers (`load events equal (929, with
SRC; derived / derived), probe lines equal (14829)`); `verify --exact` adds any other stored run's NOT COMPARED note
(`against RUN: ...`). The stub log's opens are no events (C-EVT-1). A derivation anomaly (a `!` class of
`loadevents.py`, in the scenario's frames) is a difference; each `abs:` occurrence is a note on the line (O-EVT-1:
compared by its last component). A stamps file in one run only (`file layers: d3d8shot_stamps.log missing in the
second run`) or a Git LFS pointer (`run git lfs pull`) is a difference; none in either run, or a session without one
file event, reads `file layers: NOTHING COMPARED (...)`: a difference too, never SAME (C-DCL-4). A scenario with no
file event in its own frames, in a session that has some, is compared (equal when both have none).

**The old method (`capture --live`).** The local Net-7 server through antprox on the real clock, judged by the runs'
spread (`noise.json`): still the way to take a live set until it moves to the test server. It needs `--store` naming a
store of its own (never the `--det` store). The rest of this paragraph and the next describe it.

`capture --live` runs `e2e.py --retail --keep --out <store>/.staging` once per run and scenario (each scenario its own
client, scenario after scenario; until `--runs` PASS runs or more than `--retries` failed ones). With `--live` it
first puts the store's database state back (`inputs/db`, below; in place through Net7.exe's control port, under a second; restarted instead with `ENB_NET7_RESTART=1`, about 6 s)
before every run, unless `--no-db-restore`; `--restart` restarts Net7.exe for it before every run instead (also with
`--no-db-restore`: a restart without scripts), the default when a named scenario is a space one (`sp_*`: MOBs, asteroids
and spawned mobs stay in the server's memory across an in-place restore; `--no-restart` overrides). The manifest's
`server` records what was done: `mode` (live / replay), `restore` (`in-place` | `restart` | `none`), `seconds`,
`db_scripts` (one SHA-256 over the applied scripts' paths and hashes), `status` (the control port's STATUS line after
it), `control_port`, `failed` (a script that failed: the run then stops), with `db.restored_before` as before; a
set's manifest also has `session_seconds`. It stores each PASS as `runs/<client>/<env>/<scenario>/<UTC YYYYMMDD-HHMMSS>/`
(`<client>` `retail-<8 hex of the exe's SHA-256>`, `<env>` `<label>-<W>x<H>` from the shots) with e2e.log,
events.log, antprox.out, d3d8shot.log, camera.txt, messages.log, result-NAME.json, the scenario's shots, a
`packets.json` (messages.log as it is up to 1 MB, `MESSAGES_RAW_MAX`; a larger one, a space session's 49-58 MB of
effect_description.cpp's three asserts a frame and frameint.cpp's frame-rate line, is stored filtered by
`filter_messages`: the frame-rate lines dropped, an assert repeated since the last other line folded to one
`[repeated N x]` line, cut at 4 MB, `MESSAGES_MAX`: 48.8 MB -> 0.3 MB; the full log stays in the e2e session folder in
`.staging`, and the manifest's `messages_log` gives its size, SHA-256, lines and what was dropped, folded or cut;
packets.json is e2e.sent_packets) and `manifest.json` (client SHA-256, data id: a hash over (path, size) of the
data root plus the content of files up to 16 KB; the client's registry settings, read only: HKLM's 32-bit view
and UAC's VirtualStore copy that a run reads; the instance's `Data\client\ini` hash; resolution, GPU, driver, OS;
the d3d8 proxy's SHA-256; antprox's file name, `/DESCRIBE` version and SHA-256 and `antreplay` (`used`: false,
no name, version or SHA-256, since antprox 1.3.0, RS55: it starts no replay server; the older manifests that name
antreplay.exe and say `used`: true for a replay run still load); EnB commit and dirty flag;
the scenario's files' SHA-256; the server mode, with `server.db.restored_before` (each restored script's
SHA-256) for a live run and `server.recordings` (the folder, its set hash, whether it is the store's copy) for a
`--det` capture (and in the older replay runs); every kept file's SHA-256 and size), then rewrites the scenario's
`noise.json` (every stored run against every other, raw `shot_diff`, no shot mask: differing cells and mean per
pair, the max per shot; whether packets and verdicts were equal). A failed run is reported and stays in
`.staging`. `verify` needs neither the game nor Windows; a file still a Git LFS pointer is reported as "run git
lfs pull". `verify --run` (an e2e session folder, the e2e `--out` folder: the session folders of its newest run, a
fresh one after each failure; folders joined by `,`, an e2e `--manifest` file or a stored run): verdict equal,
packets equal to at least one stored run's, each shot's differing cells against its best-matching stored run at most
the noise max; one SAME / DIFF line per scenario, then every scenario not compared and why (left out by NAME
arguments; a stored set's the run has no result for: `SKIP` under `--set`, exit 1). **Stale builds:** for a run of
our build (e2e.log's session line names the exe; a retail run is exempt) it first prints the exe's link time (the PE
header's TimeDateStamp, else the file's mtime) and SHA-256; when a commit touching the client's sources is newer
(`CLIENT_SOURCES`: `app` and every other top-level folder the client links from: `binkmovie`, `libs`, `programs`,
`stubs`, `ww3d2`, `wwaudio`, `wwdebug`, `wwlib`, `wwmath`, `wwsaveload`, `wwshade`; `git log` in the tree baseline.py
runs from), the first line is `STALE BUILD: exe linked <time>, sources changed <time> (<n> commits since)` and verify
exits 2 unless `--allow-stale` (the line is printed either way). An exe named but missing counts as stale.

**Sets** (the user, 2026-11-25): `capture --set SET [NAME...]` runs the scenarios (none named: e2e's default set,
`e2e.scenario_names`) as ONE e2e session a run, the way e2e runs its default set: one client, the login once, each
later scenario its own steps; three runs are three client launches. Scenarios that need a session of their own
(`SESSION_OWN` in baseline.py: `sb_emote_dock`, which starts in the hangar the login leaves the character in and ends
docked there again, while every other station scenario's own steps start and end in the concourse: after it,
sb_buysell's first walk hits a wall; `sb_manufacture_make`, which after sb_buysell in one session never sees
`sent ITEM_BASE` at step 84 and passes alone) are taken out of a set and captured alone, each in its own scenario folder. A run is stored only when every scenario
passed in that one session (e2e starts a fresh session after a failure: such a run is reported and left in
`.staging`), under `runs/<client>/<env>/<SET>/<UTC run>/`: one session's logs, every scenario's result, shots and draw
logs, `packets.json` {scenario: packets}, and a manifest with `set`, `order` (the scenarios as run) and `scenarios`
([{name, verdict, failure, shots, drawlogs}]). Its `noise.json` is keyed by scenario, then shot (`scenarios`), with
`order_equal`. A scenario captured alone keeps its own folder (the earlier runs stay valid). `verify --run` finds each
scenario of the run inside the stored folders (`dir_scenarios`): a run of several scenarios prefers a set that ran
it, a run of one its own folder, `--set SET` names one; it says when the scenario ran after a different one than in
the stored run ("scenario order differs": state carried from the scenario before can explain a difference; "a
fresh session" when e2e restarted the client before it). **Such a scenario is `NOT COMPARABLE`, not DIFF, when only
its packets, shots, draw logs or audio differ** (2026-11-25: the scenario before changes texture address modes, the
draw order and matrices, retail against retail too: pda_faction alone against the default set read DIFF on retail
itself); the line lists what differed and says to compare a run in the stored order. A verdict that differs or a shot
missing on either side stays DIFF. **`RETAIL-UNSTABLE`** (2026-11-25 evening, coordinator call c2; never SAME, never
folded into a pass, no tolerance widened): a scenario whose only differences are where the stored retail runs
disagree among themselves, leave one out (as `.work/cs/loo.py` measured: station 3D audio identical in 0 of 9 retail
runs). Audio (`audio_stability`): per sound family (`audio_family`: the file name with each digit run as `#`, so the
client's random variants share one: the space music TerranWander07-2 / 01-5, sfx_foot_glass_N; a set the client
draws from by its own code is one sound whatever the variant (`AUDIO_RANDOM_SETS`, with its evidence: the login
greeting 1492_00_323Se / 324Se / 325Se, 0x5ADA50's `ReturningUser%d` by `time(NULL) % 3`), so a run that drew
another of them matches, in noise.json's strict sequence too; samples the log gives only as hash:size are named first from the client data's files and mixes,
`name_samples`, audiolog's cache), the `m` / `t` events of its streams or 3D samples (`KIND FAMILY`): a family whose
events in the run match no stored run's is weighed by its shape (events and loops): the same shape as a stored run,
only another variant played, RETAIL-UNSTABLE when the stored runs' variants fail leave one out, else DIFF (retail
always played that one); another shape, RETAIL-UNSTABLE when the stored runs' shapes fail leave one out, else DIFF (a
family no stored run has: DIFF); every family matching but the interleaving differing: RETAIL-UNSTABLE only when the
stored runs' whole sequences fail leave one out too. The line names the scenario, the families and the run's variants. Draw logs (`drawlog_stability`, per shot): each stored run's log against the
other stored runs' (their own noise); a run's DIFF is RETAIL-UNSTABLE only when every reason it failed for
(`drawlog_verdict`'s REASONS: `states:FIELD`, `states:new STATE`, `textures`, `draws`, `cams`, `worlds`) is one a
left-out stored run fails for too; a DIFF says which reasons retail's own runs show. With one stored run nothing is
measured: DIFF. Packets (`packet_verdict`, brief CS3, c9): a run's packets equal to no stored run's are weighed by
the kinds of difference (`packet_reasons`: `count:NAME` sent another number of times, `size:NAME` in sizes the other
lacks, `order` the rest the same in another order); RETAIL-UNSTABLE when against some stored run every kind is one a
stored run shows against its nearest other stored run, leave one out (`packet_stability`: sp_combat's random loot,
the number of INVENTORY_MOVE takes; the job board's list), else DIFF with the kinds against the nearest stored run
and those retail's runs show. Shots and 2D counts are not covered: a shot keeps its stored noise max (DIFF as
before). Exit codes: 0 every scenario SAME,
1 any DIFF (or a `--set` scenario missing), 2 a stale build, 4 no DIFF but some RETAIL-UNSTABLE, 3 neither but some
not comparable; the count line says how many of each. Tests: `test_baseline.py` Audio / DrawLogs `retail_unstable`. A live
set restores the database state once a run, before the session.

**Draw logs** (test-plan C3; d3d8shot `D3D8SHOT_DRAWLOG`, above): a stored run keeps each shot's
`shot_NAME_NNNNN.json` (manifest `drawlogs`: [key, file]). `noise.json` gives each shot a `drawlog` entry: the runs,
whether their logs are `identical` (all but the frame number), the draw count range, the `varying` fields, the
largest number of draws without a partner, `matrix_spread` (view, proj, world, sets: the largest element difference
between two runs) and the file sizes. The compare (`compare_drawlogs`): each draw flattened to fields (`call prim
prims verts stride fvf`, `tex0.*` / `tex1.*` the texture's parameters and hash, `rs.NAME`, `ts0.NAME`, `ts1.NAME`), the
two logs' draws aligned on (call, prim, fvf, stride) with difflib so one draw more does not shift the rest, then
field by field (floats from their bits when both logs have them, format 2 above); matrices within `DRAW_MATRIX_SLACK` (1.5) times the stored spread plus `DRAW_MATRIX_FLOOR` (1e-4).
`verify --run` per shot: SAME when equal to a stored run's log or different only in fields and draw counts the stored
runs vary in themselves; else the multiset compare below decides, and a DIFF gives the counts, the first differing
draw and its fields (`N fields differ in M of P paired draws`), the matrices out of tolerance, then the multiset's
reasons. A run stored before the draw log (2026-11-24's) reads "no draw log stored", not a failure.
**The multiset compare** (2026-11-25, `multiset_verdict`): a moving scene (a playback's asteroids switching LOD,
ships reordering the draws) reads as DIFF in order although every state, texture and object is there, so a shot the
ordered compare fails is compared again as a multiset, against the stored logs themselves (not noise.json): each
draw's state is every flat field but `prims` / `verts` (the LOD); a state of the run no stored run has passes when
its nearest stored state (fewest fields apart; the same call, primitive, FVF and texture sizes first) differs only
in fields that differ so between two stored runs (the same the other way for a stored state the run lacks); each
state's draws are paired with the stored run's, the same LOD first, nearest by world translation, and a pair is out
when its world differs by more than that stored draw's own spread over the other stored runs (x `DRAW_MATRIX_SLACK`,
plus the floor); the draw counts per state (summed differences) and the set of textures may differ from the nearest
stored run as much as two stored runs differ (the counts x the slack); the number of draws out of their spread, of
those the draws still in every stored run, and the frame's views and projections may be as large as a stored run's
own against the other stored runs (leave one out: a playback's objects and second camera move by the shot's timing,
so retail has draws out of the spread two of its runs measure: 54-227 at play1's 50-55 s, against ours' 31-33); each
measure against the stored run nearest in it. SAME that way reads `draw logs K of N the same (M as a multiset)`.
With one stored run the multiset must be equal. Tests: `tools/test_baseline.py` DrawLogs.

**Audio** (test-plan C2; `capture` runs e2e with `--audio` unless `--no-audio`): the session's `audio.jsonl` is cut
per scenario by the results' `tick_start` / `tick_end` (e2e.py writes GetTickCount at a scenario's start and end; the
log's `tick` is the same clock): a scenario gets every event after the previous scenario's end up to its own (the first
one the client's start and the login too; what follows the last end is left out). **The cut** (2026-11-25 evening,
c3): e2e also writes `tick_input`, the tick of a scenario's first input step; with every later scenario's
`tick_input` in the results (`audio_cut_of`: `input`), a scenario's slice ends at the next scenario's first input
instead of its own end, so a sound its last input started that plays just after its end stays with it (sp_galaxymap's
message_1.wav was in sp_warp's slice, 1 ms in); the last scenario ends at its end; older results cut at the end
(`end`). Each summary records its `cut`, and `verify --run` cuts the run's log the way the stored runs were cut (all
`input`, else `end`). Each is stored as `audio-NAME.json`
(manifest `audio`; schema 2's fields below): `sequence` (the open / start / stop / end / pause / resume / close events in order: event, handle
kind `m` stream / `t` 3D / `s` 2D, sound (a stream's file or a sample's `hash:size`), the loop count at a start, the frame
`f` and ms `t`), `names` (`hash:size` -> file, from the `load` events), `counts` (per sound, each event kind's count:
the per-frame volume / position events are counted here; schema 2 keeps their values), `events`, `ticks`, `frames`. The raw log is kept
as `audio.jsonl` only below 1 MB (above it gzipped, since schema 2) (`AUDIO_RAW_MAX`; a long session's is 5-10 MB); the manifest's `audio_log` gives its
size, SHA-256, event count and `kept`. `noise.json` per scenario: `audio` with `strict_identical` (the `m` / `t`
sequence of event, kind, sound and loop the same in every run), `strict_first_diff`, `loose` (each 2D `event kind
sound`'s count range over the runs), `loose_equal`, `events`. `verify --run` cuts the run's log the same way and
compares the `m` / `t` sequence strictly (equal to one stored run's; else the first difference against the stored run
it agrees with longest) and each 2D count within the stored range (else the first out of range); a run stored without
audio reads "no audio stored".

**The audio summary's schema** (`audio-NAME.json`'s `schema`; `baseline.audio_summary`). Schema 1 is the summary
above. **Schema 2** (issue #77, contract C-AUD-4's values and O-AUD-2) adds what the game sets and reads, so a run
whose volume, pan or pitch moved no longer reads SAME:

| Field | What |
|---|---|
| `sequence[i][6]` | the item's position and length as it reports them, `[pos, len]`: `pos_ms` / `len_ms` (a 3D sample's `pos` / `len`, bytes) on `stop`, `end`, `pause`, `resume` and `close`; `null` on an item without them (`open`, `start`). Items 0-5 are schema 1's (event, kind, sound, loop at a start, frame `f`, ms `t`) |
| `values` | the integer settings `volume`, `pan`, `rate`, `loop`, `seek_ms`, `seek`, `loop_block`, folded to their change points per (handle, sound, setting): `[f, event, kind, sound, v]` (`loop_block`: `[..., start, end]`); a value repeated on the same handle and sound is not listed again, the same value on another handle or the handle's next sound is |
| `floats` | the 3D float lines (`position`, `orientation`, `velocity`, `distances`, `cone`, `effects`: the 3D sample's reverb level) as `{lines, frames: [[f, digest]], total}`: per frame an FNV-1a 64 digest of the frame's lines in log order, each line `ev h snd k=v ...` with every float in the text the proxy logged it as (`audiolog.LoggedFloat`; `i`, `t`, `tick`, `f` left out), joined by newlines; `total` the digest of the `f digest` lines |

`verify --exact` and `compare-runs` compare the values (`audio_values_diff`) when both summaries are schema 2, after
the items (C-AUD-4): the first difference of each class (positions, integer settings, 3D floats), in frame order and
joined by `; ` so one class never hides another's, e.g. `audio values: frame 195 volume m AvatarSelect1.mp3 63 vs
64`, `audio values: frame 2 item 2 stop m a.mp3 position 40/900 vs 41/900`, or `audio values: frame 19655 3D
floats digest X vs Y`; a SAME line ends `audio values equal (N changes, P positions, F float frames)`. When either
side is schema 1 (a reference stored before schema 2) the items are compared as before and the line says `audio
values: NOTHING COMPARED (reference summaries are schema 1)` (compare-runs: `the first run's` / `the second run's` /
`both runs'`); the scenario then reads `SAME (audio values NOTHING COMPARED)`, never a plain SAME (C-DCL-4), and the
count line says `N more SAME with the audio values NOTHING COMPARED` (and, when some of them are also SAME only by
declared deviations, how many in all). detrun's table counts those apart too. A folder that keeps re-captured
schema-2 runs beside older schema-1 ones (test-plan section 7.2) reads SAME from a stored run whose values were
compared; the schema-1 sibling is a note (`audio values not compared (its summaries are schema 1 ...)`) that does not
qualify it. **Against retail** (a declaring build, `next-transitional`, `next-transitional-x64` or `next-portable`, against `retail` or
`client-exact`: `floats_across_clients`) the 3D floats are not compared (contract O-AUD-2, O-0.7) and the line says
`audio 3D floats NOT COMPARED (against retail, O-AUD-2)`; the integer settings and positions are compared as ever.
Client-exact against retail, a client against itself and unknown kinds compare the floats.
**`-0`:** the proxy prints a float -0 as `-0`; the JSON reader keeps that text (`audiolog.LoggedInt`, equal to 0),
so the digest covers the logged text. **A client on real time:** the schema-1 view keeps `ticks` and each item's
`t`; both are the virtual clock's under `--det`. A future native client whose `t` / `tick` were real time would need
them left out of `audio_schema1` (and `t` out of the items) before its re-captures could be checked this way.

**Raw log and rebuilding:** since schema 2 the store keeps a raw log above `AUDIO_RAW_MAX` gzipped as
`audio.jsonl.gz` (no name or time in the gzip header; the manifest's `audio_log` names it as `gz`; `kept` stays the
plain copy's flag). `baseline.py resummarize RUN...` (stored run folders, or scenario / set folders) rebuilds a stored
run's summaries as schema 2 from the raw log it kept (its SHA-256 checked against the manifest's `audio_log`), cut
as they were, and checks each equals the stored one on every schema-1 field (`audio_schema1`); `--write` replaces
`audio-NAME.json`, updates the manifest's `files` and records `audio_resummarized` (schema, source file, time,
harness commit), then rewrites the folder's exact.json. A run that kept no raw log (most of them: only retail's 16
short runs did) is `NOT REBUILT` and needs a re-capture.

**Re-capturing a reference for schema 2** (test-plan section 7.2, only with the owner's approval): capture the same
image, data and harness settings into a store of its own, so the stored runs are not touched, then check it against
them with `baseline.py check-recapture NEW OLD`. NEW and OLD are a scenario or set folder each, or a
`runs/<client>/<env>` folder each (units paired by name; two folders that hold runs themselves are paired whatever
their names). Per unit: NEW's runs exact against each other (values compared), one client image (exe and DLLs) on both
sides, and every NEW run against every OLD run, per scenario (every run's scenarios): every layer exactly with no
declared deviation applied (the audio values NOTHING COMPARED against a schema-1 run, compared against one that kept
its raw log, rebuilt in memory; a kept raw log that cannot be rebuilt, corrupt or not the manifest's, is a DIFF), and
the audio summary equal on every schema-1 field; NEW's summaries must be schema 2. Exit 0 only when all of it holds;
a missing or empty folder on either side, or nothing compared, exits 1. For example, the transitional reference:

    git init C:\EnBDevelopment\baselines-recapture
    (the commit message's environment, e.g. ENB_E2E_LOOKUP=0 ENB_STATE_LOG=1-1000000)
    python tools/harness/baseline.py capture --set default --runs 3 --det --parallel 3 --exe <the same exe> --store C:\EnBDevelopment\baselines-recapture
    python tools/harness/baseline.py check-recapture C:\EnBDevelopment\baselines-recapture\runs\next-transitional-c70ae740\<env>\default C:\EnBDevelopment\baselines-det\runs\next-transitional-c70ae740\<env>\default

The new runs are then copied into the store beside the old ones (or replace them, named in the commit), and the
reference keeps its name. Tests: `tools/test_baseline.py` AudioValues.

**The run inputs** (`<store>/inputs/`, captured 2026-11-24): `captures/` the replay set (the ten /REPLAY
entries of nine recordings, each `.pcapng` with its recorder `.json`; Git LFS),
`records/<YYYYMMDD-HHMMSS>/` the tracks of the e2e record sessions the scenarios came from (`recorded.txt`,
`track.txt`, `camera.txt`; local start time), `db/` the database state (`account1.sql`, `avatar6.sql` ...
`avatar8.sql`, `content/` and a README: how to bring a stock Net-7 database to it). `inputs/manifest.json`: each
file's SHA-256 and size; for a capture its replay ids (`REPLAY_IDS` in baseline.py: from the scenarios, else the
numbering rule) and the scenarios that `/play` it; for a track the scenarios that cite its record folder; one
hash per set (`sets.captures.sha256` is the recordings folder's identity in a replay run's manifest). `positions/` holds the four live Net-7 flights of 2026-11-16 through the C# proxy (a session log and a flight trace each); `--write` keeps each file's hand-written `recorded`, `proxy`, `mode` and `holds` fields from the manifest it rewrites. `inputs`
checks every file against it (so does `verify`); `--write` rewrites it from the files; `--save-db` dumps account
1's row and every avatar of it (all 23 `net7_user` tables keyed by `avatar_id`: e2e.py `DB_AVATAR_TABLES`) as
delete-then-insert scripts that also create the rows on a stock database; `--apply-db` restores them.
`--db-snapshot` keeps its 17 tables.

**The proxies** (`<store>/tools/antprox/`): `antprox-rs.exe` (the proxy of live runs), and the store's older pins `antprox.exe` (C# 1.1.0) and
`antreplay.exe` (Git LFS) with a `manifest.json`
(version, SHA-256, size, the path each was copied from and that repository's HEAD then); `baseline.py tools --add
EXE...` copies and records one, `tools` and `verify` check them. No run starts the C# pair or antprox's `/REPLAY`
any more (antprox-rs 1.3.0 removed its replay server, RS55: `--testserver replay` is the replay server of every
run); the pins stay in the store until the store's own change removes them.
Tests: `tools/test_baseline.py` (CI's `python -m unittest discover -s tools -p "test_*.py"` runs it; under
tools/harness it was never collected), with the draw-log compare on synthetic logs.

**The default server (RS55, review L2/L4):** `e2e.py run|record|retail` and `detrun.py` with no server named get the
test server scenario their scenarios have on the det method (`baseline.det_server`: `replay` for the default set, which
leaves the `ts_*` ones out; each `ts_*` its own; a live scenario's `live/NAME`); names that need different servers are
refused (`--testserver` names one anyway). e2e's `--manifest` records `server`; `e2e.py retail --retail-run` refuses to
compare manifests whose servers differ, or one without the field ('server unknown').

**One proxy (RS55, antprox-rs 1.3.0):** machine.py `antprox` is the proxy every run that starts one uses: `--live`, and
the `--front antprox` experiment (below). Until 2026-12-20 replay runs started `antprox_replay` (the C# release, then
antprox-rs) with `/REPLAY`; every stored baseline and gate already ran `--testserver replay`, which is now the default
of `e2e.py run` and `detrun.py` when no server is named. A replay run's older manifest names the proxy it started
(`antprox`), antreplay (`used`: true) and the recordings set; the new ones say `used`: false.

**`--front antprox[:EXE]` (RS56, an experiment; no gate and no stored baseline uses it; `front.py`).** `e2e.py
--testserver SCN --front antprox run NAME...` puts antprox 1.3.0's `/NOCLIENT` between the client and the test
server, to see what the proxy does to a session. e2e starts the test server as always, then
`antprox /PROFILE:original /NOCLIENT /SERVER:<the server's loopback address> /AUTHPORT:3800 /AUTHHTTP /GPORT:3805
/MPORT:3801 /NOLINK /LOGDIR:<run>\antprox-logs /BIND:<that address>` (the server's own ports, from its ready file; the
EXE after the colon, else machine.py `antprox`; `--antprox-arg ARG` adds switches), reads its one line
`Listening (no client): address=... global=... master=... sector=... front=...` (`front.parse_listening`) and points
the client's detnet layer at it: `DETNET_SERVER` the address, `DETNET_GLOBAL_PORT` antprox's `global=`,
`DETNET_MASTER_PORT` its `master=`. `DETNET_AUTH_PORT` stays the test server's (the account login goes to it
directly) and so does the network gate's `DETNET_CONTROL_PORT` (antprox never sees it); the sector comes by antprox's
rewritten redirect. e2e launches the client itself, as with `--testserver`. antprox's console is `antprox.out` in the
run folder, its logs `antprox-logs\`; e2e's `antprox` event source stays the test server's `testserver.log` (what the
server received from antprox and sent to it). antprox is ended by its PID with the session.

**A `--front` run is labelled everywhere, and is never a gate result.** e2e writes `front: {exe, sha256, listening}`
into its `--manifest` and every `result-NAME.json` (and `server: {mode, scenario}` into the manifest, for every run).
`detrun.py` takes it only as its own `--front antprox[:EXE] --experiment` (either alone, or `--front` among the
`--e2e-arg` / `--` switches, is refused; it goes to every run of the batch, so `--retail 0 --ours 2` for the two-run
experiment) and its RES line says `RES EXPERIMENT ...` (the counts and the exit code are the batch's own).
`baseline.py verify` (`--run`, `--exact`) and `compare-runs` print `FRONT: antprox <sha8>` for a run that has the
record; `verify --exact` ends with `RES EXPERIMENT <same>/<total> exit=<0 if everything matched, else 1> ...
front=antprox-<sha8>`, never PASS or FAIL. `baseline.py capture` refuses such a run (never stored). Tests:
`test_front.py`, `test_baseline.py` SplitAtGlobalConnect, `test_resline.py`. The test server's own
rule, that its game sockets take connections from one named client only (`client_guard.h`), cannot hold with two
processes (antprox's upstream sockets, the client's login) connecting to it: with `--front` it is started without
`--expect-client` and told of no client, so it takes every connection, as in its self-tests (its address is a random
loopback one of its own). Its exclusive binds of 3800 / 3801 / 3805 / 3500 do not block antprox: its listeners are
OS-picked ports on the same address (checked 2026-12-20 with antprox-rs-1.3.0-c160b0b against a standalone test
server). Only with `--testserver` and `run` (not `--live`). Tests: `tools/harness/test_front.py`.

## Audio log (`mss32log.c`, `audiolog.py`; test-plan C2)

The audio counterpart of d3d8shot: `build/mss32log/mss32.dll`, an MSS32.DLL proxy that logs the client's Miles
calls as JSON lines and passes every call on unchanged. **Facts (2026-11-24):** retail, the install, ClientPOC and
ClientPOC_EA carry one Mss32.dll (SHA-256 `6f34ef0d…79cc`, Miles 6.1a, RAD 2001), 344 named exports at ordinals
1-344 (stdcall `_AIL_x@N`, among them `_DllMain@12`; fastcall `@stream_background@0`; 23 cdecl). Retail client.exe
imports 81 of them by name, our build 80 (no `_AIL_open_3D_listener@4`); mssfast.m3d (34) and mssds3dh.m3d (19)
and mp3dec.asi (6) import from `mss32.dll` too, so they bind to the proxy: only calls whose return address is
in the main exe's image are logged.

**Build:** `python tools/harness/audiolog.py build [--pool 1]` (pool VM, `cl /MT /O2`, as d3d8shot): 71 functions
written out with mss.h 6.1a's prototypes (`SDK/radtools/include_enb`), the other 273 naked `jmp [ptr]` thunks
generated by `audiolog.py gen` from the DLL's export table (argument bytes from the decorated names). Exports
are `__declspec(dllexport)`, no .def (toolchain.md, Miles fixes: a .def loses the decoration); the build checks
the built DLL's names and ordinals against the real one (344 of 344 the same). A wrapper with the wrong
argument bytes would export another name and fail that check.

**Use:** `e2e.py run ... --audio` (or `ENB_E2E_AUDIO=1`; default off) puts it in the instance for the session:
`clientrun.Inst.use_audio_log` copies the source's Mss32.dll to `mss32r.dll` and the proxy over `Mss32.dll`
(instances only, never the shared release folder), sets `MSS32LOG_FILE=<run>/audio.jsonl`, and
`unuse_audio_log` puts the real DLL back at the end. Without `MSS32LOG_FILE` the proxy logs nothing.
When `D3D8SHOT_CLOCK=virtual` (or `virtual-fast`), `mss32log` also answers the client's sample, stream and
3D-sample position, length and loop-count queries (and logged `pos_ms` / `pos`) from `detclock`'s virtual clock
and each sound's length while still forwarding playback, and `AIL_background` with 0 (contract C-AUD-8; the call still
reaches Miles, and `miles_background.txt` counts Miles' non-zero answers and, as `given=`, those the exe got). A count
without `given=` comes from a proxy older than #144, which forwards: detrun's note then says `forwarded`, and
`milesimports.py`'s PASS does not cover that run, because it reads the exe alone. Otherwise all of these pass through
unchanged.

**Schema** (one object a line, keys in this order): `i` (0 the header `log`, then 1, 2, ...), `t` (ms since the
log opened, QueryPerformanceCounter), `tick` (GetTickCount, d3d8shot.log's clock), `f` (the D3D frame: d3d8shot's
`D3d8shot_Frame` export since 2026-11-24, the frame being drawn numbered as the shots are (Presented + 1); absent
with an older d3d8.dll), `ev`, then the fields. Handles are ids in creation order: `d` driver, `p` 3D provider, `f` filter, `l`
listener, `s` 2D sample, `t` 3D sample, `m` stream, `u` unseen. Events: `startup`, `shutdown`, `preference`
(n, v), `driver_open` (api, h, rate, ch, bits) / `driver_close`, `master_volume`, `provider_enum` (h, name),
`provider_open` (h, ret), `provider_close`, `listener_open` / `listener_close`, `speaker_type`, `room_type`,
`filter_enum`, `filter_pref`, `alloc` / `release` / `init`, `load` (a memory sample: type, size, hash =
FNV-1a 64 of the bytes; a 3D sample's size is its RIFF length), `open` (a stream: file, sample), `close`,
`start`, `stop`, `end`, `pause`, `resume` (with `pos_ms` / `len_ms`, a 3D sample's `pos` / `len` in bytes, read
just before), `volume`, `pan`, `rate`, `loop`, `loop_block`, `seek_ms`, `seek`, `processor`, `position` (x, y, z),
`orientation` (fx..uz), `velocity`, `distances` (max, min), `effects`, `cone`. Events on a sound carry `snd`: the
stream's file, or `hash:size`; `audiolog.py` names those from the data's mix files (MIX1 entries of the same
size, hashed; cached in `.work/audio-names.json`).

**AU-01's reading (2026-11-26):** `baseline.py verify --run RUN --audio-only [--set SET]` prints the audio verdict
alone, one line a scenario (`AUDIO SAME | RETAIL-UNSTABLE | DIFF | NONE`: streams and 3D sounds in order, 2D sounds
by count against the stored range), and a count line; packets, shots and draw logs are not read.

**Reader:** `audiolog.py summary RUN`, `sequence RUN [--kinds mt]`, `diff A B [--kinds mt] [--counts]
[--time-tol MS] [--all --float-tol X]` (module docstring). **Run-to-run noise (retail, replay, 2026-11-24):**
world_entry twice: streams and 3D samples (`--kinds mt`, 59 items) identical; the 2D UI sounds follow the
virtual cursor's hovers (one more `sfx_mouse_over_21.wav` in one run, the clicks interleaved differently).
Per-frame events (`volume` on streams, `position`, `orientation`) scale with the frame rate: 4897 against 1066
events in two 28 s runs. play1 twice differs in content: the station greeting voice is picked at random
(`1492_00_325Se.mp3` against `323Se`) and the flight differs (68 s against 86 s, other ship sounds), so AU-01
compares world_entry-like stretches by `--kinds mt` sequence and longer ones by `--counts` with a tolerance.
Retail against ours (world_entry): `--kinds mt` and `--counts` identical, `--all` identical for the first 157
events (to the first hover difference).

## Movie log (`binkw32log.c`, `movielog.py`; test-plan C16, MV-01)

`build/binkw32log/binkw32.dll`, a proxy that logs the client's Bink calls as JSON lines and passes every call on
unchanged. The game's binkw32.dll (SHA-256 `8a7afe9b…f647`, the install's and ClientPOC's) exports 82 names; the
clients import nine: `BinkOpen`, `BinkClose`, `BinkWait`, `BinkDoFrame`, `BinkNextFrame`, `BinkCopyToBuffer`,
`BinkSetSoundSystem`, `BinkOpenDirectSound`, `BinkSetVolume`.

**Build:** `python tools/harness/movielog.py build [--pool K]` (VC6, as mss32log; `ENB_VC6_LOCAL=1` compiles on
this machine). `movielog.py gen` rewrites the forwarded-export block from the DLL's export table; the build
checks the names against the real DLL's. `builds.py` lists it once it is built, and `detrun.py --movie` refuses it
stale; a run without `--movie` neither asks for it nor loads it.

**Use:** `detrun.py ... --movie` or `e2e.py run ... --movie` (or `ENB_E2E_MOVIE=1`; off by default; not with
`--binding native`). `clientrun.Inst.use_movie_log` moves the instance's `binkw32.dll` into `binkw32real\` under
its own name and puts the proxy over it, `BINKW32LOG_FILE=<run>/movie.jsonl`. The real DLL keeps its name so
detclock's frame record names its clock reads as before, and the proxy reads no clock. The log's schema is in
`binkw32log.c`'s head comment: every call with the client's frame `f` (as the audio log), the movie frame number
`n`, and for each `BinkCopyToBuffer` an FNV-1a 64 of the visible rows. A copy without `BINKCOPYALL` writes only
the rectangles that changed, so the hash describes the destination buffer after the copy, not the bytes that copy
wrote. A crashed `--movie` run's proxy is taken out again by the next `prepare()` (and by the native binding).

The movie plays whole only where nothing clicks it away: `_det_idle` (login page at client frame 4605). Every
scenario that includes `_login` skips it after 3000 ms.

**Compare:** `movielog.py compare RUN_A RUN_B` (present for present, everything exact); `--cross-decoder` leaves
the pixel hashes out and says so; `movielog.py check RUN MANIFEST` holds a log's 565 hashes against a decoder
manifest (`bikref.py`), with no Bink present. Exit 2 (NOT COMPARABLE) for a cut log, no frame numbers, no movie or
no copy. A movie with no `close` is compared only up to the harness's end frame (both run folders' `result-*.json`),
said on the verdict line.

**`BinkWait` under the virtual clock** (read from the DLL's code; the runs that show it are the control):
`BinkWait` reads Bink's timer (`binkw32+0xC300`: QueryPerformanceCounter and timeGetTime, both from the import
table detclock patches), latches its origin at its first call and answers from the elapsed time, the frame number
and the file's rate, on the main thread. It depends on real time only through the sound system: it answers
"wait" until the sound track is primed, and it moves its origin when playback lags by more than the sound
latency or is paused, which frames 1/60 s apart never do. The census's finding (the movie's frames equal in every
virtual run) agrees.

### Passive mode: the proxy beside a native client (`e2e.py --audio-observer`, an experiment)

A native client (`--binding native`, EnB-Next) writes its own audio log (`--audio` sets `MSS32LOG_FILE`, the client
writes `audio.jsonl`). To compare that log line by line with what the real Miles DLL was asked, the same run can also
load `mss32log` as a **watcher**: `MSS32LOG_PASSIVE=1` (off unless set; with it unset the proxy's log and answers are
what they were, byte for byte, which `test_audio_observer.py` checks on a stand-in exe). In it every wrapped export
forwards its arguments unchanged and returns the real DLL's answer and out-parameters; the proxy never answers by itself.

**Files.** The proxy's log goes to `MSS32OBSERVER_FILE`, `<run folder>/audio-observer.jsonl`; in passive mode it never
reads or writes `MSS32LOG_FILE`, the client's own. Nothing that reads a run's audio log reads the observer's: the
readers take `audio.jsonl` (`audiolog.LOG_NAME`) and nothing globs `*.jsonl`. The header carries `"passive":1`.

**Every place the proxy answers by itself or changes behaviour, and what passive mode does:**

| place (`mss32log.c`) | default | passive |
| --- | --- | --- |
| `D3D8SHOT_CLOCK=virtual*`: position, length and loop-count answers (`AIL_sample_ms_position`, `AIL_sample_loop_count`, `AIL_stream_ms_position`, `AIL_stream_loop_count`, `AIL_3D_sample_offset` / `_length` / `_loop_count`), the model behind them (`Virt_*`, `Handles`), and the extra Miles queries that fill it (`Virt_Sample_Meta`, `Virt_3D_Meta`) | answers from the virtual clock | off, whatever `D3D8SHOT_CLOCK` says: Miles' answer and out-parameters come back untouched |
| logged `pos_ms` / `len_ms` / `pos` / `len` on `stop`, `end`, `close`, `pause`, `resume` (`Pos_Read`) | the model's under the virtual clock, else read from Miles just before the call | read from Miles just before the call (the one place the proxy makes a call the client did not: a read-only position query on the client's thread, before the forwarded call, as in the default real-clock mode) |
| `AIL_background` | under the virtual clock 0 to the exe (contract C-AUD-8); Miles is still called, and its answers and what the exe was given are counted in `MSS32BACKGROUND_FILE` (`Background_Count`); on the real clock, and to a DLL other than the exe, Miles' own answer | Miles' own answer, nothing counted, no file |
| real-time guard (`Miles_Realtime`, the naked thunks of `milesimports.py`) | writes the first call of each watched name to `MSS32GUARD_FILE` | the same: it changes nothing for the client, and a session with such a call fails (meant for gate G5 (c) of a native build that still plays through Miles; whether its verdict counts there is the owner's to say, contract 1.9 calls this mode an experiment). It does not name the getters in `milesimports.VIRTUAL`: the shim answers them, a passive proxy does not, so for them read `milesimports.py check` and the client's source |
| frame `f`, the report to the d3d8 proxy (`Frame_Look`, `Line_Start`, `Item_Unlogged`: `D3d8shot_Frame`, `D3d8shot_Audio_Item`) | looked up in `d3d8.dll` | never looked up: no `f` on any line, header `frames` 0, no item reported |
| early window and dialog hooks (`Early_Dialogs`, `D3D8SHOT_DESKTOP=off`: the exe's `DialogBoxParamA` / `MessageBoxA` answered IDOK, windows shown without activation and moved off-screen, `SetFocus` given back) | patches the exe's imports | not installed |
| the last error (`GetLastError`) after a logged call | the log file's own calls (and the position queries) may leave theirs | the client's is put back after each position query and at the end of each logged event, so the client reads what the real call leaves |
| the position queries with logging off or still undecided (`Pos_Read`) | made | logging is decided first (no `MSS32OBSERVER_FILE`: off) and with it off Miles is not queried |
| the log file name | `MSS32LOG_FILE` | `MSS32OBSERVER_FILE` (none set: nothing is logged) |

What stays: the real DLL is loaded as `mss32r.dll`; the log is written under the proxy's lock with one `WriteFile` per
event, so watching costs real time on the client's thread (no virtual-clock model hides it); only calls from the main
exe's image are logged (`From_Exe`, C-AUD-3), Miles' own providers are not; the proxy reads the client's buffers to hash a
loaded sample (`Kv_Content`, a read, behind `__try`).

**Frames and clocks in a native run.** There is no d3d8 proxy in a native run, so the proxy has no frame: it writes
none rather than a wrong one. `t` (ms since the log opened) and `tick` (`GetTickCount`) are real time and each log has its
own. The two logs are lined up by **event order** (`audiolog.py observer`), and the native frame of a lined-up native
event is shown beside an observer-only one ("after native f=...") so a difference can be placed in a frame.

**Run, then compare:**

```
python tools/harness/clientlock.py NAME --wait 60 -- python tools/harness/e2e.py --instance INST --det --audio --audio-observer \
    --out OUT --exe NATIVE_CLIENT.exe --binding native --testserver SERVER run SCENARIO       # the client lock, as detrun
python tools/harness/audiolog.py observer SESSION_FOLDER SESSION_FOLDER    # or NATIVE.jsonl OBSERVER.jsonl
```

`--audio-observer` is for `run` with `--binding native` only (shim and retail are refused: their proxy is the audio log) and
needs a built proxy (`audiolog.py build`; the proxy is the same DLL). A session whose
`audio-observer.jsonl` is missing or has no passive header fails: the proxy was not there, so no guard file means nothing. The run is an **experiment**: `result-*.json` and the
`--manifest` carry `audio_observer` (the proxy's SHA-256); `baseline.py capture` refuses it, `verify` and `compare-runs` print
`AUDIO-OBSERVER: passive mss32log <sha8>` and `verify --exact`'s RES token is `EXPERIMENT` (as for `--front`); detrun does
not pass the switch on.

`audiolog.py observer NATIVE OBSERVER [--examples N] [--float-tol X]` lines up the events both logs have, in order (by event
and handle; where they part it looks `--window` (64) events ahead for the cheapest way back, of two equally cheap ones
takes the one that lines up more of what follows, and with none near looks at the whole rest, so a longer insertion does not
put the rest out of step; the window used is printed), and per event kind counts: **equal**, **-0 against 0** (the VC6 proxy
prints -0.0 as 0, the native client prints -0: its own count, in neither "equal" nor "differ"; only a native -0 against an
observer 0 in a float field of `position`, `orientation`, `velocity`, `distances`, `cone` or `effects`: the reverse, or any
other field, is a difference), **different** field values (first examples shown; a JSON boolean is not 0 or 1) and **only in
one** log (an event, or a whole kind). It lists what it did not compare: frames, `i` / `t` / `tick`, and the *values* of
positions and lengths (`pos`, `len`, `pos_ms`, `len_ms`: the native log holds a model's, Miles holds real ones; a paired
event that has such a field in one log only is a difference). Exit 0 SAME or SAME EXCEPT -0, 1 DIFFERENT, 2 NOT COMPARABLE
(an observer log without the passive header, the two swapped, or an unreadable line, a native log without its header line,
an object without `ev`: named by line, the table still printed) or NOTHING COMPARED (no event lined up: never SAME).
detrun refuses `--audio-observer` and every abbreviation of it.

## The log-only d3d8 proxy (`--draw-proxy`; G5 (a))

For a native client (`--binding native`: EnB-Next's `-HARNESS` build, its own clock, input, files and hold) that loads
`d3d8.dll` by name, so that its own semantic draw log can be checked against ours in one run. The full proxy cannot be
used there. `run_reference.py build-log` compiles the same `d3d8shot.c` with `/DD3D8LOG_ONLY` to
`build/d3d8log/d3d8.dll`. It exports `Direct3DCreate8` and `void __cdecl D3D8Log_Frame(int frame, const char *name)`,
imports kernel32 only, and hooks CreateDevice, Present and the draw log's calls. No clock, network, input, desktop,
state log, shots or skin tag (`"skin":1`). Without `D3D8LOG_DIR` it hooks nothing.

The client calls `D3D8Log_Frame` on the render thread before the first draw of the frame to log; the frame's number is
the Present count + 1, which the DLL counts itself. It writes to `D3D8LOG_DIR`: `d3d8log.log`, and per frame
`dev_NAME_FFFFF.json` ("d3d8shot-drawlog 2", the full proxy's writer, `rgba8` included; NAME cleaned as a trigger's).
`dev_NAME_FFFFF.error` (one line) means there is no log: a wrong frame number, another name already open for the
frame, draws made before the call, or no Present after it (the file is written at the call and removed once the log is
whole). `semdraw.py derive` takes `dev_*.json` as it takes `shot_*.json`; an `.error` file is carried into its output
as `sem_NAME_FFFFF.error`, and `semdraw.py compare` of a folder or file with one is NOT COMPARABLE. So is a log that
`derive` refuses, and, in the folder of a run with this proxy (`d3d8log.log`, a `dev_*` file or the result's
`draw_proxy`), every shot that has no log: a call the client never made is found by its shot (contract C-DRW-4).
`derive` refuses an output folder that already holds `sem_*` logs. Known limit: a CreateDevice or Reset inside a frame
being logged can leave a partial log that looks whole.
`sets` holds the whole frame's VIEW / PROJECTION sets, those before the call included.

`e2e.py run --binding native --draw-proxy` copies the DLL into the instance as `d3d8.dll`, sets `D3D8LOG_DIR` to the
run folder and removes the DLL at close (a run that dies first leaves it; the next native run removes it).
`detrun.py --binding native --retail 0 --draw-proxy` passes it on. Refused for retail, client-exact, the shim binding and
`--audio-observer`. Without the option nothing changes. A session whose folder has no `d3d8log.log` at the end fails:
the client did not load the DLL. The DLL's sha256 is in every `result-*.json` and the `--manifest` (`draw_proxy`), on
detrun's and verify's RES lines (`draw-proxy=<sha8>`), and in detrun's `builds.json` (`d3d8log`: a stale build stops
the batch; `builds.py` holds and installs it when it is built). `baseline.py capture` never stores such a run.
Tests: `test_d3d8log.py`.

## Debuggers (WinDbg / cdb, Frida; 2026-12-16)

For one-off questions about a running client (an object's contents at a frame, who writes an address, a watchpoint,
stepping), use a debugger before adding a hook to the proxy; add a proxy hook (`D3D8SHOT_DRAWTRACE`, the LOD trace)
only for a trace that is rerun to check fixes. Installed on this machine:

- **cdb / WinDbg** (winget `Microsoft.WinDbg`): the 32-bit cdb is `C:\Program Files\WindowsApps\Microsoft.WinDbg_<version>_x64__8wekyb3d8bbwe\x86\cdb.exe`
  (the folder name carries the version: find it with `Get-AppxPackage Microsoft.WinDbg`). Scriptable: `cdb -p PID -c "bp ...; g"`,
  with stdin closed or a `q` at the end, or it waits for input.
- **Frida** 17 (`pip install frida-tools`; `frida`, `frida-ps`, Python `import frida`): attaches from the 64-bit Python
  to the 32-bit client (`Process.arch` ia32). rea's Frida tools use it.

Rules, because the client's open differences can depend on addresses (heap layout, stale pointers) and the test bed
on the virtual clock:

1. Attach to a client the harness started (`clientrun` prints `client pid N`); do not start the client under the
   debugger. A process started under a debugger gets Windows' debug heap, which moves every allocation; if you
   must start it under one, set `_NO_DEBUG_HEAP=1`.
2. Prefer logging breakpoints and Frida hooks that do not stop the main thread for long. A stopped main thread
   stalls in real time: the loader barrier gives up after 10 s (`GIVEUP_MS`; 2 s until 2026-12-17), and Miles' and
   other threads keep running.
3. Frida injects its own runtime and threads, which can move the address space. Before trusting a result about
   addresses or a run's frames, compare the traced run against an untraced one (`compare-runs`).
4. Keep scripts with the run (in its `.work` folder), so the trace can be repeated.
5. A debugger or Frida attached to a `--det` client changes when objects die (2026-12-16, builder partlife): its
   hooks cost real time on the threads they stop, so a thread that wakes on the real clock passes at other frames,
   and heap addresses move. Compare a traced run only with traced runs, never with an untraced one, and prefer the
   proxy's own logs (`detclock.log`, the LOD and draw traces), which a rerun repeats exactly.

## Quirks

* **Capturing an original program.** A d3d8.dll proxy in a copy of its folder (d3d8.dll is not a
  KnownDLL) reads its back buffer and logs its file opens (`tools/harness/run_reference.py`).
  Put its options before the subcommand: `run_reference.py --frames 1,30 run -- -resx 800`.

* **File opens: one line format for CreateFileA and CreateFileW.** The proxy hooks both of the program's
  imports and writes `CreateFileA("PATH", ACCESS, disposition N) = ok|failed` for either (the W path in the
  ANSI code page): the lines are the game's file opens, which scenarios match and `wait-quiet` counts, not
  an API trace. A client linked with the current MSVC CRT (EnB-Next's transitional build) opens `fopen` /
  `_open` files with `CreateFileW`, so without the second hook its `enb_client.log` (35 in the default set,
  as retail) and `tutorial.dat` (2) opens were missing and play1's `play1_entered` shot moved by 4 frames.
  Retail (VC6 CRT) and client-exact import `CreateFileW` and called it 0 times in the default set
  (2026-12-16), so their logs are unchanged.

* **A lost D3D device (Open-EnB/EnB-TestBench#36).** The host can take every D3D device on the machine at once
  (builder live's and probe37's batches of 2026-12-16: every client running lost it at the same real tick, not one
  of them caused it; 16 CPU burners beside 10 clients did not). The client then sleeps on the real clock until it
  can reset (`DX8Wrapper::End_Scene`'s `Sleep_Ms(200)`, `KernelClass::Run_One_Cycle`'s task-interval sleeps while
  it cannot render): 1.7-2.2 virtual seconds at a frame the host chose, and every later step on other frames (the
  login shot at 956 / 964 / 976 for 967, play1's sessions 101 frames off, sp_flight's warp end). Under the virtual
  clock the proxy now waits the loss out inside the failed Present (`D3D8SHOT_LOSTWAIT`, d3d8shot.c), so the client
  resets at once and never sleeps on it; the reset itself still falls at the host's frame, so detrun counts
  `device_lost` (`Present failed ... (device lost` in d3d8shot.log) and capture runs such a run again.
  `D3D8SHOT_LOSE_AT=FRAME:MS` simulates one in a single client. A native client that logs its losses says
  `device loss: logged` at its start and writes one `(device lost N): not waited out` line for each, on whichever
  call met it (Present, TestCooperativeLevel, Reset); it does not wait the loss out, so such a run is refused too.

* **The stub log's own opens are not the game's (e2e `wait-quiet proxy`).** Our client tees each
  `G_ASSERT` / `FAIL_IF` into stubs.log, and `Stub_Log_Line` opens the file once a line, so d3d8shot.log
  logs a `CreateFileA("stubs.log", W, ...)` per assert; retail has no stub log. In space both clients
  assert effect_description.cpp 266 / 318 / 348 every frame on Net-7's item data (retail run 232121's
  messages.log: about 300 a second at 60 fps; ours about 900 at its higher frame rate), so these opens
  kept `wait-quiet proxy` from ever seeing quiet on ours (sp_combat, run 232902). e2e.py leaves them out
  of the `proxy` source (`_OWN_OPEN`); they stay in d3d8shot.log.

* **A client that logs load events: its probes are no activity (e2e `wait-quiet proxy`; contract 1.2 C-EVT-1,
  C-EVT-6 (b)).** From the proxy's first `load: ` or `write: ` line (a client logging through `D3D8Shot_Event`,
  EnB-Next's transitional client from its step-1 builds; the test is `loadevents.binding`'s, contract 1.2 appendix A
  "File events (interim declaration)"), e2e takes the run as binding (b), once, and from that line on its
  `CreateFileA(` lines are left out of wait-quiet's activity (`src_frames` under `--det`, the source's newest line
  without) and the loading (`last_open`, the `files` end of a real-time wait-quiet's note) comes from its `load:` and
  `write:` lines; the `CreateFileA(` lines stay events of the `proxy` source, so a step can still match them. Lines
  before the first load line were read as binding (a)'s and stay counted: the decision is not applied backwards, so a
  quiet already decided stands (in practice the first lookup's own probes, at the frame of its load line). Only a
  frame thread's line switches: a real-time thread's (`@N/t`) load line does not (its frame varies run to run). e2e.log
  notes the switch once, when it happens, scheduled or not (`file events: load lines ... from frame F`). Retail and client-exact (binding (a), no load line)
  are read as before. Once the client's VFS no longer probes, its wait-quiet sees the load lines alone.

* **The scenarios' file patterns match load events (contract 1.2 section 9.1, appendix C 5).** Every `proxy`
  pattern that matched a `CreateFileA` line (33 patterns in 95 steps: `fc_jweb01.ini`'s `= ok` open, `fa_ce02a.ini`,
  `AMDEFAULTSKEL.ABANIM00-46`, the `mixfile_sound_01.mix` open, the options file's `W` open, ...) now matches a
  `load:` or `write:` line (`^load: .*fc_jweb01\.ini = ok `, `^load: .*AMDEFAULTSKEL\.ABANIM00-46`,
  `^load: .* = ok mix:.*mixfile_sound_01\.mix `, `^write: .*player\d+_options\.ini = `; docs/determinism-census.md
  "Load events from retail's probes", table e). The `proxy` source carries those lines for both bindings. For a
  client that logs probe lines (retail, client-exact) e2e derives them as the lines are read (`loadevents.Live`, the
  translator one line at a time): a lookup's line comes right after the line that resolves it (its `= ok` probe,
  its first archive open, its fifteenth failed probe), at that line's frame, which is the frame the old pattern
  matched in every stored run (`loadevents_proof.py` e, f). For a client that logs its own (binding (b)), they are its
  lines, and from the switch to binding (b) above (its first frame-thread `load:` / `write:` line, the one decision:
  `Events.file_events`, which `Live` follows) nothing is derived (O-EVT-3); a real-time thread's load line neither
  switches nor stops the derivation. Derived lines are events, never wait-quiet's activity. The harness's own open
  of stubs.log (`_OWN_OPEN`) is left out before the derivation: it neither derives a write nor ends a walk. They carry no SIZE / HASH (`? ?`: e2e reads no game data), and they go to events.log as `proxy` lines.
  e2e.log's last lines say which binding the session had and how many lookups were derived. Any lookup the
  derivation could not follow is listed there as ANOMALIES; absolute paths (`!abs`, O-EVT-1) are listed apart, as
  reported only. Live, nothing is kept per line or lookup (only the Report's counts and its anomalies). The live
  lines come in the order each became final; the batch translation's (loadevents.py) in the order of the line each
  is put at. They differ only where a lookup never resolves (`!missing-partial`, given when the next open of its
  kind ends it) while another thread kind's line becomes final in between: anomalies both, reported; none in the
  store's 91 runs. Without `--det`, d3d8shot.log has no thread kinds, so
  the loader's probes can interleave with the main thread's.

* **d3d8 proxies.** d3d8 keeps a writable copy of the device vtable per device and rewrites some
  slots after CreateDevice: Set* hooks there see nothing; read state with Get* at draw time and
  re-hook at each Present. The proxy must pin itself (LoadLibrary on its own path): WW3D::Shutdown
  frees d3d8.dll while patched vtables still point into it. Default-pool textures (the original's
  lightmap) can't be locked: GetSurfaceLevel + CopyRects into an image surface.
