"""Unit tests for rampguard.py: the rules on made-up ramps, whose client is whose, and ensure() without a real guard."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rampguard  # noqa: E402
from rampguard import BURST, GRACE, LAST, RETRY, Guard  # noqa: E402

NORMAL, BRIGHT, CUSTOM = (tuple([v] * 768) for v in (1, 2, 3))


class Rules(unittest.TestCase):
    def setUp(self):
        self.wrote, self.log = [], []
        self.g = Guard(lambda d, r: self.wrote.append((d, r)) or True, self.log.append, lambda r: r == NORMAL)

    def look(self, t, ramp, own=False, other=False):
        self.g.procs(t, {'D': ramp}, own, other)

    def test_put_back_during_and_after(self):
        self.look(0, NORMAL)
        self.look(1, NORMAL, own=True)
        self.g.ramps(1.1, {'D': BRIGHT})
        self.assertEqual([('D', NORMAL)], self.wrote)
        self.look(2, BRIGHT, own=True)
        self.look(3, BRIGHT)                                # ended, or killed, bright
        self.assertEqual([('D', NORMAL)] * 3, self.wrote)
        self.look(3 + GRACE, NORMAL)
        self.g.ramps(9, {'D': BRIGHT})                      # at rest: nothing
        self.assertEqual(3, len(self.wrote))

    def test_overlapping_clients_keep_one_original(self):
        self.look(0, NORMAL)
        for t in range(1, 6):
            self.look(t, BRIGHT, own=t != 3)
        self.assertEqual(NORMAL, self.g.original['D'])
        self.assertEqual({('D', NORMAL)}, set(self.wrote))

    def test_a_client_in_the_first_look(self):
        self.look(0, BRIGHT, own=True)
        self.g.ramps(1, {'D': CUSTOM})
        self.assertEqual(([], {}), (self.wrote, self.g.original))
        self.look(2, NORMAL, own=True)                      # plain: the original at any time
        self.g.ramps(3, {'D': BRIGHT})
        self.assertEqual([('D', NORMAL)], self.wrote)

    def test_nothing_is_written_beside_another_client(self):
        self.look(0, NORMAL)
        self.look(1, BRIGHT, own=True, other=True)
        self.g.ramps(1.5, {'D': CUSTOM})
        self.look(2, BRIGHT, other=True)
        self.assertEqual([], self.wrote)
        self.look(3, BRIGHT)                                # both ended, and one was the harness's
        self.assertEqual([('D', NORMAL)], self.wrote)

    def test_a_change_beside_another_client_is_logged_once(self):
        self.look(0, NORMAL)
        self.look(1, NORMAL, own=True, other=True)
        self.log.clear()
        for t, r in ((1.1, NORMAL), (1.2, BRIGHT), (1.3, BRIGHT), (1.4, CUSTOM), (1.5, NORMAL), (1.6, CUSTOM)):
            self.g.ramps(t, {'D': r})
        self.assertEqual(2, len(self.log))
        self.assertTrue(all('left alone beside another client' in s for s in self.log), self.log)
        self.assertEqual([], self.wrote)
        self.g.ramps(2, {})
        self.g.ramps(2.1, {})
        self.assertEqual(2, len(self.log))                  # already told
        self.g.ramps(3, {'D': NORMAL})
        self.g.ramps(4, {})
        self.assertEqual('D cannot be read beside another client', self.log[-1])

    def test_another_client_starts_as_a_change_is_seen(self):
        self.look(0, NORMAL, own=True)
        self.g.put = lambda d, r: None                      # its last look found another client
        self.g.ramps(1, {'D': BRIGHT})
        self.assertIn('left alone beside another client', self.log[-1])

    def test_only_another_client(self):
        self.look(0, NORMAL)
        self.look(1, BRIGHT, other=True)
        for t in (2, 9, 10):                                # what it left is neither undone nor the new original
            self.look(t, BRIGHT)
        self.assertEqual(([], NORMAL), (self.wrote, self.g.original['D']))

    def test_a_change_without_a_client_is_the_new_original(self):
        self.look(0, NORMAL)
        self.look(1, CUSTOM)
        self.assertEqual(([], CUSTOM), (self.wrote, self.g.original['D']))

    def test_the_first_original_must_be_plain(self):
        self.look(0, BRIGHT)
        self.look(1, BRIGHT)
        self.assertEqual({}, self.g.original)
        self.assertEqual(1, len(self.log))                  # said once
        self.look(2, NORMAL)
        self.assertEqual(NORMAL, self.g.original['D'])

    def test_unreadable(self):
        self.look(0, NORMAL)
        self.g.procs(1, {}, True, False)
        self.g.ramps(2, {})
        self.assertEqual([], self.wrote)

    def test_an_unreadable_ramp_is_told_once_and_when_it_reads_again(self):
        self.look(0, NORMAL)
        self.look(1, NORMAL, own=True)
        self.log.clear()
        for t in (2, 2.1, 2.2):
            self.g.ramps(t, {})
        self.g.ramps(3, {'D': NORMAL})
        self.g.ramps(4, {'D': NORMAL})
        self.assertEqual(['D cannot be read', 'D is read again'], self.log)
        self.g.ramps(5, {})
        self.g.procs(6, {}, True, True)
        self.g.procs(7, {}, True, False)                    # the other client ended: told anew
        self.assertEqual('D cannot be read', self.log[-1])

    def test_a_burst_slows_down_and_the_last_ramp_is_still_put_back(self):
        self.look(0, NORMAL)
        self.look(1, NORMAL, own=True)
        for i in range(1000):
            self.g.ramps(1 + i * .004, {'D': BRIGHT})
        n = len(self.wrote)
        self.assertTrue(BURST <= n <= BURST + 4 / RETRY + 1, n)
        self.look(7, BRIGHT)                                # ended bright: put back all the same
        self.assertEqual(n + 1, len(self.wrote))

    def test_a_refusal_is_tried_again_after_the_client(self):
        answers = [False, False, True]
        self.g.put = lambda d, r: self.wrote.append((d, r)) or answers.pop(0)
        self.look(0, NORMAL)
        self.look(1, BRIGHT, own=True)
        self.g.ramps(1.5, {'D': BRIGHT})                    # too early
        self.assertEqual(1, len(self.wrote))
        self.look(2 + RETRY, BRIGHT)
        self.look(2 + GRACE + 2 * RETRY, BRIGHT)            # past GRACE, but still wrong
        self.assertEqual((3, []), (len(self.wrote), answers))
        self.look(2 + GRACE + 3 * RETRY, NORMAL)
        self.assertFalse(self.g.active)

    def test_a_ramp_that_stays_wrong_is_told(self):
        self.g.put = lambda d, r: False
        self.look(0, NORMAL)
        self.look(1, BRIGHT, own=True)
        self.look(2 + LAST, BRIGHT)
        self.assertFalse(self.g.active)
        self.assertTrue(any('NOT put back' in x for x in self.log))

    def test_another_programs_ramp_does_not_outlive_it(self):
        self.look(0, NORMAL)
        self.look(1, CUSTOM)                                # set while the guard rests
        self.look(2, CUSTOM, own=True)
        self.g.ramps(2.1, {'D': NORMAL})                    # its program ended and restored the plain curve
        self.look(2.2, NORMAL, own=True)
        self.g.ramps(2.3, {'D': BRIGHT})
        self.assertEqual([('D', NORMAL)], self.wrote)

    def test_not_now(self):
        self.g.put = lambda d, r: None                      # the user's game started since the last look
        self.look(0, NORMAL)
        self.look(1, BRIGHT, own=True)
        self.assertEqual({}, self.g.writes)

    def test_a_killed_guards_originals_are_put_back(self):
        g = Guard(self.g.put, self.log.append, lambda r: r == NORMAL, saved={'D': NORMAL}, now=5)
        g.procs(5, {'D': BRIGHT}, False, False)
        self.assertEqual([('D', NORMAL)], self.wrote)

    def test_plain(self):
        for k in (256, 257):
            self.assertTrue(rampguard.plain(tuple(i * k for i in range(256)) * 3))
        self.assertFalse(rampguard.plain(tuple(min(65535, i * 300) for i in range(256)) * 3))


class Ours(unittest.TestCase):
    def test_paths(self):
        root = os.path.join(tempfile.gettempdir(), 'poc')
        yes = [('inst', 'a', 'release', 'client.exe'), ('release', 'client.exe')]
        no = [('build', 'client.exe'), ('instx', 'client.exe'), ('..', 'poc2', 'inst', 'client.exe')]
        for parts in yes:
            self.assertTrue(rampguard.is_ours(os.path.join(root, *parts), [None, root]), parts)
        for parts in no:
            self.assertFalse(rampguard.is_ours(os.path.join(root, *parts), [None, root]), parts)


class BesideThePlayersGame(unittest.TestCase):
    """The user's own game beside a harness client: only one that may set a ramp stops the guard's writes."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = os.path.realpath(t.name)
        self.log, c = [], rampguard.Clients.__new__(rampguard.Clients)
        c.say, c.want, c.known, c.no_ramp, c.answer = self.log.append, 'want', {}, {}, (False, False)
        self.paths, self.c = {}, c
        c.pids, c.path = lambda: list(self.paths), lambda pid: self.paths[pid]
        p = mock.patch.object(rampguard, 'wanted_roots', lambda f: [os.path.join(self.root, 'data')])
        p.start()
        self.addCleanup(p.stop)

    def exe(self, folder, name='enb_transitional_client.exe', what=b'MZ', **dlls):
        d = os.path.join(self.root, folder)
        os.makedirs(d, exist_ok=True)
        for n, b in ((name, what), *((k + '.dll', v) for k, v in dlls.items())):
            with open(os.path.join(d, n), 'wb') as h:
                h.write(b)
        return os.path.join(d, name)

    def test_who_sets_no_ramp(self):
        names = b'..SetDeviceGammaRamp..'
        self.assertTrue(rampguard.sets_no_ramp(self.exe('new', enb_vfs=b'MZ')))
        self.assertFalse(rampguard.sets_no_ramp(self.exe('old', what=names)))
        self.assertFalse(rampguard.sets_no_ramp(self.exe('dll', d3d8=names)))
        self.assertFalse(rampguard.sets_no_ramp(self.exe('retail', name='client.exe')))
        self.assertFalse(rampguard.sets_no_ramp(os.path.join(self.root, 'gone', 'enb_transitional_client.exe')))

    def test_look(self):
        self.paths[1] = self.exe('game')
        self.assertEqual((False, False), self.c.look())
        self.assertIn('NOT a harness client', self.log[0])      # rampcheck.py goes on counting it as another client
        self.paths[2] = self.exe(os.path.join('data', 'release'), 'client.exe', b'SetDeviceGammaRamp')
        self.assertEqual((True, False), self.c.look())
        self.paths[3] = self.exe('old', what=b'SetDeviceGammaRamp')
        self.assertEqual((True, True), self.c.look())
        del self.paths[3]
        self.paths[4] = None                                    # its path cannot be read
        self.assertEqual((True, True), self.c.look())
        self.paths[4] = self.paths[1]
        self.assertEqual((True, False), self.c.look())
        self.paths = {1: self.exe('old2', what=b'SetDeviceGammaRamp')}
        self.c.pids = lambda: []
        self.c.look()
        self.c.pids = lambda: list(self.paths)
        self.assertEqual((False, True), self.c.look())          # the PID is another program's now

    def test_a_pid_that_passed_to_another_game_between_two_looks(self):
        self.paths[1] = self.exe('game')
        self.assertEqual((False, False), self.c.look())
        self.paths[1] = self.exe('old', what=b'SetDeviceGammaRamp')
        self.assertEqual((False, True), self.c.look())


class Ensure(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root, self.said = t.name, []

    def beat(self, displays=1, guarded=1, age=0):
        f = rampguard.files(self.root)['beat']
        with open(f, 'w', encoding='utf-8') as h:
            json.dump({'pid': os.getpid(), 'displays': displays, 'guarded': guarded}, h)
        os.utime(f, (time.time() - age,) * 2)

    def ensure(self, spawn):
        with mock.patch.object(rampguard, 'spawn', spawn), mock.patch.object(rampguard, 'START', .2), \
                mock.patch.object(rampguard.sys, 'platform', 'win32'):
            return rampguard.ensure(self.said.append, self.root)

    def test_a_running_guard_is_used(self):
        self.beat()
        spawn = mock.Mock()
        self.assertEqual(os.getpid(), self.ensure(spawn)['pid'])
        spawn.assert_not_called()
        self.assertTrue(rampguard.wanted(rampguard.files(self.root)['want']))

    def test_an_old_beat_starts_one(self):
        self.beat(age=60)
        self.assertEqual(os.getpid(), self.ensure(mock.Mock(side_effect=lambda root: self.beat() or True))['pid'])

    def test_a_dead_guards_beat_is_not_one(self):
        self.beat()
        with mock.patch('clientlock.pid_alive', return_value=False):
            self.assertIsNone(rampguard.beat(self.root))

    def test_none_comes_and_the_run_is_told(self):
        for spawn in (mock.Mock(), mock.Mock(side_effect=OSError('no'))):
            self.assertIsNone(self.ensure(spawn))
            self.assertIn('NOT running', self.said[-1])

    def test_an_unguarded_display_is_told(self):
        self.beat(displays=2)
        self.ensure(mock.Mock())
        self.assertIn('only 1 of 2', self.said[-1])
        self.beat(displays=0, guarded=0)
        self.ensure(mock.Mock())
        self.assertIn('nothing to guard', self.said[-1])

    def test_a_strange_beat_does_not_fail_the_run(self):
        with open(rampguard.files(self.root)['beat'], 'w', encoding='utf-8') as h:
            h.write('[1]')
        self.assertIsNone(self.ensure(mock.Mock()))
        self.assertIn('NOT running', self.said[-1])

    def test_a_guard_in_the_runs_job_is_told(self):
        self.ensure(mock.Mock(side_effect=lambda root: self.beat()))
        self.assertIn("ends with this run's job", self.said[-1])

    def test_the_runs_folders_add_up(self):
        for roots in (['A', None], ['B', 'A']):
            rampguard.want(self.root, roots)
        self.assertEqual(['A', 'B'], rampguard.wanted_roots(rampguard.files(self.root)['want']))


@unittest.skipUnless(sys.platform == 'win32', 'the system start time is read from Windows')
class Watch(unittest.TestCase):
    """The guard's own loop on a made-up display and process list, in real time."""

    PLAIN = tuple(i * 257 for i in range(256)) * 3

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.f = rampguard.files(t.name)
        self.now, self.clients = self.PLAIN, (False, False)
        self.log = []

    def refresh(self):
        pass

    def read(self):
        return {'D': self.now}

    def put(self, d, r):
        self.now = r
        return True

    def look(self):
        return self.clients

    def until(self, what):
        end = time.monotonic() + 10
        while not what():
            self.assertLess(time.monotonic(), end, self.log)
            time.sleep(.01)

    def run_guard(self):
        t = threading.Thread(target=rampguard.watch, args=(self.f, self.log.append, self, self), daemon=True)
        t.start()
        return t

    def test_a_session(self):
        with mock.patch.object(rampguard, 'IDLE', .5), mock.patch.object(rampguard, 'GRACE', .3):
            t = self.run_guard()
            self.until(lambda: rampguard.read_json(self.f['beat']))
            self.clients = (True, False)
            self.until(lambda: os.path.exists(self.f['saved']))
            self.now = BRIGHT
            self.until(lambda: self.now == self.PLAIN)
            self.clients = (True, True)                     # the user's game: hands off
            self.now = BRIGHT
            time.sleep(.5)
            self.assertEqual(BRIGHT, self.now)
            self.clients = (False, False)
            self.until(lambda: self.now == self.PLAIN)
            t.join(10)
            self.assertFalse(t.is_alive(), self.log)
        self.assertEqual([False, False], [os.path.exists(self.f[k]) for k in ('beat', 'saved')])

    def test_after_a_killed_guard(self):
        rampguard.write_json(self.f['saved'], {'D': self.PLAIN})
        self.now = BRIGHT
        with mock.patch.object(rampguard, 'IDLE', .5), mock.patch.object(rampguard, 'GRACE', .3):
            self.run_guard().join(10)
        self.assertEqual((self.PLAIN, False), (self.now, os.path.exists(self.f['saved'])), self.log)

    def test_a_ramp_not_put_back_stays_saved(self):
        self.put = lambda d, r: False
        with mock.patch.object(rampguard, 'IDLE', .5), mock.patch.object(rampguard, 'LAST', .3):
            t = self.run_guard()
            self.until(lambda: rampguard.read_json(self.f['beat']))
            self.clients = (True, False)
            self.until(lambda: os.path.exists(self.f['saved']))
            self.now = BRIGHT
            self.clients = (False, False)
            t.join(10)
        self.assertFalse(t.is_alive(), self.log)
        self.assertEqual({'D': self.PLAIN}, rampguard.left_behind(self.f['saved'], 0))

    def test_files_that_cannot_be_removed_do_not_keep_the_guard(self):
        rampguard.write_json(self.f['saved'], {'D': self.PLAIN})
        with mock.patch.object(rampguard, 'IDLE', .5), mock.patch.object(rampguard, 'GRACE', .3), \
                mock.patch.object(rampguard.os, 'remove', side_effect=PermissionError):
            t = self.run_guard()
            t.join(10)
            self.assertFalse(t.is_alive(), self.log)

    def test_the_system_start_after_a_month(self):
        month = 30 * 86400 * 1000

        def ticks():
            return month if getattr(ticks, 'restype', None) is rampguard.ctypes.c_uint64 else month - 2 ** 32
        with mock.patch.object(rampguard.ctypes, 'WinDLL', return_value=mock.Mock(GetTickCount64=ticks)):
            self.assertAlmostEqual(time.time() - month / 1000, rampguard.boot_time(), delta=5)

    def test_originals_from_before_the_system_start_are_not_used(self):
        rampguard.write_json(self.f['saved'], {'D': self.PLAIN})
        self.assertEqual({'D': self.PLAIN}, rampguard.left_behind(self.f['saved'], time.time() - 60))
        self.assertEqual({}, rampguard.left_behind(self.f['saved'], time.time() + 60))
        os.utime(self.f['saved'], (time.time() - rampguard.SAVED - 60,) * 2)
        self.assertEqual({}, rampguard.left_behind(self.f['saved'], 0))


if __name__ == '__main__':
    unittest.main()
