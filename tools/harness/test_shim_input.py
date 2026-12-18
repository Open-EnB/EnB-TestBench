"""d3d8shot.c's virtual input window, checked at the source (the DLL is built by run_reference.py build): the window
the harness posts to is known from CreateDevice, before the first frame, so the cursor the program sees before the
first input is the window's client (0, 0), not the host's screen origin less the window's host position (C-INP-5,
C-HST), and GetForegroundWindow / GetActiveWindow answer the window from the start (C-INP-7). In_Take still follows
the posted messages' window; the cursor diagnostic (D3D8SHOT_CURSORLOG) never writes the event log."""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def body(src, signature):
    """The function that starts at SIGNATURE, to its own closing brace (braces counted; a one-line function too).
    The proxy's input functions have no brace inside a string or a comment."""
    i = src.index(signature)
    j = src.index('{', i)
    depth = 0
    for k in range(j, len(src)):
        if src[k] == '{':
            depth += 1
        elif src[k] == '}':
            depth -= 1
            if depth == 0:
                return src[i:k + 1]
    raise ValueError(f'{signature}: no closing brace')


def read(name):
    with open(os.path.join(HERE, name), encoding='latin1') as f:
        return f.read().replace('\r\n', '\n')


class ShimInputWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = read('d3d8shot.c')
        cls.create = body(cls.src, 'static HRESULT STDMETHODCALLTYPE Hook_Create_Device(')
        cls.device = body(cls.src, 'static void In_Device(HWND wnd)\n{')
        cls.take = body(cls.src, 'static void In_Take(LPMSG msg)\n{')
        cls.hook = body(cls.src, 'static void Hook_Input(void)\n{')
        cls.trace = body(cls.src, 'static void In_Trace_Cursor(const POINT *p)\n{')
        cls.close = body(cls.src, 'static void In_Close(int exiting)\n{')
        cls.env = body(cls.src, 'static int In_Env(const char *name, char *v, DWORD size)\n{')

    def test_body_stops_at_the_function(self):
        one = body(self.src, 'static HWND WINAPI In_GetForegroundWindow(void)')
        self.assertTrue(one.endswith('return In_Window; }'))
        self.assertNotIn('In_GetActiveWindow', one)

    def test_set_at_create_device(self):
        call = 'In_Device(wnd ? wnd : params ? (HWND)((DWORD *)params)[6] : NULL);'
        self.assertIn(call, self.create)
        # after the real call succeeded, before CreateDevice returns (the first Present comes later)
        self.assertLess(self.create.index('if (SUCCEEDED(hr) && device && *device)'), self.create.index(call))
        self.assertLess(self.src.index('static void In_Device(HWND wnd);'),
                        self.src.index('static HRESULT STDMETHODCALLTYPE Hook_Create_Device('))

    def test_the_top_level_window_under_virtual_input(self):
        self.assertIn('if (!In_On || !wnd || !In_Lock_Ready) return;', self.device)
        self.assertIn('ancestor(wnd, 2 /* GA_ROOT */)', self.device)
        self.assertIn('In_On = !guard;', self.hook)         # not under the cursor guard alone

    def test_device_decision_under_the_lock(self):
        lock = self.device.index('EnterCriticalSection(&In_Lock);')
        cond = self.device.index('if (In_Window != root && (!In_Window || !IsWindow(In_Window) || In_From_Device)) {')
        set_ = self.device.index('In_Window = root;')
        self.assertLess(lock, cond)
        self.assertLess(cond, set_)
        self.assertLess(set_, self.device.index('LeaveCriticalSection(&In_Lock);'))
        self.assertIn('In_From_Device = 1;', self.device)
        # the log line only inside the decision: a same-window re-create is silent
        log = self.device.index('Log("input: window %p (the device\'s%s)\\n", root, In_Taken ? "" : ", before any input");')
        self.assertLess(cond, log)
        self.assertEqual(self.device.count('Log('), 1)

    def test_lock_initialised_at_init(self):
        # in DllMain's DLL_PROCESS_ATTACH, before any program thread can reach a hook, not lazily in Init()
        self.assertNotIn('InitializeCriticalSection(&In_Lock)', self.hook)
        attach = self.src.index('if (reason == DLL_PROCESS_ATTACH) {')
        init = self.src.index('InitializeCriticalSection(&In_Lock);')
        self.assertLess(attach, init)
        self.assertLess(init, self.src.index('In_Lock_Ready = 1;', init))
        self.assertLess(init, self.src.index('Hook_Safety();', attach))
        self.assertLess(self.src.index('\tHook_Input();'), self.src.index('\tHook_Desktop();'))

    def test_in_take_still_follows_the_posted_window(self):
        self.assertIn('if (In_Window != msg->hwnd) Log("input: window %p\\n", msg->hwnd);', self.take)
        lock = self.take.index('EnterCriticalSection(&In_Lock);')
        self.assertLess(lock, self.take.index('In_Window = msg->hwnd;'))
        self.assertLess(self.take.index('In_From_Device = 0;'), self.take.index('LeaveCriticalSection(&In_Lock);'))
        self.assertIn('In_Taken = 1;', self.take)

    def test_cursor_and_active_answers_use_the_window(self):
        self.assertIn('static void In_Screen(POINT *p) { *p = In_Cursor; if (In_Window) ClientToScreen(In_Window, p); }',
                      self.src)
        for name in ('In_GetForegroundWindow', 'In_GetActiveWindow'):
            fn = body(self.src, f'static HWND WINAPI {name}(void)')
            self.assertTrue(fn.endswith('return In_Window; }'), name)
        self.assertIn('In_Screen(&p);', body(self.src, 'static DWORD WINAPI In_GetMessagePos(void)'))
        setpos = body(self.src, 'static BOOL WINAPI In_SetCursorPos(int x, int y)')
        self.assertLess(setpos.index('if (In_Window) ScreenToClient(In_Window, &p);'), setpos.index('In_Cursor = p;'))
        getpos = body(self.src, 'static BOOL WINAPI In_GetCursorPos(LPPOINT p)')
        self.assertLess(getpos.index('In_Screen(p);'), getpos.index('In_Trace_Cursor(p);'))

    def test_env_lengths_checked(self):
        self.assertIn('DWORD got = GetEnvironmentVariableA(name, v, size);', self.env)
        self.assertIn('if (got >= size) Log("input: %s refused', self.env)
        self.assertIn('if (!got || got >= size) { v[0] = 0; return 0; }', self.env)
        self.assertNotIn('GetEnvironmentVariableA', self.hook)        # every variable through In_Env
        for name in ('D3D8SHOT_INPUT"', 'D3D8SHOT_CURSOR"', 'D3D8SHOT_INPUT_TAG"'):
            self.assertIn(f'In_Env("{name}', self.hook)
        self.assertIn('if (In_On && In_Env("D3D8SHOT_CURSORLOG", v, sizeof(v))) In_Trace = atoi(v);', self.hook)

    def test_cursor_diagnostic_off_the_event_log(self):
        self.assertIn('cursor.txt', self.trace)
        self.assertNotIn('Log(', self.trace)
        self.assertNotIn('Log(', self.close)

    def test_cursor_trace_one_handle_under_the_lock(self):
        lock = self.trace.index('EnterCriticalSection(&In_Lock);')
        self.assertLess(lock, self.trace.index('In_Trace--;'))
        self.assertLess(lock, self.trace.index('if (!In_Trace_File) {'))
        self.assertEqual(self.trace.count('fopen('), 1)
        self.assertIn('if (In_Trace <= 0) goto out;', self.trace)       # re-checked under the lock
        self.assertIn('w = In_Window ? In_Window : In_Device_Window;', self.trace)
        # closed when the count is used up, and at detach
        self.assertLess(self.trace.index('fflush(In_Trace_File);'),
                        self.trace.index('if (In_Trace == 0) { fclose(In_Trace_File); In_Trace_File = NULL; }'))
        self.assertTrue(self.trace.rstrip('}').rstrip().endswith('LeaveCriticalSection(&In_Lock);'))
        self.assertIn('if (In_Trace_File) { fclose(In_Trace_File); In_Trace_File = NULL; }', self.close)
        self.assertIn('if (reason == DLL_PROCESS_DETACH) In_Close(reserved != NULL);', self.src)
        # at process exit the lock may be held by a thread that is gone: no EnterCriticalSection then
        self.assertLess(self.close.index('if (exiting) return;'), self.close.index('EnterCriticalSection(&In_Lock);'))


if __name__ == '__main__':
    unittest.main()
