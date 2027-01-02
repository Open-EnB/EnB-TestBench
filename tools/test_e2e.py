"""Tests for tools/harness/e2e.py: the scenario parser, the event stream and matcher, the gen summary, verdicts.

    python -m unittest discover -s tools -p "test_*.py"

Standard library only; no client is run.
"""
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'harness'))

import e2e  # noqa: E402

GADGETS = {'hud.navmap': (140, 946)}


def P(text, loader=None):
    return e2e.parse(text, 't', GADGETS, loader)


class ParserTest(unittest.TestCase):
    def test_headers_and_steps(self):
        sc = P("name: a test\nexpected-fail: Unknown_1 is a stand-in\ntimeout: 90\n"
               "wait-event antprox 'received START_ACK' within 120\nclick gadget hud.navmap\nclick 10,20\n"
               "key 0x0D\ntext 'hello world'\nalive 2.5\nshot open_1\nexpect-no CRASH\n"
               "expect-event stubs '^POC input: replayed'\n")
        self.assertEqual(sc['expected_fail'], 'Unknown_1 is a stand-in')
        self.assertEqual(sc['timeout'], 90)
        ops = [s['op'] for s in sc['steps']]
        self.assertEqual(ops, ['wait-event', 'click', 'click', 'key', 'text', 'alive', 'shot', 'expect-no',
                               'expect-event'])
        w = sc['steps'][0]
        self.assertEqual((w['source'], w['pattern'].pattern, w['within']), ('antprox', 'received START_ACK', 120))
        self.assertEqual((sc['steps'][1]['x'], sc['steps'][1]['y'], sc['steps'][1]['gadget']), (140, 946, 'hud.navmap'))
        self.assertEqual((sc['steps'][2]['x'], sc['steps'][2]['gadget']), (10, None))
        self.assertEqual(sc['steps'][3]['vk'], 13)
        self.assertEqual(sc['steps'][4]['text'], 'hello world')
        self.assertEqual(sc['steps'][5]['seconds'], 2.5)
        self.assertEqual(sc['steps'][7]['pattern'].pattern, '^CRASH:')
        self.assertEqual(sc['steps'][7]['source'], 'any')        # the proxy's d3d8shot.log or a stubs.log
        self.assertEqual(sc['steps'][8]['within'], 15.0)       # expect-event's default

    def test_wait_since(self):
        sc = P("wait-since antprox 'sector session 2 of 2' 40\nwait-since files x 0\n")
        a, b = sc['steps']
        self.assertEqual((a['op'], a['source'], a['pattern'].pattern, a['seconds']),
                         ('wait-since', 'antprox', 'sector session 2 of 2', 40.0))
        self.assertEqual(b['source'], 'proxy')
        self.assertEqual(e2e._desc(a), "antprox 'sector session 2 of 2' 40")
        for bad in ("wait-since antprox x\n", "wait-since nowhere x 4\n", "wait-since antprox x soon\n",
                    "wait-since antprox x -1\n", "wait-since antprox ( 4\n"):
            with self.assertRaises(e2e.ScenarioError, msg=bad):
                P(bad)

    def test_since_time_newest_line_or_the_wait_that_matched(self):
        t = [0.0]
        ev = e2e.Events({}, clock=lambda: t[0])
        pat = re.compile('playback of 1, sector session 2')
        for when, text in ((1.0, 'playback of 1, sector session 2 of 2'), (2.0, 'other'),
                           (3.0, 'playback of 1, sector session 2 of 2 again')):
            t[0] = when
            ev.add('antprox', text)
        self.assertEqual(e2e.since_time(ev, [], 'antprox', pat, 0), 3.0)        # the newest
        self.assertIsNone(e2e.since_time(ev, [], 'antprox', pat, 3))          # before the scenario: not its own
        self.assertIsNone(e2e.since_time(ev, [], 'proxy', pat, 0))
        hit = (5.0, 'antprox', 'Sector connection #3: playback of 1, sector session 2 of 2 (ea:9b25)')
        self.assertEqual(e2e.since_time(ev, [hit], 'antprox', pat, 3), 5.0)  # a wait's own pattern was another
        self.assertIsNone(e2e.since_time(ev, [hit], 'proxy', pat, 3))
        ev2 = e2e.Events({}, clock=lambda: t[0], window=2)                     # the line left the window
        t[0] = 1.0
        ev2.add('antprox', 'playback of 1, sector session 2 of 2')
        for _ in range(3):
            ev2.add('proxy', 'file opened')
        self.assertIsNone(e2e.since_time(ev2, [], 'antprox', pat, 0))
        self.assertEqual(e2e.since_time(ev2, [(1.0, 'antprox', 'playback of 1, sector session 2 of 2')],
                                        'antprox', pat, 0), 1.0)

    def test_wait_quiet_and_click_until(self):
        sc = P("wait-quiet files 1.5\nwait-quiet proxy 0.5 within 9\n"
               "click 640,512 until antprox 'VERSION_RESPONSE' every 0.25 within 100\n"
               "click 1,2 until msg x redo 1\n")
        q, q2, c, c2 = sc['steps']
        self.assertEqual((q['source'], q['quiet'], q['within']), ('proxy', 1.5, 30.0))      # files: the proxy's log
        self.assertEqual((q2['quiet'], q2['within']), (0.5, 9.0))
        self.assertEqual((c['x'], c['until']['source'], c['until']['every'], c['until']['within'], c['until']['redo']),
                         (640, 'antprox', 0.25, 100.0, 0))
        self.assertEqual((c2['until']['every'], c2['until']['within'], c2['until']['redo']), (0.5, 60.0, 1))
        for bad in ("wait-quiet proxy\n", "wait-quiet any 1\n", "wait-quiet proxy soon\n", "click 1,2 until msg\n"):
            with self.assertRaises(e2e.ScenarioError, msg=bad):
                P(bad)

    def test_expect_crash_header(self):
        sc = P("expect-crash: ^CRASH: code C0000005 at 0075CC75\nalive 2\n")
        self.assertTrue(sc['expect_crash'].search('CRASH: code C0000005 at 0075CC75 (address 00000005) stack: 1'))
        self.assertFalse(sc['expect_crash'].search('CRASH: code C0000005 at 00400000'))
        self.assertIsNone(P("alive 2\n")['expect_crash'])
        with self.assertRaises(e2e.ScenarioError):
            P("expect-crash:\nalive 2\n")

    def test_expect_crash_at_run_time(self):
        """standing_check and crash_end as a scenario's tick() and end use them (#48's review): the expected crash,
        another crash, no crash, the session ending without a crash line, and an own expect-no watch first."""
        import re
        from types import SimpleNamespace as W
        pat = re.compile(r'^CRASH: code C0000005 at 0075CC75')
        right = (12.0, 'proxy', 'CRASH: code C0000005 at 0075CC75 (address 00000005) stack: 00ACD0B3')
        wrong = (12.0, 'proxy', 'CRASH: code C0000005 at 00401000 (address 00000000) stack: 1')

        def always(hit):
            return {'source': 'proxy', 'pattern': re.compile('^CRASH:'), 'line': '(always)', 'watch': W(hit=hit)}
        # the expected crash: passed, wherever it comes
        text, hit = e2e.standing_check([always(None), always(right)], pat)
        self.assertEqual((text.startswith('expect-crash: CRASH'), hit), (True, right))
        self.assertIsNone(e2e.crash_end(pat, hit, text))
        # another crash: failed, as without the header
        text, hit = e2e.standing_check([always(wrong)], pat)
        self.assertIsNone(hit)
        self.assertIn("(always): expect-no proxy '^CRASH:' matched: CRASH: code C0000005 at 00401000", text)
        self.assertEqual(e2e.crash_end(pat, hit, text), text)
        # no crash: the steps end, and that is the failure
        text, hit = e2e.standing_check([always(None)], pat)
        self.assertEqual((text, hit), (None, None))
        self.assertIn('the steps ended with no crash', e2e.crash_end(pat, None, None))
        # the session ends (the client gone) with no crash line: that failure stands
        self.assertEqual(e2e.crash_end(pat, None, 'the client exited'), 'the client exited')
        # an own expect-no comes before the always-on check, even on the expected crash's line
        own = {'source': 'any', 'pattern': re.compile('^CRASH:'), 'line': 'x:9', 'watch': W(hit=right)}
        text, hit = e2e.standing_check([always(right), own], pat)
        self.assertIsNone(hit)
        self.assertTrue(text.startswith('x:9: expect-no any'))
        # without expect-crash nothing changes
        self.assertTrue(e2e.standing_check([always(right)], None)[0].startswith('(always): expect-no'))
        self.assertIsNone(e2e.crash_end(None, None, None))
        self.assertEqual(e2e.crash_end(None, None, 'x'), 'x')

    def test_stand_in_step(self):
        sc = P("stand-in '^STUB first call: POC Unknown5CE240Class'\n")
        st = sc['steps'][0]
        self.assertEqual((st['op'], st['source']), ('stand-in', 'stubs'))
        with self.assertRaises(e2e.ScenarioError):
            P("stand-in\n")

    def test_stray_step(self):
        sc = P("stray click gadget hud.navmap\nstray key 0x0D\n")
        self.assertEqual([(s['op'], s['what']) for s in sc['steps']], [('stray', 'click'), ('stray', 'key')])
        self.assertEqual((sc['steps'][0]['x'], sc['steps'][1]['vk']), (140, 13))
        for bad in ("stray\n", "stray key\n", "stray tap 1,2\n"):
            with self.assertRaises(e2e.ScenarioError, msg=bad):
                P(bad)

    def test_comments_and_blank_lines(self):
        sc = P("# a comment\n\n  alive 1  # trailing\n")
        self.assertEqual(len(sc['steps']), 1)

    def test_include_marks_own_steps(self):
        texts = {'base': "messages: on\nalive 1\nkey 13\n"}
        sc = P("include base\nalive 2\n", texts.get)
        self.assertEqual([s['op'] for s in sc['steps']], ['alive', 'key', 'alive'])
        self.assertEqual(sc['own'], 2)
        self.assertTrue(sc['messages'])                       # an included header that needs msglisten carries over

    def test_errors(self):
        for bad in ("bogus 1\n", "click gadget nowhere\n", "click 10\n", "wait-event nosuch 'x'\n",
                    "wait-event antprox '('\n", "key nosuchkey\n", "shot 'a b'\n", "text a b\n", "alive\n",
                    "unknown: header\nalive 1\n", "", "expect-no stubs\n", "wait-event antprox x within soon\n"):
            with self.assertRaises(e2e.ScenarioError, msg=bad):
                P(bad)

    def test_header_after_step_is_a_step_error(self):
        with self.assertRaises(e2e.ScenarioError):
            P("alive 1\nname: late\n")

    def test_the_repo_scenarios_parse(self):
        names = e2e.scenario_names()
        self.assertEqual(names[:6], e2e.ORDER)
        self.assertEqual(names[len(names) - len(e2e.LAST):], e2e.LAST)
        for n in names:
            sc = e2e.load(n)
            self.assertTrue(sc['steps'])

    def test_det_idle_nomovie_scenario(self):
        """T-CORE-0 (_det_idle_nomovie): named-only (excluded from default set) and parses cleanly."""
        self.assertNotIn('_det_idle_nomovie', e2e.scenario_names())
        self.assertNotIn('_det_idle_nomovie', e2e.scenario_names(live=True))
        sc = e2e.load('_det_idle_nomovie')
        self.assertTrue(sc['messages'])
        self.assertTrue(sc['frames'])
        ops = [s['op'] for s in sc['steps']]
        self.assertEqual(ops, ['wait-event', 'wait-event', 'expect-no', 'alive'])
        msg_step, load_step, nomovie_step, alive_step = sc['steps']
        self.assertEqual(nomovie_step['source'], 'proxy')
        self.assertRegex('load: eb_sizzle.bik = ok data:client\\movie\\eb_sizzle.bik 1 0', nomovie_step['pattern'])
        self.assertEqual(msg_step['source'], 'msg')
        self.assertTrue(msg_step['pattern'].search('Server initialized & ready to go'))
        self.assertEqual(load_step['source'], 'proxy')
        self.assertTrue(load_step['pattern'].search('load: fa_fe01a.ini = ok data:client\\ini\\fa_fe01a.ini 123 0123456789abcdef'))
        self.assertFalse(load_step['pattern'].search('load: fa_fe01a.ini = missing'))
        self.assertGreater(alive_step['seconds'], 0)

    def test_gadgets_file(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'g.txt')
        open(p, 'w').write("# x\na.b 1 2  # evidence\n")
        self.assertEqual(e2e.load_gadgets(p), {'a.b': (1, 2)})
        open(p, 'w').write("a.b 1\n")
        with self.assertRaises(e2e.ScenarioError):
            e2e.load_gadgets(p)


class RunExeDllsTest(unittest.TestCase):
    def test_reset_at_each_main(self):
        """the --manifest's exe_dlls are the run's own: main() starts them over"""
        import contextlib
        import io
        e2e.RUN_EXE_DLLS.append({'file': 'stale.dll', 'sha256': '0' * 64})
        with contextlib.redirect_stdout(io.StringIO()):
            e2e.main(['list'])
        self.assertEqual(e2e.RUN_EXE_DLLS, [])


class RunNetProfileTest(unittest.TestCase):
    def test_manifest_value(self):
        """the --manifest's net_profile is the effective ENB_NET_PROFILE of the run: the value, or None"""
        self.assertEqual(e2e.run_net_profile([{'name': 'a', 'net_profile': 'test'}, {'name': 'b', 'net_profile': 'test'}]),
                         'test')
        self.assertEqual(e2e.run_net_profile([{'name': 'a', 'net_profile': 'other'}]), 'other')
        self.assertIsNone(e2e.run_net_profile([{'name': 'a', 'net_profile': None}]))
        self.assertIsNone(e2e.run_net_profile([{'name': 'a'}]))      # a result from before the field
        self.assertIsNone(e2e.run_net_profile([]))


class EventsTest(unittest.TestCase):
    def test_tail_two_growing_files(self):
        d = tempfile.mkdtemp()
        a, b = os.path.join(d, 'a'), os.path.join(d, 'b')
        t = [100.0]
        ev = e2e.Events({'antprox': a, 'stubs': b}, clock=lambda: t[0])
        self.assertEqual(ev.poll(), 0)                         # missing files are fine
        open(a, 'w').write('one\r\ntw')
        t[0] = 101.5
        ev.poll()
        self.assertEqual(ev.lines, [(1.5, 'antprox', 'one')])  # a partial line waits for its end
        open(a, 'a').write('o\n')
        open(b, 'w').write('STUB first call: gen X\n')
        ev.poll()
        self.assertEqual([l[1:] for l in ev.lines], [('antprox', 'one'), ('antprox', 'two'),
                                                     ('stubs', 'STUB first call: gen X')])

    def test_stamps_thread_kinds(self):
        """d3d8shot's stamps file: '@N ' the main thread, '@N/K ' another; a 't' line (a thread on real time, #36)
        is an event but not one wait-quiet counts; the loader's ('l') and the release thread's ('r') are"""
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'd3d8shot_stamps.log')
        ev = e2e.Events({'proxy': p}, clock=lambda: 0.0, frame=lambda: 999)
        with open(p, 'w', encoding='utf-8') as f:
            f.write('  410680078 @195 CreateFileA("a.dds", R, disposition 3) = ok\n'
                    '  410680079 @196/l CreateFileA("b.dds", R, disposition 3) = ok\n'
                    '  410680080 @197/t CreateFileA("c.mp3", R, disposition 3) = ok\n'
                    '  410680081 @198/r CreateFileA("d.wav", R, disposition 3) = ok\n')
        ev.poll()
        # each open (a direct one: no `.\\` probe before it) and, after it, its derived load line at its frame
        want = []
        for n in ('a.dds', 'b.dds', 'c.mp3', 'd.wav'):
            want += [f'CreateFileA("{n}", R, disposition 3) = ok', f'load: {n} = ok exe:{n} ? ?']
        self.assertEqual([x[2] for x in ev.lines], want)
        self.assertEqual(ev.line_frames, [195, 195, 196, 196, 197, 197, 198, 198])
        self.assertEqual(ev.src_frames['proxy'], [195, 196, 198])      # derived lines are no activity

    @staticmethod
    def _walk(name, frame, found=None, kind=''):
        """retail's probe lines of one lookup: its walk up to `found` (a SEARCH index; None: all 15 failed)."""
        import loadevents
        k = '/' + kind if kind else ''
        out = []
        for i, e in enumerate(loadevents.SEARCH):
            ok = i == found
            out.append(f'  1 @{frame}{k} CreateFileA("{e}{name}", R, disposition 3) = {"ok" if ok else "failed"}\n')
            if ok:
                break
        return ''.join(out)

    def test_scenario_load_patterns_on_probe_lines(self):
        """binding (a) (retail): the scenarios' load patterns match the derivation of the probe lines, at the frame
        of the lookup's resolution, the line after the probe that resolved it; the loader's probes interleave by
        thread kind"""
        text = (self._walk('fa_hsi01a.ini', 40, found=5)
                + '  1 @40 CreateFileA("..\\data\\client\\ini\\fa_hsi01a.ini", R, disposition 3) = ok\n'
                + self._walk('AMDEFAULTSKEL.ABANIM00-46', 41) + self._walk('bg01.dds', 41, kind='l'))
        ev, _, _ = self._stamps(text)
        ev.poll()
        loads = [(ev.line_frames[i], x[2]) for i, x in enumerate(ev.lines) if x[2].startswith('load: ')]
        self.assertEqual(loads, [(40, 'load: fa_hsi01a.ini = ok data:client\\ini\\fa_hsi01a.ini ? ?'),
                                 (41, 'load: AMDEFAULTSKEL.ABANIM00-46 = missing'), (41, 'load: bg01.dds = missing')])
        i = next(i for i, x in enumerate(ev.lines) if x[2].startswith('load: fa_hsi01a'))
        self.assertIn('client\\ini\\fa_hsi01a.ini", R, disposition 3) = ok', ev.lines[i - 1][2])
        for pat in (r'^load: .*fa_hsi01a\.ini = ok ', r'^load: .*AMDEFAULTSKEL\.ABANIM00-46'):
            self.assertIsNotNone(ev.find('proxy', re.compile(pat)), pat)
        self.assertEqual(ev.loads.binding, 'derived')
        self.assertEqual(ev.loads.report.anomalies(), {})
        self.assertEqual(ev.src_frames['proxy'], [40] * 7 + [41] * 30)    # the probes, as before; no load line

    def test_scenario_load_patterns_mix_and_write(self):
        text = (self._walk('select.wav', 7)[:-1].rsplit('\n', 1)[0] + '\n'       # 14 failed probes
                + '  1 @7 CreateFileA("..\\data\\client\\mixfiles\\mixfile_sound_01.mix", R, disposition 3) = ok\n'
                + '  1 @7 CreateFileA("..\\data\\client\\mixfiles\\mixfile_sound_01.mix", R, disposition 3) = ok\n'
                + '  1 @9 CreateFileA("..\\data\\client\\output\\player12_options.ini", W, disposition 2) = ok\n')
        ev, _, _ = self._stamps(text)
        ev.poll()
        w = ev.watch('proxy', re.compile(r'^load: .* = ok mix:.*mixfile_sound_01\.mix '))
        self.assertEqual(ev.frame_of(w.hit), 7)
        self.assertEqual(w.hit[2], 'load: select.wav = ok mix:client\\mixfiles\\mixfile_sound_01.mix ? ?')
        w = ev.watch('proxy', re.compile(r'^write: .*player\d+_options\.ini = '))
        self.assertEqual((ev.frame_of(w.hit), w.hit[2]), (9, 'write: data:client\\output\\player12_options.ini = ok'))

    def test_scenario_load_patterns_binding_b(self):
        """binding (b): the client's own load lines; from the first, its probe lines are not derived"""
        text = (self._walk('a.ini', 3, found=5) + '  1 @3 load: a.ini = ok data:client\\ini\\a.ini 4 0123456789abcdef\n'
                + self._walk('b.ini', 4, found=5) + '  1 @4 load: b.ini = ok data:client\\ini\\b.ini 4 0123456789abcdef\n')
        ev, _, _ = self._stamps(text)
        ev.poll()
        loads = [x[2] for x in ev.lines if x[2].startswith('load: ')]
        # a.ini's lookup was derived before the client's first line told its binding; b.ini's is the client's alone
        self.assertEqual(loads, ['load: a.ini = ok data:client\\ini\\a.ini ? ?',
                                 'load: a.ini = ok data:client\\ini\\a.ini 4 0123456789abcdef',
                                 'load: b.ini = ok data:client\\ini\\b.ini 4 0123456789abcdef'])
        self.assertEqual(ev.loads.binding, 'logged')
        self.assertEqual(ev.loads.logged_at, ev.file_events_at)      # the one decision, Events'

    def test_scenario_load_patterns_stub_log_not_derived(self):
        """the harness's own open of stubs.log (_OWN_OPEN) is not the client's: no write line derived from it, and
        it does not end a walk it falls inside (no `!missing-partial`)"""
        walk = self._walk('fa_opt01a.ini', 10, found=5).splitlines(True)     # .\ ... ..\data\client\ini\ = ok
        ev, _, _ = self._stamps(walk[0] + '  1 @10 CreateFileA("stubs.log", W, disposition 4) = ok\n'
                                + ''.join(walk[1:]))
        ev.poll()
        derived = [x[2] for x in ev.lines if x[2].startswith(('load: ', 'write: '))]
        self.assertEqual(derived, ['load: fa_opt01a.ini = ok data:client\\ini\\fa_opt01a.ini ? ?'])
        self.assertEqual(ev.loads.report.anomalies(), {})

    def _stamps(self, text):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'd3d8shot_stamps.log')
        t = [0.0]
        ev = e2e.Events({'proxy': p}, clock=lambda: t[0], frame=lambda: 999)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return ev, t, p

    def test_binding_a_probes_are_activity(self):
        """retail (binding (a)): every CreateFileA line is wait-quiet's activity and the loading, as before"""
        ev, t, p = self._stamps('  1 @10 CreateFileA(".\\a.ini", R, disposition 3) = failed\n'
                                '  2 @11 CreateFileA("..\\data\\client\\ini\\a.ini", R, disposition 3) = ok\n'
                                '  3 @12 input: replayed click\n')
        t[0] = 5.0
        ev.poll()
        self.assertEqual(ev.file_events, 'probes')
        self.assertIsNone(ev.file_events_at)
        self.assertEqual(ev.src_frames['proxy'], [10, 11, 12])
        self.assertEqual(ev.last_open, 5.0)

    def test_binding_b_probes_are_not_activity(self):
        """a client that logs load events (binding (b)): from its first load / write line its CreateFileA lines are
        events still (a step may match them) but neither wait-quiet's activity nor the loading; the load and write
        lines are both. Lines before the first load line were binding (a)'s and stay counted."""
        ev, t, p = self._stamps(
            '  1 @1 CreateFileA("..\\data\\client\\mixfiles\\global.th6", R, disposition 3) = ok\n'
            '  2 @2 CreateFileA(".\\a.ini", R, disposition 3) = ok\n'
            '  3 @2 load: a.ini = ok exe:a.ini 4 0123456789abcdef\n')
        t[0] = 1.0
        ev.poll()
        self.assertEqual((ev.file_events, ev.file_events_at[0]), ('load', 2))
        self.assertEqual(ev.src_frames['proxy'], [1, 2, 2])
        self.assertEqual((ev.last_open, ev.last['proxy']), (1.0, 1.0))
        with open(p, 'a', encoding='utf-8') as f:
            f.write('  4 @7 CreateFileA(".\\b.ini", R, disposition 3) = failed\n'
                    '  5 @8 CreateFileA("..\\data\\client\\output\\b.ini", R, disposition 3) = failed\n')
        t[0] = 2.0
        ev.poll()
        self.assertEqual(ev.src_frames['proxy'], [1, 2, 2])     # probes: no activity, no loading
        self.assertEqual((ev.last_open, ev.last['proxy']), (1.0, 1.0))
        self.assertEqual(ev.lines[-1][2], 'CreateFileA("..\\data\\client\\output\\b.ini", R, disposition 3) = failed')
        self.assertIsNotNone(ev.find('proxy', re.compile(r'b\.ini", R')))    # still matchable
        with open(p, 'a', encoding='utf-8') as f:
            f.write('  6 @8 load: b.ini = missing\n'
                    '  7 @9 write: data:client\\output\\b.ini = ok\n'
                    '  8 @9 CreateFileA("..\\data\\client\\output\\b.ini", W, disposition 2) = ok\n'
                    '  9 @9/t load: x.mp3 = ok data:x.mp3 1 0123456789abcdef\n'
                    ' 10 @10 input: replayed click\n')
        t[0] = 3.0
        ev.poll()
        self.assertEqual(ev.src_frames['proxy'], [1, 2, 2, 8, 9, 10])   # the real-time thread's load: no frame
        self.assertEqual(ev.last_open, 3.0)

    def test_binding_b_quiet_frame(self):
        """the frames wait-quiet sees: a binding (b) log whose load lines sit at the frames of their probes gives
        the quiet frame binding (a)'s probes gave"""
        import framesched
        probes = ('  1 @20 CreateFileA(".\\c.ini", R, disposition 3) = failed\n'
                  '  2 @21 CreateFileA("..\\data\\client\\ini\\c.ini", R, disposition 3) = ok\n')
        a, _, _ = self._stamps(probes)
        b, _, _ = self._stamps('  0 @5 load: z.ini = missing\n' + probes
                               + '  3 @21 load: c.ini = ok data:client\\ini\\c.ini 1 0123456789abcdef\n')
        a.poll()
        b.poll()
        s = framesched.Schedule.__new__(framesched.Schedule)
        s.end, s.anchor = 18, 0
        self.assertEqual(s.quiet_frame(a.src_frames['proxy'], 5), 26)
        self.assertEqual(s.quiet_frame(b.src_frames['proxy'], 5), 26)
        self.assertEqual(b.src_frames['proxy'], [5, 21])

    def test_binding_b_not_from_a_realtime_line(self):
        """a real-time thread's ('@N/t') load line does not switch to binding (b): its frame varies run to run"""
        ev, t, p = self._stamps('  1 @3/t load: x.mp3 = ok data:x.mp3 1 0123456789abcdef\n'
                                '  2 @4 CreateFileA(".\\a.ini", R, disposition 3) = ok\n')
        t[0] = 1.0
        ev.poll()
        self.assertEqual((ev.file_events, ev.file_events_at), ('probes', None))
        self.assertEqual(ev.src_frames['proxy'], [4])          # the probe still activity
        # nor does it stop the derivation (Live follows Events' decision): the probe's lookup is derived
        self.assertEqual(ev.loads.binding, 'derived')
        self.assertIn('load: a.ini = ok exe:a.ini ? ?', [x[2] for x in ev.lines])
        with open(p, 'a', encoding='utf-8') as f:
            f.write('  3 @6 write: exe:x.log = ok\n')
        ev.poll()
        self.assertEqual((ev.file_events, ev.file_events_at[0]), ('load', 6))
        self.assertEqual((ev.loads.binding, ev.loads.logged_at[0]), ('logged', 6))

    def test_binding_b_write_alone_is_loading(self):
        """a write line alone switches to binding (b) and sets the loading (last_open)"""
        ev, t, p = self._stamps('  1 @2 input: replayed click\n')
        t[0] = 1.0
        ev.poll()
        self.assertEqual(ev.last_open, 0.0)
        with open(p, 'a', encoding='utf-8') as f:
            f.write('  2 @5 write: data:client\\output\\b.ini = ok\n')
        t[0] = 4.0
        ev.poll()
        self.assertEqual((ev.file_events, ev.last_open), ('load', 4.0))
        with open(p, 'a', encoding='utf-8') as f:
            f.write('  3 @6 CreateFileA("..\\data\\client\\output\\b.ini", W, disposition 2) = ok\n')
        t[0] = 6.0
        ev.poll()
        self.assertEqual(ev.last_open, 4.0)                     # the probe after it: not the loading

    def test_binding_b_note_once_in_e2e_log(self):
        """e2e.log notes the switch once, when it happens (no wait-quiet needed, scheduled or not)"""
        import io
        ev, t, p = self._stamps('  1 @2 CreateFileA(".\\a.ini", R, disposition 3) = ok\n'
                                '  2 @3 load: a.ini = ok exe:a.ini 4 0123456789abcdef\n'
                                '  3 @4 load: b.ini = missing\n')
        s = e2e.Session.__new__(e2e.Session)
        s.elog = io.StringIO()
        ev.on_file_events = s._note_file_events
        ev.poll()
        with open(p, 'a', encoding='utf-8') as f:
            f.write('  4 @5 write: exe:x.log = ok\n')
        ev.poll()
        notes = [l for l in s.elog.getvalue().splitlines() if 'file events:' in l]
        self.assertEqual(len(notes), 1)
        self.assertIn('from frame 3 (load: a.ini = ok', notes[0])

    def test_no_note_without_load_lines(self):
        ev, t, p = self._stamps('  1 @2 CreateFileA(".\\a.ini", R, disposition 3) = ok\n')
        calls = []
        ev.on_file_events = lambda *a: calls.append(a)
        ev.poll()
        self.assertEqual(calls, [])

    def test_file_event_test_is_loadevents_binding(self):
        for line, want in (('load: a = missing', True), ('load: a = ok exe:a 1 0123456789abcdef', True),
                           ('write: exe:x.log = ok', True), ('load: a', False), ('loaded: a = missing', False),
                           ('CreateFileA(".\\a", R, disposition 3) = ok', False)):
            self.assertEqual(e2e._file_event(line), want, line)
            self.assertEqual(e2e.loadevents.binding([(0, None, line)]) == 'logged', want, line)

    def test_find_from_mark_and_source(self):
        lines = [(0, 'antprox', 'received START_ACK'), (1, 'stubs', 'CRASH: code C0000005'),
                 (2, 'antprox', 'received START_ACK again')]
        pat = re.compile('START_ACK')
        self.assertEqual(e2e.find(lines, 'antprox', pat), 0)
        self.assertEqual(e2e.find(lines, 'antprox', pat, 1), 2)  # only lines since the mark
        self.assertIsNone(e2e.find(lines, 'stubs', pat))
        self.assertEqual(e2e.find(lines, 'any', re.compile('^CRASH:')), 1)
        self.assertIsNone(e2e.find(lines, 'msg', pat))

    def test_bounded_window_streaming_log_and_watches(self):
        d = tempfile.mkdtemp()
        a = os.path.join(d, 'antprox.out')
        p = os.path.join(d, 'd3d8shot.log')
        log = os.path.join(d, 'events.log')
        t = [10.0]
        ev = e2e.Events({'antprox': a, 'proxy': p}, clock=lambda: t[0], log=log, window=3)
        try:
            with open(p, 'w', encoding='utf-8') as f:
                f.write('         1 tagged input read\n')
            ev.poll()
            self.assertTrue(e2e._has_tag_hook(ev))
            w_crash = ev.watch('antprox', re.compile(r'^line 2$'), 0)
            with open(a, 'w', encoding='utf-8') as f:
                for i in range(6):
                    f.write(f'line {i}\n')
            t[0] = 12.5
            ev.poll()
            self.assertEqual(len(ev.lines), 3)
            self.assertEqual(ev.total, 7)
            self.assertEqual(ev.base, 4)
            self.assertEqual([x[2] for x in ev.lines], ['line 3', 'line 4', 'line 5'])
            self.assertTrue(e2e._has_tag_hook(ev))              # kept even after evicted from window
            self.assertIsNotNone(w_crash.hit)                   # watch caught line 2 in the same burst
            self.assertEqual(w_crash.hit[2], 'line 2')
            with open(log, encoding='utf-8') as f:
                logged = f.read().splitlines()                  # streamed before close()
            self.assertEqual(len(logged), 7)
            self.assertIn('tagged input read', logged[0])
            self.assertIn('line 5', logged[-1])
        finally:
            ev.close()

    def test_fold_repeated_asserts_across_timestamps_and_epochs(self):
        d = tempfile.mkdtemp()
        m = os.path.join(d, 'messages.log')
        s = os.path.join(d, 'stubs.log')
        log = os.path.join(d, 'events.log')
        t = [0.0]
        ev = e2e.Events({'msg': m, 'stubs': s}, clock=lambda: t[0], log=log, window=100)
        try:
            with open(m, 'w', encoding='utf-8') as f:
                f.write('01:00:00.000001 ERROR G_ASSERT: ASSERTION FAILED: a  effect_description.cpp(266)\n')
                f.write('01:00:00.000002 ERROR FAIL_IF: ERROR: b  effect_description.cpp(318)\n')
                f.write('01:00:00.000003 ERROR G_ASSERT: ASSERTION FAILED: a  effect_description.cpp(266)\n')
                f.write('01:00:00.000004 ERROR FAIL_IF: ERROR: b  effect_description.cpp(318)\n')
                f.write('01:00:00.000005 INFO  Render: Frame Rate: 60\n')
            t[0] = 1.0
            ev.poll()
            self.assertEqual(len(ev.lines), 3)
            self.assertEqual(ev.last['msg'], 1.0)
            with open(m, 'a', encoding='utf-8') as f:
                f.write('01:00:01.000001 ERROR G_ASSERT: ASSERTION FAILED: a  effect_description.cpp(266)\n')
            t[0] = 2.0
            ev.poll()
            self.assertEqual(len(ev.lines), 3)                  # repeat folded, not appended
            self.assertEqual(ev.last['msg'], 2.0)               # wait-quiet still sees activity
            ev.mark_epoch()                                     # new input step / expect-no allows next firing
            with open(m, 'a', encoding='utf-8') as f:
                f.write('01:00:02.000001 ERROR G_ASSERT: ASSERTION FAILED: a  effect_description.cpp(266)\n')
            t[0] = 3.0
            ev.poll()
            self.assertEqual(len(ev.lines), 4)
            ev.close()
            with open(log, encoding='utf-8') as f:
                text = f.read()
            self.assertIn('[repeated 2x]', text)
            self.assertIn('[repeated 1x]', text)
        finally:
            ev.close()


class SummaryTest(unittest.TestCase):
    def test_gen_lines_in_order_once(self):
        text = ['STUB first call: gen A::B', 'STUB first call: POC X', 'STUB first call: gen C',
                'STUB first call: gen A::B', 'input: NOT REPLAYED (dropped) 0x201 wparam 0x1 lparam 0x0']
        self.assertEqual(e2e.gen_lines(text), ['A::B', 'C'])
        self.assertEqual(len(e2e.human_lines(text)), 1)

    def test_crash_place_ignores_the_data_address(self):
        a = {'crash': ['CRASH: code C0000005 at 00400007 (address 1EF08400) stack: 004EBDA5 004EB915 0048812A 0052A1E7 004BABDF']}
        b = {'crash': ['CRASH: code C0000005 at 00400007 (address 1ED5C600) stack: 004EBDA5 004EB915 0048812A 0052A1E7 006BD100']}
        c = {'crash': ['CRASH: code C0000005 at 00400007 (address 1ED5C600) stack: 004EBDA5 004EB915 0048812A 0052A1E0']}
        self.assertEqual(e2e.crash_place(a), e2e.crash_place(b))
        self.assertNotEqual(e2e.crash_place(a), e2e.crash_place(c))
        self.assertIsNone(e2e.crash_place({'crash': []}))

    def test_verdicts(self):
        base = {'name': 'n', 'gen': [], 'gen_own': [], 'human_dropped': 0, 'failure': None}
        self.assertEqual(e2e.verdict(dict(base, passed=True, expected_fail=None)), 'PASS')
        self.assertEqual(e2e.verdict(dict(base, passed=False, expected_fail=None)), 'FAIL')
        self.assertEqual(e2e.verdict(dict(base, passed=False, expected_fail='stand-in',
                                          failure='stand-in hit: t:3: STUB first call: POC X')), 'XFAIL')
        # any other failure of an expected-fail scenario (a crash, a missed event) is a real FAIL
        self.assertEqual(e2e.verdict(dict(base, passed=False, expected_fail='stand-in', failure='the client exited')),
                         'FAIL')
        self.assertEqual(e2e.verdict(dict(base, passed=True, expected_fail='stand-in')), 'XPASS')
        # only a PASS keeps the client for the next scenario: an XFAIL's stand-in left the world changed
        self.assertTrue(e2e.keeps_session(dict(base, passed=True, expected_fail=None)))
        self.assertFalse(e2e.keeps_session(dict(base, passed=False, expected_fail='stand-in',
                                                failure='stand-in hit: t:3: STUB first call: POC X')))
        self.assertFalse(e2e.keeps_session(dict(base, passed=False, expected_fail=None)))
        line = e2e.summary_line(dict(base, passed=True, expected_fail=None, gen=['A', 'B'], gen_own=['B'],
                                     human_dropped=2))
        self.assertEqual(line, 'PASS  n: gen 2 hit, 1 own (B); 2 untagged (human) input dropped')


class RecordTest(unittest.TestCase):
    def test_record_rows_every_button_message(self):
        rows = []
        for line in ('input: untagged mouse 0x201 at 60, 680', 'input: untagged mouse 0x202 at 120, 610',
                     'input: untagged mouse 0x203 at 60, 680', 'input: untagged mouse 0x205 at 5, 6',
                     'input: untagged key 0x41', 'input: replayed mouse 0x201 at 1, 2'):
            m = e2e._REC_INPUT.search(line)
            if m:
                rows.append(f'key 0x{m.group(2)}' if m.group(2) else
                            e2e._REC_BUTTON[m.group(1)] + f' {m.group(3)},{m.group(4)}')
        self.assertEqual(rows, ['click 60,680', 'up 120,610', 'dblclick 60,680', 'rup 5,6', 'key 0x41'])


class CompareTest(unittest.TestCase):
    def test_sent_packets_replay_and_live(self):
        lines = ['    1.00 e2e     scenario a',
                 '    1.10 antprox [ 4] connection #2: received LOGIN 0x0002, 40 bytes',
                 '    1.20 antprox [ 4] connection #2: received KEEP_ALIVE 0x0010, 4 bytes',
                 '    2.00 e2e     scenario b',
                 '    2.01 antprox 18/11/26 08:21:01.000 [    4] Sending [0x0002] via UDP = received LOGIN',
                 '    2.02 proxy   frame 84560: mark b (no Stub_Log_Mark export)',
                 '    2.10 antprox 18/11/26 08:21:02.358 [    4] Sending [0x0027] via UDP = received INVENTORY_MOVE',
                 '    2.20 antprox 18/11/26 08:21:02.400 [    4] Sending [0x0056] via UDP = received STARBASE_AVATAR_CHANGE',
                 '    2.30 antprox 18/11/26 08:21:02.500 [    4] Sending [0x3008] via UDP = received OP_',
                 '    2.40 antprox 18/11/26 08:21:02.600 [    4] <SERVER TO CLIENT UDP> ----> 001d [0027] = sent MESSAGE_STRING']
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'events.log'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines) + '\n')
            self.assertEqual(e2e.sent_packets(d), {'a': ['LOGIN 40'], 'b': ['INVENTORY_MOVE', 'OP_3008']})

    def test_same_millisecond_on_two_connections_is_name_ordered(self):
        pre = '    5.00 antprox 19/11/26 07:26:51.629 [   10] antreplay: '
        for first, second in (('Master connection #1: received MASTER_JOIN 0x0035, 64 bytes',
                               'Sector connection #3: received VERB_REQUEST 0x005a, 12 bytes'),
                              ('Sector connection #3: received VERB_REQUEST 0x005a, 12 bytes',
                               'Master connection #1: received MASTER_JOIN 0x0035, 64 bytes')):
            lines = ['    1.00 e2e     scenario a',
                     '    1.10 antprox [ 4] antreplay: 07:26:50.000 Sector connection #3: received LOGIN 0x0002, 137 bytes',
                     pre + '07:26:51.629 ' + first, pre + '07:26:51.629 ' + second,
                     '    1.30 antprox [ 4] antreplay: 07:26:51.844 Sector connection #4: received LOGIN 0x0002, 137 bytes',
                     '    1.40 antprox [ 4] antreplay: 07:26:51.844 Sector connection #4: received ZZ 0x0003, 1 bytes',
                     '    1.50 antprox [ 4] antreplay: 07:26:51.844 Sector connection #4: received AA 0x0004, 1 bytes']
            with tempfile.TemporaryDirectory() as d:
                with open(os.path.join(d, 'events.log'), 'w', encoding='utf-8') as f:
                    f.write('\n'.join(lines) + '\n')
                self.assertEqual(e2e.sent_packets(d)['a'], ['LOGIN 137', 'MASTER_JOIN 64', 'VERB_REQUEST 12',
                                                            'LOGIN 137', 'ZZ 1', 'AA 1'])   # one connection: as sent


def write_bmp(path, w, h, pixel, top_down=False):
    """A 24-bit BMP whose pixel(x, y) -> (b, g, r), y counted from the top."""
    import struct
    stride = (w * 3 + 3) & ~3
    rows = []
    for y in range(h):
        row = b''.join(bytes(pixel(x, y)) for x in range(w))
        rows.append(row + b'\0' * (stride - len(row)))
    if not top_down:
        rows.reverse()
    body = b''.join(rows)
    hdr = struct.pack('<2sIHHI', b'BM', 54 + len(body), 0, 0, 54)
    info = struct.pack('<IiiHHIIiiII', 40, w, -h if top_down else h, 1, 24, 0, len(body), 0, 0, 0, 0)
    with open(path, 'wb') as f:
        f.write(hdr + info + body)


def write_run(d, name, verdict_passed, packets, shots, failure=None):
    """A run folder as e2e writes it: events.log, e2e.log, result-NAME.json, shot_*.bmp."""
    import json
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'events.log'), 'w', encoding='utf-8') as f:
        f.write(f'    1.00 e2e     scenario {name}\n')
        for i, p in enumerate(packets):
            f.write(f'    1.{i + 10} antprox [ 4] connection #2: received {p} 0x0002, 40 bytes\n')
    with open(os.path.join(d, 'e2e.log'), 'w', encoding='utf-8') as f:
        f.write(f'07:00:00 scenario {name}\n')
        for i, (shot, pixel) in enumerate(shots):
            f.write(f'07:00:01 step {name}:{i}: shot {shot}\n07:00:01   shot {shot} taken\n')
            write_bmp(os.path.join(d, f'shot_{shot}_{100 + i:05d}.bmp'), 32, 32, pixel)
    with open(os.path.join(d, f'result-{name}.json'), 'w', encoding='utf-8') as f:
        json.dump({'name': name, 'passed': verdict_passed, 'expected_fail': None, 'failure': failure,
                   'out': d}, f)


class ShotCompareTest(unittest.TestCase):
    def test_bmp_bottom_up_and_top_down(self):
        with tempfile.TemporaryDirectory() as d:
            for td in (False, True):
                p = os.path.join(d, f'a{td}.bmp')
                write_bmp(p, 5, 3, lambda x, y: (x, y, 7), top_down=td)
                w, h, n, rows = e2e.read_bmp(p)
                self.assertEqual((w, h, n), (5, 3, 3))
                self.assertEqual(rows[2][3 * 4:3 * 4 + 3], bytes((4, 2, 7)))

    def test_png_as_session_close_writes_it(self):
        import bmp2png
        with tempfile.TemporaryDirectory() as d:
            b = os.path.join(d, 's.bmp')
            write_bmp(b, 6, 4, lambda x, y: (x, y, 9))                   # (b, g, r)
            w, h, rows = bmp2png.read_bmp(b)
            bmp2png.write_png(os.path.join(d, 's.png'), w, h, rows)
            pw = e2e.read_shot(os.path.join(d, 's.png'))
            self.assertEqual(pw, e2e.read_shot(b))                       # both RGB
            self.assertEqual(pw[3][3][5 * 3:5 * 3 + 3], bytes((9, 3, 5)))
            self.assertEqual(e2e.shot_diff(b, os.path.join(d, 's.png'), grid=2, step=1)['differ'], 0)

    def test_shot_diff_cells_and_tolerance(self):
        with tempfile.TemporaryDirectory() as d:
            a, b, c = (os.path.join(d, n) for n in ('a.bmp', 'b.bmp', 'c.bmp'))
            write_bmp(a, 32, 32, lambda x, y: (10, 10, 10))
            write_bmp(b, 32, 32, lambda x, y: (200, 10, 10) if x >= 24 and y < 8 else (12, 10, 10))
            write_bmp(c, 16, 32, lambda x, y: (10, 10, 10))
            self.assertEqual(e2e.shot_diff(a, a, grid=4, step=1)['differ'], 0)
            r = e2e.shot_diff(a, b, grid=4, tol=16, step=1)
            self.assertEqual((r['differ'], r['box']), (1, (24, 0, 32, 8)))   # the +2 elsewhere is under tol
            self.assertIn('size', e2e.shot_diff(a, c, grid=4))

    def test_compare_runs_same_and_diff(self):
        grey = lambda x, y: (50, 50, 50)
        red = lambda x, y: (50, 50, 250) if x < 16 else (50, 50, 50)
        with tempfile.TemporaryDirectory() as d:
            ours, ret = os.path.join(d, 'o'), os.path.join(d, 'r')
            write_run(ours, 'a', True, ['LOGIN', 'TALK'], [('x', grey)])
            write_run(ret, 'a', True, ['LOGIN', 'TALK'], [('x', grey)])
            write_run(ours + '2', 'b', False, ['LOGIN'], [('y', red)], failure='expect-event: not seen')
            write_run(ret + '2', 'b', True, ['LOGIN', 'TALK'], [('y', grey)])
            rows = e2e.compare_runs([ours, ours + '2'], [ret, ret + '2'])
            self.assertEqual([(r[0], r[1]) for r in rows], [('a', 'SAME'), ('b', 'DIFF')])
            self.assertEqual(rows[0][2], '2 packets, shots 1 of 1 alike')
            self.assertIn('ours FAIL (expect-event: not seen), retail PASS', rows[1][2])
            self.assertIn('packets ours 1, retail 2 (first -TALK 40)', rows[1][2])
            self.assertIn('shots y ', rows[1][2])

    def test_mask_rules(self):
        with tempfile.TemporaryDirectory() as d:
            m = os.path.join(d, 'mask.txt')
            with open(m, 'w') as f:
                f.write('# x\n* 1,2-3,4  # planet\nw_entered skip\nw_stopped cells\nw_* mean 8\n')
            mask = e2e.load_shot_mask(m)
            self.assertEqual(e2e.mask_for('w_entered', mask), ([(1, 2, 3, 4)], ('skip',)))
            self.assertEqual(e2e.mask_for('w_stopped', mask), ([(1, 2, 3, 4)], None))
            self.assertEqual(e2e.mask_for('w_cargo', mask), ([(1, 2, 3, 4)], ('mean', 8.0)))
            self.assertEqual(e2e.mask_for('hot_keys', mask), ([(1, 2, 3, 4)], None))
            with open(m, 'w') as f:
                f.write('w_* bright\n')
            self.assertRaises(ValueError, e2e.load_shot_mask, m)
            self.assertEqual(len(e2e.load_shot_mask()), len([1 for l in open(e2e.SHOT_MASK)
                                                             if l.split('#')[0].strip()]))   # the shipped mask parses

    def test_mean_rule_in_compare(self):
        dark = lambda x, y: (40, 40, 40)
        bright = lambda x, y: (52, 52, 52)
        with tempfile.TemporaryDirectory() as d:
            ours, ret = os.path.join(d, 'o'), os.path.join(d, 'r')
            write_run(ours, 'play1', True, [], [('play1_20s', dark), ('play1_stopped', dark), ('w_entered', dark)])
            write_run(ret, 'play1', True, [], [('play1_20s', bright), ('play1_stopped', dark), ('w_entered', bright)])
            rows = e2e.compare_runs([ours], [ret])
            self.assertEqual(rows[0][1], 'DIFF')
            self.assertEqual(rows[0][2], 'shots play1_20s brightness 40 vs 52')

    def test_run_dirs_manifest(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            m = os.path.join(d, 'm.json')
            with open(m, 'w') as f:
                json.dump({'scenarios': [{'name': 'a', 'out': 'X'}, {'name': 'b', 'out': 'X'},
                                         {'name': 'c', 'out': 'Y'}, {'name': 'd', 'out': None}]}, f)
            self.assertEqual(e2e.run_dirs(m), ['X', 'Y'])
            self.assertEqual(e2e.run_dirs('P,Q'), ['P', 'Q'])


class DbSnapshotTest(unittest.TestCase):
    def test_dump_command(self):
        argv = e2e.db_dump_cmd(6, ('avatar_level_info', 'avatar_inventory_items'))
        self.assertEqual(argv[:6], ['docker', 'exec', '-i', 'net7-mysql', 'sh', '-c'])
        self.assertIn('-p"$MYSQL_ROOT_PASSWORD"', argv[6])
        self.assertIn('--no-create-info', argv[6])
        self.assertIn('--where="avatar_id=6"', argv[6])
        self.assertTrue(argv[6].endswith('net7_user avatar_level_info avatar_inventory_items'))
        self.assertNotIn('--add-drop-table', argv[6])

    def test_restore_script_touches_only_the_avatars_rows(self):
        sql = e2e.db_restore_sql(6, "INSERT INTO `avatar_level_info` (`avatar_id`) VALUES (6);\n",
                                 ('avatar_level_info', 'avatar_info'))
        lines = sql.splitlines()
        self.assertEqual(lines[:3], ['SET FOREIGN_KEY_CHECKS=0;', 'SET autocommit=0;', 'START TRANSACTION;'])
        self.assertEqual(lines[3:5], ['DELETE FROM `avatar_level_info` WHERE `avatar_id` = 6;',
                                      'DELETE FROM `avatar_info` WHERE `avatar_id` = 6;'])
        self.assertEqual(lines[-2:], ['COMMIT;', 'SET FOREIGN_KEY_CHECKS=1;'])
        self.assertFalse(re.search(r'\b(DROP|ALTER|TRUNCATE|CREATE)\b', sql))

    def test_default_tables_are_keyed_by_avatar(self):
        self.assertIn('avatar_inventory_items', e2e.DB_TABLES)
        self.assertIn('avatar_level_info', e2e.DB_TABLES)       # the credits
        self.assertNotIn('avatar_data', e2e.DB_TABLES)          # identity, never restored
        self.assertNotIn('accounts', e2e.DB_TABLES)

    def test_option_needs_live(self):
        self.assertEqual(e2e.main(['run', 'sb_buysell', '--db-snapshot']), 2)

    def test_snapshot_arg_and_file(self):
        self.assertEqual(e2e.db_snapshot_arg('7'), 7)
        self.assertEqual(e2e.db_snapshot_arg('schema'), 'schema')
        with self.assertRaises(Exception):
            e2e.db_snapshot_arg('everything')
        self.assertEqual(e2e.db_snapshot_file(7), 'avatar7.sql')
        self.assertEqual(e2e.db_snapshot_file('schema'), 'net7_user.sql')

    def test_schema_snapshot_wraps_the_dump(self):
        d = tempfile.mkdtemp()
        seen = []
        dump = 'DROP TABLE IF EXISTS `avatar_info`;\nCREATE TABLE `avatar_info` (`avatar_id` int);\n'
        with mock.patch.object(e2e, '_db_run', side_effect=lambda argv, stdin=None: seen.append(argv) or dump):
            path = e2e.db_snapshot('schema', d)
        self.assertEqual(os.path.basename(path), 'net7_user.sql')
        self.assertIn('--single-transaction', seen[0][6])
        self.assertTrue(seen[0][6].endswith(' net7_user'))
        sql = open(path, encoding='utf-8').read().splitlines()
        self.assertEqual((sql[0], sql[-1]), ('SET FOREIGN_KEY_CHECKS=0;', 'SET FOREIGN_KEY_CHECKS=1;'))
        with mock.patch.object(e2e, '_db_run', return_value='-- empty\n'):
            with self.assertRaises(RuntimeError):       # a dump without the avatar tables is no snapshot
                e2e.db_snapshot('schema', d)


class UiScenarioTest(unittest.TestCase):
    def test_tutorial_header(self):
        self.assertTrue(P("tutorial: fresh\nalive 1\n")['tutorial_fresh'])
        self.assertFalse(P("alive 1\n")['tutorial_fresh'])
        with self.assertRaises(e2e.ScenarioError):
            P("tutorial: kept\nalive 1\n")

    def test_db_avatars_step_and_audio_source(self):
        sc = P("db-avatars created\nwait-event audio 'start \\S+ 1492_00_303se\\.mp3' within 60\n")
        self.assertEqual(sc['steps'][0]['dump'], 'created')
        self.assertEqual(sc['steps'][1]['source'], 'audio')
        for bad in ("db-avatars\n", "db-avatars a b\n", "db-avatars ../x\n"):
            with self.assertRaises(e2e.ScenarioError, msg=bad):
                P(bad)

    def test_audio_event_line(self):
        self.assertEqual(e2e.audio_event_line('{"ev":"open","h":"m7","file":"1492_00_303se.mp3"}'),
                         'open m7 1492_00_303se.mp3')
        self.assertEqual(e2e.audio_event_line('{"ev":"start","h":"m7","snd":"1492_00_303se.mp3"}'),
                         'start m7 1492_00_303se.mp3')
        self.assertIsNone(e2e.audio_event_line('{"ev":"volume","h":"m7","snd":"x.mp3","v":3}'))
        self.assertIsNone(e2e.audio_event_line('{"ev":"start","h":"s1"}'))
        self.assertIsNone(e2e.audio_event_line('not json'))

    def test_audio_source_reads_only_named_sounds(self):
        d = tempfile.mkdtemp()
        a = os.path.join(d, 'audio.jsonl')
        open(a, 'w').write('{"ev":"volume","h":"m1","snd":"a.mp3","v":1}\n{"ev":"start","h":"m1","snd":"a.mp3"}\n')
        ev = e2e.Events({'audio': a})
        ev.poll()
        self.assertEqual([l[1:] for l in ev.lines], [('audio', 'start m1 a.mp3')])

    def test_ui_scenarios_are_named_only(self):
        self.assertFalse([n for n in e2e.scenario_names() + e2e.scenario_names(True) if n.startswith('ui_')])
        for n in ('ui_charcreate', 'ui_account'):
            if os.path.exists(os.path.join(e2e.SCN, n + '.scn')):
                self.assertTrue(e2e.load(n)['steps'])



class FakeNet7:
    """A loopback UDP responder standing in for Net7.exe's control port: REPLY(cmd) -> the reply text, or None
    (no reply); every command received is kept in .got."""
    def __init__(self, reply):
        import socket
        import threading
        self.reply, self.got = reply, []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.settimeout(0.1)
        self.port = self.sock.getsockname()[1]
        self.stop = False
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while not self.stop:
            try:
                data, addr = self.sock.recvfrom(512)
            except OSError:
                continue
            cmd = data.decode()
            self.got.append(cmd)
            r = self.reply(cmd)
            if r is not None:
                self.sock.sendto(r.encode(), addr)

    def close(self):
        self.stop = True
        self.thread.join(1)
        self.sock.close()


class Net7ControlTest(unittest.TestCase):
    READY = 'READY players=0 saves=idle ssl=1 quiesced=0'

    def setUp(self):
        self.saved = {k: getattr(e2e, k) for k in ('_db_run', 'net7_stop', 'net7_start', '_udp_bound',
                                                   'net7_control_port', 'NET7_SAVE_WAIT')}
        self.calls = []
        e2e._udp_bound = lambda port: False
        e2e.net7_stop = lambda b: self.calls.append('stop')
        e2e.net7_start = lambda b, within=240, port=None: self.calls.append('start') or True

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(e2e, k, v)
        if getattr(self, 'fake', None):
            self.fake.close()

    def serve(self, reply):
        self.fake = FakeNet7(reply)
        e2e.net7_control_port = lambda net7bin=None: self.fake.port
        return self.fake

    def scripts(self, n=3):
        d = tempfile.mkdtemp()
        out = []
        for i in range(n):
            out.append(os.path.join(d, f's{i}.sql'))
            with open(out[-1], 'w', encoding='utf-8') as f:
                f.write(f'-- script {i}\n')
        return out

    def test_status_parse(self):
        st = e2e.net7_status(self.READY)
        self.assertEqual((st['state'], st['saves'], st['quiesced']), ('READY', 'idle', '0'))
        self.assertIsNone(e2e.net7_status(None))

    def test_ready_needs_quiesced_0(self):
        state = {'q': '1'}
        self.serve(lambda c: f'READY players=0 saves=idle ssl=1 quiesced={state["q"]}')
        self.assertFalse(e2e.net7_ready(self.fake.port))
        state['q'] = '0'
        self.assertTrue(e2e.net7_ready(self.fake.port))

    def test_in_place_failure_names_the_script(self):
        f = self.serve(lambda c: {'STATUS': self.READY, 'QUIESCE': 'QUIESCED', 'RESUME': 'RESUMED'}.get(c))
        paths = self.scripts()

        def run(argv, stdin=None):
            if 'script 1' in stdin:
                raise RuntimeError('mysql: exit 1: ERROR 1062')
            self.calls.append(stdin.strip())
            return ''
        e2e._db_run = run
        logs, info = [], {}
        ok = e2e.db_restore(paths, 'x', logs.append, tag='t', info=info)
        self.assertFalse(ok)
        self.assertEqual(self.calls, ['-- script 0'])           # stopped at the failure, nothing after it
        self.assertTrue(any('FAILED at ' + paths[1] in m and '1 of 3' in m for m in logs), logs)
        self.assertIn('RESUME', f.got)                          # logins allowed again
        self.assertEqual((info['restore'], info['failed']), ('in-place', paths[1]))

    def test_in_place_ok_records_info(self):
        self.serve(lambda c: {'STATUS': self.READY, 'QUIESCE': 'QUIESCED', 'RESUME': 'RESUMED'}.get(c))
        e2e._db_run = lambda argv, stdin=None: ''
        info = {}
        self.assertTrue(e2e.db_restore(self.scripts(2), 'x', lambda m: None, info=info))
        self.assertEqual(info['restore'], 'in-place')
        self.assertEqual(info['status'], self.READY)
        self.assertEqual(info['control_port'], self.fake.port)
        self.assertNotIn('stop', self.calls)

    def test_quiesce_failure_resumes_then_waits_for_saves(self):
        state = {'busy': 2}

        def reply(c):
            if c == 'STATUS':
                if self.fake.got.count('QUIESCE') and state['busy']:
                    state['busy'] -= 1
                    return 'READY players=1 saves=busy ssl=1 quiesced=1'
                return 'READY players=1 saves=idle ssl=1 quiesced=0'
            return {'QUIESCE': 'ERROR timeout players=1 saves=busy', 'RESUME': 'RESUMED'}.get(c)
        f = self.serve(reply)
        e2e._db_run = lambda argv, stdin=None: self.calls.append('sql') or ''
        info = {}
        self.assertTrue(e2e.db_restore(self.scripts(1), 'x', lambda m: None, info=info))
        q = f.got.index('QUIESCE')
        self.assertEqual(f.got[q + 1], 'RESUME')
        self.assertGreaterEqual(f.got[q + 2:].count('STATUS'), 3)  # busy, busy, idle before the stop
        self.assertEqual(self.calls, ['stop', 'sql', 'start'])
        self.assertEqual(info['restore'], 'restart')

    def test_busy_saves_wait_is_bounded(self):
        self.serve(lambda c: 'READY players=1 saves=busy ssl=1 quiesced=0')
        t0 = __import__('time').time()
        idle, last = e2e.net7_wait_saves(self.fake.port, within=0.6)
        self.assertFalse(idle)
        self.assertIn('saves=busy', last)
        self.assertLess(__import__('time').time() - t0, 3)

    def test_control_port_from_cfg_and_machine(self):
        e2e.net7_control_port = self.saved['net7_control_port']
        d = tempfile.mkdtemp()
        old = os.environ.pop('ENB_NET7_CONTROL_PORT', None)
        try:
            self.assertEqual(e2e.net7_control_port(d), 3810)          # no cfg
            with open(os.path.join(d, 'Net7Config.cfg'), 'w') as fo:
                fo.write('domain=localhost\r\ncontrol_port=3911\r\nmysql_user=net7\r\n')
            self.assertEqual(e2e.net7_control_port(d), 3911)
            os.environ['ENB_NET7_CONTROL_PORT'] = '4000'
            self.assertEqual(e2e.net7_control_port(d), 4000)
        finally:
            os.environ.pop('ENB_NET7_CONTROL_PORT', None)
            if old is not None:
                os.environ['ENB_NET7_CONTROL_PORT'] = old

    def test_port_0_means_off(self):
        self.assertIsNone(e2e.net7_control('STATUS', port=0))


class CameraTrackTest(unittest.TestCase):
    """--camera-track: each new frame of the proxy's camera channel once, every view of it."""

    @unittest.skipUnless(sys.platform == 'win32', 'GetTickCount')
    def test_track_appends_new_frames_with_all_views(self):
        import time
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'camera-track.txt')
            cam = e2e.camchan.CameraChannel()
            m = ' '.join(['1.00000', '0.00000', '0.00000', '0.00000'] * 4)

            def write(frame):
                cam.publish(f'frame {frame} view 0 of 3: {m}\r\nframe {frame} view 1 of 3: {m}\r\n'.encode())
            write(10)
            tr = e2e.CameraTrack(cam, out, time.time())
            time.sleep(0.15)
            write(12)
            time.sleep(0.15)
            tr.stop()
            with open(out) as f:
                lines = [ln.split() for ln in f]
            self.assertEqual([ln[2] for ln in lines], ['10', '12'])
            self.assertTrue(all(ln[3] == '2' and len(ln) == 4 + 32 for ln in lines))
            cam.close()

    @unittest.skipUnless(sys.platform == 'win32', 'named shared memory')
    def test_pilot_reads_the_first_view(self):
        cam = e2e.camchan.CameraChannel()
        pilot = e2e.Pilot.__new__(e2e.Pilot)
        pilot.camera = cam
        self.assertIsNone(pilot.pose(tries=1))
        v = ['1.00000', '0.00000', '0.00000', '0.00000', '0.00000', '1.00000', '0.00000', '0.00000',
             '0.00000', '0.00000', '1.00000', '0.00000', '0.00000', '0.00000', '0.00000', '1.00000']
        cam.publish(f'frame 8 view 0 of 1: {" ".join(v)}\r\n'.encode())
        self.assertEqual(pilot.pose(tries=1)['frame'], 8)
        cam.close()


class EventsTruncationTest(unittest.TestCase):
    def test_a_truncated_log_is_read_from_its_start(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'stubs.log')
            ev = e2e.Events({'stubs': path})
            try:
                with open(path, 'wb') as f:
                    f.write(b'first life, a long line\nhalf')
                ev.poll()
                with open(path, 'wb') as f:
                    f.write(b'second\n')
                ev.poll()
                self.assertEqual([x[2] for x in ev.lines], ['first life, a long line', 'second'])
            finally:
                ev.close()


class GateRowsTest(unittest.TestCase):
    def test_rows_as_they_are_appended(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'detnet_gate.txt')
            gate = e2e.GateRows(path)
            self.assertIsNone(gate.read())
            with open(path, 'w') as f:
                f.write('# frames t sent answer\n10 100 1 x\n11 1')
                f.flush()
                self.assertEqual(gate.read(), [(10, 100)])
                f.write('17 2 y\n')
                f.flush()
                self.assertEqual(gate.read(), [(10, 100), (11, 117)])
            gate.close()


class WaitExitTest(unittest.TestCase):
    """The step `wait-exit [code N] [within S]` (a scenario that ends with the client's quit; AUTH-02's drop probes at the
    login do not: retail's client stays up, #119): parsed, and its loop
    (e2e.wait_exit) on a fake clock, client, server and watches. No existing step's behaviour is touched."""

    def parse(self, text):
        return P(text)['steps']

    def test_parse(self):
        steps = self.parse('expect-no antprox x\nwait-exit\n')
        self.assertEqual((steps[-1]['op'], steps[-1]['within'], steps[-1]['code']), ('wait-exit', 30.0, None))
        self.assertEqual(self.parse('wait-exit within 12.5')[-1]['within'], 12.5)
        st = self.parse('wait-exit code 0xC0000005 within 7')[-1]
        self.assertEqual((st['code'], st['within']), (0xC0000005, 7.0))
        self.assertEqual(self.parse('wait-exit code 0')[-1]['code'], 0)

    def test_parse_refusals(self):
        for bad in ('wait-exit 5', 'wait-exit within', 'wait-exit within x', 'wait-exit within 0', 'wait-exit within -3',
                    'wait-exit code', 'wait-exit code x', 'wait-exit code -1', 'wait-exit code 0x100000000',
                    'wait-exit code 1 2'):
            with self.assertRaises(e2e.ScenarioError, msg=bad):
                self.parse(bad)
        with self.assertRaises(e2e.ScenarioError) as cm:
            self.parse('wait-exit within 5\nalive 1')
        self.assertIn('must be the last step', str(cm.exception))

    def test_other_steps_still_parse(self):
        self.assertEqual([s['op'] for s in self.parse('alive 3\nwait-event antprox x within 5')], ['alive', 'wait-event'])

    class Fake:
        """A clock the loop's sleeps advance; the client exits at `exit_at` with `code`; the server ends at
        `server_ends_at` with `server_exit`; `lines` are (time, text) the watch sees."""

        def __init__(self, exit_at=None, code=0, server_ends_at=None, server_exit=0, lines=()):
            self.t = 0.0
            self.exit_at, self.code, self.server_ends_at, self.server_exit = exit_at, code, server_ends_at, server_exit
            self.lines = list(lines)
            self.hit = None
            self.polls = self.releases = 0

        def clock(self):
            return self.t

        def sleep(self, s):
            self.t += s

        def poll(self):
            self.polls += 1
            for at, text in self.lines:
                if at <= self.t and self.hit is None:
                    self.hit = text

        def check(self):
            return (f'3: expect-no antprox matched: {self.hit}' if self.hit else None), None

        def client(self):
            return self.exit_at is None or self.t < self.exit_at

        def client_code(self):
            return self.code

        def server_code(self):
            return None if self.server_ends_at is None or self.t < self.server_ends_at else self.server_exit

        def release(self):
            self.releases += 1

    def run_loop(self, f, within=10, deadline=1000, **kw):
        return e2e.wait_exit(within, deadline, f.poll, f.check, f.client, f.client_code, f.server_code, lambda: 'REPORT',
                             clock=f.clock, sleep=f.sleep, release=f.release, **kw)

    def test_the_client_exits_in_time(self):
        f = self.Fake(exit_at=2.0)
        self.assertIsNone(self.run_loop(f))
        self.assertGreater(f.polls, 2)
        self.assertGreater(f.releases, 0)

    def test_already_gone_passes(self):
        self.assertIsNone(self.run_loop(self.Fake(exit_at=0.0)))

    def test_still_running_at_the_limit_fails(self):
        f = self.Fake()
        out = self.run_loop(f, within=3)
        self.assertEqual(out, 'wait-exit: the client still runs 3 s after the step began')
        self.assertTrue(3 <= f.t < 3.2)

    def test_an_expect_no_line_before_the_exit_fails(self):
        f = self.Fake(exit_at=5.0, lines=[(1.0, 'global#2 -> GLOBAL_AVATAR_LIST')])
        out = self.run_loop(f)
        self.assertIn('matched: global#2 -> GLOBAL_AVATAR_LIST', out)
        self.assertLess(f.t, 1.2)          # at once: the client is not waited for

    def test_a_line_written_as_the_client_exits_fails_too(self):
        f = self.Fake(exit_at=2.0)
        seen = []

        def check():            # nothing before the exit is seen; the poll after it brings the line
            seen.append(f.client())
            return (None, None) if f.client() else ('3: expect-no antprox matched: global#2 appeared', None)
        out = e2e.wait_exit(10, 1000, f.poll, check, f.client, f.client_code, f.server_code, lambda: 'REPORT',
                            clock=f.clock, sleep=f.sleep)
        self.assertIn('global#2 appeared', out)

    def test_an_ntstatus_exit_code_is_a_crash_not_a_quit(self):
        for code in (0xC0000005, 0xC000013A, 0xFFFFFFFF, -1073741819):     # (Popen gives a signed code on some paths)
            out = self.run_loop(self.Fake(exit_at=1.0, code=code))
            self.assertIn('NTSTATUS error', out, hex(code & 0xFFFFFFFF))
            self.assertIn('expect-crash', out)
        for code in (0, 1, 78, 0xBFFFFFFF, 259):
            self.assertIsNone(self.run_loop(self.Fake(exit_at=1.0, code=code)), code)

    def test_expect_crash_lets_an_ntstatus_exit_pass(self):
        self.assertIsNone(self.run_loop(self.Fake(exit_at=1.0, code=0xC0000005), crash_ok=True))

    def test_an_unknown_exit_code_is_not_judged(self):
        self.assertIsNone(self.run_loop(self.Fake(exit_at=1.0, code=None)))

    def test_code_n_requires_exactly_n(self):
        self.assertIsNone(self.run_loop(self.Fake(exit_at=1.0, code=78), expect_code=78))
        self.assertIsNone(self.run_loop(self.Fake(exit_at=1.0, code=0xC0000005), expect_code=0xC0000005))
        self.assertIsNone(self.run_loop(self.Fake(exit_at=1.0, code=-1073741819), expect_code=0xC0000005))
        out = self.run_loop(self.Fake(exit_at=1.0, code=0), expect_code=78)
        self.assertEqual(out, 'wait-exit: the client exited with code 0 (0x00000000), not 78')
        self.assertIn('not 0', self.run_loop(self.Fake(exit_at=1.0, code=1), expect_code=0))
        self.assertIn('not known', self.run_loop(self.Fake(exit_at=1.0, code=None), expect_code=0))
        # N set: the NTSTATUS rule does not apply on top of it, and expect-crash is not needed for N itself
        self.assertIsNone(self.run_loop(self.Fake(exit_at=1.0, code=0xC0000409), expect_code=0xC0000409))

    def test_both_ended_needs_the_server_to_have_quit(self):
        """L1: the client and the server both ended: only the server's own quit (exit code 0) passes."""
        self.assertIsNone(self.run_loop(self.Fake(exit_at=2.0, server_ends_at=2.0, server_exit=0)))
        self.assertIsNone(self.run_loop(self.Fake(exit_at=2.0, server_ends_at=3.0, server_exit=7)))   # (still up at the exit)
        out = self.run_loop(self.Fake(exit_at=2.0, server_ends_at=2.0, server_exit=1))
        self.assertIn('server with exit code 1, not its own quit', out)
        out = self.run_loop(self.Fake(exit_at=2.0, server_ends_at=1.5, server_exit=0xC0000005 - 2 ** 32))
        self.assertEqual(out, 'REPORT')            # the server ended first, the client running: the early-exit report

    def test_the_server_ending_while_the_client_runs_is_the_early_exit_report(self):
        self.assertEqual(self.run_loop(self.Fake(server_ends_at=1.0)), 'REPORT')

    def test_the_scenario_deadline_wins(self):
        self.assertEqual(self.run_loop(self.Fake(), within=100, deadline=4), 'scenario timeout')


class WholeOptionNamesTest(unittest.TestCase):
    """main takes no abbreviated option: detrun.py refuses some by their whole name."""

    def test_abbreviations_are_refused(self):
        for short in ('--fro=antprox', '--fron', '--li', '--testserv=replay', '--bind=native'):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as c:
                e2e.main(['run', 'world_entry', short])
            self.assertEqual(c.exception.code, 2, short)
            self.assertIn('unrecognized arguments: ' + short, err.getvalue())


class DefaultSetTest(unittest.TestCase):
    """The default set of docs/runner.md: `e2e.py list` without the ts_* scenarios, the ones the stored reference
    next-transitional-c70ae740 holds. A scenario added to the list fails this until someone decides it joins the
    set (a record-only probe is named with a leading underscore, which the list leaves out)."""

    REFERENCE = [
        'browser_credits', 'browser_manual', 'browser_petition_billing', 'browser_petition_bug',
        'browser_petition_faq', 'browser_selfhelp', 'cargo', 'chat', 'chat_windows', 'group_looking',
        'group_windows', 'help_windows', 'hot_keys', 'option_control', 'option_pages', 'options',
        'options_combo', 'pda_faction', 'pda_pages', 'petition', 'play1', 'play1_windows', 'play6',
        'quit_menu', 'starmap', 'world_entry',
    ]

    def test_default_set_is_the_reference_set(self):
        listed = [n for n in e2e.scenario_names(False) if not n.startswith('ts_')]
        self.assertEqual(sorted(listed), self.REFERENCE)
        self.assertEqual(len(self.REFERENCE), 26)

    def test_probes_are_out_of_the_list(self):
        names = e2e.scenario_names(False)
        self.assertNotIn('_auth_probe', names)
        self.assertNotIn('_auth_probe_timed', names)
        self.assertTrue(os.path.exists(os.path.join(e2e.SCN, '_auth_probe.scn')))


class NativeBindingE2eTest(unittest.TestCase):
    """TB-3: e2e.py --binding native|shim CLI flag, Session launch behaviour, manifest/result recording,
    _det_idle_nomovie ENB_NO_MOVIE=1, and retail/client-exact refusal."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, 'ClientPOC')
        self.rel = os.path.join(self.root, 'release')
        self.data = os.path.join(self.root, 'Data')
        os.makedirs(os.path.join(self.data, 'client', 'ini'), exist_ok=True)
        os.makedirs(os.path.join(self.data, 'client', 'output'), exist_ok=True)
        os.makedirs(self.rel, exist_ok=True)
        with open(os.path.join(self.rel, 'Mss32.dll'), 'wb') as f:
            f.write(b'REAL_MSS')
        self.portable = os.path.join(self.tmp.name, 'EnB-Next', 'build', 'portable', 'Release', 'enb_client.exe')
        os.makedirs(os.path.dirname(self.portable), exist_ok=True)
        with open(self.portable, 'wb') as f:
            f.write(b'MZ_PORTABLE')
        self.trans = os.path.join(self.tmp.name, 'EnB-Next', 'build', 'transitional', 'enb_transitional_client.exe')
        os.makedirs(os.path.dirname(self.trans), exist_ok=True)
        with open(self.trans, 'wb') as f:
            f.write(b'MZ_TRANS')
        self.exact = os.path.join(self.tmp.name, 'EnB', 'build', 'programs', 'client-exact', 'client-exact.exe')
        os.makedirs(os.path.dirname(self.exact), exist_ok=True)
        with open(self.exact, 'wb') as f:
            f.write(b'MZ_EXACT')
        self.proxy = os.path.join(self.tmp.name, 'build', 'd3d8shot', 'd3d8.dll')
        os.makedirs(os.path.dirname(self.proxy), exist_ok=True)
        with open(self.proxy, 'wb') as f:
            f.write(b'PROXY_D3D8')

    def _run_session_capture(self, exe, binding='native', scenarios=None, det=True, audio=False,
                             testserver='replay', messages=False, drive=None):
        import types
        import clientrun
        import framesched
        captured = {}

        class FakeProc:
            pid = 9999
            client = None
            front = None
            def poll(self):
                return None

        order = []

        def fake_ts_start(inst, out, env, client_args, scenario, stderr=None, front=None):
            order.append('client')
            captured['inst'] = inst
            captured['out'] = out
            captured['env'] = dict(env)
            captured['client_args'] = list(client_args)
            captured['scenario'] = scenario
            return FakeProc(), 0, 0.0

        fake_ts_mod = types.ModuleType('testserver_run')
        fake_ts_mod.start = fake_ts_start

        class FakeSpec:
            class loader:
                @staticmethod
                def exec_module(mod):
                    mod.start = fake_ts_start

        out_root = os.path.join(self.tmp.name, 'e2e_out')
        os.makedirs(out_root, exist_ok=True)
        args = types.SimpleNamespace(
            instance='tb3unit', exe=exe, retail=False, tag=None, read_only=False,
            no_restore=False, det=det, audio=audio, record=False, messages=messages,
            testserver=testserver, live=None, front=None, panels=False, panel_redirect=None,
            camera_track=False, binding=binding,
        )
        scs = scenarios or [{'name': '_det_idle', 'messages': True, 'timeout': 60, 'frames': [30, 60]}]
        clean_env = {k: v for k, v in os.environ.items()
                     if not k.startswith(('D3D8SHOT_', 'ENB_', 'DETNET_', 'MSS32LOG_')) and k != 'TZ'}

        orig_sched = framesched.Schedule
        sched_calls = []
        def spy_sched(*a, **kw):
            sched_calls.append((a, kw))
            return orig_sched(*a, **kw)

        with mock.patch.dict(os.environ, clean_env, clear=True), \
             mock.patch.object(e2e, 'OUT', out_root), \
             mock.patch.object(clientrun, 'CLIENT_DATA_ROOT', self.root), \
             mock.patch.object(clientrun, 'RELEASE', self.rel), \
             mock.patch.object(clientrun, 'PROXY', self.proxy), \
             mock.patch.object(clientrun.Inst, '_own_mutex', lambda self: None), \
             mock.patch.object(clientrun.Inst, 'use_proxy', autospec=True,
                               side_effect=clientrun.Inst.use_proxy) as spy_proxy, \
             mock.patch.object(clientrun.Inst, 'use_native', autospec=True,
                               side_effect=clientrun.Inst.use_native) as spy_native, \
             mock.patch.object(clientrun.Inst, 'use_audio_log') as spy_audio, \
             mock.patch.object(clientrun.detswitches, 'apply', return_value='det: stub') as spy_det, \
             mock.patch('rampguard.ensure', side_effect=lambda say: order.append('guard')), \
             mock.patch.object(e2e.framesched, 'Schedule', side_effect=spy_sched), \
             mock.patch('importlib.util.spec_from_file_location', return_value=FakeSpec()), \
             mock.patch('importlib.util.module_from_spec', return_value=fake_ts_mod):
            sess = e2e.Session(args, scs)
            self.assertEqual(['guard', 'client'], order)    # and never a real guard from a unit test
            try:
                captured['binding'] = sess.binding
                captured['proxy'] = sess.proxy
                captured['audio_proxy'] = sess.audio_proxy
                captured['sched'] = sess.sched
                captured['sched_calls'] = sched_calls
                captured['spy_proxy'] = spy_proxy
                captured['spy_native'] = spy_native
                captured['spy_audio'] = spy_audio
                captured['spy_det'] = spy_det
                captured['d3d8_exists'] = os.path.exists(os.path.join(sess.inst.dir, 'd3d8.dll'))
                if drive:
                    captured['driven'] = drive(sess)
            finally:
                sess.elog.close()
                sess.ev.close()
                sess.gate.close()
                sess.camera.close()
                if sess.sched:
                    sess.sched.close()
                if sess.counter:
                    sess.counter.close()
                if sess.presents:
                    sess.presents.stop(sess.out)
                if sess.live_queue:
                    sess.live_queue.close()
                if sess.proxy and os.path.exists(sess.proxy):
                    os.remove(sess.proxy)
                inst_dir = os.path.join(self.root, 'inst', 'tb3unit')
                if os.path.exists(inst_dir):
                    clientrun.remove_instance(inst_dir)
        return captured

    def test_no_input_before_the_clients_thread_has_the_us_layout(self):
        """Another layout at the start (C-HST-3): a client that takes the US one late gets its keys after that, one that
        never does gets none and the scenario fails"""
        import clientrun
        scs = [e2e.parse("timeout: 60\ntext '/a'\n", 'probe')]

        for takes_after, want in ((4, None), (None, 'did not take the US layout')):
            looks, asked, sent = [], [], []

            class Layout(clientrun.ClientLayout):
                def __init__(self, hwnd, user32=None):
                    self.hwnd = hwnd

                def ready(self):
                    looks.append(1)
                    return not self.hwnd or takes_after is not None and len(looks) > takes_after and bool(asked)

                def state(self):
                    return 'a stand-in'

                def ask(self):
                    asked.append(self.hwnd)

                def take(self, poll, note, seconds=0.3):
                    return super().take(poll, note, seconds)

            def go(sess):
                sess.a, sess.pid = mock.Mock(**{'poll.return_value': None}), os.getpid()
                return sess.run(scs[0])

            def post(sess):
                return lambda m, w, l: sent.append((m, w & 0xFFFF, len(looks)))

            with mock.patch.object(clientrun, 'ClientLayout', Layout), \
                    mock.patch.object(clientrun, 'find_window', return_value=10), \
                    mock.patch.object(e2e, '_has_tag_hook', return_value=True), \
                    mock.patch.object(e2e.Session, 'alive', return_value=True), \
                    mock.patch.object(e2e.Session, '_send', post):
                done = self._run_session_capture(self.portable, binding='shim', det=False, scenarios=scs, drive=go)['driven']
            self.assertEqual(asked, [10, 10])           # when the window is found, and before the input
            if want:
                self.assertEqual(sent, [])
                self.assertIn(want, str(done))
            else:
                self.assertEqual([w for m, w, _ in sent if m == 0x100], [0xBF, 0x41])
                self.assertGreater(min(n for _, _, n in sent), takes_after)

    def test_a_text_no_us_key_types_is_refused_when_parsed(self):
        with self.assertRaisesRegex(e2e.ScenarioError, 'US layout'):
            e2e.parse("timeout: 60\ntext '\u00e9'\n", 'probe')

    def test_alive_presenting_in_a_session(self):
        """'alive S presenting' as a session runs it: a frame map without the schedule, both bindings (native: with its
        real-clock input queue, contract C-INP-1, and no frame ever held; shim: the map alone, no queue); the frames the client publishes keep it going, none fails it, and a client that is gone fails with its code."""
        import struct
        import threading
        scs = [e2e.parse('timeout: 60\nexpect-no CRASH\nalive 0.3 presenting\n', 'probe')]

        def drive(mode):
            def go(sess):
                stop = threading.Event()
                self.assertNotEqual(bool(sess.live_queue), bool(sess.counter))
                shared = (sess.live_queue.sched if sess.live_queue else sess.counter).map

                def client():
                    n = 0
                    while not stop.wait(0.02):
                        n += 1
                        shared[:4] = struct.pack('<i', n)
                sess.a = mock.Mock(**{'poll.return_value': None})
                sess.pid = os.getpid()
                sess.client_proc = mock.Mock(**{'poll.return_value': 7 if mode == 'exits' else None})
                thread = threading.Thread(target=client)
                if mode == 'presents':
                    thread.start()
                alive = lambda s: mode != 'exits'
                try:
                    with mock.patch.object(e2e, 'PRESENT_STALL', 0.5), mock.patch.object(e2e.Session, 'alive', alive), \
                            mock.patch.object(e2e.Session, 'exit_report', return_value='the client exited'):
                        done = sess.run(scs[0])
                        self.assertEqual(bytes(4), shared[4:8])         # the hold's limit: none
                        return done
                finally:
                    stop.set()
                    if thread.is_alive():
                        thread.join()
            return go

        for binding, exe in (('native', self.portable), ('shim', self.portable)):
            for mode, want in (('presents', None), ('frozen', 'client stopped presenting at frame 0'),
                               ('exits', 'exit code 7 (0x00000007)')):
                c = self._run_session_capture(exe, binding=binding, det=False, testserver='replay', scenarios=scs,
                                              drive=drive(mode))
                self.assertIsNone(c['sched'])
                self.assertTrue(c['env']['D3D8SHOT_FRAMEMAP'], (binding, mode))
                self.assertEqual('D3D8SHOT_QUEUE' in c['env'], binding == 'native', (binding, mode))
                self.assertEqual(c['env']['D3D8SHOT_FRAMEMAP'].endswith('framemap.bin'), binding == 'native')
                failure = c['driven']['failure']
                if want is None:
                    self.assertIsNone(failure, (binding, mode))
                else:
                    self.assertIn(want, failure or '', (binding, mode))

    def test_native_session_launch_env_args_and_framemap(self):
        c = self._run_session_capture(self.portable, binding='native', det=True, audio=True, testserver='replay')
        self.assertEqual(c['binding'], 'native')
        self.assertIsNone(c['proxy'])
        self.assertFalse(c['audio_proxy'])
        self.assertFalse(c['d3d8_exists'])
        c['spy_native'].assert_called_once()
        c['spy_proxy'].assert_not_called()
        c['spy_audio'].assert_not_called()
        c['spy_det'].assert_not_called()
        # -HARNESS alongside -ENABLE_MESSAGES
        self.assertIn('-HARNESS', c['client_args'])
        self.assertIn('-ENABLE_MESSAGES', c['client_args'])
        # file_backed=True Schedule -> <out>/framemap.bin
        self.assertEqual(len(c['sched_calls']), 1)
        self.assertTrue(c['sched_calls'][0][1].get('file_backed'))
        env = c['env']
        self.assertEqual(env['D3D8SHOT_FRAMEMAP'], os.path.abspath(os.path.join(c['out'], 'framemap.bin')))
        self.assertEqual(env['TZ'], 'UTC0')
        self.assertEqual(env['ENB_DATA_ROOT'], os.path.abspath(os.path.join(c['inst'].base, 'Data')))
        self.assertEqual(env['ENB_USER_ROOT'], os.path.abspath(os.path.join(c['out'], 'user')))
        self.assertEqual(env['ENB_TEMP_ROOT'], os.path.abspath(os.path.join(c['out'], 'temp')))
        self.assertEqual(env['ENB_CREATOR_DIR'], os.path.abspath(os.path.join(c['out'], 'creator')))
        self.assertEqual(env['ENB_BACKBUFFER'], '1280x1024')
        self.assertEqual(env['ENB_NET_PROFILE'], 'test')
        self.assertIn('D3D8SHOT_MSGPORT', env)
        self.assertEqual(env['D3D8SHOT_MSGWAIT'], '30000')
        # Standard v1 harness keys kept
        for key in ('D3D8SHOT_CLOCK', 'D3D8SHOT_DIR', 'D3D8SHOT_STAMPS', 'D3D8SHOT_QUEUE', 'D3D8SHOT_FRAMEMAP',
                    'D3D8SHOT_TRIGGER', 'D3D8SHOT_FRAMES', 'D3D8SHOT_MAX', 'D3D8SHOT_STABLE',
                    'D3D8SHOT_INPUT', 'D3D8SHOT_INPUT_TAG', 'D3D8SHOT_DESKTOP', 'D3D8SHOT_TITLE_TAG'):
            self.assertIn(key, env, key)
        self.assertNotIn('ENB_NO_MOVIE', env)

    def test_native_nomovie_scenario_sets_enb_no_movie(self):
        scs = [{'name': '_det_idle_nomovie', 'messages': True, 'timeout': 120, 'frames': [30, 60]}]
        c = self._run_session_capture(self.portable, binding='native', scenarios=scs)
        self.assertEqual(c['env'].get('ENB_NO_MOVIE'), '1')
        # Under shim, ENB_NO_MOVIE is NOT set
        c_shim = self._run_session_capture(self.trans, binding='shim', scenarios=scs)
        self.assertNotIn('ENB_NO_MOVIE', c_shim['env'])

    def test_shim_session_unchanged(self):
        c = self._run_session_capture(self.trans, binding='shim', det=True, audio=False, testserver='replay')
        self.assertEqual(c['binding'], 'shim')
        self.assertIsNotNone(c['proxy'])
        self.assertTrue(c['d3d8_exists'])
        c['spy_proxy'].assert_called_once()
        c['spy_native'].assert_not_called()
        c['spy_det'].assert_called_once()
        self.assertNotIn('-HARNESS', c['client_args'])
        self.assertIn('-ENABLE_MESSAGES', c['client_args'])
        self.assertFalse(c['sched_calls'][0][1].get('file_backed'))

    def test_main_refuses_native_for_retail_and_client_exact_and_records_manifest_binding(self):
        import contextlib
        import io
        import json

        for argv in (
            ['--retail', '--instance', 'r1', '--binding', 'native', 'run', '_det_idle'],
            ['--exe', self.exact, '--instance', 'e1', '--binding', 'native', 'run', '_det_idle'],
            ['--binding', 'native', 'list'],
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = e2e.main(argv)
            self.assertEqual(rc, 2, (argv, buf.getvalue()))
            self.assertIn('--binding native', buf.getvalue())

        # Manifest records 'binding' for both native and shim
        for binding in ('native', 'shim'):
            man = os.path.join(self.tmp.name, f'man-{binding}.json')
            fake_res = [{'name': '_det_idle', 'passed': True, 'failure': None, 'expected_fail': None,
                         'gen': [], 'gen_own': [], 'hand_own': [], 'human_dropped': 0, 'crash': [],
                         'out': self.tmp.name, 'seconds': 1.0, 'window_tag': 'next-portable',
                         'net_profile': 'test', 'binding': binding}]
            buf = io.StringIO()
            with mock.patch.object(e2e, 'run_all', return_value=fake_res), \
                 contextlib.redirect_stdout(buf):
                rc = e2e.main(['--exe', self.portable, '--binding', binding, '--keep',
                               '--out', self.tmp.name, '--manifest', man, 'run', '_det_idle'])
            self.assertEqual(rc, 0, buf.getvalue())
            with open(man, encoding='utf-8') as f:
                data = json.load(f)
            self.assertEqual(data['binding'], binding)
            self.assertEqual(data['scenarios'][0]['binding'], binding)


if __name__ == '__main__':
    unittest.main()
