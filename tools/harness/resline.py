"""The one line a runner reports (docs/runner.md, Messages): the last line of detrun.py and baseline.py verify --exact.

    RES PASS|FAIL <same>/<total> exit=<rc> fail=[<item>,...] run=<folder> [note ...]
    RES NOT COMPARED 0/0 exit=2 fail=[nothing-compared] run=<folder> [note ...]

PASS is exit code 0 with something compared, nothing else: nothing compared is never a pass (contract C-DCL-4).
NOT COMPARED is what a tool says when it had nothing to compare and nothing failed (detrun over one run). (EXPERIMENT for a --front run, the exit code the same.) The line restates the tool's verdict and never decides one. 'same' counts every
SAME the tool counts (plain, by declared deviations, with the audio values NOTHING COMPARED); notes carry what the
tool reports beside the verdict (health, skipped scenarios, DLLS DIFFER) so a runner need not read further.
"""


NOTHING_COMPARED = 'nothing-compared'     # the fail item of a run with nothing to compare (exit 2)


def res_line(rc, same, total, fails, run, notes=(), experiment=False):
    """experiment: a run with antprox in front (e2e --front, RS56): never a gate result, so the token is EXPERIMENT
    whatever the exit code (the counts and the exit code are the tool's, unchanged)."""
    word = ('EXPERIMENT' if experiment else 'NOT COMPARED' if rc == 2 and not total and fails == [NOTHING_COMPARED]
            else 'PASS' if rc == 0 and total else 'FAIL')
    tail = ''.join(f' {n}' for n in notes if n)
    return f'RES {word} {same}/{total} exit={rc} fail=[{",".join(fails)}] run={run}{tail}'
