"""Makes a world file for the test server (testserver --world FILE, a scenario's [World] File) from a recorded
session: the messages of one sector connection, in order, one per line:

    s>c 0x0034 CLIENT_SET_TIME 0cb70100bf81cf2cbf81cf2c
    c>s 0x0002 LOGIN 0000...

The server replays the s>c messages after the client's LOGIN up to and with START (its CLIENT_SET_TIME rebuilt to
echo the client's own LOGIN time; the recorded server clock kept, so every recorded time stays consistent).

    python tools/testserver/world_from_trace.py TRACE.jsonl|CAPTURE.pcapng --channel CHANNEL --out FILE

A capture is decoded first with AntaresProxy's n7trace (N7TRACE, else the build under C:\\EnBDevelopment\\AntaresProxy);
the decoded trace is kept beside FILE. The world files hold recorded game data: they stay under .work/, not in git.
Karen's Jupiter entry: --channel "proxy:61469#9" from the store's inputs/captures/session_2026-10-21_111654.pcapng.
"""
import argparse
import json
import os
import subprocess
import sys

N7TRACE = os.environ.get('N7TRACE') or (r'C:\EnBDevelopment\AntaresProxy\src\Harness\Net7Trace.Cli\bin\Debug\net10.0'
                                        r'\n7trace.exe')
DIRS = {'ProxyToClient': 's>c', 'ServerToClient': 's>c', 'ClientToProxy': 'c>s', 'ClientToServer': 'c>s'}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source')
    ap.add_argument('--channel', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    trace = a.source
    if trace.lower().endswith('.pcapng'):
        trace = os.path.splitext(os.path.abspath(a.out))[0] + '.trace.jsonl'
        r = subprocess.run([N7TRACE, 'decode', a.source, '--out', trace], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'n7trace decode failed: {r.stdout[-2000:]}{r.stderr[-2000:]}')
    n = 0
    with open(a.out, 'w', newline='\n') as out:
        out.write(f'# {os.path.basename(a.source)} {a.channel} (tools/testserver/world_from_trace.py)\n')
        for line in open(trace, encoding='utf-8'):
            m = json.loads(line)
            if m['channel'] != a.channel:
                continue
            d = DIRS.get(m['dir'])
            if d is None:
                continue
            out.write(f"{d} {m['op']} {m['name']} {m['data']}\n")
            n += 1
    if not n:
        raise SystemExit(f'{a.channel}: no messages in {trace}')
    print(f'{n} messages -> {a.out}')


if __name__ == '__main__':
    sys.exit(main())
