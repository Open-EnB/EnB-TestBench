"""d3d8shot.c's D3D8Shot_Event export, checked at the source (the DLL is built by run_reference.py build on a VC6 VM,
not here): the function is there with its C signature, goes through Log() after the log-open check, filters on the
two C-EVT-6 prefixes, bounds the line, and the .def exports it by its plain name."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_reference  # noqa: E402


def body(src, signature):
    """The text of the function after SIGNATURE, to its closing brace at column 0."""
    i = src.index(signature)
    j = src.index('\n}', i)
    return src[i:j]


class ShimEvent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = open(os.path.join(HERE, 'd3d8shot.c'), encoding='latin1').read().replace('\r\n', '\n')
        cls.fn = body(cls.src, 'void __cdecl D3D8Shot_Event(const char *line)\n{')

    def test_defined_once_with_the_c_signature(self):
        self.assertEqual(self.src.count('void __cdecl D3D8Shot_Event(const char *line)\n{'), 1)
        self.assertNotIn('static void __cdecl D3D8Shot_Event', self.src)

    def test_nothing_before_the_log_is_open(self):
        first = self.fn.index('if (!LogFile) return;')
        self.assertLess(first, self.fn.index('Log('))

    def test_prefix_filter(self):
        self.assertIn('{"load: ", "write: "}', self.fn)
        self.assertIn('D3D8Shot_Event: refused (NULL line)', self.fn)
        self.assertIn('D3D8Shot_Event: refused (not ', self.fn)

    def test_bounded_and_one_line(self):
        self.assertRegex(self.src, r'#define EVENT_MAX 1024\b')
        self.assertIn('char buf[EVENT_MAX + 1];', self.fn)
        self.assertIn('(truncated)', self.fn)
        self.assertIn("line[n - 1] == '\\r' || line[n - 1] == '\\n'", self.fn)
        self.assertIn('if (n > EVENT_MAX)', self.fn)

    def test_logged_through_log_only(self):
        # Log() takes LogLock and writes the stamps file; a direct write would skip both
        self.assertNotRegex(self.fn, r'\b(fprintf|fputs|fwrite)\s*\(')
        self.assertNotIn('EnterCriticalSection', self.fn)
        self.assertRegex(self.fn, r'\bLog\("%s%s\\n", buf')

    def test_exported_by_plain_name(self):
        exports = [x.strip() for x in run_reference.DEF.split('\r\n')[2:] if x.strip()]
        self.assertIn('D3D8Shot_Event', exports)      # __cdecl: LINK adds the underscore itself
        self.assertIn('Direct3DCreate8=_Direct3DCreate8@4', exports)
        self.assertIn('D3d8shot_Frame=_D3d8shot_Frame@0', exports)

    def test_documented_in_the_header(self):
        header = self.src[:self.src.index('*/')]
        self.assertTrue(re.search(r'GetProcAddress\(GetModuleHandleA\("d3d8\.dll"\), "D3D8Shot_Event"\)', header))


if __name__ == '__main__':
    unittest.main()
