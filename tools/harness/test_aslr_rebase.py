"""ASLR rebasing for client.exe virtual-address switches (#113):
- Source invariants in detclock.c, d3d8shot.c, d3d8shot_state.c and README.md.
- On Windows with MSVC x86 (vcvars32.bat), builds d3d8.dll into a temporary folder (never touching
  build/d3d8shot/d3d8.dll) and drives a small /DYNAMICBASE probe exe against a /DYNAMICBASE:NO copy of the same
  image, verifying that ExeDelta rebases client.exe switches in memory and keeps detclock_frames.txt hashes
  identical across ASLR bases."""
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_reference  # noqa: E402


def read(name):
    with open(os.path.join(HERE, name), encoding='latin1') as f:
        return f.read().replace('\r\n', '\n')


def body(src, signature):
    i = src.index(signature)
    j = src.index('\n}', i)
    return src[i:j]


class AslrRebaseSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dc = read('detclock.c')
        cls.sh = read('d3d8shot.c')
        cls.st = read('d3d8shot_state.c')
        cls.readme = read('README.md')

    def test_detclock_computes_and_logs_exe_delta_before_switches(self):
        init = body(self.dc, 'void Detclock_Init(HMODULE self)\n{')
        self.assertIn('ExeBase = (DWORD)GetModuleHandleA(NULL);', init)
        self.assertIn('ExeDiskBase = Disk_Image_Base(exe);', init)
        self.assertIn('ExeDelta = (LONG)(ExeBase - ExeDiskBase);', init)
        self.assertIn('detclock: exe base %08lX (disk ImageBase %08lX, delta %+ld)', init)
        delta_pos = init.index('ExeDelta = (LONG)(ExeBase - ExeDiskBase);')
        for env_name in (
            'D3D8SHOT_CLOCK_REBASE',
            'D3D8SHOT_CLOCK_NOADVANCE',
            'D3D8SHOT_CLOCK_LOADPRESENT',
            'D3D8SHOT_BARRIER_EXIT',
            'D3D8SHOT_BARRIER_RELEASE',
            'D3D8SHOT_BARRIER_LOADER',
        ):
            self.assertLess(delta_pos, init.index(env_name), env_name)

    def test_detclock_rebase_helper_preserves_zero(self):
        fn = body(self.dc, 'static DWORD Rebase_Exe(DWORD addr)\n{')
        self.assertIn('return addr ? addr + (DWORD)ExeDelta : 0;', fn)

    def test_detclock_rebases_every_exe_switch(self):
        init = body(self.dc, 'void Detclock_Init(HMODULE self)\n{')
        # D3D8SHOT_CLOCK_REBASE: flag and origin
        sec = init[init.index('D3D8SHOT_CLOCK_REBASE'):init.index('D3D8SHOT_CLOCK_NOADVANCE')]
        self.assertIn('DWORD flag = Rebase_Exe((DWORD)strtoul(q, &q, 16))', sec)
        self.assertIn('origin = Rebase_Exe((DWORD)strtoul(q + 1, NULL, 16))', sec)
        # D3D8SHOT_CLOCK_NOADVANCE
        sec = init[init.index('D3D8SHOT_CLOCK_NOADVANCE'):init.index('D3D8SHOT_CLOCK_LOADPRESENT')]
        self.assertIn('DWORD a = Rebase_Exe((DWORD)strtoul(q, &q, 16));', sec)
        # D3D8SHOT_CLOCK_LOADPRESENT
        sec = init[init.index('D3D8SHOT_CLOCK_LOADPRESENT'):init.index('D3D8SHOT_CLOCK_TRACE')]
        self.assertIn('LoadPacketsRa = Rebase_Exe((DWORD)strtoul(q, &q, 16));', sec)
        self.assertIn('LoadFrameRa = Rebase_Exe((DWORD)strtoul(q + 1, NULL, 16));', sec)
        # D3D8SHOT_BARRIER_EXIT: skips 0, rebases nonzero
        sec = init[init.index('D3D8SHOT_BARRIER_EXIT'):init.index('D3D8SHOT_BARRIER_RELEASE')]
        self.assertIn('if (a) ExitStarts[ExitStartCount++] = Rebase_Exe(a);', sec)
        # D3D8SHOT_BARRIER_RELEASE: rebases start before Thunk_Target, and each site
        sec = init[init.index('D3D8SHOT_BARRIER_RELEASE'):init.index('D3D8SHOT_BARRIER_LOADER')]
        self.assertIn('RelStart = Thunk_Target(Rebase_Exe((DWORD)strtoul(q, &q, 16)));', sec)
        self.assertIn('DWORD a = Rebase_Exe((DWORD)strtoul(q, &q, 16));', sec)
        # D3D8SHOT_BARRIER_LOADER
        sec = init[init.index('D3D8SHOT_BARRIER_LOADER'):init.index('NtQueryInformationThread_ =')]
        self.assertIn('LoaderSite = Rebase_Exe((DWORD)strtoul(v, NULL, 16));', sec)
        self.assertIn('LoaderQueue = Rebase_Exe((DWORD)strtoul(strchr(v, \',\') + 1, NULL, 16));', sec)

    def test_detclock_frame_hash_uses_file_va_for_exe(self):
        fn = body(self.dc, 'static void Count_Locked(')
        self.assertIn('Modules[ramod].exe ? (ra - (DWORD)ExeDelta)', fn)
        self.assertIn('((ra - Modules[ramod].base) ^ Modules[ramod].tag)', fn)

    def test_d3d8shot_computes_exe_delta_and_rebases_switches(self):
        delta_fn = body(self.sh, 'static void Init_Exe_Delta(void)\n{')
        self.assertIn('ExeBase = (DWORD)GetModuleHandleA(NULL);', delta_fn)
        self.assertIn('ExeDiskBase = Disk_Image_Base(exe);', delta_fn)
        self.assertIn('ExeDelta = (LONG)(ExeBase - ExeDiskBase);', delta_fn)
        self.assertIn('d3d8shot: exe base %08lX (disk ImageBase %08lX, delta %+ld)', delta_fn)
        rebase_fn = body(self.sh, 'static DWORD Rebase_Exe(DWORD addr)\n{')
        self.assertIn('return addr ? addr + (DWORD)ExeDelta : 0;', rebase_fn)

        init = body(self.sh, 'static void Init(void)\n{')
        delta_pos = init.index('Init_Exe_Delta();')
        self.assertLess(delta_pos, init.index('D3D8SHOT_DRAWTAG_SKIN'))
        self.assertLess(delta_pos, init.index('D3D8SHOT_DRAWTRACE_PEEK'))
        self.assertLess(delta_pos, init.index('D3D8SHOT_LODTRACE'))
        skin_sec = init[init.index('D3D8SHOT_DRAWTAG_SKIN'):init.index('D3D8SHOT_LOSE_AT')]
        self.assertIn('SkinLo = Rebase_Exe(lo);', skin_sec)
        self.assertIn('SkinHi = Rebase_Exe(hi);', skin_sec)
        peek_sec = init[init.index('D3D8SHOT_DRAWTRACE_PEEK'):init.index('D3D8SHOT_LODTRACE')]
        self.assertIn('addr = Rebase_Exe(addr);', peek_sec)

        lod = body(self.sh, 'static void Lod_Init(const char *range, const char *dir)\n{')
        for var in ('LodEntry', 'LodExit', 'LodObjects', 'LodCount', 'LodCost'):
            self.assertIn(f'{var} = Rebase_Exe({var});', lod)
            self.assertLess(lod.index(f'{var} = Rebase_Exe({var});'), lod.index('Lod_Patchable('))

    def test_statehook_rebases_statics_and_vtables(self):
        load = body(self.st, 'static void Sh_Load(void)\n{')
        s_sec = load[load.index('sscanf(line, "S %399s %lx"'):load.index('sscanf(line, "V %lx %399s"')]
        self.assertIn('a = Rebase_Exe(a);', s_sec)
        v_sec = load[load.index('sscanf(line, "V %lx %399s"'):load.index('fclose(f);')]
        self.assertIn('ShVt[ShVtCount] = Rebase_Exe(a);', v_sec)

    def test_readme_documents_aslr_rebasing(self):
        self.assertIn('ASLR rebasing for `client.exe` switches', self.readme)
        self.assertIn('D3D8SHOT_STATEHOOK', self.readme)


def _find_vcvars32():
    if os.name != 'nt':
        return None
    candidates = [
        r'C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Auxiliary\Build\vcvars32.bat',
        r'C:\Program Files\Microsoft Visual Studio\18\Professional\VC\Auxiliary\Build\vcvars32.bat',
        r'C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars32.bat',
        r'C:\Program Files\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars32.bat',
        r'C:\Program Files\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars32.bat',
        r'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars32.bat',
        r'C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars32.bat',
    ]
    vswhere = os.path.join(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'),
                           'Microsoft Visual Studio', 'Installer', 'vswhere.exe')
    if os.path.isfile(vswhere):
        try:
            r = subprocess.run([vswhere, '-latest', '-products', '*',
                                '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                                '-property', 'installationPath'],
                               capture_output=True, text=True, timeout=15)
            root = (r.stdout or '').strip()
            if root:
                candidates.insert(0, os.path.join(root, 'VC', 'Auxiliary', 'Build', 'vcvars32.bat'))
        except OSError:
            pass
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


PROBE_C = r"""
#include <windows.h>
#include <stdio.h>
#include <string.h>

typedef void *(WINAPI *CreateType)(UINT);
typedef ULONG (WINAPI *ReleaseType)(void *);
typedef HRESULT (WINAPI *ModeType)(void *, UINT, void *);
typedef HRESULT (WINAPI *CreateDeviceType)(void *, UINT, DWORD, HWND, DWORD, void *, void **);
typedef HRESULT (WINAPI *PresentType)(void *, const RECT *, const RECT *, HWND, const void *);
#define SLOT(obj, i) ((*(void ***)(obj))[i])

static volatile unsigned char TestFlag = 0;
static volatile DWORD TestOrigin = 0x12345678UL;

static DWORD Disk_Base(const WCHAR *path)
{
	unsigned char h[4096];
	DWORD n = 0, pe;
	HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
		OPEN_EXISTING, 0, NULL);
	if (f == INVALID_HANDLE_VALUE) return 0;
	if (!ReadFile(f, h, sizeof(h), &n, NULL)) n = 0;
	CloseHandle(f);
	if (n < 64) return 0;
	pe = *(DWORD *)(h + 0x3C);
	if (pe > n - 56 || *(DWORD *)(h + pe) != IMAGE_NT_SIGNATURE) return 0;
	return *(DWORD *)(h + pe + 24 + 28);
}

static DWORD __declspec(noinline) Dummy_Site(void)
{
	return GetTickCount();
}

int main(int argc, char **argv)
{
	WCHAR path[MAX_PATH];
	DWORD base = (DWORD)GetModuleHandleA(NULL), disk = 0;
	LONG delta = 0;
	DWORD flag_va, origin_va, site_va;
	HMODULE d3d;
	CreateType create;
	void *d3d8, *dev = NULL;
	DWORD mode[4], pp[13];
	HWND w;
	int i, presents = 0;

	GetModuleFileNameW(NULL, path, MAX_PATH);
	disk = Disk_Base(path);
	delta = (LONG)(base - disk);
	flag_va = (DWORD)&TestFlag - (DWORD)delta;
	origin_va = (DWORD)&TestOrigin - (DWORD)delta;
	site_va = (DWORD)Dummy_Site - (DWORD)delta;

	if (argc > 1 && !strcmp(argv[1], "--addrs")) {
		printf("base=%08lX disk=%08lX flag_va=%08lX origin_va=%08lX site_va=%08lX\n",
			base, disk, flag_va, origin_va, site_va);
		return 0;
	}

	d3d = LoadLibraryA("d3d8.dll");
	if (!d3d) return 2;
	create = (CreateType)GetProcAddress(d3d, "Direct3DCreate8");
	if (!create) return 3;
	d3d8 = create(220);
	if (d3d8 && ((ModeType)SLOT(d3d8, 8))(d3d8, 0, mode) == 0) {
		w = CreateWindowA("STATIC", "aslrprobe", WS_POPUP, -2000, -2000, 64, 64, NULL, NULL, NULL, NULL);
		memset(pp, 0, sizeof(pp));
		pp[0] = 64; pp[1] = 64; pp[2] = mode[3]; pp[3] = 1;
		pp[5] = 1;
		pp[6] = (DWORD)w; pp[7] = TRUE;
		if (((CreateDeviceType)SLOT(d3d8, 15))(d3d8, 0, 1, w, 0x20, pp, &dev) == 0 && dev) {
			for (i = 0; i < 5; i++) {
				Dummy_Site();
				((PresentType)SLOT(dev, 15))(dev, NULL, NULL, NULL, NULL);
				presents++;
			}
			((ReleaseType)SLOT(dev, 2))(dev);
		}
		((ReleaseType)SLOT(d3d8, 2))(d3d8);
		if (w) DestroyWindow(w);
	}
	printf("base=%08lX disk=%08lX delta=%+ld origin=%08lX presents=%d\n",
		base, disk, delta, TestOrigin, presents);
	return 0;
}
"""


def _clear_dynamic_base(src_exe, dst_exe):
    shutil.copy(src_exe, dst_exe)
    with open(dst_exe, 'r+b') as f:
        b = bytearray(f.read())
        pe = struct.unpack_from('<I', b, 0x3C)[0]
        off = pe + 24 + 70
        struct.pack_into('<H', b, off, struct.unpack_from('<H', b, off)[0] & ~0x40)
        f.seek(0)
        f.write(b)


VCVARS32 = _find_vcvars32()
IN_CI = bool(os.environ.get('GITHUB_ACTIONS') or os.environ.get('CI'))


@unittest.skipIf(IN_CI, 'hosted CI runs no native builds or probes (unit-tests.yml)')
@unittest.skipUnless(VCVARS32, 'needs Windows with MSVC x86 (vcvars32.bat)')
class AslrRebaseProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='aslr-rebase-')
        cls.dll = os.path.join(cls.tmp, 'd3d8.dll')
        cls.probe_aslr = os.path.join(cls.tmp, 'aslr_probe.exe')
        cls.probe_fixed = os.path.join(cls.tmp, 'fixed_probe.exe')

        def_path = os.path.join(cls.tmp, 'd3d8shot.def')
        with open(def_path, 'w', newline='') as f:
            f.write(run_reference.DEF)
        probe_c = os.path.join(cls.tmp, 'aslr_probe.c')
        with open(probe_c, 'w', encoding='ascii') as f:
            f.write(PROBE_C)

        bat = os.path.join(cls.tmp, 'build.bat')
        with open(bat, 'w', encoding='ascii') as f:
            f.write(
                f'@echo off\r\n'
                f'call "{VCVARS32}" >nul\r\n'
                f'cl /nologo /c /MT /O2 /W3 /D_CRT_SECURE_NO_WARNINGS /D_CRT_NONSTDC_NO_WARNINGS '
                f'/I"{HERE}" /Fo"{cls.tmp}\\\\" '
                f'"{os.path.join(HERE, "d3d8shot.c")}" '
                f'"{os.path.join(HERE, "detclock.c")}" '
                f'"{os.path.join(HERE, "fpuwatch.c")}"\r\n'
                f'if errorlevel 1 exit /b %errorlevel%\r\n'
                f'link /nologo /dll /machine:ix86 /def:"{def_path}" /out:"{cls.dll}" '
                f'"{os.path.join(cls.tmp, "d3d8shot.obj")}" '
                f'"{os.path.join(cls.tmp, "detclock.obj")}" '
                f'"{os.path.join(cls.tmp, "fpuwatch.obj")}" kernel32.lib user32.lib\r\n'
                f'if errorlevel 1 exit /b %errorlevel%\r\n'
                f'cl /nologo /MT /O2 /W3 /D_CRT_SECURE_NO_WARNINGS /Fo"{cls.tmp}\\\\" "{probe_c}" '
                f'kernel32.lib user32.lib /link /BASE:0x00400000 /DYNAMICBASE /out:"{cls.probe_aslr}"\r\n'
                f'if errorlevel 1 exit /b %errorlevel%\r\n'
            )
        r = subprocess.run(['cmd', '/c', bat], capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise RuntimeError(f'MSVC build failed (rc {r.returncode}):\n{r.stdout}\n{r.stderr}')
        _clear_dynamic_base(cls.probe_aslr, cls.probe_fixed)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def _run_probe(self, exe, label, addrs):
        run_dir = os.path.join(self.tmp, f'run_{label}')
        os.makedirs(run_dir, exist_ok=True)
        shutil.copy(self.dll, os.path.join(run_dir, 'd3d8.dll'))
        exe_copy = os.path.join(run_dir, os.path.basename(exe))
        shutil.copy(exe, exe_copy)
        site_va = int(addrs['site_va'], 16)
        env = dict(
            os.environ,
            D3D8SHOT_DIR=run_dir,
            D3D8SHOT_CLOCK='virtual-fast',
            D3D8SHOT_CLOCK_REBASE=f"{addrs['flag_va']},{addrs['origin_va']}",
            D3D8SHOT_BARRIER_LOADER=f"{addrs['site_va']},{addrs['origin_va']}",
            D3D8SHOT_BARRIER_EXIT=f"0,{addrs['site_va']}",
            D3D8SHOT_CLOCK_NOADVANCE=addrs['site_va'],
            D3D8SHOT_CLOCK_LOADPRESENT=f"{addrs['site_va']},{addrs['site_va']}",
            D3D8SHOT_DRAWTAG_SKIN=f"{site_va:X},{site_va + 0x40:X}",
        )
        p = subprocess.run([exe_copy], cwd=run_dir, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, f'{label} rc={p.returncode}: {p.stdout} {p.stderr}')
        kv = dict(tok.split('=', 1) for tok in p.stdout.strip().split())
        return run_dir, kv

    def test_aslr_relocated_and_fixed_runs_agree(self):
        p = subprocess.run([self.probe_aslr, '--addrs'], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        addrs = dict(tok.split('=', 1) for tok in p.stdout.strip().split())
        self.assertEqual(addrs['disk'], '00400000')

        aslr_dir, aslr = self._run_probe(self.probe_aslr, 'aslr', addrs)
        fixed_dir, fixed = self._run_probe(self.probe_fixed, 'fixed', addrs)

        # Both runs rewrote TestOrigin from 0x12345678 to START_MS (0x60000000) via D3D8SHOT_CLOCK_REBASE
        self.assertEqual(aslr['origin'], '60000000', aslr)
        self.assertEqual(fixed['origin'], '60000000', fixed)

        # Fixed copy ran at its disk ImageBase (delta == 0); ASLR copy was relocated by Windows
        self.assertEqual(int(fixed['delta']), 0, fixed)
        self.assertNotEqual(int(aslr['delta']), 0, f'expected ASLR relocation: {aslr}')

        with open(os.path.join(aslr_dir, 'detclock.log'), encoding='latin1') as f:
            aslr_dc = f.read()
        with open(os.path.join(fixed_dir, 'detclock.log'), encoding='latin1') as f:
            fixed_dc = f.read()
        with open(os.path.join(aslr_dir, 'd3d8shot.log'), encoding='latin1') as f:
            aslr_sh = f.read()

        # Relocation logged in detclock.log and d3d8shot.log for ASLR, and NOT for fixed
        expected_delta = f"exe base {aslr['base']} (disk ImageBase 00400000, delta {aslr['delta']})"
        self.assertIn('detclock: ' + expected_delta, aslr_dc)
        self.assertIn('d3d8shot: ' + expected_delta, aslr_sh)
        self.assertNotIn('disk ImageBase', fixed_dc)

        # Rebased loader barrier and origin addresses appear in detclock.log
        delta = int(aslr['delta'])
        rebased_origin = (int(addrs['origin_va'], 16) + delta) & 0xFFFFFFFF
        rebased_site = (int(addrs['site_va'], 16) + delta) & 0xFFFFFFFF
        self.assertIn(f"origin {rebased_origin:08X} was 12345678 (the real tick), now 60000000", aslr_dc)
        self.assertIn(f"loader barrier {rebased_site:08X},{rebased_origin:08X}", aslr_dc)
        self.assertIn(f"loader barrier {int(addrs['site_va'], 16):08X},{int(addrs['origin_va'], 16):08X}", fixed_dc)

        # If D3D8 Present succeeded on this machine, frame hashes must be identical across ASLR bases
        if int(aslr['presents']) > 0 and int(fixed['presents']) > 0:
            with open(os.path.join(aslr_dir, 'detclock_frames.txt')) as f:
                aslr_frames = [l.split()[:5] for l in f if not l.startswith('#')]
            with open(os.path.join(fixed_dir, 'detclock_frames.txt')) as f:
                fixed_frames = [l.split()[:5] for l in f if not l.startswith('#')]
            self.assertEqual(aslr_frames, fixed_frames)
            self.assertTrue(all(int(row[2]) >= 1 for row in aslr_frames))


if __name__ == '__main__':
    unittest.main()
