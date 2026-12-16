"""Game clients on this machine: one alone (exclusive), or up to N side by side (slots), under a host-wide lock.

    python tools/harness/clientlock.py ID [--wait MIN] -- <command...>              exclusive: no other client
    python tools/harness/clientlock.py ID --slot [--wait MIN] -- <command...>       one of N slots
    python tools/harness/clientlock.py status

The same lock as C:/EnBDevelopment/EnB/.work/coord/clientlock.py (installed there from this file; an older copy
there speaks the exclusive half and waits for the slots as for any holder). It lives in LOCK_ROOT
(C:/EnBDevelopment/EnB/.work/coord, ENB_CLIENTLOCK_ROOT overrides):

- client.lockdir (atomic mkdir, owner.json {id, pid, t}) is held by an exclusive run, or by the slot holders as a
  group (owner.json mode "slots", its pid a live holder's). t is refreshed every HEARTBEAT seconds by a live holder.
- client.slots/K.lockdir (K = 0 .. N-1) is one slot holder each: a file pid-<PID> (created once) names its process.
  N is ENB_CLIENT_SLOTS, else SLOTS (4).
- client.meta.lockdir is held for the moment a slot joins or leaves, or a dead holder is taken over (so the last one
  out and a new one in never race on client.lockdir); stale after META_STALE seconds.
- client.queue/ holds a ticket per waiter, <start time>-<pid>-<kind>.ticket, created once (O_EXCL) and kept fresh by
  its modification time while it waits: the lock goes in order. An exclusive request waits for every older live
  ticket, a slot request for every older exclusive one (slot requests share). A ticket whose pid is gone or that was
  not touched for TICKET_FRESH seconds is dropped. A waiter of the older script has no ticket and still takes the lock
  when it finds it free.

A holder is taken over only when it is gone: its owner file names a pid that does not exist, seen twice CONFIRM
seconds apart (or the owner file has been missing that long and the lock directory is older than a minute). A
holder that is alive is never taken over, however long it holds the lock; an owner file that cannot be read at the
moment (another process replacing it) counts as alive. Files other processes read are never replaced in place where
a failure could matter: owner.json is moved over (atomic) and retried while Windows refuses the move over a file
another process has open; tickets and slot files are created once and never rewritten.

A slot run is a client that does not need the screen to itself: virtual input (D3D8SHOT_INPUT), an instance of its
own, a test server of its own (e2e.py --det --testserver; detrun.py --parallel takes one slot per run). Anything
else (the live Net-7 runs, recording, antprox) stays exclusive. The command's exit code is returned; waiting past
--wait minutes (default 30) exits 3 without running. Run from any tree (the command runs in the current directory).
"""
import json
import os
import subprocess
import sys
import threading
import time

LOCK_ROOT = os.environ.get('ENB_CLIENTLOCK_ROOT') or r'C:\EnBDevelopment\EnB\.work\coord'
HEARTBEAT = 60              # a holder's owner.json time refresh
META_STALE = 30
TICKET_FRESH = 60           # a waiter's ticket counts this long after its last touch
CONFIRM = 2.0               # a holder is gone when found gone twice this far apart
MISSING_GRACE = 60          # a lock directory without owner file is taken over only when older than this
SLOTS = 4
POLL = 5                    # seconds; a waiter looks every POLL / 5
_HELD = set()               # this process's holds: ('exclusive', None) or ('slot', K)


def paths(root=None):
    root = root or LOCK_ROOT
    return {'lock': os.path.join(root, 'client.lockdir'),
            'owner': os.path.join(root, 'client.lockdir', 'owner.json'),
            'slots': os.path.join(root, 'client.slots'),
            'meta': os.path.join(root, 'client.meta.lockdir'),
            'queue': os.path.join(root, 'client.queue')}


def slot_count():
    try:
        return max(1, int(os.environ.get('ENB_CLIENT_SLOTS', SLOTS)))
    except ValueError:
        return SLOTS


def pid_alive(pid):
    """False only when the system says there is no such process; any other answer counts as alive."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if sys.platform == 'win32':
        import ctypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        h = k.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() != 87            # ERROR_INVALID_PARAMETER: no such process
        try:
            code = ctypes.c_ulong()
            if not k.GetExitCodeProcess(h, ctypes.byref(code)):
                return True
            return code.value == 259                        # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True


def read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def read_owner(path, tries=5):
    """('missing', None), ('ok', dict) or ('unreadable', None) after a few tries (being replaced, or torn)."""
    for i in range(tries):
        try:
            with open(path) as f:
                return 'ok', json.load(f)
        except FileNotFoundError:
            return 'missing', None
        except (OSError, ValueError):
            time.sleep(0.05)
    return 'unreadable', None


def write_json(path, obj, tries=40):
    """Atomic: a temporary file moved over path. On Windows the move fails while another process has path open (a
    reader); it is tried again, tries times 50 ms. True when written; False (the temporary file removed) if not."""
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        with open(tmp, 'w') as f:
            json.dump(obj, f)
    except OSError:
        return False
    for i in range(tries):
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:
            time.sleep(0.05)
        except OSError:
            break
    try:
        os.remove(tmp)
    except OSError:
        pass
    return False


def write_owner(p, obj):
    """The lock's owner file: written for sure (old scripts take a lock without one over after a while)."""
    end = time.time() + 30
    while not write_json(p['owner'], obj):
        if time.time() > end or not os.path.isdir(p['lock']):
            return False
    return True


def _remove(path, secs=5.0):
    """Removes a file, trying again while Windows refuses because another process has it open (a reader holds it
    for a moment); True when it is gone."""
    end = time.time() + secs
    while True:
        try:
            os.remove(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if time.time() > end:
                return False
            time.sleep(0.02)


def _rmdir_with(d, *files, secs=5.0):
    """Removes the files named and any leftover .tmp in d, then d; True when d is gone."""
    for f in files:
        _remove(os.path.join(d, f), secs)
    try:
        for f in os.listdir(d):
            if f.endswith('.tmp') or f.startswith('pid-'):
                _remove(os.path.join(d, f), secs)
    except OSError:
        pass
    end = time.time() + secs
    while True:
        try:
            os.rmdir(d)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if time.time() > end:
                return False
            time.sleep(0.02)


class Meta:
    """The short mutex around a slot's join and leave, and a dead holder's takeover."""

    def __init__(self, p):
        self.p = p

    def __enter__(self):
        while True:
            try:
                os.mkdir(self.p['meta'])
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.p['meta']) > META_STALE:
                        os.rmdir(self.p['meta'])
                        continue
                except OSError:
                    pass
                time.sleep(0.05)
            except PermissionError:
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            os.rmdir(self.p['meta'])
        except OSError:
            pass


def _gone_once(p):
    """(gone?, what was seen) for the holder of client.lockdir now."""
    state, o = read_owner(p['owner'])
    if state == 'unreadable':
        return False, None
    if state == 'missing':
        try:
            return time.time() - os.path.getmtime(p['lock']) > MISSING_GRACE, None
        except OSError:
            return False, None                              # the directory went away: nothing to take over
    if o.get('mode') == 'slots':
        return not live_slots(p), ('slots',)
    if o.get('pid') == os.getpid() and not _HELD:
        return True, (o.get('pid'), o.get('t'))            # this process's own hold, released, its file left behind
    return not pid_alive(o.get('pid')), (o.get('pid'), o.get('t'))


def holder_gone(p, confirm=None):
    """The lock's holder is gone: seen gone twice, CONFIRM seconds apart, the same holder both times."""
    gone, seen = _gone_once(p)
    if not gone:
        return False
    time.sleep(CONFIRM if confirm is None else confirm)
    gone2, seen2 = _gone_once(p)
    return gone2 and seen2 == seen


def live_slots(p):
    """{K: {'pid': PID}} of the slots held by a live process; a dead holder's slot is removed."""
    out = {}
    if not os.path.isdir(p['slots']):
        return out
    for name in os.listdir(p['slots']):
        if not name.endswith('.lockdir'):
            continue
        d = os.path.join(p['slots'], name)
        try:
            k = int(name.split('.')[0])
            pids = [int(f[4:]) for f in os.listdir(d) if f.startswith('pid-') and f[4:].isdigit()]
        except (ValueError, OSError):
            continue
        if pids and pid_alive(pids[0]):
            out[k] = {'pid': pids[0]}
            continue
        try:
            young = time.time() - os.path.getmtime(d) < MISSING_GRACE
        except OSError:
            continue
        if not pids and young:
            out[k] = {'pid': None}                          # being taken right now
            continue
        for f in os.listdir(d) if os.path.isdir(d) else ():
            try:
                os.remove(os.path.join(d, f))
            except OSError:
                pass
        try:
            os.rmdir(d)
        except OSError:
            pass
    return out


def try_exclusive(ident, p):
    try:
        os.mkdir(p['lock'])
    except FileExistsError:
        if not holder_gone(p):
            return False
        with Meta(p):
            if not holder_gone(p, confirm=0):               # still gone now that this waiter alone decides
                return False
            _rmdir_with(p['lock'], 'owner.json')
        try:
            os.mkdir(p['lock'])
        except (FileExistsError, PermissionError):
            return False
    except PermissionError:
        return False
    write_owner(p, {'id': ident, 'pid': os.getpid(), 't': time.time()})
    return True


def _make_slot(p, k, ident):
    d = os.path.join(p['slots'], f'{k}.lockdir')
    try:
        os.mkdir(d)
    except (FileExistsError, PermissionError):
        return False
    with open(os.path.join(d, f'pid-{os.getpid()}'), 'w') as f:
        f.write(ident)
    return True


def try_slot(ident, p, n):
    """A slot of n, or None. Holds client.lockdir for the group while any slot is held."""
    with Meta(p):
        if os.path.isdir(p['lock']):
            state, o = read_owner(p['owner'])
            if state == 'unreadable':
                return None
            if not (state == 'ok' and o.get('mode') == 'slots'):
                if not holder_gone(p):
                    return None
                _rmdir_with(p['lock'], 'owner.json')
        held = live_slots(p)
        free = [k for k in range(n) if k not in held]
        if not free:
            return None
        if not os.path.isdir(p['lock']):
            try:
                os.mkdir(p['lock'])
            except (FileExistsError, PermissionError):
                return None
        os.makedirs(p['slots'], exist_ok=True)
        k = free[0]
        if not _make_slot(p, k, ident):
            return None
        write_owner(p, {'id': 'slots', 'mode': 'slots', 'pid': os.getpid(), 't': time.time()})
        return k


def leave_slot(k, p):
    with Meta(p):
        d = os.path.join(p['slots'], f'{k}.lockdir')
        try:
            names = os.listdir(d)
        except OSError:
            names = []
        _rmdir_with(d, *names)
        rest = live_slots(p)
        state, o = read_owner(p['owner'])
        if state == 'ok' and o.get('mode') != 'slots':
            return                                          # not the group's any more (taken over): leave it
        if not rest:
            _rmdir_with(p['lock'], 'owner.json')
        else:
            pid = next((v['pid'] for v in rest.values() if v['pid']), os.getpid())
            write_owner(p, {'id': 'slots', 'mode': 'slots', 'pid': pid, 't': time.time()})


def heartbeat(p, stop):
    """While this slot is held: the group's owner.json fresh, and its pid a live holder's."""
    while not stop.wait(HEARTBEAT):
        try:
            with Meta(p):
                state, o = read_owner(p['owner'])
                if state == 'ok' and o.get('mode') == 'slots':
                    pid = o.get('pid') if pid_alive(o.get('pid')) else os.getpid()
                    write_json(p['owner'], {'id': 'slots', 'mode': 'slots', 'pid': pid, 't': time.time()})
        except Exception:       # noqa: BLE001 - a missed beat is tried again at the next
            pass


def heartbeat_exclusive(p, stop):
    """While this process holds the lock alone: its owner.json's time fresh (an older script takes a holder older
    than 25 minutes over)."""
    while not stop.wait(HEARTBEAT):
        try:
            state, o = read_owner(p['owner'])
            if state == 'ok' and o.get('pid') == os.getpid() and o.get('mode') != 'slots':
                write_json(p['owner'], dict(o, t=time.time()))
        except Exception:       # noqa: BLE001
            pass


def status(p=None):
    p = p or paths()
    if not os.path.isdir(p['lock']):
        return 'free'
    state, o = read_owner(p['owner'])
    if state == 'ok' and o.get('mode') == 'slots':
        held = live_slots(p)
        return f'slots: {len(held)} of {slot_count()} held: ' + ', '.join(
            f'{k} {_slot_ident(p, k)} (pid {v["pid"]})' for k, v in sorted(held.items()))
    return f'held: {o}' if state == 'ok' else f'held ({state} owner file)'


def _slot_ident(p, k):
    d = os.path.join(p['slots'], f'{k}.lockdir')
    try:
        for f in os.listdir(d):
            if f.startswith('pid-'):
                with open(os.path.join(d, f)) as h:
                    return h.read().strip() or '?'
    except OSError:
        pass
    return '?'


class Ticket:
    """A waiter's place in client.queue: created once when the wait starts, touched while it waits, removed when it
    takes the lock or gives up. Its name says everything: <t0>-<pid>-<kind>.ticket."""

    def __init__(self, p, ident, kind):
        self.p, self.kind = p, kind
        os.makedirs(p['queue'], exist_ok=True)
        stamp = f'{time.time():.6f}'
        while True:
            self.t0 = float(stamp)          # as its name says it: the order others see
            self.path = os.path.join(p['queue'], f'{stamp}-{os.getpid()}-{kind}.ticket')
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                stamp = f'{self.t0 + 1e-6:.6f}'
        with os.fdopen(fd, 'w') as f:
            f.write(ident)

    def refresh(self):
        try:
            os.utime(self.path, None)
        except OSError:
            pass                    # the next refresh tries again; a ticket lives TICKET_FRESH seconds

    def remove(self):
        for _ in range(20):
            try:
                os.remove(self.path)
                return
            except FileNotFoundError:
                return
            except OSError:
                time.sleep(0.05)

    def key(self):
        return (self.t0, os.getpid())


def parse_ticket(name):
    """(t0, pid, kind) of a ticket's file name (this version's .ticket, the previous one's .json), or None."""
    for ext in ('.ticket', '.json'):
        if name.endswith(ext):
            parts = name[:-len(ext)].split('-')
            if len(parts) == 3 and parts[2] in ('slot', 'exclusive'):
                try:
                    return float(parts[0]), int(parts[1]), parts[2]
                except ValueError:
                    return None
    return None


def tickets(p):
    """The live tickets of client.queue, oldest first, as dicts {t0, pid, kind}; dead or stale ones are removed
    (and leftovers of an interrupted write)."""
    out = []
    if not os.path.isdir(p['queue']):
        return out
    now = time.time()
    for name in os.listdir(p['queue']):
        path = os.path.join(p['queue'], name)
        try:
            age = now - os.path.getmtime(path)
        except OSError:
            continue
        t = parse_ticket(name)
        if t is None:
            if name.endswith('.tmp') and age > TICKET_FRESH:
                try:
                    os.remove(path)
                except OSError:
                    pass
            continue
        if age > TICKET_FRESH or not pid_alive(t[1]):
            try:
                os.remove(path)
            except OSError:
                pass
            continue
        out.append({'t0': t[0], 'pid': t[1], 'kind': t[2]})
    return sorted(out, key=lambda t: (t['t0'], t['pid']))


def my_turn(p, ticket):
    """No older live ticket stands before this one: for an exclusive request none at all, for a slot request no
    exclusive one."""
    for t in tickets(p):
        if (t['t0'], t['pid']) >= ticket.key():
            break
        if t['pid'] == os.getpid() and t['kind'] == ticket.kind and abs(t['t0'] - ticket.t0) < 1e-5:
            continue                        # this ticket itself
        if ticket.kind == 'exclusive' or t['kind'] == 'exclusive':
            return False
    return True


def acquire(ident, slot=False, wait_min=30, p=None, say=print):
    """Takes the lock in the queue's order; returns ('exclusive', None) or ('slot', K), or None after wait_min
    minutes."""
    p = p or paths()
    os.makedirs(os.path.dirname(p['lock']), exist_ok=True)
    n = slot_count()
    t0 = time.time()
    ticket = Ticket(p, ident, 'slot' if slot else 'exclusive')
    try:
        while True:
            try:
                if my_turn(p, ticket):
                    if slot:
                        k = try_slot(ident, p, n)
                        if k is not None:
                            _HELD.add(('slot', k))
                            return ('slot', k)
                    elif try_exclusive(ident, p):
                        _HELD.add(('exclusive', None))
                        return ('exclusive', None)
            except OSError as e:        # a file system refusal while others work on the lock: look again
                say(f'clientlock.py: {e!r}; trying again')
            if time.time() - t0 > wait_min * 60:
                return None
            time.sleep(POLL / 5)
            ticket.refresh()
    finally:
        ticket.remove()


def release(how, p=None):
    p = p or paths()
    kind, k = how
    _HELD.discard(how)
    if kind == 'slot':
        leave_slot(k, p)
        return
    state, o = read_owner(p['owner'])
    if state != 'ok' or o.get('pid') == os.getpid():
        if not _rmdir_with(p['lock'], 'owner.json', secs=60):
            print(f'clientlock.py: {p["lock"]} could not be removed; it is taken over once this process ends',
                  flush=True)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a and a[0] == 'status':
        print(status())
        return 0
    if '--' not in a or not a or a[0] == '--':
        print(__doc__)
        return 2
    i = a.index('--')
    head, cmd = a[:i], a[i + 1:]
    ident = head[0]
    wait = 30.0
    if '--wait' in head:
        wait = float(head[head.index('--wait') + 1])
    slot = '--slot' in head
    t0 = time.time()
    how = acquire(ident, slot=slot, wait_min=wait)
    if how is None:
        print(f'clientlock.py: lock still held after {wait} min: {status()}; not run')
        return 3
    what = f'slot {how[1]} of {slot_count()}' if how[0] == 'slot' else 'lock'
    print(f'clientlock.py: {what} taken by {ident} after {int(time.time() - t0)} s', flush=True)
    stop = threading.Event()
    threading.Thread(target=heartbeat if how[0] == 'slot' else heartbeat_exclusive, args=(paths(), stop),
                     daemon=True).start()
    try:
        return subprocess.call(cmd)
    finally:
        stop.set()
        release(how)
        print(f'clientlock.py: {what} released', flush=True)


if __name__ == '__main__':
    sys.exit(main())
