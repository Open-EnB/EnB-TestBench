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


if __name__ == '__main__':
    unittest.main()
