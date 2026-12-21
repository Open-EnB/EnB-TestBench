"""The clock layer's census and frame traces, named and compared (tools/harness/detclock.c; test-plan section 11).

    python tools/harness/detcensus.py show RUN_DIR [--map MAP] [--fn NAME] [--top N] [--md]
        detclock.json of a run, named: per function, its callers (thread, caller, the caller's caller) with counts,
        sleeps' and waits' zero / INFINITE / finite-ms figures, and the threads. client.exe's addresses are named
        with the EnB tree's tools/re/client.py (retail) or with --map (ours: the exe's VC6 map, e.g.
        build/programs/client-exact/client-exact.map of the EnB tree); other modules' as module+offset.
    python tools/harness/detcensus.py frames RUN_A RUN_B
        detclock_frames.txt of two runs: the first frame where the virtual clock, the main thread's hooked-call
        sequence (hash) or its sleeps part, and how many frames agree.
    python tools/harness/detcensus.py align RUN RUN...
        the runs aligned at the sector load (the first frame whose main-thread sleep is >= 500 ms: the 1 ms waits while
        the sector initializes), then the main thread's sleep ms and the clock's step per frame after it compared
        with the first run's
    python tools/harness/detcensus.py draws A.json B.json
        two draw logs' draws classified: equal in place, the same multiset (order), or differing only in the world
        matrix (which draws), and the views and texture_life
    python tools/harness/detcensus.py barrier [--exe EXE] [--map MAP] [--strict]
        the frame barrier's environment for an exe (detclock.c): D3D8SHOT_BARRIER_LOADER=SITE,QUEUE and
        D3D8SHOT_BARRIER_EXIT=START, found in the exe's code or via explicit enb_det_* .map markers (retail's addresses
        without --map; with the exe's map, its own: ours moves them at every link). Prints the assignments, or says
        what it could not find. With --strict, exits 1 if any '#' warning is emitted or any of the 6 switches is missing.
    python tools/harness/detcensus.py releases RUN RUN...
        the WWAudio delayed-release thread's passes (detclock.c's release barrier, detclock.log's "release: pass"
        lines) of each run: frame and virtual ms per pass, and whether every run's passes fall on the first run's frames
    python tools/harness/detcensus.py modules RUN [RUN...] [--module NAME] [--expect-zero]
        detclock.json's per_module: each patched module's hooked calls, per function (every module listed, 0 too);
        --module NAME only that one, and the census's calls / dynamic entries whose ra_where (MODULE+0xOFFSET, the
        offset from the module's load base: the same under ASLR) names it; --expect-zero: exit 1 unless NAME made no
        hooked call and has no such entry (a gate: "0 calls from enb_vfs.dll"), and also when the run's census has no
        per_module (a proxy before it) or NAME was not patched
    python tools/harness/detcensus.py shots RUN_A RUN_B
        every shot_*.json / *.png / frame_*.bmp pair of the two runs by name: draw logs byte for byte, pixels exactly
        (the PNG's decoded rows), and the frame numbers.

RUN_DIR is the folder holding detclock.json (an e2e scenario folder, e.g. .work/runs/X/20261215-232211-world_entry).
"""
import argparse
import collections
import glob
import json
import os
import re
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def enb_root():
    try:
        import machine
        return machine.enb()
    except Exception:       # noqa: BLE001 - the default tree
        return r'C:\EnBDevelopment\EnB'


class Namer:
    """client.exe+0xNNN -> a function name: client.py for retail (batched), a VC6 map for ours."""

    def __init__(self, mapfile=None):
        self.map = None
        self.cache = {}
        if mapfile:
            import symbolize
            self.map = symbolize.load(mapfile)
            self.symbolize = symbolize

    def prepare(self, addrs):
        addrs = sorted({a for a in addrs if a and a not in self.cache})
        if self.map is not None or not addrs:
            return
        tool = os.path.join(enb_root(), 'tools', 're', 'client.py')
        for i in range(0, len(addrs), 200):
            chunk = addrs[i:i + 200]
            out = subprocess.run([sys.executable, tool, 'name'] + [f'0x{a:X}' for a in chunk],
                                 capture_output=True, text=True, cwd=enb_root()).stdout
            for line in out.splitlines():
                m = re.match(r'^0x([0-9A-Fa-f]+)\s+\S+\s+(.*)$', line.strip())
                if m:
                    name = m.group(2).strip()
                    name = re.sub(r'^in ', '', name)
                    self.cache[int(m.group(1), 16)] = name

    def name(self, where, addr):
        if not where:
            return ''
        if not where.lower().startswith('client') or not addr:
            return where
        if self.map is not None:
            n = self.symbolize.name_of(self.map, addr)
            return f'{n} [{addr:X}]'
        n = self.cache.get(addr)
        return f'{n}' if n and n != '?' else where


def load(run):
    p = run if run.endswith('.json') else os.path.join(run, 'detclock.json')
    with open(p, encoding='latin1') as f:
        return json.load(f)


def per_module(census):
    """{module: (total, {function: count}, relocated)} of a census's per_module (None: a census without one); the rows of
    one module name (case-insensitive: a DLL unloaded and loaded again) summed, relocated if any load was."""
    rows = census.get('per_module')
    if rows is None:
        return None
    out, names = {}, {}
    for r in rows:              # a module unloaded and loaded again has a row per load: summed under its name
        key = r['module'].lower()
        name = names.setdefault(key, r['module'])
        total, calls, reloc = out.get(name, (0, {}, False))
        for f, n in r.get('calls', {}).items():
            calls[f] = calls.get(f, 0) + n
        out[name] = (total + r['total'], calls, reloc or bool(r.get('relocated')))
    return out


def where_entries(census, module):
    """The census's calls and dynamic entries whose ra_where names MODULE (case-insensitive): [(section, entry)]."""
    m = module.lower()
    return [(sec, e) for sec in ('calls', 'dynamic') for e in census.get(sec, [])
            if (e.get('ra_where') or '').split('+')[0].lower() == m]


def modules(a):
    bad = 0
    for run in a.runs:
        census = load(run)
        if a.module:
            ents = where_entries(census, a.module)
            print(f'{run}: {len(ents)} calls / dynamic entries with ra_where in {a.module}'
                  + (': ' + ', '.join(f'{e.get("fn")} {e["ra_where"]} x{e.get("count")}' for _, e in ents[:5]) if ents else ''))
            if a.expect_zero and ents:
                bad += 1
        pm = per_module(census)
        if pm is None:
            print(f'{run}: no per_module in detclock.json (a proxy before it)')
            bad += 1
            continue
        names = [m for m in pm if not a.module or m.lower() == a.module.lower()]
        if a.module and not names:
            print(f'{run}: {a.module} was not patched (not in the census\'s modules)')
            bad += a.expect_zero
        for m in names:
            total, calls, reloc = pm[m]
            print(f'{run}: {m}: {total} hooked calls' + (' (relocated)' if reloc else '')
                  + (': ' + ', '.join(f'{f} {n}' for f, n in sorted(calls.items(), key=lambda x: -x[1])) if calls else ''))
            if a.expect_zero and total:
                bad += 1
    return 1 if bad else 0


def hexint(s):
    return int(s, 16) if s else 0


def show(a):
    d = load(a.run)
    namer = Namer(a.map)
    addrs = []
    for e in d['calls']:
        for k in ('ra', 'ra2'):
            if e[k + '_where'].lower().startswith('client'):
                addrs.append(hexint(e[k]))
    for t in d['threads']:
        for k in ('start', 'crt_start', 'creator'):
            addrs.append(hexint(t[k]))
    namer.prepare(addrs)
    threads = {}
    for t in d['threads']:
        start = hexint(t['crt_start']) or hexint(t['start'])
        label = namer.name(t['start_where'], start) or '?'
        if t['main']:
            label = 'main'
        threads[t['slot']] = label
    print(f"mode {d['mode']}, {d['presents']} Presents, virtual {d['virtual_ms']:.0f} ms (sleep {d['sleep_advance_ms']} ms, "
          f"present {d['present_advance_ms']:.0f} ms, spin guard {d['spin_advances']} ms), {d['entries']} entries "
          f"({d['entries_lost']} lost), Present off the main thread {d['present_off_main']}")
    print('modules: ' + ', '.join(m['name'] + (' (gone)' if m['dead'] else '') for m in d['modules']))
    print()
    print('threads (the census\'s; before_init: running when d3d8.dll was loaded):')
    for t in d['threads']:
        start = hexint(t['crt_start']) or hexint(t['start'])
        print(f"  [{t['slot']}] tid {t['tid']}{' MAIN' if t['main'] else ''}{' before-init' if t['before_init'] else ''}: "
              f"{namer.name(t['start_where'], start)}"
              f"{'  created by ' + namer.name(t['creator_where'], hexint(t['creator'])) if t['created'] else ''}; "
              f"{t['calls']} calls")
    by_fn = collections.defaultdict(list)
    for e in d['calls']:
        by_fn[e['fn']].append(e)
    print()
    order = sorted(by_fn, key=lambda f: -sum(e['count'] for e in by_fn[f]))
    rows = []
    for fn in order:
        if a.fn and fn not in a.fn:
            continue
        es = sorted(by_fn[fn], key=lambda e: -e['count'])
        total = sum(e['count'] for e in es)
        per_thread = collections.Counter()
        for e in es:
            per_thread[threads.get(e['thread'], '?')] += e['count']
        print(f"{fn}: {total} calls; threads: " + ', '.join(f'{k} {v}' for k, v in per_thread.most_common()))
        for e in es[:a.top]:
            extra = ''
            if fn in ('Sleep', 'SleepEx', 'WaitForSingleObject', 'WaitForMultipleObjects'):
                extra = f"  (0 ms x{e['zero']}, INFINITE x{e['inf']}, finite {e['ms']:.0f} ms)"
            print(f"    {e['count']:8d}  [{threads.get(e['thread'], '?')}]  {namer.name(e['ra_where'], hexint(e['ra']))}"
                  f"  <- {namer.name(e['ra2_where'], hexint(e['ra2'])) or '-'}{extra}")
            rows.append((fn, threads.get(e['thread'], '?'), namer.name(e['ra_where'], hexint(e['ra'])),
                         namer.name(e['ra2_where'], hexint(e['ra2'])), e['count']))
    if d.get('dynamic'):
        print('GetProcAddress handed out hooks: ' + ', '.join(f"{x['fn']} to {x['ra_where']} x{x['count']}" for x in d['dynamic']))
    print()
    print('all threads at the last write:')
    for t in d['all_threads']:
        print(f"  tid {t['tid']}: {namer.name(t['start_where'], hexint(t['start']))} (priority {t['priority']})")


def read_frames(run):
    rows = []
    with open(os.path.join(run, 'detclock_frames.txt'), encoding='latin1') as f:
        for line in f:
            if line.startswith('#'):
                continue
            p = line.split()
            if p:
                rows.append(p)
    return rows


def frames(a):
    ra, rb = read_frames(a.a), read_frames(a.b)
    n = min(len(ra), len(rb))
    min_cols = min((min(len(ra[i]), len(rb[i])) for i in range(n)), default=6)
    print(f'{len(ra)} and {len(rb)} frames; {n} compared')
    if min_cols < 6:
        first = {}
        for i in range(n):
            x, y = ra[i], rb[i]
            for k, name in ((0, 'frame'), (1, 'virtual ms')):
                if k < len(x) and k < len(y) and x[k] != y[k] and name not in first:
                    first[name] = i
        for name in ('frame', 'virtual ms'):
            if name in first:
                i = first[name]
                print(f'  {name}: first differs at frame {ra[i][0]}: {" ".join(ra[i])}  |  {" ".join(rb[i])}')
            else:
                print(f'  {name}: equal in all {n}')
        print('  shim-only columns 2-5 (main calls, main hash, main sleep, spin): skipped (2-column C-FRM-4 run)')
        same = sum(1 for i in range(n) if ra[i][:2] == rb[i][:2])
        print(f'  frames equal in (frame, virtual ms): {same} of {n}')
        return
    first = {}
    for i in range(n):
        x, y = ra[i], rb[i]
        for k, name in ((1, 'virtual ms'), (3, 'main hash'), (2, 'main calls'), (4, 'main sleep'), (5, 'spin')):
            if x[k] != y[k] and name not in first:
                first[name] = i
    for name in ('virtual ms', 'main calls', 'main hash', 'main sleep', 'spin'):
        if name in first:
            i = first[name]
            print(f'  {name}: first differs at frame {ra[i][0]}: {" ".join(ra[i])}  |  {" ".join(rb[i])}')
        else:
            print(f'  {name}: equal in all {n}')
    same = sum(1 for i in range(n) if ra[i][1:5] == rb[i][1:5])
    print(f'  frames equal in (ms, calls, hash, sleep): {same} of {n}')


def png_rows(path):
    """Decoded pixel rows of a PNG (8-bit RGB/RGBA, non-interlaced: what bmp2png writes), filters undone."""
    data = open(path, 'rb').read()
    pos, idat, w, h, ct = 8, b'', 0, 0, 0
    while pos < len(data):
        ln = int.from_bytes(data[pos:pos + 4], 'big')
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if typ == b'IHDR':
            w, h, ct = int.from_bytes(body[0:4], 'big'), int.from_bytes(body[4:8], 'big'), body[9]
        elif typ == b'IDAT':
            idat += body
        pos += 12 + ln
    raw = zlib.decompress(idat)
    bpp = 4 if ct == 6 else 3
    stride = w * bpp
    prev = bytearray(stride)
    out = []
    i = 0
    for _ in range(h):
        f = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a_ = line[x - bpp] if x >= bpp else 0
            b_ = prev[x]
            c_ = prev[x - bpp] if x >= bpp else 0
            if f == 1:
                line[x] = (line[x] + a_) & 255
            elif f == 2:
                line[x] = (line[x] + b_) & 255
            elif f == 3:
                line[x] = (line[x] + ((a_ + b_) >> 1)) & 255
            elif f == 4:
                p = a_ + b_ - c_
                pa, pb, pc = abs(p - a_), abs(p - b_), abs(p - c_)
                line[x] = (line[x] + (a_ if pa <= pb and pa <= pc else b_ if pb <= pc else c_)) & 255
        out.append(bytes(line))
        prev = line
    return w, h, out


def pixels_equal(pa, pb):
    if open(pa, 'rb').read() == open(pb, 'rb').read():
        return True, 0
    wa, ha, ra = png_rows(pa)
    wb, hb, rb = png_rows(pb)
    if (wa, ha) != (wb, hb):
        return False, -1
    diff = 0
    for x, y in zip(ra, rb):
        if x != y:
            diff += sum(1 for i in range(0, len(x), 3) if x[i:i + 3] != y[i:i + 3])
    return diff == 0, diff


def shot_key(f):
    m = re.match(r'^(shot_.*)_(\d+)\.(json|png)$', f)
    if m and m.group(1) == 'shot_frame':          # a fixed frame's (D3D8SHOT_FRAMES with the draw log): keyed by its number
        return f'shot_frame_{int(m.group(2)):05d}', int(m.group(2)), m.group(3)
    if m:
        return m.group(1), int(m.group(2)), m.group(3)
    m = re.match(r'^(frame)_(\d+)\.(png)$', f)
    if m:
        return f'frame_{int(m.group(2)):05d}', int(m.group(2)), m.group(3)
    return None


def shots(a):
    def index(run):
        idx = {}
        for f in os.listdir(run):
            k = shot_key(f)
            if k:
                idx[(k[0], k[2])] = (k[1], os.path.join(run, f))
        return idx
    ia, ib = index(a.a), index(a.b)
    same = total = 0
    for key in sorted(set(ia) | set(ib)):
        name, kind = key
        if key not in ia or key not in ib:
            print(f'  {name}.{kind}: only in {"A" if key in ia else "B"}')
            continue
        (fa, pa), (fb, pb) = ia[key], ib[key]
        total += 1
        if kind == 'json':
            eq = open(pa, 'rb').read() == open(pb, 'rb').read()
            detail = ''
            if not eq:
                ja, jb = json.load(open(pa)), json.load(open(pb))
                da, db = ja.get('draws', []), jb.get('draws', [])
                firstd = next((i for i in range(min(len(da), len(db))) if da[i] != db[i]), None)
                keys = [k for k in set(ja) | set(jb) if ja.get(k) != jb.get(k)]
                detail = f' (draws {len(da)} / {len(db)}, first differing draw {firstd}; differing keys {sorted(keys)[:8]})'
        else:
            eq, n = pixels_equal(pa, pb)
            detail = '' if eq else f' ({n} pixels differ)' if n >= 0 else ' (sizes differ)'
        same += eq
        print(f'  {name}.{kind}: frames {fa} / {fb}: {"EQUAL" if eq else "DIFFERENT"}{detail}')
    print(f'{same} of {total} equal')


def align(a):
    def rd(run):
        rows = read_frames(run)
        start = next(i for i, x in enumerate(rows) if int(x[4]) >= 500 and int(x[0]) > 10)
        seq = [(int(x[4]), round(float(x[1]) - float(rows[i - 1][1]), 2)) for i, x in enumerate(rows) if i >= start]
        return int(rows[start][0]), seq
    data = [(r, rd(r)) for r in a.runs]
    for r, (load, seq) in data:
        print(f'{r}: the load at frame {load}; (sleep ms, step ms) from it: {seq[:5]} ... ({len(seq)} frames)')
    base = data[0][1][1]
    for r, (load, seq) in data[1:]:
        n = min(len(base), len(seq))
        diff = [i for i in range(n) if base[i] != seq[i]]
        print(f'  against the first: {n - len(diff)} of {n} aligned frames equal; differing offsets {diff[:12]}')


def draw_keys(a, b):
    """Two draw logs (their JSON) -> ((each draw's key without the world matrix, with it) of A and of B, whether the
    views are equal). Floats compare as bits when both logs have them (d3d8shot-drawlog 2: *_bits); else the world
    matrices rounded to 3 places and the other floats' decimals."""
    bits = all('views_bits' in j and all('world_bits' in d for d in j['draws']) for j in (a, b))

    def keys(j):
        tex = j['textures']

        def key(d, world):
            t = tuple(tex[i]['hash'] if i is not None and 0 <= i < len(tex) else None for i in (d.get('tex') or []))
            k = (d['call'], d['prim'], d['prims'], d['verts'], d['stride'], d['fvf'], t, tuple(d['rs']), json.dumps(d['ts']))
            if bits:
                k += (json.dumps(d.get('rs_bits')),)
            w = (tuple(d['world_bits']) if bits else tuple(round(x, 3) for x in d['world'])) if world else None
            return repr(k + ((w,) if world else ()))
        return [key(d, False) for d in j['draws']], [key(d, True) for d in j['draws']]
    views = 'views_bits' if bits else 'views'
    return keys(a), keys(b), a[views] == b[views]


def draws(a):
    with open(a.a) as f:
        ja = json.load(f)
    with open(a.b) as f:
        jb = json.load(f)
    (a0, a1), (b0, b1), views_equal = draw_keys(ja, jb)
    n = min(len(a0), len(b0))
    print(f"frames {ja['frame']} / {jb['frame']}, draws {len(a0)} / {len(b0)}")
    print(f'  equal in place without the world matrix: {sum(1 for i in range(n) if a0[i] == b0[i])} of {n}; '
          f'the same multiset: {sorted(a0) == sorted(b0)}')
    print(f'  equal in place with it: {sum(1 for i in range(n) if a1[i] == b1[i])}; differing only in the world matrix: '
          f'{[i for i in range(n) if a0[i] == b0[i] and a1[i] != b1[i]][:20]}')
    print(f"  views equal: {views_equal}; texture_life equal: {ja.get('texture_life') == jb.get('texture_life')}")


RETAIL = {'Thread_Function@LoaderThreadClass': 0x949FA0, 'Switch_Thread@ThreadClass': 0x9DF050,
          'Update_Lightmap_Threaded@LandClass': 0x46DDD0, 'Thread_Safe_Set_Flag@FastCriticalSectionClass': 0x9CEFF0,
          'Get_Milliseconds': 0x4A3B40, 'Process_Packets@SpaceClientClass': 0x7427C0,
          'Render@SpaceClientClass': 0x744690, 'Optimize_LODs@PredictiveLODOptimizerClass': 0x96F180,
          'Delayed_Release_Thread_Proc@WWAudioThreadsClass': 0x9FBA30,
          'Render@DX8SkinFVFCategoryContainer': 0x9797A0}
RETAIL_ENDS = {'Render@DX8SkinFVFCategoryContainer': 0x979AC0}     # the next function (Check_If_Mesh_Fits)


def map_end(lines, start):
    """The first public symbol's address above START in a link map: the end of the function at START."""
    best = None
    for line in lines:
        p = line.split()
        if len(p) < 3 or ':' not in p[0]:
            continue
        try:
            v = int(p[2], 16)
        except ValueError:
            continue
        if v > start and (best is None or v < best):
            best = v
    return best


def image_reader(path):
    """VA -> bytes of a PE image (sections as on disk)."""
    import struct
    with open(path, 'rb') as f:
        d = f.read()
    pe = struct.unpack_from('<I', d, 0x3c)[0]
    ns = struct.unpack_from('<H', d, pe + 6)[0]
    osz = struct.unpack_from('<H', d, pe + 20)[0]
    base = struct.unpack_from('<I', d, pe + 24 + 28)[0]
    secs = [struct.unpack_from('<8sIIII', d, pe + 24 + osz + i * 40) for i in range(ns)]

    def rd(va, n):
        for _, vs, v, rs, ra in secs:
            if v <= va - base < v + max(vs, rs):
                o = va - base - v + ra
                return d[o:o + n]
        return b''
    rd.sections = [(name.rstrip(b'\x00'), base + v, d[ra:ra + rs]) for name, _, v, rs, ra in secs]
    return rd


def lodtrace_at(rd, fn):
    """d3d8shot.c's D3D8SHOT_LODTRACE_AT for PredictiveLODOptimizerClass::Optimize_LODs at fn (ww3d2 predlod.cpp):
    'ENTRY,EXIT,OBJECTS,COUNT,COST' (hex), or None. The entry is mov eax, [ObjectArray]; sub esp, 0x28; test eax, eax;
    push ebx; je; mov ebx, [NumObjects]. The exit is where the inlined Clear() starts, mov eax, [ObjectArray] again,
    then test; je; mov eax, [NumObjects]; xor esi, esi; TotalCost from its end, mov [TotalCost], 0;
    mov [NumObjects], 0. Retail 96F180,96F4B5,C07540,C07548,C0754C."""
    import struct
    code = rd(fn, 0x400)
    w = re.match(rb'\xa1(....)\x83\xec\x28\x85\xc0\x53\x0f\x84....\x8b\x1d(....)', code, re.S)
    if not w:
        return None
    oa, no = w.group(1), w.group(2)
    x = re.search(rb'\xa1' + re.escape(oa) + rb'\x85\xc0\x74.\xa1' + re.escape(no) + rb'\x33\xf6', code, re.S)
    c = re.search(rb'\xc7\x05(....)\x00\x00\x00\x00\xc7\x05' + re.escape(no) + rb'\x00\x00\x00\x00', code, re.S)
    if not x or not c:
        return None
    u = lambda b: struct.unpack('<I', b)[0]  # noqa: E731
    return f'{fn:X},{fn + x.start():X},{u(oa):X},{u(no):X},{u(c.group(1)):X}'


def map_addresses(lines, names):
    """{name: address or None} from a link map's public lines ('seg:off symbol address ...'), for the functions
    '?name@@...'. Only the symbol column is matched: a map of MSVC's current linker also lists each function's
    '__ehfuncinfo$?name@@...' and '__unwindtable$?name@@...' data, which are not the function."""
    found = dict.fromkeys(names)
    for line in lines:
        p = line.split()
        if len(p) < 3 or not p[1].startswith('?'):
            continue
        for k in names:
            if p[1].startswith('?' + k + '@@'):
                found[k] = int(p[2], 16)
    return found


def loader_at(rd, fn, is_switch):
    """detclock.c's D3D8SHOT_BARRIER_LOADER, 'SITE,QUEUE' (hex), for LoaderThreadClass::Thread_Function at fn: the
    return address after its Switch_Thread call (is_switch(target)) and _BackgroundQueue's root node, which the loop
    compares with itself. VC6: mov edi, QUEUE; cmp [QUEUE], edi. The current MSVC (the port's build): cmp dword
    [QUEUE], QUEUE. None when either is not there."""
    import struct
    code = rd(fn, 0x200)
    queue = re.search(rb'\xbf(....)\x39\x3d\1', code, re.S) or re.search(rb'\x81\x3d(....)\1', code, re.S)
    if not queue:
        return None
    for i in range(len(code) - 4):
        if code[i] == 0xE8 and is_switch(fn + i + 5 + struct.unpack_from('<i', code, i + 1)[0]):
            return f'{fn + i + 5:X},{struct.unpack("<I", queue.group(1))[0]:X}'
    return None


def rebase_at(rd, fn):
    """detclock.c's D3D8SHOT_CLOCK_REBASE, 'FLAG,ORIGIN' (hex), for Get_Milliseconds at fn: its first-call flag (1
    until the first call) and the first reading it subtracts. VC6: mov al, [FLAG]; test al, al; je. The current MSVC:
    cmp byte [FLAG], 0; je. Both then call [timeGetTime]; mov [ORIGIN], eax. None when neither matches."""
    import struct
    code = rd(fn, 0x20)
    w = (re.match(rb'\xa0(....)\x84\xc0\x74.\xff\x15....\xa3(....)', code, re.S)
         or re.match(rb'\x80\x3d(....)\x00\x74.\xff\x15....\xa3(....)', code, re.S))
    if not w:
        return None
    return f'{struct.unpack("<I", w.group(1))[0]:X},{struct.unpack("<I", w.group(2))[0]:X}'


def loadpresent_at(rd, packets, render):
    """detclock.c's D3D8SHOT_CLOCK_LOADPRESENT, 'PACKETS,FRAME' (hex): the return addresses after the loading view's
    render in SpaceClientClass::Process_Packets (at packets) and in SpaceClientClass::Render (at render), each call
    [vtable+0xC](1) of the object at this+X with the same X. VC6 (X 0x1368): packets 'mov ecx, [esi+X]; mov al,
    [ecx+0x68]; test al, al; je; mov edx, [ecx]; push 1; call [edx+0xC]', frame 'mov ecx, [esi+X]; push 1; mov edx,
    [ecx]; call [edx+0xC]'. The current MSVC: 'cmp byte [ecx+0x68], 0; je; mov eax, [ecx]; push 1; call [eax+0xC]' and
    'mov ecx, [esi+X]; push 1; mov eax, [ecx]; call [eax+0xC]'. (PACKETS, FRAME) or (None, None) with what was found."""
    pp, rr = rd(packets, 0x100), rd(render, 0x100)
    w = (re.search(rb'\x8b\x8e(....)\x8a\x41\x68\x84\xc0\x74.\x8b\x11\x6a\x01\xff\x52\x0c', pp, re.S)
         or re.search(rb'\x8b\x8e(....)\x80\x79\x68\x00\x74.\x8b\x01\x6a\x01\xff\x50\x0c', pp, re.S))
    if not w:
        return None, None
    view = re.escape(w.group(1))
    w2 = (re.search(rb'\x8b\x8e' + view + rb'\x6a\x01\x8b\x11\xff\x52\x0c', rr, re.S)
          or re.search(rb'\x8b\x8e' + view + rb'\x6a\x01\x8b\x01\xff\x50\x0c', rr, re.S))
    return packets + w.end(), render + w2.end() if w2 else None


def release_at(rd, fn):
    """detclock.c's D3D8SHOT_BARRIER_RELEASE for WWAudioThreadsClass::Delayed_Release_Thread_Proc at fn (wwaudio
    Threads.cpp): 'START,SITE,SITE' (hex), or None. The function keeps WaitForSingleObject's import in a register
    (mov ebx, [imp]; the current MSVC: edi) and waits twice, before the loop and at its end, each after push edx of
    2000 + rand() % 1000 (add edx, 0x7D0): VC6 mov edx, [m_hDelayedReleaseEvent]; push edx; call ebx, the current MSVC
    push [m_hDelayedReleaseEvent]; call edi. The return addresses after both calls. Retail 9FBA30,9FBA57,9FBB49."""
    code = rd(fn, 0x200)
    if re.search(rb'\x8b\x1d....', code[:0x40], re.S):
        wait = rb'\x81\xc2\xd0\x07\x00\x00\x52\x8b\x15(....)\x52\xff\xd3'
    elif re.search(rb'\x8b\x3d....', code[:0x40], re.S):
        wait = rb'\x81\xc2\xd0\x07\x00\x00\x52\xff\x35(....)\xff\xd7'
    else:
        return None
    sites = list(re.finditer(wait, code, re.S))
    events = {m.group(1) for m in sites}
    if len(sites) != 2 or len(events) != 1:
        return None
    return ','.join(f'{v:X}' for v in [fn] + [fn + m.end() for m in sites])


DET_MARKERS = (
    'enb_det_rebase_flag',
    'enb_det_rebase_origin',
    'enb_det_loader_queue',
    'enb_det_site_loader_switch',
    'enb_det_exit_start',
    'enb_det_release_start',
    'enb_det_site_release_wait1',
    'enb_det_site_release_wait2',
    'enb_det_site_noadvance_switch',
    'enb_det_site_loadpresent_packets',
    'enb_det_site_loadpresent_frame',
)

STRICT_SWITCHES = (
    'D3D8SHOT_BARRIER_LOADER',
    'D3D8SHOT_BARRIER_EXIT',
    'D3D8SHOT_CLOCK_NOADVANCE',
    'D3D8SHOT_CLOCK_REBASE',
    'D3D8SHOT_CLOCK_LOADPRESENT',
    'D3D8SHOT_BARRIER_RELEASE',
)


def map_c_symbols(lines, names):
    """{name: address or None} from a link map's symbol lines ('seg:off symbol address ...') for extern "C" symbols.
    Matches both undecorated 'name' and x86 MSVC-decorated '_name' (exact symbol column match)."""
    found = dict.fromkeys(names)
    lookup = {}
    for n in names:
        lookup[n] = n
        lookup['_' + n] = n
    for line in lines:
        p = line.split()
        if len(p) < 3 or ':' not in p[0]:
            continue
        key = lookup.get(p[1])
        if key is None:
            continue
        try:
            found[key] = int(p[2], 16)
        except ValueError:
            continue
    return found


def target_va(rd, va):
    """Follow an incremental-link thunk (jmp rel32, 0xE9) at va if present, else return va."""
    import struct
    b = rd(va, 5)
    return va + 5 + struct.unpack('<i', b[1:])[0] if len(b) == 5 and b[:1] == b'\xe9' else va


def find_ilt_stubs(rd, dest):
    """Return all VAs in the image's .text* sections containing a 5-byte 0xE9 rel32 jump targeting dest."""
    import struct
    stubs = []
    for name, sec_va, sec_bytes in getattr(rd, 'sections', ()):
        if not name.startswith(b'.text'):
            continue
        pos = 0
        end = len(sec_bytes) - 4
        while pos < end:
            pos = sec_bytes.find(b'\xe9', pos, end)
            if pos < 0:
                break
            stub_va = sec_va + pos
            if stub_va + 5 + struct.unpack_from('<i', sec_bytes, pos + 1)[0] == dest:
                stubs.append(stub_va)
            pos += 1
    return stubs


_X86_PREFIXES = frozenset((0x26, 0x2E, 0x36, 0x3E, 0x64, 0x65, 0x66, 0x67, 0xF0, 0xF2, 0xF3))
_X86_ONE_BYTE = frozenset(
    list(range(0x40, 0x60)) + list(range(0x90, 0x9A)) + [0x9C, 0x9D, 0x9E, 0x9F, 0xC9, 0xCC]
    + list(range(0xA4, 0xA8)) + list(range(0xAA, 0xB0)) + list(range(0xF8, 0xFE))
)
_X86_IMM8 = frozenset(
    list(range(0x70, 0x80)) + list(range(0xB0, 0xB8))
    + [0x04, 0x0C, 0x14, 0x1C, 0x24, 0x2C, 0x34, 0x3C, 0x6A, 0xA8, 0xCD]
)
_X86_IMM_OP = frozenset(
    list(range(0xB8, 0xC0)) + [0x05, 0x0D, 0x15, 0x1D, 0x25, 0x2D, 0x35, 0x3D, 0x68, 0xA9]
)
_X86_MODRM_ONLY = frozenset(
    [0x00, 0x01, 0x02, 0x03, 0x08, 0x09, 0x0A, 0x0B, 0x10, 0x11, 0x12, 0x13, 0x18, 0x19, 0x1A, 0x1B,
     0x20, 0x21, 0x22, 0x23, 0x28, 0x29, 0x2A, 0x2B, 0x30, 0x31, 0x32, 0x33, 0x38, 0x39, 0x3A, 0x3B,
     0x84, 0x85, 0x86, 0x87, 0x88, 0x89, 0x8A, 0x8B, 0x8C, 0x8D, 0x8E, 0x8F,
     0xD0, 0xD1, 0xD2, 0xD3, 0xFE] + list(range(0xD8, 0xE0))
)
_X86_MODRM_IMM8 = frozenset((0x6B, 0x80, 0x82, 0x83, 0xC0, 0xC1, 0xC6))
_X86_MODRM_IMM_OP = frozenset((0x69, 0x81, 0xC7))
_X86_0F_MODRM = frozenset(
    list(range(0x10, 0x18)) + [0x1F] + list(range(0x28, 0x30)) + list(range(0x40, 0x50))
    + list(range(0x50, 0x60)) + list(range(0x90, 0xA0))
    + [0xA3, 0xA5, 0xAB, 0xAD, 0xAF, 0xB0, 0xB1, 0xB3, 0xB6, 0xB7, 0xBB, 0xBE, 0xBF, 0xC1]
)
_X86_0F_MODRM_IMM8 = frozenset((0xA4, 0xAC, 0xBA))


def _modrm_len(code, pos):
    """Byte length of a 32-bit ModR/M (+ optional SIB + displacement) at code[pos], or None if truncated."""
    if pos >= len(code):
        return None
    modrm = code[pos]
    mod = (modrm >> 6) & 3
    rm = modrm & 7
    n = 1
    if mod == 3:
        return n
    sib_base = None
    if rm == 4:
        if pos + 1 >= len(code):
            return None
        sib_base = code[pos + 1] & 7
        n += 1
    if mod == 0:
        if rm == 5 or sib_base == 5:
            n += 4
    elif mod == 1:
        n += 1
    elif mod == 2:
        n += 4
    return n if pos + n <= len(code) else None


def _decode_x86_insn(code, i):
    """Minimal x86-32 instruction length decoder for small __declspec(noinline) site thunks.
    Returns (length, kind) where kind is 'call', 'jmp', 'ret', or 'other', or None if truncated/unknown."""
    n = len(code)
    p = i
    op16 = False
    while p < n and code[p] in _X86_PREFIXES:
        if code[p] == 0x66:
            op16 = True
        p += 1
    if p >= n:
        return None
    op = code[p]
    p += 1
    imm_sz = 2 if op16 else 4

    if op == 0xE8:
        ln = (p - i) + imm_sz
        return (ln, 'call') if i + ln <= n else None
    if op == 0xE9:
        ln = (p - i) + imm_sz
        return (ln, 'jmp') if i + ln <= n else None
    if op == 0xEB:
        ln = (p - i) + 1
        return (ln, 'jmp') if i + ln <= n else None
    if op == 0xFF:
        ml = _modrm_len(code, p)
        if ml is None:
            return None
        reg = (code[p] >> 3) & 7
        kind = 'call' if reg in (2, 3) else 'jmp' if reg in (4, 5) else 'other'
        return ((p - i) + ml, kind)
    if op == 0xC3:
        return (p - i, 'ret')
    if op == 0xC2:
        ln = (p - i) + 2
        return (ln, 'ret') if i + ln <= n else None
    if op in _X86_ONE_BYTE:
        return (p - i, 'other')
    if op in _X86_IMM8:
        ln = (p - i) + 1
        return (ln, 'other') if i + ln <= n else None
    if op in _X86_IMM_OP:
        ln = (p - i) + imm_sz
        return (ln, 'other') if i + ln <= n else None
    if op in (0xA0, 0xA1, 0xA2, 0xA3):
        ln = (p - i) + 4
        return (ln, 'other') if i + ln <= n else None
    if op == 0xC8:
        ln = (p - i) + 3
        return (ln, 'other') if i + ln <= n else None
    if op in _X86_MODRM_ONLY:
        ml = _modrm_len(code, p)
        return ((p - i) + ml, 'other') if ml is not None else None
    if op in _X86_MODRM_IMM8:
        ml = _modrm_len(code, p)
        if ml is None or p + ml + 1 > n:
            return None
        return ((p - i) + ml + 1, 'other')
    if op in _X86_MODRM_IMM_OP:
        ml = _modrm_len(code, p)
        if ml is None or p + ml + imm_sz > n:
            return None
        return ((p - i) + ml + imm_sz, 'other')
    if op in (0xF6, 0xF7):
        ml = _modrm_len(code, p)
        if ml is None:
            return None
        reg = (code[p] >> 3) & 7
        extra = (1 if op == 0xF6 else imm_sz) if reg in (0, 1) else 0
        if p + ml + extra > n:
            return None
        return ((p - i) + ml + extra, 'other')
    if op == 0x0F:
        if p >= n:
            return None
        op2 = code[p]
        p += 1
        if 0x80 <= op2 <= 0x8F:
            ln = (p - i) + imm_sz
            return (ln, 'other') if i + ln <= n else None
        if op2 in _X86_0F_MODRM:
            ml = _modrm_len(code, p)
            return ((p - i) + ml, 'other') if ml is not None else None
        if op2 in _X86_0F_MODRM_IMM8:
            ml = _modrm_len(code, p)
            if ml is None or p + ml + 1 > n:
                return None
            return ((p - i) + ml + 1, 'other')
    return None


def call_site_ra(rd, va, max_bytes=0x40, limit_va=None):
    """Return address immediately after the single call instruction in an enb_det_site_* thunk at va.
    Fail-closed: scans directly at va (never follows an 0xE9 tail-call/stub), bounded by limit_va (capped at
    max_bytes), and returns the return address ONLY if decoding cleanly reaches ret (0xC3/0xC2) with no unknown
    opcode, no unconditional jmp (0xE9/0xEB/0xFF /4|/5), and exactly one call (0xE8 or 0xFF /2|/3)."""
    if limit_va is not None:
        if limit_va <= va:
            return None
        max_bytes = min(max_bytes, limit_va - va)
    code = rd(va, max_bytes)
    if not code:
        return None
    calls = []
    i = 0
    while i < len(code):
        dec = _decode_x86_insn(code, i)
        if dec is None:
            return None
        ln, kind = dec
        if kind == 'jmp':
            return None
        if kind == 'call':
            calls.append(va + i + ln)
        i += ln
        if kind == 'ret':
            return calls[0] if len(calls) == 1 else None
    return None


def barrier(a):
    import struct
    exe = a.exe or os.path.join(_retail_release(), 'client.exe')
    rd = image_reader(exe)
    addr = dict(RETAIL)
    ends = dict(RETAIL_ENDS)
    lines = None
    manual_lightmap = False
    markers = dict.fromkeys(DET_MARKERS)
    if a.map:       # another build: only what its own map names (retail's addresses mean nothing in it)
        with open(a.map, encoding='latin1') as f:
            lines = f.readlines()
        addr = map_addresses(lines, list(RETAIL))
        manual_lightmap = map_addresses(lines, ['Update_Lightmap_ManualThreaded@LandClass'])[
            'Update_Lightmap_ManualThreaded@LandClass'] is not None
        markers = map_c_symbols(lines, DET_MARKERS)
    has_markers = any(v is not None for v in markers.values())

    warnings = []

    def warn(msg):
        warnings.append(msg)
        print(f'# {msg}')

    def target(va):                 # a call's target, through an incremental-link thunk (jmp rel32)
        return target_va(rd, va)

    def site_ra(va):
        lim = map_end(lines, va) if lines is not None else None
        return call_site_ra(rd, va, limit_va=lim)

    def fn(name):
        if addr[name] is None:
            warn(f'{name}: not in the map')
        return addr[name]

    def is_switch(t):
        sw = addr['Switch_Thread@ThreadClass']
        return sw is not None and (t == sw or target(t) == sw)

    out = []

    # 1. D3D8SHOT_BARRIER_LOADER
    if has_markers:
        m_queue = markers['enb_det_loader_queue']
        m_loader_site = markers['enb_det_site_loader_switch']
        if m_queue is None or m_loader_site is None:
            warn('enb_det_loader_queue / enb_det_site_loader_switch: missing or incomplete marker pair')
        else:
            ra = site_ra(m_loader_site)
            if ra is not None:
                out.append(f'D3D8SHOT_BARRIER_LOADER={ra:X},{m_queue:X}')
            else:
                warn(f'enb_det_site_loader_switch: single call not found at {m_loader_site:X}')
    else:
        loader = fn('Thread_Function@LoaderThreadClass')
        if loader is not None:
            v = loader_at(rd, loader, is_switch)
            if v:
                out.append(f'D3D8SHOT_BARRIER_LOADER={v}')
            else:
                warn(f'the loader: queue or Switch_Thread call not found at {loader:X}')

    # 2. D3D8SHOT_BARRIER_EXIT
    if has_markers:
        m_exit = markers['enb_det_exit_start']
        if m_exit is None:
            warn('enb_det_exit_start: missing marker')
        else:
            body = target(m_exit)
            exit_vas = [body]
            if m_exit not in exit_vas:
                exit_vas.append(m_exit)
            for stub in find_ilt_stubs(rd, body):
                if stub not in exit_vas:
                    exit_vas.append(stub)
            if len(exit_vas) > 8:
                warn(f'enb_det_exit_start: {len(exit_vas)} addresses exceed detclock EXITS limit (8)')
            out.append('D3D8SHOT_BARRIER_EXIT=' + ','.join(f'{v:X}' for v in exit_vas))
    else:
        lm = addr['Update_Lightmap_Threaded@LandClass']
        if lm is not None:
            code = rd(lm, 0x400)
            for w in re.finditer(rb'\x68(....)\x53\x53', code, re.S):
                v = struct.unpack('<I', w.group(1))[0]
                if rd(v, 1) == b'\xe9':
                    out.append(f'D3D8SHOT_BARRIER_EXIT={v:X}')
                    break
        elif manual_lightmap:
            # no worker to hold: the land's lightmap is updated on the main thread (Update_Lightmap_ManualThreaded)
            warn('no Update_Lightmap_Threaded: this build updates the lightmap on the main thread, no one-shot worker')
            out.append('D3D8SHOT_BARRIER_EXIT=0')

    # 3. D3D8SHOT_CLOCK_NOADVANCE
    # the lock spin (FastCriticalSectionClass::Thread_Safe_Set_Flag: lock bts [ebx], 0; jb; jmp; call Switch_Thread):
    # the return address after its Switch_Thread call (detclock.c D3D8SHOT_CLOCK_NOADVANCE)
    if has_markers:
        m_noadv = markers['enb_det_site_noadvance_switch']
        if m_noadv is None:
            warn('enb_det_site_noadvance_switch: missing marker')
        else:
            ra = site_ra(m_noadv)
            if ra is not None:
                out.append(f'D3D8SHOT_CLOCK_NOADVANCE={ra:X}')
            else:
                warn(f'enb_det_site_noadvance_switch: single call not found at {m_noadv:X}')
    else:
        fs = fn('Thread_Safe_Set_Flag@FastCriticalSectionClass')
        if fs is not None:
            code = rd(fs, 0x40)
            w = re.search(rb'\xf0\x0f\xba\x2b\x00\x72\x02\xeb.\xe8(....)', code, re.S)
            if w:
                call = fs + w.start() + 9
                if is_switch(call + 5 + struct.unpack('<i', w.group(1))[0]):
                    out.append(f'D3D8SHOT_CLOCK_NOADVANCE={call + 5:X}')
            if not any(o.startswith('D3D8SHOT_CLOCK_NOADVANCE') for o in out):
                warn(f'the lock spin: not found at {fs:X}')

    # 4. D3D8SHOT_CLOCK_REBASE
    # Get_Milliseconds' first-call flag and origin (detclock.c D3D8SHOT_CLOCK_REBASE)
    if has_markers:
        m_flag = markers['enb_det_rebase_flag']
        m_origin = markers['enb_det_rebase_origin']
        if m_flag is None or m_origin is None:
            warn('enb_det_rebase_flag / enb_det_rebase_origin: missing or incomplete marker pair')
        else:
            out.append(f'D3D8SHOT_CLOCK_REBASE={m_flag:X},{m_origin:X}')
    else:
        gm = fn('Get_Milliseconds')
        if gm is not None:
            v = rebase_at(rd, gm)
            if v:
                out.append(f'D3D8SHOT_CLOCK_REBASE={v}')
            else:
                warn(f'Get_Milliseconds: not found at {gm:X}')

    # 5. D3D8SHOT_CLOCK_LOADPRESENT
    # the loading view's render once per packet and the frame's own (detclock.c D3D8SHOT_CLOCK_LOADPRESENT)
    if has_markers:
        m_lp_pkt = markers['enb_det_site_loadpresent_packets']
        m_lp_frm = markers['enb_det_site_loadpresent_frame']
        if m_lp_pkt is None or m_lp_frm is None:
            warn('enb_det_site_loadpresent_packets / enb_det_site_loadpresent_frame: missing or incomplete marker pair')
        else:
            a1 = site_ra(m_lp_pkt)
            a2 = site_ra(m_lp_frm)
            if a1 is not None and a2 is not None:
                out.append(f'D3D8SHOT_CLOCK_LOADPRESENT={a1:X},{a2:X}')
            else:
                warn(f'enb_det_site_loadpresent: single call not found '
                     f'(packets {m_lp_pkt:X}: {"found" if a1 is not None else "not found"}, '
                     f'frame {m_lp_frm:X}: {"found" if a2 is not None else "not found"})')
    else:
        pp, rr = fn('Process_Packets@SpaceClientClass'), fn('Render@SpaceClientClass')
        if pp is not None and rr is not None:
            a1, a2 = loadpresent_at(rd, pp, rr)
            if a1 and a2:
                out.append(f'D3D8SHOT_CLOCK_LOADPRESENT={a1:X},{a2:X}')
            else:
                warn(f'the loading view\'s renders: not found (Process_Packets {pp:X}: {"found" if a1 else "not found"}, '
                     f'Render {rr:X}: {"found" if a2 else "not found"})')

    # 6. D3D8SHOT_BARRIER_RELEASE
    if has_markers:
        m_rel_start = markers['enb_det_release_start']
        m_rel_w1 = markers['enb_det_site_release_wait1']
        m_rel_w2 = markers['enb_det_site_release_wait2']
        if m_rel_start is None or m_rel_w1 is None or m_rel_w2 is None:
            warn('enb_det_release_start / enb_det_site_release_wait1 / enb_det_site_release_wait2: missing or incomplete marker set')
        else:
            s1 = site_ra(m_rel_w1)
            s2 = site_ra(m_rel_w2)
            if s1 is not None and s2 is not None:
                out.append(f'D3D8SHOT_BARRIER_RELEASE={target(m_rel_start):X},{s1:X},{s2:X}')
            else:
                warn(f'enb_det_site_release_wait: single call not found '
                     f'(wait1 {m_rel_w1:X}: {"found" if s1 is not None else "not found"}, '
                     f'wait2 {m_rel_w2:X}: {"found" if s2 is not None else "not found"})')
    else:
        rp = fn('Delayed_Release_Thread_Proc@WWAudioThreadsClass')
        if rp is not None:
            rel = release_at(rd, rp)
            if rel:
                out.append(f'D3D8SHOT_BARRIER_RELEASE={rel}')
            else:
                warn(f'Delayed_Release_Thread_Proc: not found at {rp:X}')

    # Optional diagnostic switches (not required for the 6 barrier/clock switches; quiet when enb_det_* markers are used)
    # the skin renderer's code range (d3d8shot.c D3D8SHOT_DRAWTAG_SKIN: its draws tagged in the draw log, #37)
    sk = addr['Render@DX8SkinFVFCategoryContainer'] if has_markers else fn('Render@DX8SkinFVFCategoryContainer')
    if sk is not None:
        end = map_end(lines, sk) if lines is not None else ends.get('Render@DX8SkinFVFCategoryContainer')
        if end and end - sk < 0x2000:
            out.append(f'D3D8SHOT_DRAWTAG_SKIN={sk:X},{end:X}')
        elif not has_markers:
            warn(f'DX8SkinFVFCategoryContainer::Render: no end found after {sk:X}')
    opt = addr['Optimize_LODs@PredictiveLODOptimizerClass'] if has_markers else fn('Optimize_LODs@PredictiveLODOptimizerClass')
    if opt is not None:
        lod = lodtrace_at(rd, opt)
        if lod:
            out.append(f'D3D8SHOT_LODTRACE_AT={lod}')
        elif not has_markers:
            warn(f'Optimize_LODs: not found at {opt:X}')

    for line in out:
        print(line)
    if getattr(a, 'strict', False):
        emitted = {line.split('=', 1)[0] for line in out}
        missing = [k for k in STRICT_SWITCHES if k not in emitted]
        if warnings or missing:
            return 1
    return 0


RELEASE_PASS = re.compile(r'^release: pass (\d+) at frame (\d+), virtual ([\d.]+) ms \(due ([\d.]+), timeout (\d+) ms\): (.*)$')


def read_releases(run):
    """The release barrier's passes in a run's detclock.log: [(pass, frame, virtual ms, due ms, timeout, outcome)]."""
    p = run if run.endswith('.log') else os.path.join(run, 'detclock.log')
    out = []
    for line in open(p, encoding='latin1'):
        m = RELEASE_PASS.match(line.strip())
        if m:
            out.append((int(m.group(1)), int(m.group(2)), float(m.group(3)), float(m.group(4)), int(m.group(5)),
                        m.group(6)))
    return out


def compare_releases(runs):
    """[(run, passes, the first index whose (frame, virtual ms, timeout) differs from the first run's, or None)]."""
    base = [(p[1], p[2], p[4]) for p in runs[0][1]]
    rows = []
    for run, passes in runs:
        mine = [(p[1], p[2], p[4]) for p in passes]
        n = min(len(base), len(mine))
        first = next((i for i in range(n) if base[i] != mine[i]), None)
        if first is None and len(base) != len(mine):
            first = n
        rows.append((run, passes, first))
    return rows


def releases(a):
    runs = [(r, read_releases(r)) for r in a.runs]
    for run, passes, first in compare_releases(runs):
        late = [p for p in passes if 'parked again' not in p[5] and 'gone' not in p[5]]
        print(f'{run}: {len(passes)} passes, frames {" ".join(str(p[1]) for p in passes)}'
              + (f'; {len(late)} given up' if late else ''))
        if run != runs[0][0]:
            if first is None:
                print('  the same frames, virtual ms and timeouts as the first run')
            else:
                x = passes[first] if first < len(passes) else None
                y = runs[0][1][first] if first < len(runs[0][1]) else None
                print(f'  parts from the first run at pass {first + 1}: {x} | {y}')


def _retail_release():
    try:
        import machine
        return os.path.join(machine.get('retail_install'), 'release')
    except Exception:       # noqa: BLE001 - the usual install
        return r'C:\Program Files (x86)\EA GAMES\Earth & Beyond\release'


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('show')
    s.add_argument('run')
    s.add_argument('--map')
    s.add_argument('--fn', action='append')
    s.add_argument('--top', type=int, default=8)
    s.add_argument('--md', action='store_true')
    f = sub.add_parser('frames')
    f.add_argument('a')
    f.add_argument('b')
    al = sub.add_parser('align')
    al.add_argument('runs', nargs='+')
    dr = sub.add_parser('draws')
    dr.add_argument('a')
    dr.add_argument('b')
    br = sub.add_parser('barrier')
    br.add_argument('--exe')
    br.add_argument('--map')
    br.add_argument('--strict', action='store_true')
    rl = sub.add_parser('releases')
    rl.add_argument('runs', nargs='+')
    md = sub.add_parser('modules')
    md.add_argument('runs', nargs='+')
    md.add_argument('--module')
    md.add_argument('--expect-zero', action='store_true')
    h = sub.add_parser('shots')
    h.add_argument('a')
    h.add_argument('b')
    a = ap.parse_args(argv)
    return {'show': show, 'frames': frames, 'shots': shots, 'barrier': barrier, 'align': align, 'draws': draws,
            'releases': releases, 'modules': modules}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
