"""e2e.py --front antprox[:EXE]: antprox in front of the test server (RS56, an experiment; no gate uses it).

    e2e.py --testserver SCN --front antprox[:EXE] run NAME ...

antprox 1.3.0's /NOCLIENT (original profile) is a listener pair for a client someone else launches: no client, no
setup, no patching, and one stable line once its listeners are up (the first of it is what parse_listening reads):

    Listening (no client): address=127.0.0.1 global=55634 master=52924 sector=52925 front=none

e2e starts the test server as always, then antprox with /SERVER: the test server's own loopback address (the one in
its testserver.ready) and the server's own ports, /BIND: that same address (antprox's listeners are OS-picked ports
on it, so the server's exclusively-bound 3800 / 3801 / 3805 / 3500 are not in the way), and points the client's
detnet layer (docs/test-server.md section 3; tools/harness/detnet.c) at antprox: DETNET_SERVER the address,
DETNET_GLOBAL_PORT antprox's global=, DETNET_MASTER_PORT its master=. DETNET_AUTH_PORT stays the test server's auth
port: the account login goes to it directly, and so does the network gate's control port (DETNET_CONTROL_PORT:
antprox never sees it). The sector comes by antprox's rewritten redirect.

One difference from a plain --testserver run, by the test server's one-client rule (client_guard.h): its game
sockets take connections from the one process it is told of, and here two processes connect to it (antprox's
upstream sockets, the client's account login). The server is therefore started without --expect-client and told of no
client: it takes every connection, as in its self-tests. Its address is a random loopback one of its own, so no
other run's client knows it.

antprox's console output is <run>/antprox.out and its own log files <run>/antprox-logs (/LOGDIR:); e2e's 'antprox'
event source stays the test server's log (testserver.log), which is what the server received from antprox and sent
to it. antprox is ended by its PID with the session (clientrun.to_job as well: it dies with the harness).
"""
import hashlib
import os
import re
import subprocess
import time

# the line's keys in antprox 1.3.0's order; 'none' is an unbound port (global and master are bound with an original
# profile, sector is bound too; front= is the HTTP front URL, only with /CLIENTKIND:next)
LISTENING = re.compile(r'Listening \(no client\): address=(?P<address>\S+) global=(?P<global>\S+) '
                       r'master=(?P<master>\S+) sector=(?P<sector>\S+) front=(?P<front>\S+)')
SPEC = 'antprox'
LISTEN_WAIT = 20            # seconds antprox gets to say it listens


def parse_listening(text):
    """The first 'Listening (no client)' line of text as {'address': str, 'global': int|None, 'master': int|None,
    'sector': int|None, 'front': str|None} ('none' is None), or None when there is none (yet)."""
    m = LISTENING.search(text or '')
    if not m:
        return None
    got = {'address': m.group('address')}
    for key in ('global', 'master', 'sector'):
        v = m.group(key)
        got[key] = None if v == 'none' else int(v)
    got['front'] = None if m.group('front') == 'none' else m.group('front')
    return got


def parse_spec(value):
    """--front's value: 'antprox' (the machine's antprox) or 'antprox:EXE'; -> the exe path or None for the default.
    Anything else is a ValueError (the one front there is)."""
    kind, sep, exe = (value or '').partition(':')
    # 'antprox:C:\\x\\antprox.exe' keeps its drive colon: only the first one splits
    if kind != SPEC or (sep and not exe):
        raise ValueError(f'--front {value!r}: only "antprox" or "antprox:EXE" is known')
    return exe or None


def command(exe, ready, logdir, extra=()):
    """antprox's argument list (exe first) for a test server whose ready file says ready: the original profile with
    no client, the server's own address and ports upstream, listening on that same address."""
    addr = ready['address']
    return ([exe, '/PROFILE:original', '/NOCLIENT', '/SERVER:' + addr, '/AUTHPORT:' + str(ready['auth_port']),
             '/AUTHHTTP', '/GPORT:' + str(ready['global_port']), '/MPORT:' + str(ready['master_port']), '/NOLINK',
             '/LOGDIR:' + logdir, '/BIND:' + addr] + list(extra))


def point_client(env, ready, listening):
    """detnet.c's environment with antprox in front: the address, antprox's global and master ports, the test
    server's own auth port (direct). The control port is not touched here (run.py sets it, direct to the server)."""
    for key in ('global', 'master'):
        if not listening.get(key):
            raise SystemExit(f'--front antprox: antprox listens on no {key} port ({listening})')
    env['DETNET_SERVER'] = listening['address']
    env['DETNET_AUTH_PORT'] = str(ready['auth_port'])
    env['DETNET_GLOBAL_PORT'] = str(listening['global'])
    env['DETNET_MASTER_PORT'] = str(listening['master'])


def _kill(proc):
    subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], capture_output=True)


def start(exe, ready, out, extra=(), wait=LISTEN_WAIT, to_job=None):
    """Starts antprox in front of the test server ready describes, its console in out\\antprox.out and its logs in
    out\\antprox-logs; waits for its Listening line. -> (the antprox Popen, the parsed line). The Popen's
    `listening` is the line. SystemExit (antprox ended by its PID) when it exits or says nothing within wait s.
    to_job: clientrun.to_job (the harness's job object), or None."""
    if not ready['address'].startswith('127.'):
        raise SystemExit(f'--front antprox: the test server listens on {ready["address"]}, not on a loopback address')
    logdir = os.path.join(out, 'antprox-logs')
    os.makedirs(logdir, exist_ok=True)
    path = os.path.join(out, 'antprox.out')
    with open(path, 'w') as console:
        proc = subprocess.Popen(command(exe, ready, logdir, extra), cwd=out, stdout=console, stderr=subprocess.STDOUT)
    if to_job:
        to_job(proc)
    end = time.time() + wait
    text = ''
    while True:
        with open(path, errors='replace') as f:
            text = f.read()
        listening = parse_listening(text)
        if listening:
            break
        if proc.poll() is not None or time.time() >= end:
            why = f'exited with code {proc.poll()}' if proc.poll() is not None else f'said nothing in {wait} s'
            if proc.poll() is None:
                _kill(proc)
            raise SystemExit(f'--front antprox: antprox {why}, no "Listening (no client)" line in {path}:\n'
                             + text[-1500:])
        time.sleep(0.1)
    proc.listening = listening
    proc.exe = exe
    return proc, listening


def sha256_of(path):
    try:
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                h.update(block)
        return h.hexdigest()
    except OSError:
        return None


def record(proc_or_exe, listening=None):
    """The `front` record a run carries (e2e's --manifest and every result-NAME.json): {'exe', 'sha256',
    'listening'}. Its presence marks the run an experiment (RS56): baseline.py verify and compare-runs print
    `FRONT: antprox <sha8>` for it, verify's RES token is EXPERIMENT, capture refuses it, detrun takes it only with
    --experiment. Given the antprox Popen (front.start's), or an exe path (and the line, when known)."""
    if isinstance(proc_or_exe, str):
        exe = proc_or_exe
    else:
        exe, listening = proc_or_exe.exe, listening or proc_or_exe.listening
    return {'exe': exe, 'sha256': sha256_of(exe), 'listening': listening}


def label(record_):
    """'FRONT: antprox <sha8>' (the line baseline.py prints for a run that has the record)."""
    return f'FRONT: antprox {(record_.get("sha256") or "unknown")[:8]}'


def stop(proc):
    """antprox ended by its PID (never by its image name); a no-op when it is gone."""
    if proc is not None and proc.poll() is None:
        _kill(proc)
