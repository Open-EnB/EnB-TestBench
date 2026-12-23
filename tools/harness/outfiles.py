"""The output-files diff (test plan C4, gate G2a, advisory; contract 1.4 C-PRC-8, section 9.1 "Writable roots",
appendix C 1: T2).

What a run's client wrote, and the same files of two runs compared:

  - a client that honours the per-user roots (clientrun.USER_ROOT_KINDS; e2e sets ENB_USER_ROOT and ENB_TEMP_ROOT,
    userroots.py): every file under ENB_USER_ROOT, and ENB_TEMP_ROOT's apart. The instance is read too: a file the
    run wrote, changed or removed there is listed (C-PRC-8: only retail's authlogin.dll writes into it,
    release\\authlogin.log, ignored for testing);
  - retail, client-exact and every client writing in place: the instance's own files (release\\ and Data\\client\\ini,
    Data\\client\\output; the other Data folders are junctions to the shared data and are not read) against the
    instance's pristine snapshot (clientrun.Inst._take_pristine's manifest), so only what the run wrote, changed or
    removed counts. A --no-restore run carries what earlier runs wrote, and says so.

Within one client the two runs' trees are compared by relative path (every root: user, temp, instance). Between
clients each file is first given retail's logical location (contract section 9.1's root tags: exe:, data:; the
per-user layout mapped back by the location rules of EnB-Next's phase-2 user-files design, section 2, as its
src/vfs/user_layout.cpp classifies them) and matched by the location's leaf name (test plan G2a; the design's
section 7 T2: every retail output name is unique by leaf).

Nothing is masked silently: every exclusion, every normalisation and every known difference is printed with its
reason, and a SAME over nothing is never given (NOTHING COMPARED, NOT COMPARABLE: exit 2).

  Exclusions (listed, never compared):
    release\\authlogin.log          C-PRC-8's one known third-party write (retail's authlogin.dll), ignored for testing,
                                   only in an instance whose release\\ holds authlogin.dll; otherwise listed as any write
    release\\client.exe, client.map, d3d8.dll, stubs.log, d3d8shot.log, stderr.txt, Mss32.dll, mss32r.dll, the exe
                                   DLL overlay (the instance's .exe_dlls.json, read here): harness files
                                   (clientrun.Inst: prepare, use_proxy, use_audio_log)
    release\\binkw32.dll, binkw32real\\binkw32.dll   of a --movie run only: the movie proxy and the game's DLL moved
                                   beside it (use_movie_log)
    Data\\client\\ini\\auth.ini       antprox rewrites its server URLs at every start (baseline.ini_settings)
    .user_roots.json, .exe_dlls.json  in the instance's base: harness state (clientrun.Inst._managed)
    settings\\enb.lock              under ENB_USER_ROOT only: the client's lock file (C-PRC-5), kept on disk on every
                                   platform; an enb.lock anywhere else is listed like any other file
    *.enbtmp                       the portable writer's temporaries (the design's section 6); one left is listed
  FINDING (failing, in every comparison, even when both runs hold the same bytes): a per-user file no rule of the
    design's section 2 puts where it is; a rule-11 file (user root data\\: an unclassified write); logs\\enb_vfs.log
    (the DLL's diagnostics); logs\\vfs_shadow.log (only the ENB_VFS_SHADOW diagnostics build writes it); any file left
    in ENB_TEMP_ROOT (the design: nothing is reached there, a temporary is deleted after use); for a client given the
    per-user roots, every instance file it wrote, changed or created that is not excluded (C-PRC-8: its output goes
    under the roots only; release\\authlogin.log the one exception).
  REMOVED (failing): a pristine instance file a run removed, unless the harness removed it (e2e's 'tutorial: fresh').
  Timestamps are compared exactly by default: under --det the virtual clock fixes time(), localtime() and gmtime()
    (contract C-CLK-5, C-CLK-6). --normalise-timestamps (for runs without --det only; refused, and said, when either
    run is --det or not known to be without it) replaces, when the bytes differ, exactly: exe:enb_client.log's line
    prefix 'TAG: MM/DD/YY HH:MM:SS:' (unknown_log.cpp, Unknown_Log), exe:chat.log's 'Log Started at: <asctime>' and
    each line's '(TYPE):%2d:%2d:%2d  ' after its '  ' or '**' (ui_chat_panel.cpp); the row reads SAME*.
  Known differences between clients (KNOWN, not DIFF):
    exe:chat.log, held by the instance before the run and appended to (ui_chat_panel.cpp opens it OPEN_ALWAYS and
    seeks to its end), against a fresh one ('appended' against 'new'; never a rewritten, 'changed' one): compared
    on what this run appended. No other file;
    a per-user file with no retail counterpart read: settings\\hidden_avatars.ini (the client's own, the design's
    "Reserved names"), logs\\enb_client.<N>.log (the rotation, section 6), a .th6 of rule 7 and a .pld outside
    client\\output (retail writes them into the shared data, junctions the instance does not own: not read), a debug
    connection log of rule 9 (retail writes it under LogPath, outside the instance: not read).

The record (e2e writes it at a session's end, Session.close; `collect` writes one by hand): RUN\\outfiles.json (no
host path in it: the roots as booleans), and a copy of every file it lists under RUN\\outfiles\\<root>\\, so a later
compare does not depend on the instance or the roots still being there, or unchanged (a --no-restore run writes on
in the same user root). A run folder without outfiles.json but with e2e's fresh roots (RUN\\user, RUN\\temp) is read
from them: its instance not read, so NOT COMPARABLE.

Usage:
    python tools/harness/outfiles.py collect --run RUN [--instance NAME [--ea]] [--user-root R] [--temp-root T]
                                             [--det | --no-det] [--no-restore]
    python tools/harness/outfiles.py show RUN
    python tools/harness/outfiles.py compare RUN_A RUN_B [--between | --within] [--normalise-timestamps]
                                             [--json OUT]

compare: --within (two runs of one client: by relative path) is the default when both runs have the same layout,
--between (leaf names on retail's logical locations) when they do not. Exit code 0: SAME (KNOWN and SAME* included),
1: DIFF (a difference, a FINDING, a REMOVED, an unattributed file on one side only), 2: NOT COMPARABLE (a run not
readable or malformed, or one whose files were not all read: no instance or no pristine snapshot) or NOTHING
COMPARED (no two files' bytes compared: one-sided KNOWN rows alone compare nothing). Advisory
(G2a): not part of verify --exact; stored baselines hold no output files.

Standard library only.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys

SCHEMA = 2
RECORD = 'outfiles.json'
STORE = 'outfiles'          # RUN\\outfiles\\<root>\\<rel>: the copies
EXE_DLLS_FILE = '.exe_dlls.json'        # clientrun.Inst.EXE_DLLS_FILE
USER_ROOTS_FILE = '.user_roots.json'    # clientrun.Inst.USER_ROOTS_FILE

# the instance's files that are not the client's output (lower-case, relative to the instance's base)
AUTHLOGIN_LOG = 'release/authlogin.log'
AUTHLOGIN_DLL = 'release/authlogin.dll'
# C-PRC-8's one known third-party write, excluded only for an instance whose copy holds authlogin.dll
# (instance_exclude); without the DLL the file is an instance write like any other
AUTHLOGIN_REASON = "C-PRC-8: retail's authlogin.dll writes it (the one known third-party write); ignored for testing"
INSTANCE_EXCLUDE = {
    'release/client.exe': 'harness: the exe prepare copies in (managed)',
    'release/client.map': 'harness: the map prepare copies in (managed)',
    'release/d3d8.dll': 'harness: the d3d8shot proxy (use_proxy)',
    'release/stubs.log': "harness: the shim's stub log (e2e keeps a copy in the run folder)",
    'release/d3d8shot.log': "harness: the proxy's log",
    'release/stderr.txt': "harness: the client's redirected stderr",
    'release/mss32.dll': 'harness: the audio proxy over Mss32.dll (use_audio_log; put back at close)',
    'release/mss32r.dll': 'harness: the real Mss32.dll beside the audio proxy (use_audio_log)',
    'data/client/ini/auth.ini': 'harness: antprox rewrites its server URLs at every start',
    EXE_DLLS_FILE: "harness state in the instance's base: the exe DLL overlay's record",
    USER_ROOTS_FILE: "harness state in the instance's base: the user roots of its last launch",
}
# a --movie run's two (use_movie_log): excluded for such a run only
MOVIE_EXCLUDE = {
    'release/binkw32.dll': 'harness: the movie proxy over binkw32.dll (use_movie_log; put back at close)',
    'release/binkw32real/binkw32.dll': 'harness: the real binkw32.dll beside the movie proxy (use_movie_log)',
}
EXE_DLL_REASON = 'harness: the exe DLL overlay (laid from beside the exe, lifted by the next prepare)'
LOCK_REL = 'settings/enb.lock'      # in ENB_USER_ROOT: the Settings base's lock file (C-PRC-5)
LOCK_REASON = "C-PRC-5: the client's own lock file in its Settings base (kept on disk after exit on every platform)"
ENBTMP_REASON = "a portable writer's temporary (EnB-Next phase-2 design section 6: mount sweeps them)"
HARNESS_DELETES = {'release/tutorial.dat': "e2e's 'tutorial: fresh' removes it before the launch"}

# a file's note: KNOWN (no retail counterpart read) or FINDING (failing wherever it appears)
KNOWN_TAG = 'KNOWN: '
FINDING_TAG = 'FINDING: '
HIDDEN_NOTE = KNOWN_TAG + "the client's own hidden-avatars list (design section 2, \"Reserved names\"): no retail " \
                          'counterpart'
ROTATION_NOTE = KNOWN_TAG + 'a rotation of exe:enb_client.log (design section 6; retail deletes the old log at the ' \
                            'first login): no retail counterpart'
CACHE_SHARED_NOTE = KNOWN_TAG + 'rule 7: retail writes it into the shared data (a junction the instance does not ' \
                                'own): not read on the retail side'
CONN_NOTE = KNOWN_TAG + 'rule 9, a debug connection log: retail writes it under LogPath, outside the instance: not ' \
                        'read on the retail side'
RULE11_NOTE = FINDING_TAG + 'rule 11, an unclassified write (design section 2: every file that reaches it is a ' \
                            'finding to classify)'
UNMAPPED_NOTE = FINDING_TAG + "no rule of the design's section 2 puts a file here"
VFS_LOG_NOTE = FINDING_TAG + "logs\\enb_vfs.log, the DLL's own diagnostics: not expected in a test run"
SHADOW_NOTE = FINDING_TAG + 'logs\\vfs_shadow.log: only the ENB_VFS_SHADOW diagnostics build writes it'
LEAK_NOTE = FINDING_TAG + 'written into the instance by a client given the per-user roots (C-PRC-8: its output ' \
                          'goes under ENB_USER_ROOT and ENB_TEMP_ROOT only; release\\authlogin.log the one exception)'
TEMP_NOTE = FINDING_TAG + 'left in ENB_TEMP_ROOT (design sections 1, 6: no temporary is reached, one is deleted ' \
                          'after use)'


def is_finding(r):
    return (r.get('note') or '').startswith(FINDING_TAG)


def is_known(r):
    return (r.get('note') or '').startswith(KNOWN_TAG)


# ---------------------------------------------------------------- timestamps (opt-in)

_ASCTIME = rb'[A-Z][a-z]{2} [A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d \d{4}'
_TS_RULES = {
    # unknown_log.cpp Unknown_Log: fprintf(f, "%s: %s:", tag, strftime("%m/%d/%y %H:%M:%S", gmtime)); the tag holds
    # colons itself ('LOGIN:INF'), so the first ': MM/DD/YY HH:MM:SS:' of the line is its prefix
    'exe:enb_client.log': [(re.compile(rb'(?m)^([^\r\n]*?): \d\d/\d\d/\d\d \d\d:\d\d:\d\d:'), rb'\1: <date time>:')],
    # ui_chat_panel.cpp: "\r\n\r\nLog Started at: %s\r\n" with asctime(local) (its own '\n' kept), and
    # "%s(%d):%2d:%2d:%2d  %s\r\n" with "  " or "**"
    'exe:chat.log': [(re.compile(rb'(?m)^Log Started at: ' + _ASCTIME + rb'(?=\n\r\n)'),
                      rb'Log Started at: <asctime>'),
                     (re.compile(rb'(?m)^(  |\*\*)\((-?\d+)\):[ \d]\d:[ \d]\d:[ \d]\d  '), rb'\1(\2):<hh:mm:ss>  ')],
}
TS_RULE_TEXT = {'exe:enb_client.log': "the 'TAG: MM/DD/YY HH:MM:SS:' line prefix (unknown_log.cpp)",
                'exe:chat.log': "'Log Started at: <asctime>' and the lines' '(TYPE):HH:MM:SS' (ui_chat_panel.cpp)"}


def normalise(logical, data):
    """(data with the logical location's timestamps replaced, number replaced); (data, 0) for any other file."""
    n = 0
    for rx, rep in _TS_RULES.get((logical or '').lower(), ()):
        data, k = rx.subn(rep, data)
        n += k
    return data, n


# ---------------------------------------------------------------- small helpers

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def sha256_prefix(path, n):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        left = n
        while left:
            block = f.read(min(left, 1 << 20))
            if not block:
                break
            h.update(block)
            left -= len(block)
    return h.hexdigest()


def _is_link(p):
    if os.path.islink(p):
        return True
    isj = getattr(os.path, 'isjunction', None)
    if isj:
        return isj(p)
    try:                                    # Python < 3.12: a junction is a reparse point
        import stat
        return bool(os.lstat(p).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except (AttributeError, OSError):
        return False


def _walk(top, skip_top=()):
    """(rel posix path, full path) of every file under top, never entering a junction or a link; skip_top: top-level
    folder names (lower-case) not entered."""
    out = []
    if not top or not os.path.isdir(top):
        return out
    for d, dirs, files in os.walk(top):
        keep = []
        for x in dirs:
            if _is_link(os.path.join(d, x)):
                continue
            if os.path.normcase(d) == os.path.normcase(top) and x.lower() in skip_top:
                continue
            keep.append(x)
        dirs[:] = sorted(keep)
        for f in sorted(files):
            full = os.path.join(d, f)
            out.append((os.path.relpath(full, top).replace('\\', '/'), full))
    return out


def leaf(logical):
    """The leaf name of a logical location ('exe:chat.log' -> 'chat.log'), lower-case."""
    return re.split(r'[\\/:]', logical)[-1].lower()


# ---------------------------------------------------------------- logical locations

def instance_logical(rel):
    """retail's logical location of an instance file (rel to the instance's base): release\\X is exe:X, Data\\Y is
    data:Y (contract section 9.1's root tags)."""
    parts = rel.split('/')
    if parts[0].lower() == 'release' and len(parts) > 1:
        return 'exe:' + '\\'.join(parts[1:])
    if parts[0].lower() == 'data' and len(parts) > 1:
        return 'data:' + '\\'.join(parts[1:])
    return None


def _ext(name, *exts):
    """name ends in one of exts with a non-empty stem (user_layout.cpp ends_with: longer than the suffix)."""
    low = name.lower()
    return any(len(low) > len(e) and low.endswith(e) for e in exts)


_MOVIE = re.compile(r'movie\d+\.avi', re.I)
_CONN_LOG = re.compile(r'.+-\d+\.log', re.I)            # user_layout.cpp connection_log: <name>-NNN.log
_CONN_SESSION = re.compile(r'(?:.*\d|temp)', re.I)      # <LogPath's leaf>NNN, or temp (the c:\temp fallback)


def user_logical(rel):
    """(logical location or None, note or None) of a file under ENB_USER_ROOT, by the location rules of EnB-Next's
    phase-2 user-files design, section 2 (src/vfs/user_layout.cpp, classify, read backwards; and its section 6:
    rotations, crash numbering). A note starting 'FINDING: ' fails every comparison; 'KNOWN: ' marks a file with no
    retail counterpart read."""
    p = rel.split('/')
    low = [x.lower() for x in p]
    n = len(p)
    if low[0] == 'settings':
        if n == 2:
            if low[1] == 'hidden_avatars.ini':
                return None, HIDDEN_NOTE
            if _ext(low[1], '.ini'):
                return 'data:client\\output\\' + p[1], None                       # rule 1
            if low[1] == 'startup.arg':
                return 'data:client\\output\\startup.arg', None                   # rule 2 (retail's home folder)
            if low[1] == 'tutorial.dat':
                return 'exe:tutorial.dat', None                                   # rule 5
        if n == 3 and low[1] == 'screenshots':                                   # rule 3
            if _MOVIE.fullmatch(p[2]):
                return 'exe:' + p[2], None
            if _ext(p[2], '.bmp', '.tga', '.jpg'):
                return 'data:client\\output\\' + p[2], None
        if n == 3 and low[1] == 'chat logs' and low[2] == 'chat.log':           # rule 4
            return 'exe:chat.log', None
    elif low[0] == 'cache' and n >= 3 and low[1] == 'data':                    # rule 7: data:**\*.pld,
        loc = 'data:' + '\\'.join(p[2:])                                          # data:client\mixfiles\*.th6
        if _ext(low[-1], '.pld'):
            return loc, None if low[2:4] == ['client', 'output'] else CACHE_SHARED_NOTE
        if _ext(low[-1], '.th6') and low[2:-1] == ['client', 'mixfiles']:
            return loc, CACHE_SHARED_NOTE
    elif low[0] == 'logs':
        if n == 2 and low[1] == 'enb_client.log':                                # rule 8
            return 'exe:enb_client.log', None
        if n == 2 and re.fullmatch(r'enb_client\.[1-5]\.log', low[1]):
            return None, ROTATION_NOTE
        if n == 2 and low[1] == 'vfs_shadow.log':
            return None, SHADOW_NOTE
        if n == 2 and low[1] == 'enb_vfs.log':
            return None, VFS_LOG_NOTE
        if n == 4 and low[1] == 'connection' and _CONN_SESSION.fullmatch(p[2]) and _CONN_LOG.fullmatch(p[3]):
            return 'abs:' + p[3], CONN_NOTE                                       # rule 9
    elif low[0] == 'crashes' and n == 2 and re.fullmatch(r'crash-\d+\.txt', low[1]):   # rule 10
        return 'exe:_except.txt', None
    elif low[0] == 'data' and n >= 3 and low[1] in ('data', 'exe'):           # rule 11: mirrored by root tag
        return low[1] + ':' + '\\'.join(p[2:]), RULE11_NOTE
    return None, UNMAPPED_NOTE


# ---------------------------------------------------------------- collect

def _rec(root, rel, full, logical=None, note=None, status='new', **extra):
    r = {'root': root, 'rel': rel, 'size': os.path.getsize(full), 'sha256': sha256_file(full), 'path': full,
         'logical': logical, 'note': note, 'status': status}
    r.update(extra)
    return r


def collect_user(user_root, temp_root=None):
    """(files, excluded) of the per-user roots."""
    files, excluded = [], []
    for root, top in (('user', user_root), ('temp', temp_root)):
        for rel, full in _walk(top):
            if rel.lower().endswith('.enbtmp'):
                excluded.append({'root': root, 'rel': rel, 'reason': ENBTMP_REASON})
                continue
            if root == 'user' and rel.lower() == LOCK_REL:      # that file, there: no other enb.lock anywhere
                excluded.append({'root': root, 'rel': rel, 'reason': LOCK_REASON})
                continue
            logical, note = user_logical(rel) if root == 'user' else (None, TEMP_NOTE)
            files.append(_rec(root, rel, full, logical, note))
    return files, excluded


def _overlay_dlls(base):
    """The exe DLL overlay the instance's last prepare laid (its .exe_dlls.json: {'exe', 'dlls': [names]})."""
    try:
        with open(os.path.join(base, EXE_DLLS_FILE), encoding='utf-8') as f:
            return [str(n) for n in json.load(f).get('dlls', [])]
    except (OSError, ValueError, AttributeError):
        return []


def instance_exclude(base, movie=False):
    """INSTANCE_EXCLUDE for the instance at base: with release\\authlogin.log (C-PRC-8) when the instance's copy holds
    release\\authlogin.dll, without it when it does not."""
    got = dict(INSTANCE_EXCLUDE)
    if os.path.isfile(os.path.join(base, *AUTHLOGIN_DLL.split('/'))):
        got[AUTHLOGIN_LOG] = AUTHLOGIN_REASON
    if movie:
        got.update(MOVIE_EXCLUDE)
    return got


def collect_instance(base, exe_dlls=(), manifest=None, movie=False):
    """(files, excluded, deleted, notes, read) of an instance: its own files against its pristine snapshot
    (base\\.pristine\\manifest.json, or manifest: that file's {'files': {lower rel: {'rel', 'size', 'sha256'}}}).
    read: False when there was no snapshot to read against (nothing listed then)."""
    if manifest is None:
        mpath = os.path.join(base, '.pristine', 'manifest.json')
        if not os.path.isfile(mpath):
            return [], [], [], ["instance: no pristine snapshot: its files not read"], False
        with open(mpath, encoding='utf-8') as f:
            manifest = json.load(f)
    pristine = manifest['files']
    dlls = {f'release/{d.lower()}' for d in list(exe_dlls) + _overlay_dlls(base)}
    exclude = instance_exclude(base, movie)
    files, excluded, seen = [], [], set()
    for rel, full in _walk(base, skip_top=('.pristine', '.pristine.tmp')):
        k = rel.lower()
        seen.add(k)
        reason = exclude.get(k) or (EXE_DLL_REASON if k in dlls else None) \
            or (ENBTMP_REASON if k.endswith('.enbtmp') else None)
        size = os.path.getsize(full)
        entry = pristine.get(k)
        if reason:
            if entry is None or entry['size'] != size or entry['sha256'] != sha256_file(full):
                excluded.append({'root': 'instance', 'rel': rel, 'reason': reason})
            continue
        logical = instance_logical(rel)
        note = None if logical else UNMAPPED_NOTE + " (the instance's base, outside release\\ and Data\\)"
        if entry is None:
            files.append(_rec('instance', rel, full, logical, note))
            continue
        if entry['size'] == size and entry['sha256'] == sha256_file(full):
            continue
        appended = 0 < entry['size'] < size and sha256_prefix(full, entry['size']) == entry['sha256']
        extra = {'pristine_size': entry['size']} if appended else {}
        files.append(_rec('instance', rel, full, logical, note, status='appended' if appended else 'changed',
                          **extra))
    deleted = []
    for k, entry in sorted(pristine.items()):
        if k not in seen and k not in exclude and k not in dlls:
            deleted.append({'root': 'instance', 'rel': entry['rel'], 'logical': instance_logical(entry['rel']),
                            'note': HARNESS_DELETES.get(k)})
    return files, excluded, deleted, [], True


def collect(user_root=None, temp_root=None, instance_base=None, exe_dlls=(), no_restore=False, det=None,
            movie=False):
    """A run's output files: {'schema', 'mode', 'roots' (booleans), 'det', 'instance_read', 'files', 'excluded',
    'deleted', 'notes'}; each file {'root', 'rel', 'size', 'sha256', 'path', 'logical', 'note', 'status',
    ['pristine_size']}. det: whether the run was --det (None: not known). No host path goes into a note."""
    per_user = bool(user_root or temp_root)
    got = {'schema': SCHEMA, 'mode': 'user_roots' if per_user else 'instance' if instance_base else 'none',
           'roots': {'user': bool(user_root), 'temp': bool(temp_root), 'instance': bool(instance_base)},
           'det': det, 'instance_read': False, 'files': [], 'excluded': [], 'deleted': [], 'notes': []}
    if per_user:
        f, e = collect_user(user_root, temp_root)
        got['files'] += f
        got['excluded'] += e
    if instance_base:
        f, e, d, n, read = collect_instance(instance_base, exe_dlls, movie=movie)
        if per_user:            # every instance file not excluded is a leak (C-PRC-8)
            for r in f:
                r['note'] = LEAK_NOTE + (f' ({r["note"]})' if r.get('note') else '')
        got['files'] += f
        got['excluded'] += e
        got['deleted'] += d
        got['notes'] += n
        got['instance_read'] = read
        if no_restore:
            got['notes'].append('--no-restore: the instance carried what earlier runs wrote; its files against the '
                                'pristine snapshot include theirs')
    else:
        got['notes'].append("the instance's files not read (no instance given)")
    return got


def snapshot(run_dir, **kw):
    """collect(**kw), every file it lists copied under run_dir\\outfiles\\<root>\\ (so a later run writing on in the
    same root changes nothing recorded), and run_dir\\outfiles.json written. Returns the record (paths absolute)."""
    got = collect(**kw)
    run_abs = os.path.abspath(run_dir)
    for r in got['files']:
        dst = os.path.join(run_abs, STORE, r['root'], *r['rel'].split('/'))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(r['path'], dst)
        if sha256_file(dst) != r['sha256']:            # written on while read: the record would not hold its bytes
            raise OSError(f'{r["root"]}:{r["rel"]} changed while it was recorded')
        r['stored'] = os.path.relpath(dst, run_abs).replace('\\', '/')
        r['path'] = dst
    out = dict(got, files=[{k: v for k, v in r.items() if k != 'path'} for r in got['files']])
    with open(os.path.join(run_abs, RECORD), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, indent=1)
        f.write('\n')
    return got


class Unreadable(Exception):
    """A run's record that cannot be read or does not hold what it says (exit 2)."""


_STR_OR_NONE = (str, type(None))
_FIELDS = {'files': {'root': str, 'rel': str, 'stored': str, 'sha256': str, 'size': int, 'status': str,
                     'logical': _STR_OR_NONE, 'note': _STR_OR_NONE},
           'excluded': {'root': str, 'rel': str, 'reason': str},
           'deleted': {'root': str, 'rel': str, 'note': _STR_OR_NONE}}


def _validate(rec, got):
    """Raises Unreadable unless the record's lists hold what the compare reads, of the types it reads, and every
    stored copy is a relative path inside the run folder (no drive, no root, no '..')."""
    if got.get('mode') not in ('user_roots', 'instance', 'none') or not isinstance(got.get('notes', []), list) \
            or not all(isinstance(n, str) for n in got.get('notes', [])) \
            or type(got.get('det')) not in (bool, type(None)) or not isinstance(got.get('instance_read', False), bool):
        raise Unreadable(f'{rec}: malformed record (mode, notes, det or instance_read)')
    for key, fields in _FIELDS.items():
        items = got.get(key, [])
        if not isinstance(items, list):
            raise Unreadable(f'{rec}: {key} is not a list')
        for i, r in enumerate(items):
            if not isinstance(r, dict) or any(not isinstance(r.get(f), t) or isinstance(r.get(f), bool)
                                              for f, t in fields.items()):
                raise Unreadable(f'{rec}: {key}[{i}] malformed')
            ps = r.get('pristine_size') if key == 'files' else None
            if ps is not None and (type(ps) is not int or ps < 0):
                raise Unreadable(f'{rec}: {key}[{i}] pristine_size malformed')
    for i, r in enumerate(got.get('files', [])):
        st = r['stored']
        parts = st.replace('\\', '/').split('/')
        if not st or os.path.isabs(st) or ':' in st or '\\' in st or st.startswith('/') \
                or any(x in ('', '.', '..') for x in parts):
            raise Unreadable(f'{rec}: files[{i}] stored path {st!r} is not a relative path inside the run folder')


def load(run_dir):
    """A run's record, each file's 'path' absolute and its bytes checked against the recorded sha256:
    RUN\\outfiles.json, or RUN\\user and RUN\\temp read as they are (a run recorded before T2; instance not read).
    Raises FileNotFoundError when neither is there, Unreadable for another schema or a stored file that differs."""
    rec = os.path.join(run_dir, RECORD)
    if os.path.isfile(rec):
        with open(rec, encoding='utf-8') as f:
            got = json.load(f)
        if not isinstance(got, dict) or got.get('schema') != SCHEMA:
            raise Unreadable(f'{rec}: schema {got.get("schema") if isinstance(got, dict) else "?"}, not {SCHEMA}')
        _validate(rec, got)
        for r in got['files']:
            r['path'] = os.path.join(run_dir, *r['stored'].split('/'))
            run_abs = os.path.abspath(run_dir)
            if os.path.commonpath([run_abs, os.path.abspath(r['path'])]) != run_abs:
                raise Unreadable(f'{rec}: {r["stored"]} is outside the run folder')
            if not os.path.isfile(r['path']) or sha256_file(r['path']) != r['sha256']:
                raise Unreadable(f'{run_dir}: {r["stored"]} missing or not the bytes recorded')
        return got
    user = os.path.join(run_dir, 'user')
    if os.path.isdir(user):
        temp = os.path.join(run_dir, 'temp')
        got = collect(user, temp if os.path.isdir(temp) else None)
        got['notes'].append(f'no {RECORD}: read from the run folder\'s user and temp roots')
        return got
    raise FileNotFoundError(f'{run_dir}: no {RECORD} and no user root (an e2e run recorded before T2 that wrote '
                            f'in place: run `outfiles.py collect` right after the run, before the next prepare)')


# ---------------------------------------------------------------- compare

def _read(path, start=0):
    with open(path, 'rb') as f:
        f.seek(start)
        return f.read()


def first_diff(a, b):
    """The first differing line of two byte strings as text, or a byte offset for binary content."""
    if b'\0' in a[:8192] or b'\0' in b[:8192]:
        n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        return f'binary: first differing byte at offset {n} (sizes {len(a)}, {len(b)})'
    la, lb = a.splitlines(), b.splitlines()
    for i in range(max(len(la), len(lb))):
        x = la[i] if i < len(la) else None
        y = lb[i] if i < len(lb) else None
        if x != y:
            def show(v):
                return '(none)' if v is None else repr(v.decode('latin-1')[:160])
            return f'line {i + 1}: A {show(x)} / B {show(y)}'
    return f'the line endings differ (sizes {len(a)}, {len(b)})'


def compare_content(a, b, logical=None, tail_a=0, tail_b=0, normalise_ts=False):
    """(status, text) of two files' bytes: 'SAME', 'SAME*' (only with normalise_ts: equal after the logical
    location's timestamps were normalised, the text says so) or 'DIFF' (the first differing line). tail_*: compare
    from that offset."""
    da, db = _read(a['path'], tail_a), _read(b['path'], tail_b)
    if da == db:
        return 'SAME', ''
    if normalise_ts:
        na, ka = normalise(logical, da)
        nb, kb = normalise(logical, db)
        if ka or kb:
            rule = TS_RULE_TEXT[logical.lower()]
            if na == nb:
                return 'SAME*', f'--normalise-timestamps: {ka} + {kb} timestamps replaced ({rule})'
            return 'DIFF', first_diff(na, nb) + f' (after --normalise-timestamps: {rule})'
    return 'DIFF', first_diff(da, db)


def _finding_row(row, *recs):
    """A row of a FINDING file: failing, whatever its bytes compared as (said)."""
    notes = sorted({r['note'] for r in recs if r and is_finding(r)})
    if notes:
        row['text'] = '; '.join(notes) + f' [content: {row["status"]}' + (f': {row["text"]}' if row['text'] else '') \
                      + ']'
        row['status'] = 'FINDING'
    return row


def _common_logical(ra, rb):
    """The logical location both files have (case ignored), or None: a timestamp rule is applied only to two files
    on the same location."""
    la, lb = ra.get('logical'), rb.get('logical')
    return la if la and lb and la.lower() == lb.lower() else None


def _harness_deleted(d):
    return bool(d.get('note'))


def compare_within(a, b, normalise_ts=False):
    """Two runs of one client, every root's tree by relative path: [row]; row {'key', 'status', 'text'}, status
    SAME, SAME*, DIFF, ONLY-A, ONLY-B, FINDING, REMOVED."""
    fa = {(r['root'], r['rel'].lower()): r for r in a['files']}
    fb = {(r['root'], r['rel'].lower()): r for r in b['files']}
    rows = []
    for k in sorted(set(fa) | set(fb)):
        ra, rb = fa.get(k), fb.get(k)
        name = f'{k[0]}:{(ra or rb)["rel"]}'
        if ra and rb:
            if ra['sha256'] == rb['sha256']:
                st, text = 'SAME', ''
            else:
                st, text = compare_content(ra, rb, _common_logical(ra, rb), normalise_ts=normalise_ts)
        else:
            st, text = ('ONLY-A', _describe(ra)) if ra else ('ONLY-B', _describe(rb))
        rows.append(_finding_row({'key': name, 'status': st, 'text': text, 'compared': bool(ra and rb)}, ra, rb))
    da = {(d['root'], d['rel'].lower()): d for d in a.get('deleted', ())}
    db = {(d['root'], d['rel'].lower()): d for d in b.get('deleted', ())}
    for k in sorted(set(da) | set(db)):
        d = da.get(k) or db.get(k)
        if k in da and k in db:
            if _harness_deleted(d):
                continue                        # listed in the report's 'removed' lines with its harness note
            rows.append({'key': f'{k[0]}:{d["rel"]}', 'status': 'REMOVED',
                         'text': 'removed from the instance in both runs, not by the harness'})
        else:
            rows.append({'key': f'{k[0]}:{d["rel"]}', 'status': 'DIFF',
                         'text': f'removed from the instance in {"A" if k in da else "B"} only'
                                 + (f' ({d["note"]})' if d.get('note') else '')})
    return rows


def _describe(r):
    bits = [f'{r["size"]} bytes', r['status']]
    if r.get('logical'):
        bits.append(r['logical'])
    if r.get('note'):
        bits.append(r['note'])
    return ', '.join(bits)


APPEND_KNOWN = 'exe:chat.log'       # the one file retail appends to in place (ui_chat_panel.cpp, OPEN_ALWAYS)


def compare_between(a, b, normalise_ts=False):
    """A run of one client against a run of another (retail's layout, or the per-user one): each file on retail's
    logical location, matched by leaf name. [row]; status SAME, SAME*, KNOWN, DIFF, ONLY-A, ONLY-B, AMBIGUOUS,
    FINDING, REMOVED."""
    def by_leaf(got):
        m, alone = {}, []
        for r in got['files']:
            if r.get('logical') and not is_known(r):
                m.setdefault(leaf(r['logical']), []).append(r)
            else:
                alone.append(r)
        return m, alone
    ma, alone_a = by_leaf(a)
    mb, alone_b = by_leaf(b)
    rows = []
    for name in sorted(set(ma) | set(mb)):
        la, lb = ma.get(name, []), mb.get(name, [])
        if len(la) > 1 or len(lb) > 1:
            rows.append(_finding_row({'key': name, 'status': 'AMBIGUOUS',
                                      'text': 'more than one file on this leaf name: A ' +
                                      (', '.join(f'{r["root"]}:{r["rel"]}' for r in la) or '(none)') + '; B ' +
                                      (', '.join(f'{r["root"]}:{r["rel"]}' for r in lb) or '(none)')}, *la, *lb))
            continue
        if not la or not lb:
            r, side = (la or lb)[0], 'ONLY-A' if la else 'ONLY-B'
            rows.append(_finding_row({'key': name, 'status': side,
                                      'text': f'{side[-1]} only: {r["root"]}:{r["rel"]}, {_describe(r)}'}, r))
            continue
        ra, rb = la[0], lb[0]
        locs = ra['logical'] if ra['logical'].lower() == rb['logical'].lower() \
            else f'A {ra["logical"]}, B {rb["logical"]}'
        where = f'A {ra["root"]}:{ra["rel"]}, B {rb["root"]}:{rb["rel"]} ({locs})'
        if ra['sha256'] == rb['sha256']:
            rows.append(_finding_row({'key': name, 'status': 'SAME', 'text': where, 'compared': True}, ra, rb))
            continue
        logical = _common_logical(ra, rb)
        st, text = compare_content(ra, rb, logical, normalise_ts=normalise_ts)
        if st == 'DIFF' and (logical or '').lower() == APPEND_KNOWN \
                and {ra['status'], rb['status']} == {'appended', 'new'}:
            ta, tb = ra.get('pristine_size', 0), rb.get('pristine_size', 0)
            st2, text2 = compare_content(ra, rb, logical, ta, tb, normalise_ts=normalise_ts)
            app = 'A' if ra['status'] == 'appended' else 'B'
            why = (f"KNOWN: {app} appended to the chat.log the instance held ({ta or tb} bytes before the run; retail "
                   'and the legacy mode append in place), compared on what the run appended')
            st, text = ('KNOWN', f'{why}: {st2}' + (f' ({text2})' if text2 else '')) if st2 != 'DIFF' else \
                ('DIFF', f'{why}: {text2}')
        rows.append(_finding_row({'key': name, 'status': st, 'text': where + (f': {text}' if text else ''),
                                  'compared': True}, ra, rb))
    for side, alone in (('A', alone_a), ('B', alone_b)):
        for r in alone:
            row = {'key': f'{r["root"]}:{r["rel"]}', 'status': 'KNOWN' if is_known(r) else f'ONLY-{side}',
                   'text': f'{side} only: {_describe(r)}'}
            rows.append(_finding_row(row, r))
    for side, got in (('A', a), ('B', b)):
        for d in got.get('deleted', ()):
            if not _harness_deleted(d):
                rows.append({'key': f'{d["root"]}:{d["rel"]}', 'status': 'REMOVED',
                             'text': f'{side}: removed from the instance, not by the harness'})
    return rows


FAILING = ('DIFF', 'ONLY-A', 'ONLY-B', 'AMBIGUOUS', 'FINDING', 'REMOVED')
PASSING = ('SAME', 'SAME*', 'KNOWN')
EXIT = {'SAME': 0, 'DIFF': 1, 'NOT COMPARABLE': 2, 'NOTHING COMPARED': 2}


def not_comparable(got):
    """Why a run's record does not cover what the client wrote, or None."""
    if got['mode'] == 'none':
        return 'no root and no instance read'
    if not got.get('instance_read'):
        return "the instance's files not read (no instance, or no pristine snapshot)"
    return None


def verdict(rows, a=None, b=None):
    """SAME, DIFF, NOT COMPARABLE (a run whose files were not all read) or NOTHING COMPARED (no row compared two
    files' bytes: no row, or only one-sided KNOWN rows)."""
    if any(x is not None and not_comparable(x) for x in (a, b)):
        return 'NOT COMPARABLE'
    if any(r['status'] in FAILING for r in rows):
        return 'DIFF'
    if not any(r.get('compared') for r in rows):
        return 'NOTHING COMPARED'
    return 'SAME'


def _normalise_allowed(a, b):
    """(allowed, why not): timestamps are normalised only between two runs known to be without --det."""
    bad = [lab for lab, got in (('A', a), ('B', b)) if got.get('det') is not False]
    if bad:
        return False, (f'--normalise-timestamps refused: run {" and ".join(bad)} --det or not known to be without it '
                       '(the virtual clock fixes the time: C-CLK-5, C-CLK-6); timestamps compared exactly')
    return True, '--normalise-timestamps: both runs without --det'


def report(label_a, a, label_b, b, rows, how, extra=()):
    """The printed report: what each run holds, every exclusion and note, every row, the verdict."""
    out = [f'output files (C4), {how}: A {label_a} ({a["mode"]}), B {label_b} ({b["mode"]})']
    out += [f'  {x}' for x in extra]
    for lab, got in (('A', a), ('B', b)):
        counts = {}
        for r in got['files']:
            counts[r['root']] = counts.get(r['root'], 0) + 1
        out.append(f'  {lab}: ' + (', '.join(f'{n} {root}' for root, n in sorted(counts.items())) or 'no files')
                   + (f', {len(got.get("deleted", []))} removed from the instance' if got.get('deleted') else '')
                   + {True: ', --det', False: ', without --det', None: ', --det not known'}[got.get('det')])
        why = not_comparable(got)
        if why:
            out.append(f'  {lab} NOT COMPARABLE: {why}')
        for e in got.get('excluded', ()):
            out.append(f'  {lab} excluded: {e["root"]}:{e["rel"]}: {e["reason"]}')
        for d in got.get('deleted', ()):
            out.append(f'  {lab} removed: {d["root"]}:{d["rel"]}' + (f' ({d["note"]})' if d.get('note') else ''))
        for n in got.get('notes', ()):
            out.append(f'  {lab} note: {n}')
    for r in rows:
        out.append(f'  {r["status"]:9} {r["key"]}' + (f': {r["text"]}' if r['text'] else ''))
    v = verdict(rows, a, b)
    n = {s: sum(1 for r in rows if r['status'] == s) for s in PASSING + FAILING}
    compared = sum(1 for r in rows if r.get('compared'))
    out.append(f'{v} (' + (', '.join(f'{k} {c}' for k, c in n.items() if c) or '0 files')
               + f'; {compared} compared; advisory, gate G2a)')
    return '\n'.join(out)


def compare(run_a, run_b, how=None, normalise_ts=False):
    """(verdict, rows, report text) of two run folders. how: 'within', 'between' or None (by the runs' modes)."""
    a, b = load(run_a), load(run_b)
    how = how or ('within' if a['mode'] == b['mode'] else 'between')
    extra = []
    if normalise_ts:
        normalise_ts, why = _normalise_allowed(a, b)
        extra.append(why)
    rows = compare_within(a, b, normalise_ts) if how == 'within' else compare_between(a, b, normalise_ts)
    return verdict(rows, a, b), rows, report(run_a, a, run_b, b, rows, how, extra)


def summary_line(got):
    """One line for e2e.log: counts, the FINDING files and unexpected removals by root and relative path (never a
    host path)."""
    counts = {}
    for r in got['files']:
        counts[r['root']] = counts.get(r['root'], 0) + 1
    findings = [f'{r["root"]}:{r["rel"]}' for r in got['files'] if is_finding(r)]
    removed = [f'{d["root"]}:{d["rel"]}' for d in got['deleted'] if not _harness_deleted(d)]
    return (f'outfiles (C4): {got["mode"]}: ' + (', '.join(f'{n} {k}' for k, n in sorted(counts.items())) or 'none')
            + f'; {len(got["excluded"])} excluded, {len(got["deleted"])} removed from the instance'
            + (f'; FINDING {len(findings)}: {", ".join(findings)}' if findings else '')
            + (f'; REMOVED (not by the harness) {len(removed)}: {", ".join(removed)}' if removed else '')
            + ''.join(f'; {n}' for n in got['notes']) + f' ({RECORD})')


# ---------------------------------------------------------------- CLI

def _instance_base(name, ea=False):
    import clientrun
    return os.path.join(os.path.dirname(clientrun.EA_RELEASE if ea else clientrun.RELEASE), 'inst', name)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('collect', help='record a run\'s output files (RUN\\outfiles.json) by hand, right after it')
    c.add_argument('--run', required=True)
    c.add_argument('--instance', help='the instance the run used (its files against its pristine snapshot)')
    c.add_argument('--ea', action='store_true')
    c.add_argument('--user-root')
    c.add_argument('--temp-root')
    g = c.add_mutually_exclusive_group()
    g.add_argument('--det', dest='det', action='store_const', const=True, help='the run was --det')
    g.add_argument('--no-det', dest='det', action='store_const', const=False, help='the run was not --det')
    c.add_argument('--no-restore', action='store_true', help='the run was --no-restore (said in the record)')
    s = sub.add_parser('show', help='what a run wrote')
    s.add_argument('run')
    m = sub.add_parser('compare', help='two runs\' output files')
    m.add_argument('a')
    m.add_argument('b')
    g = m.add_mutually_exclusive_group()
    g.add_argument('--within', action='store_true', help='two runs of one client: by relative path')
    g.add_argument('--between', action='store_true', help='two clients: retail\'s logical locations by leaf name')
    m.add_argument('--normalise-timestamps', action='store_true',
                   help='runs without --det only: enb_client.log\'s and chat.log\'s timestamps replaced when the '
                        'bytes differ (SAME*)')
    m.add_argument('--json', help='write the rows here')
    args = p.parse_args(argv)
    try:
        if args.cmd == 'collect':
            base = _instance_base(args.instance, args.ea) if args.instance else None
            got = snapshot(args.run, user_root=args.user_root and os.path.abspath(args.user_root),
                           temp_root=args.temp_root and os.path.abspath(args.temp_root), instance_base=base,
                           no_restore=args.no_restore, det=args.det)
            print(summary_line(got))
            return 0
        if args.cmd == 'show':
            got = load(args.run)
            print(f'{args.run}: {got["mode"]}' + (f'; NOT COMPARABLE: {not_comparable(got)}'
                                                   if not_comparable(got) else ''))
            for r in got['files']:
                print(f'  {r["root"]}:{r["rel"]}: {_describe(r)}')
            for e in got['excluded']:
                print(f'  excluded {e["root"]}:{e["rel"]}: {e["reason"]}')
            for d in got.get('deleted', ()):
                print(f'  removed {d["root"]}:{d["rel"]}' + (f' ({d["note"]})' if d.get('note') else ''))
            for n in got['notes']:
                print(f'  note: {n}')
            return 0
        v, rows, text = compare(args.a, args.b, 'within' if args.within else 'between' if args.between else None,
                                args.normalise_timestamps)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, Unreadable) as e:
        print(f'outfiles: NOT COMPARABLE: {type(e).__name__}: {e}', file=sys.stderr)
        return 2
    print(text)
    if args.json:
        with open(args.json, 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'verdict': v, 'rows': rows}, f, indent=1)
    return EXIT[v]


if __name__ == '__main__':
    sys.exit(main())
