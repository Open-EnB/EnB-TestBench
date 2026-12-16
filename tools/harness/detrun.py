"""Run a deterministic battery of e2e scenarios on retail and ours under the clock, barrier and audio layers.

    python tools/harness/detrun.py SCENARIO [SCENARIO ...] --retail N --ours M [--testserver SCN] [--out DIR]
                                   [--exe PATH] [--instance NAME] [--e2e-arg ARG ...] [-- E2E_ARGS...]

Each run runs one client at a time under C:/EnBDevelopment/EnB/.work/coord/clientlock.py (one hold per run) with:
    D3D8SHOT_CLOCK=virtual
    D3D8SHOT_BARRIER_LOADER / D3D8SHOT_BARRIER_EXIT (derived per exe via detcensus.py barrier, cached by exe hash)
    D3D8SHOT_DRAWLOG=1
    e2e.py --audio (mss32log)

After all runs finish, compares retail run pairs (retail-i vs retail-j) and each ours run against the first retail
run (ours-k vs retail-1) with `baseline.py compare-runs`, and prints a per-scenario table of SAME / DIFF with the
first differences.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import machine  # noqa: E402

E2E = os.path.join(HERE, 'e2e.py')
BASELINE = os.path.join(HERE, 'baseline.py')
DETCENSUS = os.path.join(HERE, 'detcensus.py')
DEFAULT_OUT_BASE = os.path.join(REPO, '.work', 'detrun')
DEFAULT_CACHE = os.path.join(REPO, '.work', 'detrun-barrier-cache.json')
COORD_LOCK = r'C:\EnBDevelopment\EnB\.work\coord\clientlock.py'


def default_clientlock():
    cand = machine.enb('.work', 'coord', 'clientlock.py')
    return cand if os.path.isfile(cand) else COORD_LOCK


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def resolve_target(kind, exe=None):
    """Return (exe_path, map_path_or_none) for 'retail' or 'ours'."""
    if kind == 'retail':
        return os.path.abspath(os.path.join(machine.get('retail_install'), 'release', 'client.exe')), None
    exe_path = os.path.abspath(exe) if exe else machine.enb('build', 'programs', 'client-exact', 'client-exact.exe')
    cand_map = os.path.splitext(exe_path)[0] + '.map'
    return exe_path, (cand_map if os.path.isfile(cand_map) else None)


def parse_barrier_output(text):
    """Parse KEY=VALUE lines from `detcensus.py barrier` output."""
    env = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        env[k.strip()] = v.strip()
    return env


def load_barrier_cache(cache_path):
    if not cache_path or not os.path.isfile(cache_path):
        return {}
    try:
        with open(cache_path, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_barrier_cache(cache_path, data):
    if not cache_path:
        return
    os.makedirs(os.path.dirname(os.path.abspath(cache_path)), exist_ok=True)
    tmp = cache_path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.replace(tmp, cache_path)


def get_barrier_env(exe_path, map_path=None, cache_path=DEFAULT_CACHE, runner=None):
    """Derive D3D8SHOT_BARRIER_* for exe_path using `detcensus.py barrier`, cached by exe (and map) SHA-256."""
    if not os.path.isfile(exe_path):
        raise SystemExit(f'detrun: exe not found: {exe_path}')
    exe_hash = sha256_file(exe_path)
    map_hash = sha256_file(map_path) if map_path and os.path.isfile(map_path) else ''
    cache_key = f'{exe_hash}:{map_hash}' if map_hash else exe_hash
    cache = load_barrier_cache(cache_path)
    entry = cache.get(cache_key)
    if isinstance(entry, dict):
        env = entry.get('env', {})
        if env.get('D3D8SHOT_BARRIER_LOADER') and env.get('D3D8SHOT_BARRIER_EXIT'):
            return dict(env), True

    cmd = [sys.executable, DETCENSUS, 'barrier', '--exe', exe_path]
    if map_path:
        cmd.extend(['--map', map_path])
    run_fn = runner or subprocess.run
    r = run_fn(cmd, capture_output=True, text=True, cwd=REPO)
    env = parse_barrier_output(r.stdout or '')
    if r.returncode != 0 or not env.get('D3D8SHOT_BARRIER_LOADER') or not env.get('D3D8SHOT_BARRIER_EXIT'):
        detail = (r.stdout or '') + (r.stderr or '')
        raise RuntimeError(f'detcensus.py barrier failed for {exe_path} (exit {r.returncode}): {detail.strip()}')
    cache[cache_key] = {'exe': exe_path, 'map': map_path, 'env': env}
    save_barrier_cache(cache_path, cache)
    return dict(env), False


def build_run_env(base_env, barrier_vars):
    """Build the environment for one deterministic e2e run."""
    env = dict(base_env)
    env['D3D8SHOT_CLOCK'] = 'virtual'
    env['D3D8SHOT_DRAWLOG'] = '1'
    env['ENB_E2E_AUDIO'] = '1'
    env.update(barrier_vars)
    return env


def build_e2e_cmd(scenarios, kind, run_out, instance, exe_path=None, testserver=None, extra_args=()):
    """Build the e2e.py command list for one run."""
    cmd = [sys.executable, E2E, '--instance', instance, '--audio', '--out', run_out]
    if kind == 'retail':
        cmd.append('--retail')
    elif exe_path:
        cmd.extend(['--exe', exe_path])
    if testserver:
        cmd.extend(['--testserver', testserver])
    cmd.extend(extra_args)
    cmd.append('run')
    cmd.extend(scenarios)
    return cmd


def wrap_with_lock(cmd, lock_id, lock_path, wait_min=60):
    """Wrap cmd with clientlock.py when the lock script exists."""
    if lock_path and os.path.isfile(lock_path):
        return [sys.executable, lock_path, lock_id, '--wait', str(wait_min), '--'] + list(cmd)
    return list(cmd)


def comparison_pairs(retail_labels, ours_labels):
    """Return (retail_pairs, ours_pairs) of (label_a, label_b) to compare.
    Retail pairs are all unordered pairs (retail-i, retail-j); ours runs compare against retail-1
    (or against each other if retail_count == 0)."""
    retail_pairs = [(retail_labels[i], retail_labels[j])
                    for i in range(len(retail_labels))
                    for j in range(i + 1, len(retail_labels))]
    if retail_labels:
        ours_pairs = [(o, retail_labels[0]) for o in ours_labels]
    else:
        ours_pairs = [(ours_labels[i], ours_labels[j])
                      for i in range(len(ours_labels))
                      for j in range(i + 1, len(ours_labels))]
    return retail_pairs, ours_pairs


_COMPARE_LINE_RE = re.compile(r'^(\S+): (SAME|DIFF)(?: (.*))?$')


def parse_compare_runs(output, scenarios):
    """Parse `baseline.py compare-runs` stdout -> {scenario: (verdict, detail)}."""
    parsed = {}
    errors = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _COMPARE_LINE_RE.match(line)
        if m:
            name, verdict, detail = m.groups()
            parsed[name] = (verdict, (detail or '').strip())
        elif line.startswith('baseline:') and 'left out' not in line:
            errors.append(line)
    err_detail = '; '.join(errors) if errors else 'missing from compare-runs output'
    return {sc: parsed.get(sc, ('DIFF', err_detail)) for sc in scenarios}


def compare_pair(dir_a, dir_b, scenarios, runner=None):
    """Run `baseline.py compare-runs A B` and return {scenario: (verdict, detail)}."""
    cmd = [sys.executable, BASELINE, 'compare-runs', dir_a, dir_b]
    run_fn = runner or subprocess.run
    r = run_fn(cmd, capture_output=True, text=True, cwd=REPO)
    text = (r.stdout or '') + (('\n' + r.stderr) if r.stderr else '')
    res = parse_compare_runs(text, scenarios)
    if r.returncode not in (0, 1):
        for sc in scenarios:
            if res[sc][0] == 'SAME':
                continue
            if res[sc][1] == 'missing from compare-runs output':
                res[sc] = ('DIFF', f'compare-runs exit {r.returncode}: {text.strip()}')
    return res


def build_table_rows(scenarios, retail_labels, ours_labels, pair_results):
    """Build ordered table rows [(scenario, pair_label, verdict, detail)] from per-pair compare results."""
    retail_pairs, ours_pairs = comparison_pairs(retail_labels, ours_labels)
    rows = []
    for sc in scenarios:
        for a, b in retail_pairs + ours_pairs:
            verdict, detail = pair_results[(a, b)].get(sc, ('DIFF', 'not compared'))
            rows.append((sc, f'{a} vs {b}', verdict, detail))
    return rows


def format_table(scenarios, retail_labels, ours_labels, pair_results):
    """Format the comparison table and summary line."""
    rows = build_table_rows(scenarios, retail_labels, ours_labels, pair_results)
    if not rows:
        return 'detrun: 0 comparisons (need at least 2 runs to compare)'
    headers = ('Scenario', 'Pair', 'Verdict', 'Detail')
    w0 = max(len(headers[0]), max(len(r[0]) for r in rows))
    w1 = max(len(headers[1]), max(len(r[1]) for r in rows))
    w2 = max(len(headers[2]), max(len(r[2]) for r in rows))
    lines = [
        f'{headers[0]:<{w0}}  {headers[1]:<{w1}}  {headers[2]:<{w2}}  {headers[3]}',
        f'{"-" * w0}  {"-" * w1}  {"-" * w2}  {"-" * 40}',
    ]
    for sc, pair, verdict, detail in rows:
        lines.append(f'{sc:<{w0}}  {pair:<{w1}}  {verdict:<{w2}}  {detail}')

    retail_pairs, ours_pairs = comparison_pairs(retail_labels, ours_labels)
    total = len(rows)
    same = sum(1 for r in rows if r[2] == 'SAME')
    r_rows = [r for r in rows if any(r[1] == f'{a} vs {b}' for a, b in retail_pairs)]
    o_rows = [r for r in rows if any(r[1] == f'{a} vs {b}' for a, b in ours_pairs)]
    parts = []
    if r_rows:
        parts.append(f'retail pairs: {sum(r[2] == "SAME" for r in r_rows)}/{len(r_rows)} SAME')
    if o_rows:
        label = 'ours vs retail-1' if retail_labels else 'ours pairs'
        parts.append(f'{label}: {sum(r[2] == "SAME" for r in o_rows)}/{len(o_rows)} SAME')
    lines.append(f'detrun: {same} of {total} comparisons SAME' + (f' ({"; ".join(parts)})' if parts else ''))
    return '\n'.join(lines)


def _unique_out_dir(base=DEFAULT_OUT_BASE):
    stamp = time.strftime('%Y%m%d-%H%M%S')
    cand = os.path.join(base, stamp)
    n = 1
    while os.path.exists(cand):
        n += 1
        cand = os.path.join(base, f'{stamp}-{n}')
    return cand


def _run_one(cmd, env, log_path):
    """Run one client invocation, teeing output to stdout and log_path."""
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    t0 = time.time()
    proc = subprocess.Popen(cmd, cwd=REPO, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', errors='replace')
    with open(log_path, 'w', encoding='utf-8', newline='\n') as logf:
        for line in proc.stdout:
            logf.write(line)
            logf.flush()
            sys.stdout.write('  ' + line)
            sys.stdout.flush()
    rc = proc.wait()
    return rc, time.time() - t0


def parse_args(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    if '--' in raw:
        idx = raw.index('--')
        raw, passthrough = raw[:idx], raw[idx + 1:]
    else:
        passthrough = []

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scenarios', nargs='+', metavar='SCENARIO', help='e2e scenario name(s)')
    ap.add_argument('--retail', type=int, default=None, help='number of retail runs (default 2 if neither flag given)')
    ap.add_argument('--ours', type=int, default=None, help='number of ours runs (default 1 if neither flag given)')
    ap.add_argument('--testserver', metavar='SCN', help='passed through to e2e.py --testserver')
    ap.add_argument('--out', metavar='DIR', help='root folder for this batch (default .work/detrun/<timestamp>)')
    ap.add_argument('--exe', metavar='PATH', help='ours client exe (default enb_root client-exact.exe)')
    ap.add_argument('--instance', default='detrun', help='clientrun.py instance name (default detrun)')
    ap.add_argument('--wait', type=int, default=60, metavar='MIN', help='clientlock.py wait limit in minutes (default 60)')
    ap.add_argument('--e2e-arg', action='append', default=[], metavar='ARG',
                    help='extra switch passed through to e2e.py (repeatable; or place switches after `--`)')
    args = ap.parse_args(raw)
    if args.retail is None and args.ours is None:
        args.retail, args.ours = 2, 1
    else:
        args.retail = 0 if args.retail is None else args.retail
        args.ours = 0 if args.ours is None else args.ours
    if args.retail < 0 or args.ours < 0 or (args.retail == 0 and args.ours == 0):
        ap.error('--retail and --ours must be non-negative with at least one > 0')
    args.extra_e2e = list(args.e2e_arg) + passthrough
    return args


def main(argv=None):
    args = parse_args(argv)
    out_dir = os.path.abspath(args.out) if args.out else _unique_out_dir()
    os.makedirs(out_dir, exist_ok=True)
    lock_path = default_clientlock()

    runs = []
    for i in range(1, args.retail + 1):
        runs.append((f'retail-{i}', 'retail'))
    for i in range(1, args.ours + 1):
        runs.append((f'ours-{i}', 'ours'))

    barriers = {}
    for kind in ({k for _, k in runs}):
        exe_path, map_path = resolve_target(kind, exe=args.exe)
        b_env, cached = get_barrier_env(exe_path, map_path)
        barriers[kind] = (exe_path, b_env, cached)
        print(f'detrun: {kind} exe={exe_path}'
              + (f' map={map_path}' if map_path else '')
              + f' barrier={"cached" if cached else "derived"} {b_env}', flush=True)

    print(f'detrun: out={out_dir}, scenarios={args.scenarios}, retail={args.retail}, ours={args.ours}'
          + (f', testserver={args.testserver}' if args.testserver else '')
          + (f', extra_e2e={args.extra_e2e}' if args.extra_e2e else ''), flush=True)

    run_dirs = {}
    run_rcs = {}
    for idx, (label, kind) in enumerate(runs, 1):
        exe_path, b_env, _ = barriers[kind]
        run_out = os.path.join(out_dir, label)
        os.makedirs(run_out, exist_ok=True)
        run_dirs[label] = run_out
        env = build_run_env(os.environ, b_env)
        e2e_cmd = build_e2e_cmd(
            args.scenarios, kind, run_out, args.instance,
            exe_path=exe_path if kind == 'ours' else None,
            testserver=args.testserver, extra_args=args.extra_e2e,
        )
        cmd = wrap_with_lock(e2e_cmd, f'detrun-{label}', lock_path, wait_min=args.wait)
        print(f'detrun: [{idx}/{len(runs)}] {label}: starting (lock={"yes" if os.path.isfile(lock_path) else "no"})',
              flush=True)
        rc, secs = _run_one(cmd, env, os.path.join(out_dir, f'{label}.out'))
        run_rcs[label] = rc
        print(f'detrun: [{idx}/{len(runs)}] {label}: finished exit={rc} in {secs:.1f}s', flush=True)

    retail_labels = [label for label, kind in runs if kind == 'retail']
    ours_labels = [label for label, kind in runs if kind == 'ours']
    retail_pairs, ours_pairs = comparison_pairs(retail_labels, ours_labels)
    pair_results = {}
    for a, b in retail_pairs + ours_pairs:
        pair_results[(a, b)] = compare_pair(run_dirs[a], run_dirs[b], args.scenarios)

    print()
    print(format_table(args.scenarios, retail_labels, ours_labels, pair_results), flush=True)

    rows = build_table_rows(args.scenarios, retail_labels, ours_labels, pair_results)
    any_diff = any(r[2] != 'SAME' for r in rows)
    any_bad_rc = any(rc != 0 for rc in run_rcs.values())
    return 1 if (any_diff or any_bad_rc) else 0


if __name__ == '__main__':
    sys.exit(main())
