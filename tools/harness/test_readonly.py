"""Tests of the read-only run's deny (readonly.py, T4), proved on fixture folders before it touches any instance: the
deny makes writes fail and reads work, the lift brings writes back and the ACLs byte-for-byte as they were (icacls
/save before and after), a crashed run's deny is lifted from its journal (by the next start and by `readonly.py
lift`), authlogin.log stays writable, and the refusals (retail, client-exact, no test server).

    python -m unittest discover -s tools/harness -p "test_readonly.py"
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import readonly  # noqa: E402

WIN = os.name == 'nt'


def write(path, data=b'x'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def can_write(path):
    try:
        with open(path, 'ab') as f:
            f.write(b'+')
        return True
    except PermissionError:
        return False


def can_create(path):
    try:
        with open(path, 'xb') as f:
            f.write(b'n')
        return True
    except PermissionError:
        return False


def junction(link, target):
    r = subprocess.run(['cmd', '/c', 'mklink', '/J', link, target], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stdout + r.stderr)


class Fixture(unittest.TestCase):
    """A tiny install: inst/release (an exe and a log), inst/Data/client/output (its own copy), and inst/Data/common, a
    junction to copy/common (the instance's data copy); shared/ stands for the shared data, never denied."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ro-fixture-')
        self.jdir = os.path.join(self.tmp, 'journal')
        self.inst = os.path.join(self.tmp, 'inst')
        self.rel = os.path.join(self.inst, 'release')
        self.data = os.path.join(self.inst, 'Data')
        self.copy = os.path.join(self.tmp, 'copy')
        self.shared = os.path.join(self.tmp, 'shared')
        write(os.path.join(self.rel, 'client.exe'), b'MZ')
        write(os.path.join(self.rel, 'enb_client.log'), b'old log\n')
        write(os.path.join(self.data, 'client', 'output', 'login.ini'), b'[login]\n')
        write(os.path.join(self.copy, 'common', 'deep', 'art.mix'), b'mix')
        write(os.path.join(self.shared, 'common', 'deep', 'art.mix'), b'mix')
        junction(os.path.join(self.data, 'common'), os.path.join(self.copy, 'common'))
        self.sid = readonly.current_sid()
        self.out = io.StringIO()

    def tearDown(self):
        with redirect_stdout(io.StringIO()):
            readonly.lift_all(self.jdir, force=True)
        # a failed test may leave a deny of its own: lift it before deleting
        for r in (self.copy, self.rel, self.data, self.inst):
            if os.path.exists(r):
                subprocess.run(['icacls', r, '/remove:d', f'*{self.sid}', '/T', '/C', '/Q'], capture_output=True)
        link = os.path.join(self.data, 'common')
        if os.path.lexists(link):
            os.rmdir(link)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def roots(self):
        return [self.copy, self.rel, self.data]

    def saved(self):
        return {r: readonly.save_acl(r) for r in (self.copy, self.rel, self.data, self.shared)}

    def apply(self, allow=()):
        return readonly.apply('fx', self.roots(), allow, forbid=[self.shared], jdir=self.jdir, log=self.out.write)


@unittest.skipUnless(WIN, 'Windows ACLs')
class TestFixtureProof(Fixture):
    def test_deny_then_lift_restores_acls_byte_for_byte(self):
        before = self.saved()
        entry = self.apply()
        self.assertTrue(os.path.exists(os.path.join(self.jdir, 'fx.json')))
        # writes fail: change, append, create, delete, also through the junction into the copy
        self.assertFalse(can_write(os.path.join(self.rel, 'enb_client.log')))
        self.assertFalse(can_write(os.path.join(self.data, 'client', 'output', 'login.ini')))
        self.assertFalse(can_write(os.path.join(self.data, 'common', 'deep', 'art.mix')))
        self.assertFalse(can_create(os.path.join(self.rel, 'new.txt')))
        self.assertFalse(can_create(os.path.join(self.data, 'common', 'new.txt')))
        with self.assertRaises(PermissionError):
            os.remove(os.path.join(self.rel, 'enb_client.log'))
        with self.assertRaises(PermissionError):
            os.makedirs(os.path.join(self.data, 'client', 'output', 'sub'))
        # reads work
        with open(os.path.join(self.data, 'common', 'deep', 'art.mix'), 'rb') as f:
            self.assertEqual(f.read(), b'mix')
        with open(os.path.join(self.rel, 'enb_client.log'), 'rb') as f:
            self.assertEqual(f.read(), b'old log\n')
        self.assertEqual(sorted(os.listdir(self.rel)), ['client.exe', 'enb_client.log'])
        # the shared data is untouched
        self.assertEqual(readonly.save_acl(self.shared), before[self.shared])
        self.assertTrue(can_write(os.path.join(self.shared, 'common', 'deep', 'art.mix')))
        # lift
        self.assertEqual(readonly.lift(entry, os.path.join(self.jdir, 'fx.json'), log=self.out.write), [])
        self.assertFalse(os.path.exists(os.path.join(self.jdir, 'fx.json')))
        self.assertEqual(self.saved(), before)                       # icacls /save before == after, every root
        for r in self.roots():
            self.assertEqual(readonly.denies_of(r, self.sid), [])
        self.assertTrue(can_write(os.path.join(self.rel, 'enb_client.log')))
        self.assertTrue(can_write(os.path.join(self.data, 'common', 'deep', 'art.mix')))
        self.assertTrue(can_create(os.path.join(self.rel, 'new.txt')))

    def test_shared_data_is_never_denied(self):
        with self.assertRaises(readonly.AclError):
            readonly.apply('fx', [self.rel, os.path.join(self.shared, 'common')], forbid=[self.shared],
                           jdir=self.jdir, log=self.out.write)
        with self.assertRaises(readonly.AclError):
            readonly.apply('fx', [self.tmp], forbid=[self.shared], jdir=self.jdir, log=self.out.write)
        self.assertEqual(readonly.denies_of(self.shared, self.sid), [])
        self.assertEqual(readonly.journals(self.jdir), [])

    def test_explicit_allow_on_a_child_refuses(self):
        child = os.path.join(self.rel, 'enb_client.log')
        before = readonly.save_acl(self.rel)
        subprocess.run(['icacls', child, '/grant', f'*{self.sid}:(W)', '/Q'], check=True, capture_output=True)
        with self.assertRaises(readonly.AclError) as e:
            self.apply()
        self.assertIn('explicit ACE', str(e.exception))
        self.assertEqual(readonly.journals(self.jdir), [])
        for r in self.roots():
            self.assertEqual(readonly.denies_of(r, self.sid), [])
        subprocess.run(['icacls', child, '/remove:g', f'*{self.sid}', '/Q'], check=True, capture_output=True)
        self.assertEqual(readonly.save_acl(self.rel), before)

    def test_authlogin_log_stays_writable(self):
        before = {r: readonly.save_acl(r) for r in self.roots()}
        auth = os.path.join(self.rel, 'authlogin.log')
        self.assertFalse(os.path.exists(auth))
        self.apply(allow=[auth])
        self.assertTrue(os.path.exists(auth))
        self.assertTrue(can_write(auth))                                 # append
        with open(auth, 'wb') as f:                                      # truncate and rewrite (CREATE_ALWAYS)
            f.write(b'authlogin\n')
        self.assertFalse(can_write(os.path.join(self.rel, 'enb_client.log')))
        self.assertFalse(can_create(os.path.join(self.rel, 'authlogin2.log')))
        _, problems = readonly.lift_instance('fx', self.jdir, log=self.out.write)
        self.assertEqual(problems, [])
        # the file stays (the next restoring prepare deletes it) with no explicit ACE left; the rest as before
        sddl = dict(readonly.parse_saved(readonly.save_acl(auth, tree=False)))['authlogin.log']
        self.assertEqual([a for a in readonly.aces(sddl) if 'ID' not in a[1]], [])
        os.remove(auth)
        for r in self.roots():
            self.assertEqual(readonly.save_acl(r), before[r])

    def test_crash_is_lifted_from_the_journal_by_the_next_start(self):
        before = self.saved()
        code = ('import os, sys; sys.path.insert(0, sys.argv[1]); import readonly; '
                'readonly.apply("fx", sys.argv[3:], (), jdir=sys.argv[2], log=lambda s: None); os._exit(3)')
        r = subprocess.run([sys.executable, '-c', code, HERE, self.jdir, *self.roots()], capture_output=True, text=True)
        self.assertEqual(r.returncode, 3, r.stderr)
        js = readonly.journals(self.jdir)
        self.assertEqual(len(js), 1)
        self.assertEqual(js[0][1]['roots'], [os.path.abspath(p) for p in self.roots()])
        self.assertFalse(can_write(os.path.join(self.rel, 'enb_client.log')))      # the crash left it
        # the next start (e2e's guard; Inst.prepare's lift_instance) lifts it first
        with redirect_stdout(io.StringIO()):
            with readonly.guard('fx', self.jdir):
                self.assertEqual(self.saved(), before)
        self.assertEqual(readonly.journals(self.jdir), [])

    def test_lift_command(self):
        before = self.saved()
        code = ('import os, sys; sys.path.insert(0, sys.argv[1]); import readonly; '
                'readonly.apply("fx", sys.argv[3:], (), jdir=sys.argv[2], log=lambda s: None); os._exit(3)')
        subprocess.run([sys.executable, '-c', code, HERE, self.jdir, *self.roots()], check=False, capture_output=True)
        self.assertEqual(len(readonly.journals(self.jdir)), 1)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'readonly.py'), 'status', '--journal-dir', self.jdir],
                           capture_output=True, text=True)
        self.assertIn('fx: pid', r.stdout)
        self.assertIn('DCLCRPDTCRSD', r.stdout)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'readonly.py'), 'lift', '--journal-dir', self.jdir],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('lifted fx', r.stdout)
        self.assertEqual(readonly.journals(self.jdir), [])
        self.assertEqual(self.saved(), before)

    def test_ctrl_c_inside_the_guard_lifts(self):
        before = self.saved()
        with self.assertRaises(KeyboardInterrupt):
            with redirect_stdout(io.StringIO()):
                with readonly.guard('fx', self.jdir):
                    self.apply()
                    self.assertFalse(can_write(os.path.join(self.rel, 'enb_client.log')))
                    raise KeyboardInterrupt
        self.assertEqual(readonly.journals(self.jdir), [])
        self.assertEqual(self.saved(), before)

    def test_lift_all_skips_a_live_run_unless_forced(self):
        before = self.saved()
        entry = self.apply()
        jpath = os.path.join(self.jdir, 'fx.json')
        entry['pid'] = os.getppid()                  # a live process other than this one
        with open(jpath, 'w', encoding='utf-8') as f:
            json.dump(entry, f)
        out = io.StringIO()
        self.assertEqual(readonly.lift_all(self.jdir, log=out.write), [])
        self.assertIn('still runs', out.getvalue())
        self.assertTrue(os.path.exists(jpath))
        self.assertEqual(readonly.lift_all(self.jdir, force=True, log=out.write), [])
        self.assertFalse(os.path.exists(jpath))
        self.assertEqual(self.saved(), before)

    def test_a_second_apply_over_a_journal_refuses(self):
        self.apply()
        with self.assertRaises(readonly.AclError):
            self.apply()
        readonly.lift_instance('fx', self.jdir, log=self.out.write)

    def test_junctions_must_lead_into_the_copy(self):
        self.assertEqual(readonly.junction_problems(self.data, self.copy), [])
        bad = readonly.junction_problems(self.data, os.path.join(self.tmp, 'elsewhere'))
        self.assertEqual(len(bad), 1)
        self.assertIn('not into the data copy', bad[0])

    def test_snapshot_follows_the_junction(self):
        snap = readonly.snapshot([('data', self.data)])
        self.assertIn('data/common/deep/art.mix', snap)
        write(os.path.join(self.copy, 'common', 'deep', 'art.mix'), b'changed')
        self.assertEqual(readonly.snapshot_diff(snap, readonly.snapshot([('data', self.data)])),
                         [('data/common/deep/art.mix', 'changed')])


class TestSyncCopy(unittest.TestCase):
    def test_copy_mirrors_and_leaves_the_source(self):
        tmp = tempfile.mkdtemp(prefix='ro-sync-')
        try:
            src, dst = os.path.join(tmp, 'src'), os.path.join(tmp, 'dst')
            write(os.path.join(src, 'a', 'b.txt'), b'b')
            write(os.path.join(src, 'c.txt'), b'c')
            write(os.path.join(dst, 'stale.txt'), b's')
            snap = readonly.snapshot([('s', src)])
            self.assertEqual(readonly.sync_copy(src, dst, log=lambda s: None), 2)
            self.assertEqual(readonly.sync_copy(src, dst, log=lambda s: None), 0)
            self.assertEqual(sorted(os.listdir(dst)), ['a', 'c.txt'])
            self.assertEqual(readonly.snapshot_diff(readonly.snapshot([('s', dst)]), snap), [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestChecks(unittest.TestCase):
    def test_snapshot_diff_ignores_authlogin(self):
        a = {'exe/client.exe': [1, 2, 'h'], 'exe/authlogin.log': [0, 1, 'e']}
        b = {'exe/client.exe': [1, 2, 'h'], 'exe/authlogin.log': [5, 9, 'f'], 'data/client/output/x.ini': [1, 1, 'x']}
        self.assertEqual(readonly.snapshot_diff(a, b, ignore=['exe/authlogin.log']),
                         [('data/client/output/x.ini', 'created')])

    def test_write_failures(self):
        lines = ['   14.51 proxy   write: exe:enb_client.log = ok',
                 '   14.53 proxy   write: data:client\\output\\login.ini = failed',
                 '   15.00 proxy   load: data:client\\ini\\x.ini = missing']
        self.assertEqual(readonly.write_failures(lines), ['write: data:client\\output\\login.ini = failed'])

    def test_probe_writes(self):
        exe = r'C:\i\inst\x\release'
        prot = [exe, r'C:\i\inst\x\Data', r'C:\i\rodata\x\Data']
        lines = [' 1 CreateFileA("enb_client.log", W, disposition 4) = failed',
                 ' 2 CreateFileA("..\\data\\client\\output\\login.ini", W, disposition 2) = ok',
                 ' 3 CreateFileA("..\\data\\client\\mixfiles\\global.th6", R, disposition 3) = ok',
                 ' 4 CreateFileA("C:\\u\\user\\logs\\enb_client.log", W, disposition 4) = ok',
                 ' 5 CreateFileA("tutorial.dat", R, disposition 1) = failed',
                 ' 6 CreateFileW("C:\\i\\rodata\\x\\Data\\common\\a.th6", RW, disposition 3) = ok']
        got = readonly.probe_writes(lines, exe, prot)
        self.assertEqual(len(got), 4)
        self.assertTrue(got[0].startswith('CreateFileA("enb_client.log"'))
        self.assertFalse(any('global.th6' in g or 'C:\\u\\user' in g for g in got))

    def test_denied_lines_and_verdict(self):
        tmp = tempfile.mkdtemp(prefix='ro-chk-')
        try:
            write(os.path.join(tmp, 'client-stderr.txt'), b'')
            write(os.path.join(tmp, 'events.log'), b'   1.0 proxy   write: exe:chat.log = ok\n')
            write(os.path.join(tmp, 'd3d8shot.log'), b' 1 CreateFileA("x.mix", R, disposition 3) = ok\n')
            write(os.path.join(tmp, 'outfiles.json'), json.dumps(
                {'instance_read': True, 'files': [{'root': 'user', 'rel': 'logs/enb_client.log', 'note': None}],
                 'deleted': []}).encode())
            snap = {'exe/client.exe': [1, 1, 'a']}
            res = readonly.check_run(tmp, snap, dict(snap), r'C:\i\release', [r'C:\i\release'])
            self.assertTrue(res['pass'], res)
            self.assertIn('PASS', readonly.summary(res))
            # each check fails on its own
            user = os.path.join(tmp, 'user')
            write(os.path.join(user, 'logs', 'enb_vfs.log'), b'open C:\\i\\release\\x: access denied\n')
            res = readonly.check_run(tmp, snap, dict(snap), r'C:\i\release', [r'C:\i\release'], user_root=user)
            self.assertFalse(res['pass'])
            self.assertEqual(len(res['access_denied']), 1)
            write(os.path.join(tmp, 'outfiles.json'), json.dumps(
                {'instance_read': True, 'files': [{'root': 'instance', 'rel': 'release/chat.log',
                                                   'note': 'FINDING: written into the instance'}],
                 'deleted': []}).encode())
            res = readonly.check_run(tmp, snap, {}, r'C:\i\release', [r'C:\i\release'])
            self.assertEqual(res['instance_leaks'], ['instance:release/chat.log'])
            self.assertEqual(res['snapshot_diff'], ['exe/client.exe removed'])
            self.assertIn('FAIL', readonly.summary(res))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestRefusal(unittest.TestCase):
    def inst(self, tag='next-transitional', retail=False, name='t4ro'):
        return types.SimpleNamespace(name=name, retail=retail, window_tag=tag, ea=False)

    def args(self, **kw):
        return types.SimpleNamespace(**{'retail': False, 'testserver': 'replay', **kw})

    def test_retail_refused(self):
        self.assertIn('retail', readonly.refusal(self.inst(tag='retail-net7', retail=True), self.args(retail=True)))

    def test_client_exact_refused(self):
        self.assertIn('retail', readonly.refusal(self.inst(tag='client-exact', retail=True), self.args()))

    def test_kind_not_honouring_the_roots_refused(self):
        self.assertIn('next-portable', readonly.refusal(self.inst(tag='next-portable'), self.args()))

    def test_needs_an_instance_and_the_test_server(self):
        self.assertIn('--instance', readonly.refusal(self.inst(name=None), self.args()))
        self.assertIn('--testserver', readonly.refusal(self.inst(), self.args(testserver=None)))

    def test_transitional_accepted(self):
        self.assertIsNone(readonly.refusal(self.inst(), self.args()))


class TestFlags(unittest.TestCase):
    def test_e2e_refuses_retail_and_other_commands(self):
        import e2e
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(e2e.main(['--read-only', '--retail', '--instance', 'rox', 'run', '_det_idle']), 2)
            self.assertEqual(e2e.main(['--read-only', 'list']), 2)
        self.assertIn('refused for retail', out.getvalue())

    def test_detrun_passes_it_on_and_refuses_retail_runs(self):
        import detrun
        a = detrun.parse_args(['_det_idle', '--ours', '1', '--read-only', '--testserver', 'replay'])
        self.assertIn('--read-only', a.extra_e2e)
        with self.assertRaises(SystemExit):
            detrun.parse_args(['_det_idle', '--retail', '1', '--ours', '1', '--read-only'])


@unittest.skipUnless(WIN, 'junctions')
class TestRelink(unittest.TestCase):
    def test_a_junction_leading_elsewhere_is_made_again(self):
        import clientrun
        tmp = tempfile.mkdtemp(prefix='ro-link-')
        try:
            a, b, link = os.path.join(tmp, 'shared'), os.path.join(tmp, 'copy'), os.path.join(tmp, 'inst-common')
            write(os.path.join(a, 'f.txt'), b'shared')
            write(os.path.join(b, 'f.txt'), b'copy')
            clientrun.Inst._link(a, link)
            clientrun.Inst._link(b, link)           # the read-only run's copy: re-pointed, the shared folder untouched
            with open(os.path.join(link, 'f.txt'), 'rb') as f:
                self.assertEqual(f.read(), b'copy')
            self.assertEqual(readonly.junction_problems(tmp, b), [])
            with open(os.path.join(a, 'f.txt'), 'rb') as f:
                self.assertEqual(f.read(), b'shared')
            clientrun.Inst._link(b, link)           # the same target: left as it is
            os.rmdir(link)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
