# Test status

The current state of the test plan's work (`test-plan.md`): results, the gates and phases, the order of work, open
items and the user's decisions. Kept current: each change updates this file in place, and git history holds the
earlier states (the December 2026 snapshot was `test-status-2026-12.md`). The measurements behind each line are in
`determinism-census.md` and `test-server.md`; this file points there instead of repeating them. Every result is
dated. `client-contract.md` 1.1 names this file by its old name (1.2 corrects it): the contract is edited only with
a new version, since a change after the tag would make every new manifest record `document_matches_tag: false`.

## 1. Where things stand

**The deterministic test bed works, and the retail reference is stored under `--det`.** Merged in TestBench PRs #2
to #78: the virtual clock with the loader, exit and release barriers, LOADPRESENT and Miles' sleeps off the clock; the
hold; input and shots by frame; the network gate; the test server (C++, no antprox, no Net-7) with the live sets
played back on it (phase 8); the exact checker with field masks and NOTHING COMPARED; parallel clients
(`detrun --parallel`, a mutex and a debug-message port per launch, kill-on-close jobs, the desktop untouched, the
N-slot lock); the Creator's files in each run's own folder; the camera over shared memory and one handle per log
(Defender's churn); `capture --exe` for builds other than retail; the harness-client contract 1.3 (tagged
`contract-v1.3`, #76); the client's `D3D8Shot_Event` export (#57); load events derived from retail's probes
(`loadevents.py`, #59); the loader barrier's race fixed (#61, sb_talk recaptured in `baselines-det` 431e898); load
events compared in `compare-runs` / `verify --exact` (#62, #63, #65); the state log: the `D3D8Shot_State` export
(#64), the retail state hook (#73), `ship.vel` and `audio` computed by the proxy (#75, #76), so the shim declares
`state` (without `rng`) for retail and client-exact (contract 1.3 section 2).

| Measure | Result | Where |
|---|---|---|
| The default set (26), retail against retail, `--det`, the test server's playback | 26 / 26 SAME serial and with four clients at once (2026-12-16); 2380 s of client time at N=1, 596 s at N=4 (4.0 x), measured before the release barrier, when one serial run still differed in play1 by a last-place float | determinism-census.md; test-server.md section 11 |
| The same, before the test bed (real clock, the old store, leave-one-out) | the retail control 1 / 26; a stored run against the other four 19-21 / 26 | test-plan.md section 2.1 |
| **The retail reference under `--det`** (gate G1) | `Open-EnB/baselines-det` 65eddb0 (2026-12-17): retail 249f8524 recaptured on harness eaff00d, all 44 units (the default set, `_det_*`, `ts_*`, the live sets), 2 runs each, every pair exact (`exact.json`). Env `geforce-rtx-3060-ti-1280x1024`, Net-7 data. Captured under contract 1.1, though the manifests say 1.0 (contract section 15) | the store's manifests and `exact.json` |
| client-exact against retail | the default set 23 / 26 (2026-12-16, EnB 65dfe63d1, EnB PR #693); every other DIFF in `_det_*`, `ts_*` and the live sets is LOGIN byte 128 alone (EnB #703, the `.bss` layout: a client-exact bug, not masked). Every shot, draw log and audio item of play1, play1_windows and play6 equal | issue-migration.md (EnB-10, EnB-11); test-server.md section 12 |
| `ts_charcreate`, retail against retail | exact under the padding's mask (GLOBAL_CREATE_CHARACTER 512-538, never written; retail's bytes 528-538 vary; EnB #705 closed) | test-server.md section 10 |
| The live sets on the test server (phase 8) | every live scenario stored under `--det`, two retail runs each, every pair exact: station, space, creation and account screens, sb_buysell, sb_jobs_accept and sb_vendor included (`baselines-det` d76f33d, 76cde8e, 79370e4, d68c1ae; recaptured in 65eddb0). client-exact, run against those of them it was run on (not yet sb_jobs_accept or sb_vendor), SAME or LOGIN byte 128 alone, after one unattributed pixel difference in a first sp_nexttarget run | test-server.md section 12 |
| **EnB-Next's transitional client** (gate G2) | **From contract 1.15 on the 32-bit `next-transitional` is no client under test:** EnB-Next removes it (the removal's date: not merged yet); its recordings stay stored and its kept builds are tools. Its freeze 7658cc59 (EnB-Next 8d16e046b) stored as `next-transitional-7658cc59`: the default set, 3 runs, every pair exact (`baselines-det` 79dcffe, harness 1d4e1d5). Against retail 0 / 26: per EnB-Next's migration ledger: view and world matrices some ulps apart (x87 precision, #35), play6's trail particles (#37b), 20 frames of doppler (T4), and LOGIN's `Name`, a declared deviation (`deviations.json`); the textures and `SHIELDH1.WAV` differences of the first measurement were fixed before the freeze (#36 / T1, #37 / T3). Its load-event build (EnB-Next #51, round 7 bd2b4dea3, 2026-12-17): every layer SAME against this baseline, and its logged load events equal retail's derived events on all 891 frames. Since then the transitional reference has moved, each step SAME or an owner-approved re-baseline (test-plan section 7.2): `next-transitional-6658b8dc` (`baselines-det` 0c5ef6e, the load-event reference), `next-transitional-12d57086` (9086170, EnB-Next #75 W3D step W3: the collision tree built without `rand()`, so audio volume and rate move, and the positions that follow from the rate), `next-transitional-c70ae740` (14cfe8b, EnB-Next #80 DDS step D3: 18 recoloured textures held as A8R8G8B8, 16 shots move; still stored) and `next-transitional-e467cd83` (`baselines-det` PR #2, store main f2344bc, EnB-Next #103 Phase 3 step A2: 3 `--det` runs of the default set, every pair exact; integrity review CLEAN; builds d3d8 44c1d606, mss32log da35f254, testserver 31df36f8, held in `tools/held/next-transitional-2703ed2f`; contract 1.7; still stored) and `next-transitional-401f72e0` (2026-12-20, the current one: `baselines-det` PR #4, merged 0b96c89; EnB-Next b3-83a8804e8, exe f1dd1156; 3 `--det` runs of the default set, every pair exact; harness 488eed9, contract 1.7; builds d3d8 44c1d606, testserver b04cbbbb, held in `tools/held/next-transitional-401f72e0`; owner-approved, section 7). A2's gate (G2, default set, against c70ae740, `baseline.py verify --exact --split-at GLOBAL_CONNECT`): 78/78 self-exact; 26/26 ×3, with exactly 14 listed differences before the split: auth#1 GET /ServerInfo → 404 (connected, received, sent, closed), auth#2 POST /AuthLogin → 200 Valid=TRUE (connected, received, sent, closed), the reference's GET /AuthLogin → 200 (4 lines) gone, and `load network.ini` (frame 195) and `load auth.ini` (frame 587) gone; also DLLS-DIFFER (enb_vfs aa031ab9… against e3ccece0…). The reference's `Ticket=testbench-1` against `Ticket=(not logged)` comes from TestBench #91's ticket redaction on the POST path, not from A2. Gates of later transitional builds compare against 401f72e0. The per-kind table (`clientrun.NET_PROFILE_KINDS`) names next-transitional (the followups-20261220 PR), so e2e sets `ENB_NET_PROFILE=test` for every `--testserver` run of it and records the effective value as `net_profile` in the run's `--manifest` and in a stored manifest; the capture of 401f72e0 and the runs before the PR had it set by hand, and a manifest without the field is an older run. Each moved difference against retail is attributed to its step (O-0.8) | determinism-census.md, "EnB-Next's transitional build"; test-server.md section 10 |
| **EnB-Next's transitional client declares the state profile** (contract section 2, C-STA), without the optional `rng` (O-STA-3) | declared in its gate request for EnB-Next #82 (c1339bef7, merged 93dc38b6d, 2026-12-18), recorded here until C-DCL-1/2 exist. Gate evidence (T-NET-2, the default set): three runs every layer SAME against `next-transitional-c70ae740` (raw `audio.jsonl` included); `statelog.py check --clock` OK; the state log SAME across runs and against D3's, with `state_diag.txt` clean up to the bound (O-STA-5); against retail's hook under the 1.3 proxy (bound 37558) only `ship.rot`, `ship.pos` and `ship.vel` differ (floats, O-STA-2), `ui.windows` and `ui.focus` agree on every frame. The default set reaches no `"?"` class, empty name or empty-tooltip focus: #82's naming rules are covered by EnB-Next #82's unit tests, not by these scenarios. T-NET-1 (`ts_*` with `ENB_STATE_LOG`), the rest of T-STA-1, follows with G2's `ts_*` | EnB-Next #82 and its migration ledger; the gate's outputs (EnB-TestBench `.work/gatesl13`, kept by hand) |
| **Client kinds that honour the user-file roots** (contract C-PRC-8, section 3) | e2e sets `ENB_USER_ROOT`, `ENB_TEMP_ROOT` and `ENB_CREATOR_DIR` only for these kinds, decided by window tag before launch (`contract.json` comes after it): `clientrun.USER_ROOT_KINDS`, today `next-transitional` (EnB-Next #88 on) and `next-transitional-x64`. Retail and client-exact: none set, inherited ones stripped, their launch otherwise unchanged. Built with T1 (#82, `userroots.py`) | contract 1.5 section 3, appendix C 1 |
| **Client kinds that take the test profile** (contract C-NET-9, section 3) | `next-transitional` (clientrun.NET_PROFILE_KINDS, TestBench #126; from EnB-Next's Phase 3 step A2, contract 1.7) and `next-transitional-x64`: e2e sets `ENB_NET_PROFILE=test` for these kinds only, decided by window tag before launch, never for retail or client-exact; a value already in e2e's environment wins; each run records the effective value as `net_profile` |
| **The whole route through AntaresProxy 1.3.2** with the frozen 64-bit client, 2026-12-30 | two flights on Windows, each PASS 128 of 128, and in each the checker refused all 277 damaged copies of the result; on the real clock, so no reference run and no gate verdict. The runner had a local change that is not merged. Not covered: TLS to the account service, the renewal of the session key, the proxy's Net-7 profile. An earlier start stopped at the first click: the runner took a helper window for the client's | EnB-Next's `build/keep/route-antprox` on the test PC |
| Parallel clients | N=8 and N=10: 14 runs in 599 s, no barrier timeout, lost gate byte, late step or given-up hold. Defender's load at the default set with 6 clients: 237 % of one core before #49, 19 % after | `tools/harness/README.md`; README "Defender and file churn" |
| The proxies | antprox-rs 1.2.1 (AntaresProxy-Rust 411f11e, release v1.2.1) in the store's `tools/antprox` (`baselines-det` 18472a9). No `--det` run uses antprox; it serves the old method's live and replay runs and the recordings of new conversations | `baseline.py tools` |
| Hosted CI | `unit-tests` (`.github/workflows/unit-tests.yml`): the harness's Python unit tests on one Windows job, on pull requests and pushes to main; green on main | GitHub Actions |

### Local measurements behind contract 1.9

Working runs of 2026-12-22 on TestBench's machine, under `--det` with the test server. The runs are not stored; the
contract's text beside each rule says what they show.

| What | Result | Contract |
|---|---|---|
| EnB-Next build m3c-ceac8038f (native, its own audio log), the default set, `verify --exact` against `next-transitional-6de744a8` | 26/26 in each of three runs, audio declared, `draw` NOT DECLARED | C-AUD-7 |
| Build m3-d47507891 with the passive Miles proxy (#147) beside it, three runs, the events compared in order | login 204 of 205 equal, `world_entry` with `play1` 93,668 of 96,971, `sp_combat` 57,935 of 61,534; one event per run differs (`driver_open`'s `api`), the rest only by -0 against 0 | C-AUD-7 |
| The frames after `frame_end`: 107 pairs of EnB-Next's working runs (67 native, 40 through the shim) | in the 7,640 common frames the 93 load events and 78 gate rows are all equal; every difference lies past the last common frame | O-EVT-4, O-NET-5 |
| Draw order, retail against P3b (exe f81e616d), the wide set | 241 shot pairs at the same frame: none reordered. The 19 scenarios with the other 99 pairs ran again: 17 give 129 pairs at the same frame, 7 of them with one skin block in another order (rule #37, retail's own chance), no other draw moved; 19 others differ in their draws or a texture's form, not in order; `ts_account` and `ui_account` were compared for order alone | O-DRW-4 |
| `AIL_background` answered 0 (#144) against Miles' own answer (#139), 2026-12-23: `retail-249f8524` and `next-transitional-6de744a8`, two runs each, the default set | every run 26/26 against the store and 26 of 26 the same between the proxies; busy in 4 and 2 of 228 calls (retail), 2 and 4 (transitional) | C-AUD-8 |
| Movie logs of EnB-Next's builds that still play through Bink | in 4 of 353 logs (2 of the first 101), a picture repeats an earlier frame's: frames 2 to 4 and 6 to 8 in the two of m3c, 2 and 3 in M5's `ui_charname`, 8 to 10, 12 to 14, 16 and 17 in M5's `tcore4` (2026-12-22 and 23); frame numbers equal in every pair | O-MOV-1, G5 (d) |
| `hold.txt` in the three equal runs of m3c-ceac8038f | 193, 197 and 201 rows; runs 1 and 2 share 151 frames and differ in the limit at 17 | section 14 |

## 2. The gates (test-plan section 9)

| Gate | State | Next step |
|---|---|---|
| G0 contract pinned | **Met for 1.14** (2026-12-31): merged and tagged, `contract-v1.14` on 252991a (TestBench #213); pinned in EnB-Next's 0003 (EnB-Next #471, merged abd2f94ce). The ship's shadow in 14 pictures, a table of accepted differences for one frozen client, three untested spot-light settings, and that an acceptance may stand where a cause is not proven. The owner approved this in substance ("2. Approved.", "yes to all three") and read one sentence of the contract word for word, not the whole wording; an independent review checked it. **Met for 1.13**: accepted by the owner ("The contract is approved", 2026-12-30), **merged and tagged** (2026-12-31, `contract-v1.13` on 22a1be4, TestBench #207): one named exception for small differences, a calculated list for one ground texture, new recordings of two scenes; pinned in EnB-Next's 0003 (EnB-Next #467, merged 42139004a). **1.12 merged and tagged** (2026-12-30, `contract-v1.12` on 9a96e10, TestBench #197): it writes down two answers of the owner of that day, the 20 planted mistakes and the 790 pictures; pinned in EnB-Next's 0003 (EnB-Next #458, merged 459e2287c). **1.10 accepted by the owner and tagged** (2026-12-29, `contract-v1.10` on 9fefa88, TestBench #184); pinned in EnB-Next's 0003 (EnB-Next #448, merged 186b8f2b8). #187 changed G6's definition after that tag without a paired PR; version 1.11 repairs that: **accepted by the owner on 2026-12-30, merged and tagged `contract-v1.11`** on 3cbf25e (TestBench #196), pinned in EnB-Next's 0003 (EnB-Next #451, merged d50da3603). **Met for 1.9** (2026-12-23): accepted by the owner, `contract-v1.9` on 1f5b212 (TestBench #150), pinned in EnB-Next's 0003 (EnB-Next #138). Earlier: 1.7 (`contract-v1.7` on e42db7da, TestBench #106; EnB-Next #105), 1.8 (`contract-v1.8`, TestBench #127 paired with EnB-Next #113), 1.0 tagged `contract-v1.0` (2026-12-16), 1.1 `contract-v1.1` and 1.2 `contract-v1.2` (2026-12-17, PR #60 with EnB-Next#53), 1.3 `contract-v1.3` (2026-12-18, #76 merged 47cb865, paired with EnB-Next#69 merged 51647227c; owner-approved), 1.4 `contract-v1.4` (#80 merged 2c7a543, pinned in EnB-Next's 0003; owner-approved), 1.5 `contract-v1.5` (#85 merged a902352, pinned in EnB-Next's 0003; owner-approved), 1.6 `contract-v1.6` (#101 merged 99ef1c4) | the gap in O-MOV-4 is answered (G5 (d)) and can be closed in the next version |
| G1 retail reference under `--det` | partly: the 44 units stored, two exact runs each (65eddb0); the manifests name the image, data, harness commit, every proxy's and the test server's build, contract version and probe lines | **met for the 44 units**, two exact runs each (1.10 accepted 2026-12-29). `ts_enter`, `ts_world`, `ts_station` and EA's data set are not stored; they are recorded only if a test needs them. New references are prepared here and stored only with the owner's approval |
| G2 transitional baseline | **From contract 1.15 on the 32-bit `next-transitional` is no client under test:** EnB-Next removes it (the removal's date: not merged yet); its recordings stay stored and its kept builds are tools. **The 64-bit client has its baseline** (2026-12-30): `next-transitional-x64-b052ad3d`, the client frozen at `d14eaa86d`, the default set and 43 scenarios run alone, three runs each, every pair exact; beside it the 32-bit client of the same revision, `next-transitional-910d9713`, one run each (`baselines-det` #11 to #13, 68badab). New builds are compared with the 64-bit one, except in `sb_jobs_accept` and `sb_jobs_fixed`: there, since `baselines-det` #15 (merged 2026-12-30, 92b6ae9), with `next-transitional-x64-13991573` (32-bit: `next-transitional-be06b189`), the client with the job board repair (EnB-Next 76a03f7ad); the 32-bit client runs only for a named question about drawing or the rules engine (the owner, 2026-12-29, passed on: "we're only keeping it as a tool to test rendering and the rules engine"). The 32-bit client: partly: the default set stored, three exact runs of each reference. In use, side by side: `next-transitional-6de744a8` (EnB-Next #114; `baselines-det` #5), the last one recorded through the shim, with Miles; `next-transitional-6b736bbd` (main 512bc235d, native; the default set and `sp_gate`; `baselines-det` #6), whose sounds end as the owner asked (EnB-Next #144); `next-transitional-1cd1eb91` (main b818d9c28, `options_combo` only; `baselines-det` #7). The owner approved each. Earlier ones: 12d57086, c70ae740, e467cd83 and 401f72e0 (section 1 and 7) | `ts_*` and `_det_*` for the transitional client; every difference from retail attributed in EnB-Next's migration ledger |
| G2a load events compared (file opens until 1.2) | partly: `loadevents.py` (#59) derives and compares load events per frame (the store's 91 runs self-exact on them), `disccmp.py` compares the opens per frame (#44), and `compare-runs` / `verify --exact` compare them (#62, #63, #65); EnB-Next's round 7 logs events equal to retail's on all 891 default-set frames; the output-files diff (C4, advisory) built: `outfiles.py` (T2), recorded by e2e at each session's end (`RUN\outfiles.json`), the per-user roots read for a client given them, the instance against its pristine snapshot for every client; `ts_charselect` (u3a and retail, two runs each) SAME within each client and between them; the read-only install run built (`readonly.py`, `e2e.py` / `detrun.py --read-only`, T4: the instance's exe and data folders and a data copy of its own denied to writers, the shared data never; fixture-proven in `test_readonly.py`): EnB-Next U3 (ae72e7339) under it, `_det_idle`, `ts_charselect` and the default set (one session) read-only PASS (the install's 1468 entries unchanged, no instance leak, no failed write, no write probe into the install, no access-denied line, `network.ini` and `auth.ini` served from memory, the host profile folders absent and VirtualStore unchanged; `release\authlogin.log` written through its allow, write-only, no delete; the copy verified by SHA-256 against the shared data; never a PASS over an empty snapshot, no events, no probe lines or no stderr file). Scope: `ENB_CREATOR_DIR` is snapshotted and probe-checked, not ACL-denied, the default set 26 / 26 SAME against `next-transitional-c70ae740` by `verify --exact` (enb_vfs.dll differs from the stored client's, DLLS DIFFER) | the output files into the stored runs, then C4 in `verify --exact` (proposed) |
| G3 network and authentication | met for EnB-Next's transitional client b3-83a8804e8 (2026-12-20). Driven, both clients: AUTH-01 8/8 on ours (`ts_auth_*`, #116, #118); retail's shim-only path recorded on all 8 answers (`_auth_probe*`: 'Cannot contact EA.com' 300, 'EA.com is temporarily unavailable' 301, and 'Unknown Error' with an uninitialised code for no Valid key and every Valid=FALSE, since retail does not read interface 0.1); ours shows the design's texts (3.3), code 0 on transport failures (deviation: the code is only the server's Code; INV-300/301 are in the text). AUTH-02 3/3, identical to retail step for step at the handshake drop points (`_ts_drop_*`, #115, #119). AUTH-03: the scenario (login screen first, no registration UI) and the code evidence (EnB-Next A3 deleted registration; B3's absence check and `nolegacy.py` 6/6); the server-log item dropped (owner, 2026-12-20). AUTH-04 4/4 on both clients (`ts_lkey_*`, `touchcheck.py`; soft brackets provisional). O-NET-1: `verify --exact --split-at GLOBAL_CONNECT` of b3gate3 against retail-249f8524: GLOBAL_CONNECT at frame 587 in both, no network-layer difference from it in 26/26, the sign-in's fields identical (POST against GET, the extra ServerInfo and no network.ini/auth.ini by design). WB-01 5/5 and content 5/5 against the owner-accepted crops (baselines-det#3), WB-02 5/5 (`panelrect.py check`, #123; thresholds provisional), EnB-Next's panel suites 40/40 and 17/17. Owner-accepted limits: SUPPORT's refusal is shown as no route, not separately evidenced (contract 1.8: ENB_DIAG_LOG); the panel pages are served on 127.0.0.1 (#120) | in-play drops (a world-serving scenario with `[Drop]`); calibrate the provisional windows and thresholds; PIT (no trigger gadget); per-resolution WB-02 (RD-04); `uilookup` from the `.map` for EnB-Next's client |
| G4 native core layer | the runs are there: EnB-Next's Phase 4 build 213d8a610 ran natively, 78 of 78 scenario runs, and `verify --exact` was 26/26 in each of three runs against the shim's reference; every gate since is native. The parity by layer is not recorded in this file | record the T-CORE and T-NET results of that build here |
| G5 per-layer oracles | (a) partly: draw-log floats as their exact bits (format 2, PR #18); the semantic draw log (`semdraw.py`, format in `tools/harness/semdraw.md`), the `rgba8` hash and the log-only proxy (#151) are merged, and EnB-Next's Phase 6 was judged with them: 28 of 28 draw sets equal (p6-next-f717e43e9, 2026-12-23). The fields named under G6 are written by the native client (EnB-Next, `ENB_SEMDRAW=2`) and compared since #185 (2026-12-28). First use, for information (2026-12-29, 102 pictures of 13 scenes, test builds of EnB-Next's `87f6b1374`, each run twice): Direct3D 8 against SDL_GPU, both 32 bit, 102 of 102 logs equal; 32 bit against 64 bit 1 of 102. 1.15 ends the log-only proxy's part, and the owner allowed the native log to judge later changes (2027-01-01, "yes"). What stays unproven: no proof of the native draw log against a proxy's log of the same build is possible for a later build. (b) met for retail, client-exact and the transitional client through the shim (#73, #64, #75, #76; EnB-Next #82); natively the state log was equal in the default-set gate of every accepted build since Phase 4 (the first M5 gate failed on `ship.rot`). **(c) run passed 2026-12-26, acceptance pending. (d) (i) not met: one clause fails. (d) (ii) pictures and schedule met, the sound (O-MOV-5) not checked here:** [below](#g5-c-and-d-the-verdict) | (c) the owner's word on the passive guard; (d) the owner's word on (i) |
| G6 pixel evidence for another renderer | **Met** (2026-12-31, contract 1.14) for one client only: EnB-Next's 64-bit client frozen at `d14eaa86d`, and for the scenes `sb_jobs_accept` and `sb_jobs_fixed` its repaired build `76a03f7ad`. [The verdict](#g6-the-verdict), condition by condition. **It does not say that the pictures equal the original's:** they differ in many places, the owner has accepted every row of [the table](g6-differences.md), many without a proven cause, and the table is now closed. One graphics card and one driver | none for this client. A later build is compared with this client's own recordings (O-DRW-1); if it is compared with the original, O-DRW-4 holds in full. The pictures on lavapipe and WARP are compared only with themselves |
| G7 cross-platform harness and CI | hosted CI for the harness's unit tests in place; no self-hosted runner (the user, 2026-12-17): the `--det` suite runs by hand on the machine with the retail install. The test server builds and passes its self-tests by hand on Windows x64, Linux x86-64 and arm64 and macOS arm64 (2026-12-30, on the commits and with the gaps on macOS that #200 names); on the Linux and macOS machines the stored conversations' test is skipped, since the store is private | the harness tests and T-CORE on Linux and macOS, and the self-test again on the commit that counts, all by hand on our own machines; conformance there (C18). Hosted CI is no longer asked for (owner, 2027-01-01) |
| G8 freeze | not started; it freezes `next-portable` (owner, 2027-01-01), which does not exist as a whole client yet | that client; its P0 baselines; LY-02's stored bytes for the packet types in use (a text search of EnB-Next's 04ced220c left 85 of 263 that look unused; `logoff` is not one of them after all, since Net-7 sends it; the other 84 still have to be checked one by one); the behaviour rows, whose list is still an untracked file in EnB and goes into that repository (test plan G8) |

### G6: the verdict

**Met, 2026-12-31,** by test plan section 9 with contract 1.14, for the client named in the table above and the recordings of the store `baselines-det` at `abd7b6b`. With this verdict
[g6-differences.md](g6-differences.md) is closed: nothing in it changes any more, and no later build may use it.

What is marked "counted again" was done for this verdict on 2026-12-31, on a Mac, from the stored files and copies of the test PC's kept folders, with this
repository's `semdraw.py` and `gfxjudge.py` and a throw-away script. No client ran.

| What the gate asks | State | Evidence |
|---|---|---|
| The contract is in force (G0) | met | G0 above: #213, EnB-Next #471 |
| The draw log carries and compares the six fields; O-PIX-4's five conditions | met | [below](#g6-the-conditions-of-o-pix-4), one by one |
| Every judged cell is within its limit | met | counted again: 787 of 787 pass, 3 skipped; the 64-bit client's 790 stored pictures are the bytes that were judged, and 780 are Direct3D 8's to the byte. The scene file is the accepted one of 790 cells (`8dd61793…`, `gfxlimits.txt`). The repaired client's renderer draws the same 790 pictures to the byte |
| The limits come before the results, from the spread of several known-good renderers | **not so; the owner accepted it** | one card only, the limits set with the results known (2026-12-29); the eleven cells of 2026-12-30 before anything of them was drawn (#187, contract 1.11). `gfxjudge.py` calculates the limits anew and refuses others |
| Coverage of the drawn states | met, in part by a listed exception | 17 axes covered; lights, depth range, scale and fog distances by the exception in `gfxjudge.md` (reviewed in #197). Not counted again |
| Planted mistakes, chosen by TestBench and recorded before the run | met with the named exceptions | TestBench's 87 and EnB-Next's 72, [below](#the-cells-condition-5); 20 and 5 named pairs of mistake and cell accepted by the owner. Not counted again |
| No spot light in any stored log, so `falloff`, `theta` and `phi` stay unplanted | met | counted again: 1,812 native logs in the store and the 906 kept ones for condition (4), none has one. (The original's logs hold no lights) |
| Self-exact pictures on lavapipe and WARP | met | `baselines-det` #16 (`abd7b6b`), 790 each, every picture has its manifest's checksum. That they repeat is in their README and in #209, where the tool compared each set with its repeats (WARP 3 runs, lavapipe 4); the repeats are not stored. Lavapipe's pictures come from the test program built from source, not from a finished client |
| The client's own game pictures repeat exactly | met | counted again: three runs of each of the 44 units, and of the two repaired scenes: every picture and draw log has the same bytes |
| Two renderers of one build draw the same | met but for one page | counted again: 436 of 437 logs SAME; `options_graphics` differs, accepted. For the repaired client `76a03f7ad`, 16 of 16 logs of its two scenes are SAME |
| Every difference from the original, and everything not compared, has a row | met | counted again: 434 pairs. 235 INCOMPLETE and 199 DIFF by the tool; 26 have neither a differing field nor a differing pixel and need no row but 18 and 19; each of the other 408 has one. The four pictures without a partner are row 20 |
| No difference is larger than its row | met | counted again: frames, fields and, for the 64-bit client, all three pixel numbers of all 434 pairs are those of the table's appendix; the sizes of rows 1 to 3, 5, 6, 13, 14, 19, 21, 23 to 29, 31 and 32 agree, and no world draws are missing or added in row 4's eleven pictures. Row 7 was counted outside the shortcut bar, x 290 to 829 and y 910 to 1009; its 15 pictures give exactly the row's numbers. The comparison of texture contents was counted in the review, not the points of rows 8 to 11, 15 and 30, see below |
| No NOT COMPARABLE, no `unlogged` above 0 | met | counted again: none; no log has an entry in `errors` |
| Each row has the owner's yes, and where its cause is not proven, they were told so | met | the table, row by row. Rows with a cause that is unknown or probable: 2, 3, 4, 6 to 11, 13, 15, 21 to 23, 30 to 32 ([section 7](#7-decisions)) |
| The owner's written acceptance of the reported differences | met | their answers of 2026-12-31, [section 7](#7-decisions) |

**Accepted, not proven.** The causes of the rows just named. The most visible are the wormhole's sparks (23), pictures taken at another moment (13) and five web panels that nobody looked at (31); most of the others can hardly be seen. The galaxy map's texture (2)
was not measured, and the owner was told so. Between the two widths, 2,082 draws have no measured shift ([below](#the-logs-condition-4)).

**Not tested.**

- AMD and Intel graphics, or any other card or driver than the one used.
- The Linux and Mac clients, and Vulkan or Metal on a graphics card.
- Uneven world scales (1,231 draws): the coverage exception rests there on reading the code alone.
- Three cells: `cube_map`, `light_spot`, `fog_step`. They count as neither passed nor accepted.
- How the shipped client opens the renderer and its window, and what comes after the captured picture (the brightness pass).
- What the original's recordings do not hold: model names, lights, material, the game's state and more (rows 18 to 20).
- By eye only 3 of the 70 sign-in and account pictures and 2 of the 7 web panels were looked at (rows 24, 31).

**Not checked again for this verdict:** the points measured with the reconstruction (rows 8 to 11, 15, 18, 30), the pictures of the planted mistakes and the coverage count. Their evidence is not in the store.
Direct3D 8's 790 pictures are in EnB-Next's repository (`tests/gfx/d3d8_pictures`). The logs of the kept `sp_flight` run (row 32) have the checksums in the table and show no draw difference from the original in its five pictures,
but for the text of row 15. The comparison of texture contents was repeated in the review, with the test PC's list of converted textures (`rawmap2.json`).

### G6: the conditions of O-PIX-4

As of 2026-12-31. The client is EnB-Next's, frozen at `d14eaa86d`; the scene file has 790 cells (EnB-Next `3411dc3eb`; its main has it since
#455). Three cells are skipped by the owner's decision and count as neither passed nor accepted:
`cube_map` and `light_spot` (not used by the game) and `fog_step` (equal fog distances are to be corrected in the game's
scene configurations). The limits per cell were accepted by the owner (2026-12-29, and 2026-12-30 for the eleven new
cells), who knew that EnB-Next had seen its results first and that only one card was used. They say nothing about game
pictures.

| Condition | State | Evidence |
|---|---|---|
| (1) every field is defined | met | contract 1.9 and 1.10, section 13.3 |
| (2) the client under test writes them | met | the 64-bit client's logs were read here (2026-12-29); its recording is stored (`baselines-det` #11) |
| (3) the reader compares them | met | #185; clears, copies and drawing that is not logged: #186 |
| (4) the gameplay scenes' logs | discrete fields: met, with the owner's word on what differs. Attribution: by contract 1.13's named exception, accepted by the owner: shifts up to one pixel by their size, eleven larger draws named one by one (the six sparks not traced and not called rounding), other fields by the limits of part (c), 2,082 draws untraced; **met** since 2026-12-31, with contract 1.13 pinned (EnB-Next #467) and its checker for one ground texture merged (#204). The ship's shadow, a texture the client draws itself, counts in 14 pictures by contract 1.14; it is equal between the two 32-bit builds in all 14, and no other texture is drawn by the client in any of the 437 logs (counted again 2026-12-31). Coverage: by a listed exception | [the logs](#the-logs-condition-4) |
| (5) the 64-bit client's renderer draws the cells, planted mistakes included | cells: met. Planted mistakes: met by contract 1.12 (#197): every one that shows is refused in at least one cell, and the 24 pairs that pass are accepted by the owner, each up to its size | [the cells](#the-cells-condition-5) |

#### The logs, condition (4)

- **Between the two renderers:** the 69 scenes were drawn on 2026-12-30 by two 32-bit builds of `d14eaa86d`, Direct3D
  8 and SDL_GPU. 436 of 437 logs are exactly equal. The other is the graphics options page, which offers other
  settings with the new renderer. The owner, 2026-12-30: "The graphics options are a known accepted change that I
  decided not to port back to the 32 bit version. It need not stop the closure." (passed on by EnB-Next's
  coordinator). That covers this page only.
- **The 64-bit client:** its own logs of these scenes, `sp_flight` repeated with the 32-bit run's input (steered
  freely, 4 of its logs had differed in discrete fields and one had no counterpart), pair with the SDL_GPU ones draw
  by draw (76,709). `mesh.hash` differs in 6,401 draws of 371 logs. The corners of all of them were read from both
  running clients (2026-12-30): same number of corners; in most of these draws their values differ in the last digits,
  the exceptions are named below. 38,568 draws differ in a float field or the mesh: 34,499 in the matrices or the mesh, measured with both sides' own matrices, and 4,069 only in light, texture matrix or material, which no shift measures. Of the 32,417 with a corner on
  the screen half move by less than 0.001 pixel, 61 by more than 0.5 and 11 by more than one: six of the wormhole's
  sparks (49 to 2,530 pixels: at other moments and places, the cause not traced; accepted by the owner, 2026-12-29, who saw a picture; the sizes accepted on 2026-12-30 with contract 1.13),
  three at the arrival in a station (one draw of ice particles, 14 of its corners, up to 2.5; two of the station's hull 1.05), one engine trail (1.7 only because the
  measurement paired the wrong corners: it is the same trail with its corners in another order, equal within 0.02 units in
  TestBench's own measurement of 2026-12-30, on the test PC; so not a shift), and a name label in `aim_analyze` that is set to whole
  pixels and so stands one pixel further right. The owner accepted the recordings on 2026-12-30, told of the label,
  the room up to 0.6 pixel apart, single pixels at a station's edge, the 13 texture logs, and that not every
  difference was traced one by one. The ice particles' 2.5 pixels and the hull's 1.05 were
  asked again, with their size in the picture (501 pixels over 8 steps, the largest 105), and accepted: "Yes to all six small differences"
  (2026-12-30, [section 7](#7-decisions)). The same answer accepts that shifts of up to one pixel are named rounding by their size, with the
  2,082 draws below as untraced. That rule is in contract 1.13 (#207), merged, tagged
  and pinned by EnB-Next (#467) on 2026-12-31. Its part (c) sets limits for depth, light, texture matrix, material and a mesh's colours, directions and texture coordinates; the owner's approval of the contract covers it
  ([section 7](#7-decisions)).
- **`tex0.hash` differs in 14 logs. The owner has accepted all of them: the one of the star map on 2026-12-29 (EnB-Next's `docs/engineering/baseline-freeze.md`), the other 13 on 2026-12-30.** These are textures the client writes or draws itself: the ground of sectors
  2409 and 2295 (1 of 262,144 and 1 of 65,536 texels, one step; the 7 written here before came from a traced run in
  which the never-written value of B-30, below, was not the stored runs'); a hidden digit in `sp_gate`'s speed number (2 logs);
  the ship's picture in the star map (11 of 16,384 texels, at most 2 steps); and the ship's shadow in 9 logs, 1 to 5
  of 4,096 texels: at most 2 steps of its 16-bit colour in 7 logs, but in sectors 1493 and 4195 also 2 and 1 texels by
  up to 17 of 63 steps of green. The 32 draws of the shadow and their meshes are equal; only their matrices differ,
  which moves the shadow by at most 0.002 texel. Probably each is a texel on an edge that went to the neighbouring
  surface, whose colour it has; which edge was not calculated.
- **The ground of sector 2409 is not steady on x64 (B-30), found on 2026-12-30.** In `sp_land_pld_all` the client works the horizon
  table out itself and reads one 16-bit value behind the height map that nothing writes. 28 of 32 runs gave the stored hash, 2 of 16
  of the frozen client and 2 of 16 of the one with the job board repair another one. Six texels move by at most one step; the
  picture is byte-identical. All 65,536 values give 14 hashes (calculated), and all 14 came out of a running 64-bit client: one found, 13
  with the value set by a debugger. The 32-bit clients have 14 others; one was seen, 13 are calculated only. A checker for exactly
  these lists is merged (#204, 2026-12-31). The owner has said yes to the 14 (2026-12-30); the rule is in contract 1.13 (#207). The tools name such a run SAME by the calculated list, and any other hash a DIFF. The
  2002 client has the same defect (SP-12); its own hash there is not explained by it.
- **Weak spots:** the report gives "rounding" as the cause by the size of the shift, not by tracing each draw; and
  2,082 differing draws have no corner on the screen and no measure. The report O-DRW-1 asks for, one line per draw
  with each field's largest difference, exists on the test PC (38,568 draws), with the logs
  of both clients and checksums, in `C:\EnBDevelopment\baselines-kept\o-drw-1-d14eaa86d`.
- **Coverage**, judged 2026-12-30 from one run of every stored scene (869 logs, 674 states) and the native logs of the
  frozen client's recording (874 logs, 633 states): 4 native states had no cell; with the new cells every state has
  one on the 17 axes compared. **That is only part of it:** the set of lights, the viewport's depth range, the world's
  scale and the fog's distances are not among these axes. Each drawn set of lights has a cell, but not with every
  state it is drawn with, and four of the nine drawn depth ranges have none (0.25..0.5, 0.5..1, 0.95..1, 0.96..1).
  With lights and depth range counted, 784 of 890 drawn combinations have no cell of their own (the reviewer's count).
  For these four axes there is a listed exception, with its reasons and its check, in `tools/harness/gfxjudge.md`
  (Coverage); a pair in them that is not independent, the depth offset in a depth range (191 draws, 0..0.95), has a
  cell of its own since 2026-12-30 (`bias_range`). 278 draws have equal fog distances, whose cell is skipped.

#### The cells, condition (5)

- **The program** is EnB-Next's judge program built for 64 bits (`5c2c974cf`, whose scene files are those of
  `3411dc3eb`) and linked with the very renderer libraries of the frozen client; EnB-Next compared their bytes in both
  programs. It draws with validation on and without a window, so how the client opens the renderer and its window is
  not covered here.
- **Result**, by TestBench's judge (`tools/harness/gfxjudge.py`): 787 of 787 judged cells within the limits. 780 equal
  Direct3D 8's picture to the byte, 7 differ by one step in one pixel. All 790 pictures equal those of the 32-bit
  judge program, drawn forward, again and in reverse order.
- **EnB-Next's 72 planted mistakes**, which TestBench's judge pins: 24,347 visible, 24,342 refused, 5 not; the owner
  accepted these five by name (test plan G6). That was counted on the 32-bit program's pictures. EnB-Next drew the 72
  with both programs and reports no differing picture; it did not keep them.
- **TestBench's own planted mistakes**, 87, listed with a SHA-256 before their runs, at least one per field of `mat`,
  `texm`, `lights`, `material`, `bump`, `viewport` and `target` and per texture form. They sit between the scene and
  the shipped renderer; without a mistake the program gives the stored bytes in 790 of 790 cells.
  - 85 show, each refused in at least one cell: 17,441 visible pictures, 17,417 refused, 24 not.
  - 2 of the first 84 change nothing in any cell and were replaced, as the test plan allows; the replacements are
    among the 85. Red and blue exchanged in the colour mask: the one cell with a mask writes both. Anisotropic
    filtering lost on texture 1: no cell uses it there.
  - 2 of the 85, drawing into the frame instead of a texture and the same with a smaller viewport, stop the program in
    a debug run, by an assertion of SDL. Without SDL's checks, as the shipped client runs, they draw: 7 cells each, all
    refused. All 87 were drawn that way for this count; the other 85 gave the same counts as with the checks.
  - Of the 24, 4 are pairs the owner accepted on 2026-12-29, no larger. **20 are new; the owner, 2026-12-30: "The 20 new mistakes are accepted and pass."** (passed on by EnB-Next's
    coordinator), each only for its mistake and cell and up to its size (contract 1.12, TestBench #197): 7 in `bias_range`
    (limit 14 in every pixel; up to 875 pixels, at most 13 steps), 5 in `log341` (up to 21 pixels, 3 steps), 2 each in
    `log022` and `log499` (up to 1,887 pixels, 3 steps), one each in `log104` (1,441 pixels, 7 steps), `log287` (907,
    5), `log564` (846, 3) and `shadow_redrawn` (63, 4). The client would pass tighter limits that catch them all,
    since its picture equals Direct3D 8's in these eight cells; but such limits would be set after the result and on
    one card's output.

### G2: the 64-bit baseline against retail

Of 2026-12-30, from the stored recordings only: `next-transitional-x64-b052ad3d` against `retail-249f8524`. 43 of retail's 44
units have a counterpart (`ui_chardecal_secret` has none); 413 pictures' logs were paired, 319 of them at the same frame. Discrete
fields only; no tolerance for floats or pixels. The 32-bit baseline shows the same but for differences between the
two widths, two of them not explained (below).

**The list that counts since 2026-12-31 is [g6-differences.md](g6-differences.md).** Where this section says less or something else, the table holds: "no draw more or less" is true for world draws, not for flat ones (its row 4);
the texture hashes of which the original holds only the raw form were compared since (row 18); and the owner has answered for every row.

- **Not compared:** the state log, because retail's stored runs have none, so O-STA-2 has no evidence here; and
  texture hashes where retail's log holds only the raw form (27,062 uses of the first texture, 9,371 of the second); mesh
  names and hashes and texture sources; `ui_chardecal_refused`, which retail's store lacks.
- **A player could see two whose visible effect we found in no paper of EnB-Next.** The job board, **repaired since** (below): retail keeps an accepted job in the list, the frozen
  client removes it and shows "Job Accepted". Net-7's reply has only 4 of its 12 bytes; EnB-Next's client reads what
  is missing as 0, which means accepted. Net-7 sends that reply before it decides whether the job is given (read in its source by
  EnB-Next's coordinator, not played), so a refused job should also show "Job Accepted", with "Job unavailable." in the chat. Retail's own code reads the three fields from memory
  it never cleared and acts on status 0 to 3 only; any other value shows nothing and deletes nothing (EnB-Next's coordinator, from
  the disassembly; the value itself was not read out). EnB-Next's client zeroes that memory since `71c4c0da3`. **The owner
  (2026-12-30) called it "a major difference in behavior", and then: "Yes, the job board repair may go ahead"** (both passed on by EnB-Next's coordinator).
  EnB-Next `76a03f7ad` (on its main through #461) no longer takes a reply without a status as accepted. `sb_jobs_accept` and
  `sb_jobs_fixed` are recorded again with it (`baselines-det` #15). In both clients the picture `jobs_accepted` now equals retail's in every pixel,
  with the same draws in the fields compared; against the frozen client only that picture and its log changed. All
  44 units ran with the repaired client too: no other log, picture or message differs but the ground of sector 2409 in one 64-bit run (B-30, above).
  The old recordings stay in the store, and the tools refuse them as a reference (#205). Eight named scenarios
  play replies to it (#202, `sb_jobs_reply_*`; seven hand-made, expected results from the original's code, which was not run with them).
  The frozen 64-bit client, 2026-12-30, one run each: the four short replies fail, refused job included ("Job Accepted", the job
  goes); 12 bytes with status 0 to 3 pass. The repaired client passes all eight. The second is a distant crystal,
  83 pixels in `w_faction`, that EnB-Next's client does not draw. **Its cause is proven** (EnB-Next's mesh lane, 2026-12-30): since
  EnB-Next #435 the shortcut bar stays filled, which is 4 more flat draws or 8 triangles; the world gets the triangle limit
  (`PolyBudget`, 30,000) minus what the interface draws, and this crystal was the last model to fit. The frozen 64-bit client
  with the limit at 30,008 draws it, and the lane found the other pictures equal. The 2002 source has the same rule; retail itself was not run with a
  filled bar. The owner accepts it (2026-12-30), told that nobody measured whether such an object can flicker.
- **Not explained** (the owner accepts the seam in `w_faction` and two sound counts, 59 against 62 and 8 against 9, 2026-12-30; the shield sound's 57 on 64 bits with the closing answer, 2026-12-31): the order of 1 to 14 draws in ten pictures of the default set, in nine of them with no draw more or less (`w_faction` also
  lacks the crystal's four); a left-over address state of the second texture stage in `w_skills` (12 draws) and `w_entered` (2)
  (the triangle limit is excluded: at 30,008 the order stays the same. EnB-Next's search is stopped, the commit unknown: the change came between `f717e43e9` and
  `c6a74d769`, the upper end from a short scene that was not checked on the older build. Nine of the ten pictures have no differing pixel
  outside the shortcut bar; `w_faction` has 557, at most 7 of 255. The second texture stage is switched off in all 14 draws, so its left-over state is never used);
  59 (32 bits) and 57 (64 bits) starts of one shield sound in the default set where retail has 62, of which only the step from 59 to 57 has a
  cause (the last bits of a position); between the two widths, a door sound one frame later in `sb_rooms` and one start less in `sb_emote_dock`.
- **Stays a DIFF:** the floats in the avatar's position messages, mostly up to 0.007 units, because no rule under O-NET-4
  exists.
- **Small ones, accepted with the closing answer (2026-12-31, [section 7](#7-decisions)):** the shield sound's 57 starts on 64 bits (an earlier question named 59 against 62); the shortcut bar stays filled where retail's is empty (EnB-Next #435; so "shortcut created" and "weapon
  activated" are not played there, 3 to 0 each, and "weapon in range" plays 8 times instead of 20, that cause probable); two settings files are read
  earlier (EnB-Next #420); the scanner's tooltip has the same text on a smaller texture; the game's own mouse cursor stands over web panels (EnB-Next #159); one skin
  draw stands at another place in the order (rule #37); `co0102nw.dds` is opened by retail only (cause probable, not proven).
- **The other differences** have a named cause, or a probable one that is marked so: changes EnB-Next made on purpose, declared deviations, and script steps that come at another
  frame because the harness also counts retail's file openings as traffic. The rows for
  EnB-Next's migration ledger are EnB-Next's to write.

### G5 (c) and (d): the verdict

Of 2026-12-26, against the text of test-plan section 9. Working runs on TestBench's machine, not stored. Both
removals merged before these parts were met: Miles (EnB-Next #135) and Bink (EnB-Next #141).

**(c) Sound: the guard run passed, acceptance pending.** The last open run, the run-time guard on EnB-Next's last Miles build,
passed on 2026-12-26. Its guard ran in the passive proxy, which the contract calls "an experiment, never a gate result"
(contract 1.9, the shim-only variables). (c) counts as met when the owner accepts the passive guard's verdict for it.

| The gate asks | Result |
|---|---|
| Static check (`milesimports.py`) | PASS for retail, and for EnB-Next's last builds with Miles: `m3c-ceac8038f` and `m3-main-02324d538` (checked again 2026-12-26) |
| Run-time guard | retail and `next-transitional-6de744a8`, two runs each of the default set, 26/26, no call reported (2026-12-23). EnB-Next's last Miles build itself, `m3-main-02324d538` (exe SHA-256 `ffe41759`...`b12c1`), runs natively: one run of the default set, `--det` with audio, 26/26, no call reported (2026-12-26; passive proxy SHA-256 `9ae06722`...`5b5ea`; record `gate/miles-guard-r1` on TestBench's machine, not stored). The passive guard does not name the getters the shim answers from the virtual clock; this exe imports four, below. Beside a native client the proxy used to write no guard file; it does now, and a unit test makes such a call and sees it named |
| The four virtual-clock getters `m3-main-02324d538` imports, by its source at 02324d538 (`transitional/wwaudio`; read, not run) | `AIL_sample_ms_position` and `AIL_stream_ms_position` are called for the length only (NULL for the position: `miles_audio_device.cpp` 383, 403, 600); `AIL_3D_sample_length` is a length (369, 634); `AIL_background` is never asked under the harness (`audiodevice.cpp` 70 sets `m_NeverBackground`, `miles_audio_device.cpp` 323) |
| `AIL_background` measured | busy in 2 to 4 of 228 calls a run (section 1), 1 or 2 in the later runs with the final proxy; no stored reference changes when it answers 0 |
| Native audio log, Miles still playing, against the stored reference | `m3c-ceac8038f`: 26/26 in each of three runs, audio declared |
| The same against the wide recordings (P3b, f81e616d) | 41 scenarios: 34 the same in every declared layer (`draw` NOT DECLARED), 7 with a difference. In six of them it is not in the sound: the older proxy's `ship.vel` (4) and the test server's replies for two job scenes (2), both proven. In `ui_chardecal_secret` the recording has 3 more audio lines at frame 1686, after its last frame. `ui_chat_rejoin` is among the 34, but differed between its own two runs, and again in 3 of 6 pairs of repeats |

**(d) (i) Before Bink went: every clause but one.** Retail's movie log is exact in two runs (8,059 events). O-MOV-4 is
answered: retail shows frames 1 to 1,151 of 1,152 and closes with `n` 1152. The offline manifest exists (#142). The
native builds that still played through Bink showed retail's frame numbers at the same client frames in every log compared.
**The clause that fails:** in 4 of 353 native logs a picture was that of an earlier frame. The gate allows this only if
a separate retail run shows the same, and none did. With the client frozen on purpose, retail on the real clock showed
2 wrong pictures in 42 freezes, but they matched no movie picture; EnB-Next's build with Bink showed 7 earlier pictures
in 34. No retail run has shown it; more could be made, with retail and with the kept Bink builds.

**(d) (ii) The build without Bink: pictures and schedule met (O-MOV-1 to 3); O-MOV-5 open.** `m6-final-4bdcce38c`,
`m6-main-f88734487` and `p6-next-f7c64628b`: 1,151 pictures equal to retail's in schedule and content in every
full-length log; `m6-final`: 13,576 pictures in 99 logs, all equal; and no earlier picture in 28 freezes of 800 ms for
each build. O-MOV-5, the sound, is reported by EnB-Next (offline tests, the owner's acceptance of FFmpeg's decode) and
not checked here.

**What is proposed to the owner:** waive the failing clause of (d) (i), with the 4 logs named. The gate's text stays; a
waiver would be recorded in section 7.

## 3. The phases of the test bed (test-plan section 2.5)

| # | State | Notes |
|---|---|---|
| 0 census | met | the release thread was first judged harmless and was not (determinism-census.md, "The release barrier") |
| 1 virtual clock | met | the login page pixel-exact after the rebase (census residue 6) |
| 2 barriers | met | loader and release exercised; the exit barrier built, reached by no scenario (the lightmap worker is dead in retail) |
| 3S test server | met | `ts_charselect`, `ts_charcreate`, `ts_account` exact |
| 3R recorded playback | met | the default set exact |
| 4 input and shots by frame | met | the hold removed every LATE step |
| 5 audio from the virtual clock | partly | positions, lengths and loops on the virtual clock; no client with Miles asks it for a status or an end of sound (`milesimports.py`, which covers those clients only; contract C-AUD-6), and `AIL_background` answers 0 (C-AUD-8, #144). The run-time guard names no call either (G5 (c)). Open: the owner's word on the passive guard, and O-MOV-5 |
| 6 the store under `--det` | partly met | `Open-EnB/baselines-det`: every unit, two runs each; the transitional default set, three runs; build records and the stale refusal in `builds.py`. A run's `audio.jsonl` of 1 MiB or more is not stored (#53) |
| 7 M4 | partly | G4: the native runs are done (section 2); G5: section 2 |
| 8 live sets on the test server | met | every live scenario stored; the station avatars' skin order (#37) and the character-select split (#45) resolved |

## 4. Order of work

1. The transitional client's `ts_*` and `_det_*`, and its differences from retail into EnB-Next's ledger (G2).
2. The output-files diff (C4, G2a): built (`outfiles.py`, T2); next, the stored runs keep their output files.
3. `ts_enter`, `ts_world`, `ts_station` measured for exactness on EnB-Next's client; the recordings `_play3` to `_play10` under `--det`.
4. Re-exercise under `--det` the fixes whose exercise rested on the old method (#22).
5. Authentication fault scripts in the test server (G3): met 2026-12-20 (section 2).
6. The contract's harness side: `contract.json`, NOT DECLARED and the native launch are in use (G4).
7. The run-time guard on EnB-Next's last Miles build (G5 (c)): run passed 2026-12-26, acceptance pending (section 2). G6 is met (section 2).

## 5. Open items

The open TestBench issues are the list; this section adds what is not an issue.

- #19: one loader-barrier timeout in one client-exact run per mode.
- #21: every proxy's and the test server's build are recorded and checked by `builds.py` for `capture` and `detrun`
  (stale builds refused); the issue is still open for what remains (e2e run directly) or to be closed.
- #22: re-exercise under `--det` the fixes whose exercise rested on the old method (B-01, B-03, B-05, B-14, B-15).
- #23: play6 run alone parts at the login by 24 frames, not attributed.
- #53: a run's `audio.jsonl` of 1 MiB or more is not stored (36 of the 44 retail units, and the transitional default
  set), and `disccmp` between two such folders then compares no audio events at all and says nothing.
- #54: sp_nexttarget, one healthy retail pair differed (the `mob_destroyed` shot, 3949 pixels; one audio volume frame).
- A free Present a scenario makes within the last 60 frames before a `wait-since` target would still move the target
  (none in the default set): a limitation of `wait-since`, to remember when writing scenarios.
- `battery.py`'s live Net-7 sets stay exclusive (one database); every stored scenario now runs on the test server.
- Supporting accounts for multi-client cases (groups, formation flying): built when the first such case is written;
  the baseline is always the admin account's client, baselines are not duplicated per account, and only as many
  accounts as the case needs (the user, 2026-11-25). On the test server the accounts are scripted, not restored.

## 6. The bug ledger

Moved to GitHub issues (`issue-migration.md`), approved and filed by the user's decision of 2026-12-16: the
reconstruction's entries as `Open-EnB/EnB` issues (#694 to #717: `needs-case`, `faithful` and `client-exact`), the
test bed's as `Open-EnB/EnB-TestBench` issues (#19 to #23). New bugs are filed as issues directly (test-plan
section 5).

## 7. Decisions

The user's decisions on the test bed, with their dates. Proposed entries for EnB's decision log (none has a D-number
yet) are marked *EnB log*.

| Decision | Date |
|---|---|
| **The deterministic store**: `Open-EnB/baselines-det` replaces `Open-EnB/baselines`, whose real-clock runs are not comparable with exact ones. The old store has been removed to free space. *EnB log* | 2026-12-16 |
| **The store's Git LFS budget is 8 GB** (under the account's 10 GB). Frames and captures go through LFS; every run's frames are kept. About 0.6 GB in the local LFS cache on 2026-12-17 | 2026-12-17 |
| **No self-hosted runners.** The `--det` suite (the install, the store) runs by hand on the machine with the retail install; hosted CI runs only what needs no game data | 2026-12-17 |
| **Gate G7 needs no hosted CI:** "I don't believe I want to have our progress be contingent on availability of CI actions"; runs on our own Mac and Linux machines are enough, and G7 stays apart from G8 | 2027-01-01 |
| **Gate G8 freezes `next-portable`**, "the one built fully from C++ 20 in the project's src\ tree"; RD-07's finished comparison counts; LY-02 covers the packet types still in use | 2027-01-01 |
| **Hosted CI for TestBench's own tests**: the `unit-tests` workflow, lean (one Windows job, docs-only changes skipped) | 2026-12-16 |
| **The issue migration** (`issue-migration.md`): the labels and the list approved and filed | 2026-12-16 |
| **Contract changes**: reviewed, then approved by the user before merge; 1.1 approved (2026-12-17), 1.2 (2026-12-17), 1.3 (2026-12-18), 1.4 (2026-12-19) | 2026-12-19 |
| **Deliberate re-baselines of the transitional reference** (test-plan section 7.2): prepared and held, stored only with the owner's approval; W3 (`next-transitional-12d57086`), D3 (`next-transitional-c70ae740`) approved (2026-12-18) and A2 (`next-transitional-e467cd83`, EnB-Next #103; approved 2026-12-19 conditional on the confirming gate on the final build, met 2026-12-20) and EnB-Next b3-83a8804e8 (`next-transitional-401f72e0`, approved 2026-12-20: next row) | 2026-12-20 |
| **The transitional reference moves to `next-transitional-401f72e0`** (test-plan section 7.2; `baselines-det` PR #4, merged 0b96c89): EnB-Next b3-83a8804e8 (exe f1dd1156), 3 `--det` runs of the default set, every pair exact; harness 488eed9, contract 1.7, d3d8 44c1d606, testserver b04cbbbb, held in `tools/held/next-transitional-401f72e0`; it replaces `next-transitional-e467cd83`, which stays stored (since superseded: section 2, G2). The owner approved it 2026-12-20, accepting two differences against e467cd83: the six `browser_*` scenarios' one more draw at draws 170/171, EnB-Next's panel texture quad; and `world_entry`'s missing `co0102nw.dds` open pair at frame 195, attributed 'probable, unproven': one DDS load's two retail lookups (`ddsfile.cpp`), the texture's known use the character-creation name field (`ui_shard.cpp:491-501`), with A3's hidden FE01A registration art sharing it plausible. Captured with `ENB_NET_PROFILE=test` set by hand: the per-kind table did not name the kind yet (listed since the followups-20261220 PR, which also records `net_profile` in the manifests) | 2026-12-20 |
| **Contract 1.9 accepted**, after the owner reviewed it and EnB-Next #138: "I've reviewed contract 1.9 and PR138. I accept the contract." The accepted answers, Q1 to Q13, are in the contract's changelog. Covered by Q8: the two re-captures and the P3b reference that test plan 7.2 lists. Any other new reference needs its own approval | 2026-12-23 |
| **A second transitional reference beside `next-transitional-6de744a8`** (test-plan section 7.2): "Yes, they may store another reference", for EnB-Next main 512bc235d (exe c4910dd1) and the one cause EnB-Next #144, slowed sounds play to their end. A difference #144 does not explain: nothing is stored. Stored as `next-transitional-6b736bbd` (baselines-det #6): default set and `sp_gate`, three exact runs each; only `world_entry`, `play1`, `play1_windows` and `play6` differ from 6de744a8, in audio, all from #144. Found after the approval, in `play6`: some short effects start earlier (one by 9 frames), and one slowed effect loses its voice at 96 % (the 16-voice limit) | 2026-12-23 |
| **Re-captures with audio values** (test-plan section 7.2, "Re-captures for a stored field"; contract C-AUD-4, O-AUD-2): approved for `next-transitional-c70ae740` and retail's stored references (`retail-249f8524`), on conditions: a re-capture only (same image, data and harness settings); a summary to the owner before any swap; the old captures kept until the owner approves the swap. Done, swapped at `baselines-det` 51dbc67 (the schema-2 code: #81) | 2026-12-19 |
| **No further recording of retail** but for something a stored recording lacks, with its reason named first; **rebuilding the 2002 program byte for byte "was never the scope or mandate of this project"**: off the gates and lists (test plan G1, G8). Replaces the decision of 2026-12-16 on client-exact | 2026-12-28 |
| **Contract 1.10 accepted**: "1.10 may be merged." The answers to its four questions are in TestBench #184. For the picture test (G6) also: the limits per cell of the 778-cell scene file, accepted knowing that they were set with the results known and on one card; three cells skipped; five planted mistakes that may pass, by name (test plan G6). None of this says that G6 is met | 2026-12-29 |
| **The limit of the cell `fog_wide`** in the picture test's scene file, at most 1 step in each colour: "yes" (passed on by EnB-Next's coordinator). The file itself, now of 790 cells, comes with contract 1.11 | 2026-12-29 |
| **Contract 1.11 accepted** as a whole: "Yes to both" (passed on by EnB-Next's coordinator): the limits of the eleven new cells, the five planted mistakes carried over to the file of 790 cells, with the coverage exception and "one graphics card" named to the owner as weak spots. The other half of the answer: **the recording of the frozen 64-bit client** (EnB-Next `d14eaa86d`) **is the reference for the 64-bit client, the 32-bit recording is kept beside it**, both stored (`baselines-det` #11), with their small rounding differences: 13 logs with a differing texture (three clearly brighter or darker points in two shadows named), a name label one pixel further right in a room up to 0.6 pixel apart, single pixels at a station's edge | 2026-12-30 |
| **Four more differences between the two recordings may stay**: "Yes, all four may stay" (passed on by EnB-Next's coordinator): in `sb_rooms` a loop's pitch rises 168 frames later on 64 bits; `sb_refinery` draws another count of random numbers in two frames (not traced), the default set in 417; in `sp_dock` the ship stands up to 0.45 units further along for about 430 frames (looks like rounding that adds up, not proven). For this recording and at these sizes; anything new or larger is not covered | 2026-12-30 |
| **20 more planted mistakes may pass**, each only for its mistake and cell and up to its size: "The 20 new mistakes are accepted and pass." (passed on by EnB-Next's coordinator; the owner had seen a sheet with them). In contract 1.12, TestBench #197 | 2026-12-30 |
| **One more reference for the picture test:** the frozen 64-bit client's own pictures of the 790 cells: "You may store the 790 image reference." (passed on by EnB-Next's coordinator). Beside Direct3D 8's pictures, which stay and give G6's verdict. In contract 1.12, TestBench #197; stored in `inputs/gfx-refs/next-x64-d14eaa86d` (`baselines-det` #14, 567fff7). Direct3D 8's own pictures are not in the store but in EnB-Next's repository (`tests/gfx/d3d8_pictures`, 790 PNG) | 2026-12-30 |
| **The job board repair and its recordings**: "Yes, the job board repair may go in.", and after the full comparison "Yes, the job board repair may go ahead" (passed on by EnB-Next's coordinator). The frozen client gets this one repair, and `sb_jobs_accept` and `sb_jobs_fixed` are recorded again (`baselines-det` #15). It covers nothing else. On the public Net-7 server the job still leaves the list, because the server itself deletes it (EnB-Next #461) | 2026-12-30 |
| **Six small differences may stay**: "Yes to all six small differences" (passed on by EnB-Next's coordinator): the distant crystal in `w_faction` (83 pixels); on arrival at a station the ice particles (2.5 pixels) and the hull (about one pixel in two places); a seam in the faction list (557 pixels, at most 7 of 255); the shield sound 59 against 62 times and one station sound 8 against 9, causes unknown; the 14 calculated values of one ground texture; shifts of up to one pixel between the frozen client's 64-bit and 32-bit recordings, the larger ones named. The owner was also told: whether such a crystal can flicker was not measured; the arrival differs in 501 pixels over 8 steps, the largest 105; of the 32-bit client's 14 values one was seen and 13 are calculated; 2,082 draws have no measure, and an error below one pixel goes unnoticed. The last two points are rules and come with contract 1.13 (#207) | 2026-12-30 |
| **Contract 1.13**: "The contract is approved" (passed on by EnB-Next's coordinator). The owner was asked two things together: whether these small differences may stay, with their sizes, causes and the weak point (a real fault smaller than the limits would not be noticed in this comparison), and whether the text is approved. The differences: depth, light, colour and texture position (part (c)); the sizes of the six wormhole sparks, 49 to 2,530 pixels; five more engine trails. The owner was also told that the approval covers the name label and the first engine trail | 2026-12-30 |
| **Nine differences from the original, and that Phases 6 and 7 may be closed**: "Yes, Phases 6 and 7 may be closed, with these differences" (passed on by EnB-Next's coordinator). For gate G6 this answer alone was not enough: more differences were found after it (next line). The question named nine the owner had not been asked about: the shortcut bar that stays filled, with its sounds; the shield sound's 57 starts against 62; the mouse cursor over web panels; the scanner tooltip's smaller texture; two settings files read earlier; one skin part in another drawing order; the own position in station messages, up to 0.046 units; one texture file not opened; a left-over setting of a switched-off texture stage. The question asked for "all reported differences from the original accepted, including these nine". It also named what was not tested: AMD and Intel graphics, a Linux PC, Windows on ARM and an Intel Mac; chat, reconnecting and a clean Windows installation against the public Net-7; the full test routes after the job board repair; and that on Linux with four processors and no graphics card 0 of 3 test runs passed | 2026-12-31 |
| **All other differences from the original, for gate G6** (each question and what it covers: [g6-differences.md](g6-differences.md)). The missing line in the opening movie: "I see your question about a missing trademark notice in the opening movie - that's OK." 20:08 UTC: "1. Yes, i am aware of and have approved the first three you listed. 2. Approved." (the second about contract 1.14's three changes). 20:18: "The 10 items you listed may stay too". 21:44: "yes to all three": that their acceptance may count where the cause isn't proven, five flight pictures with the points not named before, and the galaxy map | 2026-12-31 |
| **The 790 test pictures from two software renderers may be stored**, WARP and lavapipe: "You may store the reference pictures." (passed on by EnB-Next's coordinator). Told after that answer: 461 and 593 of 787 pictures differ from Direct3D 8's by more than the card's limits, the cause not examined, so they show only whether this drawing changes later | 2026-12-31 |
| **The graphics options page** may differ in the comparison of the two renderers' draw logs as well; the quote is under G6, condition (4) | 2026-12-30 |
| **The baseline store** is private, cloned beside the tree (its path from the machine config). It holds observations of running the client (frames, logs, manifests) and the run inputs (recordings, conversations, database snapshots), never the game's files. Not encrypted: the repository is private and stays private. *EnB log* | 2026-11-24 |
| **Baselines are not duplicated per account**: a multi-client case's baseline is the admin account's client; supporting accounts have none. *EnB log* | 2026-11-25 |
| **The local database may be snapshotted and restored around a test**; superseded for tests on the test server, whose state is scripted. *EnB log* | 2026-11-24 |
| **Recording 10 holds a stargate jump, a landing and a take-off; no scripted in-game movie shipped**, so SP-09 is a unit check only. *EnB log* | 2026-11-24 |
| D324 ("everything a server must answer is tested live on the local Net-7") is superseded by D327 (the test server); EnB's log should say so. *EnB log* | 2026-12-16 |

## 8. Open questions for the user

The questions on contract 1.10 were answered in TestBench #184. Contract 1.11 and the logs with a differing texture were accepted on 2026-12-30, and so was contract 1.13 (section 7). Contract 1.14 and the differences from the original were answered on 2026-12-31 (section 7).

Open:

- None for gate G6.
