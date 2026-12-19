---
name: testbench-run
description: Run a TestBench gate, scenario set, capture or the unit tests for a build or PR, and report one RES line. For runners on the smallest model.
---

Follow docs/runner.md; it is the one home of the commands and the message formats. Read only it and the brief.

Check the build's SHA-256 and `python tools/harness/builds.py` first. Start each long command once, in the background, its output in a file under the run folder, and wait for the single completion notice. Never poll with sleep and tail. Read only the tool's summary: detrun's per-scenario table and the last line of each `baseline.py verify --exact`. Never open screenshots, logs or dumps.

Don't edit code, tests, deviations or the store. Don't diagnose. Retry a run that failed its health check once, never more. Reply with one RES line as in docs/runner.md, adding prose only for a FAIL, quoted from the tool.
