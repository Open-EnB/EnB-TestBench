"""Unit tests for detcensus.py's derivation of the per-exe switches from an exe's code (release_at and the others) and the
release barrier's passes of runs compared (read_releases, compare_releases). No game, no exe: the code is built here."""
import os
import shutil
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import detcensus  # noqa: E402


def wait(event):
    """call rand; cdq; mov ecx, 1000; idiv ecx; add edx, 2000; push edx; mov edx, [event]; push edx; call ebx"""
    return (b'\xe8\x00\x00\x00\x00\x99\xb9\xe8\x03\x00\x00\xf7\xf9\x81\xc2\xd0\x07\x00\x00\x52\x8b\x15'
            + struct.pack('<I', event) + b'\x52\xff\xd3')


def release_proc(event=0xBCB6DC, second_event=None, second=True):
    """Delayed_Release_Thread_Proc as retail has it (0x9FBA30): its two waits return to +0x27 and +0x119."""
    first = (b'\x51\x53\x56\x57' + b'\xe8\x00\x00\x00\x00\x99\xb9\xe8\x03\x00\x00'
             + b'\x8b\x1d' + struct.pack('<I', 0xC43E78) + b'\xf7\xf9\x81\xc2\xd0\x07\x00\x00\x52\x8b\x15'
             + struct.pack('<I', event) + b'\x52\xff\xd3')
    code = first + b'\x90' * (0xFC - len(first))
    if second:
        code += wait(second_event if second_event is not None else event)
    return code + b'\xc3' * 0x40


def reader(base, code):
    def rd(va, n):
        o = va - base
        return code[o:o + n] if 0 <= o < len(code) else b''
    return rd


class ReleaseAt(unittest.TestCase):
    def test_retail(self):
        self.assertEqual(detcensus.release_at(reader(0x9FBA30, release_proc()), 0x9FBA30), '9FBA30,9FBA57,9FBB49')

    def test_ours_moved(self):
        """client-exact's function sits 0x10 higher: so do its sites (the map gives the start)"""
        self.assertEqual(detcensus.release_at(reader(0x9FBA40, release_proc()), 0x9FBA40), '9FBA40,9FBA67,9FBB59')

    def test_not_found(self):
        self.assertIsNone(detcensus.release_at(reader(0x9FBA30, release_proc(second=False)), 0x9FBA30))
        self.assertIsNone(detcensus.release_at(reader(0x9FBA30, release_proc(second_event=0xBCB6E0)), 0x9FBA30))
        self.assertIsNone(detcensus.release_at(reader(0x9FBA30, b'\x90' * 0x200), 0x9FBA30))
        self.assertIsNone(detcensus.release_at(reader(0x9FBA30, release_proc()), 0x9FBA20))


def port_release_proc(event=0x8AB364):
    """The same function as the current MSVC builds it (EnB-Next's transitional client, 0x72CDA0): the import in edi,
    the second wait past +0x140; its waits return to +0x4A and +0x151."""
    def push_wait():
        return b'\x81\xc2\xd0\x07\x00\x00\x52\xff\x35' + struct.pack('<I', event) + b'\xff\xd7'
    first = b'\x90' * 0x35 + b'\x8b\x3d' + struct.pack('<I', 0x7E0254) + push_wait()
    return first + b'\x90' * (0x142 - len(first)) + push_wait() + b'\xc3' * 0x40


class PortBuild(unittest.TestCase):
    """The patterns the current MSVC's code needs (the bytes of EnB-Next's transitional client of 2026-12-15)."""

    def test_release(self):
        self.assertEqual(detcensus.release_at(reader(0x72CDA0, port_release_proc()), 0x72CDA0),
                         '72CDA0,72CDEA,72CEF1')

    def test_map_names_functions_not_their_data(self):
        lines = [' 0001:002be180       ?Thread_Function@LoaderThreadClass@@UAEXXZ 006bf180 f   a:b.obj',
                 ' 0001:003acaad       __ehhandler$?Thread_Function@LoaderThreadClass@@UAEXXZ 007adaad f   a:b.obj',
                 ' 0002:00090ad0       __ehfuncinfo$?Thread_Function@LoaderThreadClass@@UAEXXZ 00870ad0     a:b.obj']
        self.assertEqual(detcensus.map_addresses(lines, ['Thread_Function@LoaderThreadClass', 'Get_Milliseconds']),
                         {'Thread_Function@LoaderThreadClass': 0x6BF180, 'Get_Milliseconds': None})

    def test_map_end(self):
        """the skin renderer's range (D3D8SHOT_DRAWTAG_SKIN): the first public symbol above the function, in any order,
        header and section lines and unparsable addresses ignored"""
        lines = [' Address         Publics by Value              Rva+Base       Lib:Object',
                 ' 0001:0029a660       ?Check_If_Mesh_Fits@DX8SkinFVFCategoryContainer@@QAE_NPAVMeshModelClass@@@Z 0069d660 f   a:b.obj',
                 ' 0001:0029a370       ?Render@DX8SkinFVFCategoryContainer@@UAEXXZ 0069d370 f   a:b.obj',
                 ' 0001:0029b000       ?Reset@DX8SkinFVFCategoryContainer@@QAEXXZ 0069e000 f   a:b.obj',
                 ' 0001:00000000       ?Junk@@YAXXZ zzzzzzzz f   a:b.obj']
        self.assertEqual(detcensus.map_end(lines, 0x69D370), 0x69D660)
        self.assertIsNone(detcensus.map_end(lines, 0x69E000))

    def test_loader(self):
        for head in (b'\x81\x3d' + struct.pack('<II', 0x8E2060, 0x8E2060),                 # cmp dword [Q], Q
                     b'\xbf' + struct.pack('<I', 0x8E2060) + b'\x39\x3d' + struct.pack('<I', 0x8E2060)):   # VC6
            code = head + b'\x90' * (0x120 - len(head))
            code += b'\xe8' + struct.pack('<i', 0x7558E0 - (0x6BF180 + len(code) + 5)) + b'\xc3'
            rd = reader(0x6BF180, code)
            self.assertEqual(detcensus.loader_at(rd, 0x6BF180, lambda t: t == 0x7558E0), '6BF2A5,8E2060')
            self.assertIsNone(detcensus.loader_at(rd, 0x6BF180, lambda t: False))

    def test_rebase(self):
        tail = b'\x74\x15\xff\x15' + struct.pack('<I', 0x7E0564) + b'\xa3' + struct.pack('<I', 0x8D00CC)
        port = b'\x80\x3d' + struct.pack('<I', 0x89D638) + b'\x00' + tail
        vc6 = b'\xa0' + struct.pack('<I', 0x89D638) + b'\x84\xc0' + tail
        for code in (port, vc6):
            self.assertEqual(detcensus.rebase_at(reader(0x461B70, code), 0x461B70), '89D638,8D00CC')
        self.assertIsNone(detcensus.rebase_at(reader(0x461B70, b'\x90' * 0x20), 0x461B70))

    def test_loadpresent(self):
        view = struct.pack('<I', 0x1300)
        packets = b'\x90' * 0x6F + b'\x8b\x8e' + view + b'\x80\x79\x68\x00\x74\x07\x8b\x01\x6a\x01\xff\x50\x0c'
        render = b'\x90' * 0x68 + b'\x8b\x8e' + view + b'\x6a\x01\x8b\x01\xff\x50\x0c'
        image = packets.ljust(0x310, b'\x90') + render.ljust(0x200, b'\x90')
        rd = reader(0x507450, image)
        self.assertEqual(detcensus.loadpresent_at(rd, 0x507450, 0x507760), (0x5074D2, 0x5077D5))
        self.assertEqual(detcensus.loadpresent_at(rd, 0x507600, 0x507760), (None, None))


LOG = """detclock: virtual; main thread 1
release: the delayed-release thread is 9 (its wait at 009FBA57), created by thread 1 at frame 2805; first due 48000.000 ms (timeout 2041 ms)
release: pass 1 at frame 2928, virtual 48800.000 ms (due 48041.000, timeout 2041 ms): parked again after 0.31 ms
release: pass 2 at frame 3076, virtual 51266.667 ms (due 51267.000, timeout 2467 ms): parked again after 0.20 ms
"""


class Releases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def run_dir(self, name, text):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        with open(os.path.join(d, 'detclock.log'), 'w') as f:
            f.write(text)
        return d

    def test_read(self):
        p = detcensus.read_releases(self.run_dir('a', LOG))
        self.assertEqual([(x[0], x[1], x[2], x[4]) for x in p], [(1, 2928, 48800.0, 2041), (2, 3076, 51266.667, 2467)])
        self.assertEqual(p[0][5], 'parked again after 0.31 ms')

    def test_compare(self):
        a = self.run_dir('a', LOG)
        b = self.run_dir('b', LOG.replace('0.31 ms', '1.50 ms'))             # real time is not compared
        c = self.run_dir('c', LOG.replace('frame 3076, virtual 51266.667', 'frame 3077, virtual 51283.333'))
        d = self.run_dir('d', LOG.split('release: pass 2')[0])
        rows = detcensus.compare_releases([(r, detcensus.read_releases(r)) for r in (a, b, c, d)])
        self.assertEqual([r[2] for r in rows], [None, None, 1, 1])


class DrawKeys(unittest.TestCase):
    """`draws`: floats compare as bits when both draw logs have them (d3d8shot-drawlog 2), else as before."""

    def log(self, world_bits=None, x=1.0):
        d = {'call': 'DIP', 'prim': 4, 'prims': 1, 'verts': 3, 'stride': 32, 'fvf': 0x152, 'tex': [0, -1], 'rs': [1],
             'ts': [], 'world': [x] * 16}
        j = {'textures': [{'hash': 'aa'}], 'views': [[x] * 16], 'draws': [d]}
        if world_bits:
            d['world_bits'] = [world_bits] * 16
            j['views_bits'] = [[world_bits] * 16]
        return j

    def test_bits(self):
        a, b, views = detcensus.draw_keys(self.log('3f800000'), self.log('3f800001'))
        self.assertEqual((a[0] == b[0], a[1] == b[1], views), (True, False, False))
        a, b, views = detcensus.draw_keys(self.log('3f800000'), self.log('3f800000'))
        self.assertEqual((a, views), (b, True))

    def test_without_bits_on_one_side(self):
        for a, b in ((self.log(), self.log('3f800001')), (self.log('3f800001'), self.log())):
            x, y, views = detcensus.draw_keys(a, b)
            self.assertEqual((x, views), (y, True))
        x, y, views = detcensus.draw_keys(self.log(), self.log(x=1.0001))
        self.assertEqual((x[1] == y[1], views), (True, False))       # the world rounds to 3 places, as before


class PerModule(unittest.TestCase):
    """detclock.json's per_module (detclock.c Count_Locked, Write_Census) and the modules gate"""

    def tmpdir(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def census(self, rows):
        d = self.tmpdir()
        with open(os.path.join(d, 'detclock.json'), 'w', encoding='latin1') as f:
            f.write('{"mode": "virtual", "per_module": [' + ','.join(rows) + ']}')
        return d

    def run_main(self, argv):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = detcensus.main(argv)
        return code, out.getvalue()

    def test_gate(self):
        run = self.census(['{"module": "client.exe", "relocated": 0, "total": 5, "calls": {"timeGetTime": 4, "Sleep": 1}}',
                           '{"module": "enb_vfs.dll", "relocated": 1, "total": 0, "calls": {}}'])
        self.assertEqual(detcensus.per_module(detcensus.load(run))['client.exe'], (5, {'timeGetTime': 4, 'Sleep': 1}, False))
        code, out = self.run_main(['modules', run, '--module', 'enb_vfs.dll', '--expect-zero'])
        self.assertEqual(code, 0)
        self.assertIn('enb_vfs.dll: 0 hooked calls (relocated)', out)
        code, out = self.run_main(['modules', run, '--module', 'client.exe', '--expect-zero'])
        self.assertEqual(code, 1)
        self.assertIn('client.exe: 5 hooked calls: timeGetTime 4, Sleep 1', out)
        self.assertEqual(self.run_main(['modules', run, '--module', 'other.dll', '--expect-zero'])[0], 1)

    def test_reloaded_module_summed(self):
        run = self.census(['{"module": "enb_vfs.dll", "relocated": 0, "total": 2, "calls": {"Sleep": 2}}',
                           '{"module": "ENB_VFS.DLL", "relocated": 1, "total": 3, "calls": {"Sleep": 1, "GetTickCount": 2}}'])
        self.assertEqual(detcensus.per_module(detcensus.load(run)),
                         {'enb_vfs.dll': (5, {'Sleep': 3, 'GetTickCount': 2}, True)})

    def test_ra_where_entries(self):
        d = self.tmpdir()
        with open(os.path.join(d, 'detclock.json'), 'w', encoding='latin1') as f:
            f.write('{"per_module": [{"module": "enb_vfs.dll", "relocated": 1, "total": 0, "calls": {}}], '
                    '"calls": [{"fn": "timeGetTime", "ra_where": "client.exe+0x1234", "count": 3}], '
                    '"dynamic": [{"fn": "timeGetTime", "ra_where": "ENB_VFS.DLL+0x10", "count": 1}]}')
        self.assertEqual([s for s, _ in detcensus.where_entries(detcensus.load(d), 'enb_vfs.dll')], ['dynamic'])
        code, out = self.run_main(['modules', d, '--module', 'enb_vfs.dll', '--expect-zero'])
        self.assertEqual(code, 1)                   # 0 counted calls, but an entry names it: not zero
        self.assertIn('1 calls / dynamic entries with ra_where in enb_vfs.dll', out)

    def test_no_per_module(self):
        d = self.tmpdir()
        with open(os.path.join(d, 'detclock.json'), 'w', encoding='latin1') as f:
            f.write('{"mode": "virtual"}')
        self.assertIsNone(detcensus.per_module(detcensus.load(d)))
        self.assertEqual(self.run_main(['modules', d])[0], 1)


def make_pe(image_base, text_rva, text_bytes):
    """Build a minimal valid 32-bit PE image on disk that detcensus.image_reader() reads."""
    pe_off = 0x80
    opt_size = 0xE0
    raw_off = 0x200
    hdr = bytearray(raw_off)
    hdr[0:2] = b'MZ'
    struct.pack_into('<I', hdr, 0x3C, pe_off)
    hdr[pe_off:pe_off + 4] = b'PE\x00\x00'
    struct.pack_into('<H', hdr, pe_off + 6, 1)              # NumberOfSections
    struct.pack_into('<H', hdr, pe_off + 20, opt_size)      # SizeOfOptionalHeader
    struct.pack_into('<I', hdr, pe_off + 24 + 28, image_base)
    sec_off = pe_off + 24 + opt_size
    struct.pack_into('<8sIIII', hdr, sec_off, b'.text\x00\x00\x00', len(text_bytes), text_rva, len(text_bytes), raw_off)
    return bytes(hdr) + text_bytes


class DetMarkers(unittest.TestCase):
    """TB-6: explicit enb_det_* .map markers, single-call site thunks, legacy fallback, and --strict."""

    BASE = 0x400000
    RVA = 0x1000
    VA0 = BASE + RVA

    def tmpdir(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def run_barrier(self, text_bytes, map_lines, strict=False):
        import contextlib
        import io
        d = self.tmpdir()
        exe = os.path.join(d, 'client.exe')
        mpath = os.path.join(d, 'client.map')
        with open(exe, 'wb') as f:
            f.write(make_pe(self.BASE, self.RVA, text_bytes))
        with open(mpath, 'w', encoding='latin1') as f:
            f.write('\n'.join(map_lines) + '\n')
        argv = ['barrier', '--exe', exe, '--map', mpath]
        if strict:
            argv.append('--strict')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = detcensus.main(argv)
        text = out.getvalue()
        switches = {}
        warnings = []
        for line in text.splitlines():
            if line.startswith('#'):
                warnings.append(line)
            elif '=' in line:
                k, v = line.split('=', 1)
                switches[k] = v
        return code, switches, warnings

    def map_line(self, name, va, func=True):
        return f' 0001:{va - self.VA0:08x}       {name} {va:08x} {"f   " if func else "    "}a:b.obj'

    def test_map_c_symbols_decorated_and_undecorated(self):
        lines = [
            ' Address         Publics by Value              Rva+Base       Lib:Object',
            self.map_line('_enb_det_rebase_flag', 0x89D638, func=False),
            self.map_line('enb_det_rebase_origin', 0x8D00CC, func=False),
            self.map_line('__ehhandler$_enb_det_rebase_flag', 0x999999, func=True),
            ' 0001:00000000       _enb_det_exit_start zzzzzzzz f   a:b.obj',
        ]
        got = detcensus.map_c_symbols(lines, ['enb_det_rebase_flag', 'enb_det_rebase_origin', 'enb_det_exit_start'])
        self.assertEqual(got, {'enb_det_rebase_flag': 0x89D638, 'enb_det_rebase_origin': 0x8D00CC, 'enb_det_exit_start': None})

    def test_call_site_ra_variants(self):
        buf = bytearray(b'\x90' * 0x500)

        def put(off, code):
            buf[off:off + len(code)] = code
            return self.VA0 + off

        # 0xE8 rel32 with prologue + immediate containing decoy 0xE8/0xC3/0xFF bytes
        va_e8 = put(0x00, b'\x55\x8b\xec\xb8\xe8\xc3\xff\x15\xe8\x10\x00\x00\x00\x5d\xc3')
        # 0xFF 0x15 disp32 preceded by FF /6 stack pushes (must not confuse push [esp+8] with call)
        va_ff15 = put(0x40, b'\xff\x74\x24\x08\xff\x74\x24\x08\xff\x15\x00\x10\x80\x00\xc3')
        # 0xFF 0x50 0x0C ([eax+0Ch]) vtable call
        va_ff50 = put(0x80, b'\x8b\x4c\x24\x04\x8b\x01\x6a\x01\xff\x50\x0c\xc3')
        # 0xFF 0xD0 (call eax) with stdcall ret 8
        va_ffd0 = put(0xC0, b'\xa1\xe8\xff\xc3\x00\xff\xd0\xc2\x08\x00')
        # 0xFF 0x10 (call [eax])
        va_ff10 = put(0x100, b'\x8b\x01\xff\x10\xc3')
        # Failure cases:
        # (a) Body starting with 0xE9 jmp callee (tail call; must NOT follow 0xE9 for site thunks!)
        ilt_off = 0x140
        rel = va_ff50 - (self.VA0 + ilt_off + 5)
        va_jmp_body = put(ilt_off, b'\xe9' + struct.pack('<i', rel))
        # (b) 0 calls (ret), 2 calls, call after ret
        va_zero = put(0x180, b'\x33\xc0\xc3')
        va_two = put(0x200, b'\xe8\x00\x00\x00\x00\xe8\x00\x00\x00\x00\xc3')
        va_after_ret = put(0x240, b'\xc3\xe8\x00\x00\x00\x00\xc3')
        # (c) Unknown opcode (0x0F 0xC8 = bswap eax) after a call, before ret -> must fail closed (None)
        va_unk = put(0x280, b'\xe8\x00\x00\x00\x00\x0f\xc8\xe8\x00\x00\x00\x00\xc3')
        # (d) Tail jmp (0xE9 / 0xEB / 0xFF /4 / 0xFF /5) followed immediately by a single-call function -> None
        va_tail_e9 = put(0x2C0, b'\x55\x8b\xec\x5d\xe9\x00\x00\x00\x00\xe8\x00\x00\x00\x00\xc3')
        va_tail_eb = put(0x300, b'\xeb\x02\x90\x90\xe8\x00\x00\x00\x00\xc3')
        va_tail_ff4 = put(0x340, b'\xff\x25\x00\x10\x80\x00\xe8\x00\x00\x00\x00\xc3')
        va_tail_ff5 = put(0x380, b'\xff\x2d\x00\x10\x80\x00\xe8\x00\x00\x00\x00\xc3')
        # (e) Far call (0xFF /3) counted as a call: call + far call -> 2 calls -> None
        va_far_two = put(0x3C0, b'\xe8\x00\x00\x00\x00\xff\x1d\x00\x10\x80\x00\xc3')
        # (f) Call with no ret before limit_va (ret sits in next symbol) -> None
        va_no_ret = put(0x400, b'\xe8\x00\x00\x00\x00\x90\x90\x90\xc3')

        rd = reader(self.VA0, bytes(buf))
        self.assertEqual(detcensus.call_site_ra(rd, va_e8), va_e8 + 13)
        self.assertEqual(detcensus.call_site_ra(rd, va_ff15), va_ff15 + 14)
        self.assertEqual(detcensus.call_site_ra(rd, va_ff50), va_ff50 + 11)
        self.assertEqual(detcensus.call_site_ra(rd, va_ffd0), va_ffd0 + 7)
        self.assertEqual(detcensus.call_site_ra(rd, va_ff10), va_ff10 + 4)
        self.assertIsNone(detcensus.call_site_ra(rd, va_jmp_body))
        self.assertIsNone(detcensus.call_site_ra(rd, va_zero))
        self.assertIsNone(detcensus.call_site_ra(rd, va_two))
        self.assertIsNone(detcensus.call_site_ra(rd, va_after_ret))
        self.assertIsNone(detcensus.call_site_ra(rd, va_unk))
        self.assertIsNone(detcensus.call_site_ra(rd, va_tail_e9))
        self.assertIsNone(detcensus.call_site_ra(rd, va_tail_eb))
        self.assertIsNone(detcensus.call_site_ra(rd, va_tail_ff4))
        self.assertIsNone(detcensus.call_site_ra(rd, va_tail_ff5))
        self.assertIsNone(detcensus.call_site_ra(rd, va_far_two))
        self.assertIsNone(detcensus.call_site_ra(rd, va_no_ret, limit_va=va_no_ret + 8))
        self.assertEqual(detcensus.call_site_ra(rd, va_no_ret, limit_va=va_no_ret + 9), va_no_ret + 5)

    def _build_marker_fixture(self, prefix='_'):
        buf = bytearray(b'\x90' * 0x800)

        def put(off, code):
            buf[off:off + len(code)] = code
            return self.VA0 + off

        # Real thunks (MSVC .map gives the real body VA for site thunks and functions)
        loader_thunk = put(0x100, b'\x55\x8b\xec\xe8\x20\x00\x00\x00\x5d\xc3')                  # ra = +8
        exit_real = put(0x140, b'\x55\x8b\xec\x5d\xc3')
        # Incremental-link 0xE9 ILT stub in .text pointing to exit_real (real MSVC /INCREMENTAL layout)
        exit_ilt = put(0x030, b'\xe9' + struct.pack('<i', exit_real - (self.VA0 + 0x035)))
        noadv_thunk = put(0x180, b'\xe8\x00\x00\x00\x00\xc3')                                   # ra = +5
        rel_real = put(0x1C0, b'\x55\x8b\xec\x5d\xc3')
        rel_ilt = put(0x040, b'\xe9' + struct.pack('<i', rel_real - (self.VA0 + 0x045)))
        rel_w1 = put(0x200, b'\xff\x74\x24\x08\xff\x74\x24\x08\xff\x15\x54\x02\x7e\x00\xc3')    # ra = +14
        rel_w2 = put(0x240, b'\x8b\x44\x24\x04\xff\xd0\xc3')                                    # ra = +6
        lp_pkt = put(0x280, b'\x8b\x4c\x24\x04\x8b\x01\x6a\x01\xff\x50\x0c\xc3')                # ra = +11
        lp_frm = put(0x2C0, b'\x8b\x4c\x24\x04\x8b\x01\x6a\x01\xff\x10\xc3')                    # ra = +10

        queue_va = 0x8E2060
        flag_va = 0x89D638
        origin_va = 0x8D00CC

        map_lines = [
            ' Address         Publics by Value              Rva+Base       Lib:Object',
            self.map_line(prefix + 'enb_det_loader_queue', queue_va, func=False),
            self.map_line(prefix + 'enb_det_site_loader_switch', loader_thunk),
            self.map_line(prefix + 'enb_det_exit_start', exit_real),
            self.map_line(prefix + 'enb_det_site_noadvance_switch', noadv_thunk),
            self.map_line(prefix + 'enb_det_rebase_flag', flag_va, func=False),
            self.map_line(prefix + 'enb_det_rebase_origin', origin_va, func=False),
            self.map_line(prefix + 'enb_det_site_loadpresent_packets', lp_pkt),
            self.map_line(prefix + 'enb_det_site_loadpresent_frame', lp_frm),
            self.map_line(prefix + 'enb_det_release_start', rel_ilt),
            self.map_line(prefix + 'enb_det_site_release_wait1', rel_w1),
            self.map_line(prefix + 'enb_det_site_release_wait2', rel_w2),
        ]
        expected = {
            'D3D8SHOT_BARRIER_LOADER': f'{loader_thunk + 8:X},{queue_va:X}',
            'D3D8SHOT_BARRIER_EXIT': f'{exit_real:X},{exit_ilt:X}',
            'D3D8SHOT_CLOCK_NOADVANCE': f'{noadv_thunk + 5:X}',
            'D3D8SHOT_CLOCK_REBASE': f'{flag_va:X},{origin_va:X}',
            'D3D8SHOT_CLOCK_LOADPRESENT': f'{lp_pkt + 11:X},{lp_frm + 10:X}',
            'D3D8SHOT_BARRIER_RELEASE': f'{rel_real:X},{rel_w1 + 14:X},{rel_w2 + 6:X}',
        }
        return bytes(buf), map_lines, expected

    def test_barrier_all_six_markers_decorated_and_undecorated(self):
        for prefix in ('_', ''):
            code_bytes, map_lines, expected = self._build_marker_fixture(prefix)
            rc, switches, warnings = self.run_barrier(code_bytes, map_lines, strict=True)
            self.assertEqual(rc, 0, f'prefix={prefix!r} warnings={warnings}')
            self.assertEqual(warnings, [])
            self.assertEqual(switches, expected)

    def test_barrier_exit_start_body_stub_and_no_stub(self):
        # 1. Real map-has-body + ILT stub in .text -> body,stub
        code_bytes, map_lines, expected = self._build_marker_fixture('_')
        rc, switches, warnings = self.run_barrier(code_bytes, map_lines, strict=True)
        self.assertEqual(rc, 0)
        self.assertEqual(switches['D3D8SHOT_BARRIER_EXIT'], expected['D3D8SHOT_BARRIER_EXIT'])

        # 2. Map-has-stub (0xE9 pointing to body) -> deduplicated body,stub
        stub_map = [
            self.map_line('_enb_det_exit_start', self.VA0 + 0x030) if 'enb_det_exit_start' in ln else ln
            for ln in map_lines
        ]
        rc, switches, warnings = self.run_barrier(code_bytes, stub_map, strict=True)
        self.assertEqual(rc, 0)
        self.assertEqual(switches['D3D8SHOT_BARRIER_EXIT'], expected['D3D8SHOT_BARRIER_EXIT'])

        # 3. /INCREMENTAL:NO (no ILT stub in .text) -> body only
        no_ilt_buf = bytearray(code_bytes)
        no_ilt_buf[0x030:0x035] = b'\x90' * 5
        rc, switches, warnings = self.run_barrier(bytes(no_ilt_buf), map_lines, strict=True)
        self.assertEqual(rc, 0)
        self.assertEqual(switches['D3D8SHOT_BARRIER_EXIT'], f'{self.VA0 + 0x140:X}')

    def test_barrier_markers_take_precedence_over_legacy(self):
        code_bytes, map_lines, expected = self._build_marker_fixture('_')
        # Add legacy C++ symbol names pointing to NOPs: markers must win with zero warnings.
        map_lines.extend([
            self.map_line('?Thread_Function@LoaderThreadClass@@UAEXXZ', self.VA0 + 0x700),
            self.map_line('?Get_Milliseconds@@YAKXZ', self.VA0 + 0x710),
            self.map_line('?Optimize_LODs@PredictiveLODOptimizerClass@@SAXXZ', self.VA0 + 0x720),
        ])
        rc, switches, warnings = self.run_barrier(code_bytes, map_lines, strict=True)
        self.assertEqual(rc, 0)
        self.assertEqual(warnings, [])
        self.assertEqual(switches, expected)

    def test_barrier_legacy_fallback_when_markers_absent(self):
        buf = bytearray(b'\x90' * 0x1400)

        def put(off, code):
            buf[off:off + len(code)] = code
            return self.VA0 + off

        sw_va = put(0x020, b'\xc3')
        # Loader: cmp dword [Q], Q; call Switch_Thread
        q = 0x8E2060
        loader_off = 0x100
        loader_code = (b'\x81\x3d' + struct.pack('<II', q, q)
                       + b'\xe8' + struct.pack('<i', sw_va - (self.VA0 + loader_off + 10 + 5)) + b'\xc3')
        loader_va = put(loader_off, loader_code)
        # Exit worker thunk + Update_Lightmap_Threaded pushing it
        exit_thunk = put(0x040, b'\xe9\x00\x00\x00\x00')
        lm_va = put(0x300, b'\x68' + struct.pack('<I', exit_thunk) + b'\x53\x53\xc3')
        # Lock spin: lock bts [ebx], 0; jb +2; jmp +0; call Switch_Thread
        fs_off = 0x400
        fs_code = b'\xf0\x0f\xba\x2b\x00\x72\x02\xeb\x00\xe8' + struct.pack('<i', sw_va - (self.VA0 + fs_off + 14)) + b'\xc3'
        fs_va = put(fs_off, fs_code)
        # Get_Milliseconds
        gm_va = put(0x500, b'\x80\x3d' + struct.pack('<I', 0x89D638) + b'\x00\x74\x15\xff\x15'
                    + struct.pack('<I', 0x7E0564) + b'\xa3' + struct.pack('<I', 0x8D00CC) + b'\xc3')
        # LoadPresent
        view = struct.pack('<I', 0x1300)
        pp_va = put(0x600, b'\x8b\x8e' + view + b'\x80\x79\x68\x00\x74\x07\x8b\x01\x6a\x01\xff\x50\x0c\xc3')
        rr_va = put(0x700, b'\x8b\x8e' + view + b'\x6a\x01\x8b\x01\xff\x50\x0c\xc3')
        # Delayed_Release_Thread_Proc
        rel_va = put(0x800, port_release_proc(0x8AB364))
        # Skin render + next symbol
        skin_va = put(0xC00, b'\xc3')
        skin_end = put(0xD00, b'\xc3')
        # Optimize_LODs
        oa, no, cost = struct.pack('<I', 0xC07540), struct.pack('<I', 0xC07548), struct.pack('<I', 0xC0754C)
        opt_code = (b'\xa1' + oa + b'\x83\xec\x28\x85\xc0\x53\x0f\x84\x00\x00\x00\x00\x8b\x1d' + no
                    + b'\xa1' + oa + b'\x85\xc0\x74\x05\xa1' + no + b'\x33\xf6'
                    + b'\xc7\x05' + cost + b'\x00\x00\x00\x00\xc7\x05' + no + b'\x00\x00\x00\x00\xc3')
        opt_va = put(0xE00, opt_code)

        map_lines = [
            self.map_line('?Switch_Thread@ThreadClass@@SAXXZ', sw_va),
            self.map_line('?Thread_Function@LoaderThreadClass@@UAEXXZ', loader_va),
            self.map_line('?Update_Lightmap_Threaded@LandClass@@QAEXXZ', lm_va),
            self.map_line('?Thread_Safe_Set_Flag@FastCriticalSectionClass@@QAEXXZ', fs_va),
            self.map_line('?Get_Milliseconds@@YAKXZ', gm_va),
            self.map_line('?Process_Packets@SpaceClientClass@@QAEXXZ', pp_va),
            self.map_line('?Render@SpaceClientClass@@QAEXXZ', rr_va),
            self.map_line('?Delayed_Release_Thread_Proc@WWAudioThreadsClass@@CAXPAX@Z', rel_va),
            self.map_line('?Render@DX8SkinFVFCategoryContainer@@UAEXXZ', skin_va),
            self.map_line('?Check_If_Mesh_Fits@DX8SkinFVFCategoryContainer@@QAEXXZ', skin_end),
            self.map_line('?Optimize_LODs@PredictiveLODOptimizerClass@@SAXXZ', opt_va),
        ]
        rc, switches, warnings = self.run_barrier(bytes(buf), map_lines, strict=True)
        self.assertEqual(rc, 0, f'warnings={warnings}')
        self.assertEqual(warnings, [])
        self.assertEqual(switches['D3D8SHOT_BARRIER_LOADER'], f'{loader_va + 15:X},{q:X}')
        self.assertEqual(switches['D3D8SHOT_BARRIER_EXIT'], f'{exit_thunk:X}')
        self.assertEqual(switches['D3D8SHOT_CLOCK_NOADVANCE'], f'{fs_va + 14:X}')
        self.assertEqual(switches['D3D8SHOT_CLOCK_REBASE'], '89D638,8D00CC')
        self.assertEqual(switches['D3D8SHOT_CLOCK_LOADPRESENT'], f'{pp_va + 19:X},{rr_va + 13:X}')
        self.assertEqual(switches['D3D8SHOT_BARRIER_RELEASE'], f'{rel_va:X},{rel_va + 0x4A:X},{rel_va + 0x151:X}')
        self.assertEqual(switches['D3D8SHOT_DRAWTAG_SKIN'], f'{skin_va:X},{skin_end:X}')
        self.assertIn('D3D8SHOT_LODTRACE_AT', switches)

        # Warning alone (all 6 strict switches present, manual_lightmap emits EXIT=0 + '#' warning) must fail --strict
        manual_map = [
            self.map_line('?Update_Lightmap_ManualThreaded@LandClass@@QAEXXZ', lm_va)
            if 'Update_Lightmap_Threaded' in ln else ln
            for ln in map_lines
        ]
        rc, switches, warnings = self.run_barrier(bytes(buf), manual_map, strict=True)
        self.assertEqual(rc, 1)
        self.assertEqual(switches['D3D8SHOT_BARRIER_EXIT'], '0')
        for k in ('D3D8SHOT_BARRIER_LOADER', 'D3D8SHOT_BARRIER_EXIT', 'D3D8SHOT_CLOCK_NOADVANCE',
                  'D3D8SHOT_CLOCK_REBASE', 'D3D8SHOT_CLOCK_LOADPRESENT', 'D3D8SHOT_BARRIER_RELEASE'):
            self.assertIn(k, switches)
        self.assertTrue(any('Update_Lightmap_Threaded' in w for w in warnings))

    def test_strict_fails_on_missing_switch_or_broken_thunk_or_warning(self):
        # 1. Missing switch (drop enb_det_exit_start)
        code_bytes, map_lines, _ = self._build_marker_fixture('_')
        no_exit = [ln for ln in map_lines if 'enb_det_exit_start' not in ln]
        rc_loose, sw_loose, warn_loose = self.run_barrier(code_bytes, no_exit, strict=False)
        rc_strict, sw_strict, warn_strict = self.run_barrier(code_bytes, no_exit, strict=True)
        self.assertEqual(rc_loose, 0)
        self.assertEqual(rc_strict, 1)
        self.assertNotIn('D3D8SHOT_BARRIER_EXIT', sw_strict)
        self.assertEqual(sw_loose, sw_strict)
        self.assertTrue(any('enb_det_exit_start' in w for w in warn_strict))

        # 2. Partial enb_det_* markers: even if valid legacy Get_Milliseconds exists in the .map/image,
        #    marker mode must emit a '#' warning and fail --strict instead of silently falling back to legacy.
        partial_buf = bytearray(code_bytes)
        gm_off = 0x500
        gm_code = (b'\x80\x3d' + struct.pack('<I', 0x89D638) + b'\x00\x74\x15\xff\x15'
                   + struct.pack('<I', 0x7E0564) + b'\xa3' + struct.pack('<I', 0x8D00CC) + b'\xc3')
        partial_buf[gm_off:gm_off + len(gm_code)] = gm_code
        partial_map = [ln for ln in map_lines if 'enb_det_rebase_' not in ln]
        partial_map.append(self.map_line('?Get_Milliseconds@@YAKXZ', self.VA0 + gm_off))
        rc, switches, warnings = self.run_barrier(bytes(partial_buf), partial_map, strict=True)
        self.assertEqual(rc, 1)
        self.assertNotIn('D3D8SHOT_CLOCK_REBASE', switches)
        self.assertTrue(any('enb_det_rebase_flag' in w for w in warnings))

        # 3. Broken site thunk (0 calls): emits '#' warning, omits switch, strict exits 1
        bad_buf = bytearray(code_bytes)
        bad_buf[0x180:0x186] = b'\x90\x90\x90\x90\x90\xc3'  # replace noadv call with nops+ret
        rc, switches, warnings = self.run_barrier(bytes(bad_buf), map_lines, strict=True)
        self.assertEqual(rc, 1)
        self.assertNotIn('D3D8SHOT_CLOCK_NOADVANCE', switches)
        self.assertTrue(any('enb_det_site_noadvance_switch' in w for w in warnings))

        # 4. Incomplete marker pair (rebase flag without origin): emits '#' warning, omits switch, strict exits 1
        half_rebase = [ln for ln in map_lines if 'enb_det_rebase_origin' not in ln]
        rc, switches, warnings = self.run_barrier(code_bytes, half_rebase, strict=True)
        self.assertEqual(rc, 1)
        self.assertNotIn('D3D8SHOT_CLOCK_REBASE', switches)
        self.assertTrue(any('enb_det_rebase_origin' in w for w in warnings))

        # 5. Legacy manual_lightmap emits D3D8SHOT_BARRIER_EXIT=0 + '#' warning -> --strict exits 1
        legacy_buf = bytearray(b'\x90' * 0x100)
        legacy_map = [self.map_line('?Update_Lightmap_ManualThreaded@LandClass@@QAEXXZ', self.VA0 + 0x10)]
        rc, switches, warnings = self.run_barrier(bytes(legacy_buf), legacy_map, strict=True)
        self.assertEqual(rc, 1)
        self.assertEqual(switches['D3D8SHOT_BARRIER_EXIT'], '0')
        self.assertTrue(any('Update_Lightmap_Threaded' in w for w in warnings))


class FramesTwoColumn(unittest.TestCase):
    """detcensus.py frames() with 2-column native C-FRM-4 detclock_frames.txt (no IndexError)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _run(self, a, b):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            detcensus.main(['frames', a, b])
        return buf.getvalue()

    def test_2col_vs_9col_equal(self):
        da, db = os.path.join(self.tmp, 'a'), os.path.join(self.tmp, 'b')
        os.makedirs(da)
        os.makedirs(db)
        with open(os.path.join(da, 'detclock_frames.txt'), 'w', encoding='latin1') as f:
            f.write('# frame virtual_ms\n1 16.667\n2 33.333\n')
        with open(os.path.join(db, 'detclock_frames.txt'), 'w', encoding='latin1') as f:
            f.write('# frame virtual_ms main_calls main_hash main_sleep_ms spin_advances other_calls barrier_waits load\n'
                    '1 16.667 10 aabbccdd 0 0 0 0 0\n2 33.333 12 11223344 0 1 0 0 0\n')
        out = self._run(da, db)
        self.assertIn('2 and 2 frames; 2 compared', out)
        self.assertIn('virtual ms: equal in all 2', out)
        self.assertIn('shim-only columns 2-5', out)
        self.assertIn('frames equal in (frame, virtual ms): 2 of 2', out)

    def test_2col_diff_reports_first_frame(self):
        da, db = os.path.join(self.tmp, 'a2'), os.path.join(self.tmp, 'b2')
        os.makedirs(da)
        os.makedirs(db)
        with open(os.path.join(da, 'detclock_frames.txt'), 'w', encoding='latin1') as f:
            f.write('1 16.667\n2 33.333\n')
        with open(os.path.join(db, 'detclock_frames.txt'), 'w', encoding='latin1') as f:
            f.write('1 16.667\n2 34.000\n')
        out = self._run(da, db)
        self.assertIn('virtual ms: first differs at frame 2', out)
        self.assertIn('frames equal in (frame, virtual ms): 1 of 2', out)

    def test_9col_vs_9col_keeps_full_columns(self):
        da, db = os.path.join(self.tmp, 'a9'), os.path.join(self.tmp, 'b9')
        os.makedirs(da)
        os.makedirs(db)
        row = '1 16.667 10 aabbccdd 0 0 0 0 0\n'
        for d in (da, db):
            with open(os.path.join(d, 'detclock_frames.txt'), 'w', encoding='latin1') as f:
                f.write(row)
        out = self._run(da, db)
        self.assertIn('main hash: equal in all 1', out)
        self.assertIn('frames equal in (ms, calls, hash, sleep): 1 of 1', out)


if __name__ == '__main__':
    unittest.main()
