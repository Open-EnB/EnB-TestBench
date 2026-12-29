"""Tests of nolegacy.py (the no-legacy-browser check, AUTH-03 / G3) on synthetic run folders: no client, no game data.

python -m unittest tools/harness/test_nolegacy.py
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nolegacy  # noqa: E402

CLEAN_DETCLOCK = ('module client.exe at 00400000 (code 00401000-00a00000): 40 imports patched\n'
                  'module binkw32.dll at 10000000 (code 10001000-10050000): 12 imports patched\n'
                  "module client.exe: its file's ImageBase 00400000, loaded at 00400000\n")


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.run_dir = os.path.join(self._tmp.name, 'run')
        os.makedirs(self.run_dir)

    def put(self, name, text, folder=None):
        d = os.path.join(self.run_dir, folder) if folder else self.run_dir
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), 'w', encoding='latin1', newline='') as f:
            f.write(text)

    def result(self, tag='next-transitional'):
        self.put('result-x.json', json.dumps({'window_tag': tag}))

    def instance(self, *files, sub='release'):
        base = tempfile.mkdtemp(dir=self._tmp.name)
        d = os.path.join(base, sub)
        os.makedirs(d, exist_ok=True)
        for n in files:
            open(os.path.join(d, n), 'wb').close()
        return base

    def check(self, **kw):
        return nolegacy.check(self.run_dir, **kw)


class DetclockTest(Case):
    def test_clean_run_passes(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK)
        verdict, clean, checked, fails, _ = self.check()
        self.assertEqual((verdict, clean, checked, fails), ('PASS', 2, 2, []))

    def test_loaded_module_fails_each_dll(self):
        self.result()
        for dll in ('BrowserEngine.dll', 'authlogin.dll'):
            self.put('detclock.log', CLEAN_DETCLOCK + f'module {dll} at 02000000 (code 02001000-02080000): 30 imports patched\n')
            verdict, _, _, fails, _ = self.check()
            self.assertEqual((verdict, fails), ('FAIL', [f'loaded:{dll}@detclock.log']), dll)

    def test_case_and_later_free_still_count(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK + 'module BROWSERENGINE.DLL gone\n')
        self.assertEqual(self.check()[0], 'FAIL')
        self.put('detclock.log', CLEAN_DETCLOCK + "module AuthLogin.dll: its file's ImageBase 10000000, loaded at 10000000\n")
        self.assertEqual(self.check()[0], 'FAIL')

    def test_lookalike_names_do_not_count(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK + 'module authlogin2.dll at 02000000 (code 1-2): 1 imports patched\n'
                                 'module mybrowserengine.dll gone\n')
        self.assertEqual(self.check()[0], 'PASS')

    def test_crlf_log(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK.replace('\n', '\r\n') + 'module authlogin.dll gone\r\n')
        self.assertEqual(self.check()[3], ['loaded:authlogin.dll@detclock.log'])

    def test_subfolder_log_is_read_and_named(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK + 'module authlogin.dll gone\n', folder=os.path.join('ours-1'))
        self.assertEqual(self.check()[3], ['loaded:authlogin.dll@ours-1/detclock.log'])

    def test_too_deep_log_is_not_read(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK + 'module authlogin.dll gone\n', folder=os.path.join('a', 'b', 'c'))
        self.assertEqual(self.check()[0], 'NOT-COMPARABLE')


class ProxyLogsTest(Case):
    def test_not_loaded_at_init_lines_are_no_evidence(self):
        """d3d8shot.c and detnet.c say 'not loaded' at the proxy's Init; a later LoadLibrary is not seen (M2)."""
        self.result()
        self.put('detnet.log', 'detnet: authlogin.dll is not loaded: the account login is not redirected\n')
        self.put('d3d8shot.log', 'safety: authlogin.dll not loaded at init (a later LoadLibrary is not patched)\n')
        verdict, _, _, fails, _ = self.check(allow=['BrowserEngine.dll'])
        self.assertEqual((verdict, fails), ('NOT-COMPARABLE', ['no-evidence:authlogin.dll']))
        verdict, _, _, fails, _ = self.check()
        self.assertEqual((verdict, fails), ('NOT-COMPARABLE', ['no-evidence:BrowserEngine.dll', 'no-evidence:authlogin.dll']))
        # with the module tracker's log they change nothing: it is the tracker that says "not loaded"
        self.put('detclock.log', CLEAN_DETCLOCK)
        self.assertEqual(self.check()[0], 'PASS')

    def test_a_later_load_after_a_not_loaded_at_init_line_fails(self):
        self.result()
        self.put('d3d8shot.log', 'safety: authlogin.dll not loaded at init (a later LoadLibrary is not patched)\n')
        self.put('detclock.log', CLEAN_DETCLOCK + 'module authlogin.dll at 02000000 (code 1-2): 3 imports patched\n')
        self.assertEqual(self.check()[3], ['loaded:authlogin.dll@detclock.log'])

    def test_authlogin_use_in_the_logs_fails(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK)
        self.put('detnet.log', 'authlogin InternetConnectA(127.100.1.2, 3800) = 0\n')
        self.assertEqual(self.check()[3], ['loaded:authlogin.dll@detnet.log'])
        self.put('detnet.log', '')
        self.put('d3d8shot.log', 'safety: authlogin.dll found, 4 of its user32 imports patched (MessageBoxA)\n')
        self.assertEqual(self.check()[3], ['loaded:authlogin.dll@d3d8shot.log'])

    def test_browserengine_register_call_fails(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK)
        self.put('d3d8shot.log', r'GetProcAddress(C:\x\release\BrowserEngine.dll, DllRegisterServer): the no-op given' + '\n')
        self.assertEqual(self.check()[3], ['loaded:BrowserEngine.dll@d3d8shot.log'])


class InstanceTest(Case):
    def test_a_clean_instance_is_not_load_evidence(self):
        """M1: a DLL absent from the instance folder says nothing of what the client loaded."""
        self.result()
        verdict, clean, checked, fails, notes = self.check(instance_dir=self.instance('client.exe', 'enb_vfs.dll'))
        self.assertEqual((verdict, clean, checked), ('NOT-COMPARABLE', 2, 2))
        self.assertEqual(fails, ['no-evidence:BrowserEngine.dll', 'no-evidence:authlogin.dll'])
        self.assertIn('instance=clean', notes)
        self.put('detnet.log', 'detnet: authlogin.dll is not loaded\n')       # nor do the proxies' init-time lines
        self.assertEqual(self.check(instance_dir=self.instance('client.exe'))[0], 'NOT-COMPARABLE')

    def test_a_clean_instance_and_the_tracker_pass_with_separate_items(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK)
        verdict, clean, checked, fails, notes = self.check(instance_dir=self.instance('client.exe'))
        self.assertEqual((verdict, clean, checked, fails), ('PASS', 4, 4, []))     # two loads, two presences
        rc, line = nolegacy.line_for(verdict, clean, checked, fails, 'RUN', notes)
        self.assertEqual(line, 'RES PASS 4/4 exit=0 fail=[] run=RUN instance=clean')

    def test_a_present_file_fails_even_with_no_tracker(self):
        self.result()
        verdict, _, _, fails, notes = self.check(instance_dir=self.instance('authlogin.dll'))
        self.assertEqual((verdict, fails), ('FAIL', ['present:authlogin.dll@instance']))
        self.assertIn('instance=present', notes)

    def test_files_in_the_instance_fail(self):
        self.result()
        self.assertEqual(self.check(instance_dir=self.instance('BrowserEngine.dll'))[3], ['present:BrowserEngine.dll@instance'])
        self.assertEqual(self.check(instance_dir=self.instance('AUTHLOGIN.DLL'))[3], ['present:authlogin.dll@instance'])

    def test_the_base_and_its_release_are_listed(self):
        self.result()
        self.assertEqual(self.check(instance_dir=self.instance('authlogin.dll', sub=''))[0], 'FAIL')

    def test_missing_instance_folder_is_not_evidence(self):
        self.result()
        verdict, _, _, fails, notes = self.check(instance_dir=os.path.join(self._tmp.name, 'nowhere'))
        self.assertEqual(verdict, 'NOT-COMPARABLE')
        self.assertEqual(len(fails), 2)
        self.assertTrue(any('not readable' in n for n in notes))


class ApplicabilityTest(Case):
    def test_retail_and_exact_are_not_checked(self):
        for tag in ('client-exact', 'retail-net7', 'retail-ea', 'next-portable'):
            self.result(tag)
            self.put('detclock.log', CLEAN_DETCLOCK + 'module authlogin.dll gone\n')
            verdict, _, _, fails, _ = self.check()
            self.assertEqual((verdict, fails), ('NA', [f'not-applicable:{tag}']), tag)

    def test_kind_from_e2e_log_and_override(self):
        self.put('e2e.log', 'x\nwindow tag next-transitional\n')
        self.put('detclock.log', CLEAN_DETCLOCK + 'module authlogin.dll gone\n')
        self.assertEqual(self.check()[0], 'FAIL')
        self.assertEqual(self.check(kind='client-exact')[0], 'NA')

    def test_unknown_kind_is_not_a_pass(self):
        self.put('detclock.log', CLEAN_DETCLOCK)
        self.assertEqual(self.check()[0], 'NOT-COMPARABLE')
        for kind in ('next-transitional', 'next-transitional-x64'):
            self.assertEqual(self.check(kind=kind)[0], 'PASS', kind)

    def test_mixed_tags_are_unknown(self):
        self.put('result-a.json', json.dumps({'window_tag': 'next-transitional'}))
        self.put('result-b.json', json.dumps({'window_tag': 'client-exact'}))
        self.assertIsNone(nolegacy.run_kind(self.run_dir))


class NothingTest(Case):
    def test_no_evidence_is_never_a_pass(self):
        self.result()
        verdict, _, _, fails, _ = self.check()
        self.assertEqual(verdict, 'NOT-COMPARABLE')
        self.assertEqual(fails, ['no-evidence:BrowserEngine.dll', 'no-evidence:authlogin.dll'])

    def test_a_tracker_that_logged_no_module_is_not_evidence(self):
        self.result()
        self.put('detclock.log', '# detclock: started\n')
        self.assertEqual(self.check()[0], 'NOT-COMPARABLE')

    def test_allow_removes_one_dll_and_is_named(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK + 'module authlogin.dll at 02000000 (code 1-2): 3 imports patched\n')
        verdict, clean, checked, fails, notes = self.check(allow=['authlogin.dll'])
        self.assertEqual((verdict, clean, checked, fails), ('PASS', 1, 1, []))
        rc, line = nolegacy.line_for(verdict, clean, checked, fails, 'RUN', notes)
        self.assertEqual((rc, line), (0, 'RES PASS 1/1 exit=0 fail=[] run=RUN allow=authlogin.dll'))
        self.assertEqual(self.check(allow=['authlogin.dll', 'BrowserEngine.dll'])[3], ['nothing-to-check'])


class CommandTest(Case):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = nolegacy.main(['check', self.run_dir, *args])
        return rc, out.getvalue().strip().split('\n')

    def test_pass_line(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK)
        rc, lines = self.run_cli()
        self.assertEqual((rc, lines), (0, [f'RES PASS 2/2 exit=0 fail=[] run={self.run_dir}']))

    def test_fail_line_has_the_evidence(self):
        self.result()
        self.put('detclock.log', CLEAN_DETCLOCK + 'module BrowserEngine.dll gone\n')
        rc, lines = self.run_cli()
        self.assertEqual(rc, 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith('RES FAIL 1/2 exit=1 fail=[loaded:BrowserEngine.dll@detclock.log] run='), lines[0])
        self.assertIn('"detclock.log: module BrowserEngine.dll gone"', lines[0])

    def test_na_and_no_evidence_exit_2_and_never_say_pass(self):
        self.result('client-exact')
        rc, lines = self.run_cli()
        self.assertEqual(rc, 2)
        self.assertTrue(lines[0].startswith('RES NA 0/0 exit=2 fail=[not-applicable:client-exact]'), lines[0])
        self.result()
        rc, lines = self.run_cli()
        self.assertEqual(rc, 2)
        self.assertTrue(lines[0].startswith('RES NOT-COMPARABLE '), lines[0])

    def test_missing_run_folder(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = nolegacy.main(['check', os.path.join(self._tmp.name, 'nope')])
        self.assertEqual(rc, 2)
        self.assertIn('no-run-folder', out.getvalue())

    def test_unknown_allow_name_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            nolegacy.main(['check', self.run_dir, '--allow', 'binkw32.dll'])


if __name__ == '__main__':
    unittest.main()
