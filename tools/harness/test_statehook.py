"""statehook.py (the retail state hook's addresses) and d3d8shot_state.c (the hook, C-STA-3), checked at the source:
the vtable names as EnB-Next writes a class, the vote that translates client-exact's addresses into another image
(synthetic PE images), the cases with no file, the cache, apply's precedence; the hook's place in Hook_Present, its
reads only through Sh_Get, the fault guard, the program's own export call turning it off, the audio items' export
and mss32log's call of it. With retail and client-exact on the machine, the real derivation too."""
import os
import re
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import statehook  # noqa: E402


def pe(sections, relocs=(), base=0x400000, stamp=0x12345678):
    """A minimal PE image: sections [(name, rva, bytes)], a .reloc section holding HIGHLOW entries at relocs (VAs)."""
    blocks = b''
    pages = {}
    for va in relocs:
        rva = va - base
        pages.setdefault(rva & ~0xFFF, []).append(rva & 0xFFF)
    for page, offs in sorted(pages.items()):
        ents = b''.join(struct.pack('<H', 0x3000 | o) for o in offs)
        if len(ents) % 4:
            ents += b'\0\0'
        blocks += struct.pack('<II', page, 8 + len(ents)) + ents
    top = max(rva + len(b) for _, rva, b in sections)
    reloc_rva = (top + 0xFFF) & ~0xFFF
    secs = list(sections) + [('.reloc', reloc_rva, blocks)]
    hdr = 0x400
    raw = []
    at = hdr
    for name, rva, b in secs:
        raw.append((name, rva, b, at))
        at += (len(b) + 0x1FF) & ~0x1FF
    data = bytearray(at)
    data[0:2] = b'MZ'
    struct.pack_into('<I', data, 0x3c, 0x40)
    data[0x40:0x44] = b'PE\0\0'
    struct.pack_into('<HHIIIHH', data, 0x44, 0x14c, len(secs), stamp, 0, 0, 0xE0, 0x102)
    opt = 0x58
    struct.pack_into('<H', data, opt, 0x10b)
    struct.pack_into('<I', data, opt + 28, base)
    struct.pack_into('<I', data, opt + 56, reloc_rva + 0x1000)
    struct.pack_into('<I', data, opt + 92, 16)
    struct.pack_into('<II', data, opt + 96 + 5 * 8, reloc_rva, len(blocks))
    for i, (name, rva, b, ra) in enumerate(raw):
        struct.pack_into('<8sIIIII', data, opt + 0xE0 + i * 40, name.encode(), len(b), rva, (len(b) + 0x1FF) & ~0x1FF,
                         ra, 0)
        data[ra:ra + len(b)] = b
    return bytes(data)


def code(refs):
    """A .text of 'mov eax, [addr]' (A1 addr) at 0x10 bytes each; returns (bytes, the VAs of the operands)."""
    b = bytearray(0x10 * len(refs))
    sites = []
    for i, a in enumerate(refs):
        b[i * 0x10] = 0xA1
        struct.pack_into('<I', b, i * 0x10 + 1, a)
        sites.append(0x401000 + i * 0x10 + 1)
    return bytes(b), sites


class VtableName(unittest.TestCase):
    def test_names(self):
        self.assertEqual(statehook.vtable_name('??_7MainViewClass@@6B@'), 'MainViewClass')
        self.assertEqual(statehook.vtable_name('??_7ScannerInterface@@6BInterfaceMemberClass@@@'), 'ScannerInterface')
        self.assertEqual(statehook.vtable_name('??_7Name@Outer@@6B@'), 'Outer::Name')
        self.assertIsNone(statehook.vtable_name('??_7?$List@H@@6B@'))
        self.assertIsNone(statehook.vtable_name('?Instance@KernelClass@@2PAV1@A'))


class Translate(unittest.TestCase):
    def test_vote_follows_the_moved_static(self):
        t1, sites = code([0x500000, 0x500000, 0x500000, 0x500010])
        t2, _ = code([0x500040, 0x500040, 0x500040, 0x500010])
        a = statehook.Image(pe([('.text', 0x1000, t1)], sites))
        b = statehook.Image(pe([('.text', 0x1000, t2)], sites))
        self.assertEqual(sorted(a.relocs()), sorted(sites))
        tr = statehook.translate(a, b, [0x500000, 0x500010, 0x500020])
        self.assertEqual(tr[0x500000], 0x500040)
        self.assertIsNone(tr[0x500010])         # one vote: below VOTES_MIN
        self.assertIsNone(tr[0x500020])         # no reference
        self.assertEqual(statehook.translate(a, b, [0x500010], 1)[0x500010], 0x500010)

    def test_split_vote_and_other_instruction_refused(self):
        t1, sites = code([0x500000] * 4)
        t2, _ = code([0x500040, 0x500040, 0x500080, 0x500080])
        a = statehook.Image(pe([('.text', 0x1000, t1)], sites))
        b = statehook.Image(pe([('.text', 0x1000, t2)], sites))
        self.assertIsNone(statehook.translate(a, b, [0x500000])[0x500000])
        t3 = bytearray(t2)
        for i in range(4):
            t3[i * 0x10] = 0x8B         # another instruction before each operand: no vote at all
        c = statehook.Image(pe([('.text', 0x1000, bytes(t3))], sites))
        self.assertIsNone(statehook.translate(a, c, [0x500000])[0x500000])


class Derive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def file(self, name, data=b'x'):
        p = os.path.join(self.tmp.name, name)
        with open(p, 'wb') as f:
            f.write(data)
        return p

    def test_another_build_with_a_map_gets_none(self):
        exe = self.file('enb_transitional_client.exe')
        self.file('enb_transitional_client.map')
        path, report = statehook.derive(exe, os.path.join(self.tmp.name, 'c'))
        self.assertIsNone(path)
        self.assertIn('C-STA-4', report[-1])

    def test_missing_map_or_exe(self):
        exe = self.file('client.exe')
        path, report = statehook.derive(exe, os.path.join(self.tmp.name, 'c'),
                                        (os.path.join(self.tmp.name, 'none.exe'), os.path.join(self.tmp.name, 'n.map')))
        self.assertIsNone(path)
        self.assertIn('missing', report[-1])

    def test_apply_precedence(self):
        env = {'D3D8SHOT_STATEHOOK': ''}
        self.assertIn('already set', statehook.apply(env, 'x.exe'))
        self.assertEqual(env, {'D3D8SHOT_STATEHOOK': ''})
        env = {}
        line = statehook.apply(env, self.file('client.exe'), os.path.join(self.tmp.name, 'c'),
                               (self.file('client-exact.exe', b'MZ'), self.file('client-exact.map', b'')))
        self.assertTrue(line.startswith('state hook: off'), line)
        self.assertEqual(env, {})


class Real(unittest.TestCase):
    """The derivation on this machine's retail and client-exact, when both are there."""

    def setUp(self):
        self.exact_exe, self.exact_map = statehook.exact_paths()
        self.retail = statehook._retail_exe()
        if not all(os.path.isfile(p) for p in (self.exact_exe, self.exact_map, self.retail)):
            self.skipTest('retail or client-exact not on this machine')

    def check(self, exe, statics):
        lines, report = statehook.build(exe, self.exact_exe, self.exact_map)
        self.assertIsNotNone(lines, report)
        self.assertEqual(lines[0], statehook.FORMAT)
        for k, v in statics.items():
            self.assertIn(f'S {k} {v:X}', lines)
        self.assertEqual(len([c for c in report if c.startswith('checked ')]), len(statehook.CHECKS))
        names = {ln.split()[1]: ln.split()[2] for ln in lines if ln.startswith('V ')}
        for va, n in ((0xAFDA10, 'FontSysEditGadget'), (0xAF99D8, 'ChatGadgetClass'), (0xAFB3D4, 'TextEditorGadget'),
                      (0xAECF78, 'MainViewClass')):
            self.assertEqual(names.get(f'{va:X}'), n)
        return names

    def test_retail(self):
        # EnB-Next's statelog_source.cpp names retail's 0xBE66C0 and 0xBE5F24; client-exact's map has others
        names = self.check(self.retail, {'KernelInstance': 0xBDADBC, 'ActiveUI': 0xBE66C0, 'LeftStuckOn': 0xBE5F24})
        self.assertGreater(len(names), 1700)

    def test_client_exact(self):
        syms = statehook.map_symbols(self.exact_map)
        self.check(self.exact_exe, {k: syms[v] for k, v in statehook.STATICS.items()})


def read(name):
    with open(os.path.join(HERE, name), encoding='latin1') as f:
        return f.read().replace('\r\n', '\n')


def body(src, signature):
    i = src.index(signature)
    return src[i:src.index('\n}', i)]


class HookSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shot = read('d3d8shot.c')
        cls.hook = read('d3d8shot_state.c')

    def test_called_first_in_the_frame_point(self):
        present = body(self.shot, 'static HRESULT STDMETHODCALLTYPE Hook_Present(')
        self.assertLess(present.index('Sh_Present();'), present.index('State_Frame_Begin();'))
        self.assertIn('#include "d3d8shot_state.c"', self.shot)

    def test_writes_through_the_export(self):
        sh = body(self.hook, 'static void Sh_Present(void)\n{')
        self.assertIn('ShCalling = 1;\n\tD3D8Shot_State(ShBuf);\n\tShCalling = 0;', sh)
        self.assertIn('write = StateReady && StateFrame == f;', sh)
        self.assertNotIn('fopen', sh)
        export = body(self.shot, 'void __cdecl D3D8Shot_State(const char *json)\n{')
        self.assertLess(export.index('if (!ShCalling) ShExternal = 1;'), export.index('if (!StateReady) return;'))

    def test_only_reads(self):
        # no call through a pointer read from the program (a vtable slot's code is read, never called), every
        # program read through Sh_Get's guard
        self.assertNotRegex(self.hook, r'\)\)\s*\(')
        reads = re.findall(r'\*\(\s*(?:const\s+)?(?:DWORD|int|char|unsigned char|float)\s*\*\)\s*(\w+)', self.hook)
        self.assertTrue(set(reads) <= {'a', 'b', 'c', 'pos', 'ShShipPos', 'v'}, reads)
        get = body(self.hook, 'static int Sh_Get(DWORD addr, void *out, int n)\n{')
        self.assertIn('__try', get)
        crash = body(self.shot, 'static LONG CALLBACK Safe_Crash_Log(EXCEPTION_POINTERS *info)\n{')
        self.assertIn('if (ShGuard && ShGuard == GetCurrentThreadId()) return EXCEPTION_CONTINUE_SEARCH;', crash)
        sh = body(self.hook, 'static void Sh_Present(void)\n{')
        self.assertLess(sh.index('__asm fnstenv fpu'), sh.index('ShGuard = GetCurrentThreadId();'))
        self.assertLess(sh.index('ShGuard = 0;'), sh.index('__asm fldenv fpu'))

    def test_the_load_is_gated(self):
        load = body(self.hook, 'static void Sh_Load(void)\n{')
        self.assertIn('"D3D8SHOT_STATEHOOK"', load)
        self.assertIn('Sh_Env("ENB_STATE_LOG") || Sh_Env("D3D8SHOT_FRAMES") || Sh_Env("D3D8SHOT_QUEUE")', load)
        self.assertIn('nt->FileHeader.TimeDateStamp', load)

    def test_offsets_are_the_checked_ones(self):
        for off in ('0x112C', '0x38', '0x14', '0x18', '0x10', '0x1D0', '0xD4', '0x88', '0x90', '0x0C', '0x7C', '0x1C',
                    '0x1198', '0x1350', '0x1354', '0x1368', '0x68', '0x10BC', '0xAC', '0x78', '0x24'):
            self.assertIn(off, self.hook)
        doc = ' '.join(c[2] for c in statehook.CHECKS)
        for off in ('+0x112C', '+0x38', '+0x1D0', '+0xD4', '+0x88', '+0x0C', '+0x7C', '+0x1C', '+0x1198', '+0x1350',
                    '+0x10BC', '+0x1368', '+0x68'):
            self.assertIn(off, doc)

    def test_audio_items(self):
        import run_reference
        self.assertIn('D3d8shot_Audio_Item=_D3d8shot_Audio_Item@4', run_reference.DEF)
        self.assertIn('d3d8shot_state.c', run_reference.SOURCES)
        self.assertIn('void WINAPI D3d8shot_Audio_Item(unsigned long frame)', self.hook)
        mss = read('mss32log.c')
        line = body(mss, 'static void Line_Start(const char *ev, unsigned long index)\n{')
        for ev in ('open', 'start', 'stop', 'end', 'pause', 'resume', 'close'):
            self.assertIn(f'!strcmp(ev, "{ev}")', line)
        self.assertIn('AudioItem(f);', line)
        self.assertIn('GetProcAddress(d3d, "D3d8shot_Audio_Item")', mss)


if __name__ == '__main__':
    unittest.main()
