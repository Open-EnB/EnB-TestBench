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
    instance's junctions point at for the run (clientrun.Inst(data_root=...); pointed back at the shared data after
    the lift, clientrun.repoint_data). Synced and verified by content before each session (sync_copy: every file's
    SHA-256 against the shared file's, the shared hashes cached by size and time).

The shared CLIENT_DATA_ROOT\\Data is NEVER denied. icacls does not propagate an ACE through a junction, and a write
through one is checked against the target's own ACL, so the target must be a folder of the run's own; but icacls
given a junction AS a root writes the deny onto its target. So apply(), whoever calls it:
  - always forbids shared_data(), with any folders the caller adds;
  - compares canonical paths (os.path.realpath: GetFinalPathNameByHandle, which resolves junctions, symbolic links,
    subst drives, 8.3 short names and the \\\\?\\ and \\\\.\\ prefixes; case folded);
  - refuses a root given as a UNC or device path (\\\\server\\share, \\\\localhost\\C$, \\\\?\\UNC\\..., \\\\.\\...)
    and a root that is itself a link;
  - refuses any link below a root that does not resolve inside one of the roots (so a junction into the shared data
    under the instance is refused, chained and relative links included).

The one exception (C-PRC-8): release\\authlogin.log, which retail's authlogin.dll (loaded by the transitional client)
writes into the instance. apply() creates it empty before the deny and gives it an EXPLICIT allow ACE for write data,
append, write attributes and EAs (ALLOW_RIGHTS: no delete; a regular file, not a link, inside a root, or refused):
Windows orders explicit ACEs before inherited ones, so that one file stays writable while the folder's inherited deny
holds for every other file (no new file can be created there: the folder denies add-file). lift() removes that allow
too; the file itself is harness-made, not in the pristine snapshot, and the next restoring prepare deletes it.

Before the deny, apply() checks that no file or folder below a protected root carries an explicit ACE or a protected
DACL (an explicit allow on a child would beat the inherited deny; a protected child would not inherit it). After it,
every entry below each root must hold the deny (icacls /save, read back).

Lifted on every path:
  - the journal: before any ACE is set, JOURNAL_DIR\\<instance>.json (flushed to disk) records the roots, the allowed
    files, the SID, the PID and the time; lift() removes every ACE first, then checks every root and allowed file, and
    removes the journal only when no deny and no allow for the SID is left;
  - e2e's Session.close lifts as soon as the client is dead, before the harness's own cleanup (the proxy, the
    Mss32.dll swap back, the outfiles record); e2e's main lifts again on every way out (guard: an error, Ctrl-C,
    Ctrl-Break);
  - the next start: clientrun.Inst.prepare lifts the instance's leftover before it writes anything;
  - clientrun.py clean lifts before it removes an instance and its data copy, and sweeps orphaned copies;
  - by hand: python tools/harness/readonly.py lift [--instance NAME] [--force].
A journal whose owner PID still runs is never lifted unless forced (prepare refuses, clean keeps the instance as busy).
A lost or malformed journal: lift_instance scans the instance's canonical folders (the copy, release\\, Data\\ and
authlogin.log) for this user's deny (our rights only) and allow ACEs and removes them, the shared-data refusal kept.

    python tools/harness/readonly.py lift [--instance NAME] [--force] [--journal-dir DIR]
    python tools/harness/readonly.py status [--journal-dir DIR]       the journals and each root's deny ACEs, if any

Standard library only (icacls.exe; the SID from the process token, the known folders through ctypes).
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

RIGHTS = '(WD,AD,WEA,WA,DE,DC)'
DENY_SPEC = '(OI)(CI)' + RIGHTS
ALLOW_RIGHTS = '(WD,AD,WEA,WA)'         # authlogin.log: write, append, attributes, EAs; no delete
SDDL_RIGHTS = 'DCLCRPDTCRSD'            # icacls /save's form of the deny's rights (0x10156)
MASK = 0x10156
ALLOW_FILES = ('release/authlogin.log',)    # C-PRC-8's one known third-party write (base-relative)
AUTHLOGIN_REL = ALLOW_FILES[0]
FILE_ATTRIBUTE_DIRECTORY = 0x10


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
    if not instance:
        raise ValueError('a read-only data copy needs an instance name')
    return os.path.join(rodata_root(), instance, 'Data')


def shared_data():
    return os.path.join(client_data_root(), 'Data')


def instance_base(instance):
    return os.path.join(client_data_root(), 'inst', instance)


def canonical_paths(instance):
    """The folders and file a read-only run of the instance denies and allows (the journal's, when it is lost)."""
    base = instance_base(instance)
    return {'roots': [data_copy(instance), os.path.join(base, 'release'), os.path.join(base, 'Data')],
            'allow': [os.path.join(base, *AUTHLOGIN_REL.split('/'))]}


# ---------------------------------------------------------------- canonical paths

def _strip_prefix(p):
    if p[:8].upper() == '\\\\?\\UNC\\':
        return '\\\\' + p[8:]
    if p[:4] in ('\\\\?\\', '\\\\.\\'):
        return p[4:]
    return p


def is_unc(p):
    """A UNC or device path (\\\\server\\share, \\\\?\\UNC\\..., \\\\.\\...), however it is spelled."""
    p = os.fspath(p).replace('/', '\\')
    return p.startswith('\\\\')


def canon(p):
    """The canonical form of p: \\\\?\\ and \\\\.\\ prefixes stripped, then os.path.realpath (Windows: the final path
    of the opened file or folder, through junctions, symbolic links, subst drives and 8.3 names), case folded."""
    p = _strip_prefix(os.fspath(p).replace('/', '\\'))
    return os.path.normcase(_strip_prefix(os.path.realpath(os.path.abspath(p))))


def is_within(path, root):
    path, root = canon(path), canon(root)
    return path == root or path.startswith(root.rstrip('\\') + '\\')


def is_link(p):
    """A junction, symbolic link or other reparse point (never followed)."""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_reparse_tag', 0))


def _walk_links(top):
    """Every link at or below top (top included when it is one), never entering one: [path]."""
    out = []
    if is_link(top):
        return [top]
    for dirpath, dirnames, filenames in os.walk(top):
        keep = []
        for d in dirnames:
            p = os.path.join(dirpath, d)
            (out.append(p) if is_link(p) else keep.append(d))
        dirnames[:] = keep
        out += [os.path.join(dirpath, f) for f in filenames if is_link(os.path.join(dirpath, f))]
    return out


def link_problems(roots, forbid):
    """[problem]: a link below a root that leads outside every root, or into or around a forbidden folder."""
    out = []
    for r in roots:
        for p in _walk_links(r):
            t = canon(p)                # the final target, every hop of a chain and a relative link resolved
            if any(is_within(t, f) or is_within(f, t) for f in forbid):
                out.append(f'{p} -> {t}: leads into the shared data')
            elif not any(is_within(t, x) for x in roots):
                out.append(f'{p} -> {t}: leads outside the denied folders')
    return out


def junction_problems(inst_data, copy):
    """[problem]: the instance's Data must not be a link, and every link below it must lead into its data copy, and
    the copy must hold no link."""
    out = []
    if is_link(inst_data):
        return [f'{inst_data}: is a link itself']
    for p in _walk_links(inst_data):
        if not is_within(p, copy) and not is_within(canon(p), copy):
            out.append(f'{os.path.relpath(p, inst_data)} -> {canon(p)}: not into the data copy')
    if os.path.isdir(copy):
        out += [f'{p}: a link inside the data copy' for p in _walk_links(copy)]
    return out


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
    k32.CloseHandle.argtypes = [wt.HANDLE]
    k32.LocalFree.argtypes = [ctypes.c_void_p]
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


def pid_alive(pid):
    """Whether a process with this PID runs (a process this user may not open counts as running)."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.OpenProcess.restype = wt.HANDLE
    k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    h = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ctypes.get_last_error() == 5        # ERROR_ACCESS_DENIED: it exists; 87 (invalid parameter): gone
    try:
        code = wt.DWORD()
        return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259     # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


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
    text = data.decode('utf-16-le').lstrip('\ufeff')
    lines = [l for l in text.splitlines() if l != '']
    return list(zip(lines[0::2], lines[1::2]))


_ACE = re.compile(r'\(([^()]*)\)')
# SDDL: [O:owner][G:group][D:flags(aces)][S:flags(aces)]; a SID is 'S-1-...' or a two-letter alias
_SID_TOKEN = r'(?:S-\d+(?:-\d+)+|[A-Z]{2})'
_DACL = re.compile(r'^(?:O:' + _SID_TOKEN + r')?(?:G:' + _SID_TOKEN + r')?D:([A-Z]*)')


def _dacl_part(sddl):
    m = _DACL.match(sddl)
    if not m:
        return '', ''
    rest = sddl[m.end():]
    s = re.search(r'(?:^|(?<=\)))S:', rest)
    return m.group(1), rest[:s.start()] if s else rest


def aces(sddl):
    """[(type, flags, rights, sid)] of the DACL part of an SDDL string."""
    out = []
    for m in _ACE.finditer(_dacl_part(sddl)[1]):
        parts = m.group(1).split(';')
        if len(parts) >= 6:
            out.append((parts[0], parts[1], parts[2], parts[5]))
    return out


def dacl_protected(sddl):
    return 'P' in _dacl_part(sddl)[0]


_SID_CACHE = {}


def sid_of(token):
    """The full S-1-... form of an SDDL SID token: SDDL writes well-known SIDs as two-letter aliases (SY, BA, and
    LA for this machine's built-in Administrator, RID 500: the GitHub runner's account), so a SID string compare
    must resolve them first (ConvertStringSidToSid, then back)."""
    t = token.upper()
    if t.startswith('S-'):
        return t
    if t not in _SID_CACHE:
        adv = ctypes.WinDLL('advapi32', use_last_error=True)
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        adv.ConvertStringSidToSidW.argtypes = [wt.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
        adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        p = ctypes.c_void_p()
        out = t
        if adv.ConvertStringSidToSidW(t, ctypes.byref(p)):
            s = ctypes.c_wchar_p()
            if adv.ConvertSidToStringSidW(p, ctypes.byref(s)):
                out = s.value.upper()
                k32.LocalFree(ctypes.cast(s, ctypes.c_void_p))
            k32.LocalFree(p)
        _SID_CACHE[t] = out
    return _SID_CACHE[t]


def same_sid(token, sid):
    return sid_of(token) == sid.upper()


def deny_aces(sddl, sid):
    return [a for a in aces(sddl) if a[0] == 'D' and same_sid(a[3], sid)]


def is_our_deny(ace):
    return ace[0] == 'D' and ace[2].upper() in (SDDL_RIGHTS, f'0X{MASK:X}')


def explicit_allows(sddl, sid):
    return [a for a in aces(sddl) if a[0] == 'A' and same_sid(a[3], sid) and 'ID' not in a[1]]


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
    allowed = {canon(a) for a in allowed}
    parent = os.path.dirname(os.path.abspath(root))
    for i, (name, sddl) in enumerate(parse_saved(save_acl(root))):
        ours = [a for a in deny_aces(sddl, sid) if is_our_deny(a)]
        if not ours:
            problems.append(f'{name}: no deny ACE')
            continue
        if i == 0 and 'ID' in ours[0][1]:
            problems.append(f'{name}: the deny is not explicit at the root')
        if canon(os.path.join(parent, name)) in allowed and not explicit_allows(sddl, sid):
            problems.append(f'{name}: the allowed file has no explicit allow')
    return problems


# ---------------------------------------------------------------- the journal

_SID_RE = re.compile(r'^S-1-\d+(-\d+)+$')


def _journal_path(instance, jdir=None):
    return os.path.join(jdir or journal_dir(), f'{instance}.json')


def _write_json(path, obj):
    """path written whole or not at all: a temporary of this writer's own in the same folder (several processes may
    write one file at once: --parallel runs share rodata\\shared-hashes.json), flushed to disk, then moved over."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + '.', suffix='.tmp', dir=d)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(obj, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        for i in range(20):             # Windows refuses the move while another process reads the target
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if i == 19:
                    raise
                time.sleep(0.05)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def valid_entry(e):
    """None when e is a well-formed journal entry, else why not."""
    if not isinstance(e, dict):
        return 'not an object'
    for k, t in (('instance', str), ('sid', str), ('pid', int), ('roots', list), ('allow', list)):
        if not isinstance(e.get(k), t) or (t is int and isinstance(e.get(k), bool)):
            return f'{k}: missing or not a {t.__name__}'
    if not _SID_RE.match(e['sid']):
        return 'sid: not a SID'
    if not e['roots'] or not all(isinstance(p, str) and os.path.isabs(p) for p in e['roots'] + e['allow']):
        return 'roots / allow: not absolute paths'
    return None


def _load(jpath):
    """(entry, None) or (None, why)."""
    try:
        with open(jpath, encoding='utf-8') as f:
            e = json.load(f)
    except (OSError, ValueError) as ex:
        return None, f'unreadable ({type(ex).__name__})'
    why = valid_entry(e)
    return (None, why) if why else (e, None)


def journals(jdir=None):
    """[(path, entry or None)] of every journal in jdir."""
    jdir = jdir or journal_dir()
    if not os.path.isdir(jdir):
        return []
    return [(os.path.join(jdir, n), _load(os.path.join(jdir, n))[0])
            for n in sorted(os.listdir(jdir)) if n.endswith('.json')]


def live_owner(instance, jdir=None):
    """The PID of a still-running process (not this one) that holds the instance's deny, else None."""
    jpath = _journal_path(instance, jdir)
    e = _load(jpath)[0] if os.path.exists(jpath) else None
    if e and e['pid'] != os.getpid() and pid_alive(e['pid']):
        return e['pid']
    return None


# ---------------------------------------------------------------- apply / lift

def _check_roots(roots, forbid):
    if not roots:
        raise AclError('no folder to deny')
    for r in roots:
        if is_unc(r):
            raise AclError(f'{r}: a UNC or device path: refused (a local folder only)')
        if not os.path.isdir(r):
            raise AclError(f'{r}: not a folder')
        if is_link(r):
            raise AclError(f'{r}: a link (icacls would deny its target): refused')
        for f in forbid:
            if is_within(r, f) or is_within(f, r):
                raise AclError(f'{r}: is or holds {f}, which a read-only run never denies')
    problems = link_problems(roots, forbid)
    if problems:
        raise AclError('; '.join(problems[:5]))


def _check_allow(allow_files, roots):
    for a in allow_files:
        if is_unc(a):
            raise AclError(f'{a}: a UNC or device path: refused')
        if not any(is_within(os.path.dirname(a), r) for r in roots):
            raise AclError(f'{a}: an allowed file must lie inside a denied folder')
        if os.path.lexists(a):
            st = os.lstat(a)
            if is_link(a) or not stat.S_ISREG(st.st_mode):
                raise AclError(f'{a}: an allowed file must be a regular file, not a link or folder')


def apply(instance, roots, allow_files=(), forbid=(), jdir=None, sid=None, log=print):
    """Deny writes on each of roots (in order) for the current user, allow_files kept writable; journal first.
    forbid: folders no root may be, hold or lie in, besides shared_data(), always forbidden. Returns the journal entry.
    On any failure everything already set is lifted before the error is raised."""
    sid = sid or current_sid()
    forbid = list(forbid) + [shared_data()]
    roots = [os.path.abspath(r) for r in roots]
    allow_files = [os.path.abspath(a) for a in allow_files]
    _check_roots(roots, forbid)
    _check_allow(allow_files, roots)
    jpath = _journal_path(instance, jdir)
    if os.path.exists(jpath):
        raise AclError(f'{jpath}: a journal of an earlier deny is still there: lift it first (readonly.py lift)')
    problems = [p for r in roots for p in precheck(r, sid)]
    if problems:
        raise AclError('the deny would not hold: ' + '; '.join(problems[:10])
                       + (f' (+{len(problems) - 10} more)' if len(problems) > 10 else ''))
    entry = {'instance': instance, 'sid': sid, 'pid': os.getpid(), 'time': time.strftime('%Y-%m-%dT%H:%M:%S'),
             'rights': DENY_SPEC, 'allow_rights': ALLOW_RIGHTS, 'roots': roots, 'allow': allow_files}
    _write_json(jpath, entry)           # before any ACE: a crash from here on is lifted from the journal
    try:
        for a in allow_files:
            if not os.path.exists(a):
                open(a, 'xb').close()
            _check_allow([a], roots)
            icacls(a, '/grant', f'*{sid}:{ALLOW_RIGHTS}', '/Q')
        for r in roots:
            icacls(r, '/deny', f'*{sid}:{DENY_SPEC}', '/Q')
        problems = [p for r in roots for p in verify_denied(r, sid, allow_files)]
        if problems:
            raise AclError('the deny does not cover: ' + '; '.join(problems[:10]))
    except BaseException:
        lift(entry, jpath, log=log)
        raise
    log(f'read-only: denied {DENY_SPEC} to the user on {len(roots)} folder(s); allowed {ALLOW_RIGHTS} on '
        f'{len(allow_files)} file(s); journal {os.path.basename(jpath)}')
    return entry


def lift(entry, jpath=None, log=print):
    """Removes every ACE the journal entry set (each allowed file's allow, then each root's deny ACEs for its SID),
    then, in a second pass, checks that no deny ACE for the SID is left at or below any root and no explicit allow on
    any allowed file; the journal goes only then. Returns [problem]."""
    why = valid_entry(entry)
    if why:
        return [f'journal entry malformed ({why})']
    sid = entry['sid']
    problems = []
    for a in entry['allow']:
        if os.path.exists(a) and not is_link(a):
            try:
                icacls(a, '/remove:g', f'*{sid}', '/Q')
            except AclError as e:
                problems.append(str(e))
    for r in entry['roots']:
        if os.path.isdir(r) and not is_link(r):
            try:
                icacls(r, '/remove:d', f'*{sid}', '/Q')
            except AclError as e:
                problems.append(str(e))
    for r in entry['roots']:            # second pass: a root's /save follows its junctions into the others
        if os.path.isdir(r) and not is_link(r):
            try:
                left = denies_of(r, sid)
                if left:
                    problems.append(f'{r}: deny ACEs left: {left[:5]}')
            except AclError as e:
                problems.append(str(e))
    for a in entry['allow']:
        if os.path.exists(a) and not is_link(a):
            try:
                sddl = parse_saved(save_acl(a, tree=False))[0][1]
                if explicit_allows(sddl, sid):
                    problems.append(f'{a}: an explicit allow left')
            except (AclError, IndexError) as e:
                problems.append(f'{a}: {e}')
    if problems:
        log('read-only: LIFT INCOMPLETE: ' + '; '.join(problems))
    elif jpath and os.path.exists(jpath):
        os.remove(jpath)
    return problems


def recover(instance, sid=None, log=print, paths=None):
    """No journal, or a malformed one: this user's deny ACEs with our rights at the instance's canonical roots and its
    allow on authlogin.log, removed (never on the shared data). Returns (found, problems)."""
    sid = sid or current_sid()
    paths = paths or canonical_paths(instance)
    shared = shared_data()
    roots, allow = [], []
    for r in paths['roots']:
        if not os.path.isdir(r) or is_link(r) or is_unc(r):
            continue
        if is_within(r, shared) or is_within(shared, r):
            return False, [f'{r}: is or holds the shared data: not touched']
        try:
            sddl = parse_saved(save_acl(r, tree=False))[0][1]
        except (AclError, IndexError) as e:
            return False, [f'{r}: {e}']
        if any(is_our_deny(a) for a in deny_aces(sddl, sid)):
            roots.append(r)
    for a in paths['allow']:
        if os.path.isfile(a) and not is_link(a):
            try:
                if explicit_allows(parse_saved(save_acl(a, tree=False))[0][1], sid):
                    allow.append(a)
            except (AclError, IndexError):
                pass
    if not roots and not allow:
        return False, []
    # lift every existing canonical root (a /remove:d of this user's denies there is harmless when it holds none)
    entry = {'instance': instance, 'sid': sid, 'pid': os.getpid(),
             'roots': [r for r in paths['roots'] if os.path.isdir(r) and not is_link(r)], 'allow': allow}
    problems = lift(entry, None, log=log)
    log(f'read-only: {instance}: no usable journal; found and lifted {len(roots)} deny(s) and {len(allow)} allow(s) '
        'on its folders' + (' INCOMPLETE' if problems else ''))
    return True, problems


def lift_instance(instance, jdir=None, force=False, log=print, scan=True):
    """Lifts the instance's journal, if any. A journal whose owner PID still runs (another process) is left alone
    unless force: (False, ['busy: ...']). Without a usable journal (scan), the instance's canonical folders are
    scanned for this user's ACEs (recover). Returns (lifted, problems)."""
    jpath = _journal_path(instance, jdir)
    if os.path.exists(jpath):
        entry, why = _load(jpath)
        if entry is None:
            log(f'read-only: {jpath}: malformed ({why})' + (": scanning the instance's folders" if scan else ''))
            found, problems = recover(instance, log=log) if scan else (False, [f'{jpath}: {why}'])
            if not problems:
                os.remove(jpath)
            return found, problems
        if not force and entry['pid'] != os.getpid() and pid_alive(entry['pid']):
            return False, [f'busy: the read-only run of {instance} (pid {entry["pid"]}) still runs']
        problems = lift(entry, jpath, log=log)
        if not problems:
            log(f'read-only: lifted the deny of {instance} (journal of pid {entry["pid"]}, {entry.get("time")})')
        return True, problems
    if scan:
        return recover(instance, log=log)
    return False, []


def lift_all(jdir=None, force=False, log=print):
    """Lifts every journal; one whose owner PID still runs is skipped unless force. Returns [problem]."""
    problems = []
    scan = jdir is None                 # a folder of the caller's own (tests): never a scan of the real instances
    jdir = jdir or journal_dir()
    for jpath, entry in journals(jdir):
        name = os.path.basename(jpath)[:-5]
        if entry is None:
            _, p = lift_instance(name, jdir, force, log, scan=scan)
            problems += p
            continue
        if not force and entry['pid'] != os.getpid() and pid_alive(entry['pid']):
            log(f'read-only: {entry["instance"]}: its run (pid {entry["pid"]}) still runs: skipped (--force lifts it)')
            continue
        p = lift(entry, jpath, log=log)
        if not p:
            log(f'read-only: lifted {entry["instance"]} ({len(entry["roots"])} folder(s))')
        problems += p
    return problems


class guard:
    """with guard(instance): ... -- whatever ends the block (a return, an error, Ctrl-C: KeyboardInterrupt; Ctrl-Break
    is turned into one while it runs), the instance's journal is lifted on the way out, and a leftover one on the way
    in. e2e's main runs the sessions of a --read-only run inside it."""
    def __init__(self, instance, jdir=None, log=print, after=None):
        self.instance, self.jdir, self.log, self.after = instance, jdir, log, after
        self.problems = []
        self._old = None

    def __enter__(self):
        _, p = lift_instance(self.instance, self.jdir, log=self.log, scan=self.jdir is None)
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
        _, self.problems = lift_instance(self.instance, self.jdir, log=self.log, scan=self.jdir is None)
        if self.after and not self.problems:
            try:
                self.after()
            except Exception as e:      # noqa: BLE001: the lift is done; the after step is said
                self.log(f'read-only: after the lift: {type(e).__name__}: {e}')
        return False


# ---------------------------------------------------------------- the data copy

def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _writable(p):
    try:
        os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def _remove_any(p):
    """Remove p, never following it: a junction or a directory link by rmdir, a file or file link by remove, a folder
    by rmtree; the read-only attribute cleared first."""
    st = os.lstat(p)
    attrs = getattr(st, 'st_file_attributes', 0)
    if is_link(p):
        if attrs & FILE_ATTRIBUTE_DIRECTORY or stat.S_ISDIR(st.st_mode):
            os.rmdir(p)
        else:
            _writable(p)
            os.remove(p)
    elif stat.S_ISDIR(st.st_mode):
        def onexc(fn, path, _e):
            _writable(path)
            fn(path)
        shutil.rmtree(p, onexc=onexc)
    else:
        _writable(p)
        os.remove(p)


def _src_hashes(src, cache_path):
    """{rel: [size, mtime_ns, sha256]} of src's files, reusing cache_path's hash of a file whose size and time are the
    same. src must hold no link."""
    try:
        with open(cache_path, encoding='utf-8') as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    if not isinstance(cache, dict):
        cache = {}
    out = {}
    for dirpath, dirnames, filenames in os.walk(src):
        for d in list(dirnames) + filenames:
            if is_link(os.path.join(dirpath, d)):
                raise AclError(f'{os.path.join(dirpath, d)}: a link in the shared data: the copy refused')
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, src).replace('\\', '/')
            st = os.stat(full)
            c = cache.get(rel)
            if isinstance(c, list) and len(c) == 3 and c[0] == st.st_size and c[1] == st.st_mtime_ns:
                out[rel] = c
            else:
                out[rel] = [st.st_size, st.st_mtime_ns, _sha256(full)]
    if out != cache:
        try:
            _write_json(cache_path, out)
        except OSError:                 # only a cache: another run's write, a full disk; the hashes stand
            pass
    return out


def sync_copy(src, dst, log=print, cache_path=None):
    """dst made a byte-for-byte copy of src: every file of dst hashed and compared with src's SHA-256 (src's hashes
    cached by size and time in cache_path), a differing or missing file copied and verified, anything else in dst
    removed without following it (links, a folder where src has a file and the other way). src is only read.
    Returns (files copied, the manifest's digest: SHA-256 over 'rel size sha256' lines)."""
    cache_path = cache_path or os.path.join(os.path.dirname(os.path.abspath(dst)), '..', 'shared-hashes.json')
    want = _src_hashes(src, os.path.abspath(cache_path))
    dirs = {''}
    for rel in want:
        parts = rel.split('/')[:-1]
        dirs |= {'/'.join(parts[:i]) for i in range(1, len(parts) + 1)}
    if os.path.lexists(dst) and (is_link(dst) or not os.path.isdir(dst)):
        _remove_any(dst)
    os.makedirs(dst, exist_ok=True)
    # what dst holds that src does not, or of another kind: removed (never entered when a link)
    for dirpath, dirnames, filenames in os.walk(dst, topdown=True):
        rel_dir = os.path.relpath(dirpath, dst).replace('\\', '/')
        rel_dir = '' if rel_dir == '.' else rel_dir + '/'
        keep = []
        for d in dirnames:
            p = os.path.join(dirpath, d)
            if is_link(p) or (rel_dir + d) not in dirs:
                _remove_any(p)
            else:
                keep.append(d)
        dirnames[:] = keep
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if is_link(p) or (rel_dir + fn) not in want:
                _remove_any(p)
    for d in sorted(dirs):
        os.makedirs(os.path.join(dst, *d.split('/')) if d else dst, exist_ok=True)
    n = 0
    for rel, (size, _, sha) in sorted(want.items()):
        a, b = os.path.join(src, *rel.split('/')), os.path.join(dst, *rel.split('/'))
        if os.path.isfile(b) and os.path.getsize(b) == size and _sha256(b) == sha:
            continue
        if os.path.lexists(b):
            _remove_any(b)
        shutil.copy2(a, b)
        if _sha256(b) != sha:
            raise AclError(f'{b}: the copy does not hold the shared file\'s bytes')
        n += 1
    digest = hashlib.sha256(''.join(f'{r} {s} {h}\n' for r, (s, _, h) in sorted(want.items())).encode()).hexdigest()
    log(f'read-only: data copy: {len(want)} files verified by SHA-256 against the shared data, {n} copied '
        f'(manifest {digest[:16]})')
    return n, digest


# ---------------------------------------------------------------- snapshots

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


# ---------------------------------------------------------------- the host (design section 8)

_FOLDERIDS = {'documents': '{FDD39AD0-238F-46AF-ADB4-6C85480369C7}',
              'local_appdata': '{F1B32785-6FBA-4FCF-9D55-7B8E7F157091}'}


def known_folder(which):
    """A known folder's path (SHGetKnownFolderPath), never read from the environment; None when unknown."""
    class GUID(ctypes.Structure):
        _fields_ = [('a', wt.DWORD), ('b', wt.WORD), ('c', wt.WORD), ('d', ctypes.c_ubyte * 8)]
    g = GUID()
    ole = ctypes.WinDLL('ole32')
    ole.CLSIDFromString.argtypes = [wt.LPCWSTR, ctypes.POINTER(GUID)]
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    if ole.CLSIDFromString(_FOLDERIDS[which], ctypes.byref(g)):
        return None
    shell = ctypes.WinDLL('shell32')
    shell.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wt.DWORD, wt.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
    p = ctypes.c_wchar_p()
    if shell.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)):
        return None
    try:
        return p.value
    finally:
        ole.CoTaskMemFree(ctypes.cast(p, ctypes.c_void_p))


def host_state():
    """What the design's section 8 expects of the host around a run: {'my_games', 'localappdata': whether
    Documents\\My Games\\Earth & Beyond and %LOCALAPPDATA%\\Earth & Beyond exist; 'virtualstore': {rel: [size,
    mtime_ns] or 'dir'} of %LOCALAPPDATA%\\VirtualStore}. No host path in it."""
    docs, local = known_folder('documents'), known_folder('local_appdata')
    vs = {}
    top = os.path.join(local, 'VirtualStore') if local else None
    if top and os.path.isdir(top):
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames[:] = [d for d in dirnames if not is_link(os.path.join(dirpath, d))]
            rel_dir = os.path.relpath(dirpath, top).replace('\\', '/')
            if rel_dir != '.':
                vs[rel_dir.lower()] = 'dir'
            for fn in filenames:
                try:
                    st = os.lstat(os.path.join(dirpath, fn))
                except OSError:
                    continue
                vs[os.path.relpath(os.path.join(dirpath, fn), top).replace('\\', '/').lower()] = \
                    [st.st_size, st.st_mtime_ns]
    return {'my_games': bool(docs) and os.path.exists(os.path.join(docs, 'My Games', 'Earth & Beyond')),
            'localappdata': bool(local) and os.path.exists(os.path.join(local, 'Earth & Beyond')),
            'virtualstore': vs}


def host_problems(before, after):
    out = []
    if before is None or after is None:
        return ['the host state was not taken']
    for k, what in (('my_games', 'Documents\\My Games\\Earth & Beyond'),
                    ('localappdata', '%LOCALAPPDATA%\\Earth & Beyond')):
        if after.get(k):
            out.append(f'{what} exists' + (' (it did before the run too)' if before.get(k) else ''))
    out += [f'VirtualStore\\{k} {w}' for k, w in snapshot_diff(before.get('virtualstore', {}),
                                                               after.get('virtualstore', {}))]
    return out


# ---------------------------------------------------------------- the run's checks

_WRITE_FAILED = re.compile(r'\bwrite: (\S.*?) = failed\b')
_PROBE = re.compile(r'CreateFile[AW]\("([^"]*)", ([A-Z]*), disposition (\d+)\) = (\w+)')
_DENIED = re.compile(r'access(?: is)?[ _-]?denied|permission denied|ERROR_ACCESS_DENIED|\berror 5\b|\(5\)|0x0*5\b', re.I)
_SERVED = re.compile(r'(?:^|[\\/:])(network|auth)\.ini: served from memory', re.I)


def write_failures(lines):
    """The 'write: TARGET = failed' lines (the events' file lines)."""
    return [m.group(0) for l in lines if (m := _WRITE_FAILED.search(l))]


def probe_lines(lines):
    return [l for l in lines if _PROBE.search(l)]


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
        # lexically (a path through the instance's junctions is under its Data, wherever they lead now) and
        # canonically (where the open landed: the copy, or the shared data when it is listed)
        lex = os.path.normcase(os.path.normpath(_strip_prefix(full.replace('/', '\\'))))
        if any(lex == os.path.normcase(os.path.normpath(p)) or
               lex.startswith(os.path.normcase(os.path.normpath(p)).rstrip('\\') + '\\') for p in protected) \
                or any(is_within(full, p) for p in protected):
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


def holds_authlogin(exe_dir):
    """Whether the instance's copy of the exe folder holds authlogin.dll (C-PRC-8): only then may release\\authlogin.log
    be written."""
    return os.path.isfile(os.path.join(exe_dir, 'authlogin.dll'))


def allowed_files(base, exe_dir):
    """The files e2e --read-only keeps writable (C-PRC-8): release\\authlogin.log, only for an instance whose copy of
    the exe folder (exe_dir) holds authlogin.dll; otherwise none."""
    return [os.path.join(base, *AUTHLOGIN_REL.split('/'))] if holds_authlogin(exe_dir) else []


def snapshot_ignore(exe_dir):
    """The snapshot keys check_run's diff ignores: authlogin.log under the same condition as allowed_files."""
    return ['exe/' + AUTHLOGIN_REL.split('/', 1)[1]] if holds_authlogin(exe_dir) else []


def read_detnet(out_dir):
    """(text, why): detnet.log read once, or (None, why it could not be). The test profile's check reads it only
    through this, so the evidence and the opens come from the same read."""
    p = os.path.join(out_dir, 'detnet.log')
    try:
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read(), None
    except OSError as e:
        return None, f'detnet.log unreadable ({e.__class__.__name__})'


def detnet_evidence(out_dir, text=None):
    """Why detnet.log cannot show that a file was not opened, or None when it can (the test profile's check, which
    reads an absence). detnet.log must be readable, hold detnet.c's `detnet: hooks installed` line and not its
    `the ini files are read as they are` line (the program lacks the file imports: opens go unseen). text: the log
    as read_detnet read it (read here when not given)."""
    if text is None:
        text, why = read_detnet(out_dir)
        if why:
            return why
    if not text.strip():
        return 'detnet.log empty'
    low = text.lower()
    if 'detnet: hooks installed' not in low:
        return 'detnet.log lacks "detnet: hooks installed"'
    if 'the ini files are read as they are' in low:
        return 'detnet.log: the program lacks the file imports, its opens go unseen'
    return None


def detnet_served(out_dir, other_lines=(), test_profile=False, text=None):
    """{'network.ini', 'auth.ini': True when detnet.log shows it served from memory (contract C-PRC-11), None when it
    was never opened (no line of other_lines, the probe and event lines, names it: the client read no such file, as
    at an idle login page for auth.ini), False when it was opened but not served}. network.ini is read at every start:
    only True passes for it.
    test_profile (ENB_NET_PROFILE=test, C-NET-9 (a), C-PRC-11): the client reads neither file, so the values are
    False for a file that was opened at all and None for one that was not: only None passes, for both. Every line of
    detnet.log that names the file is evidence of an open, whatever it says (detnet.c prints the name only when it
    served the file from memory, or when it found no free slot and the real file is read), and so is a line of
    other_lines. That detnet.log is itself evidence is checked by detnet_evidence."""
    dlines = text.splitlines() if text is not None else _lines(os.path.join(out_dir, 'detnet.log'))
    got = {m.group(1).lower() + '.ini' for l in dlines if (m := _SERVED.search(l))}
    out = {}
    for n in ('network.ini', 'auth.ini'):
        if test_profile:
            out[n] = False if n in got or any(n in l.lower() for l in list(dlines) + list(other_lines)) else None
        elif n in got:
            out[n] = True
        else:
            named = any(n in l.lower() for l in other_lines)
            out[n] = False if named or n == 'network.ini' else None
    return out


def check_run(out_dir, before, after, exe_dir, protected, user_root=None, ignore=(), host_before=None,
              host_after=None, test_profile=False):
    """The read-only run's verdict: {'pass', 'snapshot_entries', 'snapshot_diff', 'instance_leaks', 'write_failed',
    'event_count', 'probe_count', 'probe_writes', 'access_denied', 'detnet', 'host', 'not_checked'}. A check with
    nothing to read (no snapshot, no events, no probe line, no stderr file, no host state) is listed in 'not_checked'
    and fails the run: never a PASS over nothing. Written to RUN\\readonly.json by the caller. test_profile: the run's
    client was under ENB_NET_PROFILE=test: neither network.ini nor auth.ini may be opened (detnet_served)."""
    ev_path = os.path.join(out_dir, 'events.log')
    events = _lines(ev_path)
    probe_files = [os.path.join(out_dir, n) for n in ('d3d8shot.log', 'd3d8shot_stamps.log')]
    probes = []
    for p in probe_files:
        probes += _lines(p)
    stderr = os.path.join(out_dir, 'client-stderr.txt')
    diag = [stderr]
    if user_root and os.path.isdir(os.path.join(user_root, 'logs')):
        diag += [os.path.join(user_root, 'logs', n) for n in sorted(os.listdir(os.path.join(user_root, 'logs')))
                 if n.lower().startswith('enb_vfs')]
    not_checked = []
    if not before:
        not_checked.append('the install snapshot is empty')
    if not events:
        not_checked.append('events.log missing or empty')
    if not any(os.path.exists(p) for p in probe_files):
        not_checked.append('no d3d8shot log')
    plines = probe_lines(probes)
    if not plines:
        not_checked.append('no CreateFile probe line')
    if not os.path.exists(stderr):
        not_checked.append('client-stderr.txt missing')
    dtext = None
    if test_profile:        # an absence is no evidence without a detnet.log that could have shown the open: fail closed
        dtext, why = read_detnet(out_dir)       # read once: the evidence and the opens come from the same text
        why = why or detnet_evidence(out_dir, dtext)
        if why:
            not_checked.append(f'test profile: no evidence that network.ini and auth.ini were not opened ({why})')
    served = detnet_served(out_dir, events + probes, test_profile, dtext if dtext is not None else None)
    res = {
        'snapshot_entries': len(before or {}),
        'snapshot_diff': [f'{k} {w}' for k, w in snapshot_diff(before or {}, after or {}, ignore)],
        'instance_leaks': instance_leaks(out_dir),
        'write_failed': write_failures(events),
        'event_count': len(events),
        'probe_count': len(plines),
        'probe_writes': sorted(set(probe_writes(probes, exe_dir, protected))),
        'access_denied': denied_lines(diag),
        'detnet': served,
        'test_profile': bool(test_profile),
        'host': host_problems(host_before, host_after),
        'not_checked': not_checked,
    }
    res['pass'] = (not not_checked and not res['snapshot_diff'] and res['instance_leaks'] == []
                   and not res['write_failed'] and not res['probe_writes'] and not res['access_denied']
                   and all(v is not False for v in served.values()) and not res['host'])
    return res


def summary(res):
    if res['pass']:
        return (f'read-only: PASS: {res["snapshot_entries"]} install entries unchanged; no instance leak, no failed '
                f'write ({res["event_count"]} event lines), no write probe into the install ({res["probe_count"]} '
                'probe lines), no access-denied diagnostics; '
                + ', '.join(f'{n} {"served from memory" if v else "not read"}' for n, v in res['detnet'].items())
                + (' (test profile: neither may be opened)' if res.get('test_profile') else '')
                + '; the host profile and VirtualStore unchanged (readonly.json)')
    parts = []
    if res.get('not_checked'):
        parts.append(f'not checked: {", ".join(res["not_checked"])}')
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
    missing = [n for n, ok in res.get('detnet', {}).items() if ok is False]
    if missing and res.get('test_profile'):
        parts.append(f'test profile: {", ".join(missing)} opened (C-NET-9: the client reads neither file)')
    elif missing:
        parts.append(f'detnet.log does not show {", ".join(missing)} served from memory')
    if res.get('host'):
        parts.append(f'host: {", ".join(res["host"][:6])}')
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
    ap.add_argument('--instance', help='lift: only this instance (its journal, or a scan of its folders without one)')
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
                print(f'{p}: malformed ({_load(p)[1]})')
                continue
            print(f'{e["instance"]}: pid {e["pid"]} ({"running" if pid_alive(e["pid"]) else "gone"}), {e.get("time")}')
            for r in e['roots']:
                d = denies_of(r, e['sid'], tree=False) if os.path.exists(r) else 'missing'
                print(f'  {r}: {d or "no deny ACE"}')
        return 0
    if a.instance:
        lifted, problems = lift_instance(a.instance, jdir, force=a.force, scan=jdir is None)
        if not lifted and not problems:
            print(f'read-only: nothing to lift for {a.instance}')
        for p in problems:
            print(f'read-only: {p}')
    else:
        problems = lift_all(jdir, force=a.force)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
