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
        self.assertEqual(info, {'restored': [], 'deleted': [], 'snapshot': False})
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

    def test_exe_dlls_copied_recorded_and_not_inherited(self):
        exe = self.build('b1', {'enb_vfs.dll': b'VFS1', 'd3d8.dll': b'NOT_THE_PROXY', 'MSS32.DLL': b'NO',
                                'mss32r.dll': b'NO', 'notes.txt': b'not a dll'})
        with mock.patch.object(self.cp.Inst, '_own_mutex', lambda self: None):
            inst = self.cp.Inst('d1', exe=exe)
            info = inst.prepare()
            self.assertTrue(info['snapshot'])
            self.assertEqual(_read(os.path.join(inst.dir, 'enb_vfs.dll')), b'VFS1')
            self.assertEqual(inst.exe_dlls, [{'file': 'enb_vfs.dll', 'sha256': self.cp._sha256_file(
                os.path.join(os.path.dirname(exe), 'enb_vfs.dll'))}])
            self.assertEqual(self.cp.exe_dll_record(exe), inst.exe_dlls)
            # the proxies and the release folder's Mss32.dll win; other files beside the exe are not copied
            self.assertFalse(os.path.exists(os.path.join(inst.dir, 'd3d8.dll')))
            self.assertEqual(_read(os.path.join(inst.dir, 'Mss32.dll')), b'MSS')
            self.assertFalse(os.path.exists(os.path.join(inst.dir, 'notes.txt')))
            # not in the pristine snapshot: a run binary, like the exe
            import json
            with open(os.path.join(inst.pristine, 'manifest.json'), encoding='utf-8') as f:
                self.assertNotIn('release/enb_vfs.dll', json.load(f)['files'])
            # another build of the same instance: its own DLL, the first one's gone
            exe2 = self.build('b2', {'enb_other.dll': b'OTHER'})
            inst2 = self.cp.Inst('d1', exe=exe2)
            info2 = inst2.prepare()
            self.assertIn('release/enb_vfs.dll', info2['deleted'])
            self.assertFalse(os.path.exists(os.path.join(inst2.dir, 'enb_vfs.dll')))
            self.assertEqual(_read(os.path.join(inst2.dir, 'enb_other.dll')), b'OTHER')
        # retail in that instance: no build DLL left, nothing recorded
        inst3 = self.cp.Inst('d1', retail=True)
        inst3.prepare()
        self.assertEqual(inst3.exe_dlls, [])
        self.assertEqual(sorted(f for f in os.listdir(inst3.dir) if f.lower().endswith('.dll')), ['Mss32.dll'])

    def test_exe_dlls_lifecycle(self):
        """the instance's managed set: a restore neither clobbers this run's DLL nor keeps an earlier one; a DLL the
        exe no longer brings goes, with or without a restore; one of the release folder's names is put back"""
        import json
        exe = self.build('l1', {'enb_vfs.dll': b'VFS1', 'Mss32.dll': b'BUILD_MSS'})
        _touch(os.path.join(self.rel, 'binkw32.dll'), b'RELEASE_BINK', 1700000030)
        with mock.patch.object(self.cp.Inst, '_own_mutex', lambda self: None):
            inst = self.cp.Inst('l', exe=exe)
            inst.prepare()
            vfs = os.path.join(inst.dir, 'enb_vfs.dll')
            with open(os.path.join(inst.base, '.exe_dlls.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f)['dlls'], ['enb_vfs.dll'])
            with open(os.path.join(inst.pristine, 'manifest.json'), encoding='utf-8') as f:
                files = json.load(f)['files']
            self.assertNotIn('release/enb_vfs.dll', files)
            self.assertNotIn('.exe_dlls.json', files)
            # the same exe again: the restore leaves its DLL alone (not deleted, not restored)
            info = self.cp.Inst('l', exe=exe).prepare()
            self.assertEqual((info['deleted'], info['restored']), ([], []))
            self.assertEqual(_read(vfs), b'VFS1')
            # a new build of it: the new bytes
            _touch(os.path.join(os.path.dirname(exe), 'enb_vfs.dll'), b'VFS2', 1700000040)
            self.cp.Inst('l', exe=exe).prepare()
            self.assertEqual(_read(vfs), b'VFS2')
            # a build that brings a DLL of a release file's name, then one that brings none: without a restore too
            exe2 = self.build('l2', {'binkw32.dll': b'BUILD_BINK'})
            info = self.cp.Inst('l', exe=exe2).prepare(restore=False)
            self.assertEqual(info['deleted'], ['release/enb_vfs.dll'])
            self.assertFalse(os.path.exists(vfs))
            self.assertEqual(_read(os.path.join(inst.dir, 'binkw32.dll')), b'BUILD_BINK')
            exe3 = self.build('l3', {})
            info = self.cp.Inst('l', exe=exe3).prepare(restore=False)
            self.assertEqual(info['restored'], ['release/binkw32.dll'])
            self.assertEqual(_read(os.path.join(inst.dir, 'binkw32.dll')), b'RELEASE_BINK')
            self.assertFalse(os.path.exists(os.path.join(inst.base, '.exe_dlls.json')))
            self.assertEqual(_read(os.path.join(inst.dir, 'Mss32.dll')), b'MSS')        # the build's Mss32.dll never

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


if __name__ == '__main__':
    unittest.main()
