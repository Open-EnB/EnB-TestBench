"""Unit tests for the output-files diff (outfiles.py, test plan C4, T2) on synthetic trees: no client is run.

    python -m unittest discover -s tools/harness -p "test_outfiles.py"
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import outfiles  # noqa: E402
import readonly  # noqa: E402

# the formats as the client writes them: ui_chat_panel.cpp ("\r\n\r\nLog Started at: %s\r\n" with asctime's own
# '\n'; "%s(%d):%2d:%2d:%2d  %s\r\n") and unknown_log.cpp ("%s: %s:" with "%m/%d/%y %H:%M:%S", then "\n")
PRISTINE_CHAT = b'\r\n\r\nLog Started at: Mon Nov  9 18:41:19 2026\n\r\n  (5):18:41:19  hello\r\n'
CHAT_ADD = b'\r\n\r\nLog Started at: Tue Mar 16 12:00:00 2004\n\r\n  (5):12: 0: 1  hi\r\n'
CHAT_ADD_LATER = b'\r\n\r\nLog Started at: Tue Mar 16 12:07:03 2004\n\r\n**(5):12: 7: 4  hi\r\n'
LOG = b'LOGIN:INF: 03/16/04 12:00:21:Got the avatar list packet.\n'
LOG_LATER = b'LOGIN:INF: 12/18/26 09:10:11:Got the avatar list packet.\n'


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def quiet(fn, *a):
    with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
        code = fn(*a)
    return code, out.getvalue(), err.getvalue()


class Trees(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def d(self, *p):
        return os.path.join(self.tmp, *p)

    # an instance as clientrun.Inst lays it out: base\release, base\Data\client\{ini,output}, base\.pristine
    dll = True      # the instance's copy holds authlogin.dll (retail's does); a test sets False for one that does not

    def instance(self, name='inst', extra=None):
        base = self.d(name)
        files = {'release/authlogin.dll': b'MZ'} if self.dll else {}
        files |= {'release/chat.log': PRISTINE_CHAT, 'release/tutorial.dat': b'tut',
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

    def retail_run(self, run, login=b'[Login]\nName=karen\n', chat_add=CHAT_ADD, log=LOG, det=True, extra=None):
        base = self.instance('inst-' + run)
        write(os.path.join(base, 'release', 'enb_client.log'), log)
        if chat_add:
            with open(os.path.join(base, 'release', 'chat.log'), 'ab') as f:
                f.write(chat_add)
        write(os.path.join(base, 'Data', 'client', 'output', 'login.ini'), login)
        write(os.path.join(base, 'release', 'authlogin.log'), b'third party\n')
        write(os.path.join(base, 'release', 'client.exe'), b'MZ')
        write(os.path.join(base, 'Data', 'client', 'ini', 'auth.ini'), b'[auth]\nrewritten\n')
        write(os.path.join(base, '.user_roots.json'), b'{}')
        for rel, data in (extra or {}).items():
            write(os.path.join(base, *rel.split('/')), data)
        os.makedirs(self.d(run))
        return outfiles.snapshot(self.d(run), instance_base=base, det=det)

    def next_run(self, run, login=b'[Login]\nName=karen\n', chat=CHAT_ADD, log=LOG, extra=None, temp_extra=None,
                 det=True, instance_extra=None):
        out = self.d(run)
        user, temp = os.path.join(out, 'user'), os.path.join(out, 'temp')
        write(os.path.join(user, 'settings', 'login.ini'), login)
        write(os.path.join(user, 'settings', 'Chat Logs', 'chat.log'), chat)
        write(os.path.join(user, 'logs', 'enb_client.log'), log)
        for rel, data in (extra or {}).items():
            write(os.path.join(user, *rel.split('/')), data)
        os.makedirs(temp, exist_ok=True)
        for rel, data in (temp_extra or {}).items():
            write(os.path.join(temp, *rel.split('/')), data)
        base = self.instance('inst-' + run)
        write(os.path.join(base, 'release', 'authlogin.log'), b'third party\n')
        for rel, act in (instance_extra or {}).items():
            if act is None:
                os.remove(os.path.join(base, *rel.split('/')))
            else:
                write(os.path.join(base, *rel.split('/')), act)
        return outfiles.snapshot(out, user_root=user, temp_root=temp, instance_base=base, det=det)

    def rows(self, a, b, **kw):
        v, rows, text = outfiles.compare(self.d(a), self.d(b), **kw)
        return v, {r['key']: r for r in rows}, text


class Mapping(unittest.TestCase):
    def test_user_logical(self):
        m = outfiles.user_logical
        self.assertEqual(m('settings/login.ini')[0], 'data:client\\output\\login.ini')
        self.assertEqual(m('settings/Chat Logs/chat.log')[0], 'exe:chat.log')
        self.assertEqual(m('settings/Screenshots/ScreenShot01.bmp')[0], 'data:client\\output\\ScreenShot01.bmp')
        self.assertEqual(m('settings/Screenshots/Frames12.TGA')[0], 'data:client\\output\\Frames12.TGA')
        self.assertEqual(m('settings/Screenshots/Movie1.AVI')[0], 'exe:Movie1.AVI')
        self.assertEqual(m('settings/tutorial.dat')[0], 'exe:tutorial.dat')
        self.assertEqual(m('settings/startup.arg')[0], 'data:client\\output\\startup.arg')
        self.assertEqual(m('logs/enb_client.log')[0], 'exe:enb_client.log')
        self.assertEqual(m('crashes/crash-001.txt')[0], 'exe:_except.txt')
        self.assertEqual(m('cache/data/client/output/a.pld'), ('data:client\\output\\a.pld', None))
        self.assertEqual(m('cache/data/client/mixfiles/global.th6')[1], outfiles.CACHE_SHARED_NOTE)
        self.assertEqual(m('cache/data/terrain/x.pld')[1], outfiles.CACHE_SHARED_NOTE)
        self.assertEqual(m('logs/connection/glog001/net-001.log'), ('abs:net-001.log', outfiles.CONN_NOTE))
        self.assertEqual(m('logs/connection/temp/net-002.log'), ('abs:net-002.log', outfiles.CONN_NOTE))
        self.assertEqual(m('settings/hidden_avatars.ini'), (None, outfiles.HIDDEN_NOTE))
        self.assertEqual(m('logs/enb_client.1.log'), (None, outfiles.ROTATION_NOTE))
        self.assertEqual(m('data/exe/odd.txt'), ('exe:odd.txt', outfiles.RULE11_NOTE))

    def test_user_logical_negative(self):
        """Paths the layout never produces are FINDINGs, never mapped or KNOWN."""
        m = outfiles.user_logical
        for rel in ('settings/Screenshots/notes.txt', 'settings/Screenshots/.bmp', 'settings/Screenshots/Movie.avi',
                    'settings/Screenshots/Movie1.avi\n', 'settings/sub/login.ini', 'settings/.ini',
                    'cache/exe/a.pld', 'cache/data/client/output/a.th6', 'cache/data/client/output/x.bin',
                    'cache/data/.pld', 'logs/connection/a.log', 'logs/connection/glog001/stray.txt',
                    'logs/connection/glog001/net.log', 'logs/connection/glog/net-001.log',
                    'logs/connection/glog001/sub/net-001.log', 'logs/enb_client.9.log', 'logs/other.log',
                    'crashes/crash.txt', 'data/abs/x', 'elsewhere/x.bin', 'top.txt'):
            loc, note = m(rel)
            self.assertIsNone(loc, rel)
            self.assertTrue(note.startswith(outfiles.FINDING_TAG), rel)
        self.assertEqual(m('logs/enb_vfs.log'), (None, outfiles.VFS_LOG_NOTE))
        self.assertEqual(m('logs/vfs_shadow.log'), (None, outfiles.SHADOW_NOTE))

    def test_instance_logical(self):
        self.assertEqual(outfiles.instance_logical('release/chat.log'), 'exe:chat.log')
        self.assertEqual(outfiles.instance_logical('Data/client/output/login.ini'), 'data:client\\output\\login.ini')
        self.assertIsNone(outfiles.instance_logical('stray.txt'))

    def test_leaf(self):
        self.assertEqual(outfiles.leaf('data:client\\output\\Login.INI'), 'login.ini')
        self.assertEqual(outfiles.leaf('exe:chat.log'), 'chat.log')


class Timestamps(unittest.TestCase):
    def test_exact_formats_only(self):
        n = outfiles.normalise
        self.assertEqual(n('exe:enb_client.log', LOG), n('exe:enb_client.log', LOG_LATER))
        # a date in a message body is not a timestamp
        body = b'LOGIN:INF: 03/16/04 12:00:21:sent 03/16/04 12:00:21\n'
        self.assertIn(b':sent 03/16/04 12:00:21', n('exe:enb_client.log', body)[0])
        self.assertEqual(n('exe:chat.log', CHAT_ADD)[0], n('exe:chat.log', CHAT_ADD_LATER)[0].replace(b'**', b'  '))
        self.assertEqual(n('exe:chat.log', CHAT_ADD)[1], 2)
        # anything but asctime after 'Log Started at: ' stays; the CR of the line is kept
        self.assertEqual(n('exe:chat.log', b'Log Started at: whatever\n\r\n')[1], 0)
        self.assertEqual(n('exe:chat.log', CHAT_ADD)[0].count(b'\r\n'), CHAT_ADD.count(b'\r\n'))
        self.assertEqual(n('data:client\\output\\login.ini', LOG)[1], 0)


class RetailPristine(Trees):
    def test_only_written_or_changed_files_count(self):
        got = self.retail_run('r1')
        by = {r['rel']: r for r in got['files']}
        self.assertEqual(set(by), {'release/enb_client.log', 'release/chat.log', 'Data/client/output/login.ini'})
        self.assertEqual(by['release/enb_client.log']['status'], 'new')
        self.assertEqual(by['Data/client/output/login.ini']['status'], 'changed')
        self.assertEqual(by['release/chat.log']['status'], 'appended')
        self.assertEqual(by['release/chat.log']['pristine_size'], len(PRISTINE_CHAT))
        self.assertTrue(os.path.isfile(self.d('r1', 'outfiles', 'instance', 'release', 'chat.log')))
        rec = read_json(self.d('r1', 'outfiles.json'))
        self.assertEqual(rec['mode'], 'instance')
        self.assertTrue(rec['instance_read'])
        self.assertTrue(rec['det'])
        self.assertNotIn('path', rec['files'][0])

    def test_no_host_path_in_the_record(self):
        self.retail_run('r1')
        self.next_run('n1')
        for run in ('r1', 'n1'):
            with open(self.d(run, 'outfiles.json'), encoding='utf-8') as f:
                text = f.read()
            self.assertNotIn(self.tmp, text)
            self.assertNotIn(self.tmp.replace('\\', '\\\\'), text)
            self.assertEqual(read_json(self.d(run, 'outfiles.json'))['roots']['instance'], True)

    def test_authlogin_and_harness_files_excluded_and_listed(self):
        got = self.retail_run('r1')
        ex = {e['rel']: e['reason'] for e in got['excluded']}
        self.assertIn('C-PRC-8', ex['release/authlogin.log'])
        self.assertIn('release/client.exe', ex)
        self.assertIn('Data/client/ini/auth.ini', ex)
        self.assertIn('.user_roots.json', ex)
        self.assertNotIn('release/authlogin.log', {r['rel'] for r in got['files']})

    def test_other_base_level_file_is_a_finding(self):
        got = self.retail_run('r1', extra={'stray.txt': b'x'})
        r = next(r for r in got['files'] if r['rel'] == 'stray.txt')
        self.assertTrue(outfiles.is_finding(r))
        self.assertIn('FINDING 1: instance:stray.txt', outfiles.summary_line(got))

    def test_removed_file_listed(self):
        base = self.instance()
        os.remove(os.path.join(base, 'release', 'tutorial.dat'))
        os.remove(os.path.join(base, 'Data', 'client', 'output', 'cam-1.ini'))
        _, _, deleted, _, read = outfiles.collect_instance(base)
        self.assertTrue(read)
        by = {d['rel']: d for d in deleted}
        self.assertIn('tutorial: fresh', by['release/tutorial.dat']['note'])
        self.assertIsNone(by['Data/client/output/cam-1.ini']['note'])

    def test_no_pristine(self):
        os.makedirs(self.d('bare', 'release'))
        files, _, _, notes, read = outfiles.collect_instance(self.d('bare'))
        self.assertEqual(files, [])
        self.assertFalse(read)
        self.assertIn('no pristine snapshot', notes[0])
        self.assertNotIn(self.tmp, notes[0])

    def test_exe_dll_overlay_excluded(self):
        base = self.instance()
        write(os.path.join(base, 'release', 'enb_vfs.dll'), b'dll')
        files, ex, _, _, _ = outfiles.collect_instance(base, exe_dlls=['enb_vfs.dll'])
        self.assertEqual(files, [])
        self.assertEqual(ex[0]['rel'], 'release/enb_vfs.dll')

    def test_exe_dll_overlay_read_from_its_record(self):
        """collect by hand (no exe_dlls passed): the instance's .exe_dlls.json names the overlay."""
        base = self.instance()
        write(os.path.join(base, 'release', 'enb_vfs.dll'), b'dll')
        write(os.path.join(base, '.exe_dlls.json'), json.dumps({'exe': 'x', 'dlls': ['enb_vfs.dll']}).encode())
        files, ex, _, _, _ = outfiles.collect_instance(base)
        self.assertEqual(files, [])
        self.assertEqual({e['rel'] for e in ex}, {'release/enb_vfs.dll', '.exe_dlls.json'})

    def test_appended_needs_a_non_empty_pristine_file(self):
        base = self.instance(extra={'release/empty.log': b''})
        write(os.path.join(base, 'release', 'empty.log'), b'now\n')
        files, _, _, _, _ = outfiles.collect_instance(base)
        self.assertEqual(files[0]['status'], 'changed')
        self.assertNotIn('pristine_size', files[0])

    @unittest.skipUnless(os.name == 'nt', 'junctions are Windows')
    def test_junction_not_entered(self):
        base = self.instance()
        shared = self.d('shared', 'mixfiles')
        write(os.path.join(shared, 'x.th6'), b't')
        link = os.path.join(base, 'Data', 'client', 'mixfiles')
        r = subprocess.run(['cmd', '/c', 'mklink', '/J', link, shared], capture_output=True)
        if r.returncode:
            self.skipTest('mklink /J refused')
        try:
            files, _, _, _, _ = outfiles.collect_instance(base)
            self.assertEqual(files, [])
        finally:
            os.rmdir(link)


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
        v, st, _ = self.rows('n1', 'n2')
        self.assertEqual(v, 'DIFF')
        self.assertEqual(st['user:settings/login.ini']['status'], 'DIFF')
        self.assertIn("line 2: A 'Name=karen' / B 'Name=other'", st['user:settings/login.ini']['text'])
        self.assertEqual(st['user:settings/shortcut.ini']['status'], 'ONLY-B')

    def test_timestamps_exact_by_default(self):
        self.next_run('n1')
        self.next_run('n2', log=LOG_LATER)
        v, st, _ = self.rows('n1', 'n2')
        self.assertEqual(v, 'DIFF')
        self.assertEqual(st['user:logs/enb_client.log']['status'], 'DIFF')

    def test_normalise_refused_for_det_runs(self):
        self.next_run('n1')
        self.next_run('n2', log=LOG_LATER)
        v, st, text = self.rows('n1', 'n2', normalise_ts=True)
        self.assertEqual(v, 'DIFF')
        self.assertIn('--normalise-timestamps refused', text)

    def test_normalise_refused_when_det_not_known(self):
        self.next_run('n1', det=None)
        self.next_run('n2', det=False, log=LOG_LATER)
        v, _, text = self.rows('n1', 'n2', normalise_ts=True)
        self.assertEqual(v, 'DIFF')
        self.assertIn('run A --det or not known', text)

    def test_normalise_for_runs_without_det(self):
        self.next_run('n1', det=False)
        self.next_run('n2', det=False, log=LOG_LATER, chat=CHAT_ADD_LATER.replace(b'**', b'  '))
        v, st, text = self.rows('n1', 'n2', normalise_ts=True)
        self.assertEqual(v, 'SAME', text)
        self.assertEqual(st['user:logs/enb_client.log']['status'], 'SAME*')
        self.assertIn('--normalise-timestamps', st['user:logs/enb_client.log']['text'])
        self.assertEqual(st['user:settings/Chat Logs/chat.log']['status'], 'SAME*')

    def test_normalise_keeps_the_panel_flag(self):
        """'  ' (active panel) and '**' (inactive) are not timestamps: a change between them stays DIFF."""
        self.next_run('n1', det=False)
        self.next_run('n2', det=False, chat=CHAT_ADD_LATER)
        _, st, _ = self.rows('n1', 'n2', normalise_ts=True)
        self.assertEqual(st['user:settings/Chat Logs/chat.log']['status'], 'DIFF')

    def test_binary_diff(self):
        self.next_run('n1', extra={'cache/data/client/output/a.pld': b'\0\1\2'})
        self.next_run('n2', extra={'cache/data/client/output/a.pld': b'\0\1\3'})
        _, st, _ = self.rows('n1', 'n2')
        self.assertIn('offset 2', st['user:cache/data/client/output/a.pld']['text'])

    def test_rule11_finding_even_when_same(self):
        self.next_run('n1', extra={'data/exe/odd.txt': b'x'})
        self.next_run('n2', extra={'data/exe/odd.txt': b'x'})
        v, st, text = self.rows('n1', 'n2')
        self.assertEqual(st['user:data/exe/odd.txt']['status'], 'FINDING')
        self.assertIn('rule 11', st['user:data/exe/odd.txt']['text'])
        self.assertIn('[content: SAME]', st['user:data/exe/odd.txt']['text'])
        self.assertEqual(v, 'DIFF')

    def test_temp_leftover_is_a_finding(self):
        self.next_run('n1', temp_extra={'shd0001.tmp': b'x'})
        self.next_run('n2', temp_extra={'shd0001.tmp': b'x'})
        v, st, _ = self.rows('n1', 'n2')
        self.assertEqual(st['temp:shd0001.tmp']['status'], 'FINDING')
        self.assertEqual(v, 'DIFF')

    def test_removed_in_both_runs_flagged_unless_harness(self):
        self.next_run('n1', instance_extra={'Data/client/output/cam-1.ini': None, 'release/tutorial.dat': None})
        self.next_run('n2', instance_extra={'Data/client/output/cam-1.ini': None, 'release/tutorial.dat': None})
        v, st, text = self.rows('n1', 'n2')
        self.assertEqual(st['instance:Data/client/output/cam-1.ini']['status'], 'REMOVED')
        self.assertNotIn('instance:release/tutorial.dat', st)
        self.assertIn("removed: instance:release/tutorial.dat (e2e's 'tutorial: fresh'", text)
        self.assertEqual(v, 'DIFF')

    def test_run_without_record_is_not_comparable(self):
        for run in ('old1', 'old2'):
            write(self.d(run, 'user', 'settings', 'login.ini'), b'a')
        got = outfiles.load(self.d('old1'))
        self.assertEqual(got['mode'], 'user_roots')
        self.assertIn('no outfiles.json', got['notes'][-1])
        v, _, text = outfiles.compare(self.d('old1'), self.d('old2'))
        self.assertEqual(v, 'NOT COMPARABLE')
        self.assertIn("A NOT COMPARABLE: the instance's files not read", text)
        with self.assertRaises(FileNotFoundError):
            outfiles.load(self.d('nothing'))

    def test_no_pristine_is_not_comparable(self):
        for run in ('a', 'b'):
            os.makedirs(self.d('inst-' + run, 'release'))
            os.makedirs(self.d(run))
            outfiles.snapshot(self.d(run), instance_base=self.d('inst-' + run), det=True)
        self.assertEqual(outfiles.compare(self.d('a'), self.d('b'))[0], 'NOT COMPARABLE')
        code, _, _ = quiet(outfiles.main, ['compare', self.d('a'), self.d('b')])
        self.assertEqual(code, 2)

    def test_nothing_compared(self):
        for run in ('a', 'b'):
            base = self.instance('inst-' + run)
            os.makedirs(self.d(run))
            outfiles.snapshot(self.d(run), instance_base=base, det=True)
        v, rows, text = outfiles.compare(self.d('a'), self.d('b'))
        self.assertEqual((v, rows), ('NOTHING COMPARED', []))
        self.assertIn('NOTHING COMPARED (0 files', text)
        self.assertEqual(quiet(outfiles.main, ['compare', self.d('a'), self.d('b')])[0], 2)

    def test_recorded_bytes_survive_a_later_run_in_the_same_root(self):
        """--no-restore carries run 1's user root into run 2: run 1's record keeps its own copies."""
        self.next_run('n1')
        write(self.d('n1', 'user', 'settings', 'login.ini'), b'[Login]\nName=run2\n')
        self.next_run('n2')
        v, _, text = outfiles.compare(self.d('n1'), self.d('n2'))
        self.assertEqual(v, 'SAME', text)
        self.assertTrue(os.path.isfile(self.d('n1', 'outfiles', 'user', 'settings', 'login.ini')))

    def test_tampered_copy_is_unreadable(self):
        self.next_run('n1')
        self.next_run('n2')
        write(self.d('n1', 'outfiles', 'user', 'settings', 'login.ini'), b'changed')
        code, _, err = quiet(outfiles.main, ['compare', self.d('n1'), self.d('n2')])
        self.assertEqual(code, 2)
        self.assertIn('not the bytes recorded', err)

    def test_bad_records_exit_2(self):
        self.next_run('n1')
        os.makedirs(self.d('bad'))
        write(self.d('bad', 'outfiles.json'), b'{not json')
        self.assertEqual(quiet(outfiles.main, ['compare', self.d('n1'), self.d('bad')])[0], 2)
        write(self.d('bad', 'outfiles.json'), json.dumps({'schema': 1, 'files': []}).encode())
        code, _, err = quiet(outfiles.main, ['compare', self.d('n1'), self.d('bad')])
        self.assertEqual(code, 2)
        self.assertIn('schema 1', err)
        write(self.d('bad', 'outfiles.json'), json.dumps({'schema': outfiles.SCHEMA, 'files': [{}]}).encode())
        self.assertEqual(quiet(outfiles.main, ['compare', self.d('n1'), self.d('bad')])[0], 2)


class Between(Trees):
    def test_leaf_matching_and_chat_append_known(self):
        self.next_run('n1')
        self.retail_run('r1')
        v, st, text = self.rows('n1', 'r1')
        self.assertIn('between', text)
        self.assertEqual(st['login.ini']['status'], 'SAME')
        self.assertIn('user:settings/login.ini', st['login.ini']['text'])
        self.assertIn('instance:Data/client/output/login.ini', st['login.ini']['text'])
        self.assertEqual(st['enb_client.log']['status'], 'SAME')
        self.assertEqual(st['chat.log']['status'], 'KNOWN')
        self.assertIn('appended', st['chat.log']['text'])
        self.assertEqual(v, 'SAME', text)

    def test_chat_appended_content_differs(self):
        self.next_run('n1', chat=CHAT_ADD.replace(b'hi', b'other'))
        self.retail_run('r1')
        v, st, _ = self.rows('n1', 'r1')
        self.assertEqual(st['chat.log']['status'], 'DIFF')
        self.assertEqual(v, 'DIFF')

    def test_ini_missing_its_pristine_prefix_stays_diff(self):
        """Only chat.log is compared on its appended part: an ini retail grew from its old content, against one
        that holds the new keys alone, is a DIFF."""
        old = b'[Login]\nName=old\n'
        self.next_run('n1', login=b'Extra=1\n')
        self.retail_run('r1', login=old + b'Extra=1\n')
        got = outfiles.load(self.d('r1'))
        self.assertEqual(next(r for r in got['files'] if r['rel'].endswith('login.ini'))['status'], 'appended')
        v, st, _ = self.rows('n1', 'r1')
        self.assertEqual(st['login.ini']['status'], 'DIFF')
        self.assertEqual(v, 'DIFF')

    def test_timestamps_exact_between_det_runs(self):
        self.next_run('n1', log=LOG_LATER)
        self.retail_run('r1')
        v, st, _ = self.rows('n1', 'r1', normalise_ts=True)
        self.assertEqual(st['enb_client.log']['status'], 'DIFF')
        self.assertEqual(v, 'DIFF')

    def test_only_one_side_and_known_alone(self):
        self.next_run('n1', extra={'settings/hidden_avatars.ini': b'h', 'cache/data/client/mixfiles/a.th6': b't',
                                   'settings/Screenshots/ScreenShot01.bmp': b'BM',
                                   'logs/connection/glog001/net-001.log': b'c'})
        self.retail_run('r1')
        v, st, _ = self.rows('n1', 'r1')
        self.assertEqual(st['user:settings/hidden_avatars.ini']['status'], 'KNOWN')
        self.assertEqual(st['user:cache/data/client/mixfiles/a.th6']['status'], 'KNOWN')
        self.assertEqual(st['user:logs/connection/glog001/net-001.log']['status'], 'KNOWN')
        self.assertEqual(st['screenshot01.bmp']['status'], 'ONLY-A')
        self.assertEqual(v, 'DIFF')

    def test_findings_fail_between(self):
        self.next_run('n1', extra={'data/exe/odd.txt': b'x', 'logs/enb_vfs.log': b'v', 'cache/exe/x.pld': b'p'},
                      temp_extra={'t.tmp': b't'})
        self.retail_run('r1', extra={'release/odd.txt': b'x'})
        v, st, _ = self.rows('n1', 'r1')
        self.assertEqual(st['odd.txt']['status'], 'FINDING')          # matched by leaf, SAME bytes: still a finding
        self.assertIn('[content: SAME: A user:data/exe/odd.txt', st['odd.txt']['text'])
        self.assertEqual(st['user:logs/enb_vfs.log']['status'], 'FINDING')
        self.assertEqual(st['user:cache/exe/x.pld']['status'], 'FINDING')
        self.assertEqual(st['temp:t.tmp']['status'], 'FINDING')
        self.assertEqual(v, 'DIFF')

    def test_both_logical_locations_shown_when_they_differ(self):
        self.next_run('n1', extra={'settings/Screenshots/ScreenShot01.bmp': b'BM'})
        self.retail_run('r1', extra={'release/ScreenShot01.bmp': b'BM'})
        _, st, _ = self.rows('n1', 'r1')
        self.assertIn('A data:client\\output\\ScreenShot01.bmp, B exe:ScreenShot01.bmp', st['screenshot01.bmp']['text'])

    def test_unexpected_removal_reported(self):
        self.next_run('n1', instance_extra={'Data/client/output/cam-1.ini': None, 'release/tutorial.dat': None})
        self.retail_run('r1')
        v, st, _ = self.rows('n1', 'r1')
        self.assertEqual(st['instance:Data/client/output/cam-1.ini']['status'], 'REMOVED')
        self.assertNotIn('instance:release/tutorial.dat', st)
        self.assertEqual(v, 'DIFF')

    def test_retail_only_file_is_diff(self):
        self.next_run('n1')
        self.retail_run('r1', extra={'Data/client/output/shortcut.ini': b's'})
        _, st, _ = self.rows('n1', 'r1')
        self.assertEqual(st['shortcut.ini']['status'], 'ONLY-B')

    def test_ambiguous_leaf(self):
        self.next_run('n1', extra={'crashes/crash-001.txt': b'a', 'crashes/crash-002.txt': b'b'})
        self.retail_run('r1')
        _, st, _ = self.rows('n1', 'r1')
        self.assertEqual(st['_except.txt']['status'], 'AMBIGUOUS')

    def test_forced_mode_and_cli(self):
        self.retail_run('r1')
        self.retail_run('r2')
        code, out, _ = quiet(outfiles.main, ['compare', self.d('r1'), self.d('r2'), '--between',
                                             '--json', self.d('rows.json')])
        self.assertEqual(code, 0, out)
        self.assertIn('between', out)
        self.assertEqual(read_json(self.d('rows.json'))['verdict'], 'SAME')
        self.assertEqual(quiet(outfiles.main, ['compare', self.d('r1'), self.d('none')])[0], 2)


class Exclusions(Trees):
    def test_enbtmp_excluded_and_reported(self):
        self.next_run('n1', extra={'settings/login.ini.1.2.enbtmp': b'x'})
        self.next_run('n2')
        _, _, text = outfiles.compare(self.d('n1'), self.d('n2'))
        self.assertIn('A excluded: user:settings/login.ini.1.2.enbtmp', text)
        self.assertIn('section 6', text)

    def test_enb_lock_in_settings_base_excluded(self):
        """C-PRC-5: ENB_USER_ROOT's settings\\enb.lock (the client's own output file) is excluded and listed, never a
        file or a FINDING; the compare is SAME with and without it."""
        self.next_run('n1', extra={'settings/enb.lock': b''})
        self.next_run('n2')
        got = outfiles.load(self.d('n1'))
        self.assertIn('settings/enb.lock', [e['rel'] for e in got['excluded']])
        self.assertEqual([f for f in got['files'] if f['rel'].lower().endswith('enb.lock')], [])
        self.assertIn(outfiles.LOCK_REASON, [e['reason'] for e in got['excluded']])
        v, _, text = outfiles.compare(self.d('n1'), self.d('n2'))
        self.assertEqual(v, 'SAME', text)
        self.assertIn('A excluded: user:settings/enb.lock', text)

    def test_enb_lock_elsewhere_still_a_finding(self):
        """Only that file name in that place: any other enb.lock is listed and a FINDING (and so is a differing
        neighbour), and an instance's own enb.lock is an instance write like any other."""
        for rel in ('settings/sub/enb.lock', 'logs/enb.lock', 'enb.lock', 'settings/enb.lock.bak',
                    'settings/enb.locks', 'cache/enb.lock'):
            self.next_run('n1', extra={rel: b''})
            got = outfiles.load(self.d('n1'))
            row = [f for f in got['files'] if f['rel'] == rel]
            self.assertEqual(len(row), 1, rel)
            self.assertTrue(outfiles.is_finding(row[0]), rel)
            self.assertNotIn(rel, [e['rel'] for e in got['excluded']])
            shutil.rmtree(self.d('n1'))
        self.next_run('n3', instance_extra={'release/enb.lock': b''})
        got = outfiles.load(self.d('n3'))
        self.assertIn('release/enb.lock', [f['rel'] for f in got['files'] if f['root'] == 'instance'])
        self.assertTrue(any(f['rel'] == 'release/enb.lock' and outfiles.is_finding(f) for f in got['files']))

    def test_summary_line(self):
        got = self.retail_run('r1')
        line = outfiles.summary_line(got)
        self.assertIn('3 instance', line)
        self.assertIn('excluded', line)
        self.assertNotIn('FINDING', line)

    def test_summary_line_names_findings_and_removals(self):
        got = self.next_run('n1', extra={'data/exe/odd.txt': b'x'}, temp_extra={'t.tmp': b't'},
                            instance_extra={'Data/client/output/cam-1.ini': None})
        line = outfiles.summary_line(got)
        self.assertIn('FINDING 2: user:data/exe/odd.txt, temp:t.tmp', line)
        self.assertIn('REMOVED (not by the harness) 1: instance:Data/client/output/cam-1.ini', line)
        self.assertNotIn(self.tmp, line)

    def test_temp_root_without_user_root(self):
        write(self.d('t', 'x.tmp'), b'x')
        got = outfiles.collect(temp_root=self.d('t'))
        self.assertEqual(got['mode'], 'user_roots')
        self.assertEqual([r['rel'] for r in got['files']], ['x.tmp'])


class E2eClose(Trees):
    """e2e.Session._record_outfiles, as close() calls it: the record written, a line noted; a failure noted only."""
    def fake(self, base, user=None):
        from types import SimpleNamespace
        notes = []
        out = self.d('run')
        os.makedirs(out, exist_ok=True)
        return SimpleNamespace(out=out, inst=SimpleNamespace(base=base, exe_dlls=[]), user_roots=(user, None),
                               no_restore=False, args=SimpleNamespace(det=True), note=notes.append), notes

    def test_records(self):
        import e2e
        base = self.instance()
        write(os.path.join(base, 'release', 'enb_client.log'), b'x')
        s, notes = self.fake(base)
        e2e.Session._record_outfiles(s)
        self.assertTrue(read_json(os.path.join(s.out, 'outfiles.json'))['det'])
        self.assertIn('outfiles (C4): instance: 1 instance', notes[0])

    def test_failure_noted(self):
        import e2e
        s, notes = self.fake(self.d('inst'), user=self.d('run', 'missing-user', 'x'))
        os.makedirs(self.d('inst', 'release'))
        write(os.path.join(self.d('inst'), '.pristine', 'manifest.json'), b'not json')
        e2e.Session._record_outfiles(s)
        self.assertIn('outfiles (C4): not recorded', notes[0])


class Round2(Trees):
    """Gemini's second review of #84."""
    def test_instance_leak_under_user_roots_fails_both_modes(self):
        for rel, data in (('Data/client/output/login.ini', b'[Login]\nName=karen\n'),
                          ('release/enb_client.log', LOG)):
            with self.subTest(rel=rel):
                tag = rel.split('/')[-1].split('.')[0]
                got = self.next_run('n1' + tag, instance_extra={rel: data})
                self.next_run('n2' + tag, instance_extra={rel: data})
                self.retail_run('r' + tag)
                leak = next(r for r in got['files'] if r['root'] == 'instance')
                self.assertTrue(outfiles.is_finding(leak))
                self.assertIn('C-PRC-8', leak['note'])
                self.assertIn(f'FINDING 1: instance:{rel}', outfiles.summary_line(got))
                v, st, _ = self.rows('n1' + tag, 'n2' + tag)
                self.assertEqual(st[f'instance:{rel}']['status'], 'FINDING')
                self.assertIn('[content: SAME', st[f'instance:{rel}']['text'])
                self.assertEqual(v, 'DIFF')
                v, rows, _ = outfiles.compare(self.d('n1' + tag), self.d('r' + tag))
                self.assertIn('FINDING', [r['status'] for r in rows])
                self.assertEqual(v, 'DIFF')

    def test_authlogin_log_without_the_dll_is_a_finding(self):
        """C-PRC-8: the exclusion needs release\\authlogin.dll in the instance's copy; without it the write is listed
        and a FINDING (instance_leaks), for a client under the user roots and for one that writes in place."""
        self.dll = False
        got = self.next_run('n1')
        self.assertNotIn('release/authlogin.log', {e['rel'] for e in got['excluded']})
        rows = [r for r in got['files'] if r['rel'] == 'release/authlogin.log']
        self.assertEqual(len(rows), 1)
        self.assertTrue(outfiles.is_finding(rows[0]))
        self.assertEqual(readonly.instance_leaks(self.d('n1')), ['instance:release/authlogin.log'])
        got = self.retail_run('r1')
        self.assertNotIn('release/authlogin.log', {e['rel'] for e in got['excluded']})
        self.assertIn('release/authlogin.log', {r['rel'] for r in got['files']})
        self.next_run('n2')
        v, _, _ = outfiles.compare(self.d('n1'), self.d('n2'))
        self.assertEqual(v, 'DIFF')

    def test_authlogin_log_with_the_dll_is_excluded_and_no_leak(self):
        self.assertTrue(self.dll)
        self.next_run('n1')
        self.assertEqual(readonly.instance_leaks(self.d('n1')), [])
        got = outfiles.load(self.d('n1'))
        self.assertIn('release/authlogin.log', {e['rel'] for e in got['excluded']})
        self.assertNotIn('release/authlogin.log', {r['rel'] for r in got['files']})

    def test_authlogin_under_user_roots_is_no_leak(self):
        got = self.next_run('n1')
        self.assertFalse([r for r in got['files'] if r['root'] == 'instance'])
        self.assertIn('release/authlogin.log', {e['rel'] for e in got['excluded']})

    def test_only_known_rows_compare_nothing(self):
        out = self.d('k1')
        write(os.path.join(out, 'user', 'settings', 'hidden_avatars.ini'), b'h')
        outfiles.snapshot(out, user_root=os.path.join(out, 'user'), instance_base=self.instance('inst-k1'), det=True)
        os.makedirs(self.d('e1'))
        outfiles.snapshot(self.d('e1'), instance_base=self.instance('inst-e1'), det=True)
        v, rows, text = outfiles.compare(self.d('k1'), self.d('e1'))
        self.assertEqual([r['status'] for r in rows], ['KNOWN'])
        self.assertEqual(v, 'NOTHING COMPARED')
        self.assertIn('0 compared', text)
        self.assertEqual(quiet(outfiles.main, ['compare', self.d('k1'), self.d('e1')])[0], 2)

    def test_chat_append_row_counts_as_compared(self):
        self.next_run('n1')
        self.retail_run('r1')
        _, rows, text = outfiles.compare(self.d('n1'), self.d('r1'))
        chat = next(r for r in rows if r['key'] == 'chat.log')
        self.assertEqual(chat['status'], 'KNOWN')
        self.assertTrue(chat['compared'])

    def test_append_known_needs_appended_against_new(self):
        """A chat.log rewritten (changed) is never compared on an appended part."""
        self.retail_run('r1')
        base = self.instance('inst-r2')
        write(os.path.join(base, 'release', 'chat.log'), CHAT_ADD)        # rewritten, not appended: 'changed'
        write(os.path.join(base, 'release', 'enb_client.log'), LOG)
        write(os.path.join(base, 'Data', 'client', 'output', 'login.ini'), b'[Login]\nName=karen\n')
        os.makedirs(self.d('r2'))
        got = outfiles.snapshot(self.d('r2'), instance_base=base, det=True)
        self.assertEqual(next(r for r in got['files'] if r['rel'] == 'release/chat.log')['status'], 'changed')
        v, st, _ = self.rows('r1', 'r2', how='between')
        self.assertEqual(st['chat.log']['status'], 'DIFF')
        self.assertEqual(v, 'DIFF')

    def malformed(self, mutate):
        self.next_run('n1')
        self.next_run('n2')
        rec = read_json(self.d('n2', 'outfiles.json'))
        mutate(rec)
        write(self.d('n2', 'outfiles.json'), json.dumps(rec).encode())
        return quiet(outfiles.main, ['compare', self.d('n1'), self.d('n2')])

    def test_malformed_fields_exit_2(self):
        for name, mutate in (
                ('rel not a string', lambda r: r['files'][0].update(rel=5)),
                ('note not a string', lambda r: r['files'][0].update(note=['x'])),
                ('size a string', lambda r: r['files'][0].update(size='3')),
                ('excluded reason', lambda r: r['excluded'][0].update(reason=None)),
                ('deleted not dicts', lambda r: r.update(deleted=['x'])),
                ('notes not strings', lambda r: r.update(notes=[1])),
                ('det a string', lambda r: r.update(det='yes')),
                ('det an int', lambda r: r.update(det=0)),
                ('pristine_size a bool', lambda r: r['files'][0].update(pristine_size=True)),
                ('pristine_size negative', lambda r: r['files'][0].update(pristine_size=-1)),
                ('files not a list', lambda r: r.update(files={}))):
            with self.subTest(name):
                code, _, err = self.malformed(mutate)
                self.assertEqual(code, 2, err)
                self.assertIn('NOT COMPARABLE', err)
                self.assertNotIn('Traceback', err)
            self.tearDown()
            self.setUp()

    def test_stored_path_outside_the_run_exit_2(self):
        for stored in ('../n1/outfiles/user/settings/login.ini', 'C:/Windows/win.ini', 'C:x', '/etc/x',
                       '\\\\host\\share\\x', 'outfiles/./x', '', 'a/C:\\Windows\\win.ini',
                       'a/D:/Windows/win.ini', 'outfiles\\user\\x'):
            with self.subTest(stored):
                code, _, err = self.malformed(lambda r: r['files'][0].update(stored=stored))
                self.assertEqual(code, 2, err)
                self.assertIn('not a relative path inside the run folder', err)
            self.tearDown()
            self.setUp()

    def test_rule7_pld_under_client_output(self):
        self.assertEqual(outfiles.user_logical('cache/data/client/output/sub/a.pld'),
                         ('data:client\\output\\sub\\a.pld', None))
        self.assertEqual(outfiles.user_logical('cache/data/client/a.pld')[1], outfiles.CACHE_SHARED_NOTE)

    def test_timestamp_rule_only_on_one_location(self):
        c = outfiles._common_logical
        self.assertEqual(c({'logical': 'exe:chat.log'}, {'logical': 'EXE:Chat.log'}), 'exe:chat.log')
        self.assertIsNone(c({'logical': 'exe:chat.log'}, {'logical': 'data:client\\output\\chat.log'}))
        self.assertIsNone(c({'logical': None}, {'logical': 'exe:chat.log'}))


if __name__ == '__main__':
    unittest.main()
