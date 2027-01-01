"""tools/testserver/line.py: the judge of a run on a bad line notices a lost, repeated or misplaced message."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'testserver'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'harness'))
import line  # noqa: E402

SCENE_TYPED = line.scene_typed      # the tests' runs type less than a scene
LINES = ['Welcome.'] + [f'line 1.{i}' for i in range(1, 6)] + [f'line 2.{i}' for i in range(1, 21)]


def sent(text, t):
    data = bytes([len(text) + 1, 0, 5]) + text.encode() + b'\0'
    return f't={t} #1 Sector connection #1: sent MESSAGE_STRING 0x001d, {len(data)} bytes: (x) | {data.hex()}'


def asked(text, player=7):
    data = bytes([player, 0, 0, 0]) + text.encode()
    return f't=5 #1 Sector connection #1: received CLIENT_CHAT_REQUEST 0x00a3, {len(data)} bytes on channel 1 | {data.hex()}'


LOG = ('t=10 in dir={0} svc=sector port=data n=1 size=9 copies=1 due=90\n'
       't=11 in dir={0} svc=sector port=data n=2 size=9 copies=2 due=30 due=30\n'
       't=12 lost dir={0} svc=sector port=data n=3 size=9\n'
       't=30 out dir={0} svc=sector port=data n=2 size=9 copy=1\n'
       't=30 out dir={0} svc=sector port=data n=2 size=9 copy=2\n'
       't=90 out dir={0} svc=sector port=data n=1 size=9 copy=1\n')


class LineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        scene = mock.patch.object(line, 'scene_typed', return_value=['1', '2', '3', 'end'])
        scene.start()
        self.addCleanup(scene.stop)
        self.clean = self.run_folder('clean', 'line_clean', log='')

    def run_folder(self, name, conditions='line_1', requests=('join', '/up 1', '/up 2', '/up 3', '/up end'), seen=None, log=None, view='MainViewClass',
                   passed=True, gate=''):
        d = os.path.join(self.tmp.name, name, 'session')
        os.makedirs(os.path.join(d, 'user', 'settings', 'Chat Logs'))

        def put(text, *path):
            with open(os.path.join(d, *path), 'w', encoding='latin-1', newline='\n') as f:
                f.write(text)
        head = 'line seed=1 loss={0} double={0} delay=0-{0} reorder={0} reorderby={0} direction=both handshake=1 numbers=500\n'
        put(head.format(0 if conditions == 'line_clean' else 5) + (LOG.format('up') + LOG.format('down') if log is None else log), 'line.log')
        put('\n'.join(['t=1 #1 Sector connection #1: received LOGIN 0x0002, 1 bytes on channel 1 | 00']
                      + [asked(r, player=len(name)) for r in requests]
                      + [sent(s, 1000 + 500 * i) for i, s in enumerate(LINES)] + [gate]) + '\n', 'testserver.log')
        put('Log Started at: x\n\n' + ''.join(f'  (5):12: 0:{i:2}  {s}\n' for i, s in enumerate(['Own line.'] + (LINES if seen is None else seen))),
            'user', 'settings', 'Chat Logs', 'chat.log')
        put(json.dumps({'task': 'client', 'view': view, 'target': None, 'ui': {'windows': ['A']},
                        'ship': {'vel': ['00000000', '80000000', '00000000']}}) + '\n{"cut', 'state.jsonl')
        put(json.dumps({'passed': passed, 'failure': None if passed else 'x'}), 'result-_line_gate.json')
        return d

    def failed(self, **kw):
        bad, _ = line.check(self.clean, self.run_folder('run', **kw))
        return {k: v for k, v in bad.items() if v}

    def test_a_sound_run(self):
        self.assertEqual(self.failed(), {})

    def large(self, name, times, size=130, way='up', port='data', services=('sector',), what=('in',)):
        log = ''.join(f't={t} {what[i % len(what)]} dir={way} svc={services[i % len(services)]} port={port} n={i} size={size} copies=1 due={t}\n'
                      for i, t in enumerate(times, 10))
        return self.run_folder(name, log=LOG.format('up') + LOG.format('down') + log)

    def test_many_large_datagrams_in_ten_seconds_are_a_hint(self):
        n = line.SWOLLEN
        burst, spread = range(20000, 20000 + 100 * (n + 1), 100), range(20000, 20000 + 1000 * 5 * n, 1000)
        hint = line.check_swelling(self.clean, self.large('burst', burst))
        self.assertIn(f'{n + 1} datagrams', hint)
        self.assertIn('from 20000 ms', hint)
        self.assertIsNone(line.check_swelling(self.clean, self.large('fewer', burst[1:])))
        self.assertIsNone(line.check_swelling(self.clean, self.large('spread', spread)))        # 10 in any 10 s
        self.assertIsNone(line.check_swelling(self.clean, self.large('small', burst, 100)))
        self.assertIsNone(line.check_swelling(self.clean, self.large('handshake', burst, port='handshake')))
        self.assertIsNone(line.check_swelling(self.clean, self.large('two', burst, services=('sector', 'master'))))
        self.assertIsNone(line.check_swelling(self.clean, self.large('copies', burst, what=('in', 'out'))))
        self.assertIsNotNone(line.check_swelling(self.clean, self.large('some lost', burst, what=('in', 'lost'))))
        self.assertIsNone(line.check_swelling(self.clean, self.large('down', burst, way='down')))
        usual = self.large('usual', burst[:4])
        self.assertIsNone(line.check_swelling(usual, self.large('four more', range(20000, 20000 + 100 * (n + 4), 100))))
        self.assertIn('the clean run itself', line.check_swelling(self.large('swollen clean', burst), usual))

    def test_a_hint_is_neither_a_pass_nor_a_failure(self):
        burst = self.large('burst', range(20000, 23000, 100))
        out = io.StringIO()
        with mock.patch.object(line, 'check_clean', return_value=[]), contextlib.redirect_stdout(out):
            self.assertEqual(line.main(['check', self.clean, burst]), 3)
            self.assertEqual(out.getvalue().splitlines()[-1], 'HINT')
            quiet = self.run_folder('quiet')
            with mock.patch.object(line, 'same_line', return_value=None), \
                    mock.patch.object(line.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout='same', stderr='')):
                self.assertEqual(line.main(['check', self.clean, burst, quiet]), 3)     # one run's hint is enough
            with mock.patch.object(line, 'check_passed', return_value=['the scene failed']):
                self.assertEqual(line.main(['check', self.clean, burst]), 1)            # a failure goes before a hint
            self.assertEqual(out.getvalue().splitlines()[-1], 'FAIL')

    def test_a_long_numbered_line_counts(self):
        sent_lines = [(1000, 'line 1.1 xxx xxx'), (2000, 'line 1.2 xxx xxx')]
        seen = [s for _, s in sent_lines]
        self.assertEqual(line.check_down(sent_lines, seen, 9000), [])
        self.assertTrue(line.check_down(sent_lines, seen + ['line 1.9 xxx xxx'], 9000))

    def test_the_last_lines_may_be_on_their_way_the_earlier_ones_not(self):
        self.assertEqual(self.failed(seen=LINES[:-3]), {})
        self.assertIn('"line 2.13"', self.failed_again(seen=LINES[:-8])['down'][0])

    def failed_again(self, **kw):
        bad, _ = line.check(self.clean, self.run_folder('again', **kw))
        return {k: v for k, v in bad.items() if v}

    def test_a_line_to_the_client_lost_repeated_or_out_of_order(self):
        for i, (seen, what) in enumerate(((LINES[:3] + LINES[4:], 'came where "line 1.3" was next'),
                                          (LINES[:4] + LINES[3:], '"line 1.3" came again'),
                                          (LINES[:3] + [LINES[4], LINES[3]] + LINES[5:], 'came where'),
                                          (LINES[:5] + ['line 1.9'] + LINES[5:], '"line 1.9" came where'),
                                          ([], 'no numbered line'))):
            with self.subTest(i):
                bad, _ = line.check(self.clean, self.run_folder(f'down{i}', seen=seen))
                self.assertEqual([k for k, v in bad.items() if v], ['down'])
                self.assertIn(what, bad['down'][0])

    def test_a_line_from_the_client_lost_repeated_or_out_of_order(self):
        for i, requests in enumerate((('join', '/up 1', '/up 3', '/up end'), ('join', '/up 1', '/up 2', '/up 2', '/up 3', '/up end'),
                                      ('join', '/up 2', '/up 1', '/up 3', '/up end'), ('/up 1', '/up 2', '/up 3', '/up end'),
                                      ('join', '/up 1', '/up 2', '/up 3'))):
            with self.subTest(i):
                bad, _ = line.check(self.clean, self.run_folder(f'up{i}', requests=requests))
                self.assertEqual([k for k, v in bad.items() if v], ['up'])

    def test_a_line_that_did_nothing_proves_nothing(self):
        self.assertEqual(self.failed(log=LOG.format('up'))['line'],
                         [f'down: no datagram {w}' for w in ('lost', 'doubled', 'overtaken', 'delayed')])

    def test_a_faulty_clean_run_proves_nothing(self):
        bad_line = LOG.format('up') + LOG.format('down')
        gap = ('join', '/up 1', '/up 3', '/up end')
        for i, (kw, run_kw) in enumerate((({'requests': gap}, {'requests': gap}), ({'passed': False}, {}),
                                          ({'seen': LINES[:3] + LINES[4:]}, {}), ({'conditions': 'line_1', 'log': bad_line}, {}),
                                          ({'log': 't=5 fault dir=up times=0\n'}, {}),
                                          ({'requests': ('join', '/up 1', '/up 2', '/up end')}, {'requests': ('join', '/up 1', '/up 2', '/up end')}),
                                          ({'requests': ('join', '/up 1')}, {'requests': ('join', '/up 1')}))):
            with self.subTest(i):
                clean = self.run_folder(f'clean{i}', **{'conditions': 'line_clean', 'log': '', **kw})
                bad, _ = line.check(clean, self.run_folder(f'run{i}', **run_kw))
                self.assertEqual([k for k, v in bad.items() if v], ['clean'])

    def test_a_run_without_a_fault_or_twice_the_same_folder_proves_nothing(self):
        self.assertIn('no fault', self.failed(conditions='line_clean', log='')['line'][0])
        run = self.run_folder('again')
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            line.main(['check', self.clean, run, run])

    def test_two_runs_on_the_command_line(self):
        one, two = self.run_folder('one'), self.run_folder('two')
        other = self.run_folder('other', log=(LOG.format('up') + LOG.format('down')).replace('due=90', 'due=89'))
        for run2, layers, rc in ((two, 0, 0), (two, 1, 1), (other, 0, 1)):
            with self.subTest((run2, layers)), contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch.object(line.subprocess, 'run', return_value=mock.Mock(returncode=layers, stdout='', stderr='')):
                self.assertEqual(line.main(['check', self.clean, one, run2]), rc)

    def test_the_scenes_type_their_lines(self):
        for scene, n in (('_line_login', 4), ('_line_gate', 5), ('_line_flight', 5), ('_line_long', 4)):
            with self.subTest(scene), tempfile.TemporaryDirectory() as d:
                open(os.path.join(d, f'result-{scene}.json'), 'w').close()
                self.assertEqual(SCENE_TYPED(d), [str(i) for i in range(1, n + 1)] + ['end'])

    def test_another_end(self):
        self.assertIn('view', self.failed(view='CharacterViewClass')['end'][0])

    def test_a_failed_scene_and_lost_gate_bytes(self):
        self.assertIn('passed', self.failed(passed=False))
        self.assertIn('passed', self.failed_again(gate='t=5 #1 gate: sync: 5 bytes sent by the client, 4 arrived: the rest counted lost'))

    def test_the_line_twice(self):
        tail = 't=95 in dir=up svc=sector port=data n=4 size=33 copies=1 due=99\n'
        one = self.run_folder('one', log=LOG.format('up'))
        for i, (log, same) in enumerate(((LOG.format('up'), True), (LOG.format('up') + tail, True),     # stopped a little later
                                         (LOG.format('up').replace('t=30 out', 't=31 out'), False),
                                         (LOG.format('up').replace('t=12 lost', 't=12 in'), False),
                                         (LOG.format('up') + tail.replace('t=95', 't=5095'), False))):
            with self.subTest(i):
                self.assertEqual(line.same_line(one, self.run_folder(f'two{i}', log=log)) is None, same)

    def test_a_missing_file_is_no_pass(self):
        d = self.run_folder('run')
        os.remove(os.path.join(d, 'line.log'))
        self.assertEqual(line.main(['check', self.clean, d]), 2)


if __name__ == '__main__':
    unittest.main()
