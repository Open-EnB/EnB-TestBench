# Working in EnB-TestBench

This repository is the oracle for the Earth & Beyond clients: the harness, the test plan, the harness-client contract
and the baseline store's tools. Other projects (EnB, EnB-Next, AntaresProxy-Rust) are tested here. They do not change
what a pass means. Read [the test plan](docs/test-plan.md) (gates: section 9), [the status](docs/test-status.md) and,
to run anything, [the runner card](docs/runner.md).

- **Keep the oracle independent.** Never weaken a test, tolerance, deviation (`tools/harness/deviations.json`),
  skip, scenario assertion or reference run to make a change pass. An intended baseline change is its own PR under
  test-plan section 7.2, with the owner's approval. A PR from another project that touches `tools/test_*.py`,
  `tools/harness/test_*.py`, `deviations.json`, the scenarios (`tools/harness/e2e/`), the masks (`pktmask.py`,
  `drawmask.py`), a comparator or its defaults (`baseline.py`, `detrun.py`, `ssim.py`, `loadevents.py`,
  `outfiles.py`, `readonly.py` and the other checks in `tools/harness/README.md`), `docs/client-contract.md`,
  `docs/test-plan.md` or the store gets an integrity review (skill `testbench-integrity`) before it merges.
- **Contract and gates change in lockstep** with EnB-Next's decision record 0003 (test-plan G0). The owner approves
  those merges; other PRs merge after an independent review.
- **Pick the procedure from `.agents/skills`.** Other tools may read the same SKILL.md directly. Edit the canonical
  skill, then run `python tools/agents.py sync`. CI fails on drift (`tools/test_agents.py`). Keep provider
  configuration local; the one shared piece is the guard hook in `.claude/settings.json` (`tools/agents_guard.py`,
  which other providers can call with `--check`).
- **Match the model to the role.** Running a gate or a capture by the card: the provider's smallest model. Building
  a specified harness change: a mid-tier model. Contract drafts, integrity reviews, diagnosing a DIFF or a flaky run,
  and coordination: the strongest model. Independent review: a fresh Claude Opus (see G0).
- **Keep context small.** Start long runs in the background and wait for the one completion notice; never poll with
  `sleep` and `tail`. Write logs to the run folder and read only the summary the tool prints. Never read screenshots,
  raw logs or draw dumps into context: the comparison tools give the verdict. Don't re-read docs the card already
  summarizes. At the end of a phase, `python tools/agentcost.py --since <date>` lists what each Claude session
  cost and flags the ones that broke these rules.
- **Coordinate cheaply** (skill `testbench-coordinate`). A coordinator's every wake-up re-reads its whole context:
  compact or hand off to a fresh thread (with a short note of what is open) at about 200K tokens; batch questions
  to other coordinators; wait for completion notices rather than reading child threads. An independent review is
  one full round and at most one delta round; the coordinator fixes what is left. Replace a stale build from a held
  folder (`builds.py install-held`) before rebuilding, and hold builds that back a stored reference
  (`builds.py hold`) before anything rebuilds them: the builds are not reproducible.
- **Report tersely**, in the formats in [the runner card](docs/runner.md#messages): one `RES` line per result, prose
  only for a FAIL or a FLAG.
- Work in this checkout. Leave sibling repositories, installs, the store and other agents' running sessions untouched
  unless the task says otherwise. The client lock (`tools/harness/clientlock.py`) is shared: never take it by hand or
  kill another agent's client.
- Keep game files, captures, personal data and secrets out of commits and outputs. Print only the environment
  variables you set or check, never the whole environment.
- Commit, publish, delegate and change project decisions only within the authorized task. Report the revision, what
  ran, what was skipped and why.
