"""d3d8shot.c's safety patch (D69), checked at the source (the DLL is built by run_reference.py build on a VC6 VM):
the exe's and authlogin.dll's user32 imports of the dialog and message box functions go to logging stand-ins."""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class ShimSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = open(os.path.join(HERE, 'd3d8shot.c'), encoding='latin1').read().replace('\r\n', '\n')

    def fn(self, head):
        i = self.src.index(head)
        return self.src[i:self.src.index('\n}', i)]

    def test_stand_ins_answer_idok_and_log(self):
        for name in ('MessageBoxA', 'MessageBoxW', 'MessageBoxExA', 'MessageBoxIndirectA'):
            body = self.fn(f'static int WINAPI Safe_{name}(')
            self.assertIn(f'"{name}"', body)
            self.assertIn('return IDOK;', body)
            self.assertIn('Safe_Box_Log(', body)
        log = self.fn('static void Safe_Box_Log(')
        for part in ('caption', 'text', 'type 0x%X', 'from %s', 'Safe_Caller('):
            self.assertIn(part, log)

    def test_every_import_is_patched(self):
        body = self.fn('static int Safety_Patch_Module(')
        for name in ('DialogBoxParamA', 'MessageBoxA', 'MessageBoxW', 'MessageBoxExA', 'MessageBoxIndirectA'):
            self.assertIn(f'!strcmp(n, "{name}")', body)
            self.assertIn(f'Safe_{name}', body)
    def test_exe_walk_patches_only_the_original_two(self):
        body = self.fn('static int Safety_Patch_Module(')
        for name in ('DialogBoxParamA', 'MessageBoxA'):
            self.assertIn(f'if (!strcmp(n, "{name}"))' if name[0] == 'D' else f'else if (!strcmp(n, "{name}"))', body)
        for name in ('MessageBoxW', 'MessageBoxExA', 'MessageBoxIndirectA'):
            self.assertIn(f'extra && !strcmp(n, "{name}")', body)
            self.assertNotIn(f'else if (!strcmp(n, "{name}"))', body)
        self.assertIn('Safety_Patch_Module(base, 0)', self.fn('static void Hook_Safety(void)'))

    def test_wide_and_resource_text(self):
        w = self.fn('static const char *Safe_Wide(')
        self.assertIn('CP_UTF8', w)
        self.assertNotIn('CP_ACP', self.src[self.src.index('Safe_Wide('):][:1500])
        self.assertIn('(truncated)', w)
        self.assertIn('(text not convertible, %d wide chars)', w)
        r = self.fn('static const char *Safe_Res(')
        self.assertIn('LoadStringA(inst, id,', r)
        self.assertIn('(resource %lu)', r)

    def test_init_line_counts(self):
        a = self.fn('static void Safety_Auth_Patch(void)\n{')
        self.assertIn('none of its imports patched', a)
        self.assertIn('%d of its user32 imports patched (%s)', a)

    def test_exe_and_authlogin_by_the_same_loop(self):
        hook = self.fn('static void Hook_Safety(void)')
        self.assertIn('Safety_Patch_Module(base, 0)', hook)
        self.assertLess(hook.index('D3D8SHOT_DIALOGS'), hook.index('Safety_Patch_Module(base, 0)'))
        auth = self.fn('static void Safety_Auth_Patch(void)\n{')
        self.assertIn('GetModuleHandleA("authlogin.dll")', auth)
        self.assertIn('Safety_Patch_Module((unsigned char *)auth, 1)', auth)
        self.assertIn('safety: authlogin.dll', auth)
        self.assertIn('LoadLibrary', self.src[self.src.index('authlogin.dll (the sign-in'):][:600])

    def test_off_switch_and_init_log(self):
        self.assertIn('D3D8SHOT_DIALOGS', self.fn('static void Hook_Safety(void)'))
        self.assertIn('Safety_Auth_Patch();', self.fn('static void Init(void)'))


if __name__ == '__main__':
    unittest.main()
