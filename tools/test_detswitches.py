"""Unit tests for detswitches (the clock layer's per-exe switches) and where clientrun sets them (no game, no exe)."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'harness'))
import detswitches  # noqa: E402

FOUND = {'D3D8SHOT_BARRIER_LOADER': '94A070,C01280', 'D3D8SHOT_BARRIER_EXIT': '40C39C',
         'D3D8SHOT_CLOCK_NOADVANCE': '9CF013', 'D3D8SHOT_CLOCK_REBASE': 'B72FF8,BE3A6C',
         'D3D8SHOT_CLOCK_LOADPRESENT': '742835,7446FD',
         'D3D8SHOT_LODTRACE_AT': '96F180,96F4B5,C07540,C07548,C0754C',
         'D3D8SHOT_BARRIER_RELEASE': '9FBA30,9FBA57,9FBB49', 'D3D8SHOT_DRAWTAG_SKIN': '9797A0,979AC0'}


def fake_detcensus(found, calls, returncode=0):
    def run(cmd, **_kw):
        calls.append(cmd)
        out = '# comment\n' + ''.join(f'{k}={v}\n' for k, v in found.items())
        return subprocess.CompletedProcess(cmd, returncode, stdout=out, stderr='')
    return run


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.exe = self.file('client-exact.exe', b'MZ-v1')
        self.cache = os.path.join(self.tmp.name, 'cache.json')
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def file(self, name, content):
        path = os.path.join(self.tmp.name, name)
        with open(path, 'wb') as f:
            f.write(content)
        return path


class Derive(Base):
    def derive(self, map_path=None):
        return detswitches.derive(self.exe, map_path, self.cache, fake_detcensus(FOUND, self.calls))

    def test_cached_by_exe_and_map_hash(self):
        self.assertEqual(self.derive(), (FOUND, False))
        self.assertEqual(self.derive(), (FOUND, True))
        self.assertNotIn('--map', self.calls[0])
        m = self.file('client-exact.map', b'map v1')
        self.assertEqual(self.derive(m), (FOUND, False))
        self.assertIn('--map', self.calls[-1])
        self.file('client-exact.map', b'map v2')
        self.assertFalse(self.derive(m)[1])
        self.file('client-exact.exe', b'MZ-v2')
        self.assertFalse(self.derive(m)[1])
        self.assertEqual(len(self.calls), 4)

    def test_another_detcensus_derives_again(self):
        self.derive()
        with mock.patch.object(detswitches, 'DETCENSUS', self.file('detcensus.py', b'# newer')):
            self.assertFalse(self.derive()[1])

    def test_failure_is_an_error_and_not_cached(self):
        for found, rc in ((FOUND, 1), ({}, 0)):
            with self.assertRaises(RuntimeError):
                detswitches.derive(self.exe, None, self.cache, fake_detcensus(found, self.calls, rc))
        self.assertFalse(os.path.exists(self.cache))


class Apply(Base):
    def apply(self, env, found=FOUND, returncode=0):
        return detswitches.apply(env, self.exe, self.cache, fake_detcensus(found, self.calls, returncode))

    def test_sets_all_seven(self):
        env = {}
        line = self.apply(env)
        self.assertEqual(env, FOUND)
        self.assertNotIn('WARNING', line)

    def test_map_beside_the_exe_is_read(self):
        self.file('client-exact.map', b'map')
        self.apply({})
        self.assertIn(os.path.join(self.tmp.name, 'client-exact.map'), self.calls[0])

    def test_set_by_hand_wins_an_empty_one_too(self):
        env = {'D3D8SHOT_CLOCK_REBASE': '', 'D3D8SHOT_BARRIER_EXIT': '1234'}
        self.apply(env)
        self.assertEqual(env, dict(FOUND, D3D8SHOT_CLOCK_REBASE='', D3D8SHOT_BARRIER_EXIT='1234'))

    def test_all_by_hand_derives_nothing(self):
        env = dict.fromkeys(detswitches.NAMES, '1')
        self.apply(env)
        self.assertEqual(self.calls, [])

    def test_partial_and_failed_derivations_warn(self):
        env = {}
        line = self.apply(env, found={'D3D8SHOT_BARRIER_EXIT': '40C39C'})
        self.assertEqual(env, {'D3D8SHOT_BARRIER_EXIT': '40C39C'})
        self.assertIn('WARNING', line)
        self.assertIn('D3D8SHOT_CLOCK_REBASE', line)
        os.remove(self.cache)
        env = {}
        self.assertIn('WARNING', self.apply(env, returncode=2))
        self.assertEqual(env, {})


class TurnOn(unittest.TestCase):
    def test_det_is_the_virtual_clock_and_the_draw_log(self):
        env = {}
        detswitches.turn_on(env)
        self.assertEqual(env, {'D3D8SHOT_CLOCK': 'virtual', 'D3D8SHOT_DRAWLOG': '1'})
        env = {'D3D8SHOT_CLOCK': 'virtual-fast'}
        detswitches.turn_on(env)
        self.assertEqual(env['D3D8SHOT_CLOCK'], 'virtual-fast')


class UseProxy(Base):
    def setUp(self):
        super().setUp()
        try:
            import clientrun
        except (ImportError, AttributeError, OSError):
            self.skipTest('clientrun needs Windows')
        self.cp = clientrun
        self.proxy = self.file('d3d8.dll.built', b'proxy')

    def use_proxy(self, env):
        inst = self.cp.Inst('unit', self.exe)
        inst.dir = os.path.join(self.tmp.name, 'release')
        os.makedirs(inst.dir, exist_ok=True)
        with mock.patch.object(self.cp, 'PROXY', self.proxy), \
                mock.patch.object(detswitches, 'derive', return_value=(FOUND, False)) as derive:
            inst.use_proxy(env, self.tmp.name)
        return inst, derive

    def test_virtual_clock_gets_the_exe_switches(self):
        env = {'D3D8SHOT_CLOCK': 'virtual'}
        inst, derive = self.use_proxy(env)
        self.assertEqual({k: env[k] for k in FOUND}, FOUND)
        self.assertEqual(derive.call_args[0][0], self.exe)
        self.assertIn('D3D8SHOT_CLOCK_REBASE=B72FF8,BE3A6C', inst.det_switches)
        self.assertEqual(env['TZ'], 'UTC0')

    def test_real_clock_gets_none(self):
        for env in ({}, {'D3D8SHOT_CLOCK': 'census'}):
            inst, derive = self.use_proxy(env)
            self.assertFalse(set(FOUND) & set(env))
            self.assertIsNone(inst.det_switches)
            derive.assert_not_called()


if __name__ == '__main__':
    unittest.main()
