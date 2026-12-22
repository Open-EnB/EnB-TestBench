"""Unit tests for tools/harness/g4cmp.py (contract 1.8 §14 G4 cross-binding equivalence comparers)."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import g4cmp  # noqa: E402


def _write(path, text):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def _write_json(path, obj):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(obj, f)


class TestG4Cmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.a = os.path.join(self.tmp, 'run_a')
        self.b = os.path.join(self.tmp, 'run_b')
        os.makedirs(self.a)
        os.makedirs(self.b)

    # ---- compare_frames

    def test_frames_2col_vs_9col_pass(self):
        _write(os.path.join(self.a, 'detclock_frames.txt'),
               '# frame virtual_ms\n1 16.667\n2 33.333\n3 50.000\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'),
               '# frame virtual_ms main_calls main_hash main_sleep_ms spin_advances other_calls barrier_waits load\n'
               '1 16.667 12 aabbccdd 0 0 1 0 0\n'
               '2 33.333 15 11223344 0 1 2 0 0\n'
               '3 50.000 10 deadbeef 0 0 0 0 0\n')
        r = g4cmp.compare_frames(self.a, self.b)
        self.assertTrue(r.ok, r)
        self.assertIn('3 frames equal', r.summary)

    def test_frames_virtual_ms_diff_fails(self):
        _write(os.path.join(self.a, 'detclock_frames.txt'), '1 16.667\n2 33.333\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'), '1 16.667\n2 34.333\n')
        r = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r.ok)
        self.assertIn('33.333', r.diffs[0])
        self.assertIn('34.333', r.diffs[0])

    def test_frames_count_mismatch_fails(self):
        _write(os.path.join(self.a, 'detclock_frames.txt'), '1 16.667\n2 33.333\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'), '1 16.667\n')
        r = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r.ok)
        self.assertIn('frame count 2 vs 1', ' '.join(r.diffs))

    # ---- compare_holds

    def test_holds_ignores_real_ms_and_comments(self):
        _write(os.path.join(self.a, 'hold.txt'),
               '# frame limit real_ms\n10 10 5.2\n42 45 128.9\n')
        _write(os.path.join(self.b, 'hold.txt'),
               '# different comment\n\n10 10 999.0\n42 45 1.1\n')
        r = g4cmp.compare_holds(self.a, self.b)
        self.assertTrue(r.ok, r)
        self.assertIn('2 holds equal', r.summary)

    def test_holds_limit_diff_fails(self):
        _write(os.path.join(self.a, 'hold.txt'), '10 10 5\n42 45 10\n')
        _write(os.path.join(self.b, 'hold.txt'), '10 10 5\n42 46 10\n')
        r = g4cmp.compare_holds(self.a, self.b)
        self.assertFalse(r.ok)
        self.assertIn('(42, 45)', r.diffs[0])

    # ---- compare_spins

    def test_spins_native_vs_shim_pass(self):
        _write_json(os.path.join(self.a, 'detclock.json'), {
            'binding': 'native',
            'barrier': {'timeouts': 0, 'worker_timeouts': 0},
            'spin_advances': 3,
            'spin_frames': [[10, 1], [25, 2]],
        })
        _write_json(os.path.join(self.b, 'detclock.json'), {
            'mode': 'virtual',
            'spin_advances': 3,
        })
        _write(os.path.join(self.b, 'detclock_frames.txt'),
               '# frame virtual_ms main_calls main_hash main_sleep_ms spin_advances other_calls barrier_waits load\n'
               '1 16.667 10 00000001 0 0 0 0 0\n'
               '10 166.667 10 00000002 0 1 0 0 0\n'
               '25 416.667 10 00000003 0 2 0 0 0\n')
        r = g4cmp.compare_spins(self.a, self.b)
        self.assertTrue(r.ok, r)
        self.assertIn('spin_advances=3', r.summary)
        # Symmetric check (shim vs native)
        r2 = g4cmp.compare_spins(self.b, self.a)
        self.assertTrue(r2.ok, r2)

    def test_spins_mismatch_on_one_frame_fails(self):
        _write_json(os.path.join(self.a, 'detclock.json'), {
            'binding': 'native',
            'barrier': {'timeouts': 0, 'worker_timeouts': 0},
            'spin_advances': 2,
            'spin_frames': [[10, 1], [25, 1]],
        })
        _write_json(os.path.join(self.b, 'detclock.json'), {
            'mode': 'virtual',
            'spin_advances': 2,
        })
        _write(os.path.join(self.b, 'detclock_frames.txt'),
               '10 166.667 10 00000002 0 1 0 0 0\n'
               '26 433.333 10 00000003 0 1 0 0 0\n')
        r = g4cmp.compare_spins(self.a, self.b)
        self.assertFalse(r.ok)
        self.assertIn('frame 25', ' '.join(r.diffs))

    def test_spins_native_inconsistent_total_fails(self):
        _write_json(os.path.join(self.a, 'detclock.json'), {
            'binding': 'native',
            'barrier': {'timeouts': 0, 'worker_timeouts': 0},
            'spin_advances': 5,
            'spin_frames': [[10, 1]],
        })
        _write_json(os.path.join(self.b, 'detclock.json'), {
            'binding': 'native',
            'barrier': {'timeouts': 0, 'worker_timeouts': 0},
            'spin_advances': 5,
            'spin_frames': [[10, 5]],
        })
        r = g4cmp.compare_spins(self.a, self.b)
        self.assertFalse(r.ok)
        self.assertIn('spin_advances (5) != sum(spin_frames) (1)', r.summary)

    # ---- compare_gadgets

    def _gadget_file(self, path, ptr='01234567', vt='00B00001', front='10 10 20 50 60 30 40',
                     source='login', ms='12', cursor='100\t200'):
        lines = [
            f'window\t800\t600\tframe\t150\tcursor\t{cursor}\tms\t{ms}',
            f'root\tkernel\t{ptr}\ttask\t{ptr}\t{vt}\tsource\t{source}\tmanager\t{ptr}',
            f'gadget\t0\t1\t{ptr}\t{vt}\t101\t00000020\t{ptr}\t{vt}\t{vt}\tBTN.MESH\tTIP_OK\tAccept\t-\t{front}\t12 10 20 50 60',
            f'gadget\t1\t1\t{ptr}\t{vt}\t102\t00000020\t{ptr}\t{vt}\t{vt}\tFontSys\t-\t-\tLogin Name\t0\t0',
        ]
        _write(path, '\n'.join(lines) + '\n')

    def test_gadgets_different_pointers_pass(self):
        fa = os.path.join(self.a, 'gadgets_login.txt')
        fb = os.path.join(self.b, 'gadgets_login.txt')
        self._gadget_file(fa, ptr='01234567', vt='00B00001')
        self._gadget_file(fb, ptr='DEADBEEF', vt='00CAFE00')
        r = g4cmp.compare_gadgets(fa, fb)
        self.assertTrue(r.ok, r)
        self.assertIn('2 gadgets equal', r.summary)

    def test_gadgets_front_box_mismatch_fails(self):
        fa = os.path.join(self.a, 'gadgets_login.txt')
        fb = os.path.join(self.b, 'gadgets_login.txt')
        self._gadget_file(fa, front='10 10 20 50 60 30 40')
        self._gadget_file(fb, front='10 10 20 51 60 30 40')
        r = g4cmp.compare_gadgets(fa, fb)
        self.assertFalse(r.ok)
        self.assertIn('gadget[0].FRONT', r.diffs[0])

    def test_gadgets_window_and_root_source_checked(self):
        fa = os.path.join(self.a, 'gadgets_login.txt')
        fb = os.path.join(self.b, 'gadgets_login.txt')
        self._gadget_file(fa, source='login')
        self._gadget_file(fb, source='client')
        r = g4cmp.compare_gadgets(fa, fb)
        self.assertFalse(r.ok)
        self.assertIn('root.source', r.diffs[0])

        # window.ms is real wall-clock probe duration (d3d8shot_ui.c: GetTickCount() - t0): validated, not compared
        self._gadget_file(fa, ms='0')
        self._gadget_file(fb, ms='16')
        r2 = g4cmp.compare_gadgets(fa, fb)
        self.assertTrue(r2.ok, r2)

        # Malformed window.ms (non-digits, negative, +sign, underscore, spaces) is still rejected
        for bad_ms in ('notanint', '-1', '+5', '1_0', ' 5 '):
            self._gadget_file(fb, ms=bad_ms)
            r3 = g4cmp.compare_gadgets(fa, fb)
            self.assertFalse(r3.ok, bad_ms)
            self.assertIn('invalid window.ms', r3.summary, bad_ms)

        # window.cursor is still strictly compared
        self._gadget_file(fa, cursor='100\t200')
        self._gadget_file(fb, cursor='101\t200')
        r4 = g4cmp.compare_gadgets(fa, fb)
        self.assertFalse(r4.ok)
        self.assertIn('window.cursor', r4.diffs[0])

    # ---- compare_net_gate

    def test_net_gate_ephemeral_ports_normalized_pass(self):
        # Run A gets ports 51001, 60002 (TCP) and 52000 (UDP)
        # Run B gets ports 49152, 49153 (TCP) and 55555 (UDP) — even in reversed numeric order on line 2
        _write(os.path.join(self.a, 'detnet_gate.txt'),
               '10 166 137 t=166 out=t60002:64 in=137\n'
               '12 200 200 t=200 out=t51001:32,t60002:128,u52000:48 in=200\n')
        _write(os.path.join(self.b, 'detnet_gate.txt'),
               '10 166 137 t=166 out=t49152:64 in=137\n'
               '12 200 200 t=200 out=t49152:128,t49153:32,u55555:48 in=200\n')
        r = g4cmp.compare_net_gate(self.a, self.b)
        self.assertTrue(r.ok, r)
        self.assertIn('2 gate entries equal', r.summary)

    def test_net_gate_1_byte_change_fails(self):
        _write(os.path.join(self.a, 'detnet_gate.txt'),
               '10 166 137 t=166 out=t60002:64 in=137\n')
        _write(os.path.join(self.b, 'detnet_gate.txt'),
               '10 166 137 t=166 out=t49152:65 in=137\n')
        r = g4cmp.compare_net_gate(self.a, self.b)
        self.assertFalse(r.ok)
        self.assertIn('entry 1', r.diffs[0])

    def test_net_gate_1_frame_change_fails(self):
        _write(os.path.join(self.a, 'detnet_gate.txt'),
               '10 166 137 t=166 out=t60002:64 in=137\n')
        _write(os.path.join(self.b, 'detnet_gate.txt'),
               '11 166 137 t=166 out=t49152:64 in=137\n')
        r = g4cmp.compare_net_gate(self.a, self.b)
        self.assertFalse(r.ok)

    # ---- CLI

    def test_cli_pass_and_fail(self):
        _write(os.path.join(self.a, 'detclock_frames.txt'), '1 16.667\n2 33.333\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'),
               '1 16.667 5 aabbccdd 0 0 0 0 0\n2 33.333 6 11223344 0 1 0 0 0\n')
        _write(os.path.join(self.a, 'hold.txt'), '1 1 2.0\n')
        _write(os.path.join(self.b, 'hold.txt'), '1 1 50.0\n')
        _write_json(os.path.join(self.a, 'detclock.json'), {
            'binding': 'native', 'barrier': {'timeouts': 0, 'worker_timeouts': 0},
            'spin_advances': 1, 'spin_frames': [[2, 1]],
        })
        _write_json(os.path.join(self.b, 'detclock.json'), {'mode': 'virtual', 'spin_advances': 1})
        self._gadget_file(os.path.join(self.a, 'gadgets_1.txt'), ptr='11111111')
        self._gadget_file(os.path.join(self.b, 'gadgets_1.txt'), ptr='22222222')
        _write(os.path.join(self.a, 'detnet_gate.txt'), '2 33 10 t=33 out=t50000:10 in=10\n')
        _write(os.path.join(self.b, 'detnet_gate.txt'), '2 33 10 t=33 out=t60000:10 in=10\n')

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = g4cmp.main([self.a, self.b])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn('RES PASS g4cmp 5/5', buf.getvalue())

        # Break 1 byte in detnet_gate.txt -> exit 1 + RES FAIL
        _write(os.path.join(self.b, 'detnet_gate.txt'), '2 33 10 t=33 out=t60000:11 in=10\n')
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = g4cmp.main([self.a, self.b])
        self.assertEqual(rc2, 1, buf2.getvalue())
        self.assertIn('RES FAIL g4cmp 4/5 failed=net_gate', buf2.getvalue())

    def test_cli_missing_files_fails_by_default_and_passes_with_allow_missing(self):
        _write(os.path.join(self.a, 'detclock_frames.txt'), '1 16.667\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'), '1 16.667\n')

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = g4cmp.main([self.a, self.b])
        out = buf.getvalue()
        self.assertEqual(rc, 1, out)
        self.assertIn('NOT COMPARED', out)
        self.assertIn('RES FAIL g4cmp 1/5 failed=holds,spins,gadgets,net_gate', out)

        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = g4cmp.main([self.a, self.b, '--allow-missing'])
        out2 = buf2.getvalue()
        self.assertEqual(rc2, 0, out2)
        self.assertIn('NOT COMPARED', out2)
        self.assertIn('RES PASS g4cmp 5/5', out2)

        buf3 = io.StringIO()
        with contextlib.redirect_stdout(buf3):
            rc3 = g4cmp.main([self.a, self.b, '--checks', 'frames'])
        out3 = buf3.getvalue()
        self.assertEqual(rc3, 0, out3)
        self.assertIn('RES PASS g4cmp 1/1', out3)

    def test_net_gate_protocol_swap_fails(self):
        _write(os.path.join(self.a, 'detnet_gate.txt'), '10 166 137 t=166 out=t60002:64 in=137\n')
        _write(os.path.join(self.b, 'detnet_gate.txt'), '10 166 137 t=166 out=u49152:64 in=137\n')
        r = g4cmp.compare_net_gate(self.a, self.b)
        self.assertFalse(r.ok)
        self.assertIn('t#1', r.diffs[0])
        self.assertIn('u#1', r.diffs[0])

    def test_spins_shim_inconsistent_total_fails(self):
        _write_json(os.path.join(self.a, 'detclock.json'), {'mode': 'virtual', 'spin_advances': 5})
        _write(os.path.join(self.a, 'detclock_frames.txt'), '1 16.667 10 00000001 0 1 0 0 0\n')
        _write_json(os.path.join(self.b, 'detclock.json'), {'mode': 'virtual', 'spin_advances': 5})
        _write(os.path.join(self.b, 'detclock_frames.txt'), '1 16.667 10 00000001 0 5 0 0 0\n')
        r = g4cmp.compare_spins(self.a, self.b)
        self.assertFalse(r.ok)
        self.assertIn('spin_advances (5) != sum(detclock_frames.txt col 5) (1)', r.summary)

    def test_gadgets_extra_column_rejected(self):
        fa = os.path.join(self.a, 'gadgets_1.txt')
        fb = os.path.join(self.b, 'gadgets_1.txt')
        self._gadget_file(fa)
        _write(fb,
               'window\t800\t600\tframe\t150\tcursor\t100\t200\tms\t12\n'
               'root\tkernel\t01234567\ttask\t01234567\t00B00001\tsource\tlogin\tmanager\t01234567\n'
               'gadget\t0\t1\t01234567\t00B00001\t101\t00000020\t01234567\t00B00001\t00B00001\tBTN.MESH\tTIP_OK\tAccept\t-\t0\t0\tEXTRA\n')
        r = g4cmp.compare_gadgets(fa, fb)
        self.assertFalse(r.ok)
        self.assertIn('17 columns', r.summary)

    # ---- regression tests for empty-out gate lines, e2e frame_end bounding, and timestamped gadget pairing

    def test_net_gate_empty_out_omitted_pass(self):
        # The test server (tools/testserver/src/main.cpp:655) omits "out=" when no outbound bytes were sent yet;
        # detnet.c and native net_gate copy the reply verbatim.
        _write(os.path.join(self.a, 'detnet_gate.txt'),
               '2 4033 0 t=4033 in=0\n'
               '3 4050 0 t=4050 out=t53499:74 in=0\n')
        _write(os.path.join(self.b, 'detnet_gate.txt'),
               '2 4033 0 t=4033 in=0\n'
               '3 4050 0 t=4050 out=t60001:74 in=0\n')
        r = g4cmp.compare_net_gate(self.a, self.b)
        self.assertTrue(r.ok, r)
        self.assertIn('2 gate entries equal', r.summary)

        # out= present on one side only still fails
        _write(os.path.join(self.b, 'detnet_gate.txt'),
               '2 4033 0 t=4033 out=t60001:1 in=0\n'
               '3 4050 0 t=4050 out=t60001:74 in=0\n')
        r_one = g4cmp.compare_net_gate(self.a, self.b)
        self.assertFalse(r_one.ok)
        self.assertIn('entry 1', r_one.diffs[0])

        # Still rejects malformed text where out= would go
        _write(os.path.join(self.b, 'detnet_gate.txt'), '2 4033 0 t=4033 garbage in=0\n')
        r_bad = g4cmp.compare_net_gate(self.a, self.b)
        self.assertFalse(r_bad.ok)
        self.assertIn('parse error', r_bad.summary)

    def test_frames_e2e_bound_ignores_exit_tail_and_still_checks_strictly(self):
        e2e_ok = (
            '20:00:00 session of 1: _det_idle_nomovie; exe client.exe\n'
            '20:00:15 result: {"name": "_det_idle_nomovie", "passed": true, "frame_start": 0, "frame_end": 3}\n'
        )
        _write(os.path.join(self.a, 'e2e.log'), e2e_ok)
        _write(os.path.join(self.b, 'e2e.log'), e2e_ok)
        _write(os.path.join(self.a, 'detclock_frames.txt'),
               '1 16.667\n2 33.333\n3 50.000\n4 66.667\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'),
               '1 16.667\n2 33.333\n3 50.000\n4 66.667\n5 83.333\n')
        r = g4cmp.compare_frames(self.a, self.b)
        self.assertTrue(r.ok, r)
        self.assertIn('3 frames equal', r.summary)
        self.assertIn('exit tail 1 vs 2', r.summary)
        self.assertIn('1 shared tail equal', r.summary)

        # A diff in a shared exit-tail frame still fails
        _write(os.path.join(self.b, 'detclock_frames.txt'),
               '1 16.667\n2 33.333\n3 50.000\n4 67.000\n5 83.333\n')
        r_tail_diff = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r_tail_diff.ok)
        self.assertIn('66.667', r_tail_diff.diffs[0])

        # Out-of-order row (e.g. 1, 4, 2, 3) is rejected, not dropped as exit tail
        _write(os.path.join(self.a, 'detclock_frames.txt'),
               '1 16.667\n4 66.667\n2 33.333\n3 50.000\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'),
               '1 16.667\n2 33.333\n3 50.000\n')
        r_ooo = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r_ooo.ok)
        self.assertIn('contiguous frame 2, got 4', r_ooo.summary)

        # Gapped frames (e.g. only frame 3) are rejected
        _write(os.path.join(self.a, 'detclock_frames.txt'), '3 50.000\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'), '3 50.000\n')
        r_gap = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r_gap.ok)
        self.assertIn('contiguous frame 1, got 3', r_gap.summary)

        # A diff at or before bound still fails
        _write(os.path.join(self.a, 'detclock_frames.txt'), '1 16.667\n2 33.333\n3 50.000\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'), '1 16.667\n2 33.333\n3 51.000\n')
        r_diff = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r_diff.ok)
        self.assertIn('50.000', r_diff.diffs[0])

        # Ending before bound fails
        _write(os.path.join(self.b, 'detclock_frames.txt'), '1 16.667\n2 33.333\n')
        r_short = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r_short.ok)
        self.assertIn('before e2e bound 3', r_short.summary)

        # Incomplete e2e.log session fails
        _write(os.path.join(self.b, 'e2e.log'),
               '20:00:00 session of 2: _det_idle_nomovie, second_scn; exe client.exe\n'
               '20:00:15 result: {"name": "_det_idle_nomovie", "passed": true, "frame_start": 0, "frame_end": 3}\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'), '1 16.667\n2 33.333\n3 50.000\n')
        r_inc = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r_inc.ok)
        self.assertIn('incomplete session', r_inc.summary)

        # Differing e2e.log frame_end bounds fails
        _write(os.path.join(self.b, 'e2e.log'),
               '20:00:00 session of 1: _det_idle_nomovie; exe client.exe\n'
               '20:00:15 result: {"name": "_det_idle_nomovie", "passed": true, "frame_start": 0, "frame_end": 2}\n')
        r_bnd = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r_bnd.ok)
        self.assertIn('scenario frame ranges differ', r_bnd.summary)

        # e2e.log in only one run falls back to strict full comparison
        os.remove(os.path.join(self.b, 'e2e.log'))
        _write(os.path.join(self.a, 'detclock_frames.txt'), '1 16.667\n2 33.333\n3 50.000\n4 66.667\n')
        _write(os.path.join(self.b, 'detclock_frames.txt'), '1 16.667\n2 33.333\n3 50.000\n')
        r_one_e2e = g4cmp.compare_frames(self.a, self.b)
        self.assertFalse(r_one_e2e.ok)
        self.assertIn('frame count 4 vs 3', ' '.join(r_one_e2e.diffs))

    def test_gadgets_timestamped_pairing_by_sequence_index(self):
        self._gadget_file(os.path.join(self.a, 'gadgets_200735_1.txt'), ptr='11111111')
        self._gadget_file(os.path.join(self.a, 'gadgets_200738_2.txt'), ptr='22222222')
        self._gadget_file(os.path.join(self.b, 'gadgets_201501_1.txt'), ptr='AAAAAAAA')
        self._gadget_file(os.path.join(self.b, 'gadgets_201504_2.txt'), ptr='BBBBBBBB')
        res = g4cmp.compare_runs(self.a, self.b, checks=['gadgets'])
        self.assertEqual([k for k, _ in res], ['gadgets_#0001', 'gadgets_#0002'])
        self.assertTrue(all(r.ok for _, r in res), res)

        # Missing sequence number in one run fails
        os.remove(os.path.join(self.b, 'gadgets_201504_2.txt'))
        res_miss = g4cmp.compare_runs(self.a, self.b, checks=['gadgets'])
        self.assertTrue(any(k == 'gadgets_#0002' and (not r.ok) and 'missing in B' in r.summary
                            for k, r in res_miss), res_miss)

        # Duplicate sequence index in one run fails loudly rather than silently overwriting
        self._gadget_file(os.path.join(self.b, 'gadgets_201504_2.txt'), ptr='BBBBBBBB')
        self._gadget_file(os.path.join(self.b, 'gadgets_201509_2.txt'), ptr='CCCCCCCC')
        res_dup = g4cmp.compare_runs(self.a, self.b, checks=['gadgets'])
        self.assertTrue(any((not r.ok) and 'duplicate' in r.summary for _, r in res_dup), res_dup)


if __name__ == '__main__':
    unittest.main()
