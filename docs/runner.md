# The runner card

How an agent runs a gate or a capture and reports it, cheaply. A runner executes and reports; the harness's tools
give every verdict. A runner does not change code, tests, deviations or the store, and does not diagnose: on a
FAIL it reports and stops. What each gate must establish is in [the test plan](test-plan.md) section 9; this card
only says how to run the checks. Option details: each tool's `--help`, then `tools/harness/README.md`; read only
the section you need.

## Rules

1. **One blocking command per step, started in the background.** `detrun.py`, `baseline.py capture` and `e2e.py`
   block until they finish and then print their summary. Start the step with your tool's background mode (Claude
   Code: `run_in_background`, then `t3_background_wait`), its output sent to a file in the run folder, and wait for
   the one completion notice. Never `nohup ... &` with `sleep` / `tail` loops: every poll re-reads your whole
   context. `tools/agents_guard.py` refuses both (a Claude Code hook in `.claude/settings.json`; another agent can
   run `python tools/agents_guard.py --check "<command>"` first). It reads the command's text, so a command that only
   mentions such a pattern (an edit script, a grep) is refused too: put that text in a file.
2. **Read only the last line.** `detrun.py` and `baseline.py verify --exact` end with the `RES` line
   (`tools/harness/resline.py`): `tail -1` the output file and report that line as it is. Read the per-scenario table
   above it only for a FAIL. Don't open screenshots, draw logs, `audio.jsonl`, `state` logs or dumps.
3. **Check inputs first.** Verify the SHA-256 of the build the brief names before running; a mismatch is a FAIL with
   reason `sha`. `python tools/harness/builds.py` must show no stale build (no `--allow-stale` unless the brief says).
   A stale build is `RES FAIL 0/0 exit=1 fail=[stale:<build>]`: stop there. Never rebuild a proxy or the test server
   yourself; the coordinator replaces it (see Coordinators).
4. **Take the client lock only through the tools.** `detrun.py` and `baseline.py capture` take it themselves. A run
   waiting on the lock is normal; don't kill other clients.
5. **One retry, never more.** A run that fails its health check (real time let in, a crashed client) may be rerun
   once. Report both outcomes.
   A scenario that fails with `keyboard layout: ... No result` was refused, not judged: report `exit:<label>` with that
   line, not as a fault of the client. It can be run again once Windows has the US layout
   active; the owner switches it, never the runner.
6. **Never print the environment.** Only the variables you set.

## Recipes

`<out>` is `.work/gate/<tag>` in your checkout, `<exe>` the build under test, `<ref>` the stored client the brief names
(for example `next-transitional-c70ae740`), `<set>` the scenarios: for the default set,
`python tools/harness/e2e.py list` with the `ts_*` scenarios left out (26 scenarios).

Every recipe names its server (`--testserver replay`, `live/NAME`). A run that names none gets the server its scenarios have on the det
method (`replay` for the default set; `ts_*` and `live/NAME` ones their own; names needing different servers are refused;
`detrun.py` and `e2e.py run`; antprox 1.3.0 has no replay server of its own, so no run starts antprox's `/REPLAY`);
antprox starts only for `e2e.py --live` and the `--front antprox` experiment (README, "One proxy"), neither a gate.

**Self-exactness of a build (G2; the swap rule):** three runs, each against the stored reference.

```
python tools/harness/detrun.py <set> --det --retail 0 --ours 3 --exe <exe> --testserver replay --parallel 3 --out <out> > <out>.txt 2>&1
python tools/harness/baseline.py verify --exact --run <out>/ours-K --set default --client <ref>     # K = 1..3, last line each
```

"NOT COMPARABLE no reference any more: replaced by <client>": verify that scenario with `--client <client>` as well and report both lines.

**Self-exactness with the sign-in split (only when the brief says `--split-at`, e.g. EnB-Next A2):** the same runs, each
verified with the split at the client's GLOBAL_CONNECT. The network layer is judged from it on, every other layer whole; the
network lines before it, the `network.ini` / `auth.ini` load events and every `auth#N` (sign-in HTTP) line, after the GLOBAL_CONNECT too (wherever they fall), are listed in
`<out>/ours-K/split-pre-<ref>.txt` and are not a DIFF. The RES line ends `split=GLOBAL_CONNECT pre=<n>`: report it
as it is, it is not a full comparison. A run without a GLOBAL_CONNECT is NOT COMPARABLE (`exit=2`), a FAIL.

```
python tools/harness/baseline.py verify --exact --run <out>/ours-K --set default --client <ref> --split-at GLOBAL_CONNECT     # K = 1..3, last line each
```

**Retail against itself (G1):** `--retail N --ours 0`, `--testserver replay` and no `--exe`; verify each `<out>/retail-K` with `--set default`.

**A live set (`sp_*`, `sb_*`, `ui_*`) on the test server:** one scenario at a time, its recorded conversation as the
server (`live/NAME`, test-server.md section 12):

```
python tools/harness/detrun.py NAME --det --retail 2 --ours 0 --testserver live/NAME --parallel 2 --out <out> > <out>.txt 2>&1
```

**With the state log (C-STA-1; motion and UI state per frame):** put `ENB_STATE_LOG=1-1000000` (a frame range) in
front of the command; each run folder then holds `state.jsonl`. Check and compare with the tool, never by reading:

```
python tools/harness/statelog.py check <run>/state.jsonl --clock <run>/detclock_frames.txt
python tools/harness/statelog.py compare <runA>/state.jsonl <runB>/state.jsonl --e2e <runA>/e2e.log <runB>/e2e.log
```

`--e2e` pairs the frames per scenario and stops at the last scenario's end, so the frames a client logs as it exits
(runs end a frame or more apart) are reported as not compared, not as a difference. Report its last line; a NOT
COMPARABLE is a FAIL.

**The test server's message logs:** `python tools/testserver/logcmp.py RUN_A RUN_B` (each run picks its own loopback
address, which it masks; never `cmp` the files).

**Read-only install run (G2a, T4):** add `--read-only` to the ours runs (refused for retail).

**Output files (G2a, C4, advisory):** `python tools/harness/outfiles.py compare --within|--between RUN_A RUN_B`, the two
run folders (each holds `outfiles.json`; `--within`: two runs of one client; `--between`: retail against it).

**Display gamma (RD-06):** `python tools/harness/rampcheck.py CLIENT.exe RUN...`: EnB-Next's client names no function that
changes the display's gamma ramp and changed it in none of these native runs. Exit 0 pass, 1 FAIL, 2 not judged (give
every run that ran at the same time, or run alone). Builds from before EnB-Next's own brightness pass fail: say so.

**Capture or re-capture into the store:** not a runner's job without an explicit brief that names the store, the
exe and its held copy (`tools/held/`); then `baseline.py capture` as the brief says, and `check-recapture` before
anything is committed.

**Offline unit tests (every change, seconds):**

```
python -m unittest discover -s tools -p "test_*.py"
python -m unittest discover -s tools/harness -p "test_*.py"
```

## Coordinators

What a coordinator does around a runner. The policy is in `AGENTS.md`, the procedure in the `testbench-coordinate`
skill.

- **Brief:** the repo and commit, "read AGENTS.md and docs/runner.md", the exact commands from the recipes with
  `<out>` filled in, and the reply wanted (the `RES` lines and any paths). Nothing else: the card carries the rules.
- **A stale build:** prefer a held one. `python tools/harness/builds.py install-held tools/held/<name>` installs a held
  folder's builds only when they were built from the tree's sources as they are now, keeps the builds it replaces
  (`tools/held/replaced-<time>`) and logs what is in place (`tools/held/installed.log`). The plain `builds.py` listing
  says which held folder has a stale build's exact binary. For a run compared against a stored reference, the
  reference's own binary is right even when the sources moved on: `install-held tools/held/<name> --reference <client>`
  installs it, and `detrun.py --reference <client>` accepts it as `reference-exact` (the stale builds taken are, key for key, those of one run of
  the reference; current ones are judged by their sources); captures always need current sources. Rebuild (`run_reference.py build`, `audiolog.py build`,
  `tools/testserver/run.py build`) only when no held folder matches, and never in a checkout whose builds back a stored
  reference: hold them first (`builds.py hold <name> [d3d8,mss32log,testserver]`, which holds stale builds too).
- **Check a PASS before passing it on:** two runs of one client that differ in size, frame count or line count are
  checked with the tool for that log (statelog `compare`, `logcmp.py`) before anyone else gets them.
- **Data for another project** stays in `.work` (not stored, not committed, cleaned up): say so, give the folders
  and the format references (state log: `statelog.py`'s docstring and contract C-STA-1/2; server log: test-server.md
  section 4).

## Messages

One line each. Name PRs and commits; never paste diffs, logs or tables.

```
REQ  <project> <PR#|sha> <scope: unit | gate:<G> | scn:<names> | capture> [exe path, sha256] [ref]
RES  PASS|FAIL <same>/<total> exit=<n> fail=[<scenario>:<first diff>] run=<out>
RES  NOT COMPARED 0/0 exit=2 fail=[nothing-compared] run=<out>
FLAG <PR#> <file> <one-line concern>
```

`NOT COMPARED` is not a pass and not a result for a gate: `detrun.py` had one run in the batch, so no comparison was
made (a run that failed reads `FAIL`). Report it as it is. The run's folder can still be checked against a stored
reference with `baseline.py verify --exact`, whose RES line is then the result. `masked-pixels=<n>` on it: pictures of n
scenarios differ under the shot mask (not judged, named in the output); report it with the line. `listed-b30=<n>`: n
comparisons have another hash for the ground of `surface_2409`, one its calculated list allows (`groundb30.py`, named in the
output); report it too.

A run with antprox in front of the test server (`--front`, an experiment) says `RES EXPERIMENT ...` in place of PASS or FAIL;
it is never a gate result. The tools print the `RES` line themselves; a runner copies it, adding the build or PR it ran. It lists the scenarios as
the tools reported them (SAME, SAME with declared deviations, DIFF, NOT COMPARED); a
declared deviation is not a DIFF. Add prose only to a FAIL or a FLAG, and keep it to what the tool printed. A
coordinator batches questions into one message rather than several.
