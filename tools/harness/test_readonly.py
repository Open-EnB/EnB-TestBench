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
import ctypes
import unittest
from unittest import mock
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


# How CPython 3.12.4+ makes tempfile.mkdtemp's folder on Windows (mode 0o700): a protected DACL without the
# auto-inherited flag, so the ACEs its children get carry no ID flag and read as explicit (the GitHub runner's case)
MKDTEMP_SDDL = 'D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)'


def mkdir_with_sddl(path, sddl):
    """CreateDirectoryW with the security descriptor sddl."""
    import ctypes.wintypes as wt

    class SA(ctypes.Structure):
        _fields_ = [('nLength', wt.DWORD), ('lpSecurityDescriptor', ctypes.c_void_p), ('bInheritHandle', wt.BOOL)]
    adv = ctypes.WinDLL('advapi32', use_last_error=True)
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wt.LPCWSTR, wt.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    k32.CreateDirectoryW.argtypes = [wt.LPCWSTR, ctypes.POINTER(SA)]
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    sd = ctypes.c_void_p()
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(sd), None):
        raise OSError(ctypes.get_last_error(), 'ConvertStringSecurityDescriptorToSecurityDescriptorW')
    try:
        sa = SA(ctypes.sizeof(SA), sd, False)
        if not k32.CreateDirectoryW(path, ctypes.byref(sa)):
            raise OSError(ctypes.get_last_error(), 'CreateDirectoryW')
    finally:
        k32.LocalFree(sd)


def explicit_children(top):
    """The GitHub runner's state: every folder and file below top carrying explicit (non-inherited) allow ACEs for
    SYSTEM, Administrators and OWNER RIGHTS, as its temp folders' children do."""
    r = subprocess.run(['icacls', os.path.join(top, '*'), '/grant', '*S-1-5-18:(F)', '*S-1-5-32-544:(F)',
                        '*S-1-3-4:(F)', '/T', '/C', '/Q'], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f'icacls /grant: {r.stdout}{r.stderr}')


def reset_tree(top):
    """Every ACL at and below top replaced by the one it inherits (icacls /reset): the fixture's folders and files
    then carry no explicit ACE, whatever the temp folder's maker gave them. apply()'s precheck stays as strict."""
    r = subprocess.run(['icacls', top, '/reset', '/T', '/C', '/Q'], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f'icacls /reset: {r.stdout}{r.stderr}')


class Fixture(unittest.TestCase):
    """A tiny install: inst/release (an exe and a log), inst/Data/client/output (its own copy), and inst/Data/common, a
    junction to copy/common (the instance's data copy); shared/ stands for the shared data, never denied."""

    EMULATE_MKDTEMP = False          # make the fixture's root as CPython 3.12.4+'s mkdtemp does (the runner's case)

    def setUp(self):
        if self.EMULATE_MKDTEMP:
            self.tmp = os.path.join(tempfile.gettempdir(), f'ro-fixture-emu-{os.getpid()}-{id(self)}')
            mkdir_with_sddl(self.tmp, MKDTEMP_SDDL)
        else:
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
        if self.EMULATE_MKDTEMP:
            explicit_children(self.tmp)
            refused = readonly.precheck(self.rel, self.sid)       # the runner's refusal, reproduced
            assert any('explicit ACE' in p for p in refused), refused
        # a temp folder's children may carry explicit ACEs (the GitHub runner's): reset to inheritance, then the
        # fixture must pass the precheck as it is, or the test is skipped, never passed
        reset_tree(self.tmp)
        problems = [p for r in (self.copy, self.rel, self.data, self.shared) for p in readonly.precheck(r, self.sid)]
        if problems:
            self.skipTest(f'the fixture cannot be made inherit-only here: {problems[:3]}')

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
        with self.assertRaises(PermissionError):         # rename
            os.rename(os.path.join(self.rel, 'enb_client.log'), os.path.join(self.rel, 'renamed.log'))
        with self.assertRaises(PermissionError):         # times (write attributes)
            os.utime(os.path.join(self.rel, 'client.exe'), (1, 1))
        with self.assertRaises(PermissionError):         # attributes
            os.chmod(os.path.join(self.rel, 'client.exe'), 0o444)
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
        with self.assertRaises(PermissionError):         # the allow has no delete (ALLOW_RIGHTS)
            os.remove(auth)
        with self.assertRaises(PermissionError):
            os.rename(auth, os.path.join(self.rel, 'moved.log'))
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


@unittest.skipUnless(WIN, 'Windows ACLs')
class TestSharedRefusal(Fixture):
    """The shared data (here self.shared, and the real shared_data(), always forbidden) is refused however it is
    reached; nothing is denied and no journal is left."""

    def refused(self, roots, allow=(), text=None):
        before = readonly.save_acl(self.shared)
        with self.assertRaises(readonly.AclError) as e:
            readonly.apply('fx', roots, allow, forbid=[self.shared], jdir=self.jdir, log=self.out.write)
        if text:
            self.assertIn(text, str(e.exception))
        self.assertEqual(readonly.save_acl(self.shared), before)
        self.assertEqual(readonly.denies_of(self.shared, self.sid), [])
        self.assertEqual(readonly.journals(self.jdir), [])
        for r in self.roots():
            self.assertEqual(readonly.denies_of(r, self.sid), [])
        return str(e.exception)

    def test_a_junction_root_is_refused(self):
        j = os.path.join(self.tmp, 'to-shared')
        junction(j, self.shared)
        try:
            self.refused([self.rel, j], text='a link')
            j2 = os.path.join(self.tmp, 'to-copy')     # a junction to anything else too: icacls would deny its target
            junction(j2, self.copy)
            self.refused([j2], text='a link')
            os.rmdir(j2)
        finally:
            os.rmdir(j)

    def test_an_8dot3_name_of_the_shared_data_is_refused(self):
        buf = ctypes.create_unicode_buffer(1024)
        ctypes.windll.kernel32.GetShortPathNameW(self.shared, buf, 1024)
        short = buf.value
        if not short or os.path.normcase(short) == os.path.normcase(self.shared):
            self.skipTest('no 8.3 name on this volume')
        self.assertEqual(readonly.canon(short), readonly.canon(self.shared))
        self.refused([short], text='never denies')

    def test_unc_and_device_paths_are_refused(self):
        drive, rest = os.path.splitdrive(self.shared)
        for p in (f'\\\\localhost\\{drive[0]}$' + rest, f'\\\\?\\UNC\\localhost\\{drive[0]}$' + rest,
                  f'\\\\?\\unc\\localhost\\{drive[0]}$' + rest, '\\\\.\\' + self.shared,
                  '\\\\?\\' + self.shared, '//localhost/' + drive[0] + '$' + rest.replace('\\', '/')):
            self.refused([self.rel, p], text='UNC')
        self.refused([self.rel], allow=['\\\\localhost\\x$\\a.log'], text='UNC')

    def test_a_link_below_a_root_into_the_shared_data_is_refused(self):
        evil = os.path.join(self.rel, 'evil')
        junction(evil, os.path.join(self.shared, 'common'))
        try:
            self.refused(self.roots(), text='shared data')
        finally:
            os.rmdir(evil)

    def test_a_chained_link_is_followed_to_its_end(self):
        hop = os.path.join(self.tmp, 'hop')
        junction(hop, self.shared)
        evil = os.path.join(self.rel, 'evil')
        junction(evil, hop)
        try:
            self.assertEqual(readonly.canon(evil), readonly.canon(self.shared))
            self.refused(self.roots(), text='shared data')
        finally:
            os.rmdir(evil)
            os.rmdir(hop)

    def test_a_relative_symlink_resolves_from_its_folder(self):
        evil = os.path.join(self.rel, 'evil')
        try:
            os.symlink(os.path.join('..', '..', 'shared'), evil, target_is_directory=True)
        except OSError:
            self.skipTest('no symbolic-link privilege')
        try:
            self.refused(self.roots(), text='shared data')
        finally:
            os.rmdir(evil)

    def test_a_link_leading_outside_the_roots_is_refused(self):
        out = os.path.join(self.tmp, 'outside')
        os.makedirs(out)
        evil = os.path.join(self.rel, 'out')
        junction(evil, out)
        try:
            self.refused(self.roots(), text='outside the denied folders')
        finally:
            os.rmdir(evil)

    def test_the_real_shared_data_is_always_forbidden(self):
        shared = readonly.shared_data()
        if not os.path.isdir(shared):
            self.skipTest('no shared data on this machine')
        before = readonly.save_acl(shared, tree=False)
        with self.assertRaises(readonly.AclError):
            readonly.apply('fx', [shared], jdir=self.jdir, log=self.out.write)    # no forbid given
        with self.assertRaises(readonly.AclError):
            readonly.apply('fx', [os.path.dirname(shared)], jdir=self.jdir, log=self.out.write)
        self.assertEqual(readonly.save_acl(shared, tree=False), before)
        self.assertEqual(readonly.journals(self.jdir), [])

    def test_allow_files_must_be_regular_files_inside_a_root(self):
        self.refused(self.roots(), allow=[os.path.join(self.tmp, 'elsewhere.log')], text='inside a denied folder')
        os.makedirs(os.path.join(self.rel, 'adir'))
        try:
            self.refused(self.roots(), allow=[os.path.join(self.rel, 'adir')], text='regular file')
        finally:
            os.rmdir(os.path.join(self.rel, 'adir'))

    def test_instance_data_itself_a_link(self):
        link = os.path.join(self.tmp, 'data-link')
        junction(link, self.data)
        try:
            self.assertIn('is a link itself', readonly.junction_problems(link, self.copy)[0])
        finally:
            os.rmdir(link)


@unittest.skipUnless(WIN, 'Windows ACLs')
class TestLiftPaths(Fixture):
    def test_lift_is_two_pass_whatever_the_order(self):
        before = self.saved()
        roots = [self.data, self.rel, self.copy]       # the instance's Data (its junction into the copy) first
        entry = readonly.apply('fx', roots, (), forbid=[self.shared], jdir=self.jdir, log=self.out.write)
        self.assertEqual(readonly.lift(entry, os.path.join(self.jdir, 'fx.json'), log=self.out.write), [])
        self.assertEqual(readonly.journals(self.jdir), [])
        self.assertEqual(self.saved(), before)

    def test_a_live_owner_is_never_lifted_unless_forced(self):
        before = self.saved()
        entry = self.apply()
        jpath = os.path.join(self.jdir, 'fx.json')
        entry['pid'] = os.getppid()
        readonly._write_json(jpath, entry)
        self.assertEqual(readonly.live_owner('fx', self.jdir), os.getppid())
        lifted, problems = readonly.lift_instance('fx', self.jdir, log=self.out.write, scan=False)
        self.assertFalse(lifted)
        self.assertTrue(problems[0].startswith('busy'))
        self.assertFalse(can_write(os.path.join(self.rel, 'enb_client.log')))
        self.assertEqual(readonly.lift_instance('fx', self.jdir, force=True, log=self.out.write, scan=False)[1], [])
        self.assertEqual(self.saved(), before)

    def test_a_lost_journal_is_recovered_from_the_folders(self):
        before = self.saved()
        auth = os.path.join(self.rel, 'authlogin.log')
        self.apply(allow=[auth])
        os.remove(os.path.join(self.jdir, 'fx.json'))                  # the journal lost
        found, problems = readonly.recover('fx', log=self.out.write,
                                           paths={'roots': self.roots(), 'allow': [auth]})
        self.assertTrue(found)
        self.assertEqual(problems, [])
        os.remove(auth)
        self.assertEqual(self.saved(), before)
        self.assertEqual(readonly.recover('fx', log=self.out.write,
                                          paths={'roots': self.roots(), 'allow': [auth]}), (False, []))

    def test_a_malformed_journal(self):
        jpath = os.path.join(self.jdir, 'fx.json')
        for bad in ('{}', '[]', '{"instance": "fx", "sid": "x", "pid": 1, "roots": [], "allow": []}', 'not json'):
            os.makedirs(self.jdir, exist_ok=True)
            with open(jpath, 'w', encoding='utf-8') as f:
                f.write(bad)
            self.assertIsNotNone(readonly._load(jpath)[1])
            self.assertEqual(readonly.journals(self.jdir), [(jpath, None)])
            self.assertTrue(readonly.lift(json.loads(bad) if bad.startswith(('{', '[')) else None))  # refused
            _, problems = readonly.lift_instance('fx', self.jdir, log=self.out.write, scan=False)
            self.assertTrue(problems)                                  # kept, said; never a crash
            os.remove(jpath)

    def test_pid_alive(self):
        self.assertTrue(readonly.pid_alive(os.getpid()))
        self.assertTrue(readonly.pid_alive(4))                         # System: not openable, but alive
        self.assertFalse(readonly.pid_alive(0))
        self.assertFalse(readonly.pid_alive('12'))
        self.assertFalse(readonly.pid_alive(True))
        self.assertFalse(readonly.pid_alive(0x7FFFFFF0))

    def test_repoint_data(self):
        import clientrun
        base = self.inst
        moved = clientrun.repoint_data(base, self.shared)
        self.assertEqual(moved, ['common'])
        self.assertEqual(readonly.canon(os.path.join(self.data, 'common')),
                         readonly.canon(os.path.join(self.shared, 'common')))
        self.assertEqual(clientrun.repoint_data(base, self.shared), [])


@unittest.skipUnless(WIN, 'junctions')
class TestRound2(Fixture):
    """Gemini's second review of #86: each finding's regression test."""

    def planted(self):
        # the client opened a data file for writing through the instance's junction (relative to its exe folder)
        return [' 9 CreateFileA("..\\Data\\common\\deep\\new.mix", W, disposition 2) = failed']

    def test_a_write_probe_through_a_repointed_junction_is_caught(self):
        import clientrun
        clientrun.repoint_data(self.inst, self.shared)      # the junction now leads to the shared data
        link = os.path.join(self.data, 'common')
        self.assertEqual(readonly.canon(link), readonly.canon(os.path.join(self.shared, 'common')))
        lines = self.planted()
        # the bug: the denied folders alone, compared canonically, miss it once the junction leads elsewhere
        self.assertEqual([l for l in lines if any(readonly.is_within(
            os.path.join(self.rel, '..\\Data\\common\\deep\\new.mix'), p) for p in (self.copy, self.rel))], [])
        # lexically under the instance's Data
        self.assertEqual(len(readonly.probe_writes(lines, self.rel, [self.copy, self.rel, self.data])), 1)
        # canonically in the shared data (e2e lists it among the probe-protected folders)
        self.assertEqual(len(readonly.probe_writes(lines, self.rel, [self.copy, self.rel, self.shared])), 1)
        # and directly into the shared data
        direct = [f' 9 CreateFileA("{os.path.join(self.shared, "common", "x.ini")}", W, disposition 2) = failed']
        self.assertEqual(len(readonly.probe_writes(direct, self.rel, [self.rel, self.shared])), 1)

    def test_check_run_fails_on_the_planted_probe(self):
        import clientrun
        out = os.path.join(self.tmp, 'run')
        write(os.path.join(out, 'client-stderr.txt'), b'')
        write(os.path.join(out, 'detnet.log'), b'..\\data\\client\\ini\\network.ini: served from memory with\n')
        write(os.path.join(out, 'events.log'), b'   1.0 proxy   load: exe:x = ok\n')
        write(os.path.join(out, 'd3d8shot.log'), ('\n'.join(self.planted()) + '\n').encode())
        write(os.path.join(out, 'outfiles.json'), json.dumps({'instance_read': True, 'files': [],
                                                              'deleted': []}).encode())
        clientrun.repoint_data(self.inst, self.shared)
        host = {'my_games': False, 'localappdata': False, 'virtualstore': {}}
        snap = {'exe/client.exe': [1, 1, 'a']}
        res = readonly.check_run(out, snap, dict(snap), self.rel, [self.copy, self.rel, self.data, self.shared],
                                 host_before=host, host_after=host)
        self.assertFalse(res['pass'])
        self.assertEqual(len(res['probe_writes']), 1)
        self.assertIn('write probe(s) into the install', readonly.summary(res))

    def test_close_checks_before_it_repoints(self):
        import e2e
        order = []
        stub = types.SimpleNamespace(_readonly_check=lambda: order.append('check'),
                                     _repoint=lambda: order.append('repoint'))
        e2e.Session._readonly_finish(stub)
        self.assertEqual(order, ['check', 'repoint'])

        def boom():
            order.append('check2')
            raise RuntimeError('check failed')
        stub._readonly_check = boom
        with self.assertRaises(RuntimeError):
            e2e.Session._readonly_finish(stub)
        self.assertEqual(order[-2:], ['check2', 'repoint'])         # the junctions go back however the check ends

    def test_prepare_refuses_a_live_owner_before_touching_anything(self):
        import clientrun
        jd = os.path.join(self.tmp, 'j2')
        saved_env = os.environ.get('ENB_READONLY_JOURNAL')
        os.environ['ENB_READONLY_JOURNAL'] = jd
        try:
            inst = clientrun.Inst('rotest-live', sys.executable)
            inst.base = self.inst
            roots_file = os.path.join(self.inst, inst.USER_ROOTS_FILE)
            write(roots_file, b'{}')
            killed = []
            inst.kill_stale = lambda: killed.append(1) or []
            readonly._write_json(os.path.join(jd, 'rotest-live.json'),
                                 {'instance': 'rotest-live', 'sid': self.sid, 'pid': os.getppid(),
                                  'roots': [self.rel], 'allow': []})
            with self.assertRaises(SystemExit) as e:
                inst.prepare(restore=True)
            self.assertIn('holds it', str(e.exception))
            self.assertTrue(os.path.exists(roots_file))             # its user roots kept
            self.assertEqual(killed, [])                            # its client not killed
        finally:
            if saved_env is None:
                os.environ.pop('ENB_READONLY_JOURNAL', None)
            else:
                os.environ['ENB_READONLY_JOURNAL'] = saved_env

    def test_lift_all_with_its_own_folder_never_scans_the_real_instances(self):
        os.makedirs(self.jdir, exist_ok=True)
        with open(os.path.join(self.jdir, 'fx.json'), 'w', encoding='utf-8') as f:
            f.write('{}')
        real = readonly.recover
        readonly.recover = lambda *a, **k: self.fail('scanned the real instance folders')
        try:
            problems = readonly.lift_all(self.jdir, log=self.out.write)
        finally:
            readonly.recover = real
        self.assertTrue(problems)                                   # the malformed journal said, kept

    def test_empty_roots_refused(self):
        with self.assertRaises(readonly.AclError):
            readonly.apply('fx', [], jdir=self.jdir, log=self.out.write)
        self.assertEqual(readonly.journals(self.jdir), [])


class TestCacheWrites(unittest.TestCase):
    def test_concurrent_writers_and_a_bad_cache(self):
        import threading
        tmp = tempfile.mkdtemp(prefix='ro-cache-')
        try:
            path = os.path.join(tmp, 'shared-hashes.json')
            errors = []

            def writer(i):
                try:
                    for k in range(25):
                        readonly._write_json(path, {'w': i, 'k': k})
                except Exception as e:      # noqa: BLE001
                    errors.append(e)
            ts = [threading.Thread(target=writer, args=(i,)) for i in range(6)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
            self.assertEqual(errors, [])
            with open(path, encoding='utf-8') as f:
                self.assertIn('w', json.load(f))                    # whole, never torn
            self.assertEqual([n for n in os.listdir(tmp) if n.endswith('.tmp')], [])
            # a writer of another process, simulated as a separate process writing at the same time
            code = ('import sys; sys.path.insert(0, sys.argv[1]); import readonly\n'
                    'for k in range(40): readonly._write_json(sys.argv[2], {"p": k})')
            procs = [subprocess.Popen([sys.executable, '-c', code, HERE, path]) for _ in range(3)]
            self.assertEqual([p.wait() for p in procs], [0, 0, 0])
            # a cache that is not an object, and a cache that cannot be written
            src = os.path.join(tmp, 'src')
            write(os.path.join(src, 'a.txt'), b'a')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('[1, 2]')
            self.assertEqual(list(readonly._src_hashes(src, path)), ['a.txt'])
            blocked = os.path.join(tmp, 'a-folder')
            os.makedirs(blocked)
            self.assertEqual(list(readonly._src_hashes(src, blocked)), ['a.txt'])     # OSError on save: tolerated
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_served_separators(self):
        tmp = tempfile.mkdtemp(prefix='ro-sv-')
        try:
            write(os.path.join(tmp, 'detnet.log'), b'..\\data/client/ini/network.ini: served from memory with\n'
                                                   b'auth.ini: served from memory with\n')
            self.assertEqual(readonly.detnet_served(tmp), {'network.ini': True, 'auth.ini': True})
            write(os.path.join(tmp, 'detnet.log'), b'ini:auth.ini: served from memory\nxnetwork.ini: served from memory\n')
            self.assertEqual(readonly.detnet_served(tmp), {'network.ini': False, 'auth.ini': True})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestSyncCopy(unittest.TestCase):
    def test_copy_mirrors_and_leaves_the_source(self):
        tmp = tempfile.mkdtemp(prefix='ro-sync-')
        try:
            src, dst = os.path.join(tmp, 'src'), os.path.join(tmp, 'dst')
            write(os.path.join(src, 'a', 'b.txt'), b'b')
            write(os.path.join(src, 'c.txt'), b'c')
            write(os.path.join(dst, 'stale.txt'), b's')
            snap = readonly.snapshot([('s', src)])
            cache = os.path.join(tmp, 'hashes.json')
            self.assertEqual(readonly.sync_copy(src, dst, log=lambda s: None, cache_path=cache)[0], 2)
            self.assertEqual(readonly.sync_copy(src, dst, log=lambda s: None, cache_path=cache)[0], 0)
            self.assertEqual(sorted(os.listdir(dst)), ['a', 'c.txt'])
            self.assertEqual(readonly.snapshot_diff(readonly.snapshot([('s', dst)]), snap), [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(WIN, 'junctions')
class TestSyncCopyKinds(unittest.TestCase):
    def test_mismatches_links_read_only_and_bytes(self):
        tmp = tempfile.mkdtemp(prefix='ro-sync2-')
        try:
            src, dst, other = (os.path.join(tmp, n) for n in ('src', 'dst', 'other'))
            write(os.path.join(src, 'f_was_dir'), b'file')
            write(os.path.join(src, 'd_was_file', 'x.txt'), b'x')
            write(os.path.join(src, 'same.bin'), b'AAAA')
            write(os.path.join(src, 'ro.txt'), b'new')
            write(os.path.join(src, 'linked', 'y.txt'), b'y')
            write(os.path.join(other, 'keep.txt'), b'keep')                # a junction's target: never entered
            write(os.path.join(dst, 'f_was_dir', 'inner.txt'), b'i')
            write(os.path.join(dst, 'd_was_file'), b'file')
            write(os.path.join(dst, 'ro.txt'), b'old')
            os.chmod(os.path.join(dst, 'ro.txt'), 0o444)
            junction(os.path.join(dst, 'linked'), other)
            write(os.path.join(dst, 'same.bin'), b'BBBB')                  # same size and time, other bytes
            st = os.stat(os.path.join(src, 'same.bin'))
            os.utime(os.path.join(dst, 'same.bin'), ns=(st.st_atime_ns, st.st_mtime_ns))
            cache = os.path.join(tmp, 'hashes.json')
            n, digest = readonly.sync_copy(src, dst, log=lambda s: None, cache_path=cache)
            self.assertEqual(n, 5)
            self.assertEqual(readonly.snapshot_diff(
                {k: v[2] if isinstance(v, list) else v for k, v in readonly.snapshot([('t', src)]).items()},
                {k: v[2] if isinstance(v, list) else v for k, v in readonly.snapshot([('t', dst)]).items()}), [])
            self.assertFalse(readonly.is_link(os.path.join(dst, 'linked')))
            with open(os.path.join(other, 'keep.txt'), 'rb') as f:
                self.assertEqual(f.read(), b'keep')
            self.assertEqual(readonly.sync_copy(src, dst, log=lambda s: None, cache_path=cache), (0, digest))
        finally:
            for dp, dn, fn in os.walk(tmp):
                for f in fn:
                    os.chmod(os.path.join(dp, f), 0o666)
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
            write(os.path.join(tmp, 'detnet.log'), b'..\\data\\client\\ini\\network.ini: served from memory with x\n'
                                                   b'..\\data\\client\\ini\\auth.ini: served from memory with y\n')
            write(os.path.join(tmp, 'events.log'), b'   1.0 proxy   write: exe:chat.log = ok\n')
            write(os.path.join(tmp, 'd3d8shot.log'), b' 1 CreateFileA("x.mix", R, disposition 3) = ok\n')
            write(os.path.join(tmp, 'outfiles.json'), json.dumps(
                {'instance_read': True, 'files': [{'root': 'user', 'rel': 'logs/enb_client.log', 'note': None}],
                 'deleted': []}).encode())
            snap = {'exe/client.exe': [1, 1, 'a']}
            host = {'my_games': False, 'localappdata': False, 'virtualstore': {}}
            kw = {'host_before': host, 'host_after': host}
            res = readonly.check_run(tmp, snap, dict(snap), r'C:\i\release', [r'C:\i\release'], **kw)
            self.assertTrue(res['pass'], res)
            self.assertEqual((res['event_count'], res['probe_count']), (1, 1))
            self.assertIn('PASS', readonly.summary(res))
            # each check fails on its own
            user = os.path.join(tmp, 'user')
            write(os.path.join(user, 'logs', 'enb_vfs.log'), b'open C:\\i\\release\\x: access denied\n')
            res = readonly.check_run(tmp, snap, dict(snap), r'C:\i\release', [r'C:\i\release'], user_root=user,
                                     **kw)
            self.assertFalse(res['pass'])
            self.assertEqual(len(res['access_denied']), 1)
            write(os.path.join(tmp, 'outfiles.json'), json.dumps(
                {'instance_read': True, 'files': [{'root': 'instance', 'rel': 'release/chat.log',
                                                   'note': 'FINDING: written into the instance'}],
                 'deleted': []}).encode())
            res = readonly.check_run(tmp, snap, {}, r'C:\i\release', [r'C:\i\release'], **kw)
            self.assertEqual(res['instance_leaks'], ['instance:release/chat.log'])
            self.assertEqual(res['snapshot_diff'], ['exe/client.exe removed'])
            self.assertIn('FAIL', readonly.summary(res))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestTestProfile(unittest.TestCase):
    """ENB_NET_PROFILE=test (C-NET-9 (a), C-PRC-11): neither network.ini nor auth.ini is opened; every other run is
    checked as before."""
    NET = b'..\\data\\client\\ini\\network.ini: served from memory with x\n'
    AUTH = b'..\\data\\client\\ini\\auth.ini: served from memory with y\n'
    HOOKS = b'detnet: the test server at 127.0.0.1\ndetnet: hooks installed\n'

    def run_check(self, detnet, other=(), hooks=True, **kw):
        """detnet: detnet.log's bytes after detnet.c's start-up lines (hooks True), or as given (None: no file)."""
        tmp = tempfile.mkdtemp(prefix='ro-tp-')
        try:
            write(os.path.join(tmp, 'client-stderr.txt'), b'')
            if detnet is not None:
                write(os.path.join(tmp, 'detnet.log'), self.HOOKS + detnet if hooks else detnet)
            write(os.path.join(tmp, 'events.log'), b'   1.0 proxy   write: exe:chat.log = ok\n')
            write(os.path.join(tmp, 'd3d8shot.log'), b' 1 CreateFileA("x.mix", R, disposition 3) = ok\n'
                  + ''.join(other).encode())
            write(os.path.join(tmp, 'outfiles.json'), json.dumps(
                {'instance_read': True, 'files': [{'root': 'user', 'rel': 'logs/enb_client.log', 'note': None}],
                 'deleted': []}).encode())
            snap = {'exe/client.exe': [1, 1, 'a']}
            host = {'my_games': False, 'localappdata': False, 'virtualstore': {}}
            return readonly.check_run(tmp, snap, dict(snap), r'C:\i\release', [r'C:\i\release'],
                                      host_before=host, host_after=host, **kw)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_the_check_reads_detnet_log_once(self):
        # the evidence and the opens come from one read: a second read that failed must not turn into "not opened"
        text = 'detnet: hooks installed\nnetwork.ini served from memory\n'
        with mock.patch.object(readonly, '_lines', side_effect=AssertionError('detnet.log read twice')):
            got = readonly.detnet_served('nowhere', (), True, text)
        self.assertEqual(got['network.ini'], False)
        self.assertIsNone(readonly.detnet_evidence('nowhere', text))

    def test_detnet_served_under_the_test_profile(self):
        tmp = tempfile.mkdtemp(prefix='ro-dn-')
        try:
            write(os.path.join(tmp, 'detnet.log'), self.HOOKS)
            self.assertEqual(readonly.detnet_served(tmp, (), True), {'network.ini': None, 'auth.ini': None})
            write(os.path.join(tmp, 'detnet.log'), self.HOOKS + self.NET)
            self.assertEqual(readonly.detnet_served(tmp, (), True), {'network.ini': False, 'auth.ini': None})
            opened = [' 1 CreateFileA("..\\data\\client\\ini\\auth.ini", R, disposition 3) = ok']
            self.assertEqual(readonly.detnet_served(tmp, opened, True), {'network.ini': False, 'auth.ini': False})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_positive_neither_opened_passes(self):
        res = self.run_check(b'', test_profile=True)
        self.assertTrue(res['pass'], res)
        self.assertTrue(res['test_profile'])
        self.assertEqual(res['detnet'], {'network.ini': None, 'auth.ini': None})
        self.assertIn('PASS', readonly.summary(res))

    def test_negative_either_opened_fails(self):
        for detnet, other in ((self.NET, ()), (self.AUTH, ()), (self.NET + self.AUTH, ()),
                              (b'', (' 2 CreateFileA("..\\data\\client\\ini\\network.ini", R, disposition 3) = ok\n',)),
                              (b'', (' 2 CreateFileW("C:\\i\\Data\\client\\ini\\auth.ini", R, disposition 3) = ok\n',))):
            res = self.run_check(detnet, other, test_profile=True)
            self.assertFalse(res['pass'], (detnet, other))
            line = readonly.summary(res)
            self.assertIn('FAIL', line)
            self.assertIn('test profile', line)
            self.assertNotIn('served from memory', line.split('test profile')[1].split('|')[0])

    def test_negative_load_event_naming_ini_fails(self):
        """A binding (b) load: line in events.log naming network.ini or auth.ini also fails under test_profile=True."""
        for name in ('network.ini', 'auth.ini'):
            tmp = tempfile.mkdtemp(prefix='ro-tp-ev-')
            try:
                write(os.path.join(tmp, 'client-stderr.txt'), b'')
                write(os.path.join(tmp, 'detnet.log'), self.HOOKS)
                write(os.path.join(tmp, 'events.log'), f'   1.0 proxy   load: data:client\\ini\\{name} = ok\n'.encode())
                write(os.path.join(tmp, 'd3d8shot.log'), b' 1 CreateFileA("x.mix", R, disposition 3) = ok\n')
                write(os.path.join(tmp, 'outfiles.json'), json.dumps(
                    {'instance_read': True, 'files': [], 'deleted': []}).encode())
                snap = {'exe/client.exe': [1, 1, 'a']}
                host = {'my_games': False, 'localappdata': False, 'virtualstore': {}}
                res = readonly.check_run(tmp, snap, dict(snap), r'C:\i\release', [r'C:\i\release'],
                                         host_before=host, host_after=host, test_profile=True)
                self.assertFalse(res['pass'], name)
                self.assertIs(res['detnet'][name], False)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_no_free_slot_names_the_real_file_read(self):
        """detnet.c's other line that names a file: the real one is read (no free slot): opened, so FAIL."""
        for name in ('network.ini', 'auth.ini'):
            line = f'..\\data\\client\\ini\\{name}: no free slot; the real file is read\n'.encode()
            res = self.run_check(line, test_profile=True)
            self.assertFalse(res['pass'], name)
            self.assertIs(res['detnet'][name], False)
            self.assertIn('opened', readonly.summary(res))
        # a line naming a file in any other words is evidence of an open too
        self.assertFalse(self.run_check(b'  [Auth] x=auth.ini\n', test_profile=True)['pass'])

    def test_no_evidence_fails_closed(self):
        """The absence of an open is shown only by a detnet.log that could have shown it."""
        for detnet, hooks in ((None, True), (b'', False), (b'  \r\n', False), (b'detnet: the test server at x\n', False),
                              (self.HOOKS + b'detnet: the program lacks one of the six file imports: the ini files '
                               b'are read as they are\n', False)):
            res = self.run_check(detnet, hooks=hooks, test_profile=True)
            self.assertFalse(res['pass'], detnet)
            self.assertTrue(any('no evidence' in n for n in res['not_checked']), res['not_checked'])
            self.assertIn('no evidence', readonly.summary(res))
        res = self.run_check(b'', test_profile=True)           # with the hooks line and no open: PASS
        self.assertTrue(res['pass'], res)
        # an unreadable detnet.log (a folder in its place) is no evidence either
        tmp = tempfile.mkdtemp(prefix='ro-ev-')
        try:
            os.makedirs(os.path.join(tmp, 'detnet.log'))
            self.assertIn('unreadable', readonly.detnet_evidence(tmp))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_no_evidence_is_not_asked_of_other_runs(self):
        res = self.run_check(None)
        self.assertEqual(res['not_checked'], [])      # only the old failure: network.ini not served
        self.assertEqual(res['detnet'], {'network.ini': False, 'auth.ini': None})

    def test_other_runs_unchanged(self):
        """Without the test profile: both served passes; network.ini not served fails; auth.ini opened, not served
        fails; an unread auth.ini passes. The default is the old check."""
        res = self.run_check(self.NET + self.AUTH)
        self.assertTrue(res['pass'], res)
        self.assertFalse(res['test_profile'])
        self.assertEqual(res['detnet'], {'network.ini': True, 'auth.ini': True})
        self.assertTrue(self.run_check(self.NET)['pass'])
        res = self.run_check(b'')
        self.assertFalse(res['pass'])
        self.assertEqual(res['detnet'], {'network.ini': False, 'auth.ini': None})
        self.assertIn('does not show network.ini served from memory', readonly.summary(res))
        self.assertEqual(res, self.run_check(b'', test_profile=False))

    def test_authlogin_allowed_only_with_the_dll(self):
        tmp = tempfile.mkdtemp(prefix='ro-al-')
        try:
            self.assertFalse(readonly.holds_authlogin(tmp))
            write(os.path.join(tmp, 'authlogin.log'))
            self.assertFalse(readonly.holds_authlogin(tmp))
            write(os.path.join(tmp, 'authlogin.dll'))
            self.assertTrue(readonly.holds_authlogin(tmp))
            self.assertFalse(readonly.holds_authlogin(os.path.join(tmp, 'authlogin.dll')))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_authlogin_write_without_allow_is_a_diff(self):
        """check_run with no ignore (an instance without the DLL): a written authlogin.log fails the run; with the
        ignore (an instance with it) it passes, as before."""
        before = {'exe/client.exe': [1, 1, 'a']}
        after = dict(before, **{'exe/authlogin.log': [5, 9, 'f']})
        self.assertTrue(readonly.snapshot_diff(before, after, ignore=[]))
        self.assertEqual(readonly.snapshot_diff(before, after, ignore=['exe/authlogin.log']), [])


@unittest.skipUnless(WIN, 'Windows ACLs')
class TestAuthloginCondition(Fixture):
    """C-PRC-8 through the callers e2e uses (allowed_files into apply; snapshot_ignore into snapshot_diff), for an
    instance with and without release\\authlogin.dll."""
    def run_case(self, with_dll):
        if with_dll:
            write(os.path.join(self.rel, 'authlogin.dll'), b'MZ')
        auth = os.path.join(self.rel, 'authlogin.log')
        allow = readonly.allowed_files(self.inst, self.rel)
        roots = [('exe', self.rel)]
        before = readonly.snapshot(roots)
        self.apply(allow=allow)
        writable = can_write(auth) if os.path.exists(auth) else can_create(auth)
        self.assertFalse(can_write(os.path.join(self.rel, 'enb_client.log')))
        _, problems = readonly.lift_instance('fx', self.jdir, log=self.out.write)
        self.assertEqual(problems, [])
        return auth, allow, writable, before, roots

    def test_with_the_dll_the_log_is_allowed_and_ignored(self):
        auth, allow, writable, before, roots = self.run_case(True)
        self.assertEqual(allow, [auth])
        self.assertTrue(writable)                      # the ACL allowance held while the deny did
        after = readonly.snapshot(roots)
        self.assertEqual(readonly.snapshot_ignore(self.rel), ['exe/authlogin.log'])
        self.assertEqual(readonly.snapshot_diff(before, after, ignore=readonly.snapshot_ignore(self.rel)), [])

    def test_without_the_dll_the_log_is_denied_and_a_diff(self):
        auth, allow, writable, before, roots = self.run_case(False)
        self.assertEqual(allow, [])
        self.assertFalse(writable)                     # no allowance: the folder's deny held for this file too
        self.assertFalse(os.path.exists(auth))
        self.assertEqual(readonly.snapshot_ignore(self.rel), [])
        write(auth, b'written anyway\n')              # were it written (the deny failed), it is a snapshot diff
        after = readonly.snapshot(roots)
        diff = readonly.snapshot_diff(before, after, ignore=readonly.snapshot_ignore(self.rel))
        self.assertEqual([k for k, _ in diff], ['exe/authlogin.log'])

    def test_a_folder_named_authlogin_dll_is_no_dll(self):
        os.makedirs(os.path.join(self.rel, 'authlogin.dll'))
        self.assertEqual(readonly.allowed_files(self.inst, self.rel), [])
        self.assertEqual(readonly.snapshot_ignore(self.rel), [])


class TestNotVacuous(unittest.TestCase):
    def test_u3a_stderr_line_is_access_denied(self):
        tmp = tempfile.mkdtemp(prefix='ro-den-')
        try:
            p = os.path.join(tmp, 'client-stderr.txt')
            write(p, b'enb: user folder setup failed: C:\\runs\\7\\user\\settings\\: 5 Access is denied\n')
            self.assertEqual(len(readonly.denied_lines([p])), 1)
            write(p, b'open: Permission denied\n')
            self.assertEqual(len(readonly.denied_lines([p])), 1)
            write(p, b'frame 5 drawn; 25 items\n')
            self.assertEqual(readonly.denied_lines([p]), [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_nothing_to_read_fails(self):
        tmp = tempfile.mkdtemp(prefix='ro-empty-')
        try:
            write(os.path.join(tmp, 'outfiles.json'), json.dumps({'instance_read': True, 'files': [],
                                                                  'deleted': []}).encode())
            host = {'my_games': False, 'localappdata': False, 'virtualstore': {}}
            res = readonly.check_run(tmp, {}, {}, r'C:\i\release', [r'C:\i\release'], host_before=host,
                                     host_after=host)
            self.assertFalse(res['pass'])
            self.assertEqual(set(res['not_checked']), {'the install snapshot is empty', 'events.log missing or empty',
                                                       'no d3d8shot log', 'no CreateFile probe line',
                                                       'client-stderr.txt missing'})
            self.assertEqual(res['detnet'], {'network.ini': False, 'auth.ini': None})
            self.assertIn('not checked', readonly.summary(res))
            res = readonly.check_run(tmp, {'a': 'dir'}, {'a': 'dir'}, 'C:\\i', ['C:\\i'])
            self.assertEqual(res['host'], ['the host state was not taken'])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_detnet_served(self):
        tmp = tempfile.mkdtemp(prefix='ro-dn-')
        try:
            write(os.path.join(tmp, 'detnet.log'), b'..\\data\\client\\ini\\network.ini: served from memory with\n')
            self.assertEqual(readonly.detnet_served(tmp), {'network.ini': True, 'auth.ini': None})
            opened = [' 1 CreateFileA("..\\data\\client\\ini\\auth.ini", R, disposition 3) = ok']
            self.assertEqual(readonly.detnet_served(tmp, opened), {'network.ini': True, 'auth.ini': False})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_host_problems(self):
        a = {'my_games': False, 'localappdata': False, 'virtualstore': {'x/y.ini': [1, 2]}}
        b = {'my_games': True, 'localappdata': False, 'virtualstore': {'x/y.ini': [1, 3], 'x/z.ini': [1, 1]}}
        self.assertEqual(readonly.host_problems(a, b), ['Documents\\My Games\\Earth & Beyond exists',
                                                        'VirtualStore\\x/y.ini changed',
                                                        'VirtualStore\\x/z.ini created'])

    @unittest.skipUnless(WIN, 'known folders')
    def test_host_state_reads(self):
        h = readonly.host_state()
        self.assertEqual(set(h), {'my_games', 'localappdata', 'virtualstore'})
        self.assertIsNotNone(readonly.known_folder('local_appdata'))

    def test_sddl_parse(self):
        sid = 'S-1-5-21-1-2-3-1001'
        s = f'O:BAG:SYD:PAI(D;OICI;DCLCRPDTCRSD;;;{sid})(A;;FA;;;SY)S:AI(AU;SA;FA;;;WD)'
        self.assertTrue(readonly.dacl_protected(s))
        self.assertEqual(len(readonly.aces(s)), 2)                    # the SACL's ACE left out
        self.assertTrue(readonly.is_our_deny(readonly.deny_aces(s, sid)[0]))
        self.assertFalse(readonly.dacl_protected('D:AI(A;ID;FA;;;SY)'))
        self.assertFalse(readonly.dacl_protected('O:PSD:AI(A;ID;FA;;;SY)'))

    @unittest.skipUnless(WIN, 'SIDs')
    def test_sddl_aliases_resolve(self):
        # the GitHub runner's account is the built-in Administrator: icacls /save writes its SID as 'LA'
        la = readonly.sid_of('LA')
        self.assertTrue(la.startswith('S-1-5-21-') and la.endswith('-500'), la)
        sddl = 'D:AI(D;OICI;DCLCRPDTCRSD;;;LA)(A;;FA;;;LA)(A;OICIID;FA;;;SY)'
        self.assertEqual(len(readonly.deny_aces(sddl, la)), 1)
        self.assertTrue(readonly.is_our_deny(readonly.deny_aces(sddl, la.lower())[0]))
        self.assertEqual(len(readonly.explicit_allows(sddl, la)), 1)
        self.assertEqual(readonly.sid_of('SY'), 'S-1-5-18')
        self.assertEqual(readonly.sid_of('s-1-5-18'), 'S-1-5-18')
        self.assertEqual(readonly.deny_aces(sddl, 'S-1-5-18'), [])

    def test_is_within_needs_a_separator(self):
        self.assertFalse(readonly.is_within(r'C:\x\ClientPOC_EA\inst\a', r'C:\x\ClientPOC'))
        self.assertTrue(readonly.is_within(r'C:\x\ClientPOC\inst\a', r'c:\X\clientpoc'))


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
    def test_e2e_refuses_before_the_guard(self):
        import e2e
        jd = tempfile.mkdtemp(prefix='ro-j-')
        saved_env = os.environ.get('ENB_READONLY_JOURNAL')
        try:
            os.environ['ENB_READONLY_JOURNAL'] = jd
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(e2e.main(['--read-only', '--instance', 'rox', '--exe',
                                           r'C:\nowhere\enb_transitional_client.exe', 'run', '_det_idle']), 2)
            self.assertIn('needs --testserver', out.getvalue())
            self.assertNotIn('lifted', out.getvalue())
        finally:
            if saved_env is None:
                os.environ.pop('ENB_READONLY_JOURNAL', None)
            else:
                os.environ['ENB_READONLY_JOURNAL'] = saved_env
            shutil.rmtree(jd, ignore_errors=True)
        self.assertEqual(e2e.READONLY_RESULTS, [])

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


@unittest.skipUnless(WIN, 'Windows ACLs')
class TestMkdtempLikeRoot(unittest.TestCase):
    def test_the_runner_condition_is_reproduced_and_reset(self):
        top = os.path.join(tempfile.gettempdir(), f'ro-emu-{os.getpid()}')
        mkdir_with_sddl(top, MKDTEMP_SDDL)
        try:
            write(os.path.join(top, 'a', 'b.txt'))
            explicit_children(top)
            sid = readonly.current_sid()
            self.assertTrue(any('explicit ACE' in p for p in readonly.precheck(top, sid)))   # the runner's refusal
            reset_tree(top)
            self.assertEqual(readonly.precheck(top, sid), [])
        finally:
            shutil.rmtree(top, ignore_errors=True)


class TestFixtureProofOnMkdtempRoot(TestFixtureProof):
    """The whole fixture proof again on the runner's state: a protected root as CPython 3.12.4+'s mkdtemp makes it,
    every child with explicit allow ACEs; the fixture's reset must make it usable, the precheck unchanged."""
    EMULATE_MKDTEMP = True


class TestLiftPathsOnMkdtempRoot(TestLiftPaths):
    EMULATE_MKDTEMP = True


if __name__ == '__main__':
    unittest.main()
