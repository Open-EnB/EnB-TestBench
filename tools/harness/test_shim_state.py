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
        self.assertEqual(len(writes), 7)        # Begin 1, Frame_Point 3 (the real clock's, the clock layer's, the frame), Init 2, Close 1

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
        # pos and vel read within the ship's own text; only an object is a ship, only an exact null is null
        self.assertIn('shipEnd = ship ? Js_Skip(ship, e) : NULL;', self.fn)
        self.assertIn('Js_Member(ship, shipEnd, "pos"), shipEnd, pos, NULL)', self.fn)
        self.assertIn('Js_Member(ship, shipEnd, "vel"), shipEnd, vel, velAt)', self.fn)
        self.assertIn("*ship == '{'", self.fn)
        self.assertIn('shipEnd == ship + 4 && !memcmp(ship, "null", 4)', self.fn)
        self.assertIn('State_Vel(pos, ms, vel);', self.fn)
        self.assertIn('sprintf(hex[k], "%08lx", vel[k]);', self.fn)
        self.assertIn('if (shipVel && k < 3 && p == velAt[k]) {', self.fn)
        self.assertIn('StateVelKnown = 0;', self.fn)          # null, absent or another form: the next ship starts afresh
        self.assertIn('StateVelBad++;', self.fn)
        self.assertIn('StateVelBad);', body(self.src, 'static void State_Close(void)\n{'))
        member = body(self.src, 'static const char *Js_Member(const char *obj, const char *e, const char *key)\n{')
        self.assertIn("if (!obj || obj >= e || *obj != '{') return NULL;", member)
        # the tracked ship changes only in State_Vel and the export, both under StateLock
        vel = body(self.src, 'static void State_Vel(const DWORD *pos, unsigned long ms, DWORD *vel)\n{')
        self.assertEqual(len(re.findall(r'\bStateVel(?:Known|Ms|Pos\[k\]) = ', self.src)), 6)     # 2 declarations
        self.assertEqual(len(re.findall(r'\bStateVel(?:Known|Ms|Pos\[k\]) = ', vel)), 3)
        self.assertIn('StateLock held', self.src[self.src.index("/* The ship's vel"):self.src.index('static const char *Js_Ws')])

    def test_vel_arithmetic(self):
        vel = body(self.src, 'static void State_Vel(const DWORD *pos, unsigned long ms, DWORD *vel)\n{')
        self.assertIn('unsigned long dt = ms - StateVelMs;', vel)
        self.assertIn('if (StateVelKnown && finite && dt != 0 && dt < 0x01000000) {', vel)
        self.assertIn('d = (double)(int)dt;', vel)
        self.assertIn('volatile float diff;', vel)          # the difference stored: rounded once to binary32
        self.assertIn('volatile double q;', vel)            # the quotient at 53 bits, then once to binary32
        self.assertIn('diff = *(const float *)&pos[k] - *(const float *)&StateVelPos[k];', vel)
        # the division takes the difference as stored: diff's bits read as an integer (VC6 /O2 went on with the x87
        # register's unrounded value after a volatile float store), then loaded again from that integer
        self.assertIn('DWORD bits;', vel)
        self.assertIn('bits = *(volatile DWORD *)&diff;', vel)
        self.assertIn('q = (double)*(volatile float *)&bits / d;', vel)
        self.assertNotIn('(double)diff', vel)               # never the register's copy
        for name in ('diff', 'bits', 'q', 'out'):           # each step assigned once, so none is redone unrounded
            self.assertEqual(len(re.findall(r'(?<![\w.])%s = ' % name, vel)), 1, name)
        self.assertIn('out = (float)q;', vel)
        steps = [vel.index(s) for s in ('__asm fldcw cw', 'diff = ', 'bits = ', 'q = (double)', 'out = (float)q;',
                                        '__asm frstor fpu')]
        self.assertEqual(steps, sorted(steps))              # all of it in order, at the precision set, before restore
        self.assertIn('if (!State_Finite(vel[k]) || !(vel[k] & 0x7F800000)) vel[k] = 0;', vel)
        # the caller's whole x87 state kept; 53-bit precision, round to nearest even, every exception masked between
        self.assertLess(vel.index('__asm fnsave fpu'), vel.index('diff = '))
        self.assertIn('cw = (WORD)((*(WORD *)fpu & ~0x0F00) | 0x0200 | 0x003F);\n\t\t__asm fldcw cw', vel)
        self.assertLess(vel.index('out = (float)q;'), vel.index('__asm frstor fpu'))
        self.assertEqual(self.src.count('static void State_Vel('), 1)

    def test_scan_bounded(self):
        scan = self.src[self.src.index('static const char *Js_Ws'):self.src.index('static int State_Finite')]
        self.assertNotRegex(scan, r'\b(malloc|strchr|strstr|strtoul|sscanf)\s*\(')
        self.assertIn("if (e - p < 10 || *p != '\"' || p[9] != '\"') return 0;", scan)
        self.assertIn('if (p >= e) return NULL;', scan)
        self.assertIn('if (at) at[i] = p + 1;', scan)


def _clang_cl():
    for c in (shutil.which('clang-cl'), r'C:\Program Files\LLVM\bin\clang-cl.exe'):
        if c and os.path.exists(c):
            return c
    return None


# the rest of the proxy the state log's source needs, stubbed; frames driven as Hook_Present drives them: the calls,
# then the frame point (State_Frame_Begin, Presented++, the clock's step, State_Frame_Point). Input: one line a frame,
# "MS<TAB>[@MODE<TAB>...]JSON[<TAB>JSON2]": MS the clock after that frame's point (the next frame's "ms"); JSON "-": no
# call that frame. Modes, for that frame's call only: @pc24 (D3D's single precision), @pc53up (53-bit, round up),
# @x87 (two values live on the x87 stack across the call; "x87 ok" or "x87 bad ..." on stdout), @twice (JSON2 called
# second in the same frame). The CRT's own control word otherwise (53-bit precision, round to nearest).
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
static int Detclock_Mode(void) { return 2; }
static void Sh_Close_Note(void) {}
static volatile DWORD ShCalling = 0;
static volatile int ShExternal = 0;
/* the audio count (d3d8shot_state.c's Sh_Audio): @audio=N sets the next frame's; @noreporter: no mss32log */
static unsigned long AudioCount = 0;
static int Reporter = 1;
static unsigned long Sh_Audio(unsigned long frame) { (void)frame; return AudioCount; }
static int Sh_Reporter(void) { return Reporter; }
static void Test_Item(unsigned long f) { (void)f; }
#include "slice.c"

/* pi and 1.0 live on the x87 stack across the call, compared with the same loads without it; the control word
   read before and after */
static void Call_X87(const char *j)
{
	double a = 0, b = 0, ra = 0, rb = 0;
	unsigned int before, after;
	before = _controlfp(0, 0);
	__asm {			/* the same values without the call, under the same control word */
		fldpi
		fld1
		fstp ra
		fstp rb
	}
	__asm {
		fldpi
		fld1
		push j
		call D3D8Shot_State
		add esp, 4
		fstp a
		fstp b
	}
	after = _controlfp(0, 0);
	if (a == ra && b == rb && a == 1.0 && before == after) printf("x87 ok\n");
	else printf("x87 bad %.17g %.17g %08x %08x\n", a, b, before, after);
}

int main(int argc, char **argv)
{
	static char line[40000];
	FILE *in;
	if (argc < 3 || !(in = fopen(argv[2], "rb"))) return 2;
	strcpy(Dir, argv[1]);
	State_Init();
	while (fgets(line, sizeof(line), in)) {
		char *j = strchr(line, '\t'), *second = NULL;
		size_t n = strlen(line);
		int x87 = 0, twice = 0, after = 0;
		unsigned long afterItems[16];
		unsigned int saved = _controlfp(0, 0);
		while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
		if (!j) return 3;
		j++;
		while (*j == '@') {
			char *t = strchr(j, '\t');
			if (!t) return 4;
			*t = 0;
			if (!strcmp(j, "@pc24")) _controlfp(_PC_24, _MCW_PC);
			else if (!strcmp(j, "@pc53up")) _controlfp(_PC_53 | _RC_UP, _MCW_PC | _MCW_RC);
			else if (!strcmp(j, "@x87")) x87 = 1;
			else if (!strcmp(j, "@twice")) twice = 1;
			else if (!strncmp(j, "@audio=", 7)) AudioCount = strtoul(j + 7, NULL, 10);
			else if (!strcmp(j, "@noreporter")) Reporter = 0;
			else if (!strncmp(j, "@item=", 6)) Test_Item(strtoul(j + 6, NULL, 10));
			else if (!strncmp(j, "@itemafter=", 11) && after < 16) afterItems[after++] = strtoul(j + 11, NULL, 10);
			else return 5;
			j = t + 1;
		}
		if (twice) {
			if (!(second = strchr(j, '\t'))) return 6;
			*second++ = 0;
		}
		if (strcmp(j, "-")) {
			if (x87) Call_X87(j);
			else D3D8Shot_State(j);
		}
		if (second) D3D8Shot_State(second);
		{ int i; for (i = 0; i < after; i++) Test_Item(afterItems[i]); }
		_controlfp(saved, _MCW_PC | _MCW_RC);
		State_Frame_Begin();
		Presented++;
		Clock = strtoul(line, NULL, 10);
		State_Frame_Point();
	}
	State_Close();
	return 0;
}
"""


# the same harness with d3d8shot_state.c's own audio count, reporter, late notes and close total in place of the stubs
# (an export client's run: no hook, ShState 0); @item=F reports an item for frame F before the frame's call,
# @itemafter=F after it
HARNESS_REAL = HARNESS.replace(
    'static void Sh_Close_Note(void) {}', 'static void Sh_Close_Note(void);').replace(
    'static unsigned long Sh_Audio(unsigned long frame) { (void)frame; return AudioCount; }\n'
    'static int Sh_Reporter(void) { return Reporter; }\n'
    'static void Test_Item(unsigned long f) { (void)f; }\n'
    '#include "slice.c"',
    'static unsigned long Sh_Audio(unsigned long frame);\n'
    'static int Sh_Reporter(void);\n'
    '#include "slice.c"\n'
    '#include "audio.c"')
AUDIO_FUNCS = ('static int Sh_Audio_Ready(void)\n{', 'static unsigned long Sh_Audio(unsigned long frame)\n{',
               'static void Sh_Late_Note(unsigned long frame, long count)\n{',
               'void WINAPI D3d8shot_Audio_Item(unsigned long frame)\n{', 'static int Sh_Reporter(void)\n{',
               'static void Sh_Close_Note(void)\n{')


def audio_source():
    """d3d8shot_state.c's audio part, as compiled into the proxy."""
    src = read('d3d8shot_state.c')
    out = ['static int ShState = 0;\nstatic long ShLines, ShFaults, ShNulls, ShUnnamed;\n'
           # VC6's InterlockedCompareExchange takes PVOIDs, as the proxy's source calls it; the SDK's takes LONGs
           'static PVOID Vc6_Ice(PVOID *d, PVOID e, PVOID c)\n{\n\treturn (PVOID)(LONG_PTR)InterlockedCompareExchange('
           '(volatile LONG *)d, (LONG)(LONG_PTR)e, (LONG)(LONG_PTR)c);\n}\n#undef InterlockedCompareExchange\n'
           '#define InterlockedCompareExchange Vc6_Ice\n'
           # the stub variant's @audio= / @noreporter variables, read here so they count as used
           'static unsigned long Stub_Vars(void) { return AudioCount + (unsigned long)Reporter; }\n',
           src[src.index('/* the audio items by frame (D3d8shot_Audio_Item)'):src.index('/* the line being built */')]]
    for sig in AUDIO_FUNCS:
        i = src.index(sig)
        out.append(src[i:src.index('\n}\n', i) + 3])
    out.append('static void Test_Item(unsigned long f) { D3d8shot_Audio_Item(f); }\n')
    return '\n'.join(out)


def text(path):
    if not os.path.exists(path):
        return ''
    with open(path, encoding='latin1') as f:
        return f.read()


def f32(h):
    return struct.unpack('<f', struct.pack('<I', int(h, 16)))[0]


def r32(x):
    """x rounded to binary32 (nearest even); inf when out of range, as the x87 store under masked overflow."""
    try:
        return struct.unpack('<f', struct.pack('<f', x))[0]
    except OverflowError:
        return float('inf') if x > 0 else float('-inf')


def hx(x):
    return '%08x' % struct.unpack('<I', struct.pack('<f', x))[0]


def finite(h):
    return (int(h, 16) & 0x7F800000) != 0x7F800000


def expected_vel(lines):
    """The rule in Python: each written line's vel from the previous written line, binary32 at each step (an add or
    divide of singles done in double and rounded once is the single result)."""
    out, prev = [], None
    for o in lines:
        s = o.get('ship')
        if not isinstance(s, dict):
            prev = None
            out.append(None)
            continue
        pos, v = s['pos'], ['00000000'] * 3
        if prev and all(map(finite, pos)) and all(map(finite, prev[0])):
            dt = (o['ms'] - prev[1]) & 0xFFFFFFFF
            if dt and dt < 0x01000000:
                v = [hx(r32(r32(f32(pos[k]) - f32(prev[0][k])) / r32(float(dt)))) for k in range(3)]
                # not finite, or exponent bits 0 (+-0, subnormal): 0 (contract C-STA-1, ship.vel)
                v = [x if finite(x) and int(x, 16) & 0x7F800000 else '00000000' for x in v]
        out.append(v)
        prev = (pos, o['ms'])
    return out


def ship(pos, vel=('3f800000',) * 3):
    return {'pos': list(pos), 'rot': ['3f800000'] + ['00000000'] * 8, 'vel': list(vel)}


def line(sh, view='MainViewClass'):
    return json.dumps({'task': 'client', 'view': view, 'ship': sh, 'target': None,
                       'ui': {'windows': [], 'focus': None, 'cursor': [0, 0]}, 'audio': 0}, separators=(',', ':'))


def px(x):
    return (hx(x), '00000000', '00000000')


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
                            '-Wno-unused-function', 'harness.c', '/Feharness.exe'],
                           cwd=cls.tmp, capture_output=True, text=True)
        cls.build = r.stdout + r.stderr
        cls.exe = os.path.join(cls.tmp, 'harness.exe')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def drive(self, frames, state_log='1-1000'):
        """frames: [(the clock after the frame's point, text or None)] -> (state.jsonl lines, state_diag.txt, stdout).
        text: the call's JSON, with any '@mode\\t' before it and a second JSON after a tab (see HARNESS)."""
        self.assertTrue(os.path.exists(self.exe), self.build)
        run = tempfile.mkdtemp(dir=self.tmp)
        with open(os.path.join(run, 'in.txt'), 'w', newline='\n') as f:
            for ms, j in frames:
                f.write(f'{ms}\t{j if j is not None else "-"}\n')
        env = dict(os.environ, ENB_STATE_LOG=state_log)
        r = subprocess.run([self.exe, run, os.path.join(run, 'in.txt')], env=env, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return (text(os.path.join(run, 'state.jsonl')).splitlines(), text(os.path.join(run, 'state_diag.txt')),
                r.stdout)

    def vels(self, out):
        return [json.loads(x)['ship']['vel'] if isinstance(json.loads(x).get('ship'), dict) else None for x in out]

    def test_vel_overwritten_from_the_lines(self):
        # a moving ship; the caller passes vel 1.0 every frame; frames 1-3 no ship, 9 null, frame 14's ms frame 13's
        pos = [(hx(100.0 + 3.7 * i * i), hx(-50.25 + 0.1 * i), hx(7.0)) for i in range(20)]
        frames, ms = [], 0
        for i in range(20):
            ms += 0 if i == 12 else 16 + (i % 3)
            frames.append((ms, line(None if i < 3 or i == 8 else ship(pos[i]))))
        out, diag, _ = self.drive(frames)
        objs = [json.loads(x) for x in out]
        self.assertEqual([o['f'] for o in objs], list(range(1, 21)))
        got = self.vels(out)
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

    def test_binary32_whatever_the_callers_precision(self):
        # Gemini's case: 0x33000000 (2^-25) -> 0x3f800000 (1.0) over 3 ms. binary32: 1 - 2^-25 rounds to 1.0, / 3 is
        # 3eaaaaab; kept at 53 bits the difference gives 3eaaaaaa
        a, b = line(ship(('33000000', '00000000', '00000000'))), line(ship(('3f800000', '00000000', '00000000')))
        c = line(ship((hx(5.0), '00000000', '00000000')))
        for mode in ('', '@pc24\t', '@pc53up\t'):
            out, _, _ = self.drive([(3, mode + a), (6, mode + b)])
            self.assertEqual(self.vels(out)[1][0], '3eaaaaab', mode or 'the CRT default (53-bit)')
            # 5 / 3: nearest is 3fd55555 (below), round up would give 3fd55556: rounding forced to nearest
            out, _, _ = self.drive([(3, mode + line(ship(px(0.0)))), (6, mode + c)])
            self.assertEqual(self.vels(out)[1][0], '3fd55555', mode or 'the CRT default (53-bit)')

    def test_x87_state_kept(self):
        a, b = line(ship(px(0.0))), line(ship(px(10.0)))
        _, _, stdout = self.drive([(16, '@x87\t' + a), (33, '@x87\t' + b), (50, '@pc53up\t@x87\t' + a)])
        self.assertEqual(stdout.split('\n')[:3], ['x87 ok'] * 3, stdout)

    def test_not_finite(self):
        big = hx(3.0e38)
        frames = [(10, line(ship(px(1.0)))), (20, line(ship(('7fc00000', '00000000', '00000000')))),
                  (30, line(ship(('7f800000', '00000000', '00000000')))),
                  (40, line(ship(('ff800000', '00000000', '00000000')))),
                  (50, line(ship(px(2.0)))), (60, line(ship(px(4.0)))),
                  (61, line(ship((big, '00000000', '00000000')))), (71, line(ship((hx(-3.0e38), '00000000', '00000000'))))]
        out, _, _ = self.drive(frames)
        got = self.vels(out)
        self.assertEqual(got, expected_vel([json.loads(x) for x in out]))
        for i in (1, 2, 3, 4):                             # NaN, +inf, -inf, the finite line after -inf
            self.assertEqual(got[i], ['00000000'] * 3, i)
        self.assertEqual(got[5][0], hx(2.0 / 10.0))       # the next is computed again
        self.assertEqual(got[7], ['00000000'] * 3)          # -3e38 - 3e38 overflows in binary32 (dt 10: not the quotient)

    def test_zero_and_subnormal(self):
        # +-0 and subnormal components are written 00000000 (the x87 rounds a subnormal quotient twice; a native
        # client may flush it): 2^-120 over 1024 ms is 2^-130, subnormal; -0 - (+0) is -0; 2^-116 / 1024 is 2^-126,
        # the smallest normal, kept
        frames = [(1024, line(ship(('00000000', '00000000', '00000000')))),
                  (2048, line(ship(('03800000', '80000000', '83800000')))),
                  (3072, line(ship(('05800000', '80000000', '00000000'))))]
        out, _, _ = self.drive(frames)
        got = self.vels(out)
        self.assertEqual(got, expected_vel([json.loads(x) for x in out]))
        self.assertEqual(got[1], ['00000000'] * 3)              # 2^-130, -0, -2^-130
        self.assertEqual(r32(2.0 ** -130) != 0, True)           # it is a subnormal binary32, not an underflow to 0
        # 2^-116 - 2^-120 = 15 * 2^-120; / 1024 is 15 * 2^-130, still subnormal: 0; frame 3's y: -0 - -0 = 0
        self.assertEqual(got[2], ['00000000'] * 3)
        frames = [(1024, line(ship(px(0.0)))), (2048, line(ship(('05800000', '00000000', '00000000'))))]
        out, _, _ = self.drive(frames)
        self.assertEqual(self.vels(out)[1][0], '00800000')      # 2^-126: normal, kept
        self.assertNotIn('80000000', ''.join(x for v in got if v for x in v))

    def test_subnormal_boundary_rounded_once(self):
        # 013FFFFF / 3: the exact quotient is just below 2^-126; rounded once to binary32 it is 007FFFFF, a subnormal,
        # written 0. At 24-bit precision the x87 rounded it to 2^-126 first (00800000): the double rounding N1 found
        frames = [(3, line(ship(('00000000', '00000000', '00000000')))), (6, line(ship(('013fffff', '00000000', '00000000'))))]
        for mode in ('', '@pc24\t', '@pc53up\t'):
            out, _, _ = self.drive([(ms, mode + j) for ms, j in frames])
            got = self.vels(out)
            self.assertEqual(got, expected_vel([json.loads(x) for x in out]), mode)
            self.assertEqual(got[1][0], '00000000', mode)
        self.assertEqual(hx(r32(f32('013fffff') / 3.0)), '007fffff')    # the reference: correctly rounded, subnormal

    def test_audio_is_the_proxys(self):
        # F3: whatever the caller passes in "audio", the line carries the proxy's count; other members untouched
        j = line(ship(px(0.0))).replace('"audio":0', '"audio":99')
        out, diag, _ = self.drive([(16, '@audio=4\t' + j), (33, '@audio=0\t' + j)])
        self.assertEqual([json.loads(x)['audio'] for x in out], [4, 0])
        self.assertEqual(diag, '')
        j2 = '{"audio" : 7 , "task":"client","note":"\\"audio\\":1"}'
        out, _, _ = self.drive([(16, '@audio=2\t' + j2)])
        o = json.loads(out[0])
        self.assertEqual((o['audio'], o['note']), (2, '"audio":1'))
        out, diag, _ = self.drive([(16, '@audio=2\t{"task":"client"}')])       # absent: written without it, noted
        self.assertNotIn('audio', json.loads(out[0]))
        self.assertIn('no "audio" member', diag)

    def test_no_audio_reporter_noted_once(self):
        # F2: no mss32log loaded: noted once, at the first line written (O-STA-5 reads it)
        j = line(None)
        _, diag, _ = self.drive([(16, '@noreporter\t' + j), (33, j), (50, j)])
        self.assertEqual(diag.count('no audio reporter'), 1)

    def test_audio_member_forms(self):
        # M4: a nested "audio" before the top-level one stays; the value grows in digits; "audio" before "ship" with
        # the vel replaced after it; a malformed {"audio":} is written as passed and noted
        nested = ('{"ui":{"windows":[],"focus":null,"cursor":[0,0],"audio":5},"audio":0,"task":"client",'
                  '"ship":null}')
        out, _, _ = self.drive([(16, '@audio=123456\t' + nested)])
        o = json.loads(out[0])
        self.assertEqual((o['ui']['audio'], o['audio']), (5, 123456))
        before = ('{"audio":7,"task":"client","ship":{"pos":["00000000","00000000","00000000"],"rot":["3f800000",'
                  '"0","0","0","0","0","0","0","0"],"vel":["3f800000","3f800000","3f800000"]}}')
        after = before.replace('"pos":["00000000"', '"pos":["41200000"')
        out, diag, _ = self.drive([(10, '@audio=9876543\t' + before), (20, '@audio=0\t' + after)])
        objs = [json.loads(x) for x in out]
        self.assertEqual([o['audio'] for o in objs], [9876543, 0])
        self.assertEqual(objs[1]['ship']['vel'], [hx(1.0), '00000000', '00000000'])       # 10 / 10 ms
        self.assertEqual(diag, '')
        out, diag, _ = self.drive([(16, '@audio=3\t{"audio":}')])
        self.assertEqual(out, ['{"f":1,"ms":0,"audio":}'])
        self.assertIn('no "audio" member (or not well formed)', diag)

    def test_negative_zero_and_negative_subnormal(self):
        # 80800000 (-2^-126) over 1 ms is the smallest negative normal, kept; 813FFFFF / 3, the negative subnormal
        # boundary, rounds once to 807FFFFF and is written 0
        frames = [(1, line(ship(('00000000', '00000000', '00000000')))),
                  (2, line(ship(('80800000', '00000000', '00000000'))))]
        out, _, _ = self.drive(frames)
        self.assertEqual(self.vels(out)[1][0], '80800000')
        frames = [(3, line(ship(('00000000', '00000000', '00000000')))),
                  (6, line(ship(('813fffff', '00000000', '00000000'))))]
        out, _, _ = self.drive(frames)
        got = self.vels(out)
        self.assertEqual(got, expected_vel([json.loads(x) for x in out]))
        self.assertEqual(got[1][0], '00000000')
        self.assertEqual(hx(r32(f32('813fffff') / 3.0)), '807fffff')

    def test_always_notes_use_no_cap_slot(self):
        # the no-reporter note first, then 201 refusals: all 200 refusal notes are written before the cap's line
        frames = [(16, '@noreporter\t' + line(None))] + [(16 * (i + 2), '[]') for i in range(201)]
        _, diag, _ = self.drive(frames)
        self.assertEqual(diag.count('refused (not one JSON object'), 200)
        self.assertEqual(diag.count('(no more lines; the counts at detach)'), 1)
        self.assertEqual(diag.count('no audio reporter'), 1)

    def test_o_sta_5_notes_past_the_cap(self):
        # 205 refused calls fill state_diag.txt's 200 notes; the no-reporter note (O-STA-5) is written all the same
        frames = [(16 * (i + 1), '[]') for i in range(205)]
        frames.append((16 * 206, '@noreporter\t' + line(None)))
        out, diag, _ = self.drive(frames)
        self.assertEqual(len(out), 1)
        self.assertIn('(no more lines; the counts at detach)', diag)
        self.assertLess(diag.index('(no more lines'), diag.index('no audio reporter'))

    def test_dt_bounds_and_backwards(self):
        a, b = line(ship(px(0.0))), line(ship(px(16777215.0)))
        # a frame's ms is the clock the line before it gives: frame 2 at 1000 (a), frame 3 at 1000 + dt (b)
        out, _, _ = self.drive([(1000, None), (1000 + 0xFFFFFF, a), (0, b)])
        self.assertEqual([json.loads(x)['ms'] for x in out], [1000, 1000 + 0xFFFFFF])
        self.assertEqual(self.vels(out)[1][0], hx(1.0))                 # dt 0x00FFFFFF: computed
        out, _, _ = self.drive([(1000, None), (1000 + 0x1000000, a), (0, b)])
        self.assertEqual(self.vels(out)[1], ['00000000'] * 3)         # dt 0x01000000: 0
        out, _, _ = self.drive([(1000, None), (900, a), (950, b), (0, a)])
        self.assertEqual([json.loads(x)['ms'] for x in out], [1000, 900, 950])
        self.assertEqual(self.vels(out)[1], ['00000000'] * 3)         # backwards: 0
        self.assertEqual(self.vels(out)[2][0], hx(r32(-16777215.0 / 50.0)))     # and from it after

    def test_frames_without_a_line_are_not_seen(self):
        a, b, c = line(ship(px(0.0))), line(ship(px(10.0))), line(ship(px(40.0)))
        out, _, _ = self.drive([(16, a), (33, b), (50, None), (66, None), (83, c)])
        objs = [json.loads(x) for x in out]
        self.assertEqual([(o['f'], o['ms']) for o in objs], [(1, 0), (2, 16), (5, 66)])
        self.assertEqual(objs[2]['ship']['vel'], [hx(r32(30.0 / 50.0)), '00000000', '00000000'])
        out, _, _ = self.drive([(16, a), (33, b), (50, c)], state_log='1-2')     # a frame out of range: no line
        self.assertEqual(len(out), 2)

    def test_forms(self):
        # vel before pos, spaces, upper case; a string holding '"ship":' and brackets in strings before the real one
        a = ('{ "view" : "x\\"ship\\":{\\"pos\\":[]}", "task":"client", "ui":{"windows":["{["],"focus":null,'
             '"cursor":[0,0]}, "ship" : { "vel" : [ "3F800000" , "3F800000","3F800000" ] , "rot":["0"], '
             '"pos" : ["41200000","00000000","C1200000"] }, "target":null, "audio":0 }')
        b = a.replace('41200000', '41A00000').replace('C1200000', 'C1A00000')     # x 10 -> 20, z -10 -> -20
        out, diag, _ = self.drive([(10, a), (20, b)])
        self.assertEqual(len(out), 2)
        self.assertIn('"vel" : [ "00000000" , "00000000","00000000" ]', out[0])
        self.assertIn('"vel" : [ "%s" , "00000000","%s" ]' % (hx(1.0), hx(-1.0)), out[1])   # over 10 ms
        self.assertIn('"view" : "x\\"ship\\":{\\"pos\\":[]}"', out[1])
        self.assertEqual(diag, '')

    def test_nested_ship_is_not_the_ship(self):
        # a "ship" inside "ui" comes first; only the top-level one is the ship, the nested one's vel left alone
        def nested(x):
            return ('{"task":"client","ui":{"ship":{"pos":["%s","00000000","00000000"],"rot":[],'
                    '"vel":["3f800000","3f800000","3f800000"]},"windows":[]},"ship":{"pos":["%s","00000000",'
                    '"00000000"],"rot":[],"vel":["3f800000","3f800000","3f800000"]},"audio":0}') % (hx(99.0 * x), hx(x))
        out, diag, _ = self.drive([(10, nested(1.0)), (20, nested(3.0))])
        o = [json.loads(x) for x in out]
        self.assertEqual(o[1]['ui']['ship']['vel'], ['3f800000'] * 3)
        self.assertEqual(o[1]['ship']['vel'], [hx(2.0 / 10.0), '00000000', '00000000'])
        self.assertEqual(diag, '')

    def test_exactly_state_max(self):
        base = line(ship(px(5.0)), view='')
        pad = 16384 - len(base)
        full = line(ship(px(5.0)), view='v' * pad)
        self.assertEqual(len(full), 16384)
        over = line(ship(px(5.0)), view='v' * (pad + 1))
        out, diag, _ = self.drive([(10, line(ship(px(1.0)))), (20, full), (30, over)])
        self.assertEqual(len(out), 2)                                   # 16384 written, 16385 refused
        self.assertEqual(self.vels(out)[1][0], hx(4.0 / 10.0))
        self.assertIn('refused (over 16384 characters)', diag)

    def test_refused_calls_leave_the_ship_alone(self):
        p0, p10, p20, p999 = (line(ship(px(x))) for x in (0.0, 10.0, 20.0, 999.0))
        long = line(ship(px(500.0)), view='v' * 17000)
        out, diag, _ = self.drive([(10, p0), (20, long), (30, '{oops'), (40, '@twice\t' + p10 + '\t' + p999),
                                   (50, p20)])
        objs = [json.loads(x) for x in out]
        self.assertEqual([o['f'] for o in objs], [1, 4, 5])
        self.assertEqual(objs[1]['ship']['vel'][0], hx(r32(10.0 / 30.0)))     # from frame 1's line (ms 0 -> 30)
        self.assertEqual(objs[2]['ship']['vel'][0], hx(r32(10.0 / 10.0)))     # from frame 4's, not the refused 999
        for note in ('over 16384', 'not one JSON object', 'a second call in the frame'):
            self.assertIn(note, diag)

    def test_other_ship_forms_pass_and_are_noted(self):
        bad = line({'pos': ['00000000'] * 3, 'rot': ['00000000'] * 9, 'vel': ['3f800000', '3f800000']})
        arr = line(['00000000', '3f800000', '3f800000'])
        good = line(ship(px(1.0)))
        at = lambda x: line(ship(px(x)))                  # each good line elsewhere: a reset shows as 0
        nope = good.replace('"ship":{', '"ship":nope,"x":{')
        nullx = good.replace('"ship":{', '"ship":nullx,"x":{')
        out, diag, _ = self.drive([(10, good), (20, bad), (30, at(2.0)), (40, '{}'), (50, at(3.0)), (60, at(3.0)),
                                   (70, arr), (80, at(4.0)), (90, nope), (100, at(5.0)), (110, nullx),
                                   (120, at(6.0)), (130, at(6.0))])
        self.assertEqual(json.loads(out[1])['ship']['vel'], ['3f800000', '3f800000'])
        self.assertEqual(json.loads(out[2])['ship']['vel'], ['00000000'] * 3)     # afresh after it
        self.assertEqual(out[3], '{"f":4,"ms":30}')
        self.assertEqual(json.loads(out[4])['ship']['vel'], ['00000000'] * 3)     # afresh after an absent ship
        self.assertEqual(json.loads(out[5])['ship']['vel'], ['00000000'] * 3)     # did not move
        self.assertEqual(json.loads(out[6])['ship'], ['00000000', '3f800000', '3f800000'])   # an array: untouched
        for i in (7, 9, 11):                                                   # afresh after each malformed one
            self.assertEqual(json.loads(out[i])['ship']['vel'], ['00000000'] * 3, i)
        self.assertIn('ship":nope', out[8])
        self.assertIn('ship":nullx', out[10])
        self.assertIn('"ship" is not null or an object with pos and vel', diag)
        self.assertIn('4 ships whose vel was written as passed', diag)

    def test_the_hook_form(self):
        # the retail state hook's text: vel "00000000" three times, filled by the export
        a = ('{"task":"client","view":"MainViewClass","ship":{"pos":["42c80000","00000000","00000000"],'
             '"rot":["3f800000","00000000","00000000","00000000","3f800000","00000000","00000000","00000000",'
             '"3f800000"],"vel":["00000000","00000000","00000000"]},"target":null,"ui":{"windows":[],'
             '"focus":null,"cursor":[0,0]},"audio":0}')
        b = a.replace('42c80000', '42ca0000')        # 100.0 -> 101.0
        out, _, _ = self.drive([(16, a), (33, b)])
        self.assertEqual(json.loads(out[1])['ship']['vel'], [hx(1.0 / 16.0), '00000000', '00000000'])

    def test_compiles_clean(self):
        self.assertTrue(os.path.exists(self.exe), self.build)
        self.assertNotIn('warning', self.build.lower(), self.build)


@unittest.skipUnless(_clang_cl(), 'clang-cl not installed')
class ShimStateAudioCompiled(unittest.TestCase):
    """The export with d3d8shot_state.c's own audio count, reporter, late-item notes and close total: an export
    client's run (no hook)."""

    @classmethod
    def setUpClass(cls):
        src = read('d3d8shot.c')
        start = src.index('/* The state log (the D3D8Shot_State export')
        end = src.index('\n}\n', src.index(SIG)) + 3
        cls.tmp = tempfile.mkdtemp(prefix='shimaudio-')
        for name, body_ in (('slice.c', src[start:end]), ('audio.c', audio_source()), ('harness.c', HARNESS_REAL)):
            with open(os.path.join(cls.tmp, name), 'w', newline='\n') as f:
                f.write(body_)
        r = subprocess.run([_clang_cl(), '-m32', '/arch:IA32', '/nologo', '/O2', '/W3', '-Wno-deprecated-declarations',
                            '-Wno-unused-function', 'harness.c', '/Feharness.exe'],
                           cwd=cls.tmp, capture_output=True, text=True)
        cls.build = r.stdout + r.stderr
        cls.exe = os.path.join(cls.tmp, 'harness.exe')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    drive = ShimStateVelCompiled.drive

    def test_count_is_the_reported_items(self):
        j = line(None).replace('"audio":0', '"audio":42')
        out, diag, _ = self.drive([(16, '@item=1\t@item=1\t' + j), (33, j), (50, '@item=3\t' + j)])
        self.assertEqual([json.loads(x)['audio'] for x in out], [2, 0, 1])     # the caller's 42 ignored
        self.assertNotIn('no audio reporter', diag)                            # items reported: a reporter

    def test_no_reporter_for_an_export_client(self):
        out, diag, _ = self.drive([(16, line(None)), (33, line(None))])
        self.assertEqual([json.loads(x)['audio'] for x in out], [0, 0])
        self.assertEqual(diag.count('no audio reporter'), 1)

    def test_late_item_noted_at_once_and_totalled(self):
        # an item for frame 2 reported after frame 2's line, the last line written: noted then (no later line), and
        # the total at close for an export client (no hook)
        j = line(None)
        out, diag, _ = self.drive([(16, '@item=1\t' + j), (33, '@itemafter=2\t' + j)], state_log='1-2')
        self.assertEqual(len(out), 2)
        self.assertIn('audio: an audio item logged for frame 2 after the frame\'s line (1 so far)', diag)
        self.assertIn('audio: 1 audio items logged for a frame after its line (the earliest frame 2)', diag)
        # statelog reads both as O-STA-5 problems
        import statelog
        run = os.path.join(self.tmp, 'late')
        os.makedirs(run, exist_ok=True)
        with open(os.path.join(run, 'state_diag.txt'), 'w') as f:
            f.write(diag)
        self.assertEqual(len(statelog.diag_problems(os.path.join(run, 'state.jsonl'))), 1)
        self.assertEqual(statelog.diag_problems(os.path.join(run, 'state.jsonl'), hi=1), [])

    def test_late_total_names_the_lowest_frame(self):
        # late items for frame 3, then for frame 2: the total names frame 2, the earliest line short of its items
        j = line(None)
        out, diag, _ = self.drive([(16, j), (33, j), (50, '@itemafter=3\t@itemafter=2\t' + j)], state_log='1-3')
        self.assertEqual(len(out), 3)
        self.assertIn('audio: 2 audio items logged for a frame after its line (the earliest frame 2)', diag)

    def test_compiles_clean(self):
        self.assertTrue(os.path.exists(self.exe), self.build)
        self.assertNotIn('warning', self.build.lower(), self.build)


class RealClockSource(unittest.TestCase):
    """The real-clock state log (TB3; harness-only, not a contract claim until 1.6), at the source: with the clock layer
    off "ms" is timeGetTime() since activation and state_clock.json holds both clocks; with it on, nothing changes."""

    @classmethod
    def setUpClass(cls):
        cls.src = read('d3d8shot.c')
        cls.init = body(cls.src, 'static void State_Init(void)\n{')
        cls.point = body(cls.src, 'static void State_Frame_Point(void)\n{')
        cls.side = body(cls.src, 'static void State_Clock_File(DWORD tgt)\n{')

    def test_only_with_the_clock_layer_off(self):
        self.assertIn('if (Detclock_Mode() == 0) {', self.init)
        self.assertLess(self.init.index('Detclock_Mode() == 0'), self.init.index('StateReal = 1;'))
        self.assertLess(self.init.index('StateReal = 1;'), self.init.index('State_Clock_File(StateBase)'))
        self.assertLess(self.init.index('State_Clock_File(StateBase)'), self.init.index('StateReady = 1;'))
        self.assertEqual(self.src.count('StateReal = 1;'), 1)

    def test_clock_layer_path_unchanged(self):
        self.assertIn('} else {\n\t\t\tStateMs = Detclock_Step_Ms();\n\t\t}', self.point)
        self.assertIn('if (StateReal) {\n\t\t\tStateMs = State_Real_Ms();', self.point)
        self.assertIn('StateMs = 0;\n\tif (Detclock_Mode() == 0)', self.init)

    def test_ms_is_timegettime_since_activation(self):
        real = body(self.src, 'static unsigned long State_Real_Ms(void)\n{')
        self.assertIn('StateTime() - StateBase', real)
        self.assertIn('GetProcAddress(mm, "timeGetTime")', self.init)
        self.assertIn('StateBase = StateTime();', self.init)
        # frame 1's ms stays 0 (StateMs = 0 before the clock is read), set at the frame point for the next frame only
        self.assertLess(self.init.index('StateMs = 0;'), self.init.index('StateBase = StateTime();'))

    def test_side_file(self):
        self.assertIn('"%s\\\\state_clock.json"', self.side)
        self.assertIn('GetProcAddress(k32, "GetSystemTimePreciseAsFileTime")', self.side)
        self.assertIn('if (!fn) fn = GetSystemTimeAsFileTime;', self.side)
        self.assertIn('FileTimeToLocalFileTime', self.side)
        self.assertIn('%04u-%02u-%02u %02u:%02u:%02u.%03u', self.side)
        self.assertIn('"{\\"timeGetTime\\":%lu,\\"wall\\":', self.side)
        self.assertIn('if (StateFirst) State_Clock_File(StateBase);', self.init)

    def test_both_writers_share_the_stamp(self):
        hook = read('d3d8shot_state.c')
        self.assertNotIn('timeGetTime', hook)       # the hook goes through D3D8Shot_State: one path, one ms
        self.assertIn('ms = StateMs;', body(self.src, SIG))

    def test_documented_as_harness_only(self):
        header = self.src[:self.src.index('*/')]
        self.assertIn('state_clock.json', header)
        self.assertIn('harness-only', header)


if __name__ == '__main__':
    unittest.main()
