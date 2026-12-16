"""Starts the test server and a client pointed at it (docs/test-server.md): no antprox, no Net-7.

    python tools/testserver/run.py build                     cmake configure + build (Release, x64)
    python tools/testserver/run.py selftest [--scenario S] [--python]
                                                             the server alone against a scripted client (no game):
                                                             testserver_selftest twice in lock-step (--pace manual),
                                                             the two server logs compared with their time column
    python tools/testserver/run.py run --scenario S --instance NAME [--retail] [--seconds N] [--shots N,M] [-- ARGS]
                                                             one client, no input (e2e.py --testserver S drives one)

The scenario S is a file, or a name under tools/testserver/scenarios (S.ini). start() is what e2e.py --testserver
calls in place of clientrun.start_antprox, with the same result: (the server's Popen, the client's PID, start time).
The server picks its own loopback address (127.0.0.2 .. 254, the first where every listener binds, as antprox picks
its) and writes it to <out>/testserver.ready; the client gets it through the d3d8shot proxy's detnet layer
(DETNET_SERVER and the ports in its environment; tools/harness/detnet.c), so nothing on disk is changed. The
server's log of every message is <out>/testserver.log ('antprox' as e2e's event source), its console
<out>/testserver.out.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'tools', 'harness'))
EXE = os.environ.get('TESTSERVER_EXE') or os.path.join(HERE, 'build', 'Release', 'testserver.exe')
KEY = os.path.join(HERE, 'keys', 'test_rsa.ini')
CMAKE_CANDIDATES = (
    r'C:\Program Files\Microsoft Visual Studio\18\Enterprise\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe',
    r'C:\Program Files\Microsoft Visual Studio\2022\Enterprise\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe',
)


def scenario_path(s):
    if os.path.isfile(s):
        return os.path.abspath(s)
    p = os.path.join(HERE, 'scenarios', s if s.endswith('.ini') else s + '.ini')
    if not os.path.isfile(p):
        raise SystemExit(f'{s}: no such scenario (a file, or a name in {os.path.join(HERE, "scenarios")})')
    return p


def read_ready(path):
    return dict(line.strip().split('=', 1) for line in open(path) if '=' in line)


def world_file(scenario):
    """The scenario's [World] File (relative to the repository; under .work/: recorded game data stays out of git),
    made from its Capture (a recording in machine.py's recordings folder) and Channel when missing; or None."""
    import configparser
    ini = configparser.ConfigParser(strict=False, comment_prefixes=(';', '#'), interpolation=None)
    ini.optionxform = str
    ini.read(scenario_path(scenario))
    if not ini.has_option('World', 'File'):
        return None
    path = os.path.join(REPO, ini.get('World', 'File'))
    if not os.path.isfile(path):
        import machine
        capture = os.path.join(machine.get('recordings'), ini.get('World', 'Capture'))
        r = subprocess.run([sys.executable, os.path.join(HERE, 'world_from_trace.py'), capture,
                            '--channel', ini.get('World', 'Channel'), '--out', path], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'the world file {path} could not be made: {r.stdout}{r.stderr}')
    return path


def start_server(out, scenario, pace='wall'):
    """The server for one run, its files in out; (Popen, ready dict). Exits if it does not come up in 10 s."""
    if not os.path.isfile(EXE):
        raise SystemExit(f'{EXE}: missing (python tools/testserver/run.py build)')
    world = world_file(scenario)
    os.makedirs(out, exist_ok=True)
    ready = os.path.join(out, 'testserver.ready')
    if os.path.exists(ready):
        os.remove(ready)
    server = subprocess.Popen([EXE, '--scenario', scenario_path(scenario), '--key', KEY, '--pace', pace,
                               '--log', os.path.join(out, 'testserver.log'), '--ready', ready]
                              + (['--world', world] if world else []),
                              cwd=out, stdout=open(os.path.join(out, 'testserver.out'), 'w'), stderr=subprocess.STDOUT)
    end = time.time() + 10
    while time.time() < end:
        if os.path.exists(ready) and 'control_port' in open(ready).read():
            return server, read_ready(ready)
        if server.poll() is not None:
            break
        time.sleep(0.1)
    server.kill()
    raise SystemExit(f'the test server did not start: {open(os.path.join(out, "testserver.out")).read()}')


def point_client(env, ready):
    """detnet.c's environment: the client's servers are this test server's."""
    env['DETNET_SERVER'] = ready['address']
    env['DETNET_AUTH_PORT'] = ready['auth_port']
    env['DETNET_GLOBAL_PORT'] = ready['global_port']
    env['DETNET_MASTER_PORT'] = ready['master_port']


def start(inst, out, env, args, scenario):
    """The server and inst's client (already prepared, its d3d8shot proxy in place: use_proxy) with env and the
    client arguments args ('-ENABLE_MESSAGES', ...); (server Popen, client PID, start time)."""
    # the network gate (docs/test-server.md section 8): under the clock layer's virtual clock the server runs on the
    # client's clock (--pace gate) and detnet.c syncs it at the client's first network read after each step;
    # DETNET_GATE=0 keeps the wall pace (the runs before the gate)
    gate = env.get('D3D8SHOT_CLOCK', '').startswith('virtual') and env.get('DETNET_GATE', '1') != '0'
    server, ready = start_server(out, scenario, pace='gate' if gate else 'wall')
    point_client(env, ready)
    if gate:
        env['DETNET_CONTROL_PORT'] = ready['control_port']
        # Get_Milliseconds' base from the virtual clock (detnet.c Dn_Ms_Rebase): else the client's own time stamps
        # (LOGIN, REQUEST_TIME) and what it animates by them carry the host's uptime
        env.setdefault('DETNET_MS_REBASE', '1')
    argv = [inst.exe, '-PROTOCOL', 'UDP'] + ['-' + a.lstrip('-') for a in args]
    client = subprocess.Popen(argv, cwd=inst.dir, env=env)
    print(f'test server pid {server.pid} at {ready["address"]}; client pid {client.pid}: {" ".join(argv[1:])}', flush=True)
    return server, client.pid, time.time()


def control(ready, line):
    """One line to the server's control port ('advance N', 'time', 'quit'); its answer."""
    import socket
    with socket.create_connection((ready['address'], int(ready['control_port'])), timeout=5) as s:
        s.sendall(line.encode() + b'\n')
        return s.recv(100).decode().strip()


def cmd_build(_a):
    cmake = shutil.which('cmake') or next((c for c in CMAKE_CANDIDATES if os.path.isfile(c)), None)
    if not cmake:
        raise SystemExit('cmake not found (Visual Studio 2022+ carries one)')
    build = os.path.join(HERE, 'build')
    for argv in ([cmake, '-S', HERE, '-B', build, '-A', 'x64'], [cmake, '--build', build, '--config', 'Release', '--parallel']):
        r = subprocess.run(argv, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(r.stdout[-3000:] + r.stderr[-3000:])
    print(EXE)


def selftest_once(scenario, python=False):
    """One self-test against a fresh server: the C++ one (testserver_selftest) in lock-step with the server under
    --pace manual, or with python the Python one (selftest.py: the account login and the global server only, the
    server under --pace wall); (exit code, run folder)."""
    out = os.path.join(REPO, '.work', 'testserver', 'selftest-' + time.strftime('%H%M%S'))
    n = 1
    while os.path.exists(out + ('' if n == 1 else f'-{n}')):
        n += 1
    out += '' if n == 1 else f'-{n}'
    server, ready = start_server(out, scenario, pace='wall' if python else 'manual')
    try:
        if python:
            r = subprocess.run([sys.executable, os.path.join(HERE, 'selftest.py'), '--ready',
                                os.path.join(out, 'testserver.ready')])
            control(ready, 'quit')
        else:
            exe = os.path.join(os.path.dirname(EXE), 'testserver_selftest.exe')
            r = subprocess.run([exe, '--ready', os.path.join(out, 'testserver.ready')], timeout=120)
        if r.returncode == 0:
            server.wait(10)         # the self-test's 'quit'; a failed one leaves the server to the kill below
    finally:
        if server.poll() is None:
            server.kill()
    return r.returncode, out


def cmd_selftest(a):
    if a.python:
        rc, out = selftest_once(a.scenario, python=True)
        print('log:', os.path.join(out, 'testserver.log'))
        return rc
    # twice, and the two server logs compared with their time column: the server's own determinism
    rc1, out1 = selftest_once(a.scenario)
    rc2, out2 = selftest_once(a.scenario)
    print('logs:', out1, out2)
    if rc1 or rc2:
        return rc1 or rc2
    return subprocess.run([sys.executable, os.path.join(HERE, 'logcmp.py'), out1, out2, '--time']).returncode


def cmd_run(a):
    import clientrun
    inst = clientrun.Inst(a.instance, a.exe, a.retail)
    inst.prepare()
    env = dict(os.environ)
    out = inst.shots_dir('ts-')
    os.makedirs(out, exist_ok=True)
    proxy = inst.use_proxy(env, out, input=True)
    if a.shots:
        env['D3D8SHOT_FRAMES'] = a.shots
    server, pid, t0 = start(inst, out, env, a.args, a.scenario)
    try:
        if inst.retail:
            import threading
            threading.Thread(target=clientrun.click_agree, args=(pid, 60), daemon=True).start()
        end = time.time() + a.seconds
        while time.time() < end and server.poll() is None:
            time.sleep(0.5)
    finally:
        subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True)
        subprocess.run(['taskkill', '/F', '/PID', str(server.pid)], capture_output=True)
        time.sleep(1)
        if os.path.exists(proxy):
            os.remove(proxy)
    clientrun.digest(inst, out)
    if a.shots:
        clientrun.convert_shots(out)
    print('out:', out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('build')
    s = sub.add_parser('selftest')
    s.add_argument('--scenario', default='jupiter_karen')
    s.add_argument('--python', action='store_true', help='the Python self-test (login and global server only)')
    r = sub.add_parser('run')
    r.add_argument('--scenario', required=True)
    r.add_argument('--instance', required=True)
    r.add_argument('--exe')
    r.add_argument('--retail', action='store_true')
    r.add_argument('--seconds', type=int, default=60)
    r.add_argument('--shots')
    r.add_argument('args', nargs='*')
    a = ap.parse_args()
    return {'build': cmd_build, 'selftest': cmd_selftest, 'run': cmd_run}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main() or 0)
