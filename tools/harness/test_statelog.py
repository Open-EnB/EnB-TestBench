"""statelog.py on synthetic state.jsonl lines: C-STA-1's shape, f and ms in order, C-STA-2's ms against
detclock_frames.txt, the frames asked for; compare's fields, ship parts, rng sources and per-scenario pairing."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import statelog  # noqa: E402

ONE = '3f800000'
# detclock.c's first line of detclock_frames.txt (C-FRM-4: '#' lines are comments)
HEADER = '# frame virtual_ms main_calls main_hash main_sleep_ms spin_advances other_calls barrier_waits load\n'


def obj(f, ms, **over):
    d = {'f': f, 'ms': ms, 'task': 'client', 'view': 'MainViewClass',
         'ship': {'pos': [ONE] * 3, 'rot': ['00000000'] * 9, 'vel': ['00000000'] * 3},
         'target': None, 'ui': {'windows': ['HUD'], 'focus': None, 'cursor': [320, 240]}, 'audio': 0}
    d.update(over)
    return d


def ms_at(frame_point):
    """the virtual ms after frame point N's step: N frames of 1000 units (1/60000 s), floor to ms"""
    return frame_point * 1000 // 60


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def write(self, name, text):
        p = os.path.join(self.dir, name)
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        return p

    def jsonl(self, objs):
        return self.write('state.jsonl', ''.join(json.dumps(o, separators=(',', ':')) + '\n' for o in objs))

    def clock(self, n):
        return self.write('detclock_frames.txt', HEADER + ''.join(
            f'{i} {i * 1000 / 60:.3f} 10 0badf00d 0 0 0 0 0\n' for i in range(1, n + 1)))

    def probs(self, objs, **kw):
        return [p for _, p in statelog.check(statelog.read(self.jsonl(objs)), **kw)]


class Shape(Files):
    def test_good_lines(self):
        objs = [obj(1, 0), obj(2, ms_at(1)), obj(5, ms_at(4), ship=None, target=12345, rng={'RandomClass': 3})]
        steps = statelog.clock_steps(self.clock(10))
        self.assertEqual(self.probs(objs, steps=steps, allowed={1, 2, 5}), [])

    def test_f_and_ms_first(self):
        d = obj(1, 0)
        moved = {'task': d.pop('task')}
        moved.update(d)
        self.assertIn('"f" and "ms" are not first', ' '.join(self.probs([moved])))

    def test_missing_and_extra_keys(self):
        d = obj(1, 0, extra=1)
        del d['ui']
        p = ' '.join(self.probs([d]))
        self.assertIn('missing: ui', p)
        self.assertIn('not in C-STA-1: extra', p)

    def test_duplicate_key(self):
        path = self.write('state.jsonl', '{"f":1,"ms":0,"f":1,"task":"none","view":"","ship":null,"target":null,'
                          '"ui":{"windows":[],"focus":null,"cursor":[0,0]},"audio":0}\n')
        self.assertIn('key given twice: f', ' '.join(p for _, p in statelog.check(statelog.read(path))))

    def test_duplicate_key_inside(self):
        path = self.write('state.jsonl', '{"f":1,"ms":0,"task":"none","view":"",'
                          '"ship":{"pos":["3f800000","3f800000","3f800000"],"pos":["3f800000","3f800000","3f800000"],'
                          '"rot":["00000000","00000000","00000000","00000000","00000000","00000000","00000000",'
                          '"00000000","00000000"],"vel":["00000000","00000000","00000000"]},"target":null,'
                          '"ui":{"windows":[],"focus":null,"focus":"x","cursor":[0,0]},"audio":0,'
                          '"rng":{"RandomClass":1,"RandomClass":2}}\n')
        p = ' '.join(p for _, p in statelog.check(statelog.read(path)))
        for k in ('ship.pos', 'ui.focus', 'rng.RandomClass'):
            self.assertIn(f'key given twice: {k}', p)
    def test_hex_floats(self):
        self.assertTrue(statelog.is_hex_float('3F800000'))
        for bad in ('3f80000', '3f8000000', 1.0, '0x3f8000', 'zzzzzzzz'):
            self.assertFalse(statelog.is_hex_float(bad), bad)
        p = self.probs([obj(1, 0, ship={'pos': [1.0, 2.0, 3.0], 'rot': [ONE] * 9, 'vel': [ONE] * 3})])
        self.assertIn('"ship.pos" is not 3 hex floats', ' '.join(p))
        p = self.probs([obj(1, 0, ship={'pos': [ONE] * 3, 'rot': [ONE] * 8, 'vel': [ONE] * 3})])
        self.assertIn('"ship.rot" is not 9 hex floats', ' '.join(p))

    def test_field_types(self):
        p = ' '.join(self.probs([obj(1, 0, task='game', view=3, target='x', audio=-1,
                                     ui={'windows': [1], 'focus': 2, 'cursor': [1]}, rng={'R': -1})]))
        for want in ('"task"', '"view"', '"target"', '"audio"', '"ui.windows"', '"ui.focus"', '"ui.cursor"', '"rng"'):
            self.assertIn(want, p)

    def test_not_json(self):
        path = self.write('state.jsonl', '{"f":1,\n[1]\n\n')
        errs = [p for _, p in statelog.check(statelog.read(path))]
        self.assertTrue(errs[0].startswith('not JSON'))
        self.assertEqual(errs[1:], ['not a JSON object', 'empty line'])


class Order(Files):
    def test_f_increases(self):
        p = self.probs([obj(3, 33), obj(3, 33), obj(2, 33)])
        self.assertEqual(sum('does not increase' in x for x in p), 2)

    def test_ms_never_back(self):
        self.assertIn('goes back', ' '.join(self.probs([obj(2, 50), obj(3, 40)])))

    def test_frame_1_is_activation(self):
        self.assertIn("frame 1's \"ms\" is 16", ' '.join(self.probs([obj(1, 16)])))


class Clock(Files):
    def test_ms_is_the_previous_frame_points_step(self):
        steps = statelog.clock_steps(self.clock(5))
        self.assertEqual(steps[1], 16)
        self.assertEqual(steps[3], 50)
        self.assertEqual(statelog.expected_ms(1, steps), 0)
        self.assertEqual(statelog.expected_ms(4, steps), 50)
        self.assertEqual(self.probs([obj(4, 50)], steps=steps), [])

    def test_the_clock_at_the_call_is_wrong(self):
        # a sleep of 5 ms in frame 4 moved the clock to 55: the line still carries 50
        steps = statelog.clock_steps(self.clock(5))
        self.assertIn('"ms" 55, not 50', ' '.join(self.probs([obj(4, 55)], steps=steps)))

    def test_no_record(self):
        steps = statelog.clock_steps(self.clock(2))
        self.assertIn('no clock record of frame point 6', ' '.join(self.probs([obj(7, 100)], steps=steps)))

    def test_comments_and_blank_lines(self):
        path = self.write('detclock_frames.txt',
                          HEADER + '\n# another\n1 16.667 1 0 0 0 0 0 0\n\n2 33.333 1 0 0 0 0 0 0\n')
        self.assertEqual(statelog.clock_steps(path), {1: 16, 2: 33})
        bad = self.write('bad_frames.txt', HEADER + '7\n')
        with self.assertRaises(ValueError):
            statelog.clock_steps(bad)

    def test_a_load_present_that_did_not_step(self):
        # frame point 2 was a load present: no step, the clock where frame 2's sleeps left it
        path = self.write('detclock_frames.txt', HEADER + '1 16.667 1 0 0 0 0 0 0\n2 21.667 1 0 5 0 0 0 1\n')
        steps = statelog.clock_steps(path)
        self.assertEqual(self.probs([obj(3, 21)], steps=steps), [])


class Frames(Files):
    def test_range_and_list(self):
        lo, hi = statelog.parse_range('10-12')
        allowed = lambda f: lo <= f <= hi or f in {20}  # noqa: E731
        p = self.probs([obj(10, 150), obj(12, 183), obj(13, 200), obj(20, 316)], allowed=allowed)
        self.assertEqual(p, ['frame 13 was not asked for'])

    def test_parse_range(self):
        self.assertEqual(statelog.parse_range(' 1-1 '), (1, 1))
        for bad in ('0-3', '5-4', '7', 'a-b', ''):
            with self.assertRaises(ValueError):
                statelog.parse_range(bad)


class Cli(Files):
    def test_exit_codes(self):
        good = self.jsonl([obj(1, 0), obj(2, 16)])
        clock = self.clock(3)
        self.assertEqual(statelog.main(['check', good, '--clock', clock, '--range', '1-2']), 0)
        self.assertEqual(statelog.main(['check', good, '--frames', '1']), 1)


class Live(Files):
    """check --live (TB3; harness-only until contract 1.6): the real clock, state_clock.json beside state.jsonl."""
    GOOD = '{"timeGetTime":123456,"wall":"2026-12-19 14:05:09.042"}\n'

    def run_live(self, objs, side=GOOD, *extra):
        state = self.jsonl(objs)
        if side is not None:
            self.write('state_clock.json', side)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = statelog.main(['check', state, '--live', *extra])
        return code, out.getvalue()

    def test_ok_with_real_ms(self):
        code, out = self.run_live([obj(1, 0), obj(2, 17), obj(3, 33), obj(5, 90)])
        self.assertEqual(code, 0, out)
        self.assertIn('OK', out)

    def test_ms_going_back_fails(self):
        code, out = self.run_live([obj(1, 0), obj(2, 17), obj(3, 16)])
        self.assertEqual(code, 1)
        self.assertIn('goes back', out)

    def test_frame_one_not_zero_fails(self):
        code, out = self.run_live([obj(1, 5), obj(2, 17)])
        self.assertEqual(code, 1)
        self.assertIn("frame 1's", out)

    def test_side_file_missing(self):
        code, out = self.run_live([obj(1, 0)], None)
        self.assertEqual(code, 1)
        self.assertIn('state_clock.json', out)
        self.assertIn('not readable', out)

    def test_side_file_malformed(self):
        for text in ('', 'nope', '[1]', '{"timeGetTime":1}', '{"timeGetTime":-1,"wall":"2026-12-19 14:05:09.042"}',
                     '{"timeGetTime":"1","wall":"2026-12-19 14:05:09.042"}',
                     '{"timeGetTime":1,"wall":"2026-12-19 14:05:09"}',
                     '{"timeGetTime":1,"wall":"2026-13-19 14:05:09.042"}',
                     '{"timeGetTime":1,"wall":"2026-12-19 14:05:09.042","x":1}'):
            with self.subTest(text=text):
                code, out = self.run_live([obj(1, 0)], text)
                self.assertEqual(code, 1, out)
                self.assertIn('state_clock.json', out)

    def test_other_checks_still_apply(self):
        code, out = self.run_live([obj(1, 0), obj(2, 17)], self.GOOD, '--range', '1-1')
        self.assertEqual(code, 1)
        self.assertIn('was not asked for', out)

    def test_live_and_clock_exclude_each_other(self):
        good = self.jsonl([obj(1, 0)])
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            statelog.main(['check', good, '--live', '--clock', self.clock(2)])

    def test_live_refuses_a_deterministic_run_folder(self):
        self.clock(3)
        code, out = self.run_live([obj(1, 0), obj(2, 17)])
        self.assertEqual(code, 1)
        self.assertIn('detclock_frames.txt', out)
        self.assertIn('--clock', out)

    def test_side_file_without_a_mode_says_which(self):
        good = self.jsonl([obj(1, 0), obj(2, 17)])
        self.write('state_clock.json', self.GOOD)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(statelog.main(['check', good]), 1)
        self.assertIn('use --live', out.getvalue())

    def test_no_side_file_no_mode_still_passes(self):
        good = self.jsonl([obj(1, 0), obj(2, 17)])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(statelog.main(['check', good]), 0)

    def test_e2e_passes_the_state_log_env_through(self):
        # e2e.py --live starts the client with the caller's environment (env = dict(os.environ)): ENB_STATE_LOG
        # reaches the proxy, whose D3D8SHOT_DIR is the run folder, so both files stay there
        src = open(os.path.join(HERE, 'e2e.py'), encoding='utf-8').read()
        self.assertIn('env = dict(os.environ)', src)
        self.assertNotIn("env.pop('ENB_STATE_LOG'", src)


class Compare(Files):
    def logs(self, a, b):
        return {o['f']: o for o in a}, {o['f']: o for o in b}

    def cmp(self, a, b, **kw):
        fp, probs = statelog.pairs(a, b, **kw)
        return statelog.compare(a, b, fp)[0], probs

    def test_same_and_fields(self):
        a, b = self.logs([obj(1, 0), obj(2, 16)], [obj(1, 0), obj(2, 16)])
        self.assertEqual(self.cmp(a, b), ({}, []))
        b[2] = obj(2, 16, ui={'windows': [], 'focus': 'x', 'cursor': [320, 240]}, audio=1)
        d, _ = self.cmp(a, b)
        self.assertEqual(list(d), ['ui.windows', 'ui.focus', 'audio'])
        self.assertEqual(d['audio']['first'], (2, 2))
        self.assertEqual(d['audio']['samples'], [(2, 2, 0, 1)])

    def test_hex_case_is_no_difference(self):
        a, b = self.logs([obj(1, 0)], [obj(1, 0)])
        b[1]['ship'] = dict(b[1]['ship'], pos=['3F800000'] * 3)
        self.assertEqual(self.cmp(a, b), ({}, []))

    def test_ship_parts_only_where_both_have_one(self):
        a, b = self.logs([obj(1, 0), obj(2, 16)], [obj(1, 0, ship=None), obj(2, 16)])
        b[2]['ship'] = dict(b[2]['ship'], vel=[ONE] * 3)
        d, _ = self.cmp(a, b)
        self.assertEqual(d['ship']['count'], 1)
        self.assertEqual(d['ship.vel']['first'], (2, 2))
        self.assertNotIn('ship.pos', d)

    def test_rng_one_sided_is_not_compared(self):
        a, b = self.logs([obj(1, 0, rng={'RandomClass': 3})], [obj(1, 0)])
        diff, one = statelog.compare(a, b, [(1, 1)])
        self.assertEqual((diff, one), ({}, {'rng.RandomClass': 1}))
        b[1]['rng'] = {'RandomClass': 4}
        self.assertEqual(list(statelog.compare(a, b, [(1, 1)])[0]), ['rng.RandomClass'])

    def test_bounds_and_scenario_pairing(self):
        a, b = self.logs([obj(f, 0) for f in range(1, 11)], [obj(f, 0) for f in range(1, 13)])
        self.assertEqual(statelog.pairs(a, b, 3, 4), ([(3, 3), (4, 4)], []))
        ranges = ([('s1', 0, 4), ('s2', 4, 10)], [('s1', 0, 5), ('s2', 5, 12)])
        fp, probs = statelog.pairs(a, b, ranges=ranges)
        self.assertEqual(fp, [(1, 1), (2, 2), (3, 3), (4, 4), (5, 6), (6, 7), (7, 8), (8, 9), (9, 10), (10, 11)])
        self.assertEqual(len(probs), 2)         # both scenarios one frame longer in B
        _, probs = statelog.pairs(a, b, ranges=([('s1', 0, 4)], [('s2', 0, 4)]))
        self.assertIn('scenarios differ', probs[0])

    def run_cli(self, a, b, *extra):
        pa = self.write('a.jsonl', a)
        pb = self.write('b.jsonl', b)
        return statelog.main(['compare', pa, pb, *extra])

    def lines(self, objs):
        return ''.join(json.dumps(o, separators=(',', ':')) + '\n' for o in objs)

    def test_cli_verdicts(self):
        two = self.lines([obj(1, 0), obj(2, 16)])
        self.assertEqual(self.run_cli(two, two), 0)
        self.assertEqual(self.run_cli(two, self.lines([obj(1, 0), obj(2, 16, audio=3)])), 1)
        self.assertEqual(self.run_cli('', ''), 2)                                   # nothing compared
        self.assertEqual(self.run_cli(two, self.lines([obj(1, 0)])), 2)            # a frame B lacks
        self.assertEqual(self.run_cli(two, self.lines([obj(1, 0)]), '--to', '1'), 0)
        self.assertEqual(self.run_cli(two, two + 'not json\n'), 2)                # a bad line
        self.assertEqual(self.run_cli(two, two + self.lines([obj(2, 16)])), 2)     # a frame twice
        self.assertEqual(self.run_cli(two, self.lines([obj(5, 0)])), 2)            # disjoint

    def e2e(self, name, results, planned=None):
        """An e2e.log: the session note (planned: the scenario names it started; default the results'), then each
        result as (name, frame_start, frame_end)."""
        planned = [r[0] for r in results] if planned is None else planned
        text = f'00:00:00 session of {len(planned)}: {", ".join(planned)}; exe X, instance i, out o\n'
        for n, s, e in results:
            text += f'00:00:01 result: {{"name": "{n}", "frame_start": {s}, "frame_end": {e}}}\n'
        return self.write(name, text)

    def test_cli_e2e_mismatch(self):
        two = self.lines([obj(1, 0), obj(2, 16)])
        ea = self.e2e('ea.log', [('s1', 0, 2)])
        eb = self.e2e('eb.log', [('s2', 0, 2)])
        self.assertEqual(self.run_cli(two, two, '--e2e', ea, ea), 0)
        self.assertEqual(self.run_cli(two, two, '--e2e', ea, eb), 2)
        ec = self.write('ec.log', '')
        self.assertEqual(self.run_cli(two, two, '--e2e', ea, ec), 2)
        self.assertEqual(statelog.scenario_ranges(ea), [('s1', 0, 2)])

    def test_cli_e2e_bound(self):
        """O-STA-4: with --e2e nothing after the last scenario's frame_end is compared or missed (the session's kill:
        A's client drew two more frames than B's, and they differ); --to lowers the bound, never raises it."""
        two = self.lines([obj(1, 0), obj(2, 16)])
        a = self.lines([obj(1, 0), obj(2, 16), obj(3, 33, audio=5), obj(4, 50)])
        e = self.e2e('e.log', [('s1', 0, 2)])
        self.assertEqual(self.run_cli(a, two), 2)                                  # frames A only, unbounded
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.run_cli(a, two, '--e2e', e, e), 0)
        self.assertIn('A: 2 frames after the bound (2) not compared', out.getvalue())
        self.assertEqual(self.run_cli(a, two, '--e2e', e, e, '--to', '4'), 0)
        b = self.lines([obj(1, 0), obj(2, 16, audio=1)])
        self.assertEqual(self.run_cli(a, b, '--e2e', e, e), 1)                     # inside the bound: a DIFF
        self.assertEqual(self.run_cli(a, b, '--e2e', e, e, '--to', '1'), 0)

    def test_cli_e2e_session_cut_short(self):
        """N6: a session that started two scenarios and gave one result is NOT COMPARABLE, not silently bounded."""
        two = self.lines([obj(1, 0), obj(2, 16)])
        full = self.e2e('full.log', [('s1', 0, 2)])
        short = self.e2e('short.log', [('s1', 0, 2)], planned=['s1', 's2'])
        self.assertEqual(self.run_cli(two, two, '--e2e', full, full), 0)
        self.assertEqual(self.run_cli(two, two, '--e2e', short, short), 2)
        self.assertEqual(len(statelog.sessions_complete(short)), 1)
        self.assertEqual(statelog.sessions_complete(full), [])

    def run_dirs(self, diag_a, diag_b, *extra):
        """Two runs in folders of their own, each state.jsonl with its state_diag.txt (None: no file)."""
        two = self.lines([obj(1, 0), obj(2, 16), obj(3, 33)])
        paths = []
        for side, diag in (('ra', diag_a), ('rb', diag_b)):
            os.makedirs(os.path.join(self.dir, side), exist_ok=True)
            paths.append(self.write(os.path.join(side, 'state.jsonl'), two))
            d = os.path.join(self.dir, side, 'state_diag.txt')
            if diag is not None:
                self.write(os.path.join(side, 'state_diag.txt'), diag)
            elif os.path.exists(d):
                os.remove(d)
        return statelog.main(['compare', *paths, *extra])

    def test_state_diag(self):
        """O-STA-5: a faulting read, a late audio item or no audio reporter in state_diag.txt makes the comparison NOT
        COMPARABLE, each up to the bound by its frame."""
        clean = '      1000 frame 1: state hook: off (the program calls D3D8Shot_State itself)\n'
        fault = '      1000 frame 2: state hook: the ship not readable (a fault): null\n'
        close0 = '      9000 state hook: 3 lines, 0 faulting reads, 0 nulls written, 0 objects of no named vtable\n'
        close2 = '      9000 state hook: 3 lines, 2 faulting reads, 2 nulls written, 0 objects of no named vtable\n'
        # the proxy's notes as written (d3d8shot_state.c Sh_Late_Note, Sh_Close_Note): stamped with the frame the
        # note was written in, the item's frame in the text
        late = ('      2000 frame 5: audio: an audio item logged for frame 2 after the frame\'s line (1 so far): its '
                '"audio" is short of the audio log\'s\n')
        late9 = late.replace('for frame 2 ', 'for frame 9 ').replace('frame 5:', 'frame 10:')
        total = ('      9000 frame 40: audio: 1 audio items logged for a frame after its line (the earliest frame 2): '
                 'those lines\' "audio" are short of the audio log\'s\n')
        total9 = total.replace('the earliest frame 2', 'the earliest frame 9')
        self.assertEqual(self.run_dirs(None, None), 0)
        self.assertEqual(self.run_dirs(clean, close0), 0)
        self.assertEqual(self.run_dirs(fault, None), 2)
        self.assertEqual(self.run_dirs(None, close2), 2)
        self.assertEqual(self.run_dirs(late, None), 2)
        self.assertEqual(self.run_dirs(None, total), 2)
        self.assertEqual(self.run_dirs(late9, None, '--to', '3'), 0)              # after the bound: not this compare's
        self.assertEqual(self.run_dirs(None, total9, '--to', '3'), 0)
        self.assertEqual(self.run_dirs(late, None, '--to', '3'), 2)              # the item's frame, not the note's
        # faults bounded too, by the note's frame; the count at detach only when no note says where
        fault9 = '      1000 frame 9: state hook: the ship not readable (a fault): null\n'
        fault2 = fault9.replace('frame 9:', 'frame 2:')
        self.assertEqual(self.run_dirs(fault9, None, '--to', '3'), 0)
        self.assertEqual(self.run_dirs(fault2, None, '--to', '3'), 2)
        self.assertEqual(self.run_dirs(fault9 + close2, None, '--to', '3'), 0)
        # F2: no audio reporter (mss32log not loaded), bounded by its frame too
        noreport = ('      1000 frame 1: D3D8Shot_State: no audio reporter (mss32log not loaded): "audio" is not the '
                    'game\'s count\n')
        self.assertEqual(self.run_dirs(None, noreport), 2)
        self.assertEqual(self.run_dirs(None, noreport.replace('frame 1:', 'frame 9:'), '--to', '3'), 0)

    def test_ranges_differ_with_to(self):
        """M2: scenario ranges that differ, with --to: A bounded at min(its end, --to), B at the last frame paired
        with A's frames up to --to; the frames after each bound counted against that bound."""
        a = self.lines([obj(f, 16 * f) for f in range(1, 9)])
        b = self.lines([obj(f, 16 * max(f - 2, 0)) for f in range(1, 11)])   # B's f + 2 is A's f
        ea = self.e2e('ea.log', [('s1', 0, 6)])
        eb = self.e2e('eb.log', [('s1', 2, 8)])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.run_cli(a, b, '--e2e', ea, eb, '--to', '4')
        text = out.getvalue()
        self.assertIn('A: 4 frames after the bound (4) not compared', text)
        self.assertIn('B: 4 frames after the bound (6) not compared', text)     # A's 1..4 pair with B's 3..6
        self.assertEqual(code, 0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.run_cli(a, b, '--e2e', ea, eb)
        self.assertIn('A: 2 frames after the bound (6) not compared', out.getvalue())
        self.assertIn('B: 2 frames after the bound (8) not compared', out.getvalue())

    def test_sessions_complete_cases(self):
        """N6: reordered results, several sessions, a missing 'session of' note."""
        both = self.e2e('both.log', [('s1', 0, 2), ('s2', 2, 4)])
        self.assertEqual(statelog.sessions_complete(both), [])
        swapped = self.e2e('swapped.log', [('s2', 2, 4), ('s1', 0, 2)], planned=['s1', 's2'])
        self.assertEqual(len(statelog.sessions_complete(swapped)), 1)            # another order
        two = self.write('two.log', self.read_text(self.e2e('x1.log', [('s1', 0, 2)]))
                         + self.read_text(self.e2e('x2.log', [('s2', 0, 3)])))
        self.assertEqual(statelog.sessions_complete(two), [])                    # two sessions, each complete
        cut = self.write('cut.log', self.read_text(self.e2e('y1.log', [('s1', 0, 2)]))
                         + self.read_text(self.e2e('y2.log', [], planned=['s2'])))
        self.assertIn('none for s2', statelog.sessions_complete(cut)[0])
        bare = self.write('bare.log', '00:00:01 result: {"name": "s1", "frame_start": 0, "frame_end": 2}\n')
        self.assertEqual(len(statelog.sessions_complete(bare)), 1)              # results with no session note

    def read_text(self, path):
        with open(path, encoding='utf-8') as f:
            return f.read()

    def test_view_and_task_lists(self):
        """C-STA-1: view one of the fixed names or "none"; task login / client / none."""
        for v in statelog.VIEWS:
            self.assertEqual(statelog.check_object(obj(1, 0, view=v)), [], v)
        for v in ('SpaceView', '?', None, 'mainviewclass'):
            self.assertEqual(len(statelog.check_object(obj(1, 0, view=v))), 1, v)
        for t in ('login', 'client', 'none'):
            self.assertEqual(statelog.check_object(obj(1, 0, task=t)), [], t)
        for t in ('Login', None, ''):
            self.assertEqual(len(statelog.check_object(obj(1, 0, task=t))), 1, t)

    def test_unnamed_class(self):
        """C-STA-1 (N3): a class the writer cannot name is "?"; null in ui.windows is not a name."""
        o = obj(1, 0, ui={'windows': ['MainViewClass', '?'], 'focus': '?', 'cursor': [0, 0]})
        self.assertEqual(statelog.check_object(o), [])
        o = obj(1, 0, ui={'windows': ['MainViewClass', None], 'focus': None, 'cursor': [0, 0]})
        self.assertEqual(len(statelog.check_object(o)), 1)


class Vel(Files):
    """statelog.py vel: C-STA-1's ship.vel recomputed exactly."""

    @staticmethod
    def ship(pos, vel=None):
        return {'pos': pos, 'rot': ['00000000'] * 9, 'vel': vel or ['00000000'] * 3}

    def run_vel(self, *objs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = statelog.main(['vel', self.write('state.jsonl', ''.join(json.dumps(o) + '\n' for o in objs))])
        return code, out.getvalue()

    def test_literal_values(self):
        # 1 / 17, 100 / 17 and -2 / 17 as binary32, worked out apart from statelog
        self.assertEqual(statelog.vel_of([ONE, '42c80000', 'c0000000'], 33, (['00000000'] * 3, 16)),
                         ['3d70f0f1', '40bc3c3c', 'bdf0f0f1'])

    def test_the_difference_is_rounded_before_the_division(self):
        # the unrounded difference over 17 gives 4360bd6d and 4302f35f; numpy's float32 agrees with the rule
        self.assertEqual(statelog.vel_of(['456eb1c0', '450b37d9', ONE], 17, (['bfbc1b64', '3faa248b', ONE], 0)),
                         ['4360bd6c', '4302f35e', '00000000'])

    def test_right_and_wrong(self):
        a, b = obj(1, 0, ship=self.ship(['00000000'] * 3)), [ONE] * 3
        good, off = ['3d70f0f1'] * 3, ['3d70f0f1', '3d70f0f0', '3d70f0f1']
        self.assertEqual(self.run_vel(a, obj(2, 17, ship=self.ship(b, good)))[0], 0)
        code, text = self.run_vel(a, obj(2, 17, ship=self.ship(b, off)))
        self.assertEqual(code, 1)
        self.assertIn('frame 2: ship.vel y 3d70f0f0, C-STA-1 gives 3d70f0f1', text)

    def test_zero_cases(self):
        z, far = ['00000000'] * 3, ['7f800000', ONE, ONE]
        self.assertEqual(statelog.vel_of([ONE] * 3, 5, None), z)                        # no ship on the line before
        self.assertEqual(statelog.vel_of([ONE] * 3, 5, (z, 5)), z)                      # ms did not move
        self.assertEqual(statelog.vel_of([ONE] * 3, 1 << 24, (z, 0)), z)
        self.assertEqual(statelog.vel_of(far, 5, (z, 0)), z)                            # a position not finite
        self.assertEqual(statelog.vel_of(['7f7fffff'] * 3, 1, (['ff7fffff'] * 3, 0)), z)        # the result not finite
        self.assertEqual(statelog.vel_of(['00800000'] * 3, 2, (z, 0)), z)               # subnormal
        self.assertEqual(statelog.vel_of([ONE] * 3, 5, ([ONE] * 3, 0)), z)

    def test_a_line_without_a_ship_starts_afresh(self):
        still = obj(1, 0, ship=self.ship(['00000000'] * 3))
        code, _ = self.run_vel(still, obj(2, 17, ship=None), obj(3, 34, ship=self.ship([ONE] * 3)))
        self.assertEqual(code, 2)                                                       # right, but nothing moved
        code, _ = self.run_vel(still, obj(2, 17, ship=None), obj(3, 34, ship=self.ship([ONE] * 3, ['3d70f0f1'] * 3)))
        self.assertEqual(code, 1)

    def test_a_line_it_cannot_use_is_not_ok(self):
        still = obj(1, 0, ship=self.ship(['00000000'] * 3))
        good = obj(2, 17, ship=self.ship([ONE] * 3, ['3d70f0f1'] * 3))
        self.assertEqual(self.run_vel(still, good)[0], 0)
        after = obj(3, 34, ship=self.ship([ONE] * 3))
        without = {k: v for k, v in after.items() if k != 'ship'}
        for bad in (dict(after, ship=self.ship([ONE] * 3, ['NOTHEX!!', ONE, ONE])), without, dict(after, ship=5),
                    dict(after, ship=self.ship([ONE] * 2)), dict(after, ms=True), dict(after, ms='34'),
                    dict(after, f=None), {k: v for k, v in after.items() if k != 'ms'}):
            code, text = self.run_vel(still, good, bad)
            self.assertEqual(code, 2, bad)
            self.assertIn('1 lines not read', text)

    def test_nothing_checked_is_not_ok(self):
        code, text = self.run_vel(obj(1, 0, ship=None))
        self.assertEqual(code, 2)
        self.assertIn('NOTHING CHECKED', text)


if __name__ == '__main__':
    unittest.main()
