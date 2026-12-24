"""capture --binding native (baseline.py): what a native run must declare before it is stored, its state log stored
gzipped and compared as the raw one, and the refusals."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import baseline  # noqa: E402
import statelog  # noqa: E402

ALL = sorted(baseline.STORED_LAYERS)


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

    def logs(self):
        self.write('state.jsonl', '{"f": 1}\n')
        self.write('audio.jsonl', '{"f": 1}\n')

    def test_the_layers_left_out_must_be_named(self):
        self.logs()
        self.contract([p for p in ALL if p != 'draw'])
        self.assertEqual(baseline.native_layers(self.dir, ['draw']),
                         ({'declared': [p for p in ALL if p != 'draw'], 'undeclared': ['draw']}, None))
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

    def test_a_declared_log_must_be_there(self):
        self.contract(ALL)
        self.write('audio.jsonl', 'x\n')
        self.assertIn('no state.jsonl', baseline.native_layers(self.dir)[1])
        self.write('state.jsonl', '')
        self.assertIn('no state.jsonl', baseline.native_layers(self.dir)[1])
        self.write('state.jsonl', 'x\n')
        self.write('audio.jsonl', '')
        self.assertIn('no audio.jsonl', baseline.native_layers(self.dir)[1])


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


if __name__ == '__main__':
    unittest.main()
