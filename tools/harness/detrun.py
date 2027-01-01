"""Run a deterministic battery of e2e scenarios on retail and ours under the clock, barrier and audio layers.

    python tools/harness/detrun.py SCENARIO [SCENARIO ...] --retail N --ours M [--testserver SCN] [--out DIR]
                                   [--exe PATH] [--instance NAME] [--tag TEXT] [--parallel N] [--no-lock]
                                   [--e2e-arg ARG ...] [-- E2E_ARGS...]

Without --testserver (and no `--live` among the e2e switches) every run gets the test server scenario the
scenarios have on the det method (baseline.det_server: `replay`, the recorded playback, for the default set; the ts_*
ones their own; a live scenario's recorded conversation live/NAME): antprox 1.3.0 has no replay server of its own
(RS55). Scenarios that need different servers are refused. --front antprox[:EXE] --experiment (both: --front alone is
refused, and so is e2e's own --front among the passed-through switches) puts antprox in front of the test server in every
run (e2e --front, RS56): an experiment, never a gate: the batch's RES line says EXPERIMENT in place of PASS or FAIL.

Each run is one e2e.py session under the client lock (tools/harness/clientlock.py, the host-wide lock of
C:/EnBDevelopment/EnB/.work/coord): serially (--parallel 1, the default) each run holds it alone; with --parallel N
up to N runs go at once, each in one of the lock's slots, an instance of its own (NAME-LABEL) and a test server of its
own (each server takes a loopback address of its own), so other builders' slot runs may share the machine while an
exclusive run waits for all of them. --no-lock: the caller holds the lock already (clientlock.py ID -- detrun.py ...).
The batch's folder holds builds.json: the SHA-256 and sources of the d3d8 proxy, mss32log and the test server
(builds.py). A stale or missing build stops the batch (--allow-stale: run on it, and say so). --reference REF (a stored
reference, the store's client folder): the batch is compared against it, so a build whose sources are stale is accepted
when its sha256 is one REF recorded (`reference-exact`, in builds.json too); every build checked must be, key for key, the builds of ONE run of REF.
Every run has:
    D3D8SHOT_CLOCK=virtual
    D3D8SHOT_BARRIER_LOADER, _EXIT, D3D8SHOT_CLOCK_NOADVANCE, _REBASE (the exe's own: detswitches.py, cached by hash;
                                                                      one already set in the environment wins)
    D3D8SHOT_DRAWLOG=1
    e2e.py --audio (mss32log)
--movie (off by default) also loads the movie proxy (e2e.py --movie, movielog.py): movie.jsonl in each run folder,
compared by `movielog.py compare`, not by this tool's table.

After all runs finish, compares retail run pairs (retail-i vs retail-j) and each ours run against the first retail
run (ours-k vs retail-1) with `baseline.py compare-runs`, and prints a per-scenario table of SAME / DIFF with the
first differences. 'SAME (N declared deviation(s))' (deviations.py) is counted apart from SAME and is no DIFF.

The last line is the RES line (resline.py) and the exit code: 0 everything compared SAME and every run exited 0; 1 a
DIFF, a run that exited non-zero or one that made a real-time Miles call (miles-realtime:LABEL); 2 nothing compared (one run in the batch: `RES NOT COMPARED 0/0`, never a pass;
its folder can still be verified against a stored reference), and also a stale build, refused before any run.
"""
import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import builds as buildinfo  # noqa: E402
import detswitches  # noqa: E402
import machine  # noqa: E402

E2E = os.path.join(HERE, 'e2e.py')
BASELINE = os.path.join(HERE, 'baseline.py')
DEFAULT_OUT_BASE = os.path.join(REPO, '.work', 'detrun')
COORD_LOCK = r'C:\EnBDevelopment\EnB\.work\coord\clientlock.py'
LOCK = os.path.join(HERE, 'clientlock.py')      # the slot-aware lock; the same lock directory as COORD_LOCK's


def default_clientlock():
    if os.path.isfile(LOCK):
        return LOCK
    cand = machine.enb('.work', 'coord', 'clientlock.py')
    return cand if os.path.isfile(cand) else COORD_LOCK


def resolve_target(kind, exe=None):
    """Return (exe_path, map_path_or_none) for 'retail' or 'ours'."""
    if kind == 'retail':
        return os.path.abspath(os.path.join(machine.get('retail_install'), 'release', 'client.exe')), None
    exe_path = os.path.abspath(exe) if exe else machine.enb('build', 'programs', 'client-exact', 'client-exact.exe')
    cand_map = os.path.splitext(exe_path)[0] + '.map'
    return exe_path, (cand_map if os.path.isfile(cand_map) else None)


def get_barrier_env(exe_path, map_path=None, cache_path=None, runner=None):
    """The per-exe switches (detswitches.derive) and whether they came from the cache; a battery needs at least the
    barriers, so a run without them is not started."""
    if not os.path.isfile(exe_path):
        raise SystemExit(f'detrun: exe not found: {exe_path}')
    env, cached = detswitches.derive(exe_path, map_path, cache_path or detswitches.CACHE, runner)
    if not env.get('D3D8SHOT_BARRIER_LOADER') or not env.get('D3D8SHOT_BARRIER_EXIT'):
        raise RuntimeError(f'detcensus.py barrier failed for {exe_path}: no barrier addresses in {env}')
    return env, cached


def build_run_env(base_env):
    """The environment of one deterministic e2e run. The exe's own switches are not set here: clientrun.Inst.use_proxy
    adds them in the e2e child (detswitches.py), and one set by hand in base_env passes through and wins."""
    env = dict(base_env)
    env['D3D8SHOT_CLOCK'] = 'virtual'
    env['D3D8SHOT_DRAWLOG'] = '1'
    env['ENB_E2E_AUDIO'] = '1'
    return env


def build_e2e_cmd(scenarios, kind, run_out, instance, exe_path=None, testserver=None, extra_args=(), front=None,
                  binding='shim', draw_proxy=False):
    """Build the e2e.py command list for one run. front: e2e's --front value (detrun's --front with --experiment).
    binding: 'shim' (default) or 'native' (forwarded to e2e.py for --ours runs only; retail runs are always 'shim')."""
    cmd = [sys.executable, E2E, '--instance', instance, '--det', '--audio', '--out', run_out]
    if kind == 'retail':
        cmd.append('--retail')
    else:
        if exe_path:
            cmd.extend(['--exe', exe_path])
        if binding == 'native':
            cmd.extend(['--binding', 'native'])
            if draw_proxy:
                cmd.append('--draw-proxy')
    if testserver:
        cmd.extend(['--testserver', testserver])
    if front:
        cmd.extend(['--front', front])
    cmd.extend(extra_args)
    cmd.append('run')
    cmd.extend(scenarios)
    return cmd


def wrap_with_lock(cmd, lock_id, lock_path, wait_min=60, slot=False):
    """Wrap cmd with clientlock.py when the lock script exists; slot: one of its slots, not the whole lock."""
    if lock_path and os.path.isfile(lock_path):
        return ([sys.executable, lock_path, lock_id] + (['--slot'] if slot else []) + ['--wait', str(wait_min), '--']
                + list(cmd))
    return list(cmd)


def default_instance(out_dir):
    """A batch's own instance name: dr-<4 hex of its out folder>. A fixed default ('detrun') let two batches started
    at once share instances, and clientrun's kill of an instance's leftover clients then killed the other batch's."""
    import hashlib
    return 'dr-' + hashlib.sha1(os.path.normcase(os.path.abspath(out_dir)).encode()).hexdigest()[:4]


def run_instance(instance, label, parallel):
    """The e2e instance of one run: the shared NAME serially (one client at a time), NAME-LABEL in parallel."""
    return instance if parallel <= 1 else f'{instance}-{label}'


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


# SAME, SAME (N declared deviation(s)), SAME (audio values NOTHING COMPARED), SAME (<layers> NOT DECLARED)
# or any ordered combination (baseline.same_word)
_LAYER = r'(?:network|pixels|draw|audio|state)'
_NOT_DECL_QUAL = rf'{_LAYER}(?:, {_LAYER})* NOT DECLARED'
_DECL_QUAL = r'\d+ declared deviation\(s\)'
_VAL_QUAL = r'audio values NOTHING COMPARED'
_SAME_QUAL = (
    rf'(?:{_DECL_QUAL}(?:, {_VAL_QUAL})?(?:, {_NOT_DECL_QUAL})?'
    rf'|{_VAL_QUAL}(?:, {_NOT_DECL_QUAL})?'
    rf'|{_NOT_DECL_QUAL})'
)
_COMPARE_LINE_RE = re.compile(rf'^(\S+): (SAME \({_SAME_QUAL}\)|SAME(?! \()|DIFF)(?: (.*))?$')


def is_same(verdict):
    """SAME, plain, by declared deviations, with audio values NOTHING COMPARED, or with undeclared layers."""
    return verdict == 'SAME' or verdict.startswith('SAME (')


def is_declared(verdict):
    return verdict.startswith('SAME (') and 'declared deviation' in verdict


def is_values_nothing(verdict):
    return verdict.startswith('SAME (') and 'NOTHING COMPARED' in verdict


def is_not_declared(verdict):
    return verdict.startswith('SAME (') and 'NOT DECLARED' in verdict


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
            if is_same(res[sc][0]):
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


def listed_rows(rows):
    """How many comparisons passed or were named by the calculated list (groundb30.py)."""
    import baseline
    return sum(baseline.LISTED in r[3] for r in rows)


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
    declared = sum(1 for r in rows if is_declared(r[2]))
    nothing = sum(1 for r in rows if is_values_nothing(r[2]) and not is_declared(r[2]))
    not_declared = sum(1 for r in rows if is_not_declared(r[2]) and not is_declared(r[2])
                       and not is_values_nothing(r[2]))
    nothing_all = sum(1 for r in rows if is_values_nothing(r[2]))

    def count(some):
        by = sum(is_declared(r[2]) for r in some)
        none = sum(is_values_nothing(r[2]) for r in some)
        nd = sum(is_not_declared(r[2]) and not is_declared(r[2]) and not is_values_nothing(r[2]) for r in some)
        return (f'{sum(r[2] == "SAME" for r in some)}/{len(some)} SAME' + (f', {by} declared' if by else '')
                + (f', {none} audio values NOTHING COMPARED' if none else '')
                + (f', {nd} NOT DECLARED' if nd else ''))
    r_rows = [r for r in rows if any(r[1] == f'{a} vs {b}' for a, b in retail_pairs)]
    o_rows = [r for r in rows if any(r[1] == f'{a} vs {b}' for a, b in ours_pairs)]
    parts = []
    if r_rows:
        parts.append(f'retail pairs: {count(r_rows)}')
    if o_rows:
        label = 'ours vs retail-1' if retail_labels else 'ours pairs'
        parts.append(f'{label}: {count(o_rows)}')
    lines.append(f'detrun: {same} of {total} comparisons SAME'
                 + (f', {declared} more SAME only by declared deviations' if declared else '')
                 + (f', {nothing} more SAME with the audio values NOTHING COMPARED' if nothing else '')
                 + (f', {not_declared} more SAME with undeclared layers (NOT DECLARED)' if not_declared else '')
                 + (f'; the audio values NOTHING COMPARED in {nothing_all} SAME comparison(s) in all, '
                    f'{nothing_all - nothing} of them among the declared ones' if nothing_all > nothing else '')
                 + (f'; {listed} by the calculated list (B-30)' if (listed := listed_rows(rows)) else '')
                 + (f' ({"; ".join(parts)})' if parts else ''))
    return '\n'.join(lines)


_GATE_SOCKET = re.compile(r'gate: socket \d+ \((UDP|TCP), port (\d+)\) talks to the server')


def gate_unwatched(session):
    """The client's UDP ports the server counted bytes for (detnet_gate.txt's uPORT) that the client's gate never listed
    as UDP sockets of the server's (detnet.log), sorted. The gate passes over a port it does not know, so it did not wait
    for that socket's datagrams: a UDP socket that was connected instead of used with sendto, which the gate takes for a
    TCP one. Also a port it listed as both, unless the server counted it as a TCP port too. Empty without either file."""
    try:
        with open(os.path.join(session, 'detnet.log'), encoding='utf-8', errors='replace') as f:
            named = set(_GATE_SOCKET.findall(f.read()))
        with open(os.path.join(session, 'detnet_gate.txt'), encoding='utf-8', errors='replace') as f:
            counted = {n for line in f for n in re.findall(r'[=,]([tu]\d+):', line)}
    except OSError:
        return []
    udp = {n[1:] for n in counted if n[0] == 'u'}
    return sorted((p for p in udp if ('UDP', p) not in named or (('TCP', p) in named and f't{p}' not in counted)),
                  key=int)


def run_health(run_dir):
    """What could let real time into a deterministic run, summed over a run's sessions: the loader barrier's and
    the worker waits' timeouts (detclock.json), the network gate's bytes counted lost on the client's side
    (detnet.log, after 2 s) and the server's (testserver.log 'gate' events, after 1 s), e2e's steps scheduled for a
    frame the client had passed (e2e.log 'LATE: frame'; d3d8shot.log 'schedule: LATE': the client read an input or a shot
    after its frame; one step can count in both logs: only 0 has a meaning), the proxy's holds that ran out (d3d8shot.log 'schedule:
    hold after frame N given up': the client went on without the harness) and the devices lost (d3d8shot.log 'CALL
    failed ... (device lost', CALL being Present or, from a native client, any call that met the loss: the host took the D3D device at a real moment, all clients on the machine at once, and
    the client reset it at that frame: #36), and the real-time Miles exports the client called (mss32log.c's guard,
    miles_realtime.log, contract C-AUD-6; e2e also fails such a run), and the UDP ports the client's gate did not watch
    (gate_unwatched). A run under contention (detrun --parallel) that reaches
    one of these is no longer on the virtual clock alone; each is 0 in a sound run.
    {'sessions', 'barrier_timeouts', 'worker_timeouts', 'gate_lost_client', 'gate_lost_server', 'late_steps',
     'hold_timeouts', 'device_lost', 'miles_realtime', 'gate_unwatched'}"""
    import json
    h = dict.fromkeys(('sessions', 'barrier_timeouts', 'worker_timeouts', 'gate_lost_client', 'gate_lost_server',
                       'late_steps', 'hold_timeouts', 'device_lost', 'miles_realtime', 'gate_unwatched'), 0)
    if not os.path.isdir(run_dir):
        return h
    for name in sorted(os.listdir(run_dir)):
        d = os.path.join(run_dir, name)
        if not os.path.isdir(d):
            continue
        h['sessions'] += 1
        h['gate_unwatched'] += len(gate_unwatched(d))
        try:
            with open(os.path.join(d, 'detclock.json'), encoding='utf-8', errors='replace') as f:
                b = json.load(f).get('barrier') or {}
            h['barrier_timeouts'] += int(b.get('timeouts', 0))
            h['worker_timeouts'] += int(b.get('worker_timeouts', 0))
        except (OSError, ValueError):
            pass
        for fn, key, pat in (('detnet.log', 'gate_lost_client', 'counted lost'),
                             ('testserver.log', 'gate_lost_server', 'the rest counted lost'),
                             ('e2e.log', 'late_steps', 'LATE: frame'),
                             ('d3d8shot.log', 'late_steps', 'schedule: LATE '),
                             ('d3d8shot.log', 'hold_timeouts', 'given up after'),
                             ('d3d8shot.log', 'device_lost', '(device lost '),
                             ('miles_realtime.log', 'miles_realtime', ' caller=')):
            try:
                with open(os.path.join(d, fn), encoding='utf-8', errors='replace') as f:
                    h[key] += sum(1 for line in f if pat in line)
            except OSError:
                pass
    return h


def run_background(run_dir):
    """AIL_background's counts over a run's sessions (mss32log.c's miles_background.txt): (calls, Miles' non-zero
    answers, the frames of the first ten of those, the non-zero answers the exe was given), or None when no session has
    the file (not measured). The last is None when a session's file has no `given`: a proxy from before EnB-TestBench
    #144, which hands the exe Miles' own answer. A note, never a
    verdict: not part of run_health."""
    calls, nonzero, frames, given, seen = 0, 0, [], 0, False
    for name in sorted(os.listdir(run_dir)) if os.path.isdir(run_dir) else ():
        try:
            with open(os.path.join(run_dir, name, 'miles_background.txt'), encoding='ascii', errors='replace') as f:
                m = re.match(r'calls=(\d+) nonzero=(\d+)(?: given=(\d+))? frames=([-\d,]*)$', f.readline().strip())
        except OSError:
            continue
        if not m:
            continue
        seen = True
        calls, nonzero = calls + int(m[1]), nonzero + int(m[2])
        given = None if given is None or m[3] is None else given + int(m[3])
        frames += [int(x) for x in m[4].split(',') if x]
    return (calls, nonzero, frames[:10], given) if seen else None


def background_line(label, got):
    if got is None:
        return f'detrun: {label}: AIL_background not measured (no miles_background.txt)'
    calls, nonzero, frames, given = got
    return (f'detrun: {label}: AIL_background: {calls} call(s), {nonzero} non-zero'
            + (f' (first at frames {", ".join(map(str, frames))})' if frames else '')
            + ('; the exe was given 0' if given == 0 else '; the exe was given Miles\' own answer (C-AUD-8 not met)'))


def background_note(label, got, expected):
    """The RES line's note on a run's AIL_background, or None: nothing to say. expected: the run loads the proxy under the
    virtual clock, so a missing count is worth saying."""
    if got is None:
        return f'{label}:not-measured' if expected else None
    calls, nonzero, _, given = got
    forwarded = calls and given != 0
    return f'{label}:{nonzero}/{calls}' + (':forwarded' if forwarded else '') if nonzero or forwarded else None


def health_line(label, h):
    bad = {k: v for k, v in h.items() if k != 'sessions' and v}
    return (f'detrun: {label}: {h["sessions"]} session(s), '
            + ('no barrier timeout, no gate byte lost, no late step' if not bad
               else 'REAL TIME LEAKED: ' + ', '.join(f'{k} {v}' for k, v in bad.items())))


def _unique_out_dir(base=DEFAULT_OUT_BASE):
    stamp = time.strftime('%Y%m%d-%H%M%S')
    cand = os.path.join(base, stamp)
    n = 1
    while os.path.exists(cand):
        n += 1
        cand = os.path.join(base, f'{stamp}-{n}')
    return cand


_OUT_LOCK = threading.Lock()
_TAKEN_RE = re.compile(r'^clientlock\.py: (?:lock|slot \d+ of \d+) taken by ')
TAKEN = {}          # log_path -> the time its run's clientlock said it took the lock (its client starts then)


def busy_seconds(spans):
    """The length of the union of [start, end] spans: the time some client of the batch was running, the waits for
    the lock (other builders' runs) left out."""
    total, cur_s, cur_e = 0.0, None, None
    for s_, e_ in sorted(spans):
        if cur_e is None or s_ > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s_, e_
        else:
            cur_e = max(cur_e, e_)
    if cur_e is not None:
        total += cur_e - cur_s
    return total


def _run_one(cmd, env, log_path, prefix='  '):
    """Run one client invocation, teeing output to stdout (each line after prefix) and log_path."""
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    t0 = time.time()
    proc = subprocess.Popen(cmd, cwd=REPO, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', errors='replace')
    with open(log_path, 'w', encoding='utf-8', newline='\n') as logf:
        for line in proc.stdout:
            if _TAKEN_RE.match(line):
                TAKEN[log_path] = time.time()
            logf.write(line)
            logf.flush()
            with _OUT_LOCK:
                sys.stdout.write(prefix + line)
                sys.stdout.flush()
    rc = proc.wait()
    return rc, time.time() - t0


def run_all(jobs, parallel, run_fn):
    """Run jobs [(label, cmd, env, log_path)] with at most parallel at once (in list order); {label: (rc, secs)}."""
    results = {}
    if parallel <= 1:
        for label, cmd, env, log_path in jobs:
            results[label] = run_fn(label, cmd, env, log_path)
        return results
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
        futs = {pool.submit(run_fn, label, cmd, env, log_path): label for label, cmd, env, log_path in jobs}
        for f in concurrent.futures.as_completed(futs):
            results[futs[f]] = f.result()
    return results


def is_audio_observer_arg(arg):
    """Whether e2e.py would read ARG as --audio-observer: the option itself or any abbreviation of it argparse takes
    (--audio-obs, --audio-o, --audio-, with or without =VALUE). --audio is e2e's own exact option: not this."""
    core = arg.split('=', 1)[0]
    return core.startswith('--audio-') and '--audio-observer'.startswith(core)


def parse_args(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    if '--' in raw:
        idx = raw.index('--')
        raw, passthrough = raw[:idx], raw[idx + 1:]
    else:
        passthrough = []

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scenarios', nargs='+', metavar='SCENARIO', help='e2e scenario name(s)')
    ap.add_argument('--det', action='store_true',
                    help='the whole deterministic layer: what every detrun run has (the same flag as e2e.py --det)')
    ap.add_argument('--retail', type=int, default=None, help='number of retail runs (default 2 if neither flag given)')
    ap.add_argument('--ours', type=int, default=None, help='number of ours runs (default 1 if neither flag given)')
    ap.add_argument('--testserver', metavar='SCN',
                    help='passed through to e2e.py --testserver (default `replay`, unless e2e\'s --live is passed)')
    ap.add_argument('--front', metavar='antprox[:EXE]',
                    help='e2e --front for every run (RS56: antprox in front of the test server); only with --experiment')
    ap.add_argument('--experiment', action='store_true',
                    help='say that this batch is an experiment: required by --front; the RES line says EXPERIMENT')
    ap.add_argument('--out', metavar='DIR', help='root folder for this batch (default .work/detrun/<timestamp>)')
    ap.add_argument('--exe', metavar='PATH', help='ours client exe (default enb_root client-exact.exe)')
    ap.add_argument('--instance', default=None,
                    help='clientrun.py instance name (default: dr-XXXX, a hash of this batch\'s --out folder, so two batches'
                         ' started at once never share an instance and kill each other\'s clients)')
    ap.add_argument('--tag', metavar='TEXT',
                    help='e2e.py --tag for every run: the window title\'s build tag ("" for none)')
    ap.add_argument('--wait', type=int, default=60, metavar='MIN', help='clientlock.py wait limit in minutes (default 60)')
    ap.add_argument('--parallel', type=int, default=1, metavar='N',
                    help='at most N runs at once, each in a slot of the client lock and an instance of its own '
                         '(default 1: one after the other, each holding the whole lock)')
    ap.add_argument('--no-lock', action='store_true',
                    help='take no client lock (the caller holds it: clientlock.py ID -- detrun.py ...)')
    ap.add_argument('--allow-stale', action='store_true',
                    help='run although a proxy or the test server is older than its sources')
    ap.add_argument('--reference', metavar='REF',
                    help='the stored reference (the store\'s client folder, e.g. next-transitional-c70ae740) this batch '
                         'is compared against: a build with stale sources is accepted when its sha256 is one REF recorded '
                         '(reported as reference-exact, naming the run)')
    ap.add_argument('--read-only', action='store_true',
                    help='e2e.py --read-only for every run (readonly.py, T4: the instance and its data copy denied to '
                         'writers; a client that honours the user roots, --testserver)')
    ap.add_argument('--movie', action='store_true',
                    help='e2e.py --movie for every run: the binkw32log proxy, movie.jsonl in the run folder (C16)')
    ap.add_argument('--binding', choices=('shim', 'native'), default='shim',
                    help='harness-client binding for --ours runs: shim (default) or native (-HARNESS, no proxies; '
                         'retail runs always use shim)')
    ap.add_argument('--draw-proxy', action='store_true',
                    help='e2e.py --draw-proxy for every run: --binding native and --retail 0 only')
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
    if args.parallel < 1:
        ap.error('--parallel must be at least 1')
    args.extra_e2e = list(args.e2e_arg) + ([] if args.tag is None else ['--tag', args.tag]) + passthrough
    if any(a.startswith('--draw-p') for a in args.extra_e2e):
        ap.error('--draw-proxy is detrun\'s own switch (not passed through to e2e)')
    if args.draw_proxy and (args.binding != 'native' or args.retail):
        ap.error('--draw-proxy needs --binding native and --retail 0 (refused for retail, client-exact and the shim)')
    if any(a == '--front' or a.startswith('--front=') for a in args.extra_e2e):
        ap.error('--front is detrun\'s own switch, with --experiment (not passed through to e2e)')
    if any(is_audio_observer_arg(a) for a in args.extra_e2e):
        ap.error('--audio-observer is an experiment of e2e.py alone (a detrun batch is compared and stored): '
                 'run e2e.py --binding native --audio-observer')
    if args.front and not args.experiment:
        ap.error('--front puts antprox in front of the test server: an experiment, never a gate run; add --experiment')
    if args.experiment and not args.front:
        ap.error('--experiment is for --front')
    if not args.testserver and not any(a == '--live' or a.startswith('--live=') for a in args.extra_e2e):
        # what a run with no server named is, since antprox lost /REPLAY: the det method's server of the scenarios
        import baseline
        try:
            args.testserver = baseline.det_server(args.scenarios)
        except SystemExit as e:
            ap.error(str(e).replace('baseline: ', '', 1) + ' (name --testserver)')
    import e2e          # the fault scenarios: refused here, before any run starts (every run of detrun's is --det)
    live = any(a == '--live' or a.startswith('--live=') for a in args.extra_e2e)
    why = e2e.fault_refusal(argparse.Namespace(command='run', live=live or None, front=args.front, det=True,
                                               testserver=args.testserver, names=args.scenarios))
    if why:
        ap.error(why)
    if args.read_only:
        if args.retail:
            raise SystemExit('detrun: --read-only refused with retail runs (retail writes in place by design, C-PRC-8): '
                             '--retail 0')
        args.extra_e2e.append('--read-only')
    args.movie = args.movie or os.environ.get('ENB_E2E_MOVIE') == '1' or '--movie' in args.extra_e2e
    if args.movie:
        if args.binding == 'native':
            raise SystemExit('detrun: --movie refused with --binding native (no native movie layer yet)')
        if '--movie' not in args.extra_e2e:
            args.extra_e2e.append('--movie')
    if args.binding == 'native':
        if args.ours == 0:
            raise SystemExit('detrun: --binding native refused with --ours 0 (retail runs are shim-only)')
        import clientrun
        import userroots
        exe_path, _ = resolve_target('ours', exe=args.exe)
        if clientrun.runs_as_retail(exe_path) or userroots._is_retail_kind(clientrun.window_tag(exe_path), False):
            raise SystemExit(
                f'detrun: --binding native refused for retail / client-exact ({exe_path} is a shim-only binary)')
    return args


def main(argv=None):
    args = parse_args(argv)
    out_dir = os.path.abspath(args.out) if args.out else _unique_out_dir()
    os.makedirs(out_dir, exist_ok=True)
    lock_path = default_clientlock()

    builds = buildinfo.all_builds(movie=args.movie, draw_log=args.draw_proxy)
    if args.retail == 0 and args.binding == 'native':
        checked_builds = ({'testserver': builds['testserver']}
                          if args.testserver and 'testserver' in builds else {})
        if args.draw_proxy:         # the one proxy a native client may have beside it
            checked_builds['d3d8log'] = builds['d3d8log']
    else:
        checked_builds = builds
    problems, exact, manifest = buildinfo.gate(
        checked_builds, args.reference, buildinfo.reference_manifests(args.reference) if args.reference else None)
    for key, ref in exact.items():
        checked_builds[key]['reference_exact'] = ref
    with open(os.path.join(out_dir, 'builds.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(dict(checked_builds, contract=buildinfo.contract()), f, indent=1)
    for key, ref in exact.items():
        print(f'detrun: {key} {checked_builds[key]["sha256"][:16]} reference-exact ({ref}, run {manifest}); its sources are not the tree\'s', flush=True)
    for why in problems:
        print(f'detrun: STALE BUILD: {why}', flush=True)
    if problems and not args.allow_stale:
        print('detrun: rebuild (run_reference.py build, audiolog.py build, tools/testserver/run.py build'
              + (', run_reference.py build-log' if args.draw_proxy else '') + '), '
              'or --allow-stale')
        return 2

    runs = []
    for i in range(1, args.retail + 1):
        runs.append((f'retail-{i}', 'retail'))
    for i in range(1, args.ours + 1):
        runs.append((f'ours-{i}', 'ours'))

    barriers = {}
    for kind in ({k for _, k in runs}):
        exe_path, map_path = resolve_target(kind, exe=args.exe)
        if kind == 'ours' and args.binding == 'native':
            barriers[kind] = (exe_path, {}, False)
            print(f'detrun: {kind} exe={exe_path} binding=native (no shim barriers)', flush=True)
            continue
        b_env, cached = get_barrier_env(exe_path, map_path)
        barriers[kind] = (exe_path, b_env, cached)
        # the state hook's file too (statehook.py), before any run: parallel runs then all find it cached
        import statehook
        try:
            hook, why = statehook.derive(exe_path)
        except (OSError, ValueError) as e:
            hook, why = None, [str(e)]
        print(f'detrun: {kind} state hook: {hook or "off (" + "; ".join(why[-1:]) + ")"}', flush=True)
        print(f'detrun: {kind} exe={exe_path}'
              + (f' map={map_path}' if map_path else '')
              + f' barrier={"cached" if cached else "derived"} {b_env}', flush=True)

    print(f'detrun: out={out_dir}, scenarios={args.scenarios}, retail={args.retail}, ours={args.ours}'
          + (f', testserver={args.testserver}' if args.testserver else '')
          + (f', EXPERIMENT front={args.front}' if args.front else '')
          + (f', extra_e2e={args.extra_e2e}' if args.extra_e2e else ''), flush=True)

    run_dirs = {}
    jobs = []
    use_lock = not args.no_lock and os.path.isfile(lock_path)
    for label, kind in runs:
        exe_path = barriers[kind][0]
        run_out = os.path.join(out_dir, label)
        os.makedirs(run_out, exist_ok=True)
        run_dirs[label] = run_out
        env = build_run_env(os.environ)
        e2e_cmd = build_e2e_cmd(
            args.scenarios, kind, run_out, run_instance(args.instance or default_instance(out_dir), label, args.parallel),
            exe_path=exe_path if kind == 'ours' else None,
            testserver=args.testserver, extra_args=args.extra_e2e, front=args.front,
            binding=args.binding, draw_proxy=args.draw_proxy,
        )
        cmd = wrap_with_lock(e2e_cmd, f'detrun-{label}', lock_path if use_lock else None, wait_min=args.wait,
                             slot=args.parallel > 1)
        jobs.append((label, cmd, env, os.path.join(out_dir, f'{label}.out')))
    order = {label: i for i, (label, _) in enumerate(runs, 1)}
    lock_desc = ('no (--no-lock)' if args.no_lock else 'no lock script' if not use_lock
                 else 'a slot each' if args.parallel > 1 else 'yes')

    spans = []

    def one(label, cmd, env, log_path):
        idx = order[label]
        print(f'detrun: [{idx}/{len(runs)}] {label}: starting (lock={lock_desc})', flush=True)
        t0 = time.time()
        rc, secs = _run_one(cmd, env, log_path, prefix=f'  [{label}] ' if args.parallel > 1 else '  ')
        start = TAKEN.get(log_path, t0)
        spans.append((start, t0 + secs))
        print(f'detrun: [{idx}/{len(runs)}] {label}: finished exit={rc} in {secs:.1f}s'
              + (f' ({start - t0:.0f}s of it waiting for the lock)' if start - t0 >= 1 else ''), flush=True)
        return rc, secs

    t_all = time.time()
    import hostload
    load = hostload.Sample(2.0, os.path.join(out_dir, 'hostload.csv')).start()
    try:
        results = run_all(jobs, args.parallel, one)
    finally:
        load.stop()
    print(f'detrun: {load.summary_line()}', flush=True)
    for label, _ in runs:
        print(health_line(label, run_health(run_dirs[label])), flush=True)
        print(background_line(label, run_background(run_dirs[label])), flush=True)
    run_rcs = {label: rc for label, (rc, _) in results.items()}
    print(f'detrun: {len(runs)} runs, at most {args.parallel} at once, in {time.time() - t_all:.1f}s wall time, '
          f'{busy_seconds(spans):.1f}s of it with a client of this batch running (the waits for the lock left out; '
          f'the runs\' own times add up to {sum(s for _, s in results.values()):.1f}s)', flush=True)

    retail_labels = [label for label, kind in runs if kind == 'retail']
    ours_labels = [label for label, kind in runs if kind == 'ours']
    retail_pairs, ours_pairs = comparison_pairs(retail_labels, ours_labels)
    pair_results = {}
    for a, b in retail_pairs + ours_pairs:
        pair_results[(a, b)] = compare_pair(run_dirs[a], run_dirs[b], args.scenarios)

    print()
    print(format_table(args.scenarios, retail_labels, ours_labels, pair_results), flush=True)

    rows = build_table_rows(args.scenarios, retail_labels, ours_labels, pair_results)
    health = {label: run_health(run_dirs[label]) for label, _ in runs}
    guarded = [label for label, h in health.items() if h['miles_realtime']]
    # a relay's ports (--front) are in the server's count but not the client's: no fault of the client's
    unwatched = [] if args.front else [label for label, h in health.items() if h['gate_unwatched']]
    rc = batch_rc(rows, run_rcs, guarded, unwatched)
    leaked = [label for label, h in health.items() if any(v for k, v in h.items() if k != 'sessions')]
    # every run has --det --audio, so only a native client's (no proxy) has no count to expect
    background = [background_note(label, run_background(run_dirs[label]), kind == 'retail' or args.binding != 'native')
                  for label, kind in runs]
    print(res_summary(rows, rc, run_rcs, leaked, out_dir, experiment=bool(args.front), guarded=guarded,
                      unwatched=unwatched, background=[note for note in background if note],
                      draw_proxy=(checked_builds.get('d3d8log') or {}).get('sha256'), ramp=ramp_runs(run_dirs)),
          flush=True)
    return rc


def ramp_runs(run_dirs):
    """The labels of the native runs whose client changes the display's gamma ramp (rampcheck.py; RD-06). A note beside
    the verdict: a failure here is printed, never the batch's."""
    try:
        import rampcheck
        recs, label_of = {}, {}
        for label, d in run_dirs.items():
            for session, rec in rampcheck.records(d).items():
                recs[session], label_of[session] = rec, label
        return sorted({label_of[s] for s, (ok, _) in rampcheck.judge_all(recs).items() if ok is False})
    except Exception as e:      # noqa: BLE001
        print(f'detrun: the ramp records not read ({type(e).__name__}: {e})', flush=True)
        return []


def batch_rc(rows, run_rcs, guarded=(), unwatched=()):
    """The batch's exit code: 1 a DIFF, a run that exited non-zero, one in which the Miles guard fired (guarded: its
    labels) or one with a UDP socket the client's gate did not watch (unwatched: its labels), else 2 when there was nothing to compare, else 0."""
    if guarded or unwatched or any(not is_same(r[2]) for r in rows) or any(r != 0 for r in run_rcs.values()):
        return 1
    return 0 if rows else 2


def res_summary(rows, rc, run_rcs, leaked, out_dir, experiment=False, guarded=(), background=(), draw_proxy=None,
                ramp=(), unwatched=()):
    """The batch's RES line (resline.py): the comparisons SAME of all, each DIFF as scenario(a~b), a run that
    exited non-zero as exit:LABEL, and the runs whose health let real time in."""
    import resline
    fails = [f'{sc}({pair.replace(" vs ", "~")})' for sc, pair, verdict, _ in rows if not is_same(verdict)]
    fails += [f'exit:{label}' for label, r in run_rcs.items() if r != 0]
    fails += [f'miles-realtime:{label}' for label in guarded]
    fails += [f'gate-unwatched:{label}' for label in unwatched]
    if not rows and not fails:
        fails = [resline.NOTHING_COMPARED]
    notes = [f'leak={",".join(leaked)}'] if leaked else []
    if background:          # background_note's, for the runs that have one
        notes.append(f'background={",".join(background)}')
    if draw_proxy:          # the log-only d3d8 proxy's sha256 (--draw-proxy)
        notes.append(f'draw-proxy={draw_proxy[:8]}')
    if ramp:                # a note: rampcheck.py is the check
        notes.append(f'ramp-written={",".join(ramp)}')
    listed = listed_rows(rows)
    if listed:
        notes.append(f'listed-b30={listed}')
    return resline.res_line(rc, sum(1 for r in rows if is_same(r[2])), len(rows), fails, out_dir, notes,
                            experiment=experiment)


if __name__ == '__main__':
    sys.exit(main())
