"""One scenario through one native client on macOS and Linux: the client, the test server and e2e.py's own step code.

    python3 tools/harness/route_run.py NAME --client EXE --data DATA --server TESTSERVER --server-scenario INI --out DIR
                                       [--ports A,G,M,S,C] [--files DIR] [--start PROGRAM] [--windows-proof]

It is not a port of e2e.py. Session.run, which carries out and judges every step, is e2e.py's, unchanged; only the start and
the end differ: no instance folder, no proxy DLL, no window handle. It runs one scenario in one client on the real clock,
and only the kinds of step in OPS; it refuses a scenario with any other. The run's folder (DIR/STAMP-NAME) holds what
route_check.py reads; the verdict on a route is that checker's, not this program's.

NAME      a scenario of tools/harness/e2e, as for e2e.py
--data    the game's Data folder, only read
--ports   the server's auth, global, master, sector and control ports (default 5800,5805,5801,5500,5899). Off Windows it
          is bound to 127.0.0.1, and its other data ports are fixed: one server at a time (EnB-Next's testserver_lock.py)
--files   a folder whose files are copied into the client's own folder (tutorial.dat, as an instance has it); none may have
          the name of a file of the client's
--start   off Windows: a program that is started as PROGRAM CLIENT ARGUMENTS and becomes the client (exec: the same
          process), such as a script that keeps it hidden; the run's folder is D3D8SHOT_DIR in its environment. A program
          that starts the client as a child fails the run

Every run has its own copy of the client: the whole NAME.app, or the program and the libraries beside it (a package with
bin/ and lib/ is refused). For the client changes into its program's folder when it starts, reads --files there and writes
there. At the end the system is asked which program ran and in which folder (e2e.log). Another program or folder than the
copy's fails the run, and so does no answer while the client is there; only of a client that had ended nothing is asked
(so a --start program that ends in the moment before that check is not found out; its client is ended all the same).
Start from a clean build: what an earlier client left beside the program is copied with an .app.
Off Windows the client has a process group of its own, and the whole group is ended with the run.

Windows clients belong to e2e.py. --windows-proof runs one here all the same, to compare the two: under clientlock.py,
with the ramp guard and the focus guard as e2e.py has them; without a ramp guard it starts nothing. Retail and
client-exact are refused, as e2e.py refuses them for the native binding.

Off Windows a click outside the client's area is not refused as such (no window to measure): its step times out.

Exit code 0: every step passed. 1: a step, or the end of the run, failed. 2: nothing was run.
A refusal after the run's folder was made (--files, no ramp guard) is a 1 too, with no result file.
"""
import argparse
import contextlib
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import camchan          # noqa: E402
import clientrun        # noqa: E402
import e2e              # noqa: E402
import livequeue        # noqa: E402
import userroots        # noqa: E402

OPS = {'alive', 'click', 'expect-event', 'expect-no', 'face', 'key', 'move', 'pose', 'shot', 'text', 'wait-event',
       'wait-quiet', 'wait-since', 'walk-to'}
SOURCES = {'antprox', 'proxy', 'msg', 'any'}        # those this runner has a log for
PORTS = ('auth', 'global', 'master', 'sector', 'control')
WINDOWS = os.name == 'nt'
EMULATOR = '/run/rosetta/rosetta'       # an x86-64 program in Docker on an ARM Mac: /proc/PID/exe is this for each of them


def refusal(sc):
    """Why SC cannot run here, or None."""
    for st in sc['steps']:
        if st['op'] not in OPS or st.get('presenting') or st.get('frame'):
            return f'{st["line"]}: {st["op"]}: a step this runner does not have (e2e.py does)'
        for src in (st.get('source'), (st.get('until') or {}).get('source')):
            if src and src not in SOURCES:
                return f'{st["line"]}: the source {src}: no such log here'
    for key in ('frames', 'creator_avatar', 'tutorial_fresh', 'expect_crash', 'expected_fail'):
        if sc.get(key):
            return f'{sc["name"]}: {key}: not in this runner'
    return None


def ports(text):
    got = [int(p) for p in text.split(',')]
    if len(got) != len(PORTS) or len(set(got)) != len(got) or not all(0 < p < 65536 for p in got):
        raise argparse.ArgumentTypeError(f'{len(PORTS)} different ports: {",".join(PORTS)}')
    return got


def client_env(base, out, data, tag):
    """The client's environment: BASE without another run's harness keys, then this run's."""
    env = {k: v for k, v in base.items() if not k.startswith(('D3D8SHOT_', 'DETNET_', 'MSS32', 'ENB_'))
           or k in (userroots.BACKBUFFER, userroots.GPU_ADAPTER, 'ENB_STATE_LOG')}
    user, temp, creator = (os.path.join(out, d) for d in ('user', 'temp', 'creator'))
    for folder in (user, temp, creator):
        os.makedirs(folder)
    env.update(ENB_USER_ROOT=user, ENB_TEMP_ROOT=temp, ENB_CREATOR_DIR=creator, D3D8SHOT_CREATOR_DIR=creator,
               ENB_DATA_ROOT=os.path.abspath(data), D3D8SHOT_DIR=out, D3D8SHOT_TITLE_TAG=tag, D3D8SHOT_INPUT='1',
               D3D8SHOT_INPUT_TAG='1', D3D8SHOT_DESKTOP='off', D3D8SHOT_DRAWLOG='1', D3D8SHOT_MAX='20',
               D3D8SHOT_STABLE=e2e.STABLE, D3D8SHOT_TRIGGER=os.path.join(out, 'trigger.txt'), TZ='UTC0')
    env.setdefault('ENB_STATE_LOG', '1-1000000')
    if not WINDOWS:         # no Dock icon, no focus, no sound device
        env.update(SDL_MAC_BACKGROUND_APP='1', SDL_AUDIO_DRIVER='dummy', ALSOFT_DRIVERS='null')
    return env


def bundle_of(exe):
    """The macOS application EXE is the program of (X.app/Contents/MacOS/EXE), or None."""
    folder, app = os.path.dirname(exe), os.path.dirname(os.path.dirname(os.path.dirname(exe)))
    return app if app.endswith('.app') and folder == os.path.join(app, 'Contents', 'MacOS') else None


def executable_files(maps):
    """The files a process has mapped to be executed, from the text of its /proc/PID/maps; one that is only read is none."""
    return list(dict.fromkeys(re.findall(r'(?m)^\S+ ..x. \S+ \S+ \S+ +(/.*)$', maps)))


def running(pid, proc='/proc'):
    """What the system says of the process PID off Windows: (the files of its program, its working folder), or None when it
    says nothing (no such process, no lsof). macOS names the program among the libraries that are mapped with it. So does
    Linux here under EMULATOR, and only there: the emulator comes first, then what is mapped to be executed."""
    if os.path.isdir(os.path.join(proc, 'self')):
        try:
            programs = [os.readlink(f'{proc}/{pid}/exe')]
            if programs[0] == EMULATOR:
                with open(f'{proc}/{pid}/maps', encoding='utf-8', errors='surrogateescape') as f:
                    programs += executable_files(f.read())
            return programs, os.readlink(f'{proc}/{pid}/cwd')
        except OSError:
            return None
    try:
        got = subprocess.run(['lsof', '-a', '-p', str(pid), '-d', 'cwd,txt', '-Ffn'], capture_output=True, timeout=20,
                             encoding='utf-8', errors='surrogateescape', env=dict(os.environ, LC_ALL='en_US.UTF-8'))
    except (OSError, subprocess.TimeoutExpired):
        return None
    kind, programs, folder = '', [], None
    for x in got.stdout.splitlines():
        if x.startswith('f'):
            kind = x[1:]
        elif x.startswith('n') and kind == 'txt':
            programs.append(x[1:])
        elif x.startswith('n') and kind == 'cwd':
            folder = x[1:]
    return (programs, folder) if programs and folder else None


def same(a, b):
    """A and B are one file or folder, however each is spelt (macOS: upper and lower case)."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def end_client(process):
    """Kills the client; off Windows its whole process group, also when the process started has already ended. What was started
    with the client has a second to write its last line (a hidden start's watcher: the program in front at the end)."""
    if WINDOWS:
        if process.poll() is None:
            process.kill()
        return
    try:
        process.kill()
        process.wait(1)
        group_gone(process.pid, 1)
        return
    except (subprocess.TimeoutExpired, RuntimeError):
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:         # macOS: nobody but processes that have ended; group_gone tells
        pass


def group_gone(pid, seconds=10):
    """Waits until the process group PID has no member. Its first process has been waited for before."""
    end = time.monotonic() + seconds
    while True:
        try:
            os.killpg(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:     # as above: they are still to be taken off the list
            pass
        if time.monotonic() > end:
            raise RuntimeError(f'the process group {pid} still has a member after {seconds} s')
        time.sleep(0.05)


class Place:
    """What Session asks of clientrun.Inst: where the client is. A copy in CWD is run. On Windows it is named client.exe,
    because the ramp guard knows a harness client by its name and folder (rampguard.NAMES, is_ours)."""
    base = name = mutex_name = None

    def __init__(self, exe, cwd):
        if not WINDOWS:
            exe = os.path.realpath(exe)         # its libraries lie beside the program, not beside a link to it
        self.exe = self.src_exe = exe
        self.dir = cwd
        self.map = os.path.splitext(exe)[0] + '.map'
        self.log = os.path.join(cwd, 'stubs.log')
        self.app = None if WINDOWS else bundle_of(exe)
        names = [] if self.app else sorted(os.listdir(os.path.dirname(exe)))
        self.exe_dlls = [{'file': f} for f in names if (f.lower().endswith('.dll') if WINDOWS else
                                                       re.search(r'\.(dylib|so(\.\d+)*)$', f))]

    def copy(self):
        """Copies the client into the run and makes DIR the folder it will work in: its program's."""
        if self.app:
            app = os.path.join(self.dir, os.path.basename(self.app))
            shutil.copytree(self.app, app, symlinks=True)
            self.exe = os.path.join(app, os.path.relpath(self.src_exe, self.app))
            self.dir = os.path.dirname(self.exe)
            return
        for name in [d['file'] for d in self.exe_dlls]:
            shutil.copyfile(os.path.join(os.path.dirname(self.src_exe), name), os.path.join(self.dir, name))
        self.exe = os.path.join(self.dir, 'client.exe' if WINDOWS else os.path.basename(self.src_exe))
        shutil.copyfile(self.src_exe, self.exe)
        shutil.copymode(self.src_exe, self.exe)


def load_testserver(exe):
    spec = importlib.util.spec_from_file_location(
        'testserver_run', os.path.join(os.path.dirname(HERE), 'testserver', 'run.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.EXE = os.path.abspath(exe)
    return module


class RouteSession(e2e.Session):
    """e2e.Session with a start and an end of its own; everything between is e2e's."""

    def __init__(self, args, sc):
        # what Session.run reads and this runner does not have
        self.retail = self.read_only = self.virtual = self.clock_virtual = False
        self.sched = self.counter = self.track = self.client_handle = self.db_start = None
        self.audio_proxy = self.audio_observer = self.stderr_not_ours = self.hwnd = self.marker = self.dead = None
        self.a = self.client_proc = self.pid = self.listener = self.presents = self.desk = self.ev = self.gate = None
        self.camera = self.live_queue = self.ramp_guard = None
        self.mark = self.drawn_after = 0
        self.mark_time = 0.0
        self.logged_in, self.gen_before, self.results, self.held, self.shot_frames = False, [], [], set(), {}
        self.short = []
        self.args, self.cp, self.binding, self.messages = args, clientrun, 'native', True
        self.window_tag = clientrun.transitional_tag(args.client)
        self.out = os.path.join(os.path.abspath(args.out), time.strftime(e2e.STAMP) + '-' + sc['name'])
        os.makedirs(self.out)           # never another run's folder
        self.elog = open(os.path.join(self.out, 'e2e.log'), 'w', encoding='utf-8', newline='\n')
        try:
            self._start(args, sc)
        except BaseException:
            self.close()
            raise

    def _start(self, args, sc):
        out = self.out
        self.trigger = os.path.join(out, 'trigger.txt')
        self.stderr_path = os.path.join(out, 'client-stderr.txt')
        release = os.path.join(out, 'release')
        os.makedirs(release)
        self.inst = Place(os.path.abspath(args.client), release)
        self.inst.copy()
        cwd = self.inst.dir
        self.note(f'the client\'s own folder: {cwd}')
        for name in sorted(os.listdir(args.files)) if args.files else ():
            if os.path.lexists(os.path.join(cwd, name)):
                raise SystemExit(f'route_run: --files: {name} is already in the client\'s folder (its own file, '
                                 'or left there by an earlier run: take a clean build): no client started')
            shutil.copyfile(os.path.join(args.files, name), os.path.join(cwd, name))
            self.note(f'file for the client\'s own folder: {name}')
        tag = self.window_tag
        env = client_env(os.environ, out, args.data, tag)
        for line in (userroots.net_profile(env, tag, False, (tag,), native=True)
                     + userroots.display_config(env, tag, False, (tag,), native=True)):
            self.note(line)
        self.net_profile = env[userroots.NET_PROFILE]
        self.live_queue = livequeue.LiveQueue(out)
        env.update(self.live_queue.env())
        self.camera = camchan.CameraChannel(folder=None if WINDOWS else out)
        env.update(self.camera.env())
        self.note(f'route_run.py: {sc["name"]}; exe {self.inst.exe}, sha256 {clientrun._sha256_file(self.inst.exe)}, '
                  f'binding native, out {out}')
        self.note(f'the client\'s system: {sys.platform}')       # route_check.py reads it
        self.note(f'message port {clientrun.message_port(env, out)} (msgport.txt: the client\'s)')
        self.ramp_since = time.time()
        if WINDOWS:
            import rampguard
            rampguard.want(rampguard.ROOT, [out])
            self.ramp_guard = rampguard.ensure(self.note)
            if self.ramp_guard is None:
                raise SystemExit('route_run: no ramp guard: no client started')
        server = load_testserver(args.server)
        more = [] if WINDOWS else ['--bind', '127.0.0.1'] + [
            v for name, port in zip(PORTS, args.ports) for v in (f'--{name}-port', str(port))]
        self.a, ready = server.start_server(out, args.server_scenario, expect_client=True, more=more)
        clientrun.to_job(self.a)
        server.point_client(env, ready)
        flags = {'start_new_session': True}         # its own process group: end_client
        if WINDOWS:
            import deskguard
            import errbox
            flags = deskguard.launch_flags()
            errbox.none()       # as Inst.use_native, which this session does not use
        with open(self.stderr_path, 'wb') as stderr:
            self.client_proc = server.launch_client(
                ([os.path.abspath(args.start)] if args.start else [])
                + [self.inst.exe, '-PROTOCOL', 'UDP', '-HARNESS', '-ENABLE_MESSAGES'], cwd, env, stderr, flags)
        self.pid = self.client_proc.pid
        # the checker counts this line: written here only, once for the client just started
        self.note(f'test server pid {self.a.pid}, client pid {self.pid}, window tag {tag}')
        clientrun.to_job(self.client_proc)
        server.control(ready, f'client {self.pid}')
        self.ev = e2e.Events({'antprox': os.path.join(out, 'testserver.log'), 'stubs': self.inst.log,
                              'proxy': os.path.join(out, 'd3d8shot.log'), 'msg': os.path.join(out, 'messages.log')},
                             log=os.path.join(out, 'events.log'),
                             roots=[('exe', cwd), ('data', os.path.abspath(args.data))])
        self.ev.on_file_events = self._note_file_events
        self.gate = e2e.GateRows(os.path.join(out, 'detnet_gate.txt'))
        if WINDOWS:
            self.desk = deskguard.Watch({self.pid}, self.note, give_back=True).start()
            clientrun.watch_refused(self.pid, self.note)
        self.listener = clientrun.start_listener(self.pid, out, sc['timeout'] + 10)
        self.presents = livequeue.Watcher(self.live_queue.frame, self.ev.now,
                                          lambda: self.client_exit_code() is not None).start()

    def alive(self):
        return self.a.poll() is None and self.client_proc.poll() is None

    def _ui(self):
        return None         # gadgets by gadgets.txt: the lookup knows the 32-bit exe's addresses only

    def close(self):
        """Ends what _start began, however far it came. Every step is tried whatever the others do, and no signal cuts it
        short: no job object ends a server left over here. -> what failed; a result already written then says failed."""
        failed = []

        def step(what, do):
            try:
                do()
            except BaseException as e:      # noqa: BLE001: the steps after it are still to be done
                failed.append(f'{what}: {type(e).__name__}: {e}')
        with quiet():
            step('presents', self._end_presents)        # before the client is ended (Watcher.stop)
            if self.desk:
                step('desktop', lambda: self.note(self.desk.stop()))
            step('client', self._check_client)       # while it is there to be asked
            processes = [(w, p) for w, p in (('client', self.client_proc), ('test server', self.a)) if p is not None]
            if self.client_proc is not None:        # both are told before either is waited for
                step('client exit', self._check_exit)
                step('client kill', lambda: end_client(self.client_proc))
            if self.a is not None:
                step('test server kill', lambda: self.a.poll() is None and self.a.kill())
            for what, process in processes:
                step(f'{what} end', lambda process=process: process.wait(15))
            if self.client_proc is not None and not WINDOWS:
                step('client group', lambda: group_gone(self.client_proc.pid))
            if self.camera:
                step('camera', lambda: self.camera.save(os.path.join(self.out, 'camera.txt')))
                step('camera block', self.camera.close)
            if WINDOWS and self.client_proc is not None:        # as e2e.py: a client restarted by Windows is no child
                step('relaunch guard', lambda: clientrun.guard_relaunch(
                    self.out, log=os.path.join(self.out, 'relaunch_guard.log')))
            step('listener', lambda: clientrun.stop_listener(self.listener))
            if self.ev:
                step('events', self.ev.poll)
                step('loads', lambda: self.note(self.ev.loads.summary()))
                step('events.log', self.ev.close)
            if self.gate:
                step('gate', self.gate.close)
            if self.live_queue:
                step('queue', self.live_queue.close)
            if WINDOWS:
                step('ramp', self._record_ramp)
            step('shots', self._shots_to_png)
            if failed:
                step('result', lambda: self._fail_results(failed))
                step('note', lambda: self.note('CLOSE: failed: ' + '; '.join(failed)))
            step('e2e.log', self.elog.close)
        return failed

    def _check_exit(self):
        """A crash after the last step. No step of OPS lets the client end; an end with 0 is only noted."""
        code = self.client_proc.poll()
        if code:
            raise RuntimeError('the client had ended by itself, ' + (f'by signal {-code}' if code < 0 else f'exit code {code}'))
        if code == 0:
            self.note('the client had ended by itself, exit code 0')

    def _check_client(self):
        """The run is only what it says if the process started is the run's own copy, in its own folder."""
        if self.client_proc is None or WINDOWS:
            return
        got = running(self.pid) if self.client_proc.poll() is None else None
        if got is None:
            if self.client_proc.poll() is None:
                raise RuntimeError('the system does not say which program the client is and in which folder')
            self.note('the folder the client worked in: not known, the client had ended')
            return
        programs, folder = got
        self.note(f'the folder the client worked in: {folder}')
        if programs[0] == EMULATOR:
            self.note(f'the client ran under an emulator: {EMULATOR}')
        if not any(same(self.inst.exe, p) for p in programs):
            raise RuntimeError(f'the process started is {programs[0]}, not {self.inst.exe} (--start: it must exec the client)'
                               + (f'; executable in it: {", ".join(programs[1:])}' if programs[0] == EMULATOR else ''))
        if not same(folder, self.inst.dir):
            raise RuntimeError(f'the client worked in {folder}, not in {self.inst.dir}: --files had no effect')

    def _end_presents(self):
        got = self.presents.stop(self.out) if self.presents else None
        if got and got['first']:
            self.note(f'presents (livequeue.py): {livequeue.measure(got)}, poll at most {got["poll_ms"]} ms')

    def _shots_to_png(self):
        for name in sorted(os.listdir(self.out)):
            if name.endswith('.bmp'):
                import bmp2png
                bmp = os.path.join(self.out, name)
                bmp2png.write_png(bmp[:-4] + '.png', *bmp2png.read_bmp(bmp))
                os.remove(bmp)

    def _fail_results(self, failed):
        """route_check.py reads the result file, not this program's exit code."""
        for res in self.results:
            res.update(passed=False, failure=res.get('failure') or 'the end of the run failed: ' + '; '.join(failed))
            path = os.path.join(self.out, f'result-{res["name"]}.json')
            try:
                with open(path + '.new', 'w', encoding='utf-8') as f:
                    json.dump(res, f, indent=1)
                os.replace(path + '.new', path)
            except OSError:             # a full disk: no result is no pass either
                os.remove(path)
                raise


@contextlib.contextmanager
def quiet():
    """No signal ends this process inside (the main thread's to set; elsewhere none arrives)."""
    before = {}
    if threading.current_thread() is threading.main_thread():
        for name in ('SIGINT', 'SIGTERM', 'SIGHUP'):
            if hasattr(signal, name):
                before[getattr(signal, name)] = signal.signal(getattr(signal, name), signal.SIG_IGN)
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def under_clientlock():
    """Whether the clientlock.py that started this process holds a slot or the whole lock."""
    import clientlock
    p, parent = clientlock.paths(), os.getppid()
    state, owner = clientlock.read_owner(p['owner'])
    if state != 'ok':
        return False
    if owner.get('mode') != 'slots':
        return owner.get('pid') == parent
    return any(v['pid'] == parent for v in clientlock.live_slots(p).values())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('scenario', metavar='NAME')
    for name in ('client', 'data', 'server', 'server-scenario', 'out'):
        ap.add_argument('--' + name, required=True)
    ap.add_argument('--ports', type=ports, default=ports('5800,5805,5801,5500,5899'))
    ap.add_argument('--files')
    ap.add_argument('--start')
    ap.add_argument('--windows-proof', action='store_true')
    args = ap.parse_args(argv)
    args.testserver = args.server_scenario      # Session's texts name the server by it
    try:
        sc = e2e.load(args.scenario)
    except e2e.ScenarioError as e:
        why = str(e)
    else:
        why = refusal(sc)
    if not why and WINDOWS and args.start:
        why = '--start: not on Windows'
    program = os.path.realpath(args.client)
    if not why and not WINDOWS and os.path.basename(os.path.dirname(program)) == 'bin' and os.path.isdir(
            os.path.join(os.path.dirname(os.path.dirname(program)), 'lib')):
        why = f'{program}: a package with bin/ and lib/: give the build\'s own program, its libraries beside it, or an .app'
    if not why and WINDOWS and not args.windows_proof:
        why = 'on Windows the runner is e2e.py (--windows-proof: this one all the same)'
    if not why and WINDOWS and not under_clientlock():
        why = 'start it through clientlock.py --slot'
    if not why and userroots._is_retail_kind(clientrun.window_tag(args.client), False):
        why = 'refused for retail / client-exact (shim-only binaries)'
    if why:
        print(f'route_run: {why}', file=sys.stderr)
        return 2

    def stop(number, _frame):
        raise SystemExit(f'route_run: ended by signal {number}')     # close() still ends the client and the server
    for name in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    session = RouteSession(args, sc)
    try:
        res = session.run(sc)
    finally:
        failed = session.close()
        if failed:
            print(f'route_run: the end of the run failed: {"; ".join(failed)}', file=sys.stderr)
    verdict = 'PASS' if res['passed'] else 'FAIL'
    print(f'{verdict} {sc["name"]} in {res["seconds"]} s: {res["failure"] or "every step"}; {session.out}')
    return 0 if res['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
