"""Unit tests for clientlock.py (the client lock's exclusive and slot halves) and deskguard.py's pure parts, on a
temporary lock root (never the machine's).

    python -m unittest discover -s tools/harness -p "test_clientlock.py"
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import clientlock  # noqa: E402
import deskguard  # noqa: E402


def dead_pid():
    """A pid that is not running: a finished child's."""
    p = subprocess.Popen([sys.executable, '-c', 'pass'])
    p.wait()
    return p.pid


class LockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = clientlock.paths(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {'ENB_CLIENT_SLOTS': '3'})
        self.env.start()
        self.confirm = mock.patch.object(clientlock, 'CONFIRM', 0.01)
        self.confirm.start()

    def tearDown(self):
        self.confirm.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_exclusive_excludes_everything(self):
        self.assertTrue(clientlock.try_exclusive('a', self.p))
        self.assertFalse(clientlock.try_exclusive('b', self.p))
        self.assertIsNone(clientlock.try_slot('s', self.p, 3))
        self.assertIn("'id': 'a'", clientlock.status(self.p))
        clientlock.release(('exclusive', None), self.p)
        self.assertEqual(clientlock.status(self.p), 'free')

    def test_slots_share_and_bound(self):
        ks = [clientlock.try_slot(f's{i}', self.p, 3) for i in range(3)]
        self.assertEqual(ks, [0, 1, 2])
        self.assertIsNone(clientlock.try_slot('s3', self.p, 3))         # all three held (one process: all live)
        self.assertFalse(clientlock.try_exclusive('x', self.p))         # the group holds client.lockdir
        o = clientlock.read_json(self.p['owner'])
        self.assertEqual((o['mode'], o['pid']), ('slots', os.getpid()))
        self.assertTrue(clientlock.status(self.p).startswith('slots: 3 of 3 held'))
        clientlock.leave_slot(1, self.p)
        self.assertEqual(clientlock.try_slot('s4', self.p, 3), 1)
        for k in (0, 1, 2):
            clientlock.leave_slot(k, self.p)
        self.assertFalse(os.path.isdir(self.p['lock']))                 # the last one out frees it
        self.assertTrue(clientlock.try_exclusive('x', self.p))

    def test_old_script_sees_a_held_lock(self):
        """The older clientlock.py's rule: client.lockdir exists, owner.json younger than 25 minutes with a live pid
        -> it waits."""
        clientlock.try_slot('s', self.p, 3)
        o = clientlock.read_json(self.p['owner'])
        self.assertLess(time.time() - o['t'], 25 * 60)
        self.assertTrue(clientlock.pid_alive(o['pid']))

    def test_dead_slot_holder_is_reaped(self):
        d = os.path.join(self.p['slots'], '0.lockdir')
        os.makedirs(d)
        os.makedirs(self.p['lock'])
        open(os.path.join(d, f'pid-{dead_pid()}'), 'w').close()
        clientlock.write_json(self.p['owner'], {'id': 'slots', 'mode': 'slots', 'pid': dead_pid(), 't': time.time()})
        self.assertEqual(clientlock.live_slots(self.p), {})
        self.assertTrue(clientlock.try_exclusive('x', self.p))         # a group with no live slot is free

    def test_dead_exclusive_is_taken_over(self):
        os.makedirs(self.p['lock'])
        clientlock.write_json(self.p['owner'], {'id': 'old', 'pid': dead_pid(), 't': time.time()})
        self.assertEqual(clientlock.try_slot('s', self.p, 3), 0)

    def test_live_holder_is_never_taken_over(self):
        """However old its time: only a holder whose pid is gone is taken over."""
        os.makedirs(self.p['lock'])
        clientlock.write_json(self.p['owner'], {'id': 'old', 'pid': os.getppid(), 't': time.time() - 86400})
        self.assertFalse(clientlock.try_exclusive('x', self.p))
        self.assertIsNone(clientlock.try_slot('s', self.p, 3))

    def test_unreadable_or_young_missing_owner_is_not_taken_over(self):
        os.makedirs(self.p['lock'])
        self.assertFalse(clientlock.holder_gone(self.p))               # no owner file yet, the directory is young
        with mock.patch.object(clientlock, 'read_owner', return_value=('unreadable', None)):
            self.assertFalse(clientlock.holder_gone(self.p))
            self.assertFalse(clientlock.try_exclusive('x', self.p))
        old = time.time() - 3600
        os.utime(self.p['lock'], (old, old))
        self.assertTrue(clientlock.holder_gone(self.p))                # missing for an hour: gone

    def test_one_failed_check_is_not_enough(self):
        """A transient 'no such process' (the old script's tasklist failing) must not take a live lock over."""
        os.makedirs(self.p['lock'])
        clientlock.write_json(self.p['owner'], {'id': 'h', 'pid': os.getppid(), 't': time.time()})
        answers = iter([False, True, True, True])
        with mock.patch.object(clientlock, 'pid_alive', lambda pid: next(answers)):
            self.assertFalse(clientlock.holder_gone(self.p))

    def _ticket(self, kind, t0, pid=None, t=None, ext='.ticket'):
        os.makedirs(self.p['queue'], exist_ok=True)
        pid = pid or os.getppid()
        path = os.path.join(self.p['queue'], f'{t0:.6f}-{pid}-{kind}{ext}')
        with open(path, 'w') as f:
            f.write('other')
        if t:
            os.utime(path, (t, t))

    def test_queue_order(self):
        mine_x = clientlock.Ticket(self.p, 'me', 'exclusive')
        self.assertTrue(clientlock.my_turn(self.p, mine_x))           # only my own ticket
        self._ticket('slot', mine_x.t0 - 10)                           # an older slot waiter (a live pid)
        self.assertFalse(clientlock.my_turn(self.p, mine_x))           # an exclusive request waits for it
        mine_x.remove()
        mine_s = clientlock.Ticket(self.p, 'me', 'slot')
        self.assertTrue(clientlock.my_turn(self.p, mine_s))            # a slot request shares
        self._ticket('exclusive', mine_s.t0 - 20)
        self.assertFalse(clientlock.my_turn(self.p, mine_s))           # nobody passes an older exclusive one
        mine_s.remove()

    def test_dead_or_stale_tickets_do_not_count(self):
        mine = clientlock.Ticket(self.p, 'me', 'exclusive')
        self._ticket('exclusive', mine.t0 - 10, pid=dead_pid())
        self._ticket('exclusive', mine.t0 - 5, t=time.time() - 600)
        self.assertTrue(clientlock.my_turn(self.p, mine))
        self.assertEqual([t['pid'] for t in clientlock.tickets(self.p)], [os.getpid()])
        self._ticket('exclusive', mine.t0 - 3, ext='.json')            # the previous version's ticket counts
        self.assertFalse(clientlock.my_turn(self.p, mine))
        for f in os.listdir(self.p['queue']):
            if f.endswith('.json'):
                os.remove(os.path.join(self.p['queue'], f))
        mine.remove()
        self.assertEqual(clientlock.tickets(self.p), [])

    def test_acquire_waits_its_turn_and_removes_its_ticket(self):
        self._ticket('exclusive', time.time() - 1)                     # someone waiting before me
        with mock.patch.object(clientlock, 'POLL', 0.05):
            self.assertIsNone(clientlock.acquire('me', wait_min=0.005, p=self.p))
            self.assertEqual(len(clientlock.tickets(self.p)), 1)       # mine is gone again
            self.assertEqual(clientlock.acquire('me', slot=False, wait_min=0.005, p=clientlock.paths(
                os.path.join(self.tmp.name, 'other'))), ('exclusive', None))

    def test_main_runs_the_command_in_a_slot(self):
        code = ('import sys, json, os; sys.path.insert(0, %r); import clientlock as c; '
                'print(c.status(c.paths(%r)))' % (HERE, self.tmp.name))
        env = dict(os.environ, ENB_CLIENTLOCK_ROOT=self.tmp.name, ENB_CLIENT_SLOTS='2')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'clientlock.py'), 'me', '--slot', '--wait', '1', '--',
                            sys.executable, '-c', code], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('slot 0 of 2 taken by me', r.stdout)
        self.assertIn('slots: 1 of 2 held: 0 me', r.stdout)
        self.assertEqual(clientlock.status(self.p), 'free')

    def test_exclusive_heartbeat_keeps_time_fresh(self):
        import threading
        self.assertTrue(clientlock.try_exclusive('a', self.p))
        clientlock.write_json(self.p['owner'], {'id': 'a', 'pid': os.getpid(), 't': time.time() - 3600})
        stop = threading.Event()
        with mock.patch.object(clientlock, 'HEARTBEAT', 0.05):
            t = threading.Thread(target=clientlock.heartbeat_exclusive, args=(self.p, stop))
            t.start()
            time.sleep(0.3)
            stop.set()
            t.join()
        self.assertLess(time.time() - clientlock.read_json(self.p['owner'])['t'], 5)

    def test_write_json_waits_for_a_reader(self):
        path = os.path.join(self.tmp.name, 'x.json')
        clientlock.write_json(path, {'a': 1})
        if sys.platform == 'win32':
            f = open(path)              # a reader holds it: the move fails until it lets go
            with mock.patch.object(clientlock.time, 'sleep', lambda s: None):
                self.assertFalse(clientlock.write_json(path, {'a': 2}, tries=3))
            f.close()
            self.assertFalse(os.path.exists(path + f'.{os.getpid()}.tmp'))
        self.assertTrue(clientlock.write_json(path, {'a': 3}))
        self.assertEqual(clientlock.read_json(path), {'a': 3})


WORKER = r"""
import os, random, sys, threading, time
sys.path.insert(0, sys.argv[1])
import clientlock as c
c.POLL, c.HEARTBEAT, c.CONFIRM = 0.05, 0.1, 0.05
p = c.paths(sys.argv[2])
log = f'{sys.argv[3]}.{sys.argv[4]}'       # one file per process: on Windows two processes appending to one file at
                                            # once write over each other's lines, and a lost E looks like an overlap
rnd = random.Random(int(sys.argv[4]))
for i in range(int(sys.argv[5])):
    slot = rnd.random() < 0.6
    how = c.acquire(f'w{sys.argv[4]}-{i}', slot=slot, wait_min=2, p=p, say=lambda s: None)
    if how is None:
        sys.exit(3)
    stop = threading.Event()
    hb = threading.Thread(target=c.heartbeat if slot else c.heartbeat_exclusive, args=(p, stop), daemon=True)
    hb.start()
    with open(log, 'a') as f:
        f.write(f'{time.perf_counter_ns()} B {how[0]} {os.getpid()} {how[1]}\n')
    time.sleep(rnd.uniform(0.05, 0.25))
    with open(log, 'a') as f:
        f.write(f'{time.perf_counter_ns()} E {how[0]} {os.getpid()} {how[1]}\n')
    stop.set()
    hb.join()
    c.release(how, p)
"""

READER = r"""
import os, sys, time
root = sys.argv[1]
end = time.time() + float(sys.argv[2])
hold = []
while time.time() < end:
    for d in ('client.lockdir', 'client.queue'):
        try:
            names = os.listdir(os.path.join(root, d))
        except OSError:
            continue
        for n in names:
            try:
                hold.append(open(os.path.join(root, d, n)))     # held open a moment, as a reader would
            except OSError:
                pass
    time.sleep(0.01)
    for h in hold:
        h.close()
    hold = []
    time.sleep(0.01)
"""


class HammerTest(unittest.TestCase):
    """Several waiters at once, exclusive and slot, with their heartbeats rewriting owner.json while another process
    keeps opening the lock's files: no waiter fails, an exclusive holder is always alone, slots never exceed N."""

    def test_concurrent_waiters(self):
        with tempfile.TemporaryDirectory() as root:
            log = os.path.join(root, 'holds.log')
            env = dict(os.environ, ENB_CLIENT_SLOTS='3')
            reader = subprocess.Popen([sys.executable, '-c', READER, root, '15'], env=env)
            workers = [subprocess.Popen([sys.executable, '-c', WORKER, HERE, root, log, str(i), '4'], env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                       for i in range(6)]
            outs = [w.communicate(timeout=180)[0] for w in workers]
            reader.kill()
            reader.wait()
            for w, out in zip(workers, outs):
                self.assertEqual(w.returncode, 0, out)
            excl = slots = 0
            begins = ends = 0
            lines = []
            for i in range(len(workers)):
                with open(f'{log}.{i}') as f:
                    lines += [line.split() for line in f]
            # The clock is the machine's (QueryPerformanceCounter, CLOCK_MONOTONIC). A hold's B is stamped after the
            # lock is taken and its E before it is released, so holds that do not overlap are in order here.
            lines.sort(key=lambda x: int(x[0]))
            told = '\n' + '\n'.join(' '.join(x) for x in lines)
            for _, ev, kind, *_ in lines:
                if ev == 'B':
                    begins += 1
                    if kind == 'exclusive':
                        self.assertEqual((excl, slots), (0, 0), 'an exclusive hold beside another' + told)
                        excl += 1
                    else:
                        self.assertEqual(excl, 0, 'a slot beside an exclusive hold' + told)
                        slots += 1
                        self.assertLessEqual(slots, 3, told)
                else:
                    ends += 1
                    if kind == 'exclusive':
                        excl -= 1
                    else:
                        slots -= 1
            self.assertEqual((begins, ends), (24, 24), told)
            self.assertEqual(clientlock.status(clientlock.paths(root)), 'free')


class DeskguardTest(unittest.TestCase):
    def test_launch_flags(self):
        f = deskguard.launch_flags()
        if sys.platform == 'win32':
            si = f['startupinfo']
            self.assertTrue(si.dwFlags & deskguard.STARTF_USESHOWWINDOW)
            self.assertEqual(si.wShowWindow, deskguard.SW_SHOWNOACTIVATE)
        else:
            self.assertEqual(f, {})

    def test_summary(self):
        w = deskguard.Watch({1})
        w.samples = 10
        self.assertEqual(w.summary(), 'desktop: untouched in 10 samples')
        self.assertFalse(w.touched())
        w.counts['foreground'] = 2
        w.counts['on_screen'] = 10
        self.assertEqual(w.summary(), 'desktop: TOUCHED (foreground 2, on_screen 10 of 10 samples)')
        self.assertTrue(w.touched())

    @staticmethod
    def _sample(fg, client):
        return {'foreground': client, 'fg': fg, 'fg_pid': 1 if client else 5, 'focus': client, 'capture': False,
                'clipped': False, 'clip': None, 'windows': [], 'on_screen': False}

    def _foreground(self, samples, result=lambda n: True, give_back=True, users=(7,)):
        """The (window, a client's?) samples through Watch._foreground -> (hand-backs, log); users: the windows that
        can be the user's; the desktop is window 99."""
        calls, log = [], []

        class User32:
            @staticmethod
            def GetShellWindow():
                return 99

        def hand_back(u, client, to):
            calls.append((client, to))
            return result(len(calls))
        w = deskguard.Watch({1}, log.append, give_back=give_back)
        with mock.patch('deskguard.hand_back', hand_back), \
                mock.patch('deskguard.users_window', lambda u, h: h in users):
            for fg, client in samples:
                w._foreground(User32, self._sample(fg, client))
        return calls, log

    def test_foreground_is_handed_back(self):
        calls, log = self._foreground([(7, False), (0, False), (9, True), (7, False)])
        self.assertEqual(calls, [(9, 7)])
        self.assertEqual(log, ['desktop: a client had the foreground; handing it back to 0x7: done'])

    def test_a_refused_hand_back_is_tried_again_and_each_result_logged_once(self):
        calls, log = self._foreground([(7, False)] + [(9, True)] * 3, lambda n: n > 2)
        self.assertEqual(calls, [(9, 7)] * 3)
        self.assertEqual([line.rsplit(' ', 1)[1] for line in log], ['refused', 'done'])

    def test_refusals_slow_down_to_one_a_second(self):
        calls, log = self._foreground([(7, False)] + [(9, True)] * 100, lambda n: False)
        self.assertEqual((len(calls), len(log)), (5 + 5, 1))             # 5 s of samples: 5 at once, then 1 a second

    def test_another_runs_client_is_never_the_users_window(self):
        calls, _ = self._foreground([(7, False), (8, False), (9, True)])  # 8: off every monitor
        self.assertEqual(calls, [(9, 7)])

    def test_the_desktop_when_the_users_window_is_unknown(self):
        calls, log = self._foreground([(9, True)])
        self.assertEqual(calls, [(9, 99)])
        self.assertIn('the desktop', log[0])

    def test_a_client_in_use_keeps_the_foreground(self):
        self.assertEqual(self._foreground([(7, False), (9, True)], give_back=False), ([], []))

    def _run_with(self, hand_back):
        """Watch's own thread over a client in front, with this hand_back -> (summary, touched, log)."""
        log = []
        with mock.patch('deskguard._user32', mock.Mock()), mock.patch('deskguard.hand_back', hand_back), \
                mock.patch('deskguard.users_window', lambda u, h: True), \
                mock.patch('deskguard.sample', lambda u, pids: self._sample(9, True)):
            w = deskguard.Watch({1}, log.append, interval=0.01, give_back=True).start()
            time.sleep(0.2)
            return w.stop(), w.touched(), log

    def test_an_incident_is_reported_when_the_hand_back_raises(self):
        def raises(*_):
            raise OSError('no')
        summary, touched, log = self._run_with(raises)
        self.assertTrue(touched)
        self.assertIn('TOUCHED (foreground', summary)
        self.assertTrue(any('failed: OSError' in line for line in log))

    def test_an_incident_is_reported_when_the_hand_back_never_returns(self):
        free = threading.Event()
        self.addCleanup(free.set)
        summary, touched, log = self._run_with(lambda *_: free.wait(20))
        self.assertTrue(touched)
        self.assertIn('still waiting', summary)
        self.assertIn('TOUCHED (foreground 1', summary)
        self.assertTrue(log[0].startswith('desktop: foreground, focus'))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows only')
    def test_users_window(self):
        u = deskguard._user32()
        self.assertFalse(deskguard.users_window(u, 0))
        self.assertFalse(deskguard.users_window(u, 0x7FFFFFF0))           # no such window

    @unittest.skipUnless(sys.platform == 'win32', 'Windows only')
    def test_sample_of_no_pid_is_untouched(self):
        s = deskguard.sample(deskguard._user32(), {-1})
        self.assertFalse(s['foreground'] or s['focus'] or s['capture'] or s['on_screen'])
        self.assertEqual(s['windows'], [])


class HostloadTest(unittest.TestCase):
    def test_summary_of_rows(self):
        import hostload
        s = hostload.Sample()
        self.assertEqual(s.summary()['samples'], 0)
        self.assertIn('host: no samples', s.summary_line())
        s.rows = [(0, 9.0, 10.0, 0, 0.0, 0.0, 0), (2, 7.5, 50.0, 3, 1.2, 30.0, 3), (4, 8.0, 30.0, 2, 0.8, 20.0, 2)]
        r = s.summary()
        self.assertEqual((r['max_clients'], r['min_avail_gb'], r['max_client_gb']), (3, 7.5, 1.2))
        self.assertEqual((r['cpu_avg'], r['cpu_max'], r['client_cpu_avg']), (40.0, 50.0, 25.0))
        self.assertIn('up to 3 clients', s.summary_line())


if __name__ == '__main__':
    unittest.main()
