"""Offline unit tests for tools/harness/detrun.py (standard library only; no client or server run).

    python -m unittest tools/test_detrun.py
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'harness'))

import baseline  # noqa: E402
import detrun  # noqa: E402


class ParseCompareRunsTest(unittest.TestCase):
    def test_parses_same_and_diff_lines(self):
        out = (
            'baseline: dir1: 1 older session folder(s) of an earlier run left out\n'
            'sc_ok: SAME 4 packets, 1 shots equal, 1 draw logs equal, audio equal (3 items)\n'
            'sc_bad: DIFF shot one: 2 pixel(s) differ, box 10,20-12,21; audio: item 1: start vs stop\n'
            'baseline compare-runs: 1 of 2 scenarios the same\n'
        )
        res = detrun.parse_compare_runs(out, ['sc_ok', 'sc_bad'])
        self.assertEqual(res['sc_ok'], ('SAME', '4 packets, 1 shots equal, 1 draw logs equal, audio equal (3 items)'))
        self.assertEqual(res['sc_bad'], ('DIFF', 'shot one: 2 pixel(s) differ, box 10,20-12,21; audio: item 1: start vs stop'))

    def test_missing_results_reports_baseline_error(self):
        out = 'baseline: no result-*.json in /tmp/r1\n'
        res = detrun.parse_compare_runs(out, ['_det_idle'])
        self.assertEqual(res['_det_idle'], ('DIFF', 'baseline: no result-*.json in /tmp/r1'))


class TableFormattingTest(unittest.TestCase):
    def test_table_from_canned_compare_results(self):
        retail_labels = ['retail-1', 'retail-2', 'retail-3']
        ours_labels = ['ours-1', 'ours-2']
        scenarios = ['_det_idle', 'ts_charselect']
        canned = {
            ('retail-1', 'retail-2'): detrun.parse_compare_runs(
                '_det_idle: SAME 0 packets, 0 shots equal, 0 draw logs equal, audio equal (6 items)\n'
                'ts_charselect: SAME 12 packets, 2 shots equal, 2 draw logs equal, audio equal (4 items)\n',
                scenarios,
            ),
            ('retail-1', 'retail-3'): detrun.parse_compare_runs(
                '_det_idle: SAME 0 packets, 0 shots equal, 0 draw logs equal, audio equal (6 items)\n'
                'ts_charselect: DIFF shot list: 3 pixel(s) differ, box 100,200-103,201\n',
                scenarios,
            ),
            ('retail-2', 'retail-3'): detrun.parse_compare_runs(
                '_det_idle: SAME 0 packets, 0 shots equal, 0 draw logs equal, audio equal (6 items)\n'
                'ts_charselect: DIFF shot list: 3 pixel(s) differ, box 100,200-103,201\n',
                scenarios,
            ),
            ('ours-1', 'retail-1'): detrun.parse_compare_runs(
                '_det_idle: SAME 0 packets, 0 shots equal, 0 draw logs equal, audio equal (6 items)\n'
                'ts_charselect: DIFF draw log list: draw 4 world[12]: 0 vs 0.001; audio: item 2: start s a.wav vs stop s a.wav\n',
                scenarios,
            ),
            ('ours-2', 'retail-1'): detrun.parse_compare_runs(
                '_det_idle: SAME 0 packets, 0 shots equal, 0 draw logs equal, audio equal (6 items)\n'
                'ts_charselect: SAME 12 packets, 2 shots equal, 2 draw logs equal, audio equal (4 items)\n',
                scenarios,
            ),
        }
        table = detrun.format_table(scenarios, retail_labels, ours_labels, canned)
        lines = table.splitlines()
        self.assertTrue(lines[0].startswith('Scenario'))
        self.assertIn('Pair', lines[0])
        self.assertIn('Verdict', lines[0])
        self.assertIn('Detail', lines[0])
        # 2 scenarios * (3 retail pairs + 2 ours pairs) = 10 data rows + 2 header lines + 1 summary line
        self.assertEqual(len(lines), 13)
        # _det_idle rows come before ts_charselect rows; retail pairs before ours vs retail-1
        data_rows = lines[2:-1]
        self.assertEqual([r.split()[0] for r in data_rows[:5]], ['_det_idle'] * 5)
        self.assertEqual([r.split()[0] for r in data_rows[5:]], ['ts_charselect'] * 5)
        self.assertIn('retail-1 vs retail-2', data_rows[0])
        self.assertIn('ours-1 vs retail-1', data_rows[3])
        self.assertIn('shot list: 3 pixel(s) differ, box 100,200-103,201', data_rows[6])
        self.assertIn('draw log list: draw 4 world[12]: 0 vs 0.001', data_rows[8])
        self.assertEqual(
            lines[-1],
            'detrun: 7 of 10 comparisons SAME (retail pairs: 4/6 SAME; ours vs retail-1: 3/4 SAME)',
        )

    def test_ours_only_pairs(self):
        rp, op = detrun.comparison_pairs([], ['ours-1', 'ours-2'])
        self.assertEqual(rp, [])
        self.assertEqual(op, [('ours-1', 'ours-2')])
        table = detrun.format_table(['s'], [], ['ours-1', 'ours-2'], {
            ('ours-1', 'ours-2'): {'s': ('SAME', '0 packets, 0 shots equal, 0 draw logs equal, no audio')}
        })
        self.assertIn('ours pairs: 1/1 SAME', table)

    def test_single_run_no_pairs(self):
        table = detrun.format_table(['s'], ['retail-1'], [], {})
        self.assertIn('0 comparisons', table)


class BarrierCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.exe = os.path.join(self.tmp.name, 'client.exe')
        self.map = os.path.join(self.tmp.name, 'client.map')
        self.cache = os.path.join(self.tmp.name, 'barrier-cache.json')
        with open(self.exe, 'wb') as f:
            f.write(b'MZ-fake-exe-v1')
        with open(self.map, 'w', encoding='utf-8') as f:
            f.write('fake-map-v1')

    def tearDown(self):
        self.tmp.cleanup()

    def test_derives_caches_and_invalidates_on_hash_change(self):
        calls = []

        def fake_run(cmd, **_kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(
                cmd, 0,
                stdout='# comment\nD3D8SHOT_BARRIER_LOADER=94A070,C01280\nD3D8SHOT_BARRIER_EXIT=40C39C\n',
                stderr='',
            )

        env1, cached1 = detrun.get_barrier_env(self.exe, self.map, cache_path=self.cache, runner=fake_run)
        self.assertFalse(cached1)
        self.assertEqual(env1, {'D3D8SHOT_BARRIER_LOADER': '94A070,C01280', 'D3D8SHOT_BARRIER_EXIT': '40C39C'})
        self.assertEqual(len(calls), 1)
        self.assertIn('--exe', calls[0])
        self.assertIn('--map', calls[0])

        # Second call hits cache
        env2, cached2 = detrun.get_barrier_env(self.exe, self.map, cache_path=self.cache, runner=fake_run)
        self.assertTrue(cached2)
        self.assertEqual(env2, env1)
        self.assertEqual(len(calls), 1)

        # Updating exe changes hash and re-runs detcensus.py barrier
        with open(self.exe, 'wb') as f:
            f.write(b'MZ-fake-exe-v2')
        env3, cached3 = detrun.get_barrier_env(self.exe, self.map, cache_path=self.cache, runner=fake_run)
        self.assertFalse(cached3)
        self.assertEqual(len(calls), 2)
        self.assertEqual(env3, env1)


class CliAndCommandBuildersTest(unittest.TestCase):
    def test_parse_args_and_passthrough(self):
        a = detrun.parse_args([
            '_det_idle', 'ts_charselect', '--retail', '2', '--ours', '1',
            '--testserver', 'charselect_two', '--e2e-arg=--gate', '--', '--frame-input', 'foo',
        ])
        self.assertEqual(a.scenarios, ['_det_idle', 'ts_charselect'])
        self.assertEqual(a.retail, 2)
        self.assertEqual(a.ours, 1)
        self.assertEqual(a.testserver, 'charselect_two')
        self.assertEqual(a.extra_e2e, ['--gate', '--frame-input', 'foo'])

    def test_tag_goes_to_e2e(self):
        a = detrun.parse_args(['_det_login', '--tag', 'x', '--retail', '1'])
        self.assertEqual(a.extra_e2e, ['--tag', 'x'])
        self.assertEqual(detrun.parse_args(['_det_login', '--tag', '']).extra_e2e, ['--tag', ''])

    def test_parse_args_defaults(self):
        a = detrun.parse_args(['_det_idle'])
        self.assertEqual((a.retail, a.ours), (2, 1))
        b = detrun.parse_args(['_det_idle', '--retail', '3'])
        self.assertEqual((b.retail, b.ours), (3, 0))
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                detrun.parse_args(['_det_idle', '--retail', '0', '--ours', '0'])

    def test_env_and_cmd_builders(self):
        base = {'PATH': 'X'}
        env = detrun.build_run_env(dict(base, D3D8SHOT_BARRIER_EXIT='C'))
        self.assertEqual(env['D3D8SHOT_CLOCK'], 'virtual')
        self.assertEqual(env['D3D8SHOT_DRAWLOG'], '1')
        self.assertEqual(env['ENB_E2E_AUDIO'], '1')
        self.assertNotIn('D3D8SHOT_BARRIER_LOADER', env)      # use_proxy's, in the e2e child
        self.assertEqual(env['D3D8SHOT_BARRIER_EXIT'], 'C')
        self.assertNotIn('D3D8SHOT_CLOCK', base)

        cmd = detrun.build_e2e_cmd(
            ['_det_idle'], 'retail', r'X:\out\retail-1', 'detrun',
            testserver='charselect_two', extra_args=['--gate'],
        )
        self.assertEqual(
            cmd[1:],
            [detrun.E2E, '--instance', 'detrun', '--det', '--audio', '--out', r'X:\out\retail-1',
             '--retail', '--testserver', 'charselect_two', '--gate', 'run', '_det_idle'],
        )

        with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False) as tf:
            lock_file = tf.name
        try:
            locked = detrun.wrap_with_lock(cmd, 'detrun-retail-1', lock_file, wait_min=45)
            self.assertEqual(locked[:5], [sys.executable, lock_file, 'detrun-retail-1', '--wait', '45'])
            self.assertEqual(locked[5], '--')
            self.assertEqual(locked[6:], cmd)
        finally:
            os.remove(lock_file)


class MainOrchestrationTest(unittest.TestCase):
    def test_main_runs_each_under_lock_and_compares(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_file = os.path.join(tmp, 'clientlock.py')
            with open(lock_file, 'w', encoding='utf-8') as f:
                f.write('# dummy\n')
            out_dir = os.path.join(tmp, 'out')
            runs_seen = []

            def fake_run_one(cmd, env, log_path):
                runs_seen.append((cmd, dict(env), log_path))
                return 0, 1.0

            def fake_compare(dir_a, dir_b, scenarios, runner=None):
                a = os.path.basename(dir_a)
                b = os.path.basename(dir_b)
                if a == 'ours-1':
                    return {sc: ('DIFF', 'audio: item 0: open m a.mp3 vs open m b.mp3') for sc in scenarios}
                return {sc: ('SAME', '0 packets, 0 shots equal, 0 draw logs equal, audio equal (2 items)') for sc in scenarios}

            with mock.patch.object(detrun, 'default_clientlock', return_value=lock_file), \
                 mock.patch.object(detrun, 'resolve_target', side_effect=lambda k, exe=None: (f'/{k}.exe', None)), \
                 mock.patch.object(detrun, 'get_barrier_env', return_value=(
                     {'D3D8SHOT_BARRIER_LOADER': '1,2', 'D3D8SHOT_BARRIER_EXIT': '3'}, False)), \
                 mock.patch.object(detrun, '_run_one', side_effect=fake_run_one), \
                 mock.patch.object(detrun, 'compare_pair', side_effect=fake_compare):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = detrun.main([
                        '_det_idle', '--retail', '2', '--ours', '1',
                        '--testserver', 'jupiter_karen', '--out', out_dir, '--', '--gate',
                    ])
            text = buf.getvalue()
            self.assertEqual(rc, 1, text)
            self.assertEqual(len(runs_seen), 3)
            # Each run holds the lock individually
            self.assertEqual([r[0][1:4] for r in runs_seen], [
                [lock_file, 'detrun-retail-1', '--wait'],
                [lock_file, 'detrun-retail-2', '--wait'],
                [lock_file, 'detrun-ours-1', '--wait'],
            ])
            for cmd, env, _ in runs_seen:
                self.assertEqual(env['D3D8SHOT_CLOCK'], 'virtual')
                self.assertEqual(env['D3D8SHOT_DRAWLOG'], '1')
                self.assertNotIn('D3D8SHOT_BARRIER_LOADER', env)
                self.assertIn('--det', cmd)
                self.assertIn('--testserver', cmd)
                self.assertIn('jupiter_karen', cmd)
                self.assertIn('--gate', cmd)
                self.assertIn('--audio', cmd)
            self.assertIn('retail-1 vs retail-2  SAME', text)
            self.assertIn('ours-1 vs retail-1    DIFF', text)
            self.assertIn('audio: item 0: open m a.mp3 vs open m b.mp3', text)


class ComparePairIntegrationTest(unittest.TestCase):
    def test_compare_pair_calls_real_baseline_compare_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, 'retail-1', '20261216-000001-_det_idle')
            b = os.path.join(tmp, 'retail-2', '20261216-000002-_det_idle')
            os.makedirs(a)
            for fn, content in (
                ('e2e.log', '00:00:00.000 session of 1: _det_idle; exe client.exe, instance detrun, out a\n'
                            '00:00:00.100 scenario _det_idle\n'),
                ('events.log', '0.000 e2e scenario _det_idle\n'),
                ('result-_det_idle.json', '{"name": "_det_idle", "passed": true, "expected_fail": null, "tick_end": 100}\n'),
                ('audio.jsonl', '{"ev": "open", "h": "m1", "file": "eb_sizzle.bik", "tick": 10}\n'
                                '{"ev": "start", "h": "m1", "snd": "eb_sizzle.bik", "tick": 20}\n'),
            ):
                with open(os.path.join(a, fn), 'w', encoding='utf-8') as f:
                    f.write(content)
            shutil.copytree(a, b)
            res = detrun.compare_pair(os.path.join(tmp, 'retail-1'), os.path.join(tmp, 'retail-2'), ['_det_idle'])
            self.assertEqual(res['_det_idle'][0], 'SAME', res)
            self.assertIn('audio equal', res['_det_idle'][1])


if __name__ == '__main__':
    unittest.main()
