"""The audio event log (test-plan C2): the MSS32.DLL logging proxy's build and its log's reader.

    python tools/harness/audiolog.py gen [--dll PATH]          regenerate mss32log.c's forwarded-export block
    python tools/harness/audiolog.py build [--pool 1]          mss32log.c -> build/mss32log/mss32.dll (VC6 VM)
    python tools/harness/audiolog.py summary LOG [--data DIR]  events by kind, the distinct sounds (named)
    python tools/harness/audiolog.py sequence LOG [--data DIR] the ordered start / stop list, timing stripped
    python tools/harness/audiolog.py diff A B [--all] [--time-tol MS] [--float-tol X] [--data DIR]
                                                               the first difference of two logs' sequences
    python tools/harness/audiolog.py observer NATIVE OBSERVER [--examples N] [--float-tol X]
                                                               a native client's own audio.jsonl against the passive
                                                               proxy's audio-observer.jsonl (an experiment, below)

LOG is an audio.jsonl (e2e.py --audio leaves it in the run folder) or a run folder holding one.

The proxy (tools/harness/mss32log.c) is placed by clientrun.Inst.use_audio_log in an instance folder: the game's
Mss32.dll copied there as mss32r.dll, the proxy over Mss32.dll, MSS32LOG_FILE naming the log. It exports every
one of the real DLL's 344 names (Miles 6.1a), logs the client's calls of the ones written out in mss32log.c and
jumps straight to the real DLL for the rest. `gen` writes the jump block from the DLL's export table (names and
argument bytes from the decorated names); `build` compiles it the way run_reference.py builds d3d8shot and
checks that the built DLL exports exactly the real one's names (a wrapper with the wrong argument bytes would
export another name).

Names: a memory sample is logged by content (size and FNV-1a 64 hash); --data DIR (default machine.py
client_data's Data) names it: every loose .wav / .mp3 under DIR and every entry of DIR's MIX1 mix files whose
size matches a logged sample is hashed, and the matches cached in .work/audio-names.json.

sequence: one line per start / stop / end / pause / resume / close event: the event, the handle's kind (s 2D
sample, t 3D sample, m stream) and its sound (the stream's file, the sample's name or hash:size). It is what
AU-01 compares; --kinds mt keeps only those handle kinds (retail's 2D UI sounds follow the virtual cursor's
hovers, so their order and count vary run to run: README "Audio log"). diff --time-tol MS also compares each
item's time (ms since the log opened) within MS; diff --counts compares each sound's start / stop counts with
the order ignored; diff --all compares every event's fields instead (i, t, tick, f and the position fields left
out; floats within --float-tol, default 0).

observer (an experiment, README "Passive mode"): a native client's own audio.jsonl against the audio-observer.jsonl the
passive proxy (MSS32LOG_PASSIVE=1, e2e.py --binding native --audio-observer) wrote in the same run. The events both logs
have are lined up in order (by event and handle), and per event kind it counts equal, -0 against 0 (the VC6 proxy prints
-0.0 as 0), different field values, and only in one; it says what it did not compare (frames, the real-time clocks,
positions) and never says SAME when it lined nothing up. Exit 0 SAME, 1 DIFFERENT, 2 NOT COMPARABLE / NOTHING COMPARED.
"""
import argparse
import json
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(HERE, 'mss32log.c')
OUT_DIR = os.environ.get('ENB_MSS32LOG_OUT') or os.path.join(REPO, 'build', 'mss32log')
NAMES = os.path.join(REPO, '.work', 'audio-names.json')
LOG_NAME = 'audio.jsonl'

SEQ_EVENTS = ('start', 'stop', 'end', 'pause', 'resume', 'close')
VOLATILE = {'i', 't', 'tick', 'f', 'pos', 'len', 'pos_ms', 'len_ms'}


def _machine(key):
    sys.path.insert(0, HERE)
    import machine
    return machine.get(key)


def real_dll():
    return os.path.join(_machine('client_data'), 'release', 'Mss32.dll')


# ------------------------------------------------------------------ gen / build

def logged_names(src=None):
    """The C names mss32log.c writes out itself (D ... NAME( and SETTER(NAME, ...))."""
    text = open(src or SRC, encoding='utf-8').read()
    text = re.sub(r'/\* GENERATED-BEGIN.*?GENERATED-END \*/', '', text, flags=re.S)
    names = set(re.findall(r'^D [\w ]+?\b__stdcall (\w+)\(', text, flags=re.M))
    names |= set(re.findall(r'^SETTER\((\w+),', text, flags=re.M))
    return names


def exports(dll):
    """[(ordinal, exported name)] of a PE's export table (a small reader: no pefile needed)."""
    data = open(dll, 'rb').read()
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    nsec = struct.unpack_from('<H', data, pe + 6)[0]
    opt = pe + 24
    exp_rva = struct.unpack_from('<I', data, opt + 96)[0]
    secs = []
    for k in range(nsec):
        o = opt + struct.unpack_from('<H', data, pe + 20)[0] + 40 * k
        vsize, va, rsize, raw = struct.unpack_from('<IIII', data, o + 8)
        secs.append((va, max(vsize, rsize), raw))

    def off(rva):
        for va, size, raw in secs:
            if va <= rva < va + size:
                return rva - va + raw
        raise ValueError(f'rva {rva:#x} outside the sections')
    e = off(exp_rva)
    base, nfun, nnames, afun, anames, aords = struct.unpack_from('<IIIIII', data, e + 16)
    out = []
    for k in range(nnames):
        nrva = struct.unpack_from('<I', data, off(anames) + 4 * k)[0]
        o = off(nrva)
        name = data[o:data.index(b'\0', o)].decode('ascii')
        out.append((base + struct.unpack_from('<H', data, off(aords) + 2 * k)[0], name))
    return sorted(out)


def c_form(name):
    """An exported name -> (convention, C name, argument bytes)."""
    m = re.fullmatch(r'_(\w+)@(\d+)', name)
    if m:
        return '__stdcall', m.group(1), int(m.group(2))
    m = re.fullmatch(r'@(\w+)@(\d+)', name)
    if m:
        return '__fastcall', m.group(1), int(m.group(2))
    if re.fullmatch(r'[A-Za-z_]\w*', name):
        return '__cdecl', name, 0
    raise ValueError(f'{name}: not a C export name')


def thunk(conv, cname, args, watched):
    """The forwarded export of one name: a naked jump through the resolved pointer. A watched one (milesimports.NAMES,
    a real-time getter or callback registration) first reports its caller to Miles_Realtime, every register and the
    flags kept, so the real DLL sees the call unchanged."""
    head = f'D __declspec(naked) void {conv} {cname}({args}) {{'
    jump = f' __asm jmp dword ptr [p_{cname}] }}'
    if watched is None:
        return head + jump
    return (head + ' __asm pushfd __asm pushad __asm push dword ptr [esp + 36]'
            f' __asm push {watched} __asm call Miles_Realtime __asm popad __asm popfd' + jump)


def gen(dll):
    import milesimports
    logged = logged_names()
    both = sorted(logged & set(milesimports.NAMES))
    if both:
        raise SystemExit(f'mss32log.c writes out names that milesimports.py lists as real-time: {both}')
    watched = {}                # name -> its index in Realtime_Names
    lines = ['/* GENERATED-BEGIN: python tools/harness/audiolog.py gen (from the game\'s Mss32.dll exports) */']
    table = []
    seen = set()
    for _, name in exports(dll):
        conv, cname, nbytes = c_form(name)
        lines.append(f'static FARPROC p_{cname};')
        table.append(f'    {{"{name}", &p_{cname}}},')
        if cname in logged:
            seen.add(cname)
            continue
        if conv == '__fastcall' and nbytes:
            raise SystemExit(f'{name}: a fastcall export with arguments: write its thunk by hand')
        args = ', '.join(f'int a{k}' for k in range(nbytes // 4)) or 'void'
        if cname in milesimports.NAMES:
            watched[cname] = len(watched)
        lines.append(thunk(conv, cname, args, watched.get(cname)))
    missing = sorted(set(milesimports.NAMES) - set(watched))
    if missing:
        raise SystemExit(f'milesimports.py lists names the DLL does not export: {missing}')
    unknown = sorted(logged - seen)
    if unknown:
        raise SystemExit(f'mss32log.c writes out names the DLL does not export: {unknown}')
    lines.append('static const char *const Realtime_Names[] = {' + ', '.join(f'"{n}"' for n in watched) + '};')
    lines.append(f'#define REALTIME_COUNT {len(watched)}')
    lines.append('static const struct { const char *name; FARPROC *p; } Table[] = {')
    lines += table
    lines.append('};')
    lines.append('/* GENERATED-END */')
    text = open(SRC, encoding='utf-8').read()
    new = re.sub(r'/\* GENERATED-BEGIN.*?GENERATED-END \*/', lambda m: '\n'.join(lines), text, flags=re.S)
    with open(SRC, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)
    print(f'{SRC}: {len(table)} exports, {len(seen)} logged, {len(table) - len(seen)} forwarded')


def build(pool):
    import machine
    sys.path.insert(0, machine.enb('tools', 'vc6'))      # VC6 builds the proxy (the EnB tree's tools)
    import vc6
    import importer as I
    os.makedirs(OUT_DIR, exist_ok=True)
    shutil.copy(SRC, os.path.join(OUT_DIR, 'mss32log.c'))
    for f in ('mss32.dll', 'build.log', 'exports.txt'):
        if os.path.exists(os.path.join(OUT_DIR, f)):
            os.remove(os.path.join(OUT_DIR, f))

    def go():
        w = vc6.WORK + '\\mss32log'
        vc6.run_bat([f'if exist "{w}" rmdir /s /q "{w}"', f'mkdir "{w}"'])
        vc6.scp(os.path.join(OUT_DIR, 'mss32log.c'), vc6.remote(w + '\\mss32log.c'))
        vc6.run_bat([f'cd /d "{w}"',
                     'cl /nologo /c /MT /O2 /W3 mss32log.c > build.log 2>&1',
                     'link /nologo /dll /machine:ix86 /out:mss32.dll mss32log.obj kernel32.lib user32.lib >> build.log 2>&1',
                     'dumpbin /exports mss32.dll > exports.txt 2>&1'])
        for f in ('mss32.dll', 'build.log', 'exports.txt'):
            try:
                vc6.scp(vc6.remote(w + '\\' + f), os.path.join(OUT_DIR, f))
            except BaseException as e:      # noqa: BLE001 - report what the VM produced
                print(f'{f}: not copied ({e})')
        vc6.ssh(f'cmd /c rmdir /s /q "{w}"', check=False)

    if pool:
        with I.pool_lease(pool):
            go()
    else:
        go()
    print(open(os.path.join(OUT_DIR, 'build.log'), encoding='latin1').read().strip()[-1500:])
    built = os.path.join(OUT_DIR, 'mss32.dll')
    if not os.path.exists(built):
        raise SystemExit('no mss32.dll built')
    mine, real = exports(built), exports(real_dll())
    names_m, names_r = {n for _, n in mine}, {n for _, n in real}
    print(f'exports: {len(mine)} built, {len(real)} real; missing {sorted(names_r - names_m)[:10]}, '
          f'extra {sorted(names_m - names_r)[:10]}')
    same_ord = sum(1 for a, b in zip(mine, real) if a == b)
    print(f'ordinals: {same_ord} of {len(real)} the same')
    if names_m != names_r:
        raise SystemExit('the export names differ from the real DLL\'s')


# ------------------------------------------------------------------ the log

class LoggedFloat(float):
    """A float of the log that keeps the text it was logged as (`text`): the 3D floats' digest
    (baseline.audio_summary, schema 2) is of the logged text, not of a re-printed value."""

    def __new__(cls, text):
        x = super().__new__(cls, text)
        x.text = text
        return x


class LoggedInt(int):
    """The one integer whose logged text an int loses: "-0" (a float the proxy printed as -0). Equal to 0, written
    back as 0, with the logged text kept (`text`) for the 3D floats' digest."""

    def __new__(cls, text):
        x = super().__new__(cls, text)
        x.text = text
        return x


def _parse_int(text):
    return LoggedInt(text) if text == '-0' else int(text)


def load(path):
    """The events of an audio.jsonl (or of the run folder holding one; a stored run's audio.jsonl.gz is read too).
    Floats are LoggedFloat: equal to the plain float, with the logged text kept; a "-0" is a LoggedInt (0, its text
    kept): the 3D floats' digest covers the text as logged."""
    if os.path.isdir(path):
        plain = os.path.join(path, LOG_NAME)
        path = plain if os.path.isfile(plain) or not os.path.isfile(plain + '.gz') else plain + '.gz'
    events = []
    if path.endswith('.gz'):
        import gzip
        f = gzip.open(path, 'rt', encoding='utf-8', errors='replace')
    else:
        f = open(path, encoding='utf-8', errors='replace')
    with f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line, parse_float=LoggedFloat, parse_int=_parse_int))
            except ValueError:
                events.append({'ev': 'bad-line', 'text': line[:200]})   # a line cut by the client's kill
    return events


def fnv64(data):
    x = 0xcbf29ce484222325
    for b in data:
        x = ((x ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return f'{x:016x}'


def _mix_entries(path):
    """[(name, offset, size)] of a MIX1 file (Renegade's mix format: header offset, names offset)."""
    with open(path, 'rb') as f:
        head = f.read(16)
        if head[:4] != b'MIX1':
            return []
        ho, no = struct.unpack_from('<II', head, 4)
        f.seek(ho)
        n = struct.unpack('<I', f.read(4))[0]
        ents = [struct.unpack('<III', f.read(12)) for _ in range(n)]
        f.seek(no)
        m = struct.unpack('<I', f.read(4))[0]
        names = []
        for _ in range(m):
            ln = f.read(1)[0]
            names.append(f.read(ln).rstrip(b'\0').decode('latin1'))
    return [(nm, off, sz) for nm, (_, off, sz) in zip(names, ents)]


def namer(events, data_dir):
    """{'hash:size': name} for the memory samples of the log, from data_dir's loose files and mixes (cached)."""
    want = {}
    for e in events:
        if e.get('ev') == 'load' and 'hash' in e:
            want.setdefault(e['size'], set()).add(e['hash'])
    try:
        cache = json.load(open(NAMES, encoding='utf-8'))
    except (OSError, ValueError):
        cache = {}
    found = {k: v for k, v in cache.items() if int(k.split(':')[1]) in want and k.split(':')[0] in want[int(k.split(':')[1])]}
    left = {(h, s) for s, hs in want.items() for h in hs if f'{h}:{s}' not in found}
    if not left or not data_dir or not os.path.isdir(data_dir):
        return found
    sizes = {s for _, s in left}
    for top, _, files in os.walk(data_dir):
        for fn in files:
            p = os.path.join(top, fn)
            low = fn.lower()
            if low.endswith(('.wav', '.mp3')):
                if os.path.getsize(p) in sizes:
                    with open(p, 'rb') as f:
                        k = f'{fnv64(f.read())}:{os.path.getsize(p)}'
                    found.setdefault(k, os.path.relpath(p, data_dir).replace('\\', '/'))
            elif low.endswith('.mix'):
                try:
                    ents = _mix_entries(p)
                except (OSError, struct.error, IndexError):
                    continue
                with open(p, 'rb') as f:
                    for nm, off, sz in ents:
                        if sz in sizes:
                            f.seek(off)
                            k = f'{fnv64(f.read(sz))}:{sz}'
                            found.setdefault(k, nm)
    cache.update(found)
    os.makedirs(os.path.dirname(NAMES), exist_ok=True)
    with open(NAMES, 'w', encoding='utf-8') as f:
        json.dump(cache, f, indent=0, sort_keys=True)
    return found


def _kind(h):
    return h[0] if isinstance(h, str) and h[:1].isalpha() else '?'


def sound(e, names):
    snd = e.get('snd', '')
    return names.get(snd, snd)


def sequence(events, names=None, kinds=None):
    """[(event, kind, sound, t)] of the start / stop events, in order; kinds: only these handle kinds ('mt')."""
    names = names or {}
    return [(e['ev'], _kind(e.get('h')), sound(e, names), e.get('t', 0))
            for e in events if e.get('ev') in SEQ_EVENTS and (not kinds or _kind(e.get('h')) in kinds)]


def counts(events, names=None, kinds=None):
    """{(event, kind, sound): how many} of the sequence: what two runs share when only the order varies."""
    out = {}
    for item in sequence(events, names, kinds):
        out[item[:3]] = out.get(item[:3], 0) + 1
    return out


def summary(events, names=None):
    names = names or {}
    kinds, sounds = {}, {}
    for e in events:
        kinds[e.get('ev')] = kinds.get(e.get('ev'), 0) + 1
        if e.get('ev') == 'load' and 'hash' in e:
            k = f'{e["hash"]}:{e["size"]}'
            sounds.setdefault(k, {'name': names.get(k, ''), 'kind': _kind(e.get('h')), 'loads': 0, 'starts': 0})
            sounds[k]['loads'] += 1
        elif e.get('ev') == 'open' and e.get('file'):
            sounds.setdefault(e['file'], {'name': e['file'], 'kind': 'm', 'loads': 0, 'starts': 0})
            sounds[e['file']]['loads'] += 1
        elif e.get('ev') == 'start' and e.get('snd'):
            sounds.setdefault(e['snd'], {'name': names.get(e['snd'], ''), 'kind': _kind(e.get('h')),
                                         'loads': 0, 'starts': 0})
            sounds[e['snd']]['starts'] += 1
    return kinds, sounds


def _close(a, b, tol):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) <= tol
    return a == b


def diff(ea, eb, names=None, all_fields=False, time_tol=None, float_tol=0.0, kinds=None, by_count=False):
    """None when the two logs agree, else (index, item of A or None, item of B or None, why). by_count: the
    per-sound counts of the sequence, order ignored (index is the differing key's rank, items the counts)."""
    names = names or {}
    if by_count:
        ca, cb = counts(ea, names, kinds), counts(eb, names, kinds)
        for k, key in enumerate(sorted(set(ca) | set(cb), key=lambda x: (x[2], x[1], x[0]))):
            if ca.get(key, 0) != cb.get(key, 0):
                return k, key + (ca.get(key, 0),), key + (cb.get(key, 0),), 'different count'
        return None
    if all_fields:
        ia = [e for e in ea if e.get('ev') != 'log']
        ib = [e for e in eb if e.get('ev') != 'log']
        for k, (a, b) in enumerate(zip(ia, ib)):
            keys = (set(a) | set(b)) - VOLATILE
            for key in sorted(keys):
                va, vb = a.get(key), b.get(key)
                if key == 'snd':
                    va, vb = names.get(va, va), names.get(vb, vb)
                tol = float_tol if isinstance(va, float) or isinstance(vb, float) else 0
                if not _close(va, vb, tol):
                    return k, a, b, f'{key}: {va!r} != {vb!r}'
            if time_tol is not None and abs(a.get('t', 0) - b.get('t', 0)) > time_tol:
                return k, a, b, f't: {a.get("t")} vs {b.get("t")} (more than {time_tol} ms apart)'
        n = min(len(ia), len(ib))
        if len(ia) != len(ib):
            return n, ia[n] if n < len(ia) else None, ib[n] if n < len(ib) else None, 'one log ends first'
        return None
    sa, sb = sequence(ea, names, kinds), sequence(eb, names, kinds)
    for k, (a, b) in enumerate(zip(sa, sb)):
        if a[:3] != b[:3]:
            return k, a, b, 'different event'
        if time_tol is not None and abs(a[3] - b[3]) > time_tol:
            return k, a, b, f't: {a[3]} vs {b[3]} (more than {time_tol} ms apart)'
    n = min(len(sa), len(sb))
    if len(sa) != len(sb):
        return n, sa[n] if n < len(sa) else None, sb[n] if n < len(sb) else None, 'one sequence ends first'
    return None


def _fmt(item, count=False):
    if item is None:
        return '-'
    if isinstance(item, tuple) and count:
        return f'{item[0]:<7} {item[1]} {item[2]}  x {item[3]}'
    if isinstance(item, tuple):
        return f'{item[0]:<7} {item[1]} {item[2]}  (t {item[3]} ms)'
    return json.dumps(item)


# ------------------------------------------------------------------ the passive observer (native binding, experiment)

OBSERVER_NAME = 'audio-observer.jsonl'      # the passive proxy's log (mss32log.c MSS32LOG_PASSIVE), beside a run's audio.jsonl
CLOCK_FIELDS = ('i', 't', 'tick', 'f')      # the index, the real-time clocks and the frame: never compared
POSITION_FIELDS = ('pos', 'len', 'pos_ms', 'len_ms')    # a position and a length: a model's (native), Miles' real (observer)
RESYNC_WINDOW = 64                          # how far either log is looked into for the next event the other has
_ABSENT = object()
# the float fields of the 3D events, where the native client's -0 stands against the VC6 proxy's 0 (its printf writes
# -0.0 as 0); a -0 anywhere else, or a 0 against a -0 the other way round, is a difference
FLOAT_FIELDS_3D = {'position': ('x', 'y', 'z'), 'orientation': ('fx', 'fy', 'fz', 'ux', 'uy', 'uz'),
                   'velocity': ('dx', 'dy', 'dz', 'mag'), 'distances': ('max', 'min'), 'cone': ('inner', 'outer'),
                   'effects': ('v',)}


def _sha256(path):
    import hashlib
    try:
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                h.update(block)
        return h.hexdigest()
    except OSError:
        return None


def observer_record(proxy):
    """The `audio_observer` record an e2e --audio-observer run carries (every result-NAME.json and the --manifest). Its
    presence marks the run an experiment: baseline.py capture refuses it, verify and compare-runs print
    `AUDIO-OBSERVER: ...` and verify's RES token is EXPERIMENT. proxy: the built mss32.dll."""
    return {'mode': 'passive', 'log': OBSERVER_NAME, 'proxy': proxy, 'proxy_sha256': _sha256(proxy) if proxy else None}


def observer_label(rec):
    """'AUDIO-OBSERVER: passive mss32log <sha8>' (the line baseline.py prints for a run that has the record)."""
    return f'AUDIO-OBSERVER: passive mss32log {((rec or {}).get("proxy_sha256") or "unknown")[:8]}'


def _is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _negative(x):
    """Whether a logged number has a minus sign, a zero's too ("-0" of the native client; VC6's printf writes 0)."""
    text = getattr(x, 'text', None)
    if text is not None:
        return text.startswith('-')
    import math
    return math.copysign(1.0, x) < 0


def _same_value(a, b, tol):
    """Equal values; a JSON boolean is equal only to a boolean (never to 0 or 1)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _is_number(a) and _is_number(b):
        return abs(a - b) <= tol
    return a == b


def _show(v):
    """A value as the log wrote it (a zero keeps its sign: LoggedInt / LoggedFloat remember their text)."""
    return getattr(v, 'text', None) or repr(v)


def _event_key(e):
    return (e.get('ev'), e.get('h'), e.get('n'))


def _run_of(ka, kb, i, j, limit=32):
    """How many keys from ka[i] and kb[j] on are the same, and how many of the next LIMIT positions are: a way back in
    step that lines up more of what follows scores higher (a tuple, compared)."""
    run = 0
    while run < limit and i + run < len(ka) and j + run < len(kb) and ka[i + run] == kb[j + run]:
        run += 1
    return run, sum(1 for k in range(limit) if i + k < len(ka) and j + k < len(kb) and ka[i + k] == kb[j + k])


def align(keys_a, keys_b, window=RESYNC_WINDOW, gaps=None):
    """Lines two key lists up in order: ([(i, j)] pairs, the unpaired indexes of A, those of B). Where they differ, the
    cheapest way back in step is taken: drop di events of A and dj of B, di and dj within WINDOW, the next event the two
    then share. Of several equally cheap ways (dropping one of A's events or one of B's) the one that lines up more of the
    events after it wins. With none within WINDOW the whole rest is looked at (a longer insertion does not put the rest
    out of step; each such jump is appended to GAPS as (i, j, di, dj)); with none at all the rest of both is unpaired."""
    import bisect
    window = max(0, int(window))
    at = {}
    for j, k in enumerate(keys_b):
        at.setdefault(k, []).append(j)

    def ways(i, j, limit):
        best, found = None, []
        for di in range(0, min(limit, len(keys_a) - i - 1) + 1):
            if best is not None and di > best:
                break
            where = at.get(keys_a[i + di])
            if not where:
                continue
            p = bisect.bisect_left(where, j)
            if p == len(where) or where[p] - j > limit:
                continue
            cost = di + where[p] - j
            if best is None or cost < best:
                best, found = cost, [(di, where[p] - j)]
            elif cost == best:
                found.append((di, where[p] - j))
        return best, found

    pairs, only_a, only_b = [], [], []
    i = j = 0
    while i < len(keys_a) and j < len(keys_b):
        if keys_a[i] == keys_b[j]:
            pairs.append((i, j))
            i += 1
            j += 1
            continue
        best, found = ways(i, j, window)
        wide = best is None
        if wide:
            best, found = ways(i, j, max(len(keys_a) - i, len(keys_b) - j))
            if best is None:
                break                   # nothing either has again: the rest of both is unpaired
        di, dj = max(found, key=lambda w: (_run_of(keys_a, keys_b, i + w[0], j + w[1]), -w[0]))
        if wide and gaps is not None:
            gaps.append((i, j, di, dj))
        only_a.extend(range(i, i + di))
        only_b.extend(range(j, j + dj))
        i += di
        j += dj
    only_a.extend(range(i, len(keys_a)))
    only_b.extend(range(j, len(keys_b)))
    return pairs, only_a, only_b


def pair_loosely(pairs, only_a, only_b, ev_a, ev_b):
    """The events left unpaired between two paired ones (the same call under another handle, say), paired in order when
    their event names are the same: -> (all pairs in order, the unpaired of A, the unpaired of B)."""
    import bisect
    anchors_a, anchors_b = [p[0] for p in pairs], [p[1] for p in pairs]
    gap_a, gap_b = {}, {}
    for i in only_a:
        gap_a.setdefault(bisect.bisect_left(anchors_a, i), []).append(i)
    for j in only_b:
        gap_b.setdefault(bisect.bisect_left(anchors_b, j), []).append(j)
    loose, left_a, left_b = [], [], []
    for g in sorted(set(gap_a) | set(gap_b)):
        mine, theirs, at = gap_a.get(g, []), gap_b.get(g, []), 0
        for i in mine:
            for k in range(at, len(theirs)):
                if ev_a[i] == ev_b[theirs[k]]:
                    loose.append((i, theirs[k]))
                    left_b.extend(theirs[at:k])
                    at = k + 1
                    break
            else:
                left_a.append(i)
        left_b.extend(theirs[at:])
    return sorted(pairs + loose), sorted(left_a), sorted(left_b)


def _blank_kind():
    return {'native': 0, 'observer': 0, 'pairs': 0, 'equal': 0, 'negzero': 0, 'different': 0, 'only_native': 0,
            'only_observer': 0, 'fields': {}, 'negzero_fields': 0,
            'examples': {'different': [], 'negzero': [], 'only_native': [], 'only_observer': []}}


def _problem_text(p):
    line, why, text = p
    return (f'line {line}: ' if line else '') + why + (f' ({text})' if text else '')


def _checked(events, who, problems):
    """EVENTS without what is not an event (a bad-line of audiolog.load, a JSON value that is not an object, an object
    without a string "ev"), and PROBLEMS (the ones read_checked found) plus these: [(line or None, why, text)]."""
    clean, found = [], list(problems or ())
    for k, e in enumerate(events):
        if isinstance(e, dict) and e.get('ev') == 'bad-line':
            found.append((e.get('line'), 'not JSON (a line cut off)', str(e.get('text', ''))[:60]))
        elif not isinstance(e, dict):
            found.append((None, f'event {k} is not a JSON object', str(e)[:60]))
        elif not isinstance(e.get('ev'), str):
            found.append((e.get('line'), f'event {k} has no "ev"', json.dumps(e)[:60]))
        else:
            clean.append(e)
    return clean, found


def observer_compare(native, observer, float_tol=0.0, examples=3, window=RESYNC_WINDOW, problems=None):
    """The events two logs of one native run have in common, in order: the client's own audio.jsonl (native) and the
    passive proxy's audio-observer.jsonl (observer), as audiolog.load or read_checked reads them (problems: what
    read_checked could not read, {'native': [...], 'observer': [...]}). -> a dict: 'verdict' (NOT COMPARABLE, NOTHING
    COMPARED, DIFFERENT, SAME EXCEPT -0 or SAME), 'rc' (0, 1, 2), 'kinds' ({event: counts and examples}), 'not_compared'
    (what was left out, in words), 'window' (the one used) and 'lines' (the report). A log with an unreadable line or no
    header is NOT COMPARABLE, its table still printed. Never SAME when no event was lined up."""
    problems = problems or {}
    native, bad_n = _checked(native, 'native', problems.get('native'))
    observer, bad_o = _checked(observer, 'observer', problems.get('observer'))
    window = max(0, int(window))
    head_n = next((e for e in native if e.get('ev') == 'log'), None)
    head_o = next((e for e in observer if e.get('ev') == 'log'), None)
    out = {'kinds': {}, 'pairs': 0, 'not_compared': [], 'headers': {'native': head_n, 'observer': head_o},
           'window': window, 'unreadable': {'native': bad_n, 'observer': bad_o}}

    def refuse(why):
        out.update(verdict='NOT COMPARABLE', rc=2, why=why)
        out['lines'] = [f'OBSERVER NOT COMPARABLE: {why}']
        return out
    if not head_o or not head_o.get('passive'):
        return refuse('the observer log has no passive header ("passive":1): it is not a log of mss32log.c in passive '
                      'mode (MSS32LOG_PASSIVE=1), whose events are not the ones the client wrote itself')
    if head_n and head_n.get('passive'):
        return refuse('the native log is a passive proxy log: give the client\'s own audio.jsonl first')
    if not head_n:
        bad_n.append((None, 'no header line (ev "log"): the log is cut off at its start or is not an audio log', ''))
    ev_n = [e for e in native if e.get('ev') != 'log']
    ev_o = [e for e in observer if e.get('ev') != 'log']
    kinds_n, kinds_o = {e.get('ev') for e in ev_n}, {e.get('ev') for e in ev_o}
    common = kinds_n & kinds_o
    kinds = out['kinds']
    for e in ev_n:
        kinds.setdefault(e.get('ev'), _blank_kind())['native'] += 1
    for e in ev_o:
        kinds.setdefault(e.get('ev'), _blank_kind())['observer'] += 1
    for name in kinds_n - kinds_o:
        kinds[name]['only_native'] = kinds[name]['native']
    for name in kinds_o - kinds_n:
        kinds[name]['only_observer'] = kinds[name]['observer']
    la = [e for e in ev_n if e.get('ev') in common]         # the kinds both have, in order
    lb = [e for e in ev_o if e.get('ev') in common]
    gaps = []
    pairs, only_a, only_b = align([_event_key(e) for e in la], [_event_key(e) for e in lb], window, gaps)
    pairs, only_a, only_b = pair_loosely(pairs, only_a, only_b, [e.get('ev') for e in la], [e.get('ev') for e in lb])

    def keep(kind, bucket, item):
        if len(kinds[kind]['examples'][bucket]) < examples:
            kinds[kind]['examples'][bucket].append(item)

    for e in ev_n:
        if e['ev'] not in common:
            keep(e['ev'], 'only_native', (e, None, None))
    for e in ev_o:
        if e['ev'] not in common:
            keep(e['ev'], 'only_observer', (None, e, None))
    pos_pairs, frame, frame_at = 0, None, {}        # frame_at: the native frame of each paired event, by observer index
    for i, j in pairs:
        a, b = la[i], lb[j]
        k = kinds[a['ev']]
        k['pairs'] += 1
        out['pairs'] += 1
        frame = a.get('f', frame)
        frame_at[j] = frame
        if any(f in a and f in b for f in POSITION_FIELDS):
            pos_pairs += 1
        diffs, zeros = {}, []
        for key in sorted((set(a) | set(b)) - set(CLOCK_FIELDS) - {'ev'}):
            va, vb = a.get(key, _ABSENT), b.get(key, _ABSENT)
            if va is _ABSENT or vb is _ABSENT:
                diffs[key] = (va, vb)               # a field only one of them has, a position field too
                continue
            if key in POSITION_FIELDS:
                continue                            # both have it: the values are a model's and Miles' own
            tol = float_tol if isinstance(va, float) or isinstance(vb, float) else 0
            if not _same_value(va, vb, tol):
                diffs[key] = (va, vb)
            elif _is_number(va) and _is_number(vb) and va == 0 and vb == 0 and _negative(va) != _negative(vb):
                if key in FLOAT_FIELDS_3D.get(a['ev'], ()) and _negative(va):
                    zeros.append(key)               # the native client's -0 against the proxy's 0, in a 3D float
                else:
                    diffs[key] = (va, vb)
        k['negzero_fields'] += len(zeros)
        for key in diffs:
            k['fields'][key] = k['fields'].get(key, 0) + 1
        if diffs:
            k['different'] += 1
            keep(a['ev'], 'different', (a, b, diffs))
        elif zeros:
            k['negzero'] += 1
            keep(a['ev'], 'negzero', (a, b, zeros))
        else:
            k['equal'] += 1
    for i in only_a:
        kinds[la[i]['ev']]['only_native'] += 1
        keep(la[i]['ev'], 'only_native', (la[i], None, None))
    paired_b = sorted(frame_at)
    for j in only_b:
        kinds[lb[j]['ev']]['only_observer'] += 1
        before = [p for p in paired_b if p < j]
        keep(lb[j]['ev'], 'only_observer', (None, lb[j], frame_at[before[-1]] if before else None))
    total = {key: sum(k[key] for k in kinds.values()) for key in
             ('native', 'observer', 'pairs', 'equal', 'negzero', 'different', 'only_native', 'only_observer')}
    out['total'] = total
    f_n, f_o = sum('f' in e for e in ev_n), sum('f' in e for e in ev_o)
    out['not_compared'] = [
        f'frames "f": native has it on {f_n} of {len(ev_n)} events, the observer on {f_o} of {len(ev_o)}'
        + (' (a passive proxy cannot know the frame): the logs are lined up by order, not by frame' if not f_o else ''),
        'i, t, tick: the event index and the two real-time clocks (each log has its own)',
        f'positions and lengths ({", ".join(POSITION_FIELDS)}): the native log holds the client\'s model, Miles\' own are real; '
        f'whether a lined-up event has the field is compared, its value is not (both have it in {pos_pairs} events)']
    if kinds_n ^ kinds_o:
        out['not_compared'].append('events of kinds only one log has (not lined up, counted per kind above): '
                                   + ', '.join(sorted(kinds_n ^ kinds_o)))
    for i, j, di, dj in gaps:
        out['not_compared'].append(f'got back in step after more than {window} events: {di} native event(s) from native '
                                   f'event {la[i].get("i")} and {dj} observer event(s) from observer event '
                                   f'{lb[j].get("i")} are only in their own log')
    if float_tol:
        out['not_compared'].append(f'numbers closer than {float_tol} are taken as equal')
    if bad_n or bad_o:
        named = []
        for who, found in (('native', bad_n), ('observer', bad_o)):
            if found:
                named.append(f'{who}: ' + '; '.join(_problem_text(p) for p in found[:5])
                             + (f'; and {len(found) - 5} more' if len(found) > 5 else ''))
        out.update(verdict='NOT COMPARABLE', rc=2,
                   why='unreadable input (a log cut by the kill, or not an audio log): ' + ' | '.join(named))
    elif not out['pairs']:
        out.update(verdict='NOTHING COMPARED', rc=2)
    elif total['different'] or total['only_native'] or total['only_observer']:
        out.update(verdict='DIFFERENT', rc=1)
    elif total['negzero']:
        out.update(verdict='SAME EXCEPT -0', rc=0)
    else:
        out.update(verdict='SAME', rc=0)
    out['lines'] = observer_lines(out)
    return out


def _brief(e, limit=170):
    text = json.dumps({k: v for k, v in e.items() if k not in ('t', 'tick')}, separators=(',', ':'))
    return text if len(text) <= limit else text[:limit - 3] + '...'


def _field_diff(f, va, vb):
    if va is _ABSENT:
        return f'{f}: absent in native, {_show(vb)} in observer'
    if vb is _ABSENT:
        return f'{f}: {_show(va)} in native, absent in observer'
    return f'{f}: {_show(va)} (native) != {_show(vb)} (observer)'


def observer_lines(out):
    t, h = out['total'], out['headers']
    lines = [f'observer: {t["native"]} native events, {t["observer"]} observer events; {out["pairs"]} lined up in order '
             f'(by event and handle; up to {out["window"]} events ahead are looked at to get back in step, '
             f'the whole rest when none is near)',
             f'  headers: native frames={h["native"].get("frames") if h["native"] else "?"}; observer '
             f'frames={h["observer"].get("frames")} missing={h["observer"].get("missing")} exe={h["observer"].get("exe")}',
             f'  {"event":<18}{"native":>7}{"observer":>9}{"paired":>7}{"equal":>7}{"-0":>5}{"differ":>7}'
             f'{"only nat":>9}{"only obs":>9}']
    for name, k in sorted(out['kinds'].items(), key=lambda kv: (-kv[1]['native'] - kv[1]['observer'], kv[0])):
        lines.append(f'  {name:<18}{k["native"]:>7}{k["observer"]:>9}{k["pairs"]:>7}{k["equal"]:>7}{k["negzero"]:>5}'
                     f'{k["different"]:>7}{k["only_native"]:>9}{k["only_observer"]:>9}')
    lines.append(f'  {"all":<18}{t["native"]:>7}{t["observer"]:>9}{t["pairs"]:>7}{t["equal"]:>7}{t["negzero"]:>5}'
                 f'{t["different"]:>7}{t["only_native"]:>9}{t["only_observer"]:>9}')
    zeros = sum(k['negzero_fields'] for k in out['kinds'].values())
    if zeros:
        lines.append(f'  -0: {zeros} field(s) the native client wrote as -0 and the VC6 proxy as 0 (its printf writes -0.0 '
                     f'as 0), in {t["negzero"]} event(s) that differ in nothing else: counted apart, in neither "equal" '
                     f'nor "differ"')
    for name, k in sorted(out['kinds'].items()):
        shown = [(b, k['examples'][b]) for b in ('different', 'negzero', 'only_native', 'only_observer') if k['examples'][b]]
        if not shown:
            continue
        fields = ', '.join(f'{f} x{n}' for f, n in sorted(k['fields'].items(), key=lambda kv: (-kv[1], kv[0])))
        lines.append(f'  {name}' + (f': differing fields {fields}' if fields else ''))
        for bucket, items in shown:
            for a, b, extra in items:
                if bucket == 'different':
                    what = '; '.join(_field_diff(f, va, vb) for f, (va, vb) in sorted(extra.items()))
                    lines.append(f'    differ  native i={a.get("i")} observer i={b.get("i")}: {what}')
                elif bucket == 'negzero':
                    lines.append(f'    -0      native i={a.get("i")} observer i={b.get("i")}: {", ".join(extra)}')
                elif bucket == 'only_native':
                    lines.append(f'    only in native   i={a.get("i")}' + (f' f={a["f"]}' if 'f' in a else '') + f': {_brief(a)}')
                else:
                    lines.append(f'    only in observer i={b.get("i")}'
                                 + (f' (after native f={extra})' if extra is not None else '') + f': {_brief(b)}')
    lines.append('  not compared:')
    lines += [f'    {line}' for line in out['not_compared']]
    verdict = out['verdict']
    if verdict == 'NOT COMPARABLE':
        lines.append(f'OBSERVER {verdict}: {out["why"]}')
    elif not out['pairs']:
        lines.append(f'OBSERVER {verdict}: no event was lined up ({t["native"]} native, {t["observer"]} observer events)')
    else:
        lines.append(f'OBSERVER {verdict}: {t["equal"]} of {out["pairs"]} lined-up events equal, {t["negzero"]} only -0 against 0, '
                     f'{t["different"]} differ, {t["only_native"]} only in native, {t["only_observer"]} only in the observer')
    return lines


def read_checked(path):
    """(events, problems) of an audio log: like load (floats and "-0" keep their text), but only what is an event (a JSON
    object with a string "ev"); problems are [(line number, why, the line's start)] of every line that is not one: JSON cut
    off, a value that is not an object, an object without "ev"."""
    if os.path.isdir(path):
        plain = os.path.join(path, LOG_NAME)
        path = plain if os.path.isfile(plain) or not os.path.isfile(plain + '.gz') else plain + '.gz'
    if path.endswith('.gz'):
        import gzip
        f = gzip.open(path, 'rt', encoding='utf-8', errors='replace')
    else:
        f = open(path, encoding='utf-8', errors='replace')
    events, problems = [], []
    with f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line, parse_float=LoggedFloat, parse_int=_parse_int)
            except ValueError:
                problems.append((n, 'not JSON (a line cut off)', line[:60]))
                continue
            if not isinstance(e, dict):
                problems.append((n, 'not a JSON object', line[:60]))
            elif not isinstance(e.get('ev'), str):
                problems.append((n, 'no "ev"', line[:60]))
            else:
                events.append(e)
    return events, problems


def observer_cmd(a):
    """audiolog.py observer NATIVE OBSERVER: the run folder or the file of each (a folder gives audio.jsonl, resp.
    audio-observer.jsonl). The observer log is never read as a run's audio.jsonl: a file of that name is refused."""
    def one(path, name):
        path = os.path.join(path, name) if os.path.isdir(path) else path
        if not os.path.isfile(path) and not (name == LOG_NAME and os.path.isfile(path + '.gz')):
            raise SystemExit(f'audiolog observer: {path} not found')
        return path
    native = one(a.native, LOG_NAME)
    observer = one(a.observer, OBSERVER_NAME)
    if os.path.basename(observer) == LOG_NAME:
        raise SystemExit(f'audiolog observer: {observer} is a run\'s audio.jsonl, not the passive proxy\'s {OBSERVER_NAME}')
    if os.path.basename(native) == OBSERVER_NAME:
        raise SystemExit(f'audiolog observer: {native} is the passive proxy\'s log: NATIVE is the client\'s own audio.jsonl')
    (ev_n, bad_n), (ev_o, bad_o) = read_checked(native), read_checked(observer)
    got = observer_compare(ev_n, ev_o, a.float_tol, a.examples, a.window, {'native': bad_n, 'observer': bad_o})
    print('\n'.join(got['lines']))
    return got['rc']


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    g = sub.add_parser('gen')
    g.add_argument('--dll')
    b = sub.add_parser('build')
    b.add_argument('--pool', type=int, default=1)
    for name in ('summary', 'sequence'):
        s = sub.add_parser(name)
        s.add_argument('log')
        s.add_argument('--data')
        s.add_argument('--no-names', action='store_true')
        s.add_argument('--kinds', help='only these handle kinds: s 2D sample, t 3D sample, m stream (e.g. mt)')
    d = sub.add_parser('diff')
    d.add_argument('a')
    d.add_argument('b')
    d.add_argument('--all', action='store_true')
    d.add_argument('--time-tol', type=float)
    d.add_argument('--float-tol', type=float, default=0.0)
    d.add_argument('--data')
    d.add_argument('--no-names', action='store_true')
    d.add_argument('--kinds', help='only these handle kinds: s 2D sample, t 3D sample, m stream (e.g. mt)')
    d.add_argument('--counts', action='store_true', help='compare each sound\'s start / stop counts, not the order')
    o = sub.add_parser('observer')
    o.add_argument('native', help='the client\'s own audio.jsonl (or its run folder)')
    o.add_argument('observer', help='the passive proxy\'s audio-observer.jsonl (or the run folder)')
    o.add_argument('--examples', type=int, default=3, help='examples shown per event kind and difference (default 3)')
    o.add_argument('--float-tol', type=float, default=0.0)
    o.add_argument('--window', type=int, default=RESYNC_WINDOW)
    a = ap.parse_args()
    if a.cmd == 'observer':
        return observer_cmd(a)
    if a.cmd == 'gen':
        return gen(a.dll or real_dll())
    if a.cmd == 'build':
        return build(a.pool)
    data = None if a.no_names else (a.data or os.path.join(_machine('client_data'), 'Data'))
    if a.cmd == 'diff':
        ea, eb = load(a.a), load(a.b)
        names = namer(ea + eb, data)
        r = diff(ea, eb, names, a.all, a.time_tol, a.float_tol, a.kinds, a.counts)
        n = len(sequence(ea, None, a.kinds)) if not a.all else len(ea)
        if r is None:
            print(f'same: {n} {"events" if a.all else "sequence items"}')
            return 0
        k, x, y, why = r
        print(f'first difference at item {k} ({why}):\n  A {_fmt(x, a.counts)}\n  B {_fmt(y, a.counts)}')
        return 1
    ev = load(a.log)
    names = namer(ev, data)
    if a.cmd == 'sequence':
        for item in sequence(ev, names, a.kinds):
            print(f'{item[0]:<7} {item[1]} {item[2]}')
        return 0
    kinds, sounds = summary(ev, names)
    print(f'{len(ev)} events: ' + ', '.join(f'{k} {v}' for k, v in sorted(kinds.items(), key=lambda x: -x[1])))
    print(f'{len(sounds)} distinct sounds:')
    for k, s in sorted(sounds.items(), key=lambda x: (-x[1]['starts'], x[0])):
        print(f'  {s["kind"]} starts {s["starts"]:>4} loads {s["loads"]:>4}  {s["name"] or k}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
