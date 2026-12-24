"""The movie oracle's proxy and log (test-plan C16): movielog's reader and comparisons, the generated export block,
clientrun's use_movie_log, the builds identity and the opt-in, on synthetic data; and, with an MSVC x86 compiler, the
proxy itself over a stand-in binkw32.dll of ours. No game files."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import builds       # noqa: E402
import clientrun    # noqa: E402
import movielog     # noqa: E402


def events(*items, missing=0):
    """A log: the header, then (f, ev, fields) items."""
    out = [{'i': 0, 'ev': 'log', 'name': 'binkw32log', 'version': 1, 'exports': 82, 'missing': missing}]
    for k, (f, ev, kw) in enumerate(items, 1):
        out.append(dict({'i': k, 'f': f, 'ev': ev}, **kw))
    return out


OPENED = {'file': 'eb_sizzle.bik', 'flags': 0, 'ok': 1, 'w': 4, 'h': 2, 'frames': 3, 'rate': 15, 'rate_div': 1,
          'size': 100}


def copy(n, h, **kw):
    return dict({'n': n, 'ret': 0, 'flags': 0x7000000A, 'x': 0, 'y': 0, 'pitch': 8, 'rows': 2, 'hash': h}, **kw)


def movie(hash2='bb', f2=9, waits=1, close=True, missing=0, second=None):
    items = [(4, 'open', OPENED)] + [(5, 'wait', {'n': 1, 'ret': 1})] * waits
    items += [(5, 'copy', copy(1, 'aa')), (5, 'next_frame', {'n': 1}),
              (f2, 'copy', second or copy(2, hash2))]
    if close:
        items.append((f2 + 1, 'close', {'n': 2}))
    return events(*items, missing=missing)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, name, evs, tail='\n', end=None):
        """A log NAME in the folder of the same name, with a result of frame_end END when given."""
        folder = os.path.join(self.tmp, name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'movie.jsonl'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(e if isinstance(e, str) else json.dumps(e) for e in evs) + tail)
        if end is not None:
            with open(os.path.join(folder, 'result-_det_idle.json'), 'w') as f:
                json.dump({'frame_end': end}, f)
        return folder

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = movielog.main(list(argv))
        return code, out.getvalue()


class Compare(Files):
    def test_same(self):
        code, out = self.run_main('compare', self.write('a', movie()), self.write('b', movie()))
        self.assertEqual(code, 0, out)
        self.assertIn('copies=2 movie_frames=2 pixels=exact', out)
        self.assertNotIn('no close', out)

    def test_a_frame_one_present_later_is_a_diff(self):
        for cross in ((), ('--cross-decoder',)):
            code, out = self.run_main('compare', self.write('a', movie()), self.write('b', movie(f2=10)), *cross)
            self.assertEqual(code, 1, out)

    def test_pixels_differ_only_for_one_decoder(self):
        a, b = self.write('a', movie()), self.write('b', movie(hash2='cc'))
        self.assertEqual(self.run_main('compare', a, b)[0], 1)
        code, out = self.run_main('compare', a, b, '--cross-decoder')
        self.assertEqual(code, 0, out)
        self.assertIn('pixels=NOT COMPARED', out)

    def test_an_extra_wait_differs(self):
        self.assertEqual(self.run_main('compare', self.write('a', movie()), self.write('b', movie(waits=2)))[0], 1)

    def refused(self, evs, why, tail='\n'):
        """The same broken log on both sides is NOT COMPARABLE, for the reason WHY."""
        code, out = self.run_main('compare', self.write('a', evs, tail), self.write('b', evs, tail))
        self.assertEqual(code, 2, out)
        self.assertIn(why, out)

    def test_a_cut_last_line(self):
        self.refused(movie(), 'the last line is cut', tail='')

    def test_a_lost_line(self):
        evs = movie()
        del evs[2]
        self.refused(evs, 'lines lost')

    def test_no_client_frame_or_a_boolean_one(self):
        for value in (None, True):
            evs = movie()
            evs[1]['f'] = value
            self.refused(evs, 'no client frame')

    def test_a_line_that_is_not_an_object(self):
        for line in ('5', '[1]', '"x"', 'null'):
            self.refused(movie() + [line], 'not a JSON object')

    def test_missing_exports_on_a_full_log(self):
        self.refused(movie(missing=1), 'missed 1 export')

    def test_a_copy_without_an_open(self):
        evs = movie()
        del evs[1]
        for k, e in enumerate(evs):
            e['i'] = k
        self.refused(evs, 'no movie open')

    def test_nothing_compared(self):
        self.refused(events(), 'no movie opened')
        self.refused(events((4, 'open', OPENED), (5, 'close', {'n': 1})), 'no frame copied')

    def test_a_copy_without_a_hash(self):
        self.refused(movie(hash2=None), 'without a pixel hash')

    def test_no_close_and_no_harness_end(self):
        self.refused(movie(close=False), 'no harness end frame')

    def test_no_close_up_to_the_harness_end(self):
        a = self.write('a', movie(close=False), end=9)
        b = self.write('b', movie(close=False), end=9)
        code, out = self.run_main('compare', a, b)
        self.assertEqual(code, 0, out)
        self.assertIn('no close: compared to frame 9', out)
        self.assertIn('0 events after it not compared', out)
        # what lies after the common end is counted
        c = self.write('c', movie(close=False), end=5)
        code, out = self.run_main('compare', c, c)
        self.assertEqual(code, 0, out)
        self.assertIn('compared to frame 5', out)
        self.assertIn('2 events after it not compared', out)
        d = self.write('d', movie(close=False, hash2='cc'), end=9)
        self.assertEqual(self.run_main('compare', a, d)[0], 1)

    def test_no_close_and_different_harness_ends(self):
        # a run that failed early is not cut to: neither against a longer unclosed run nor against a complete one
        a = self.write('a', movie(close=False), end=5)
        for name, close in (('b', False), ('c', True)):
            b = self.write(name, movie(close=close), end=9)
            for pair in ((a, b), (b, a)):
                code, out = self.run_main('compare', *pair)
                self.assertEqual(code, 2, out)
                self.assertIn('different frames', out)

    def test_no_close_and_a_result_without_an_end(self):
        for end in (None, True):
            a = self.write('a', movie(close=False), end=5)
            with open(os.path.join(a, 'result-second.json'), 'w') as f:
                json.dump({'passed': False, 'frame_end': end}, f)
            code, out = self.run_main('compare', a, a)
            self.assertEqual(code, 2, out)
            self.assertIn('no harness end frame', out)

    def test_an_event_after_the_close_in_one_log(self):
        a, b = self.write('a', movie()), self.write('b', movie() + [{**movie()[-1], 'i': len(movie()), 'f': 11, 'n': 0}])
        code, out = self.run_main('compare', a, b)
        self.assertEqual(code, 1, out)          # and the stray close does not make the log an unclosed one

    def test_no_close_and_a_log_that_stops_before_the_end(self):
        a = self.write('a', movie(close=False), end=20)
        code, out = self.run_main('compare', a, a)
        self.assertEqual(code, 2, out)
        self.assertIn('cut', out)


MANIFEST = {'file': 'EB_Sizzle.bik', 'width': 4, 'height': 2, 'frame_count': 3,
            'frames': [{'n': 1, 'rgb565': 'aa'}, {'n': 2, 'rgb565': 'bb'}, {'n': 3, 'rgb565': 'dd'}]}


class Check(Files):
    def run_check(self, evs, manifest=MANIFEST):
        path = os.path.join(self.tmp, 'm.json')
        with open(path, 'w') as f:
            json.dump(manifest, f)
        return self.run_main('check', self.write('a', evs), path)

    def one(self, why, code=2, manifest=MANIFEST, **kw):
        got, out = self.run_check(movie(second=copy(2, 'bb', **kw)), manifest)
        self.assertEqual(got, code, out)
        self.assertIn(why, out)

    def test_same(self):
        code, out = self.run_check(movie())
        self.assertEqual(code, 0, out)

    def test_another_hash(self):
        self.assertEqual(self.run_check(movie(hash2='cc'))[0], 1)

    def test_not_565(self):
        self.one('not an unscaled 565', flags=0x70000009)

    def test_scaled(self):
        self.one('not an unscaled 565', flags=0x1000000A)

    def test_a_failed_copy(self):
        self.one('answered 1', ret=1)

    def test_partial_rows(self):
        self.one('not a whole frame', rows=1)

    def test_offsets(self):
        self.one('not a whole frame', x=1)
        self.one('not a whole frame', y=1)

    def test_pitch(self):
        self.one('not a whole frame', pitch=0)
        self.one('not a whole frame', pitch=-8)

    def test_null_hash_against_an_absent_manifest_frame(self):
        m = dict(MANIFEST, frames=MANIFEST['frames'][:1])
        self.one('no pixel hash', manifest=m, hash=None)
        m = dict(MANIFEST, frames=[MANIFEST['frames'][0], {'n': 2, 'rgb565': None}])
        self.one('no pixel hash', manifest=m, hash=None)

    def test_a_manifest_frame_without_a_hash(self):
        self.one('has no 565 hash', manifest=dict(MANIFEST, frames=[MANIFEST['frames'][0], {'n': 2}]))

    def test_a_hashed_frame_the_manifest_lacks(self):
        self.one('MOVIE DIFF', code=1, manifest=dict(MANIFEST, frames=MANIFEST['frames'][:1]))

    def test_another_movie(self):
        self.assertEqual(self.run_check(movie(), dict(MANIFEST, frame_count=4))[0], 2)

    def test_not_a_manifest(self):
        self.assertEqual(self.run_check(movie(), [1])[0], 2)


class Generated(unittest.TestCase):
    def test_the_nine_imports_are_written_out_and_every_export_is_in_the_table(self):
        with open(movielog.SRC, encoding='utf-8') as f:
            text = f.read()
        block = text[text.index('GENERATED-BEGIN'):text.index('GENERATED-END')]
        table = [line.split('"')[1] for line in block.splitlines() if line.startswith('    {"')]
        self.assertEqual(len(table), 82)
        logged = movielog.logged_names(text)
        # what retail's and the transitional client's import tables name (test-plan C16)
        for name in ('BinkOpen', 'BinkClose', 'BinkWait', 'BinkDoFrame', 'BinkNextFrame', 'BinkCopyToBuffer',
                     'BinkSetSoundSystem', 'BinkSetVolume'):
            self.assertIn(name, logged)
        self.assertIn('_BinkOpenDirectSound@4', table)
        self.assertEqual(block.replace('\r', '').rstrip('/* \n'),
                         movielog.generated_block(table, logged)[3:].split('GENERATED-END')[0].rstrip('/* \n'))


class Placement(Files):
    def setUp(self):
        super().setUp()
        self.rel = os.path.join(self.tmp, 'inst', 'release')
        self.source = os.path.join(self.tmp, 'release')
        self.proxy = os.path.join(self.tmp, 'proxy.dll')
        os.makedirs(self.rel)
        os.makedirs(self.source)
        self.put(self.proxy, b'proxy')
        self.put(os.path.join(self.rel, 'binkw32.dll'), b'the game\'s')
        self.put(os.path.join(self.source, 'binkw32.dll'), b'the source\'s')
        self.inst = clientrun.Inst.__new__(clientrun.Inst)
        self.inst.name, self.inst.dir, self.inst.source = 'dr-1', self.rel, self.source
        p = mock.patch.object(clientrun, 'MOVIE_PROXY', self.proxy)
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def put(path, data):
        with open(path, 'wb') as f:
            f.write(data)

    def read(self, *p):
        with open(os.path.join(self.rel, *p), 'rb') as f:
            return f.read()

    def restored(self, data=b'the game\'s'):
        self.assertEqual(self.read('binkw32.dll'), data)
        self.assertFalse(os.path.exists(os.path.join(self.rel, 'binkw32real')))

    def test_use_and_unuse(self):
        env = {}
        self.inst.use_movie_log(env, 'movie.jsonl')
        self.assertEqual(env, {'BINKW32LOG_FILE': 'movie.jsonl'})
        self.assertEqual((self.read('binkw32.dll'), self.read('binkw32real', 'binkw32.dll')),
                         (b'proxy', b'the game\'s'))
        self.inst.unuse_movie_log()
        self.restored()
        self.inst.unuse_movie_log()                            # nothing to do
        self.restored()

    def test_a_leftover_of_another_proxy_build_keeps_the_real_one(self):
        self.inst.use_movie_log({}, 'x')
        self.put(self.proxy, b'proxy rebuilt')
        self.inst.use_movie_log({}, 'x')
        self.assertEqual(self.read('binkw32real', 'binkw32.dll'), b'the game\'s')
        self.inst.unuse_movie_log()
        self.restored()

    def test_the_folder_without_the_real_dll(self):
        os.makedirs(os.path.join(self.rel, 'binkw32real'))
        self.put(os.path.join(self.rel, 'binkw32.dll'), b'proxy')
        self.inst.unuse_movie_log()
        self.restored(b'the source\'s')

    def test_a_copy_that_does_not_arrive_is_an_error_and_keeps_the_real_one(self):
        self.inst.use_movie_log({}, 'x')
        with mock.patch.object(clientrun.shutil, 'copy2'):
            with self.assertRaises(OSError):
                self.inst.unuse_movie_log()
        self.assertTrue(os.path.isfile(os.path.join(self.rel, 'binkw32real', 'binkw32.dll')))

    def test_an_instance_only(self):
        self.inst.name = None
        with self.assertRaises(SystemExit):
            self.inst.use_movie_log({}, 'x')


class Outfiles(unittest.TestCase):
    def test_excluded_for_a_movie_run_only(self):
        import outfiles
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        rels = ('release/binkw32.dll', 'release/binkw32real/binkw32.dll')
        for rel in rels:
            path = os.path.join(tmp, *rel.split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as f:
                f.write(b'x')
        for movie_run in (False, True):
            os.makedirs(os.path.join(tmp, '.pristine'), exist_ok=True)
            with open(os.path.join(tmp, '.pristine', 'manifest.json'), 'w') as f:
                json.dump({'files': {}}, f)
            got = outfiles.collect(instance_base=tmp, movie=movie_run)
            listed = sorted(r['rel'].lower() for r in got['files'])
            self.assertEqual(listed, [] if movie_run else sorted(rels))


class OptIn(unittest.TestCase):
    def test_a_run_without_the_option_asks_for_no_movie_build(self):
        with mock.patch.object(builds, 'binkw32log', side_effect=AssertionError('asked')), \
                mock.patch.object(builds, 'd3d8', return_value={}), mock.patch.object(builds, 'mss32log', return_value={}), \
                mock.patch.object(builds, 'testserver', return_value={}):
            self.assertEqual(sorted(builds.all_builds()), ['d3d8', 'mss32log', 'testserver'])

    def test_detrun(self):
        import detrun
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('ENB_E2E_MOVIE', None)
            a = detrun.parse_args(['_det_idle', '--det', '--retail', '2', '--testserver', 'replay'])
            self.assertFalse(a.movie)
            self.assertNotIn('--movie', a.extra_e2e)
            for argv in (['--movie'], ['--', '--movie']):
                a = detrun.parse_args(['_det_idle', '--det', '--retail', '2', '--testserver', 'replay'] + argv)
                self.assertTrue(a.movie)
                self.assertEqual(a.extra_e2e.count('--movie'), 1)


# ------------------------------------------------------------------ the proxy itself

FAKE_REAL = r"""
#include <windows.h>
typedef struct { unsigned long Width, Height, Frames, FrameNum, LastFrameNum, FrameRate, FrameRateDiv, ReadError,
                 OpenFlags, BinkType, Size; } Bink;
static Bink B = { 4, 2, 3, 1, 0, 15, 1, 0, 0, 0, 123 };
static int Waits;
#define X __declspec(dllexport)
X Bink *__stdcall BinkOpen(const char *n, unsigned long f) { return &B; }
X void __stdcall BinkClose(Bink *b) {}
X long __stdcall BinkWait(Bink *b) { SetLastError(4321); return ++Waits & 1; }
X long __stdcall BinkDoFrame(Bink *b) { return 0; }
X void __stdcall BinkNextFrame(Bink *b) { b->FrameNum++; }
X long __stdcall BinkCopyToBuffer(Bink *b, unsigned char *d, long pitch, unsigned long h, unsigned long x,
                                  unsigned long y, unsigned long flags)
{
    unsigned long r, k;
    SetLastError(1234);
    if (flags & 0x00100000)
        return 1;
    for (r = 0; r < b->Height && r < h; r++)
        for (k = 0; k < b->Width * 2; k++)
            d[r * pitch + k] = (unsigned char)(b->FrameNum * 16 + r * 8 + k);
    return 0;
}
X void __stdcall BinkSetVolume(Bink *b, long v) {}
X long __stdcall BinkOpenDirectSound(unsigned long p) { return 0; }
static void *Got;
X long __stdcall BinkSetSoundSystem(void *open, unsigned long p) { Got = open; return 1; }
X int __stdcall GotOwn(void) { return Got == (void *)BinkOpenDirectSound; }
"""

HOST = r"""
#include <windows.h>
#include <stdio.h>
#include <string.h>
typedef struct { unsigned long w[11]; } Bink;
typedef long (WINAPI *CopyFn)(Bink *, void *, long, unsigned long, unsigned long, unsigned long, unsigned long);
static void *Slot;
static __declspec(naked) void Thunk(void) { __asm jmp dword ptr [Slot] }
#define GET(n) GetProcAddress(m, n)
int main(void)
{
    HMODULE m, d;
    Bink *b;
    unsigned char buf[32];
    int k;
    d = LoadLibraryA(".\\d3d8.dll");
    m = LoadLibraryA(".\\binkw32.dll");
    if (!m || !d) return 1;
    Slot = GET("_BinkOpenDirectSound@4");
    ((long (WINAPI *)(void *, unsigned long))GET("_BinkSetSoundSystem@8"))(Slot, 0);
    ((long (WINAPI *)(void *, unsigned long))GET("_BinkSetSoundSystem@8"))((void *)Thunk, 0);
    b = ((Bink *(WINAPI *)(const char *, unsigned long))GET("_BinkOpen@8"))("..//data//client//mixfiles//EB_Sizzle.bik", 0);
    ((void (WINAPI *)(Bink *, long))GET("_BinkSetVolume@8"))(b, 32768);
    for (k = 0; k < 2; k++) {
        memset(buf, 0xEE, sizeof(buf));
        SetLastError(0);
        ((long (WINAPI *)(Bink *))GET("_BinkWait@4"))(b);
        if (GetLastError() != 4321) return 3;
        ((long (WINAPI *)(Bink *))GET("_BinkDoFrame@4"))(b);
        /* pitch 12 over 8 visible bytes: the padding stays 0xEE and is not hashed */
        ((long (WINAPI *)(Bink *, void *, long, unsigned long, unsigned long, unsigned long, unsigned long))
            GET("_BinkCopyToBuffer@28"))(b, buf, 12, 2, 0, 0, 0x7000000A);
        if (GetLastError() != 1234) return 4;
        ((void (WINAPI *)(Bink *))GET("_BinkNextFrame@4"))(b);
    }
    {
        CopyFn cp = (CopyFn)GET("_BinkCopyToBuffer@28");
        unsigned char wide[64];
        cp(b, buf, 4, 2, 0, 0, 0x7000000A);                 /* the row does not fit the pitch */
        cp(b, buf, 12, 0, 0, 0, 0x7000000A);                /* no rows */
        cp(b, buf, 12, 2, 0, 0, 0x7010000A);                /* the copy answers 1 */
        cp(b, wide, 12, 2, 4, 0, 0x7000000A);               /* x 4 of 4 wide: past the pitch */
        cp(b, wide + 12, -12, 2, 0, 0, 0x7000000A);         /* bottom up */
    }
    ((void (WINAPI *)(Bink *))GET("_BinkClose@4"))(b);
    printf("own=%d\n", GetProcAddress(LoadLibraryA(".\\binkw32real\\binkw32.dll"), "_GotOwn@0")
           ? ((int (WINAPI *)(void))GetProcAddress(LoadLibraryA(".\\binkw32real\\binkw32.dll"), "_GotOwn@0"))() : -1);
    return 0;
}
"""


def _vcvars32():
    import test_aslr_rebase
    return test_aslr_rebase._find_vcvars32()


def _stubs():
    """The stand-in's other exports, one empty function for each name of the proxy's table it does not write out."""
    import audiolog
    with open(movielog.SRC, encoding='utf-8') as f:
        names = [line.split('"')[1] for line in f if line.startswith('    {"')]
    out = []
    for name in names:
        _, cname, nbytes = audiolog.c_form(name)
        if f'__stdcall {cname}(' not in FAKE_REAL and f'__stdcall *{cname}(' not in FAKE_REAL:
            args = ', '.join(f'int a{k}' for k in range(nbytes // 4)) or 'void'
            out.append(f'X void __stdcall {cname}({args}) {{}}')
    return '\n'.join(out) + '\n'


class Proxy(Files):
    def test_over_a_stand_in(self):
        vcvars = _vcvars32()
        if not vcvars:
            self.skipTest('no MSVC x86')
        real_dir = os.path.join(self.tmp, 'binkw32real')
        os.makedirs(real_dir)
        for name, text in (('fake.c', FAKE_REAL + _stubs()), ('host.c', HOST),
                           ('frame.c', '__declspec(dllexport) unsigned long __stdcall D3d8shot_Frame(void)'
                                       ' { static unsigned long f = 6; return ++f; }\n'),
                           ('frame.def', 'EXPORTS\n D3d8shot_Frame=_D3d8shot_Frame@0\n')):
            with open(os.path.join(self.tmp, name), 'w') as f:
                f.write(text)
        shutil.copy(movielog.SRC, self.tmp)
        with open(os.path.join(self.tmp, 'build.bat'), 'w') as f:
            f.write(f'@call "{vcvars}" >nul\n'
                    '@cl /nologo /MT /LD fake.c /link /out:binkw32real\\binkw32.dll >build.log\n'
                    '@cl /nologo /MT /LD frame.c /link /def:frame.def /out:d3d8.dll >>build.log\n'
                    '@cl /nologo /MT /LD binkw32log.c /link /out:binkw32.dll kernel32.lib >>build.log\n'
                    '@cl /nologo /MT host.c /link /out:host.exe >>build.log\n')
        subprocess.run(['cmd', '/c', os.path.join(self.tmp, 'build.bat')], cwd=self.tmp, check=False, capture_output=True, timeout=180)
        if not os.path.isfile(os.path.join(self.tmp, 'host.exe')):
            with open(os.path.join(self.tmp, 'build.log'), errors='replace') as f:
                self.fail(f.read()[-2000:])
        env = dict(os.environ, BINKW32LOG_FILE=os.path.join(self.tmp, 'movie.jsonl'))
        r = subprocess.run([os.path.join(self.tmp, 'host.exe')], cwd=self.tmp, env=env, capture_output=True,
                           text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'own=1'))
        log = movielog.load(self.tmp)
        self.assertEqual([e['ev'] for e in log[1:]],
                         ['sound_system', 'sound_system', 'open', 'volume', 'wait', 'do_frame', 'copy', 'next_frame',
                          'wait', 'do_frame', 'copy', 'next_frame'] + ['copy'] * 5 + ['close'])
        self.assertEqual([e['f'] for e in log[1:]], list(range(7, 25)))
        self.assertEqual([e['provider'] for e in log if e.get('ev') == 'sound_system'], ['directsound'] * 2)
        by = {e['ev']: e for e in log[1:]}
        self.assertEqual(by['sound_system']['provider'], 'directsound')
        self.assertEqual((by['open']['file'], by['open']['w'], by['open']['frames'], by['open']['size']),
                         ('eb_sizzle.bik', 4, 3, 123))
        copies = [e for e in log if e.get('ev') == 'copy']
        import audiolog
        short, none, failed, past, up = copies[2:]
        self.assertEqual([c['hash'] for c in (short, none, failed, past)], [None] * 4)
        self.assertEqual((none['rows'], failed['ret']), (0, 1))
        self.assertEqual(up['hash'], audiolog.fnv64(bytes((3 * 16 + r * 8 + k) & 255 for r in range(2)
                                                          for k in range(8))))
        for n, c in enumerate(copies[:2], 1):
            visible = bytes((n * 16 + r * 8 + k) & 255 for r in range(2) for k in range(8))
            self.assertEqual((c['n'], c['hash']), (n, audiolog.fnv64(visible)))
        # no log: the same calls, nothing written
        os.remove(os.path.join(self.tmp, 'movie.jsonl'))
        env.pop('BINKW32LOG_FILE')
        r = subprocess.run([os.path.join(self.tmp, 'host.exe')], cwd=self.tmp, env=env, capture_output=True,
                           text=True, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'movie.jsonl')))


if __name__ == '__main__':
    unittest.main()
