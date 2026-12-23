"""Runs the ORIGINAL VIDTEST.EXE on the host and saves its frames: the M2 reference (M2.1, D48).

    python tools/harness/run_reference.py build [--pool 1]     # d3d8shot.c -> build/d3d8shot/d3d8.dll (VC6 VM)
    python tools/harness/run_reference.py build-log [--pool 1] # the log-only proxy -> build/d3d8log/d3d8.dll
    python tools/harness/run_reference.py run [--every 50] [--frames 1,30] [--max 120] [--timeout 300]
                                              [--dump 500,900] [--out DIR] [--exe PATH]
                                              [-- extra VIDTEST arguments]

`run` copies the EBCONFIG install folder to build/programs/vidtest/ref_ebconfig/ (once; the
original writes results.ini into its own folder, so it never runs in the install), puts
build/d3d8shot/d3d8.dll beside the copy's VIDTEST.EXE and starts it there with
`-resx 640 -resy 480 -depth 32 -windowed 1` unless other arguments are given. d3d8.dll is a proxy
(tools/harness/d3d8shot.c): it passes everything to the system's d3d8.dll and copies the program's
own back buffer at the chosen Present calls; no screen grab. It also logs the program's CreateFileA
calls. VIDTEST ends by itself when its tests are done (exit 1, results.ini written); after
--timeout seconds the script posts WM_CLOSE (exit -3). Output in build/programs/vidtest/ref/:
d3d8shot.log, frame_NNNNN.bmp and .png, results.ini (a copy), and run.txt (exit code, time).

--dump F,... also writes every indexed draw call of those frames (vertices, indices, transforms,
textures) to draws_NNNNN.bin (d3d8shot.c; read it with tools/harness/drawdump.py). --out DIR writes
the output there instead of build/programs/vidtest/ref/ (the reference frames stay). --exe PATH runs
another D3D8 program the same way, e.g. our build/programs/vidtest/vidtest.exe: it is copied with the
proxy into DIR/proxy_run/ and started there (its working directory; give it -nomsgbox).
"""
import argparse
import ctypes
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import machine                  # noqa: E402  (retail_install: ENB_RETAIL_INSTALL, the machine config, the default)
sys.path.insert(0, machine.enb('tools', 'vc6'))      # VC6 builds the proxy (the EnB tree's tools)
INSTALL = os.path.join(machine.get('retail_install'), 'EBCONFIG')
OUT = machine.enb('build', 'programs', 'vidtest')     # the reconstruction's vidtest folder
DLL_DIR = os.path.join(REPO, 'build', 'd3d8shot')

# test_detclock_modules.py's probe (built with the proxy, kept apart from its sources and so from its identity in
# builds.py): modprobe.exe, a D3D8 program, and modprobe_dll.dll, the second module beside it
PROBE_SOURCES = ('modprobe.c', 'modprobe_dll.c')
PROBE_DIR = os.path.join(DLL_DIR, 'probe')
SOURCES = ('d3d8shot.c', 'd3d8shot_ui.c', 'd3d8shot_state.c', 'd3d8shot_panel.c', 'd3d8shot_panel_guard.h', 'detclock.c', 'detclock.h', 'detnet.c', 'fpuwatch.c', 'fpuwatch.h',
           'creator_path.h', 'd3d8shot_rgba8.h')
# the exports by name: the __stdcall ones mapped to their decorated names, the __cdecl D3D8Shot_Event and D3D8Shot_State
# by their plain names (LINK adds the underscore; '=_D3D8Shot_Event' fails, LNK2001)
DEF = ('LIBRARY d3d8\r\nEXPORTS\r\n    Direct3DCreate8=_Direct3DCreate8@4\r\n    D3d8shot_Frame=_D3d8shot_Frame@0\r\n'
       '    D3d8shot_Audio_Item=_D3d8shot_Audio_Item@4\r\n    D3D8Shot_Event\r\n    D3D8Shot_State\r\n')

# The log-only proxy (README.md "The log-only d3d8 proxy"): the same d3d8shot.c compiled with /DD3D8LOG_ONLY, the
# draw log and nothing else, for a native client that loads d3d8.dll itself
LOG_DLL_DIR = os.path.join(REPO, 'build', 'd3d8log')
LOG_DLL = os.path.join(LOG_DLL_DIR, 'd3d8.dll')
LOG_SOURCES = ('d3d8shot.c', 'd3d8shot_rgba8.h')
LOG_DEF = 'LIBRARY d3d8\r\nEXPORTS\r\n    Direct3DCreate8=_Direct3DCreate8@4\r\n    D3D8Log_Frame\r\n'


def build_log(pool):
    import vc6
    import importer as I
    os.makedirs(LOG_DLL_DIR, exist_ok=True)
    if os.path.exists(LOG_DLL):
        os.remove(LOG_DLL)
    for f in LOG_SOURCES:
        shutil.copy(os.path.join(HERE, f), os.path.join(LOG_DLL_DIR, f))
    open(os.path.join(LOG_DLL_DIR, 'd3d8log.def'), 'w', newline='').write(LOG_DEF)

    def go():
        w = vc6.WORK + '\\d3d8log'
        vc6.run_bat([f'if exist "{w}" rmdir /s /q "{w}"', f'mkdir "{w}"'])
        for f in LOG_SOURCES + ('d3d8log.def',):
            vc6.scp(os.path.join(LOG_DLL_DIR, f), vc6.remote(w + '\\' + f))
        # kernel32 alone: a user32, ole32 or wininet call in the log-only build would fail the link
        vc6.run_bat([f'cd /d "{w}"',
                     'cl /nologo /c /MT /O2 /Gy /W3 /DD3D8LOG_ONLY d3d8shot.c > build.log 2>&1',
                     'link /nologo /dll /machine:ix86 /opt:ref /def:d3d8log.def /out:d3d8.dll d3d8shot.obj '
                     'kernel32.lib >> build.log 2>&1',
                     'dumpbin /exports d3d8.dll > exports.txt 2>&1'])
        for f in ('d3d8.dll', 'build.log', 'exports.txt'):
            try:
                vc6.scp(vc6.remote(w + '\\' + f), os.path.join(LOG_DLL_DIR, f))
            except BaseException as e:      # noqa: BLE001 - report what the VM produced
                print(f'{f}: not copied ({e})')
        vc6.ssh(f'cmd /c rmdir /s /q "{w}"', check=False)

    if pool:
        with I.pool_lease(pool):
            go()
    else:
        go()
    print(open(os.path.join(LOG_DLL_DIR, 'build.log'), encoding='latin1').read().strip()[-1500:])
    if not os.path.exists(LOG_DLL):
        raise SystemExit('build-log: no d3d8.dll')


def build(pool):
    import vc6
    import importer as I
    os.makedirs(DLL_DIR, exist_ok=True)
    if os.path.isdir(PROBE_DIR):
        shutil.rmtree(PROBE_DIR)
    for f in SOURCES:                # d3d8shot.c includes d3d8shot_ui.c (the UI query), d3d8shot_state.c, detnet.c, d3d8shot_panel.c
        shutil.copy(os.path.join(HERE, f), os.path.join(DLL_DIR, f))
    open(os.path.join(DLL_DIR, 'd3d8shot.def'), 'w', newline='').write(DEF)
    # the source copies above say what the DLL was built from (builds.py), so a failed build must leave no old DLL
    if os.path.exists(os.path.join(DLL_DIR, 'd3d8.dll')):
        os.remove(os.path.join(DLL_DIR, 'd3d8.dll'))

    def go():
        w = vc6.WORK + '\\d3d8shot'
        vc6.run_bat([f'if exist "{w}" rmdir /s /q "{w}"', f'mkdir "{w}"'])
        for f in SOURCES + ('d3d8shot.def',):
            vc6.scp(os.path.join(DLL_DIR, f), vc6.remote(w + '\\' + f))
        for f in PROBE_SOURCES:
            vc6.scp(os.path.join(HERE, f), vc6.remote(w + '\\' + f))
        vc6.run_bat([f'cd /d "{w}"',
                     'cl /nologo /c /MT /O2 /W3 d3d8shot.c detclock.c fpuwatch.c > build.log 2>&1',
                     'link /nologo /dll /machine:ix86 /def:d3d8shot.def /out:d3d8.dll d3d8shot.obj detclock.obj fpuwatch.obj '
                     'kernel32.lib user32.lib >> build.log 2>&1',
                     'dumpbin /exports d3d8.dll > exports.txt 2>&1',
                     'cl /nologo /MT /O2 /W3 /LD modprobe_dll.c /link /base:0x30000000 /out:modprobe_dll.dll > probe.log 2>&1',
                     'cl /nologo /MT /O2 /W3 modprobe.c user32.lib /link /out:modprobe.exe >> probe.log 2>&1'])
        for f in ('d3d8.dll', 'build.log', 'exports.txt'):
            try:
                vc6.scp(vc6.remote(w + '\\' + f), os.path.join(DLL_DIR, f))
            except BaseException as e:      # noqa: BLE001 - report what the VM produced
                print(f'{f}: not copied ({e})')
        os.makedirs(PROBE_DIR, exist_ok=True)
        for f in ('modprobe.exe', 'modprobe_dll.dll', 'probe.log'):
            try:
                vc6.scp(vc6.remote(w + '\\' + f), os.path.join(PROBE_DIR, f))
            except BaseException as e:      # noqa: BLE001
                print(f'probe {f}: not copied ({e})')
        vc6.ssh(f'cmd /c rmdir /s /q "{w}"', check=False)

    if pool:
        with I.pool_lease(pool):
            go()
    else:
        go()
    print(open(os.path.join(DLL_DIR, 'build.log'), encoding='latin1').read().strip()[-1500:])
    if os.path.exists(os.path.join(DLL_DIR, 'exports.txt')):
        ex = open(os.path.join(DLL_DIR, 'exports.txt'), encoding='latin1').read()
        print('exports Direct3DCreate8:', 'Direct3DCreate8' in ex, ' D3d8shot_Frame:', 'D3d8shot_Frame' in ex,
              ' D3d8shot_Audio_Item:', 'D3d8shot_Audio_Item' in ex,
              ' D3D8Shot_Event:', 'D3D8Shot_Event' in ex, ' D3D8Shot_State:', 'D3D8Shot_State' in ex)


def run(a):
    import bmp2png
    dll = os.path.join(DLL_DIR, 'd3d8.dll')
    if not os.path.exists(dll):
        raise SystemExit('build the proxy first: run_reference.py build')
    ref = os.path.join(OUT, 'ref_ebconfig')
    if not os.path.isdir(ref):
        shutil.copytree(INSTALL, ref)
        print(f'copied {INSTALL} -> {ref}')
    shutil.copy(dll, os.path.join(ref, 'd3d8.dll'))
    res = os.path.join(ref, 'RESULTS.INI')
    before = open(res, 'rb').read() if os.path.exists(res) else None
    dst = os.path.abspath(a.out) if a.out else os.path.join(OUT, 'ref')
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    os.makedirs(dst)
    env = dict(os.environ, D3D8SHOT_DIR=dst, D3D8SHOT_EVERY=str(a.every), D3D8SHOT_FRAMES=a.frames,
               D3D8SHOT_MAX=str(a.max), D3D8SHOT_DUMP=a.dump)
    args = a.extra or ['-resx', '640', '-resy', '480', '-depth', '32', '-windowed', '1']
    exe = os.path.join(ref, 'VIDTEST.EXE')
    if a.exe:
        ref = os.path.join(dst, 'proxy_run')
        os.makedirs(ref)
        exe = os.path.join(ref, os.path.basename(a.exe))
        shutil.copy(a.exe, exe)
        shutil.copy(dll, os.path.join(ref, 'd3d8.dll'))
        res = os.path.join(ref, 'results.ini')
        before = None
        env['ENB_STUB_LOG'] = os.path.join(dst, 'stubs.log')
    t0 = time.time()
    p = subprocess.Popen([exe] + args, cwd=ref, env=env)
    try:
        rc = p.wait(a.timeout)
        how = 'ended by itself'
    except subprocess.TimeoutExpired:
        hwnd = ctypes.windll.user32.FindWindowA(b'VidTestWndClass', None)
        if hwnd:
            ctypes.windll.user32.PostMessageA(hwnd, 0x0010, 0, 0)    # WM_CLOSE, as a user would
        try:
            rc = p.wait(30)
            how = f'closed with WM_CLOSE after {a.timeout} s'
        except subprocess.TimeoutExpired:
            p.kill()
            rc = p.wait()
            how = 'killed'
    rc = ctypes.c_int32(rc).value
    secs = time.time() - t0
    after = open(res, 'rb').read() if os.path.exists(res) else None
    if after is not None:
        shutil.copy(res, os.path.join(dst, 'results.ini'))
    shots = sorted(f for f in os.listdir(dst) if f.endswith('.bmp'))
    for f in shots:
        bmp2png.write_png(os.path.join(dst, f[:-4] + '.png'), *bmp2png.read_bmp(os.path.join(dst, f)))
    summary = (f'{os.path.basename(exe)} {" ".join(args)}: exit code {rc}, {how}, {secs:.1f} s; {len(shots)} frames saved; '
               f'results.ini {"changed" if after != before else "unchanged"}')
    open(os.path.join(dst, 'run.txt'), 'w', newline='\n').write(summary + '\n')
    print(summary)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['build', 'build-log', 'run'])
    ap.add_argument('--pool', type=int, default=1)
    ap.add_argument('--every', type=int, default=50)
    ap.add_argument('--frames', default='1,10,30')
    ap.add_argument('--max', type=int, default=120)
    ap.add_argument('--timeout', type=float, default=300)
    ap.add_argument('--dump', default='', help='frames whose draw calls are dumped (draws_NNNNN.bin)')
    ap.add_argument('--out', help='output folder (default build/programs/vidtest/ref)')
    ap.add_argument('--exe', help='run this program instead of the original VIDTEST.EXE')
    ap.add_argument('extra', nargs='*')
    a = ap.parse_args()
    if a.command == 'build':
        build(a.pool)
    elif a.command == 'build-log':
        build_log(a.pool)
    else:
        run(a)


if __name__ == '__main__':
    main()
