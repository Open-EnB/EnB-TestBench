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
4. **Take the client lock only through the tools.** `detrun.py` and `baseline.py capture` take it themselves. A run
   waiting on the lock is normal; don't kill other clients.
5. **One retry, never more.** A run that fails its health check (real time let in, a crashed client) may be rerun
   once. Report both outcomes.
6. **Never print the environment.** Only the variables you set.

## Recipes

`<out>` is `.work/gate/<tag>` in your checkout, `<exe>` the build under test, `<ref>` the stored client the brief names
(for example `next-transitional-c70ae740`), `<set>` the scenarios: for the default set,
`python tools/harness/e2e.py list` with the `ts_*` scenarios left out (26 scenarios).

**Self-exactness of a build (G2; the swap rule):** three runs, each against the stored reference.

```
python tools/harness/detrun.py <set> --det --retail 0 --ours 3 --exe <exe> --testserver replay --parallel 3 --out <out> > <out>.txt 2>&1
python tools/harness/baseline.py verify --exact --run <out>/ours-K --set default --client <ref>     # K = 1..3, last line each
```

**Retail against itself (G1):** `--retail N --ours 0` and no `--exe`; verify each `<out>/retail-K` with `--set default`.

**Read-only install run (G2a, T4):** add `--read-only` to the ours runs (refused for retail).

**Output files (G2a, C4, advisory):** `python tools/harness/outfiles.py compare --within|--between RUN_A RUN_B`, the two
run folders (each holds `outfiles.json`; `--within`: two runs of one client; `--between`: retail against it).

**Capture or re-capture into the store:** not a runner's job without an explicit brief that names the store, the
exe and its held copy (`tools/held/`); then `baseline.py capture` as the brief says, and `check-recapture` before
anything is committed.

**Offline unit tests (every change, seconds):**

```
python -m unittest discover -s tools -p "test_*.py"
python -m unittest discover -s tools/harness -p "test_*.py"
```

## Messages

One line each. Name PRs and commits; never paste diffs, logs or tables.

```
REQ  <project> <PR#|sha> <scope: unit | gate:<G> | scn:<names> | capture> [exe path, sha256] [ref]
RES  PASS|FAIL <same>/<total> exit=<n> fail=[<scenario>:<first diff>] run=<out>
FLAG <PR#> <file> <one-line concern>
```

The tools print the `RES` line themselves; a runner copies it, adding the build or PR it ran. It lists the scenarios as
the tools reported them (SAME, SAME with declared deviations, DIFF, NOT COMPARED); a
declared deviation is not a DIFF. Add prose only to a FAIL or a FLAG, and keep it to what the tool printed. A
coordinator batches questions into one message rather than several.
