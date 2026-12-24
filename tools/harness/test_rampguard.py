"""Unit tests for rampguard.py: the rules on made-up ramps, whose client is whose, and ensure() without a real guard."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rampguard  # noqa: E402
from rampguard import BURST, GRACE, Guard  # noqa: E402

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

    def test_gives_up_until_no_client_runs(self):
        self.look(0, NORMAL)
        self.look(1, NORMAL, own=True)
        for i in range(100):
            self.g.ramps(1 + i * .01, {'D': BRIGHT})
        self.assertEqual(BURST, len(self.wrote))
        self.look(10, NORMAL)
        self.look(11, BRIGHT, own=True)
        self.assertEqual(BURST + 1, len(self.wrote))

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


class Ensure(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root, self.said = t.name, []

    def beat(self, displays=1, guarded=1, age=0):
        f = rampguard.files(self.root)['beat']
        with open(f, 'w', encoding='utf-8') as h:
            json.dump({'pid': 7, 'displays': displays, 'guarded': guarded}, h)
        os.utime(f, (time.time() - age,) * 2)

    def ensure(self, spawn):
        with mock.patch.object(rampguard, 'spawn', spawn), mock.patch.object(rampguard, 'START', .2), \
                mock.patch.object(rampguard.sys, 'platform', 'win32'):
            return rampguard.ensure(self.said.append, self.root)

    def test_a_running_guard_is_used(self):
        self.beat()
        spawn = mock.Mock()
        self.assertEqual(7, self.ensure(spawn)['pid'])
        spawn.assert_not_called()
        self.assertTrue(rampguard.wanted(rampguard.files(self.root)['want']))

    def test_an_old_beat_starts_one(self):
        self.beat(age=60)
        self.assertEqual(7, self.ensure(mock.Mock(side_effect=lambda root: self.beat()))['pid'])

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


if __name__ == '__main__':
    unittest.main()
