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
from unittest import mock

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
        a = statehook.Image(pe([('.text', 0x1000, t1), ('.data', 0x100000, b'\0' * 0x100)], sites))
        b = statehook.Image(pe([('.text', 0x1000, t2), ('.data', 0x100000, b'\0' * 0x100)], sites))
        self.assertEqual(sorted(a.relocs()), sorted(sites))
        tr = statehook.translate(a, b, [0x500000, 0x500010, 0x500020])
        self.assertEqual(tr[0x500000], 0x500040)
        self.assertIsNone(tr[0x500010])         # one vote: below VOTES_MIN
        self.assertIsNone(tr[0x500020])         # no reference
        self.assertEqual(statehook.translate(a, b, [0x500010], 1)[0x500010], 0x500010)

    def test_split_vote_and_other_instruction_refused(self):
        t1, sites = code([0x500000] * 4)
        t2, _ = code([0x500040, 0x500040, 0x500080, 0x500080])
        a = statehook.Image(pe([('.text', 0x1000, t1), ('.data', 0x100000, b'\0' * 0x100)], sites))
        b = statehook.Image(pe([('.text', 0x1000, t2), ('.data', 0x100000, b'\0' * 0x100)], sites))
        self.assertIsNone(statehook.translate(a, b, [0x500000])[0x500000])
        t3 = bytearray(t2)
        for i in range(4):
            t3[i * 0x10] = 0x8B         # another instruction before each operand: no vote at all
        c = statehook.Image(pe([('.text', 0x1000, bytes(t3)), ('.data', 0x100000, b'\0' * 0x100)], sites))
        self.assertIsNone(statehook.translate(a, c, [0x500000])[0x500000])


class ImageChecks(unittest.TestCase):
    def test_not_a_pe32(self):
        for bad in (b'', b'XX' + b'\0' * 100, pe([('.text', 0x1000, b'\x90')])[:0x40] + b'\0' * 0x400):
            with self.assertRaises(ValueError):
                statehook.Image(bad)
        good = bytearray(pe([('.text', 0x1000, b'\x90')]))
        struct.pack_into('<H', good, 0x58, 0x20b)      # PE32+
        with self.assertRaises(ValueError):
            statehook.Image(bytes(good))
        at = struct.unpack_from('<I', good, 0x3c)[0]
        for cut in (at + 26, at + 24 + 60):     # PE32 magic present, then the file ends
            short = pe([('.text', 0x1000, b'\x90')])[:cut]
            with self.assertRaises(ValueError):
                statehook.Image(short)

    def test_read_stays_in_its_section(self):
        img = statehook.Image(pe([('.text', 0x1000, b'\x90' * 0x10), ('.data', 0x2000, b'\x11' * 0x10)]))
        self.assertEqual(len(img.read(0x4011FC, 0x100)), 4)      # .text's raw data ends at 0x200 (file alignment)
        self.assertEqual(img.section(0x402000), '.data')

    def test_patterns_in_order_and_anchored(self):
        self.assertTrue(statehook.patterns_in(b'\x01\x02\x03', [rb'\x01', rb'\x03']))
        self.assertFalse(statehook.patterns_in(b'\x01\x02\x03', [rb'\x03', rb'\x01']))
        self.assertFalse(statehook.patterns_in(b'\x00\x01', [rb'^\x01']))
        self.assertEqual(statehook.code_extents({'a': 0x100, 'b': 0x110, 'c': 0x5000}),
                         {0x100: 0x10, 0x110: 0x2000, 0x5000: 0x2000})

    def test_votes_only_from_code_into_the_same_section(self):
        t1, sites = code([0x403000] * 3)
        t2, _ = code([0x401004] * 3)            # the "same" static now points into .text: refused
        sec = [('.text', 0x1000, t1), ('.data', 0x3000, b'\0' * 0x10)]
        a = statehook.Image(pe(sec, sites))
        b = statehook.Image(pe([('.text', 0x1000, t2), ('.data', 0x3000, b'\0' * 0x10)], sites))
        self.assertIsNone(statehook.translate(a, b, [0x403000])[0x403000])
        rd = bytearray(16)
        struct.pack_into('<I', rd, 0, 0x403000)
        c = statehook.Image(pe([('.text', 0x1000, b'\x90' * 0x10), ('.rdata', 0x2000, bytes(rd)),
                                ('.data', 0x3000, b'\0' * 0x10)], [0x402000]))
        self.assertIsNone(statehook.translate(c, c, [0x403000], 1)[0x403000])     # a reference from .rdata: no vote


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


    def test_cache_and_a_simultaneous_writer(self):
        lines = [statehook.FORMAT, 'pe 0 0']
        with mock.patch.object(statehook, 'build', return_value=(lines, ['built'])) as b:
            exe = self.file('client.exe')
            exact = (self.file('client-exact.exe'), self.file('client-exact.map'))
            cache = os.path.join(self.tmp.name, 'c')
            path, rep = statehook.derive(exe, cache, exact)
            self.assertEqual(rep, ['built'])
            self.assertEqual(statehook.derive(exe, cache, exact), (path, ['cached']))
            self.assertEqual(b.call_count, 1)
            os.remove(path)
            real = os.replace

            def other_wins(tmp, dst):           # another run's file is there first, and the replace is refused
                real(tmp, dst)
                raise PermissionError('in use')
            with mock.patch.object(statehook.os, 'replace', side_effect=other_wins):
                p2, rep = statehook.derive(exe, cache, exact)
            self.assertEqual(p2, path)
            self.assertIn('another run', rep[-1])
            self.assertEqual([f for f in os.listdir(cache) if f.endswith('.tmp')], [])

    def test_detswitches_apply_adds_the_hook_line(self):
        import detswitches
        env = {}
        with mock.patch.object(statehook, 'derive', return_value=(None, ['why'])), \
                mock.patch.object(detswitches, '_apply_switches', return_value='det switches'):
            line = detswitches.apply(env, 'x.exe')
        self.assertEqual(line, 'det switches; state hook: off (why)')
        self.assertEqual(env, {})


    def test_clientrun_applies_the_hook_on_a_live_state_log(self):
        # outside the virtual clock, a run with ENB_STATE_LOG gets the hook's file (TB3's live state log); none without
        import clientrun
        with mock.patch.object(statehook, 'apply', return_value='state hook: on') as ap:
            env = {'ENB_STATE_LOG': '1-100'}
            self.assertEqual(clientrun.live_state_hook(env, 'x.exe'), 'state hook: on')
            ap.assert_called_once_with(env, 'x.exe')
            ap.reset_mock()
            self.assertIsNone(clientrun.live_state_hook({}, 'x.exe'))
            self.assertIsNone(clientrun.live_state_hook({'ENB_STATE_LOG': ''}, 'x.exe'))
            ap.assert_not_called()
        src = open(clientrun.__file__, encoding='utf-8').read()     # and the run calls it when the clock is not virtual
        i = src.index('self.det_switches = detswitches.apply(env, self.src_exe)')
        self.assertIn('line = live_state_hook(env, self.src_exe)', src[i:i + 300])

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
        self.assertEqual(len([c for c in report if c.startswith('checked ')]),
                         len(statehook.CHECKS) + len(statehook.SLOTS))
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

    def tampered(self, offset_va, data):
        """a copy of retail with data at offset_va"""
        img = statehook.Image(statehook.read_bytes(self.retail))
        raw = bytearray(img.data)
        o, _ = img.offset(offset_va)
        raw[o:o + len(data)] = data
        p = os.path.join(self.tmp.name, 'client.exe')
        with open(p, 'wb') as f:
            f.write(raw)
        return p

    def setUpTmp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_a_failed_check_means_no_file(self):
        self.setUpTmp()
        syms = statehook.map_symbols(self.exact_map)
        a = syms['?Get_Game_ID@ClientObjectClass@@QAEIXZ']
        lines, report = statehook.build(self.tampered(a, b'\x8b\x81\x94'), self.exact_exe, self.exact_map)
        self.assertIsNone(lines)
        self.assertIn('GameID', report[-1])

    def test_a_static_not_referenced_means_no_file(self):
        self.setUpTmp()
        syms = statehook.map_symbols(self.exact_map)
        f = syms['?Get_Instance@KernelClass@@SAPAV1@XZ']
        lines, report = statehook.build(self.tampered(f + 1, struct.pack('<I', 0xBDADC0)), self.exact_exe,
                                        self.exact_map)
        self.assertIsNone(lines)
        self.assertIn('KernelInstance', report[-1])

    def test_a_slot_elsewhere_means_no_file(self):
        self.setUpTmp()
        syms = statehook.map_symbols(self.exact_map)
        vt = syms['??_7LoginTaskClass@@6B@']
        lines, report = statehook.build(self.tampered(vt + 8, struct.pack('<I', syms[
            '?As_Login_Task@KernelTaskClass@@UAEPAVLoginTaskClass@@XZ'])), self.exact_exe, self.exact_map)
        self.assertIsNone(lines)
        self.assertIn('LoginTaskClass', report[-1])

    def test_a_symbol_missing_from_the_map_means_no_file(self):
        self.setUpTmp()
        m = os.path.join(self.tmp.name, 'client-exact.map')
        with open(self.exact_map, encoding='latin1') as f, open(m, 'w', encoding='latin1') as g:
            g.write(''.join(ln for ln in f if '?_ActiveUI@TextGadgetClass' not in ln))
        lines, report = statehook.build(self.retail, self.exact_exe, m)
        self.assertIsNone(lines)
        self.assertIn('not in the map', report[-1])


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
        self.assertIn('ShCalling = GetCurrentThreadId();\n\tD3D8Shot_State(ShBuf);\n\tShCalling = 0;', sh)
        # nothing read on a frame with no line: the early return comes before the first read
        self.assertLess(sh.index('if (!StateReady || StateFrame != f) return;'), sh.index('kernel = Sh_D(ShKernel);'))
        self.assertLess(sh.index('if (ShExternal) {'), sh.index('if (!StateReady || StateFrame != f) return;'))
        self.assertNotIn('fopen', sh)
        export = body(self.shot, 'void __cdecl D3D8Shot_State(const char *json)\n{')
        self.assertLess(export.index('if (ShCalling != GetCurrentThreadId()) ShExternal = 1;'),
                        export.index('if (!StateReady) return;'))

    def test_only_reads(self):
        # no call through a pointer read from the program (a vtable slot's code is read, never called), every
        # program read through Sh_Get's guard
        self.assertNotRegex(self.hook, r'\)\)\s*\(')
        reads = re.findall(r'\*\(\s*(?:const\s+)?(?:DWORD|int|char|unsigned char|float)\s*\*\)\s*(\w+)', self.hook)
        self.assertTrue(set(reads) <= {'a', 'b', 'c'}, reads)
        get = body(self.hook, 'static int Sh_Get(DWORD addr, void *out, int n)\n{')
        # the crash log is told to keep out for the read alone
        self.assertLess(get.index('ShGuard = GetCurrentThreadId();'), get.index('__try'))
        self.assertLess(get.index('__except'), get.index('ShGuard = 0;'))
        self.assertEqual(self.hook.count('ShGuard = GetCurrentThreadId();'), 1)
        crash = body(self.shot, 'static LONG CALLBACK Safe_Crash_Log(EXCEPTION_POINTERS *info)\n{')
        self.assertIn('if (ShGuard && ShGuard == GetCurrentThreadId()) return EXCEPTION_CONTINUE_SEARCH;', crash)
        # no float arithmetic and no x87 state of its own: the export's State_Vel keeps the program's around vel
        code = re.sub(r'/\*.*?\*/', '', self.hook, flags=re.S)
        for word in ('__asm', 'fnsave', 'frstor', 'fldcw', 'float ', 'double '):
            self.assertNotIn(word, code, word)

    def test_the_load_is_gated(self):
        load = body(self.hook, 'static void Sh_Load(void)\n{')
        self.assertIn('"D3D8SHOT_STATEHOOK"', load)
        self.assertIn('Sh_Env("ENB_STATE_LOG") || Sh_Env("D3D8SHOT_FRAMES") || Sh_Env("D3D8SHOT_QUEUE")', load)
        self.assertIn('nt->FileHeader.TimeDateStamp', load)

    # every member offset the hook reads (Sh_D / Sh_B / Sh_Get of 'x + OFF'), and the CHECKS that show it in retail
    OFFSETS = ('0x04', '0x10', '0x78', '0x1350', '0x1354', '0x1358', '0x135C', '0x1360', '0x1364', '0x1368', '0x1198',
               '0x68', '0x112C', '0x38', '0x14', '0x18', '0xAC', '0x1C', '0x1D0', '0xD4', '0x88', '0x90', '0x0C', '0x7C',
               '0x24')

    def test_offsets_are_the_checked_ones(self):
        read = set(re.findall(r'Sh_(?:D|B|Get)\(\w+ \+ (0x[0-9A-F]+)', self.hook))
        # + 4 written in decimal: Current_Task and a node's next / data
        self.assertIn('Sh_D(kernel + 4)', self.hook)
        self.assertIn('Sh_D(node + 4)', self.hook)
        self.assertEqual(read | {'0x04'}, set(self.OFFSETS))
        doc = ' '.join(c[2] for c in statehook.CHECKS)
        for off in self.OFFSETS:
            self.assertIn('+' + off if off != '0x04' else '+0x04', doc, off)
        self.assertNotIn('0x10BC', self.hook.split('*/', 1)[1])         # vel by the line's ms, not CurrentTime
        slots = {(v, o) for v, o, _ in statehook.SLOTS}
        self.assertEqual(slots, {(v, o) for v in ('??_7LoginTaskClass@@6B@', '??_7ClientTaskClass@@6B@')
                                 for o in (0x08, 0x0C)})
        self.assertIn('Sh_Self(task, 2)', self.hook)
        self.assertIn('Sh_Self(task, 3)', self.hook)

    def test_focus_fault_and_empty_tip(self):
        fo = body(self.hook, 'static void Sh_Focus(void)\n{')
        self.assertEqual(fo.count('if (ShBad) goto fault;'), 4)
        self.assertIn('if (text[0]) {', fo)
        self.assertTrue(fo.rstrip().endswith('Sh_Name(NULL);'))     # null, counted in ShNulls

    def test_ship_vel_is_the_exports(self):
        sf = body(self.hook, 'static void Sh_Ship_Field(DWORD client)\n{')
        # vel written as zeros for D3D8Shot_State to fill (State_Vel, the same arithmetic as for the program's lines)
        self.assertIn('Sh_Put(",\\"vel\\":[\\"00000000\\",\\"00000000\\",\\"00000000\\"]}");', sf)
        self.assertLess(sf.index('if (!ro || ShBad) {'), sf.index('Sh_Put("{\\"pos\\":");'))
        for gone in ('Sh_Ship(', 'ShShip', 'StateMs', 'StateVel'):
            self.assertNotIn(gone, self.hook, gone)
        self.assertIn('State_Vel(pos, ms, vel);', body(self.shot, 'void __cdecl D3D8Shot_State(const char *json)\n{'))

    def test_load_frees_on_failure(self):
        load = body(self.hook, 'static void Sh_Load(void)\n{')
        self.assertEqual(load.count('Sh_Free();'), 3)
        self.assertIn('if (oom) {', load)

    def test_audio_items(self):
        import run_reference
        self.assertIn('D3d8shot_Audio_Item=_D3d8shot_Audio_Item@4', run_reference.DEF)
        self.assertIn('d3d8shot_state.c', run_reference.SOURCES)
        item = body(self.hook, 'void WINAPI D3d8shot_Audio_Item(unsigned long frame)\n{')
        self.assertTrue(item.split('{', 1)[1].strip().startswith('long late = 0;\n\tSh_Audio_Ready();'))   # before DllMain too
        self.assertIn('late = ++ShAudioLate;', item)
        # H2: the late note is written after ShAudioLock is released (never nested in it), at once
        self.assertLess(item.index('LeaveCriticalSection(&ShAudioLock);'), item.index('Sh_Late_Note(frame, late);'))
        note = body(self.hook, 'static void Sh_Late_Note(unsigned long frame, long count)\n{')
        self.assertNotIn('ShAudioLock', note)
        self.assertIn('State_Note_Always(', note)
        # the close total for every writer, not only the hook's (ShState), opening the file if need be
        close_ = body(self.hook, 'static void Sh_Close_Note(void)\n{')
        self.assertIn('(the earliest frame %lu)', close_)
        self.assertLess(close_.index('if (late)'), close_.index('State_Note_Always('))
        self.assertNotIn('if (ShState != 1 || !StateDiag) return;', close_)
        # M3: a fault in a window's class read ends the list there, no stray "?"
        windows = body(self.hook, 'static void Sh_Windows(DWORD view)\n{')
        self.assertLess(windows.index('Sh_Class(w);'), windows.index('if (ShBad) break;'))
        self.assertLess(windows.index('if (ShBad) break;'), windows.index('Sh_Str(name ? name : "?");'))
        cls_ = body(self.hook, 'static const char *Sh_Class(DWORD object)\n{')
        self.assertLess(cls_.index('if (ShBad) return NULL;'), cls_.index('ShUnnamed++;'))
        # Sh_Note: ShNoted read and set under StateLock
        note_ = body(self.hook, 'static void Sh_Note(unsigned kind, const char *format, const char *arg)\n{')
        self.assertLess(note_.index('EnterCriticalSection(&StateLock);'), note_.index('ShNoted & kind'))
        close = body(self.hook, 'static void Sh_Close_Note(void)\n{')
        self.assertIn('late = ShAudioLate;', close)                         # the total, at the end too
        mss = read('mss32log.c')
        line = body(mss, 'static void Line_Start(const char *ev, unsigned long index)\n{')
        items = body(mss, 'static int Is_Item(const char *ev)\n{')
        for ev in ('open', 'start', 'stop', 'end', 'pause', 'resume', 'close'):
            self.assertIn(f'!strcmp(ev, "{ev}")', items)
        self.assertIn('if (item && Is_Item(ev))', line)
        self.assertIn('item(f);', line)
        look = body(mss, 'static void Frame_Look(void)\n{')
        self.assertLess(look.index('AudioItem = '), look.index('Frame = f;'))
        self.assertIn('GetProcAddress(d3d, "D3d8shot_Audio_Item")', mss)
        # F3: the hook writes a placeholder; the export puts the count there for every writer
        self.assertIn('Sh_Put("},\\"audio\\":0}");', self.hook)
        self.assertNotIn('Sh_Audio((unsigned long)f)', self.hook)
        present = body(self.hook, 'static void Sh_Present(void)\n{')
        tail = present[present.index('Sh_Put("},\\"audio\\":0}");'):present.index('if (ShOver)')]
        self.assertEqual(tail.count('Sh_Put('), 1, tail)        # the object ends at the placeholder's '}'
        state = read('d3d8shot.c')
        self.assertIn('sprintf(count, "%lu", Sh_Audio((unsigned long)f));', state)
        # O-STA-5's notes are written past state_diag.txt's cap: the faults and the late items
        self.assertIn('#define SH_ALWAYS\t\t(0x01 | 0x80 | 0x100 | 0x200)', self.hook)
        self.assertIn('if (kind & SH_ALWAYS) State_Note_Always(format, arg);', self.hook)



def _clang_cl():
    import shutil
    for c in (shutil.which('clang-cl'), r'C:\Program Files\LLVM\bin\clang-cl.exe'):
        if c and os.path.exists(c):
            return c
    return None


# mss32log.c's Is_Item, Item_Unlogged and Ev, with the rest stubbed: the caller's module, the log's decision, the
# proxy's exports. main: per case 'ENABLED EXE EVENT' -> what the proxy was told and whether a line started
MSS_HARNESS = r'''
#include <stdio.h>
#include <string.h>
typedef struct { int dummy; } CRITICAL_SECTION;
static void EnterCriticalSection(CRITICAL_SECTION *c) { (void)c; }
static void LeaveCriticalSection(CRITICAL_SECTION *c) { (void)c; }
static CRITICAL_SECTION Lock;
static int Enabled, Opened, Started;
typedef unsigned long DWORD;
static DWORD Last_Err = 0;
static DWORD GetLastError(void) { return Last_Err; }
static void SetLastError(DWORD e) { Last_Err = e; }
static int Passive = 0;         /* mss32log's default mode, the one this test holds */
static DWORD Saved_Err;
static unsigned long Index, Told = 0, Count = 0;
static void Open_Log(void) { Opened++; Enabled = 0; }
static int From_Exe(void *caller) { return caller != 0; }
static void Frame_Look(void) { }
static unsigned long __stdcall Frame_Fn(void) { return 7; }
static void __stdcall Item_Fn(unsigned long f) { Told = f; Count++; }
typedef unsigned long (__stdcall *FrameFn)(void);
typedef void (__stdcall *AudioItemFn)(unsigned long);
static FrameFn Frame = Frame_Fn;
static AudioItemFn AudioItem = Item_Fn;
static void Line_Start(const char *ev, unsigned long index) { (void)ev; (void)index; Started++; }
%s
int main(void)
{
    static const char *evs[] = { "open", "start", "stop", "end", "pause", "resume", "close", "load", "alloc", "position" };
    int e, k, r;
    for (e = -1; e <= 1; e++)
        for (k = 0; k <= 1; k++)
            for (r = 0; r < 10; r++) {
                Enabled = e; Count = 0; Told = 0; Started = 0;
                int got = Ev(evs[r], k ? (void *)1 : (void *)0);
                printf("%%d %%d %%s %%d %%lu %%lu %%d\n", e, k, evs[r], got, Count, Told, Started);
            }
    /* an older proxy (no D3d8shot_Audio_Item) or none at all (no D3d8shot_Frame): nothing counted, no call made */
    for (k = 0; k < 2; k++) {
        Frame = k ? 0 : Frame_Fn;
        AudioItem = k ? Item_Fn : 0;
        Enabled = 0; Count = 0;
        Ev("start", (void *)1);
        printf("null %%d %%lu\n", k, Count);
    }
    return 0;
}
'''

# H1: mss32log's own Open_Log and Ev with a real lock and a second thread. MSS32LOG_FILE set: while the first event
# opens the log (CreateFileA, then the header) another thread's event must wait at the lock and then be logged, never
# counted unlogged (Item_Unlogged) beside it; unset: off, the items counted unlogged
MSS_OPEN_HARNESS = r'''
#include <windows.h>
#include <stdio.h>
#include <string.h>
static CRITICAL_SECTION Lock;
static HANDLE LogFile = INVALID_HANDLE_VALUE;
static LARGE_INTEGER Freq, T0;
static volatile LONG Count = 0, Started = 0, Racing = 0;
static unsigned long Index = 0;
static int Passive = 0;         /* mss32log's default mode, the one this test holds */
static DWORD Saved_Err;
static volatile LONG SeenAtHeader = 99, SeenAtCreate = 99, CountAtCreate = -1, CountAtHeader = -1;
static int From_Exe(void *caller) { return caller != 0; }
static void Frame_Look(void) { }
static unsigned long __stdcall Frame_Fn(void) { return 7; }
static void __stdcall Item_Fn(unsigned long f) { (void)f; InterlockedIncrement(&Count); }
typedef unsigned long (__stdcall *FrameFn)(void);
typedef void (__stdcall *AudioItemFn)(unsigned long);
static FrameFn Frame = Frame_Fn;
static AudioItemFn AudioItem = Item_Fn;
static void Line_Start(const char *ev, unsigned long index) { (void)ev; (void)index; InterlockedIncrement(&Started); }
static DWORD WINAPI Other(LPVOID p);
static HANDLE Thread = NULL;
static void Race(void)
{
    if (!Racing) {
        Racing = 1;
        Thread = CreateThread(NULL, 0, Other, NULL, 0, NULL);
    }
    Sleep(100);       /* the other thread's event, meanwhile */
}
static HANDLE WINAPI Test_CreateFileA(LPCSTR a, DWORD b, DWORD c, LPSECURITY_ATTRIBUTES d, DWORD e, DWORD f, HANDLE g)
{
    Race();
    SeenAtCreate = 0; CountAtCreate = Count;
    return CreateFileA(a, b, c, d, e, f, g);
}
static int Enabled_Now(void);
static void Header(void)
{
    Race();
    SeenAtHeader = Enabled_Now(); CountAtHeader = Count;
}
%s
static int Enabled_Now(void) { return Enabled; }
static DWORD WINAPI Other(LPVOID p) { (void)p; if (Ev("start", (void *)1)) LeaveCriticalSection(&Lock); return 0; }
int main(void)
{
    int got;
    InitializeCriticalSection(&Lock);
    got = Ev("start", (void *)1);
    if (got) LeaveCriticalSection(&Lock);
    if (Thread) WaitForSingleObject(Thread, 5000);
    printf("%%d %%d %%ld %%ld %%ld %%ld %%ld %%ld\n", got, Enabled, Count, Started, SeenAtHeader, CountAtCreate,
           CountAtHeader, Racing);
    if (LogFile != INVALID_HANDLE_VALUE) CloseHandle(LogFile);
    return 0;
}
'''


@unittest.skipUnless(_clang_cl(), 'clang-cl not installed')
class Mss32logItemsCompiled(unittest.TestCase):
    """Contract C-STA-1's audio: mss32log reports each of the exe's audio items to the proxy with its frame whether or
    not the audio log is written (MSS32LOG_FILE unset: Enabled 0, or decided 0 at the first call), through the same
    From_Exe filter, and starts no line then; the other events are never reported."""

    def test_counted_with_the_log_off(self):
        import subprocess
        import shutil
        mss = read('mss32log.c')
        parts = []
        for sig in ('static int Is_Item(const char *ev)\n{', 'static void Item_Unlogged(const char *ev)\n{',
                    'static int Ev(const char *ev, void *caller)\n{'):
            i = mss.index(sig)
            parts.append(mss[i:mss.index('\n}\n', i) + 3])
        tmp = tempfile.mkdtemp(prefix='mssitems-')
        try:
            with open(os.path.join(tmp, 'h.c'), 'w', newline='\n') as f:
                f.write(MSS_HARNESS % '\n'.join(parts))
            r = subprocess.run([_clang_cl(), '-m32', '/nologo', '/W3', 'h.c', '/Feh.exe'], cwd=tmp, capture_output=True,
                               text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            out = subprocess.run([os.path.join(tmp, 'h.exe')], capture_output=True, text=True).stdout.split()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        nulls = out[-6:]
        out = out[:-6]
        self.assertEqual(nulls, ['null', '0', '0', 'null', '1', '0'])        # Frame or AudioItem NULL: nothing
        rows = [out[i:i + 7] for i in range(0, len(out), 7)]
        self.assertEqual(len(rows), 60)
        items = {'open', 'start', 'stop', 'end', 'pause', 'resume', 'close'}
        for e, k, ev, got, count, told, started in rows:
            e, k = int(e), int(k)
            want_count = 1 if (k and ev in items and e != 1) else 0     # e 1: Line_Start reports it (logged)
            self.assertEqual(int(count), want_count, (e, k, ev))
            if want_count:
                self.assertEqual(told, '7')                             # the frame being drawn, from the proxy
            self.assertEqual(int(got), 1 if (k and e == 1) else 0, (e, k, ev))
            self.assertEqual(int(started), 1 if (k and e == 1) else 0, (e, k, ev))


    def test_open_log_transition(self):
        """H1: Enabled is -1 until Open_Log's outcome is final; a second thread's event during the open waits at the
        lock and is then logged (Line_Start), never counted unlogged beside it."""
        import subprocess
        import shutil
        mss = read('mss32log.c')
        self.assertIn('static volatile int Enabled = -1;', mss)
        parts = ['static volatile int Enabled = -1;\n']
        for sig in ('static int Is_Item(const char *ev)\n{', 'static void Item_Unlogged(const char *ev)\n{',
                    'static void Open_Log(void)\n{', 'static int Ev(const char *ev, void *caller)\n{'):
            i = mss.index(sig)
            parts.append(mss[i:mss.index('\n}\n', i) + 3])
        code = '\n'.join(parts).replace('LogFile = CreateFileA(', 'LogFile = Test_CreateFileA(')
        tmp = tempfile.mkdtemp(prefix='mssopen-')
        try:
            with open(os.path.join(tmp, 'h.c'), 'w', newline='\n') as f:
                f.write(MSS_OPEN_HARNESS % code)
            r = subprocess.run([_clang_cl(), '-m32', '/nologo', '/W3', 'h.c', '/Feh.exe'], cwd=tmp, capture_output=True,
                               text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            on = dict(os.environ, MSS32LOG_FILE=os.path.join(tmp, 'audio.jsonl'))
            off = {k: v for k, v in os.environ.items() if k != 'MSS32LOG_FILE'}
            got_on = subprocess.run([os.path.join(tmp, 'h.exe')], env=on, capture_output=True, text=True).stdout.split()
            got_off = subprocess.run([os.path.join(tmp, 'h.exe')], env=off, capture_output=True, text=True).stdout.split()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        # on: both events logged, none counted unlogged; at the header Enabled was still -1, and the other thread
        # had counted nothing while the file was being created or the header written
        self.assertEqual(got_on, ['1', '1', '0', '2', '-1', '0', '0', '1'])
        # off: decided 0 at once; the event counted unlogged, not logged (no CreateFileA, no header)
        self.assertEqual(got_off[:4], ['0', '0', '1', '0'])        # one event: nothing raced it


if __name__ == '__main__':
    unittest.main()
