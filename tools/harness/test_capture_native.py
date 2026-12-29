"""capture --binding native (baseline.py): what a native run must declare before it is stored, its state log stored
gzipped and compared as the raw one, and the refusals."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import baseline  # noqa: E402
import clientrun  # noqa: E402
import detrun  # noqa: E402
import statelog  # noqa: E402
from test_statelog import obj  # noqa: E402

ALL = sorted(baseline.STORED_LAYERS)
NO_DRAW = [p for p in ALL if p != 'draw']
E2E_LOG = '10:00:00   result: {"name": "_det_idle", "frame_start": 1, "frame_end": 3}\n'


def sem_log(state=True, draws=True, shot='frame', frame=2, record=True, **viewport):
    """A native client's semantic draw log as text (test_semdraw's), its first draw's viewport changed by VIEWPORT."""
    import test_semdraw
    case = test_semdraw.Native()
    case.setUp()
    try:
        log = case.native(state=state)
    finally:
        case.doCleanups()
    log.update(shot=shot, frame=frame)
    if record and state:
        log.update(unlogged=dict(sky=0, sky_bloom=0, movie=0), errors=[], ops=[])
    if not draws:
        log['layers'] = {k: [] for k in log['layers']}
        log['counts'] = dict.fromkeys(log['counts'], 0)
        log['textures'] = []
    for d in (log['layers']['3d'] + log['layers']['2d'])[:1] if viewport else []:
        d['viewport'].update(viewport)
    return json.dumps(log)


def state_lines(frames):
    return ''.join(json.dumps(obj(f, f * 16)) + '\n' for f in frames)


class NativeLayers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def write(self, name, text):
        with open(os.path.join(self.dir, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)

    def contract(self, profiles, binding='native'):
        self.write('contract.json', json.dumps({'contract': '1.8', 'binding': binding, 'client': 'next-transitional',
                                                'build': 'x', 'profiles': profiles, 'file_events': 'load',
                                                'deviations': []}))

    def logs(self, frames=(1, 2, 3)):
        self.write('state.jsonl', state_lines(frames))
        self.write('e2e.log', E2E_LOG)
        self.write('audio.jsonl', '{"f": 1}\n')

    def test_the_layers_left_out_must_be_named(self):
        self.logs()
        self.contract([p for p in ALL if p != 'draw'])
        self.assertEqual(baseline.native_layers(self.dir, ['draw']),
                         ({'declared': [p for p in ALL if p != 'draw'], 'undeclared': ['draw'],
                           'state_range': '1-1000000'}, None))
        self.assertIn('leaves out draw', baseline.native_layers(self.dir)[1])
        self.assertIn('leaves out draw', baseline.native_layers(self.dir, ['draw', 'audio'])[1])

    def test_a_layer_nobody_named_is_refused(self):
        self.logs()
        self.contract([p for p in ALL if p not in ('draw', 'audio')])       # ENB_DECLARE_AUDIO forgotten
        self.assertIn('audio, draw', baseline.native_layers(self.dir, ['draw'])[1])

    def test_a_named_layer_that_is_declared_is_refused(self):
        self.logs()
        self.contract(ALL)
        self.assertIn('leaves out no layer', baseline.native_layers(self.dir, ['draw'])[1])

    def test_no_or_wrong_declaration(self):
        self.assertIn('no contract.json', baseline.native_layers(self.dir)[1])
        self.contract(ALL, binding='shim')
        self.assertIn("'shim'", baseline.native_layers(self.dir)[1])
        self.write('contract.json', '{')
        self.assertIsNone(baseline.native_layers(self.dir)[0])

    def test_every_shot_needs_a_whole_draw_log(self):
        # a client that declares draws: a gap in its draw logs is refused, never stored
        self.logs()
        self.contract(ALL)
        why = lambda: baseline.native_layers(self.dir)[1]                    # noqa: E731
        self.write('result-_det_idle.json', '{"name": "_det_idle"}')
        self.assertIn('no shot in _det_idle', why())
        self.write('shot_frame_00002.png', 'x')
        self.assertIn('no draw log of shot_frame_00002.png', why())
        self.write('sem_frame_00002.json', sem_log())
        self.assertIsNone(why())
        for text, said in ((sem_log(state=False), 'all-state'), ('{', 'not readable'),
                           (sem_log(draws=False), 'no draw)'), (sem_log(record=False), 'the record'),
                           (sem_log(frame=3), 'is of shot frame, frame 3'), (sem_log(shot='one'), 'is of shot one')):
            self.write('sem_frame_00002.json', text)
            self.assertIn(said, why())
        self.write('sem_frame_00002.json', sem_log())
        self.write('shot_frame_00003.png', 'x')                              # one of two
        self.assertIn('no draw log of shot_frame_00003.png', why())
        self.write('sem_frame_00003.json', sem_log(frame=3))
        self.assertIsNone(why())
        self.write('sem_frame_00003.json.gz', 'x')                           # which one is it?
        self.assertIsNone(why())                                             # the client writes none: not its gap
        self.write('result-other.json', '{"name": "other"}')                 # fixed frames excuse no scenario of a set
        self.assertIn('no shot in _det_idle, other', why())
        os.remove(os.path.join(self.dir, 'result-other.json'))
        self.write('shot_nobodys_00003.png', 'x')
        self.assertIn('no draw log of shot_nobodys_00003.png', why())
        self.contract(NO_DRAW)                                               # not declared: not looked at
        self.assertIsNone(baseline.native_layers(self.dir, ['draw'])[1])

    def test_a_declared_log_must_be_there(self):
        self.contract(ALL)
        self.write('audio.jsonl', 'x\n')
        self.assertIn('no state.jsonl', baseline.native_layers(self.dir)[1])
        self.write('state.jsonl', '')
        self.assertIn('no state.jsonl', baseline.native_layers(self.dir)[1])
        self.write('state.jsonl', 'x\n')
        self.write('audio.jsonl', '')
        self.assertIn('no audio.jsonl', baseline.native_layers(self.dir)[1])


    def test_the_state_log_must_have_every_frame(self):
        self.contract(ALL)
        for frames, first in (((1, 3), 2), ((2, 3), 1), ((1, 2), 3)):      # one missing in the middle, first, last
            self.logs(frames)
            self.assertIn(f'the first {first} ', baseline.native_layers(self.dir)[1])
        self.logs((1, 2, 3, 4))                                             # one after the last scenario is fine
        self.assertIsNone(baseline.native_layers(self.dir)[1])
        self.logs((1, 2, 2, 3))
        self.assertIn('given twice', baseline.native_layers(self.dir)[1])
        self.write('state.jsonl', state_lines((1, 2)) + '{"f": 3}\n')         # a frame number alone is no state
        self.assertIn('frame 3: ', baseline.native_layers(self.dir)[1])
        self.logs()
        self.write('e2e.log', '')
        self.assertIn('cannot be checked', baseline.native_layers(self.dir)[1])


def native_session(folder, profiles=NO_DRAW, frames=(1, 2, 3)):
    """A session folder as a native run leaves it, sound unless the caller changes it."""
    os.makedirs(folder)
    files = {'contract.json': json.dumps({'contract': '1.8', 'binding': 'native', 'client': 'next-transitional',
                                          'build': 'x', 'profiles': profiles, 'file_events': 'load',
                                          'deviations': []}),
             'detclock.json': json.dumps({'binding': 'native', 'barrier': {'timeouts': 0, 'worker_timeouts': 0}}),
             'detclock_frames.txt': '1 0\n', 'detnet.log': 'x\n', 'd3d8shot.log': 'x\n',
             'testserver.log': 'x\n', 'events.log': '',
             'audio.jsonl': '{"f": 1}\n', 'e2e.log': E2E_LOG,
             'state.jsonl': state_lines(frames),
             'result-_det_idle.json': json.dumps({'name': '_det_idle', 'passed': True, 'failure': None,
                                                  'expected_fail': None})}
    for n, text in files.items():
        with open(os.path.join(folder, n), 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)


class RunCheck(unittest.TestCase):
    """det_run_check of a native job, and what verify --run takes for a run on the virtual clock."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = os.path.join(tmp.name, 'run')
        self.session = os.path.join(out, 's')
        native_session(self.session)
        self.job = {'rc': 0, 'out': out, 'manifest': out + '.json', 'names': ['_det_idle'], 'binding': 'native',
                    'undeclared': ['draw']}
        with open(self.job['manifest'], 'w', encoding='utf-8') as f:
            json.dump({'scenarios': [{'name': '_det_idle', 'verdict': 'PASS', 'out': self.session}]}, f)

    def write(self, name, text):
        with open(os.path.join(self.session, name), 'w', encoding='utf-8') as f:
            f.write(text)

    def why(self):
        return baseline.det_run_check(self.job)[1]

    def test_a_sound_run(self):
        self.assertEqual(baseline.det_run_check(self.job), (self.session, None))
        self.assertEqual(self.job['native']['declared'], NO_DRAW)
        self.assertIsNone(self.job['health']['device_lost'])                # this build does not log it: not a 0
        self.assertEqual(self.job['health']['gate_lost_server'], 0)

    def test_lost_devices_are_a_count_when_the_client_logs_them(self):
        for near in ('device created', 'device loss: logged elsewhere', 'no device loss logged'):
            self.write('d3d8shot.log', f'  410681900 {near}\n')
            self.assertEqual(baseline.det_run_check(self.job), (self.session, None))
            self.assertIsNone(self.job['health']['device_lost'], near)      # not the line: not measured
        said = '  410681890 start\n  410681900 device loss: logged\n'
        self.write('d3d8shot.log', said)
        self.assertEqual(baseline.det_run_check(self.job), (self.session, None))
        self.assertEqual(self.job['health']['device_lost'], 0)
        for call in ('Present', 'TestCooperativeLevel', 'Reset'):
            lost = f'  410681968 frame 7: {call} failed 88760869 (device lost 1): not waited out\n'
            back = '  410682968 frame 8: lost device 1 back after 1000 ms\n'
            for text in (said + lost + back, lost + back):                  # refused with or without the first line
                self.write('d3d8shot.log', text)
                self.assertIn('device_lost 1', self.why())

    def test_the_servers_side_counts(self):
        self.write('testserver.log', 'gate: 3 bytes, the rest counted lost\n')
        self.assertIn('gate_lost_server 1', self.why())

    def test_its_layers_are_checked(self):
        self.job['undeclared'] = []
        self.assertIn('leaves out draw', self.why())

    def test_missing_evidence_is_not_health(self):
        for name in baseline.NATIVE_EVIDENCE + ('detclock.json',):
            path = os.path.join(self.session, name)
            os.replace(path, path + '.away')
            self.assertIn(name, self.why())
            open(path, 'w').close()                                         # an empty one is none
            self.assertIn(name if name != 'detclock.json' else 'barrier counts', self.why())
            os.replace(path + '.away', path)
        for text in ('{', '[]', '{"binding": "native"}', '{"binding": "native", "barrier": {"timeouts": 0}}',
                     '{"barrier": {"timeouts": 0, "worker_timeouts": 0}}'):
            self.write('detclock.json', text)
            self.assertIn('barrier counts', self.why())

    def test_late_input_the_client_logged(self):
        self.write('d3d8shot.log', 'schedule: LATE input: frame 9, not 8\nschedule: LATE shot x at frame 9\n')
        self.assertIn('late_steps 2', self.why())

    def test_verify_knows_its_clock(self):
        self.assertTrue(baseline.det_session([self.session]))
        os.remove(os.path.join(self.session, 'detclock.json'))
        self.assertFalse(baseline.det_session([self.session]))


class Capture(unittest.TestCase):
    """capture() with the client's runs replaced by session folders: what is started, asked for and stored
    (the comparison is stubbed: such folders hold nothing to compare, which it refuses)."""
    CLIENT = 'next-transitional-22222222'
    profiles, semlogs = NO_DRAW, None   # what each run's client declares, and the text of its one draw log
    diag = None         # what each run's client writes to its ENB_DIAG_LOG

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = os.path.join(tmp.name, 'store')
        os.makedirs(os.path.join(self.store, '.git'))
        self.jobs, self.envs, self.builds = [], [], {
            'testserver': {'sha256': 'a' * 64, 'stale': []}, 'd3d8': {'sha256': 'b' * 64, 'stale': ['d3d8: old']},
            'mss32': {'sha256': 'c' * 64, 'stale': []}}

    def run_all(self, items, _parallel, _run):
        for _label, job, env, _log in items:
            self.jobs.append(job)
            self.envs.append(env)
            session = os.path.join(job['out'], 's')
            native_session(session, self.profiles)
            if self.semlogs:
                for name, text in (('shot_frame_00002.png', 'x'), ('sem_frame_00002.json', self.semlogs)):
                    with open(os.path.join(session, name), 'w', encoding='utf-8') as f:
                        f.write(text)
            if self.diag is not None:
                with open(env['ENB_DIAG_LOG'], 'w', encoding='utf-8') as f:
                    f.write(self.diag)
            job.update(rc=0, secs=1.0, ini={}, t0=0.0)
            with open(job['manifest'], 'w', encoding='utf-8') as f:
                json.dump({'scenarios': [{'name': '_det_idle', 'verdict': 'PASS', 'out': session}]}, f)

    def capture(self, *argv, client=CLIENT):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                mock.patch.object(baseline.buildinfo, 'all_builds', lambda: self.builds), \
                mock.patch.object(baseline.buildinfo, 'contract',
                                  lambda: {'document_matches_tag': True, 'tag': 'x'}), \
                mock.patch.object(baseline, 'harness_changes', lambda: []), \
                mock.patch.object(baseline, 'capture_client', lambda _e: (client, 'x.exe', '2' * 64, {})), \
                mock.patch.object(baseline, 'exact_pairs', lambda _runs: []), \
                mock.patch.object(baseline, 'data_id', lambda *_a: {}), \
                mock.patch.object(baseline, 'registry_settings', lambda: {}), \
                mock.patch.object(baseline, 'git_state', lambda *_a: {}), \
                mock.patch.object(baseline.machine, 'gpu_info', lambda: None), \
                mock.patch.object(baseline.machine, 'get', lambda _k: 'box'), \
                mock.patch.object(clientrun, 'recordings_folder', lambda: None), \
                mock.patch.object(detrun, 'run_all', self.run_all):
            rc = baseline.main(['capture', '_det_idle', '--store', self.store, '--exe', 'x.exe', *argv])
        return rc, out.getvalue()

    def native(self, **kw):
        return self.capture('--binding', 'native', '--undeclared', 'draw', **kw)

    def manifests(self):
        out = []
        for d, _dirs, files in os.walk(os.path.join(self.store, 'runs')):
            if 'manifest.json' in files:
                out.append(baseline.read_json(os.path.join(d, 'manifest.json')))
        return out

    def test_a_native_capture(self):
        rc, text = self.native()                    # the stale d3d8 proxy is not loaded: no refusal
        self.assertEqual(rc, 0, text)
        self.assertEqual([e['ENB_STATE_LOG'] for e in self.envs], ['1-1000000'] * 2)
        for job in self.jobs:
            at = job['cmd'].index('--binding')
            self.assertEqual(job['cmd'][at + 1], 'native')
        got = self.manifests()
        self.assertEqual(len(got), 2)
        for man in got:
            self.assertEqual(list(man['builds']), ['testserver'])
            self.assertEqual(list(man['proxy']), ['testserver_sha256'])
            self.assertEqual(man['native'], {'declared': NO_DRAW, 'undeclared': ['draw'], 'state_range': '1-1000000'})
            self.assertIsNone(man['det']['drawlog_format'])
            self.assertNotIn('switches', man['det'])
            self.assertNotIn('event_log', man)

    def test_draw_logs_are_asked_for_and_stored(self):
        self.profiles, self.semlogs = ALL, sem_log()
        rc, text = self.capture('--binding', 'native')
        self.assertEqual(rc, 0, text)
        self.assertEqual([e['ENB_SEMDRAW'] for e in self.envs], ['2', '2'])
        for man in self.manifests():
            self.assertEqual(man['det']['drawlog_format'], 'enb-semdraw 1')
            self.assertIn('sem_frame_00002.json.gz', man['files'])

    def test_a_run_without_its_draw_logs_is_not_stored(self):
        self.profiles = ALL
        rc, text = self.capture('--binding', 'native')
        self.assertNotEqual(rc, 0)
        self.assertIn('draw declared, but no shot in _det_idle', text)
        self.assertEqual(self.manifests(), [])

    def test_the_renderer_is_noted(self):
        line = '       812 SDL_GPU: direct3d12, NVIDIA GeForce RTX 3060 Ti, 32.0.15.9000, depth D24S8, 40 pipelines learned earlier\n'
        gpu = {'driver': 'direct3d12', 'card': 'NVIDIA GeForce RTX 3060 Ti', 'version': '32.0.15.9000'}
        for diag, want in ((line, gpu), ('         5 other\n' + line + line, gpu), (None, 'unknown'), ('', 'unknown'),
                           (line + line.replace('direct3d12', 'vulkan'), 'unknown'),
                           (line.replace('32.0.15.9000', ''), dict(gpu, version='')),
                           (line.replace('NVIDIA GeForce RTX 3060 Ti', ''), dict(gpu, card=''))):
            self.setUp()
            self.diag = diag
            rc, text = self.native()
            self.assertEqual(rc, 0, text)
            logs = [e['ENB_DIAG_LOG'] for e in self.envs]
            self.assertEqual(len(set(logs)), 2)                 # each run its own
            self.assertTrue(all(map(os.path.isabs, logs)))
            self.assertEqual([m['renderer'] for m in self.manifests()], [want] * 2)

    def test_a_stale_test_server_is_refused(self):
        self.builds['testserver']['stale'] = ['testserver: old']
        rc, text = self.native()
        self.assertEqual((rc, self.jobs), (2, []))
        self.assertIn('testserver: old', text)

    def test_the_shim_still_needs_its_proxies(self):
        rc, text = self.capture()
        self.assertEqual((rc, self.jobs), (2, []))
        self.assertIn('d3d8: old', text)

    def test_client_exact_is_refused(self):
        rc, text = self.native(client='client-exact-22222222')
        self.assertEqual((rc, self.jobs), (2, []))
        self.assertIn('refused for client-exact', text)

    def test_bindings_and_layers_do_not_mix(self):
        self.assertEqual(self.native()[0], 0)
        self.assertEqual(self.native()[0], 0)       # the same again joins them
        self.assertEqual(len(self.jobs), 4)
        rc, text = self.capture('--binding', 'native', '--undeclared', 'draw', '--undeclared', 'audio')
        self.assertEqual(rc, 2)
        self.assertIn('these runs are native with core, network, pixels, state', text)
        self.builds['d3d8']['stale'] = []
        with mock.patch.object(detrun, 'resolve_target', lambda *_a: ()), \
                mock.patch.object(detrun, 'get_barrier_env', lambda *_a: {}):
            rc, text = self.capture()
        self.assertEqual(rc, 2)
        self.assertIn('these runs are shim', text)
        self.assertEqual(len(self.jobs), 4)


class StoredState(unittest.TestCase):
    LINES = '{"f": 1, "task": 3}\n{"f": 2, "task": 4}\n'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raw, self.kept = (os.path.join(self.tmp.name, n) for n in ('raw', 'kept'))
        for d in (self.raw, self.kept):
            os.makedirs(d)
        with open(os.path.join(self.raw, baseline.STATE_LOG), 'w', encoding='utf-8', newline='\n') as f:
            f.write(self.LINES)
        baseline.gzip_copy(os.path.join(self.raw, baseline.STATE_LOG), os.path.join(self.kept, baseline.STATE_GZ))

    def test_gzipped_reads_as_the_raw_one(self):
        a, b = baseline.state_log_path(self.raw), baseline.state_log_path(self.kept)
        self.assertTrue(a.endswith(baseline.STATE_LOG) and b.endswith(baseline.STATE_GZ))
        self.assertEqual(statelog.read(a), statelog.read(b))
        self.assertEqual(baseline.compare_state_logs(a, b)[0], 'SAME')

    def test_a_difference_is_found_through_the_gzip(self):
        with open(os.path.join(self.raw, baseline.STATE_LOG), 'w', encoding='utf-8', newline='\n') as f:
            f.write(self.LINES.replace('4', '5'))
        self.assertEqual(baseline.compare_state_logs(baseline.state_log_path(self.raw),
                                                     baseline.state_log_path(self.kept))[0], 'DIFF')

    def test_a_damaged_gzip_is_not_comparable(self):
        a, b = baseline.state_log_path(self.raw), baseline.state_log_path(self.kept)
        with open(b, 'rb') as f:
            whole = f.read()
        for data in (whole[:len(whole) // 2], b'version https://git-lfs.github.com/spec/v1\n', b''):
            with open(b, 'wb') as f:
                f.write(data)
            self.assertEqual(baseline.compare_state_logs(a, b)[0], 'NOT COMPARABLE')

    def test_neither_gives_the_raw_name(self):
        self.assertEqual(baseline.state_log_path(self.tmp.name), os.path.join(self.tmp.name, baseline.STATE_LOG))


class StoreRun(unittest.TestCase):
    """store_run over a session that declares state, and one that does not."""
    def stored(self, profiles):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        session = os.path.join(tmp.name, 'session')
        os.makedirs(session)
        files = {'state.jsonl': StoredState.LINES, 'e2e.log': '', 'events.log': '',
                 'result-_det_idle.json': json.dumps({'name': '_det_idle', 'passed': True, 'failure': None, 'expected_fail': None})}
        if profiles is not None:
            files['contract.json'] = json.dumps({'contract': '1.8', 'binding': 'native', 'client': 'next-transitional',
                                                 'build': 'x', 'profiles': profiles, 'file_events': 'load',
                                                 'deviations': []})
        for n, text in files.items():
            with open(os.path.join(session, n), 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
        common = {'method': 'det', 'exe_sha256': '0' * 64, 'data': {}, 'registry': {}, 'machine': {}, 'proxy': {},
                  'enb': {}, 'server': {}, 'contract': {}, 'builds': {}}
        return baseline.store_run(os.path.join(tmp.name, 'store'), 'next-transitional-22222222', 'box', '_det_idle',
                                  session, {'name': '_det_idle', 'passed': True, 'failure': None, 'expected_fail': None}, 0, common, {}, None, lambda s: None)

    def test_a_declared_state_log_is_kept_and_hashed(self):
        dest = self.stored(ALL)
        self.assertEqual(len(statelog.read(baseline.state_log_path(dest))), 2)
        with open(os.path.join(dest, 'manifest.json'), encoding='utf-8') as f:
            self.assertIn(baseline.STATE_GZ, json.load(f)['files'])

    def test_others_store_what_they_did(self):
        for profiles in (None, [p for p in ALL if p != 'state']):
            self.assertFalse(os.path.exists(baseline.state_log_path(self.stored(profiles))))


class Refusals(unittest.TestCase):
    def refused(self, *argv):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
            baseline.main(['capture', '_det_idle', *argv])
        self.assertEqual(e.exception.code, 2)
        return err.getvalue()

    def test_arguments(self):
        self.assertIn('needs --exe', self.refused('--binding', 'native'))
        self.assertIn('--undeclared is for', self.refused('--exe', 'x.exe', '--undeclared', 'draw'))
        self.assertIn('invalid choice', self.refused('--exe', 'x.exe', '--binding', 'native', '--undeclared', 'sound'))
        self.assertIn('invalid choice', self.refused('--exe', 'x.exe', '--binding', 'native', '--undeclared', 'core'))


if __name__ == '__main__':
    unittest.main()
