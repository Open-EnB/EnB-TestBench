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
    python tools/harness/detcensus.py barrier [--exe EXE] [--map MAP]
        the frame barrier's environment for an exe (detclock.c): D3D8SHOT_BARRIER_LOADER=SITE,QUEUE and
        D3D8SHOT_BARRIER_EXIT=START, found in the exe's code (retail's addresses without --map; with the exe's VC6
        map, its own: ours moves them at every link). Prints the assignments, or says what it could not find.
    python tools/harness/detcensus.py releases RUN RUN...
        the WWAudio delayed-release thread's passes (detclock.c's release barrier, detclock.log's "release: pass"
        lines) of each run: frame and virtual ms per pass, and whether every run's passes fall on the first run's frames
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
    return json.load(open(p, encoding='latin1'))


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
    for line in open(os.path.join(run, 'detclock_frames.txt')):
        if line.startswith('#'):
            continue
        p = line.split()
        rows.append(p)
    return rows


def frames(a):
    ra, rb = read_frames(a.a), read_frames(a.b)
    n = min(len(ra), len(rb))
    first = {}
    for i in range(n):
        x, y = ra[i], rb[i]
        for k, name in ((1, 'virtual ms'), (3, 'main hash'), (2, 'main calls'), (4, 'main sleep'), (5, 'spin')):
            if x[k] != y[k] and name not in first:
                first[name] = i
    print(f'{len(ra)} and {len(rb)} frames; {n} compared')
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


def draws(a):
    def load_log(p):
        j = json.load(open(p))
        tex = j['textures']

        def key(d, world):
            t = tuple(tex[i]['hash'] if i is not None and 0 <= i < len(tex) else None for i in (d.get('tex') or []))
            k = (d['call'], d['prim'], d['prims'], d['verts'], d['stride'], d['fvf'], t, tuple(d['rs']), json.dumps(d['ts']))
            return repr(k + ((tuple(round(x, 3) for x in d['world']),) if world else ()))
        return j, [key(d, False) for d in j['draws']], [key(d, True) for d in j['draws']]
    ja, a0, a1 = load_log(a.a)
    jb, b0, b1 = load_log(a.b)
    n = min(len(a0), len(b0))
    print(f"frames {ja['frame']} / {jb['frame']}, draws {len(a0)} / {len(b0)}")
    print(f'  equal in place without the world matrix: {sum(1 for i in range(n) if a0[i] == b0[i])} of {n}; '
          f'the same multiset: {sorted(a0) == sorted(b0)}')
    print(f'  equal in place with it: {sum(1 for i in range(n) if a1[i] == b1[i])}; differing only in the world matrix: '
          f'{[i for i in range(n) if a0[i] == b0[i] and a1[i] != b1[i]][:20]}')
    print(f"  views equal: {ja['views'] == jb['views']}; texture_life equal: {ja.get('texture_life') == jb.get('texture_life')}")


RETAIL = {'Thread_Function@LoaderThreadClass': 0x949FA0, 'Switch_Thread@ThreadClass': 0x9DF050,
          'Update_Lightmap_Threaded@LandClass': 0x46DDD0, 'Thread_Safe_Set_Flag@FastCriticalSectionClass': 0x9CEFF0,
          'Get_Milliseconds': 0x4A3B40, 'Process_Packets@SpaceClientClass': 0x7427C0,
          'Render@SpaceClientClass': 0x744690, 'Optimize_LODs@PredictiveLODOptimizerClass': 0x96F180,
          'Delayed_Release_Thread_Proc@WWAudioThreadsClass': 0x9FBA30}


def image_reader(path):
    """VA -> bytes of a PE image (sections as on disk)."""
    import struct
    d = open(path, 'rb').read()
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


def release_at(rd, fn):
    """detclock.c's D3D8SHOT_BARRIER_RELEASE for WWAudioThreadsClass::Delayed_Release_Thread_Proc at fn (wwaudio
    Threads.cpp): 'START,SITE,SITE' (hex), or None. The function keeps WaitForSingleObject's import in ebx
    (mov ebx, [imp]) and waits twice, before the loop and at its end, as mov edx, [m_hDelayedReleaseEvent]; push edx;
    call ebx, each after push edx of 2000 + rand() % 1000 (add edx, 0x7D0): the return addresses after both calls.
    Retail 9FBA30,9FBA57,9FBB49."""
    code = rd(fn, 0x140)
    if not re.search(rb'\x8b\x1d....', code[:0x20], re.S):
        return None
    sites = list(re.finditer(rb'\x81\xc2\xd0\x07\x00\x00\x52\x8b\x15(....)\x52\xff\xd3', code, re.S))
    events = {m.group(1) for m in sites}
    if len(sites) != 2 or len(events) != 1:
        return None
    return ','.join(f'{v:X}' for v in [fn] + [fn + m.end() for m in sites])


def barrier(a):
    import struct
    exe = a.exe or os.path.join(_retail_release(), 'client.exe')
    rd = image_reader(exe)
    addr = dict(RETAIL)
    if a.map:
        for line in open(a.map, encoding='latin1'):
            for k in addr:
                if '?' + k + '@@' in line:
                    addr[k] = int(line.split()[2], 16)

    def target(va):                 # a call's target, through an incremental-link thunk (jmp rel32)
        b = rd(va, 5)
        return va + 5 + struct.unpack('<i', b[1:])[0] if b[:1] == b'\xe9' else va
    fn = addr['Thread_Function@LoaderThreadClass']
    code = rd(fn, 0x100)
    out = []
    m = re.search(rb'\xbf(....)\x39\x3d\1', code, re.S)
    site = None
    for i in range(len(code) - 5):
        if code[i] == 0xE8:
            t = fn + i + 5 + struct.unpack_from('<i', code, i + 1)[0]
            if target(t) == addr['Switch_Thread@ThreadClass'] or t == addr['Switch_Thread@ThreadClass']:
                site = fn + i + 5
    if m and site:
        out.append(f'D3D8SHOT_BARRIER_LOADER={site:X},{struct.unpack("<I", m.group(1))[0]:X}')
    else:
        print(f'# the loader: not found at {fn:X} (queue {"found" if m else "not found"}, Switch_Thread call '
              f'{"found" if site else "not found"})')
    lm = addr['Update_Lightmap_Threaded@LandClass']
    code = rd(lm, 0x400)
    for w in re.finditer(rb'\x68(....)\x53\x53', code, re.S):
        v = struct.unpack('<I', w.group(1))[0]
        if rd(v, 1) == b'\xe9':
            out.append(f'D3D8SHOT_BARRIER_EXIT={v:X}')
            break
    # the lock spin (FastCriticalSectionClass::Thread_Safe_Set_Flag: lock bts [ebx], 0; jb; jmp; call Switch_Thread):
    # the return address after its Switch_Thread call (detclock.c D3D8SHOT_CLOCK_NOADVANCE)
    fs = addr['Thread_Safe_Set_Flag@FastCriticalSectionClass']
    code = rd(fs, 0x40)
    w = re.search(rb'\xf0\x0f\xba\x2b\x00\x72\x02\xeb.\xe8(....)', code, re.S)
    if w:
        call = fs + w.start() + 9
        t = call + 5 + struct.unpack('<i', w.group(1))[0]
        if target(t) == addr['Switch_Thread@ThreadClass'] or t == addr['Switch_Thread@ThreadClass']:
            out.append(f'D3D8SHOT_CLOCK_NOADVANCE={call + 5:X}')
    # Get_Milliseconds: mov al, [flag]; test al, al; je; call [timeGetTime]; mov [origin], eax (detclock.c
    # D3D8SHOT_CLOCK_REBASE)
    w = re.match(rb'\xa0(....)\x84\xc0\x74.\xff\x15....\xa3(....)', rd(addr['Get_Milliseconds'], 0x20), re.S)
    if w:
        out.append(f'D3D8SHOT_CLOCK_REBASE={struct.unpack("<I", w.group(1))[0]:X},{struct.unpack("<I", w.group(2))[0]:X}')
    else:
        print(f'# Get_Milliseconds: not found at {addr["Get_Milliseconds"]:X}')
    # the loading view's render once per packet (SpaceClientClass::Process_Packets: mov ecx, [esi+0x1368] (LoadingView);
    # mov al, [ecx+0x68] (IsLoading); test; je; mov edx, [ecx]; push 1; call [edx+0xC]) and the frame's own
    # (SpaceClientClass::Render: mov ecx, [esi+0x1368]; push 1; mov edx, [ecx]; call [edx+0xC]): the return addresses
    # after both calls (detclock.c D3D8SHOT_CLOCK_LOADPRESENT)
    pp = addr['Process_Packets@SpaceClientClass']
    w = re.search(rb'\x8b\x8e\x68\x13\x00\x00\x8a\x41\x68\x84\xc0\x74.\x8b\x11\x6a\x01\xff\x52\x0c', rd(pp, 0x100), re.S)
    rr = addr['Render@SpaceClientClass']
    w2 = re.search(rb'\x8b\x8e\x68\x13\x00\x00\x6a\x01\x8b\x11\xff\x52\x0c', rd(rr, 0x100), re.S)
    if w and w2:
        out.append(f'D3D8SHOT_CLOCK_LOADPRESENT={pp + w.end():X},{rr + w2.end():X}')
    else:
        print(f'# the loading view\'s renders: not found (Process_Packets {pp:X}: {"found" if w else "not found"}, '
              f'Render {rr:X}: {"found" if w2 else "not found"})')
    rel = release_at(rd, addr['Delayed_Release_Thread_Proc@WWAudioThreadsClass'])
    if rel:
        out.append(f'D3D8SHOT_BARRIER_RELEASE={rel}')
    else:
        print(f'# Delayed_Release_Thread_Proc: not found at {addr["Delayed_Release_Thread_Proc@WWAudioThreadsClass"]:X}')
    lod = lodtrace_at(rd, addr['Optimize_LODs@PredictiveLODOptimizerClass'])
    if lod:
        out.append(f'D3D8SHOT_LODTRACE_AT={lod}')
    else:
        print(f'# Optimize_LODs: not found at {addr["Optimize_LODs@PredictiveLODOptimizerClass"]:X}')
    if not any(o.startswith('D3D8SHOT_CLOCK_NOADVANCE') for o in out):
        print(f'# the lock spin: not found at {fs:X}')
    for line in out:
        print(line)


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


def main():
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
    rl = sub.add_parser('releases')
    rl.add_argument('runs', nargs='+')
    h = sub.add_parser('shots')
    h.add_argument('a')
    h.add_argument('b')
    a = ap.parse_args()
    {'show': show, 'frames': frames, 'shots': shots, 'barrier': barrier, 'align': align, 'draws': draws,
     'releases': releases}[a.cmd](a)


if __name__ == '__main__':
    main()
