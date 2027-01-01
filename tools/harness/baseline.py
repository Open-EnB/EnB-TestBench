"""The baseline store (docs/test-plan.md C1, gate G1): retail runs of e2e scenarios under the deterministic method,
kept with a manifest in the private repository Open-EnB/baselines-det, checked out at machine.py's `baselines`.

    python tools/harness/baseline.py capture NAME... [--runs 2] [--parallel N] [--store DIR]
    python tools/harness/baseline.py capture --set SET [NAME...] [--alone NAME...]     SET: one session a run
    python tools/harness/baseline.py capture --exe PATH ...        a build other than retail (ours-mode), as above
    python tools/harness/baseline.py capture --exe PATH --binding native [--undeclared LAYER]     a native client
    python tools/harness/baseline.py verify [NAME...] [--store DIR]
    python tools/harness/baseline.py verify --exact --run RUN [--set SET] [--client C] [--env E] [--store DIR]
    python tools/harness/baseline.py verify --run RUN ...       (of a --det store: the same as --exact)
    python tools/harness/baseline.py compare-runs A B
    python tools/harness/baseline.py resummarize RUN... [--write]       stored runs' audio summaries -> schema 2
    python tools/harness/baseline.py check-recapture NEW OLD            a re-capture against the stored runs
    python tools/harness/baseline.py list [--store DIR]
    python tools/harness/baseline.py inputs [SET...] [--write] [--save-db] [--apply-db] [--store DIR]
    python tools/harness/baseline.py tools [--add EXE...] [--store DIR]
    python tools/harness/baseline.py capture --live [SERVER] NAME... --store DIR      the old method (real clock)

Layout of the store:  runs/<client>/<env>/<scenario or set>/<YYYYMMDD-HHMMSS>/   one stored run (UTC start time):
    manifest.json, e2e.log, events.log, testserver.log, d3d8shot.log, d3d8shot_stamps.log (each line with its
    frame), detclock.json, detclock_frames.txt, detnet.log, camera.txt, messages.log (if any; filtered above
    MESSAGES_RAW_MAX, the manifest's messages_log), audio-NAME.json, result-<scenario>.json, shot_*.png and .json
    (the draw logs), packets.json ({scenario: [packets the client sent]}, e2e.sent_packets)
runs/<client>/<env>/<scenario or set>/exact.json: every stored run of the folder against every other, exactly.
<client> is <kind>-<first 8 hex of the exe's SHA-256>, kind 'retail' or, with --exe, the build's window tag
(clientrun.window_tag: client-exact, next-transitional, next-transitional-x64, next-portable); <env> is <machine label>-<W>x<H> (the shots'
size).
.staging/ (git-ignored) holds the session folders while capturing; a run that was not stored stays there.

capture runs the retail client (copies, D190) with e2e.py --det against the test server (DET_SERVERS: the server
scenario of each e2e scenario; D3D8SHOT_FRAMES from a scenario's frames: header), --runs runs of each unit, up to
--parallel at once, each in a slot of the client lock with an instance of its own. A unit is one scenario, or with
--set a set's scenarios in one session a run (none named: e2e's default set
but the ts_* ones). A run that failed, or let real time in
(detrun.run_health), is run again (--retries). The runs of a unit are then compared with zero tolerance; only when
every pair is SAME are they stored (and compared again as stored). A DIFF is reported and nothing of that unit is
stored. capture refuses a stale or missing proxy, audio log or test server build (builds.py) and an uncommitted
harness (--allow-dirty). The manifest names the method, the contract version, the harness commit, every build's
SHA-256, the server scenario, the det switches, the run's health and whether the event log holds the file-probe lines
(the proxy's CreateFileA lines, contract C-EVT-2), and every run that was rejected and run again ('reruns').

capture --exe PATH stores that build's runs, under the same method and rules: what is compared before storing is the
build against itself, so no declared deviation applies. The exe needs its .map's det switches (detswitches.py), and
the manifest's client names the exe's file, SHA-256, .map's SHA-256, the REVISION.txt beside it, if any, and each DLL
beside it the run copied (name and SHA-256: clientrun.exe_dlls); with DLLs the client id is named by the exe's
and their hashes together (client_id_hash), without by the exe's as ever. A run
compared with the store without --client is compared with the retail baselines only (a stored run of a build of ours
too): name a stored build with --client to compare with it.

capture --exe PATH --binding native stores a client that runs without the proxies (e2e --binding native). Its layers are
those its contract.json declares (C-DCL-1); a layer it does not declare is never compared, so capture takes only a run
that declares every layer but those named with --undeclared, and refuses a name the run does declare. The manifest's
'native' names both lists, its 'builds' and 'proxy' the test server alone (no proxy was loaded). A state log the run
declares is stored gzipped (STATE_GZ) and compared as the raw one is.

Exact runs have no spread, so a --det folder has no noise.json: exact.json records that its stored runs are
identical, and verify checks it covers them. verify checks every stored file against its manifest's SHA-256 (a Git
LFS pointer is reported as "run git lfs pull"); it needs neither the game nor Windows.
verify --exact and compare-runs take no tolerance: every shot, draw log, audio item and value (the summary's schema 2;
against a schema-1 summary the values read NOTHING COMPARED and the scenario 'SAME (audio values NOTHING
COMPARED)', README "The audio summary's schema") and message must be equal, but
for the message bytes the client fills with garbage (pktmask.py's table, by message and field, counted on each line;
docs/test-server.md section 10). They compare the file layers too (contract 1.2 section 13.5; file_layers): per
scenario (its frames from its first fixed frame in e2e.log to the next scenario's), the load events per frame
(loadevents.py: derived from a binding (a) run's CreateFileA lines, a binding (b) run's own load / write lines),
with SRC when both runs are one build kind (O-EVT-2), by the cross-client key otherwise (O-EVT-1); for two binding
(a) runs also the CreateFileA lines per frame, reported apart; a binding (b) run's probe layer reads NOT COMPARED
(O-EVT-3). A derivation anomaly (a `!` class) is a difference, an `abs:` occurrence a note (O-EVT-1). A stamps file in
one run only, or a Git LFS pointer, is a DIFF; none in either run, or a session without a file event, reads 'file
layers: NOTHING COMPARED' and is never SAME (C-DCL-4).
A build may declare that it differs from retail on purpose (deviations.py: its contract.json, or deviations.json):
between that build and retail or client-exact, and nowhere else, such a difference reads 'SAME (N declared
deviation(s))' with the bytes and the client's reference, counted apart from SAME.
A stored run given as RUN (retail against retail) is left out of the stored runs it is compared with.

The old method (capture --live: the local Net-7 server through antprox, on the real clock) writes runs judged by
their spread (noise.json; verify --run without --exact: SAME, DIFF, NOT COMPARABLE, RETAIL-UNSTABLE). Those are never
mixed into a --det store, so it needs --store. With --set the scenarios run as one e2e session a run. capture --live
restores the database state (inputs/db) before each run (--no-db-restore: not), in place through Net7.exe's control
port, or with a restart (--restart; the default when a scenario is sp_*).

inputs/ holds what a second device needs to repeat a run: captures/ (the replay set, machine.py `recordings`: the test
server's replays are built from it), records/<YYYYMMDD-HHMMSS>/ (e2e record's tracks), db/ (the test account's row and
its avatars' restore scripts, content/ scripts; README.md there). inputs/manifest.json: every file's SHA-256 and size,
the captures' replay ids and the scenarios that use them, a hash per set. `inputs` checks it (verify does too), with
SET names lists their files; --write rewrites it; --save-db dumps the database state; --apply-db restores it.
tools/antprox/ holds the proxy the live runs use (antprox-rs.exe; machine.py antprox_dir; the store's older pins of
antreplay.exe are checked against the manifest as before, no run starts it any more) with a
manifest.json (version, SHA-256, size, source path and its repo's HEAD); `tools --add EXE` copies and records one;
verify checks it.
"""

import argparse
import configparser
import datetime
import difflib
import hashlib
import itertools
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib

try:
    import numpy as _np                         # optional: the multiset compare's large groups
except ImportError:
    _np = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import machine                                  # noqa: E402
import pktmask                                  # noqa: E402  (the client's garbage bytes in messages)
import drawmask                                 # noqa: E402  (the draw-log values the device never reads)
import deviations                               # noqa: E402  (what a build declares it sends differently)
import builds as buildinfo                      # noqa: E402  (the proxies' and the test server's builds, the contract)
sys.path.append(os.path.join(os.path.dirname(HERE), 'testserver'))
import logcmp                                   # noqa: E402  (the test server's log: masking, byte ranges)
import loadevents                               # noqa: E402  (the file layers: load events, probe lines)
import splitgc                                  # noqa: E402  (verify --exact --split-at: the sign-in's end)

SCHEMA = 1
LOGS = ('e2e.log', 'events.log', 'antprox.out', 'd3d8shot.log', 'camera.txt', 'camera-track.txt', 'messages.log')
# The deterministic method (capture, gate G1). The test server scenario each e2e scenario runs against:
DET_SERVER = 'replay'           # the default set and the _det_* controls
DET_SERVERS = {'ts_charselect': 'charselect_two', 'ts_charcreate': 'charselect_two', 'ts_enter': 'charselect_two',
               'ts_account': 'jupiter_karen', 'ts_world': 'jupiter_karen', 'ts_station': 'station_karen',
               'sb_jobs_reply_4': 'live/sb_jobs_fixed'}      # that recording's own reply has 4 bytes
# what a --det run keeps besides LOGS: the server's messages (verify reads them), the frame each proxy line was logged
# in, and the clock's and the network gate's records (the run's health)
DET_LOGS = ('testserver.log', 'testserver.out', 'd3d8shot_stamps.log', 'detclock.json', 'detclock_frames.txt',
            'detclock.log', 'detnet.log', 'early_dialogs.log',
            'contract.json')   # a native client's own declarations (deviations.py): a stored run keeps them
DET_DRAWLOG = 'd3d8shot-drawlog 2'          # floats as bits (client contract C-DRW-3)
SEM_DRAWLOG = 'enb-semdraw 1'               # a native client's own (contract section 13.3; semdraw.py)
REPLACED_FILE = 'replaced.json'      # in a scenario's folder: its runs are no reference any more (replaced_by)
EXACT_FILE = 'exact.json'
STATE_LOG, STATE_GZ = 'state.jsonl', 'state.jsonl.gz'       # a stored native run keeps its declared state log gzipped
# messages.log (the client's -ENABLE_MESSAGES stream) is stored as it is only up to MESSAGES_RAW_MAX; a larger one (a
# space session's: 49-58 MB, 99 % effect_description.cpp's three asserts a frame and frameint.cpp's frame-rate line)
# is stored filtered (filter_messages: the frame-rate lines dropped, an assert repeated since the last other line
# folded to one '[repeated N x]' line) and cut at MESSAGES_MAX; the full log stays in the e2e session folder
# (.staging, git-ignored) and the manifest's messages_log gives its size, SHA-256 and what was done.
MESSAGES_RAW_MAX = 1 << 20
MESSAGES_MAX = 4 << 20
MESSAGES_DROP = re.compile(r'^STAT\s+Render: Frame Rate =')
MESSAGES_TS = re.compile(r'^(\d\d:\d\d:\d\d\.\d+)\s+')
MESSAGES_ASSERT = re.compile(r'^ERROR\s+(?:G_ASSERT|FAIL_IF):\s')
LFS_HEAD = b'version https://git-lfs.github.com/spec/v1'
# The client's own settings: RegistryClass opens HKEY_LOCAL_MACHINE (the 32-bit view: WOW6432Node); a client run
# without elevation reads and writes UAC's per-user copy, HKCU\Software\Classes\VirtualStore\MACHINE\SOFTWARE\...,
# over it. Both are read (never written) and merged ('effective').
REG_KEY = r'SOFTWARE\Westwood Studios\Earth and Beyond'
REG_VSTORE = r'Software\Classes\VirtualStore\MACHINE\SOFTWARE\WOW6432Node\Westwood Studios\Earth and Beyond'
# release\ files the runs write or replace: not part of the data's identity
VOLATILE = {'client.exe', 'client.map', 'd3d8.dll', 'stubs.log', '_except.txt', 'd3d8shot.log', 'authlogin.log',
            'stderr.txt', 'chat.log'}
# Scenarios that need a session of their own: sb_emote_dock starts where the login leaves the character (the hangar,
# room 0; every other station scenario's own steps start in the concourse, room 1, and end there) and ends docked in
# the hangar again, so it can neither follow nor precede another scenario in one session (2026-11-24: sb_buysell
# after it, 'walk-to -44,-38: not moving'). sb_manufacture_make fails after sb_buysell in one session (2026-11-24:
# step 84, "wait-event antprox 'sent ITEM_BASE': not seen within 20 s") and passes alone. A set's capture runs each
# of them alone, as a scenario folder of its own
SESSION_OWN = ('sb_emote_dock', 'sb_manufacture_make')
SMALL = 16 * 1024               # data id: files up to this size are hashed by content, larger ones by size only


# ---------------------------------------------------------------- small helpers (portable)

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def is_lfs_pointer(path):
    try:
        with open(path, 'rb') as f:
            return f.read(len(LFS_HEAD)) == LFS_HEAD
    except OSError:
        return False


def png_size(path):
    with open(path, 'rb') as f:
        head = f.read(24)
    if head[:8] != b'\x89PNG\r\n\x1a\n' or head[12:16] != b'IHDR':
        return None
    return list(struct.unpack('>II', head[16:24]))


def store_root(args):
    return os.path.abspath(getattr(args, 'store', None) or machine.get('baselines'))


def write_json(path, data):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, indent=1, sort_keys=False)
        f.write('\n')


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def shot_keys(shots):
    """[(shot name, path)] -> [(key, path)]: the name, NAME#2 for its second shot of the scenario, ..."""
    seen, out = {}, []
    for name, path in shots:
        seen[name] = seen.get(name, 0) + 1
        out.append((name if seen[name] == 1 else f'{name}#{seen[name]}', path))
    return out


def data_id(root, ea_root=None):
    """The identity of a data root (release\\ and Data\\) without hashing gigabytes: a SHA-256 over the sorted
    (relative path, size) of every file, with the content hash of each file up to SMALL bytes; release\\'s files the
    runs write (VOLATILE, *.log), Data\\client\\ini and output (the instance's own copies) and the *.th6 thumbnails
    the client writes are left out."""
    lines, count, total = [], 0, 0
    for top in ('release', 'Data'):
        base = os.path.join(root, top)
        for d, dirs, files in os.walk(base):
            rel_d = os.path.relpath(d, root).replace('\\', '/')
            if rel_d.lower() in ('data/client/ini', 'data/client/output'):
                dirs[:] = []
                continue
            dirs.sort()
            for f in sorted(files):
                low = f.lower()
                if top == 'release' and d == base and (low in VOLATILE or low.endswith('.log')):
                    continue
                if low.endswith('.th6'):
                    continue
                p = os.path.join(d, f)
                size = os.path.getsize(p)
                rel = (rel_d + '/' + f).lower()
                lines.append(f'{rel}\t{size}\t{sha256_file(p) if size <= SMALL else ""}\n')
                count += 1
                total += size
    lines.sort()
    kind = 'ea' if ea_root and os.path.normcase(os.path.abspath(root)) == os.path.normcase(os.path.abspath(ea_root)) \
        else 'clientpoc-net7'
    return {'id': hashlib.sha256(''.join(lines).encode()).hexdigest(), 'kind': kind, 'files': count, 'bytes': total,
            'rule': f'sha256 over sorted (path, size, sha256 if <= {SMALL} bytes) of release/ and Data/ '
                    '(not Data/client/ini, Data/client/output, *.th6, release/ logs and run files)'}


def ini_settings(ini_dir):
    """Data\\client\\ini of the instance the run used: file count and a hash over (name, sha256); auth.ini apart
    (antprox rewrites its server URLs at every start)."""
    if not os.path.isdir(ini_dir):
        return None
    rows, auth = [], None
    for f in sorted(os.listdir(ini_dir), key=str.lower):
        p = os.path.join(ini_dir, f)
        if not os.path.isfile(p):
            continue
        if f.lower() == 'auth.ini':
            auth = sha256_file(p)
            continue
        rows.append(f'{f.lower()}\t{sha256_file(p)}\n')
    return {'files': len(rows) + (auth is not None), 'sha256': hashlib.sha256(''.join(rows).encode()).hexdigest(),
            'auth_ini_sha256': auth, 'rule': 'sha256 over sorted (name, sha256) of every file but auth.ini'}


def client_ini_settings(session, user_root=None):
    """The run's ENB_USER_ROOT\\settings\\client.ini (contract 1.8 C-PRC-8, TB-1), when present: {'sha256', 'bytes',
    'text', 'parsed'}. Returns None when absent (e.g. retail, client-exact, or a fresh user root where client.ini was
    never created)."""
    candidates = ([os.path.join(user_root, 'settings', 'client.ini')] if user_root else
                  [os.path.join(session, 'user', 'settings', 'client.ini'),
                   os.path.join(session, 'outfiles', 'user', 'settings', 'client.ini')])
    path = next((p for p in candidates if os.path.isfile(p)), None)
    if path is None:
        return None
    with open(path, encoding='utf-8-sig', errors='replace') as f:
        text = f.read()
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read_string(text)
        parsed = {sec: dict(cp.items(sec)) for sec in cp.sections()}
    except configparser.Error:
        parsed = None
    return {'sha256': sha256_file(path), 'bytes': os.path.getsize(path), 'text': text, 'parsed': parsed}


# ---------------------------------------------------------------- Windows-only readings (None elsewhere)

def _reg_tree(hive, path, flags=0):
    import winreg
    try:
        key = winreg.OpenKey(hive, path, 0, winreg.KEY_READ | flags)
    except OSError:
        return None
    out = {}
    with key:
        i = 0
        while True:
            try:
                name, value, typ = winreg.EnumValue(key, i)
            except OSError:
                break
            if isinstance(value, bytes):
                value = value.hex()
            out[name or '(default)'] = value
            i += 1
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(key, i)
            except OSError:
                break
            out[sub + '\\'] = _reg_tree(hive, path + '\\' + sub, flags)
            i += 1
    return out


def _merge(base, over):
    out = dict(base or {})
    for k, v in (over or {}).items():
        out[k] = _merge(out.get(k), v) if isinstance(v, dict) else v
    return out


def registry_settings():
    """The client's registry settings, read only: {'hklm', 'virtualstore', 'effective'}, or None off Windows."""
    try:
        import winreg
    except ImportError:
        return None
    hklm = _reg_tree(winreg.HKEY_LOCAL_MACHINE, REG_KEY, winreg.KEY_WOW64_32KEY)
    vs = _reg_tree(winreg.HKEY_CURRENT_USER, REG_VSTORE)
    return {'key': 'HKLM\\' + REG_KEY + ' (32-bit view)', 'hklm': hklm, 'virtualstore': vs,
            'effective': _merge(hklm, vs)}


def git_state(root=None):
    """The commit of a checkout: the reconstruction's (enb_root) by default, or the harness's own (ROOT)."""
    root = root or machine.get('enb_root')

    def git(*a):
        return subprocess.run(['git', '-C', root] + list(a), capture_output=True, text=True).stdout.strip()
    try:
        return {'commit': git('rev-parse', 'HEAD'),
                'dirty': bool(git('status', '--porcelain', '--untracked-files=no'))}
    except OSError:
        return None


# ---------------------------------------------------------------- capture

def scenario_files(name):
    """{repo path: sha256} of the scenario, every file it includes, gadgets.txt and shot_mask.txt."""
    import e2e
    seen = []

    def loader(n):
        if n not in seen:
            seen.append(n)
        return e2e.file_loader(n)
    e2e.parse(loader(name), name, e2e.load_gadgets(), loader)
    paths = [os.path.join(e2e.SCN, n + '.scn') for n in seen]
    paths += [os.path.join(e2e.SCN, 'gadgets.txt'), e2e.SHOT_MASK]
    return {os.path.relpath(p, ROOT).replace('\\', '/'): sha256_file(p) for p in paths if os.path.exists(p)}


def antprox_used():
    path = machine.get('antprox')       # clientrun.antprox_exe; ANTPROX_EXE overrides it
    version = None
    try:                                # /DESCRIBE prints the options as JSON, with the version
        r = subprocess.run([path, '/DESCRIBE'], capture_output=True, text=True, timeout=20)
        version = json.loads(r.stdout).get('version')
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        pass
    return {'file': os.path.basename(path), 'version': version,
            'sha256': sha256_file(path) if os.path.exists(path) else None}


def antreplay_used():
    """What the manifest's 'antreplay' says from antprox 1.3.0 on (RS55): no replay server is started, so 'not used'
    (the keys of the older records, which named antreplay.exe, its version and SHA-256, are kept: a reader of either
    sees the same shape; the stored manifests of earlier runs are not touched)."""
    return {'file': None, 'version': None, 'used': False, 'sha256': None}


def exe_version(path):
    """A Windows exe's version resource (ProductVersion, else FileVersion), or None."""
    if sys.platform != 'win32' or not os.path.exists(path):
        return None
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-Command',
                            f"$v=(Get-Item -LiteralPath '{path}').VersionInfo; if ($v.ProductVersion) "
                            "{$v.ProductVersion} else {$v.FileVersion}"], capture_output=True, text=True, timeout=60)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def filter_messages(src, dst, limit=MESSAGES_MAX):
    """Writes DST, the stored copy of the messages.log SRC: every line but frameint.cpp's per-frame 'Render: Frame
    Rate' (dropped, counted), and a G_ASSERT / FAIL_IF line whose text (after the timestamp) already came since the
    last other kept line folded: at that next line (or the end) one '<last time> [repeated N x] <text>' line per
    folded text, in the order first seen. Cut at LIMIT bytes on a line boundary with a '[cut: ...]' line. Returns
    {'bytes', 'sha256', 'lines' of SRC, 'stored_bytes', 'dropped', 'folded', 'cut'}."""
    h = hashlib.sha256()
    info = {'bytes': 0, 'lines': 0, 'dropped': 0, 'folded': 0, 'cut': False}
    pending = {}                    # assert text -> [repeats, last timestamp], since the last other line
    out_bytes = [0]
    cut_lines = [0]

    def put(fo, s):
        b = s.encode('utf-8', 'replace')
        if info['cut'] or out_bytes[0] + len(b) > limit:
            info['cut'] = True
            cut_lines[0] += 1
            return
        fo.write(b)
        out_bytes[0] += len(b)

    def flush(fo):
        for text, (n, ts) in pending.items():
            if n:
                put(fo, f'{ts} [repeated {n} x] {text}\n')
        pending.clear()

    with open(src, 'rb') as fi, open(dst, 'wb') as fo:
        for raw in fi:
            h.update(raw)
            info['bytes'] += len(raw)
            info['lines'] += 1
            line = raw.decode('utf-8', 'replace').rstrip('\r\n')
            m = MESSAGES_TS.match(line)
            ts, body = (m.group(1), line[m.end():]) if m else ('', line)
            if MESSAGES_DROP.match(body):
                info['dropped'] += 1
                continue
            if MESSAGES_ASSERT.match(body):
                if body in pending:
                    pending[body][0] += 1
                    pending[body][1] = ts
                    info['folded'] += 1
                    continue
                pending[body] = [0, ts]
            else:
                flush(fo)
            put(fo, line + '\n')
        flush(fo)
        if info['cut']:
            tail = f'[cut: {cut_lines[0]} more lines past {limit} bytes; the full log is the e2e session\'s]\n'
            fo.write(tail.encode('utf-8'))
            out_bytes[0] += len(tail)
    info['sha256'] = h.hexdigest()
    info['stored_bytes'] = out_bytes[0]
    return info


def store_messages(session, dest):
    """messages.log of SESSION into DEST: as it is up to MESSAGES_RAW_MAX, else filter_messages' copy. Returns the
    manifest's messages_log ({'bytes', 'sha256', 'kept': 'full' | 'filtered', ...}) or None without a log."""
    src = os.path.join(session, 'messages.log')
    if not os.path.exists(src):
        return None
    if os.path.getsize(src) <= MESSAGES_RAW_MAX:
        shutil.copy2(src, os.path.join(dest, 'messages.log'))
        return {'bytes': os.path.getsize(src), 'sha256': sha256_file(src), 'kept': 'full'}
    info = filter_messages(src, os.path.join(dest, 'messages.log'))
    info['kept'] = 'filtered'
    return info


def stored_net_profile(results):
    """The manifest's net_profile: the effective ENB_NET_PROFILE of the run ('test', or whatever the caller set), or None
    when the client's environment had none (retail, client-exact) or the result predates the field (e2e's result-*.json
    carries it from 2026-12-20). A stored manifest without the key is an older run; readers use .get('net_profile')."""
    for r in results:
        if r and r.get('net_profile') is not None:
            return r['net_profile']
    return None


def store_semlog(shot, dest):
    """The semantic draw log of SHOT gzipped into DEST -> 1, or 0 without one."""
    log = semlog_path(shot)
    if log is None:
        return 0
    gzip_copy(log, os.path.join(dest, os.path.basename(log) + '.gz'))
    return 1


def store_run(store, client, label, name, session, result, start_utc, common, ini, db, log, set_scens=None,
              srv=None, secs=None, extra=None, user_root=None):
    """Copies one PASS run from an e2e session folder into the store; returns the run folder. set_scens: a set's run
    ([(scenario, its result)] in the order run, all in this one session), stored under runs/<client>/<env>/<name>/
    with the scenarios listed in the manifest; else name is the one scenario and result its result. SRV: what was
    done to the server before the run (db_apply's 'server', or {'restore': 'none'}); SECS: the session's seconds.
    EXTRA: more manifest keys; with common's method 'det' the deterministic run's logs are kept too."""
    import e2e
    names = [n for n, _ in set_scens] if set_scens else [name]
    all_shots = indexed_shots([session])
    first = next((s for n in names for s in all_shots.get(n, [])), None)
    shot = first[1] if first else next((p for p in fixed_frames(session)[0].values() if p.endswith('.png')), None)
    size = png_size(shot) if shot else None
    env = f'{label}-{size[0]}x{size[1]}' if size else f'{label}-noshots'
    stamp = time.strftime('%Y%m%d-%H%M%S', time.gmtime(start_utc))
    dest = os.path.join(store, 'runs', client, env, name, stamp)
    n = 1
    while os.path.exists(dest):
        n += 1
        dest = os.path.join(store, 'runs', client, env, name, f'{stamp}-{n}')
    os.makedirs(dest)
    det = common.get('method') == 'det'
    sem = det and 'draw' in declared_profiles(session)      # the native client's semantic draw logs, gzipped
    n_sem = 0
    for f in LOGS + (DET_LOGS if det else ()) + tuple(f'result-{x}.json' for x in names):
        if f != 'messages.log' and os.path.exists(os.path.join(session, f)):
            shutil.copy2(os.path.join(session, f), os.path.join(dest, f))
    for f in sorted(os.listdir(session)):   # e2e db-avatars dumps (UI-01: the created character as stored)
        if re.fullmatch(r'db-[A-Za-z0-9_-]+\.sql', f):
            shutil.copy2(os.path.join(session, f), os.path.join(dest, f))
    mlog = store_messages(session, dest)
    entries = []
    for x in names:
        shot_list, draw_list = [], []
        for key, path in shot_keys(all_shots.get(x, [])):
            shutil.copy2(path, os.path.join(dest, os.path.basename(path)))
            shot_list.append([key, os.path.basename(path)])
            n_sem += store_semlog(path, dest) if sem else 0
            dl = drawlog_path(path)
            if dl:
                shutil.copy2(dl, os.path.join(dest, os.path.basename(dl)))
                draw_list.append([key, os.path.basename(dl)])
        entries.append({'name': x, 'shots': shot_list, 'drawlogs': draw_list})
    # D3D8SHOT_FRAMES's shots are the session's: kept with the first scenario, under their own keys (only verify
    # --exact and compare-runs read them)
    for field, found in zip(('frame_shots', 'frame_drawlogs'), fixed_frames(session)):
        if found:
            for path in found.values():
                shutil.copy2(path, os.path.join(dest, os.path.basename(path)))
                n_sem += store_semlog(path, dest) if sem and field == 'frame_shots' else 0
            entries[0][field] = [[key, os.path.basename(path)] for key, path in sorted(found.items())]
    audio, alog = session_audio(session, set_scens or [(name, result)])
    for en in entries:
        if en['name'] in audio:
            en['audio'] = f'audio-{en["name"]}.json'
            write_json(os.path.join(dest, en['audio']), audio[en['name']])
    if alog:
        alog['kept'] = alog['bytes'] < AUDIO_RAW_MAX
        if alog['kept']:
            shutil.copy2(os.path.join(session, 'audio.jsonl'), os.path.join(dest, 'audio.jsonl'))
        else:           # the raw log gzipped: a later summary schema is rebuilt from it (resummarize)
            gzip_copy(os.path.join(session, 'audio.jsonl'), os.path.join(dest, AUDIO_GZ))
            alog['gz'] = AUDIO_GZ
    if det and 'state' in declared_profiles(session):
        if os.path.isfile(os.path.join(session, STATE_LOG)):
            gzip_copy(os.path.join(session, STATE_LOG), os.path.join(dest, STATE_GZ))
        if os.path.isfile(os.path.join(session, 'state_diag.txt')):
            shutil.copy2(os.path.join(session, 'state_diag.txt'), os.path.join(dest, 'state_diag.txt'))
    pk = e2e.sent_packets(session)
    write_json(os.path.join(dest, 'packets.json'), {x: pk.get(x, []) for x in names})
    files = {f: {'sha256': sha256_file(os.path.join(dest, f)), 'bytes': os.path.getsize(os.path.join(dest, f))}
             for f in sorted(os.listdir(dest))}
    sfiles = {}
    for x in names:
        sfiles.update(scenario_files(x))
    settings = {'registry': common['registry'], 'ini': ini}
    cini = client_ini_settings(session, user_root=user_root)
    if cini is not None:
        settings['client_ini'] = cini
    man = {'schema': SCHEMA, 'scenario': name,
           'captured_utc': datetime.datetime.fromtimestamp(start_utc, datetime.timezone.utc).strftime(
               '%Y-%m-%dT%H:%M:%SZ'),
           'client': dict({'name': client, 'exe_sha256': common['exe_sha256']}, **common.get('client_exe', {})),
           'env': env, 'resolution': size,
           'data': common['data'], 'settings': settings,
           'machine': common['machine'], 'proxy': common['proxy'],
           **{k: common[k] for k in ('antprox', 'antreplay', 'testbench') if k in common},
           'enb': common['enb'], 'scenario_files': dict(sorted(sfiles.items())),
           'server': common['server'] if det else dict(common['server'], db=db, **(srv or {'restore': 'none'})),
           'e2e_session': os.path.basename(session), 'audio_log': alog}
    if det:
        man.update(method='det', contract=common['contract'], builds=common['builds'])
    man.update(extra or {})
    man['net_profile'] = stored_net_profile([r for _, r in set_scens] if set_scens else [result])
    if mlog:
        man['messages_log'] = mlog
    if secs is not None:
        man['session_seconds'] = round(secs, 1)
    if set_scens:
        res = dict(set_scens)
        for e in entries:
            e['verdict'] = e2e.verdict(res[e['name']])
            e['failure'] = res[e['name']].get('failure')
        man.update(set=name, verdict='PASS' if all(e['verdict'] == 'PASS' for e in entries) else 'FAIL',
                   order=names, scenarios=entries)
        what = f'{len(names)} scenarios, {sum(len(e["shots"]) for e in entries)} shots, ' \
               f'{sum(len(e["drawlogs"]) for e in entries)} draw logs, {sum("audio" in e for e in entries)} audio'
    else:
        man.update(verdict=e2e.verdict(result), failure=result.get('failure'), shots=entries[0]['shots'],
                   drawlogs=entries[0]['drawlogs'],
                   **{k: entries[0][k] for k in ('audio', 'frame_shots', 'frame_drawlogs') if k in entries[0]})
        what = f'{len(entries[0]["shots"])} shots, {len(entries[0]["drawlogs"])} draw logs' \
            + (f', {len(entries[0]["frame_shots"])} fixed frames' if 'frame_shots' in entries[0] else '')
    if n_sem:
        what += f', {n_sem} semantic draw logs'
    man['files'] = files
    write_json(os.path.join(dest, 'manifest.json'), man)
    log(f'baseline: stored {os.path.relpath(dest, store)} ({what})')
    return dest


def capture_live(args):
    """capture --live: the old method (the local Net-7 server through antprox, the real clock), into a store of its own."""
    import clientrun
    import e2e
    store = store_root(args)
    if not args.store or det_runs(store):
        print('baseline: capture --live is the old method (real clock): give --store a store of its own, not the '
              '--det store')
        return 2
    args.runs = args.runs or 3
    if not os.path.isdir(os.path.join(store, '.git')):
        print(f'baseline: {store} is not a checkout of the store (git clone it there first)')
        return 2
    staging = os.path.join(store, '.staging')
    os.makedirs(staging, exist_ok=True)
    if args.set and not args.names:
        args.names = e2e.scenario_names(bool(args.live))      # e2e's default set
    own = [n for n in args.names if n in SESSION_OWN] if args.set else []
    if own:
        print(f'baseline: {", ".join(own)} need a session of their own (SESSION_OWN): captured alone, not in the set',
              flush=True)
    for n in args.names:
        e2e.load(n)                     # a scenario error before any client starts
    exe = clientrun.RETAIL
    exe_sha = sha256_file(exe)
    client = 'retail-' + exe_sha[:8]
    gpu = machine.gpu_info()
    label = machine.get('label')
    common = {
        'exe_sha256': exe_sha,
        'data': data_id(clientrun.CLIENT_DATA_ROOT, clientrun.EA_DATA_ROOT),
        'registry': registry_settings(),
        'machine': {'label': label, 'gpu': gpu and gpu['name'], 'driver': gpu and gpu['driver'],
                    'os': machine.os_version()},
        'proxy': {'d3d8_sha256': sha256_file(clientrun.PROXY) if os.path.exists(clientrun.PROXY) else None},
        'antprox': antprox_used(),
        'antreplay': antreplay_used(),
        'enb': git_state(),
        'testbench': git_state(ROOT),
        'server': dict({'mode': 'live', 'server': args.live}, **({'antprox_args': args.antprox_arg}
                                                                 if args.antprox_arg else {})),
    }
    restore = bool(args.live) and not args.no_db_restore
    # a restart before each run: --restart / --no-restart, by default when a space scenario is in the list (their
    # MOBs, asteroids and spawned mobs stay in the server's memory across an in-place restore)
    restart = bool(args.live) and (args.restart if args.restart is not None else
                                   any(n.startswith('sp_') for n in args.names))
    if args.live:
        print('baseline: the server before each run: '
              + ('restarted' if restart else 'restored in place' if restore else 'left as it is')
              + (', the database state applied' if restore else ''), flush=True)
    if restore and not db_state_files(store):
        print(f'baseline: --live restores the database state from {store}\\inputs\\db before each run, and there is '
              'none (baseline.py inputs --save-db, or --no-db-restore)')
        return 2
    ini_dir = os.path.join(clientrun.Inst(args.instance, retail=True).base, 'Data', 'client', 'ini')
    # a set: one e2e session over all its scenarios per run (one client); else one scenario a client, each from the
    # restored state. Either way the database state is restored once per run, before its client starts
    units = ([(args.set, [n for n in args.names if n not in own])] + [(n, [n]) for n in own]) if args.set else \
        [(n, [n]) for n in args.names]
    stored = {u: 0 for u, _ in units}
    attempt = 0
    for unit, names in units:
        failed = 0
        while stored[unit] < args.runs and failed <= args.retries:
            attempt += 1
            db_state = None
            if restore or restart:
                db_state = db_apply(store, lambda m: print(m, flush=True), restart=True if restart else None,
                                    scripts=restore)
                if not db_state['ready']:
                    print('baseline: the restore failed or Net7.exe did not come back after it; stopping')
                    return 1
            t0 = time.time()
            stamp = time.strftime('%Y%m%d-%H%M%S')
            man_path = os.path.join(staging, f'{stamp}-e2e-run.json')
            out_path = os.path.join(staging, f'{stamp}-e2e.out')
            cmd = [sys.executable, os.path.join(HERE, 'e2e.py'), '--retail', '--instance', args.instance, '--keep',
                   '--out', staging, '--manifest', man_path]
            if args.live:
                cmd += ['--live', args.live] + [f'--antprox-arg={a}' for a in args.antprox_arg or []]
            if not args.no_audio:
                cmd += ['--audio']
            if args.camera_track:
                cmd += ['--camera-track']
            if args.db_snapshot is not None:
                cmd += ['--db-snapshot', str(args.db_snapshot)]
            cmd += ['run'] + names
            print(f'baseline: run {attempt}: {unit}' + (f' ({len(names)} scenarios, one session)' if unit == args.set else '')
                  + f' (log {out_path})', flush=True)
            with open(out_path, 'w', encoding='utf-8') as fo:
                rc = subprocess.run(cmd, stdout=fo, stderr=subprocess.STDOUT, cwd=ROOT).returncode
            secs = time.time() - t0
            ini = ini_settings(ini_dir)
            clientrun.clean(args.instance)
            db = {'restored_before': db_state and db_state['files']} if restore else {}
            srv = db_state['server'] if db_state else {'restore': 'none'}
            if args.db_snapshot is not None:
                snaps = sorted(d for d in os.listdir(staging) if d.endswith('-db-snapshot')
                               and os.path.getmtime(os.path.join(staging, d)) >= t0 - 1)
                import e2e
                sql = os.path.join(staging, snaps[-1], e2e.db_snapshot_file(args.db_snapshot)) if snaps else None
                db.update(avatar=args.db_snapshot,
                          sha256=sha256_file(sql) if sql and os.path.exists(sql) else None)
            if not os.path.exists(man_path):
                print(f'baseline: run {attempt}: e2e exit {rc} and no run manifest; see {out_path}')
                failed += 1
                continue
            rows = read_json(man_path)['scenarios']
            if args.set and unit == args.set:
                outs = sorted({r['out'] or '' for r in rows})
                bad = [r for r in rows if r['verdict'] != 'PASS'
                       or not os.path.exists(os.path.join(r['out'] or '', f'result-{r["name"]}.json'))]
                if bad or len(outs) != 1 or [r['name'] for r in rows] != names:
                    why = '; '.join(f'{r["name"]} {r["verdict"]} ({(r.get("failure") or "")[:80]})' for r in bad[:3])
                    print(f'baseline: run {attempt}: {unit} not stored: {len(bad)} of {len(rows)} not PASS'
                          + (f', {len(outs)} sessions (a fresh one after a failure)' if len(outs) != 1 else '')
                          + (f': {why}' if why else '') + f'; left in {", ".join(outs)}')
                    failed += 1
                    continue
                res = [(r['name'], read_json(os.path.join(outs[0], f'result-{r["name"]}.json'))) for r in rows]
                store_run(store, client, label, unit, outs[0], None, t0, common, ini, db or None,
                          lambda m: print(m, flush=True), set_scens=res, srv=srv, secs=secs)
                print(f'baseline: run {attempt}: {unit}: one session, {secs:.0f} s', flush=True)
                stored[unit] += 1
                continue
            for r in rows:
                res_path = os.path.join(r['out'] or '', f'result-{r["name"]}.json')
                if r['verdict'] != 'PASS' or not os.path.exists(res_path):
                    print(f'baseline: run {attempt}: {r["name"]} {r["verdict"]} ({(r.get("failure") or "")[:100]}); '
                          f'left in {r["out"]}')
                    failed += 1
                    continue
                store_run(store, client, label, r['name'], r['out'], read_json(res_path), t0, common, ini,
                          db or None, lambda m: print(m, flush=True), srv=srv)
                stored[r['name']] += 1
    for unit, _ in units:
        envs = os.path.join(store, 'runs', client)
        for env in sorted(os.listdir(envs)) if os.path.isdir(envs) else []:
            d = os.path.join(envs, env, unit)
            if os.path.isdir(d):
                nz = write_noise(d)
                print(f'baseline: {client}/{env}/{unit}: {len(nz["runs"])} runs; ' + noise_summary(nz), flush=True)
    short = [u for u, _ in units if stored[u] < args.runs]
    if short:
        print(f'baseline: fewer than {args.runs} PASS runs stored for {", ".join(short)}')
        return 1
    return 0


# ---------------------------------------------------------------- capture under the deterministic method (gate G1)

LIVE_PREFIXES = ('sb_', 'sp_', 'ui_', '_sb_')   # the live sets: each its own recorded conversation (test-server.md 12)
FORMATION_PREFIXES = ('form_', 'gate_')         # the formation scenarios: each a conversation recorded from EnB-Server


def det_server_of(name):
    """The test server scenario one e2e scenario runs against: DET_SERVERS's, a live scenario's live/NAME (its
    recorded conversation on the live account), else the recorded playback."""
    if name in DET_SERVERS:
        return DET_SERVERS[name]
    if name.startswith(LIVE_PREFIXES):
        return 'live/' + name
    if name.startswith(FORMATION_PREFIXES):
        return ('formations_plain/' if name == 'form_plain' else 'formations/') + name
    return DET_SERVER


def server_files(server):
    """{'scenario_sha256', and for live/NAME 'conversation': {file, sha256}} of a test server scenario."""
    sys.path.insert(0, os.path.join(ROOT, 'tools', 'testserver'))
    import run as tsrun
    out = {'scenario_sha256': sha256_file(tsrun.scenario_path(server))}
    if '/' in server:
        conv = tsrun.conversation_file(server.split('/', 1)[1])
        out['conversation'] = {'file': os.path.basename(conv), 'sha256': sha256_file(conv)}
    return out


def det_server(names):
    """The test server scenario the e2e scenarios NAMES run against (one session, one server)."""
    servers = sorted({det_server_of(n) for n in names})
    if len(servers) != 1:
        raise SystemExit(f'baseline: {", ".join(names)}: more than one test server scenario ({", ".join(servers)}): '
                         'they cannot run in one session')
    return servers[0]


def det_units(args):
    """[(unit, [scenario])] of a capture: a set (one session a run) and / or scenarios each alone."""
    import e2e
    units = []
    if args.set:
        # none named: e2e's default set as the recorded playback serves it (the ts_* ones have server scripts of
        # their own, and each is a unit of its own)
        names = args.names or [n for n in e2e.scenario_names(False) if n not in DET_SERVERS]
        own = [n for n in names if n in SESSION_OWN]
        units.append((args.set, [n for n in names if n not in own]))
        units += [(n, [n]) for n in own]
    else:
        units += [(n, [n]) for n in args.names]
    units += [(n, [n]) for n in args.alone or []]
    seen = [u for u, _ in units]
    if len(set(seen)) != len(seen):
        raise SystemExit(f'baseline: a unit named twice: {", ".join(seen)}')
    return units


def harness_changes():
    """The uncommitted files under tools/ (untracked ones too): a run could not be repeated from the commit."""
    r = subprocess.run(['git', '-C', ROOT, 'status', '--porcelain', '--', 'tools'], capture_output=True, text=True)
    return [line[3:] for line in r.stdout.splitlines()]


def event_log_probes(session):
    """What the run's proxy log holds of the client's file opens and probes (client contract C-EVT-2)."""
    hooked, lines, failed = False, 0, 0
    path = os.path.join(session, 'd3d8shot.log')
    if os.path.isfile(path):
        with open(path, encoding='latin-1') as f:
            for line in f:
                if "hooked the program's CreateFileA import" in line:
                    hooked = True
                elif 'CreateFileA("' in line:
                    lines += 1
                    failed += line.rstrip().endswith('= failed')
    return {'file_probes': hooked and failed > 0, 'createfile_lines': lines, 'failed': failed,
            'files': ['d3d8shot.log', 'd3d8shot_stamps.log']}


def drawlog_formats(session):
    """The formats of the session's draw logs."""
    out = set()
    for f in os.listdir(session):
        if f.startswith('shot_') and f.endswith('.json'):
            out.add(read_json(os.path.join(session, f)).get('format', 'd3d8shot-drawlog 1'))
    return sorted(out)


def session_note(session, start):
    """The first e2e.log note that starts with START, without its time; None without one."""
    path = os.path.join(session, 'e2e.log')
    if os.path.isfile(path):
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                i = line.find(start)
                if i >= 0:
                    return line[i:].strip()
    return None


def capture_client(exe=None):
    """What a --det capture runs -> (the store's client name, the exe, its SHA-256, what the manifest's client says
    beside those). Without EXE retail. With it, a build clientrun.window_tag names ('<kind>-<sha8>', ours-mode);
    SystemExit for a path that is no file, an exe it cannot name, and retail itself."""
    import clientrun
    if exe is None:
        sha = sha256_file(clientrun.RETAIL)
        return 'retail-' + sha[:8], clientrun.RETAIL, sha, {}
    path = os.path.abspath(exe)
    if not exe or not os.path.isfile(path):
        raise SystemExit(f'baseline: --exe {exe!r}: no such file')
    kind = clientrun.window_tag(path)
    if not kind or kind.startswith('retail'):
        raise SystemExit(f'baseline: --exe {path}: ' + ('that is the retail client: capture it without --exe' if kind
                         else 'not a build the harness can name (clientrun.window_tag)'))
    sha = sha256_file(path)
    revision = os.path.join(os.path.dirname(path), 'REVISION.txt')
    text = None
    if os.path.isfile(revision):
        with open(revision, encoding='utf-8-sig', errors='replace') as f:
            text = f.read().strip() or None
    mapfile = os.path.splitext(path)[0] + '.map'
    dlls = clientrun.exe_dll_record(path)
    return f'{kind}-{client_id_hash(sha, dlls)[:8]}', path, sha, {
        'file': os.path.basename(path), 'revision': text,
        'map_sha256': sha256_file(mapfile) if os.path.isfile(mapfile) else None, 'dlls': dlls}


def client_id_hash(exe_sha, dlls):
    """What a stored build's client id is named by ('<kind>-<first 8 hex>'): the exe's SHA-256 alone when no DLL sits
    beside it (every id before DLLs were recorded stays the same), else the SHA-256 of 'exe <sha>' and one
    '<name, lower case> <sha>' line per DLL in name order, so a rebuilt enb_vfs.dll beside an unchanged exe is
    another client."""
    if not dlls:
        return exe_sha
    text = f'exe {exe_sha}\n' + ''.join(f'{d["file"].lower()} {d["sha256"]}\n'
                                        for d in sorted(dlls, key=lambda d: d['file'].lower()))
    return hashlib.sha256(text.encode()).hexdigest()


_EXE_DLLS_RE = re.compile(r' exe DLLs \([^)]*\): (.+)$')


def run_exe_dlls(dirs):
    """The DLLs an e2e run laid over its instance from beside the exe, from e2e.log's note ([{'file', 'sha256'}],
    name order; [] for none)."""
    out = {}
    for d in dirs:
        p = os.path.join(d, 'e2e.log')
        if not os.path.isfile(p):
            continue
        with open(p, encoding='utf-8', errors='replace') as f:
            for ln in itertools.islice(f, 60):
                m = _EXE_DLLS_RE.search(ln.rstrip('\n'))
                if m:
                    for item in m.group(1).split(', '):
                        name, _, sha = item.strip().rpartition(' ')
                        if name and sha:
                            out[name.lower()] = {'file': name, 'sha256': sha}
    return [out[k] for k in sorted(out)]


def dlls_key(dlls):
    """A DLL list compared as client_id_hash names it: the set of (name lower case, sha256 lower case)."""
    return sorted((d['file'].lower(), d['sha256'].lower()) for d in dlls or [])


def run_dlls_of(dirs, man):
    """The DLLs a run laid from beside its exe: a stored run's manifest client.dlls, an e2e run's e2e.log note."""
    if man is not None:
        return sorted((man.get('client') or {}).get('dlls') or [], key=lambda d: d['file'].lower())
    return run_exe_dlls(dirs)


def dlls_text(dlls):
    return ', '.join(f'{d["file"]} {d["sha256"][:12]}' for d in dlls) if dlls else 'none'


def oracle_only(holders, client):
    """Without --client a run is compared with the retail baselines only, none when there is none: a stored build
    (capture --exe) is a reference of its own, compared with when named."""
    if client:
        return holders
    return [h for h in holders if h[0].startswith('retail-')]


def verify_client(named, man):
    """The stored client a verify compares with: NAMED (--client), else a stored retail run's own. A stored build of
    ours names none, so oracle_only gives it retail: never its own sibling runs unasked."""
    own = ((man or {}).get('client') or {}).get('name') or ''
    return named or (own if own.startswith('retail-') else None)


def replaced_mark(folder):
    """(the client named, or None; why the runs of a stored scenario folder are no reference any more), or None. REPLACED_FILE is written by hand in the
    store PR that replaces them: {"by": the client whose folder holds the reference now, "why": the cause}. The runs stay
    for compare-runs; verify refuses them. A mark that cannot be read refuses too."""
    path = os.path.join(folder, REPLACED_FILE)
    if not os.path.lexists(path):
        return None
    try:
        mark = read_json(path)
        by, why = mark['by'], mark['why']
        if not (isinstance(by, str) and by.strip() and isinstance(why, str) and why.strip()):
            raise ValueError('"by" and "why" must be text')
    except (OSError, ValueError, KeyError, TypeError) as e:
        return None, f'{REPLACED_FILE} cannot be read ({e!r})'
    return by, f'replaced by {by} ({why})'


def replaced_by(folder):
    """The text of replaced_mark, or None."""
    mark = replaced_mark(folder)
    return mark and mark[1]


def no_baseline(client):
    """Why a scenario has nothing to be compared with."""
    return 'no stored baseline' if client else 'no stored retail baseline; give --client'


def build_of(client, dirs):
    """The Build (deviations.py) of the run in DIRS, stored under CLIENT (None: an e2e run). A stored retail run
    declares nothing; any other run, stored or not, is read from its own folder (contract.json, else deviations.json
    by its e2e.log), so a stored build of ours declares against retail and client-exact what it declares when run."""
    if (client or '').startswith('retail-'):
        return deviations.stored_build(client)
    return deviations.run_build(dirs)


def declared_profiles(run_dir):
    """The profiles a run's contract.json declares; none without one that can be read."""
    try:
        return (read_contract(run_dir) or {}).get('profiles') or ()
    except ContractError:
        return ()


NATIVE_STATE_RANGE = '1-1000000'        # ENB_STATE_LOG of a native capture: without it only the shots' frames get a line
# what run_health reads, or that the clock ran; a sound run leaves none of them empty
NATIVE_EVIDENCE = ('d3d8shot.log', 'detnet.log', 'detclock_frames.txt', 'testserver.log')
DEVICE_LOSS_LOGGED = ' device loss: logged'     # d3d8shot.log of a native client that logs each lost device


def native_unmeasured(session):
    """The run_health counts a native client's logs cannot give: null in the manifest, never 0. `device_lost`, unless
    d3d8shot.log says that this build logs its losses (a loss it did log is counted either way, and refused)."""
    try:
        with open(os.path.join(session, 'd3d8shot.log'), encoding='utf-8', errors='replace') as f:
            if any(line.rstrip().endswith(DEVICE_LOSS_LOGGED) for line in f):
                return ()
    except OSError:
        pass
    return ('device_lost',)


def native_clock(session):
    """detclock.json of a native client that ran on the virtual clock, or None (none, unreadable, or not native's)."""
    try:
        got = read_json(os.path.join(session, 'detclock.json'))
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and got.get('binding') == 'native' else None


def native_evidence(session):
    """Why a native run's health cannot be told, or None: run_health counts a missing file as 0."""
    barrier = (native_clock(session) or {}).get('barrier')
    if not isinstance(barrier, dict) or not all(type(barrier.get(k)) is int for k in ('timeouts', 'worker_timeouts')):
        return 'no detclock.json of a native client with its barrier counts'
    paths = {f: os.path.join(session, f) for f in NATIVE_EVIDENCE}
    missing = [f for f, p in paths.items() if not (os.path.isfile(p) and os.path.getsize(p))]
    return f'no {", ".join(missing)} (or empty): its health is not known' if missing else None


def state_log_gaps(session):
    """Why the session's state log is not whole, or None: a bad line, one without C-STA-1's shape, or no line for a
    frame from 1 to the last scenario's frame_end."""
    import statelog
    try:
        lines, problems = statelog.by_frame(os.path.join(session, STATE_LOG))
    except (OSError, UnicodeDecodeError) as e:
        return f'{STATE_LOG} cannot be read ({e})'
    if problems:
        return f'{STATE_LOG}: {problems[0]}'
    for f, line in lines.items():
        shape = statelog.check_object(line)
        if shape:
            return f'{STATE_LOG}: frame {f}: {shape[0]}'
    log = os.path.join(session, 'e2e.log')
    ends = [end for _name, _start, end in statelog.scenario_ranges(log)] if os.path.isfile(log) else []
    if not ends:
        return 'e2e.log gives no scenario its frames: the state log cannot be checked'
    gaps = [f for f in range(1, max(ends) + 1) if f not in lines]
    return (f'{STATE_LOG} lacks {len(gaps)} of the frames 1-{max(ends)}, the first {gaps[0]} (ENB_STATE_LOG)'
            if gaps else None)


def native_mix(store, client, unit, native):
    """Why runs of the binding and layers NATIVE (the manifest's 'native'; None: the shim) may not join CLIENT's stored
    runs of UNIT, or None. The store's folder does not name the binding, and its runs must all hold the same layers."""
    for c, _env, s, folder in scenario_dirs(store):
        if c != client or s != unit:
            continue
        for run in stored_runs(folder):
            had = read_json(os.path.join(folder, run, 'manifest.json')).get('native')
            if had != native:
                def text(x):
                    return f'native with {", ".join(x["declared"])}' if x else 'shim'
                return f'the store holds {client}/{unit} as {text(had)} ({run}), these runs are {text(native)}'
    return None


def native_layers(session, undeclared=()):
    """What a native run's contract.json declares -> ({'declared', 'undeclared', 'state_range'}, None), or (None, why the
    run may not be stored): none, unreadable or of the shim, layers left out other than those UNDECLARED names, a
    declared state or audio log that is not there, or a state log without every frame."""
    try:
        contract = read_contract(session)
    except ContractError as e:
        return None, str(e)
    if not contract:
        return None, 'no contract.json: a native run declares its layers (C-DCL-1)'
    if contract['binding'] != 'native':
        return None, f'contract.json says binding {contract["binding"]!r}, not native'
    declared = set(contract['profiles'])
    left_out = STORED_LAYERS - declared
    if left_out != set(undeclared):
        return None, (f'the run leaves out {", ".join(sorted(left_out)) or "no layer"}, --undeclared names '
                      f'{", ".join(sorted(undeclared)) or "none"}')
    for layer, name in (('state', STATE_LOG), ('audio', 'audio.jsonl')):
        path = os.path.join(session, name)
        if layer in declared and not (os.path.isfile(path) and os.path.getsize(path)):
            return None, f'{layer} declared, but no {name}'
    if 'draw' in declared:
        why = semlog_gaps(session)
        if why:
            return None, why
    if 'state' in declared:
        why = state_log_gaps(session)
        if why:
            return None, why
    return {'declared': sorted(declared), 'undeclared': sorted(left_out),
            'state_range': NATIVE_STATE_RANGE if 'state' in declared else None}, None


def det_run_check(job):
    """(session folder, None) of a run that may be stored, or (None, why not)."""
    import detrun
    if job['rc'] != 0:
        return None, f'e2e exit {job["rc"]}'
    if not os.path.exists(job['manifest']):
        return None, 'no run manifest'
    man = read_json(job['manifest'])
    if man.get('front'):
        return None, 'an e2e --front run (antprox in front of the test server) is an experiment: never stored'
    if man.get('audio_observer'):
        return None, ('an e2e --audio-observer run (the passive audio proxy beside a native client) is an experiment: '
                      'never stored')
    if man.get('draw_proxy'):
        return None, 'an e2e --draw-proxy run (the log-only d3d8 proxy beside a native client) is never stored'
    rows = man['scenarios']
    bad = [r for r in rows if r['verdict'] != 'PASS'
           or not os.path.exists(os.path.join(r['out'] or '', f'result-{r["name"]}.json'))]
    if bad:
        return None, '; '.join(f'{r["name"]} {r["verdict"]} ({(r.get("failure") or "")[:80]})' for r in bad[:3])
    outs = sorted({r['out'] for r in rows})
    if len(outs) != 1 or [r['name'] for r in rows] != job['names']:
        return None, f'{len(outs)} sessions, not one with {len(job["names"])} scenarios'
    if job.get('binding') == 'native':
        why = native_evidence(outs[0])
        if why:
            return None, why
    health = detrun.run_health(job['out'])
    leaked = {k: v for k, v in health.items() if k != 'sessions' and v}
    if leaked:
        return None, 'real time leaked: ' + ', '.join(f'{k} {v}' for k, v in leaked.items())
    job['health'] = health
    formats = drawlog_formats(outs[0])
    if formats not in ([], [DET_DRAWLOG]):
        return None, f'draw logs {", ".join(formats)}, not {DET_DRAWLOG}'
    if job.get('binding') == 'native':
        layers, why = native_layers(outs[0], job.get('undeclared') or ())
        if why:
            return None, why
        job['native'] = layers
        job['health'] = dict(health, **dict.fromkeys(native_unmeasured(outs[0])))
    job['drawlogs'] = bool(formats)
    return outs[0], None


def exact_pairs(runs):
    """[(label a, label b, {scenario: (same, text)})] of every pair of runs [(label, _load_run_exact)]."""
    import e2e
    mask = e2e.load_shot_mask()
    out = []
    for (la, a), (lb, b) in itertools.combinations(runs, 2):
        res = {}
        for name in list(a['scenarios']) + [n for n in b['scenarios'] if n not in a['scenarios']]:
            if name not in a['scenarios'] or name not in b['scenarios']:
                res[name] = (False, 'missing in one run')
                continue
            same, diffs, summary = exact_compare_scenario(dict(a['scenarios'][name], build=a['build']),
                                                          dict(b['scenarios'][name], build=b['build']),
                                                          mask=mask, audio_cut=a['audio_cut'])
            # on a DIFF the notes too (masked bytes, the skin rule): never dropped because something else differs
            res[name] = (same, summary if same else '; '.join(diffs) + (f' ({summary})' if summary else ''))
        out.append((la, lb, res))
    return out


def listed_in(text):
    """The calculated-list notes (LISTED) of a compare's text."""
    return [x for x in text.split(', ') if x.startswith(LISTED)]


def stored_line(unit, runs, pairs):
    """capture's line of a stored unit; PAIRS as exact_pairs gives them, none of which differs."""
    by_list = sum(bool(listed_in(t)) for _a, _b, res in pairs for _s, t in res.values())
    return f'{unit}: {runs} runs, every pair exact' + (f', {by_list} {LISTED}' if by_list else '')


def print_diffs(unit, pairs):
    """Prints each pair that differs, and each that is SAME only by the calculated list. -> how many differ."""
    n = 0
    for a, b, res in pairs:
        for name, (same, text) in res.items():
            if not same:
                print(f'baseline: DIFF {unit} {a} vs {b}: {name}: {text}', flush=True)
                n += 1
            else:
                for note in listed_in(text):
                    print(f'baseline: {unit} {a} vs {b}: {name}: {note}', flush=True)
    return n


def write_exact(folder):
    """exact.json of a --det folder: every stored run against every other (no pair with one run). -> exact_pairs."""
    pairs = exact_pairs([(r, _load_run_exact(os.path.join(folder, r, 'manifest.json'))) for r in stored_runs(folder)])
    write_json(os.path.join(folder, EXACT_FILE), {
        'schema': SCHEMA, 'rule': 'every pair of stored runs compared with zero tolerance (baseline.py compare-runs; '
                                  'pktmask.py masks the bytes retail never wrote, drawmask.py the draw-log values the '
                                  'device never reads; each pair\'s line counts what they masked; groundb30.py lets one '
                                  f'texture hash pass by a calculated list, and the pair\'s line says "{LISTED}")',
        'runs': stored_runs(folder),
        'pairs': [{'a': a, 'b': b, 'scenarios': {n: {'same': s, 'what': t} for n, (s, t) in res.items()}}
                  for a, b, res in pairs]})
    return pairs


def is_det_folder(folder):
    return any(read_json(os.path.join(folder, r, 'manifest.json')).get('method') == 'det' for r in stored_runs(folder))


def det_runs(store):
    """Whether the store holds a run taken under --det."""
    return any(is_det_folder(d) for _c, _e, _s, d in scenario_dirs(store))


DIAG_LOG = '.diag.log'          # beside a captured native run's folder: the client's ENB_DIAG_LOG, not stored
_RENDERER = re.compile(r'\s*\d+ SDL_GPU: ([^,]+), (.*), ([^,]*), depth ')


def renderer_of(path):
    """The renderer a native client names in its diagnostic log ('SDL_GPU: <driver>, <card>, <driver version>, depth
    ...', once for each device it makes) -> {'driver', 'card', 'version'}; 'unknown' without the line, or when two
    lines name different ones. Kept in the manifest for information: nothing compares it."""
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            found = {m.groups() for m in map(_RENDERER.match, f) if m}
    except OSError:
        found = set()
    if len(found) != 1:
        return 'unknown'
    return dict(zip(('driver', 'card', 'version'), found.pop()))


def capture_env(base_env, native, out=None, undeclared=()):
    """The environment of one captured run: detrun's, and for a native client the state log of every frame, its semantic
    draw logs with every key (unless UNDECLARED names draw) and, with OUT (the run's folder), its diagnostic log beside
    that folder (renderer_of)."""
    import detrun
    env = detrun.build_run_env(base_env)
    if native:
        env['ENB_STATE_LOG'] = NATIVE_STATE_RANGE
        if 'draw' not in undeclared:
            env['ENB_SEMDRAW'] = '2'
        if out:
            env['ENB_DIAG_LOG'] = os.path.abspath(out) + DIAG_LOG
    return env


def capture(args):
    """capture under the deterministic method: see the module's docstring."""
    import clientrun
    import detrun
    import e2e
    store = store_root(args)
    args.runs = args.runs or 2
    if not os.path.isdir(os.path.join(store, '.git')):
        print(f'baseline: {store} is not a checkout of the store (git clone it there first)')
        return 2
    native = args.binding == 'native'
    builds = buildinfo.all_builds()
    # what the runs use: a native client loads no proxy
    loaded = {k: b for k, b in builds.items() if k == 'testserver'} if native else builds
    stale = buildinfo.stale(loaded)
    if stale or 'testserver' not in loaded:
        stale = stale or ['testserver: no build known']
        print('baseline: not capturing over a stale or missing build:\n  ' + '\n  '.join(stale))
        return 2
    changes = harness_changes()
    if changes and not args.allow_dirty:
        print(f'baseline: the harness has uncommitted changes ({", ".join(changes[:6])}): commit them, or --allow-dirty')
        return 2
    contract = buildinfo.contract()
    if not contract['document_matches_tag']:
        print(f'baseline: note: docs/client-contract.md is not the one tagged {contract["tag"]}')
    units = det_units(args)
    scenarios = {u: [e2e.load(n) for n in names] for u, names in units}     # an error before any client starts
    servers = {u: det_server(names) for u, names in units}
    client, exe, exe_sha, exe_info = capture_client(args.exe)
    ours = args.exe is not None
    if native and client.startswith('client-exact-'):
        print('baseline: --binding native refused for client-exact (a shim-only binary)')
        return 2
    if ours and not native:     # a build detcensus.py cannot read would run on real time in places: refused before
        try:
            detrun.get_barrier_env(*detrun.resolve_target('ours', exe))
        except RuntimeError as e:
            print(f'baseline: {e}')
            return 2
    left_out = set(args.undeclared)
    planned = native and {'declared': sorted(STORED_LAYERS - left_out), 'undeclared': sorted(left_out),
                          'state_range': None if 'state' in left_out else NATIVE_STATE_RANGE} or None
    mixed = [why for why in (native_mix(store, client, u, planned) for u, _names in units) if why]
    if mixed:
        print('baseline: not capturing: ' + '; '.join(mixed))
        return 2
    gpu = machine.gpu_info()
    label = machine.get('label')
    recs = clientrun.recordings_folder()
    common = {
        'method': 'det',
        'exe_sha256': exe_sha,
        'client_exe': exe_info,
        'data': data_id(clientrun.CLIENT_DATA_ROOT, clientrun.EA_DATA_ROOT),
        'registry': registry_settings(),
        'machine': {'label': label, 'gpu': gpu and gpu['name'], 'driver': gpu and gpu['driver'],
                    'os': machine.os_version()},
        'contract': contract,
        'builds': {k: {f: v for f, v in b.items() if f != 'stale'} for k, b in loaded.items()},
        'proxy': {f'{k}_sha256': b['sha256'] for k, b in loaded.items()},
        'enb': git_state(),
        'testbench': git_state(ROOT),
    }
    recordings = {'folder': recs, 'sha256': recs and folder_set_hash(recs),
                  'store_copy': bool(recs) and os.path.normcase(os.path.abspath(recs)) ==
                  os.path.normcase(os.path.join(store, INPUTS, 'captures'))}
    staging = detrun._unique_out_dir(os.path.join(store, '.staging'))
    os.makedirs(staging)
    lock_path = detrun.default_clientlock()
    print(f'baseline: {len(units)} unit(s) x {args.runs} runs of {client} under --det, at most {args.parallel} at '
          f'once; staging {staging}', flush=True)

    def make_job(unit, names, i, attempt):
        tag = f'{unit}-{i}' + (f'-retry{attempt}' if attempt else '')
        out = os.path.join(staging, tag)
        os.makedirs(out)
        instance = detrun.run_instance(args.instance, tag, args.parallel)
        manifest = out + '.manifest.json'
        cmd = detrun.build_e2e_cmd(names, 'ours' if ours else 'retail', out, instance, testserver=servers[unit],
                                   exe_path=exe if ours else None, extra_args=['--keep', '--manifest', manifest],
                                   binding=args.binding)
        cmd = detrun.wrap_with_lock(cmd, f'baseline-{tag}', lock_path, wait_min=args.wait, slot=args.parallel > 1)
        return {'names': names, 'label': tag, 'out': out, 'manifest': manifest, 'instance': instance, 'cmd': cmd,
                'binding': args.binding, 'undeclared': args.undeclared}

    def run_job(tag, job, env, log_path):
        t0 = time.time()
        print(f'baseline: {tag}: starting', flush=True)
        rc, secs = detrun._run_one(job['cmd'], env, log_path, prefix=f'  [{tag}] ')
        started = detrun.TAKEN.get(log_path, t0)
        ini = ini_settings(os.path.join(clientrun.Inst(job['instance'], retail=not ours).base,
                                        'Data', 'client', 'ini'))
        clientrun.clean(job['instance'])
        job.update(rc=rc, secs=t0 + secs - started, ini=ini, t0=started)
        print(f'baseline: {tag}: exit {rc} in {secs:.0f} s', flush=True)
        return rc, secs

    import hostload
    load = hostload.Sample(2.0, os.path.join(staging, 'hostload.csv')).start()
    spans, t_all = [], time.time()
    good = {}                                   # (unit, i) -> job
    todo = [(u, names, i, 0) for u, names in units for i in range(1, args.runs + 1)]
    rejected, reruns = [], {}                   # reruns: unit -> what was wrong with each run that was run again
    while todo:
        jobs = [make_job(*t) for t in todo]
        detrun.run_all([(j['label'], j, capture_env(os.environ, native, j['out'], args.undeclared), j['out'] + '.out') for j in jobs],
                       args.parallel, run_job)
        again = []
        for (unit, names, i, attempt), job in zip(todo, jobs):
            spans.append((job['t0'], job['t0'] + job['secs']))
            print(detrun.health_line(job['label'], detrun.run_health(job['out'])), flush=True)
            session, why = det_run_check(job)
            if session:
                job['session'] = session
                good[unit, i] = job
            else:
                rejected.append(f'{job["label"]}: {why} (in {job["out"]})')
                print(f'baseline: {job["label"]}: not usable: {why}', flush=True)
                if attempt < args.retries:
                    again.append((unit, names, i, attempt + 1))
                    reruns.setdefault(unit, []).append(f'{job["label"]}: {why}')
        todo = again
    load.stop()
    print(f'baseline: {load.summary_line()}', flush=True)
    print(f'baseline: {len(spans)} runs, at most {args.parallel} at once, in {time.time() - t_all:.0f} s wall time, '
          f'{detrun.busy_seconds(spans):.0f} s of it with a client running; the runs\' own times add up to '
          f'{sum(e - b for b, e in spans):.0f} s', flush=True)

    stored, not_stored = [], []
    for unit, names in units:
        mine = [good[unit, i] for i in range(1, args.runs + 1) if (unit, i) in good]
        if len(mine) != args.runs:
            not_stored.append(f'{unit}: {len(mine)} of {args.runs} usable runs')
            continue
        if print_diffs(unit, exact_pairs([(j['label'], _load_run_exact(j['out'])) for j in mine])):
            not_stored.append(f'{unit}: {client} against itself differs (runs kept in {staging})')
            continue
        is_set = bool(args.set) and unit == args.set
        frames = sorted({f for sc in scenarios[unit] for f in sc.get('frames') or []})
        run_common = dict(common, server={'mode': 'testserver', 'scenario': servers[unit],
                                          **server_files(servers[unit]), 'recordings': recordings})
        dests = []
        for j in mine:
            session = j['session']
            results = [(n, read_json(os.path.join(session, f'result-{n}.json'))) for n in names]
            extra = {'det': {'switches': session_note(session, 'D3D8SHOT_CLOCK='), 'frames': frames or None,
                             'drawlog_format': DET_DRAWLOG if j['drawlogs'] or not native else None, 'health': j['health'], 'parallel': args.parallel},
                     'reruns': reruns.get(unit, []),
                     'event_log': event_log_probes(session)}
            if native:          # the proxies' own notes: a native client has none
                extra['native'] = j['native']
                if 'draw' in j['native']['declared']:
                    extra['det']['drawlog_format'] = SEM_DRAWLOG
                extra['renderer'] = renderer_of(j['out'] + DIAG_LOG)
                del extra['det']['switches'], extra['event_log']
            dests.append(store_run(store, client, label, unit, session, None if is_set else results[0][1], j['t0'],
                                   run_common, j['ini'], None, lambda m: print(m, flush=True),
                                   set_scens=results if is_set else None, secs=j['secs'], extra=extra))
        folder = os.path.dirname(dests[0])
        pairs = write_exact(folder)
        if print_diffs(unit, pairs):
            for d in dests:
                shutil.rmtree(d)
            if stored_runs(folder):
                write_exact(folder)
            else:
                shutil.rmtree(folder)
            not_stored.append(f'{unit}: the stored copies differ (removed again; runs kept in {staging})')
            continue
        stored.append(stored_line(unit, len(dests), pairs))
    for line in rejected:
        print('baseline: rejected run ' + line)
    for line in stored:
        print('baseline: stored ' + line)
    for line in not_stored:
        print('baseline: NOT STORED ' + line)
    return 1 if not_stored else 0


# ---------------------------------------------------------------- draw logs (d3d8shot D3D8SHOT_DRAWLOG; test-plan C3)
#
# A shot's draw log, shot_NAME_<frame>.json beside its .png (d3d8shot.c, above Log_Draw: the schema). Compared
# structurally: each draw flattened to {field: value} (call prim prims verts stride fvf; tex0.* / tex1.*: the
# texture's creation parameters and content hash; rs.NAME; ts0.NAME / ts1.NAME), the draws of two logs aligned on
# (call, prim, fvf, stride) with difflib (a draw more or fewer does not shift every later one), then field by field.
# The matrices (each draw's view, projection and world, and the frame's SetTransform sequence) compare with a
# tolerance: per draw, the stored run's own spread for it times DRAW_MATRIX_SLACK plus DRAW_MATRIX_FLOOR.
# The texture-stage matrices (texm: the stages that transform their texture coordinates) are compared by the exact
# comparison only (drawlog_exact_diff).
#
# Floats (client contract C-DRW-3, O-DRW-3: compared as bits). A "d3d8shot-drawlog 2" log writes every float twice,
# its "%.7g" decimal and its binary32 bits (d3d8shot.c above Log_Draw: views_bits, projections_bits, world_bits,
# m_bits, rs_bits); format 1 (the stored runs before it) has the decimals only. Two logs that both have bits compare
# the bits: the exact comparison bit for bit, the tolerant ones with their values decoded from the bits and a float
# render state equal only when its bits are. Else the decimals, as before (their text is the same in both formats).

DRAWLOG_FORMATS = {'d3d8shot-drawlog 1': False, 'd3d8shot-drawlog 2': True}   # format: it has the floats' bits
FLOAT_STATES = ('FOGSTART', 'FOGEND')    # the render states that are floats (d3d8shot.c Log_Draw)
_HEX32 = re.compile(r'[0-9a-f]{8}\Z')

DRAW_FIELDS = ('call', 'prim', 'prims', 'verts', 'stride', 'fvf')
TEX_FIELDS = ('type', 'w', 'h', 'format', 'levels', 'usage', 'pool', 'hash')
DRAW_MATRICES = ('view', 'proj', 'world')
DRAW_MATRIX_FLOOR = 1e-4        # the tolerant compares: "%.7g" of values up to the thousands differs no less than this
DRAW_MATRIX_SLACK = 1.5


# e2e's line for a frame-scheduled shot (framesched.py): not the 'shot X taken' that e2e.run_shots reads
_SCHEDULED_SHOT = re.compile(r'\S+   shot (\S+?)(?: at frame (\d+)|: queued for frame (\d+), files .*)$')
_SHOT_FILE = re.compile(r'(shot_.+_\d+)\.(bmp|png|json)$')


def indexed_shots(dirs):
    """{scenario: [(shot name, path)]}: e2e.run_shots, plus the shots of a frame-scheduled session, whose e2e.log
    line is 'shot X at frame N': the first shot_X_NNNNN file from frame N on."""
    import e2e
    out = e2e.run_shots(dirs)
    for d in dirs:
        log = os.path.join(d, 'e2e.log')
        if not os.path.exists(log):
            continue
        # e2e.run_shots reads 'shot X at frame N' itself since det/gate: keep its files, add only what it missed
        cur, names = None, sorted(os.listdir(d))
        used = {os.path.basename(p) for v in out.values() for _, p in v if os.path.dirname(p) == d}
        have_names = {(sc, n) for sc, v in out.items() for n, p in v if os.path.dirname(p) == d}
        with open(log, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                m = re.match(r'\S+ scenario (\S+)', line)
                if m:
                    cur = m.group(1)
                    out.setdefault(cur, [])
                    continue
                m = _SCHEDULED_SHOT.match(line.rstrip('\n'))
                if not (m and cur) or (cur, m.group(1)) in have_names:
                    continue
                pat = re.compile(re.escape(f'shot_{m.group(1)}_') + r'(\d+)\.(?:bmp|png)$')
                have = sorted((int(x.group(1)), f) for f in names for x in [pat.match(f)]
                              if x and int(x.group(1)) >= int(m.group(2) or m.group(3)) and f not in used)
                if have:
                    used.add(have[0][1])
                    out[cur].append((m.group(1), os.path.join(d, have[0][1])))
    return out


def fixed_frames(folder):
    """({'frame_NNNNN': image}, {'frame_NNNNN': draw log}) of the shot_frame_NNNNN files D3D8SHOT_FRAMES wrote."""
    shots, logs = {}, {}
    for f in sorted(os.listdir(folder)):        # .bmp before .png: the converted file wins
        m = re.match(r'shot_(frame_\d+)\.(bmp|png|json)$', f)
        if m:
            (logs if m.group(2) == 'json' else shots)[m.group(1)] = os.path.join(folder, f)
    return shots, logs


def unread_files(folder, shots, drawlogs, audio):
    """What FOLDER holds that its scenarios do not compare: [text]. SHOTS / DRAWLOGS: the paths they read; AUDIO:
    {scenario: its audio summary or None} of the scenarios run in the folder. A comparison over such a run would
    say SAME about something it never looked at."""
    import audiolog
    out = []
    on_disk = [m for f in sorted(os.listdir(folder)) for m in [_SHOT_FILE.match(f)] if m]
    for kind, exts, paths in (('shot', ('bmp', 'png'), shots), ('draw log', ('json',), drawlogs)):
        have = sorted({m.group(1) for m in on_disk if m.group(2) in exts})
        read = {os.path.splitext(os.path.basename(p))[0] for p in paths}
        left = [s for s in have if s not in read]
        if left and len(left) == len(have):
            out.append(f'NOTHING COMPARED: {len(have)} {kind}(s) on disk, none read ({left[0]} ...)')
        elif left:
            out.append(f'NOT COMPARED: {len(left)} of {len(have)} {kind}(s) on disk ({left[0]} ...)')
    if 'draw' in declared_profiles(folder):     # else its shots' logs are not compared, and the verdict says so
        have = {f.split('.')[0] for f in os.listdir(folder) if re.fullmatch(r'sem_.+_\d+\.json(\.gz)?', f)}
        left = sorted(have - {'sem_' + os.path.splitext(os.path.basename(p))[0][len('shot_'):] for p in shots})
        if left:
            out.append(f'NOT COMPARED: {len(left)} of {len(have)} semantic draw log(s) on disk ({left[0]} ...)')
    log = raw_audio_log(folder)                 # audio.jsonl, or a stored run's audio.jsonl.gz
    uncut = [name for name, a in (audio or {}).items() if a is None]
    # the log is read only when what was cut may have missed it: a scenario with no slice, or no item in any
    if audio and log and (uncut or not any(audio_exact_items(a) for a in audio.values())):
        import zlib
        n = None
        if is_lfs_pointer(log):
            out.append(f'NOTHING COMPARED: {os.path.basename(log)} is a Git LFS pointer (run git lfs pull)')
        else:
            try:
                n = sum(e.get('ev') in AUDIO_SEQ for e in audiolog.load(log))
            except (OSError, EOFError, zlib.error) as e:
                out.append(f'NOTHING COMPARED: {os.path.basename(log)} unreadable ({e})')
        if n:
            if uncut:
                out.append(f'NOTHING COMPARED: {n} audio event(s) on disk, none cut for {", ".join(uncut)} '
                           f'(no scenario bounds in the result)')
            elif not any(audio_exact_items(a) for a in audio.values()):
                out.append(f'NOTHING COMPARED: {n} audio event(s) on disk, 0 inside the scenario bounds')
    return out


def drawlog_path(shot_path):
    """The draw log beside a shot (shot_NAME_<frame>.png -> .json), or None."""
    if not shot_path:
        return None
    p = os.path.splitext(shot_path)[0] + '.json'
    return p if os.path.isfile(p) else None


def semlog_path(shot_path):
    """The native client's semantic draw log of a shot (shot_NAME_<frame>.png -> sem_NAME_<frame>.json; .json.gz in a
    stored run), or None."""
    folder, leaf = os.path.split(os.path.splitext(shot_path)[0])
    p = os.path.join(folder, 'sem_' + leaf[len('shot_'):] + '.json')
    return next((x for x in (p, p + '.gz') if os.path.isfile(x)), None) if leaf.startswith('shot_') else None


def semlogs_of(shots):
    """{shot key: its semantic draw log} of {shot key: image}, for those that have one."""
    return {k: p for k, p in ((k, semlog_path(s)) for k, s in shots.items()) if p}


def semlog_exact_diff(a, b, scenario=None, notes=None):
    """What differs between two semantic draw logs (paths), exactly (O-DRW-1), or None. Only SAME passes: one that cannot be
    read, holds no draw or lacks a field on both sides is a difference here. With NOTES, the ground texture of
    groundb30.py passes by its calculated list, and NOTES gets the line that says so."""
    import groundb30
    import semdraw
    for p in (a, b):
        plain = p.removesuffix('.gz')
        if os.path.isfile(plain) and os.path.isfile(plain + '.gz'):
            return f'NOT COMPARABLE ({plain}: there with and without .gz)'
    try:
        one = semdraw.load(a)
        two = one if b == a else semdraw.load(b)
        diff = semlog_diff_of(one, two)
        if diff and notes is not None:
            note, why = groundb30.settle(scenario, one, two, (a, b))
            if note:
                notes.append(note)
                return None
            diff += f' ({why})' if why else ''
        return diff
    except semdraw.Bad as e:
        return f'NOT COMPARABLE ({e})'


def semlog_diff_of(a, b):
    """semlog_exact_diff of two loaded logs; raises semdraw.Bad."""
    import semdraw
    res = semdraw.compare_logs(a, b, True)
    verdict = res.verdict()
    if verdict == 'SAME':
        return None
    if verdict == 'DIFF':
        field = sorted(res.diffs)[0]
        return f'{len(res.diffs)} field(s) differ, {field}: {res.first[field]}'
    return f'NOT COMPARABLE: {verdict} ({", ".join(f"{k} ({n})" for k, n in sorted(res.not_compared.items()) if n) or "no draw"})'


def semlog_gaps(session):
    """Why the session's semantic draw logs may not be stored, or None: every scenario has a shot (fixed frames count for
    a session of one scenario: they are nobody's in a set), and every shot on disk its own log, which is the same as
    itself (it can be read, holds draws and every field a comparison needs) and has the all-state keys and the
    record of what happened beside the draws (ENB_SEMDRAW=2). For a capture whose client declares draws: a gap is
    refused, never stored."""
    import semdraw
    indexed, frames, files = indexed_shots([session]), fixed_frames(session)[0], sorted(os.listdir(session))
    ran = [m.group(1) for m in (re.fullmatch(r'result-(.+)\.json', f) for f in files) if m]
    bare = [n for n in ran if not indexed.get(n)]
    if bare and not (frames and len(ran) == 1):
        return f'draw declared, but no shot in {", ".join(bare)}: nothing of its drawing was logged'
    for name in (f for f in files if re.fullmatch(r'shot_.+_\d+\.(bmp|png)', f)):
        log = semlog_path(os.path.join(session, name))
        if log is None:
            return f'draw declared, but no draw log of {name}'
        try:
            log = semdraw.load(log)
            why = semlog_diff_of(log, log)
        except semdraw.Bad as e:
            why = f'NOT COMPARABLE ({e})'
        if why:
            return f'draw declared, but the draw log of {name}: {why}'
        if not semdraw.has_all_state(log) or any(k not in log for k in semdraw.RECORD):
            return f'draw declared, but the draw log of {name} lacks the all-state keys or the record (ENB_SEMDRAW=2)'
        if f'shot_{log["shot"]}_{log["frame"]:05d}' != os.path.splitext(name)[0]:
            return f'draw declared, but the draw log of {name} is of shot {log["shot"]}, frame {log["frame"]}'
    return None


def float_of_bits(h):
    """The binary32 float of its bits as 8 hex digits (a draw log's *_bits)."""
    return struct.unpack('>f', bytes.fromhex(h))[0]


def load_drawlog(path):
    """A draw log -> {'draws': [(flat fields, {view, proj, world[, texm: {stage: (flags, coordinate index,
    matrix)}][, bits]})], 'sets': [(kind, matrix)], 'count': n, 'texm_logged': whether the writer records texm,
    'has_bits': whether it records the floats' bits}. A matrix is its decimals; with has_bits each draw's 'bits'
    holds {view, proj, world: 16 hex strings or None, texm: {stage: 16}, 'rs.FOGSTART', 'rs.FOGEND': hex} and
    'set_bits' is beside 'sets'. An unknown format, or a format 2 log that lacks a float's bits, is an error: a
    compare would otherwise fall back to the decimals in silence."""
    d = read_json(path)
    fmt = d.get('format', 'd3d8shot-drawlog 1')
    if fmt not in DRAWLOG_FORMATS:
        raise SystemExit(f'{path}: unknown draw log format {fmt!r} (read: {", ".join(DRAWLOG_FORMATS)})')
    has_bits = DRAWLOG_FORMATS[fmt]

    def bad(what):
        raise SystemExit(f'{path}: {fmt}: {what}')

    def check_bits(v, what):
        if not (isinstance(v, list) and len(v) == 16 and all(isinstance(h, str) and _HEX32.match(h) for h in v)):
            bad(f'{what}: not 16 floats\' bits')
        return tuple(v)

    texs, views, projs = d.get('textures', []), d.get('views', []), d.get('projections', [])
    rsn, tsn = d.get('render_states', []), d.get('stage_states', [])
    view_bits = proj_bits = []
    if has_bits:
        view_bits = [check_bits(v, f'views_bits[{i}]') for i, v in enumerate(d.get('views_bits', []))]
        proj_bits = [check_bits(v, f'projections_bits[{i}]') for i, v in enumerate(d.get('projections_bits', []))]
        if len(view_bits) != len(views) or len(proj_bits) != len(projs):
            bad(f'{len(views)} views with {len(view_bits)} views_bits, {len(projs)} projections with '
                f'{len(proj_bits)} projections_bits')

    def at(lst, i):
        return lst[i] if isinstance(i, int) and 0 <= i < len(lst) else None
    draws = []
    for n, dr in enumerate(d.get('draws', [])):
        flat = {f: dr.get(f) for f in DRAW_FIELDS}
        for s, i in enumerate((dr.get('tex') or [-1, -1])[:2]):
            t = at(texs, i) or {}
            for k in TEX_FIELDS:
                flat[f'tex{s}.{k}'] = t.get(k)
        for name, v in zip(rsn, dr.get('rs', [])):
            flat[f'rs.{name}'] = v
        for s, vals in enumerate(dr.get('ts', [])):
            for name, v in zip(tsn, vals):
                flat[f'ts{s}.{name}'] = v
        mats = {'view': at(views, dr.get('view')), 'proj': at(projs, dr.get('proj')), 'world': dr.get('world')}
        if dr.get('texm'):
            mats['texm'] = {t['s']: (t.get('ttf'), t.get('tci'), t.get('m')) for t in dr['texm']}
        if dr.get('skin'):
            mats['skin'] = True     # made from DX8SkinFVFCategoryContainer::Render (#37); not a compared field
        if has_bits:
            bits = {'view': at(view_bits, dr.get('view')), 'proj': at(proj_bits, dr.get('proj')),
                    'world': check_bits(dr.get('world_bits'), f'draw {n} world_bits'),
                    'texm': {t['s']: check_bits(t.get('m_bits'), f'draw {n} texm stage {t["s"]} m_bits')
                             for t in dr.get('texm') or []}}
            for name in FLOAT_STATES:
                if name in rsn:
                    h = (dr.get('rs_bits') or {}).get(name)
                    if not (isinstance(h, str) and _HEX32.match(h)):
                        bad(f'draw {n} rs_bits {name}: not a float\'s bits')
                    bits[f'rs.{name}'] = h
            mats['bits'] = bits
        draws.append((flat, mats))
    sets = [('view', at(views, s['view'])) if 'view' in s else ('proj', at(projs, s.get('proj')))
            for s in d.get('sets', [])]
    log = {'draws': draws, 'sets': sets, 'count': len(draws), 'texm_logged': bool(d.get('texture_matrices')),
           'has_bits': has_bits}
    if has_bits:
        log['set_bits'] = [at(view_bits, s['view']) if 'view' in s else at(proj_bits, s.get('proj'))
                           for s in d.get('sets', [])]
    return log


def _exact_view(log):
    """A log with bits as the tolerant compares read it when the other side has them too: the matrices are the bits'
    values (NaN and infinity None, as the decimals write them), a float render state is its bits. Kept in log."""
    if '_exact' in log:
        return log['_exact']

    def values(bits):
        if bits is None:
            return None
        v = [float_of_bits(h) for h in bits]
        return [x if math.isfinite(x) else None for x in v]
    draws = []
    for flat, m in log['draws']:
        b = m['bits']
        flat = dict(flat, **{k: v for k, v in b.items() if k.startswith('rs.')})
        out = dict(m, view=values(b['view']), proj=values(b['proj']), world=values(b['world']))
        if 'texm' in m:
            out['texm'] = {s: (t[0], t[1], values(b['texm'][s])) for s, t in m['texm'].items()}
        draws.append((flat, out))
    sets = [(k, values(b)) for (k, _), b in zip(log['sets'], log['set_bits'])]
    log['_exact'] = dict({k: v for k, v in log.items() if not k.startswith('_')}, draws=draws, sets=sets)
    return log['_exact']


def _shot_exact_diff_py(wa, ha, na, ra, wb, hb, nb, rb, ignore=()):
    """Pure-Python pixel-by-pixel comparison -> (differ_count, box_or_None)."""
    differ = 0
    min_x, min_y, max_x, max_y = wa, ha, -1, -1
    for y in range(ha):
        la, lb = ra[y], rb[y]
        if la == lb and na == nb:
            continue
        row_masks = [(max(0, x0), min(wa, x1)) for x0, y0, x1, y1 in ignore if y0 <= y < y1]
        for x in range(wa):
            if any(x0 <= x < x1 for x0, x1 in row_masks):
                continue
            oa, ob = x * na, x * nb
            if la[oa:oa + 3] != lb[ob:ob + 3]:
                differ += 1
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    box = (min_x, min_y, max_x + 1, max_y + 1) if differ else None
    return differ, box


def _masked_diff_py(wa, ha, na, ra, nb, rb, rect):
    """Pure-Python count of the differing pixels inside RECT (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = max(0, rect[0]), max(0, rect[1]), min(wa, rect[2]), min(ha, rect[3])
    return sum(ra[y][x * na:x * na + 3] != rb[y][x * nb:x * nb + 3] for y in range(y0, y1)
               if na != nb or ra[y] != rb[y] for x in range(x0, x1))


def shot_exact_diff(path_a, path_b, ignore=(), masked=None):
    """Two back-buffer shots -> {'differ': differing unmasked pixels, 'box': (x0, y0, x1, y1) or None};
    {'size': ...} when sizes differ. Pixels inside any rectangle (x0, y0, x1, y1) of ignore are masked out: never in
    'differ', but each rectangle that hides a difference is appended to MASKED (a list, when given) as
    (rectangle, differing pixels in it), so the caller can say it."""
    import e2e
    wa, ha, na, ra = e2e.read_shot(path_a)
    wb, hb, nb, rb = e2e.read_shot(path_b)
    if (wa, ha) != (wb, hb):
        return {'size': f'{wa}x{ha} vs {wb}x{hb}', 'differ': max(wa * ha, wb * hb), 'box': None}
    if _np is not None:
        a = _np.frombuffer(b''.join(ra), dtype=_np.uint8).reshape(ha, wa, na)[:, :, :3]
        b = _np.frombuffer(b''.join(rb), dtype=_np.uint8).reshape(hb, wb, nb)[:, :, :3]
        diff = _np.any(a != b, axis=2)
        if masked is not None:
            hidden = [(r, int(_np.count_nonzero(diff[max(0, r[1]):min(ha, r[3]), max(0, r[0]):min(wa, r[2])])))
                      for r in ignore]
            masked.extend(x for x in hidden if x[1])
        for x0, y0, x1, y1 in ignore:
            diff[max(0, y0):min(ha, y1), max(0, x0):min(wa, x1)] = False
        differ = int(_np.count_nonzero(diff))
        if differ:
            ys, xs = _np.nonzero(diff)
            box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        else:
            box = None
        return {'differ': differ, 'box': box}
    if masked is not None:
        masked.extend(x for x in ((r, _masked_diff_py(wa, ha, na, ra, nb, rb, r)) for r in ignore) if x[1])
    differ, box = _shot_exact_diff_py(wa, ha, na, ra, wb, hb, nb, rb, ignore)
    return {'differ': differ, 'box': box}


def _fmt_draw_val(field, val):
    if field == 'fvf' and isinstance(val, int):
        return f'{val:#x}'
    return repr(val)


def _matrix_diff(va, vb, ba, bb):
    """Two matrices (their decimals, and their bits or None) -> None when equal, else the difference's text, to
    follow the matrix's name. With both sides' bits only the bits are compared (-0 and 0 differ, a NaN equals
    itself); else the decimals."""
    both = ba is not None and bb is not None
    ka, kb = (ba, bb) if both else (va, vb)
    if ka == kb:
        return None
    if ka is None or kb is None or len(ka) != len(kb):
        return f': {va} vs {vb}'
    i = next(x for x, (p, q) in enumerate(zip(ka, kb)) if p != q)
    if both:
        return f'[{i}]: {va[i]} ({ba[i]}) vs {vb[i]} ({bb[i]})'
    return f'[{i}]: {va[i]} vs {vb[i]}'


def _texm_diff(ta, tb, both_logged, ba=None, bb=None, report=None):
    """First difference between two draws' texture-stage matrices ({stage: (flags, index, matrix)}, and their bits
    {stage: bits} when the logs have them), or None. REPORT (drawmask.new_report): what drawmask's rule masked."""
    for s in sorted(set(ta) | set(tb)):
        if s not in ta or s not in tb:
            why = 'the other stage has it off' if both_logged else 'the other log was written without texture matrices'
            return f'texm stage {s}: only in {"A" if s in ta else "B"} ({why})'
        for name, va, vb in zip(('ttf', 'tci'), ta[s], tb[s]):
            if va != vb:
                return f'texm stage {s} {name}: {va} vs {vb}'
        # the columns the device never reads under these flags (drawmask.py, reviewed like pktmask's rows)
        unread = drawmask.texm_unread(ta[s][0])
        both = (ba or {}).get(s) is not None and (bb or {}).get(s) is not None
        drawmask.count(report, unread, (ba or {}).get(s) if both else ta[s][2], (bb or {}).get(s) if both else tb[s][2])
        d = _matrix_diff(drawmask.mark(ta[s][2], unread), drawmask.mark(tb[s][2], unread),
                         drawmask.mark((ba or {}).get(s), unread), drawmask.mark((bb or {}).get(s), unread))
        if d:
            return f'texm stage {s} m{d}' if d.startswith('[') else f'texm stage {s}{d}'
    return None


# The skin renderer's draws (Open-EnB/EnB-TestBench#37; docs/determinism-census.md, "The station's skin draws"):
# DX8SkinFVFCategoryContainer::Render draws its visible texture categories from one dynamic vertex buffer of
# pre-deformed vertices, so each draw is a DrawIndexedPrimitive of FVF 0x252 (XYZ, normal, diffuse, two UV sets),
# stride 44, with the identity world. Which category a mesh's polygon renderer joins depends on
# VertexMaterialClass::Get_CRC, and retail's Compute_CRC (0x92ED00) hashes the texture mappers' pointer values
# (vertmaterial.cpp: CRC_Memory(&Mapper[i], 4)): heap addresses, which differ run to run with nothing outside the
# client differing. So the same draws come in another order inside that block. The exact compare accepts such a
# block when it holds the same draws, each one equal in every field and bit; the pixels are compared exactly
# as before (a reorder that changed the picture fails there). Reviewed rule, as pktmask's masks are.
SKIN_FVF, SKIN_STRIDE, SKIN_PRIM = 0x252, 44, 4        # D3DPT_TRIANGLELIST
# FVF 0x252 / stride 44 / identity world is WW3D2's shared dynamic vertex buffer format: the sorting renderer, camera-
# space particles and 2D UI draws use it too (review of PR #44). So a draw counts only when the proxy tagged it as
# made from inside DX8SkinFVFCategoryContainer::Render ("skin":1, d3d8shot.c D3D8SHOT_DRAWTAG_SKIN: a return
# address into that function on the stack), in both logs, and when it is also an opaque (no alpha blending),
# Z-tested, Z-writing triangle list drawn with a 3D scene camera (a view with a rotation: not missing, not the
# identity, not the 2D layer's pure translation); a run never spans a change of view or projection. A log written
# without the tag (every run before 2026-12-17) gets no reorder at all.
SKIN_STATES = (('rs.ALPHABLENDENABLE', 0), ('rs.ZWRITEENABLE', 1), ('rs.ZENABLE', 1))
_IDENTITY = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
_ROTATION = (0, 1, 2, 4, 5, 6, 8, 9, 10)       # a row-major D3D matrix's 3x3 part


def _matrix_values(m, bits, name):
    """A draw's matrix NAME as 16 floats (from the bits when the log has them), or None when absent or unreadable."""
    bb = (bits or {}).get(name)
    if bb is not None:
        try:
            return tuple(struct.unpack('>f', bytes.fromhex(h))[0] for h in bb)
        except (TypeError, ValueError):
            return None
    v = m.get(name)
    if v is None or len(v) != 16 or any(x is None for x in v):
        return None
    try:
        return tuple(float(x) for x in v)
    except (TypeError, ValueError):
        return None


def _skin_draw(draw):
    """Whether a draw can be the skin renderer's (DX8SkinFVFCategoryContainer::Render): see SKIN_FVF above."""
    f, m = draw
    if not m.get('skin'):
        return False
    if (f.get('call') != 'DIP' or f.get('prim') != SKIN_PRIM or f.get('fvf') != SKIN_FVF
            or f.get('stride') != SKIN_STRIDE):
        return False
    if any(f.get(k) != v for k, v in SKIN_STATES):
        return False
    bits = m.get('bits')
    world = _matrix_values(m, bits, 'world')
    view = _matrix_values(m, bits, 'view')
    if world != _IDENTITY or view is None or view == _IDENTITY:
        return False
    return any(view[k] != _IDENTITY[k] for k in _ROTATION)     # a 2D layer's view: the rotation part identity


def _camera(draw):
    """The view and projection a draw was made with (bits when the log has them), to split skin runs at a change."""
    f, m = draw
    bits = m.get('bits') or {}
    return tuple(tuple(bits[k]) if bits.get(k) is not None else tuple(m.get(k) or ()) for k in ('view', 'proj'))


SKIN_NOTE = 'skin draw order (#37)'


def skin_note(per_shot):
    """The compare line's note for the skin rule: 'skin draw order (#37): SHOT: N skin draws in another order; ...',
    or '' when no shot needed it. Always on the line, SAME or DIFF, so a use of the rule is never silent."""
    return f'{SKIN_NOTE}: ' + '; '.join(per_shot) if per_shot else ''


def _draw_key(draw):
    return json.dumps(draw, sort_keys=True, default=str)


def skin_block_reorder(a, b):
    """B with each run of skin draws (_skin_draw, at the same places in both logs) put in A's order when the run
    holds the same draws as A's, and how many draws moved. A run that differs otherwise is left as it is."""
    da, db = a['draws'], b['draws']
    if len(da) != len(db):
        return b, 0
    out, moved, i = list(db), 0, 0
    while i < len(da):
        if not (_skin_draw(da[i]) and _skin_draw(db[i])):
            i += 1
            continue
        j, cam = i, (_camera(da[i]), _camera(db[i]))
        while (j < len(da) and _skin_draw(da[j]) and _skin_draw(db[j])
               and (_camera(da[j]), _camera(db[j])) == cam):
            j += 1
        ka, kb = [_draw_key(x) for x in da[i:j]], [_draw_key(x) for x in db[i:j]]
        if ka != kb and sorted(ka) == sorted(kb):
            out[i:j] = da[i:j]
            moved += sum(x != y for x, y in zip(ka, kb))
        i = j
    return (dict(b, draws=out), moved) if moved else (b, 0)


def drawlog_exact_diff(a, b, notes=None, report=None):
    """First difference between two loaded draw logs (load_drawlog), or None when equal.
    No tolerance, no multiset fallback: draw order, flat fields, textures, matrices (the texture stages' too) and
    sets must match. Floats compare as bits when both logs have them (_matrix_diff). The one exception is the skin
    renderer's block (skin_block_reorder, #37): its draws may come in another order; NOTES gets 'N skin draws in
    another order' when that was used. REPORT (drawmask.new_report): counts what drawmask's rule masked (its 'logs'
    once for this pair when any record was masked)."""
    b, moved = skin_block_reorder(a, b)
    if moved and notes is not None:
        notes.append(f'{moved} skin draws in another order')
    mine = drawmask.new_report()
    try:
        return _drawlog_exact_diff(a, b, mine)
    finally:
        if report is not None:
            mine['logs'] = 1 if mine['records'] else 0
            drawmask.add(report, mine)


def _drawlog_exact_diff(a, b, report):
    tex_keys = [f'tex{s}.{f}' for s in (0, 1) for f in TEX_FIELDS]
    head_set = set(DRAW_FIELDS) | set(tex_keys)
    for i, ((fa, ma), (fb, mb)) in enumerate(zip(a['draws'], b['draws'])):
        rest = sorted(k for k in (set(fa) | set(fb)) if k not in head_set)
        xa, xb = ma.get('bits', {}), mb.get('bits', {})
        for k in list(DRAW_FIELDS) + tex_keys + rest:
            va, vb = fa.get(k), fb.get(k)
            if k in xa and k in xb:         # a float render state with both sides' bits
                if xa[k] != xb[k]:
                    return f'draw {i} {k}: {va} ({xa[k]}) vs {vb} ({xb[k]})'
            elif va != vb:
                return f'draw {i} {k}: {_fmt_draw_val(k, va)} vs {_fmt_draw_val(k, vb)}'
        for k in DRAW_MATRICES:
            d = _matrix_diff(ma[k], mb[k], xa.get(k), xb.get(k))
            if d:
                return f'draw {i} {k}{d}'
        d = _texm_diff(ma.get('texm', {}), mb.get('texm', {}),
                       a.get('texm_logged', False) and b.get('texm_logged', False), xa.get('texm'), xb.get('texm'),
                       report)
        if d:
            return f'draw {i} {d}'
    na, nb = len(a['draws']), len(b['draws'])
    if na != nb:
        return f'{na} draws vs {nb} (first extra at draw {min(na, nb)})'
    sa, sb = a.get('set_bits'), b.get('set_bits')
    for k, ((ka, ma), (kb, mb)) in enumerate(zip(a['sets'], b['sets'])):
        if ka != kb:
            return f'sets[{k}]: {ka} vs {kb}'
        d = _matrix_diff(ma, mb, sa[k] if sa else None, sb[k] if sb else None)
        if d:
            return f'sets[{k}] {ka}{d}'
    if len(a['sets']) != len(b['sets']):
        return f'sets count {len(a["sets"])} vs {len(b["sets"])}'
    return None


def _mdelta(a, b):
    """The largest element difference of two matrices (None: absent or NaN; equal when both are)."""
    if a is None or b is None:
        return 0.0 if a is b else float('inf')
    worst = 0.0
    for x, y in zip(a, b):
        if x is None or y is None:
            if x is not y:
                return float('inf')
            continue
        worst = max(worst, abs(x - y))
    return worst if len(a) == len(b) else float('inf')


def compare_drawlogs(a, b, tol=None):
    """Two loaded draw logs -> {'counts': [na, nb], 'unmatched': draws without a partner, 'first_unmatched': index
    in a, 'fields': {field: first draw of a where it differs}, 'first': [draw, [fields]] or None, 'matrix':
    {view, proj, world, sets: the largest difference}, 'deltas': [[i, j, {kind: difference}]] of the paired draws
    whose matrices differ above DRAW_MATRIX_FLOOR, 'bad': {kind: [count, first draw of a, worst]} of the matrices
    over tol(j, kind) (default DRAW_MATRIX_FLOOR), 'sets': whether the SetTransform kinds are the same}.
    When both logs have bits they are read from the bits (_exact_view)."""
    if a.get('has_bits') and b.get('has_bits'):
        a, b = _exact_view(a), _exact_view(b)
    tol = tol or (lambda j, k: DRAW_MATRIX_FLOOR)

    def sig(dr):
        f = dr[0]
        return (f['call'], f['prim'], f['fvf'], f['stride'])
    sm = difflib.SequenceMatcher(None, [sig(x) for x in a['draws']], [sig(x) for x in b['draws']], autojunk=False)
    pairs, unmatched, first_unmatched = [], 0, None
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal' or (op == 'replace' and i2 - i1 == j2 - j1):
            pairs.extend(zip(range(i1, i2), range(j1, j2)))
        else:
            unmatched += max(i2 - i1, j2 - j1)
            if first_unmatched is None:
                first_unmatched = i1
    fields, first, deltas, bad, field_draws = {}, None, [], {}, []
    mat = {k: 0.0 for k in DRAW_MATRICES}
    for i, j in pairs:
        fa, fb = a['draws'][i][0], b['draws'][j][0]
        diff = sorted(k for k in set(fa) | set(fb) if fa.get(k) != fb.get(k))
        for k in diff:
            fields.setdefault(k, i)
            field_draws.append((i, k))
        if diff and first is None:
            first = [i, diff]
        dd = {}
        for k in DRAW_MATRICES:
            d = _mdelta(a['draws'][i][1][k], b['draws'][j][1][k])
            mat[k] = max(mat[k], d)
            if d > DRAW_MATRIX_FLOOR:
                dd[k] = d
            if d > tol(j, k):
                n, f0, w = bad.get(k, [0, i, 0.0])
                bad[k] = [n + 1, f0, max(w, d)]
        if dd:
            deltas.append([i, j, dd])
    kinds_same = [k for k, _ in a['sets']] == [k for k, _ in b['sets']]
    mat['sets'] = max((_mdelta(x[1], y[1]) for x, y in zip(a['sets'], b['sets'])), default=0.0) if kinds_same \
        else float('inf')
    if mat['sets'] > tol(None, 'sets'):
        bad['sets'] = [1, 0, mat['sets']]
    return {'counts': [a['count'], b['count']], 'unmatched': unmatched, 'first_unmatched': first_unmatched,
            'fields': fields, 'field_draws': field_draws, 'pairs': pairs, 'first': first, 'matrix': mat,
            'deltas': deltas, 'bad': bad, 'sets': kinds_same}


# The multiset compare (2026-11-25): a scene that moves (a playback's asteroids switching LOD, ships changing the draw
# order) reads as DIFF in the ordered compare above although every state, texture and object is there. Here a frame
# is a multiset of draw states (every flat field but the LOD's prims and verts). A state of the run that no stored
# run has passes when its nearest stored state differs only in fields that differ so between the stored runs
# themselves (the same rule the other way for a stored state the run lacks); each state's draws are paired with the
# stored run's nearest first by world translation, and each pair's world matrices must be within that stored draw's
# own spread over the other stored runs (times DRAW_MATRIX_SLACK, plus DRAW_MATRIX_FLOOR: a still draw stays still);
# the draw counts per state, the textures as a set and the frame's views and projections within the stored runs'
# largest difference among themselves (the counts and matrices times DRAW_MATRIX_SLACK). Each measure is taken
# against the stored run the run is closest to in it.
MULTISET_LOD = ('prims', 'verts')
_STATE_HEAD = ('call', 'prim', 'fvf', 'stride', 'tex0.w', 'tex0.h', 'tex0.format', 'tex1.w', 'tex1.h', 'tex1.format')


def _state(flat):
    return tuple(sorted((k, v) for k, v in flat.items() if k not in MULTISET_LOD))


def _texture(flat, s):
    v = tuple(flat.get(f'tex{s}.{k}') for k in TEX_FIELDS)
    return None if all(x is None for x in v) else v


def _ms_prep(log):
    """A loaded draw log -> {'groups': {state: [(draw index, world)]}, 'tex': set, 'cams': {kind: [matrix]}}."""
    from collections import defaultdict
    if '_ms' in log:
        return log['_ms']
    groups = defaultdict(list)
    for i, (f, m) in enumerate(log['draws']):
        groups[_state(f)].append((i, m['world'], (f.get('prims'), f.get('verts'))))
    tex = {t for f, _ in log['draws'] for t in (_texture(f, 0), _texture(f, 1)) if t}
    cams = {}
    for kind in ('view', 'proj'):
        xs = [m for k, m in log['sets'] if k == kind and m is not None]
        cams[kind] = [(n, m, None) for n, m in enumerate(xs) if m not in xs[:n]]
    log['_ms'] = {'groups': dict(groups), 'tex': tex, 'cams': cams}
    return log['_ms']


def _pair_nearest(xa, xb):
    """Two lists of (key, matrix, lod) -> [(key a, key b, element difference)]: the draws of the same LOD (prims,
    verts: the same mesh) paired nearest first by translation, then the rest nearest first (an object that switched
    its LOD)."""
    def tr(m):
        return m[12:15] if m and len(m) >= 15 and None not in m[12:15] else (0.0, 0.0, 0.0)
    if len(xa) * len(xb) > 400 and _np is not None:      # numpy's order: the same (lod, distance, i, j) keys
        ta, tb = _np.array([tr(x[1]) for x in xa], float), _np.array([tr(x[1]) for x in xb], float)
        dist = ((ta[:, None, :] - tb[None, :, :]) ** 2).sum(axis=2)
        lod = _np.array([[x[2] != y[2] for y in xb] for x in xa])
        ii, jj = _np.meshgrid(_np.arange(len(xa)), _np.arange(len(xb)), indexing='ij')
        order = _np.lexsort((jj.ravel(), ii.ravel(), dist.ravel(), lod.ravel()))
        cand = zip(ii.ravel()[order].tolist(), jj.ravel()[order].tolist())
    else:
        cand = ((i, j) for _, _, i, j in sorted(
            (xa[i][2] != xb[j][2], sum((x - y) ** 2 for x, y in zip(tr(xa[i][1]), tr(xb[j][1]))), i, j)
            for i in range(len(xa)) for j in range(len(xb))))
    used_a, used_b, out = set(), set(), []
    want = min(len(xa), len(xb))
    for i, j in cand:
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        out.append((xa[i][0], xb[j][0], _mdelta(xa[i][1], xb[j][1])))
        if len(out) == want:
            break
    return out


def _state_fields(a, b):
    return [k for (k, x), (_, y) in zip(a, b) if x != y]


def _nearest_fields(state, pool):
    """The fields in which `state` differs from its nearest state of `pool` (same field names; the same draw call,
    primitive, FVF and textures' sizes first), or None when pool has no state with the same fields."""
    names = [k for k, _ in state]
    head = {k: v for k, v in state if k in _STATE_HEAD}
    best = None
    for near in (True, False):
        for s in pool:
            if [k for k, _ in s] != names or (near and any(dict(s).get(k) != v for k, v in head.items())):
                continue
            d = _state_fields(state, s)
            if best is None or len(d) < len(best):
                best = d
        if best is not None:
            return best
    return best


def _pair_stats(px, py):
    """What the multiset compare needs of two prepared logs, kept in px for py (a leave-one-out asks again):
    'missing' {state of px not in py: _nearest_fields}, 'draws', 'textures', 'cams', 'pairs' [(draw of px, draw of py,
    world difference)]."""
    memo = px.setdefault('memo', {})
    if id(py) not in memo:
        gx, gy = px['groups'], py['groups']
        back = py.get('memo', {}).get(id(px))
        memo[id(py)] = {
            'missing': {st: _nearest_fields(st, gy) for st in gx if st not in gy},
            'draws': back['draws'] if back else _count_distance(px, py),
            'textures': len(px['tex'] ^ py['tex']),
            'cams': back['cams'] if back else _cams_distance(px, py),
            'pairs': [(i, j, d) for j, i, d in back['pairs']] if back else
            [(i, j, d) for st in set(gx) & set(gy) for i, j, d in _pair_nearest(gx[st], gy[st])]}
    return memo[id(py)]


def _odd_states(px, py, varying):
    """States of px missing from py whose nearest py state differs in a field outside `varying` -> [(state, fields)]."""
    return [(st, d) for st, d in _pair_stats(px, py)['missing'].items() if d is None or not set(d) <= varying]


def multiset_noise(stored):
    """Loaded stored logs -> what they differ by among themselves: 'varying' (fields in which a state of one differs
    from the nearest state of another), 'draws' (the largest multiset distance of the draw states), 'textures' (the
    largest number of textures in one and not the other), 'cams' (the largest view / projection difference), 'spread'
    ([{draw index: the largest world difference to its partner in another run}] per log)."""
    preps = [_ms_prep(lg) for lg in stored]
    nz = {'varying': set(), 'draws': 0, 'textures': 0, 'cams': 0.0, 'spread': [{} for _ in stored]}
    for x, y in itertools.permutations(range(len(stored)), 2):
        ps = _pair_stats(preps[x], preps[y])
        for d in ps['missing'].values():
            nz['varying'] |= set(d or [])
        if x > y:
            continue
        nz['draws'] = max(nz['draws'], ps['draws'])
        nz['textures'] = max(nz['textures'], ps['textures'])
        nz['cams'] = max(nz['cams'], ps['cams'])
        for i, j, d in ps['pairs']:
            nz['spread'][x][i] = max(nz['spread'][x].get(i, 0.0), d)
            nz['spread'][y][j] = max(nz['spread'][y].get(j, 0.0), d)
    return nz


def _count_distance(pa, pb):
    return sum(abs(len(pa['groups'].get(s, ())) - len(pb['groups'].get(s, ())))
               for s in set(pa['groups']) | set(pb['groups']))


def _cams_distance(pa, pb):
    return max((d for kind in ('view', 'proj') for _, _, d in
                _pair_nearest(pa['cams'][kind], pb['cams'][kind])), default=0.0)


def _state_desc(state):
    f = dict(state)
    t = f"tex {f['tex0.w']}x{f['tex0.h']} fmt {f['tex0.format']}" if f.get('tex0.w') is not None else 'no texture'
    fvf = f'{f["fvf"]:#x}' if isinstance(f.get('fvf'), int) else f.get('fvf')
    return f"{f.get('call')} prim {f.get('prim')}, fvf {fvf}, {t}"


def multiset_measures(mine, stored, nz):
    """The run's loaded draw log against each loaded stored one -> one dict per stored log: 'extra' / 'missing'
    (_odd_states both ways), 'draws', 'textures', 'cams', 'worlds' ([(draw of mine, draw of the stored log,
    difference, allowed)] of the pairs over their allowance)."""
    pm = _ms_prep(mine)
    out = []
    for k, lg in enumerate(stored):
        pk = _ms_prep(lg)
        ps = _pair_stats(pm, pk)
        worlds = []
        for i, j, d in ps['pairs']:
            allowed = DRAW_MATRIX_SLACK * nz['spread'][k].get(j, 0.0) + DRAW_MATRIX_FLOOR
            if d > allowed:
                worlds.append((i, j, d, allowed))
        out.append({'extra': _odd_states(pm, pk, nz['varying']), 'missing': _odd_states(pk, pm, nz['varying']),
                    'draws': ps['draws'], 'textures': ps['textures'], 'cams': ps['cams'], 'worlds': sorted(worlds)})
    return out


def _ms_score(mine, stored):
    """The run's log against the stored ones: each measure against the stored log nearest in it -> {'states': odd
    states both ways, 'textures', 'draws', 'cams', 'worlds': draws out of their stored spread, 'detail': ...}."""
    nz = multiset_noise(stored)
    ms = multiset_measures(mine, stored, nz)
    st = min(ms, key=lambda m: len(m['extra']) + len(m['missing']))
    wo = min(ms, key=lambda m: len(m['worlds']))
    return {'states': len(st['extra']) + len(st['missing']), 'textures': min(m['textures'] for m in ms),
            'draws': min(m['draws'] for m in ms), 'cams': min(m['cams'] for m in ms), 'worlds': len(wo['worlds']),
            'st': st, 'wo': wo}


MULTISET_MEASURES = ('states', 'textures', 'draws', 'cams', 'worlds')


def _ms_score(mine, stored):
    """The run's log against the stored ones, each measure against the stored log nearest in it -> {'states': odd
    states both ways, 'textures', 'draws', 'cams', 'worlds': draws out of their stored spread, 'still': those of
    them whose stored draw never moved between the stored runs, 'nz': multiset_noise, 'st' / 'wo': the details}."""
    nz = multiset_noise(stored)
    ms = multiset_measures(mine, stored, nz)
    st = min(ms, key=lambda m: len(m['extra']) + len(m['missing']))
    wo = min(ms, key=lambda m: len(m['worlds']))
    still = min(sum(1 for _, j, _, lim in m['worlds'] if lim <= DRAW_MATRIX_FLOOR) for m in ms)
    return {'states': len(st['extra']) + len(st['missing']), 'textures': min(m['textures'] for m in ms),
            'draws': min(m['draws'] for m in ms), 'cams': min(m['cams'] for m in ms), 'worlds': len(wo['worlds']),
            'still': still, 'nz': nz, 'st': st, 'wo': wo}


LEAVE_ONE_OUT = ('cams', 'worlds', 'still')


def multiset_verdict(mine, stored, reasons=None):
    """A run's loaded draw log against the loaded stored ones, as multisets -> (True | False, text). No draw state
    may be odd (_odd_states); the textures and the draw counts per state may differ from the nearest stored run as
    much as two stored runs differ (the counts times DRAW_MATRIX_SLACK); the views' difference and the number of
    draws out of their stored spread (and of those, draws that never moved in the stored runs) may be as large as a
    stored run's own against the other stored runs (leave one out: a playback's objects move by the shot's timing,
    so retail has draws out of the spread two runs measure too); with one stored run all must be zero. REASONS (a
    set) gets what failed: 'states:FIELD' for each field an odd state differs in from its nearest stored one
    ('states:new STATE' when none has its fields), 'textures', 'draws', 'cams', 'worlds'. When every log has bits
    they are read from the bits (_exact_view)."""
    if all(lg.get('has_bits') for lg in [mine] + stored):
        mine, stored = _exact_view(mine), [_exact_view(lg) for lg in stored]
    score = _ms_score(mine, stored)
    why = set()
    nz = score['nz']
    allowed = {k: 0 for k in LEAVE_ONE_OUT}
    if len(stored) > 1:
        for k in range(len(stored)):
            own = _ms_score(stored[k], stored[:k] + stored[k + 1:])
            for m in LEAVE_ONE_OUT:
                allowed[m] = max(allowed[m], own[m])
    parts = []
    if score['states']:
        st = score['st']
        s, d = (st['extra'] or st['missing'])[0]
        for s1, d1 in st['extra'] + st['missing']:
            why |= {f'states:{f}' for f in d1} if d1 else {f'states:new {_state_desc(s1)}'}
        parts.append(f'{len(st["extra"])} draw states not stored, {len(st["missing"])} stored ones missing (e.g. '
                     f'{"extra" if st["extra"] else "missing"} {_state_desc(s)}: '
                     f'{", ".join((d or ["no stored state with its fields"])[:4])})')
    if score['textures'] > nz['textures']:
        why.add('textures')
        parts.append(f'{score["textures"]} textures differ (stored runs by up to {nz["textures"]})')
    if score['draws'] > DRAW_MATRIX_SLACK * nz['draws']:
        why.add('draws')
        parts.append(f'draw counts per state {score["draws"]} apart (stored runs up to {nz["draws"]})')
    if score['cams'] > allowed['cams'] + DRAW_MATRIX_FLOOR:
        why.add('cams')
        parts.append(f'views / projections up to {score["cams"]:.4g} apart (a stored run against the others: '
                     f'{allowed["cams"]:.4g})')
    if score['worlds'] > allowed['worlds'] or score['still'] > allowed['still']:
        why.add('worlds')
        i, j, d, lim = max(score['wo']['worlds'], key=lambda w: w[2] - w[3])
        parts.append(f'world matrices of {score["worlds"]} draws out of the stored spread, {score["still"]} of them '
                     f'still in every stored run (a stored run against the others: {allowed["worlds"]}, '
                     f'{allowed["still"]}; worst {_draw_desc(mine, i)} {d:.4g}, allowed {lim:.4g})')
    if parts:
        if reasons is not None:
            reasons |= why
        return False, 'as a multiset: ' + '; '.join(parts)
    return True, (f'the same as a multiset (draw counts per state {score["draws"]} apart, stored runs up to '
                  f'{nz["draws"]}; {score["worlds"]} draws out of the stored spread, a stored run against the others '
                  f'{allowed["worlds"]})')


def _canon(log, bits):
    """A loaded log as text, for noise.json's 'identical': with the floats' bits when BITS (every log has them)."""
    draws = [(f, {k: v for k, v in m.items() if bits or k != 'bits'}) for f, m in log['draws']]
    return json.dumps([draws, log['sets'], log.get('set_bits') if bits else None], sort_keys=True)


def _rnd(v):
    return None if v == float('inf') else round(v, 7)


def drawlog_noise(paths, runs):
    """{run: draw log path} of one shot -> noise.json's 'drawlog' entry: whether the stored runs' logs are the same,
    and when not what varies (draw count range, fields, draws without a partner, the matrices' spread overall and
    per draw: 'matrix_draws' {run: {draw index in that run: {kind: the largest difference to another run}}})."""
    for p in paths.values():
        if is_lfs_pointer(p):
            raise SystemExit(f'{p}: a Git LFS pointer: run git lfs pull')
    logs = {r: load_drawlog(p) for r, p in sorted(paths.items())}
    counts = [lg['count'] for lg in logs.values()]
    varying, unmatched = set(), 0
    spread = {k: 0.0 for k in DRAW_MATRICES + ('sets',)}
    per_draw = {r: {} for r in logs}
    sets_same = True
    for a, b in itertools.combinations(sorted(logs), 2):
        c = compare_drawlogs(logs[a], logs[b])
        varying |= set(c['fields'])
        unmatched = max(unmatched, c['unmatched'])
        sets_same &= c['sets']
        for k, v in c['matrix'].items():
            spread[k] = max(spread[k], v)
        for i, j, dd in c['deltas']:
            for run, idx in ((a, i), (b, j)):
                e = per_draw[run].setdefault(str(idx), {})
                for k, v in dd.items():
                    e[k] = max(e.get(k, 0.0), v)
    return {'runs': sorted(logs), 'runs_without': [r for r in runs if r not in logs],
            'identical': len({_canon(lg, all(x['has_bits'] for x in logs.values())) for lg in logs.values()}) <= 1,
            'draws': [min(counts), max(counts)], 'varying': sorted(varying), 'unmatched_max': unmatched,
            'sets_same': sets_same,
            'matrix_spread': {k: _rnd(v) for k, v in spread.items()},
            'matrix_draws': {r: {i: {k: _rnd(v) for k, v in sorted(e.items())} for i, e in
                                 sorted(per_draw[r].items(), key=lambda x: int(x[0]))} for r in sorted(per_draw)},
            'bytes': [min(os.path.getsize(p) for p in paths.values()), max(os.path.getsize(p) for p in paths.values())]}


def _draw_desc(log, i):
    if i is None or i >= log['count']:
        return f'draw {i}'
    f = log['draws'][i][0]
    t = f"tex {f['tex0.w']}x{f['tex0.h']} fmt {f['tex0.format']}" if f.get('tex0.w') is not None else 'no texture'
    return f"draw {i} ({f['call']} prim {f['prim']} x{f['prims']}, fvf {f['fvf']:#x}, {t})" if isinstance(
        f.get('fvf'), int) else f'draw {i}'


def drawlog_verdict(mine_path, stored_paths, nzd, reasons=None):
    """A run's draw log for one shot against the stored ones -> (True SAME | False DIFF | None nothing to compare,
    text). SAME: equal to one stored run's log, or different only in fields and draw counts the stored runs vary in
    themselves, with every matrix within that stored run's own spread for the draw it pairs with (noise.json
    matrix_draws, times DRAW_MATRIX_SLACK, plus DRAW_MATRIX_FLOOR; a draw whose matrices never varied: the floor).
    REASONS (a set): what made a DIFF (multiset_verdict's; 'no log' / 'lfs' when there was nothing to compare)."""
    if not stored_paths:
        return None, 'no draw log stored'
    if not mine_path:
        if reasons is not None:
            reasons.add('no log')
        return False, 'no draw log in the run'
    nzd = nzd or {}
    allowed = set(nzd.get('varying', []))
    lo, hi = nzd.get('draws', [None, None])
    sets_spread = (nzd.get('matrix_spread') or {}).get('sets', 0.0)
    mine = load_drawlog(mine_path)
    best, loaded = None, []
    for p in stored_paths:
        if is_lfs_pointer(p):
            if reasons is not None:
                reasons.add('lfs')
            return False, f'{os.path.basename(p)} is a Git LFS pointer: run git lfs pull'
        run = os.path.basename(os.path.dirname(p))
        spread = (nzd.get('matrix_draws') or {}).get(run, {})

        def tol(j, k, spread=spread):
            v = sets_spread if j is None else spread.get(str(j), {}).get(k, 0.0)
            return float('inf') if v is None else DRAW_MATRIX_SLACK * v + DRAW_MATRIX_FLOOR
        loaded.append(load_drawlog(p))
        c = compare_drawlogs(mine, loaded[-1], tol)
        bad_fields = sorted((f for f in c['fields'] if f not in allowed), key=lambda f: (c['fields'][f], f))
        bad_count = c['unmatched'] > nzd.get('unmatched_max', 0) or (
            c['unmatched'] and lo is not None and not lo <= mine['count'] <= hi)
        if not (bad_fields or c['bad'] or bad_count):
            return True, f'{mine["count"]} draws'
        score = (bad_count and c['unmatched'], len(bad_fields), sum(n for n, _, _ in c['bad'].values()))
        if best is None or score < best[0]:
            best = (score, c, bad_fields, bad_count)
    _, c, bad_fields, bad_count = best
    parts = [f'{c["counts"][0]} draws, stored {c["counts"][1]}']
    if bad_count:
        parts.append(f'{c["unmatched"]} without a partner from {_draw_desc(mine, c["first_unmatched"])}')
    if bad_fields:
        i = c['fields'][bad_fields[0]]
        here = [f for f in bad_fields if c['fields'][f] == i]
        n_draws = len({i for i, f in c['field_draws'] if f in bad_fields})
        parts.append(f'first difference {_draw_desc(mine, i)}: {", ".join(here[:6])}'
                     + (f' (+{len(here) - 6})' if len(here) > 6 else '')
                     + f'; {len(bad_fields)} fields differ in {n_draws} of {len(c["pairs"])} paired draws')
    if c['bad']:
        parts.append('matrices ' + ', '.join(f'{k} in {n} draws from draw {f0} (up to {w:.4g})'
                                             for k, (n, f0, w) in sorted(c['bad'].items())))
    ok, text = multiset_verdict(mine, loaded, reasons)
    if ok:          # the ordered compare's differences are a moving scene's: order, LOD, matrices within the spread
        return True, f'{mine["count"]} draws, {text} (in order: {"; ".join(parts[1:])})'
    return False, '; '.join(parts) + '; ' + text


def drawlog_stability(stored_paths):
    """Retail against retail, leave one out (brief CS2, c2; CS's loo.py): [(run, text, reasons)] of each stored run
    whose draw log for one shot drawlog_verdict calls DIFF against the other stored runs' logs and their own noise
    (drawlog_noise of the others); [] when every one passes or fewer than two are stored (nothing measured)."""
    if len(stored_paths) < 2:
        return []
    run_of = lambda p: os.path.basename(os.path.dirname(p))     # noqa: E731
    out = []
    for i, p in enumerate(stored_paths):
        others = stored_paths[:i] + stored_paths[i + 1:]
        nzd = drawlog_noise({run_of(q): q for q in others}, [run_of(q) for q in others])
        why = set()
        ok, text = drawlog_verdict(p, others, nzd, why)
        if ok is False:
            out.append((run_of(p), text, why))
    return out


def drawlog_unstable(run_reasons, loo):
    """A run's draw-log DIFF is RETAIL-UNSTABLE when every reason it failed for (drawlog_verdict's REASONS) is one
    a stored run fails for against the others too (drawlog_stability's): retail's runs disagree there among
    themselves. A reason no left-out stored run shows (a field, a measure retail agrees on) keeps it DIFF."""
    shared = set().union(*(w for _, _, w in loo)) if loo else set()
    return bool(run_reasons) and run_reasons <= shared


# ---------------------------------------------------------------- packets, leave one out (brief CS3, c9)

def _packets_by_name(lst):
    out = {}
    for it in lst:
        n, _, size = it.partition(' ')
        out.setdefault(n, []).append(size)
    return out


def packet_reasons(a, b):
    """The kinds of difference between two packet lists of one scenario (e2e.sent_packets: 'NAME BYTES' in order):
    'count:NAME' NAME sent a different number of times (the random loot's INVENTORY_MOVE takes), 'size:NAME' sent
    in sizes the other list lacks (or as often in another mix of sizes), 'order' every other packet the same but in
    another order. set() when equal."""
    if a == b:
        return set()
    pa, pb = _packets_by_name(a), _packets_by_name(b)
    out = set()
    for n in set(pa) | set(pb):
        x, y = pa.get(n, []), pb.get(n, [])
        if len(x) != len(y):
            out.add('count:' + n)
        if (x and y and set(x) != set(y)) or (len(x) == len(y) and sorted(x) != sorted(y)):
            out.add('size:' + n)
    named = {r.split(':', 1)[1] for r in out}
    if [p for p in a if p.partition(' ')[0] not in named] != [p for p in b if p.partition(' ')[0] not in named]:
        out.add('order')
    return out


def _packet_reason_text(reason, mine, theirs):
    kind, _, n = reason.partition(':')
    if kind == 'order':
        return 'the order'
    x, y = _packets_by_name(mine).get(n, []), _packets_by_name(theirs).get(n, [])
    if kind == 'count':
        return f'{n} x{len(x)} (x{len(y)})'
    return f'{n} sizes {"/".join(sorted(set(x)))} ({"/".join(sorted(set(y)))})'


def _nearest(mine, others):
    """(index, reasons) of the packet list in others nearest mine: fewest kinds of difference, then fewest packets
    apart (difflib)."""
    import difflib
    best = None
    for i, t in enumerate(others):
        r = packet_reasons(mine, t)
        sm = difflib.SequenceMatcher(None, mine, t, autojunk=False)
        apart = len(mine) + len(t) - 2 * sum(m.size for m in sm.get_matching_blocks())
        key = (len(r), apart)
        if best is None or key < best[0]:
            best = (key, i, r)
    return (best[1], best[2]) if best else (None, set())


def packet_stability(stored):
    """Retail against retail, leave one out: stored is [(run, packets)]; [(run, reasons, nearest run)] of each stored
    run whose packets equal no other stored run's, with the kinds of difference against its nearest other run
    (packet_reasons). [] when every one equals another or fewer than two are stored (nothing measured)."""
    if len(stored) < 2:
        return []
    out = []
    for i, (run, pk) in enumerate(stored):
        others = stored[:i] + stored[i + 1:]
        if any(pk == o for _, o in others):
            continue
        j, r = _nearest(pk, [o for _, o in others])
        out.append((run, r, others[j][0]))
    return out


def packet_verdict(mine, stored):
    """(ok, text) for the run's packets of one scenario against the stored runs' ([(run, packets)]): True when equal
    to one; RETAIL_UNSTABLE when against some stored run every kind of difference (packet_reasons) is one a stored
    run shows against its nearest other stored run too, leave one out (c7's rule: the same kind of difference retail
    itself varies in: the random loot's takes, the job board's list); else False (DIFF), naming the kinds against
    the nearest stored run and those retail's own runs show."""
    theirs = [p for _, p in stored]
    head = f'packets {len(mine)}, stored {"/".join(str(len(t)) for t in theirs)}'
    if mine in theirs:
        return True, head
    if not stored:
        return False, head + ' (no stored run)'
    loo = packet_stability(stored)
    shared = set().union(*(r for _, r, _ in loo)) if loo else set()
    per = [packet_reasons(mine, t) for t in theirs]
    ok_at = [i for i, r in enumerate(per) if r and r <= shared]
    if ok_at:
        j, _ = _nearest(mine, [theirs[k] for k in ok_at])
        i = ok_at[j]
        lr = next(x for x in loo if per[i] & x[1])
        return RETAIL_UNSTABLE, (
            f'{head}: against {stored[i][0]} only in '
            + ', '.join(_packet_reason_text(r, mine, theirs[i]) for r in sorted(per[i]))
            + f', and so do {len(loo)} of the {len(stored)} stored runs, leave one out ({lr[0]} against {lr[2]}: '
            + ', '.join(_packet_reason_text(r, dict(stored)[lr[0]], dict(stored)[lr[2]]) for r in sorted(lr[1])) + ')')
    i, r = _nearest(mine, theirs)
    return False, (f'{head} (equal to none): against the nearest, {stored[i][0]}, '
                   + ', '.join(_packet_reason_text(x, mine, theirs[i]) for x in sorted(r))
                   + (f'; the stored runs, leave one out, differ only in {", ".join(sorted(shared))}' if shared else
                      '; the stored runs agree' if len(stored) > 1 else '; one stored run: nothing measured'))


# ---------------------------------------------------------------- noise

def stored_runs(scen_dir):
    return sorted(d for d in os.listdir(scen_dir) if os.path.isfile(os.path.join(scen_dir, d, 'manifest.json')))


def run_entries(scen_dir, name, superseded=None):
    """The stored runs of scenario name in scen_dir (a scenario's folder, or a set's that ran it):
    [{'run', 'dir', 'verdict', 'shots', 'drawlogs', 'packets', 'order'}]."""
    out = []
    for r in stored_runs(scen_dir):
        d = os.path.join(scen_dir, r)
        man = read_json(os.path.join(d, 'manifest.json'))
        if 'set' in man:
            e = next((x for x in man['scenarios'] if x['name'] == name), None)
            if e is None:
                continue
        else:
            e = man
        out.append({'run': r, 'dir': d, 'verdict': e['verdict'], 'shots': e.get('shots', []),
                    'drawlogs': e.get('drawlogs', []), 'order': man.get('order', [man['scenario']]),
                    'frame_shots': e.get('frame_shots', []), 'frame_drawlogs': e.get('frame_drawlogs', []),
                    'audio': e.get('audio') and os.path.join(d, e['audio']),
                    'packets': read_json(os.path.join(d, 'packets.json')).get(name, []),
                    'scn': (man.get('scenario_files') or {}).get(f'tools/harness/e2e/{name}.scn')})
    # like with like (2026-11-25): runs of an older text of the scenario's own file (play1.scn's shot moved to a
    # fixed playback time) are left out once a newer text has been captured
    newest = out[-1]['scn'] if out else None
    if newest is not None:
        old = [x['run'] for x in out if x['scn'] not in (None, newest)]
        out = [x for x in out if x['scn'] in (None, newest)]
        if superseded is not None:
            superseded.extend(old)
    return out


def dir_scenarios(scen_dir):
    """The scenarios a stored folder holds: a set's (its newest run's order), else the folder's own name."""
    runs = stored_runs(scen_dir)
    if not runs:
        return [os.path.basename(scen_dir)]
    man = read_json(os.path.join(scen_dir, runs[-1], 'manifest.json'))
    return list(man['order']) if 'set' in man else [man['scenario']]


def scenario_noise(entries):
    """One scenario's noise over its stored runs (run_entries): per shot the raw shot_diff pairs and the draw logs;
    whether packets and verdicts were equal."""
    import e2e
    shots, drawlogs = {}, {}
    for en in entries:
        for key, f in en['shots']:
            shots.setdefault(key, {})[en['run']] = os.path.join(en['dir'], f)
        for key, f in en['drawlogs']:
            drawlogs.setdefault(key, {})[en['run']] = os.path.join(en['dir'], f)
    out_shots = {}
    for key in sorted(shots):
        pairs = []
        for a, b in itertools.combinations(sorted(shots[key]), 2):
            if is_lfs_pointer(shots[key][a]) or is_lfs_pointer(shots[key][b]):
                raise SystemExit(f'{shots[key][a]}: a shot is still a Git LFS pointer: run git lfs pull')
            d = e2e.shot_diff(shots[key][a], shots[key][b])
            pairs.append({'a': a, 'b': b, 'differ': d['differ'], 'mean': round(d['mean'], 3),
                          **({'size': d['size']} if 'size' in d else {})})
        out_shots[key] = {'runs': sorted(shots[key]), 'pairs': pairs,
                          'max_differ': max((p['differ'] for p in pairs), default=0),
                          'max_mean': max((p['mean'] for p in pairs), default=0.0),
                          'cells': e2e.SHOT_GRID * e2e.SHOT_GRID}
        if key in drawlogs:
            out_shots[key]['drawlog'] = drawlog_noise(drawlogs[key], [en['run'] for en in entries])
    packets = {en['run']: en['packets'] for en in entries}
    verdicts = {en['run']: en['verdict'] for en in entries}
    pk_equal = len({json.dumps(v) for v in packets.values()}) <= 1
    v_equal = len(set(verdicts.values())) <= 1
    au = audio_noise(entries)
    return {'shots': out_shots, 'packets_equal': pk_equal, **({} if pk_equal else {'packets': packets}),
            'verdicts_equal': v_equal, **({} if v_equal else {'verdicts': verdicts}),
            **({'audio': au} if au else {})}


def _session_orders(dirs, man):
    """The scenarios of an e2e run in the order run, one list per client session: a stored manifest's order (one
    session), else each folder's e2e.log 'scenario NAME' lines (a run continued in a fresh session after a failure
    has a folder per session)."""
    if man is not None:
        return [list(man.get('order', [man.get('scenario')]))]
    out, seen = [], set()
    for d in dirs:
        log = os.path.join(d, 'e2e.log')
        if os.path.exists(log):
            order = []
            with open(log, encoding='utf-8', errors='replace') as f:
                for line in f:
                    p = line.split()
                    if len(p) >= 3 and p[1] == 'scenario' and p[2] not in seen:
                        order.append(p[2])
                        seen.add(p[2])
            out.append(order)
    return out


def _run_order(dirs, man):
    """The scenarios of an e2e run in the order run (every session's, _session_orders, in turn)."""
    return [n for o in _session_orders(dirs, man) for n in o]


def compute_noise(scen_dir):
    import e2e
    runs = stored_runs(scen_dir)
    name = os.path.basename(scen_dir)
    rule = (f'e2e.shot_diff raw (no shot_mask), {e2e.SHOT_GRID}x{e2e.SHOT_GRID} cells, a cell differs above '
            f'{e2e.SHOT_TOL} mean |difference| per channel, every {e2e.SHOT_STEP}nd pixel')
    mans = {r: read_json(os.path.join(scen_dir, r, 'manifest.json')) for r in runs}
    if any('set' in m for m in mans.values()):
        orders = {r: m.get('order', []) for r, m in mans.items()}
        names = []
        for o in orders.values():
            names += [n for n in o if n not in names]
        o_equal = len({json.dumps(o) for o in orders.values()}) <= 1
        return {'schema': SCHEMA, 'set': name, 'runs': runs, 'rule': rule,
                'order_equal': o_equal, **({} if o_equal else {'orders': orders}),
                'scenarios': {n: scenario_noise(run_entries(scen_dir, n)) for n in names}}
    return {'schema': SCHEMA, 'scenario': name, 'runs': runs, 'rule': rule, **scenario_noise(run_entries(scen_dir, name))}


def write_noise(scen_dir):
    nz = compute_noise(scen_dir)
    write_json(os.path.join(scen_dir, 'noise.json'), nz)
    return nz


def noise_summary(nz):
    def dl(v):
        d = v.get('drawlog')
        if not d:
            return ''
        n = d['draws'][0] if d['draws'][0] == d['draws'][1] else f'{d["draws"][0]}-{d["draws"][1]}'
        return f' ({n} draws, ' + ('identical)' if d['identical'] else f'{len(d["varying"])} fields vary)')

    def one(sn):
        s = ', '.join(f'{k} max {v["max_differ"]}/{v["cells"]}{dl(v)}' for k, v in sn['shots'].items()) or 'no shots'
        au = sn.get('audio')
        return s + ('; packets equal' if sn['packets_equal'] else '; PACKETS DIFFER') + \
            ('' if sn['verdicts_equal'] else '; VERDICTS DIFFER') + \
            ('' if not au else '; audio streams/3D ' + ('identical' if au['strict_identical'] else 'DIFFER')
             + ', 2D counts ' + ('equal' if au['loose_equal'] else 'vary'))
    if 'set' in nz:
        sc = nz['scenarios']
        worst = max((v['max_differ'] for s in sc.values() for v in s['shots'].values()), default=0)
        logs = [v['drawlog'] for s in sc.values() for v in s['shots'].values() if v.get('drawlog')]
        return (f'set of {len(sc)} scenarios, {sum(len(s["shots"]) for s in sc.values())} shots (max {worst}/256), '
                f'draw logs {sum(d["identical"] for d in logs)} of {len(logs)} identical; packets equal in '
                f'{sum(s["packets_equal"] for s in sc.values())} of {len(sc)}'
                + (f'; audio streams/3D identical in {sum(s["audio"]["strict_identical"] for s in sc.values() if s.get("audio"))}'
                   f' of {sum(1 for s in sc.values() if s.get("audio"))}, 2D counts equal in '
                   f'{sum(s["audio"]["loose_equal"] for s in sc.values() if s.get("audio"))}'
                   if any(s.get('audio') for s in sc.values()) else '; no audio')
                + ('' if nz.get('order_equal', True) else '; ORDER DIFFERS'))
    return one(nz)


# ---------------------------------------------------------------- audio (the mss32log proxy's audio.jsonl; test-plan C2)
#
# A session's audio.jsonl (e2e --audio) is cut per scenario by the results' tick_start / tick_end (GetTickCount, the
# log's "tick"): a scenario gets every event after the previous scenario's end up to its own end (the first one the
# client's start and the login too; what follows the last end, the client's stop, is left out). Each is stored as
# audio-NAME.json, compact and deterministic: the ordered open / start / stop / end / pause / resume / close events
# ([event, handle kind, sound, loop count at a start, frame, ms]), the sounds' names (a memory sample's `load` names
# its file) and per sound the count of every event kind; each 3D start's place, volume and listener (`spatial`,
# AU-02: audio3d.py, since 2026-11-27); since schema 2 (AUDIO_SCHEMA) the values too: the items' positions, the
# integer settings' changes, the 3D floats' digest per frame. The raw log is kept beside it under AUDIO_RAW_MAX,
# gzipped above it (AUDIO_GZ). Compared: the streams' and 3D samples' sequence (kinds m, t)
# strictly, equal to one stored run's; the 2D samples (s: the UI sounds that follow the cursor's hovers) by count of
# each (event, sound) within the stored runs' range.

AUDIO_SEQ = ('open', 'start', 'stop', 'end', 'pause', 'resume', 'close')
AUDIO_STRICT = 'mt'             # handle kinds compared in order: streams, 3D samples
AUDIO_RAW_MAX = 1 << 20         # the raw audio.jsonl is stored only below this size; above it gzipped:
AUDIO_GZ = 'audio.jsonl.gz'     # (since schema 2, issue #77) the manifest's audio_log 'gz' names it


def _akind(h):
    return h[0] if isinstance(h, str) and h[:1].isalpha() else '?'


AUDIO_CUTS = ('end', 'input')


def audio_virtual(results):
    """True for the results of a run under the virtual clock (e2e's 'clock'): its audio log's ticks are the virtual
    clock's, not the ones in tick_start / tick_end, so its scenarios are bounded in frames."""
    return any(res.get('clock') == 'virtual' for _, res in results)


def audio_cut_of(results):
    """The cut a session's results allow: 'input' when every scenario after the first has a tick_input (e2e since
    2026-11-25 evening; a virtual-clock run: a frame_input), else 'end'."""
    key = 'frame_input' if audio_virtual(results) else 'tick_input'
    later = [res for _, res in results[1:]]
    return 'input' if later and all(res.get(key) is not None for res in later) else 'end'


def audio_slices(events, results, cut='end'):
    """{scenario: its events} of one session's audio log; RESULTS [(name, result)] in the order run. A scenario
    whose result has no tick_end (an older e2e) gets the whole log when it is the session's only one, else none.
    CUT 'end': a scenario's slice ends at its own tick_end; 'input' (brief CS2, c3): at the next scenario's first
    input (its tick_input), so what the scenario's last input started and the client plays only after the scenario's
    end (sp_galaxymap's message_1.wav, 1 ms into sp_warp's slice) stays with it; the last scenario ends at its
    tick_end, and a next scenario without a tick_input falls back to the 'end' boundary.
    A virtual-clock run (audio_virtual) is cut the same way by the events' frame "f" against frame_end /
    frame_input; without those bounds, or without "f", a scenario gets no slice."""
    events = [e for e in events if e.get('ev') not in ('log', 'bad-line')]
    virtual = audio_virtual(results)
    at, end_key, input_key = ('f', 'frame_end', 'frame_input') if virtual else ('tick', 'tick_end', 'tick_input')
    if virtual and not any('f' in e for e in events):
        return {}
    if not virtual and len(results) == 1 and results[0][1].get('tick_end') is None:
        return {results[0][0]: events}
    out, lo = {}, None
    for k, (name, res) in enumerate(results):
        hi = res.get(end_key)
        if hi is None:
            continue
        nxt = results[k + 1][1].get(input_key) if cut == 'input' and k + 1 < len(results) else None
        if nxt is not None and virtual:
            nxt -= 1                # a message of frame F is read in frame F: what it causes has f >= F
        if nxt is not None and nxt > (lo if lo is not None else -1):
            hi = nxt                # read before the input is posted: the client answers it at a later tick
        out[name] = [e for e in events if (lo is None or e.get(at, 0) > lo) and e.get(at, 0) <= hi]
        lo = hi
    return out


AUDIO_SCHEMA = 2
# Schema 2 (contract C-AUD-4's values, issue #77): the integer settings, as their changes per (handle, sound); the
# position and length an item reports (stop / end / pause / resume / close: pos_ms / len_ms, a 3D sample's pos / len)
# as each sequence item's 7th element; the 3D floats as an FNV-1a 64 digest per frame of their logged text.
AUDIO_VALUES = ('volume', 'pan', 'rate', 'loop', 'seek_ms', 'seek', 'loop_block')
AUDIO_FLOATS = ('position', 'orientation', 'velocity', 'distances', 'cone', 'effects')
_AUDIO_LINE_SKIP = ('i', 't', 'tick', 'f', 'ev', 'h', 'snd')        # a float line's text: ev h snd, then its fields


def _apos(e):
    """[position, length] an item reports (pos_ms / len_ms; a 3D sample's pos / len), or None."""
    for p, n in (('pos_ms', 'len_ms'), ('pos', 'len')):
        if p in e or n in e:
            return [e.get(p), e.get(n)]
    return None


def _aval(e):
    """The values of an integer setting's event: [v], a loop block's [start, end]."""
    return [e.get('start'), e.get('end')] if e.get('ev') == 'loop_block' else [e.get('v')]


def _afloat_text(e):
    """A 3D float line as logged, without its counters and times: 'ev h snd k=v ...', each float in its logged text
    (audiolog.LoggedFloat), everything else as JSON."""
    parts = [str(e.get('ev')), str(e.get('h')), str(e.get('snd'))]
    for k, v in e.items():
        if k not in _AUDIO_LINE_SKIP:
            parts.append(f'{k}={getattr(v, "text", None) or json.dumps(v)}')
    return ' '.join(parts)


def audio_floats(events):
    """{'lines', 'frames': [[f, digest]], 'total'}: the 3D float lines (AUDIO_FLOATS) digested per frame (FNV-1a 64
    of their texts joined by newlines, in log order), the total a digest of the frames' 'f digest' lines."""
    import audiolog
    per, order = {}, []
    n = 0
    for e in events:
        if e.get('ev') in AUDIO_FLOATS:
            f = e.get('f')
            if f not in per:
                per[f] = []
                order.append(f)
            per[f].append(_afloat_text(e))
            n += 1
    frames = [[f, audiolog.fnv64('\n'.join(per[f]).encode('utf-8'))] for f in order]
    return {'lines': n, 'frames': frames,
            'total': audiolog.fnv64('\n'.join(f'{f} {d}' for f, d in frames).encode('utf-8'))}


def audio_summary(events, names):
    """The stored form of one scenario's audio events (audio-NAME.json), schema 2: see AUDIO_SCHEMA."""
    import audio3d
    loop, seq, counts, used = {}, [], {}, set()
    values, last = [], {}
    for e in events:
        ev, h = e.get('ev'), e.get('h')
        snd = e.get('snd') or (e.get('file') if ev == 'open' else None)
        if ev == 'loop' and h:
            loop[h] = e.get('v')
        if snd:
            used.add(snd)
            c = counts.setdefault(snd, {})
            c[ev] = c.get(ev, 0) + 1
        if ev in AUDIO_SEQ:
            seq.append([ev, _akind(h), snd, loop.get(h) if ev == 'start' else None, e.get('f'), e.get('t'),
                        _apos(e)])
        elif ev in AUDIO_VALUES:
            v, key = _aval(e), (h, snd, ev)
            if last.get(key) != v:          # a value repeated on the same handle and sound is not a new value
                last[key] = v
                values.append([e.get('f'), ev, _akind(h), snd] + v)
    return {'schema': AUDIO_SCHEMA, 'events': len(events), 'frames': any('f' in e for e in events),
            'ticks': [events[0].get('tick'), events[-1].get('tick')] if events else None,
            'sequence': seq, 'names': {k: names[k] for k in sorted(used) if k in names},
            'counts': {k: dict(sorted(v.items())) for k, v in sorted(counts.items())},
            'spatial': audio3d.spatial(events),
            'values': values, 'floats': audio_floats(events)}


def audio_schema1(a):
    """A summary as schema 1 held it: the schema-2 fields left out, each sequence item its first 6 elements. A
    re-capture's summary must equal the stored one's on this (test-plan section 7.2)."""
    out = {k: v for k, v in a.items() if k not in ('schema', 'values', 'floats')}
    out['sequence'] = [list(x[:6]) for x in a.get('sequence', [])]
    return out


def audio_values_diff(a, b, compare_floats=True):
    """The C-AUD-4 values of two audio summaries (contract O-AUD-2): None when equal; 'nothing' when either is
    schema 1 (it keeps no values: NOTHING COMPARED, never SAME); else the first difference of each class, the items'
    positions, the integer settings' changes and (COMPARE_FLOATS) the 3D floats' digests per frame, joined by '; ' in
    frame order, so a difference of one class never hides another's. COMPARE_FLOATS False: the floats are left out
    (against retail, O-AUD-2 and O-0.7: the caller says so)."""
    if (a.get('schema') or 1) < 2 or (b.get('schema') or 1) < 2:
        return 'nothing'
    found = []                                  # (frame, text) of each class's first difference

    def fr(x):
        return x if isinstance(x, int) else -1

    def vals(x):
        return ' '.join(map(str, x[4:]))

    sa, sb = a.get('sequence', []), b.get('sequence', [])
    for k, (x, y) in enumerate(zip(sa, sb)):
        px, py = (x[6] if len(x) > 6 else None), (y[6] if len(y) > 6 else None)
        if px != py:
            show = lambda p: 'none' if p is None else f'{p[0]}/{p[1]}'     # noqa: E731
            found.append((fr(x[4]), f'frame {x[4]} item {k} {x[0]} {x[1]} {_snd(a, x[2])} position '
                                     f'{show(px)} vs {show(py)}'))
            break
    va, vb = a.get('values', []), b.get('values', [])
    for k, (x, y) in enumerate(zip(va, vb)):
        if x != y:
            if x[:4] == y[:4]:
                text = f'frame {x[0]} {x[1]} {x[2]} {_snd(a, x[3])} {vals(x)} vs {vals(y)}'
            else:
                text = (f'change {k}: frame {x[0]} {x[1]} {x[2]} {_snd(a, x[3])} {vals(x)} vs '
                        f'frame {y[0]} {y[1]} {y[2]} {_snd(b, y[3])} {vals(y)}')
            found.append((min(fr(x[0]), fr(y[0])), text))
            break
    else:
        if len(va) != len(vb):
            n = min(len(va), len(vb))
            x, src, side = (va[n], a, 'first') if len(va) > n else (vb[n], b, 'second')
            found.append((fr(x[0]), f'{len(va)} changes vs {len(vb)}: frame {x[0]} {x[1]} {x[2]} {_snd(src, x[3])} '
                                    f'{vals(x)} only in the {side}'))
    fa, fb = a.get('floats') or {}, b.get('floats') or {}
    if compare_floats and (fa.get('total') != fb.get('total') or fa.get('lines') != fb.get('lines')):
        da, db = dict((f, d) for f, d in fa.get('frames', [])), dict((f, d) for f, d in fb.get('frames', []))
        diff = sorted((f for f in set(da) | set(db) if da.get(f) != db.get(f)), key=fr)
        if diff:
            f = diff[0]
            what = ('only in the first' if f not in db else 'only in the second' if f not in da else
                    f'digest {da[f]} vs {db[f]}')
            found.append((fr(f), f'frame {f} 3D floats {what}'))
        else:
            found.append((1 << 62, f'3D floats: {fa.get("lines")} lines vs {fb.get("lines")}, the total '
                                   f'{fa.get("total")} vs {fb.get("total")}'))
    return '; '.join(t for _, t in sorted(found, key=lambda t: t[0])) if found else None


def floats_across_clients(build_a, build_b):
    """The kind a declaring build (deviations.DECLARING) is compared against (retail, client-exact),
    or None: the 3D floats are then not compared (contract O-AUD-2, O-0.7). Client-exact against retail, a client
    against itself and unknown kinds compare them."""
    ka, kb = getattr(build_a, 'kind', None), getattr(build_b, 'kind', None)
    if ka in deviations.DECLARING and kb in deviations.AGAINST:
        return kb
    if kb in deviations.DECLARING and ka in deviations.AGAINST:
        return ka
    return None


def audio_values_count(a, floats=True):
    """'N changes, M positions, K float frames' of a schema-2 summary (the SAME line's count); FLOATS False: the
    floats were not compared."""
    return (f'{len(a.get("values", []))} changes, {sum(len(x) > 6 and x[6] is not None for x in a.get("sequence", []))}'
            f' positions, ' + (f'{len((a.get("floats") or {}).get("frames", []))} float frames' if floats else
                               '3D floats not compared'))


def audio_names(events):
    """{'hash:size': file} from the memory samples' load events (their `type` is the file name)."""
    return {f'{e["hash"]}:{e["size"]}': e['type'] for e in events
            if e.get('ev') == 'load' and e.get('hash') and e.get('type')}


def session_audio(session, results, cut=None):
    """{scenario: audio_summary} of SESSION's audio.jsonl, and the log's {bytes, sha256, events}; ({}, None)
    without one. CUT None: the finest the results allow (audio_cut_of); each summary records its 'cut'."""
    import audiolog
    path = os.path.join(session, audiolog.LOG_NAME)
    if not os.path.isfile(path):
        return {}, None
    events = audiolog.load(path)
    names = audio_names(events)
    cut = cut or audio_cut_of(results)
    out = {n: dict(audio_summary(ev, names), cut=cut) for n, ev in audio_slices(events, results, cut).items()}
    return out, {'bytes': os.path.getsize(path), 'sha256': sha256_file(path), 'events': len(events)}


def audio_cut_stored(stored):
    """The cut the stored summaries were made with: 'input' only when every one says so (older ones: 'end')."""
    return 'input' if stored and all(a.get('cut') == 'input' for a in stored) else 'end'


# Sounds the client picks at random from a fixed set by its own code (not by the run's events): every variant reads as
# the set's name, so a run that drew another one of them is the same run. {name: (variants lower-case, evidence)}.
AUDIO_RANDOM_SETS = {
    '1492_00_32{3,4,5}Se.mp3': (('1492_00_323se.mp3', '1492_00_324se.mp3', '1492_00_325se.mp3'),
                                "the login greeting: 0x5ADA50 plays tutorial step 'ReturningUser%d' with time(NULL) % 3; "
                                "tutorialdef.ini's ReturningUser0 / 1 / 2 speak 323se / 325se / 324se"),
}
_AUDIO_RANDOM = {v: name for name, (vs, _) in AUDIO_RANDOM_SETS.items() for v in vs}


def audio_random_set(a, snd):
    """The AUDIO_RANDOM_SETS name SND (a stream's file, a sample's hash:size named in A) is a variant of, or None."""
    return _AUDIO_RANDOM.get(str(a.get('names', {}).get(snd, snd)).lower())


def _asound(a, snd):
    return audio_random_set(a, snd) or snd


def audio_strict(a):
    """The streams' and 3D samples' items (event, kind, sound, loop) in order; a random set's variant as the set."""
    return [(x[0], x[1], _asound(a, x[2]), x[3]) for x in a['sequence'] if x[1] in AUDIO_STRICT]


def audio_loose(a):
    c = {}
    for x in a['sequence']:
        if x[1] not in AUDIO_STRICT:
            k = f'{x[0]} {x[1]} {_asound(a, x[2])}'
            c[k] = c.get(k, 0) + 1
    return c


def _snd(a, snd):
    return a.get('names', {}).get(snd, snd)


def _audio_diff(a, b):
    """(index, text) of the first difference of two summaries' strict sequences; None when equal."""
    sa, sb = audio_strict(a), audio_strict(b)

    def item(x, src):
        return f'{x[0]} {x[1]} {_snd(src, x[2])}' + (f' loop {x[3]}' if x[3] is not None else '')
    for k, (x, y) in enumerate(zip(sa, sb)):
        if x != y:
            return k, f'item {k}: {item(x, a)} against {item(y, b)}'
    if len(sa) != len(sb):
        n = min(len(sa), len(sb))
        x, src = (sa[n], a) if len(sa) > n else (sb[n], b)
        return n, f'{len(sa)} items against {len(sb)}: item {n} {item(x, src)} only in ' +             ('the first' if src is a else 'the second')
    return None


def audio_first_diff(a, b):
    d = _audio_diff(a, b)
    return d and d[1]


def audio_exact_items(a):
    """Every event item (event, kind, sound, loop) of an audio summary's sequence, in order, with no random-set
    folding and no 2D/3D split."""
    return [(x[0], x[1], x[2], x[3]) for x in a.get('sequence', [])]


def audio_exact_diff(a, b):
    """First differing item between two audio summaries (same items, same order), or None when equal."""
    sa, sb = audio_exact_items(a), audio_exact_items(b)
    # the client frame of each item too, when both runs carry one on every item (virtual-clock runs repeat it)
    fa = [x[4] if len(x) > 4 else None for x in a.get('sequence', [])]
    fb = [x[4] if len(x) > 4 else None for x in b.get('sequence', [])]
    if fa and fb and None not in fa and None not in fb:
        sa = [x + (f,) for x, f in zip(sa, fa)]
        sb = [x + (f,) for x, f in zip(sb, fb)]

    def item(x, src):
        return (f'{x[0]} {x[1]} {_snd(src, x[2])}' + (f' loop {x[3]}' if x[3] is not None else '')
                + (f' at frame {x[4]}' if len(x) > 4 else ''))
    for k, (x, y) in enumerate(zip(sa, sb)):
        if x != y:
            return f'item {k}: {item(x, a)} vs {item(y, b)}'
    if len(sa) != len(sb):
        n = min(len(sa), len(sb))
        x, src, side = (sa[n], a, 'first') if len(sa) > n else (sb[n], b, 'second')
        return f'{len(sa)} items vs {len(sb)}: item {n} {item(x, src)} only in {side}'
    return None


def audio_noise(entries):
    """One scenario's audio over its stored runs (run_entries with an 'audio' file): whether the strict sequence
    was identical, each 2D (event, sound) count's range, the event counts."""
    have = [(en['run'], read_json(en['audio'])) for en in entries if en.get('audio')]
    if not have:
        return None
    first = have[0][1]
    diffs = [(r, audio_first_diff(first, a)) for r, a in have[1:]]
    diffs = [(r, d) for r, d in diffs if d]
    loose = [audio_loose(a) for _, a in have]
    keys = sorted(set().union(*loose))
    rng = {k: [min(c.get(k, 0) for c in loose), max(c.get(k, 0) for c in loose)] for k in keys}
    return {'runs': [r for r, _ in have], 'strict_kinds': AUDIO_STRICT,
            'strict_identical': not diffs, 'strict_items': sorted({len(audio_strict(a)) for _, a in have}),
            **({'strict_first_diff': {r: d for r, d in diffs}} if diffs else {}),
            'loose_equal': all(lo == hi for lo, hi in rng.values()), 'loose': rng,
            'events': [min(a['events'] for _, a in have), max(a['events'] for _, a in have)],
            'frames': all(a.get('frames') for _, a in have)}


RETAIL_UNSTABLE = 'RETAIL-UNSTABLE'
# verify --run --audio-only's word for each audio_verdict
AUDIO_ONLY_WORD = {True: 'SAME', False: 'DIFF', RETAIL_UNSTABLE: RETAIL_UNSTABLE, None: 'NONE'}


def name_samples(summaries, data_dir=None):
    """Names the samples the summaries' sequences give only as hash:size (a 3D sample has no load event naming it;
    a set's later scenario lacks the load) from the client data's files and mixes (audiolog.namer and its cache;
    DATA_DIR default machine.py client_data's Data): returns copies with those names added; the summaries as they
    are when nothing can be named (no data, off Windows)."""
    keys = {snd for a in summaries if a
            for snd in [x[2] for x in a['sequence']] + [x[3] for x in a.get('values', [])]
            if snd and ':' in str(snd) and snd not in a.get('names', {})}
    if not keys:
        return summaries
    try:
        import audiolog
        import machine
        data = data_dir or os.path.join(machine.get('client_data'), 'Data')
        found = audiolog.namer([{'ev': 'load', 'hash': k.split(':')[0], 'size': int(k.split(':')[1])} for k in keys],
                               data)
    except Exception:           # noqa: BLE001: naming is a reading aid; without it the hashes stay
        return summaries
    return [dict(a, names={**{k: v for k, v in found.items() if k in keys}, **a.get('names', {})}) if a else a
            for a in summaries]


def audio_family(a, snd):
    """A sound's family: its file name (a stream's own, a sample's from the load events) with every digit run as
    '#', so the client's random variants of one sound share it (TerranWander07-2.mp3 and TerranWander01-5.mp3:
    TerranWander#-#.mp3); a sample of no known name stays its hash:size; a random set's variant (AUDIO_RANDOM_SETS)
    or the set itself is the set, a family of its own."""
    rs = snd if snd in AUDIO_RANDOM_SETS else audio_random_set(a, snd)
    if rs:
        return rs
    name = a.get('names', {}).get(snd, snd)
    if name == snd and ':' in str(snd):
        return snd
    stem, ext = os.path.splitext(str(name))
    return re.sub(r'\d+', '#', stem) + ext


def audio_streams(a):
    """{'KIND FAMILY': [(event, loop, sound), ...]}: each family's streams' or 3D samples' own events of the strict
    sequence, in order (audio_family)."""
    out = {}
    for ev, kind, snd, loop in audio_strict(a):
        out.setdefault(f'{kind} {audio_family(a, snd)}', []).append((ev, loop, snd))
    return out


def _shape(items):
    return [(ev, loop) for ev, loop, _ in items]


def _loo(vals):
    """Leave one out: every value equals another one's."""
    return all(any(vals[i] == vals[j] for j in range(len(vals)) if j != i) for i in range(len(vals)))


def audio_stability(stored):
    """Retail against retail, leave one out (brief CS2, c2: the measurement behind RETAIL-UNSTABLE): 'order' whether
    every stored run's whole strict sequence equals another stored run's; per family ('KIND FAMILY', audio_streams)
    'shapes' whether every stored run's events of it (event and loop, the variant left out; a run without it: none)
    equal another stored run's, and 'variants' the same with the variants' names (which of the random variants
    played); 'runs' the count. With fewer than two stored runs nothing is measured: everything reads stable (DIFF)."""
    seqs = [audio_strict(a) for a in stored]
    per = [audio_streams(a) for a in stored]
    keys = sorted(set().union(*per)) if per else []
    if len(stored) < 2:
        return {'runs': len(stored), 'order': True, 'shapes': {k: True for k in keys},
                'variants': {k: True for k in keys}}
    return {'runs': len(stored), 'order': _loo(seqs),
            'shapes': {k: _loo([_shape(p.get(k, [])) for p in per]) for k in keys},
            'variants': {k: _loo([p.get(k, []) for p in per]) for k in keys}}


def _stream_name(key, mine):
    """'KIND FAMILY' and the run's own variants of it."""
    own = sorted({_snd(mine, snd) for _, _, snd in audio_streams(mine).get(key, [])})
    return key + (f' ({", ".join(own[:3])}{" ..." if len(own) > 3 else ""})' if own and own != [key.split(' ', 1)[1]]
                  else '')


def audio_verdict(mine, stored, nz):
    """(ok, text) for MINE (an audio_summary or None) against the stored runs' summaries: ok None when nothing is
    stored ("no audio stored") or the run has none. When the streams/3D sequence equals no stored run's, each sound
    family (audio_family) whose events in the run match no stored run's is weighed: its shape (events, loops) equal
    to a stored run's, it differs in which variant played; RETAIL_UNSTABLE when the stored runs disagree on that
    themselves, leave one out (audio_stability: the variants, or the shape when the run's shape is not stored),
    else DIFF (False). Every family matching but the interleaving differing: RETAIL_UNSTABLE when the stored runs'
    whole sequences fail leave one out too, else DIFF. A 2D count out of the stored range is DIFF."""
    if not stored:
        return None, 'no audio stored'
    if mine is None:
        return None, 'no audio in the run'
    st = audio_strict(mine)
    why, shaky = [], []
    if all(st != audio_strict(a) for a in stored):
        d = max((_audio_diff(mine, a) for a in stored), key=lambda kt: kt[0])     # the longest agreement
        stab = audio_stability(stored)
        own = audio_streams(mine)
        theirs = [audio_streams(a) for a in stored]
        firm, loose = [], []
        for k in sorted(set(own) | set(stab['shapes'])):
            mk = own.get(k, [])
            if any(mk == t.get(k, []) for t in theirs):
                continue
            if any(_shape(mk) == _shape(t.get(k, [])) for t in theirs):
                (loose if not stab['variants'].get(k, True) else firm).append(k)    # another variant played
            else:
                (loose if not stab['shapes'].get(k, True) else firm).append(k)
        if firm or (not loose and stab['order']):
            why.append(f'streams/3D {d[1]} (run first, stored second)'
                       + (f'; stable in the {stab["runs"]} stored runs and different: '
                          + ', '.join(_stream_name(k, mine) for k in firm[:4])
                          + (f' (+{len(firm) - 4})' if len(firm) > 4 else '') if firm else
                          f'; every sound\'s own events as stored, the order differs, the {stab["runs"]} stored runs '
                          'agree on it'))
        elif loose:
            shaky.append(f'streams/3D: ' + ', '.join(_stream_name(k, mine) for k in loose[:4])
                         + (f' (+{len(loose) - 4})' if len(loose) > 4 else '')
                         + f' differ, and so do the {stab["runs"]} stored runs among themselves, leave one out '
                         f'({d[1]})')
        else:
            shaky.append(f'streams/3D: every sound\'s own events as stored, the order differs, and so do the '
                         f'{stab["runs"]} stored runs\' orders among themselves, leave one out ({d[1]})')
    rng = (nz or {}).get('loose')
    if rng is None:
        lo = [audio_loose(a) for a in stored]
        rng = {k: [min(c.get(k, 0) for c in lo), max(c.get(k, 0) for c in lo)] for k in set().union(*lo)}
    mc = audio_loose(mine)
    for k in sorted(set(rng) | set(mc)):
        lo, hi = rng.get(k, [0, 0])
        if not lo <= mc.get(k, 0) <= hi:
            ev, kind, snd = k.split(' ', 2)
            why.append(f'2D {ev} {_snd(mine, snd) if snd in mine.get("names", {}) else _snd(stored[0], snd)} '
                       f'x{mc.get(k, 0)}, stored {lo}' + (f'-{hi}' if hi != lo else ''))
            break
    if why:
        return False, '; '.join(why + shaky)
    if shaky:
        return RETAIL_UNSTABLE, '; '.join(shaky)
    return True, f'{len(st)} stream/3D items, {sum(mc.values())} 2D'


# ---------------------------------------------------------------- the database rows a scenario left (db-avatars)

# e2e's db-avatars dumps (db-NAME.sql: the rows of each character the client created, UI-01) compared row by row with
# the stored runs' dumps of the same name; the server's wall-clock columns are left out (a run's login time, not the
# client's: the three stored ui_charcreate runs differ only in last_login)
DB_DUMP_RE = re.compile(r'db-[A-Za-z0-9_-]+\.sql')
DB_WALL_CLOCK = ('last_login', 'last_logout', 'last_logout_t')


def _sql_values(s, i):
    """The tuples of one INSERT's VALUES from S[i:] (strings with backslash escapes, NULL as None): (rows, end)."""
    rows, row, n = [], None, len(s)
    while i < n:
        ch = s[i]
        if ch == '(':
            row, i = [], i + 1
            continue
        if ch == ')':
            rows.append(tuple(row))
            row, i = None, i + 1
            continue
        if ch == ';' and row is None:
            return rows, i + 1
        if ch in ', \t\r\n':
            i += 1
            continue
        if ch == "'":
            j, buf = i + 1, []
            while j < n and s[j] != "'":
                if s[j] == '\\' and j + 1 < n:
                    j += 1
                buf.append(s[j])
                j += 1
            row.append(''.join(buf))
            i = j + 1
            continue
        m = re.compile(r'[^,)\s]+').match(s, i)
        tok = m.group(0)
        row.append(None if tok.upper() == 'NULL' else tok)
        i = m.end()
    return rows, i


def sql_dump_rows(path):
    """{table: sorted [((column, value), ...)]} of a db-avatars dump's INSERTs, DB_WALL_CLOCK columns left out."""
    s = open(path, encoding='utf-8', errors='replace').read()
    out = {}
    for m in re.finditer(r'INSERT INTO `([^`]+)` \(([^)]*)\) VALUES ', s):
        cols = [c.strip(' `') for c in m.group(2).split(',')]
        rows, _ = _sql_values(s, m.end())
        out.setdefault(m.group(1), []).extend(
            tuple((c, v) for c, v in zip(cols, r) if c not in DB_WALL_CLOCK) for r in rows)
    return {t: sorted(rs, key=repr) for t, rs in out.items()}


def _db_first_diff(a, b):
    """The first difference of two sql_dump_rows readings, as text; None when equal."""
    for t in sorted(set(a) | set(b)):
        ra, rb = a.get(t, []), b.get(t, [])
        if len(ra) != len(rb):
            return f'{t}: {len(ra)} rows, stored {len(rb)}'
        for x, y in zip(ra, rb):
            if x != y:
                dx, dy = dict(x), dict(y)
                c = next(c for c in list(dx) + list(dy) if dx.get(c) != dy.get(c))
                return f'{t}.{c} {dx.get(c)}, stored {dy.get(c)}'
    return None


def db_dump_verdict(mine, stored):
    """(ok, text) for MINE {db-NAME.sql: path} against the stored runs' [{db-NAME.sql: path}]: ok None when no
    stored run has a dump; False when the run lacks one the stored runs have or its rows equal no stored run's."""
    names = sorted(set().union(*stored)) if stored else []
    if not names:
        return None, 'no database dump stored'
    texts, bad = [], False
    for f in names:
        theirs = [sql_dump_rows(st[f]) for st in stored if f in st]
        if f not in mine:
            bad = True
            texts.append(f'{f} not in the run ({len(theirs)} stored)')
            continue
        own = sql_dump_rows(mine[f])
        if any(own == t for t in theirs):
            texts.append(f'{f} the same ({sum(len(r) for r in own.values())} rows in {len(own)} tables, '
                         f'{"/".join(DB_WALL_CLOCK)} left out)')
        else:
            bad = True
            texts.append(f'{f} {_db_first_diff(own, theirs[0])} (equal to none of the {len(theirs)} stored)')
    return not bad, '; '.join(texts)


def db_dumps_in(d):
    """{db-NAME.sql: path} of folder D."""
    return {f: os.path.join(d, f) for f in sorted(os.listdir(d)) if DB_DUMP_RE.fullmatch(f)} if os.path.isdir(d) \
        else {}


# ---------------------------------------------------------------- inputs: what a second device needs to repeat a run

INPUTS = 'inputs'
INPUTS_MANIFEST = 'inputs/manifest.json'
INPUT_SETS = ('captures', 'records', 'db', 'conversations', 'positions')
# per-file fields of a hand-described input that `inputs --write` carries over from the manifest it rewrites (it
# computes the rest from the files): inputs/positions/ (the live flights through the retired C# proxy: recorded, the
# proxy and mode, what the file holds)
KEPT_FIELDS = {'positions': ('recorded', 'proxy', 'mode', 'holds')}
# antprox /REPLAY's ids (antreplay's RecordingLibrary.Number: one entry per avatar of each recording under
# /RECORDINGS:, ordered by the avatar's login date). 'scenario': a scenario's comment names the id with the recording;
# 'rule': the date order (all five EA recordings are 2004, before the Net-7 ones), not observed in a log.
REPLAY_IDS = {
    'ea/alex3': ([1], 'scenario'),
    'session_2026-10-19_023139': ([6], 'rule'),
    'session_2026-10-19_115352': ([7], 'scenario'),
    'session_2026-10-21_111654': ([8, 9], 'scenario'),
    'csharp/session_2026-10-21_174700': ([10], 'scenario'),
    'ea/alex7': ([], 'rule: one of 2..5'),
    'ea/capture_1': ([], 'rule: one of 2..5'),
    'ea/capture_2': ([], 'rule: one of 2..5'),
    'ea/capture_3': ([], 'rule: one of 2..5'),
}
DB_ACCOUNT = 1                  # the test account (admin) whose row and avatars are the database state


def set_hash(entries):
    """The identity of a set of files: SHA-256 over sorted 'relative path TAB sha256' lines."""
    return hashlib.sha256(''.join(f'{p}\t{h}\n' for p, h in sorted(entries)).encode()).hexdigest()


def folder_files(top):
    """{path relative to top with '/': absolute path} of every file under top."""
    out = {}
    for d, dirs, files in os.walk(top):
        dirs.sort()
        for f in files:
            p = os.path.join(d, f)
            out[os.path.relpath(p, top).replace('\\', '/')] = p
    return out


def folder_set_hash(top):
    return set_hash((rel, sha256_file(p)) for rel, p in folder_files(top).items())


def scenario_refs():
    """What the scenarios (and gadgets.txt) name: ({replay id: [scenario]}, {record folder 'HHMMSS-record':
    [scenario]})."""
    import e2e
    import re
    plays, records = {}, {}
    for f in sorted(os.listdir(e2e.SCN)):
        if not f.endswith('.scn') and f != 'gadgets.txt':
            continue
        with open(os.path.join(e2e.SCN, f), encoding='utf-8') as fh:
            text = fh.read()
        name = f[:-4] if f.endswith('.scn') else f
        for m in sorted(set(re.findall(r"^text '/play (\d+)'", text, re.M))):
            plays.setdefault(int(m), []).append(name)
        for m in sorted(set(re.findall(r'(\d{6})-record', text))):
            records.setdefault(m, []).append(name)
    return plays, records


def build_inputs_manifest(store):
    top = os.path.join(store, INPUTS)
    plays, records = scenario_refs()
    try:
        old = read_json(os.path.join(store, INPUTS_MANIFEST)).get('files', {})
    except (OSError, ValueError, AttributeError):
        old = {}
    files, sets = {}, {}
    for rel, p in sorted(folder_files(top).items()):
        if rel == 'manifest.json':
            continue
        e = {'sha256': sha256_file(p), 'bytes': os.path.getsize(p)}
        parts = rel.split('/')
        if parts[0] == 'captures' and rel.endswith('.pcapng'):
            key = rel[len('captures/'):-len('.pcapng')]
            ids, src = REPLAY_IDS.get(key, ([], 'unknown'))
            e.update(replay_ids=ids, replay_ids_from=src,
                     scenarios=sorted({s for i in ids for s in plays.get(i, [])}))
        elif parts[0] == 'records' and len(parts) == 3:
            e['scenarios'] = records.get(parts[1].split('-')[-1], [])
        elif parts[0] == 'conversations' and rel.endswith('.conv'):
            e['scenarios'] = [parts[-1][:-len('.conv')]]       # live/NAME's recorded sector (test-server.md 12)
        elif parts[0] in KEPT_FIELDS:
            prev = old.get(rel)
            if isinstance(prev, dict):
                e.update({k: prev[k] for k in KEPT_FIELDS[parts[0]] if k in prev})
        files[rel] = e
    for s in INPUT_SETS:
        mine = {r: e for r, e in files.items() if r.startswith(s + '/')}
        sets[s] = {'files': len(mine), 'bytes': sum(e['bytes'] for e in mine.values()),
                   'sha256': set_hash((r[len(s) + 1:], e['sha256']) for r, e in mine.items())}
    return {'schema': SCHEMA,
            'rule': "files: every file under inputs/ but this one; sets.<set>.sha256: SHA-256 over sorted 'path TAB "
                    "sha256' lines, paths relative to the set's folder (captures' is the recordings folder's identity "
                    "a replay run's manifest records)",
            'sets': sets, 'files': files}


def check_inputs(store):
    """(manifest or None, {set: [problem]})."""
    path = os.path.join(store, INPUTS_MANIFEST)
    try:
        man = read_json(path)
    except (OSError, ValueError) as e:
        return None, {'manifest': [f'{INPUTS_MANIFEST} unreadable ({e})']}
    probs = {s: [] for s in INPUT_SETS}
    have = folder_files(os.path.join(store, INPUTS))
    for rel, info in sorted(man.get('files', {}).items()):
        s = rel.split('/')[0]
        p = have.get(rel)
        if p is None:
            probs.setdefault(s, []).append(f'{rel}: missing')
        elif sha256_file(p) != info['sha256']:
            probs.setdefault(s, []).append(f'{rel}: a Git LFS pointer, not the file: run git lfs pull'
                                           if is_lfs_pointer(p) else f'{rel}: SHA-256 differs from the manifest')
    for rel in sorted(have):
        if rel != 'manifest.json' and rel not in man.get('files', {}):
            probs.setdefault(rel.split('/')[0], []).append(f'{rel}: not in the manifest')
    return man, probs


def report_inputs(store):
    """Prints one line per input set; returns the number of sets with problems."""
    man, probs = check_inputs(store)
    bad = 0
    for s, ps in probs.items():
        info = (man or {}).get('sets', {}).get(s, {})
        print(f'inputs/{s}: {info.get("files", 0)} files, {info.get("bytes", 0) / 1e6:.1f} MB '
              + ('ok' if not ps else f'{len(ps)} problems'))
        for p in ps[:20]:
            print('    ' + p)
        bad += bool(ps)
    return bad


def db_state_files(store):
    """The database state's restore scripts in apply order: inputs/db/account*.sql, then avatar*.sql."""
    d = os.path.join(store, INPUTS, 'db')
    if not os.path.isdir(d):
        return []
    names = sorted(f for f in os.listdir(d) if f.endswith('.sql'))
    return [os.path.join(d, f) for f in names if f.startswith('account')] + \
        [os.path.join(d, f) for f in names if f.startswith('avatar')]


def scripts_hash(files):
    """One hash over {inputs path: sha256} (the restore scripts as applied, in order)."""
    return hashlib.sha256(''.join(f'{k} {v}\n' for k, v in files.items()).encode()).hexdigest()


def db_apply(store, log=print, restart=None, scripts=True):
    """Puts the store's database state into the local Net-7 database: in place through the control port, or with
    RESTART (True: always; None: e2e's default, ENB_NET7_RESTART) Net7.exe stopped and started again around it
    (e2e.db_restore). SCRIPTS False: no scripts, only the restart. Returns {'files': {inputs path: sha256},
    'ready': bool, 'server': {restore, seconds, db_scripts, status, control_port}}, or None when the store has no
    state to apply."""
    import e2e
    paths = db_state_files(store) if scripts else []
    if scripts and not paths:
        return None
    info = {}
    ok = e2e.db_restore(paths, machine.get('net7_bin'), log, tag='baseline: db', restart=restart, info=info)
    files = {os.path.relpath(p, store).replace('\\', '/'): sha256_file(p) for p in paths}
    return {'files': files, 'ready': ok,
            'server': {'restore': info.get('restore'), 'seconds': info.get('seconds'),
                       'db_scripts': scripts_hash(files) if files else None, 'status': info.get('status'),
                       'control_port': info.get('control_port'), 'failed': info.get('failed') and
                       os.path.relpath(info['failed'], store).replace('\\', '/')}}


def inputs_cmd(args):
    import e2e
    store = store_root(args)
    top = os.path.join(store, INPUTS)
    if args.save_db:
        d = os.path.join(top, 'db')
        print('baseline: ' + e2e.db_account_snapshot(DB_ACCOUNT, d))
        for av in e2e.db_account_avatars(DB_ACCOUNT):
            print('baseline: ' + e2e.db_snapshot(av, d, e2e.DB_AVATAR_TABLES))
    if args.save_db or args.write:
        man = build_inputs_manifest(store)
        write_json(os.path.join(store, INPUTS_MANIFEST), man)
        print(f'baseline: wrote {INPUTS_MANIFEST}: ' + ', '.join(f'{s} {v["files"]} files' for s, v in man['sets'].items()))
    if args.apply_db:
        r = db_apply(store, lambda m: print(m, flush=True))
        if r is None:
            print('baseline: no inputs/db/*.sql in the store')
            return 1
        if not r['ready']:
            return 1
    bad = report_inputs(store)
    if args.names:                      # list the named sets' files
        man = read_json(os.path.join(store, INPUTS_MANIFEST))
        for rel, e in man['files'].items():
            if rel.split('/')[0] in args.names:
                extra = (f' replay {e["replay_ids"]}' if 'replay_ids' in e else '') + \
                    (f' used by {", ".join(e["scenarios"])}' if e.get('scenarios') else '')
                print(f'  {rel}  {e["bytes"]}{extra}')
    return 1 if bad else 0


# ---------------------------------------------------------------- tools/antprox: the proxy pair the harness runs

TOOLS = 'tools/antprox'
TOOLS_MANIFEST = 'tools/antprox/manifest.json'


def tool_entry(src, dest):
    """The manifest row of DEST, a copy of SRC: version, SHA-256, size, where it came from and that repo's commit."""
    version = None
    if os.path.basename(dest).lower().startswith('antprox'):
        try:
            r = subprocess.run([dest, '/DESCRIBE'], capture_output=True, text=True, timeout=20)
            version = json.loads(r.stdout).get('version')
        except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
            pass
    version = version or exe_version(dest)
    repo = commit = None
    try:
        g = subprocess.run(['git', '-C', os.path.dirname(os.path.abspath(src)), 'rev-parse', '--show-toplevel',
                            'HEAD'], capture_output=True, text=True)
        if g.returncode == 0:
            repo, commit = g.stdout.split()[:2]
    except OSError:
        pass
    return {'version': version, 'sha256': sha256_file(dest), 'bytes': os.path.getsize(dest),
            'copied_from': os.path.abspath(src), 'repo': repo and os.path.basename(os.path.normpath(repo)),
            'repo_head_when_copied': commit}


def check_tools(store):
    """[problem] of tools/antprox against its manifest (none when the store has no such folder)."""
    top = os.path.join(store, TOOLS)
    if not os.path.isdir(top):
        return []
    try:
        man = read_json(os.path.join(store, TOOLS_MANIFEST))
    except (OSError, ValueError) as e:
        return [f'{TOOLS_MANIFEST} unreadable ({e})']
    probs = []
    for f, info in sorted(man.get('files', {}).items()):
        p = os.path.join(top, f)
        if not os.path.isfile(p):
            probs.append(f'{f}: missing')
        elif sha256_file(p) != info['sha256']:
            probs.append(f'{f}: a Git LFS pointer, not the file: run git lfs pull' if is_lfs_pointer(p)
                         else f'{f}: SHA-256 differs from the manifest')
    for f in sorted(os.listdir(top)):
        if f != 'manifest.json' and f not in man.get('files', {}):
            probs.append(f'{f}: not in the manifest')
    return probs


def report_tools(store):
    if not os.path.isdir(os.path.join(store, TOOLS)):
        return 0
    probs = check_tools(store)
    n = len(os.listdir(os.path.join(store, TOOLS))) - 1
    print(f'{TOOLS}: {n} files ' + ('ok' if not probs else f'{len(probs)} problems'))
    for p in probs[:20]:
        print('    ' + p)
    return int(bool(probs))


def tools_cmd(args):
    """tools [--add EXE...]: copy each EXE into tools/antprox and record it in the manifest; then check."""
    store = store_root(args)
    top = os.path.join(store, TOOLS)
    if args.add:
        os.makedirs(top, exist_ok=True)
        mpath = os.path.join(store, TOOLS_MANIFEST)
        man = read_json(mpath) if os.path.isfile(mpath) else {
            'schema': SCHEMA, 'rule': 'the proxy executables the harness runs (machine.py antprox_dir); each file '
                                      'with its version, SHA-256, size, the path it was copied from and that '
                                      "repository's HEAD at the copy", 'files': {}}
        for src in args.add:
            dest = os.path.join(top, os.path.basename(src))
            if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(dest)):
                shutil.copy2(src, dest)
            man['files'][os.path.basename(src)] = tool_entry(src, dest)
            print(f'baseline: {TOOLS}/{os.path.basename(src)} {man["files"][os.path.basename(src)]["sha256"][:16]}')
        write_json(mpath, man)
    return 1 if report_tools(store) else 0


# ---------------------------------------------------------------- verify, list

def scenario_dirs(store):
    """[(client, env, scenario, folder)] of the store."""
    out = []
    runs = os.path.join(store, 'runs')
    for c in sorted(os.listdir(runs)) if os.path.isdir(runs) else []:
        for e in sorted(os.listdir(os.path.join(runs, c))):
            for s in sorted(os.listdir(os.path.join(runs, c, e))):
                d = os.path.join(runs, c, e, s)
                if os.path.isdir(d):
                    out.append((c, e, s, d))
    return out


def check_run_folder(run_dir):
    """Problems of one stored run folder against its manifest: [text]."""
    probs = []
    try:
        man = read_json(os.path.join(run_dir, 'manifest.json'))
    except (OSError, ValueError) as e:
        return [f'manifest.json unreadable ({e})']
    files = man.get('files') or {}
    for f, info in sorted(files.items()):
        p = os.path.join(run_dir, f)
        if not os.path.isfile(p):
            probs.append(f'{f}: missing')
        elif sha256_file(p) != info['sha256']:
            probs.append(f'{f}: a Git LFS pointer, not the file: run git lfs pull' if is_lfs_pointer(p)
                         else f'{f}: SHA-256 differs from the manifest (corrupt or changed)')
    for f in sorted(os.listdir(run_dir)):
        if f != 'manifest.json' and f not in files:
            probs.append(f'{f}: not in the manifest')
    return probs


def verify_store(args):
    store = store_root(args)
    if not os.path.isdir(os.path.join(store, 'runs')):
        print(f'baseline: no runs/ in {store}')
        return 1
    in_bad = 0
    if not args.names and os.path.isfile(os.path.join(store, INPUTS_MANIFEST)):
        in_bad = report_inputs(store)
    if not args.names:
        in_bad += report_tools(store)
    bad, n_runs, n_files = in_bad, 0, 0
    for c, e, s, d in scenario_dirs(store):
        if args.names and s not in args.names:
            continue
        runs = stored_runs(d)
        probs = []
        for r in runs:
            n_runs += 1
            n_files += len(read_json(os.path.join(d, r, 'manifest.json')).get('files', {}))
            probs += [f'{r}/{p}' for p in check_run_folder(os.path.join(d, r))]
        if is_det_folder(d):
            x = os.path.join(d, EXACT_FILE)
            data = read_json(x) if os.path.isfile(x) else None
            if data is None:
                probs.append(f'{EXACT_FILE} missing')
            else:
                if data.get('runs') != runs:
                    probs.append(f'{EXACT_FILE} covers {data.get("runs")}, the stored runs are {runs}')
                probs += [f'{EXACT_FILE}: {p["a"]} vs {p["b"]}: {n} differs' for p in data['pairs']
                          for n, v in p['scenarios'].items() if not v['same']]
        elif not os.path.isfile(os.path.join(d, 'noise.json')):
            probs.append('noise.json missing')
        else:
            nz = read_json(os.path.join(d, 'noise.json'))
            if nz.get('runs') != runs:
                probs.append(f'noise.json covers {nz.get("runs")}, the stored runs are {runs}')
        mark = replaced_mark(d)
        if mark and mark[0] is None:
            probs.append(mark[1])
        elif mark and not any((c2, e2, s2) == (mark[0], e, s) and c2 != c for c2, e2, s2, _d in scenario_dirs(store)):
            probs.append(f'{REPLACED_FILE}: this store has no {mark[0]}/{e}/{s}')
        print(f'{c}/{e}/{s}: {len(runs)} runs ' + ('ok' if not probs else f'{len(probs)} problems'))
        for p in probs[:20]:
            print('    ' + p)
        bad += bool(probs)
    print(f'baseline verify: {n_runs} runs, {n_files} files; ' + ('all match' if not bad else
                                                                  f'{bad} scenarios or input sets with problems'))
    return 1 if bad else 0


def _is_session(d):
    """An e2e session folder: its own e2e.log or result-*.json."""
    return os.path.isfile(os.path.join(d, 'e2e.log')) or any(
        f.startswith('result-') and f.endswith('.json') for f in os.listdir(d))


def out_sessions(top, out=print):
    """An e2e --out folder -> its newest run's session folders, oldest first; a session folder (or anything not a
    folder) -> [top]. The sessions are the subfolders <YYYYmmdd-HHMMSS>-<tag> with an e2e.log (e2e names them by
    its STAMP, so their names sort by start). A run is one session, plus one for the rest after each failure
    (e2e.run_all), so its sessions' scenarios do not repeat: walking from the newest, a session that holds a
    scenario a newer one already holds belongs to an earlier run into the same --out; those are named and left out,
    as are sessions without a result older than the run's first."""
    if not os.path.isdir(top) or _is_session(top):
        return [top]
    import e2e
    subs = sorted(os.path.join(top, f) for f in os.listdir(top)
                  if os.path.isfile(os.path.join(top, f, 'e2e.log')))
    if not subs:
        return [top]
    run, seen = [], set()
    for k in range(len(subs) - 1, -1, -1):
        names = set(e2e.run_results([subs[k]]))
        if names & seen:
            old = subs[:k + 1]
            out(f'baseline: {top}: {len(old)} older session folder(s) of an earlier run left out '
                f'({", ".join(os.path.basename(s) for s in old)}; repeat {", ".join(sorted(names & seen))}); '
                'give one as --run to compare it')
            break
        seen |= names
        run.insert(0, subs[k])
    while len(run) > 1 and not e2e.run_results([run[0]]):
        run.pop(0)
    if len(run) > 1 or run[0] != top:
        out(f'baseline: {top}: an e2e --out folder: {len(run)} session(s) '
            + ', '.join(f'{os.path.basename(s)} ({len(e2e.run_results([s]))} results)' for s in run))
    return run


def _same_dir(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _run_input(run):
    """RUN -> (e2e run folders, a stored manifest or None). An e2e --out folder stands for its newest run's session
    folders (out_sessions)."""
    import e2e
    if os.path.basename(run) == 'manifest.json' or os.path.isfile(os.path.join(run, 'manifest.json')):
        d = os.path.dirname(run) if run.endswith('manifest.json') else run
        return [d], read_json(os.path.join(d, 'manifest.json'))
    dirs = []
    for d in e2e.run_dirs(run):
        dirs += [s for s in out_sessions(d) if s not in dirs]
    return dirs, None


# The top-level folders the client build is linked from (build.py: app plus the EA-derived and E&B libraries,
# programs/client, the stand-ins): a commit to any of them after an exe's link makes that exe stale
CLIENT_SOURCES = ('app', 'binkmovie', 'libs', 'programs', 'stubs', 'ww3d2', 'wwaudio', 'wwdebug', 'wwlib', 'wwmath',
                  'wwsaveload', 'wwshade')
_EXE_RE = re.compile(r'; exe (.+?), instance ')


def run_exe(dirs):
    """The client exe an e2e run started, from its e2e.log's session line -> (path, retail) or (None, False)."""
    for d in dirs:
        p = os.path.join(d, 'e2e.log')
        if not os.path.isfile(p):
            continue
        with open(p, encoding='utf-8', errors='replace') as f:
            head = list(itertools.islice(f, 40))
        for ln in head:
            m = _EXE_RE.search(ln)
            if m:
                retail = any('(the retail client)' in x for x in head)
                return m.group(1), retail
    return None, False


def pe_link_time(path):
    """PATH's link time -> (epoch seconds, 'pe' | 'mtime'): the PE header's TimeDateStamp, else the file's mtime."""
    with open(path, 'rb') as f:
        head = f.read(4096)
    if head[:2] == b'MZ' and len(head) >= 0x40:
        off = struct.unpack_from('<I', head, 0x3C)[0]
        if off + 12 <= len(head) and head[off:off + 4] == b'PE\0\0':
            t = struct.unpack_from('<I', head, off + 8)[0]
            if t:
                return t, 'pe'
    return int(os.path.getmtime(path)), 'mtime'


def source_commit_times(root=None):
    """Commit times (newest first) of every commit touching CLIENT_SOURCES in the reconstruction's checkout."""
    root = root or machine.get('enb_root')
    r = subprocess.run(['git', 'log', '--format=%ct', 'HEAD', '--'] + list(CLIENT_SOURCES), cwd=root,
                       capture_output=True, text=True)
    return [int(x) for x in r.stdout.split()] if r.returncode == 0 else []


def _when(t):
    return datetime.datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S')


def stored_client_dlls(scen_dir):
    """The DLLs a stored client ran beside its exe (its newest run's manifest client.dlls; [] for none or a manifest
    from before they were recorded), name order."""
    runs = stored_runs(scen_dir)
    if not runs:
        return []
    man = read_json(os.path.join(scen_dir, runs[-1], 'manifest.json'))
    return sorted((man.get('client') or {}).get('dlls') or [], key=lambda d: d['file'].lower())


def build_guard(exe, retail, allow_stale, times=None, out=print, run_dlls=None):
    """verify --run's staleness guard for a run of our build: prints the exe's link time and SHA-256 and, when the
    tree's client sources have a commit newer than the link, a first line 'STALE BUILD: ...'; with run_dlls (the DLLs
    the run laid from beside the exe, run_exe_dlls), also the DLLs beside the exe now, and 'STALE BUILD: ...' when
    they are not the ones the run used. Returns True when verify may go on (retail, fresh, or --allow-stale)."""
    if retail:
        if exe and os.path.isfile(exe):
            t, how = pe_link_time(exe)
            out(f'exe: {exe} (retail), linked {_when(t)} ({how}), sha256 {sha256_file(exe)}')
        return True
    if not exe:
        out('exe: not named in the run (no e2e.log session line): build age not checked')
        return True
    if not os.path.isfile(exe):
        out(f'STALE BUILD: exe {exe} not found: link time unknown')
        return bool(allow_stale)
    t, how = pe_link_time(exe)
    times = source_commit_times() if times is None else times
    newer = [c for c in times if c > t]
    if newer:
        out(f'STALE BUILD: exe linked {_when(t)}, sources changed {_when(max(newer))} ({len(newer)} commits since)')
    moved = False
    if run_dlls is not None:
        import clientrun
        now = clientrun.exe_dll_record(exe)
        moved = dlls_key(now) != dlls_key(run_dlls)
        if moved:
            out(f'STALE BUILD: the DLLs beside the exe are not the run\'s: now {dlls_text(now)}; the run laid '
                f'{dlls_text(run_dlls)}')
    out(f'exe: {exe}, linked {_when(t)} ({how}), sha256 {sha256_file(exe)}'
        + (f'; newest source commit {_when(times[0])}' if times else '')
        + (f'; DLLs {dlls_text(run_dlls)}' if run_dlls else ''))
    return (not newer and not moved) or bool(allow_stale)


def det_session(dirs):
    """Whether every session of an e2e run was on the virtual clock (e2e.log's note, or a native client's
    detclock.json: e2e writes the note for the proxies only)."""
    return bool(dirs) and all(session_note(d, 'D3D8SHOT_CLOCK=virtual') or native_clock(d) for d in dirs)


def verify_run(args):
    import e2e
    store = store_root(args)
    dirs, man = _run_input(args.run)
    if man is None:                     # an e2e run: its exe's age (a stored run's build is not checked)
        exe, retail = run_exe(dirs)
        if not build_guard(exe, retail, getattr(args, 'allow_stale', False), run_dlls=run_exe_dlls(dirs)):
            return 2
        args.guarded = True             # verify_exact_run, if it goes on there, does not guard again
    client = verify_client(args.client, man)
    env = args.env or (man and man['env'])
    found = [(c, e, s, d) for c, e, s, d in scenario_dirs(store)
             if (not client or c == client) and (not env or e == env)]
    oracle = oracle_only(found, client)
    if found and not oracle:
        print(f'baseline: {no_baseline(client)}')
        return 1
    if any(is_det_folder(d) for _c, _e, _s, d in oracle):
        # exact runs have no spread to judge by: a --det run is compared exactly, another is not comparable
        if man.get('method') == 'det' if man is not None else det_session(dirs):
            print('baseline: a --det store: comparing exactly (verify --exact)')
            return verify_exact_run(args)
        print(f'baseline: NOT COMPARABLE: {args.run} was not run under --det, and the stored runs were')
        return 3
    results, packets, shots = e2e.run_results(dirs), e2e.run_packets(dirs), indexed_shots(dirs)
    front_notice(results, 'baseline verify --run: ')
    observer_notice(results, 'baseline verify --run: ')
    draw_proxy_notice(results, 'baseline verify --run: ')
    for d in dirs:                      # a stored run's packets.json is the same reading, kept
        if os.path.isfile(os.path.join(d, 'packets.json')):
            packets.update(read_json(os.path.join(d, 'packets.json')))
    names = [n for n in results if not args.names or n in args.names]
    if not names:
        print(f'baseline: no result-*.json in {args.run}')
        return 1
    sessions = _session_orders(dirs, man)
    order = [n for o in sessions for n in o]
    mine_audio = {cut: {} for cut in AUDIO_CUTS}      # the run's audio cut as the stored runs were cut
    if man is not None:                 # a stored run: its audio-NAME.json files, as they were cut
        for en in (man.get('scenarios') or [dict(man, name=man.get('scenario'))]):
            if en.get('audio'):
                for cut in AUDIO_CUTS:
                    mine_audio[cut][en['name']] = read_json(os.path.join(dirs[0], en['audio']))
    else:
        for d in dirs:                  # the results read from this folder (its 'out' may name where it ran)
            here = [(n, results[n]) for n in e2e.run_results([d]) if n in results]
            here.sort(key=lambda nr: order.index(nr[0]) if nr[0] in order else 1 << 20)
            for cut in AUDIO_CUTS:
                mine_audio[cut].update(session_audio(d, here, cut)[0])
    unstable = 0
    holders = oracle_only([(c, e, s, d, dir_scenarios(d)) for c, e, s, d in scenario_dirs(store)
                           if (not client or c == client) and (not env or e == env)], client)
    bad, apart, used = 0, 0, set()
    audio_tally = {}
    self_dir = dirs[0] if man is not None else None   # a stored run: left out of its own comparison
    left_out = 0
    for name in names:
        # a set folder when --set names it; else a run of several scenarios prefers a set that ran this one, and a
        # run of one scenario the scenario's own folder
        cands = [h for h in holders if name in h[4] and (not args.set or h[2] == args.set)]
        if not args.set and len(cands) > 1:
            pref = [h for h in cands if (len(h[4]) > 1) == (len(results) > 1)]
            cands = pref or cands
        if len(cands) != 1:
            print(f'{name}: DIFF ' + (no_baseline(client) if not cands else
                                      f'{len(cands)} baselines ({", ".join(h[0] + "/" + h[1] + "/" + h[2] for h in cands)})'
                                      ': give --client, --env or --set'))
            bad += 1
            continue
        replaced = replaced_by(cands[0][3])
        if replaced:
            print(f'{name}: NOT COMPARABLE no reference any more: {replaced}  [{"/".join(cands[0][:3])}]')
            bad += 1
            used.add(cands[0][:3])
            continue
        c, e, s, d, held = cands[0]
        superseded = []
        ents = run_entries(d, name, superseded)
        nz = read_json(os.path.join(d, 'noise.json'))
        nzs = nz['scenarios'].get(name, {}) if 'set' in nz else nz
        # retail against retail (a stored run's manifest.json given as RUN): the run is left out of the runs it is
        # compared with and its noise is measured over the others alone (scenario_noise, noise.json's rule); kept,
        # it would be its own best match and widen its own noise
        own = [en for en in ents if self_dir is not None and _same_dir(en['dir'], self_dir)]
        if own:
            ents = [en for en in ents if en not in own]
            if not ents:
                print(f'{name}: DIFF no other stored run to compare with (the run itself is left out)'
                      f'  [{c}/{e}/{s}]')
                bad += 1
                continue
            nzs = scenario_noise(ents)
            left_out += 1
        what, notes, hard = [], [], []     # hard: differences no scenario order explains (the verdict, a shot)
        shaky = []                          # differences the stored retail runs share among themselves
        v = e2e.verdict(results[name])
        stored_v = sorted({en['verdict'] for en in ents})
        if v not in stored_v:
            hard.append(f'verdict {v}, stored {"/".join(stored_v)}')
        mine = packets.get(name, [])
        p_ok, p_text = packet_verdict(mine, [(en['run'], en['packets']) for en in ents])
        if p_ok is False:
            what.append(p_text)
        elif p_ok == RETAIL_UNSTABLE:
            shaky.append(p_text)
        stored_order = ents[-1]['order'] if ents else []
        used.add((c, e, s))
        if len(held) > 1 or len(order) > 1:
            mine_s = next((o for o in sessions if name in o), None)
            before_mine = mine_s[:mine_s.index(name)] if mine_s else None
            before_theirs = stored_order[:stored_order.index(name)] if name in stored_order else None
            fresh = mine_s is not None and mine_s is not sessions[0]
            prev_mine = before_mine[-1] if before_mine else None
            prev_theirs = before_theirs[-1] if before_theirs else None
            if prev_mine != prev_theirs:
                notes.append(f'run after {prev_mine or "the login"}' + (' (a fresh session)' if fresh else '')
                             + f', stored after {prev_theirs or "the login"} (scenario order differs)')
            elif before_mine != before_theirs:
                notes.append(f'run after {prev_mine} in a fresh session from {mine_s[0]}, stored after it in one '
                             f'from {stored_order[0] if stored_order else "?"} (scenario order differs)' if fresh else
                             f'run after {prev_mine} as stored, earlier scenarios differ (scenario order differs)')
        stored_shots, stored_logs = {}, {}
        for en in ents:
            for key, f in en['shots']:
                stored_shots.setdefault(key, []).append(os.path.join(en['dir'], f))
            for key, f in en['drawlogs']:
                stored_logs.setdefault(key, []).append(os.path.join(en['dir'], f))
        mine_shots = dict(shot_keys(shots.get(name, [])))
        logs_same, logs_none, logs_ms = 0, 0, 0
        for key in sorted(mine_shots):
            why = set()
            ok, text = drawlog_verdict(drawlog_path(mine_shots[key]), stored_logs.get(key, []),
                                       nzs.get('shots', {}).get(key, {}).get('drawlog'), why)
            if ok is None:
                logs_none += 1
            elif ok:
                logs_same += 1
                logs_ms += 'as a multiset' in text
            else:
                loo = drawlog_stability(stored_logs.get(key, []))
                if drawlog_unstable(why, loo):  # retail's own runs fail the same way, leave one out
                    shaky.append(f'draw log {key}: {text} (and {len(loo)} of the {len(stored_logs[key])} stored runs '
                                 f'against the others, leave one out, for {", ".join(sorted(why))}: {loo[0][0]}: '
                                 f'{loo[0][1][:160]})')
                else:
                    what.append(f'draw log {key}: {text}' + (
                        f' (the stored runs, leave one out, differ only in {", ".join(sorted(set().union(*(w for _, _, w in loo))))})'
                        if loo else ''))
        within = 0
        for key in sorted(set(stored_shots) | set(mine_shots)):
            if key not in mine_shots or key not in stored_shots:
                hard.append(f'shot {key} ' + ('not taken' if key not in mine_shots else 'not in the baseline'))
                continue
            ptrs = [p for p in stored_shots[key] if is_lfs_pointer(p)]
            if ptrs:
                what.append(f'shot {key}: stored file is a Git LFS pointer: run git lfs pull')
                continue
            best = min(e2e.shot_diff(mine_shots[key], p)['differ'] for p in stored_shots[key])
            limit = nzs.get('shots', {}).get(key, {}).get('max_differ', 0)
            if best > limit:
                what.append(f'shot {key} {best} cells (noise max {limit})')
            else:
                within += 1
        stored_audio = [read_json(en['audio']) for en in ents if en.get('audio')]
        named = name_samples([mine_audio[audio_cut_stored(stored_audio)].get(name)] + stored_audio)
        a_ok, a_text = audio_verdict(named[0], named[1:], nzs.get('audio'))
        if getattr(args, 'audio_only', False):     # AU-01: the audio verdict alone, one line a scenario
            k = AUDIO_ONLY_WORD[a_ok]
            audio_tally[k] = audio_tally.get(k, 0) + 1
            print(f'{name}: AUDIO {k} {a_text}' + (f' ({"; ".join(notes)})' if notes else '')
                  + f'  [{c}/{e}/{s}, {len(ents)} runs]')
            continue
        if a_ok is False:
            what.append(f'audio {a_text}')
        elif a_ok == RETAIL_UNSTABLE:
            shaky.append(f'audio {a_text}')
        own_dir = next((x for x in dirs if os.path.isfile(os.path.join(x, f'result-{name}.json'))), None)
        d_ok, d_text = db_dump_verdict(db_dumps_in(own_dir) if own_dir else {},
                                       [db_dumps_in(en['dir']) for en in ents])
        if d_ok is False:
            hard.append(f'database {d_text}')
        line = f'{len(mine)} packets, shots {within} of {len(set(stored_shots) | set(mine_shots))} within noise'
        line += (f', draw logs {logs_same} of {len(mine_shots)} the same' + (f' ({logs_ms} as a multiset)' if logs_ms
                                                                            else '')
                 if logs_same or not logs_none else '') + \
            (f', no draw log stored for {logs_none}' if logs_none else '')
        line += f', audio the same ({a_text})' if a_ok is True else f', {a_text}'
        line += f', database {d_text}' if d_ok else ''
        # packets, shots, draw logs and audio carry state from the scenario before (texture address modes, draw
        # order, matrices: retail itself differs so): after another scenario than stored they are not comparable
        apart_here = bool(what or shaky) and not hard and bool(notes)
        # RETAIL-UNSTABLE (brief CS2, c2): the only differences are in audio streams / draw logs the stored retail
        # runs disagree on among themselves (leave one out): neither SAME nor DIFF, never a pass
        shaky_here = bool(shaky) and not (hard or what) and not apart_here
        if apart_here:
            head = 'NOT COMPARABLE (scenario order differs: compare a run in the stored order) ' + '; '.join(
                what + [f'{RETAIL_UNSTABLE}: {x}' for x in shaky])
        elif shaky_here:
            head = f'{RETAIL_UNSTABLE} ' + '; '.join(shaky)
        else:
            head = ('DIFF ' + '; '.join(hard + what + [f'also {RETAIL_UNSTABLE}: {x}' for x in shaky])
                    if hard or what else 'SAME ' + line)
        print(f'{name}: {head}' + (f' ({"; ".join(notes)})' if notes else '') + f'  [{c}/{e}/{s}, {len(ents)} runs'
              + (', the run itself left out' if own else '')
              + (f'; {len(superseded)} of an older {name}.scn left out' if superseded else '') + ']')
        bad += bool(hard or what) and not apart_here
        apart += apart_here
        unstable += shaky_here
    if getattr(args, 'audio_only', False):
        print('baseline verify --run --audio-only: ' + ', '.join(f'{audio_tally.get(k, 0)} {k}' for k in
                                                                 ('SAME', RETAIL_UNSTABLE, 'DIFF', 'NONE'))
              + (f', {bad} without a baseline' if bad else ''))
        return 1 if bad or audio_tally.get('DIFF') else 4 if audio_tally.get(RETAIL_UNSTABLE) else 0
    missed = skipped_scenarios(args, dirs, results, names, holders, used)
    print(f'baseline verify --run: {len(names) - bad - apart - unstable} of {len(names)} scenarios the same as the '
          'baseline'
          + (f', {unstable} {RETAIL_UNSTABLE} (differ only where the stored retail runs differ among themselves)'
             if unstable else '')
          + (f', {apart} not comparable (run after another scenario than stored)' if apart else '')
          + (f'; {missed} stored scenario(s) of the set not in the run (named above)' if missed else '')
          + (f'; a stored run: left out of its own comparison in {left_out}' if left_out else ''))
    return 1 if bad or (missed and args.set) else 4 if unstable else 3 if apart else 0


_SESSION_HEAD = re.compile(r' session of \d+: (.+?); exe ')


_PKT_REPLAY = re.compile(r'connection #\d+: (received|sent) (\S+)(.*)')
_PKT_BYTES = re.compile(r'(\d+) bytes')
_PKT_LIVE_UP = re.compile(r'Sending \[0x([0-9a-fA-F]+)\] via \w+ = received (\w+)$')
_PKT_LIVE_DOWN = re.compile(r'<SERVER TO CLIENT UDP> -+> ([0-9a-fA-F]+) \[([0-9a-fA-F]+)\].*= sent (\w+)$')


# the test server's message lines (tools/testserver/src/msglog.cpp): the line number, then either the message log's
# 'CONN <-|-> WHAT' (<- from the client) or antreplay's 'CONN: received|sent WHAT'; ' | HEX' is the payload
_PKT_TS_LINE = re.compile(r'(?:t=\d+ )?#(\d+) (.*)$')
_PKT_TS_PLAIN = re.compile(r'(\S+) (<-|->) (.*)$')
_PKT_TS_REPLAY = re.compile(r'(.*?connection #\d+): (received|sent) (.*)$')


def _testserver_parts(text):
    """(kind, CONN, WHAT, ' | ' or '', HEX) of a test server line (after its number), None for one that is no message."""
    head, bar, payload = text.partition(' | ')
    m = _PKT_TS_REPLAY.match(head)
    if m:
        conn, kind, what = m.groups()
    else:
        m = _PKT_TS_PLAIN.match(head)
        if not m:
            return None
        conn, arrow, what = m.groups()
        kind = 'received' if arrow == '<-' else 'sent'
    return kind, conn, what, bar, payload


def _testserver_item(text):
    """'received|sent CONN WHAT[ | HEX]' of a test server line (after its number), None for one that is no message."""
    parts = _testserver_parts(text)
    if parts is None:
        return None
    kind, conn, what, bar, payload = parts
    return f'{kind} {conn} {what}{bar}{payload}'


def _testserver_log(run_dir):
    """{line number: the rest of the line} of a run folder's testserver.log, addresses masked (logcmp.mask)."""
    path = os.path.join(run_dir, 'testserver.log')
    if not os.path.isfile(path):
        return {}
    found = (_PKT_TS_LINE.match(line) for line in logcmp.lines(path, False))
    return {int(m.group(1)): m.group(2) for m in found if m}


def exact_packets_dir(run_dir):
    """A run folder's events.log -> {scenario: ['received|sent NAME [BYTES]', ...]} in exact log order,
    without skipping keep-alives/time requests or reordering same-millisecond packets. A test server run's messages
    are 'received|sent CONN NAME ... [ | PAYLOAD]': events.log says which scenario each line number fell in, and
    testserver.log, where the run has it, what the line holds (with the lines written after e2e's last read)."""
    return {k: [item for _, item in v] for k, v in exact_packets_numbered(run_dir).items()}


def exact_packets_numbered(run_dir):
    """exact_packets_dir's lists with each message's test server line number: {scenario: [(number, item), ...]}, the
    number None for a message of another log (replay or live antprox lines carry none)."""
    out, cur = {}, None
    path = os.path.join(run_dir, 'events.log')
    if not os.path.isfile(path):
        return out
    server, seen, last = _testserver_log(run_dir), [], 0      # seen: (scenario, line number, its place)
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = re.match(r'\s*[\d.]+ (\S+)\s+(.*)', line)
            if not m:
                continue
            src, text = m.groups()
            if src == 'e2e' and text.startswith('scenario '):
                cur = text.split()[1]
                out.setdefault(cur, [])
            elif src == 'proxy' and cur and re.search(r': mark (\S+)', text) and text.split(': mark ')[1].split()[0] == cur:
                out[cur] = []
            elif src == 'antprox' and cur:
                mt = _PKT_TS_LINE.match(text) if text.startswith('t=') else None
                if mt:
                    number = int(mt.group(1))
                    last = max(last, number)
                    item = _testserver_item(server.get(number, mt.group(2)))
                    if item:
                        out[cur].append((number, item))
                    continue
                mc = _PKT_REPLAY.search(text)
                if mc:
                    kind, name, rest = mc.groups()
                    mb = _PKT_BYTES.search(rest)
                    if mb:
                        out[cur].append((None, f'{kind} {name} {mb.group(1)}'))
                        continue
                m1 = _PKT_LIVE_UP.search(text)
                if m1:
                    op, name = m1.groups()
                    out[cur].append((None, 'received ' + (name if name != 'OP_' else 'OP_' + op)))
                    continue
                m2 = _PKT_LIVE_DOWN.search(text)
                if m2:
                    op, length_hex, name = m2.groups()
                    tag = name if name != 'OP_' else 'OP_' + op
                    out[cur].append((None, f'sent {tag} {int(length_hex, 16)}'))
    if cur and last:
        out[cur] += [(n, item) for n, item in ((n, _testserver_item(server[n])) for n in sorted(server) if n > last)
                     if item]
    return out


# the server's record of a completed client key exchange: the global connection's (TCP) and a master or sector connection's (EA-UDP);
# the payload is what the client sent, its random session key under the server's RSA key
_KEY_LINE = re.compile(r'(?:\S+ -- |.*?connection #\d+: )(?:key exchange|handshake) done\b')


def exact_keys_dir(run_dir):
    """A test server run's folder -> {scenario: {'after': (the session's scenarios before it), 'keys': [(line number,
    'CONN -- key exchange done... | HEX'), ...]}}, {} without a testserver.log or an events.log. They are no received|sent
    lines, so exact_packets_dir does not hold them. A scenario's lines are those from its start to the next one's; the
    first one's hold the sign-in before it, the last one's what the server wrote after e2e's last read."""
    server, path = _testserver_log(run_dir), os.path.join(run_dir, 'events.log')
    if not server or not os.path.isfile(path):
        return {}
    starts, last = [], 0                                    # starts: (scenario, the last line number before it)
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = re.match(r'\s*[\d.]+ (\S+)\s+(.*)', line)
            if not m:
                continue
            src, text = m.groups()
            if src == 'e2e' and text.startswith('scenario '):
                starts.append((text.split()[1], last))
            elif src == 'antprox' and text.startswith('t='):
                mt = _PKT_TS_LINE.match(text)
                last = max(last, int(mt.group(1))) if mt else last
    lines = [(n, server[n]) for n in sorted(server) if _KEY_LINE.match(server[n])]
    out = {}
    for i, (name, start) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else float('inf')
        out[name] = {'after': tuple(n for n, _ in starts[:i]),
                     'keys': [(n, text) for n, text in lines if (start < n or i == 0) and n <= end]}
    return out


def scenario_keys(by_scenario, run_dir, name):
    """exact_keys_dir's value of one scenario; 'keys' None: a testserver.log whose lines fall in no known scenario (no
    events.log, or it does not name this one); None: no test server log at all."""
    found = by_scenario.get(name)
    if found is None and os.path.isfile(os.path.join(run_dir, 'testserver.log')):
        return {'after': (), 'keys': None}
    return found


def key_exchange_diff(ka, kb):
    """(difference or None, note or None) of one scenario's key exchanges in two runs (scenario_keys' values): number,
    order, connection and every byte the client sent. The client's random draws follow the session's virtual clock, so
    two sessions that did not run the same scenarios before this one may differ validly: equal exchanges are equal, others
    are NOT COMPARED, and the note says what differs."""
    if ka is None and kb is None:
        return None, None
    lost = [side for side, k in (('first', ka), ('second', kb)) if k is None or k['keys'] is None]
    if lost:
        return None, ('key exchanges: NOT COMPARED (no testserver.log or no events.log in '
                      + ('either run)' if len(lost) == 2 else f'the {lost[0]} run)'))
    a, b = ([text for _, text in k['keys']] for k in (ka, kb))
    diff = None
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            (hx, _, px), (hy, _, py) = x.partition(' | '), y.partition(' | ')
            what = (f'{hx}: {logcmp.byte_ranges(px, py)}' if hx == hy and px and py else
                    f'{hx} ({len(px) // 2} bytes) vs {hy} ({len(py) // 2} bytes)')
            diff = f'key exchanges {len(a)} vs {len(b)}: key {i}: {what}'
            break
    if diff is None and len(a) != len(b):
        n, side = min(len(a), len(b)), 'first' if len(a) > len(b) else 'second'
        more = (a if len(a) > len(b) else b)[n].partition(' | ')[0]
        diff = f'key exchanges {len(a)} vs {len(b)}: key {n}: {more} only in {side}'
    if diff and ka['after'] != kb['after']:
        return None, f'key exchanges: NOT COMPARED (the sessions ran other scenarios before this one; they differ: {diff})'
    if diff:
        return diff, None
    if any(' | ' not in x for x in a):
        return None, 'key exchanges: NOT COMPARED (the server logged no key bytes)'
    return None, f'{len(a)} key exchanges equal' if a else None


def _packet_pair_text(a, b):
    """Two differing messages: the payload's byte ranges when that is all that differs, else both, cut short."""
    ha, _, pa = a.partition(' | ')
    hb, _, pb = b.partition(' | ')
    if ha == hb and pa and pb:
        return f'{ha}: {logcmp.byte_ranges(pa, pb)}'
    return f'{a[:160]} vs {b[:160]}'


def packet_exact_diff(pa, pb):
    """First differing message between two packet lists, or None when equal."""
    for k, (a, b) in enumerate(zip(pa, pb)):
        if a != b:
            return f'packets {len(pa)} vs {len(pb)}: message {k}: {_packet_pair_text(a, b)}'
    if len(pa) != len(pb):
        n = min(len(pa), len(pb))
        msg, side = (pa[n], 'first') if len(pa) > n else (pb[n], 'second')
        return f'packets {len(pa)} vs {len(pb)}: message {n}: {msg[:160]} only in {side}'
    return None


def _load_run_exact(run_arg, cut=None):
    """Load an e2e or stored run using the shared loaders -> {'dirs', 'man', 'results', 'order', 'scenarios'}."""
    import e2e
    dirs, man = _run_input(run_arg)
    results = e2e.run_results(dirs)
    packets_1way = e2e.run_packets(dirs)
    packets_2way, keys = {}, {}
    for d in dirs:
        if os.path.isfile(os.path.join(d, 'packets.json')):
            packets_1way.update(read_json(os.path.join(d, 'packets.json')))
        if os.path.isfile(os.path.join(d, 'events.log')):
            packets_2way.update({k: v for k, v in exact_packets_dir(d).items() if k not in packets_2way or v})
        keys[d] = exact_keys_dir(d)
    raw_shots = indexed_shots(dirs)
    sessions = _session_orders(dirs, man)
    order = [n for o in sessions for n in o]
    stored_meta = {}
    if man is not None:
        for en in (man.get('scenarios') or [dict(man, name=man.get('scenario'))]):
            stored_meta[en['name']] = en
    audio_by_cut = {}
    e2e_cut = 'end'
    if man is not None:
        audio_map = {n: read_json(os.path.join(dirs[0], en['audio']))
                     for n, en in stored_meta.items() if en.get('audio')}
        audio_by_cut['stored'] = audio_map
        e2e_cut = audio_cut_stored([v for v in audio_map.values() if v])
    else:
        wanted = (cut,) if cut else AUDIO_CUTS
        sess_cuts = []
        for c in wanted:
            amap = {}
            for d in dirs:
                here = [(n, results[n]) for n in e2e.run_results([d]) if n in results]
                here.sort(key=lambda nr: order.index(nr[0]) if nr[0] in order else 1 << 20)
                if c == wanted[0]:
                    sess_cuts.append(audio_cut_of(here))
                amap.update(session_audio(d, here, c)[0])
            audio_by_cut[c] = amap
        e2e_cut = 'input' if sess_cuts and all(x == 'input' for x in sess_cuts) else 'end'
    scenarios, folders = {}, {}
    contract_cache, contract_errors = {}, []

    def _get_contract(d):
        if d not in contract_cache:
            try:
                contract_cache[d] = (read_contract(d), None)
            except ContractError as e:
                contract_cache[d] = (None, str(e))
                contract_errors.append(str(e))
        return contract_cache[d]

    for name in sorted(results, key=lambda n: order.index(n) if n in order else 1 << 20):
        own_dir = next((x for x in dirs if os.path.isfile(os.path.join(x, f'result-{name}.json'))),
                       dirs[0] if dirs else None)
        if man is not None and name in stored_meta:
            en = stored_meta[name]
            shots = {k: os.path.join(dirs[0], f) for k, f in en.get('shots', [])}
            drawlogs = {k: os.path.join(dirs[0], f) for k, f in en.get('drawlogs', [])}
            if not drawlogs:
                drawlogs = {k: drawlog_path(p) for k, p in shots.items() if drawlog_path(p)}
            frames = {k: os.path.join(dirs[0], f) for k, f in en.get('frame_shots', [])}
            shots.update(frames)
            drawlogs.update({k: os.path.join(dirs[0], f) for k, f in en.get('frame_drawlogs', [])})
        else:
            shots = dict(shot_keys(raw_shots.get(name, [])))
            drawlogs = {k: drawlog_path(p) for k, p in shots.items() if drawlog_path(p)}
            frames = {}
            if own_dir and own_dir not in folders:      # the fixed frames: with the folder's first scenario
                frames, frame_logs = fixed_frames(own_dir)
                shots.update(frames)
                drawlogs.update(frame_logs)
        folders.setdefault(own_dir, []).append(name)
        has_ev = bool(own_dir and os.path.isfile(os.path.join(own_dir, 'events.log')))
        stamp_dir = dirs[0] if man is not None and dirs else own_dir     # the session's event log
        c_obj, c_err = _get_contract(stamp_dir) if stamp_dir else (None, None)
        state_path = state_log_path(stamp_dir) if stamp_dir else None
        e2e_path = os.path.join(stamp_dir, 'e2e.log') if stamp_dir else None
        has_server_log = bool(stamp_dir and (
            os.path.isfile(os.path.join(stamp_dir, 'testserver.log'))
            or os.path.isfile(os.path.join(stamp_dir, 'antprox.out'))
        ))
        scenarios[name] = {
            'verdict': e2e.verdict(results[name]),
            'crash': crash_record(results[name]),
            'shots': shots,
            'drawlogs': drawlogs,
            'semlogs': semlogs_of(shots),
            'packets_2way': packets_2way.get(name, []) if has_ev else None,
            'packets_1way': packets_1way.get(name, []),
            'keys': scenario_keys(keys.get(own_dir, {}), own_dir, name) if own_dir else None,
            'audio_by_cut': {c: amap.get(name) for c, amap in audio_by_cut.items()},
            'db': db_dumps_in(own_dir) if own_dir else {},
            'frames': len(frames),
            'name': name,
            'stamps': os.path.join(stamp_dir, loadevents.STAMPS) if stamp_dir else None,
            'contract': c_obj,
            'contract_error': c_err,
            'state_log': state_path if state_path and os.path.isfile(state_path) else None,
            'e2e_log': e2e_path if e2e_path and os.path.isfile(e2e_path) else None,
            'has_server_log': has_server_log,
        }
    run_has_shots = any(bool(s['shots']) for s in scenarios.values())
    for s in scenarios.values():
        s['run_has_shots'] = run_has_shots
    for folder, names in folders.items():
        if folder is None:
            continue
        here = [scenarios[n] for n in names]
        audio = {n: next((a for c, a in scenarios[n]['audio_by_cut'].items() if a is not None), None) for n in names}
        unread = unread_files(folder, [p for s in here for p in s['shots'].values()],
                              [p for s in here for p in s['drawlogs'].values()], audio)
        for s in here:
            s['unread'] = unread
    return {'dirs': dirs, 'man': man, 'results': results, 'order': order, 'sessions': sessions,
            'audio_cut': e2e_cut, 'scenarios': scenarios,
            'contract_errors': contract_errors,
            'build': build_of(man.get('client', {}).get('name') if man is not None else None, dirs)}


_CRASH = re.compile(r'CRASH: code ([0-9A-Fa-f]+) at ([0-9A-Fa-f]+) \(address ([0-9A-Fa-f]+)\)')


def crash_record(res):
    """A result's crash as the exact comparison reads it: 'code C at EIP (address A)', None without one (and the
    line itself when it does not parse), and the scenario's expect-crash pattern, or None. (Stack words are left
    out: the code, the faulting instruction and the address it touched name the crash.)"""
    lines = (res or {}).get('crash') or []
    rec = None
    if lines:
        m = _CRASH.search(lines[0])
        rec = f'code {m.group(1)} at {m.group(2)} (address {m.group(3)})' if m else lines[0][:120]
    return rec, (res or {}).get('expect_crash')


CONTRACT_PROFILES = frozenset(('core', 'network', 'state', 'draw', 'audio', 'pixels'))
CONTRACT_BINDINGS = frozenset(('native', 'shim'))
CONTRACT_FILE_EVENTS = frozenset(('probes', 'load'))
SHIM_DEFAULT_PROFILES = frozenset(('core', 'network', 'draw', 'audio', 'pixels'))
STORED_LAYERS = SHIM_DEFAULT_PROFILES | {'state'}      # the profiles a stored native run declares or names as left out
_CONTRACT_VER = re.compile(r'^(\d+)\.(\d+)$')


class ContractError(ValueError):
    """Raised when contract.json is malformed or declares an unknown major version (C-DCL-4)."""


def read_contract(run_dir):
    """Read <run_dir>/contract.json if present (C-DCL-1, C-DCL-4).
    Returns None when contract.json is absent, or when it is a legacy deviations-only object ({'deviations': ...}).
    Raises ContractError on unknown major version (major != 1) or malformed/incomplete declaration."""
    if not run_dir:
        return None
    path = os.path.join(run_dir, 'contract.json')
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise ContractError(f'{path}: unreadable ({e})') from e
    if not isinstance(data, dict):
        raise ContractError(f'{path}: not a JSON object')
    if set(data.keys()) == {'deviations'}:
        # Legacy deviations-only fixture: leave to deviations.py
        return None
    ver = data.get('contract')
    m = _CONTRACT_VER.match(ver) if isinstance(ver, str) else None
    if not m:
        raise ContractError(f'{path}: invalid contract version {ver!r} (expected MAJOR.MINOR)')
    major, minor = int(m.group(1)), int(m.group(2))
    if major != 1:
        raise ContractError(f'{path}: unknown contract major version {ver!r} (only 1.x is supported)')
    binding = data.get('binding')
    if binding not in CONTRACT_BINDINGS:
        raise ContractError(f'{path}: invalid binding {binding!r} (expected "native" or "shim")')
    if 'profiles' not in data:
        raise ContractError(f'{path}: missing required "profiles" list')
    raw_profiles = data['profiles']
    if not isinstance(raw_profiles, list) or not all(isinstance(p, str) for p in raw_profiles):
        raise ContractError(f'{path}: "profiles" must be a list of profile names')
    unknown = sorted(set(raw_profiles) - CONTRACT_PROFILES)
    if unknown:
        raise ContractError(f'{path}: unknown profile(s) {", ".join(unknown)}')
    file_events = data.get('file_events')
    if file_events is not None and file_events not in CONTRACT_FILE_EVENTS:
        raise ContractError(f'{path}: invalid file_events {file_events!r} (expected "probes" or "load")')
    return {
        'contract': ver,
        'major': major,
        'minor': minor,
        'binding': binding,
        'profiles': frozenset(raw_profiles),
        'file_events': file_events,
        'client': data.get('client'),
        'build': data.get('build'),
    }


def compare_state_logs(path_a, path_b, e2e_a=None, e2e_b=None):
    """Compare two state.jsonl files via statelog (O-STA-1..5), bounded by e2e.log if present.
    Returns (verdict, detail) where verdict is 'SAME', 'DIFF', or 'NOT COMPARABLE'."""
    import statelog
    try:
        (la, pa), (lb, pb) = statelog.by_frame(path_a), statelog.by_frame(path_b)
    except (OSError, EOFError, zlib.error, UnicodeDecodeError) as e:       # a stored .gz cut short, or no gzip at all
        return 'NOT COMPARABLE', f'a state log cannot be read ({type(e).__name__}: {e})'
    probs = pa + pb
    ranges, hi, bounds = None, None, (None, None)
    if e2e_a and e2e_b and os.path.isfile(e2e_a) and os.path.isfile(e2e_b):
        ra, rb = statelog.scenario_ranges(e2e_a), statelog.scenario_ranges(e2e_b)
        if not ra or not rb:
            probs.append('an e2e.log with no scenario result')
        probs += statelog.sessions_complete(e2e_a) + statelog.sessions_complete(e2e_b)
        if [(x[0], x[1], x[2]) for x in ra] != [(x[0], x[1], x[2]) for x in rb]:
            ranges = (ra, rb)
            bounds = (max((x[2] for x in ra), default=None), max((x[2] for x in rb), default=None))
        elif ra:
            hi = max(x[2] for x in ra)
            bounds = (hi, hi)
    fp, more = statelog.pairs(la, lb, None, hi, ranges)
    for path, end in zip((path_a, path_b), bounds):
        probs += statelog.diag_problems(path, end)
    probs += more
    if not ranges:
        inside = lambda f: hi is None or f <= hi  # noqa: E731
        only_a = sorted(f for f in set(la) - set(lb) if inside(f))
        only_b = sorted(f for f in set(lb) - set(la) if inside(f))
        for side, fs in (('A', only_a), ('B', only_b)):
            if fs:
                probs.append(f'{len(fs)} frames in {side} only (first {fs[0]}, last {fs[-1]})')
    if not fp:
        probs.append('nothing compared')
    diff, one_sided = statelog.compare(la, lb, fp, samples=1)
    if probs:
        detail = probs[0] + (f' (+{len(probs) - 1} more)' if len(probs) > 1 else '')
        if diff:
            detail += f'; DIFF in {len(diff)} fields'
        return 'NOT COMPARABLE', detail
    if diff:
        first_k = next(iter(diff))
        d = diff[first_k]
        detail = f'{len(diff)} field(s), first {first_k} at frame {d["first"][0]} ({d["count"]} frames)'
        return 'DIFF', detail
    note = f'{len(fp)} frames'
    if one_sided:
        note += f'; {", ".join(sorted(one_sided))} NOT COMPARED'
    return 'SAME', note


LISTED = 'SAME by the calculated list (B-30)'      # groundb30.py: named wherever it lets a hash pass
MASKED_PIXELS = 'masked pixels differ'


def others_text(found, what):
    """The differences after the first ('WHAT KEY: text' each), by name: ' (+2 more shots: a, b)', '' for one."""
    names = [x[len(what) + 1:].split(': ', 1)[0] for x in found[1:]]
    return f' (+{len(names)} more {what}{"s" if len(names) > 1 else ""}: {", ".join(names)})' if names else ''


def same_kind(a, b):
    """Whether two scenarios are known to be the same client's (deviations.Build.kind). Its runs under the moved clock
    are equal under shot_mask.txt's rectangles too: no pixel differed there in any stored set (2026-12-29)."""
    ka, kb = (getattr(x.get('build'), 'kind', None) for x in (a, b))
    return ka is not None and ka == kb


def exact_compare_scenario(a, b, mask=None, audio_cut='end', masked=None, deviated=None, draw_masked=None,
                           sides=("the first run's", "the second run's")):
    """Compare one scenario of run A against run B with zero tolerance, but for the message bytes the client fills
    with garbage (pktmask.MASKS), counted into MASKED when given. A difference one side's build declares
    (deviations.py; a['build'], b['build']) is not a DIFF either: it is counted into DEVIATED (deviations.add), which
    makes a same scenario's verdict deviations.verdict(DEVIATED) in place of SAME.
    The draw logs' values the device never reads (drawmask.MASKS) are left out the same way, counted into DRAW_MASKED
    when given and named on the line.
    The audio values (C-AUD-4, O-AUD-2: audio_values_diff) are compared when both summaries are schema 2; else the
    summary says 'audio values: NOTHING COMPARED (... schema 1)' and the scenario reads same_word's qualified SAME,
    never a plain SAME. SIDES names the two runs in that note (verify --exact: the run and the reference).
    When either run carries contract.json (C-DCL-4), undeclared layers are reported NOT DECLARED (never SAME, never
    NOTHING COMPARED, never a false DIFF); declared layers with no files on disk are reported NOTHING COMPARED
    (never SAME); when state is declared and both runs have state.jsonl, statelog is invoked (O-STA-4/5). With no
    contract.json on either side, two state.jsonl are compared the same way; without both the summary says
    'state: NOT COMPARED (...)': the layer is never left out silently.
    Every shot and draw log that differs is named, the first in full. Differing pixels under shot_mask.txt's rectangles
    are not judged, but the summary says them (MASKED_PIXELS), of a SAME scenario too. Two runs of one client, each named
    by its build, have no such rectangles: every pixel is judged (same_kind).
    Returns (same_bool, diffs_list, summary_str); of a DIFF the summary is what was masked and declared."""
    import e2e
    for side, run in (('first', a), ('second', b)):
        if run.get('contract_error'):
            return False, [f'NOT COMPARABLE ({side} run): {run["contract_error"]}'], ''
    ca, cb = a.get('contract'), b.get('contract')
    pa_profs = ca.get('profiles') if ca is not None else None
    pb_profs = cb.get('profiles') if cb is not None else None
    has_contract = pa_profs is not None or pb_profs is not None

    def _declared(profile):
        if not has_contract:
            return profile != 'state'
        if profile == 'state':
            pa_d = ('state' in pa_profs) if pa_profs is not None else bool(a.get('state_log'))
            pb_d = ('state' in pb_profs) if pb_profs is not None else bool(b.get('state_log'))
            return pa_d and pb_d
        pa_d = (profile in pa_profs) if pa_profs is not None else (profile in SHIM_DEFAULT_PROFILES)
        pb_d = (profile in pb_profs) if pb_profs is not None else (profile in SHIM_DEFAULT_PROFILES)
        return pa_d and pb_d

    dec_net = _declared('network')
    dec_pix = _declared('pixels')
    dec_draw = _declared('draw')
    dec_audio = _declared('audio')
    dec_state = _declared('state')

    if mask is None:
        mask = e2e.load_shot_mask()
    diffs, crash_note, notes = [], None, []
    if a['verdict'] != b['verdict']:
        diffs.append(f'verdict {a["verdict"]} vs {b["verdict"]}')
    if 'crash' in a and 'crash' in b:           # (crash record, expect-crash pattern) of each: crash_record
        (ca_cr, ea), (cb_cr, eb) = a['crash'], b['crash']
        if ca_cr != cb_cr:
            diffs.append(f'crash: {ca_cr or "none"} vs {cb_cr or "none"}')
        elif ca_cr:
            crash_note = (f'crashed as expected (expect-crash): {ca_cr}' if ea and eb else f'crash: {ca_cr}')
    for side, run in (('first', a), ('second', b)):
        diffs.extend(f'{text} in {side} run' for text in run.get('unread', ()))
    if crash_note:
        notes.append(crash_note)
    pa, pb = [], []
    if dec_net:
        use_2way = a['packets_2way'] is not None and b['packets_2way'] is not None
        pa = a['packets_2way'] if use_2way else a['packets_1way']
        pb = b['packets_2way'] if use_2way else b['packets_1way']
        has_srv_a = a.get('has_server_log')
        has_srv_b = b.get('has_server_log')
        if has_contract and (has_srv_a is False or has_srv_b is False or (not use_2way and not pa and not pb)):
            diffs.append('network: NOTHING COMPARED')
        else:
            raw_a, raw_b = pa, pb
            pa, pb, report = pktmask.mask_packets(pa, pb)
            if masked is not None:
                pktmask.add(masked, report)
            pa, pb, declared = deviations.apply(raw_a, raw_b, pa, pb, deviations.active(a.get('build'), b.get('build')))
            if deviated is not None:
                deviations.add(deviated, declared)
            for x in (pktmask.report_text(report), deviations.report_text(declared)):
                if x:
                    notes.append(x)
            pdiff = packet_exact_diff(pa, pb)
            if pdiff:
                diffs.append(pdiff)
            kdiff, knote = key_exchange_diff(a.get('keys'), b.get('keys'))
            if kdiff:
                diffs.append(kdiff)
            if knote:
                notes.append(knote)
    shot_diffs, hidden = [], []
    if dec_pix:
        if has_contract and not a['shots'] and not b['shots']:
            if not (a.get('run_has_shots', False) and b.get('run_has_shots', False)):
                diffs.append('pixels: NOTHING COMPARED')
        else:
            for key in sorted(set(a['shots']) | set(b['shots'])):
                if key not in a['shots']:
                    shot_diffs.append(f'shot {key}: missing in first run')
                elif key not in b['shots']:
                    shot_diffs.append(f'shot {key}: missing in second run')
                elif is_lfs_pointer(a['shots'][key]) or is_lfs_pointer(b['shots'][key]):
                    shot_diffs.append(f'shot {key}: Git LFS pointer: run git lfs pull')
                else:
                    regions = () if same_kind(a, b) else e2e.mask_for(key.split('#')[0], mask)[0]
                    r = shot_exact_diff(a['shots'][key], b['shots'][key], ignore=regions,
                                        masked=(under := []))
                    hidden.extend(f'shot {key} {n} px in {x0},{y0}-{x1},{y1}' for (x0, y0, x1, y1), n in under)
                    if r['differ']:
                        if 'size' in r:
                            shot_diffs.append(f'shot {key}: size {r["size"]}')
                        else:
                            bx = f'{r["box"][0]},{r["box"][1]}-{r["box"][2]},{r["box"][3]}'
                            shot_diffs.append(f'shot {key}: {r["differ"]} pixel(s) differ, box {bx}')
    else:
        for key in sorted(set(a['shots']) | set(b['shots'])):
            if key not in a['shots']:
                shot_diffs.append(f'shot {key}: missing in first run')
            elif key not in b['shots']:
                shot_diffs.append(f'shot {key}: missing in second run')
    if shot_diffs:
        diffs.append(shot_diffs[0] + others_text(shot_diffs, 'shot'))
    if hidden:
        notes.append(f'{MASKED_PIXELS} (shot_mask.txt; not judged): ' + ' / '.join(hidden))
    dl_diffs, skin_notes, dreport = [], [], drawmask.new_report()
    # semantic draw logs count only where a native client's contract.json declares draws: a folder without one that
    # happens to hold them is compared by its device logs, as ever
    native_draw = any(c and c.get('binding') == 'native' and 'draw' in (c.get('profiles') or ()) for c in (ca, cb))
    sem_a, sem_b = ((r.get('semlogs') or {}) if native_draw else {} for r in (a, b))
    use_sem = dec_draw and bool(sem_a or sem_b)
    if use_sem:
        if (a['drawlogs'] and not sem_a) or (b['drawlogs'] and not sem_b):
            diffs.append('draw: NOT COMPARED (a semantic draw log against the shim\'s: semdraw.py derive, compare)')
        else:
            listed = []             # what passed by groundb30's list
            for key in sorted(set(a['shots']) | set(b['shots'])):
                lost = [side for side, logs in (('first', sem_a), ('second', sem_b)) if key not in logs]
                d = f'missing in {" and ".join(lost)} run' if lost else semlog_exact_diff(sem_a[key], sem_b[key],
                                                                                          a.get('name'), listed)
                if d:
                    dl_diffs.append(f'draw log {key}: {d}')
            if dl_diffs:
                diffs.append(dl_diffs[0] + others_text(dl_diffs, 'draw log'))
            notes.extend(listed)
    if dec_draw and (not use_sem or a['drawlogs'] or b['drawlogs']):
        dl_diffs = []
        if has_contract and not a['drawlogs'] and not b['drawlogs']:
            diffs.append('draw: NOTHING COMPARED')
        else:
            for key in sorted(set(a['drawlogs']) | set(b['drawlogs'])):
                if key not in a['drawlogs']:
                    dl_diffs.append(f'draw log {key}: missing in first run')
                elif key not in b['drawlogs']:
                    dl_diffs.append(f'draw log {key}: missing in second run')
                elif is_lfs_pointer(a['drawlogs'][key]) or is_lfs_pointer(b['drawlogs'][key]):
                    dl_diffs.append(f'draw log {key}: Git LFS pointer: run git lfs pull')
                else:
                    skin = []
                    d = drawlog_exact_diff(load_drawlog(a['drawlogs'][key]), load_drawlog(b['drawlogs'][key]), skin,
                                           dreport)
                    if d:
                        dl_diffs.append(f'draw log {key}: {d}')
                    if skin:
                        skin_notes.append(f'{key}: {skin[0]}')
            if dl_diffs:
                diffs.append(dl_diffs[0] + others_text(dl_diffs, 'draw log'))
            if draw_masked is not None:
                drawmask.add(draw_masked, dreport)
            if drawmask.report_text(dreport):
                notes.append(drawmask.report_text(dreport))
    values_note = None
    aa = ab = None
    if dec_audio:
        aa = a['audio_by_cut'].get('stored') if 'stored' in a['audio_by_cut'] else a['audio_by_cut'].get(audio_cut)
        ab = b['audio_by_cut'].get('stored') if 'stored' in b['audio_by_cut'] else b['audio_by_cut'].get(audio_cut)
        if has_contract and aa is None and ab is None:
            diffs.append('audio: NOTHING COMPARED')
        elif (aa is None) != (ab is None):
            diffs.append('audio: missing in ' + ('first run' if aa is None else 'second run'))
        elif aa is not None:
            na, nb = name_samples([aa, ab])
            adiff = audio_exact_diff(na, nb)
            if adiff:
                diffs.append(f'audio: {adiff}')
            against = floats_across_clients(a.get('build'), b.get('build'))
            vdiff = audio_values_diff(na, nb, compare_floats=against is None)
            if against and vdiff != 'nothing':
                notes.append(f'audio 3D floats NOT COMPARED (against {against}, O-AUD-2)')
            if vdiff == 'nothing':
                old = [side for side, x in zip(sides, (aa, ab)) if (x.get('schema') or 1) < 2]
                values_note = ('audio values: NOTHING COMPARED ('
                               + ("both runs' summaries are" if len(old) == 2 else f'{old[0]} summaries are')
                               + ' schema 1)')
            elif vdiff and adiff:               # one entry of DIFFS as before: verify picks its stored run by their count
                diffs[-1] += f'; audio values: {vdiff}'
            elif vdiff:
                diffs.append(f'audio values: {vdiff}')
            elif not vdiff:
                values_note = f'audio values equal ({audio_values_count(aa, floats=against is None)})'
    if dec_state or not has_contract:
        sa, sb = a.get('state_log'), b.get('state_log')
        if sa and sb:
            sv, sdetail = compare_state_logs(sa, sb, a.get('e2e_log'), b.get('e2e_log'))
            if sv == 'SAME':
                notes.append(f'state: SAME ({sdetail})')
            else:
                diffs.append(f'state: {sv} ({sdetail})')
        elif not has_contract:
            where = 'either run' if not (sa or sb) else 'first run' if not sa else 'second run'
            notes.append(f'state: NOT COMPARED (no state.jsonl in {where})')
        elif sa or sb:
            diffs.append('state: missing in ' + ('first run' if not sa else 'second run'))
        else:
            diffs.append('state: NOTHING COMPARED')
    else:
        notes.append('state: NOT DECLARED')
    if a['db'] or b['db']:
        d_ok, d_text = db_dump_verdict(a['db'], [b['db']])
        if d_ok is False:
            diffs.append(f'database: {d_text}')
    if skin_notes:
        notes.append(skin_note(skin_notes))
    fdiffs, fnotes = file_layers(a, b)
    diffs.extend(fdiffs)
    notes.extend(fnotes)
    if diffs:                                   # what was not compared is said on a DIFF too
        notes = [f'{layer}: NOT DECLARED' for layer, dec in (('network', dec_net), ('pixels', dec_pix),
                                                             ('draw', dec_draw), ('audio', dec_audio)) if not dec] + notes
        if values_note and values_note.startswith(VALUES_NOTHING):
            notes.append(values_note)
        return False, diffs, ', '.join(notes)
    net_s = f'{len(pa)} packets' if dec_net else 'network: NOT DECLARED'
    pix_s = f'{len(a["shots"])} shots equal' if dec_pix else 'pixels: NOT DECLARED'
    draw_s = f'{len(sem_a) if use_sem else len(a["drawlogs"])} draw logs equal' if dec_draw else 'draw: NOT DECLARED'
    audio_s = ((f'audio equal ({len(audio_exact_items(aa))} items)' if aa is not None else 'no audio (0 items)')
               if dec_audio else 'audio: NOT DECLARED')
    summary = f'{net_s}, {pix_s}, {draw_s}, {audio_s}'
    summary += f', database equal ({len(a["db"])} dumps)' if a['db'] or b['db'] else ', 0 database dumps'
    summary += f', of the shots {a.get("frames", 0)} fixed frames'
    summary += ''.join(f', {x}' for x in notes)
    summary += f', {values_note}' if values_note else ''
    return True, [], summary


VALUES_NOTHING = 'audio values: NOTHING COMPARED'
_NOT_DECLARED_RE = re.compile(r'\b(network|pixels|draw|audio|state): NOT DECLARED\b')


def not_declared_layers(summary):
    """Layer names marked NOT DECLARED in a scenario summary, in order without duplicates."""
    seen, out = set(), []
    for m in _NOT_DECLARED_RE.finditer(summary or ''):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            out.append(m.group(1))
    return out


def nothing_total_text(total, alone):
    """The count line's part for SAME scenarios whose audio values were NOTHING COMPARED that are also SAME only by
    declared deviations (counted there, so said here): '' when there are none."""
    return (f'; the audio values NOTHING COMPARED in {total} SAME scenario(s) in all, {total - alone} of them among '
            'the declared ones' if total > alone else '')


def same_word(declared, summary):
    """The verdict of a scenario compared SAME: deviations.verdict(DECLARED), qualified when audio values were
    NOTHING COMPARED or any layer was NOT DECLARED (C-DCL-4: never a plain SAME)."""
    word = deviations.verdict(declared)
    quals = []
    if VALUES_NOTHING in summary:
        quals.append('audio values NOTHING COMPARED')
    nd = not_declared_layers(summary)
    if nd:
        quals.append(f'{", ".join(nd)} NOT DECLARED')
    if not quals:
        return word
    q = ', '.join(quals)
    return f'SAME ({q})' if word == 'SAME' else word[:-1] + f', {q})'


_CONTENT = []


def load_content():
    """The game data's content for derived load events' SIZE and HASH (loadevents.Content over machine.py
    client_data, its cache in .work/loadevents), or NoContent (`? ?`) where the data is not on this machine."""
    if not _CONTENT:
        try:
            root = machine.get('client_data')
            data, exe = os.path.join(root, 'Data'), os.path.join(root, 'release')
            if not (os.path.isdir(data) and os.path.isdir(exe)):
                raise OSError(root)
            _CONTENT.append(loadevents.Content(exe, data))
        except (OSError, KeyError, SystemExit) as e:
            print(f'baseline: no game data ({e}): derived load events have no SIZE / HASH (`? ?`)')
            _CONTENT.append(loadevents.NoContent())
    return _CONTENT[0]


def one_client(ka, kb):
    """Whether two build kinds are one client for SRC (contract O-EVT-2): the same kind, or the 32-bit and the 64-bit
    build of EnB-Next's transitional client, which look their files up with the same code."""
    ka, kb = ('next-transitional' if k == 'next-transitional-x64' else k for k in (ka, kb))
    return ka is not None and ka == kb


def file_layers(a, b):
    """(differences, notes) of the file layers of one scenario of two runs (contract 1.2 section 13.5): the load
    events per frame (loadevents.compare_files: derived from the probe lines for a binding (a) run, the client's own
    for binding (b)); SRC too when both runs are one client (one_client, O-EVT-2), else the cross-client key
    (O-EVT-1). For two binding (a) runs the probe lines per frame too, and reported apart; for a binding (b) run
    the probe layer is NOT COMPARED (O-EVT-3). The anomalies of the derivation or the logged lines (a `!` class) make
    the layer differ, but `!abs` occurrences, each reported (O-EVT-1). A stamps file in one run only, or a Git LFS
    pointer, is a difference; none in either run, or a session without a file event: 'NOTHING COMPARED', a
    difference too, never SAME (C-DCL-4; loadevents.sessions)."""
    content = load_content()
    runs, problem = loadevents.sessions((a.get('stamps'), b.get('stamps')), content)
    if problem:
        state, text = problem
        return [f'file layers: NOTHING COMPARED ({text})' if state == 'nothing' else f'file layers: {text}'], []
    ka, kb = getattr(a.get('build'), 'kind', None), getattr(b.get('build'), 'kind', None)
    src = one_client(ka, kb)
    exempt = a.get('split_frame') is not None or b.get('split_frame') is not None     # --split-at: network.ini, auth.ini
    res = loadevents.compare_files(runs[0], runs[1], a.get('name'), src, exempt)
    return loadevents.files_text(res)


def masked_against(shown, outcomes):
    """verify --exact: the masked-pixel and calculated-list notes of the stored runs whose compare is not the one SHOWN (a summary), each
    with its run; one SHOWN already says is not repeated."""
    out = ''
    for o in outcomes:
        for part in o[3].split(', '):
            if part.startswith((MASKED_PIXELS, LISTED)) and part not in shown + out:
                out += f', against {o[0].get("run", "another stored run")}: {part}'
    return out


def shots_against(best, outcomes):
    """verify --exact: the shots that differ from another stored run than the reported BEST, each with its run; one that
    BEST names is not repeated."""
    said, out = {x.split(':', 1)[0] for x in best[2]}, ''
    for o in outcomes:
        for part in o[2] or ():
            if part.startswith('shot ') and part.split(':', 1)[0] not in said:
                out += f', against {o[0].get("run", "another stored run")}: {part}'
    return out


def same_line(most, outcomes):
    """verify --exact --run's SAME line: MOST's summary, with the skin rule's note of any other stored run's compare
    when MOST's has none (the rule used against another stored run is said all the same), and every NOT COMPARED
    note of another stored run's compare that MOST's lacks (a layer left out against one stored run is said, with
    the run). When MOST compared the audio values, another stored run's 'audio values: NOTHING COMPARED' (an older
    schema-1 run kept beside re-captured ones) is said as a note that does not qualify the SAME.
    outcomes: (entry, same, diffs, summary, declared)."""
    line = most[3] + masked_against(most[3], outcomes)
    skin = next((part for o in outcomes for part in o[3].split(', ') if part.startswith(SKIN_NOTE)), None)
    if skin and SKIN_NOTE not in line:
        line += ', ' + skin                     # the skin rule's own clause, never what follows it
    compared = VALUES_NOTHING not in most[3]
    older = []                                  # schema-1 siblings of a stored run whose values were compared
    for o in outcomes:
        run = o[0].get('run', 'another stored run')
        for part in o[3].split(', '):
            if part.startswith(VALUES_NOTHING) and compared:
                if run not in older:            # test-plan 7.2 keeps them beside the re-captured runs
                    older.append(run)
                continue
            if ('NOT COMPARED' in part or 'NOTHING COMPARED' in part) and f'against {run}: {part}' not in line \
                    and part not in most[3]:
                line += f', against {run}: {part}'
    if older:
        line += (f', audio values not compared against {", ".join(older)} (schema 1 summaries; compared against '
                 'another stored run)')
    return line


def run_front(results):
    """The `front` record (front.record: exe, sha256, listening) of a run whose results carry one (e2e --front: antprox in
    front of the test server, an experiment, RS56), else None."""
    for r in (results or {}).values():
        if isinstance(r, dict) and r.get('front'):
            return r['front']
    return None


def front_notice(results, who='', out=print):
    """Prints `FRONT: antprox <sha8>` for a run with the front record; the record, or None."""
    rec = run_front(results)
    if rec:
        import front
        out(f'{who}{front.label(rec)} (an experiment: not a gate result)')
    return rec


def run_observer(results):
    """The `audio_observer` record (audiolog.observer_record) of a run whose results carry one (e2e --audio-observer: the
    passive audio proxy beside a native client, an experiment), else None."""
    for r in (results or {}).values():
        if isinstance(r, dict) and r.get('audio_observer'):
            return r['audio_observer']
    return None


def observer_notice(results, who='', out=print):
    """Prints `AUDIO-OBSERVER: ...` for a run with the audio_observer record; the record, or None."""
    rec = run_observer(results)
    if rec:
        import audiolog
        out(f'{who}{audiolog.observer_label(rec)} (an experiment: not a gate result)')
    return rec


def draw_proxy_notice(results, who='', out=print):
    """Prints `DRAW-PROXY: ...` for a run whose results carry the draw_proxy record (e2e --draw-proxy: the log-only d3d8
    proxy beside a native client); its sha8, or None. Not an experiment (contract C-DRW-4), but never stored."""
    for r in (results or {}).values():
        if isinstance(r, dict) and r.get('draw_proxy'):
            sha8 = (r['draw_proxy'].get('sha256') or 'unknown')[:8]
            out(f'{who}DRAW-PROXY: log-only d3d8 {sha8} beside the client')
            return sha8
    return None


def _res_refused(rc, run, why):
    """verify --exact stopped before comparing: still end with the runner's RES line (resline.py)."""
    import resline
    print(resline.res_line(rc, 0, 0, [], run, [f'error={why}']), flush=True)
    return rc


SPLIT_WORD = 'split=GLOBAL_CONNECT'


class SplitRuns:
    """verify --exact --split-at GLOBAL_CONNECT (splitgc.py): the split points of the session folders, the numbered
    messages of their scenarios and the pre-split difference lists, each read once."""

    def __init__(self):
        self.points, self.packets, self.pre, self.http = {}, {}, {}, {}

    def point(self, folder):
        if folder not in self.points:
            self.points[folder] = splitgc.find_point(folder, _split_parts, _events_log_messages)
        return self.points[folder]

    def auth(self, folder):
        """The line numbers of the folder's auth-connection lines (listed wherever they fall, splitgc.py)."""
        """(numbers, why): see splitgc.auth_numbers."""
        if folder not in self.http:
            self.http[folder] = splitgc.auth_numbers(folder)
        return self.http[folder]

    def numbered(self, folder):
        if folder not in self.packets:
            self.packets[folder] = exact_packets_numbered(folder)
        return self.packets[folder]


def _split_parts(text):
    """_testserver_parts for the split point: the replay form's connection is anchored to the server log's real line form
    (`<Word> connection #<n>: received|sent WHAT`: Global, Master, Sector), so that a diagnostic line ending the same way
    is no message. The network comparison keeps its own, looser parser."""
    parts = _testserver_parts(text)
    if parts and 'connection #' in parts[1] and not re.fullmatch(r'\w+ connection #\d+', parts[1]):
        return None
    return parts


def _events_log_messages(folder):
    """{number: text after it} of the test server messages an events.log holds INSIDE a scenario (after its first
    `e2e scenario` line; a line outside any scenario belongs to no scenario's messages), [] for none or no file."""
    path = os.path.join(folder, 'events.log')
    out, inside = {}, False
    if os.path.isfile(path):
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                line = line.rstrip('\r\n')
                m = re.match(r'\s*[\d.]+ (\S+)\s+(.*)$', line)
                if not m:
                    continue
                if m.group(1) == 'e2e' and m.group(2).startswith('scenario '):
                    inside = True
                mm = re.match(r't=\d+ #(\d+) (.*)$', m.group(2)) if inside and m.group(1) == 'antprox' else None
                if mm:
                    out.setdefault(int(mm.group(1)), mm.group(2))
    return out


def split_scenarios(sp, mine, other, name, sides=('the run', 'the reference')):
    """(mine, other, info) of one scenario of two runs cut at their GLOBAL_CONNECT: the scenarios with the messages from
    the split line on and the split frame set (exact_compare_scenario and file_layers read both); info: (folder, Point)
    of each side. (None, None, why) when the split cannot apply: NOT COMPARABLE."""
    folders, points = [], []
    for side, run in zip(sides, (mine, other)):
        folder = os.path.dirname(run['stamps']) if run.get('stamps') else None
        point, why = sp.point(folder)
        if point is None:
            return None, None, f'{side} {why}'
        if run['packets_2way'] is None:
            return None, None, f'{side} has no events.log (its messages cannot be cut)'
        auth, why = sp.auth(folder)
        if auth is None:
            return None, None, f'{side} {why}'
        folders.append(folder)
        points.append(point)
    cut = []
    for run, folder, point in zip((mine, other), folders, points):
        post = splitgc.post_items(sp.numbered(folder).get(name, []) if run['packets_2way'] else [], point,
                                  sp.auth(folder)[0])
        keys = run.get('keys')              # like the messages: judged after the split, listed before it (network_pre)
        if keys and keys['keys']:
            keys = dict(keys, keys=[(n, text) for n, text in keys['keys'] if n > point.number])
        cut.append(dict(run, packets_2way=post, keys=keys, split_frame=point.frame))
    return cut[0], cut[1], list(zip(folders, points))


def split_pre_text(sp, info, ma, mb, src):
    """[line] the split lists, not judges, for the two sessions in INFO (split_scenarios): the network layer's lines
    before the GLOBAL_CONNECT (splitgc.network_pre), the auth-connection lines after it (splitgc.http_after), then the exempt events' differences over the whole run
    (loadevents.exempt_differences: the `load:` events of network.ini and auth.ini). Read once per pair of sessions."""
    (fa, pa), (fb, pb) = info
    key = (fa, fb, src)
    if key not in sp.pre:
        out = splitgc.network_pre(fa, fb, pa, pb, ('run', 'reference'))
        out += splitgc.http_after(fa, fb, pa, pb, ('run', 'reference'))
        runs, problem = loadevents.sessions((ma.get('stamps'), mb.get('stamps')), load_content())
        if problem:
            out.append(f'events {problem[1]}')
        else:
            out += ['events ' + x for x in loadevents.exempt_differences(runs[0], runs[1], src, ('run', 'reference'))]
        sp.pre[key] = out
    return sp.pre[key]


def _under(path, root):
    """Is PATH inside ROOT once both are resolved (symlinks, junctions, `..`)?"""
    try:
        a, r = (os.path.normcase(os.path.realpath(x)) for x in (path, root))
        return os.path.commonpath([a, r]) == r
    except ValueError:                           # another drive
        return False


def _nlinked(path):
    """Does PATH exist with more than one hard link?"""
    try:
        return os.stat(path).st_nlink > 1
    except OSError:
        return False


def write_split_pre(folder, label, info, lines, stores):
    """The pre-split differences as a file in the run folder; returns its path, or None when it could not be written
    outside the store. A folder that resolves into any of STORES (the store's checkout, machine.py baselines) goes to
    .work/split-at instead, never into the store."""
    if any(_under(folder, r) for r in stores):
        folder = os.path.join(ROOT, '.work', 'split-at', os.path.basename(os.path.normpath(folder)))
        if any(_under(folder, r) for r in stores):
            return None
    path = os.path.join(folder, 'split-pre-' + re.sub(r'[^\w.-]', '_', label) + '.txt')
    if _nlinked(path):                                  # a hard link may be a store file: never open it for writing
        folder = os.path.join(ROOT, '.work', 'split-at', os.path.basename(os.path.normpath(folder)))
        path = os.path.join(folder, os.path.basename(path))
        if _nlinked(path):
            return None
    if any(_under(folder, r) or _under(path, r) for r in stores):
        return None
    os.makedirs(folder, exist_ok=True)
    (fa, pa), (fb, pb) = info
    fd, tmp = tempfile.mkstemp(prefix='.split-pre-', suffix='.tmp', dir=folder)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(f'# {SPLIT_WORD}: the network lines before the split and the auth-connection lines after it and the network.ini / auth.ini load events, listed, not judged (baseline.py verify --exact --split-at)\n'
                    f'# run: {fa}: GLOBAL_CONNECT line #{pa.number} t={pa.t} frame {pa.frame}\n'
                    f'# reference: {fb}: GLOBAL_CONNECT line #{pb.number} t={pb.t} frame {pb.frame}\n'
                    f'# {len(lines)} difference(s)\n')
            f.writelines(x + '\n' for x in lines)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return path


def verify_exact_run(args):
    """verify --exact --run RUN [--set SET]: zero-tolerance comparison against stored runs. With --split-at
    GLOBAL_CONNECT (splitgc.py) the network layer is compared from each run's GLOBAL_CONNECT on, the events layer
    whole but for the network.ini and auth.ini `load:` events; what is left out is listed (a file in the run folder), not judged; a run without a GLOBAL_CONNECT is NOT
    COMPARABLE, and the RES line says the split was used."""
    import e2e
    store = store_root(args)
    if getattr(args, 'audio_only', False):
        print('baseline: --audio-only is for the old method\'s stores; an exact compare holds the audio')
        return _res_refused(2, args.run, 'audio-only')
    loaded = _load_run_exact(args.run)
    if loaded.get('contract_errors'):
        for err in loaded['contract_errors']:
            print(f'baseline verify --exact --run: NOT COMPARABLE: {err}')
        return _res_refused(2, args.run, 'unsupported-contract')
    dirs, man, results = loaded['dirs'], loaded['man'], loaded['results']
    front_rec = front_notice(results, 'baseline verify --exact --run: ')
    observer_rec = observer_notice(results, 'baseline verify --exact --run: ')
    draw_proxy = draw_proxy_notice(results, 'baseline verify --exact --run: ')
    run_dlls = run_dlls_of(dirs, man)
    if man is None and not getattr(args, 'guarded', False):
        exe, retail = run_exe(dirs)
        if not build_guard(exe, retail, getattr(args, 'allow_stale', False), run_dlls=run_dlls):
            return _res_refused(2, args.run, 'stale-build')
    client = verify_client(args.client, man)
    env = args.env or (man and man['env'])
    names = [n for n in results if not args.names or n in args.names]
    if not names:
        print(f'baseline: no result-*.json in {args.run}')
        return _res_refused(1, args.run, 'no-results')
    dll_told = {}                               # stored client -> its DLLs differ from the run's (said once)
    holders = oracle_only([(c, e, s, d, dir_scenarios(d)) for c, e, s, d in scenario_dirs(store)
                           if (not client or c == client) and (not env or e == env)], client)
    mask = e2e.load_shot_mask()
    self_dir = dirs[0] if man is not None else None
    bad, used, left_out = 0, set(), 0
    failed = []
    with_declared, total_declared, values_nothing, nothing_all, with_not_declared = 0, {}, 0, 0, 0
    told = set()                                # the stored runs' declaration problems, printed once
    split = getattr(args, 'split_at', None)
    sp, split_pre, noncomp, listed, pixels_masked, by_list = ((SplitRuns() if split else None), 0, 0,
                                                              set(), [], [])
    stores = [store]
    try:
        stores.append(os.path.abspath(machine.get('baselines')))
    except (KeyError, SystemExit, TypeError):
        pass
    for p in loaded['build'].problems:
        print(f'baseline verify --exact: {p}')
    for name in names:
        cands = [h for h in holders if name in h[4] and (not args.set or h[2] == args.set)]
        if not args.set and len(cands) > 1:
            pref = [h for h in cands if (len(h[4]) > 1) == (len(results) > 1)]
            cands = pref or cands
        if len(cands) != 1:
            print(f'{name}: DIFF ' + (no_baseline(client) if not cands else
                                      f'{len(cands)} baselines ({", ".join(h[0] + "/" + h[1] + "/" + h[2] for h in cands)})'
                                      ': give --client, --env or --set'))
            bad += 1
            failed.append(name)
            continue
        c, e, s, d, held = cands[0]
        replaced = replaced_by(d)
        if replaced:
            print(f'{name}: NOT COMPARABLE no reference any more: {replaced}  [{c}/{e}/{s}]')
            bad += 1
            noncomp += 1
            failed.append(f'{name}:NOT-COMPARABLE')
            used.add((c, e, s))
            continue
        if c not in dll_told:
            stored = stored_client_dlls(d)
            dll_told[c] = dlls_key(stored) != dlls_key(run_dlls)
            if dll_told[c]:
                print(f'baseline verify --exact: DLLS DIFFER: the run laid {dlls_text(run_dlls)}; the stored client {c} '
                      f'ran {dlls_text(stored)} (its manifest\'s client.dlls)')
        used.add((c, e, s))
        superseded = []
        ents = run_entries(d, name, superseded)
        own = [en for en in ents if self_dir is not None and _same_dir(en['dir'], self_dir)]
        if own:
            ents = [en for en in ents if en not in own]
            if not ents:
                print(f'{name}: DIFF no other stored run to compare with (the run itself is left out)'
                      f'  [{c}/{e}/{s}]')
                bad += 1
                failed.append(name)
                continue
            left_out += 1
        stored_audio = [read_json(en['audio']) for en in ents if en.get('audio')]
        cut = audio_cut_stored(stored_audio)
        mine = loaded['scenarios'][name]
        outcomes = []
        for en in ents:
            b_shots = {k: os.path.join(en['dir'], f) for k, f in en['shots'] + en['frame_shots']}
            b_drawlogs = {k: os.path.join(en['dir'], f) for k, f in en['drawlogs'] + en['frame_drawlogs']}
            b_has_ev = os.path.isfile(os.path.join(en['dir'], 'events.log'))
            try:
                b_contract, b_cerr = read_contract(en['dir']), None
            except ContractError as ce:
                b_contract, b_cerr = None, str(ce)
            b_state = state_log_path(en['dir'])
            b_e2e = os.path.join(en['dir'], 'e2e.log')
            b_has_srv = (os.path.isfile(os.path.join(en['dir'], 'testserver.log'))
                         or os.path.isfile(os.path.join(en['dir'], 'antprox.out')))
            b_run_shots = bool(b_shots) or any(
                f.endswith('.png') and (f.startswith('shot_') or f.startswith('frame_'))
                for f in os.listdir(en['dir'])
            )
            other = {
                'verdict': en['verdict'],
                'crash': crash_record(read_json(os.path.join(en['dir'], f'result-{name}.json'))
                                      if os.path.isfile(os.path.join(en['dir'], f'result-{name}.json')) else None),
                'shots': b_shots,
                'drawlogs': b_drawlogs,
                'semlogs': semlogs_of(b_shots),
                'packets_2way': exact_packets_dir(en['dir']).get(name, []) if b_has_ev else None,
                'packets_1way': en['packets'],
                'keys': scenario_keys(exact_keys_dir(en['dir']), en['dir'], name),
                'audio_by_cut': {'stored': read_json(en['audio']) if en.get('audio') else None},
                'db': db_dumps_in(en['dir']),
                'build': build_of(c, [en['dir']]),
                'name': name,
                'stamps': os.path.join(en['dir'], loadevents.STAMPS),
                'contract': b_contract,
                'contract_error': b_cerr,
                'state_log': b_state if os.path.isfile(b_state) else None,
                'e2e_log': b_e2e if os.path.isfile(b_e2e) else None,
                'has_server_log': b_has_srv,
                'run_has_shots': b_run_shots,
            }
            for p in other['build'].problems:
                if (en['dir'], p) not in told:
                    told.add((en['dir'], p))
                    print(f'baseline verify --exact: stored run {c}/{en["run"]}: {p}')
            declared = {}
            if b_cerr:
                outcomes.append((en, None, [b_cerr], '', declared, ''))
                continue
            this, split_note = dict(mine, build=loaded['build']), ''
            if split:
                this, other, info = split_scenarios(sp, this, other, name)
                if this is None:
                    outcomes.append((en, None, [info], '', declared, ''))
                    continue
                lines = split_pre_text(sp, info, this, other, one_client(getattr(this['build'], 'kind', None),
                                                                                getattr(other['build'], 'kind', None)))
                if (info[0][0], info[1][0], en['run']) not in listed:
                    listed.add((info[0][0], info[1][0], en['run']))
                    path = write_split_pre(info[0][0], en['run'], info, lines, stores)
                    split_pre = max(split_pre, len(lines))
                    print(f'baseline verify --exact --run: {SPLIT_WORD}: {len(lines)} listed difference(s) '
                          f'against {c}/{en["run"]}, listed in {path or "NOWHERE (every place resolves into the store)"}, '
                          'not judged')
                split_note = (f'; {SPLIT_WORD} at frame {info[0][1].frame} (the reference {info[1][1].frame}), '
                              f'{len(lines)} listed difference(s)')
            same, diffs, summary = exact_compare_scenario(this, other, mask=mask,
                                                          audio_cut=cut, deviated=declared,
                                                          sides=("the run's", 'reference'))
            outcomes.append((en, same, diffs, summary, declared, split_note))
        tag = (f'  [{c}/{e}/{s}, {len(ents)} runs'
               + (', the run itself left out' if own else '')
               + (f'; {len(superseded)} of an older {name}.scn left out' if superseded else '')
              + (outcomes[0][5] if split and outcomes[0][1] is not None else '') + ']')
        if any(o[1] is None for o in outcomes):         # the split or contract cannot apply: never SAME
            why = next(o[2][0] for o in outcomes if o[1] is None)
            prefix = f'{SPLIT_WORD}: ' if split else ''
            print(f'{name}: NOT COMPARABLE {prefix}{why}{tag}')
            bad += 1
            noncomp += 1
            failed.append(f'{name}:NOT-COMPARABLE')
            continue
        failing = [o for o in outcomes if not o[1]]
        if not failing:
            valued = [o for o in outcomes if VALUES_NOTHING not in o[3]] or outcomes   # one that compared values
            most = max(valued, key=lambda o: sum(n for n, _ in o[4].values()))
            line = same_line(most, outcomes)
            print(f'{name}: {same_word(most[4], line)} {line}{tag}')
            pixels_masked += [name] if MASKED_PIXELS in line else []
            by_list += [name] if LISTED in line else []
            has_nd = bool(not_declared_layers(line))
            with_declared += bool(most[4])
            values_nothing += VALUES_NOTHING in line and not most[4]
            with_not_declared += has_nd and not most[4] and VALUES_NOTHING not in line
            nothing_all += VALUES_NOTHING in line
            deviations.add(total_declared, most[4])
        else:
            best = min(failing, key=lambda o: len(o[2]))
            prefix = f'against {best[0]["run"]}: ' if len(ents) > 1 else ''
            notes = (best[3] + masked_against(best[3], outcomes) + shots_against(best, failing)).removeprefix(', ')
            masked = f' ({notes})' if notes else ''
            pixels_masked += [name] if MASKED_PIXELS in notes else []
            by_list += [name] if LISTED in notes else []
            if any('NOT COMPARABLE' in d for d in best[2]):
                noncomp += 1
                print(f'{name}: NOT COMPARABLE {prefix}{"; ".join(best[2])}{masked}{tag}')
                failed.append(f'{name}:NOT-COMPARABLE')
            else:
                print(f'{name}: DIFF {prefix}{"; ".join(best[2])}{masked}{tag}')
                failed.append(name)
            bad += 1
    missed = skipped_scenarios(args, dirs, results, names, holders, used)
    if pixels_masked:
        print(f'baseline verify --exact --run: {MASKED_PIXELS}, not judged, in {len(pixels_masked)} scenario(s): '
              f'{", ".join(pixels_masked)}')
    if by_list:
        print(f'baseline verify --exact --run: {LISTED} in {len(by_list)} scenario(s): {", ".join(by_list)}')
    if total_declared:
        print(f'baseline verify --exact --run: all SAME scenarios: {deviations.report_text(total_declared)}')
    print(f'baseline verify --exact --run: {len(names) - bad - with_declared - values_nothing - with_not_declared} of {len(names)} '
          'scenarios the same as the baseline'
          + (f', {with_declared} more SAME only by declared deviations' if with_declared else '')
          + (f', {values_nothing} more SAME with the audio values NOTHING COMPARED' if values_nothing else '')
          + (f', {with_not_declared} more SAME with undeclared layers (NOT DECLARED)' if with_not_declared else '')
          + nothing_total_text(nothing_all, values_nothing)
          + (f'; {missed} stored scenario(s) of the set not in the run (named above)' if missed else '')
          + (f'; a stored run: left out of its own comparison in {left_out}' if left_out else '')
          + (f'; DLLS DIFFER from stored client(s) {", ".join(c for c, v in dll_told.items() if v)} (above)'
             if any(dll_told.values()) else '')
          + (f'; {SPLIT_WORD}: the network layer is judged from the GLOBAL_CONNECT on, the events whole but for the '
             f'network.ini / auth.ini loads; {split_pre} difference(s) listed, not judged (not a full comparison)' if split else ''))
    rc = 2 if noncomp else 1 if bad or (missed and args.set) else 0
    import resline
    print(resline.res_line(rc, len(names) - bad, len(names), failed, args.run,
                           ([f'missed={missed}'] if missed else [])
                           + ([f'masked-pixels={len(pixels_masked)}'] if pixels_masked else [])
                           + ([f'listed-b30={len(by_list)}'] if by_list else [])
                           + (['DLLS-DIFFER'] if any(dll_told.values()) else [])
                           + ([SPLIT_WORD, f'pre={split_pre}'] if split else [])
                           + ([f'front=antprox-{(front_rec.get("sha256") or "unknown")[:8]}'] if front_rec else [])
                           + ([f'audio-observer={(observer_rec.get("proxy_sha256") or "unknown")[:8]}']
                              if observer_rec else [])
                           + ([f'draw-proxy={draw_proxy}'] if draw_proxy else []),
                           experiment=bool(front_rec or observer_rec)), flush=True)
    return rc


def compare_runs_cmd(args):
    """compare-runs A B: exact comparison of two runs (stored or unstored e2e runs)."""
    import e2e
    a_arg, b_arg = args.names
    la = _load_run_exact(a_arg)
    lb = _load_run_exact(b_arg)
    c_errs = [(side, err) for side, run in (('first', la), ('second', lb)) for err in run.get('contract_errors', ())]
    if c_errs:
        for side, err in c_errs:
            print(f'baseline compare-runs: NOT COMPARABLE ({side} run): {err}')
        return 2
    for side, run in (('first run: ', la), ('second run: ', lb)):
        front_notice(run['results'], f'baseline compare-runs: {side}')
        observer_notice(run['results'], f'baseline compare-runs: {side}')
        draw_proxy_notice(run['results'], f'baseline compare-runs: {side}')
    if not la['results']:
        print(f'baseline: no result-*.json in {a_arg}')
        return 1
    if not lb['results']:
        print(f'baseline: no result-*.json in {b_arg}')
        return 1
    if la['man'] is not None:
        cut = la['audio_cut']
    elif lb['man'] is not None:
        cut = lb['audio_cut']
    else:
        cut = 'input' if la['audio_cut'] == 'input' and lb['audio_cut'] == 'input' else 'end'
    mask = e2e.load_shot_mask()
    names = list(la['results']) + [n for n in lb['results'] if n not in la['results']]
    bad, noncomp, masked, draw_masked, pixels_masked, by_list = 0, 0, {}, {}, [], []
    with_declared, total_declared, values_nothing, nothing_all, with_not_declared = 0, {}, 0, 0, 0
    dll_a, dll_b = run_dlls_of(la['dirs'], la['man']), run_dlls_of(lb['dirs'], lb['man'])
    dlls_differ = dlls_key(dll_a) != dlls_key(dll_b)
    if dlls_differ:
        print(f'baseline compare-runs: DLLS DIFFER: the first run laid {dlls_text(dll_a)}; the second {dlls_text(dll_b)} '
              '(client.dlls, or e2e.log\'s exe DLLs note)')
    for side, run in (('first', la), ('second', lb)):
        for p in run['build'].problems:
            print(f'baseline compare-runs: {side} run: {p}')
    for name in names:
        if name not in lb['scenarios']:
            print(f'{name}: DIFF missing in second run')
            bad += 1
            continue
        if name not in la['scenarios']:
            print(f'{name}: DIFF missing in first run')
            bad += 1
            continue
        declared = {}
        same, diffs, summary = exact_compare_scenario(dict(la['scenarios'][name], build=la['build']),
                                                      dict(lb['scenarios'][name], build=lb['build']),
                                                      mask=mask, audio_cut=cut, masked=masked, deviated=declared,
                                                      draw_masked=draw_masked)
        deviations.add(total_declared, declared)
        pixels_masked += [name] if MASKED_PIXELS in summary else []
        by_list += [name] if LISTED in summary else []
        if same:
            print(f'{name}: {same_word(declared, summary)} {summary}')
            has_nd = bool(not_declared_layers(summary))
            with_declared += bool(declared)
            values_nothing += VALUES_NOTHING in summary and not declared
            with_not_declared += has_nd and not declared and VALUES_NOTHING not in summary
            nothing_all += VALUES_NOTHING in summary
        else:
            if any('NOT COMPARABLE' in d for d in diffs):
                noncomp += 1
                print(f'{name}: NOT COMPARABLE {"; ".join(diffs)}' + (f' ({summary})' if summary else ''))
            else:
                print(f'{name}: DIFF {"; ".join(diffs)}' + (f' ({summary})' if summary else ''))
            bad += 1
    if masked:
        print(f'baseline compare-runs: client garbage, all scenarios: {pktmask.report_text(masked)}')
    if pixels_masked:
        print(f'baseline compare-runs: {MASKED_PIXELS}, not judged, in {len(pixels_masked)} scenario(s): '
              f'{", ".join(pixels_masked)}')
    if by_list:
        print(f'baseline compare-runs: {LISTED} in {len(by_list)} scenario(s): {", ".join(by_list)}')
    if drawmask.report_text(draw_masked):
        print(f'baseline compare-runs: unread draw-log values, all scenarios: {drawmask.report_text(draw_masked)}')
    if total_declared:
        print(f'baseline compare-runs: all scenarios: {deviations.report_text(total_declared)}')
    print(f'baseline compare-runs: {len(names) - bad - with_declared - values_nothing - with_not_declared} of {len(names)} scenarios '
          'the same'
          + (f', {with_declared} more SAME only by declared deviations' if with_declared else '')
          + (f', {values_nothing} more SAME with the audio values NOTHING COMPARED' if values_nothing else '')
          + (f', {with_not_declared} more SAME with undeclared layers (NOT DECLARED)' if with_not_declared else '')
          + nothing_total_text(nothing_all, values_nothing)
          + ('; DLLS DIFFER (above)' if dlls_differ else ''))
    return 2 if noncomp else 1 if bad else 0


def e2e_results_in(dirs, base):
    """{scenario: result} of the run folder among DIRS named BASE."""
    import e2e
    return e2e.run_results([d for d in dirs if os.path.basename(d) == base])


def skipped_scenarios(args, dirs, results, names, holders, used, out=print):
    """verify --run: names every scenario it did not compare, and why: the run's results left out by NAME arguments,
    and each set's stored scenarios the run has no result for (a set the run was compared with, or --set's). A
    scenario e2e listed in a session's head line but wrote no result for was not run (a stop after a repeated crash
    or a failed login) or its session died; one never listed was not in the run's e2e command, or its session
    folder was not given. Returns the count of the sets' scenarios the run lacks (verify fails on them under --set)."""
    unnamed = [n for n in results if n not in names]
    if unnamed:
        out(f'not compared: {", ".join(unnamed)} (in the run, not named on the command line)')
    listed = {}
    for d in dirs:
        log = os.path.join(d, 'e2e.log')
        if os.path.isfile(log):
            with open(log, encoding='utf-8', errors='replace') as f:
                for line in itertools.islice(f, 5):
                    m = _SESSION_HEAD.search(line)
                    if m:
                        for n in m.group(1).split(', '):
                            listed.setdefault(n, os.path.basename(d))
    sets = [h for h in holders if len(h[4]) > 1 and ((h[0], h[1], h[2]) in used or (args.set and h[2] == args.set))]
    missed = 0
    for c, e, s, d, held in sets:
        miss = [n for n in held if n not in results and (not args.names or n in args.names)]
        if not miss:
            continue
        missed += len(miss)
        why = {}
        for n in miss:
            if n not in listed:
                w = ("never listed in the run's sessions: not in its e2e command, or its session folder not given "
                     '(give the e2e --out folder)')
            else:
                failed = [r for r, res in e2e_results_in(dirs, listed[n]).items() if not res.get('passed')]
                w = (f'listed in session {listed[n]}, which ended after {failed[-1]} failed: e2e ran the rest in a '
                     'fresh session folder (give the e2e --out folder)' if failed else
                     f'listed in session {listed[n]}, no result: not run (e2e stopped the run) or its client died')
            why.setdefault(w, []).append(n)
        for w, ns in why.items():
            out(f'{"SKIP" if args.set else "not compared"}: {", ".join(ns)} ({len(ns)} of the set\'s {len(held)}: '
                f'{w})  [{c}/{e}/{s}]')
    return missed


def gzip_copy(src, dest):
    """SRC gzipped into DEST, with no name and no time in the header: the same log gives the same bytes."""
    import gzip
    with open(src, 'rb') as fi, open(dest, 'wb') as raw, \
            gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as fo:
        shutil.copyfileobj(fi, fo, 1 << 20)


def state_log_path(run_dir):
    """The run's state log: raw, else gzipped as a stored native run keeps it; the raw name when there is neither."""
    raw, gz = os.path.join(run_dir, STATE_LOG), os.path.join(run_dir, STATE_GZ)
    return gz if os.path.isfile(gz) and not os.path.isfile(raw) else raw


def raw_audio_log(run_dir):
    """The raw audio log a stored run kept (audio.jsonl, or audio.jsonl.gz), or None."""
    for f in ('audio.jsonl', AUDIO_GZ):
        if os.path.isfile(os.path.join(run_dir, f)):
            return os.path.join(run_dir, f)
    return None


def _raw_sha256(path):
    if not path.endswith('.gz'):
        return sha256_file(path)
    import gzip
    h = hashlib.sha256()
    with gzip.open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def resummarized(run_dir, man=None):
    """({scenario: (stored summary, schema-2 summary rebuilt from the kept raw log)}, None) of a stored run, or
    (None, why not): no raw log kept; a Git LFS pointer; a log that cannot be read (a corrupt gzip) or whose SHA-256
    is not the manifest's audio_log's; no stored audio summary. The rebuilt summary is cut as the stored ones were
    (audio_cut_stored), from the run's result-*.json."""
    import zlib
    import audiolog
    man = man or read_json(os.path.join(run_dir, 'manifest.json'))
    raw = raw_audio_log(run_dir)
    if raw is None:
        return None, 'no raw audio log kept (re-capture it)'
    if is_lfs_pointer(raw):
        return None, f'{os.path.basename(raw)} is a Git LFS pointer: run git lfs pull'
    entries = man.get('scenarios') or [dict(man, name=man.get('scenario'))]
    stored = {en['name']: read_json(os.path.join(run_dir, en['audio'])) for en in entries if en.get('audio')}
    if not stored:
        return None, 'no stored audio summaries'
    want = (man.get('audio_log') or {}).get('sha256')
    try:
        if want and _raw_sha256(raw) != want:
            return None, f'{os.path.basename(raw)} is not the log the manifest names (SHA-256)'
        events = audiolog.load(raw)
    except (OSError, EOFError, zlib.error) as e:
        return None, f'{os.path.basename(raw)} unreadable ({e})'
    results = [(en['name'], read_json(os.path.join(run_dir, f'result-{en["name"]}.json'))) for en in entries
               if os.path.isfile(os.path.join(run_dir, f'result-{en["name"]}.json'))]
    cut = audio_cut_stored(list(stored.values()))
    names = audio_names(events)
    rebuilt = {n: dict(audio_summary(ev, names), cut=cut) for n, ev in audio_slices(events, results, cut).items()}
    return {n: (a, rebuilt.get(n)) for n, a in stored.items()}, None


def audio_schema1_diff(a, b):
    """The first field in which two summaries differ as schema 1 held them (audio_schema1), or None."""
    x, y = audio_schema1(a), audio_schema1(b)
    for k in list(x) + [k for k in y if k not in x]:
        if x.get(k) != y.get(k):
            if k == 'sequence':
                n = next((i for i, (p, q) in enumerate(zip(x[k], y[k])) if p != q), min(len(x[k]), len(y[k])))
                return f'sequence item {n} ({len(x[k])} items vs {len(y[k])})'
            return k
    return None


def _run_folders(paths):
    """Stored run folders of PATHS: a run folder or its manifest.json, or a scenario / set folder (its runs)."""
    out = []
    for p in paths:
        p = os.path.dirname(p) if os.path.basename(p) == 'manifest.json' else p
        if os.path.isfile(os.path.join(p, 'manifest.json')):
            out.append(p)
        elif os.path.isdir(p):
            out += [os.path.join(p, r) for r in stored_runs(p)]
    return out


def resummarize_cmd(args):
    """resummarize RUN... [--write]: rebuilds each stored run's audio summaries (schema 2) from the raw audio log it
    kept, and checks each equals the stored one on every schema-1 field (audio_schema1). --write replaces
    audio-NAME.json, updates the manifest's files and records 'audio_resummarized', then rewrites the folder's
    exact.json. Exit 1 when a run kept no raw log, a rebuilt summary differs, or the rewritten exact.json has a pair
    that differs (the values now compared: stored runs whose values differ)."""
    runs = _run_folders(args.names)
    if not runs:
        print('baseline resummarize: no stored run in ' + ', '.join(args.names))
        return 1
    bad, folders = 0, set()
    for d in runs:
        man = read_json(os.path.join(d, 'manifest.json'))
        pairs, why = resummarized(d, man)
        if pairs is None:
            print(f'{d}: NOT REBUILT: {why}')
            bad += 1
            continue
        ok = True
        for n, (old, new) in pairs.items():
            diff = 'no slice for the scenario' if new is None else audio_schema1_diff(old, new)
            if diff:
                print(f'{d}: {n}: DIFF the rebuilt summary differs from the stored one in {diff}')
                ok = False
            else:
                print(f'{d}: {n}: schema 1 fields equal; schema {new["schema"]}: {audio_values_count(new)}')
        if not ok:
            bad += 1
            continue
        if args.write:
            entries = man.get('scenarios') or [man]
            for en in entries:
                n = en.get('name') or man.get('scenario')
                if n in pairs and en.get('audio'):
                    path = os.path.join(d, en['audio'])
                    write_json(path, pairs[n][1])
                    man['files'][en['audio']] = {'sha256': sha256_file(path), 'bytes': os.path.getsize(path)}
            man['audio_resummarized'] = {
                'schema': AUDIO_SCHEMA, 'from': os.path.basename(raw_audio_log(d)),
                'utc': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                'testbench': git_state(ROOT)}
            write_json(os.path.join(d, 'manifest.json'), man)
            folders.add(os.path.dirname(d))
    differ = 0
    for f in sorted(folders):
        if is_det_folder(f):
            differ += print_diffs(os.path.basename(f), write_exact(f))
    print(f'baseline resummarize: {len(runs) - bad} of {len(runs)} runs rebuilt'
          + (' and written' if args.write else ' (checked only; --write replaces the summaries)')
          + (f'; exact.json rewritten: {differ} pair(s) of stored runs DIFF (above)' if differ else ''))
    return 1 if bad or differ else 0


def _unit_folders(root):
    """{unit: folder} under ROOT: ROOT itself when it holds stored runs (a scenario or set folder), else its
    subfolders that do (a <client>/<env> folder); {} for a missing or empty folder."""
    if not os.path.isdir(root):
        return {}
    if stored_runs(root):
        return {os.path.basename(os.path.normpath(root)): root}
    return {u: os.path.join(root, u) for u in sorted(os.listdir(root))
            if os.path.isdir(os.path.join(root, u)) and stored_runs(os.path.join(root, u))}


def _image(man):
    """What makes a stored run's client image: the exe's SHA-256 and the DLLs beside it."""
    c = man.get('client') or {}
    return c.get("exe_sha256"), tuple(dlls_key(c.get("dlls") or []))


def check_recapture_cmd(args):
    """check-recapture NEW OLD: a re-capture for a stored field (test-plan section 7.2) against the stored runs it
    is to join or replace. NEW and OLD: a scenario or set folder each (paired whatever their names), or a
    <client>/<env> folder each (its units paired by name). Per unit: NEW's runs exact against each other (the values
    compared: exact_pairs), the same client image as OLD's (exe and DLLs), and every NEW run against every OLD run,
    per scenario (the union of every run's): every layer exact with no declared deviation applied (a re-capture is
    the same image; exact_compare_scenario: the audio values NOTHING COMPARED where OLD is schema 1, compared where
    OLD kept a raw log, rebuilt by resummarized; a kept raw log that cannot be rebuilt is a problem), and the audio
    summary equal on every schema-1 field (audio_schema1). NEW's summaries must be schema 2. Exit 0 only when all of
    it holds, both sides have units, every unit is on both sides and some scenario was compared."""
    import e2e
    mask = e2e.load_shot_mask()
    new_root, old_root = args.names
    new_units, old_units = _unit_folders(new_root), _unit_folders(old_root)
    for root, units in ((new_root, new_units), (old_root, old_units)):
        if not units:
            print(f'baseline check-recapture: no stored runs in {root}' + ('' if os.path.isdir(root) else
                                                                          ' (no such folder)'))
    if not new_units or not old_units:
        return 1
    if stored_runs(new_root) and stored_runs(old_root):        # two run folders: paired whatever their names
        new_units = {next(iter(old_units)): new_root}
    exact, bad, lines = 0, 0, 0                 # scenarios exact; DIFF lines (units or scenarios); scenarios checked
    for unit in sorted(set(new_units) | set(old_units)):
        if unit not in new_units or unit not in old_units:
            print(f'{unit}: DIFF only in {"the re-capture" if unit in new_units else "the stored runs"}')
            bad += 1
            continue
        new = [(r, _load_run_exact(os.path.join(new_units[unit], r, 'manifest.json')))
               for r in stored_runs(new_units[unit])]
        old = [(r, _load_run_exact(os.path.join(old_units[unit], r, 'manifest.json')))
               for r in stored_runs(old_units[unit])]
        unit_problems, unit_said = [], set()
        images = {_image(run['man']) for _, run in new + old}
        if len(images) > 1:
            unit_problems.append('the client images differ (exe or DLLs): a re-capture is the same image')
        if len(new) > 1:
            for ra, rb, res in exact_pairs(new):
                for n, (same, text) in res.items():
                    if not same:
                        unit_problems.append(f'the re-capture\'s runs {ra} vs {rb} differ: {n}: {text}')
                    unit_said.update((n, f'the re-capture\'s runs {ra} vs {rb}: {x}') for x in listed_in(text))
        raw_old, raw_bad = {}, {}
        for r, run in old:
            pairs, why = resummarized(os.path.join(old_units[unit], r), run['man'])
            if pairs:
                wrong = next(((n, 'no slice for the scenario' if new_a is None else audio_schema1_diff(old_a, new_a))
                              for n, (old_a, new_a) in pairs.items()
                              if new_a is None or audio_schema1_diff(old_a, new_a)), None)
                if wrong:                   # rebuilt, but not the summary stored: never a silent schema 1
                    raw_bad[r] = f'{wrong[0]}: the rebuilt summary differs from the stored one in {wrong[1]}'
                else:
                    raw_old[r] = pairs
            elif raw_audio_log(os.path.join(old_units[unit], r)) is not None:
                raw_bad[r] = why            # kept a raw log that cannot be rebuilt: never a silent schema 1
        unit_problems += [f'stored run {r}: its raw audio log cannot be rebuilt: {why}' for r, why in raw_bad.items()]
        names = []
        for _, run in new + old:
            names += [n for n in run['scenarios'] if n not in names]
        if not names:
            print(f'{unit}: DIFF no scenarios in the runs' + ''.join(f'; {p}' for p in unit_problems))
            bad += 1
            continue
        for name in names:
            problems, words, compared = list(unit_problems), set(), 0
            said = {x for n, x in unit_said if n == name}
            for rn, a in new:
                sa = a['scenarios'].get(name)
                if sa is None:
                    problems.append(f'missing in the re-capture {rn}')
                    continue
                na = sa['audio_by_cut'].get('stored')
                if na is not None and (na.get('schema') or 1) < 2:
                    problems.append(f'the re-capture {rn}\'s summary is schema {na.get("schema") or 1}')
                for ro, b in old:
                    sb = b['scenarios'].get(name)
                    if sb is None:
                        problems.append(f'missing in stored run {ro}')
                        continue
                    nb = sb['audio_by_cut'].get('stored')
                    if (na is None) != (nb is None):
                        problems.append(f'{rn} vs {ro}: audio summary in one only')
                    elif na is not None:
                        d = audio_schema1_diff(na, nb)
                        if d:
                            problems.append(f'{rn} vs {ro}: schema-1 audio field {d} differs')
                    if name in raw_old.get(ro, {}) and raw_old[ro][name][1] is not None:
                        sb = dict(sb, audio_by_cut={'stored': raw_old[ro][name][1]})
                    declared = {}
                    same, diffs, summary = exact_compare_scenario(
                        dict(sa, build=a['build']), dict(sb, build=b['build']), mask=mask, audio_cut=a['audio_cut'],
                        deviated=declared, sides=("the re-capture's", "the stored run's"))
                    compared += 1
                    if declared:
                        problems.append(f'{rn} vs {ro}: declared deviation(s) applied ({deviations.report_text(declared)})'
                                        ': a re-capture is the same image')
                    if same:
                        words.add(same_word({}, summary))
                        said.update(x for x in summary.split(', ') if x.startswith((MASKED_PIXELS, LISTED)))
                    else:
                        problems.append(f'{rn} vs {ro}: ' + '; '.join(diffs))
            lines += 1
            if problems:
                bad += 1
                print(f'{unit}/{name}: DIFF {problems[0]}' + (f' (+{len(problems) - 1} more)' if len(problems) > 1
                                                              else ''))
            else:
                exact += 1
                print(f'{unit}/{name}: {" / ".join(sorted(words))}, schema-1 audio fields equal ({compared} pairs)'
                      + ''.join(f', {x}' for x in sorted(said)))
    print(f'baseline check-recapture: {exact} of {lines} scenarios exact against the stored runs with every '
          'schema-1 audio field equal' + (f'; {bad} DIFF' if bad else '') + ('; NOTHING COMPARED' if not lines else ''))
    return 1 if bad or not lines else 0


def list_store(args):
    store = store_root(args)
    rows = scenario_dirs(store)
    if not rows:
        print(f'baseline: {store}: no stored runs')
        return 0
    for c, e, s, d in rows:
        runs = stored_runs(d)
        nzp = os.path.join(d, 'noise.json')
        if is_det_folder(d):
            exp = os.path.join(d, EXACT_FILE)
            x = read_json(exp) if os.path.exists(exp) else None
            cells = [v for p in x['pairs'] for v in p['scenarios'].values()] if x else []
            by_list = sum(bool(listed_in(v['what'])) for v in cells)
            summ = ('no exact.json' if x is None else 'det, RUNS DIFFER' if not all(v['same'] for v in cells)
                    else 'det, every pair exact' + (f', {by_list} {LISTED}' if by_list else ''))
        else:
            summ = noise_summary(read_json(nzp)) if os.path.exists(nzp) else 'no noise.json'
        replaced = replaced_by(d)
        summ += f'; {replaced}' if replaced else ''
        print(f'{c}  {e}  {s}: {len(runs)} runs ({runs[0]} .. {runs[-1]}); {summ}' if runs else f'{c} {e} {s}: 0 runs')
    return 0


def _db_snapshot_arg(text):
    import e2e
    return e2e.db_snapshot_arg(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('command', choices=['capture', 'verify', 'list', 'inputs', 'tools', 'compare-runs', 'resummarize',
                                        'check-recapture'])
    ap.add_argument('names', nargs='*')
    ap.add_argument('--store', help="the store's checkout (default machine.py baselines)")
    ap.add_argument('--runs', type=int, help='capture: runs to store per scenario or set (default 2; --live: 3)')
    ap.add_argument('--retries', type=int, default=1, help='capture: failed attempts allowed before giving up (1)')
    ap.add_argument('--det', action='store_true', help='capture: the deterministic method (the default without --live)')
    ap.add_argument('--parallel', type=int, default=1, help='capture: at most N clients at once, each in a lock slot')
    ap.add_argument('--alone', nargs='+', metavar='NAME', help='capture: scenarios each run alone, beside --set')
    ap.add_argument('--exe', metavar='PATH', help='capture: a build other than retail, run in ours-mode (its .map '
                    'beside it), stored as <kind>-<sha8>')
    ap.add_argument('--binding', choices=('shim', 'native'), default='shim',
                    help='capture --exe: shim (default) or native (-HARNESS, no proxies)')
    ap.add_argument('--undeclared', action='append', default=[], metavar='LAYER', choices=sorted(STORED_LAYERS - {'core'}),
                    help='capture --binding native: a layer the client does not declare (repeatable)')
    ap.add_argument('--wait', type=int, default=60, metavar='MIN', help='capture: clientlock.py wait limit (60)')
    ap.add_argument('--allow-dirty', action='store_true', help='capture: with uncommitted harness changes')
    ap.add_argument('--live', nargs='?', const='localhost', metavar='SERVER', help='capture: e2e --live [SERVER]')
    ap.add_argument('--db-snapshot', nargs='?', const=6, type=_db_snapshot_arg, metavar='AVATAR',
                    help="capture: e2e --db-snapshot (an avatar id, or 'schema': the whole net7_user schema)")
    ap.add_argument('--restart', action=argparse.BooleanOptionalAction, default=None,
                    help='capture --live: restart Net7.exe before each run (default: when a scenario is sp_*; '
                         '--no-restart: restore in place)')
    ap.add_argument('--antprox-arg', action='append', metavar='ARG',
                    help="capture --live: e2e --antprox-arg ARG (repeatable; /NOPATCHES: retail unpatched, as ours "
                         "runs; UI-01's creation records differ by Net-7's class patches); the manifest's server records them")
    ap.add_argument('--no-audio', action='store_true', help='capture: without the audio log (e2e --audio is on)')
    ap.add_argument('--camera-track', action='store_true',
                    help="capture: e2e --camera-track (camera-track.txt, the camera's path; camtrack.py compares)")
    ap.add_argument('--no-db-restore', action='store_true',
                    help="capture --live: do not put the store's database state (inputs/db) back before each run")
    ap.add_argument('--write', action='store_true', help='inputs: rewrite inputs/manifest.json from the files; '
                    'resummarize: replace the stored audio summaries (else a check only)')
    ap.add_argument('--save-db', action='store_true',
                    help="inputs: dump the test account's row and its avatars into inputs/db (then --write)")
    ap.add_argument('--apply-db', action='store_true',
                    help="inputs: put inputs/db's state into the local Net-7 database (Net7.exe stopped, restarted)")
    ap.add_argument('--add', nargs='+', metavar='EXE', help='tools: copy EXE into tools/antprox and record it')
    ap.add_argument('--instance', default='bl', help='capture: the clientrun.py instance (default bl)')
    ap.add_argument('--run', help='verify: an e2e run (folder, folders joined by ",", e2e manifest) or a stored manifest')
    ap.add_argument('--client', help='verify --run: the stored client, <kind>-<sha8> (retail-, client-exact-, '
                    'next-transitional-, next-transitional-x64-, next-portable-); default: retail')
    ap.add_argument('--env', help='verify --run: the stored env (<label>-<W>x<H>)')
    ap.add_argument('--audio-only', action='store_true',
                    help='verify --run: the audio verdict alone (test-plan AU-01: streams and 3D sounds in order, '
                         '2D sounds by count), one line a scenario; exit 1 on a DIFF, 4 RETAIL-UNSTABLE')
    ap.add_argument('--allow-stale', action='store_true',
                    help='verify --run: go on when our exe is older than the newest client-source commit')
    ap.add_argument('--exact', action='store_true',
                    help='verify --run: compare with zero tolerance (pixels, draw logs, audio items, packets both ways)')
    ap.add_argument('--split-at', choices=splitgc.POINTS, metavar='GLOBAL_CONNECT',
                    help='verify --exact --run: compare the network and events layers from the client\'s GLOBAL_CONNECT '
                         'on, as always; list what comes before it (a file in the run folder), not judged; NOT '
                         'COMPARABLE for a run without one (splitgc.py)')
    ap.add_argument('--set', help='capture: the scenarios as ONE e2e session a run, stored as this set (no names: '
                                  "e2e's default set); verify --run: compare with this stored set")
    args = ap.parse_intermixed_args(argv)   # names after an option too (capture --set SET NAME...)
    if args.split_at and not (args.command == 'verify' and args.exact and args.run):
        ap.error('--split-at is for verify --exact --run')
    if args.command == 'capture':
        if not args.names and not args.set and not args.alone:
            ap.error('capture NAME... | capture --set SET [NAME...] [--alone NAME...]')
        if args.live and args.exe is not None:
            ap.error('capture --live is the old method: no --exe')
        if args.binding == 'native' and (args.exe is None or args.live):
            ap.error('--binding native needs --exe, and not --live: retail runs only as the shim')
        if args.undeclared and args.binding != 'native':
            ap.error('--undeclared is for --binding native')
        if args.live:
            if args.det or args.alone:
                ap.error('capture --live is the old method: no --det, no --alone')
            return capture_live(args)
        for name in ('antprox_arg', 'db_snapshot', 'camera_track', 'no_audio', 'no_db_restore', 'restart'):
            if getattr(args, name) not in (None, False):
                ap.error(f'capture --{name.replace("_", "-")} is for capture --live (the old method)')
        return capture(args)
    if args.command == 'compare-runs':
        if len(args.names) != 2:
            ap.error('compare-runs A B')
        return compare_runs_cmd(args)
    if args.command == 'verify':
        if args.exact and not args.run:
            ap.error('verify --exact requires --run')
        return (verify_exact_run(args) if args.exact else verify_run(args)) if args.run else verify_store(args)
    if args.command == 'resummarize':
        if not args.names:
            ap.error('resummarize RUN... (stored run folders, or scenario / set folders)')
        return resummarize_cmd(args)
    if args.command == 'check-recapture':
        if len(args.names) != 2:
            ap.error('check-recapture NEW OLD (scenario / set folders, or <client>/<env> folders)')
        return check_recapture_cmd(args)
    if args.command == 'inputs':
        return inputs_cmd(args)
    if args.command == 'tools':
        return tools_cmd(args)
    return list_store(args)


if __name__ == '__main__':
    sys.exit(main())
