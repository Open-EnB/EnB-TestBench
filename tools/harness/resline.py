"""The one line a runner reports (docs/runner.md, Messages): the last line of detrun.py and baseline.py verify --exact.

    RES PASS|FAIL <same>/<total> exit=<rc> fail=[<item>,...] run=<folder> [note ...]

PASS is exit code 0, nothing else (EXPERIMENT for a --front run, the exit code the same): the line restates the tool's verdict and never decides one. 'same' counts every
SAME the tool counts (plain, by declared deviations, with the audio values NOTHING COMPARED); notes carry what the
tool reports beside the verdict (health, skipped scenarios, DLLS DIFFER) so a runner need not read further.
"""


def res_line(rc, same, total, fails, run, notes=(), experiment=False):
    """experiment: a run with antprox in front (e2e --front, RS56): never a gate result, so the token is EXPERIMENT
    whatever the exit code (the counts and the exit code are the tool's, unchanged)."""
    word = 'EXPERIMENT' if experiment else 'PASS' if rc == 0 else 'FAIL'
    tail = ''.join(f' {n}' for n in notes if n)
    return f'RES {word} {same}/{total} exit={rc} fail=[{",".join(fails)}] run={run}{tail}'
