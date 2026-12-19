"""Unit tests for the output-files diff (outfiles.py, test plan C4, T2) on synthetic trees: no client is run.

    python -m unittest discover -s tools/harness -p "test_outfiles.py"
"""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import outfiles  # noqa: E402

PRISTINE_CHAT = b'\r\nLog Started at: Mon Nov 09 18:41:19 2026\r\n  (5):18:41:19  hello\r\n'


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


class Trees(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def d(self, *p):
        return os.path.join(self.tmp, *p)

    # an instance as clientrun.Inst lays it out: base\release, base\Data\client\{ini,output}, base\.pristine
    def instance(self, name='inst', extra=None):
        base = self.d(name)
        files = {'release/chat.log': PRISTINE_CHAT, 'release/tutorial.dat': b'tut',
                 'release/Mss32.dll': b'mss', 'Data/client/ini/auth.ini': b'[auth]\n',
                 'Data/client/output/login.ini': b'[Login]\nName=old\n', 'Data/client/output/cam-1.ini': b'cam\n'}
        files.update(extra or {})
        man = {}
        for rel, data in files.items():
            write(os.path.join(base, *rel.split('/')), data)
            man[rel.lower()] = {'rel': rel, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                                'mtime_ns': 0}
        write(os.path.join(base, '.pristine', 'manifest.json'), json.dumps({'files': man, 'dirs': []}).encode())
        return base

    def retail_run(self, run, login=b'[Login]\nName=karen\n', chat_add=b'\r\nLog Started at: Tue Dec 01 10:00:00 2026'
                   b'\r\n  (5):10:00:01  hi\r\n', log=b'LOGIN:INF: 03/16/04 12:00:21:Got the avatar list packet.\n'):
        base = self.instance('inst-' + run)
        write(os.path.join(base, 'release', 'enb_client.log'), log)
        with open(os.path.join(base, 'release', 'chat.log'), 'ab') as f:
            f.write(chat_add)
        write(os.path.join(base, 'Data', 'client', 'output', 'login.ini'), login)
        write(os.path.join(base, 'release', 'authlogin.log'), b'third party\n')
        write(os.path.join(base, 'release', 'client.exe'), b'MZ')
        write(os.path.join(base, 'Data', 'client', 'ini', 'auth.ini'), b'[auth]\nrewritten\n')
        write(os.path.join(base, '.user_roots.json'), b'{}')
        os.makedirs(self.d(run))
        return outfiles.snapshot(self.d(run), instance_base=base)

    def next_run(self, run, login=b'[Login]\nName=karen\n', chat=b'\r\nLog Started at: Tue Dec 01 10:00:00 2026'
                 b'\r\n  (5):10:00:01  hi\r\n', log=b'LOGIN:INF: 03/16/04 12:00:21:Got the avatar list packet.\n',
                 extra=None):
        out = self.d(run)
        user, temp = os.path.join(out, 'user'), os.path.join(out, 'temp')
        write(os.path.join(user, 'settings', 'login.ini'), login)
        write(os.path.join(user, 'settings', 'Chat Logs', 'chat.log'), chat)
        write(os.path.join(user, 'logs', 'enb_client.log'), log)
        for rel, data in (extra or {}).items():
            write(os.path.join(user, *rel.split('/')), data)
        os.makedirs(temp, exist_ok=True)
        base = self.instance('inst-' + run)
        write(os.path.join(base, 'release', 'authlogin.log'), b'third party\n')
        return outfiles.snapshot(out, user_root=user, temp_root=temp, instance_base=base)


class Mapping(unittest.TestCase):
    def test_user_logical(self):
        m = outfiles.user_logical
        self.assertEqual(m('settings/login.ini')[0], 'data:client\\output\\login.ini')
        self.assertEqual(m('settings/Chat Logs/chat.log')[0], 'exe:chat.log')
        self.assertEqual(m('settings/Screenshots/ScreenShot01.bmp')[0], 'data:client\\output\\ScreenShot01.bmp')
        self.assertEqual(m('settings/Screenshots/Movie1.AVI')[0], 'exe:Movie1.AVI')
        self.assertEqual(m('settings/tutorial.dat')[0], 'exe:tutorial.dat')
        self.assertEqual(m('settings/startup.arg')[0], 'data:client\\output\\startup.arg')
        self.assertEqual(m('logs/enb_client.log')[0], 'exe:enb_client.log')
        self.assertEqual(m('crashes/crash-001.txt')[0], 'exe:_except.txt')
        self.assertEqual(m('cache/data/client/output/a.pld')[0], 'data:client\\output\\a.pld')
        self.assertIsNone(m('settings/hidden_avatars.ini')[0])
        self.assertIsNone(m('logs/enb_client.1.log')[0])
        loc, note = m('data/exe/odd.txt')
        self.assertEqual(loc, 'exe:odd.txt')
        self.assertIn('FINDING', note)
        self.assertIsNone(m('elsewhere/x.bin')[0])

    def test_instance_logical(self):
        self.assertEqual(outfiles.instance_logical('release/chat.log'), 'exe:chat.log')
        self.assertEqual(outfiles.instance_logical('Data/client/output/login.ini'), 'data:client\\output\\login.ini')

    def test_leaf(self):
        self.assertEqual(outfiles.leaf('data:client\\output\\Login.INI'), 'login.ini')
        self.assertEqual(outfiles.leaf('exe:chat.log'), 'chat.log')


class RetailPristine(Trees):
    def test_only_written_or_changed_files_count(self):
        got = self.retail_run('r1')
        by = {r['rel']: r for r in got['files']}
        self.assertEqual(set(by), {'release/enb_client.log', 'release/chat.log', 'Data/client/output/login.ini'})
        self.assertEqual(by['release/enb_client.log']['status'], 'new')
        self.assertEqual(by['Data/client/output/login.ini']['status'], 'changed')
        self.assertEqual(by['release/chat.log']['status'], 'appended')
        self.assertEqual(by['release/chat.log']['pristine_size'], len(PRISTINE_CHAT))
        # cam-1.ini, tutorial.dat, Mss32.dll: unchanged, not listed; the copies kept in the run folder
        self.assertTrue(os.path.isfile(self.d('r1', 'outfiles', 'instance', 'release', 'chat.log')))
        rec = read_json(self.d('r1', 'outfiles.json'))
        self.assertEqual(rec['mode'], 'instance')
        self.assertNotIn('path', rec['files'][0])

    def test_authlogin_and_harness_files_excluded_and_listed(self):
        got = self.retail_run('r1')
        ex = {e['rel']: e['reason'] for e in got['excluded']}
        self.assertIn('release/authlogin.log', ex)
        self.assertIn('C-PRC-8', ex['release/authlogin.log'])
        self.assertIn('release/client.exe', ex)
        self.assertIn('Data/client/ini/auth.ini', ex)
        self.assertIn('.user_roots.json', ex)
        self.assertNotIn('release/authlogin.log', {r['rel'] for r in got['files']})

    def test_removed_file_listed(self):
        base = self.instance()
        os.remove(os.path.join(base, 'release', 'tutorial.dat'))
        _, _, deleted, _ = outfiles.collect_instance(base)
        self.assertEqual([d['rel'] for d in deleted], ['release/tutorial.dat'])
        self.assertIn('tutorial: fresh', deleted[0]['note'])

    def test_no_pristine(self):
        os.makedirs(self.d('bare', 'release'))
        files, _, _, notes = outfiles.collect_instance(self.d('bare'))
        self.assertEqual(files, [])
        self.assertIn('no pristine snapshot', notes[0])

    def test_exe_dll_overlay_excluded(self):
        base = self.instance()
        write(os.path.join(base, 'release', 'enb_vfs.dll'), b'dll')
        files, ex, _, _ = outfiles.collect_instance(base, exe_dlls=['enb_vfs.dll'])
        self.assertEqual(files, [])
        self.assertEqual(ex[0]['rel'], 'release/enb_vfs.dll')


class Within(Trees):
    def test_same(self):
        self.retail_run('r1')
        self.retail_run('r2')
        v, rows, text = outfiles.compare(self.d('r1'), self.d('r2'))
        self.assertEqual(v, 'SAME', text)
        self.assertIn('within', text)
        self.assertIn('excluded: instance:release/authlogin.log', text)

    def test_diff_first_line(self):
        self.next_run('n1')
        self.next_run('n2', login=b'[Login]\nName=other\n', extra={'settings/shortcut.ini': b'x'})
        v, rows, text = outfiles.compare(self.d('n1'), self.d('n2'))
        self.assertEqual(v, 'DIFF')
        st = {r['key']: r for r in rows}
        self.assertEqual(st['user:settings/login.ini']['status'], 'DIFF')
        self.assertIn("line 2: A 'Name=karen' / B 'Name=other'", st['user:settings/login.ini']['text'])
        self.assertEqual(st['user:settings/shortcut.ini']['status'], 'ONLY-B')

    def test_timestamps_normalised_and_said(self):
        self.next_run('n1')
        self.next_run('n2', log=b'LOGIN:INF: 12/18/26 09:10:11:Got the avatar list packet.\n')
        v, rows, text = outfiles.compare(self.d('n1'), self.d('n2'))
        self.assertEqual(v, 'SAME', text)
        row = next(r for r in rows if r['key'] == 'user:logs/enb_client.log')
        self.assertEqual(row['status'], 'SAME*')
        self.assertIn('normalised', row['text'])

    def test_binary_diff(self):
        self.next_run('n1', extra={'cache/data/client/output/a.pld': b'\0\1\2'})
        self.next_run('n2', extra={'cache/data/client/output/a.pld': b'\0\1\3'})
        _, rows, _ = outfiles.compare(self.d('n1'), self.d('n2'))
        row = next(r for r in rows if r['key'].endswith('a.pld'))
        self.assertIn('offset 2', row['text'])

    def test_run_without_record_reads_roots(self):
        out = self.d('old')
        write(os.path.join(out, 'user', 'settings', 'login.ini'), b'a')
        got = outfiles.load(out)
        self.assertEqual(got['mode'], 'user_roots')
        self.assertIn('no outfiles.json', got['notes'][-1])
        with self.assertRaises(FileNotFoundError):
            outfiles.load(self.d('nothing'))


class Between(Trees):
    def test_leaf_matching_and_chat_append_known(self):
        self.next_run('n1')
        self.retail_run('r1')
        v, rows, text = outfiles.compare(self.d('n1'), self.d('r1'))
        self.assertIn('between', text)
        st = {r['key']: r for r in rows}
        self.assertEqual(st['login.ini']['status'], 'SAME')
        self.assertIn('user:settings/login.ini', st['login.ini']['text'])
        self.assertIn('instance:Data/client/output/login.ini', st['login.ini']['text'])
        self.assertEqual(st['enb_client.log']['status'], 'SAME')
        self.assertEqual(st['chat.log']['status'], 'KNOWN')
        self.assertIn('appended', st['chat.log']['text'])
        self.assertEqual(v, 'SAME', text)

    def test_chat_appended_content_differs(self):
        self.next_run('n1', chat=b'\r\nLog Started at: x\r\n  (5):10:00:01  other\r\n')
        self.retail_run('r1')
        v, rows, _ = outfiles.compare(self.d('n1'), self.d('r1'))
        self.assertEqual(next(r for r in rows if r['key'] == 'chat.log')['status'], 'DIFF')
        self.assertEqual(v, 'DIFF')

    def test_only_one_side_and_known_alone(self):
        self.next_run('n1', extra={'settings/hidden_avatars.ini': b'h', 'cache/data/client/mixfiles/a.th6': b't',
                                   'settings/Screenshots/ScreenShot01.bmp': b'BM'})
        self.retail_run('r1')
        v, rows, text = outfiles.compare(self.d('n1'), self.d('r1'))
        st = {r['key']: r['status'] for r in rows}
        self.assertEqual(st['user:settings/hidden_avatars.ini'], 'KNOWN')
        self.assertEqual(st['user:cache/data/client/mixfiles/a.th6'], 'KNOWN')
        self.assertEqual(st['screenshot01.bmp'], 'ONLY-A')
        self.assertEqual(v, 'DIFF')

    def test_retail_only_file_is_diff(self):
        self.next_run('n1')
        base = self.instance('inst-r1')
        write(os.path.join(base, 'Data', 'client', 'output', 'shortcut.ini'), b's')
        os.makedirs(self.d('r1'))
        outfiles.snapshot(self.d('r1'), instance_base=base)
        _, rows, _ = outfiles.compare(self.d('n1'), self.d('r1'))
        self.assertEqual(next(r for r in rows if r['key'] == 'shortcut.ini')['status'], 'ONLY-B')

    def test_ambiguous_leaf(self):
        self.next_run('n1', extra={'crashes/crash-001.txt': b'a', 'crashes/crash-002.txt': b'b'})
        self.retail_run('r1')
        _, rows, _ = outfiles.compare(self.d('n1'), self.d('r1'))
        self.assertEqual(next(r for r in rows if r['key'] == '_except.txt')['status'], 'AMBIGUOUS')

    def test_forced_mode_and_cli(self):
        self.retail_run('r1')
        self.retail_run('r2')
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = outfiles.main(['compare', self.d('r1'), self.d('r2'), '--between',
                                  '--json', self.d('rows.json')])
        self.assertEqual(code, 0, buf.getvalue())
        self.assertIn('between', buf.getvalue())
        self.assertEqual(read_json(self.d('rows.json'))['verdict'], 'SAME')
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(outfiles.main(['compare', self.d('r1'), self.d('none')]), 2)


class Exclusions(Trees):
    def test_enbtmp_excluded_and_reported(self):
        self.next_run('n1', extra={'settings/login.ini.1.2.enbtmp': b'x'})
        self.next_run('n2')
        _, _, text = outfiles.compare(self.d('n1'), self.d('n2'))
        self.assertIn('A excluded: user:settings/login.ini.1.2.enbtmp', text)
        self.assertIn('section 6', text)

    def test_summary_line(self):
        got = self.retail_run('r1')
        line = outfiles.summary_line(got)
        self.assertIn('3 instance', line)
        self.assertIn('excluded', line)


class E2eClose(Trees):
    """e2e.Session._record_outfiles, as close() calls it: the record written, a line noted; a failure noted only."""
    def fake(self, base, user=None):
        from types import SimpleNamespace
        notes = []
        out = self.d('run')
        os.makedirs(out, exist_ok=True)
        return SimpleNamespace(out=out, inst=SimpleNamespace(base=base, exe_dlls=[]), user_roots=(user, None),
                               no_restore=False, note=notes.append), notes

    def test_records(self):
        import e2e
        base = self.instance()
        write(os.path.join(base, 'release', 'enb_client.log'), b'x')
        s, notes = self.fake(base)
        e2e.Session._record_outfiles(s)
        self.assertTrue(os.path.isfile(os.path.join(s.out, 'outfiles.json')))
        self.assertIn('outfiles (C4): instance: 1 instance', notes[0])

    def test_failure_noted(self):
        import e2e
        s, notes = self.fake(self.d('inst'), user=self.d('run', 'missing-user', 'x'))
        os.makedirs(self.d('inst', 'release'))
        write(os.path.join(self.d('inst'), '.pristine', 'manifest.json'), b'not json')
        e2e.Session._record_outfiles(s)
        self.assertIn('outfiles (C4): not recorded', notes[0])


if __name__ == '__main__':
    unittest.main()
