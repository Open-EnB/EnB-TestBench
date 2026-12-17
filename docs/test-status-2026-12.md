# Test status, December 2026

The current state of the test plan's work (`test-plan.md`): results, the gates and phases, the order of work, open
items. Dated; superseded by the next month's status doc. The measurements behind each line are in
`determinism-census.md` and `test-server.md`; this file points there instead of repeating them.

## 1. Where things stand (2026-12-16)

**The deterministic test bed works.** Merged in TestBench PRs #2 to #14 (main 4e54e1b): the virtual clock with the
loader, exit and release barriers, LOADPRESENT and Miles' sleeps off the clock; the hold; input and shots by frame; the
network gate; the test server (C++, no antprox, no Net-7); the exact checker with field masks and NOTHING COMPARED;
parallel clients (`detrun --parallel`, a mutex per launch, kill-on-close jobs, the desktop untouched, the N-slot lock);
the draw trace and LOD trace; window title tags; the debuggers' rules. PR #15 adds the harness-client contract 1.0 and
this rewrite of the plan.

| Measure | Result | Where |
|---|---|---|
| The default set (26), retail against retail, `--det`, the test server's playback | 26 / 26 SAME serial and with four clients at once; 2380 s of client time at N=1, 596 s at N=4 (4.0 x) | test-server.md section 11 |
| The same, before the test bed (real clock, the store, leave-one-out) | the retail control 1 / 26; a stored run against the other four 19-21 / 26 | determinism-census.md |
| `_det_idle`, `_det_login`, `_det_input` | retail against retail and client-exact against retail equal: draw logs, pixels, input lines | determinism-census.md |
| `ts_charselect`, `ts_charcreate`, `ts_account` | retail exact within one path, every message both ways (masks only); `ts_account`'s two paths attributed and fixed | test-server.md sections 9, 10 |
| client-exact against retail, the default set | 23 / 26, and the three DIFFs are LOGIN byte 128 alone (EnB-10 in `issue-migration.md`): every shot, draw log and audio item of play1, play1_windows and play6 equal. Measured 2026-12-16 at EnB 65dfe63d1 (EnB PR #693, the camera's FOV getters swapped in source: the particle batch, EnB-11, fixed) against TestBench 4e54e1b, retail x2 + ours x1, `--parallel 3`; retail against retail 26 / 26 | `.work/detrun/fov-65dfe63d1` (main checkout); test-server.md section 11 |
| **The retail reference under `--det`** (gate G1) | captured into `Open-EnB/baselines-det` 4496c1b, two runs of each: the default set (26, one session a run), `_det_idle`, `_det_login`, `_det_input`, `ts_charselect`, `ts_account`, and `ts_charcreate` at daac589. Every pair exact, and each stored run SAME under `verify --exact` against the other. Env `geforce-rtx-3060-ti-1280x1024`, Net-7 data, harness 3968534 (`ts_charcreate`: 813bf15), contract 1.0 | the store's manifests and `exact.json` |
| client-exact against the stored reference | default set 23 / 26; `_det_*` and `ts_charselect` SAME; `ts_account` and `ts_charcreate` DIFF. All five DIFFs are LOGIN byte 128 alone (play1, play1_windows, play6, ts_account, ts_charcreate x2). client-exact linked 2026-12-16 14:08 (sha256 9b102ff9) | builder store, `.work/batch2` of its worktree; builder charcreate, `.work/gcc-ce` of its worktree |
| `ts_charcreate`, retail against retail | exact under the padding's mask, and stored (baselines-det daac589). Without it: GLOBAL_CREATE_CHARACTER bytes 528, 530-532, 534-536, 538 (the padding behind the ship, never written; ten retail runs: five all zero, five with leftovers, no two alike) | test-server.md section 10 |
| Parallel clients | N=8: 14 runs in 599 s wall (2,578 s summed), memory never below 10.7 GB free, CPU 21 % average (peak 74 %). N=10: 14 runs in 599 s, never below 10.1 GB, CPU 29 % (peak 100 %). No barrier timeout, lost gate byte, late step or given-up hold at either | `tools/harness/README.md` |
| EnB-Next's transitional client | being measured (builder tnext, branch `t3/compare-transitional-retail`): retail x2 and transitional x2, `--parallel 3`, the first divergences per layer | to come |
| The live sets (station, space, creation screens) | on the test server under `--det` (phase 8): a recording of one Net-7 run per scenario played back keyed on the client's messages, the global side too for character creation. 34 scenarios stored, two retail runs each, every pair exact; client-exact against them SAME or LOGIN byte 128 alone (EnB-10, Open-EnB/EnB#703). Left on the old store: sb_buysell, sb_jobs_accept, sb_vendor (the station avatars' skin draw order, EnB-TestBench #37) | `Open-EnB/baselines-det` d76f33d, 76cde8e, 79370e4; test-server.md section 12 |

## 2. The gates (test-plan section 9)

| Gate | State | Next step |
|---|---|---|
| G0 contract pinned | PR #15 open | the user merges #15; tag `contract-v1.0`; EnB-Next records its decision |
| G1 retail reference under `--det` | partly: captured 2026-12-16 for the Net-7 data set, two exact runs each (`ts_charcreate` included); the manifests name the image, data, harness commit, every proxy's and the test server's build, contract version and probe lines | the third run the gate asks for; EA's data set; `ts_enter`, `ts_world`, `ts_station` |
| G2 transitional baseline | being measured (tnext) | three self-exact runs; differences into EnB-Next's ledger |
| G2a file opens compared | not started | `compare-runs` over the event log's file lines per frame |
| G3 network and authentication | not started | test-server fault and reconnect scripts |
| G4 native core layer | EnB-Next Phase 4 design | the harness's native launch and NOT DECLARED (contract appendix C 1-3) |
| G5 per-layer oracles | (a)-(d) not started | audio status and end-of-sound; hex floats |
| G6 pixel reference data | not started (needs Phase 6) | |
| G7 cross-platform harness and CI | not started; TestBench has no CI workflow; the Python tests run locally | the user's decision on a self-hosted Windows runner |
| G8 freeze | client-exact 23 / 26 on the default set, LOGIN byte 128 alone; the live sets not yet under `--det` | EnB-10 |

## 3. The phases of the test bed (test-plan section 2.5)

| # | State | Notes |
|---|---|---|
| 0 census | met | the release thread was first judged harmless and was not (determinism-census.md, "The release barrier") |
| 1 virtual clock | met | the login page pixel-exact after the rebase (census residue 6) |
| 2 barriers | met | loader and release exercised; the exit barrier built, reached by no scenario (the lightmap worker is dead in retail) |
| 3S test server | met | `ts_charselect`, `ts_charcreate`, `ts_account` exact |
| 3R recorded playback | met | the default set exact |
| 4 input and shots by frame | met | the hold removed every LATE step |
| 5 audio from the virtual clock | partly | positions, lengths and loops on the virtual clock; status queries and end-of-sound callbacks still real time (contract C-AUD-6) |
| 6 the store under `--det` | partly met | `Open-EnB/baselines-det`: the default set, `_det_*`, `ts_charselect`, `ts_charcreate`, `ts_account`, two runs each; issue #21's build records and stale refusal in `builds.py` |
| 7 M4 | open | EnB-Next Phase 4; gates G4 and G5 |
| 8 live sets on the test server | met but for three | 34 stored (station, space, creation and account screens); sb_buysell, sb_jobs_accept and sb_vendor wait for #37; the quiet wait's anchor under load (#36) can still part a pair (test-server.md section 12) |

## 4. Order of work

1. Merge PR #15; tag `contract-v1.0` (G0).
2. tnext's transitional measurement; its differences to EnB-Next (G2).
3. (Done for two runs, 2026-12-16; a third run remains) Manifest additions (TB-3), then the store
   captured under `--det` for the default set, `_det_*` and `ts_*`, three
   runs each (G1, phase 6).
4. The event log's file lines compared per frame (G2a); the output-files diff (C4).
5. `ts_enter`, `ts_world`, `ts_station` measured for exactness; the recordings `_play3` to `_play10` under `--det`.
6. (Done but for sb_buysell, sb_jobs_accept, sb_vendor, 2026-12-17) The live sets moved to the test server in the order the scenarios need it: station entry and its terminals
   (`sb_*`, UI-03, UI-04), then space (`sp_*`), then the creation and account screens (`ui_*`) (phase 8). Each move
   retires that scenario's old store run.
7. Authentication fault scripts in the test server (G3).
8. The contract's harness side: `contract.json` in the shim, NOT DECLARED, the native launch (G4).
9. Audio status and end-of-sound on the virtual clock; the binkw32 movie oracle; hex floats and the semantic draw log
   (G5).

## 5. Open items carried from the old plan

From test-plan draft 5's section 11 (2026-12-16), still open:

- client-exact's LOGIN byte 128: EnB-10 (filed when the issue list is approved). The particle batch (EnB-11) is fixed in EnB PR #693 and filed closed.
- GLOBAL_CREATE_CHARACTER 528-538 (EnB-12, EnB #705): closed as not planned 2026-12-16; retail's padding varies too
  and is masked (test-server.md section 10).
- One loader-barrier timeout in one ours run per mode: TB-1.
- play6 alone parting at the login by 24 frames, not attributed: TB-5.
- A free Present a scenario makes within the last 60 frames before a `wait-since` target would still move the target
  (none in the default set): a limitation of `wait-since`, to remember when writing scenarios.
- `battery.py`'s live Net-7 sets stay exclusive (one database) until they move to the test server.
- (Resolved 2026-12-17) Scenarios with `creator-avatar:` shared a machine-wide file (TB-2, issue #20), and the
  creation pages wrote one too (#45): the d3d8shot proxy now opens, creates and deletes the Creator's files in each
  run's own folder (`D3D8SHOT_CREATOR_DIR`, test-server.md section 12), failing closed.

From the old section 7 (the week of 2026-11-24), still relevant:

- The store's space runs hold their full `messages.log` (49-58 MB a run); moot once those runs are replaced.
- `sb_jobs_accept` fails on a board with no Explore job; `sb_jobs_fixed` (Net-7 `/testjobs`) and, later, the test
  server's scripted board replace it.
- Supporting accounts for multi-client cases (groups, formation flying): built when the first such case is written;
  the baseline is always the admin account's client, baselines are not duplicated per account, and only as many
  accounts as the case needs (the user, 2026-11-25). On the test server the accounts are scripted, not restored.

Everything else in the old sections 7 and 11 (the week's order, the P0 status table of 2026-11-27, the run-by-run
verdicts, the first night's measurements) is superseded by the `--det` results above or recorded in
determinism-census.md and test-server.md; it stays in git history (test-plan.md at bc8eb9d).

## 6. The bug ledger's review

The 43 entries were reviewed against the old method's wrong assumptions (`issue-migration.md` section 1): 36 valid,
5 to re-check under `--det` (B-03, B-05, B-14, B-15, B-41), 2 likely artifacts (B-08, B-31). Proposed: 12 open EnB
issues (8 `needs-case`, B-28, and three new client-exact differences), 12 `faithful` EnB issues filed closed, 5
TestBench issues; 15 entries done and 7 dropped, each with its reason. Awaiting the user's approval to file.

## 7. Decisions to record, and open questions

The old plan's section 10 held decisions that belong in EnB's decision log. Proposed entries for the EnB coordinator
(none of them has a D-number yet):

- **The deterministic store** (2026-12-16): `Open-EnB/baselines-det` replaces `Open-EnB/baselines`, whose real-clock
  runs are not comparable with exact ones and which is to be deleted.
- **The baseline store** (the user, 2026-11-24): the private repository `Open-EnB/baselines`, cloned beside the tree
  (its path from the machine config). It holds observations from running the client (frames, logs, manifests) and the
  run inputs (recordings, record tracks, database snapshots), never the game's files. Not encrypted: the repository is
  private and stays private. Frames and captures go through Git LFS; every run's frames are kept.
- **Baselines are not duplicated per account** (the user, 2026-11-25): a multi-client case's baseline is the admin
  account's client; supporting accounts have none.
- **The local database may be snapshotted and restored around a test** (the user, 2026-11-24); superseded for tests on
  the test server, whose state is scripted.
- **Recording 10 holds a stargate jump, a landing and a take-off; no scripted in-game movie shipped**, so SP-09 is a
  unit check only (the user, 2026-11-24).
- D324 ("everything a server must answer is tested live on the local Net-7") is superseded by D327 (the test server);
  EnB's log should say so.

Open questions for the user:

1. Git LFS's quota for the store once the default set and the live sets are captured under `--det` (frames of about
   1 MB a shot, three runs a scenario).
2. A self-hosted Windows runner for the nightly `--det` suite (gate G7): approve it, and where its private inputs
   (the store, the install) may be read.
3. Hosted CI for TestBench's own tests and the test server's self-test: on the public repository's free minutes now,
   or later.
4. The issue migration (`issue-migration.md`): approve the labels and the list.
5. How much of the link's reproduction (IMG-03) belongs before the freeze (EnB's question, carried from the old plan).
