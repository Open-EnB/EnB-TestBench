"""detclock.c with a second module in the program's folder (EnB-Next's enb_vfs.dll's case), for real: the probe that
run_reference.py build makes (modprobe.exe and modprobe_dll.dll, tools/harness/modprobe*.c) runs under the d3d8shot
proxy on the virtual clock, its DLL at its file's base, relocated by a reservation of that base, and with the
DYNAMIC_BASE bit set (ASLR: the loader also rewrites the in-memory header's ImageBase). Each run's detclock.json
names the DLL's calls (per_module, ra_where) and its detclock_frames.txt (the main thread's hooked calls per frame,
hashed) is the same in all three. Skipped without Windows or without the build (python tools/harness/run_reference.py
build)."""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import detcensus  # noqa: E402

BUILD = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'build', 'd3d8shot')
FILES = (os.path.join(BUILD, 'd3d8.dll'), os.path.join(BUILD, 'probe', 'modprobe.exe'),
         os.path.join(BUILD, 'probe', 'modprobe_dll.dll'))
FRAMES = 90


def set_dynamic_base(path):
    """The DLL's OptionalHeader.DllCharacteristics with IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE (VC6's linker has no
    /DYNAMICBASE; the DLL has its relocations)."""
    with open(path, 'r+b') as f:
        b = bytearray(f.read())
        pe = struct.unpack_from('<I', b, 0x3C)[0]
        off = pe + 24 + 70
        struct.pack_into('<H', b, off, struct.unpack_from('<H', b, off)[0] | 0x40)
        f.seek(0)
        f.write(b)


@unittest.skipUnless(os.name == 'nt' and all(os.path.isfile(f) for f in FILES),
                     'needs Windows and run_reference.py build (the proxy and the probe)')
class SecondModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = {}
        for mode in ('plain', 'block', 'aslr'):
            d = tempfile.mkdtemp(prefix=f'modprobe-{mode}-')
            for f in FILES:
                shutil.copy(f, d)
            if mode == 'aslr':
                set_dynamic_base(os.path.join(d, 'modprobe_dll.dll'))
            env = dict(os.environ, D3D8SHOT_CLOCK='virtual', D3D8SHOT_DIR=d)
            p = subprocess.run([os.path.join(d, 'modprobe.exe'), 'block' if mode == 'block' else 'plain', str(FRAMES)],
                               cwd=d, env=env, capture_output=True, text=True, timeout=120)
            cls.runs[mode] = (d, p.returncode, p.stdout)

    @classmethod
    def tearDownClass(cls):
        for d, _, _ in cls.runs.values():
            shutil.rmtree(d, True)

    def census(self, mode):
        d, rc, out = self.runs[mode]
        self.assertEqual(rc, 0, f'{mode}: modprobe exit {rc}: {out}')
        return detcensus.load(d)

    def test_per_module_and_ra_where(self):
        offsets = {}
        for mode in self.runs:
            c = self.census(mode)
            pm = detcensus.per_module(c)
            self.assertEqual(pm['modprobe_dll.dll'][:2], (FRAMES + FRAMES // 3, {'GetTickCount': FRAMES, 'Sleep': FRAMES // 3}),
                             mode)
            self.assertEqual(pm['modprobe.exe'][0], 0, mode)
            ents = detcensus.where_entries(c, 'modprobe_dll.dll')
            self.assertEqual(sorted(e['fn'] for _, e in ents), ['GetTickCount', 'Sleep'], mode)
            offsets[mode] = sorted(e['ra_where'] for _, e in ents)
            base = int(next(m['base'] for m in c['modules'] if m['name'] == 'modprobe_dll.dll'), 16)
            reloc = pm['modprobe_dll.dll'][2]
            self.assertEqual(reloc, base != 0x30000000, f'{mode}: base {base:#x}, relocated {reloc}')
        # module+offset, the offset from the load base: the same at every base
        self.assertEqual(offsets['plain'], offsets['block'])
        self.assertEqual(offsets['plain'], offsets['aslr'])
        # the file's ImageBase is read late, with no lock held (Read_Disk_Bases at the first Present), and logged
        for mode in self.runs:
            with open(os.path.join(self.runs[mode][0], 'detclock.log'), encoding='latin1') as f:
                log = f.read()
            self.assertIn("module modprobe_dll.dll: its file's ImageBase 30000000, loaded at ", log, mode)
            self.assertEqual(': relocated' in log.split("module modprobe_dll.dll: its file's ImageBase")[1].split('\n')[0],
                             mode != 'plain', mode)
        self.assertFalse(detcensus.per_module(self.census('plain'))['modprobe_dll.dll'][2])
        self.assertTrue(detcensus.per_module(self.census('block'))['modprobe_dll.dll'][2])

    def test_frame_hash_independent_of_the_base(self):
        frames = {}
        for mode in self.runs:
            self.census(mode)
            with open(os.path.join(self.runs[mode][0], 'detclock_frames.txt')) as f:
                frames[mode] = [l.split()[:5] for l in f if not l.startswith('#')]
            self.assertEqual(len(frames[mode]), FRAMES, mode)
        self.assertEqual(frames['plain'], frames['block'])
        self.assertEqual(frames['plain'], frames['aslr'])
        self.assertTrue(all(int(l[2]) >= 1 for l in frames['plain']))        # the DLL's calls are the main thread's

    def test_gate(self):
        d = self.runs['plain'][0]
        self.assertEqual(detcensus.main(['modules', d, '--module', 'modprobe_dll.dll', '--expect-zero']), 1)
        self.assertEqual(detcensus.main(['modules', d, '--module', 'modprobe.exe']), 0)


if __name__ == '__main__':
    unittest.main()
