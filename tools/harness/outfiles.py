"""The output-files diff (test plan C4, gate G2a, advisory; contract 1.4 C-PRC-8, section 9.1 "Writable roots",
appendix C 1: T2).

What a run's client wrote, and the same files of two runs compared:

  - a client that honours the per-user roots (clientrun.USER_ROOT_KINDS; e2e sets ENB_USER_ROOT and ENB_TEMP_ROOT,
    userroots.py): every file under ENB_USER_ROOT, and ENB_TEMP_ROOT's apart. The instance is read too: a file the
    run wrote or changed there is listed (C-PRC-8: only retail's authlogin.dll writes into it, release\\authlogin.log,
    ignored for testing);
  - retail, client-exact and every client writing in place: the instance's own files (release\\ and Data\\client\\ini,
    Data\\client\\output; the other Data folders are junctions to the shared data and are not read) against the
    instance's pristine snapshot (clientrun.Inst._take_pristine's manifest), so only what the run wrote, changed or
    removed counts. A --no-restore run carries what earlier runs wrote, and says so.

Within one client the two runs' trees are compared by relative path (every root: user, temp, instance). Between
clients each file is first given retail's logical location (contract section 9.1's root tags: exe:, data:; the
per-user layout mapped back by the location rules of EnB-Next's phase-2 user-files design, section 2) and matched by
the location's leaf name (test plan G2a; the design's section 7 T2: every retail output name is unique by leaf).

Nothing is masked silently: every exclusion, every normalisation and every known difference is printed with its
reason.

  Exclusions (listed, never compared):
    release\\authlogin.log          C-PRC-8's one known third-party write (retail's authlogin.dll), ignored for testing
    release\\client.exe, client.map, d3d8.dll, stubs.log, d3d8shot.log, stderr.txt, Mss32.dll, mss32r.dll, the exe
                                   DLL overlay: harness files (clientrun.Inst: prepare, use_proxy, use_audio_log)
    Data\\client\\ini\\auth.ini       antprox rewrites its server URLs at every start (baseline.ini_settings)
    the instance's base-level files (.user_roots.json, .exe_dlls.json): harness state, never the client's
    *.enbtmp                       the portable writer's temporaries (the design's section 6); one left is listed
  Normalisation (only when the bytes differ; the result says so): the timestamps of exe:enb_client.log
    ('MM/DD/YY HH:MM:SS', unknown_log.cpp) and exe:chat.log ('Log Started at: ...', '(N):HH:MM:SS'): the wall
    clock, unless the run was --det
  Known differences between clients (KNOWN, not DIFF):
    a file the instance held before the run and the run appended to (retail's chat.log: ui_chat_panel.cpp opens it
    OPEN_ALWAYS and appends to the copy the instance holds) is compared, against a file the other client wrote
    fresh, on what this run appended;
    a per-user file with no retail counterpart: settings\\hidden_avatars.ini (the client's own, the design's
    "Reserved names"), enb_client.<N>.log (the rotation, section 6), cache\\data\\client\\mixfiles\\*.th6 (retail writes
    them into the shared Data\\client\\mixfiles, a junction the instance does not own: not read).
  A rule-11 file (user root data\\: an unclassified write, the design's section 2) is compared and flagged a finding.

The record (e2e writes it at a session's end, Session.close; `collect` writes one by hand): RUN\\outfiles.json, and
each instance file and each per-user file outside RUN copied under RUN\\outfiles\\<root>\\, so a later compare does not
depend on the instance or the roots still being there. A run folder without outfiles.json but with e2e's fresh roots
(RUN\\user, RUN\\temp) is read from them (the instance's files are then not known, and the result says so).

Usage:
    python tools/harness/outfiles.py collect --run RUN [--instance NAME [--ea]] [--user-root R] [--temp-root T]
    python tools/harness/outfiles.py show RUN
    python tools/harness/outfiles.py compare RUN_A RUN_B [--between | --within] [--json OUT]

compare: --within (two runs of one client: by relative path) is the default when both runs have the same layout,
--between (leaf names on retail's logical locations) when they do not. Exit code 0: SAME (KNOWN and normalised
included), 1: a DIFF or an unattributed file on one side only, 2: a run not readable. Advisory (G2a): not part of
verify --exact; stored baselines hold no output files.

Standard library only.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys

SCHEMA = 1
RECORD = 'outfiles.json'
STORE = 'outfiles'          # RUN\\outfiles\\<root>\\<rel>: the copies
ROOTS = ('user', 'temp', 'instance')

# the instance's files that are not the client's output (lower-case, relative to the instance's base)
INSTANCE_EXCLUDE = {
    'release/authlogin.log': "C-PRC-8: retail's authlogin.dll writes it (the one known third-party write); "
                             'ignored for testing',
    'release/client.exe': 'harness: the exe prepare copies in (managed)',
    'release/client.map': 'harness: the map prepare copies in (managed)',
    'release/d3d8.dll': 'harness: the d3d8shot proxy (use_proxy)',
    'release/stubs.log': "harness: the shim's stub log (e2e keeps a copy in the run folder)",
    'release/d3d8shot.log': "harness: the proxy's log",
    'release/stderr.txt': "harness: the client's redirected stderr",
    'release/mss32.dll': 'harness: the audio proxy over Mss32.dll (use_audio_log; put back at close)',
    'release/mss32r.dll': 'harness: the real Mss32.dll beside the audio proxy (use_audio_log)',
    'data/client/ini/auth.ini': 'harness: antprox rewrites its server URLs at every start',
}
EXE_DLL_REASON = 'harness: the exe DLL overlay (laid from beside the exe, lifted by the next prepare)'
BASE_REASON = "harness state in the instance's base folder, never the client's"
ENBTMP_REASON = "a portable writer's temporary (EnB-Next phase-2 design section 6: mount sweeps them)"
DELETED_NOTES = {'release/tutorial.dat': "e2e's 'tutorial: fresh' removes it before the launch"}

# per-user files with no retail counterpart: listed and compared within one client, KNOWN between clients
NO_COUNTERPART = 'no retail counterpart'
CONN_NOTE = 'a debug connection log (rule 9; retail writes it under LogPath, outside the instance: not read)'
TH6_NOTE = ('retail writes it into the shared Data\\client\\mixfiles (a junction the instance does not own): '
            'not read on the retail side')

# timestamps normalised (only when the bytes differ) per logical location, lower-case
_TS_RULES = {
    'exe:enb_client.log': [(re.compile(rb'\b\d\d/\d\d/\d\d \d\d:\d\d:\d\d'), b'<date time>')],
    'exe:chat.log': [(re.compile(rb'^(Log Started at:).*$', re.M), rb'\1 <date>'),
                     (re.compile(rb'^(\s*\(\d+\)):\d\d:\d\d:\d\d', re.M), rb'\1:<time>')],
}
TS_RULE_TEXT = {'exe:enb_client.log': "'MM/DD/YY HH:MM:SS' stamps (unknown_log.cpp)",
                'exe:chat.log': "'Log Started at: ...' and '(N):HH:MM:SS' stamps (ui_chat_panel.cpp)"}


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


_MOVIE = re.compile(r'movie\d+\.avi$', re.I)


def user_logical(rel):
    """(logical location or None, note or None) of a file under ENB_USER_ROOT, by the location rules of EnB-Next's
    phase-2 user-files design, section 2 (and its section 6: rotations, crash numbering), read backwards."""
    p = rel.split('/')
    low = [x.lower() for x in p]
    if low[0] == 'settings':
        if len(p) == 2:
            name = p[1]
            if low[1] == 'hidden_avatars.ini':
                return None, f"{NO_COUNTERPART}: the client's own hidden-avatars list (design section 2, " \
                             '"Reserved names")'
            if low[1].endswith('.ini'):
                return 'data:client\\output\\' + name, None                       # rule 1
            if low[1] == 'startup.arg':
                return 'data:client\\output\\startup.arg', "rule 2 (its home folder in retail's data)"
            if low[1] == 'tutorial.dat':
                return 'exe:tutorial.dat', None                                   # rule 5
        if len(p) == 3 and low[1] == 'screenshots':                              # rule 3
            if _MOVIE.match(p[2]):
                return 'exe:' + p[2], None
            return 'data:client\\output\\' + p[2], None
        if len(p) == 3 and low[1] == 'chat logs' and low[2] == 'chat.log':     # rule 4
            return 'exe:chat.log', None
    elif low[0] == 'cache' and len(p) >= 3 and low[1] in ('data', 'exe'):     # rule 7: the logical path, mirrored
        loc = low[1] + ':' + '\\'.join(p[2:])
        return loc, (TH6_NOTE if low[-1].endswith('.th6') else None)
    elif low[0] == 'logs':
        if len(p) == 2 and low[1] == 'enb_client.log':                         # rule 8
            return 'exe:enb_client.log', None
        if len(p) == 2 and re.fullmatch(r'enb_client\.\d+\.log', low[1]):
            return None, f'{NO_COUNTERPART}: a rotation of exe:enb_client.log (design section 6; retail deletes ' \
                         'the old log at the first login)'
        if len(p) == 2 and low[1] == 'vfs_shadow.log':
            return None, f"{NO_COUNTERPART}: the VFS shadow diagnostics (the ENB_VFS_SHADOW build's, rule 8)"
        if len(p) >= 3 and low[1] == 'connection':                             # rule 9
            return 'abs:' + p[-1], CONN_NOTE
    elif low[0] == 'crashes' and len(p) == 2 and re.fullmatch(r'crash-\d+\.txt', low[1]):   # rule 10
        return 'exe:_except.txt', 'a crash report (rule 10, numbered)'
    elif low[0] == 'data' and len(p) >= 3 and low[1] in ('data', 'exe'):      # rule 11: mirrored by root tag
        return low[1] + ':' + '\\'.join(p[2:]), 'FINDING: rule 11, an unclassified write (design section 2)'
    return None, "not a location of the design's section 2 rules"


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
            if root == 'user':
                logical, note = user_logical(rel)
            else:
                logical, note = None, 'the temporary-files root (ENB_TEMP_ROOT): reported apart, no retail counterpart'
            files.append(_rec(root, rel, full, logical, note))
    return files, excluded


def collect_instance(base, exe_dlls=(), manifest=None):
    """(files, excluded, deleted, notes) of an instance: its own files against its pristine snapshot
    (base\\.pristine\\manifest.json, or manifest: that file's {'files': {lower rel: {'rel', 'size', 'sha256'}}})."""
    notes = []
    if manifest is None:
        mpath = os.path.join(base, '.pristine', 'manifest.json')
        if not os.path.isfile(mpath):
            return [], [], [], [f'instance {base}: no pristine snapshot ({mpath}): its files not read']
        with open(mpath, encoding='utf-8') as f:
            manifest = json.load(f)
    pristine = manifest['files']
    dlls = {f'release/{d.lower()}' for d in exe_dlls}
    files, excluded, seen = [], [], set()
    for rel, full in _walk(base, skip_top=('.pristine', '.pristine.tmp')):
        k = rel.lower()
        if '/' not in k:
            excluded.append({'root': 'instance', 'rel': rel, 'reason': BASE_REASON})
            continue
        seen.add(k)
        reason = INSTANCE_EXCLUDE.get(k) or (EXE_DLL_REASON if k in dlls else None) \
            or (ENBTMP_REASON if k.endswith('.enbtmp') else None)
        size = os.path.getsize(full)
        entry = pristine.get(k)
        if reason:
            if entry is None or entry['size'] != size or entry['sha256'] != sha256_file(full):
                excluded.append({'root': 'instance', 'rel': rel, 'reason': reason})
            continue
        if entry is None:
            files.append(_rec('instance', rel, full, instance_logical(rel)))
            continue
        if entry['size'] == size and entry['sha256'] == sha256_file(full):
            continue
        appended = size > entry['size'] and sha256_prefix(full, entry['size']) == entry['sha256']
        extra = {'pristine_size': entry['size']} if appended else {}
        files.append(_rec('instance', rel, full, instance_logical(rel), status='appended' if appended else 'changed',
                          **extra))
    deleted = []
    for k, entry in sorted(pristine.items()):
        if k not in seen and '/' in k and k not in INSTANCE_EXCLUDE and k not in dlls:
            deleted.append({'root': 'instance', 'rel': entry['rel'], 'logical': instance_logical(entry['rel']),
                            'note': DELETED_NOTES.get(k)})
    return files, excluded, deleted, notes


def collect(user_root=None, temp_root=None, instance_base=None, exe_dlls=(), no_restore=False):
    """A run's output files: {'schema', 'mode', 'roots', 'files', 'excluded', 'deleted', 'notes'}; each file
    {'root', 'rel', 'size', 'sha256', 'path', 'logical', 'note', 'status', ['pristine_size']}."""
    got = {'schema': SCHEMA, 'mode': 'user_roots' if user_root else 'instance' if instance_base else 'none',
           'roots': {'user': user_root, 'temp': temp_root, 'instance': instance_base},
           'files': [], 'excluded': [], 'deleted': [], 'notes': []}
    if user_root:
        f, e = collect_user(user_root, temp_root)
        got['files'] += f
        got['excluded'] += e
    if instance_base:
        f, e, d, n = collect_instance(instance_base, exe_dlls)
        got['files'] += f
        got['excluded'] += e
        got['deleted'] += d
        got['notes'] += n
        if no_restore:
            got['notes'].append('--no-restore: the instance carried what earlier runs wrote; its files against the '
                                'pristine snapshot include theirs')
    elif user_root:
        got['notes'].append("the instance's files not read (no instance given)")
    return got


def snapshot(run_dir, **kw):
    """collect(**kw), the files outside run_dir copied under run_dir\\outfiles\\<root>\\, and run_dir\\outfiles.json
    written. Returns the record (paths absolute)."""
    got = collect(**kw)
    run_abs = os.path.abspath(run_dir)
    for r in got['files']:
        src = os.path.abspath(r['path'])
        inside = os.path.normcase(src).startswith(os.path.normcase(run_abs) + os.sep)
        if inside and r['root'] != 'instance':
            r['stored'] = os.path.relpath(src, run_abs).replace('\\', '/')
            continue
        dst = os.path.join(run_abs, STORE, r['root'], *r['rel'].split('/'))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        r['stored'] = os.path.relpath(dst, run_abs).replace('\\', '/')
        r['path'] = dst
    out = dict(got, files=[{k: v for k, v in r.items() if k != 'path'} for r in got['files']])
    with open(os.path.join(run_abs, RECORD), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, indent=1)
        f.write('\n')
    return got


def load(run_dir):
    """A run's record, each file's 'path' absolute: RUN\\outfiles.json, or RUN\\user and RUN\\temp read as they are
    (a run recorded before T2). Raises FileNotFoundError when neither is there."""
    rec = os.path.join(run_dir, RECORD)
    if os.path.isfile(rec):
        with open(rec, encoding='utf-8') as f:
            got = json.load(f)
        for r in got['files']:
            r['path'] = os.path.join(run_dir, *r['stored'].split('/'))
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


def normalise(logical, data):
    """(data with the logical location's timestamps replaced, number replaced); (data, 0) for any other file."""
    n = 0
    for rx, rep in _TS_RULES.get((logical or '').lower(), ()):
        data, k = rx.subn(rep, data)
        n += k
    return data, n


def compare_content(a, b, logical=None, tail_a=0, tail_b=0):
    """(status, text) of two files' bytes: 'SAME', 'SAME*' (equal after the logical location's timestamps were
    normalised: the text says so) or 'DIFF' (the first differing line). tail_*: compare from that offset."""
    da, db = _read(a['path'], tail_a), _read(b['path'], tail_b)
    if da == db:
        return 'SAME', ''
    na, ka = normalise(logical, da)
    nb, kb = normalise(logical, db)
    if (ka or kb) and na == nb:
        return 'SAME*', f'normalised {ka} + {kb} timestamps ({TS_RULE_TEXT[logical.lower()]})'
    if ka or kb:
        return 'DIFF', first_diff(na, nb) + f' (after normalising {TS_RULE_TEXT[logical.lower()]})'
    return 'DIFF', first_diff(da, db)


def _key_within(r):
    return r['root'], r['rel'].lower()


def compare_within(a, b):
    """Two runs of one client, every root's tree by relative path: [row]; row {'key', 'status', 'text'}, status
    SAME, SAME*, DIFF, ONLY-A, ONLY-B."""
    fa = {_key_within(r): r for r in a['files']}
    fb = {_key_within(r): r for r in b['files']}
    rows = []
    for k in sorted(set(fa) | set(fb)):
        ra, rb = fa.get(k), fb.get(k)
        name = f'{k[0]}:{(ra or rb)["rel"]}'
        if ra and rb:
            if ra['sha256'] == rb['sha256']:
                st, text = 'SAME', ''
            else:
                st, text = compare_content(ra, rb, ra.get('logical') or rb.get('logical'))
        else:
            st, text = ('ONLY-A', _describe(ra)) if ra else ('ONLY-B', _describe(rb))
        rows.append({'key': name, 'status': st, 'text': text})
    da = {(d['root'], d['rel'].lower()) for d in a.get('deleted', ())}
    db = {(d['root'], d['rel'].lower()) for d in b.get('deleted', ())}
    for k in sorted(da ^ db):
        rows.append({'key': f'{k[0]}:{k[1]}', 'status': 'DIFF',
                     'text': f'removed from the instance in {"A" if k in da else "B"} only'})
    return rows


def _describe(r):
    bits = [f'{r["size"]} bytes', r['status']]
    if r.get('logical'):
        bits.append(r['logical'])
    if r.get('note'):
        bits.append(r['note'])
    return ', '.join(bits)


def _known_alone(r):
    """The attribution of a file present for one client only, or None: a per-user file with no retail
    counterpart, or a cache file retail keeps where the instance's files are not read."""
    note = r.get('note') or ''
    if note.startswith(NO_COUNTERPART) or note in (TH6_NOTE, CONN_NOTE) or r['root'] == 'temp':
        return note
    return None


def compare_between(a, b):
    """A run of one client against a run of another (retail's layout, or the per-user one): each file on retail's
    logical location, matched by leaf name. [row]; status SAME, SAME*, KNOWN, DIFF, ONLY-A, ONLY-B, AMBIGUOUS."""
    def by_leaf(got):
        m, alone = {}, []
        for r in got['files']:
            if r.get('logical') and r.get('note') != TH6_NOTE:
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
            rows.append({'key': name, 'status': 'AMBIGUOUS',
                         'text': 'more than one file on this leaf name: A ' +
                                 (', '.join(f'{r["root"]}:{r["rel"]}' for r in la) or '(none)') + '; B ' +
                                 (', '.join(f'{r["root"]}:{r["rel"]}' for r in lb) or '(none)')})
            continue
        if not la or not lb:
            r, side = (la or lb)[0], 'ONLY-A' if la else 'ONLY-B'
            rows.append({'key': name, 'status': 'KNOWN' if _known_alone(r) else side,
                         'text': f'{side[-1]} only: {r["root"]}:{r["rel"]}, {_describe(r)}'})
            continue
        ra, rb = la[0], lb[0]
        where = f'A {ra["root"]}:{ra["rel"]}, B {rb["root"]}:{rb["rel"]} ({ra["logical"]})'
        if ra['sha256'] == rb['sha256']:
            rows.append({'key': name, 'status': 'SAME', 'text': where})
            continue
        st, text = compare_content(ra, rb, ra['logical'])
        if st == 'DIFF' and (ra['status'] == 'appended') != (rb['status'] == 'appended'):
            ta, tb = ra.get('pristine_size', 0), rb.get('pristine_size', 0)
            st2, text2 = compare_content(ra, rb, ra['logical'], ta, tb)
            app = 'A' if ra['status'] == 'appended' else 'B'
            why = (f"KNOWN: {app} appended to the file the instance held ({ta or tb} bytes before the run; retail "
                   'and the legacy mode append in place), compared on what the run appended')
            st, text = ('KNOWN', f'{why}: {st2}' + (f' ({text2})' if text2 else '')) if st2 != 'DIFF' else \
                ('DIFF', f'{why}: {text2}')
        rows.append({'key': name, 'status': st, 'text': where + (f': {text}' if text else '')})
    for side, alone in (('A', alone_a), ('B', alone_b)):
        for r in alone:
            known = _known_alone(r)
            rows.append({'key': f'{r["root"]}:{r["rel"]}', 'status': 'KNOWN' if known else f'ONLY-{side}',
                         'text': f'{side} only: {_describe(r)}'})
    return rows


FAILING = ('DIFF', 'ONLY-A', 'ONLY-B', 'AMBIGUOUS')


def verdict(rows):
    return 'DIFF' if any(r['status'] in FAILING for r in rows) else 'SAME'


def report(label_a, a, label_b, b, rows, how):
    """The printed report: what each run holds, every exclusion and note, every row, the verdict."""
    out = [f'output files (C4), {how}: A {label_a} ({a["mode"]}), B {label_b} ({b["mode"]})']
    for lab, got in (('A', a), ('B', b)):
        counts = {}
        for r in got['files']:
            counts[r['root']] = counts.get(r['root'], 0) + 1
        out.append(f'  {lab}: ' + (', '.join(f'{n} {root}' for root, n in sorted(counts.items())) or 'no files')
                   + (f', {len(got.get("deleted", []))} removed from the instance' if got.get('deleted') else ''))
        for e in got.get('excluded', ()):
            out.append(f'  {lab} excluded: {e["root"]}:{e["rel"]}: {e["reason"]}')
        for d in got.get('deleted', ()):
            out.append(f'  {lab} removed: {d["root"]}:{d["rel"]}' + (f' ({d["note"]})' if d.get('note') else ''))
        for n in got.get('notes', ()):
            out.append(f'  {lab} note: {n}')
    for r in rows:
        out.append(f'  {r["status"]:9} {r["key"]}' + (f': {r["text"]}' if r['text'] else ''))
    v = verdict(rows)
    n = {s: sum(1 for r in rows if r['status'] == s) for s in ('SAME', 'SAME*', 'KNOWN', *FAILING)}
    out.append(f'{v} ({", ".join(f"{k} {c}" for k, c in n.items() if c)}; advisory, gate G2a)')
    return '\n'.join(out)


def compare(run_a, run_b, how=None):
    """(verdict, rows, report text) of two run folders. how: 'within', 'between' or None (by the runs' modes)."""
    a, b = load(run_a), load(run_b)
    how = how or ('within' if a['mode'] == b['mode'] else 'between')
    rows = compare_within(a, b) if how == 'within' else compare_between(a, b)
    return verdict(rows), rows, report(run_a, a, run_b, b, rows, how)


def summary_line(got):
    """One line for e2e.log."""
    counts = {}
    for r in got['files']:
        counts[r['root']] = counts.get(r['root'], 0) + 1
    return (f'outfiles (C4): {got["mode"]}: ' + (', '.join(f'{n} {k}' for k, n in sorted(counts.items())) or 'none')
            + f'; {len(got["excluded"])} excluded, {len(got["deleted"])} removed from the instance'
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
    c.add_argument('--no-restore', action='store_true', help='the run was --no-restore (said in the record)')
    s = sub.add_parser('show', help='what a run wrote')
    s.add_argument('run')
    m = sub.add_parser('compare', help='two runs\' output files')
    m.add_argument('a')
    m.add_argument('b')
    g = m.add_mutually_exclusive_group()
    g.add_argument('--within', action='store_true', help='two runs of one client: by relative path')
    g.add_argument('--between', action='store_true', help='two clients: retail\'s logical locations by leaf name')
    m.add_argument('--json', help='write the rows here')
    args = p.parse_args(argv)
    if args.cmd == 'collect':
        base = _instance_base(args.instance, args.ea) if args.instance else None
        got = snapshot(args.run, user_root=args.user_root and os.path.abspath(args.user_root),
                       temp_root=args.temp_root and os.path.abspath(args.temp_root), instance_base=base,
                       no_restore=args.no_restore)
        print(summary_line(got))
        return 0
    try:
        if args.cmd == 'show':
            got = load(args.run)
            print(f'{args.run}: {got["mode"]}')
            for r in got['files']:
                print(f'  {r["root"]}:{r["rel"]}: {_describe(r)}')
            for e in got['excluded']:
                print(f'  excluded {e["root"]}:{e["rel"]}: {e["reason"]}')
            for d in got.get('deleted', ()):
                print(f'  removed {d["root"]}:{d["rel"]}' + (f' ({d["note"]})' if d.get('note') else ''))
            for n in got['notes']:
                print(f'  note: {n}')
            return 0
        v, rows, text = compare(args.a, args.b, 'within' if args.within else 'between' if args.between else None)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 2
    print(text)
    if args.json:
        with open(args.json, 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'verdict': v, 'rows': rows}, f, indent=1)
    return 0 if v == 'SAME' else 1


if __name__ == '__main__':
    sys.exit(main())
