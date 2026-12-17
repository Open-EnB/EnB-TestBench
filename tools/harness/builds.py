"""Which builds a run used, and whether each is current with its sources (test-plan gate G1, issue #21).

    python tools/harness/builds.py          the d3d8 proxy, mss32log and the test server: SHA-256, sources, stale or not

The proxies' builds keep a copy of the sources they were compiled from beside the DLL (run_reference.py build,
audiolog.py build): the build is current when every copy equals the tree's file. The test server's build writes
build/testserver.sources.json (tools/testserver/run.py build): current when the exe and the sources still hash as
they did then. A stale or missing build is named; `baseline.py capture` and detrun.py refuse to run over one.
"""
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TESTSERVER = os.path.join(ROOT, 'tools', 'testserver')
sys.path.insert(0, HERE)

TESTSERVER_STAMP = os.path.join(TESTSERVER, 'build', 'testserver.sources.json')
CONTRACT_DOC = os.path.join(ROOT, 'docs', 'client-contract.md')
CONTRACT_VERSION = '1.0'
CONTRACT_TAG = 'contract-v1.0'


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


def testserver_exe():
    return os.environ.get('TESTSERVER_EXE') or os.path.join(TESTSERVER, 'build', 'Release', 'testserver.exe')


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


def all_builds():
    return {'d3d8': d3d8(), 'mss32log': mss32log(), 'testserver': testserver()}


def stale(builds):
    """Every build's reasons, one list."""
    return [why for b in builds.values() for why in b['stale']]


def contract():
    """The harness-client contract this harness implements: its version, the tag and whether the tree's document is
    still the tagged one."""
    commit = _git('rev-parse', CONTRACT_TAG + '^{commit}')
    tagged = _git('rev-parse', f'{CONTRACT_TAG}:docs/client-contract.md')
    here = _git('hash-object', CONTRACT_DOC)
    return {'version': CONTRACT_VERSION, 'tag': CONTRACT_TAG, 'tag_commit': commit,
            'document_matches_tag': bool(tagged) and tagged == here}


def main():
    builds = all_builds()
    for name, b in builds.items():
        print(f'{name:11} {(b["sha256"] or "-")[:16]}  sources {(b["sources_sha256"] or "-")[:16]}  '
              + ('STALE' if b['stale'] else 'current'))
        for why in b['stale']:
            print('    ' + why)
    print(f'contract    {contract()}')
    return 1 if stale(builds) else 0


if __name__ == '__main__':
    sys.exit(main())
