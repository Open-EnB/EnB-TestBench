"""Game clients on this machine: one alone (exclusive), or up to N side by side (slots), under a host-wide lock.

    python tools/harness/clientlock.py ID [--wait MIN] -- <command...>              exclusive: no other client
    python tools/harness/clientlock.py ID --slot [--wait MIN] -- <command...>       one of N slots
    python tools/harness/clientlock.py status

The same lock as C:/EnBDevelopment/EnB/.work/coord/clientlock.py (installed there from this file; an older copy
there speaks the exclusive half and waits for the slots as for any holder). It lives in LOCK_ROOT
(C:/EnBDevelopment/EnB/.work/coord, ENB_CLIENTLOCK_ROOT overrides):

- client.lockdir (atomic mkdir, owner.json {id, pid, t}) is held by an exclusive run, or by the slot holders as a
  group (owner.json mode "slots", its pid a live holder's). t is refreshed every HEARTBEAT seconds by a live
  holder, so a waiting script (this one or the older copy, whose rule is "older than 25 minutes or its pid gone")
  takes the lock over only when its holder's pid is gone.
- client.slots/K.lockdir (K = 0 .. N-1) is one slot holder each. N is ENB_CLIENT_SLOTS, else SLOTS (4).
- client.meta.lockdir is held for the moment a slot joins or leaves (so the last one out and a new one in never
  race on client.lockdir); stale after 30 s.
- client.queue/ holds a ticket per waiter (its start time, pid and kind, refreshed while it waits): the lock goes in
  order. An exclusive request waits for every older live ticket, a slot request for every older exclusive one (slot
  requests share). A waiter of the older script has no ticket and still takes the lock when it finds it free, as
  before; a ticket whose pid is gone or that was not refreshed for TICKET_FRESH seconds is dropped.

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
STALE = 25 * 60             # an exclusive holder older than this is taken over (the old script's rule)
HEARTBEAT = 60              # the slot group's owner.json refresh
META_STALE = 30
TICKET_FRESH = 60           # a waiter's ticket counts this long after its last refresh
SLOTS = 4
POLL = 5                    # seconds; a waiter looks every POLL / 5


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
    if not pid:
        return False
    if sys.platform == 'win32':
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))         # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.GetLastError() == 5               # access denied: it exists
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259               # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def write_json(path, obj, tries=40):
    """Atomic: a temporary file moved over path. On Windows the move fails while another process has path open (a
    reader); it is tried again for up to about 2 s. True when written; False (the temporary file removed) if not."""
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f)
    for i in range(tries):
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:
            time.sleep(0.05)
    try:
        os.remove(tmp)
    except OSError:
        pass
    return False


def _rmdir_with(d, *files):
    for f in files:
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass
    try:
        os.rmdir(d)
        return True
    except OSError:
        return False


class Meta:
    """The short mutex around a slot's join and leave."""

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

    def __exit__(self, *exc):
        try:
            os.rmdir(self.p['meta'])
        except OSError:
            pass


def _owner_stale(o, lock_dir):
    """The old script's rule for an exclusive holder; a slot group is stale only when none of its slots lives."""
    age = time.time() - (o or {}).get('t', os.path.getmtime(lock_dir))
    if o is None:
        return age >= 10
    return age > STALE or not pid_alive(o.get('pid', 0))


def live_slots(p, n=None):
    """{K: owner} of the slots held by a live process."""
    out = {}
    if not os.path.isdir(p['slots']):
        return out
    for name in os.listdir(p['slots']):
        if not name.endswith('.lockdir'):
            continue
        d = os.path.join(p['slots'], name)
        o = read_json(os.path.join(d, 'owner.json'))
        if o and pid_alive(o.get('pid')):
            try:
                out[int(name.split('.')[0])] = o
            except ValueError:
                pass
        elif o is not None or time.time() - os.path.getmtime(d) > 10:
            _rmdir_with(d, 'owner.json')                     # a dead holder's slot
    return out


def try_exclusive(ident, p):
    try:
        os.mkdir(p['lock'])
    except FileExistsError:
        o = read_json(p['owner'])
        if o and o.get('mode') == 'slots':
            with Meta(p):
                if live_slots(p) or not os.path.isdir(p['lock']):
                    return False
                _rmdir_with(p['lock'], 'owner.json')         # the group's last holder died without leaving
            return try_exclusive(ident, p)
        if _owner_stale(o, p['lock']):
            if _rmdir_with(p['lock'], 'owner.json'):
                return try_exclusive(ident, p)
        return False
    write_json(p['owner'], {'id': ident, 'pid': os.getpid(), 't': time.time()})
    return True


def try_slot(ident, p, n):
    """A slot of n, or None. Holds client.lockdir for the group while any slot is held."""
    with Meta(p):
        if os.path.isdir(p['lock']):
            o = read_json(p['owner'])
            if not (o and o.get('mode') == 'slots'):
                if not _owner_stale(o, p['lock']) or not _rmdir_with(p['lock'], 'owner.json'):
                    return None
        held = live_slots(p)
        free = [k for k in range(n) if k not in held]
        if not free:
            return None
        if not os.path.isdir(p['lock']):
            try:
                os.mkdir(p['lock'])
            except FileExistsError:
                return None
        os.makedirs(p['slots'], exist_ok=True)
        k = free[0]
        d = os.path.join(p['slots'], f'{k}.lockdir')
        try:
            os.mkdir(d)
        except FileExistsError:
            return None
        write_json(os.path.join(d, 'owner.json'), {'id': ident, 'pid': os.getpid(), 't': time.time()})
        write_json(p['owner'], {'id': 'slots', 'mode': 'slots', 'pid': os.getpid(), 't': time.time()})
        return k


def leave_slot(k, p):
    with Meta(p):
        _rmdir_with(os.path.join(p['slots'], f'{k}.lockdir'), 'owner.json')
        rest = live_slots(p)
        if not rest:
            _rmdir_with(p['lock'], 'owner.json')
        else:
            o = next(iter(rest.values()))
            write_json(p['owner'], {'id': 'slots', 'mode': 'slots', 'pid': o['pid'], 't': time.time()})


def heartbeat(p, stop):
    """While this slot is held: the group's owner.json fresh, and its pid a live holder's."""
    while not stop.wait(HEARTBEAT):
        with Meta(p):
            if os.path.isdir(p['lock']):
                o = read_json(p['owner']) or {}
                if o.get('mode') == 'slots':
                    pid = o.get('pid') if pid_alive(o.get('pid')) else os.getpid()
                    write_json(p['owner'], {'id': 'slots', 'mode': 'slots', 'pid': pid, 't': time.time()})


def heartbeat_exclusive(p, stop):
    """While this process holds the lock alone: its owner.json's time fresh, so a run longer than STALE (a battery)
    is not taken over by a waiting script as stale; a hung holder is still taken over once its pid is gone."""
    while not stop.wait(HEARTBEAT):
        o = read_json(p['owner'])
        if o and o.get('pid') == os.getpid() and o.get('mode') != 'slots':
            write_json(p['owner'], dict(o, t=time.time()))


def status(p=None):
    p = p or paths()
    if not os.path.isdir(p['lock']):
        return 'free'
    o = read_json(p['owner'])
    if o and o.get('mode') == 'slots':
        held = live_slots(p)
        return f'slots: {len(held)} of {slot_count()} held: ' + ', '.join(f'{k} {v["id"]} (pid {v["pid"]})'
                                                                       for k, v in sorted(held.items()))
    return f'held: {o}'


class Ticket:
    """A waiter's place in client.queue: written at the start of the wait, refreshed while it waits, removed when it
    takes the lock or gives up."""

    def __init__(self, p, ident, kind):
        self.p, self.kind = p, kind
        self.t0 = time.time()
        os.makedirs(p['queue'], exist_ok=True)
        self.path = os.path.join(p['queue'], f'{self.t0:.6f}-{os.getpid()}-{kind}.json')
        self.data = {'id': ident, 'pid': os.getpid(), 'kind': kind, 't0': self.t0}
        self.refresh()

    def refresh(self):
        try:
            write_json(self.path, dict(self.data, t=time.time()))
        except OSError:
            pass                    # the next refresh tries again; a ticket lives TICKET_FRESH seconds

    def remove(self):
        try:
            os.remove(self.path)
        except OSError:
            pass

    def key(self):
        return (self.t0, os.getpid())


def tickets(p):
    """The live tickets of client.queue, oldest first; dead or stale ones are removed."""
    out = []
    if not os.path.isdir(p['queue']):
        return out
    for name in os.listdir(p['queue']):
        if not name.endswith('.json'):
            if name.endswith('.tmp'):
                try:
                    if time.time() - os.path.getmtime(os.path.join(p['queue'], name)) > 60:
                        os.remove(os.path.join(p['queue'], name))
                except OSError:
                    pass
            continue
        path = os.path.join(p['queue'], name)
        t = read_json(path)
        if not t:
            try:
                if time.time() - os.path.getmtime(path) > 10:
                    os.remove(path)
            except OSError:
                pass
            continue
        if not pid_alive(t.get('pid')) or time.time() - t.get('t', 0) > TICKET_FRESH:
            try:
                os.remove(path)
            except OSError:
                pass
            continue
        out.append(t)
    return sorted(out, key=lambda t: (t.get('t0', 0), t.get('pid', 0)))


def my_turn(p, ticket):
    """No older live ticket stands before this one: for an exclusive request none at all, for a slot request no
    exclusive one."""
    for t in tickets(p):
        if (t.get('t0', 0), t.get('pid', 0)) >= ticket.key():
            break
        if ticket.kind == 'exclusive' or t.get('kind') == 'exclusive':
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
            if my_turn(p, ticket):
                if slot:
                    k = try_slot(ident, p, n)
                    if k is not None:
                        return ('slot', k)
                elif try_exclusive(ident, p):
                    return ('exclusive', None)
            if time.time() - t0 > wait_min * 60:
                return None
            time.sleep(POLL / 5)
            ticket.refresh()
    finally:
        ticket.remove()


def release(how, p=None):
    p = p or paths()
    kind, k = how
    if kind == 'slot':
        leave_slot(k, p)
    else:
        o = read_json(p['owner'])
        if o and o.get('pid') == os.getpid():
            _rmdir_with(p['lock'], 'owner.json')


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
