"""Starts the test server and a client pointed at it (docs/test-server.md): no antprox, no Net-7.

    python tools/testserver/run.py build                     cmake configure + build (Release; x64 on Windows)
    python tools/testserver/run.py selftest [--scenario S] [--python]
                                                             the server alone against a scripted client (no game):
                                                             testserver_selftest twice in lock-step (--pace manual),
                                                             the two server logs compared with their time column
    python tools/testserver/run.py run --scenario S --instance NAME [--retail] [--seconds N] [--shots N,M] [-- ARGS]
                                                             one client, no input (e2e.py --testserver S drives one)

The scenario S is a file, or a name under tools/testserver/scenarios (S.ini). start() is what e2e.py --testserver
calls in place of clientrun.start_antprox, with the same result: (the server's Popen, the client's PID, start time).
The server picks its own loopback address (a random one of 127.100-254.x.y, so no finished run's client knows it)
and writes it to <out>/testserver.ready (macOS has 127.0.0.1 alone: that address, one server at a time), and takes the game's datagrams and connections from the client it was told
of only (others are refused and named in testserver.out); the client gets it through the d3d8shot proxy's detnet layer
(DETNET_SERVER and the ports in its environment; tools/harness/detnet.c), so nothing on disk is changed. The
server's log of every message is <out>/testserver.log ('antprox' as e2e's event source), its console
<out>/testserver.out.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'tools', 'harness'))
sys.path.insert(0, HERE)
import builds           # noqa: E402
import conv_variant     # noqa: E402
EXE = builds.testserver_exe()
KEY = os.path.join(HERE, 'keys', 'test_rsa.ini')
CMAKE_CANDIDATES = (
    r'C:\Program Files\Microsoft Visual Studio\18\Enterprise\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe',
    r'C:\Program Files\Microsoft Visual Studio\2022\Enterprise\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe',
)


CONV_DIR = os.path.join(REPO, '.work', 'testserver', 'conv')
VARIANT_DIR = os.path.join(REPO, '.work', 'testserver', 'variant')


def conversation_file(name):
    """A recorded conversation (docs/test-server.md section 12): .work/testserver/conv/NAME.conv, else the store's
    inputs/conversations/NAME.conv. A variant of one (scenarios/NAME.variant, conv_variant.py) is made from its base
    into .work/testserver/variant/NAME.conv."""
    variant = conv_variant.variant_path(name)
    if variant:
        try:
            base = conv_variant.load(variant)['base']
            base_file = conversation_file(base)
            with MadeOnce('variant'):       # parallel runs (detrun --parallel) would replace the file at once
                return conv_variant.build(variant, base_file, os.path.join(VARIANT_DIR, name + '.conv'))
        except conv_variant.VariantError as e:
            raise SystemExit(f'{name}: the variant is refused: {e}') from None
    local = os.path.join(CONV_DIR, name + '.conv')
    if os.path.isfile(local):
        return local
    import machine
    store = os.path.join(machine.get('baselines'), 'inputs', 'conversations', name + '.conv')
    if os.path.isfile(store):
        return store
    raise SystemExit(f'{name}: no recorded conversation ({local} or {store}; conv_from_antprox.py makes one)')


def joined_scenario(name, base_file, more):
    """.work/testserver/scenarios/NAME.ini: the scenario file base_file with the sections more after it."""
    out = os.path.join(REPO, '.work', 'testserver', 'scenarios', name + '.ini')
    with open(base_file, encoding='utf-8') as f:
        text = f.read().rstrip('\n') + '\n\n' + more
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with MadeOnce('scenario'):      # parallel runs would replace the file under each other
        if not os.path.isfile(out) or open(out, encoding='utf-8').read() != text:
            tmp = f'{out}.{os.getpid()}.tmp'
            with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
            os.replace(tmp, out)
    return out


def scenario_path(s):
    if os.path.isfile(s):
        return os.path.abspath(s)
    if '/' in s:
        # BASE/CONV: the scenario BASE with the recorded conversation CONV on its sector, written to .work
        base, conv = s.split('/', 1)
        return joined_scenario(f'{base}-{conv}', scenario_path(base),
                               '[Conversation]\nFile=' + conversation_file(conv).replace('\\', '/') + '\n')
    if '+' in s:
        # BASE+LINE: the scenario BASE on the bad line LINE (scenarios/LINE.line, a [Line] section; line.py)
        base, name = s.split('+', 1)
        line = os.path.join(HERE, 'scenarios', name + '.line')
        if not os.path.isfile(line):
            raise SystemExit(f'{s}: no such line ({line})')
        with open(line, encoding='utf-8') as f:
            return joined_scenario(s, scenario_path(base), f.read())
    p = os.path.join(HERE, 'scenarios', s if s.endswith('.ini') else s + '.ini')
    if not os.path.isfile(p):
        raise SystemExit(f'{s}: no such scenario (a file, or a name in {os.path.join(HERE, "scenarios")})')
    return p


def fault_sections(scenario, names='keyfault|silent'):
    """The fault sections of a server scenario, lower case: 'keyfault' (the client gets something broken), 'silent' (it
    gets nothing); 'late' when asked for (names). NAME, a file or BASE/CONV; a name that is no scenario has none (the
    server's start reports it)."""
    s = scenario if os.path.isfile(scenario) else scenario.split('/', 1)[0].split('+', 1)[0]
    p = s if os.path.isfile(s) else os.path.join(HERE, 'scenarios', s if s.lower().endswith('.ini') else s + '.ini')
    if not os.path.isfile(p):
        return set()
    with open(p, encoding='utf-8-sig', errors='replace') as f:
        return {m.lower() for m in re.findall(rf'^\s*\[\s*({names})\s*\]', f.read(), re.M | re.I)}


def is_fault_scenario(scenario):
    """True when the server scenario sends the client something broken or nothing ([KeyFault], [Silent]:
    docs/test-server.md). Such a scenario is for a client pointed straight at this server: never behind a front
    (antprox) or with --live."""
    return bool(fault_sections(scenario))


def read_ready(path):
    return dict(line.strip().split('=', 1) for line in open(path) if '=' in line)


class MadeOnce:
    """A cross-process lock (an atomic mkdir beside REPO's .work/testserver) around making a recorded scenario's files:
    parallel runs in a fresh tree (detrun --parallel) all find a file missing and would write it at once (2026-12-16:
    two of three play1 runs failed on the same .trace.jsonl). The holder makes it; the others wait, then find it made.
    A lock older than STALE seconds is taken over (a holder that died)."""
    STALE = 600

    def __init__(self, name):
        self.dir = os.path.join(REPO, '.work', 'testserver', name + '.making')

    def __enter__(self):
        os.makedirs(os.path.dirname(self.dir), exist_ok=True)
        t0 = time.time()
        while True:
            try:
                os.mkdir(self.dir)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.dir) > self.STALE:
                        os.rmdir(self.dir)
                        continue
                except OSError:
                    pass
                if time.time() - t0 > 2 * self.STALE:
                    raise SystemExit(f'{self.dir}: held for {2 * self.STALE} s; remove it if no run is making files')
                time.sleep(0.5)

    def __exit__(self, *exc):
        try:
            os.rmdir(self.dir)
        except OSError:
            pass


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
    with MadeOnce('world'):
        if os.path.isfile(path):
            return path
        import machine
        capture = os.path.join(machine.get('recordings'), ini.get('World', 'Capture'))
        r = subprocess.run([sys.executable, os.path.join(HERE, 'world_from_trace.py'), capture,
                            '--channel', ini.get('World', 'Channel'), '--out', path], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'the world file {path} could not be made: {r.stdout}{r.stderr}')
    return path


def replay_files(scenario):
    """Generates any missing [RecordingN] File under .work/ from its Capture via replay_from_trace.py (one process at
    a time: MadeOnce)."""
    with MadeOnce('replay'):
        _replay_files(scenario)


def _replay_files(scenario):
    import configparser
    ini = configparser.ConfigParser(strict=False, comment_prefixes=(';', '#'), interpolation=None)
    ini.optionxform = str
    ini.read(scenario_path(scenario))
    recs = None
    for sec in ini.sections():
        if not sec.lower().startswith('recording') or not sec[9:].isdigit():
            continue
        if not ini.has_option(sec, 'File'):
            continue
        path = os.path.join(REPO, ini.get(sec, 'File'))
        if os.path.isfile(path) or not ini.has_option(sec, 'Capture'):
            continue
        if recs is None:
            import machine
            recs = machine.get('recordings')
        cap = ini.get(sec, 'Capture')
        capture = os.path.join(recs, cap)
        name = ini.get(sec, 'Name', fallback=os.path.splitext(cap)[0].replace('\\', '/'))
        argv = [sys.executable, os.path.join(HERE, 'replay_from_trace.py'), capture, '--out', path, '--name', name]
        if ini.has_option(sec, 'AvatarIndex'):
            argv += ['--avatar-index', ini.get(sec, 'AvatarIndex')]
        r = subprocess.run(argv, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'the replay file {path} could not be made: {r.stdout}{r.stderr}')


def start_server(out, scenario, pace='wall', expect_client=False, more=()):
    """The server for one run, its files in out; (Popen, ready dict). Exits if it does not come up in 10 s.
    expect_client: the game's sockets are not read until control(ready, 'client PID') has named the client.
    more: further arguments of the server's (route_run.py: --bind and the ports, where 127.0.0.1 is the only address)."""
    if not os.path.isfile(EXE):
        raise SystemExit(f'{EXE}: missing (python tools/testserver/run.py build)')
    out = os.path.abspath(out)
    world = world_file(scenario)
    replay_files(scenario)
    os.makedirs(out, exist_ok=True)
    ready = os.path.join(out, 'testserver.ready')
    if os.path.exists(ready):
        os.remove(ready)
    server = subprocess.Popen([EXE, '--scenario', scenario_path(scenario), '--key', KEY, '--pace', pace,
                               '--root', REPO, '--log', os.path.join(out, 'testserver.log'), '--ready', ready]
                              + (['--expect-client', '1'] if expect_client else [])
                              + (['--world', world] if world else []) + list(more),
                              cwd=out, stdout=open(os.path.join(out, 'testserver.out'), 'w'), stderr=subprocess.STDOUT)
    end = time.time() + 10
    try:
        while time.time() < end:
            if os.path.exists(ready) and 'control_port' in open(ready).read():
                return server, read_ready(ready)
            if server.poll() is not None:
                break
            time.sleep(0.1)
    except BaseException:       # a signal here: the caller has no server to end yet
        server.kill()
        raise
    server.kill()
    raise SystemExit(f'the test server did not start: {open(os.path.join(out, "testserver.out")).read()}')


def point_client(env, ready):
    """detnet.c's environment: the client's servers are this test server's."""
    env['DETNET_SERVER'] = ready['address']
    env['DETNET_AUTH_PORT'] = ready['auth_port']
    env['DETNET_GLOBAL_PORT'] = ready['global_port']
    env['DETNET_MASTER_PORT'] = ready['master_port']


def start(inst, out, env, args, scenario, stderr=None, front=None):
    """The server and inst's client (already prepared, its d3d8shot proxy in place: use_proxy) with env and the
    client arguments args ('-ENABLE_MESSAGES', ...); (server Popen, client PID, start time). stderr: a file the
    client's stderr goes to (e2e's client-stderr.txt; None: the launch as before, launch_client). The client's Popen
    is server.client (its exit code: e2e's early-exit report).
    front: a function (ready, env) that starts antprox in front of this server and points env's detnet variables at
    it (e2e --front antprox: tools/harness/front.py), its Popen returned; it is server.front. The server then takes
    every connection (no --expect-client, no client named): antprox's sockets and the client's account login are two
    processes, and its one-client guard knows one."""
    if front and is_fault_scenario(scenario):
        raise SystemExit(f'{scenario}: a fault scenario ([KeyFault] / [Silent]) is not run behind a front')
    # the network gate (docs/test-server.md section 9): under the clock layer's virtual clock the server runs on the
    # client's clock (--pace gate) and detnet.c syncs it at the client's first network read after each step;
    # DETNET_GATE=0 keeps the wall pace (the runs before the gate)
    gate = env.get('D3D8SHOT_CLOCK', '').startswith('virtual') and env.get('DETNET_GATE', '1') != '0'
    # no antprox renames retail's mutex here: the instance's copy gets one of its own for this launch, so clients
    # run side by side and no earlier client (or a relaunch of one) can hold it
    inst.own_mutex()
    server, ready = start_server(out, scenario, pace='gate' if gate else 'wall', expect_client=front is None)
    import clientrun
    clientrun.to_job(server)            # the server and the client die with this process, however it ends
    point_client(env, ready)
    server.front = None
    if front:
        try:
            server.front = front(ready, env)       # antprox: repoints DETNET_SERVER, _GLOBAL_PORT, _MASTER_PORT
        except BaseException:
            server.kill()
            raise
    if gate:
        env['DETNET_CONTROL_PORT'] = ready['control_port']      # direct to the server, antprox or not
    argv = [inst.exe, '-PROTOCOL', 'UDP'] + ['-' + a.lstrip('-') for a in args]
    # the harness's last write into the instance is done (own_mutex above): e2e --read-only denies the instance to
    # writers here, just before the client starts (readonly.py, T4)
    before_launch = getattr(inst, 'before_launch', None)
    if before_launch:
        before_launch()
    # the client's first window is not activated (STARTUPINFO SW_SHOWNOACTIVATE) when the proxy keeps the desktop
    # the user's (D3D8SHOT_DESKTOP=off: the later ones, d3d8shot.c Hook_Desktop)
    import deskguard
    flags = deskguard.launch_flags() if env.get('D3D8SHOT_DESKTOP', '').lower() == 'off' else {}
    client = launch_client(argv, inst.dir, env, stderr, flags)
    server.client = client
    clientrun.to_job(client)
    # the server takes the game's datagrams and connections from this process only (#47, client_guard.h); it is named
    # before the client can have opened a socket (not with a front: antprox connects to it as well)
    if front is None:
        control(ready, f'client {client.pid}')
    print(f'test server pid {server.pid} at {ready["address"]}; client pid {client.pid}: {" ".join(argv[1:])}'
          + (f' (mutex {inst.mutex_name})' if inst.mutex_name else '')
          + (f'; antprox pid {server.front.pid} in front' if server.front else ''), flush=True)
    return server, client.pid, time.time()


def launch_client(argv, cwd, env, stderr=None, flags=None):
    """The client's Popen. stderr None: no standard handle given, so none is inherited (bInheritHandles off, no
    STARTF_USESTDHANDLES): retail's and client-exact's launch, unchanged. stderr a file: that file is its stderr and
    its stdin and stdout are NUL; given only stderr, CPython would hand the client duplicates of this process's own
    stdin and stdout (detrun's pipe among them)."""
    std = {} if stderr is None else {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': stderr}
    return subprocess.Popen(argv, cwd=cwd, env=env, **std, **(flags or {}))


def control(ready, line):
    """One line to the server's control port ('advance N', 'time', 'quit'); its answer."""
    import socket
    with socket.create_connection((ready['address'], int(ready['control_port'])), timeout=5) as s:
        s.sendall(line.encode() + b'\n')
        try:
            return s.recv(100).decode().strip()
        except ConnectionResetError:
            if line == 'quit':  # the server exits without answering: a reset is its answer
                return ''
            raise


def cmd_build(_a):
    cmake = shutil.which('cmake') or next((c for c in CMAKE_CANDIDATES if os.path.isfile(c)), None)
    if not cmake:
        raise SystemExit('cmake not found (Visual Studio 2022+ carries one; elsewhere put one on PATH)')
    build = os.path.join(HERE, 'build')
    kind = ['-A', 'x64'] if os.name == 'nt' else ['-DCMAKE_BUILD_TYPE=Release']
    # make takes a --parallel without a number as no limit at all
    jobs = [] if os.name == 'nt' else [os.environ.get('CMAKE_BUILD_PARALLEL_LEVEL') or str(os.cpu_count() or 1)]
    for argv in ([cmake, '-S', HERE, '-B', build] + kind, [cmake, '--build', build, '--config', 'Release', '--parallel'] + jobs):
        r = subprocess.run(argv, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(r.stdout[-3000:] + r.stderr[-3000:])
    builds.write_testserver_stamp()         # what this exe was built from (builds.py: a stale one is refused)
    print(EXE)


def selftest_once(scenario, python=False, playback=False, serverinfo=None, adv_expect=None, auth=None, drop=None, cpp_drop=None,
                  renewal=False, fault=None, master=None, late=None, cpp_late=None, cpp_conv=None, timed=0):
    """One self-test against a fresh server: the C++ one (testserver_selftest) in lock-step with the server under
    --pace manual, or with python the Python one (selftest.py: the account login and the global server only, the
    server under --pace wall); (exit code, run folder)."""
    out = os.path.join(REPO, '.work', 'testserver', 'selftest-' + time.strftime('%H%M%S'))
    n = 1
    while True:     # made here, so that two started at once do not share one
        try:
            os.makedirs(out + ('' if n == 1 else f'-{n}'))
            break
        except FileExistsError:
            n += 1
    out += '' if n == 1 else f'-{n}'
    server, ready = start_server(out, scenario, pace='wall' if python else 'manual')
    try:
        if python:
            r = subprocess.run([sys.executable, os.path.join(HERE, 'selftest.py'), '--ready',
                                os.path.join(out, 'testserver.ready')]
                               + (['--serverinfo', serverinfo] if serverinfo else [])
                               + (['--auth', auth] if auth else []) + (['--drop', drop] if drop else [])
                               + (['--renewal'] if renewal else []) + (['--fault', fault] if fault else [])
                               + (['--master', master] if master else [])
                               + (['--late', str(late)] if late is not None else []))
            control(ready, 'quit')
        else:
            exe = os.path.join(os.path.dirname(EXE), 'testserver_selftest' + os.path.splitext(EXE)[1])
            argv = [exe, '--ready', os.path.join(out, 'testserver.ready')] + (['--playback'] if playback else []) \
                + (['--adv-expect', str(adv_expect)] if adv_expect is not None else []) \
                + (['--drop', cpp_drop] if cpp_drop else []) \
                + (['--late', str(cpp_late)] if cpp_late else []) + (['--conv-adv', cpp_conv] if cpp_conv else []) \
                + (['--timed', str(timed)] if timed else [])
            r = subprocess.run(argv, timeout=120)
        if r.returncode == 0:
            server.wait(10)         # the self-test's 'quit'; a failed one leaves the server to the kill below
    finally:
        if server.poll() is None:
            server.kill()
    return r.returncode, out


# an ADVANCED_POSITIONAL_UPDATE of the synthetic recording: flags 0, GameID 0x40000070, TimeStamp 1000 (the recording's
# CLIENT_SET_TIME of session 2 says 9000 at its start: 8 s behind, as the real ones are 10.4 s), zeros after
ADV_RECORDED = '0000' + '70000040' + 'e8030000' + '00' * 32
ADV_REBASED = 9010          # session 2's CLIENT_SET_TIME clock 9000 at 0 ms, the message at 10 ms


def make_synthetic_playback_scenario(rebase_adv=None, datagrams=None):
    """Creates a self-contained synthetic replay scenario and .replay file under .work/testserver/. rebase_adv /
    datagrams: None leaves the option's key out of the scenario, else its value (0 or 1) is written."""
    import shutil
    d = os.path.join(REPO, '.work', 'testserver', 'selftest-playback')
    os.makedirs(d, exist_ok=True)
    replay_path = os.path.join(d, 'synthetic.replay')
    scn_path = os.path.join(d, 'synthetic' + ''.join(f'-{k}{v}' for k, v in (('adv', rebase_adv), ('dg', datagrams)) if v is not None) + '.ini')
    # CLIENT_SET_TIME: (client_sent=1, server_received=5000, server_sent=5000) and (1, 9000, 9000)
    cst_5000 = '010000008813000088130000'
    cst_9000 = '010000002823000028230000'
    # MESSAGE_STRING(color=5, text="b1"): len=3 (0300), color=05, "b1\0" (623100)
    msg_b1 = '030005623100'
    # SERVER_HANDOFF to 45051: 64B ticket (to_sector=45051 BE = 0000affb at offset 20) + 4 empty counted strings
    ho_45051 = ('00' * 20) + '0000affb' + ('00' * 40) + ('0000' * 4)
    with open(replay_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('avatar 0x40000070 Zanor\ndate date unknown\nkind Net7\nfile synthetic\n')
        f.write('session proxy:1#1 4505 50\n')
        f.write(f'0 s>c 0x0034 CLIENT_SET_TIME {cst_5000}\n')
        f.write(f'40 s>c 0x003a SERVER_HANDOFF {ho_45051}\n')
        f.write('50 s>c 0x001d MESSAGE_STRING 030005613100\n')
        f.write('session proxy:1#2 45051 30000\n')
        f.write(f'0 s>c 0x0034 CLIENT_SET_TIME {cst_9000}\n')
        f.write(f'10 s>c 0x003e ADVANCED_POSITIONAL_UPDATE {ADV_RECORDED}\n')
        f.write(f'20 s>c 0x001d MESSAGE_STRING {msg_b1}\n')
        f.write('5000 s>c 0x001d MESSAGE_STRING 030005623200\n')
    replay_src = open(scenario_path('replay'), encoding='utf-8').read()
    base_head = replay_src.split('[Recording1]')[0]
    if rebase_adv is not None:
        base_head = base_head.replace('[Replay]\n', f'[Replay]\nRebaseAdvTime={rebase_adv}\n', 1)
    if datagrams is not None:
        base_head += f'\n[Log]\nDatagrams={datagrams}\n'
    with open(scn_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(base_head)
        f.write(f'[Recording1]\nFile={replay_path.replace(chr(92), "/")}\n')
    return scn_path


def oversize_serverinfo_check():
    """A [ServerInfo] whose reply would pass 16 KiB (server interface 0.1, section 1) is a startup error."""
    d = os.path.join(REPO, '.work', 'testserver')
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, 'serverinfo_oversize.ini')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('[Scenario]\nName=oversize\n\n[ServerInfo]\nAnswer=1\nPanel.HELP=' + 'a' * 16400 + '\n')
    r = subprocess.run([EXE, '--scenario', path, '--key', KEY], capture_output=True, text=True, timeout=30)
    ok = r.returncode != 0 and 'over 16384' in r.stderr
    print(('ok   ' if ok else 'FAIL: ') + 'oversized ServerInfo: the server refuses to start')
    return 0 if ok else 1


def bad_renewal_options_check():
    """[Renewal] FailFirst out of range, and [Clock] Marks that are not ascending milliseconds, are startup errors."""
    d = os.path.join(REPO, '.work', 'testserver')
    os.makedirs(d, exist_ok=True)
    bad = (('FailFirst', '[Renewal]\nFailFirst=1001\n', 'Renewal.FailFirst'),
           ('FailFirst', '[Renewal]\nFailFirst=-1\n', 'Renewal.FailFirst'),
           ('Marks', '[Clock]\nMarks=5000,1000\n', 'Clock.Marks'),
           ('Marks', '[Clock]\nMarks=1000,1000\n', 'Clock.Marks'),
           ('Marks', '[Clock]\nMarks=10,x\n', 'Clock.Marks'),
           ('Marks', '[Clock]\nMarks=10,,20\n', 'Clock.Marks'),
           ('Marks', '[Clock]\nMarks=1000,\n', 'Clock.Marks'),
           ('Marks', '[Clock]\nMarks=,1000\n', 'Clock.Marks'))
    rc = 0
    for n, (what, text, want) in enumerate(bad):
        path = os.path.join(d, f'renewal_bad{n}.ini')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('[Scenario]\nName=bad\n\n' + text)
        r = subprocess.run([EXE, '--scenario', path, '--key', KEY], capture_output=True, text=True, timeout=30)
        ok = r.returncode != 0 and want in r.stderr
        print(('ok   ' if ok else 'FAIL: ') + f'{text.splitlines()[1]}: the server refuses to start')
        rc |= 0 if ok else 1
    return rc


def refuse_port_taken_check():
    """[AuthLogin] Answer=refuse with the auth port already held: the server refuses to start (another listener
    would answer where the client expects a refusal)."""
    import socket
    holder = socket.socket()
    holder.bind(('127.0.0.1', 0))
    holder.listen(1)
    try:
        r = subprocess.run([EXE, '--scenario', scenario_path('auth_refuse'), '--key', KEY, '--bind', '127.0.0.1',
                            '--auth-port', str(holder.getsockname()[1])], capture_output=True, text=True, timeout=30)
    finally:
        holder.close()
    ok = r.returncode != 0 and 'auth port' in r.stderr and 'already in use' in r.stderr
    print(('ok   ' if ok else 'FAIL: ') + 'refuse with the auth port taken: the server refuses to start')
    return 0 if ok else 1


def scenario_with_log(scenario, datagrams):
    """A copy of the scenario (a name or a file) with [Log] Datagrams=datagrams, under .work/testserver."""
    src = scenario_path(scenario)
    d = os.path.join(REPO, '.work', 'testserver', 'opts')
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, os.path.splitext(os.path.basename(src))[0] + f'-dg{datagrams}.ini')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(open(src, encoding='utf-8').read() + f'\n[Log]\nDatagrams={datagrams}\n')
    return path


def datagram_file_check(out, want, label):
    """datagrams.log of run folder out: absent when want is False; else a datagram line per line, the byte count
    never going down, and (when it says so) a LOGIN (opcode 2) and an ack-only datagram. 0 when as wanted."""
    path = os.path.join(out, 'datagrams.log')
    if not want:
        ok = not os.path.exists(path) and not os.path.exists(os.path.join(out, 'datagrams.txt'))
        print(('ok   ' if ok else 'FAIL: ') + f'{label}: no datagrams.log with the option off')
        return 0 if ok else 1
    import datagrams
    if not os.path.isfile(path):
        print(f'FAIL: {label}: no datagrams.log with the option on')
        return 1
    lines, bad = datagrams.read_datagrams(path)
    ok = not bad and all(b[1] >= a[1] for a, b in zip(lines, lines[1:]))
    print(('ok   ' if ok else 'FAIL: ') + f'{label}: datagrams.log {len(lines)} datagram line(s), {bad} not datagram lines')
    return 0 if ok else 1


def drop_selftest():
    """AUTH-02, master and sector: each drop scenario (drop_master, drop_master_join, drop_sector, drop_sector_refuse, drop_sector_silent, drop_sector_login)
    played twice by testserver_selftest --drop in lock-step; the two server logs compared with their time column."""
    rc = 0
    for mode in ('master', 'master_join', 'sector', 'sector_refuse', 'sector_silent', 'sector_login'):
        outs = []
        for _ in range(2):
            r, out = selftest_once('drop_' + mode, cpp_drop=mode)
            outs.append(out)
            rc = rc or r
        if rc:
            return rc
        rc = subprocess.run([sys.executable, os.path.join(HERE, 'logcmp.py'), outs[0], outs[1], '--time']).returncode
        if rc:
            return rc
    return 0


# the key-exchange fault scenarios and the silent global one (scenarios/NAME.ini; docs/test-server.md)
GLOBAL_FAULTS = tuple(f'keyfault_{f}_{v}' for f in ('mod', 'exp')
                      for v in ('ffffffff', '80000000', '0', '100', '7fffffff')) + ('keyfault_truncated', 'silent_global')


def bad_fault_options_check():
    """A [KeyFault] or [Silent] that would be no fault or an unclear one, or one off the loopback, does not start."""
    d = os.path.join(REPO, '.work', 'testserver')
    os.makedirs(d, exist_ok=True)
    bad = (('[KeyFault]\nModulusLenght=1\n', [], 'KeyFault.'),
           ('[KeyFault]\nModulusLength=-1\n', [], 'KeyFault.'),
           ('[KeyFault]\nModulusLength=0x100000000\n', [], 'KeyFault.'),
           ('[KeyFault]\nClose=1\n', [], 'KeyFault'),
           ('[KeyFault]\nSend=74\n', [], 'KeyFault.Send'),
           ('[Silent]\nConnection=sector\n', [], 'Silent.Connection'),
           ('[Silent]\nConnection=global\n\n[KeyFault]\nSend=1\n', [], 'one fault'),
           ('[KeyFault]\nSend=1\n\n[Drop]\nConnection=global\nOpcode=110\n', [], 'one fault'),
           ('[KeyFault]\nSend=1\n', ['--bind', '0.0.0.0'], 'loopback'),
           ('[Silent]\nConnection=master\n', ['--bind', '192.0.2.1'], 'loopback'),
           ('[KeyFault]\n', [], 'KeyFault'),
           ('[KeyFault]\n\n[Account]\nTicket=t\n', [], 'KeyFault'),
           ('[KeyFault]\nModulusLength=\n', [], 'no value'),
           ('[KeyFault]\nSend=40\nClose=\n', [], 'no value'),
           ('[KeyFault]\nSend=40\nClose=2\n', [], 'KeyFault.Close'),
           ('[KeyFault]\nModulusLength=+1\n', [], 'KeyFault.ModulusLength'),
           ('[Silent]\n', [], 'Silent.Connection'),
           ('[Silent]\nConnection=\n', [], 'no value'),
           ('[Silent]\nConnection=global\nPort=1\n', [], 'Silent.Port'))
    rc = 0
    for n, (text, extra, want) in enumerate(bad):
        path = os.path.join(d, f'fault_bad{n}.ini')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('[Scenario]\nName=bad\n\n' + text)
        try:        # a server that starts runs on: killed at the timeout, and that is this case's failure
            r = subprocess.run([EXE, '--scenario', path, '--key', KEY] + extra, capture_output=True, text=True, timeout=10)
            ok = r.returncode != 0 and want in r.stderr
        except subprocess.TimeoutExpired:
            ok = False
        print(('ok   ' if ok else 'FAIL: ') + f'{" ".join(text.split())} {" ".join(extra)}: the server refuses to start')
        rc |= 0 if ok else 1
    return rc


def cut_label_check():
    """A length field that Send cuts off is not logged as sent."""
    import socket
    rc = 0
    d = os.path.join(REPO, '.work', 'testserver')
    for send, want in ((40, 'exponent length 0xffffffff (not sent), truncated: 40 of 74'),
                       (71, 'exponent length 0xffffffff (partly sent), truncated: 71 of 74'),
                       (73, 'exponent length 0xffffffff, truncated: 73 of 74')):
        path = os.path.join(d, f'fault_cut{send}.ini')
        os.makedirs(d, exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(f'[Scenario]\nName=cut\n\n[KeyFault]\nExponentLength=0xFFFFFFFF\nSend={send}\nClose=1\n')
        out = os.path.join(d, f'selftest-cut{send}-{os.getpid()}-{time.strftime("%H%M%S")}')
        server, ready = start_server(out, path)
        try:
            with socket.create_connection((ready['address'], int(ready['global_port'])), timeout=5) as s:
                while s.recv(4096):
                    pass
            control(ready, 'quit')
            server.wait(10)
        finally:
            if server.poll() is None:
                server.kill()
        with open(os.path.join(out, 'testserver.log'), encoding='utf-8') as f:
            ok = f'global#1 -> keyfault {want} bytes sent' in f.read()
        print(('ok   ' if ok else 'FAIL: ') + f'log, Send={send}: keyfault {want} bytes sent')
        rc |= 0 if ok else 1
    return rc


def fault_selftest():
    rc = 0
    for name in GLOBAL_FAULTS:
        rc2, _ = selftest_once(name, python=True, fault=name)
        rc = rc or rc2
    for scenario, master in (('charselect_two', 'answers'), ('silent_master', 'silent')):
        rc2, _ = selftest_once(scenario, python=True, master=master)
        rc = rc or rc2
    return rc or cut_label_check() or bad_fault_options_check()


LATE_MS = 300


def late_scenario(base, entries, name):
    """A copy of the scenario base with [Late] {entry: ms} appended (none for an empty one), under .work/testserver."""
    d = os.path.join(REPO, '.work', 'testserver', 'opts')
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name + '.ini')
    with open(scenario_path(base) if not os.path.isfile(base) else base, encoding='utf-8') as f:
        text = f.read()
    if entries:
        text += '\n[Late]\n' + ''.join(f'{k}={v}\n' for k, v in entries.items())
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return path


def late_count_check(out, want, label):
    """The log of run folder out has want[point] held, sent and 'meanwhile' lines (UDP points, each saying that acks
    went on), and no other late line."""
    with open(os.path.join(out, 'testserver.log'), encoding='utf-8') as f:
        lines = [l for l in f.read().splitlines() if ' late ' in l]
    got = {p: (sum(f'late {p}: answer held for {LATE_MS} ms' in l for l in lines),
               sum(f'late {p}: answer sent after ' in l for l in lines)) for p in want}
    acked = sum(': meanwhile ' in l and 'acks, keep-alives' in l for l in lines)
    ok = got == {p: (n, n) for p, n in want.items()} and len(lines) == 3 * sum(want.values()) and \
        acked == sum(want.values())
    print(('ok   ' if ok else 'FAIL: ') + f'{label}: held and sent {got}, {acked} with acks meanwhile, {len(lines)} late line(s)')
    return 0 if ok else 1


def late_selftest():
    """[Late] with the C++ client: all six points over the home world and over a recorded world (--world); every
    redirect and sector entry of the synthetic playback (its sector changes); a recorded conversation's entry."""
    every = {p: LATE_MS for p in ('Auth', 'Avatars', 'Ticket', 'Master', 'Handoff', 'Sector')}
    for base in ('late_none', 'jupiter_karen'):
        rc, out = selftest_once(late_scenario(base, every, f'late_all_{base}'), cpp_late=LATE_MS)
        if rc:
            return rc
    rc, out = selftest_once(late_scenario(make_synthetic_playback_scenario(), {'Handoff': LATE_MS, 'Sector': LATE_MS},
                                          'late_playback'), playback=True, adv_expect=1000)
    if rc or late_count_check(out, {'Handoff': 4, 'Sector': 4}, 'playback, every sector change'):
        return rc or 1
    conv = late_scenario('jupiter_karen', {}, 'late_conv')
    with open(conv, 'a', encoding='utf-8', newline='\n') as f:
        f.write('\n[Conversation]\nFile=' + os.path.join(HERE, 'scenarios', 'conv_adv.conv').replace('\\', '/') + '\n')
    rc, out = selftest_once(late_scenario(conv, {'Sector': LATE_MS}, 'late_conv_held'), cpp_conv='off')
    return rc or late_count_check(out, {'Sector': 1}, "a recorded conversation's entry")


def bad_adv_time_late_check():
    """[Replay] AdvTimeLate that is no number of ms from 0 to 10000, or without what it changes, does not start."""
    d = os.path.join(REPO, '.work', 'testserver')
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, 'bad-adv-late.ini')
    conv = '[Conversation]\nFile=' + os.path.join(HERE, 'scenarios', 'conv_adv.conv').replace('\\', '/') + '\n'
    bad = [(conv + f'[Replay]\nRebaseAdvTime=1\nAdvTimeLate={v}\n', 'is not 0 to 10000 ms')
           for v in ('-1', '10001', '200ms', '1.5', '999999')]
    bad += [(conv + '[Replay]\nAdvTimeLate=200\n', 'needs RebaseAdvTime=1'),
            ('[Replay]\nRebaseAdvTime=1\nAdvTimeLate=200\n', 'and a [Conversation]')]
    need = 'needs a [Conversation], and no RebaseAdvTime'
    noclock = os.path.join(d, 'no-clock.conv')
    with open(noclock, 'w', encoding='utf-8', newline='\n') as f:
        f.write('conv 1\nsession a 1070\n0 c>s 0x0002 LOGIN 01\n')
    wrong = os.path.join(d, 'wrong-clock.conv')
    with open(os.path.join(HERE, 'scenarios', 'conv_adv.conv'), encoding='utf-8') as f:
        text = f.read()
    with open(wrong, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text.replace('# clock proxy#1 4998', '# clock proxy#1 498'))
    bad += [('[Replay]\nShiftAdvTime=1\n', need), (conv + '[Replay]\nShiftAdvTime=1\nRebaseAdvTime=1\n', need),
            ('[Conversation]\nFile=' + noclock.replace('\\', '/') + '\n[Replay]\nShiftAdvTime=1\n', "no '# clock' line"),
            ('[Conversation]\nFile=' + wrong.replace('\\', '/') + '\n[Replay]\nShiftAdvTime=1\n', '-4500 ms from')]
    once = 'once, in the first [Replay]'
    bad += [(conv + '[Replay]\nRebaseAdvTime=1\n' + text, once)
            for text in ('AdvTimeLate=\n', 'AdvTimeLate\n', 'AdvTimeLate=;200\n', 'AdvTimeLate=200\nadvtimelate=300\n',
                         '\n[Replay]\nAdvTimeLate=200\n', '\n[Log]\nAdvTimeLate=200\n')]
    for text, want in bad:
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('[Scenario]\nName=bad\n\n' + text)
        try:        # a server that starts runs on: killed at the timeout, and that is this case's failure
            r = subprocess.run([EXE, '--scenario', path, '--key', KEY], capture_output=True, text=True, timeout=10)
            ok = r.returncode != 0 and want in r.stderr
        except subprocess.TimeoutExpired:
            ok = False
        if not ok:
            print(f'FAIL: a bad AdvTimeLate was not refused with "{want}"')
            return 1
    print(f'ok: {len(bad)} bad AdvTimeLate scenarios refused')
    return 0


def bad_late_options_check():
    """A [Late] that holds nothing or is unclear, one beside a fault, and one under --pace gate, do not start."""
    d = os.path.join(REPO, '.work', 'testserver')
    os.makedirs(d, exist_ok=True)
    bad = (('[Late]\n', [], 'Late: no Auth'),
           ('[Late]\n\n[Account]\nTicket=t\n', [], 'Late: no Auth'),
           ('[Late]\nAuth=\n', [], 'no value'),
           ('[Late]\nAuth\n', [], 'no value'),
           ('[Late]\nSektor=100\n', [], 'Late.Sektor'),
           ('[Late]\nAuth=0\n', [], 'Late.Auth'),
           ('[Late]\nAvatars=120001\n', [], 'Late.Avatars'),
           ('[Late]\nTicket=-1\n', [], 'Late.Ticket'),
           ('[Late]\nMaster=1.5\n', [], 'Late.Master'),
           ('[Late]\nHandoff=0x10\n', [], 'Late.Handoff'),
           ('[Late]\nSector=8s\n', [], 'Late.Sector'),
           ('[Late]\nSector=1\n\n[KeyFault]\nSend=1\n', [], 'not both'),
           ('[Late]\nSector=1\n\n[Silent]\nConnection=global\n', [], 'not both'),
           ('[Late]\nSector=1\n\n[Drop]\nConnection=global\nOpcode=110\n', [], 'not both'),
           ('[Late]\nSector=1\n', ['--pace', 'gate'], '--pace gate'))
    rc = 0
    for n, (text, extra, want) in enumerate(bad):
        path = os.path.join(d, f'late_bad{n}.ini')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('[Scenario]\nName=bad\n\n' + text)
        try:        # a server that starts runs on: killed at the timeout, and that is this case's failure
            r = subprocess.run([EXE, '--scenario', path, '--key', KEY] + extra, capture_output=True, text=True, timeout=10)
            ok = r.returncode != 0 and want in r.stderr
        except subprocess.TimeoutExpired:
            ok = False
        print(('ok   ' if ok else 'FAIL: ') + f'{" ".join(text.split())} {" ".join(extra)}: the server refuses to start')
        rc |= 0 if ok else 1
    return rc


def timed_scenario(lines, name):
    """jupiter_karen with a made-up world in place of the recorded one: an empty entry (LOGIN, START), then lines."""
    d = os.path.join(REPO, '.work', 'testserver', 'opts')
    os.makedirs(d, exist_ok=True)
    world, path = os.path.join(d, name + '.world'), os.path.join(d, name + '.ini')
    with open(world, 'w', encoding='utf-8', newline='\n') as f:
        f.write('c>s 0x0002 LOGIN 00\ns>c 0x0005 START 01000000\n' + ''.join(l + '\n' for l in lines))
    with open(scenario_path('jupiter_karen'), encoding='utf-8') as f:
        text, n = re.subn(r'(?ms)^\[World\]\n.*?(?=^\[)', lambda _: f'[World]\nFile={world}\n\n', f.read())
    if n != 1:
        raise SystemExit('jupiter_karen.ini: no [World] section to replace')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return path, world


def ports_selftest():
    """--pace gate, the counts per client port: a UDP socket that starts a second session goes on counting (the 2002
    client keeps one socket), a port that comes back with another socket, UDP or TCP, starts again, at what that one was sent."""
    import socket
    import struct
    out = os.path.join(REPO, '.work', 'testserver', f'selftest-ports-{os.getpid()}-{time.strftime("%H%M%S")}')
    server, ready = start_server(out, 'charselect_two', pace='gate')
    host, ctl, bad, t, sent = ready['address'], None, [], 0, 0

    def udp(port=0):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(('127.0.0.1', port))
        return s

    def tcp(port=0):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('hh' if os.name == 'nt' else 'ii', 1, 0))  # no TIME_WAIT
        s.bind(('127.0.0.1', port))
        s.settimeout(5)
        s.connect((host, int(ready['global_port'])))
        return s

    def sync():
        nonlocal t
        t += 1000
        ctl.sendall(f'sync {t} {sent}\n'.encode())
        line = b''
        while not line.endswith(b'\n'):
            line += ctl.recv(4096)
        return {m[0]: int(m[1]) for m in re.findall(r'([tu]\d+):(\d+)', line.decode())}

    def stray(s):           # data of no session's: the server answers with a reset
        nonlocal sent
        data = bytes((5, 0x20, 1)) + bytes(29)
        s.sendto(data, (host, 3101))         # main.cpp's master_data_port; the handshake port answers none
        sent += len(data)

    def syn1(s, session, service='master_port'):
        nonlocal sent
        s.sendto(bytes((0, 0x14)) + struct.pack('>H', session), (host, int(ready[service])))
        sent += 4

    def pending(s):         # what the server sent this socket: on loopback it is there once the sync is answered
        s.setblocking(False)
        n = 0
        try:
            while True:
                n += len(s.recv(4096))
        except BlockingIOError:
            return n

    def expect(what, got, want):
        if got != want or not want:
            bad.append(what)
        print(('ok   ' if got == want and want else 'FAIL: ') + f'ports: {what}: the server counts {got}, {want} arrived')

    try:
        ctl = socket.create_connection((host, int(ready['control_port'])), timeout=10)
        a = udp()
        port = a.getsockname()[1]
        syn1(a, 0x1001)
        n = sync().get(f'u{port}', 0)
        first = pending(a)
        expect('a UDP socket', n, first)
        syn1(a, 0x1002)
        n = sync().get(f'u{port}', 0)
        both = first + pending(a)
        expect('its second session', n, both)
        if both <= first:
            bad.append('the second session was not answered')
        a.close()
        time.sleep(0.02)        # Windows tells two sockets apart by the time they were bound
        b = udp(port)
        syn1(b, 0x1003)
        n = sync().get(f'u{port}', 0)
        got = pending(b)
        expect('the same UDP port, another socket', n, got)
        n = sync().get(f'u{port}', 0)
        expect('the same UDP port a second later', n, got + pending(b))
        b.close()
        time.sleep(0.02)
        e = udp(port)
        stray(e)                # answered before the new socket's SYN1 is read: the master is served before the sector
        syn1(e, 0x1004, 'sector_port')
        n = sync().get(f'u{port}', 0)
        got = pending(e)
        expect('another socket, sent to before its SYN1 was read', n, got)
        if got <= first:
            bad.append('nothing was sent before the SYN1 was read')
        e.close()
        c = tcp()
        port = c.getsockname()[1]
        time.sleep(0.2)         # accepted inside the next sync; its key goes out at once
        n = sync().get(f't{port}', 0)
        expect('a TCP socket', n, pending(c))
        c.close()
        d = tcp(port)
        time.sleep(0.2)
        n = sync().get(f't{port}', 0)
        expect('the same TCP port, another connection', n, pending(d))
        d.close()
        ctl.sendall(b'quit\n')
        ctl.close()
        server.wait(10)
    finally:
        if server.poll() is None:
            server.kill()
    with open(os.path.join(out, 'testserver.out'), encoding='utf-8', errors='replace') as f:
        said = f.read().count('has another socket: its count starts again')
    if said != 2:
        bad.append(f'{said} lines of another socket, not 2')
    print(f'ports: FAIL: {"; ".join(bad)}' if bad else 'ok: the counts per client port')
    return 1 if bad else 0


def bad_line_options_check():
    """A [Line] that is unclear, without a seed or beside a fault does not start."""
    d = os.path.join(REPO, '.work', 'testserver')
    os.makedirs(d, exist_ok=True)
    rc = 0
    for n, (text, want) in enumerate((
            ('', 'Line: no Seed'), ('Loss=5\n', 'Line: no Seed'), ('Seed=\n', 'no value'), ('Seed=1\nLos=5\n', 'Line.Los'),
            ('Seed=1\nLoss=95\n', 'Line.Loss'), ('Seed=-1\n', 'Line.Seed'), ('Seed=1\nDouble=1.5\n', 'Line.Double'),
            ('Seed=1\nDelay=80-20\n', 'MIN-MAX'), ('Seed=1\nDelay=20-\n', 'Line.Delay'),
            ('Seed=1\nReorder=5\n', 'go together'), ('Seed=1\nReorderBy=50\n', 'go together'),
            ('Seed=1\nDirection=left\n', 'Line.Direction'), ('Seed=1\nHandshake=2\n', 'Line.Handshake'), ('Seed=1\nNumbers=5\n', 'Line.Numbers'),
            ('Seed=1\nNumbers=500\nLength=5000\n', 'Line.Length'), ('Seed=1\nLength=500\n', 'only with Numbers'),
            ('Seed=1\nFault=lose:3\n', 'Line.Fault'), ('Seed=1\nFault=lose-up\n', 'Line.Fault'),
            ('Seed=1\nFault=lose-down:3\n', 'only with Numbers'),
            ('Seed=1\n\n[Late]\nSector=1\n', 'not both'), ('Seed=1\n\n[Silent]\nConnection=global\n', 'not both'),
            ('Seed=1\n\n[KeyFault]\nSend=1\n', 'not both'), ('Seed=1\n\n[Log]\nDatagrams=1\n', 'datagrams.log'),
            ('Seed=1\n\n[Drop]\nConnection=global\nOpcode=110\n', 'not both'))):
        path = os.path.join(d, f'line_bad{n}.ini')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('[Scenario]\nName=bad\n\n[Line]\n' + text)
        try:        # a server that starts runs on: killed at the timeout, and that is this case's failure
            r = subprocess.run([EXE, '--scenario', path, '--key', KEY], capture_output=True, text=True, timeout=10)
            ok = r.returncode != 0 and want in r.stderr
        except subprocess.TimeoutExpired:
            ok = False
        print(('ok   ' if ok else 'FAIL: ') + f'[Line] {" ".join(text.split())}: the server refuses to start')
        rc |= 0 if ok else 1
    return rc


def line_selftest():
    """[Line]: the client's whole path (the C++ self-test, EnB-Next's client connection) holds on a bad line, its handshakes included;
    the settings do what they say, and the same seed does the same twice."""
    from concurrent.futures import ThreadPoolExecutor
    import line
    rc = bad_line_options_check()
    lines = ('line_handshake', 'line_handshake', 'line_3')
    for name in set(lines):     # the files are written before the runs start
        scenario_path('charselect_two+' + name)
    with ThreadPoolExecutor(len(lines)) as pool:
        runs = list(pool.map(lambda name: selftest_once('charselect_two+' + name), lines))
    logs = []
    for name, (code, out) in zip(lines, runs):
        log = line.read(os.path.join(out, 'line.log'))
        logs.append(log)
        counts = line.line_counts(line.line_events(log))
        every = {k: sum(c[k] for c in counts.values()) for k in counts['up']}
        ok = code == 0 and every['lost'] and every['delayed']
        print(('ok   ' if ok else 'FAIL: ') + f'{name}: the self-test\'s client gets through, '
              + ', '.join(f'{v} {k}' for k, v in every.items()))
        rc |= 0 if ok else 1
    same = logs[0] == logs[1]
    print(('ok   ' if same else 'FAIL: ') + 'line_handshake: the same seed, the same line')
    return rc or (0 if same else 1)


def timed_selftest():
    """A world file's timed lines: each once, in order and at its time after each LOGIN, none once the connection is
    gone (the last line is due long after it); bad ones refused."""
    due = (0, 300, 300, 1250, 60000)
    path, _ = timed_scenario([f'@{ms} s>c 0x0007 REMOVE {n:02x}000040' for n, ms in enumerate(due, 1)], 'timed')
    rc, out = selftest_once(path, timed=len(due) - 1)
    if rc:
        return rc
    with open(os.path.join(out, 'testserver.log'), encoding='utf-8') as f:
        log = f.read()
    at, login = [], 0
    for t, d in re.findall(r'(?m)^t=(\d+) #\d+ sector#\d+ (?:<- LOGIN |-> .* REMOVE \(timed, due at (\d+) ms\))', log):
        if d:
            at.append((int(d), int(t) - login))
        else:
            login = int(t)
    ok = [d for d, _ in at] == 2 * list(due[:-1]) and all(0 <= t - d <= 20 for d, t in at)
    print(('ok   ' if ok else 'FAIL: ') + f'timed lines: due and sent, ms after LOGIN: {at}')
    if not ok:
        return 1
    ok = log.count('the timed lines stop: the connection is gone, 1 not sent') == 1 and 'NOT SENT' not in log
    print(('ok   ' if ok else 'FAIL: ') + 'timed lines: one stop line when the client is gone, nothing sent after it')
    if not ok:
        return 1
    path, world = timed_scenario(['@5 s>c 0x0007 REMOVE 00'], 'timed_home')
    r = subprocess.run([EXE, '--scenario', scenario_path('late_none'), '--key', KEY, '--world', world], capture_output=True, text=True, timeout=10)
    ok = r.returncode != 0 and 'does not serve the world file' in r.stderr
    print(('ok   ' if ok else 'FAIL: ') + 'timed lines in a scenario with a home world: the server refuses to start')
    if not ok:
        return 1
    good = '@5 s>c 0x0007 REMOVE 00'
    for n, bad in enumerate((['@ s>c 0x0007 REMOVE 00'], ['@-5 s>c 0x0007 REMOVE 00'], ['@5ms s>c 0x0007 REMOVE 00'],
                             ['@5 c>s 0x0007 REMOVE 00'], ['@6 s>c 0x0007 REMOVE 00', good])):
        path, world = timed_scenario(bad, f'timed_bad{n}')
        try:        # a server that starts runs on: killed at the timeout, and that is this case's failure
            r = subprocess.run([EXE, '--scenario', path, '--key', KEY, '--world', world], capture_output=True, text=True, timeout=10)
            ok = r.returncode != 0 and f':{len(bad) + 2}: a timed line is' in r.stderr
        except subprocess.TimeoutExpired:
            ok = False
        print(('ok   ' if ok else 'FAIL: ') + f'{" / ".join(bad)}: the server refuses to start')
        rc |= 0 if ok else 1
    return rc


def late_python_selftest():
    four = {p: LATE_MS for p in ('Auth', 'Avatars', 'Ticket', 'Master')}
    rc = 0
    for entries, ms, name in ((four, LATE_MS, 'late_py'), ({}, 0, 'late_py_none')):
        rc2, _ = selftest_once(late_scenario('late_none', entries, name), python=True, late=ms)
        rc = rc or rc2
    return rc or bad_late_options_check()


def cmd_selftest(a):
    if a.python:
        rc, out = selftest_once(a.scenario, python=True)
        print('log:', os.path.join(out, 'testserver.log'))
        # /ServerInfo answered, and with renewal off: their own scenarios (the HTTP side only)
        for scenario, mode in (('serverinfo', 'full'), ('serverinfo_norenewal', 'norenewal')):
            rc2, _ = selftest_once(scenario, python=True, serverinfo=mode)
            rc = rc or rc2
        # AUTH-04 and WB-01: [Renewal] FailFirst, [Clock] Marks, ServerInfo's @SERVER@ and @PANELHOST@, the panel pages and the 127.0.0.1 panel listener (renewal.ini)
        rc2, _ = selftest_once('renewal', python=True, renewal=True)
        rc = rc or rc2 or bad_renewal_options_check()
        # [Log] Datagrams: off writes no file; on writes one (no UDP in this self-test: it is empty or has lines only
        # from the HTTP-free global server, none here) and the join tool runs on it
        rc3, out_off = selftest_once(a.scenario, python=True)
        rc4, out_on = selftest_once(scenario_with_log(a.scenario, 1), python=True)
        rc = rc or rc3 or rc4 or datagram_file_check(out_off, False, 'python selftest') or \
            datagram_file_check(out_on, True, 'python selftest')
        if not rc:
            import datagrams
            total, unmatched, bad, _, _ = datagrams.join(out_on)
            print(f'ok   join on the python self-test run: {total} datagram(s), {unmatched} unmatched, {bad} bad')
        # AUTH-01: each failure answer of /AuthLogin, and the raw request log (scenarios auth_ANSWER.ini)
        for answer in ('raw', 'valid_false', 'valid_false_code', 'valid_false_reason', 'http500', 'no_valid', 'refuse', 'hang', 'redirect302'):
            rc2, _ = selftest_once('auth_' + answer, python=True, auth=answer)
            rc = rc or rc2
        # AUTH-02: the global connection dropped after a message, then the reconnect (scenarios drop_global*.ini)
        for mode in ('global', 'global_refuse', 'global_silent', 'global_connect'):
            rc2, _ = selftest_once('drop_' + mode, python=True, drop=mode)
            rc = rc or rc2
        return rc or fault_selftest() or late_python_selftest() or oversize_serverinfo_check() or refuse_port_taken_check()
    if a.playback:
        rc = playback_options_selftest()
        return rc or conv_adv_selftest() or bad_adv_time_late_check() or (baseline_check(a.baseline_exe) if a.baseline_exe else 0)
    scenario = a.scenario
    # twice, and the two server logs compared with their time column: the server's own determinism
    rc1, out1 = selftest_once(scenario)
    rc2, out2 = selftest_once(scenario)
    print('logs:', out1, out2)
    if rc1 or rc2:
        return rc1 or rc2
    rc = subprocess.run([sys.executable, os.path.join(HERE, 'logcmp.py'), out1, out2, '--time']).returncode
    # [Log] Datagrams=1 on this scenario: the server log the same as with it off, datagrams.log there (a LOGIN, acks)
    rc3, out3 = selftest_once(scenario_with_log(scenario, 1))
    if rc3:
        return rc3
    rc = rc or subprocess.run([sys.executable, os.path.join(HERE, 'logcmp.py'), out1, out3, '--time']).returncode
    rc = rc or datagram_file_check(out1, False, 'selftest') or datagram_file_check(out3, True, 'selftest')
    if not rc:
        import datagrams
        lines, _ = datagrams.read_datagrams(os.path.join(out3, 'datagrams.log'))
        has_login = any('2' in d[4].split(',') for d in lines)
        has_ack = any(d[3] == 1 for d in lines)
        print(('ok   ' if has_login and has_ack else 'FAIL: ') + 'selftest: datagrams.log has a LOGIN datagram and ack-only ones')
        rc = 0 if has_login and has_ack else 1
    return rc or drop_selftest() or late_selftest() or timed_selftest() or ports_selftest() or line_selftest()


def baseline_check(baseline_exe):
    """Off = what origin/main's server does: the self-test scenario and the synthetic playback (the options' keys
    absent) run against baseline_exe (a build of origin/main's tools/testserver, its testserver_selftest.exe beside
    it) and against this build; every message of both logs, payloads in hex (all the bytes the server reads and
    writes), must be the same (logcmp --time). 0 when they are."""
    global EXE
    mine = EXE
    rc = 0
    try:
        for label, scenario, playback in (('selftest', 'jupiter_karen', False),
                                          ('playback', make_synthetic_playback_scenario(), True)):
            outs = []
            for exe in (baseline_exe, mine):
                EXE = exe
                r, out = selftest_once(scenario, playback=playback)
                if r:
                    print(f'FAIL: baseline check, {label}: {exe} exit {r}')
                    return r
                outs.append(out)
            r = subprocess.run([sys.executable, os.path.join(HERE, 'logcmp.py'), outs[0], outs[1], '--time']).returncode
            print(('ok   ' if r == 0 else 'FAIL: ') + f'baseline check, {label}: the log of {baseline_exe} and of this build')
            rc = rc or r
    finally:
        EXE = mine
    return rc


def conv_adv_selftest():
    """The live conversation fixture (scenarios/conv_adv.conv: an ADV before the entry's CLIENT_SET_TIME, one after, one
    after START): with RebaseAdvTime=1 the first goes as recorded, the others are re-based; off: all as recorded;
    late: AdvTimeLate=200 beside it, 200 ms less; shift: ShiftAdvTime=1, each as far from the clock as recorded."""
    d = os.path.join(REPO, '.work', 'testserver', 'opts')
    os.makedirs(d, exist_ok=True)
    base = open(scenario_path('jupiter_karen'), encoding='utf-8').read().rstrip('\n')
    rc = 0
    for mode, key in (('on', '1'), ('off', None), ('late', '1\nAdvTimeLate=200'), ('shift', '0\nShiftAdvTime=1')):
        path = os.path.join(d, f'conv_adv_{mode}.ini')
        text = base + '\n\n[Conversation]\nFile=' + os.path.join(HERE, 'scenarios', 'conv_adv.conv').replace('\\', '/') + '\n'
        if key is not None:
            text += f'\n[Replay]\nRebaseAdvTime={key}\n'
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        out = os.path.join(REPO, '.work', 'testserver', f'selftest-convadv-{mode}')
        shutil.rmtree(out, ignore_errors=True)
        server, ready = start_server(out, path, pace='manual')
        try:
            exe = os.path.join(os.path.dirname(EXE), 'testserver_selftest' + os.path.splitext(EXE)[1])
            r = subprocess.run([exe, '--ready', os.path.join(out, 'testserver.ready'), '--conv-adv', mode], timeout=120)
            if r.returncode == 0:
                server.wait(10)
        finally:
            if server.poll() is None:
                server.kill()
        rc = rc or r.returncode
    return rc


def playback_options_selftest():
    """The synthetic playback, with the options off (keys absent, then both 0: the logs the same), then
    RebaseAdvTime=1 + Datagrams=1 (the ADV's TimeStamp on the CLIENT_SET_TIME clock, the datagram file the same in
    two runs)."""
    def pair(scenario, adv):
        r1, o1 = selftest_once(scenario, playback=True, adv_expect=adv)
        r2, o2 = selftest_once(scenario, playback=True, adv_expect=adv)
        print('logs:', o1, o2)
        if r1 or r2:
            return r1 or r2, o1, o2
        return subprocess.run([sys.executable, os.path.join(HERE, 'logcmp.py'), o1, o2, '--time']).returncode, o1, o2
    rc, off1, _ = pair(make_synthetic_playback_scenario(), 1000)          # the recorded TimeStamp kept
    rc = rc or datagram_file_check(off1, False, 'playback, options absent')
    if rc:
        return rc
    zero = make_synthetic_playback_scenario(rebase_adv=0, datagrams=0)
    r0, off0 = selftest_once(zero, playback=True, adv_expect=1000)
    if r0:
        return r0
    rc = subprocess.run([sys.executable, os.path.join(HERE, 'logcmp.py'), off1, off0, '--time']).returncode
    rc = rc or datagram_file_check(off0, False, 'playback, options 0')
    if rc:
        return rc
    rc, on1, on2 = pair(make_synthetic_playback_scenario(rebase_adv=1, datagrams=1), ADV_REBASED)
    rc = rc or datagram_file_check(on1, True, 'playback, options on') or datagram_file_check(on2, True, 'playback, options on')
    if not rc:
        same = open(os.path.join(on1, 'datagrams.log'), 'rb').read() == open(os.path.join(on2, 'datagrams.log'), 'rb').read()
        note = 'RebaseAdvTime=1' in open(os.path.join(on1, 'testserver.log'), encoding='utf-8').read()
        quiet = 'RebaseAdvTime' not in open(os.path.join(off1, 'testserver.log'), encoding='utf-8').read()
        print(('ok   ' if same else 'FAIL: ') + 'playback: datagrams.log the same in two runs')
        print(('ok   ' if note and quiet else 'FAIL: ') + 'playback: the RebaseAdvTime note line only with the option on')
        rc = 0 if same and note and quiet else 1
    return rc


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
    s.add_argument('--playback', action='store_true', help='run the synthetic playback self-test')
    s.add_argument('--baseline-exe', help="with --playback: origin/main's testserver.exe: its logs must equal this build's with the options off")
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
