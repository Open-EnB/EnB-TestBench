"""Unit tests for clientlock.py (the client lock's exclusive and slot halves) and deskguard.py's pure parts, on a
temporary lock root (never the machine's).

    python -m unittest discover -s tools/harness -p "test_clientlock.py"
"""
import os
import subprocess
import sys
import tempfile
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

    def tearDown(self):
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
        """The older clientlock.py's rule: client.lockdir exists, owner.json fresh with a live pid -> it waits."""
        clientlock.try_slot('s', self.p, 3)
        o = clientlock.read_json(self.p['owner'])
        self.assertLess(time.time() - o['t'], clientlock.STALE)
        self.assertTrue(clientlock.pid_alive(o['pid']))

    def test_dead_slot_holder_is_reaped(self):
        os.makedirs(os.path.join(self.p['slots'], '0.lockdir'))
        os.makedirs(self.p['lock'])
        clientlock.write_json(os.path.join(self.p['slots'], '0.lockdir', 'owner.json'),
                              {'id': 'gone', 'pid': dead_pid(), 't': time.time()})
        clientlock.write_json(self.p['owner'], {'id': 'slots', 'mode': 'slots', 'pid': dead_pid(), 't': time.time()})
        self.assertEqual(clientlock.live_slots(self.p), {})
        self.assertTrue(clientlock.try_exclusive('x', self.p))         # a group with no live slot is free

    def test_stale_exclusive_is_taken_over(self):
        os.makedirs(self.p['lock'])
        clientlock.write_json(self.p['owner'], {'id': 'old', 'pid': dead_pid(), 't': time.time()})
        self.assertEqual(clientlock.try_slot('s', self.p, 3), 0)

    def _ticket(self, kind, t0, pid=None, t=None):
        os.makedirs(self.p['queue'], exist_ok=True)
        pid = pid or os.getppid()
        clientlock.write_json(os.path.join(self.p['queue'], f'{t0:.6f}-{pid}-{kind}.json'),
                              {'id': 'other', 'pid': pid, 'kind': kind, 't0': t0, 't': t or time.time()})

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
        self.assertEqual([t['id'] for t in clientlock.tickets(self.p)], ['me'])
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
