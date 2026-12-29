"""The no-legacy-browser check (test plan AUTH-03 / G3; EnB-Next's Phase 3 removes authlogin.dll and BrowserEngine.dll):
EnB-Next's client does not load retail's sign-in DLL or its in-game browser engine, and does not carry them in its
instance folder. Opt-in; nothing calls it by itself and no comparator's default changes.

    python tools/harness/nolegacy.py check RUN_DIR [--instance DIR] [--kind KIND] [--allow NAME]...

RUN_DIR is a run's folder (an e2e session's, or a detrun folder; its logs are looked for in it and in its
sub-folders two levels down). It fails (exit 1) when the client loaded, or its instance folder holds, either DLL:

  - detclock.log (the module tracker, --det runs): `module NAME at ...`, `module NAME: its file's ImageBase ...`
    and `module NAME gone` lines (detclock.c). A module the tracker saw load counts even if it was freed later;
  - d3d8shot.log and detnet.log: any line naming the DLL that does not say it is not loaded (e.g. `safety:
    authlogin.dll found`, `GetProcAddress(...BrowserEngine.dll, DllRegisterServer)`, `authlogin InternetConnectA(`):
    evidence of a load, never of its absence (`authlogin.dll not loaded at init` is said at the proxy's Init; a later
    LoadLibrary is not seen);
  - the instance folder (`--instance DIR`: the instance's `release` folder, or its base; the folder and its
    `release` sub-folder are listed, not recursed): a file of that name, in any case. Its own item
    (`present:<dll>@instance`, `instance=clean|present` on the RES line): a DLL not in the folder is not a DLL not
    loaded (the exe may be anywhere), so it never stands in for the load evidence.

Only detclock's module tracker shows that a DLL was NOT loaded: a `--det` run's detclock.log with at least one `module`
line. Without it a DLL has no conclusive load evidence and the result is NOT COMPARABLE (exit 2), whatever the
proxies' logs and the instance say, unless something was found (FAIL).

Applies to the kinds next-transitional and next-transitional-x64 only (--kind, else the `window_tag` of the run's result-NAME.json, else e2e.log's
`window tag`): for retail, client-exact and any other kind it prints `RES NA` and exits 2 (not a pass). `--allow NAME` removes one DLL from the check (for the transitional client at its
step A2, which still loads authlogin.dll: `--allow authlogin.dll`); it is printed on the RES line.

The last line, `RES PASS|FAIL <clean>/<checked> exit=N fail=[...] run=RUN_DIR`, in the shape of resline.py:
`<checked>` counts the (DLL, source) checks made, `fail` lists `loaded:<dll>@<log>` and `present:<dll>@instance`.
Exit 0 only for PASS; 1 FAIL; 2 NA or NOT COMPARABLE.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import resline  # noqa: E402

LEGACY = ('BrowserEngine.dll', 'authlogin.dll')
APPLIES_TO = ('next-transitional', 'next-transitional-x64')
LOGS = ('detclock.log', 'd3d8shot.log', 'detnet.log')
DEPTH = 2

MODULE_LINE = re.compile(r"^module (\S+?)(?::| at [0-9A-Fa-f]+| gone)", re.IGNORECASE)


def _stem(name):
    return re.escape(name.lower().rsplit('.', 1)[0])


def read(path):
    with open(path, encoding='latin1') as f:
        return f.read().replace('\r\n', '\n').split('\n')


def find_logs(run_dir):
    """{log name: [paths]}: RUN_DIR and its sub-folders down to DEPTH levels."""
    found = {n: [] for n in LOGS}
    base = os.path.abspath(run_dir)
    for root, dirs, files in os.walk(base):
        depth = 0 if root == base else len(os.path.relpath(root, base).split(os.sep))
        if depth >= DEPTH:
            dirs[:] = []
        for n in LOGS:
            if n in files:
                found[n].append(os.path.join(root, n))
    return found


def run_kind(run_dir):
    """The run's client kind: the window tag its result-NAME.json files carry (all the same), else e2e.log's; or None."""
    tags = set()
    base = os.path.abspath(run_dir)
    for root, dirs, files in os.walk(base):
        if root != base and len(os.path.relpath(root, base).split(os.sep)) >= DEPTH:
            dirs[:] = []
        for f in files:
            if f.startswith('result-') and f.endswith('.json'):
                try:
                    with open(os.path.join(root, f), encoding='utf-8') as h:
                        tag = json.load(h).get('window_tag')
                except (OSError, ValueError):
                    continue
                tags.add(tag or 'none')
        if 'e2e.log' in files and not tags:
            for line in read(os.path.join(root, 'e2e.log')):
                m = re.search(r'window tag (\S+)', line)
                if m:
                    tags.add(m.group(1).rstrip(',;)'))
    tags.discard('none') if len(tags) > 1 else None
    return tags.pop() if len(tags) == 1 else None


def check_detclock(lines, dll):
    """(loaded line or None, the tracker ran: it logged at least one module line)."""
    ran, hit = False, None
    for line in lines:
        m = MODULE_LINE.match(line)
        if not m:
            continue
        ran = True
        if m.group(1).lower() == dll.lower() and hit is None:
            hit = line.strip()
    return hit, ran


def check_text_log(lines, dll):
    """(the first line that names the DLL without saying it is not loaded, a line saying it was not loaded)."""
    named = re.compile(r'(?<![A-Za-z0-9_])' + _stem(dll) + r'(\.dll)?(?![A-Za-z0-9_])', re.IGNORECASE)
    hit, absent = None, None
    for line in lines:
        if not named.search(line):
            continue
        if re.search(r'\bnot loaded\b', line, re.IGNORECASE):
            absent = absent or line.strip()
        elif hit is None:
            hit = line.strip()
    return hit, absent


def instance_files(instance_dir, dll):
    """The files of that name (any case) in the folder and in its `release` sub-folder; and whether a folder was read."""
    found, read_any = [], False
    for d in (instance_dir, os.path.join(instance_dir, 'release')):
        try:
            names = os.listdir(d)
        except OSError:
            continue
        read_any = True
        found += [os.path.join(d, n) for n in names if n.lower() == dll.lower()]
    return found, read_any


def check(run_dir, instance_dir=None, kind=None, allow=()):
    """(verdict, clean, checked, fail items, notes): verdict PASS, FAIL, NA or NOT-COMPARABLE."""
    allow = {a.lower() for a in allow}
    dlls = [d for d in LEGACY if d.lower() not in allow]
    notes = [f'allow={a}' for a in sorted(allow)]
    kind = kind or run_kind(run_dir)
    if kind is None:
        return 'NOT-COMPARABLE', 0, 0, ['kind-unknown'], notes + ['(the run names no client kind: pass --kind)']
    if kind not in APPLIES_TO:
        return 'NA', 0, 0, [f'not-applicable:{kind}'], notes
    logs = find_logs(run_dir)
    fails, checked, clean = [], 0, 0
    conclusive = {d: False for d in dlls}

    def record(bad):
        nonlocal checked, clean
        checked += 1
        if bad:
            fails.append(bad)
        else:
            clean += 1

    for dll in dlls:
        for path in logs['detclock.log']:
            hit, ran = check_detclock(read(path), dll)
            rel = os.path.relpath(path, run_dir).replace('\\', '/')
            record(f'loaded:{dll}@{rel}' if hit else None)
            conclusive[dll] = conclusive[dll] or ran
            if hit:
                notes.append(f'{rel}: {hit}')
        for name in ('d3d8shot.log', 'detnet.log'):
            for path in logs[name]:
                hit, absent = check_text_log(read(path), dll)
                rel = os.path.relpath(path, run_dir).replace('\\', '/')
                record(f'loaded:{dll}@{rel}' if hit else None)
                # a "not loaded at init" line is no evidence of anything: a later LoadLibrary is not seen (d3d8shot.c
                # Hook_Safety says so itself). Only detclock's module tracker follows the loads
                if hit:
                    notes.append(f'{rel}: {hit}')
        if instance_dir:
            files, read_any = instance_files(instance_dir, dll)
            if read_any:      # a file's absence from the folder says nothing of what the client loaded: not conclusive
                record(f'present:{dll}@instance' if files else None)
                if files:
                    notes.append(f'instance: {files[0]}')
            else:
                notes.append(f'instance folder {instance_dir} not readable')
    if instance_dir and not any(n.startswith('instance folder') for n in notes):
        notes.insert(len([n for n in notes if n.startswith('allow=')]), 'instance=' + ('present' if any(
            f.startswith('present:') for f in fails) else 'clean'))
    if fails:
        return 'FAIL', clean, checked, fails, notes
    open_ = [d for d in dlls if not conclusive[d]]
    if open_ or not dlls:
        return 'NOT-COMPARABLE', clean, checked, [f'no-evidence:{d}' for d in open_] or ['nothing-to-check'], notes
    return 'PASS', clean, checked, [], notes


def line_for(verdict, clean, checked, fails, run, notes):
    """(exit code, the RES line). Notes are the allow= tags, then the evidence lines (at most 3, each in quotes)."""
    tags = [n for n in notes if n.startswith(('allow=', 'instance='))]
    evidence = [f'"{n}"' for n in notes if not n.startswith(('allow=', 'instance='))][:3]
    if verdict in ('PASS', 'FAIL'):
        rc = 0 if verdict == 'PASS' else 1
        return rc, resline.res_line(rc, clean, checked, fails, run, tags + evidence)
    return 2, f'RES {verdict} {clean}/{checked} exit=2 fail=[{",".join(fails)}] run={run}' + ''.join(f' {n}' for n in tags + evidence)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help='fail if the run loaded or holds BrowserEngine.dll or authlogin.dll (next-transitional, next-transitional-x64)')
    c.add_argument('run')
    c.add_argument('--instance', help="the instance's release folder, or its base")
    c.add_argument('--kind', help='the client kind (default: from the run)')
    c.add_argument('--allow', action='append', default=[], help='a DLL to leave out of the check (e.g. authlogin.dll at A2)')
    a = ap.parse_args(argv)
    if not os.path.isdir(a.run):
        print(f'RES NOT-COMPARABLE 0/0 exit=2 fail=[no-run-folder] run={a.run}')
        return 2
    for name in a.allow:
        if name.lower() not in [d.lower() for d in LEGACY]:
            ap.error(f'--allow {name}: not one of {", ".join(LEGACY)}')
    verdict, clean, checked, fails, notes = check(a.run, a.instance, a.kind, a.allow)
    rc, line = line_for(verdict, clean, checked, fails, a.run, notes)
    print(line)
    return rc


if __name__ == '__main__':
    sys.exit(main())
