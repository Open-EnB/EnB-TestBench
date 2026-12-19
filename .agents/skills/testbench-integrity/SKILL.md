---
name: testbench-integrity
description: Review a PR, ours or another project's, for anything that weakens the oracle - tests, tolerances, deviations, skips, scenario assertions, the contract, the gates or reference data. Strongest model.
---

The question is whether a pass still means what the test plan says it means. Read the diff by path, not the PR's description of it.

Flag: a deleted, skipped or loosened assertion or unit test; a new or widened entry in tools/harness/deviations.json; a tolerance, threshold or NOT COMPARED layer added; a scenario's steps or expected events changed so it no longer reaches what it tested; a gate in docs/test-plan.md section 9 or an obligation in docs/client-contract.md narrowed; a reference or baseline replaced outside test-plan section 7.2; a harness default changed so a check no longer runs.

Each change of that kind needs its stated reason, an owner approval where section 7.2 or G0 asks for one, and evidence that the check it replaces is as strong. Check the evidence against the tools' output, not the summary in the PR.

Reply with one FLAG line per finding (docs/runner.md), or `RES PASS integrity <PR#>` when nothing weakens. Don't approve your own project's change to a test you need to pass.
