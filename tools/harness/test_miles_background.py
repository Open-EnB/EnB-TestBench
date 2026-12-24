"""AIL_background's count (mss32log.c) and its note (detrun.py). The proxy is built with the local MSVC x86 over a
stub mss32r.dll and called by a stand-in exe: no game files, no Miles, no sound."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import detrun  # noqa: E402
import e2e  # noqa: E402
import test_aslr_rebase  # noqa: E402

VCVARS = test_aslr_rebase._find_vcvars32()

# AIL_background answers 1 on the calls ENB_STUB_NONZERO names (a mask: bit k for the k-th call), else 0
STUB = r'''
#include <windows.h>
#include <stdlib.h>
#pragma comment(linker, "/export:_AIL_background@0=_stub_background@0")
#pragma comment(linker, "/export:_AIL_startup@0=_stub_startup@0")
static int calls;
long __stdcall stub_startup(void) { return 1; }
long __stdcall stub_background(void)
{
    char v[32];
    int k = calls++;
    if (!GetEnvironmentVariableA("ENB_STUB_NONZERO", v, sizeof(v)))
        return 0;
    return (k < 32 && (strtoul(v, 0, 0) >> k & 1)) ? 7 : 0;
}
'''

# a DLL beside the exe (as Miles' providers are): its call is not the exe's
OTHER = r'''
typedef long (__stdcall *T)(void);
__declspec(dllexport) long call_it(T f) { volatile long r = f(); return r; }
'''

# argv[1]: the number of AIL_background calls; argv[2] given: made by other.dll; the process then kills itself, as the harness ends a client
HOST = r'''
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
typedef long (__stdcall *T)(void);
int main(int argc, char **argv)
{
    HMODULE m = LoadLibraryA("Mss32.dll"), o = argc > 2 ? LoadLibraryA("other.dll") : 0;
    long (*by_other)(T) = o ? (long (*)(T))GetProcAddress(o, "call_it") : 0;
    int k, n = atoi(argv[1]);
    if (!m || (argc > 2 && !by_other))
        return 2;
    ((T)GetProcAddress(m, "_AIL_startup@0"))();
    for (k = 0; k < n; k++) {
        {
            T bg = (T)GetProcAddress(m, "_AIL_background@0");
            long r;
            SetLastError(1234);
            r = by_other ? by_other(bg) : bg();
            DWORD err = GetLastError();         /* read after the call, not as a printf argument beside it */
            printf("%ld%s ", r, err == 1234 ? "" : "!");
        }
    }
    fflush(stdout);
    TerminateProcess(GetCurrentProcess(), 0);
    return 0;
}
'''


@unittest.skipUnless(VCVARS, 'no MSVC x86 (vcvars32.bat)')
class Proxy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        for name, text in (('stub.c', STUB), ('other.c', OTHER), ('host.c', HOST)):
            with open(os.path.join(cls.dir, name), 'w') as f:
                f.write(text)
        shutil.copy(os.path.join(HERE, 'mss32log.c'), cls.dir)
        with open(os.path.join(cls.dir, 'build.bat'), 'w', newline='\r\n') as f:
            f.write(f'@call "{VCVARS}" >nul\n@cd /d "{cls.dir}"\n'
                    '@cl /nologo /MT /O2 /LD stub.c /Fe:mss32r.dll || exit /b 1\n'
                    '@cl /nologo /MT /O2 /LD other.c || exit /b 1\n'
                    '@cl /nologo /MT /O2 /LD mss32log.c /Fe:Mss32.dll /link user32.lib || exit /b 1\n'
                    '@cl /nologo /MT host.c || exit /b 1\n')
        r = subprocess.run(['cmd', '/c', os.path.join(cls.dir, 'build.bat')], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f'MSVC build failed:\n{r.stdout}\n{r.stderr}')

    def run_host(self, calls, nonzero=0, clock='virtual', by_dll=False, passive=False):
        """-> (the answers the caller got, the count file's text or None, the audio log's events)."""
        count, log = os.path.join(self.dir, 'bg.txt'), os.path.join(self.dir, 'audio.jsonl')
        for p in (count, log):
            if os.path.exists(p):
                os.remove(p)
        env = dict(os.environ, MSS32BACKGROUND_FILE=count, MSS32LOG_FILE=log, ENB_STUB_NONZERO=str(nonzero))
        env.pop('D3D8SHOT_CLOCK', None)
        for k in ('MSS32GUARD_FILE', 'MSS32LOG_PASSIVE', 'MSS32OBSERVER_FILE'):
            env.pop(k, None)
        if passive:
            del env['MSS32LOG_FILE']
            env.update(MSS32LOG_PASSIVE='1', MSS32OBSERVER_FILE=log)
        if clock:
            env['D3D8SHOT_CLOCK'] = clock
        r = subprocess.run([os.path.join(self.dir, 'host.exe'), str(calls)] + ['dll'] * by_dll, cwd=self.dir, env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = None
        if os.path.exists(count):
            with open(count) as f:
                text = f.read()
        with open(log) as f:
            events = [json.loads(line)['ev'] for line in f]
        return r.stdout.split(), text, events

    def test_counted_under_the_virtual_clock_and_kept_over_a_kill(self):
        got, text, events = self.run_host(5, nonzero=0b01010)
        self.assertEqual(got, self.answers([0, 7, 0, 7, 0]))
        self.assertEqual(text, 'calls=5 nonzero=2 given=0 frames=-1,-1\n')        # no d3d8: no frame
        self.assertEqual(events, ['log', 'startup'])                       # nothing of it in the audio log

    def test_only_the_first_ten_frames(self):
        got, text, _ = self.run_host(13, nonzero=0x1FFF)
        self.assertEqual(text, 'calls=13 nonzero=13 given=0 frames=' + ','.join(['-1'] * 10) + '\n')

    def test_no_call_still_says_measured(self):
        self.assertEqual(self.run_host(0)[1], 'calls=0 nonzero=0 given=0 frames=\n')

    def test_real_clock_forwards_and_counts_nothing(self):
        got, text, events = self.run_host(2, nonzero=0b11, clock=None)
        self.assertEqual((got, text, events), (['7', '7'], None, ['log', 'startup']))

    def test_another_dll_gets_miles_answer_and_is_not_counted(self):
        got, text, _ = self.run_host(2, nonzero=0b11, by_dll=True)
        self.assertEqual((got, text), (['7', '7'], 'calls=0 nonzero=0 given=0 frames=\n'))

    def test_passive_forwards_under_the_virtual_clock_and_counts_nothing(self):
        got, text, _ = self.run_host(2, nonzero=0b11, passive=True)
        self.assertEqual((got, text), (['7', '7'], None))

    def answers(self, real):
        """What the exe gets under the virtual clock: 0, whatever Miles answered (and that is what is counted)."""
        return ['0'] * len(real)


class FrameBound(unittest.TestCase):
    """A write past BgFrames' ten entries lands in the next statics and shows in no output (the print loop is bounded
    on its own), so the bound of the write is read from the source."""

    def test_every_write_is_inside_the_bound(self):
        with open(os.path.join(HERE, 'mss32log.c'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('static long BgFrames[BG_FIRST];', src)
        writes = [m.start() for m in re.finditer(r'BgFrames\[[^\]]*\]\s*=[^=]', src)]
        self.assertEqual(len(writes), 1)
        guarded = re.search(r'if \(BgNonzero < BG_FIRST\) \{[^{}]*BgFrames\[BgNonzero\] =[^{}]*\}', src)
        self.assertTrue(guarded and guarded.start() < writes[0] < guarded.end(), 'BgFrames written without the bound')


class Note(unittest.TestCase):
    def test_counts_summed_printed_and_never_a_verdict(self):
        with tempfile.TemporaryDirectory() as run:
            self.assertIsNone(detrun.run_background(run))
            self.assertIn('not measured', detrun.background_line('r', None))
            for k, line in enumerate(('calls=3 nonzero=1 given=0 frames=40\n', 'calls=2 nonzero=0 given=0 frames=\n')):
                os.mkdir(os.path.join(run, f's{k}'))
                with open(os.path.join(run, f's{k}', e2e.MILES_BACKGROUND_LOG), 'w') as f:
                    f.write(line)
            got = detrun.run_background(run)
            self.assertEqual(got, (5, 1, [40], 0))
            self.assertEqual(detrun.background_line('r', got),
                             'detrun: r: AIL_background: 5 call(s), 1 non-zero (first at frames 40); '
                             'the exe was given 0')
            self.assertEqual(detrun.background_note('r', got, True), 'r:1/5')
            with open(os.path.join(run, 's1', e2e.MILES_BACKGROUND_LOG), 'w') as f:
                f.write('calls=2 nonzero=0 frames=\n')          # one session with a proxy that forwards
            old = detrun.run_background(run)
            self.assertEqual(old, (5, 1, [40], None))
            self.assertIn('C-AUD-8 not met', detrun.background_line('r', old))
            self.assertEqual(detrun.background_note('r', old, True), 'r:1/5:forwarded')
            health = detrun.run_health(run)
            self.assertEqual([v for k, v in health.items() if k != 'sessions' and v], [])
        line = detrun.res_summary([('a', 'ours-1 vs ours-2', 'SAME', '')], 0, {'ours-1': 0}, [], 'o',
                                  background=['ours-1:1/5'])
        self.assertEqual(line, 'RES PASS 1/1 exit=0 fail=[] run=o background=ours-1:1/5')

    def test_what_the_res_line_notes(self):
        note = detrun.background_note
        self.assertEqual(note('r', None, True), 'r:not-measured')
        self.assertIsNone(note('r', None, False))                 # a native client loads no proxy
        self.assertIsNone(note('r', (5, 0, [], 0), True))
        self.assertIsNone(note('r', (0, 0, [], None), True))
        self.assertEqual(note('r', (5, 0, [], None), True), 'r:0/5:forwarded')
        self.assertEqual(note('r', (5, 2, [1, 2], 2), True), 'r:2/5:forwarded')

    def test_the_session_env(self):
        env = {'MSS32BACKGROUND_FILE': 'stale', 'MSS32GUARD_FILE': 'stale'}
        e2e.miles_env(env, 'out', False)
        self.assertEqual(env, {})
        e2e.miles_env(env, 'out', True)
        self.assertEqual(env, {'MSS32GUARD_FILE': os.path.join('out', e2e.MILES_GUARD_LOG),
                               'MSS32BACKGROUND_FILE': os.path.join('out', e2e.MILES_BACKGROUND_LOG)})


if __name__ == '__main__':
    unittest.main()
