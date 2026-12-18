"""The retail state hook's addresses (docs/client-contract.md C-STA-3): what d3d8shot.c's hook (d3d8shot_state.c,
D3D8SHOT_STATEHOOK) needs of an exe, derived from client-exact's link map.

    python tools/harness/statehook.py derive [--exe EXE] [--out FILE]
        the hook's file for EXE (default retail's client.exe): prints its path, or why there is none
    python tools/harness/statehook.py show [--exe EXE]
        the statics and the checks, and how many vtables were named

The hook reads retail's objects at the frame point. It needs three statics (KernelClass::Instance,
TextGadgetClass::_ActiveUI, LeftStuckOn) and the vtables, which name the views', windows' and gadgets' classes
(EnB-Next's client names them by RTTI; retail has RTTI for few classes, so a vtable's symbol '??_7X@@6B...' in
client-exact's map stands for it). The rest it reads are members at fixed offsets (d3d8shot_state.c's header), the
layout retail's own code uses; each is checked here in the exe's code before the file is written (CHECKS).

client-exact's image is retail's code and read-only data, but not yet its writable data: in the build of 2026-12-16
the .text and .rdata addresses agree with retail's (28505 of 29256 function starts, every vtable checked), the .data
and .bss ones do not (TextGadgetClass::_ActiveUI is 0xBE6678 in client-exact, 0xBE66C0 in retail). So an address of
the map is translated into the exe's by its absolute references: every place client-exact's .reloc table says holds
the address, where the exe has the same two bytes before it (the same instruction), votes for the exe's dword there.
An address is taken when at least VOTES_MIN places vote (a vtable: VTABLE_VOTES_MIN) and VOTES_SHARE of them agree.
In retail, 1785 of client-exact's 1786 vtables are found so, every one at the map's own address. A function is taken at the
map's address (the code is referenced through incremental-link thunks, so it has no votes) and must pass CHECKS in
the exe's bytes there. For client-exact itself (its map beside it) nothing is translated.

Another build of ours with a map beside it (EnB-Next's transitional client) gets no file: it writes its own state
log through the proxy's D3D8Shot_State export (C-STA-4), or none. detswitches.apply puts D3D8SHOT_STATEHOOK into a
run's environment under the virtual clock; the file is cached in .work/state-hook by the exe's, the map's and this
tool's SHA-256.
"""
import argparse
import hashlib
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
CACHE_DIR = os.path.join(REPO, '.work', 'state-hook')
FORMAT = '# d3d8shot-statehook 1'
VOTES_MIN = 2
VTABLE_VOTES_MIN = 1      # a vtable is referenced by its class's constructor and destructor alone; build() also
                          # requires its first slot to be code in the exe, so one vote is not taken blind
VOTES_SHARE = 0.9

# The statics the hook reads, by their client-exact map symbols
STATICS = {
    'KernelInstance': '?Instance@KernelClass@@2PAV1@A',
    'ActiveUI': '?_ActiveUI@TextGadgetClass@@2PAV1@A',
    'LeftStuckOn': '?LeftStuckOn@@3PAVGadgetClass@@A',
}

# The functions whose code shows the offsets the hook reads (retail's bytes; d3d8shot_state.c's header has the
# meaning). Each: (map symbol, [regex, ...], what it shows). The patterns are searched in order, each after the end
# of the one before, and only within the function: from its map address to the next code symbol's (at most
# CHECK_SPAN bytes), so a pattern cannot match in a neighbouring function.
CHECK_SPAN = 0x2000
CHECKS = [
    ('?Get_Avatar@ClientClass@@UAEPAVClientObjectClass@@XZ',
     [rb'\x8b\xb9\x2c\x11\x00\x00\x33\xd2\x8b\xc7\xbe\x01\x01\x00\x00\xf7\xf6\x8b\x54\x91\x38\x85\xd2\x74.'
      rb'\x39\x7a\x14\x74.\x8b\x42\x18\xd1\xe8\xa8\x01\x75.\x8b\x52\x04\x39\x7a\x14\x75.',
      rb'\x8b\x42\x10\x5f\x5e\xc3'],
     'AvatarID +0x112C, ObjectList: 257 buckets at +0x38, a node\'s key +0x14, flags +0x18 (bit 1 the last of its '
     'bucket), next +0x04, record +0x10'),
    ('?Get_Target_Object@MainViewClass@@UAEPAVClientObjectClass@@XZ',
     [rb'^\x8b\x81\xd0\x01\x00\x00\x85\xc0\x74.\x8b\x80\xd4\x00\x00\x00\x85\xc0\x74.\x8b\x80\x88\x00\x00\x00\xc3'],
     'the cockpit +0x1D0, its scanner +0xD4, the scanner\'s object +0x88'),
    ('?Process@ViewClass@@UAEXXZ',
     [rb'\x8b\x79\x0c\x85\xff\x74.', rb'\x8b\x77\x04\x8a\x46\x7c\x84\xc0', rb'\x8b\x3f\x85\xff\x75.'],
     'a view\'s InterfaceObjects head +0x0C, a node\'s data +0x04 and next +0x00, a window\'s Active +0x7C'),
    ('?Set_Position@RenderObjClass@@UAEXABVVector3@@@Z',
     [rb'\x89\x51\x28', rb'\x89\x51\x38', rb'\x89\x41\x48'],
     'RenderObjClass::Transform at +0x1C (the translation +0x28, +0x38, +0x48)'),
    ('?Do_Frame@SpaceClientClass@@UAEH_N@Z',
     [rb'\x8a\x86\x98\x11\x00\x00', rb'\x8b\x8e\x50\x13\x00\x00', rb'\x89\x86\xbc\x10\x00\x00'],
     'IsInitializing +0x1198, CurrentView +0x1350, CurrentTime +0x10BC'),
    ('?Render@SpaceClientClass@@UAEXXZ',
     [rb'\x8b\x86\x68\x13\x00\x00\x8a\x48\x68\x84\xc9'],
     'LoadingView +0x1368, its IsLoading +0x68'),
    ('?Shutdown@SpaceClientClass@@UAEXXZ',
     [rb'\x8b\x8f\x54\x13\x00\x00', rb'\x8b\x8f\x58\x13\x00\x00', rb'\x8b\x8f\x5c\x13\x00\x00',
      rb'\x8b\x8f\x60\x13\x00\x00', rb'\x8b\x8f\x64\x13\x00\x00'],
     'the views MainView +0x1354, +0x1358, StarbaseView +0x135C, Movie3DView +0x1360, ScriptedMovieView +0x1364'),
    ('?Get_Focus_Task@KernelClass@@QBEPAVKernelTaskClass@@XZ', [rb'^\x8b\x41\x04\xc3'],
     'KernelClass::Current_Task +0x04'),
    ('?Render@LoginTaskClass@@UAEXXZ', [rb'\x8b\x4e\x10\x85\xc9\x75.\x68\x07\x01\x00\x00'],
     'LoginTaskClass::CharacterView +0x10 (its FAIL_IF, line 0x107)'),
    ('?Render@ClientTaskClass@@UAEXXZ',
     [rb'^\x56\x8b\xf1\x8b\x46\x78\x85\xc0', rb'\x8b\x46\x78\x8b\x88\x68\x13\x00\x00\x8a\x41\x68'],
     'ClientTaskClass::Client +0x78 (its assert \'Client\'; then the client\'s LoadingView and IsLoading)'),
    ('?Get_Render_Object@ClientObjectClass@@QAEPAVRenderObjClass@@XZ', [rb'^\x8b\x81\xac\x00\x00\x00\x85\xc0'],
     'ClientObjectClass::RenderObject +0xAC'),
    ('?Get_Game_ID@ClientObjectClass@@QAEIXZ', [rb'^\x8b\x81\x90\x00\x00\x00\xc3'], 'ClientObjectClass::GameID +0x90'),
    ('?Set_Tooltip_Name@GadgetClass@@SAXPAV1@PBDZZ', [rb'\x8b\x45\x24', rb'\x89\x45\x24'],
     'GadgetClass\'s tooltip name +0x24 (read, then set)'),
    ('?As_Login_Task@LoginTaskClass@@UAEPAV1@XZ', [rb'^\x8b\xc1\xc3'], 'As_Login_Task returns this'),
    ('?As_Client_Task@ClientTaskClass@@UAEPAV1@XZ', [rb'^\x8b\xc1\xc3'], 'As_Client_Task returns this'),
    ('?As_Login_Task@KernelTaskClass@@UAEPAVLoginTaskClass@@XZ', [rb'^\x33\xc0\xc3'], 'the base answers 0'),
    ('?As_Client_Task@KernelTaskClass@@UAEPAVClientTaskClass@@XZ', [rb'^\x33\xc0\xc3'], 'the base answers 0'),
]

# The vtable slots the hook reads a task's answer from: (vtable, slot byte offset, the function the slot reaches,
# through incremental-link thunks), checked in the exe at the translated vtable
SLOTS = [
    ('??_7LoginTaskClass@@6B@', 0x08, '?As_Login_Task@LoginTaskClass@@UAEPAV1@XZ'),
    ('??_7LoginTaskClass@@6B@', 0x0C, '?As_Client_Task@KernelTaskClass@@UAEPAVClientTaskClass@@XZ'),
    ('??_7ClientTaskClass@@6B@', 0x08, '?As_Login_Task@KernelTaskClass@@UAEPAVLoginTaskClass@@XZ'),
    ('??_7ClientTaskClass@@6B@', 0x0C, '?As_Client_Task@ClientTaskClass@@UAEPAV1@XZ'),
]

# Where each translated static must be referenced: a function of client-exact's that holds the static's map address;
# the exe's same function must hold the translated address at the same places
STATIC_REFS = {
    'KernelInstance': '?Get_Instance@KernelClass@@SAPAV1@XZ',
    'ActiveUI': '?Activate@TextGadgetClass@@UAEX_N@Z',
    'LeftStuckOn': '?Update_Held_Buttons@StarbaseAvatarCreationInterface@@QAEXXZ',
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def enb(*parts):
    try:
        import machine
        return machine.enb(*parts)
    except Exception:       # noqa: BLE001 - the default tree
        return os.path.join(r'C:\EnBDevelopment\EnB', *parts)


def exact_paths():
    """client-exact's exe and map in the EnB tree."""
    d = enb('build', 'programs', 'client-exact')
    return os.path.join(d, 'client-exact.exe'), os.path.join(d, 'client-exact.map')


class Image:
    """A PE32 image's bytes, by virtual address (sections as on disk). ValueError when it is not one."""

    def __init__(self, data):
        try:
            self._parse(data)
        except struct.error:
            raise ValueError('truncated PE32 image') from None

    def _parse(self, data):
        self.data = data
        if len(data) < 0x40 or data[:2] != b'MZ':
            raise ValueError('not an MZ image')
        pe = struct.unpack_from('<I', data, 0x3c)[0]
        if data[pe:pe + 4] != b'PE\0\0' or struct.unpack_from('<H', data, pe + 24)[0] != 0x10B:
            raise ValueError('not a PE32 image')
        ns = struct.unpack_from('<H', data, pe + 6)[0]
        osz = struct.unpack_from('<H', data, pe + 20)[0]
        self.stamp = struct.unpack_from('<I', data, pe + 8)[0]
        opt = pe + 24
        self.base = struct.unpack_from('<I', data, opt + 28)[0]
        self.size = struct.unpack_from('<I', data, opt + 56)[0]
        self.reloc_dir = struct.unpack_from('<II', data, opt + 96 + 5 * 8)
        self.sections = []
        for i in range(ns):
            name, vs, va, rs, ra = struct.unpack_from('<8sIIII', data, opt + osz + i * 40)
            self.sections.append((name.rstrip(b'\0').decode('latin1'), va, max(vs, rs), ra, rs))

    def section(self, va):
        """The name of the section holding va, or None."""
        rva = va - self.base
        for name, v, size, _, _ in self.sections:
            if v <= rva < v + size:
                return name
        return None

    def offset(self, va):
        """(file offset of va, bytes of its section's raw data from there), or (None, 0)."""
        rva = va - self.base
        for _, v, size, ra, rs in self.sections:
            if v <= rva < v + size:
                o = rva - v
                return (ra + o, rs - o) if o < rs else (None, 0)
        return None, 0

    def read(self, va, n):
        """n bytes at va, never past its section's raw data (fewer, or b'', there)."""
        o, left = self.offset(va)
        return self.data[o:o + min(n, left)] if o is not None else b''

    def dword(self, va):
        b = self.read(va, 4)
        return struct.unpack('<I', b)[0] if len(b) == 4 else None

    def relocs(self):
        """The virtual addresses of the image's HIGHLOW relocations: where it holds an absolute address."""
        rva, size = self.reloc_dir
        out = []
        o = self.offset(self.base + rva)[0] if rva else None
        if o is None:
            return out
        end = o + size
        while o + 8 <= end:
            page, block = struct.unpack_from('<II', self.data, o)
            if block < 8:
                break
            for i in range((block - 8) // 2):
                e = struct.unpack_from('<H', self.data, o + 8 + 2 * i)[0]
                if e >> 12 == 3:
                    out.append(self.base + page + (e & 0xFFF))
            o += block
        return out


def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def map_symbols(path):
    """{symbol: address} of a VC6 link map's public lines ('seg:off symbol address ...')."""
    out = {}
    with open(path, encoding='latin1') as f:
        for line in f:
            p = line.split()
            if len(p) >= 3 and ':' in p[0] and len(p[0]) == 13:
                try:
                    out.setdefault(p[1], int(p[2], 16))
                except ValueError:
                    pass
    return out


def code_extents(syms):
    """{address: bytes to the next code symbol (at most CHECK_SPAN)} of a map's symbols."""
    addrs = sorted(set(syms.values()))
    return {a: min(b - a, CHECK_SPAN) for a, b in zip(addrs, addrs[1:] + [addrs[-1] + CHECK_SPAN])} if addrs else {}


def patterns_in(code, pats):
    """Whether every pattern matches code, in order, each after the end of the one before."""
    at = 0
    for p in pats:
        m = re.compile(p, re.S).search(code, at) if not p.startswith(b'^') else re.match(p[1:], code[at:], re.S)
        if not m:
            return False
        at = (m.end() if not p.startswith(b'^') else at + m.end())
    return True


def thunk_target(img, va, hops=4):
    """va past up to hops jmp rel32 thunks."""
    for _ in range(hops):
        b = img.read(va, 5)
        if len(b) != 5 or b[0] != 0xE9:
            break
        va = (va + 5 + struct.unpack('<i', b[1:])[0]) & 0xFFFFFFFF
    return va


def vtable_name(symbol):
    """A vtable symbol's class as EnB-Next's state log writes it (statelog_format.cpp, a decorated name split at
    '@', outermost first, joined by '::'), or None: '??_7Name@Outer@@6B@' and '??_7Name@@6BBase@@@' (a vtable of a
    class with several) give 'Outer::Name' and 'Name'. A template's ('?$') or an operator's is None."""
    m = re.match(r'^\?\?_7((?:[A-Za-z0-9_]+@)+)@6B', symbol)
    if not m:
        return None
    parts = m.group(1).split('@')[:-1]
    return '::'.join(reversed(parts))


def translate(src, dst, addrs, votes_min=VOTES_MIN):
    """{address: dst's address or None}: each address of src (client-exact) to the one dst (retail) holds where src
    holds it, by the vote of its absolute references (the module docstring). Only references from src's code
    (.text) vote, only where dst has the same two bytes before them, and only for an address of dst's section of the
    same name (a static of .data or .bss in .data or .bss, a vtable of .rdata in .rdata)."""
    want = set(addrs)
    votes = {a: {} for a in want}
    for site in src.relocs():
        if src.section(site) != '.text':
            continue
        v = src.dword(site)
        if v not in want:
            continue
        before = dst.read(site - 2, 2)
        if len(before) != 2 or src.read(site - 2, 2) != before:
            continue
        w = dst.dword(site)
        if w is None:
            continue
        sa, sw = src.section(v), dst.section(w)
        if sw is None or sw != sa and not ({sa, sw} <= {'.data', '.bss'}):
            continue
        votes[v][w] = votes[v].get(w, 0) + 1
    out = {}
    for a in want:
        tally = votes[a]
        total = sum(tally.values())
        best = max(tally.items(), key=lambda kv: kv[1]) if tally else (None, 0)
        out[a] = best[0] if total >= votes_min and best[1] >= VOTES_SHARE * total else None
    return out


def build(exe, exact_exe, exact_map):
    """(lines of the hook's file, report lines) for exe, or (None, report) with why there is none."""
    report = []
    ex = Image(read_bytes(exe))
    syms = map_symbols(exact_map)
    extents = code_extents(syms)
    same = os.path.normcase(os.path.abspath(exe)) == os.path.normcase(os.path.abspath(exact_exe))
    src = ex if same else Image(read_bytes(exact_exe))
    vt = {}
    for s, a in syms.items():
        n = vtable_name(s)
        if n is not None:
            vt.setdefault(a, set()).add(n)
    need = {k: syms.get(v) for k, v in STATICS.items()}
    funcs = {c[0]: syms.get(c[0]) for c in CHECKS}
    funcs.update({f: syms.get(f) for f in STATIC_REFS.values()})
    funcs.update({f: syms.get(f) for _, _, f in SLOTS})
    slot_vts = {v: syms.get(v) for v, _, _ in SLOTS}
    missing = [k for k, v in list(need.items()) + list(funcs.items()) + list(slot_vts.items()) if v is None]
    if missing:
        return None, report + [f'not in the map: {" ".join(missing)}']
    if same or ex.data == src.data:
        tr = {a: a for a in list(need.values()) + list(vt)}
        report.append('the map\'s own exe: addresses as the map gives them')
    else:
        tr = translate(src, ex, list(need.values()))
        tr.update(translate(src, ex, list(vt), VTABLE_VOTES_MIN))
        report.append(f'translated from {exact_exe} by its absolute references')
    lines = [FORMAT, f'pe {ex.stamp:08X} {ex.size:08X}']
    # code: at the map's address (referenced through thunks, so no votes), each checked in the exe's bytes
    for name, pats, what in CHECKS:
        a = funcs[name]
        if not patterns_in(ex.read(a, extents.get(a, CHECK_SPAN)), pats):
            return None, report + [f'{name} at {a:X}: not as expected ({what})']
        report.append(f'checked {name} at {a:X}: {what}')
    for k, a in need.items():
        t = tr.get(a)
        if t is None:
            return None, report + [f'{k} ({STATICS[k]} {a:X}): no agreed address in this exe']
        f = funcs[STATIC_REFS[k]]
        n = extents.get(f, CHECK_SPAN)
        sc, dc = src.read(f, n), ex.read(f, n)
        at = [m.start() for m in re.finditer(re.escape(struct.pack('<I', a)), sc)]
        if not at or any(dc[o:o + 4] != struct.pack('<I', t) or dc[o - 1:o] != sc[o - 1:o] for o in at):
            return None, report + [f'{k} {t:X}: not referenced where {STATIC_REFS[k]} references {a:X}']
        report.append(f'{k} {t:X} (map {a:X}; referenced {len(at)} times in {STATIC_REFS[k]})')
        lines.append(f'S {k} {t:X}')
    # vtables: one name per exe address (two names translated to one address: neither)
    named = {}
    for a, names in sorted(vt.items()):
        t = tr.get(a)
        # one vote suffices (VTABLE_VOTES_MIN) only where the exe holds a vtable there: its first slot is code
        if t is not None and len(names) == 1 and ex.section(ex.dword(t) or 0) == '.text':
            named.setdefault(t, set()).update(names)
    for v, off, f in SLOTS:
        t = tr.get(slot_vts[v])
        slot = ex.dword(t + off) if t is not None else None
        if slot is None or thunk_target(ex, slot) != funcs[f]:
            return None, report + [f'{v} +0x{off:X}: not {f} in this exe']
        report.append(f'checked {v} at {t:X} +0x{off:X}: {f}')
    kept = sorted((t, next(iter(n))) for t, n in named.items() if len(n) == 1)
    for t, n in kept:
        lines.append(f'V {t:X} {n}')
    report.append(f'{len(kept)} vtables named, {len(vt) - len(kept)} not (no agreed address, or two names at one '
                  f'address)')
    return lines, report


def sources(exe, exact=None):
    """((client-exact's exe, its map), None) to derive exe's file from, or (None, why there is none)."""
    exact_exe, exact_map = exact or exact_paths()
    beside = os.path.splitext(exe)[0] + '.map'
    if os.path.isfile(beside):
        if os.path.basename(exe).lower() != 'client-exact.exe':
            return None, 'another build of ours (a map beside it): it writes its own state log or none (C-STA-4)'
        exact_exe, exact_map = exe, beside
    for p in (exe, exact_exe, exact_map):
        if not os.path.isfile(p):
            return None, f'missing: {p}'
    return (exact_exe, exact_map), None


def derive(exe, cache_dir=CACHE_DIR, exact=None):
    """(path of the hook's file for exe, report lines); the path is None when there is none. Cached by the exe's,
    the map's and this tool's SHA-256."""
    got, why = sources(exe, exact)
    if not got:
        return None, [why]
    exact_exe, exact_map = got
    key = hashlib.sha256(':'.join((sha256_file(exe), sha256_file(exact_map), sha256_file(exact_exe),
                                   sha256_file(os.path.abspath(__file__)))).encode()).hexdigest()[:24]
    path = os.path.join(cache_dir, f'{key}.txt')
    if os.path.isfile(path):
        return path, ['cached']
    lines, report = build(exe, exact_exe, exact_map)
    if lines is None:
        return None, report
    os.makedirs(cache_dir, exist_ok=True)
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='ascii', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    try:
        os.replace(tmp, path)
    except OSError:     # another run wrote it at the same moment (Windows refuses a replace of a file being read)
        try:
            os.remove(tmp)
        except OSError:
            pass
        if not os.path.isfile(path):
            raise
        return path, report + ['written by another run at the same time']
    return path, report


def apply(env, exe, cache_dir=CACHE_DIR, exact=None):
    """D3D8SHOT_STATEHOOK for exe into env, unless env has it (an empty one leaves the hook off). One line for the
    run's log."""
    if 'D3D8SHOT_STATEHOOK' in env:
        return f'state hook: already set: D3D8SHOT_STATEHOOK={env["D3D8SHOT_STATEHOOK"]}'
    try:
        path, report = derive(exe, cache_dir, exact)
    except (OSError, ValueError, struct.error) as e:
        return f'state hook: off ({e})'
    if not path:
        return f'state hook: off ({"; ".join(report[-1:])})'
    env['D3D8SHOT_STATEHOOK'] = path
    return f'state hook: D3D8SHOT_STATEHOOK={path} ({report[-1] if report else ""})'


def _retail_exe():
    try:
        import machine
        return os.path.join(machine.get('retail_install'), 'release', 'client.exe')
    except Exception:       # noqa: BLE001 - the usual install
        return r'C:\Program Files (x86)\EA GAMES\Earth & Beyond\release\client.exe'


def main(argv=None):
    sys.path.insert(0, HERE)
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('derive', 'show'):
        s = sub.add_parser(name)
        s.add_argument('--exe')
        if name == 'derive':
            s.add_argument('--out', help='write the file here too')
    a = ap.parse_args(argv)
    exe = a.exe or _retail_exe()
    if a.cmd == 'show':
        got, why = sources(exe)
        if not got:
            print(why)
            return 1
        lines, report = build(exe, *got)
        print('\n'.join(report))
        return 0 if lines else 1
    path, report = derive(exe)
    print('\n'.join(report))
    if not path:
        return 1
    if a.out:
        with open(path, encoding='ascii') as f, open(a.out, 'w', encoding='ascii', newline='\n') as g:
            g.write(f.read())
    print(path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
