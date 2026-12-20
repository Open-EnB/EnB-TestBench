"""The e2e battery: every stored retail baseline set run on one client, in the store's order, then compared.

The old method (real clock, the local Net-7 server): its runs cannot be compared with the --det store that
machine.py's `baselines` names, so set ENB_BASELINES to a checkout of real-clock runs (Open-EnB/baselines).

    python tools/harness/battery.py retail TAG [--only NAME ...] [--no-verify]
    python tools/harness/battery.py ours   TAG [--exe PATH]          ours: the two-stage exact image, run as retail is
                                                                    (D326; `exact` is the same); --exe another build
    python tools/harness/battery.py verify TAG [--only NAME ...]     only the compares of an earlier battery

Each set runs from the stored database state (`baseline.py inputs --apply-db`; Net7.exe restarted before the space
sets, as they were captured), through machine.py's proxy (antprox-rs for the live sets; the default set runs on the test server's replay, RS55), with --audio and
a manifest. Everything goes to .work/e2e/TAG: per set NAME/ (e2e's --out), NAME.out (e2e's output),
NAME.manifest.json, NAME.verify.txt (`baseline.py verify --run` against the stored retail runs) and battery.log, one
line a step. The exact image (build/programs/client-exact/client-exact.exe) behaves as retail does (the terms dialog,
no stubs.log), so it runs through e2e's retail mode with --exe (e2e.py --retail --exe PATH). Needs the local Net-7
server (machine.py net7_bin) running; one battery at a time (one Net-7, one database). About 75 minutes a client.

First written 2026-12-14 from the AntaresProxy-Rust RS25-RS27 session's script (that session's battery of both clients:
retail 50 / 50 PASS, 22 / 25 replay SAME; the exact image 50 / 50, 23 / 25).
"""
import argparse
import hashlib
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import machine  # noqa: E402

EXACT = machine.enb('build', 'programs', 'client-exact', 'client-exact.exe')

# The account screens run unpatched (/NOPATCHES): antprox-rs patches retail's class names and flags for Net-7, and a
# patched retail stores another character for the same clicks (test-plan UI-01).
# (out name, restart Net7.exe before it: None = no restore at all, 0 = rows in place, 1 = restart, e2e arguments)
SETS = [
    ('default', None, ['run']),
    ('station', 0, ['--live', '--db-snapshot', '6', 'run', 'sb_buysell', 'sb_dismantle', 'sb_emote', 'sb_jobs',
                    'sb_jobs_accept', 'sb_manufacture', 'sb_refinery', 'sb_talk', 'sb_vendor']),
    ('sb_emote_dock', 0, ['--live', '--db-snapshot', '6', 'run', 'sb_emote_dock']),
    ('sb_manufacture_make', 0, ['--live', '--db-snapshot', '6', 'run', 'sb_manufacture_make']),
    ('_sb_manufacture_exit', 0, ['--live', '--db-snapshot', '6', 'run', '_sb_manufacture_exit']),
    ('space', 1, ['--live', '--db-snapshot', '7', 'run', 'sp_chat_private', 'sp_flight', 'sp_galaxymap', 'sp_warp']),
    ('sp_combat', 1, ['--live', '--db-snapshot', '7', 'run', 'sp_combat']),
    ('sp_dock', 1, ['--live', '--db-snapshot', '7', '--camera-track', 'run', 'sp_dock']),
    ('sp_flight', 1, ['--live', '--db-snapshot', '7', 'run', 'sp_flight']),
    ('sp_gate', 1, ['--live', '--db-snapshot', '7', '--camera-track', 'run', 'sp_gate']),
    ('sp_land', 1, ['--live', '--db-snapshot', '7', '--camera-track', 'run', 'sp_land']),
    ('sp_starmap', 1, ['--live', '--db-snapshot', '7', 'run', 'sp_starmap']),
    ('ui_cargo_equip', 1, ['--live', '--db-snapshot', '7', 'run', 'ui_cargo_equip']),
    ('ui_charcreate', 0, ['--live', '--db-snapshot', 'schema', '--antprox-arg=/NOPATCHES', 'run', 'ui_charcreate']),
    ('ui_account', 0, ['--live', '--db-snapshot', 'schema', '--antprox-arg=/NOPATCHES', 'run', 'ui_account']),
]


def retail_client():
    import clientrun
    h = hashlib.sha256(open(clientrun.RETAIL, 'rb').read()).hexdigest()
    return 'retail-' + h[:8]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('which', choices=['retail', 'ours', 'exact', 'verify'])   # exact: ours since D326
    ap.add_argument('tag', help='the battery\'s folder under .work/e2e')
    ap.add_argument('--exe', help='ours / exact: the exe (default this tree\'s build)')
    ap.add_argument('--only', nargs='+', metavar='NAME', help='only these sets (names as in SETS)')
    ap.add_argument('--no-verify', action='store_true', help='run only; compare later with `verify TAG`')
    ap.add_argument('--client', help='the stored client to compare against (default retail-<install sha8>)')
    ap.add_argument('--env', help='the stored env (default <machine label>-1280x1024)')
    a = ap.parse_args(argv)
    names = [s[0] for s in SETS]
    for n in a.only or []:
        if n not in names:
            ap.error(f'--only {n}: not a set ({", ".join(names)})')
    sets = [s for s in SETS if not a.only or s[0] in a.only]
    root = os.path.join(ROOT, '.work', 'e2e', a.tag)
    os.makedirs(root, exist_ok=True)
    log = open(os.path.join(root, 'battery.log'), 'a', encoding='utf-8')

    def say(msg):
        line = time.strftime('%H:%M:%S ') + msg
        print(line, flush=True)
        log.write(line + '\n')
        log.flush()

    py = sys.executable
    if a.which != 'verify':
        inst = {'retail': 'bat-r', 'ours': 'bat-x', 'exact': 'bat-x'}[a.which]
        client = ['--instance', inst]
        if a.which == 'retail':
            client += ['--retail']
        elif a.which == 'exact' or (a.which == 'ours' and not a.exe):
            client += ['--retail', '--exe', os.path.abspath(a.exe or EXACT)]     # ours (D326)
        elif a.exe:
            client += ['--exe', os.path.abspath(a.exe)]
        say(f'battery {a.which} {a.tag}: {len(sets)} sets, client {" ".join(client)}, proxy '
            f'{machine.get("antprox")}')
        for name, restart, args in sets:
            if restart is not None:
                env = dict(os.environ, ENB_NET7_RESTART='1') if restart else os.environ
                with open(os.path.join(root, 'restore.log'), 'a', encoding='utf-8') as f:
                    rc = subprocess.call([py, os.path.join(HERE, 'baseline.py'), 'inputs', '--apply-db'],
                                         stdout=f, stderr=subprocess.STDOUT, env=env, cwd=ROOT)
                say(f'restore (restart={restart}) exit {rc}')
            out = os.path.join(root, name)
            cmd = [py, os.path.join(HERE, 'e2e.py')] + client + ['--audio', '--out', out, '--manifest',
                                                                 out + '.manifest.json'] + args
            say(f'start {name}: {" ".join(args)}')
            with open(out + '.out', 'a', encoding='utf-8') as f:
                rc = subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=ROOT)
            say(f'end {name} exit {rc}')
    if a.no_verify:
        return 0
    cl = a.client or retail_client()
    env = a.env or f'{machine.get("label")}-1280x1024'
    for name, _, _ in sets:
        out = os.path.join(root, name)
        if not os.path.isdir(out):
            say(f'verify {name}: no run folder')
            continue
        cmd = [py, os.path.join(HERE, 'baseline.py'), 'verify', '--run', out, '--client', cl, '--env', env]
        if a.which == 'exact' or (a.which == 'ours' and not a.exe):
            cmd.append('--allow-stale')
        with open(out + '.verify.txt', 'w', encoding='utf-8') as f:
            rc = subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=ROOT)
        say(f'verify {name} exit {rc}')
    say('battery done')
    return 0


if __name__ == '__main__':
    sys.exit(main())
