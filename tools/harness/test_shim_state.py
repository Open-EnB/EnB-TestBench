"""d3d8shot.c's D3D8Shot_State export (C-STA-4), checked at the source (the DLL is built by run_reference.py build on a
VC6 VM, not here): the C signature; the frame decided at the frame point so another frame's call returns before any
lock or look at the text; state.jsonl through one handle, opened at the first accepted call, flushed per line, closed
under the lock; the event log never written; the "f" and "ms" merge; ms from detclock's step; the .def export; the
ship's vel, the proxy's for every writer (State_Vel), at the source and, where clang-cl is installed, compiled from
this source with stubs for the rest of the proxy and driven frame by frame."""
import json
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

SIG = 'void __cdecl D3D8Shot_State(const char *json)\n{'


def body(src, signature):
    """The text of the function after SIGNATURE, to its closing brace at column 0."""
    i = src.index(signature)
    j = src.index('\n}', i)
    return src[i:j]


def read(name):
    with open(os.path.join(HERE, name), encoding='latin1') as f:
        return f.read().replace('\r\n', '\n')


class ShimState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = read('d3d8shot.c')
        cls.fn = body(cls.src, SIG)
        cls.state = cls.src[cls.src.index('/* The state log (the D3D8Shot_State export'):cls.src.index(SIG)] + cls.fn

    def test_defined_once_with_the_c_signature(self):
        self.assertEqual(self.src.count(SIG), 1)
        self.assertNotIn('static void __cdecl D3D8Shot_State', self.src)

    def test_other_frames_return_before_the_lock(self):
        lock = self.fn.index('EnterCriticalSection(&StateLock)')
        early = self.fn.index('if (!StateFrame || f != StateFrame) return;')
        self.assertLess(self.fn.index('if (!StateReady) return;'), early)
        self.assertLess(early, lock)
        self.assertNotIn('json', self.fn[:early].split('{', 1)[1])      # the text is not looked at before it
        self.assertNotRegex(self.state, r'\b(malloc|calloc|realloc|HeapAlloc|strdup)\s*\(')

    def test_rechecked_under_the_lock(self):
        lock = self.fn.index('EnterCriticalSection(&StateLock)')
        check = self.fn.index('if (!StateReady || f != Presented + 1 || f != StateFrame) goto out;')
        snap = self.fn.index('ms = StateMs;')
        self.assertLess(lock, check)
        self.assertLess(check, snap)
        self.assertLess(snap, self.fn.index('fprintf(StateFile'))
        self.assertIn('f, ms);', self.fn)
        self.assertEqual(self.fn.count('StateMs'), 1)          # read once, under the lock
        self.assertTrue(self.fn.rstrip().endswith('LeaveCriticalSection(&StateLock);'))

    def test_frame_point_order(self):
        begin = body(self.src, 'static void State_Frame_Begin(void)\n{')
        self.assertLess(begin.index('EnterCriticalSection(&StateLock)'), begin.index('StateFrame = 0;'))
        self.assertLess(begin.index('StateFrame = 0;'), begin.index('LeaveCriticalSection(&StateLock)'))
        fp = body(self.src, 'static void State_Frame_Point(void)\n{')
        lock = fp.index('EnterCriticalSection(&StateLock)')
        self.assertLess(lock, fp.index('StateMs = Detclock_Step_Ms();'))
        self.assertLess(lock, fp.index('StateFrame = State_Wanted(next) ? next : 0;'))
        self.assertLess(fp.index('StateFrame = State_Wanted'), fp.index('LeaveCriticalSection(&StateLock)'))
        present = body(self.src, 'static HRESULT STDMETHODCALLTYPE Hook_Present(')
        self.assertLess(present.index('State_Frame_Begin();'), present.index('Frame_Present(dev);'))
        self.assertLess(present.index('State_Frame_Begin();'), present.index('*FrameMap = Presented;'))
        # StateFrame and StateMs are written nowhere else but Init (before StateReady) and detach (under the lock)
        writes = re.findall(r'^\t+State(?:Frame|Ms) = ', self.src, re.M)
        self.assertEqual(len(writes), 6)        # Begin 1, Frame_Point 2, Init 2, Close 1

    def test_env_bounded(self):
        init = body(self.src, 'static void State_Init(void)\n{')
        self.assertIn('got = GetEnvironmentVariableA("ENB_STATE_LOG", v, sizeof(v));', init)
        self.assertLess(init.index('if (got >= sizeof(v))'), init.index('sscanf('))

    def test_small_bounds(self):
        self.assertIn("for (n = 0; n <= STATE_MAX && (json[n] == ' '", self.fn)
        self.assertIn("if (preview[k] == '\\r' || preview[k] == '\\n') preview[k] = ' ';", self.fn)
        shot = body(self.src, 'static void State_Shot(int frame)\n{')
        self.assertLess(shot.index('EnterCriticalSection(&StateLock)'), shot.index('if (StateReady)'))

    def test_never_the_event_log(self):
        for name in ('Log(', 'LogFile', 'StampFile', 'D3D8Shot_Event('):
            self.assertNotRegex(self.state, r'(?<![A-Za-z_])' + re.escape(name), name)

    def test_one_handle_opened_once_flushed_per_line(self):
        self.assertEqual(self.state.count('state.jsonl", Dir)'), 1)
        self.assertIn('if (!StateFile && !StateOpenFailed) {', self.fn)
        self.assertIn('fopen(path, "wb")', self.fn)
        self.assertIn('fflush(StateFile);', self.fn)
        self.assertNotIn('fclose(StateFile)', self.fn)

    def test_closed_under_the_lock_at_detach(self):
        close = body(self.src, 'static void State_Close(void)\n{')
        self.assertLess(close.index('EnterCriticalSection(&StateLock)'), close.index('StateReady = 0;'))
        self.assertLess(close.index('StateReady = 0;'), close.index('fclose(StateFile)'))
        self.assertLess(close.index('fclose(StateFile)'), close.index('LeaveCriticalSection(&StateLock)'))
        self.assertIn('if (reason == DLL_PROCESS_DETACH) State_Close();', self.src)

    def test_ready_only_after_init(self):
        init = body(self.src, 'static void State_Init(void)\n{')
        self.assertLess(init.index('InitializeCriticalSection(&StateLock)'), init.index('StateReady = 1;'))
        self.assertTrue(init.rstrip().endswith('StateReady = 1;'))
        self.assertIn('ENB_STATE_LOG', init)
        main_init = body(self.src, 'static void Init(void)\n{')
        self.assertLess(main_init.index('D3D8SHOT_FRAMES'), main_init.index('State_Init();'))

    def test_merge(self):
        self.assertIn(r'fprintf(StateFile, "{\"f\":%d,\"ms\":%lu", f, ms);', self.fn)
        self.assertIn("*b != '{' || e[-1] != '}'", self.fn)
        self.assertIn("if (b < e) fputc(',', StateFile);", self.fn)
        self.assertIn(r"*p == '\r' || *p == '\n' ? ' ' : *p", self.fn)
        self.assertIn('fputs("}\\n", StateFile);', self.fn)

    def test_bounded(self):
        self.assertRegex(self.src, r'#define STATE_MAX\s+16384\b')
        self.assertIn('for (n = 0; n <= STATE_MAX && b[n]; n++) ;', self.fn)
        self.assertIn('if (n > STATE_MAX) {', self.fn)

    def test_one_line_a_frame(self):
        self.assertIn('if (f == StateDone) {', self.fn)
        self.assertIn('StateRepeats++;', self.fn)
        self.assertLess(self.fn.index('if (f == StateDone)'), self.fn.index('fprintf(StateFile'))
        self.assertLess(self.fn.index('fprintf(StateFile'), self.fn.index('StateDone = f;'))

    def test_frames_decided_at_the_frame_point(self):
        fp = body(self.src, 'static void State_Frame_Point(void)\n{')
        self.assertIn('StateMs = Detclock_Step_Ms();', fp)
        present = body(self.src, 'static HRESULT STDMETHODCALLTYPE Hook_Present(')
        self.assertLess(present.index('Schedule_Present(dev);'), present.index('State_Frame_Point();'))
        self.assertLess(present.index('State_Frame_Point();'), present.index('RealPresent('))
        wanted = body(self.src, 'static int State_Wanted(int frame)\n{')
        for part in ('StateFirst', 'Frames[i] == frame', 'StateShots[i] == frame'):
            self.assertIn(part, wanted)
        self.assertIn('State_Shot(frame);', body(self.src, 'static void Schedule_Read(void)\n{'))

    def test_ms_recorded_at_the_step(self):
        dc = read('detclock.c')
        step = body(dc, 'void Detclock_Present(void)\n{')
        self.assertLess(step.index('Now = (Now / U_PER_FRAME + 1) * U_PER_FRAME;'),
                        step.index('StepMs = (unsigned long)(Now / U_PER_MS);'))
        self.assertLess(step.index('EnterCriticalSection(&Lock);'), step.index('StepMs ='))
        self.assertLess(step.index('StepMs ='), step.index('LeaveCriticalSection(&Lock);'))
        self.assertIn('unsigned long Detclock_Step_Ms(void);', read('detclock.h'))

    def test_exported_by_plain_name(self):
        exports = [x.strip() for x in run_reference.DEF.split('\r\n')[2:] if x.strip()]
        self.assertIn('D3D8Shot_State', exports)      # __cdecl: LINK adds the underscore itself
        self.assertIn('D3D8Shot_Event', exports)

    def test_documented_in_the_header(self):
        header = self.src[:self.src.index('*/')]
        self.assertIn('void __cdecl D3D8Shot_State(const char *json)', header)
        self.assertIn('ENB_STATE_LOG=A-B', header)
        self.assertIn('state_diag.txt', header)


    def test_vel_is_the_proxys(self):
        # found after the line is accepted and the file open, before anything is written; the caller's digits replaced
        self.assertLess(self.fn.index('if (!StateFile) goto out;'), self.fn.index('ship = Js_Member(b, e, "ship");'))
        self.assertLess(self.fn.index('ship = Js_Member(b, e, "ship");'), self.fn.index('fprintf(StateFile'))
        self.assertIn('State_Vel(pos, ms, vel);', self.fn)
        self.assertIn('sprintf(hex[k], "%08lx", vel[k]);', self.fn)
        self.assertIn('if (shipVel && k < 3 && p == velAt[k]) {', self.fn)
        self.assertIn('StateVelKnown = 0;', self.fn)          # null, absent or another form: the next ship starts afresh
        self.assertIn('StateVelBad++;', self.fn)
        self.assertIn('StateVelBad);', body(self.src, 'static void State_Close(void)\n{'))
        # the tracked ship changes only in State_Vel and the export, both under StateLock
        vel = body(self.src, 'static void State_Vel(const DWORD *pos, unsigned long ms, DWORD *vel)\n{')
        self.assertEqual(len(re.findall(r'\bStateVel(?:Known|Ms|Pos\[k\]) = ', self.src)), 6)     # 2 declarations
        self.assertEqual(len(re.findall(r'\bStateVel(?:Known|Ms|Pos\[k\]) = ', vel)), 3)
        self.assertIn('StateLock held', self.src[self.src.index("/* The ship's vel"):self.src.index('static const char *Js_Ws')])

    def test_vel_arithmetic(self):
        vel = body(self.src, 'static void State_Vel(const DWORD *pos, unsigned long ms, DWORD *vel)\n{')
        self.assertIn('unsigned long dt = ms - StateVelMs;', vel)
        self.assertIn('if (StateVelKnown && finite && dt != 0 && dt < 0x01000000) {', vel)
        self.assertIn('d = (float)(int)dt;', vel)
        self.assertIn('v = (*(const float *)&pos[k] - *(const float *)&StateVelPos[k]) / d;', vel)
        # the caller's whole x87 state kept; its precision and rounding with every exception masked in between
        self.assertLess(vel.index('__asm fnsave fpu'), vel.index("v = (*(const float"))
        self.assertIn('cw = (WORD)(*(WORD *)fpu | 0x3F);\n\t\t__asm fldcw cw', vel)
        self.assertLess(vel.index("v = (*(const float"), vel.index('__asm frstor fpu'))
        self.assertEqual(self.src.count('static void State_Vel('), 1)

    def test_scan_bounded(self):
        scan = self.src[self.src.index('static const char *Js_Ws'):self.src.index('static int State_Finite')]
        self.assertNotRegex(scan, r'\b(malloc|strchr|strstr|strtoul|sscanf)\s*\(')
        self.assertIn("if (e - p < 10 || *p != '\"' || p[9] != '\"') return 0;", scan)
        self.assertIn('if (p >= e) return NULL;', scan)


def _clang_cl():
    for c in (shutil.which('clang-cl'), r'C:\Program Files\LLVM\bin\clang-cl.exe'):
        if c and os.path.exists(c):
            return c
    return None


# the rest of the proxy the state log's source needs, stubbed; frames driven as Hook_Present drives them: the call,
# then the frame point (State_Frame_Begin, Presented++, the clock's step, State_Frame_Point). Input: one line a frame,
# "MS<TAB>JSON" (MS: the clock after that frame's point, so the next frame's "ms"; JSON "-": no call that frame)
HARNESS = r"""
#include <windows.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <float.h>
#include <errno.h>
static char Dir[MAX_PATH];
static int Frames[64];
static int FrameCount = 0;
static int Presented = 0;
static unsigned long Clock = 0;
static unsigned long Detclock_Step_Ms(void) { return Clock; }
static void Sh_Close_Note(void) {}
static volatile DWORD ShCalling = 0;
static volatile int ShExternal = 0;
#include "slice.c"
int main(int argc, char **argv)
{
	static char line[20000];
	FILE *in;
	if (argc < 3 || !(in = fopen(argv[2], "rb"))) return 2;
	strcpy(Dir, argv[1]);
	_controlfp(_PC_24, _MCW_PC);		/* D3D's single precision, as the program's thread has it */
	State_Init();
	while (fgets(line, sizeof(line), in)) {
		char *tab = strchr(line, '\t');
		size_t n = strlen(line);
		while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
		if (!tab) return 3;
		if (strcmp(tab + 1, "-")) D3D8Shot_State(tab + 1);
		State_Frame_Begin();
		Presented++;
		Clock = strtoul(line, NULL, 10);
		State_Frame_Point();
	}
	State_Close();
	return 0;
}
"""


def text(path):
    if not os.path.exists(path):
        return ''
    with open(path, encoding='latin1') as f:
        return f.read()


def f32(h):
    return struct.unpack('<f', struct.pack('<I', int(h, 16)))[0]


def r32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def hx(x):
    return '%08x' % struct.unpack('<I', struct.pack('<f', x))[0]


def expected_vel(lines):
    """The rule in Python: each written line's vel from the previous written line, single floats at each step (an
    add or divide of singles done in double and rounded once is the single result)."""
    out, prev = [], None
    for o in lines:
        s = o.get('ship')
        if not isinstance(s, dict):
            prev = None
            out.append(None)
            continue
        pos, v = s['pos'], ['00000000'] * 3
        if prev:
            dt = (o['ms'] - prev[1]) & 0xFFFFFFFF
            if dt and dt < 0x01000000:
                v = [hx(r32(r32(f32(pos[k]) - f32(prev[0][k])) / r32(float(dt)))) for k in range(3)]
        out.append(v)
        prev = (pos, o['ms'])
    return out


def ship(pos, vel=('3f800000',) * 3):
    return {'pos': list(pos), 'rot': ['3f800000'] + ['00000000'] * 8, 'vel': list(vel)}


def line(sh, view='MainViewClass'):
    return json.dumps({'task': 'client', 'view': view, 'ship': sh, 'target': None,
                       'ui': {'windows': [], 'focus': None, 'cursor': [0, 0]}, 'audio': 0}, separators=(',', ':'))


@unittest.skipUnless(_clang_cl(), 'clang-cl not installed: the export is compiled only on the VC6 VM')
class ShimStateVelCompiled(unittest.TestCase):
    """The export's own source (from the state log's comment to D3D8Shot_State's end), compiled 32-bit x87 with the
    rest of the proxy stubbed, driven frame by frame as Hook_Present drives it."""

    @classmethod
    def setUpClass(cls):
        src = read('d3d8shot.c')
        start = src.index('/* The state log (the D3D8Shot_State export')
        end = src.index('\n}\n', src.index(SIG)) + 3
        cls.tmp = tempfile.mkdtemp(prefix='shimvel-')
        with open(os.path.join(cls.tmp, 'slice.c'), 'w', newline='\n') as f:
            f.write(src[start:end])
        with open(os.path.join(cls.tmp, 'harness.c'), 'w', newline='\n') as f:
            f.write(HARNESS)
        r = subprocess.run([_clang_cl(), '-m32', '/arch:IA32', '/nologo', '/O2', '/W3', '-Wno-deprecated-declarations',
                            '-Wno-unused-function',
                            'harness.c', '/Feharness.exe'], cwd=cls.tmp, capture_output=True, text=True)
        cls.build = r.stdout + r.stderr
        cls.exe = os.path.join(cls.tmp, 'harness.exe')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def drive(self, frames, state_log='1-1000'):
        """frames: [(the clock after the frame's point, json text or None)] -> (state.jsonl lines, state_diag.txt)."""
        self.assertTrue(os.path.exists(self.exe), self.build)
        run = tempfile.mkdtemp(dir=self.tmp)
        with open(os.path.join(run, 'in.txt'), 'w', newline='\n') as f:
            for ms, j in frames:
                f.write(f'{ms}\t{j if j is not None else "-"}\n')
        env = dict(os.environ, ENB_STATE_LOG=state_log)
        subprocess.run([self.exe, run, os.path.join(run, 'in.txt')], env=env, check=True, timeout=60)
        p = os.path.join(run, 'state.jsonl')
        d = os.path.join(run, 'state_diag.txt')
        return text(p).splitlines(), text(d)

    def test_vel_overwritten_from_the_lines(self):
        # a moving ship; the caller passes vel 1.0 every frame; frames 1-3 no ship, 9 null, frame 14's ms frame 13's
        pos = [(hx(100.0 + 3.7 * i * i), hx(-50.25 + 0.1 * i), hx(7.0)) for i in range(20)]
        frames, ms = [], 0
        for i in range(20):
            ms += 0 if i == 12 else 16 + (i % 3)
            frames.append((ms, line(None if i < 3 or i == 8 else ship(pos[i]))))
        out, diag = self.drive(frames)
        objs = [json.loads(x) for x in out]
        self.assertEqual([o['f'] for o in objs], list(range(1, 21)))
        got = [o['ship']['vel'] if o['ship'] else None for o in objs]
        self.assertEqual(got, expected_vel(objs))
        self.assertEqual(got[3], ['00000000'] * 3)          # the first ship line
        self.assertEqual(got[9], ['00000000'] * 3)          # the first after a null
        self.assertEqual(objs[13]['ms'], objs[12]['ms'])
        self.assertEqual(got[13], ['00000000'] * 3)         # the ms stood
        self.assertNotEqual(got[4], ['00000000'] * 3)
        self.assertNotIn('3f800000', ''.join(x for v in got if v for x in v))
        for x, (_, j) in zip(out, frames):                  # nothing else of the line changed
            o, c = json.loads(x), json.loads(j)
            if o['ship']:
                o['ship']['vel'] = c['ship']['vel']
            del o['f'], o['ms']
            self.assertEqual(o, c)
        self.assertEqual(diag, '')

    def test_frames_without_a_line_are_not_seen(self):
        p = lambda x: (hx(x), '00000000', '00000000')       # noqa: E731
        a, b, c = line(ship(p(0.0))), line(ship(p(10.0))), line(ship(p(40.0)))
        out, _ = self.drive([(16, a), (33, b), (50, None), (66, None), (83, c)])
        objs = [json.loads(x) for x in out]
        self.assertEqual([(o['f'], o['ms']) for o in objs], [(1, 0), (2, 16), (5, 66)])
        self.assertEqual(objs[2]['ship']['vel'], [hx(r32(30.0 / 50.0)), '00000000', '00000000'])
        out, _ = self.drive([(16, a), (33, b), (50, c)], state_log='1-2')     # a frame out of range: no line
        self.assertEqual(len(out), 2)

    def test_forms(self):
        # vel before pos, spaces, upper case; a string holding '"ship":' and brackets in strings before the real one
        a = ('{ "view" : "x\\"ship\\":{\\"pos\\":[]}", "task":"client", "ui":{"windows":["{["],"focus":null,'
             '"cursor":[0,0]}, "ship" : { "vel" : [ "3F800000" , "3F800000","3F800000" ] , "rot":["0"], '
             '"pos" : ["41200000","00000000","C1200000"] }, "target":null, "audio":0 }')
        b = a.replace('41200000', '41A00000').replace('C1200000', 'C1A00000')     # x 10 -> 20, z -10 -> -20
        out, diag = self.drive([(10, a), (20, b)])
        self.assertEqual(len(out), 2)
        self.assertIn('"vel" : [ "00000000" , "00000000","00000000" ]', out[0])
        self.assertIn('"vel" : [ "%s" , "00000000","%s" ]' % (hx(1.0), hx(-1.0)), out[1])   # over 10 ms
        self.assertIn('"view" : "x\\"ship\\":{\\"pos\\":[]}"', out[1])
        self.assertEqual(diag, '')

    def test_other_ship_forms_pass_and_are_noted(self):
        bad = line({'pos': ['00000000'] * 3, 'rot': ['00000000'] * 9, 'vel': ['3f800000', '3f800000']})
        good = line(ship((hx(1.0), '00000000', '00000000')))
        out, diag = self.drive([(10, good), (20, bad), (30, good), (40, '{}'), (50, good), (60, good)])
        self.assertEqual(json.loads(out[1])['ship']['vel'], ['3f800000', '3f800000'])
        self.assertEqual(json.loads(out[2])['ship']['vel'], ['00000000'] * 3)     # afresh after it
        self.assertEqual(out[3], '{"f":4,"ms":30}')
        self.assertEqual(json.loads(out[4])['ship']['vel'], ['00000000'] * 3)     # afresh after an absent ship
        self.assertEqual(json.loads(out[5])['ship']['vel'], ['00000000'] * 3)     # did not move
        self.assertIn('"ship" has no pos and vel of three hex floats', diag)
        self.assertIn('1 ships whose vel was written as passed', diag)

    def test_the_hook_form(self):
        # the retail state hook's text: vel "00000000" three times, filled by the export
        a = ('{"task":"client","view":"MainViewClass","ship":{"pos":["42c80000","00000000","00000000"],'
             '"rot":["3f800000","00000000","00000000","00000000","3f800000","00000000","00000000","00000000",'
             '"3f800000"],"vel":["00000000","00000000","00000000"]},"target":null,"ui":{"windows":[],'
             '"focus":null,"cursor":[0,0]},"audio":0}')
        b = a.replace('42c80000', '42ca0000')        # 100.0 -> 101.0
        out, _ = self.drive([(16, a), (33, b)])
        self.assertEqual(json.loads(out[1])['ship']['vel'], [hx(1.0 / 16.0), '00000000', '00000000'])

    def test_compiles_clean(self):
        self.assertTrue(os.path.exists(self.exe), self.build)
        self.assertNotIn('warning', self.build.lower(), self.build)

if __name__ == '__main__':
    unittest.main()
