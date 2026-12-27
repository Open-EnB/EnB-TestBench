"""e2e's choice of the mss32log proxy (audio_proxy_wanted) and clientrun's use_audio_log without a log: the proxy in
every virtual-clock run in an instance, its log only with --audio (contract C-STA-1 "audio")."""
import contextlib
import io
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


class AbsentObserverFailsTheSession(unittest.TestCase):
    """--audio-observer: without the passive proxy's own log a silent real-time guard proves nothing."""

    def run_on(self, first_line):
        with tempfile.TemporaryDirectory() as out:
            if first_line is not None:
                with open(os.path.join(out, 'audio-observer.jsonl'), 'w', encoding='utf-8') as f:
                    f.write(first_line)
            res = {'name': 'a', 'passed': False, 'failure': f'{e2e.STANDIN_HIT} a:3: stub', 'expected_fail': 'a stand-in'}
            lines = e2e.fail_audio_observer_silent(out, [res])
            if lines:
                with open(os.path.join(out, 'result-a.json'), encoding='utf-8') as f:
                    self.assertFalse(json.load(f)['passed'])
            return len(lines), e2e.verdict(res)

    def test_a_passive_header_changes_nothing(self):
        self.assertEqual(self.run_on('{"i":0,"ev":"log","version":1,"passive":1}\n'), (0, 'XFAIL'))

    def test_no_log_an_empty_one_or_another_proxy_fails(self):
        for first in (None, '', 'not json\n', '[]\n', '{"i":0,"ev":"log","version":1}\n'):
            with self.subTest(first=first):
                self.assertEqual(self.run_on(first), (1, 'FAIL'))


class MilesGuardIsNeverExpected(unittest.TestCase):
    """An expected-fail scenario that hit its stand-in AND made a real-time Miles call is FAIL, and so is the batch."""

    def result(self, out):
        res = {'name': 'a', 'passed': False, 'failure': f'{e2e.STANDIN_HIT} a:3: stub', 'expected_fail': 'a stand-in'}
        self.assertEqual(e2e.verdict(res), 'XFAIL')
        with open(os.path.join(out, e2e.MILES_GUARD_LOG), 'w') as f:
            f.write('AIL_sample_status caller=00401000\n')
        e2e.fail_miles_realtime(out, [res])
        return res

    def test_the_scenario_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = self.result(tmp)
            self.assertEqual(e2e.verdict(res), 'FAIL')
            # on its own, whatever the reason reads
            self.assertEqual(e2e.verdict(dict(res, failure=f'{e2e.STANDIN_HIT} a:3: stub')), 'FAIL')

    def test_the_batch_reads_res_fail_even_when_e2e_exits_0(self):
        def run_one(cmd, env, log_path, prefix='  '):
            session = os.path.join(os.path.splitext(log_path)[0], 'session')
            os.makedirs(session, exist_ok=True)
            self.result(session)
            return 0, 1.0
        same = lambda a, b, scs, runner=None: {sc: ('SAME', 'x') for sc in scs}   # noqa: E731
        for runs, total in (('2', '1/1'), ('1', '0/0')):
            with tempfile.TemporaryDirectory() as tmp, \
                 mock.patch.object(detrun, 'default_clientlock', return_value=os.path.join(tmp, 'none')), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value={}), \
                 mock.patch.object(detrun, 'resolve_target', side_effect=lambda k, exe=None: (f'/{k}.exe', None)), \
                 mock.patch.object(detrun, 'get_barrier_env', return_value=(
                     {'D3D8SHOT_BARRIER_LOADER': '1,2', 'D3D8SHOT_BARRIER_EXIT': '3'}, False)), \
                 mock.patch.object(detrun, '_run_one', side_effect=run_one), \
                 mock.patch.object(detrun, 'compare_pair', side_effect=same):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = detrun.main(['s', '--retail', runs, '--no-lock', '--out', os.path.join(tmp, 'out')])
            last = buf.getvalue().strip().splitlines()[-1]
            self.assertEqual(rc, 1, buf.getvalue())
            self.assertTrue(last.startswith(f'RES FAIL {total} exit=1 fail=[miles-realtime:retail-1'), last)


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
