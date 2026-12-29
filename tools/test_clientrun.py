"""Unit tests for clientrun.Inst pristine snapshot and restore (no game data needed)."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'harness'))


def _touch(path, content=b'x', mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(content)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def _read(path):
    with open(path, 'rb') as f:
        return f.read()


class InstPristineTest(unittest.TestCase):
    def setUp(self):
        try:
            import clientrun
        except (ImportError, AttributeError, OSError):
            self.skipTest('clientrun needs Windows')
        self.cp = clientrun
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, 'ClientPOC')
        self.rel = os.path.join(self.root, 'release')
        self.data = os.path.join(self.root, 'Data')
        self.exe_a = os.path.join(self.tmp.name, 'retail.exe')
        self.exe_b = os.path.join(self.tmp.name, 'other.exe')
        _touch(self.exe_a, b'MZ_RETAIL', 1700000000)
        _touch(self.exe_b, b'MZ_OTHER', 1700000010)
        _touch(os.path.join(self.rel, 'Mss32.dll'), b'MSS', 1700000001)
        _touch(os.path.join(self.rel, 'chat.log'), b'old chat\n', 1700000002)
        _touch(os.path.join(self.rel, 'tutorial.dat'), b'TUT', 1700000003)
        _touch(os.path.join(self.rel, 'enb_client.log'), b'stray in shared\n', 1700000004)
        _touch(os.path.join(self.data, 'client', 'ini', 'auth.ini'), b'Auth=0\n', 1700000005)
        _touch(os.path.join(self.data, 'client', 'ini', 'keep.ini'), b'Keep=1\n', 1700000006)
        _touch(os.path.join(self.data, 'client', 'output', 'login.ini'), b'tester\n', 1700000007)
        _touch(os.path.join(self.data, 'client', 'art', 'shared.mix'), b'SHARED_MIX', 1700000008)
        self.patches = [
            mock.patch.object(self.cp, 'CLIENT_DATA_ROOT', self.root),
            mock.patch.object(self.cp, 'RELEASE', self.rel),
            mock.patch.object(self.cp, 'RETAIL', self.exe_a),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        inst_root = os.path.join(self.root, 'inst')
        if os.path.isdir(inst_root):
            for n in os.listdir(inst_root):
                self.cp.remove_instance(os.path.join(inst_root, n))
        self.tmp.cleanup()

    def test_prepare_takes_out_a_crashed_movie_runs_proxy(self):
        _touch(os.path.join(self.rel, 'binkw32.dll'), b'THE_GAMES', 1700000009)
        proxy = os.path.join(self.tmp.name, 'proxy.dll')
        _touch(proxy, b'MOVIE_PROXY')
        inst = self.cp.Inst('mv', retail=True)
        inst.prepare()
        for restore in (False, True):
            with self.subTest(restore=restore), mock.patch.object(self.cp, 'MOVIE_PROXY', proxy):
                inst.use_movie_log({}, 'movie.jsonl')
                inst.prepare(restore=restore)
                self.assertEqual(_read(os.path.join(inst.dir, 'binkw32.dll')), b'THE_GAMES')
                self.assertFalse(os.path.exists(os.path.join(inst.dir, 'binkw32real')))

    def test_snapshot_and_selective_restore(self):
        inst = self.cp.Inst('t1', retail=True)
        info1 = inst.prepare()
        self.assertTrue(info1['snapshot'])
        self.assertEqual(info1['restored'], [])
        self.assertEqual(info1['deleted'], [])
        self.assertFalse(os.path.exists(os.path.join(inst.dir, 'enb_client.log')))

        # Simulate a session writing, modifying (same-size mtime-only and content), creating, and deleting files
        auth_ini = os.path.join(inst.base, 'Data', 'client', 'ini', 'auth.ini')
        keep_ini = os.path.join(inst.base, 'Data', 'client', 'ini', 'keep.ini')
        login_ini = os.path.join(inst.base, 'Data', 'client', 'output', 'login.ini')
        extra_ini = os.path.join(inst.base, 'Data', 'client', 'ini', 'auth.ini.bak')
        extra_dir_file = os.path.join(inst.base, 'Data', 'client', 'output', 'sub', 'x.pld')
        enb_log = os.path.join(inst.dir, 'enb_client.log')
        chat_log = os.path.join(inst.dir, 'chat.log')
        tut_dat = os.path.join(inst.dir, 'tutorial.dat')

        _touch(auth_ini, b'Auth=127.0.0.1\n')
        _touch(login_ini, b'tester\n', mtime=1700001234)  # content identical, mtime changed
        _touch(extra_ini, b'backup\n')
        _touch(extra_dir_file, b'PLD')
        _touch(enb_log, b'client log\n')
        _touch(chat_log, b'old chat\nnew chat\n')
        os.remove(tut_dat)

        with mock.patch('shutil.copy2', wraps=shutil.copy2) as spy_copy:
            info2 = inst.prepare()
        self.assertFalse(info2['snapshot'])
        self.assertEqual(info2['deleted'], ['Data/client/ini/auth.ini.bak',
                                              'Data/client/output/sub/x.pld',
                                              'release/enb_client.log'])
        self.assertEqual(info2['restored'], ['Data/client/ini/auth.ini',
                                               'Data/client/output/login.ini',
                                               'release/chat.log',
                                               'release/tutorial.dat'])
        # Only the 4 modified/deleted files were copied back; untouched keep.ini and Mss32.dll were not recopied
        copied_dsts = {os.path.normcase(os.path.abspath(c.args[1])) for c in spy_copy.call_args_list}
        self.assertNotIn(os.path.normcase(os.path.abspath(keep_ini)), copied_dsts)
        self.assertEqual(_read(auth_ini), b'Auth=0\n')
        self.assertEqual(int(os.stat(login_ini).st_mtime), 1700000007)
        self.assertEqual(_read(chat_log), b'old chat\n')
        self.assertEqual(_read(tut_dat), b'TUT')
        self.assertFalse(os.path.exists(extra_ini))
        self.assertFalse(os.path.exists(os.path.dirname(extra_dir_file)))
        self.assertFalse(os.path.exists(enb_log))
        # Shared junction target stayed untouched
        self.assertEqual(_read(os.path.join(self.data, 'client', 'art', 'shared.mix')), b'SHARED_MIX')

    def test_no_restore_preserves_writes(self):
        inst = self.cp.Inst('t2', retail=True)
        inst.prepare()
        auth_ini = os.path.join(inst.base, 'Data', 'client', 'ini', 'auth.ini')
        enb_log = os.path.join(inst.dir, 'enb_client.log')
        _touch(auth_ini, b'Auth=dirty\n')
        _touch(enb_log, b'kept log\n')

        info = inst.prepare(restore=False)
        self.assertEqual(info, {'restored': [], 'deleted': [], 'snapshot': False, 'overlay': [], 'overlay_lifted': []})
        self.assertEqual(_read(auth_ini), b'Auth=dirty\n')
        self.assertTrue(os.path.exists(enb_log))

    def test_exe_switch_not_overwritten_by_pristine(self):
        inst_a = self.cp.Inst('t3', exe=self.exe_a, retail=True)
        inst_a.prepare()
        self.assertEqual(_read(inst_a.exe), b'MZ_RETAIL')

        inst_b = self.cp.Inst('t3', exe=self.exe_b, retail=True)
        inst_b.prepare()
        self.assertEqual(_read(inst_b.exe), b'MZ_OTHER')

    def test_preexisting_dirty_instance_without_pristine_gets_clean_snapshot(self):
        inst = self.cp.Inst('t4', retail=True)
        inst.prepare(restore=False)
        auth_ini = os.path.join(inst.base, 'Data', 'client', 'ini', 'auth.ini')
        enb_log = os.path.join(inst.dir, 'enb_client.log')
        _touch(auth_ini, b'Auth=dirty\n')
        _touch(enb_log, b'dirty log\n')

        info = inst.prepare(restore=True)
        self.assertTrue(info['snapshot'])
        self.assertEqual(_read(auth_ini), b'Auth=0\n')
        self.assertFalse(os.path.exists(enb_log))

    def test_user_roots_record_kept_out_of_the_snapshot(self):
        """T1 (#82 review): .user_roots.json is harness state. Written before the first snapshot (a --no-restore
        first launch), it is not captured; a restoring prepare removes it and never reports it deleted or restores
        it; a non-restoring one keeps it; clean removes it with the instance."""
        inst = self.cp.Inst('t9', retail=True)
        self.assertIn(inst.USER_ROOTS_FILE, inst._managed())     # never snapshotted, restored or reported
        inst.prepare(restore=False)                 # no snapshot yet (a --no-restore first launch)
        rec = os.path.join(inst.base, inst.USER_ROOTS_FILE)
        _touch(rec, b'{"user": "C:\\\\a", "temp": "C:\\\\b"}')
        info = inst.prepare(restore=True)           # the snapshot is taken now
        self.assertTrue(info['snapshot'])
        self.assertFalse(os.path.exists(rec))
        import json
        with open(os.path.join(inst.pristine, 'manifest.json'), encoding='utf-8') as f:
            self.assertNotIn(inst.USER_ROOTS_FILE, json.load(f)['files'])
        _touch(rec, b'{}')
        info = inst.prepare(restore=False)
        self.assertTrue(os.path.exists(rec))
        info = inst.prepare(restore=True)
        self.assertFalse(os.path.exists(rec))
        self.assertNotIn(inst.USER_ROOTS_FILE, info['deleted'])
        self.assertNotIn(inst.USER_ROOTS_FILE, info['restored'])
        _touch(rec, b'{}')
        self.cp.clean('t9')
        self.assertFalse(os.path.exists(rec))

    def test_user_roots_record_kept_when_prepare_fails(self):
        inst = self.cp.Inst('t10', retail=True)
        inst.prepare(restore=False)
        rec = os.path.join(inst.base, inst.USER_ROOTS_FILE)
        _touch(rec, b'{}')
        broken = self.cp.Inst('t10', exe=os.path.join(self.tmp.name, 'missing.exe'), retail=True)
        with self.assertRaises(SystemExit):
            broken.prepare(restore=True)
        self.assertTrue(os.path.exists(rec))

    def test_clean_removes_pristine_and_keeps_shared_data(self):
        inst = self.cp.Inst('t5', retail=True)
        inst.prepare()
        self.assertTrue(os.path.isdir(inst.pristine))
        self.cp.clean('t5')
        self.assertFalse(os.path.exists(inst.base))
        self.assertTrue(os.path.isfile(os.path.join(self.data, 'client', 'art', 'shared.mix')))

    def build(self, folder, dlls):
        """A non-retail build's exe (EnB-Next's name) with DLLs beside it."""
        exe = os.path.join(self.tmp.name, folder, 'enb_transitional_client.exe')
        _touch(exe, b'MZ_BUILD_' + folder.encode(), 1700000020)
        for n, data in dlls.items():
            _touch(os.path.join(os.path.dirname(exe), n), data, 1700000021)
        return exe

    def pristine_files(self, inst):
        import json
        with open(os.path.join(inst.pristine, 'manifest.json'), encoding='utf-8') as f:
            return json.load(f)['files']

    def test_exe_dlls_laid_recorded_and_not_inherited(self):
        exe = self.build('b1', {'enb_vfs.dll': b'VFS1', 'd3d8.dll': b'NOT_THE_PROXY', 'MSS32.DLL': b'NO',
                                'mss32r.dll': b'NO', 'notes.txt': b'not a dll'})
        with mock.patch.object(self.cp.Inst, '_own_mutex', lambda self: None):
            inst = self.cp.Inst('d1', exe=exe)
            info = inst.prepare()
            self.assertTrue(info['snapshot'])
            self.assertEqual(info['overlay'], ['enb_vfs.dll'])
            self.assertEqual(_read(os.path.join(inst.dir, 'enb_vfs.dll')), b'VFS1')
            self.assertEqual(inst.exe_dlls, [{'file': 'enb_vfs.dll', 'sha256': self.cp._sha256_file(
                os.path.join(os.path.dirname(exe), 'enb_vfs.dll'))}])
            self.assertEqual(self.cp.exe_dll_record(exe), inst.exe_dlls)
            # the proxies and the release folder's Mss32.dll win; other files beside the exe are not copied
            self.assertFalse(os.path.exists(os.path.join(inst.dir, 'd3d8.dll')))
            self.assertEqual(_read(os.path.join(inst.dir, 'Mss32.dll')), b'MSS')
            self.assertFalse(os.path.exists(os.path.join(inst.dir, 'notes.txt')))
            files = self.pristine_files(inst)
            self.assertNotIn('release/enb_vfs.dll', files)
            self.assertNotIn('.exe_dlls.json', files)
            # another build of the same instance: its own DLL, the first one's lifted (not 'deleted')
            exe2 = self.build('b2', {'enb_other.dll': b'OTHER'})
            info2 = self.cp.Inst('d1', exe=exe2).prepare()
            self.assertEqual((info2['restored'], info2['deleted']), ([], []))
            self.assertEqual((info2['overlay_lifted'], info2['overlay']), (['enb_vfs.dll'], ['enb_other.dll']))
            self.assertFalse(os.path.exists(os.path.join(inst.dir, 'enb_vfs.dll')))
            self.assertEqual(_read(os.path.join(inst.dir, 'enb_other.dll')), b'OTHER')
        # retail in that instance: no build DLL left, nothing recorded
        inst3 = self.cp.Inst('d1', retail=True)
        info3 = inst3.prepare()
        self.assertEqual((info3['restored'], info3['deleted'], info3['overlay'], info3['overlay_lifted']),
                         ([], [], [], ['enb_other.dll']))
        self.assertEqual(inst3.exe_dlls, [])
        self.assertEqual(sorted(f for f in os.listdir(inst3.dir) if f.lower().endswith('.dll')), ['Mss32.dll'])

    def test_shadowing_dll_overlay(self):
        """an exe DLL with a release file's name (binkw32.dll) is laid over it after the snapshot and lifted before
        the restore: the snapshot holds the release file, never the DLL; no switch reports a false restore or
        deletion; with restore, through exe with DLL, exe without, retail, and back"""
        _touch(os.path.join(self.rel, 'binkw32.dll'), b'RELEASE_BINK', 1700000030)
        with_dll = self.build('s1', {'binkw32.dll': b'BUILD_BINK', 'enb_vfs.dll': b'VFS'})
        without = self.build('s2', {})
        bink = None
        with mock.patch.object(self.cp.Inst, '_own_mutex', lambda self: None):
            for step, (kw, want_bink, want_overlay, want_lifted) in enumerate((
                    (dict(exe=with_dll), b'BUILD_BINK', ['binkw32.dll', 'enb_vfs.dll'], []),   # snapshot taken here
                    (dict(exe=with_dll), b'BUILD_BINK', ['binkw32.dll', 'enb_vfs.dll'], ['binkw32.dll', 'enb_vfs.dll']),
                    (dict(exe=without), b'RELEASE_BINK', [], ['binkw32.dll', 'enb_vfs.dll']),
                    (dict(retail=True), b'RELEASE_BINK', [], []),
                    (dict(exe=with_dll), b'BUILD_BINK', ['binkw32.dll', 'enb_vfs.dll'], []),
                    (dict(retail=True), b'RELEASE_BINK', [], ['binkw32.dll', 'enb_vfs.dll']))):
                inst = self.cp.Inst('s', **kw)
                info = inst.prepare(restore=True)
                bink = os.path.join(inst.dir, 'binkw32.dll')
                self.assertEqual(info['snapshot'], step == 0, step)
                self.assertEqual((info['restored'], info['deleted']), ([], []), step)
                self.assertEqual((info['overlay'], info['overlay_lifted']), (want_overlay, want_lifted), step)
                self.assertEqual(_read(bink), want_bink, step)
                self.assertEqual(os.path.exists(os.path.join(inst.dir, 'enb_vfs.dll')), bool(want_overlay), step)
                files = self.pristine_files(inst)
                self.assertEqual(files['release/binkw32.dll']['sha256'],
                                 self.cp._sha256_file(os.path.join(self.rel, 'binkw32.dll')), step)
                self.assertNotIn('release/enb_vfs.dll', files, step)
            # a session that changed the release file the overlay shadows: the restore still puts back the release's
            _touch(bink, b'SESSION_WROTE')
            info = self.cp.Inst('s', exe=without).prepare(restore=True)
            self.assertEqual(info['restored'], ['release/binkw32.dll'])
            self.assertEqual(_read(bink), b'RELEASE_BINK')

    def test_overlay_lifted_without_restore(self):
        _touch(os.path.join(self.rel, 'binkw32.dll'), b'RELEASE_BINK', 1700000030)
        with mock.patch.object(self.cp.Inst, '_own_mutex', lambda self: None):
            inst = self.cp.Inst('n', exe=self.build('n1', {'binkw32.dll': b'BUILD_BINK', 'enb_vfs.dll': b'VFS'}))
            inst.prepare()
            info = self.cp.Inst('n', exe=self.build('n2', {})).prepare(restore=False)
        self.assertEqual(info['overlay_lifted'], ['binkw32.dll', 'enb_vfs.dll'])
        self.assertEqual(_read(os.path.join(inst.dir, 'binkw32.dll')), b'RELEASE_BINK')
        self.assertFalse(os.path.exists(os.path.join(inst.dir, 'enb_vfs.dll')))
        self.assertFalse(os.path.exists(os.path.join(inst.base, '.exe_dlls.json')))

    def test_retail_and_exact_image_take_no_exe_dlls(self):
        _touch(os.path.join(os.path.dirname(self.exe_a), 'enb_vfs.dll'), b'VFS')
        self.assertEqual(self.cp.exe_dlls(self.exe_a, retail=True), [])
        exact = os.path.join(self.tmp.name, 'exact', 'client-exact.exe')
        _touch(exact, b'MZ_EXACT')
        _touch(os.path.join(self.tmp.name, 'exact', 'x.dll'), b'X')
        self.assertEqual(self.cp.exe_dlls(exact), [])
        inst = self.cp.Inst('d2', retail=True)
        inst.prepare()
        self.assertEqual(inst.exe_dlls, [])
        self.assertFalse(os.path.exists(os.path.join(inst.dir, 'enb_vfs.dll')))

    def test_no_instance_copies_nothing_into_release(self):
        exe = self.build('b3', {'enb_vfs.dll': b'VFS'})
        inst = self.cp.Inst(None, exe=exe)
        with mock.patch.object(self.cp.Inst, '_own_mutex', lambda self: None), \
                mock.patch('sys.stdout') as out:
            inst.prepare()
        self.assertEqual(inst.exe_dlls, [])
        self.assertFalse(os.path.exists(os.path.join(self.rel, 'enb_vfs.dll')))


class WindowTagTest(unittest.TestCase):
    """The build tag in the client's title bar (clientrun.window_tag, D3D8SHOT_TITLE_TAG)."""

    def setUp(self):
        try:
            import clientrun
        except (ImportError, AttributeError, OSError):
            self.skipTest('clientrun needs Windows')
        self.cp = clientrun
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.retail = os.path.join(self.tmp.name, 'install', 'release', 'client.exe')
        _touch(self.retail, b'MZ_RETAIL')
        for p in (mock.patch.object(clientrun, 'RETAIL', self.retail),
                  mock.patch.object(clientrun, 'RETAIL_SHA', clientrun._sha256_file(self.retail)[:8])):
            p.start()
            self.addCleanup(p.stop)

    def path(self, *parts):
        return os.path.join(self.tmp.name, *parts)

    def test_retail_by_data_set(self):
        self.assertEqual(self.cp.window_tag(self.retail), 'retail-net7')
        self.assertEqual(self.cp.window_tag(self.retail, ea=True), 'retail-ea')
        # a copy of it anywhere is the retail client too: the hash says so, not the path
        copy = self.path('elsewhere', 'client.exe')
        _touch(copy, b'MZ_RETAIL')
        self.assertEqual(self.cp.window_tag(copy), 'retail-net7')

    def test_exact_image(self):
        for ea in (False, True):
            self.assertEqual(self.cp.window_tag(self.path('build', 'programs', 'client-exact', 'client-exact.exe'), ea),
                             'client-exact')

    def test_enb_next_builds_by_path(self):
        tag = self.cp.window_tag
        self.assertEqual(tag(self.path('EnB-Next', 'build', 'transitional-x86', 'transitional', 'Release',
                                       'enb_transitional_client.exe')), 'next-transitional')
        self.assertEqual(tag(self.path('EnB-Next', 'build', 'e2e-tnext-bin', 'client.exe')), 'next-transitional')
        self.assertEqual(tag(self.path('copied', 'enb_transitional_client.exe')), 'next-transitional')
        self.assertEqual(tag(self.path('worktrees', 'EnB-Next', 't3-1', 'build', 'portable', 'Release',
                                       'client.exe')), 'next-portable')

    @staticmethod
    def program(path, magic):
        """A file with a PE header alone: MAGIC 0x10b is a 32-bit program, 0x20b a 64-bit one."""
        head = bytearray(64)
        head[:2], head[60:64] = b'MZ', (128).to_bytes(4, 'little')
        _touch(path, bytes(head) + bytes(64) + b'PE\0\0' + bytes(20) + magic.to_bytes(2, 'little') + bytes(64))
        return path

    def test_the_64_bit_transitional_client_by_its_header(self):
        tag, x64 = self.cp.window_tag, 'next-transitional-x64'
        tree = ('EnB-Next', 'build', 'transitional-x64', 'Release')
        for folders in (('copied',), tree):
            for name in ('enb_client_x64.exe', 'enb-next.exe'):
                self.assertEqual(tag(self.program(self.path(*folders, name), 0x20b)), x64, (folders, name))
        self.assertEqual(tag(self.program(self.path(*tree, 'client.exe'), 0x20b)), x64)
        self.assertEqual(tag(self.program(self.path('c', 'enb_transitional_client.exe'), 0x20b)), x64)
        # the exact names only, and under a portable* folder no guess
        for name in ('enb-next-setup.exe', 'enb_client_x64_old.exe'):
            self.assertIsNone(tag(self.program(self.path('copied', name), 0x20b)), name)
        for folders in (('EnB-Next', 'build', 'portable', 'Release'), ('copied', 'portable-1')):
            self.assertIsNone(tag(self.program(self.path(*folders, 'enb-next.exe'), 0x20b)), folders)
        # 32 bit under any name or folder is never the 64-bit client
        self.assertEqual(tag(self.program(self.path('d', 'enb_transitional_client.exe'), 0x10b)), 'next-transitional')
        self.assertEqual(tag(self.program(self.path(*tree, 'client32.exe'), 0x10b)), 'next-transitional')
        self.assertIsNone(tag(self.program(self.path('e', 'enb_client_x64.exe'), 0x10b)))
        # and another 64-bit program is not it
        self.assertIsNone(tag(self.program(self.path('f', 'other.exe'), 0x20b)))
        self.assertEqual(tag(self.program(self.path('EnB-Next', 'build', 'portable', 'Release', 'enb.exe'), 0x20b)),
                         'next-portable')

    def test_64_bit_programs_of_every_system(self):
        for head, want in ((b'\x7fELF\x02' + bytes(60), True), (b'\x7fELF\x01' + bytes(60), False),
                           (b'\xcf\xfa\xed\xfe' + bytes(60), True), (b'\xca\xfe\xba\xbe' + bytes(60), True),
                           (b'MZ', False), (b'', False), (b'MZ' + bytes(62), False)):
            path = self.path('p', 'program')
            _touch(path, head)
            self.assertEqual(self.cp.is_64_bit(path), want, head[:5])
        self.assertFalse(self.cp.is_64_bit(self.path('p', 'missing')))

    def test_unknown_or_ambiguous_gets_none(self):
        tag = self.cp.window_tag
        self.assertIsNone(tag(None))
        self.assertIsNone(tag(self.path('EnB', 'build', 'programs', 'client', 'client.exe')))
        self.assertIsNone(tag(self.path('portable', 'client.exe')))             # not an EnB-Next tree
        self.assertIsNone(tag(self.path('transitional', 'client.exe')))
        self.assertIsNone(tag(self.path('EnB-Next', 'build', 'client.exe')))
        self.assertIsNone(tag(self.path('EnB-Next', 'build', 'portable', 'transitional', 'client.exe')))

    def test_inst_tag_and_override(self):
        self.assertEqual(self.cp.Inst('w1', retail=True).window_tag, 'retail-net7')
        self.assertEqual(self.cp.Inst('w1', retail=True, tag='my build').window_tag, 'my build')
        self.assertIsNone(self.cp.Inst('w1', retail=True, tag='').window_tag)

    def test_use_proxy_sets_the_environment(self):
        proxy = self.path('proxy', 'd3d8.dll')
        _touch(proxy, b'PROXY')
        exact = self.path('x', 'client-exact.exe')
        other = self.path('y', 'other.exe')

        def env_of(exe, tag=None, env=None):
            inst = self.cp.Inst('w2', exe=exe, tag=tag)
            inst.dir = self.path('run')
            os.makedirs(inst.dir, exist_ok=True)
            env = dict(env or {})
            with mock.patch.object(self.cp, 'PROXY', proxy):
                inst.use_proxy(env, self.tmp.name)
            return env.get('D3D8SHOT_TITLE_TAG')

        self.assertEqual(env_of(exact), 'client-exact')
        self.assertEqual(env_of(exact, env={'D3D8SHOT_TITLE_TAG': 'stale'}), 'client-exact')
        self.assertEqual(env_of(exact, tag='x'), 'x')
        self.assertIsNone(env_of(exact, tag='', env={'D3D8SHOT_TITLE_TAG': 'stale'}))
        self.assertIsNone(env_of(other))
        self.assertEqual(env_of(other, env={'D3D8SHOT_TITLE_TAG': 'by hand'}), 'by hand')

    def test_use_proxy_display_env_defaults_and_strips_retail(self):
        proxy = self.path('proxy', 'd3d8.dll')
        _touch(proxy, b'PROXY')
        exact = self.path('x', 'client-exact.exe')
        trans = self.path('EnB-Next', 'build', 'transitional', 'enb_transitional_client.exe')
        _touch(exact, b'MZ')
        _touch(trans, b'MZ')

        def run_proxy(exe, env, retail=False):
            inst = self.cp.Inst('w3', exe=exe, retail=retail)
            inst.dir = self.path('run3')
            os.makedirs(inst.dir, exist_ok=True)
            env = dict(env)
            with mock.patch.object(self.cp, 'PROXY', proxy), \
                 mock.patch.object(self.cp.detswitches, 'apply', return_value='det: stub'):
                inst.use_proxy(env, self.tmp.name)
            return env

        # next-transitional under virtual clock gets ENB_BACKBUFFER=1280x1024 default, keeps caller override & adapter
        e = run_proxy(trans, {'D3D8SHOT_CLOCK': 'virtual'})
        self.assertEqual(e.get('ENB_BACKBUFFER'), '1280x1024')
        self.assertNotIn('ENB_GPU_ADAPTER', e)
        e2 = run_proxy(trans, {'D3D8SHOT_CLOCK': 'virtual', 'ENB_BACKBUFFER': '1024x768', 'ENB_GPU_ADAPTER': '1'})
        self.assertEqual(e2.get('ENB_BACKBUFFER'), '1024x768')
        self.assertEqual(e2.get('ENB_GPU_ADAPTER'), '1')
        # client-exact / retail strips both and never defaults
        e3 = run_proxy(exact, {'D3D8SHOT_CLOCK': 'virtual', 'ENB_BACKBUFFER': '1024x768', 'ENB_GPU_ADAPTER': '0'})
        self.assertNotIn('ENB_BACKBUFFER', e3)
        self.assertNotIn('ENB_GPU_ADAPTER', e3)


class NativeBindingTest(unittest.TestCase):
    """TB-3: clientrun.Inst.use_native() copies no proxy DLLs, cleans leftover proxies, skips detswitches, sets
    native env keys, and refuses retail / client-exact."""

    def setUp(self):
        try:
            import clientrun
        except (ImportError, AttributeError, OSError):
            self.skipTest('clientrun needs Windows')
        self.cp = clientrun
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, 'ClientPOC')
        self.rel = os.path.join(self.root, 'release')
        self.data = os.path.join(self.root, 'Data')
        os.makedirs(self.rel, exist_ok=True)
        os.makedirs(self.data, exist_ok=True)
        _touch(os.path.join(self.rel, 'Mss32.dll'), b'REAL_MSS32')
        self.retail = os.path.join(self.tmp.name, 'retail', 'client.exe')
        _touch(self.retail, b'MZ_RETAIL')
        self.trans = os.path.join(self.tmp.name, 'EnB-Next', 'build', 'transitional', 'enb_transitional_client.exe')
        _touch(self.trans, b'MZ_TRANS')
        self.portable = os.path.join(self.tmp.name, 'EnB-Next', 'build', 'portable', 'Release', 'enb_client.exe')
        _touch(self.portable, b'MZ_PORTABLE')
        self.exact = os.path.join(self.tmp.name, 'EnB', 'build', 'programs', 'client-exact', 'client-exact.exe')
        _touch(self.exact, b'MZ_EXACT')
        self.audio_proxy = os.path.join(self.tmp.name, 'build', 'mss32log', 'mss32.dll')
        _touch(self.audio_proxy, b'PROXY_MSS32')
        for p in (
            mock.patch.object(clientrun, 'CLIENT_DATA_ROOT', self.root),
            mock.patch.object(clientrun, 'RELEASE', self.rel),
            mock.patch.object(clientrun, 'RETAIL', self.retail),
            mock.patch.object(clientrun, 'RETAIL_SHA', clientrun._sha256_file(self.retail)[:8]),
            mock.patch.object(clientrun, 'AUDIO_PROXY', self.audio_proxy),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_use_native_copies_no_proxies_cleans_leftovers_and_sets_env(self):
        inst = self.cp.Inst('nat1', exe=self.portable)
        os.makedirs(inst.dir, exist_ok=True)
        # Leftover proxies from a prior shim run must be cleaned / restored
        _touch(os.path.join(inst.dir, 'd3d8.dll'), b'LEFTOVER_D3D8')
        _touch(os.path.join(inst.dir, 'Mss32.dll'), b'PROXY_MSS32')
        _touch(os.path.join(inst.dir, 'mss32r.dll'), b'REAL_MSS32')

        out = os.path.join(self.tmp.name, 'out')
        os.makedirs(out, exist_ok=True)
        env = {'D3D8SHOT_CLOCK': 'virtual', 'D3D8SHOT_MSGPORT': '23456', 'D3D8SHOT_MSGWAIT': '30000',
               'ENB_GPU_ADAPTER': '1'}
        with mock.patch.object(self.cp.detswitches, 'apply') as spy_det, \
             mock.patch.object(self.cp, 'live_state_hook') as spy_live:
            ret = inst.use_native(env, out, input=True, tag=True)

        self.assertIsNone(ret)
        spy_det.assert_not_called()
        spy_live.assert_not_called()
        self.assertIsNone(inst.det_switches)
        self.assertFalse(os.path.exists(os.path.join(inst.dir, 'd3d8.dll')))
        self.assertFalse(os.path.exists(os.path.join(inst.dir, 'mss32r.dll')))
        self.assertEqual(_read(os.path.join(inst.dir, 'Mss32.dll')), b'REAL_MSS32')
        self.assertEqual(env['D3D8SHOT_DIR'], out)
        self.assertEqual(env['TZ'], 'UTC0')
        self.assertEqual(env['ENB_DATA_ROOT'], os.path.abspath(os.path.join(inst.base, 'Data')))
        self.assertEqual(env['ENB_BACKBUFFER'], '1280x1024')
        self.assertEqual(env['ENB_GPU_ADAPTER'], '1')
        self.assertEqual(env['D3D8SHOT_INPUT'], '1')
        self.assertEqual(env['D3D8SHOT_INPUT_TAG'], '1')
        self.assertEqual(env['D3D8SHOT_DESKTOP'], 'off')
        self.assertEqual(env['D3D8SHOT_TITLE_TAG'], 'next-portable')
        # Never strips D3D8SHOT_MSGPORT / D3D8SHOT_MSGWAIT
        self.assertEqual(env['D3D8SHOT_MSGPORT'], '23456')
        self.assertEqual(env['D3D8SHOT_MSGWAIT'], '30000')

    def test_use_native_takes_out_a_crashed_movie_runs_proxy(self):
        inst = self.cp.Inst('nat3', exe=self.portable)
        os.makedirs(os.path.join(inst.dir, 'binkw32real'), exist_ok=True)
        _touch(os.path.join(inst.dir, 'binkw32.dll'), b'MOVIE_PROXY')
        _touch(os.path.join(inst.dir, 'binkw32real', 'binkw32.dll'), b'THE_GAMES')
        inst.use_native({}, self.tmp.name)
        self.assertEqual(_read(os.path.join(inst.dir, 'binkw32.dll')), b'THE_GAMES')
        self.assertFalse(os.path.exists(os.path.join(inst.dir, 'binkw32real')))

    def test_use_native_restores_orphan_mss32_proxy_without_mss32r(self):
        inst = self.cp.Inst('nat2', exe=self.trans)
        os.makedirs(inst.dir, exist_ok=True)
        _touch(os.path.join(inst.dir, 'Mss32.dll'), b'PROXY_MSS32')
        env = {'ENB_DATA_ROOT': r'C:\custom\Data', 'ENB_BACKBUFFER': '800x600', 'TZ': 'PST8PDT'}
        inst.use_native(env, self.tmp.name)
        self.assertEqual(_read(os.path.join(inst.dir, 'Mss32.dll')), b'REAL_MSS32')
        # Caller values respected
        self.assertEqual(env['ENB_DATA_ROOT'], r'C:\custom\Data')
        self.assertEqual(env['ENB_BACKBUFFER'], '800x600')
        self.assertEqual(env['TZ'], 'PST8PDT')

    def test_use_native_refused_for_retail_and_client_exact(self):
        for kw in (dict(retail=True), dict(exe=self.exact), dict(exe=self.retail)):
            inst = self.cp.Inst('natref', **kw)
            os.makedirs(inst.dir, exist_ok=True)
            with self.assertRaises(SystemExit):
                inst.use_native({}, self.tmp.name)


if __name__ == '__main__':
    unittest.main()
