"""tests/auxspawn: can the client's shared aux data and packet code serve a server (D307, D308)?

    ENB_VC6_HOSTS=<user>@<ip> python tools/harness/auxspawn.py build [--out DIR]
    python tools/harness/auxspawn.py run [-v] [--out DIR]

build: auxreplay.py's build (the same link) with tests/auxspawn and SHARED.
run: the program's lines; its exit code, 0 only when every check passed. No input, no network.
"""
import argparse
import os
import subprocess

import auxreplay as A

# the other test programs' files it uses: auxreplay's encoder state; udpreplay's empty Process_Packets, which keep
# cpacket.obj, and through it the whole client (with authlogin.dll), out of the packet factory's link
SHARED = [os.path.join('tests', 'auxreplay', 'aux_encoder.h'), os.path.join('tests', 'udpreplay', 'pk_ctor_stubs.cpp')]


def run(exe, verbose):
    os.makedirs(A.WORK, exist_ok=True)
    A.copy_mss32()
    r = subprocess.run([os.path.abspath(exe)] + (['-v'] if verbose else []), cwd=A.WORK, timeout=120,
                       env=dict(os.environ, ENB_STUB_LOG=os.path.join(A.WORK, 'auxspawn.stubs.log')))
    if r.returncode not in (0, 1):
        print(f'auxspawn.exe exited 0x{r.returncode & 0xFFFFFFFF:08X}')
    return r.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['build', 'run'])
    ap.add_argument('--out', default=os.path.join(A.REPO, 'build'))
    ap.add_argument('-v', action='store_true', help='run: the packets in hex')
    a = ap.parse_args()
    if a.cmd == 'build':
        A.build(a.out, False, 'auxspawn', SHARED)
    else:
        raise SystemExit(run(os.path.join(a.out, 'programs', 'auxspawn', 'auxspawn.exe'), a.v))


if __name__ == '__main__':
    main()
