"""The log-only d3d8 proxy (d3d8shot.c with /DD3D8LOG_ONLY, README.md "The log-only d3d8 proxy") and its --draw-proxy
option. The source checks and the option's rules run everywhere. The DLL checks need run_reference.py build-log, and the
probe (modprobe.exe draw, a D3D8 program that draws through the DLL; no game client) run_reference.py build too."""
import contextlib
import glob
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clientrun        # noqa: E402
import detrun           # noqa: E402
import e2e              # noqa: E402
import run_reference    # noqa: E402
import semdraw          # noqa: E402
from test_semdraw import device_log     # noqa: E402

PROBE = (run_reference.LOG_DLL, os.path.join(run_reference.PROBE_DIR, 'modprobe.exe'),
         os.path.join(run_reference.PROBE_DIR, 'modprobe_dll.dll'))


def log_only_source():
    """d3d8shot.c as the log-only build compiles it: the D3D8LOG_ONLY conditionals resolved (other conditionals
    kept), comments removed."""
    with open(os.path.join(HERE, 'd3d8shot.c'), encoding='latin1') as f:
        src = re.sub(r'/\*.*?\*/', '', f.read(), flags=re.S)
    out, stack = [], []         # stack: None for another conditional, else whether its lines are kept
    for line in src.splitlines():
        word = line.split()[:2]
        if word[:1] in (['#if'], ['#ifdef'], ['#ifndef']):
            mine = word[1:] == ['D3D8LOG_ONLY']
            stack.append((word[0] == '#ifdef') if mine else None)
            if mine:
                continue
        elif word[:1] == ['#else'] and stack[-1] is not None:
            stack[-1] = not stack[-1]
            continue
        elif word[:1] == ['#endif'] and stack.pop() is not None:
            continue
        if False not in stack:
            out.append(line)
    return '\n'.join(out)


def pe_tables(path):
    """(imported DLL names, lower case; exported names) of a PE32 file."""
    with open(path, 'rb') as f:
        b = f.read()
    pe = struct.unpack_from('<I', b, 0x3C)[0]
    nsec, optsize = struct.unpack_from('<H', b, pe + 6)[0], struct.unpack_from('<H', b, pe + 20)[0]
    opt = pe + 24
    secs = [struct.unpack_from('<IIII', b, opt + optsize + 40 * i + 8) for i in range(nsec)]

    def off(rva):
        for vsize, va, size, raw in secs:
            if va <= rva < va + max(vsize, size):
                return raw + rva - va
        raise ValueError(f'rva {rva:#x} in no section')

    def name(rva):
        at = off(rva)
        return b[at:b.index(b'\0', at)].decode('ascii')
    exports, imports = [], []
    rva = struct.unpack_from('<I', b, opt + 96)[0]
    if rva:
        d = off(rva)
        count, names = struct.unpack_from('<I', b, d + 24)[0], struct.unpack_from('<I', b, d + 32)[0]
        exports = [name(struct.unpack_from('<I', b, off(names) + 4 * i)[0]) for i in range(count)]
    rva = struct.unpack_from('<I', b, opt + 104)[0]
    d = off(rva)
    while struct.unpack_from('<I', b, d + 12)[0]:
        imports.append(name(struct.unpack_from('<I', b, d + 12)[0]).lower())
        d += 20
    return imports, exports


class Source(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = log_only_source()

    def test_two_exports(self):
        lines = run_reference.LOG_DEF.split('\r\n')
        self.assertEqual(['    Direct3DCreate8=_Direct3DCreate8@4', '    D3D8Log_Frame'], lines[2:-1])

    def test_nothing_but_the_draw_log(self):
        for name in ('Hook_Imports', 'Hook_Input', 'Hook_Desktop', 'Hook_Com', 'Hook_Safety', 'Hook_GetProcAddress',
                     'Detclock_', 'Fpuwatch', 'Detnet_Init', 'Msgport', 'Panel_Init', 'Title_', 'D3D8Shot_',
                     'D3d8shot_', 'Rebase_Exe', 'State_', 'Sh_Present();', 'Sh_Attach();', 'Schedule_', 'Hold_Wait();',
                     'Save_Back_Buffer(', 'Skin_Caller', '\\"skin\\"', 'd3d8shot.log', '#include "d3d8shot_ui.c"',
                     '#include "detnet.c"', 'Hook_Reset', 'Hook_Set_Texture', 'Hook_Create_VB'):
            # a prototype of a function the build leaves out may stay; a definition or a use may not
            body = '\n'.join(x for x in self.src.splitlines()
                             if not re.match(r'static [^=(]*\b\w+\([^;{]*\);\s*$', x))
            self.assertNotIn(name, body, name)
        self.assertEqual(['D3D8LOG_DIR'], re.findall(r'GetEnvironmentVariable\w\(\s*"(\w+)"', self.src))

    def test_dllmain_only_stays_loaded(self):
        body = self.src[self.src.index('BOOL WINAPI DllMain('):]
        body = body[:body.index('\n}')]
        self.assertEqual(['DllMain', 'if', 'if', 'GetModuleFileNameA', 'sizeof', 'LoadLibraryA'],
                         re.findall(r'\b(\w+)\s*\(', body))


class Refusals(unittest.TestCase):
    def args(self, **kw):
        base = dict(draw_proxy=True, command='run', retail=False, exe='client.exe', binding='native')
        return types.SimpleNamespace(**dict(base, **kw))

    def test_e2e(self):
        self.assertIsNone(e2e.draw_proxy_refusal(self.args(draw_proxy=False, binding='shim', retail=True)))
        for kw, word in ((dict(binding='shim'), 'native'), (dict(retail=True), 'retail'),
                         (dict(exe='x/Client-Exact.exe'), 'client-exact'), (dict(command='record'), 'run only')):
            self.assertIn(word, e2e.draw_proxy_refusal(self.args(**kw)), kw)

    def test_clientrun_retail(self):
        inst = types.SimpleNamespace(window_tag=None, retail=True, src_exe='client.exe', dir='x')
        env = {}
        with self.assertRaises(SystemExit):
            clientrun.Inst.use_draw_proxy(inst, env, 'out')
        self.assertEqual({}, env)

    def test_detrun(self):
        def refused(*argv):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                detrun.parse_args(list(argv) + ['--testserver', 'replay', 'x'])
            self.assertIn('--draw-proxy', err.getvalue())
        refused('--draw-proxy', '--ours', '1')                                          # shim
        refused('--draw-proxy', '--binding', 'native', '--retail', '1', '--ours', '1')   # a retail run
        refused('--binding', 'native', '--ours', '1', '--e2e-arg=--draw-proxy')

    def test_detrun_command(self):
        cmd = detrun.build_e2e_cmd(['s'], 'ours', 'out', 'i', binding='native', draw_proxy=True)
        self.assertIn('--draw-proxy', cmd)
        for kind, binding, on in (('retail', 'native', True), ('ours', 'shim', True), ('ours', 'native', False)):
            self.assertNotIn('--draw-proxy', detrun.build_e2e_cmd(['s'], kind, 'out', 'i', binding=binding,
                                                                  draw_proxy=on))


class ErrorRule(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='d3d8log-')
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, rel, text):
        p = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return p

    def run_cmd(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = semdraw.main(list(argv))
        return code, out.getvalue()

    def test_dev_logs_derive_and_an_error_is_not_comparable(self):
        self.write('in/dev_a_00007.json', json.dumps(device_log()))
        inp, out = os.path.join(self.dir, 'in'), os.path.join(self.dir, 'out')
        code, text = self.run_cmd('derive', inp, '--out', out)
        self.assertEqual(0, code, text)
        self.assertTrue(os.path.isfile(os.path.join(out, 'sem_a_00007.json')))
        self.write('in/dev_b_00009.error', 'no Present closed this log\n')
        out2 = os.path.join(self.dir, 'out2')
        code, text = self.run_cmd('derive', inp, '--out', out2)
        self.assertEqual(2, code, text)
        self.assertTrue(os.path.isfile(os.path.join(out2, 'sem_b_00009.error')))
        for a, b in ((out2, out), (out, out2), (inp, inp)):
            code, text = self.run_cmd('compare', '--exact', a, b)
            self.assertEqual(2, code, text)
            self.assertIn('NOT COMPARABLE', text)
            self.assertIn('no Present closed this log', text)

    def test_an_error_beside_a_log(self):
        p = self.write('dev_a_00007.json', json.dumps(device_log()))
        self.write('dev_a_00007.error', 'why\n')
        out = os.path.join(tempfile.mkdtemp(prefix='d3d8log-out-'), 'o')
        self.addCleanup(shutil.rmtree, os.path.dirname(out), True)
        code, text = self.run_cmd('derive', p, '--out', out)
        self.assertEqual(2, code, text)
        self.assertEqual(['sem_a_00007.error'], os.listdir(out))


@unittest.skipUnless(os.name == 'nt' and os.path.isfile(run_reference.LOG_DLL),
                     'needs Windows and run_reference.py build-log')
class Built(unittest.TestCase):
    def test_exports_and_imports(self):
        imports, exports = pe_tables(run_reference.LOG_DLL)
        self.assertEqual(['D3D8Log_Frame', 'Direct3DCreate8'], sorted(exports))
        self.assertEqual(['kernel32.dll'], imports)


@unittest.skipUnless(os.name == 'nt' and all(os.path.isfile(f) for f in PROBE),
                     'needs Windows, run_reference.py build-log and build (the probe)')
class Probe(unittest.TestCase):
    """modprobe.exe draw (modprobe.c Draw_Frames): a D3D8 program of ours drawing through the DLL."""

    def probe(self, with_dir):
        d = tempfile.mkdtemp(prefix='d3d8log-probe-')
        self.addCleanup(shutil.rmtree, d, True)
        for f in PROBE:
            shutil.copy(f, d)
        out = os.path.join(d, 'out')
        os.mkdir(out)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('D3D8LOG_', 'D3D8SHOT_'))}
        if with_dir:
            env['D3D8LOG_DIR'] = out
        p = subprocess.run([os.path.join(d, 'modprobe.exe'), 'draw'], cwd=d, env=env, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        return d, out

    def test_without_the_dir_nothing_is_written(self):
        d, out = self.probe(False)
        self.assertEqual([], os.listdir(out))
        self.assertEqual(sorted([os.path.basename(f) for f in PROBE] + ['out']), sorted(os.listdir(d)))

    def test_frames(self):
        d, out = self.probe(True)
        self.assertEqual(['d3d8log.log', 'dev_a_00005.json', 'dev_b_00005.error', 'dev_dies_00006.error',
                          'dev_late_00004.error', 'dev_one_00002.json', 'dev_wrong_00099.error'], sorted(os.listdir(out)))
        why = {}
        for p in glob.glob(os.path.join(out, '*.error')):
            with open(p, encoding='latin1') as f:
                why[os.path.basename(p)] = f.read()
        self.assertIn('the frame being drawn is 3', why['dev_wrong_00099.error'])
        self.assertIn('1 draws of this frame', why['dev_late_00004.error'])
        self.assertIn('under the name a', why['dev_b_00005.error'])
        self.assertIn('no Present closed', why['dev_dies_00006.error'])
        for name, frame in (('one', 2), ('a', 5)):
            path = os.path.join(out, f'dev_{name}_{frame:05d}.json')
            with open(path, encoding='utf-8') as f:
                log = json.load(f)
            self.assertEqual(('d3d8shot-drawlog 2', name, frame), (log['format'], log['shot'], log['frame']))
            self.assertEqual({'draws': 2, 'DIP': 0, 'DP': 0, 'DPUP': 1, 'DIPUP': 1},
                             {k: log['counts'][k] for k in ('draws', 'DIP', 'DP', 'DPUP', 'DIPUP')})
            self.assertEqual([1, 2], [len(log['views']), len(log['sets'])])
            self.assertEqual(1, log['texture_life']['created'])
            self.assertNotIn('skin', log['draws'][0])
            self.assertEqual(semdraw.rgba8_hash(21, [struct.pack('<II', 0xFFFF0000, 0xFF00FF00),
                                                     struct.pack('<II', 0x800000FF, 0xFFFFFFFF)]),
                             log['textures'][0]['rgba8'])
            semdraw.validate(semdraw.derive(path))


if __name__ == '__main__':
    unittest.main()
