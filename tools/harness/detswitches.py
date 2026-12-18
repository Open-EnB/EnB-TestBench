"""The clock layer's per-exe switches, set for the exe a run is about to start.

D3D8SHOT_BARRIER_LOADER, D3D8SHOT_BARRIER_EXIT, D3D8SHOT_BARRIER_RELEASE, D3D8SHOT_CLOCK_NOADVANCE,
D3D8SHOT_CLOCK_REBASE and D3D8SHOT_CLOCK_LOADPRESENT (detclock.c) are
addresses in the program (and D3D8SHOT_LODTRACE_AT, d3d8shot.c's LOD trace, read only with D3D8SHOT_LODTRACE set), so they differ per exe (ours moves them at every link). `detcensus.py barrier` derives them
from the exe's code (and the .map beside it); here the answer is cached by the exe's and map's SHA-256 and put into a
client's environment (clientrun.Inst.use_proxy, so every run with D3D8SHOT_CLOCK=virtual* gets them; detrun.py).
D3D8SHOT_STATEHOOK, the retail state hook's file (d3d8shot_state.c, C-STA-3), comes from statehook.py, cached there.

A variable already in the environment wins (experiments); an empty one too, which leaves that switch off.
"""
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DETCENSUS = os.path.join(HERE, 'detcensus.py')
CACHE = os.path.join(REPO, '.work', 'det-switches-cache.json')
NAMES = ('D3D8SHOT_BARRIER_LOADER', 'D3D8SHOT_BARRIER_EXIT', 'D3D8SHOT_CLOCK_NOADVANCE', 'D3D8SHOT_CLOCK_REBASE',
         'D3D8SHOT_CLOCK_LOADPRESENT', 'D3D8SHOT_LODTRACE_AT', 'D3D8SHOT_BARRIER_RELEASE', 'D3D8SHOT_DRAWTAG_SKIN')


def virtual(env):
    """Whether env runs the client on the virtual clock (virtual, virtual-fast)."""
    return env.get('D3D8SHOT_CLOCK', '').startswith('virtual')


def turn_on(env):
    """--det: the virtual clock and the draw log, unless env already says otherwise; the per-exe switches follow
    from the clock (apply, in clientrun.Inst.use_proxy)."""
    env.setdefault('D3D8SHOT_CLOCK', 'virtual')
    env.setdefault('D3D8SHOT_DRAWLOG', '1')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def map_beside(exe):
    """The exe's .map (ours), or None (retail has none)."""
    m = os.path.splitext(exe)[0] + '.map'
    return m if os.path.isfile(m) else None


def parse(text):
    """The KEY=VALUE lines of `detcensus.py barrier` ('#' lines say what was not found)."""
    env = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        env[k.strip()] = v.strip()
    return env


def load_cache(path):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_cache(path, data):
    """Best effort: a cache that cannot be written only costs the next run one derivation."""
    tmp = f'{path}.{os.getpid()}.tmp'
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(data, f, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass


def derive(exe, map_path=None, cache_path=CACHE, runner=None):
    """({switch: value}, cached) for exe. Cached by the exe's and the map's SHA-256; an entry made by another
    detcensus.py is derived again. RuntimeError when detcensus.py fails or finds nothing."""
    if not os.path.isfile(exe):
        raise RuntimeError(f'exe not found: {exe}')
    if map_path and not os.path.isfile(map_path):
        map_path = None
    key = sha256_file(exe) + (':' + sha256_file(map_path) if map_path else '')
    tool = sha256_file(DETCENSUS)
    cache = load_cache(cache_path)
    entry = cache.get(key)
    if isinstance(entry, dict) and entry.get('tool') == tool and entry.get('env'):
        return dict(entry['env']), True
    cmd = [sys.executable, DETCENSUS, 'barrier', '--exe', exe]
    if map_path:
        cmd.extend(['--map', map_path])
    r = (runner or subprocess.run)(cmd, capture_output=True, text=True, cwd=REPO)
    env = {k: v for k, v in parse(r.stdout or '').items() if k in NAMES}
    if r.returncode != 0 or not env:
        detail = ((r.stdout or '') + (r.stderr or '')).strip()
        raise RuntimeError(f'detcensus.py barrier failed for {exe} (exit {r.returncode}): {detail[-600:]}')
    cache[key] = {'exe': exe, 'map': map_path, 'tool': tool, 'env': env}
    save_cache(cache_path, cache)
    return dict(env), False


def apply(env, exe, cache_path=None, runner=None, state_dir=None):
    """Put into env the switches it does not have, derived from exe (and the .map beside it), and the retail state
    hook's file (D3D8SHOT_STATEHOOK, statehook.py: retail and client-exact only). Returns one line for the run's log;
    a switch that could not be derived is named in it after 'WARNING' (the run goes on without it: another build of
    the program, whose code detcensus.py does not know)."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)        # statehook.py is beside this file, whoever imported it
    import statehook
    line = _apply_switches(env, exe, cache_path, runner)
    return line + '; ' + statehook.apply(env, exe, state_dir or statehook.CACHE_DIR)


def _apply_switches(env, exe, cache_path=None, runner=None):
    by_hand = [n for n in NAMES if n in env]
    want = [n for n in NAMES if n not in env]
    hand = '; already set: ' + ' '.join(f'{n}={env[n]}' for n in by_hand) if by_hand else ''
    if not want:
        return 'det switches' + hand
    try:
        found, cached = derive(exe, map_beside(exe), cache_path or CACHE, runner)
    except (RuntimeError, OSError) as e:
        return f'det switches: WARNING: none derived ({e}){hand}'
    for n in want:
        if n in found:
            env[n] = found[n]
    line = f'det switches ({"cached" if cached else "derived"} from {exe}): ' \
           + (' '.join(f'{n}={env[n]}' for n in want if n in env) or 'none')
    lost = [n for n in want if n not in env]
    if lost:
        line += f'; WARNING: not found in the exe, off: {" ".join(lost)}'
    return line + hand
