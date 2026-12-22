"""e2e's choice of the mss32log proxy (audio_proxy_wanted) and clientrun's use_audio_log without a log: the proxy in
every virtual-clock run in an instance, its log only with --audio (contract C-STA-1 "audio")."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import e2e  # noqa: E402
import clientrun  # noqa: E402
import detrun  # noqa: E402


class AudioProxyWanted(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.built = os.path.join(self.tmp, 'mss32.dll')
        open(self.built, 'wb').close()
        self.missing = os.path.join(self.tmp, 'none.dll')

    def test_cases(self):
        w = e2e.audio_proxy_wanted
        self.assertEqual(w(True, False, None, self.missing), (True, None))          # --audio: always
        self.assertEqual(w(False, True, 'dr-1', self.built), (True, None))          # virtual clock, instance, built
        self.assertEqual(w(False, False, 'dr-1', self.built), (False, None))        # real clock: as before
        self.assertEqual(w(False, True, None, self.built), (False, None))           # no instance: never
        on, why = w(False, True, 'dr-1', self.missing)                              # not built: noted, not loaded
        self.assertFalse(on)
        self.assertIn('no audio reporter', why)


class MilesGuardFailsTheSession(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.out, ignore_errors=True)
        self.results = [{'name': 'a', 'passed': True, 'failure': None, 'expected_fail': False},
                        {'name': 'b', 'passed': False, 'failure': 'b:3: late', 'expected_fail': False}]

    def test_no_file_changes_nothing(self):
        before = [dict(r) for r in self.results]
        self.assertEqual(e2e.fail_miles_realtime(self.out, self.results), [])
        self.assertEqual(self.results, before)
        self.assertEqual(os.listdir(self.out), [])

    def test_a_recorded_call_fails_every_result_and_the_health(self):
        session = os.path.join(self.out, 'session')
        os.mkdir(session)
        with open(os.path.join(session, e2e.MILES_GUARD_LOG), 'w') as f:
            f.write('AIL_sample_status caller=00401000\n')
        lines = e2e.fail_miles_realtime(session, self.results)
        self.assertIn('AIL_sample_status', lines[0])
        self.assertEqual([e2e.verdict(r) for r in self.results], ['FAIL', 'FAIL'])
        self.assertTrue(self.results[1]['failure'].startswith('b:3: late; '))
        with open(os.path.join(session, 'result-a.json'), encoding='utf-8') as f:
            self.assertFalse(json.load(f)['passed'])
        health = detrun.run_health(self.out)
        self.assertEqual(health['miles_realtime'], 1)
        self.assertIn('REAL TIME LEAKED: miles_realtime 1', detrun.health_line('ours-1', health))


class UseAudioLogWithoutLog(unittest.TestCase):
    def test_pops_the_log_variable(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        src, inst = os.path.join(tmp, 'src'), os.path.join(tmp, 'inst')
        os.makedirs(src)
        os.makedirs(inst)
        open(os.path.join(src, 'Mss32.dll'), 'wb').close()
        proxy = os.path.join(tmp, 'proxy.dll')
        open(proxy, 'wb').close()
        fake = mock.Mock(name='i', source=os.path.join(src, 'client.exe'), dir=inst)
        fake.name = 'dr-1'
        fake.source = src
        with mock.patch.object(clientrun, 'AUDIO_PROXY', proxy):
            env = {'MSS32LOG_FILE': 'stale.jsonl'}
            clientrun.Inst.use_audio_log(fake, env, None)
            self.assertNotIn('MSS32LOG_FILE', env)                                  # the proxy without its log
            self.assertTrue(os.path.exists(os.path.join(inst, 'mss32r.dll')))
            env = {}
            clientrun.Inst.use_audio_log(fake, env, 'audio.jsonl')
            self.assertEqual(env['MSS32LOG_FILE'], 'audio.jsonl')


if __name__ == '__main__':
    unittest.main()
