"""Offline unit tests for tools/harness/detrun.py (standard library only; no client or server run).

    python -m unittest tools/test_detrun.py
"""
import re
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

    def test_audio_values_nothing_compared_is_no_plain_same(self):
        out = ('a: SAME (audio values NOTHING COMPARED) 4 packets, audio values: NOTHING COMPARED (x)\n'
               'b: SAME (2 declared deviation(s), audio values NOTHING COMPARED) 4 packets\n'
               'c: SAME (1 declared deviation(s)) 4 packets\n')
        res = detrun.parse_compare_runs(out, ['a', 'b', 'c'])
        self.assertEqual(res['a'][0], 'SAME (audio values NOTHING COMPARED)')
        self.assertEqual(res['b'][0], 'SAME (2 declared deviation(s), audio values NOTHING COMPARED)')
        self.assertTrue(all(detrun.is_same(v) for v, _ in res.values()))
        self.assertEqual([detrun.is_declared(res[k][0]) for k in 'abc'], [False, True, True])
        self.assertEqual([detrun.is_values_nothing(res[k][0]) for k in 'abc'], [True, True, False])
        table = detrun.format_table(['a'], [], ['ours-1', 'ours-2'], {('ours-1', 'ours-2'): {'a': res['a']}})
        self.assertIn('detrun: 0 of 1 comparisons SAME, 1 more SAME with the audio values NOTHING COMPARED', table)

    def test_not_declared_same_verdicts_parsed_and_never_plain_same(self):
        out = (
            '_det_idle_nomovie: SAME (draw, audio NOT DECLARED) 3 packets, 6 shots equal\n'
            'combo: SAME (1 declared deviation(s), draw, audio NOT DECLARED) 3 packets\n'
            'combo2: SAME (audio values NOTHING COMPARED, draw NOT DECLARED) 3 packets\n'
            'bogus: SAME (unknown NOT DECLARED) 3 packets\n'
        )
        res = detrun.parse_compare_runs(out, ['_det_idle_nomovie', 'combo', 'combo2', 'bogus'])
        self.assertEqual(res['_det_idle_nomovie'][0], 'SAME (draw, audio NOT DECLARED)')
        self.assertEqual(res['combo'][0], 'SAME (1 declared deviation(s), draw, audio NOT DECLARED)')
        self.assertEqual(res['combo2'][0], 'SAME (audio values NOTHING COMPARED, draw NOT DECLARED)')
        self.assertEqual(res['bogus'][0], 'DIFF')
        self.assertTrue(detrun.is_same(res['_det_idle_nomovie'][0]))
        self.assertTrue(detrun.is_not_declared(res['_det_idle_nomovie'][0]))
        table = detrun.format_table(
            ['_det_idle_nomovie'], [], ['ours-1', 'ours-2'],
            {('ours-1', 'ours-2'): {'_det_idle_nomovie': res['_det_idle_nomovie']}},
        )
        self.assertIn('detrun: 0 of 1 comparisons SAME, 1 more SAME with undeclared layers (NOT DECLARED)', table)
        self.assertIn('ours pairs: 0/1 SAME, 1 NOT DECLARED', table)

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

            def fake_run_one(cmd, env, log_path, prefix='  '):
                runs_seen.append((cmd, dict(env), log_path))
                return 0, 1.0

            def fake_compare(dir_a, dir_b, scenarios, runner=None):
                a = os.path.basename(dir_a)
                b = os.path.basename(dir_b)
                if a == 'ours-1':
                    return {sc: ('DIFF', 'audio: item 0: open m a.mp3 vs open m b.mp3') for sc in scenarios}
                return {sc: ('SAME', '0 packets, 0 shots equal, 0 draw logs equal, audio equal (2 items)') for sc in scenarios}

            with mock.patch.object(detrun, 'default_clientlock', return_value=lock_file), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value=dict()), \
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
                # one file event (a write: no game data read), the same in both runs
                ('d3d8shot_stamps.log', '  1 @1 CreateFileA(".\\x.log", W, disposition 2) = ok\n'),
            ):
                with open(os.path.join(a, fn), 'w', encoding='utf-8') as f:
                    f.write(content)
            shutil.copytree(a, b)
            res = detrun.compare_pair(os.path.join(tmp, 'retail-1'), os.path.join(tmp, 'retail-2'), ['_det_idle'])
            self.assertEqual(res['_det_idle'][0], 'SAME', res)
            self.assertIn('audio equal', res['_det_idle'][1])


class ParallelTest(unittest.TestCase):
    def test_instance_and_slot_lock(self):
        self.assertEqual(detrun.run_instance('detrun', 'retail-1', 1), 'detrun')
        self.assertEqual(detrun.run_instance('detrun', 'retail-1', 3), 'detrun-retail-1')

    def test_default_instance_per_batch(self):
        a = detrun.default_instance(r'C:\x\.work\detrun\batch-a')
        b = detrun.default_instance(r'C:\x\.work\detrun\batch-b')
        self.assertRegex(a, r'^dr-[0-9a-f]{4}$')
        self.assertNotEqual(a, b)
        self.assertEqual(a, detrun.default_instance(r'C:\x\.work\detrun\batch-a'))
        with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False) as tf:
            lock_file = tf.name
        try:
            locked = detrun.wrap_with_lock(['x'], 'detrun-ours-1', lock_file, wait_min=5, slot=True)
            self.assertEqual(locked[1:], [lock_file, 'detrun-ours-1', '--slot', '--wait', '5', '--', 'x'])
            self.assertEqual(detrun.wrap_with_lock(['x'], 'i', None), ['x'])
        finally:
            os.remove(lock_file)

    def test_run_all_bounds_concurrency(self):
        import threading
        import time as _t
        live, peak, lock = [0], [0], threading.Lock()

        def fn(label, cmd, env, log):
            with lock:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
            _t.sleep(0.05)
            with lock:
                live[0] -= 1
            return (0 if label != 'c' else 2), 0.05
        jobs = [(l, [], {}, '') for l in 'abcde']
        res = detrun.run_all(jobs, 2, fn)
        self.assertEqual(sorted(res), list('abcde'))
        self.assertEqual(res['c'][0], 2)
        self.assertEqual(peak[0], 2)
        live[0] = peak[0] = 0
        detrun.run_all(jobs, 1, fn)
        self.assertEqual(peak[0], 1)

    def test_main_parallel_uses_slots_and_own_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_file = os.path.join(tmp, 'clientlock.py')
            with open(lock_file, 'w', encoding='utf-8') as f:
                f.write('# dummy\n')
            seen = []

            def fake_run_one(cmd, env, log_path, prefix='  '):
                seen.append((cmd, prefix))
                return 0, 1.0
            same = lambda a, b, scs, runner=None: {sc: ('SAME', 'x') for sc in scs}   # noqa: E731
            with mock.patch.object(detrun, 'default_clientlock', return_value=lock_file), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value=dict()), \
                 mock.patch.object(detrun, 'resolve_target', side_effect=lambda k, exe=None: (f'/{k}.exe', None)), \
                 mock.patch.object(detrun, 'get_barrier_env', return_value=(
                     {'D3D8SHOT_BARRIER_LOADER': '1,2', 'D3D8SHOT_BARRIER_EXIT': '3'}, False)), \
                 mock.patch.object(detrun, '_run_one', side_effect=fake_run_one), \
                 mock.patch.object(detrun, 'compare_pair', side_effect=same):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = detrun.main(['s', '--retail', '2', '--ours', '1', '--parallel', '3',
                                      '--out', os.path.join(tmp, 'out')])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertEqual(len(seen), 3)
            for cmd, prefix in seen:
                self.assertIn('--slot', cmd)
                inst = cmd[cmd.index('--instance') + 1]
                self.assertTrue(re.match(r'dr-[0-9a-f]{4}-', inst), inst)
                self.assertTrue(prefix.startswith('  [') and inst.endswith(prefix.strip()[1:-1]), (inst, prefix))
            self.assertIn('at most 3 at once', buf.getvalue())

    def test_main_no_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_file = os.path.join(tmp, 'clientlock.py')
            with open(lock_file, 'w', encoding='utf-8') as f:
                f.write('# dummy\n')
            seen = []
            with mock.patch.object(detrun, 'default_clientlock', return_value=lock_file), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value=dict()), \
                 mock.patch.object(detrun, 'resolve_target', side_effect=lambda k, exe=None: (f'/{k}.exe', None)), \
                 mock.patch.object(detrun, 'get_barrier_env', return_value=(
                     {'D3D8SHOT_BARRIER_LOADER': '1,2', 'D3D8SHOT_BARRIER_EXIT': '3'}, False)), \
                 mock.patch.object(detrun, '_run_one', side_effect=lambda c, e, l, prefix='  ': seen.append(c) or (0, 1)), \
                 mock.patch.object(detrun, 'compare_pair', side_effect=lambda a, b, scs, runner=None: {}):
                with contextlib.redirect_stdout(io.StringIO()):
                    detrun.main(['s', '--retail', '1', '--no-lock', '--out', os.path.join(tmp, 'out')])
            self.assertNotIn(lock_file, seen[0])

    def test_main_one_run_is_not_compared(self):
        for run_rc, rc_want, word in ((0, 2, 'RES NOT COMPARED 0/0 exit=2 fail=[nothing-compared] '),
                                      (7, 1, 'RES FAIL 0/0 exit=1 fail=[exit:retail-1] ')):
            with tempfile.TemporaryDirectory() as tmp:
                with mock.patch.object(detrun, 'default_clientlock', return_value=os.path.join(tmp, 'none')), \
                     mock.patch.object(detrun.buildinfo, 'all_builds', return_value=dict()), \
                     mock.patch.object(detrun, 'resolve_target', side_effect=lambda k, exe=None: (f'/{k}.exe', None)), \
                     mock.patch.object(detrun, 'get_barrier_env', return_value=(
                         {'D3D8SHOT_BARRIER_LOADER': '1,2', 'D3D8SHOT_BARRIER_EXIT': '3'}, False)), \
                     mock.patch.object(detrun, '_run_one', side_effect=lambda c, e, l, prefix='  ': (run_rc, 1.0)):
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        rc = detrun.main(['s', '--retail', '1', '--no-lock', '--out', os.path.join(tmp, 'out')])
            self.assertEqual(rc, rc_want, buf.getvalue())
            self.assertTrue(buf.getvalue().strip().splitlines()[-1].startswith(word), buf.getvalue())

    def test_busy_seconds(self):
        self.assertEqual(detrun.busy_seconds([]), 0.0)
        self.assertEqual(detrun.busy_seconds([(0, 10), (20, 25)]), 15.0)        # a wait for the lock left out
        self.assertEqual(detrun.busy_seconds([(0, 10), (5, 12), (11, 13)]), 13.0)
        self.assertTrue(detrun._TAKEN_RE.match('clientlock.py: slot 2 of 4 taken by detrun-ours-1 after 3 s'))
        self.assertTrue(detrun._TAKEN_RE.match('clientlock.py: lock taken by detrun-retail-1 after 0 s'))


class HealthTest(unittest.TestCase):
    def test_counts_timeouts_and_lost_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, '20261216-000001-session')
            b = os.path.join(tmp, '20261216-000002-session')
            os.makedirs(a)
            os.makedirs(b)
            with open(os.path.join(a, 'detclock.json'), 'w') as f:
                f.write('{"barrier": {"timeouts": 0, "worker_timeouts": 0}}')
            with open(os.path.join(b, 'detclock.json'), 'w') as f:
                f.write('{"barrier": {"timeouts": 2, "worker_timeouts": 1}}')
            with open(os.path.join(b, 'detnet.log'), 'w') as f:
                f.write('gate: T=5 TCP port 1: 9 bytes sent by the server, 3 in the client\'s socket after 2 s: '
                        'the rest counted lost\n')
            with open(os.path.join(a, 'testserver.log'), 'w') as f:
                f.write('t=1 gate sync: 10 bytes sent by the client, 4 arrived: the rest counted lost\n')
            h = detrun.run_health(tmp)
            with open(os.path.join(a, 'e2e.log'), 'w') as f:
                f.write('10:00:28   LATE: frame 156, the client at 186: this run\'s frames differ\n')
            self.assertEqual(h, {'sessions': 2, 'barrier_timeouts': 2, 'worker_timeouts': 1,
                                 'gate_lost_client': 1, 'gate_lost_server': 1, 'late_steps': 0, 'hold_timeouts': 0,
                                 'device_lost': 0, 'miles_realtime': 0, 'gate_unwatched': 0})
            self.assertEqual(detrun.run_health(tmp)['late_steps'], 1)
            with open(os.path.join(b, 'd3d8shot.log'), 'w') as f:
                f.write('  410681968 frame 196: Present failed 88760868 (device lost 1): waiting until '
                        'TestCooperativeLevel no longer says lost\n'
                        '  410684468 frame 196: lost device 1 waited out: 2500 ms (120 polls) until '
                        'TestCooperativeLevel = 88760869 (resettable)\n'
                        '  410684470 frame 196: Reset = 00000000\n')
            self.assertEqual(detrun.run_health(tmp)['device_lost'], 1)
            self.assertIn('REAL TIME LEAKED', detrun.health_line('r', h))
            ok = detrun.run_health(os.path.join(tmp, 'none'))
            self.assertIn('no barrier timeout', detrun.health_line('r', dict(ok, sessions=1)))


class GateUnwatchedTest(unittest.TestCase):
    LOG = ('gate: socket 8 (TCP, port 51674) talks to the server\n'
           'gate: socket 9 ({0}, port 3758) talks to the server\n')
    GATE = '195 7250 0 t=7250 out=t51674:74 in=0\n5611 97200 5294 t=97200 out=t51674:2164,u3758:81625 in=5294\n'

    def health(self, log, gate):
        with tempfile.TemporaryDirectory() as tmp:
            d = os.path.join(tmp, '20270101-000001-session')
            os.makedirs(d)
            for name, text in (('detnet.log', log), ('detnet_gate.txt', gate)):
                if text is not None:
                    with open(os.path.join(d, name), 'w') as f:
                        f.write(text)
            return detrun.run_health(tmp)

    def test_a_udp_socket_the_gate_knows(self):
        self.assertEqual(self.health(self.LOG.format('UDP'), self.GATE)['gate_unwatched'], 0)

    def test_a_connected_udp_socket_taken_for_tcp_is_not_sound(self):
        h = self.health(self.LOG.format('TCP'), self.GATE)
        self.assertEqual(h['gate_unwatched'], 1)
        self.assertIn('REAL TIME LEAKED: gate_unwatched 1', detrun.health_line('ours-1', h))

    def test_a_port_that_comes_back_connected(self):
        log = self.LOG.format('UDP') + 'gate: socket 12 (TCP, port 3758) talks to the server\n'
        self.assertEqual(self.health(log, self.GATE)['gate_unwatched'], 1)
        # a real TCP connection from the same port number: the server counts it as one
        self.assertEqual(self.health(log, self.GATE.replace('u3758', 't3758:74,u3758'))['gate_unwatched'], 0)

    def test_it_fails_the_batch(self):
        same = [('a', 'ours-1 vs ours-2', 'SAME', '')]
        self.assertEqual(detrun.batch_rc(same, {'ours-1': 0}, unwatched=['ours-1']), 1)
        self.assertIn('fail=[gate-unwatched:ours-1]',
                      detrun.res_summary(same, 1, {'ours-1': 0}, ['ours-1'], 'o', unwatched=['ours-1']))

    def test_each_port_once_and_missing_files(self):
        gate = self.GATE + self.GATE.replace('u3758:81625', 'u3758:81700,u50001:9')
        self.assertEqual(self.health('', gate)['gate_unwatched'], 2)
        self.assertEqual(self.health(None, gate)['gate_unwatched'], 0)      # native_evidence refuses a missing log
        self.assertEqual(self.health('', None)['gate_unwatched'], 0)


class NativeBindingDetrunTest(unittest.TestCase):
    """TB-3: detrun.py --binding native|shim CLI flag, forwarding, refusal for retail/client-exact,
    skipping barriers and proxy staleness checks."""

    def test_parse_args_binding_and_refusals(self):
        a = detrun.parse_args(['_det_idle'])
        self.assertEqual(a.binding, 'shim')

        with tempfile.TemporaryDirectory() as tmp:
            portable = os.path.join(tmp, 'EnB-Next', 'build', 'portable', 'enb_client.exe')
            os.makedirs(os.path.dirname(portable), exist_ok=True)
            with open(portable, 'wb') as f:
                f.write(b'MZ')
            exact = os.path.join(tmp, 'client-exact.exe')
            with open(exact, 'wb') as f:
                f.write(b'MZ')

            ok = detrun.parse_args(['_det_idle', '--retail', '0', '--ours', '2', '--exe', portable,
                                    '--binding', 'native'])
            self.assertEqual(ok.binding, 'native')
            # Dual-binding: retail runs stay shim, ours runs native
            dual = detrun.parse_args(['_det_idle', '--retail', '1', '--ours', '1', '--exe', portable,
                                      '--binding', 'native'])
            self.assertEqual(dual.binding, 'native')
            # Refused for retail-only (--ours 0)
            with self.assertRaises(SystemExit):
                detrun.parse_args(['_det_idle', '--retail', '2', '--ours', '0', '--exe', portable,
                                   '--binding', 'native'])
            # Refused for client-exact.exe
            with self.assertRaises(SystemExit):
                detrun.parse_args(['_det_idle', '--retail', '0', '--ours', '1', '--exe', exact,
                                   '--binding', 'native'])
            # Refused for default exe (client-exact.exe)
            with self.assertRaises(SystemExit):
                detrun.parse_args(['_det_idle', '--retail', '0', '--ours', '1', '--binding', 'native'])

    def test_build_e2e_cmd_forwards_native_for_ours_only(self):
        cmd_ours_nat = detrun.build_e2e_cmd(['_det_idle'], 'ours', r'X:\out\ours-1', 'inst',
                                            exe_path=r'X:\enb_client.exe', testserver='replay', binding='native')
        self.assertIn('--binding', cmd_ours_nat)
        self.assertEqual(cmd_ours_nat[cmd_ours_nat.index('--binding') + 1], 'native')

        # Retail runs NEVER get --binding native
        cmd_ret = detrun.build_e2e_cmd(['_det_idle'], 'retail', r'X:\out\retail-1', 'inst',
                                       testserver='replay', binding='native')
        self.assertNotIn('--binding', cmd_ret)

        # Shim default is unchanged (no --binding flag)
        cmd_ours_shim = detrun.build_e2e_cmd(['_det_idle'], 'ours', r'X:\out\ours-1', 'inst',
                                             exe_path=r'X:\enb_client.exe', testserver='replay', binding='shim')
        self.assertNotIn('--binding', cmd_ours_shim)

    def test_main_native_skips_barriers_and_proxy_staleness_but_checks_testserver(self):
        with tempfile.TemporaryDirectory() as tmp:
            portable = os.path.join(tmp, 'EnB-Next', 'build', 'portable', 'enb_client.exe')
            os.makedirs(os.path.dirname(portable), exist_ok=True)
            with open(portable, 'wb') as f:
                f.write(b'MZ')
            stale_proxies_fresh_ts = {
                'd3d8': {'sha256': None, 'sources_sha256': None, 'stale': ['d3d8.dll: not built']},
                'mss32log': {'sha256': None, 'sources_sha256': None, 'stale': ['mss32.dll: not built']},
                'testserver': {'sha256': 'a' * 64, 'sources_sha256': 'b' * 64, 'enb_next': 'c' * 40, 'stale': []},
            }
            seen = []
            same = lambda a, b, scs, runner=None: {sc: ('SAME', 'ok') for sc in scs}   # noqa: E731
            with mock.patch.object(detrun, 'default_clientlock', return_value=os.path.join(tmp, 'none')), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value=stale_proxies_fresh_ts), \
                 mock.patch.object(detrun, 'get_barrier_env') as spy_barrier, \
                 mock.patch.object(detrun, '_run_one', side_effect=lambda c, e, l, prefix='  ': seen.append(c) or (0, 1.0)), \
                 mock.patch.object(detrun, 'compare_pair', side_effect=same):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = detrun.main(['_det_idle', '--retail', '0', '--ours', '2', '--exe', portable,
                                      '--binding', 'native', '--no-lock', '--out', os.path.join(tmp, 'out1')])
            self.assertEqual(rc, 0, buf.getvalue())
            spy_barrier.assert_not_called()
            self.assertEqual(len(seen), 2)
            for cmd in seen:
                self.assertIn('--binding', cmd)
                self.assertEqual(cmd[cmd.index('--binding') + 1], 'native')

            # Stale testserver MUST still fail --retail 0 --binding native when --testserver is used
            stale_ts = dict(stale_proxies_fresh_ts, testserver={
                'sha256': None, 'sources_sha256': None, 'enb_next': None, 'stale': ['testserver.exe: not built']})
            with mock.patch.object(detrun, 'default_clientlock', return_value=os.path.join(tmp, 'none')), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value=stale_ts):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc2 = detrun.main(['_det_idle', '--retail', '0', '--ours', '1', '--exe', portable,
                                       '--binding', 'native', '--no-lock', '--out', os.path.join(tmp, 'out2')])
            self.assertEqual(rc2, 2, buf.getvalue())
            self.assertIn('testserver.exe: not built', buf.getvalue())

            # Stale d3d8/mss32log MUST still fail --binding shim --retail 0
            with mock.patch.object(detrun, 'default_clientlock', return_value=os.path.join(tmp, 'none')), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value=stale_proxies_fresh_ts):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc3 = detrun.main(['_det_idle', '--retail', '0', '--ours', '1', '--exe', portable,
                                       '--binding', 'shim', '--no-lock', '--out', os.path.join(tmp, 'out3')])
            self.assertEqual(rc3, 2, buf.getvalue())
            self.assertIn('d3d8.dll: not built', buf.getvalue())

            # Stale d3d8/mss32log MUST still fail --retail 1 --binding native (retail uses the shim)
            with mock.patch.object(detrun, 'default_clientlock', return_value=os.path.join(tmp, 'none')), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value=stale_proxies_fresh_ts):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc4 = detrun.main(['_det_idle', '--retail', '1', '--ours', '1', '--exe', portable,
                                       '--binding', 'native', '--no-lock', '--out', os.path.join(tmp, 'out4')])
            self.assertEqual(rc4, 2, buf.getvalue())
            self.assertIn('d3d8.dll: not built', buf.getvalue())

    def test_main_dual_binding_barriers_for_retail_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            portable = os.path.join(tmp, 'EnB-Next', 'build', 'portable', 'enb_client.exe')
            os.makedirs(os.path.dirname(portable), exist_ok=True)
            with open(portable, 'wb') as f:
                f.write(b'MZ')
            seen = {}
            same = lambda a, b, scs, runner=None: {sc: ('SAME', 'ok') for sc in scs}   # noqa: E731
            with mock.patch.object(detrun, 'default_clientlock', return_value=os.path.join(tmp, 'none')), \
                 mock.patch.object(detrun.buildinfo, 'all_builds', return_value={}), \
                 mock.patch.object(detrun, 'resolve_target',
                                   side_effect=lambda k, exe=None: (portable if k == 'ours' else '/retail.exe', None)), \
                 mock.patch.object(detrun, 'get_barrier_env', return_value=(
                     {'D3D8SHOT_BARRIER_LOADER': '1,2', 'D3D8SHOT_BARRIER_EXIT': '3'}, False)) as spy_barrier, \
                 mock.patch.object(detrun, '_run_one',
                                   side_effect=lambda c, e, l, prefix='  ': seen.setdefault(os.path.basename(l), c) and (0, 1.0)), \
                 mock.patch.object(detrun, 'compare_pair', side_effect=same):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = detrun.main(['_det_idle', '--retail', '1', '--ours', '1', '--exe', portable,
                                      '--binding', 'native', '--no-lock', '--out', os.path.join(tmp, 'out3')])
            self.assertEqual(rc, 0, buf.getvalue())
            # get_barrier_env called once (for retail only, NOT ours)
            self.assertEqual(spy_barrier.call_count, 1)
            self.assertEqual(spy_barrier.call_args[0][0], '/retail.exe')
            self.assertNotIn('--binding', seen['retail-1.out'])
            self.assertIn('--binding', seen['ours-1.out'])


if __name__ == '__main__':
    unittest.main()
