"""Unit tests for rampcheck.py: whose change of the ramp it is by the guard's log, the names in a build, the verdicts."""
import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rampcheck  # noqa: E402
import rampguard  # noqa: E402

CHANGE = r'\\.\DISPLAY1 changed to [45, 80, 143, 201, 255]: put back ok'


def log(*rows):
    """(seconds, text) rows as the guard writes them."""
    return [f'12-24 06:{int(t // 60):02}:{t % 60:06.3f} {text}' for t, text in rows]


T0 = time.mktime((2026, 12, 24, 6, 0, 0, 0, 0, -1))


def start(pid, ours=True):
    return f'client {pid} {"a" if ours else "NOT a"} harness client: C:\\x\\client.exe'


class Changes(unittest.TestCase):
    def test_alone_and_beside(self):
        got = rampcheck.changes(log((0, 'guard starts, pid 1'), (1, start(7)), (2, CHANGE), (3, start(8)), (5, CHANGE),
                                    (6, 'client 8 ended'), (7, CHANGE), (8, 'client 7 ended'), (9, CHANGE)), 7, T0)
        self.assertEqual([[], [8], []], [c['beside'] for c in got['changes']])
        self.assertTrue(got['seen'])
        self.assertFalse(got['gap'])

    def test_a_new_clients_first_change_can_precede_its_line(self):
        got = rampcheck.changes(log((1, start(7)), (5, CHANGE), (5.2, start(8)), (9, CHANGE), (9.6, start(9))), 7, T0)
        self.assertEqual([[8], [8]], [c['beside'] for c in got['changes']])

    def beside(self, *rows, since=T0):
        return [c['beside'] for c in rampcheck.changes(log(*rows), 7, since)['changes']]

    def test_a_reused_pid(self):
        rows = ((1, start(7)), (2, CHANGE), (3, 'client 7 ended'), (14, start(7)), (15, 'client 7 ended'))
        self.assertEqual([], self.beside(*rows, since=T0 + 10))
        self.assertEqual([[]], self.beside(*rows))
        self.assertFalse(rampcheck.changes(log(*rows), 7, T0 + 60)['seen'])
        died = ((1, start(7)), (2, CHANGE), (12, 'guard starts, pid 2'), (13, start(7)))    # no 'ended' logged
        self.assertEqual([], self.beside(*died, since=T0 + 10))
        self.assertFalse(rampcheck.changes(log(*died), 7, T0 + 10)['gap'])

    def test_a_change_logged_after_the_end(self):
        self.assertEqual([[]], self.beside((1, start(7)), (2, 'client 7 ended'), (2.01, CHANGE)))
        self.assertEqual([[8]], self.beside((1, start(7)), (1, start(8)), (2, 'client 8 ended'), (2.01, CHANGE)))

    def test_a_ramp_left_over(self):
        refused = CHANGE.replace('ok', 'REFUSED')
        self.assertEqual([[8], [8], [8], []], self.beside(
            (1, start(7)), (1, start(8)), (2, refused), (3, 'client 8 ended'), (5, refused), (6, CHANGE), (7, CHANGE)))
        for left in ('the other client ended', r'\\.\DISPLAY1 reads [1, 2, 3, 4, 5]: not taken as the original',
                     r'no client left: the guard rests; NOT put back: \\.\DISPLAY1',
                     'an earlier guard was killed while clients ran: its originals are taken for X'):
            self.assertEqual([['?'], []], self.beside((1, left), (2, start(7)), (3, CHANGE), (4, CHANGE)), left)

    def test_a_change_during_the_guards_pause(self):
        again = CHANGE + '; again in 1 s at the earliest'
        self.assertEqual([[8], [8], []], self.beside(
            (1, start(7)), (1, start(8)), (2, again), (2.1, 'client 8 ended'), (3, CHANGE), (4, CHANGE)))

    def test_a_line_of_last_summer(self):
        old = ['06-20 06:00:00.000 ' + start(7)]        # half a year back: read as the next year's
        self.assertFalse(rampcheck.changes(old, 7, T0, T0 + 60)['seen'])

    def test_a_new_original_while_it_runs(self):
        self.assertEqual([['?']], self.beside((1, start(7)), (2, r'original \\.\DISPLAY1 [32, 64, 128, 192, 255]')))

    def test_the_turn_of_the_year(self):
        since = time.mktime((2026, 12, 31, 23, 59, 0, 0, 0, -1))
        rows = ['12-31 23:59:30.000 ' + start(7), '01-01 00:00:10.000 ' + CHANGE]
        self.assertEqual(1, len(rampcheck.changes(rows, 7, since)['changes']))

    def test_gaps(self):
        for rows in ([(1, start(7)), (2, start(8, False)), (2, 'another client runs: nothing is written')],
                     [(1, start(8, False)), (1, 'another client runs: nothing is written'), (2, start(7))],
                     [(1, start(7)), (2, 'guard starts, pid 2'), (3, start(7))]):
            self.assertTrue(rampcheck.changes(log(*rows), 7, T0)['gap'], rows)
        rows = [(1, start(8, False)), (1, 'another client runs: nothing is written'), (2, 'client 8 ended'),
                (2, 'the other client ended'), (3, start(7)), (4, 'client 7 ended'), (5, 'guard starts, pid 2')]
        self.assertFalse(rampcheck.changes(log(*rows), 7, T0)['gap'])

    def test_watched_beside_another_client(self):
        other, seen = [(2, start(8, False)), (2, rampguard.WATCHED)], r'\\.\DISPLAY1 changed to [1]: left alone beside another client'
        end = [(4, 'client 8 ended'), (4, 'the other client ended')]
        got = rampcheck.changes(log((1, start(7)), *other, *end), 7, T0)
        self.assertEqual((False, []), (got['gap'], got['changes']))         # watched all the time, no change
        got = rampcheck.changes(log((1, start(7)), *other, (3, seen), *end), 7, T0)
        self.assertEqual([[8]], [c['beside'] for c in got['changes']])
        got = rampcheck.changes(log(*other, (3, start(7)), *end), 7, T0)    # started beside it: watched too
        self.assertEqual((False, []), (got['gap'], got['changes']))
        got = rampcheck.changes(log(*other, (2.5, seen), *end, (5, start(7))), 7, T0)
        self.assertFalse(got['gap'])
        got = rampcheck.changes(log(*other, (2.5, seen), (3, start(7)), *end), 7, T0)
        self.assertTrue(got['gap'])                 # the ramp stood changed: writing the same one again is not seen

    def test_a_client_not_known_as_the_harnesss(self):
        """Nothing is watched for it alone: its path could not be read, at first or all the time."""
        rows = [(1, start(7, False)), (1, rampguard.WATCHED)]
        for more in ([], [(1.2, start(7)), (1.2, 'the other client ended')]):
            self.assertTrue(rampcheck.changes(log(*rows, *more, (5, 'client 7 ended')), 7, T0)['gap'])

    def test_a_ramp_unread_or_put_back(self):
        got = rampcheck.changes(log((1, start(7)), (2, r'\\.\DISPLAY1 cannot be read beside another client')), 7, T0)
        self.assertTrue(got['gap'])
        left = r'\\.\DISPLAY1 changed to [1]: left alone beside another client'       # one so short that only put() saw it
        self.assertTrue(rampcheck.changes(log((1, left), (2, start(7))), 7, T0)['gap'])
        self.assertFalse(rampcheck.changes(log((1, left), (1.1, CHANGE), (2, start(7))), 7, T0)['gap'])

    def test_beside_a_game_that_sets_no_ramp(self):
        """The guard's own lines, judged: it writes as if that game did not run; the verdict still counts it."""
        normal, bright = (1,) * 768, (2,) * 768
        def verdict(*ramps):
            rows, now = [], [1]
            g = rampguard.Guard(lambda d, r: True, lambda s: rows.append((now[0], s)), lambda r: r == normal)
            g.procs(0, {'D': normal, 'E': normal}, False, False)
            rows += [(1, start(8, False)), (1, 'client 8 names no ramp function: ramps are put back beside it'), (1, start(7))]
            g.procs(1, {'D': normal, 'E': normal}, True, False)
            for now[0], r in enumerate(ramps, 2):
                g.ramps(now[0], r)
            got = rampcheck.changes(log(*rows), 7, T0)
            return rampcheck.judge({'retail': False, 'binding': 'native', 'names': {}, 'guard': True, **got})[0]
        whole = {'D': normal, 'E': normal}
        self.assertIs(True, verdict(whole, whole))
        self.assertIsNone(verdict(whole, {'D': bright, 'E': normal}, whole))    # the game's or the client's
        self.assertIsNone(verdict(whole, {'D': normal}, whole))                 # E unread for a while

    def test_unread_ends(self):
        rows = [(1, start(8)), (2, 'D cannot be read'), (3, 'D is read again'), (4, start(7))]
        self.assertFalse(rampcheck.changes(log(*rows), 7, T0)['gap'])
        self.assertTrue(rampcheck.changes(log(*rows[:2], rows[3]), 7, T0)['gap'])

    def test_never_seen(self):
        self.assertFalse(rampcheck.changes(log((1, start(8)), (2, CHANGE)), 7, T0)['seen'])

    def test_the_guards_own_words(self):
        """The log's texts come from rampguard: what it says today is what changes() reads."""
        said = []
        g = rampguard.Guard(lambda d, r: True, said.append, lambda r: r == 1)
        with unittest.mock.patch.object(rampguard, 'show', str):
            g.procs(0, {'D': 1}, False, False)
            g.procs(1, {'D': 1}, True, False)
            g.ramps(2, {'D': 2})
            g.procs(3, {'D': 1}, True, True)
            g.ramps(4, {'D': 3})
        self.assertTrue(said[0].startswith('original D '))
        rows = [(1, said[0]), (1, start(7))] + [(2, t) for t in said[1:]]
        got = rampcheck.changes(log(*rows), 7, T0)
        self.assertEqual(2, len(got['changes']))
        self.assertFalse(got['gap'])


class Judge(unittest.TestCase):
    def rec(self, **kw):
        return {'pid': 7, 'since': 0, 'until': 9, 'binding': 'native', 'retail': False, 'names': {}, 'guard': True, 'seen': True, 'gap': False,
                'changes': [], **kw}

    def test_verdicts(self):
        alone, both = [{'what': 'w', 'beside': []}], [{'what': 'w', 'beside': [8]}]
        for want, rec, given in ((True, self.rec(), ()), (False, self.rec(changes=alone), ()),
                                 (False, self.rec(changes=both), {7, 8}), (None, self.rec(changes=both), {7}),
                                 (False, self.rec(changes=both + alone), {7}),
                                 (False, self.rec(names={'c.exe': ['SetDeviceGammaRamp']}), ()),
                                 (None, self.rec(guard=False), ()), (None, self.rec(seen=False), ()),
                                 (None, self.rec(gap=True), ()), (False, self.rec(gap=True, changes=alone), ()),
                                 (None, self.rec(retail=True, changes=alone), ()),
                                 (None, self.rec(binding='shim', changes=alone), ())):
            self.assertIs(want, rampcheck.judge(rec, given)[0], rec)

    def test_a_shim_run_beside_does_not_blame_the_native_one(self):
        both = [{'what': 'w', 'beside': [8]}]
        recs = {'a': self.rec(changes=both), 'b': self.rec(pid=8, binding='shim')}
        self.assertIsNone(rampcheck.judge_all(recs)['a'][0])

    def test_only_runs_of_the_same_time_are_beside(self):
        both = [{'what': 'w', 'beside': [8]}]
        for since, want in ((5, False), (10, None)):
            recs = {'a': self.rec(changes=both), 'b': self.rec(pid=8, since=since, until=20)}
            self.assertIs(want, rampcheck.judge_all(recs)['a'][0])
        self.assertIsNone(rampcheck.judge(self.rec(changes=[{'what': 'w', 'beside': ['?']}]), {7, 8})[0])


class Main(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = t.name

    def put(self, name, data):
        p = os.path.join(self.d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as h:
            h.write(data)
        return p

    def run_main(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = rampcheck.main(list(argv))
        return rc, out.getvalue()

    def test_builds(self):
        clean, bad = self.put('clean/c.exe', b'MZ..GetDeviceGammaRamp'), self.put('bad/c.exe', b'MZ..SetDeviceGammaRamp\0')
        dll = self.put('dll/c.exe', b'MZ')
        self.put('dll/x.DLL', b'..SetGammaRamp..')
        self.assertEqual(0, self.run_main(clean)[0])
        self.assertEqual(1, self.run_main(clean, bad)[0])
        rc, out = self.run_main(dll)
        self.assertEqual(1, rc)
        self.assertIn('x.DLL: SetGammaRamp', out)
        self.assertEqual(2, self.run_main(os.path.join(self.d, 'none.exe'))[0])
        self.assertEqual(2, self.run_main(os.path.join(self.d, 'clean'))[0])

    def test_record_then_run(self):
        root, out = os.path.join(self.d, 'guard'), os.path.join(self.d, 'run', 'ours-1')
        os.makedirs(root)
        os.makedirs(out)
        beat = {'pid': os.getpid(), 'displays': 1, 'guarded': 1}
        exe = self.put('clean/c.exe', b'MZ')
        for rows, want in ((((1, start(7)), (2, 'client 7 ended')), 0),
                           (((1, start(7)), (2, CHANGE), (3, 'client 7 ended')), 1)):
            rampguard.write_json(rampguard.files(root)['beat'], beat)
            with open(rampguard.files(root)['log'], 'w', encoding='utf-8') as h:
                h.write('\n'.join(log(*rows)))
            rampcheck.record(out, 7, 'native', False, [exe], beat, T0, root)
            self.assertEqual(want, self.run_main(os.path.join(self.d, 'run'))[0])
        rampcheck.record(out, 7, 'native', False, [exe], None, T0, root)       # no guard before the client started
        with open(os.path.join(out, 'ramp.json'), encoding='utf-8') as h:
            self.assertFalse(json.load(h)['guard'])

    def test_a_session_without_a_whole_record(self):
        import detrun
        good = {'pid': 7, 'since': 0, 'until': 9, 'binding': 'native', 'retail': False, 'names': {}, 'guard': True,
                'seen': True, 'gap': False, 'changes': []}
        p = self.put('run/a/ramp.json', json.dumps(good).encode())
        run = os.path.join(self.d, 'run')
        self.assertEqual(0, self.run_main(run)[0])
        self.assertEqual(2, self.run_main(p)[0])        # a file, but no program
        self.put('run/b/e2e.log', b'')
        self.assertEqual(2, self.run_main(run)[0])
        self.put('run/b/ramp.json', b'[1]')
        self.assertEqual(2, self.run_main(run)[0])
        self.assertEqual([], detrun.ramp_runs({'ours-1': run}))
        self.put('run/b/ramp.json', json.dumps({**good, 'names': {'c.exe': ['SetGammaRamp']}}).encode())
        self.assertEqual(['ours-1'], detrun.ramp_runs({'ours-1': run}))
        with unittest.mock.patch.object(rampcheck, 'records', side_effect=OSError), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual([], detrun.ramp_runs({'ours-1': run}))


if __name__ == '__main__':
    unittest.main()
