"""d3d8shot.c's D3D8Shot_State export (C-STA-4), checked at the source (the DLL is built by run_reference.py build on a
VC6 VM, not here): the C signature; the frame decided at the frame point so another frame's call returns before any
lock or look at the text; state.jsonl through one handle, opened at the first accepted call, flushed per line, closed
under the lock; the event log never written; the "f" and "ms" merge; ms from detclock's step; the .def export."""
import os
import re
import sys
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


if __name__ == '__main__':
    unittest.main()
