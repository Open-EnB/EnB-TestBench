"""milesimports.py on synthetic PE32 images, and the guard's list against mss32log.c's generated block."""
import contextlib
import io
import os
import re
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audiolog  # noqa: E402
import milesimports  # noqa: E402

BASE = 0x400000


def pe(imports=None, delay=None, delay_rva=True, extra=b''):
    """A minimal PE32 image with one section at RVA 0x1000. imports / delay: {dll: [name or ordinal int]}."""
    sec = bytearray()

    def put(b):
        at = 0x1000 + len(sec)
        sec.extend(b)
        while len(sec) % 4:
            sec.append(0)
        return at

    def thunks(names, add):
        values = [0x80000000 | n if isinstance(n, int) else put(b'\0\0' + n.encode() + b'\0') + add for n in names]
        return put(struct.pack(f'<{len(values) + 1}I', *values, 0))

    dirs = [(0, 0)] * 16
    if imports is not None:
        rows = [(thunks(n, 0), put(d.encode() + b'\0')) for d, n in imports.items()]
        dirs[1] = (put(b''.join(struct.pack('<IIIII', t, 0, 0, d, t) for t, d in rows) + bytes(20)), 20)
    if delay is not None:
        add = 0 if delay_rva else BASE
        rows = [(thunks(n, add), put(d.encode() + b'\0')) for d, n in delay.items()]
        dirs[13] = (put(b''.join(struct.pack('<IIIIIIII', 1 if delay_rva else 0, d + add, 0, 0, t + add, 0, 0, 0)
                                 for t, d in rows) + bytes(32)), 32)
    put(extra)
    raw = (len(sec) + 511) // 512 * 512 or 512
    head = bytearray(0x200)
    head[:2] = b'MZ'
    struct.pack_into('<I', head, 0x3C, 0x40)
    head[0x40:0x44] = b'PE\0\0'
    struct.pack_into('<HHIIIHH', head, 0x44, 0x14C, 1, 0, 0, 0, 224, 0x102)
    opt = 0x58
    struct.pack_into('<H', head, opt, 0x10B)
    struct.pack_into('<I', head, opt + 28, BASE)
    struct.pack_into('<I', head, opt + 92, 16)
    for k, (rva, size) in enumerate(dirs):
        struct.pack_into('<II', head, opt + 96 + 8 * k, rva, size)
    struct.pack_into('<8sIIII', head, opt + 224, b'.rdata', raw, 0x1000, raw, 0x200)
    return bytes(head) + bytes(sec).ljust(raw, b'\0')


CLEAN = ['_AIL_startup@0', '_AIL_sample_ms_position@12', '_AIL_set_file_callbacks@16', '_AIL_stream_loop_count@4']


class Check(unittest.TestCase):
    def test_a_client_of_the_virtual_getters_passes(self):
        verdict, fails, imported = milesimports.check(pe({'KERNEL32.dll': ['GetProcAddress'], 'Mss32.dll': CLEAN}))
        self.assertEqual((verdict, fails), ('PASS', []))
        self.assertIn('AIL_sample_ms_position', imported)

    def test_every_listed_name_fails_alone(self):
        for name in milesimports.NAMES:
            verdict, fails, _ = milesimports.check(pe({'mss32.dll': CLEAN + [f'_{name}@8']}))
            self.assertEqual((verdict, fails), ('FAIL', [f'import:{name}']), name)

    def test_status_and_callback_are_named(self):
        verdict, fails, _ = milesimports.check(
            pe({'mss32.dll': CLEAN + ['_AIL_register_EOS_callback@8', '_AIL_sample_status@4']}))
        self.assertEqual((verdict, fails), ('FAIL', ['import:AIL_register_EOS_callback', 'import:AIL_sample_status']))

    def test_delay_loaded_and_ordinal(self):
        for rva in (True, False):
            verdict, fails, _ = milesimports.check(pe({'mss32.dll': CLEAN}, delay={'mss32.dll': ['_AIL_stream_status@4']},
                                                      delay_rva=rva))
            self.assertEqual((verdict, fails), ('FAIL', ['import:AIL_stream_status']), rva)
        self.assertEqual(milesimports.check(pe({'mss32.dll': [17]}))[:2], ('FAIL', ['import:#17']))

    def test_a_name_held_for_get_proc_address(self):
        for text in (b'_AIL_sample_status@4\0', b'\0AIL_register_timer\0'):
            verdict, fails, _ = milesimports.check(pe({'mss32.dll': CLEAN}, extra=text))
            self.assertEqual(verdict, 'FAIL', text)
            self.assertTrue(fails[0].startswith('string:AIL_'), fails)
        self.assertEqual(milesimports.check(pe({'mss32.dll': CLEAN}, extra=b'EMAIL_ms_count\0'))[0], 'PASS')

    def test_nothing_to_check_is_never_a_pass(self):
        self.assertEqual(milesimports.check(pe({'KERNEL32.dll': ['Sleep']}))[:2],
                         ('NOT-COMPARABLE', ['no-mss32-import']))
        self.assertEqual(milesimports.check(b'junk')[0], 'NOT-COMPARABLE')

    def test_background_is_answered_from_the_virtual_clock(self):
        self.assertEqual(milesimports.check(pe({'mss32.dll': CLEAN + ['_AIL_background@0']}))[:2], ('PASS', []))
        self.assertEqual(milesimports.UNDECIDED, ())
        self.assertIn('AIL_background', milesimports.VIRTUAL)
        self.assertIn('AIL_background', audiolog.logged_names())          # written out in mss32log.c, not a thunk

    @mock.patch.object(milesimports, 'UNDECIDED', ('AIL_background',))
    def test_an_undecided_import_is_never_a_pass(self):
        image = pe({'mss32.dll': CLEAN + ['_AIL_background@0']})
        self.assertEqual(milesimports.check(image)[:2], ('NOT-COMPARABLE', ['undecided:AIL_background']))
        image = pe({'mss32.dll': CLEAN + ['_AIL_background@0', '_AIL_sample_status@4']})
        self.assertEqual(milesimports.check(image)[:2], ('FAIL', ['import:AIL_sample_status']))

    @mock.patch.object(milesimports, 'UNDECIDED', ('AIL_background',))
    def test_an_undecided_name_held_for_get_proc_address(self):
        for extra in (b'_AIL_background@0\0', b'\0AIL_background\0'):
            image = pe({'mss32.dll': CLEAN}, extra=extra)
            self.assertEqual(milesimports.check(image)[:2], ('NOT-COMPARABLE', ['undecided-string:AIL_background']))
        image = pe({'KERNEL32.dll': ['GetProcAddress']}, extra=b'_AIL_background@0\0')
        self.assertEqual(milesimports.check(image)[:2], ('NOT-COMPARABLE', ['undecided-string:AIL_background']))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'a.exe')
            with open(path, 'wb') as f:
                f.write(image)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(milesimports.main(['check', path]), 2)
        self.assertIn('fail=[a.exe:undecided-string:AIL_background]', out.getvalue())

    def test_a_longer_name_is_not_a_listed_one(self):
        for extra in (b'MY_AIL_ms_count\0', b'__AIL_ms_count\0', b'XAIL_ms_count\0'):
            self.assertEqual(milesimports.check(pe({'mss32.dll': CLEAN}, extra=extra))[0], 'PASS', extra)
        self.assertEqual(milesimports.check(pe({'mss32.dll': CLEAN}, extra=b'\0_AIL_ms_count\0'))[1],
                         ['string:AIL_ms_count'])

    def test_malformed_images_are_not_comparable(self):
        good = pe({'mss32.dll': CLEAN})
        self.assertEqual(milesimports.check(good)[0], 'PASS')
        opt = 0x58

        def patched(at, fmt, value):
            image = bytearray(good)
            struct.pack_into(fmt, image, at, value)
            return bytes(image)
        dirs = struct.unpack_from('<I', good, opt + 96 + 8)[0] - 0x1000 + 0x200
        bound = patched(dirs, '<I', 0)          # no original thunk ...
        bound = bytearray(bound)
        struct.pack_into('<I', bound, dirs + 4, 0x12345678)        # ... and bound (a time stamp)
        for why, image in (
                ('section past the end', patched(opt + 224 + 16, '<I', 0x100000)),
                ('directories past the optional header', patched(opt + 92, '<I', 200)),
                ('bound without an original thunk', bytes(bound))):
            verdict, items, _ = milesimports.check(image)
            self.assertEqual(verdict, 'NOT-COMPARABLE', why)
            self.assertTrue(items[0].startswith('unreadable: '), (why, items))

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            good, bad, none = (os.path.join(tmp, n) for n in ('good.exe', 'bad.exe', 'none.exe'))
            for path, image in ((good, pe({'mss32.dll': CLEAN})), (bad, pe({'mss32.dll': ['_AIL_sample_status@4']})),
                                (none, pe({'KERNEL32.dll': ['Sleep']}))):
                with open(path, 'wb') as f:
                    f.write(image)

            def run(*paths):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = milesimports.main(['check', *paths])
                return rc, out.getvalue().strip().splitlines()[-1]
            self.assertEqual(run(good), (0, f'RES PASS 1/1 exit=0 fail=[] run={good}'))
            rc, line = run(good, bad)
            self.assertEqual(rc, 1)
            self.assertTrue(line.startswith('RES FAIL 1/2 exit=1 fail=[bad.exe:import:AIL_sample_status] '), line)
            rc, line = run(none)
            self.assertEqual(rc, 2)
            self.assertTrue(line.startswith('RES NOT-COMPARABLE 0/1 exit=2 fail=[none.exe:no-mss32-import] '), line)


class Classified(unittest.TestCase):
    """Every export the proxy forwards with a plain or a watched thunk, __cdecl, __fastcall, DLS and RIB names too,
    is in exactly one of NAMES, UNDECIDED or NOT_WATCHED."""

    def test_every_forwarded_thunk_is_classed_once(self):
        with open(audiolog.SRC, encoding='utf-8') as f:
            src = f.read()
        block = re.search(r'/\* GENERATED-BEGIN.*?GENERATED-END \*/', src, re.S).group(0)
        thunks = re.findall(r'^D __declspec\(naked\) void __\w+ (\w+)\(', block, re.M)
        self.assertEqual(len(thunks), len(re.findall(r'__declspec\(naked\)', block)))
        self.assertEqual(len(thunks), len(re.findall(r'^static FARPROC p_', block, re.M)) - len(audiolog.logged_names()))
        skipped = [n for text in milesimports.NOT_WATCHED.values() for n in text.split()]
        classed = list(milesimports.NAMES) + list(milesimports.UNDECIDED) + skipped
        self.assertEqual(sorted(set(thunks) - set(classed)), [], 'forwarded, in no list')
        self.assertEqual(sorted(set(classed) - set(thunks)), [], 'listed, not a forwarded export')
        self.assertEqual(len(classed), len(set(classed)), 'in two lists')
        self.assertEqual(milesimports.UNDECIDED, (), 'nothing waits undecided')


class Guard(unittest.TestCase):
    """mss32log.c's generated block guards exactly the list (regenerate with audiolog.py gen)."""

    def test_the_proxy_guards_every_listed_name_and_no_other(self):
        with open(audiolog.SRC, encoding='utf-8') as f:
            src = f.read()
        block = re.search(r'/\* GENERATED-BEGIN.*?GENERATED-END \*/', src, re.S).group(0)
        guarded = {}
        for line in block.splitlines():
            m = re.match(r'D __declspec\(naked\) void __\w+ (\w+)\(.*push (\d+) __asm call Miles_Realtime ', line)
            if m:
                guarded[m.group(1)] = int(m.group(2))
                self.assertIn(f'jmp dword ptr [p_{m.group(1)}]', line)
        self.assertEqual(sorted(guarded), sorted(milesimports.NAMES))
        table = re.search(r'Realtime_Names\[\] = \{(.*?)\};', block, re.S).group(1)
        names = re.findall(r'"(\w+)"', table)
        self.assertEqual({n: k for k, n in enumerate(names)}, guarded)
        self.assertFalse(set(milesimports.NAMES) & audiolog.logged_names())
        self.assertFalse(set(milesimports.NAMES) & set(milesimports.VIRTUAL))


if __name__ == '__main__':
    unittest.main()
