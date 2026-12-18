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
VTABLE_VOTES_MIN = 1      # a vtable is referenced by its class's constructor and destructor alone
VOTES_SHARE = 0.9

# The statics the hook reads, by their client-exact map symbols
STATICS = {
    'KernelInstance': '?Instance@KernelClass@@2PAV1@A',
    'ActiveUI': '?_ActiveUI@TextGadgetClass@@2PAV1@A',
    'LeftStuckOn': '?LeftStuckOn@@3PAVGadgetClass@@A',
}

# The functions whose code shows the offsets the hook reads (retail's bytes; d3d8shot_state.c's header has the
# meaning). Each: (map symbol, [regex over the function's first 0x400 bytes], what it shows).
CHECKS = [
    ('?Get_Avatar@ClientClass@@UAEPAVClientObjectClass@@XZ',
     [rb'\x8b\xb9\x2c\x11\x00\x00\x33\xd2\x8b\xc7\xbe\x01\x01\x00\x00\xf7\xf6\x8b\x54\x91\x38',
      rb'\x39\x7a\x14', rb'\x8b\x42\x18\xd1\xe8\xa8\x01', rb'\x8b\x52\x04', rb'\x8b\x42\x10'],
     'AvatarID +0x112C, ObjectList: 257 buckets at +0x38, a node\'s key +0x14, flags +0x18 (bit 1 the last of its '
     'bucket), next +0x04, record +0x10'),
    ('?Get_Target_Object@MainViewClass@@UAEPAVClientObjectClass@@XZ',
     [rb'^\x8b\x81\xd0\x01\x00\x00\x85\xc0\x74.\x8b\x80\xd4\x00\x00\x00\x85\xc0\x74.\x8b\x80\x88\x00\x00\x00'],
     'the cockpit +0x1D0, its scanner +0xD4, the scanner\'s object +0x88'),
    ('?Process@ViewClass@@UAEXXZ',
     [rb'\x8b\x79\x0c', rb'\x8b\x77\x04\x8a\x46\x7c', rb'\x8b\x3f'],
     'a view\'s InterfaceObjects head +0x0C, a node\'s data +0x04 and next +0x00, a window\'s Active +0x7C'),
    ('?Set_Position@RenderObjClass@@UAEXABVVector3@@@Z',
     [rb'\x89\x51\x28', rb'\x89\x51\x38', rb'\x89\x41\x48'],
     'RenderObjClass::Transform at +0x1C (the translation +0x28, +0x38, +0x48)'),
    ('?Do_Frame@SpaceClientClass@@UAEH_N@Z',
     [rb'\x8a\x86\x98\x11\x00\x00', rb'\x8b\x8e\x50\x13\x00\x00', rb'\x89\x86\xbc\x10\x00\x00'],
     'IsInitializing +0x1198, CurrentView +0x1350, CurrentTime +0x10BC'),
    ('?Render@SpaceClientClass@@UAEXXZ',
     [rb'\x8b\x86\x68\x13\x00\x00\x8a\x48\x68'],
     'LoadingView +0x1368, its IsLoading +0x68'),
    ('?As_Login_Task@LoginTaskClass@@UAEPAV1@XZ', [rb'^\x8b\xc1\xc3'], 'As_Login_Task returns this'),
    ('?As_Client_Task@ClientTaskClass@@UAEPAV1@XZ', [rb'^\x8b\xc1\xc3'], 'As_Client_Task returns this'),
    ('?As_Login_Task@KernelTaskClass@@UAEPAVLoginTaskClass@@XZ', [rb'^\x33\xc0\xc3'], 'the base answers 0'),
]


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
    """A PE image's bytes, by virtual address (sections as on disk)."""

    def __init__(self, data):
        self.data = data
        pe = struct.unpack_from('<I', data, 0x3c)[0]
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

    def offset(self, va):
        rva = va - self.base
        for _, v, size, ra, rs in self.sections:
            if v <= rva < v + size:
                o = rva - v
                return ra + o if o < rs else None
        return None

    def read(self, va, n):
        o = self.offset(va)
        return self.data[o:o + n] if o is not None else b''

    def dword(self, va):
        b = self.read(va, 4)
        return struct.unpack('<I', b)[0] if len(b) == 4 else None

    def relocs(self):
        """The virtual addresses of the image's HIGHLOW relocations: where it holds an absolute address."""
        rva, size = self.reloc_dir
        out = []
        o = self.offset(self.base + rva) if rva else None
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
    holds it, by the vote of its absolute references (the module docstring)."""
    want = set(addrs)
    votes = {a: {} for a in want}
    for site in src.relocs():
        v = src.dword(site)
        if v not in want:
            continue
        if src.read(site - 2, 2) != dst.read(site - 2, 2) or len(dst.read(site - 2, 2)) != 2:
            continue
        w = dst.dword(site)
        if w is not None:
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
    same = os.path.normcase(os.path.abspath(exe)) == os.path.normcase(os.path.abspath(exact_exe))
    src = ex if same else Image(read_bytes(exact_exe))
    vt = {}
    for s, a in syms.items():
        n = vtable_name(s)
        if n is not None:
            vt.setdefault(a, set()).add(n)
    need = {k: syms.get(v) for k, v in STATICS.items()}
    funcs = {c[0]: syms.get(c[0]) for c in CHECKS}
    missing = [k for k, v in list(need.items()) + list(funcs.items()) if v is None]
    if missing:
        return None, report + [f'not in the map: {" ".join(missing)}']
    if same or ex.data == src.data:
        tr = {a: a for a in list(need.values()) + list(funcs.values()) + list(vt)}
        report.append('the map\'s own exe: addresses as the map gives them')
    else:
        tr = translate(src, ex, list(need.values()))
        tr.update(translate(src, ex, list(vt), VTABLE_VOTES_MIN))
        tr.update({a: a for a in funcs.values()})       # code: the map's address, then CHECKS on the exe's bytes
        report.append(f'translated from {exact_exe} by its absolute references')
    lines = [FORMAT, f'pe {ex.stamp:08X} {ex.size:08X}']
    for k, a in need.items():
        t = tr.get(a)
        if t is None:
            return None, report + [f'{k} ({STATICS[k]} {a:X}): no agreed address in this exe']
        report.append(f'{k} {t:X} (map {a:X})')
        lines.append(f'S {k} {t:X}')
    for name, pats, what in CHECKS:
        a = tr.get(funcs[name])
        if a is None:
            return None, report + [f'{name}: no agreed address in this exe']
        code = ex.read(a, 0x400)
        bad = [p for p in pats if not re.search(p, code, re.S)]
        if bad:
            return None, report + [f'{name} at {a:X}: not as expected ({what})']
        report.append(f'checked {name} at {a:X}: {what}')
    named = skipped = 0
    for a, names in sorted(vt.items()):
        t = tr.get(a)
        if t is None or len(names) != 1:
            skipped += 1
            continue
        lines.append(f'V {t:X} {next(iter(names))}')
        named += 1
    report.append(f'{named} vtables named, {skipped} not (no agreed address, or two names at one address)')
    return lines, report


def derive(exe, cache_dir=CACHE_DIR, exact=None):
    """(path of the hook's file for exe, report lines); the path is None when there is none. Cached by the exe's,
    the map's and this tool's SHA-256."""
    exact_exe, exact_map = exact or exact_paths()
    beside = os.path.splitext(exe)[0] + '.map'
    if os.path.isfile(beside):
        if os.path.basename(exe).lower() != 'client-exact.exe':
            return None, ['another build of ours (a map beside it): it writes its own state log or none (C-STA-4)']
        exact_exe, exact_map = exe, beside
    for p in (exe, exact_exe, exact_map):
        if not os.path.isfile(p):
            return None, [f'missing: {p}']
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
    os.replace(tmp, path)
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
        exact_exe, exact_map = exact_paths()
        beside = os.path.splitext(exe)[0] + '.map'
        if os.path.isfile(beside) and os.path.basename(exe).lower() == 'client-exact.exe':
            exact_exe, exact_map = exe, beside
        lines, report = build(exe, exact_exe, exact_map)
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
