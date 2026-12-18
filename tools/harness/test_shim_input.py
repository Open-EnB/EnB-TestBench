"""d3d8shot.c's virtual input window, checked at the source (the DLL is built by run_reference.py build): the window
the harness posts to is known from CreateDevice, before the first frame, so the cursor the program sees before the
first input is the window's client (0, 0), not the host's screen origin less the window's host position (C-INP-5,
C-HST), and GetForegroundWindow / GetActiveWindow answer the window from the start (C-INP-7). In_Take still follows
the posted messages' window; the cursor diagnostic (D3D8SHOT_CURSORLOG) never writes the event log."""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def body(src, signature):
    """The text of the function after SIGNATURE, to its closing brace at column 0."""
    i = src.index(signature)
    j = src.index('\n}', i)
    return src[i:j]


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

    def test_set_at_create_device(self):
        call = 'In_Device(wnd ? wnd : params ? (HWND)((DWORD *)params)[6] : NULL);'
        self.assertIn(call, self.create)
        # after the real call succeeded, before CreateDevice returns (the first Present comes later)
        self.assertLess(self.create.index('if (SUCCEEDED(hr) && device && *device)'), self.create.index(call))
        self.assertLess(self.src.index('static void In_Device(HWND wnd);'),
                        self.src.index('static HRESULT STDMETHODCALLTYPE Hook_Create_Device('))

    def test_the_top_level_window_once_under_virtual_input(self):
        self.assertIn('if (!In_On || !wnd) return;', self.device)
        self.assertIn('ancestor(wnd, 2 /* GA_ROOT */)', self.device)
        keep = self.device.index('if (In_Window) return;')
        self.assertLess(keep, self.device.index('In_Window = In_Device_Window;'))
        self.assertIn('Log("input: window %p (the device\'s, before any input)\\n", In_Window);', self.device)
        self.assertIn('In_On = !guard;', self.hook)         # not under the cursor guard alone

    def test_in_take_still_follows_the_posted_window(self):
        self.assertIn('if (In_Window != msg->hwnd) Log("input: window %p\\n", msg->hwnd);', self.take)
        self.assertIn('In_Window = msg->hwnd;', self.take)

    def test_cursor_and_active_answers_use_the_window(self):
        self.assertIn('static void In_Screen(POINT *p) { *p = In_Cursor; if (In_Window) ClientToScreen(In_Window, p); }',
                      self.src)
        self.assertIn('return In_Window; }', body(self.src, 'static HWND WINAPI In_GetForegroundWindow(void)'))

    def test_cursor_diagnostic_off_the_event_log(self):
        self.assertIn('In_Trace = atoi(v);', self.hook)
        self.assertIn('cursor.txt', self.trace)
        self.assertNotIn('Log(', self.trace)
        self.assertIn('if (In_Trace <= 0) return;', self.trace)


if __name__ == '__main__':
    unittest.main()
