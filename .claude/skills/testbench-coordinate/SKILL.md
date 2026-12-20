---
name: testbench-coordinate
description: Coordinate TestBench work for other projects - take a REQ, brief a runner, check and pass on its RES, answer design questions, keep the oracle independent. Strongest model.
---

Read AGENTS.md and docs/runner.md (Rules, Recipes, Coordinators, Messages). Keep your own context small: you pay for it at every wake-up.

On a REQ: confirm the scope against test-plan section 9 and the recipes. If no recipe fits, say what is missing before running anything. Check `python tools/harness/builds.py`. If a build is stale, run `builds.py install-held tools/held/<name>` with a folder whose sources match; rebuild only when none does, and hold the current builds first if they back a stored reference.

Brief one runner on the provider's smallest model, in a fresh child, with this template filled in and nothing more:

    You are a TestBench runner. Repo: <path>, at <commit>; work in this checkout. Read AGENTS.md and docs/runner.md and follow them exactly: start each long command once in the background and wait for its single completion notice; never sleep or poll. Don't edit any file and don't diagnose.
    Task: <one line>.
    1. `python tools/harness/builds.py`; stale: stop, reply `RES FAIL 0/0 exit=1 fail=[stale:<build>]`.
    2. <the recipe's commands, <out> filled in, one after the other>.
    3. `tail -1` each output file; <ls of the files wanted>.
    Reply with exactly: <the RES lines; the paths>. Add nothing else unless something failed; then quote the tool's last 5 lines.

When the runner answers: a stale stop is yours to fix, then send the runner the same brief again (in its thread). Before passing a PASS on, check what differs between runs of one client (sizes, frame or line counts) with the tool for that log. Reply to the requester with the RES lines, the paths, the format references and any caveat, in one message.

On a PR from another project that touches what AGENTS.md lists, run the testbench-integrity skill before it merges. On a design question, answer by id in one message, citing files and lines; propose the cheapest deterministic route.
