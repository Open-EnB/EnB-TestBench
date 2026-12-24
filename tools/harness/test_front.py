"""Tests of front.py (e2e --front antprox: antprox 1.3.0's /NOCLIENT in front of the test server, RS56) and its wiring:
the Listening-line parser, antprox's command line, the client's detnet environment, tools/testserver/run.py's start
with a front, and e2e's default server (RS55: no /REPLAY any more). No antprox, test server or client runs: Popen is
mocked."""
import argparse
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import front  # noqa: E402

# the line as antprox-rs 1.3.0 (c160b0b) prints it, behind its log prefix
REAL = ('20/12/26 13:31:43.191 Listening (no client): address=127.150.1.2 global=50466 master=49322 sector=49323 '
        'front=none')
READY = {'address': '127.150.1.2', 'auth_port': '3800', 'global_port': '3805', 'master_port': '3801',
         'sector_port': '3500', 'control_port': '3899'}


class ParseTest(unittest.TestCase):
    def test_the_real_line(self):
        self.assertEqual(front.parse_listening('Logging to x\n' + REAL + '\n'),
                         {'address': '127.150.1.2', 'global': 50466, 'master': 49322, 'sector': 49323,
                          'front': None})

    def test_bare_line_none_ports_and_front_url(self):
        got = front.parse_listening('Listening (no client): address=127.0.0.1 global=55634 master=none sector=none '
                                    'front=http://127.0.0.1:8080/\n')
        self.assertEqual(got, {'address': '127.0.0.1', 'global': 55634, 'master': None, 'sector': None,
                               'front': 'http://127.0.0.1:8080/'})

    def test_not_there_yet(self):
        self.assertIsNone(front.parse_listening(''))
        self.assertIsNone(front.parse_listening(None))
        self.assertIsNone(front.parse_listening('Listening for the client\'s Global on 127.0.0.1:1 (WestwoodTcp)\n'
                                                'Listening (no client): address=127.0.0.1 global='))

    def test_the_first_line_counts(self):
        two = REAL + '\n' + REAL.replace('50466', '1')
        self.assertEqual(front.parse_listening(two)['global'], 50466)

    def test_spec(self):
        self.assertIsNone(front.parse_spec('antprox'))
        self.assertEqual(front.parse_spec('antprox:C:\\builds\\a.exe'), 'C:\\builds\\a.exe')
        for bad in ('', None, 'antprox:', 'proxy', 'proxy:x.exe', 'antprox-rs'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                front.parse_spec(bad)


class CommandTest(unittest.TestCase):
    def test_command_line(self):
        self.assertEqual(front.command('A.exe', READY, 'L', ['/NOPATCHES']),
                         ['A.exe', '/PROFILE:original', '/NOCLIENT', '/SERVER:127.150.1.2', '/AUTHPORT:3800',
                          '/AUTHHTTP', '/GPORT:3805', '/MPORT:3801', '/NOLINK', '/LOGDIR:L', '/BIND:127.150.1.2',
                          '/NOPATCHES'])

    def test_no_client_switches(self):
        cmd = front.command('A.exe', READY, 'L')
        for gone in ('/REPLAY', '/CLIENT:', '/RECORDINGS:', '/SETUPCHECK'):
            self.assertFalse([c for c in cmd if c.startswith(gone)], gone)

    def test_env_wiring(self):
        env = {'DETNET_GLOBAL_PORT': '3805', 'KEEP': 'x'}
        front.point_client(env, READY, front.parse_listening(REAL))
        self.assertEqual(env, {'DETNET_SERVER': '127.150.1.2', 'DETNET_AUTH_PORT': '3800',
                               'DETNET_GLOBAL_PORT': '50466', 'DETNET_MASTER_PORT': '49322', 'KEEP': 'x'})
        self.assertNotIn('DETNET_CONTROL_PORT', env)        # the network gate's port is the server's own (run.py)

    def test_an_unbound_port_stops_the_run(self):
        with self.assertRaises(SystemExit):
            front.point_client({}, READY, {'address': '127.0.0.1', 'global': None, 'master': 5, 'sector': 6,
                                           'front': None})


class FakeProc:
    """A Popen that writes `says` to the stdout file it was given and ends after `exit_code` polls (None: runs)."""
    made = []

    def __init__(self, argv, says='', exit_code=None, **kw):
        self.argv, self.kw, self.pid, self.exit_code = argv, kw, 4242, exit_code
        kw['stdout'].write(says)
        kw['stdout'].flush()
        FakeProc.made.append(self)

    def poll(self):
        return self.exit_code


class StartTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name
        FakeProc.made = []

    def tearDown(self):
        self.tmp.cleanup()

    def popen(self, says, exit_code=None):
        return mock.patch.object(front.subprocess, 'Popen',
                                 lambda argv, **kw: FakeProc(argv, says, exit_code, **kw))

    def test_starts_antprox_and_reads_the_line(self):
        jobbed = []
        with self.popen('Logging to x\n' + REAL + '\n'):
            proc, lis = front.start('A.exe', READY, self.out, ['/X'], wait=2, to_job=jobbed.append)
        self.assertEqual(lis['global'], 50466)
        self.assertIs(proc.listening, lis)
        self.assertEqual(proc.argv, front.command('A.exe', READY, os.path.join(self.out, 'antprox-logs'), ['/X']))
        self.assertEqual(proc.kw['cwd'], self.out)
        self.assertTrue(os.path.isdir(os.path.join(self.out, 'antprox-logs')))
        with open(os.path.join(self.out, 'antprox.out')) as f:
            self.assertIn('Listening (no client)', f.read())
        self.assertEqual(jobbed, [proc])                    # in the harness's job: it dies with the run

    def test_antprox_that_exits_is_a_clear_failure(self):
        with self.popen('error: Unrecognized switch: /NOCLIENT\n', exit_code=2):
            with self.assertRaises(SystemExit) as cm:
                front.start('A.exe', READY, self.out, wait=2)
        self.assertIn('exited with code 2', str(cm.exception))
        self.assertIn('Unrecognized switch', str(cm.exception))

    def test_silent_antprox_is_ended_by_pid(self):
        with self.popen('Logging to x\n'), mock.patch.object(front.subprocess, 'run') as run:
            with self.assertRaises(SystemExit) as cm:
                front.start('A.exe', READY, self.out, wait=0.3)
        self.assertIn('said nothing', str(cm.exception))
        self.assertEqual(run.call_args[0][0], ['taskkill', '/F', '/T', '/PID', '4242'])

    def test_a_server_off_loopback_is_refused_before_anything_starts(self):
        with self.popen(REAL):
            with self.assertRaises(SystemExit):
                front.start('A.exe', dict(READY, address='10.0.0.5'), self.out)
        self.assertEqual(FakeProc.made, [])

    def test_stop_by_pid_only_while_it_runs(self):
        with mock.patch.object(front.subprocess, 'run') as run:
            front.stop(None)
            with open(os.devnull, 'w') as nul:
                front.stop(FakeProc(['a'], exit_code=0, stdout=nul))
                self.assertFalse(run.called)
                front.stop(FakeProc(['a'], stdout=nul))
            self.assertEqual(run.call_args[0][0], ['taskkill', '/F', '/T', '/PID', '4242'])


def load_testserver_run():
    spec = importlib.util.spec_from_file_location('testserver_run_front_test',
                                                  os.path.join(os.path.dirname(HERE), 'testserver', 'run.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestServerStartTest(unittest.TestCase):
    """tools/testserver/run.py start(): the same call with and without a front (clock layer on: the gate's port)."""

    def run_start(self, front_fn=None):
        try:
            import clientrun  # noqa: F401
            run = load_testserver_run()
        except (ImportError, AttributeError, OSError):
            self.skipTest('clientrun needs Windows')
        server, client = mock.Mock(pid=11), mock.Mock(pid=22)
        inst = mock.Mock(exe='C:\\x\\client.exe', dir='C:\\x', mutex_name=None, before_launch=None)
        env = {'D3D8SHOT_CLOCK': 'virtual'}
        calls = {}

        def start_server(out, scenario, pace='wall', expect_client=False):
            calls['expect_client'], calls['pace'] = expect_client, pace
            return server, dict(READY)
        with mock.patch.object(run, 'start_server', start_server), mock.patch.object(run, 'launch_client',
                                                                                    return_value=client), \
                mock.patch.object(run, 'control') as control, mock.patch('clientrun.to_job'), \
                mock.patch('deskguard.launch_flags', return_value={}):
            got = run.start(inst, 'out', env, [], 'replay', front=front_fn)
        return got, server, env, calls, control

    def test_without_a_front_nothing_changes(self):
        (srv, pid, _), server, env, calls, control = self.run_start()
        self.assertTrue(calls['expect_client'])
        control.assert_called_once_with(READY, 'client 22')
        self.assertEqual((env['DETNET_SERVER'], env['DETNET_GLOBAL_PORT'], env['DETNET_MASTER_PORT'],
                          env['DETNET_AUTH_PORT'], env['DETNET_CONTROL_PORT']),
                         ('127.150.1.2', '3805', '3801', '3800', '3899'))
        self.assertIsNone(server.front)

    def test_with_a_front_antprox_is_between_and_the_gate_is_direct(self):
        proc = mock.Mock(pid=33)

        def fn(ready, env):
            front.point_client(env, ready, front.parse_listening(REAL))
            return proc
        (srv, pid, _), server, env, calls, control = self.run_start(fn)
        self.assertFalse(calls['expect_client'])               # antprox's sockets and the client's login: two processes
        self.assertEqual(calls['pace'], 'gate')
        control.assert_not_called()                            # no client named: the server takes every connection
        self.assertEqual(env['DETNET_SERVER'], '127.150.1.2')
        self.assertEqual((env['DETNET_GLOBAL_PORT'], env['DETNET_MASTER_PORT']), ('50466', '49322'))
        self.assertEqual(env['DETNET_AUTH_PORT'], '3800')      # the login direct
        self.assertEqual(env['DETNET_CONTROL_PORT'], '3899')   # the gate direct: antprox never sees it
        self.assertIs(server.front, proc)

    def test_a_front_that_fails_ends_the_server(self):
        def fn(ready, env):
            raise SystemExit('no antprox')
        with self.assertRaises(SystemExit):
            self.run_start(fn)


class E2eServerTest(unittest.TestCase):
    """e2e: the server a run gets (RS55) and --front's wiring."""

    @classmethod
    def setUpClass(cls):
        try:
            import e2e
        except (ImportError, AttributeError, OSError):
            raise unittest.SkipTest('e2e needs Windows')
        cls.e2e = e2e

    def args(self, **kw):
        base = dict(command='run', live=None, testserver=None, front=None, antprox_arg=None, net7bin='X',
                    read_only=False, names=[])
        base.update(kw)
        return argparse.Namespace(**base)

    def test_no_server_named_gets_the_replay_playback(self):
        for command in ('run', 'record', 'retail'):
            a = self.args(command=command)
            self.assertIsNone(self.e2e.settle_server(a))
            self.assertEqual(a.testserver, 'replay')

    def test_the_default_server_follows_the_names(self):
        for names, want in ((['world_entry', 'starmap'], 'replay'), (['ts_charselect'], 'charselect_two'),
                            (['ts_world'], 'jupiter_karen'), (['ts_station'], 'station_karen'),
                            (['sb_buysell'], 'live/sb_buysell'), ([], 'replay')):
            a = self.args(names=names)
            self.assertIsNone(self.e2e.settle_server(a), names)
            self.assertEqual((a.testserver, a.testserver_defaulted), (want, True), names)

    def test_names_that_need_different_servers_are_refused(self):
        for names in (['world_entry', 'ts_charselect'], ['ts_charselect', 'ts_world'], ['sb_buysell', 'sb_talk']):
            a = self.args(names=names)
            why = self.e2e.settle_server(a)
            self.assertIn('more than one test server scenario', why or '', names)
            self.assertIsNone(a.testserver)
        a = self.args(names=['world_entry', 'ts_charselect'], testserver='replay')      # named: the caller's choice
        self.assertIsNone(self.e2e.settle_server(a))
        self.assertFalse(getattr(a, 'testserver_defaulted', False))

    def test_the_default_set_leaves_the_ts_scenarios_out(self):
        import baseline
        sets = [n for n in self.e2e.scenario_names(False) if n not in baseline.DET_SERVERS]
        self.assertTrue(sets and not any(n.startswith('ts_') for n in sets))
        self.assertTrue(any(n.startswith('ts_') for n in self.e2e.scenario_names(False)))

    def test_a_named_server_and_live_are_left_alone(self):
        a = self.args(testserver='station_karen')
        self.assertIsNone(self.e2e.settle_server(a))
        self.assertEqual(a.testserver, 'station_karen')
        a = self.args(live='localhost')
        self.assertIsNone(self.e2e.settle_server(a))
        self.assertIsNone(a.testserver)

    def test_read_only_still_names_its_server(self):
        a = self.args(read_only=True)                          # readonly.refusal refuses it: 'needs --testserver'
        self.assertIsNone(self.e2e.settle_server(a))
        self.assertIsNone(a.testserver)

    def test_list_and_check_start_nothing(self):
        a = self.args(command='list')
        self.assertIsNone(self.e2e.settle_server(a))
        self.assertIsNone(a.testserver)

    def test_front_needs_run_and_an_explicit_testserver(self):
        for kw in (dict(front='antprox'), dict(front='antprox', testserver='replay', live='localhost'),
                   dict(front='antprox', testserver='replay', command='retail'), dict(front='proxy',
                                                                                      testserver='replay')):
            self.assertTrue(self.e2e.settle_server(self.args(**kw)), kw)
        self.assertIsNone(self.e2e.settle_server(self.args(front='antprox:C:\\a.exe', testserver='replay')))

    def test_fault_scenarios_are_refused_with_live_and_front(self):
        probes = ['_ts_keyfault_mod_ffffffff', '_ts_silent_global', '_ts_silent_master']
        for kw in (dict(front='antprox', testserver='keyfault_mod_ffffffff'),
                   dict(front='antprox', testserver='silent_global'),
                   dict(live='localhost', testserver='silent_master'),
                   dict(live='localhost', testserver='keyfault_truncated', command='record'),
                   *(dict(live='localhost', names=[n]) for n in probes),
                   dict(front='antprox', testserver='replay', names=[probes[0]]),
                   # NTFS: another spelling, a path and BASE/CONV are the same scenario
                   dict(live='localhost', names=[probes[0].upper()]),
                   dict(live='localhost', names=[os.path.join(self.e2e.SCN, probes[1])]),
                   dict(front='antprox', testserver='KEYFAULT_MOD_0'),
                   dict(front='antprox', testserver=os.path.join(os.path.dirname(HERE), 'testserver', 'scenarios',
                                                                 'silent_global.ini')),
                   dict(front='antprox', testserver='keyfault_truncated/sb_talk')):
            self.assertIn('test server alone', self.e2e.settle_server(self.args(**kw)) or '', kw)
        self.assertIsNone(self.e2e.settle_server(self.args(testserver='keyfault_mod_ffffffff', names=[probes[0]])))
        for n in probes:                                            # in no default set
            self.assertNotIn(n, self.e2e.scenario_names(False))
            self.assertNotIn(n, self.e2e.scenario_names(True))

    def test_silent_scenarios_are_refused_under_det(self):
        for kw in (dict(testserver='silent_global', det=True), dict(testserver='SILENT_MASTER', det=True),
                   dict(testserver='replay', names=['_TS_SILENT_GLOBAL'], det=True)):
            self.assertIn('network gate', self.e2e.settle_server(self.args(**kw)) or '', kw)
        with mock.patch.dict(os.environ, {'D3D8SHOT_CLOCK': 'virtual'}):
            self.assertIn('network gate', self.e2e.settle_server(self.args(testserver='silent_global')) or '')
        self.assertIsNone(self.e2e.settle_server(self.args(testserver='keyfault_mod_0', det=True)))
        self.assertIsNone(self.e2e.settle_server(self.args(testserver='silent_global', det=False)))

    def test_detrun_refuses_up_front(self):
        import contextlib
        import io
        import detrun
        for argv in (['_ts_silent_global', '--testserver', 'silent_global', '--retail', '1', '--ours', '0'],
                     ['_ts_keyfault_mod_0', '--testserver', 'keyfault_mod_0', '--retail', '1', '--ours', '0',
                      '--front', 'antprox', '--experiment']):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                detrun.parse_args(argv)
            self.assertIn('scenarios', err.getvalue(), argv)

    def test_a_late_server_is_refused_on_the_virtual_clock(self):
        for server in ('late_login', 'late_none', 'late_sector/sp_gate', 'late_sector_80'):
            for det in (False, True):
                why = self.e2e.settle_server(self.args(names=['_ts_late_login'], testserver=server, det=det))
                self.assertEqual(bool(why and 'waits in real time' in why), det and server != 'late_none', (server, why))

    def test_every_probe_asks_for_its_fault_and_a_presenting_client(self):
        import glob
        paths = glob.glob(os.path.join(self.e2e.SCN, '_ts_keyfault_*.scn')) \
            + glob.glob(os.path.join(self.e2e.SCN, '_ts_silent_*.scn'))
        self.assertEqual(len(paths), 16)
        for p in paths:
            name = os.path.basename(p)[:-4]
            sc = self.e2e.load(name)
            self.assertEqual(sc['fault_probe'], name.split('_')[2], name)
            self.assertEqual([(s['op'], s.get('presenting'), s.get('seconds')) for s in sc['steps'][-2:]],
                             [('expect-no', None, None), ('alive', True, 30.0)], name)
            if sc['fault_probe'] != 'keyfault':
                continue
            lines = [s['until']['pattern'] for s in sc['steps']
                     if s.get('until') and 'keyfault' in s['until']['pattern'].pattern]
            self.assertEqual(len(lines), 1, name)
            case = name[len('_ts_keyfault_'):]
            if case == 'truncated':
                self.assertEqual(lines[0].pattern, 'global#1 -> keyfault truncated: 40 of 74 bytes sent')
                self.assertIn('global#1 -- keyfault: closed by the server',
                              [s['pattern'].pattern for s in sc['steps'] if s['op'] == 'wait-event' and 'pattern' in s])
                continue
            field, value = case.split('_')
            what = f'{ {"mod": "modulus", "exp": "exponent"}[field] } length 0x{value.rjust(8, "0")}'
            line = 't=1 #2 global#1 -> keyfault ' + what + ': {} of 74 bytes sent | 00'
            self.assertTrue(lines[0].search(line.format(74)), name)
            self.assertFalse(lines[0].search(line.format(0)), name)
            other = what.replace('modulus', 'exponent') if field == 'mod' else what.replace('exponent', 'modulus')
            for wrong in (other, what.split(' 0x')[0] + ' 0x00000007'):
                self.assertFalse(lines[0].search(line.format(74).replace(what, wrong)), (name, wrong))

    def test_alive_presenting(self):
        def run(frame_at, seconds=30, stop_at=None):
            now = [0.0]

            def check():
                return 'CRASH' if stop_at is not None and now[0] >= stop_at else None
            return self.e2e.alive_presenting(seconds, lambda: frame_at(now[0]), check, clock=lambda: now[0],
                                             sleep=lambda s: now.__setitem__(0, now[0] + 1.0))
        self.assertIsNone(run(lambda t: int(t * 60)))
        self.assertEqual(run(lambda t: 0), 'client stopped presenting at frame 0')
        self.assertEqual(run(lambda t: int(min(t, 10) * 60)), 'client stopped presenting at frame 600')
        self.assertEqual(run(lambda t: int(min(t, 28) * 60)), 'client stopped presenting at frame 1680')   # late hang
        self.assertIsNone(run(lambda t: int(t // 3)))                          # slow, but it goes on
        self.assertEqual(run(lambda t: int(t * 60), stop_at=12), 'CRASH')
        self.assertIn('exit code 0 (0x00000000)', self.e2e.exited_text('p:9', 0, 'the client exited'))
        self.assertIn('unknown', self.e2e.exited_text('p:9', None, ''))

    def test_the_start_refuses_a_front_for_a_fault_scenario(self):
        run = load_testserver_run()
        self.assertTrue(run.is_fault_scenario('silent_master'))
        self.assertFalse(run.is_fault_scenario('replay'))
        self.assertFalse(run.is_fault_scenario('live/sb_talk'))
        with mock.patch.object(run, 'start_server') as start_server:
            with self.assertRaises(SystemExit):
                run.start(mock.Mock(), 'out', {}, [], 'keyfault_exp_80000000', front=mock.Mock())
        start_server.assert_not_called()

    def test_antprox_arg_only_where_antprox_runs(self):
        self.assertTrue(self.e2e.settle_server(self.args(antprox_arg=['/X'])))
        self.assertIsNone(self.e2e.settle_server(self.args(antprox_arg=['/X'], live='localhost')))
        self.assertIsNone(self.e2e.settle_server(self.args(antprox_arg=['/X'], front='antprox',
                                                           testserver='replay')))

    def test_front_starter(self):
        self.assertIsNone(self.e2e.front_starter(self.args(), 'out'))
        proc = mock.Mock()
        env = {}
        a = self.args(front='antprox:C:\\b\\a.exe', antprox_arg=['/NOPATCHES'], testserver='replay')
        with mock.patch.object(front, 'start', return_value=(proc, front.parse_listening(REAL))) as start:
            got = self.e2e.front_starter(a, 'out')(dict(READY), env)
        self.assertIs(got, proc)
        self.assertEqual(start.call_args[0][:4], ('C:\\b\\a.exe', READY, 'out', ['/NOPATCHES']))
        self.assertEqual((env['DETNET_SERVER'], env['DETNET_GLOBAL_PORT'], env['DETNET_MASTER_PORT'],
                          env['DETNET_AUTH_PORT']), ('127.150.1.2', '50466', '49322', '3800'))

    def test_front_starter_default_exe_is_the_machines_antprox(self):
        import clientrun
        a = self.args(front='antprox', testserver='replay')
        with mock.patch.object(front, 'start', return_value=(mock.Mock(), front.parse_listening(REAL))) as start:
            self.e2e.front_starter(a, 'out')(dict(READY), {})
        self.assertEqual(start.call_args[0][0], clientrun.antprox_exe())


class ServerRecordTest(unittest.TestCase):
    """The server and the front in e2e's --manifest, and retail's refusal to compare runs of different servers."""

    @classmethod
    def setUpClass(cls):
        try:
            import e2e
        except (ImportError, AttributeError, OSError):
            raise unittest.SkipTest('e2e needs Windows')
        cls.e2e = e2e

    def args(self, **kw):
        base = dict(testserver=None, live=None, front=None)
        base.update(kw)
        return argparse.Namespace(**base)

    def test_run_server(self):
        self.assertEqual(self.e2e.run_server(self.args(testserver='replay')),
                         {'mode': 'testserver', 'scenario': 'replay'})
        self.assertEqual(self.e2e.run_server(self.args(live='localhost')), {'mode': 'live', 'server': 'localhost'})

    def test_run_front(self):
        rec = {'exe': 'A', 'sha256': 'ab' * 32, 'listening': {}}
        self.assertEqual(self.e2e.run_front(self.args(front='antprox'), [{'name': 'x'}, {'front': rec}]), rec)
        self.assertIsNone(self.e2e.run_front(self.args(), [{'name': 'x'}]))
        with mock.patch.object(front, 'sha256_of', return_value='cd' * 32):
            got = self.e2e.run_front(self.args(front='antprox:C:\\b\\a.exe'), [])      # no result reached it: still marked
        self.assertEqual((got['exe'], got['sha256'], got['listening']), ('C:\\b\\a.exe', 'cd' * 32, None))

    def test_front_record_from_the_process(self):
        proc = mock.Mock(exe='A.exe', listening={'address': '127.1.1.1'})
        with mock.patch.object(front, 'sha256_of', return_value='ef' * 32):
            self.assertEqual(front.record(proc), {'exe': 'A.exe', 'sha256': 'ef' * 32,
                                                  'listening': {'address': '127.1.1.1'}})
        self.assertEqual(front.label({'sha256': 'abcdef0123' + '0' * 54}), 'FRONT: antprox abcdef01')
        self.assertEqual(front.label({}), 'FRONT: antprox unknown')

    def test_server_mismatch(self):
        r = {'server': {'mode': 'testserver', 'scenario': 'replay'}}
        self.assertIsNone(self.e2e.server_mismatch(r, dict(r)))
        self.assertIn('differ', self.e2e.server_mismatch(r, {'server': {'mode': 'testserver', 'scenario': 'x'}}))
        self.assertIn('differ', self.e2e.server_mismatch(r, {'server': {'mode': 'live', 'server': 'localhost'}}))
        why = self.e2e.server_mismatch(r, {})
        self.assertIn('server unknown', why)
        self.assertIn('retail manifest', why)
        self.assertIn('ours manifest', self.e2e.server_mismatch({}, r))

    def retail_check(self, retail_manifest, ours_server):
        """e2e.retail_check with the ours run faked (its manifest written) and `compare` replaced; (rc, output,
        whether compare ran)."""
        import io
        import contextlib
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        rm = os.path.join(tmp.name, 'retail.json')
        with open(rm, 'w') as f:
            json.dump(retail_manifest, f)

        def popen(cmd, **kw):
            with open(cmd[cmd.index('--manifest') + 1], 'w') as f:
                json.dump({'scenarios': [], 'server': ours_server} if ours_server else {'scenarios': []}, f)
            return mock.Mock(wait=lambda: 0, returncode=0)
        args = argparse.Namespace(names=['world_entry'], instance='x', exe=None, retail_run=rm, messages=False, tag=None,
                                  testserver='replay', no_shots=True, detail=False)
        out = io.StringIO()
        with mock.patch.object(self.e2e.subprocess, 'Popen', popen), mock.patch.object(self.e2e.time, 'sleep'), \
                mock.patch.object(self.e2e, 'OUT', tmp.name), mock.patch.object(self.e2e, 'compare', return_value=0) as cmp, \
                contextlib.redirect_stdout(out):
            rc = self.e2e.retail_check(args)
        return rc, out.getvalue(), cmp.called

    def test_retail_run_of_the_same_server_is_compared(self):
        srv = {'mode': 'testserver', 'scenario': 'replay'}
        rc, out, compared = self.retail_check({'scenarios': [], 'server': srv}, srv)
        self.assertEqual((rc, compared), (0, True), out)

    def test_retail_run_of_another_server_is_refused(self):
        rc, out, compared = self.retail_check({'scenarios': [], 'server': {'mode': 'testserver', 'scenario': 'x'}},
                                              {'mode': 'testserver', 'scenario': 'replay'})
        self.assertEqual((rc, compared), (2, False), out)
        self.assertIn('the servers differ', out)

    def test_an_older_manifest_without_the_server_is_refused(self):
        rc, out, compared = self.retail_check({'scenarios': []}, {'mode': 'testserver', 'scenario': 'replay'})
        self.assertEqual((rc, compared), (2, False), out)
        self.assertIn('server unknown', out)


class DetrunDefaultTest(unittest.TestCase):
    def parse(self, *argv):
        import detrun
        return detrun.parse_args(list(argv))

    def refused(self, *argv):
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            self.parse(*argv)
        return err.getvalue()

    def test_default_is_replay(self):
        self.assertEqual(self.parse('login', '--retail', '0', '--ours', '1').testserver, 'replay')

    def test_default_follows_the_scenarios(self):
        self.assertEqual(self.parse('ts_charselect').testserver, 'charselect_two')
        self.assertEqual(self.parse('sb_buysell').testserver, 'live/sb_buysell')

    def test_scenarios_of_different_servers_are_refused(self):
        self.assertIn('more than one test server scenario', self.refused('login', 'ts_charselect'))
        self.assertEqual(self.parse('login', 'ts_charselect', '--testserver', 'replay').testserver, 'replay')

    def test_front_needs_experiment(self):
        self.assertIn('--experiment', self.refused('login', '--front', 'antprox'))
        self.assertIn('--experiment is for --front', self.refused('login', '--experiment'))
        # not through the e2e passthrough either: that would be unmarked
        self.assertIn('own switch', self.refused('login', '--e2e-arg=--front', '--e2e-arg=antprox'))
        self.assertIn('own switch', self.refused('login', '--', '--front', 'antprox'))
        self.assertIn('own switch', self.refused('login', '--', '--front=antprox'))

    def test_experiment_front_reaches_every_e2e_command_and_the_res_line(self):
        import detrun
        a = self.parse('login', '--front', 'antprox', '--experiment')
        self.assertEqual((a.front, a.experiment), ('antprox', True))
        cmd = detrun.build_e2e_cmd(['login'], 'ours', 'out', 'inst', testserver=a.testserver, front=a.front)
        self.assertEqual(cmd[cmd.index('--front') + 1], 'antprox')
        self.assertNotIn('--front', detrun.build_e2e_cmd(['login'], 'ours', 'out', 'inst', testserver='replay'))
        rows = [('a', 'ours-1 vs ours-2', 'SAME', '')]
        line = detrun.res_summary(rows, 0, {'ours-1': 0}, [], 'o', experiment=True)
        self.assertEqual(line, 'RES EXPERIMENT 1/1 exit=0 fail=[] run=o')
        line = detrun.res_summary(rows, 1, {'ours-1': 1}, [], 'o', experiment=True)
        self.assertTrue(line.startswith('RES EXPERIMENT ') and 'exit=1' in line, line)

    def test_named_server_wins_and_live_is_left_alone(self):
        self.assertEqual(self.parse('login', '--testserver', 'station_karen').testserver, 'station_karen')
        self.assertIsNone(self.parse('login', '--', '--live', 'localhost').testserver)
        self.assertIsNone(self.parse('login', '--e2e-arg=--live').testserver)

    def test_command_carries_it(self):
        import detrun
        cmd = detrun.build_e2e_cmd(['login'], 'ours', 'out', 'inst', testserver=self.parse('login').testserver)
        self.assertEqual(cmd[cmd.index('--testserver') + 1], 'replay')


if __name__ == '__main__':
    unittest.main()
