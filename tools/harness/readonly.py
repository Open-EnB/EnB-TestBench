"""The read-only install run (T4; EnB-Next's phase-2 user-files design, section 8 "The read-only test", and section 11
item 1; contract 1.4 C-PRC-8 and appendix C 1; test plan G2a).

With the instance's exe and data folders denied to writers, a client that honours the per-user roots
(clientrun.USER_ROOT_KINDS, today next-transitional) must run its scenarios as it does on a writable install, leave
every file of the install unchanged, and try no write there.

The deny. One deny ACE for the current user's SID on each protected folder, inherited by files and subfolders:
icacls `(OI)(CI)(WD,AD,WEA,WA,DE,DC)` (SDDL rights DCLCRPDTCRSD, 0x10156): write data / add file, append data / add
subdirectory, write extended attributes, write attributes, delete, delete child. Not FILE_GENERIC_WRITE: it holds
SYNCHRONIZE and READ_CONTROL, and denying SYNCHRONIZE fails every open, reads too. WRITE_DAC and WRITE_OWNER are not
denied, so the ACE can always be lifted. No elevation, no change of owner: only folders the user owns and may change
the DACL of.

The protected folders (e2e.py --read-only):
  - the instance's release\\ (the exe folder) and Data\\ (its own Data\\client\\ini and output, and the junctions);
  - the instance's data COPY, CLIENT_DATA_ROOT\\rodata\\<instance>\\Data, a copy of CLIENT_DATA_ROOT\\Data that the
    instance's junctions point at for a read-only run (clientrun.Inst(data_root=...)). The shared
    CLIENT_DATA_ROOT\\Data is NEVER denied: icacls does not propagate an ACE through a junction, and a write through a
    junction is checked against the target's own ACL, so the target must be a folder of the run's own. apply()
    refuses any protected root that is or lies inside the shared data, and an instance whose junctions lead anywhere
    but into its copy.

The one exception (C-PRC-8): release\\authlogin.log, which retail's authlogin.dll (loaded by the transitional client)
writes into the instance. apply() creates it empty before the deny and gives it an EXPLICIT allow ACE for the same
rights: Windows orders explicit ACEs before inherited ones, so that one file stays writable while the folder's
inherited deny holds for every other file (a new file still cannot be created there: the folder denies add-file).
lift() removes that allow too; the file itself is harness-made, not in the pristine snapshot, and the next restoring
prepare deletes it.

Before the deny, apply() checks that no file or folder below a protected root carries an explicit ACE or a protected
DACL (an explicit allow on a child would beat the inherited deny; a protected child would not inherit it). After it,
every entry below each root must hold the deny (icacls /save, read back).

Lifted on every path:
  - the journal: before any ACE is set, JOURNAL_DIR\\<instance>.json records the roots, the allowed files, the SID,
    the PID and the time; lift() removes the journal only when every ACE it names is gone;
  - e2e's Session.close lifts as soon as the client is dead, before the harness's own cleanup (the proxy, the
    Mss32.dll swap back, the outfiles record); e2e's main lifts again in a finally (Ctrl-C, a crash in a session);
  - the next start: clientrun.Inst.prepare lifts the instance's leftover journal before it writes anything;
  - clientrun.py clean lifts before it removes an instance (and removes its data copy);
  - by hand: python tools/harness/readonly.py lift [--instance NAME] [--force]  (every journal; one whose owner PID
    still runs is skipped unless --force).

    python tools/harness/readonly.py lift [--instance NAME] [--force] [--journal-dir DIR]
    python tools/harness/readonly.py status [--journal-dir DIR]       the journals and each root's deny ACEs, if any

Standard library only (icacls.exe, whoami-free: the SID from the process token through ctypes).
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

RIGHTS = '(WD,AD,WEA,WA,DE,DC)'
DENY_SPEC = '(OI)(CI)' + RIGHTS
SDDL_RIGHTS = 'DCLCRPDTCRSD'            # icacls /save's form of the deny's rights (0x10156)
MASK = 0x10156
ALLOW_FILES = ('release/authlogin.log',)    # C-PRC-8's one known third-party write (base-relative)
AUTHLOGIN_REL = ALLOW_FILES[0]
EXIT_WRONG = 'read-only'


# ---------------------------------------------------------------- where

def client_data_root():
    import clientrun
    return clientrun.CLIENT_DATA_ROOT


def rodata_root():
    return os.path.join(client_data_root(), 'rodata')


def journal_dir():
    return os.environ.get('ENB_READONLY_JOURNAL') or os.path.join(rodata_root(), 'journal')


def data_copy(instance):
    """The instance's own data copy (the target of its junctions in a read-only run)."""
    return os.path.join(rodata_root(), instance, 'Data')


def shared_data():
    return os.path.join(client_data_root(), 'Data')


def _norm(p):
    p = os.fspath(p)
    if p.startswith('\\\\?\\UNC\\'):
        p = '\\\\' + p[8:]
    elif p.startswith('\\\\?\\'):
        p = p[4:]
    return os.path.normcase(os.path.abspath(p))


def is_within(path, root):
    path, root = _norm(path), _norm(root)
    return path == root or path.startswith(root.rstrip('\\') + '\\')


# ---------------------------------------------------------------- the SID

def current_sid():
    """The process token's user SID, as S-1-5-..."""
    if os.name != 'nt':
        raise SystemExit('readonly: Windows only')
    adv, k32 = ctypes.WinDLL('advapi32', use_last_error=True), ctypes.WinDLL('kernel32', use_last_error=True)
    adv.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
    adv.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
    k32.GetCurrentProcess.restype = wt.HANDLE
    tok = wt.HANDLE()
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0008, ctypes.byref(tok)):    # TOKEN_QUERY
        raise OSError(ctypes.get_last_error(), 'OpenProcessToken')
    try:
        n = wt.DWORD()
        adv.GetTokenInformation(tok, 1, None, 0, ctypes.byref(n))                         # TokenUser
        buf = ctypes.create_string_buffer(n.value)
        if not adv.GetTokenInformation(tok, 1, buf, n, ctypes.byref(n)):
            raise OSError(ctypes.get_last_error(), 'GetTokenInformation')
        psid = ctypes.c_void_p.from_buffer(buf).value                                     # TOKEN_USER.User.Sid
        s = ctypes.c_wchar_p()
        if not adv.ConvertSidToStringSidW(psid, ctypes.byref(s)):
            raise OSError(ctypes.get_last_error(), 'ConvertSidToStringSidW')
        out = s.value
        k32.LocalFree(ctypes.cast(s, ctypes.c_void_p))
        return out
    finally:
        k32.CloseHandle(tok)


# ---------------------------------------------------------------- icacls

class AclError(Exception):
    pass


def icacls(*args):
    r = subprocess.run(['icacls', *args], capture_output=True, text=True, errors='replace')
    if r.returncode:
        raise AclError(f'icacls {" ".join(args)}: exit {r.returncode}: {(r.stdout + r.stderr).strip()}')
    return r.stdout


def save_acl(path, tree=True):
    """icacls /save of path (and, tree, everything below it; icacls follows junctions there): the raw bytes."""
    fd, tmp = tempfile.mkstemp(suffix='.acl')
    os.close(fd)
    try:
        icacls(path, '/save', tmp, *(['/T'] if tree else []), '/C', '/Q')
        with open(tmp, 'rb') as f:
            return f.read()
    finally:
        os.remove(tmp)


def parse_saved(data):
    """[(relative name, SDDL)] of an icacls /save file (UTF-16LE, a name line then its SDDL line)."""
    text = data.decode('utf-16-le').lstrip('﻿')
    lines = [l for l in text.splitlines() if l != '']
    return list(zip(lines[0::2], lines[1::2]))


_ACE = re.compile(r'\(([^()]*)\)')


def aces(sddl):
    """[(type, flags, rights, sid)] of the DACL part of an SDDL string."""
    d = sddl.split('S:')[0]
    out = []
    for m in _ACE.finditer(d):
        parts = m.group(1).split(';')
        if len(parts) >= 6:
            out.append((parts[0], parts[1], parts[2], parts[5]))
    return out


def dacl_protected(sddl):
    return bool(re.match(r'D:P', sddl))


def deny_aces(sddl, sid):
    return [a for a in aces(sddl) if a[0] == 'D' and a[3].upper() == sid.upper()]


def is_our_deny(ace):
    return ace[0] == 'D' and ace[2].upper() in (SDDL_RIGHTS, f'0X{MASK:X}')


def denies_of(path, sid, tree=True):
    """[(name, [deny ACE])] of every entry at or below path that holds a deny ACE for sid."""
    return [(n, d) for n, s in parse_saved(save_acl(path, tree)) if (d := deny_aces(s, sid))]


def precheck(root, sid):
    """What stops a deny on root from holding below it: [problem text]. An explicit ACE (no ID flag) or a protected
    DACL on any entry below root, and any deny ACE for sid already on root (lift would take it away)."""
    problems = []
    entries = parse_saved(save_acl(root))
    for i, (name, sddl) in enumerate(entries):
        if i == 0:
            if deny_aces(sddl, sid):
                problems.append(f'{name}: already holds a deny ACE for the user (not this run\'s): refused')
            continue
        if dacl_protected(sddl):
            problems.append(f'{name}: protected DACL (would not inherit the deny)')
        explicit = [a for a in aces(sddl) if 'ID' not in a[1]]
        if explicit:
            problems.append(f'{name}: explicit ACE(s) {explicit} (an explicit allow would beat the inherited deny)')
    return problems


def verify_denied(root, sid, allowed=()):
    """[problem text]: every entry at or below root must hold our deny (explicit at root, inherited below); an allowed
    file must hold, before it, an explicit allow for sid."""
    problems = []
    allowed = {_norm(a) for a in allowed}
    parent = os.path.dirname(os.path.abspath(root))
    for i, (name, sddl) in enumerate(parse_saved(save_acl(root))):
        ours = [a for a in deny_aces(sddl, sid) if is_our_deny(a)]
        if not ours:
            problems.append(f'{name}: no deny ACE')
            continue
        if i == 0 and 'ID' in ours[0][1]:
            problems.append(f'{name}: the deny is not explicit at the root')
        if _norm(os.path.join(parent, name)) in allowed:
            al = [a for a in aces(sddl) if a[0] == 'A' and a[3].upper() == sid.upper() and 'ID' not in a[1]]
            if not al:
                problems.append(f'{name}: the allowed file has no explicit allow')
    return problems


# ---------------------------------------------------------------- the journal

def _journal_path(instance, jdir=None):
    return os.path.join(jdir or journal_dir(), f'{instance}.json')


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


def journals(jdir=None):
    jdir = jdir or journal_dir()
    if not os.path.isdir(jdir):
        return []
    out = []
    for n in sorted(os.listdir(jdir)):
        if n.endswith('.json'):
            p = os.path.join(jdir, n)
            try:
                with open(p, encoding='utf-8') as f:
                    out.append((p, json.load(f)))
            except (OSError, ValueError):
                out.append((p, None))
    return out


def pid_alive(pid):
    if not pid:
        return False
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))        # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = wt.DWORD()
        return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259     # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


# ---------------------------------------------------------------- apply / lift

def apply(instance, roots, allow_files=(), forbid=(), jdir=None, sid=None, log=print):
    """Deny writes on each of roots (in order) for the current user, allow_files kept writable; journal first.
    forbid: folders no root may be or lie inside (the shared data). Returns the journal entry. On any failure
    everything already set is lifted before the error is raised."""
    sid = sid or current_sid()
    roots = [os.path.abspath(r) for r in roots]
    allow_files = [os.path.abspath(a) for a in allow_files]
    for r in roots:
        if not os.path.isdir(r):
            raise AclError(f'{r}: not a folder')
        for f in forbid:
            if is_within(r, f) or is_within(f, r):
                raise AclError(f'{r}: is or holds {f}, which a read-only run never denies')
    jpath = _journal_path(instance, jdir)
    if os.path.exists(jpath):
        raise AclError(f'{jpath}: a journal of an earlier deny is still there: lift it first (readonly.py lift)')
    problems = [p for r in roots for p in precheck(r, sid)]
    if problems:
        raise AclError('the deny would not hold: ' + '; '.join(problems[:10])
                       + (f' (+{len(problems) - 10} more)' if len(problems) > 10 else ''))
    entry = {'instance': instance, 'sid': sid, 'pid': os.getpid(), 'time': time.strftime('%Y-%m-%dT%H:%M:%S'),
             'rights': DENY_SPEC, 'roots': roots, 'allow': allow_files}
    _write_json(jpath, entry)           # before any ACE: a crash from here on is lifted from the journal
    try:
        for a in allow_files:
            if not os.path.exists(a):
                open(a, 'ab').close()
            icacls(a, '/grant', f'*{sid}:{RIGHTS}', '/Q')
        for r in roots:
            icacls(r, '/deny', f'*{sid}:{DENY_SPEC}', '/Q')
        problems = [p for r in roots for p in verify_denied(r, sid, allow_files)]
        if problems:
            raise AclError('the deny does not cover: ' + '; '.join(problems[:10]))
    except BaseException:
        lift(entry, jpath, log=log)
        raise
    log(f'read-only: denied {DENY_SPEC} to the user on {len(roots)} folder(s); allowed {len(allow_files)} file(s); '
        f'journal {os.path.basename(jpath)}')
    return entry


def lift(entry, jpath=None, log=print):
    """Removes every ACE the journal entry set (each root's deny ACEs for its SID, each allowed file's allow), then
    checks that no deny ACE for the SID is left at or below any root; the journal goes only then. Returns [problem]."""
    sid = entry['sid']
    problems = []
    for a in entry.get('allow', ()):
        if os.path.exists(a):
            try:
                icacls(a, '/remove:g', f'*{sid}', '/Q')
            except AclError as e:
                problems.append(str(e))
    for r in entry.get('roots', ()):
        if not os.path.exists(r):
            continue
        try:
            icacls(r, '/remove:d', f'*{sid}', '/Q')
            left = denies_of(r, sid)
            if left:
                problems.append(f'{r}: deny ACEs left: {left[:5]}')
        except AclError as e:
            problems.append(str(e))
    if problems:
        log('read-only: LIFT INCOMPLETE: ' + '; '.join(problems))
    elif jpath and os.path.exists(jpath):
        os.remove(jpath)
    return problems


def lift_instance(instance, jdir=None, log=print):
    """Lifts the instance's journal, if any (whatever its owner: the caller is about to own the instance).
    Returns (lifted, problems)."""
    jpath = _journal_path(instance, jdir)
    if not os.path.exists(jpath):
        return False, []
    try:
        with open(jpath, encoding='utf-8') as f:
            entry = json.load(f)
    except (OSError, ValueError) as e:
        return False, [f'{jpath}: unreadable ({e}): lift by hand (icacls ROOT /remove:d *SID)']
    problems = lift(entry, jpath, log=log)
    if not problems:
        log(f'read-only: lifted the deny of {instance} (journal of pid {entry.get("pid")}, {entry.get("time")})')
    return True, problems


def lift_all(jdir=None, force=False, log=print):
    """Lifts every journal; one whose owner PID still runs is skipped unless force. Returns [problem]."""
    problems = []
    for jpath, entry in journals(jdir):
        if entry is None:
            problems.append(f'{jpath}: unreadable')
            continue
        if not force and entry.get('pid') != os.getpid() and pid_alive(entry.get('pid')):
            log(f'read-only: {entry.get("instance")}: its run (pid {entry.get("pid")}) still runs: skipped '
                '(--force lifts it)')
            continue
        p = lift(entry, jpath, log=log)
        if not p:
            log(f'read-only: lifted {entry.get("instance")} ({len(entry.get("roots", []))} folder(s))')
        problems += p
    return problems


class guard:
    """with guard(instance): ... -- whatever ends the block (a return, an error, Ctrl-C: KeyboardInterrupt; Ctrl-Break
    is turned into one while it runs), the instance's journal is lifted on the way out, and a leftover one on the way
    in. e2e's main runs the sessions of a --read-only run inside it."""
    def __init__(self, instance, jdir=None, log=print):
        self.instance, self.jdir, self.log = instance, jdir, log
        self.problems = []
        self._old = None

    def __enter__(self):
        lifted, p = lift_instance(self.instance, self.jdir, self.log)
        if p:
            raise AclError(f'{self.instance}: a leftover deny could not be lifted: {"; ".join(p)}')
        import signal
        if hasattr(signal, 'SIGBREAK'):
            def brk(*_):
                raise KeyboardInterrupt('Ctrl-Break')
            try:
                self._old = signal.signal(signal.SIGBREAK, brk)
            except ValueError:          # not the main thread
                self._old = None
        return self

    def __exit__(self, *exc):
        import signal
        if self._old is not None:
            signal.signal(signal.SIGBREAK, self._old)
        _, self.problems = lift_instance(self.instance, self.jdir, self.log)
        return False


# ---------------------------------------------------------------- the data copy

def sync_copy(src, dst, log=print):
    """dst made a copy of src (files compared by size and mtime, copy2 keeps the time; extras removed). src is only
    read. Returns the number of files copied."""
    n = 0
    os.makedirs(dst, exist_ok=True)
    for dirpath, dirnames, filenames in os.walk(src):
        rel = os.path.relpath(dirpath, src)
        out = os.path.normpath(os.path.join(dst, rel))
        os.makedirs(out, exist_ok=True)
        have = set(os.listdir(out))
        want = set(dirnames) | set(filenames)
        for extra in sorted(have - want):
            p = os.path.join(out, extra)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
        for fn in filenames:
            a, b = os.path.join(dirpath, fn), os.path.join(out, fn)
            sa = os.stat(a)
            sb = os.stat(b) if os.path.exists(b) else None
            if sb is None or sa.st_size != sb.st_size or sa.st_mtime_ns != sb.st_mtime_ns:
                shutil.copy2(a, b)
                n += 1
    if n:
        log(f'read-only: data copy: {n} file(s) copied from the shared data')
    return n


def junction_problems(inst_data, copy):
    """[problem]: every junction under the instance's Data must lead into its data copy."""
    import clientrun
    out = []
    for dirpath, _, links in clientrun._walk_own(inst_data):
        for d in links:
            p = os.path.join(dirpath, d)
            try:
                t = os.readlink(p)
            except OSError as e:
                out.append(f'{p}: unreadable link ({e})')
                continue
            if not is_within(t, copy):
                out.append(f'{os.path.relpath(p, inst_data)} -> {t}: not into the data copy')
    return out


# ---------------------------------------------------------------- snapshots

def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def snapshot(roots):
    """{label/rel (lower case): [size, mtime_ns, sha256] or 'dir'} of every file and folder under each (label, path)
    of roots, following junctions (the data they lead to is part of the install)."""
    snap = {}
    for label, top in roots:
        if not top or not os.path.isdir(top):
            continue
        for dirpath, dirnames, filenames in os.walk(top, followlinks=True):
            rel_dir = os.path.relpath(dirpath, top).replace('\\', '/')
            if rel_dir != '.':
                snap[f'{label}/{rel_dir}'.lower()] = 'dir'
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, top).replace('\\', '/')
                st = os.stat(full)
                snap[f'{label}/{rel}'.lower()] = [st.st_size, st.st_mtime_ns, _sha256(full)]
    return snap


def snapshot_diff(before, after, ignore=()):
    """[(key, what)]: created, removed or changed entries, ignore's keys left out."""
    ignore = {k.lower() for k in ignore}
    out = []
    for k in sorted(set(before) | set(after)):
        if k in ignore:
            continue
        a, b = before.get(k), after.get(k)
        if a == b:
            continue
        out.append((k, 'created' if a is None else 'removed' if b is None else 'changed'))
    return out


# ---------------------------------------------------------------- the run's checks

_WRITE_FAILED = re.compile(r'\bwrite: (\S.*?) = failed\b')
_PROBE = re.compile(r'CreateFile[AW]\("([^"]*)", ([A-Z]*), disposition (\d+)\) = (\w+)')
_DENIED = re.compile(r'access[ _-]?denied|ERROR_ACCESS_DENIED|\berror 5\b|\(5\)|0x0*5\b', re.I)


def write_failures(lines):
    """The 'write: TARGET = failed' lines (the events' file lines)."""
    return [m.group(0) for l in lines if (m := _WRITE_FAILED.search(l))]


def probe_writes(lines, exe_dir, protected):
    """The probe lines (the proxy's CreateFileA / W lines) of an open with write access or a creating disposition
    (1 CREATE_NEW, 2 CREATE_ALWAYS, 4 OPEN_ALWAYS, 5 TRUNCATE_EXISTING) whose path, relative to exe_dir (the client's
    working folder) when not absolute, lies in one of the protected folders."""
    out = []
    for l in lines:
        m = _PROBE.search(l)
        if not m:
            continue
        path, access, disp = m.group(1), m.group(2), int(m.group(3))
        if 'W' not in access and disp not in (1, 2, 4, 5):
            continue
        full = path if os.path.isabs(path) else os.path.join(exe_dir, path)
        if any(is_within(full, p) for p in protected):
            out.append(m.group(0))
    return out


def _lines(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read().splitlines()
    except OSError:
        return []


def denied_lines(paths):
    """[(file name, line)] of access-denied diagnostics in the given files (the DLL's log, the client's stderr)."""
    out = []
    for p in paths:
        for l in _lines(p):
            if _DENIED.search(l):
                out.append((os.path.basename(p), l.strip()[:200]))
    return out


def instance_leaks(out_dir):
    """The outfiles record's instance-leak FINDINGs and removals from the instance (C-PRC-8), or None (no record)."""
    import outfiles
    try:
        with open(os.path.join(out_dir, outfiles.RECORD), encoding='utf-8') as f:
            got = json.load(f)
    except (OSError, ValueError):
        return None
    leaks = [f'instance:{r["rel"]}' for r in got.get('files', [])
             if r.get('root') == 'instance' and outfiles.is_finding(r)]
    removed = [f'instance:{d["rel"]} removed' for d in got.get('deleted', []) if not d.get('note')]
    if not got.get('instance_read'):
        leaks.append('the instance was not read (no pristine snapshot)')
    return leaks + removed


def check_run(out_dir, before, after, exe_dir, protected, user_root=None, ignore=()):
    """The read-only run's verdict: {'pass', 'snapshot_diff', 'instance_leaks', 'write_failed', 'probe_writes',
    'access_denied', 'lines'}. Written to RUN\\readonly.json by the caller."""
    events = _lines(os.path.join(out_dir, 'events.log'))
    probes = []
    for n in ('d3d8shot.log', 'd3d8shot_stamps.log'):
        probes += _lines(os.path.join(out_dir, n))
    diag = [os.path.join(out_dir, 'client-stderr.txt')]
    if user_root and os.path.isdir(os.path.join(user_root, 'logs')):
        diag += [os.path.join(user_root, 'logs', n) for n in sorted(os.listdir(os.path.join(user_root, 'logs')))
                 if n.lower().startswith('enb_vfs')]
    res = {
        'snapshot_entries': len(before),
        'snapshot_diff': [f'{k} {w}' for k, w in snapshot_diff(before, after, ignore)],
        'instance_leaks': instance_leaks(out_dir),
        'write_failed': write_failures(events),
        'probe_writes': sorted(set(probe_writes(probes, exe_dir, protected))),
        'access_denied': denied_lines(diag),
    }
    res['pass'] = (not res['snapshot_diff'] and res['instance_leaks'] == [] and not res['write_failed']
                   and not res['probe_writes'] and not res['access_denied'])
    return res


def summary(res):
    if res['pass']:
        return (f'read-only: PASS: {res["snapshot_entries"]} install entries unchanged; no instance leak, no failed '
                'write, no write probe into the install, no access-denied diagnostics (readonly.json)')
    parts = []
    if res['snapshot_diff']:
        parts.append(f'install changed: {", ".join(res["snapshot_diff"][:8])}')
    if res['instance_leaks'] is None:
        parts.append('no outfiles record to read')
    elif res['instance_leaks']:
        parts.append(f'instance leak: {", ".join(res["instance_leaks"][:8])}')
    if res['write_failed']:
        parts.append(f'{len(res["write_failed"])} failed write(s): {"; ".join(sorted(set(res["write_failed"]))[:6])}')
    if res['probe_writes']:
        parts.append(f'{len(res["probe_writes"])} write probe(s) into the install: {"; ".join(res["probe_writes"][:6])}')
    if res['access_denied']:
        parts.append(f'{len(res["access_denied"])} access-denied line(s): '
                     f'{"; ".join(f"{n}: {l}" for n, l in res["access_denied"][:4])}')
    return 'read-only: FAIL: ' + ' | '.join(parts) + ' (readonly.json)'


# ---------------------------------------------------------------- e2e's use

def refusal(inst, args):
    """Why e2e --read-only cannot run this launch, or None."""
    import clientrun
    if not inst.name:
        return 'needs --instance (the deny goes on an instance of its own, never the shared release folder)'
    if getattr(args, 'retail', False) or inst.retail:
        return ('refused for retail and client-exact: they write in place by design (C-PRC-8: enb_client.log, '
                'chat.log, Data\\client\\output); a read-only install is a test of a client that honours the '
                'per-user roots')
    if inst.window_tag not in clientrun.USER_ROOT_KINDS:
        return (f'refused for window tag {inst.window_tag or "none"}: only a kind that honours the per-user roots '
                f'({", ".join(clientrun.USER_ROOT_KINDS)})')
    if getattr(inst, 'ea', False):
        return 'refused with --ea'
    if not getattr(args, 'testserver', None):
        return ('needs --testserver: under antprox (/REPLAY, --live) antprox starts the client and rewrites the '
                "instance's ini\\auth.ini at that start, so there is no point between the harness's last write and "
                'the launch to deny at')
    if os.environ.get('ENB_E2E_USER_ROOT'):
        return 'refused with ENB_E2E_USER_ROOT (test only)'
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description='The read-only run\'s deny: lift what a journal records, or show it.')
    ap.add_argument('command', choices=['lift', 'status'])
    ap.add_argument('--instance', help='lift: only this instance\'s journal (whatever its owner)')
    ap.add_argument('--force', action='store_true', help='lift: also journals whose owner PID still runs')
    ap.add_argument('--journal-dir', help='the journal folder (default CLIENT_DATA_ROOT\\rodata\\journal)')
    a = ap.parse_args(argv)
    sys.path.insert(0, HERE)
    jdir = a.journal_dir
    if a.command == 'status':
        js = journals(jdir)
        if not js:
            print(f'read-only: no journal in {jdir or journal_dir()}')
        for p, e in js:
            if e is None:
                print(f'{p}: unreadable')
                continue
            print(f'{e["instance"]}: pid {e["pid"]} ({"running" if pid_alive(e["pid"]) else "gone"}), {e["time"]}')
            for r in e['roots']:
                d = denies_of(r, e['sid'], tree=False) if os.path.exists(r) else 'missing'
                print(f'  {r}: {d or "no deny ACE"}')
        return 0
    if a.instance:
        lifted, problems = lift_instance(a.instance, jdir)
        if not lifted and not problems:
            print(f'read-only: no journal for {a.instance}')
    else:
        problems = lift_all(jdir, force=a.force)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
