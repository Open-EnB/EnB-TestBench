"""texname.py: the drawn texture's content hash back to a .dds file, loose or in a MIX1 mix."""
import contextlib
import io
import os
import shutil
import struct
import tempfile
import unittest

import texname


def fnv(data):
    x = 0xcbf29ce484222325
    for b in data:
        x = ((x ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return f'{x:016x}'


def dds(w, h, levels, fourcc=None, bits=None, masks=(0, 0, 0, 0), body=b''):
    head = bytearray(128)
    head[:4] = b'DDS '
    struct.pack_into('<IIIII', head, 4, 124, 0x1007, h, w, 0)
    struct.pack_into('<I', head, 28, levels)
    if fourcc:
        struct.pack_into('<II4s', head, 76, 32, 4, fourcc)
    else:
        struct.pack_into('<IIII4I', head, 76, 32, 0x40 | (1 if masks[3] else 0), 0, bits, *masks)
    return bytes(head) + body


def mix(entries):
    """A MIX1 file of [(name, bytes)]: data, then the entry table (crc, offset, size), then the names."""
    data = b''
    offs = []
    for _, blob in entries:
        offs.append((16 + len(data), len(blob)))
        data += blob
    ho = 16 + len(data)
    table = struct.pack('<I', len(entries)) + b''.join(struct.pack('<III', i, o, s) for i, (o, s) in enumerate(offs))
    no = ho + len(table)
    names = struct.pack('<I', len(entries)) + b''.join(bytes([len(n) + 1]) + n.encode() + b'\0' for n, _ in entries)
    return b'MIX1' + struct.pack('<III', ho, no, 0) + data + table + names


class TexNameTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def test_levels_of_a_dxt1_file(self):
        body = bytes(range(32)) + bytes(8)            # 8x8: 4 blocks; 4x4: 1 block
        lv = texname.dds_levels(dds(8, 8, 2, b'DXT1', body=body))
        self.assertEqual(lv, [(0, 8, 8, 0x31545844, 128, 32), (1, 4, 4, 0x31545844, 160, 8)])

    def test_dxt1_as_the_dxt2_the_client_makes(self):
        opaque = struct.pack('<HHI', 0xF800, 0x001F, 0xFFFFFFFF)    # c0 > c1: 4 colours
        three = struct.pack('<HHI', 0x001F, 0xF800, 0x0000000F)     # c0 <= c1: pixels 0, 1 use index 3
        self.assertEqual(texname.dxt1_as_dxt2(opaque, False), b'\xff' * 8 + opaque)
        self.assertEqual(texname.dxt1_as_dxt2(three, False), b'\xff' * 8 + three)
        self.assertEqual(texname.dxt1_as_dxt2(three, True), b'\x00\xff\xff\xff\xff\xff\xff\xff' + three)

    def test_x8r8g8b8_hash_leaves_out_the_x_byte(self):
        self.assertEqual(texname.fnv64_level(b'\x01\x02\x03\x99', 22), fnv(b'\x01\x02\x03\x00'))
        self.assertEqual(texname.fnv64_level(b'\x01\x02\x03\x99', 21), fnv(b'\x01\x02\x03\x99'))

    def test_finds_a_mixed_dxt1_by_its_dxt2_hash_and_a_loose_argb_file(self):
        block = struct.pack('<HHI', 0xF800, 0x001F, 0x12345678)
        dxt1 = dds(4, 4, 1, b'DXT1', body=block)
        argb = dds(2, 1, 1, bits=32, masks=(0xff0000, 0xff00, 0xff, 0xff000000), body=bytes(range(8)))
        os.makedirs(os.path.join(self.dir, 'client', 'art'))
        with open(os.path.join(self.dir, 'client', 'mix_01.mix'), 'wb') as f:
            f.write(mix([('ship.w3d', b'not a texture'), ('HULL01.dds', dxt1)]))
        with open(os.path.join(self.dir, 'client', 'art', 'icon.dds'), 'wb') as f:
            f.write(argb)
        want = {fnv(b'\xff' * 8 + block): (4, 4, 0x32545844), fnv(bytes(range(8))): (2, 1, 21),
                '0123456789abcdef': (4, 4, 0x32545844)}
        found = texname.find(want, self.dir)
        self.assertEqual(found[fnv(b'\xff' * 8 + block)], [('mix_01.mix:HULL01.dds', 0, '4x4', 0x31545844)])
        self.assertEqual(found[fnv(bytes(range(8)))], [('client/art/icon.dds', 0, '2x1', 21)])
        self.assertNotIn('0123456789abcdef', found)

    def test_prefixes_resolve_through_the_trace(self):
        path = os.path.join(self.dir, 'drawtrace.txt')
        with open(path, 'w') as f:
            f.write('# d3d8shot-drawtrace 1 1 2\nT 0 121f39fdaa60c300 64 64 894720068 2\nT 1 - 8 8 21 1\n')
        self.assertEqual(texname.parse_wanted(['121f39', 'aaaabbbbccccdddd:16x8'], self.dir),
                         {'121f39fdaa60c300': (64, 64, 894720068), 'aaaabbbbccccdddd': (16, 8, 0)})
        with self.assertRaises(SystemExit):
            texname.parse_wanted(['ffff'], self.dir)

    def test_main_prints_the_match(self):
        block = struct.pack('<HHI', 0x07E0, 0x0000, 0)
        with open(os.path.join(self.dir, 'a.mix'), 'wb') as f:
            f.write(mix([('GREEN.dds', dds(4, 4, 1, b'DXT1', body=block))]))
        h = fnv(b'\xff' * 8 + block)
        old = texname.NAMES
        texname.NAMES = os.path.join(self.dir, 'cache.json')
        self.addCleanup(setattr, texname, 'NAMES', old)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(texname.main([f'{h}:4x4:844388420', '--data', self.dir]), 0)
        self.assertIn('a.mix:GREEN.dds level 0 (4x4, format 827611204)', out.getvalue())


if __name__ == '__main__':
    unittest.main()
