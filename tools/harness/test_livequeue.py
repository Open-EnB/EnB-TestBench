"""Unit tests for livequeue.py: a native client's input on the real clock, and the gaps between its frames."""
import json
import os
import struct
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clientrun  # noqa: E402
import livequeue  # noqa: E402


class Temp(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = t.name


class Queue(Temp):
    def test_a_click_goes_out_message_by_message_and_nothing_is_held(self):
        q = livequeue.LiveQueue(self.d)
        self.addCleanup(q.close)
        frames, waits = iter((10, 40, 70)), []

        def pause(secs):
            waits.append(secs)
            q.sched.map[:4] = struct.pack('<i', next(frames))
        q.sched.map[:4] = struct.pack('<i', next(frames))
        clientrun.post_step(0x1234, 'click', '3 5', tag=True, send=q.sender(0x1234), pause=pause)
        with open(os.path.join(self.d, 'input.queue'), encoding='ascii') as h:
            rows = [line.split() for line in h.read().splitlines()]
        self.assertEqual([['m', '12', '1234', '200'], ['m', '42', '1234', '201'], ['m', '72', '1234', '202']],
                         [r[:4] for r in rows])
        self.assertEqual({'50003'}, {r[5] for r in rows})
        self.assertTrue(all(int(r[4], 16) >> 16 == 0x5043 for r in rows))
        self.assertEqual([0.05, 0.05], waits)
        self.assertEqual(b'\0' * 4, q.sched.map[4:8])           # the hold's limit: none
        self.assertEqual({'D3D8SHOT_QUEUE', 'D3D8SHOT_FRAMEMAP'}, set(q.env()))


class Frames(Temp):
    def gaps(self, *rows):
        g = livequeue.Gaps()
        for t, f in rows:
            g.look(t, f)
        return g

    def test_gaps_and_rate(self):
        rows = [(1 + k / 100, k + 1) for k in range(101)]               # 1.00-2.00 s: 100 a second
        rows += [(2.0 + k / 100, 101) for k in range(1, 50)]            # still for 0.5 s
        rows += [(2.5 + k / 100, 102 + k) for k in range(51)]
        rec = self.gaps(*rows).record()
        self.assertEqual([[2.0, 490.0, 510.0, 101]], rec['gaps'])       # seen still; at most
        whole = livequeue.measure(rec)
        self.assertEqual((2.0, 490.0, 1, 1, 0, 0), tuple(whole[k] for k in (
            'seconds', 'longest_ms', 'over33', 'over100', 'unsure', 'missing')))
        self.assertAlmostEqual(75.5, whole['fps'], delta=1)
        self.assertEqual(0.0, livequeue.measure(rec, 1.0, 1.9)['longest_ms'])

    def test_a_gap_that_touches_a_span_counts_in_full(self):
        rec = self.gaps(*[(1 + k / 1000, 1 if k < 150 else k) for k in range(400)]).record()
        m = livequeue.measure(rec, 1.07, 1.3)
        self.assertEqual((149.0, 1), (m['longest_ms'], m['over100']))

    def test_a_frozen_span_has_no_frames(self):
        rows = [(1 + k / 1000, k + 1) for k in range(1000)] + [(2 + k / 1000, 1000) for k in range(1000)]
        self.assertEqual(0.0, livequeue.measure(self.gaps(*rows).record(), 2.0, 2.5)['fps'])

    def test_a_gap_open_at_the_end_counts(self):
        rows = ((1, 1), (1.01, 2), (5, 2))
        self.assertEqual(3990, livequeue.measure(self.gaps(*rows).record())['longest_ms'])

    def test_a_freeze_that_ends_in_the_clients_exit_counts(self):
        rows = [(1 + k / 100, k + 1) for k in range(100)] + [(2 + k / 100, 100) for k in range(800)]
        m = livequeue.measure(self.gaps(*rows).record(exited=True))
        self.assertGreater(m['longest_ms'], 7800)
        at_once = self.gaps(*rows[:100], *[(2 + k / 100, 100) for k in range(9)]).record(exited=True)
        m = livequeue.measure(at_once)
        self.assertEqual((0.0, 0, 1), (m['longest_ms'], m['over33'], m['unsure']))

    def test_an_uncertain_gap_tells_its_size(self):
        m = livequeue.measure(self.gaps((1, 1), (1.01, 2), (1.05, 2), (1.4, 60), (1.401, 61)).record())
        self.assertEqual((40.0, 400.0, 1), (m['longest_ms'], m['at_most_ms'], m['over33']))
        self.assertEqual(2, m['unsure100'])
        with open(os.path.join(self.d, livequeue.FILE), 'w', encoding='utf-8') as h:
            json.dump(self.gaps((1, 1), (6, 900), (6.001, 901)).record(), h)
        said = []
        livequeue.report(self.d, out=said.append)
        self.assertIn('longest gap seen under 25 ms, at most 5001.0 ms', said[1])
        self.assertIn('unsure: 2 over 33, 2 over 100', said[1])

    def test_the_time_before_the_first_frame_is_no_gap(self):
        rec = self.gaps((0, 0), (9, 0), (9.01, 1), (9.02, 2)).record()
        self.assertEqual(([], 9.01), (rec['gaps'], rec['first'][0]))
        self.assertIsNone(livequeue.measure(self.gaps((0, 0), (9, 0)).record()))

    def test_what_was_not_watched_is_never_a_good_result(self):
        rec = self.gaps(*[(10 + k / 100, k + 1) for k in range(101)]).record()
        self.assertIsNone(livequeue.measure(rec, 1, 9))
        self.assertIsNone(livequeue.measure(rec, 13, None))
        m = livequeue.measure(rec, 9, 23)
        self.assertEqual((1.0, 13.0), (m['seconds'], m['missing']))
        self.assertAlmostEqual(100, m['fps'], delta=1)

    def test_the_watchers_own_pause_is_not_the_clients(self):
        rec = self.gaps((1, 1), (1.3, 90), (1.301, 91)).record()
        m = livequeue.measure(rec)
        self.assertEqual((300, 0.0, 0, 0, 2), (rec['poll_ms'], *(m[k] for k in (
            'longest_ms', 'over33', 'over100', 'unsure'))))

    def test_spans(self):
        lines = ['    1.50 antprox late Sector: answer held for 8000 ms', '    2.00 msg     x',
                 '    9.50 antprox late Sector: answer sent after 8000 ms', '   20.00 antprox late Sector: answer held']
        got = livequeue.spans(lines, 'late .*held', 'late .*sent')
        self.assertEqual([(1.5, 9.5), (20.0, None)], [s[:2] for s in got])

    def test_report(self):
        rec = self.gaps(*[(1 + k / 100, k + 1) for k in range(101)],
                        *[(2 + k / 100, 101) for k in range(1, 200)], (4, 102)).record()
        with open(os.path.join(self.d, livequeue.FILE), 'w', encoding='utf-8') as h:
            json.dump(rec, h)
        with open(os.path.join(self.d, 'events.log'), 'w', encoding='utf-8') as h:
            h.write('    1.10 antprox held\n    1.90 antprox sent\n    2.50 antprox held\n    3.50 antprox sent\n')
        said = []
        self.assertEqual(0, livequeue.report(self.d, 'held', 'sent', out=said.append))
        self.assertIn('longest gap under 25 ms, 0 over 33 ms', said[1])
        self.assertIn('0.0 frames/s, longest gap seen 1990.0 ms, at most 2010.0 ms, 1 over 33 ms, 1 over 100 ms', said[2])
        self.assertEqual(1, livequeue.report(self.d, 'nothing', 'sent', out=said.append))
        self.assertEqual(1, livequeue.report(self.d, 'held', 'sent', within=9, out=said.append))
        self.assertIn('NOT WATCHED', said[-1])
        with open(os.path.join(self.d, 'events.log'), 'a', encoding='utf-8') as h:
            h.write('    7.00 antprox held\n    7.10 antprox held\n    7.50 antprox sent\n')
        self.assertEqual(1, livequeue.report(self.d, 'held', 'sent', out=said.append))
        self.assertIn('NOT MEASURED', said[-1])
        self.assertIn('1 --from line(s) inside another span', said[-4])
        os.remove(os.path.join(self.d, 'events.log'))
        self.assertEqual(1, livequeue.report(self.d, 'held', 'sent', out=said.append))
        self.assertEqual(2, livequeue.main([os.path.join(self.d, 'none')]))

    def test_the_thread(self):
        t0, n, stop = time.monotonic(), [0], threading.Event()

        def client():
            while not stop.is_set():
                n[0] += 1
                time.sleep(.3 if n[0] == 10 else .002)
        c = threading.Thread(target=client, daemon=True)
        w = livequeue.Watcher(lambda: n[0], lambda: time.monotonic() - t0).start()
        c.start()
        time.sleep(.7)
        rec = w.stop(self.d)
        stop.set()
        self.assertIsNone(w.stop(self.d))
        self.assertGreaterEqual(livequeue.measure(rec)['longest_ms'], 200)
        self.assertTrue(os.path.isfile(os.path.join(self.d, livequeue.FILE)))

    def test_the_thread_ends_with_the_client(self):
        w = livequeue.Watcher(lambda: 5, lambda: 0.0, lambda: True).start()
        w.thread.join(5)
        self.assertTrue(w.stop(self.d)['exited'])


if __name__ == '__main__':
    unittest.main()
