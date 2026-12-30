"""Which builds a run used, and whether each is current with its sources (test-plan gate G1, issue #21).

    python tools/harness/builds.py          the d3d8 proxy, mss32log and the test server: SHA-256, sources, stale or not
                                            (a stale build also says which held folder, if any, has its exact binary)
    python tools/harness/builds.py hold NAME [KEYS]           copy the named builds (default all three) into tools/held/NAME
    python tools/harness/builds.py install-held DIR [KEYS] [--reference REF]
                                            put a held folder's builds in place (KEYS: d3d8,...)

The builds are not reproducible (a VC6 or MSVC rebuild of the same sources gives another hash), so a build that backs
a stored reference is held before anything rebuilds it, and a stale build is replaced from a held folder whose
sources match the tree's before anyone rebuilds. A held folder holds d3d8.dll, mss32.dll and testserver.exe, SHA256SUMS
and builds.json (each build's sha256, sources_sha256 and whether its sources were current when held; older folders:
the builds.py lines in README.txt). `hold` holds each build it is told to, stale or not (a stale one is recorded as
such), but never a test server on a missing or dirty EnB-Next. install-held checks every file first and installs
nothing unless all pass; the builds it replaces are kept in tools/held/replaced-<time>. It refuses a build whose
sources are not the tree's, unless the install is for a reference run (--reference REF) and the build's sha256 is one
that reference recorded.

A stored reference records, in each run's manifest.json (runs/<client>/<env>/<scenario>/<run>/), the full sha256 of the
d3d8 proxy, mss32log and the test server it was captured with ("builds"). A run compared against a reference
(detrun.py --reference REF; REF is the store's client folder, e.g. next-transitional-c70ae740) accepts a build with
stale sources when its sha256 is one the reference recorded for that build, and says so (`reference-exact`). A capture,
and any run not compared against a reference, needs current sources. Any other stale or missing build is refused.

The proxies' builds keep a copy of the sources they were compiled from beside the DLL (run_reference.py build,
audiolog.py build): the build is current when every copy equals the tree's file. The test server's build writes
build/testserver.sources.json (tools/testserver/run.py build): current when the exe and the sources still hash as
they did then. A stale or missing build is named; `baseline.py capture` and detrun.py refuse to run over one (detrun.py --reference:
except a reference-exact one).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TESTSERVER = os.path.join(ROOT, 'tools', 'testserver')
sys.path.insert(0, HERE)

TESTSERVER_STAMP = os.path.join(TESTSERVER, 'build', 'testserver.sources.json')
CONTRACT_DOC = os.path.join(ROOT, 'docs', 'client-contract.md')
CONTRACT_VERSION = '1.12'
CONTRACT_TAG = 'contract-v1.12'


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def files_hash(pairs):
    """SHA-256 over sorted 'name TAB sha256' lines of (name, path)."""
    return hashlib.sha256(''.join(f'{n}\t{sha256_file(p)}\n' for n, p in sorted(pairs)).encode()).hexdigest()


def _git(*args, root=ROOT):
    r = subprocess.run(['git', '-C', root] + list(args), capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def copied_build(dll, sources):
    """A proxy built from copies of SOURCES (paths in the tree) left beside DLL: {'sha256', 'sources_sha256',
    'stale': [why]}."""
    out = {'sha256': None, 'sources_sha256': None, 'stale': []}
    if not os.path.isfile(dll):
        out['stale'].append(f'{dll}: not built')
        return out
    out['sha256'] = sha256_file(dll)
    out['sources_sha256'] = files_hash((os.path.basename(s), s) for s in sources)
    for s in sources:
        copy = os.path.join(os.path.dirname(dll), os.path.basename(s))
        if not os.path.isfile(copy):
            out['stale'].append(f'{dll}: no copy of {os.path.basename(s)} beside it (built by hand?)')
        elif sha256_file(copy) != sha256_file(s):
            out['stale'].append(f'{dll}: built from another {os.path.basename(s)} than the tree\'s')
    return out


def d3d8():
    import clientrun
    import run_reference
    return copied_build(clientrun.PROXY, [os.path.join(HERE, f) for f in run_reference.SOURCES])


def mss32log():
    import audiolog
    import clientrun
    return copied_build(clientrun.AUDIO_PROXY, [audiolog.SRC])


def binkw32log():
    """The movie proxy (test-plan C16): only a --movie run uses it, so only such a run asks (all_builds)."""
    import clientrun
    import movielog
    return copied_build(clientrun.MOVIE_PROXY, [movielog.SRC])


def d3d8log():
    """The log-only d3d8 proxy (contract C-DRW-4): only a --draw-proxy run uses it, so only such a run asks."""
    import clientrun
    import run_reference
    return copied_build(clientrun.DRAW_PROXY, [os.path.join(HERE, f) for f in run_reference.LOG_SOURCES])


def testserver_sources():
    """{'sources_sha256', 'enb_next'}: the test server's own sources and the EnB-Next submodule's commit."""
    pairs = [('CMakeLists.txt', os.path.join(TESTSERVER, 'CMakeLists.txt'))]
    for d, dirs, files in os.walk(os.path.join(TESTSERVER, 'src')):
        dirs.sort()
        pairs += [(os.path.relpath(os.path.join(d, f), TESTSERVER).replace('\\', '/'), os.path.join(d, f))
                  for f in files]
    sub = os.path.join(TESTSERVER, 'external', 'EnB-Next')
    commit = _git('rev-parse', 'HEAD', root=sub) if os.path.exists(os.path.join(sub, '.git')) else None
    if commit and _git('status', '--porcelain', '--untracked-files=no', root=sub):
        commit += '-dirty'
    return {'sources_sha256': files_hash(pairs), 'enb_next': commit}


def testserver_program(name):
    """A program of run.py build's: Visual Studio's Release folder on Windows, the build folder itself elsewhere."""
    if os.name == 'nt':
        return os.path.join(TESTSERVER, 'build', 'Release', name + '.exe')
    return os.path.join(TESTSERVER, 'build', name)


def testserver_exe():
    return os.environ.get('TESTSERVER_EXE') or testserver_program('testserver')


def write_testserver_stamp():
    """After a build: what the exe was built from."""
    data = dict(testserver_sources(), exe_sha256=sha256_file(testserver_exe()))
    os.makedirs(os.path.dirname(TESTSERVER_STAMP), exist_ok=True)
    with open(TESTSERVER_STAMP, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, indent=1)


def testserver():
    exe = testserver_exe()
    out = {'sha256': None, 'sources_sha256': None, 'enb_next': None, 'stale': []}
    if not os.path.isfile(exe):
        out['stale'].append(f'{exe}: not built')
        return out
    out.update(testserver_sources())
    out['sha256'] = sha256_file(exe)
    try:
        with open(TESTSERVER_STAMP, encoding='utf-8') as f:
            stamp = json.load(f)
    except (OSError, ValueError):
        out['stale'].append(f'{exe}: no record of its sources (python tools/testserver/run.py build)')
        return out
    if stamp.get('exe_sha256') != out['sha256']:
        out['stale'].append(f'{exe}: not the exe of the last recorded build')
    if (stamp.get('sources_sha256'), stamp.get('enb_next')) != (out['sources_sha256'], out['enb_next']):
        out['stale'].append(f'{exe}: built from other sources than the tree\'s')
    return out


def all_builds(movie=False, draw_log=False):
    """The builds a run uses; movie: also the movie proxy, draw_log: also the log-only d3d8 proxy (a run without one
    must not ask for it)."""
    out = {'d3d8': d3d8(), 'mss32log': mss32log(), 'testserver': testserver()}
    if movie:
        out['binkw32log'] = binkw32log()
    if draw_log:
        out['d3d8log'] = d3d8log()
    return out


def movie_built():
    import clientrun
    return os.path.isfile(clientrun.MOVIE_PROXY)


def draw_log_built():
    import clientrun
    return os.path.isfile(clientrun.DRAW_PROXY)


def stale(builds):
    """Every build's reasons, one list."""
    return [why for b in builds.values() for why in b['stale']]


def reference_manifests(reference, store=None):
    """[(manifest path relative to the reference, {build: sha256})] of the stored reference REFERENCE (a folder under
    the store's runs/): each run's manifest.json "builds", one entry a manifest. Exits when the reference is not in the
    store or no manifest records a build."""
    if store is None:
        import machine
        store = machine.get('baselines')
    folder = os.path.join(store, 'runs', reference)
    if not reference or reference in ('.', '..') or os.path.basename(reference) != reference \
            or not os.path.isdir(folder):
        raise SystemExit(f'builds: no stored reference {reference!r} in {store}')
    out = []
    for d, dirs, files in os.walk(folder):
        dirs.sort()
        if 'manifest.json' not in files:
            continue
        try:
            with open(os.path.join(d, 'manifest.json'), encoding='utf-8') as f:
                recorded = json.load(f).get('builds')
        except (OSError, ValueError):
            continue
        shas = {}
        for key, rec in (recorded.items() if isinstance(recorded, dict) else ()):
            sha = rec.get('sha256') if isinstance(rec, dict) else None
            if isinstance(sha, str) and re.fullmatch(r'[0-9a-f]{64}', sha):
                shas[key] = sha
        if shas:
            out.append((os.path.relpath(os.path.join(d, 'manifest.json'), folder).replace('\\', '/'), shas))
    if not out:
        raise SystemExit(f'builds: the reference {reference!r} records no build (no manifest.json with "builds")')
    return out


def gate(builds, reference=None, manifests=None):
    """(problems, exact, manifest): the reasons that stop a run; {build: reference} of the stale builds the run may use
    because they are, key for key among themselves, the builds of ONE manifest of REFERENCE (named in `manifest`; a
    mix of binaries from several manifests is refused). A current build is judged by its sources alone, whatever the
    manifest records. Without a reference every stale or missing build is a problem (a capture, or a run not compared
    against a reference)."""
    stale_keys = [k for k, b in builds.items() if b['stale']]
    if not stale_keys:
        return [], {}, None
    if reference and manifests is not None:
        need = {k: builds[k]['sha256'] for k in stale_keys if builds[k].get('sha256')}
        for name, rec in manifests:
            if all(rec.get(k) == v for k, v in need.items()) \
                    and len(need) == len(stale_keys):
                return [], {k: reference for k in stale_keys}, name
    return [why for k in stale_keys for why in builds[k]['stale']], {}, None


def contract():
    """The harness-client contract this harness implements: its version, the tag and whether the tree's document is
    still the tagged one."""
    commit = _git('rev-parse', CONTRACT_TAG + '^{commit}')
    tagged = _git('rev-parse', f'{CONTRACT_TAG}:docs/client-contract.md')
    here = _git('hash-object', CONTRACT_DOC)
    return {'version': CONTRACT_VERSION, 'tag': CONTRACT_TAG, 'tag_commit': commit,
            'document_matches_tag': bool(tagged) and tagged == here}


# ---------------------------------------------------------------- held builds (the builds are not reproducible)
HELD = os.path.join(ROOT, 'tools', 'held')
HELD_FILES = {'d3d8': 'd3d8.dll', 'mss32log': 'mss32.dll', 'testserver': 'testserver.exe',
              'binkw32log': 'binkw32log.dll', 'd3d8log': 'd3d8log.dll'}
OPTIONAL = {'binkw32log': 'movie proxy', 'd3d8log': 'log-only d3d8 proxy'}      # most trees never build these
# a builds.py line of a build that was current (a STALE line names the tree's sources, not the build's)
_LEGACY = re.compile(r'^(d3d8|mss32log|testserver)\s+([0-9a-f]{16})\s+sources ([0-9a-f]{16})\s+current\s*$', re.M)
_HEX = re.compile(r'^[0-9a-f]{16}(?:[0-9a-f]{48})?$')


def targets():
    """{name: (installed path, [tree sources])} of the builds a held folder can hold. The test server's sources are
    its stamp (testserver_sources()), not copies."""
    import audiolog
    import clientrun
    import movielog
    import run_reference
    return {'d3d8': (clientrun.PROXY, [os.path.join(HERE, f) for f in run_reference.SOURCES]),
            'mss32log': (clientrun.AUDIO_PROXY, [audiolog.SRC]),
            'testserver': (testserver_exe(), None),
            'binkw32log': (clientrun.MOVIE_PROXY, [movielog.SRC]),
            'd3d8log': (clientrun.DRAW_PROXY, [os.path.join(HERE, f) for f in run_reference.LOG_SOURCES])}


def held_record(folder):
    """{name: {'sha256', 'sources_sha256'[, 'enb_next']}} of a held folder: its builds.json, else the builds.py lines
    of its README.txt / builds.txt (16-digit prefixes, as `builds.py` prints them)."""
    path = os.path.join(folder, 'builds.json')
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    for name in ('builds.txt', 'README.txt'):
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            with open(path, encoding='utf-8', errors='replace') as f:
                return {m[0]: {'sha256': m[1], 'sources_sha256': m[2]} for m in _LEGACY.findall(f.read())}
    return {}


def _sums(folder):
    path = os.path.join(folder, 'SHA256SUMS')
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        return {line.split()[1].lstrip('*'): line.split()[0] for line in f if line.strip()}


def _same(full, recorded):
    """FULL (a SHA-256) is the one RECORDED names: all 64 digits (builds.json) or the 16 builds.py prints."""
    return bool(full and isinstance(recorded, str) and _HEX.match(recorded)) and full.startswith(recorded)


def _enb_next_ok(commit):
    """A test server build is verifiable later only with a clean EnB-Next commit recorded."""
    return bool(commit) and not str(commit).endswith('-dirty')


def built_from(key, b, tgts, stamp=None):
    """{'sources_sha256', 'enb_next'} the build B was really compiled from. A current build: the tree's (B's own). A
    stale proxy: the copies beside the DLL when all are there, else None. A stale test server: its own stamp when that
    is of this exe, else None. Never the tree's sources for a stale build."""
    if not b['stale']:
        return {'sources_sha256': b.get('sources_sha256'), 'enb_next': b.get('enb_next')}
    path, sources = tgts[key]
    if sources is not None:
        copies = [(os.path.basename(x), os.path.join(os.path.dirname(path), os.path.basename(x))) for x in sources]
        known = all(os.path.isfile(c) for _, c in copies)
        return {'sources_sha256': files_hash(copies) if known else None, 'enb_next': None}
    try:
        with open(stamp or TESTSERVER_STAMP, encoding='utf-8') as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    if st.get('exe_sha256') != b.get('sha256'):
        st = {}
    return {'sources_sha256': st.get('sources_sha256'), 'enb_next': st.get('enb_next')}


def hold(name, root=HELD, builds=None, tgts=None, only=None, stamp=None):
    """Copy the builds named in ONLY (default: all) into ROOT/NAME with SHA256SUMS and builds.json, stale or not: each
    build's record has its sha256, the sources_sha256 (and EnB-Next commit) it was really built from (built_from:
    null when that is unknown, never the tree's for a stale build) and `sources_current`. Refuses an unbuilt build, a
    current test server on a missing or dirty EnB-Next, an unknown key or an existing folder. Returns the folder."""
    tgts = tgts or targets()
    builds = builds or all_builds(movie=movie_built() or 'binkw32log' in (only or ()),
                                  draw_log=draw_log_built() or 'd3d8log' in (only or ()))
    folder = os.path.join(root, name)
    if os.path.exists(folder):
        raise SystemExit(f'builds hold: {folder} exists')
    # an optional proxy is held with the others when it is built
    keys = sorted(only) if only else [k for k in tgts if k not in OPTIONAL or os.path.isfile(tgts[k][0])]
    for k in OPTIONAL:
        if not only and k in tgts and k not in keys:
            print(f'builds hold: {k}: not built, not held')
    unknown = [k for k in keys if k not in tgts or k not in builds]
    if unknown:
        raise SystemExit(f'builds hold: not a build: {", ".join(unknown)} (one of {", ".join(tgts)})')
    missing = [k for k in keys if not builds[k].get('sha256') or not os.path.isfile(tgts[k][0])]
    if missing:
        raise SystemExit(f'builds hold: not built: {", ".join(missing)}')
    if 'testserver' in keys and not builds['testserver']['stale'] \
            and not _enb_next_ok(builds['testserver'].get('enb_next')):
        raise SystemExit('builds hold: the test server is built on an EnB-Next that is missing or dirty '
                         f'({builds["testserver"].get("enb_next")}): it could not be verified later')
    os.makedirs(folder)
    sums, record = [], {}
    for key in keys:
        dest = os.path.join(folder, HELD_FILES[key])
        shutil.copy2(tgts[key][0], dest)
        sums.append(f'{sha256_file(dest)} *{HELD_FILES[key]}')
        record[key] = dict(sha256=builds[key]['sha256'], **built_from(key, builds[key], tgts, stamp))
        record[key]['sources_current'] = not builds[key]['stale']
    with open(os.path.join(folder, 'SHA256SUMS'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(sums) + '\n')
    with open(os.path.join(folder, 'builds.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(dict(record, testbench=_git('rev-parse', 'HEAD')), f, indent=1)
    return folder


def held_matches(key, sha, root=HELD):
    """Names of the held folders whose file for build KEY has the SHA-256 SHA."""
    out = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        path = os.path.join(root, name, HELD_FILES[key])
        if os.path.isfile(path) and sha and sha256_file(path) == sha:
            out.append(name)
    return out


def install_held(folder, only=None, root=HELD, tgts=None, tree=None, stamp=None, reference=None, manifests=None):
    """Install a held folder's builds in place of the tree's, so builds.py reads them current: only when each file
    matches SHA256SUMS and its record, and was built from the tree's sources as they are now. Every check runs
    before anything is copied; the builds replaced go to ROOT/replaced-<time>. A build recorded `sources_current: false`
    (held stale), of other sources than the tree's, or (test server) of another EnB-Next, is installed only for a
    reference run (REFERENCE, with its MANIFESTS, reference_manifests()): when those builds are, key for key among
    themselves (the others installed are judged by their sources), the builds of ONE manifest of the reference (by sha256 alone, whatever the sources or EnB-Next).
    It is then installed as reference-exact, never as current: no copies of the tree's sources beside the proxy, a
    test server stamp that does not claim the tree's sources, so builds.py still calls it stale and a run accepts
    it by identity. Returns the lines to print."""
    tgts = tgts or targets()
    tree = tree or {'d3d8': None, 'mss32log': None, 'testserver': testserver_sources()}
    stamp = stamp or TESTSERVER_STAMP
    record, sums = held_record(folder), _sums(folder)
    if sums is None:
        raise SystemExit(f'builds install-held: no SHA256SUMS in {folder}')
    plan, problems, notes, by_identity = [], [], [], {}
    for key in sorted(only or ()):
        if key not in tgts:
            problems.append(f'{key}: not a held build (one of {", ".join(tgts)})')
        elif not os.path.isfile(os.path.join(folder, HELD_FILES[key])):
            problems.append(f'{key}: no {HELD_FILES[key]} in {folder}')
    for key, (path, sources) in tgts.items():
        if only and key not in only:
            continue
        held = os.path.join(folder, HELD_FILES[key])
        if not os.path.isfile(held):
            continue
        rec, got = record.get(key, {}), sha256_file(held)
        if sources is None and 'enb_next' not in rec and not only:
            notes.append(f'{key}: left as it is (the folder records no EnB-Next commit for it; name it to be told why)')
            continue
        current = (files_hash((os.path.basename(s), s) for s in sources) if sources
                   else tree['testserver']['sources_sha256'])
        if sums.get(HELD_FILES[key]) != got:
            problems.append(f'{key}: {HELD_FILES[key]} does not match SHA256SUMS')
        elif not _same(got, rec.get('sha256')):
            problems.append(f'{key}: no record of {HELD_FILES[key]} in builds.json / README.txt')
        elif (rec.get('sources_current') is False or not _same(current, rec.get('sources_sha256'))
              or (sources is None and not (_enb_next_ok(rec.get('enb_next'))
                                           and rec.get('enb_next') == tree['testserver'].get('enb_next')))):
            why = ('held while stale' if rec.get('sources_current') is False else
                   f'held build is of sources {str(rec.get("sources_sha256", "?"))[:16]}, the tree\'s are {current[:16]}'
                   if not _same(current, rec.get('sources_sha256')) else
                   f'no clean EnB-Next commit recorded ({rec.get("enb_next")}), or another than the submodule\'s '
                   f'({tree["testserver"].get("enb_next")})')
            by_identity[key] = (held, path, sources, rec, got, why)
        else:
            plan.append((key, held, path, sources, None))
    # an optional proxy: a reference captured without it says nothing about it, and must not stop the others
    for k, what in OPTIONAL.items():
        if k in by_identity and k not in (only or ()) and reference and manifests is not None \
                and not any(k in rec for _, rec in manifests):
            del by_identity[k]
            notes.append(f'{k}: left as it is ({reference} records no {what})')
    if by_identity:
        match = None
        if reference and manifests is not None:
            need = {k: v[4] for k, v in by_identity.items()}
            match = next((n for n, rec in manifests if all(rec.get(k) == v for k, v in need.items())), None)
        for key, (held, path, sources, rec, got, why) in sorted(by_identity.items()):
            if match is None:
                problems.append(f'{key}: {why}: rebuild instead' + (
                    f' (and these are not, key for key, the builds of one run of {reference})' if reference else
                    ' (or --reference REF, for a reference run)'))
            else:
                plan.append((key, held, path, sources, rec))
                notes.append(f'{key}: reference-exact ({reference}, {match}); {why}')
    if problems:
        raise SystemExit('builds install-held: nothing installed:\n  ' + '\n  '.join(problems))
    if not plan:
        raise SystemExit(f'builds install-held: no held build in {folder}')
    backup = os.path.join(root, 'replaced-' + time.strftime('%Y%m%d-%H%M%S'))
    lines = list(notes)
    for key, held, path, sources, exact in plan:
        if os.path.isfile(path) and sha256_file(path) != sha256_file(held):
            os.makedirs(os.path.join(backup, key), exist_ok=True)
            shutil.copy2(path, os.path.join(backup, key, os.path.basename(path)))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copy2(held, path)
        for s in sources or ():
            copy = os.path.join(os.path.dirname(path), os.path.basename(s))
            if exact is None:
                shutil.copy2(s, copy)
            elif os.path.isfile(copy):      # a reference-exact build was not built from these: no copy says it was
                os.remove(copy)
        if sources is None:
            os.makedirs(os.path.dirname(stamp), exist_ok=True)
            # a reference-exact server claims no sources at all: a held record's sources may be the holding tree's
            # (folders held before sources_current existed), so carrying them over could make it current later
            built = tree['testserver'] if exact is None else {
                'sources_sha256': None, 'enb_next': None, 'reference_exact': reference}
            with open(stamp, 'w', encoding='utf-8', newline='\n') as f:
                json.dump(dict(built, exe_sha256=sha256_file(path)), f, indent=1)
        lines.append(f'{key}: installed {sha256_file(path)[:16]} from {folder}')
    if os.path.isdir(backup):
        lines.append(f'the builds replaced: {backup}')
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, 'installed.log'), 'a', encoding='utf-8', newline='\n') as f:   # which held build is in place
        f.write(''.join(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {line}\n' for line in lines))
    return lines


def main():
    cmd, args = sys.argv[1:2], sys.argv[2:]
    if cmd == ['hold']:
        if len(args) not in (1, 2):
            raise SystemExit('usage: builds.py hold NAME [d3d8,mss32log,testserver]')
        print(f'builds hold: {hold(args[0], only=set(args[1].split(",")) if len(args) == 2 else None)}')
        return 0
    if cmd == ['install-held']:
        ref = None
        if '--reference' in args:
            i = args.index('--reference')
            if i + 1 >= len(args):
                raise SystemExit('usage: builds.py install-held DIR [KEYS] [--reference REF]')
            ref, args = args[i + 1], args[:i] + args[i + 2:]
        if len(args) not in (1, 2):
            raise SystemExit('usage: builds.py install-held DIR [d3d8,mss32log,testserver] [--reference REF]')
        print('\n'.join(install_held(args[0], set(args[1].split(',')) if len(args) == 2 else None, reference=ref,
                                     manifests=reference_manifests(ref) if ref else None)))
    elif cmd:
        raise SystemExit(f'usage: builds.py [hold NAME [KEYS] | install-held DIR [KEYS] [--reference REF]] (not {cmd[0]})')
    builds = all_builds(movie=movie_built(), draw_log=draw_log_built())
    for name, b in builds.items():
        print(f'{name:11} {(b["sha256"] or "-")[:16]}  sources {(b["sources_sha256"] or "-")[:16]}  '
              + ('STALE' if b['stale'] else 'current'))
        for why in b['stale']:
            print('    ' + why)
        if b['stale'] and b['sha256']:
            held = held_matches(name, b['sha256'])
            print('    its sha256 is held in ' + ', '.join(held) if held else '    its sha256 is in no held folder')
    print(f'contract    {contract()}')
    return 1 if stale(builds) else 0


if __name__ == '__main__':
    sys.exit(main())
