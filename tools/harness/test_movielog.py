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


def movie(hash2='bb', f2=9, waits=1):
    opened = {'file': 'eb_sizzle.bik', 'flags': 0, 'ok': 1, 'w': 4, 'h': 2, 'frames': 3, 'rate': 15, 'rate_div': 1,
              'size': 100}

    def copy(n, h):
        return {'n': n, 'ret': 0, 'flags': 0x7000000A, 'x': 0, 'y': 0, 'pitch': 8, 'rows': 2, 'hash': h}
    items = [(4, 'open', opened)] + [(5, 'wait', {'n': 1, 'ret': 1})] * waits
    items += [(5, 'copy', copy(1, 'aa')), (5, 'next_frame', {'n': 1}), (f2, 'copy', copy(2, hash2))]
    return events(*items)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, name, evs, tail='\n'):
        path = os.path.join(self.tmp, name)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(json.dumps(e) for e in evs) + tail)
        return path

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

    def test_an_extra_wait_and_a_shorter_log_differ(self):
        a = self.write('a', movie())
        self.assertEqual(self.run_main('compare', a, self.write('b', movie(waits=2)))[0], 1)
        self.assertEqual(self.run_main('compare', a, self.write('c', movie()[:-1]))[0], 1)

    def test_not_comparable(self):
        good = self.write('good', movie())
        cut = self.write('cut', movie(), tail='')
        gap = movie()
        del gap[2]
        nof = movie()
        del nof[1]['f']
        for bad in (cut, self.write('gap', gap), self.write('nof', nof), self.write('empty', events()),
                    self.write('nocopy', movie()[:3]), self.write('nohash', movie(hash2=None)),
                    self.write('missing', events(missing=1)), os.path.join(self.tmp, 'absent')):
            code, out = self.run_main('compare', good, bad)
            self.assertEqual(code, 2, f'{bad}: {out}')

    def test_check_against_a_manifest(self):
        m = {'file': 'EB_Sizzle.bik', 'width': 4, 'height': 2, 'frame_count': 3,
             'frames': [{'n': 1, 'rgb565': 'aa'}, {'n': 2, 'rgb565': 'bb'}, {'n': 3, 'rgb565': 'dd'}]}
        path = os.path.join(self.tmp, 'm.json')
        with open(path, 'w') as f:
            json.dump(m, f)
        self.assertEqual(self.run_main('check', self.write('a', movie()), path)[0], 0)
        self.assertEqual(self.run_main('check', self.write('b', movie(hash2='cc')), path)[0], 1)
        m['frame_count'] = 4
        with open(path, 'w') as f:
            json.dump(m, f)
        self.assertEqual(self.run_main('check', self.write('c', movie()), path)[0], 2)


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
    def test_use_and_unuse(self):
        rel = os.path.join(self.tmp, 'release')
        os.makedirs(rel)
        proxy = os.path.join(self.tmp, 'proxy.dll')
        for path, data in ((proxy, b'proxy'), (os.path.join(rel, 'binkw32.dll'), b'the game\'s')):
            with open(path, 'wb') as f:
                f.write(data)
        inst = mock.Mock(dir=rel)
        inst.name = 'dr-1'
        def read(*p):
            with open(os.path.join(rel, *p), 'rb') as f:
                return f.read()
        with mock.patch.object(clientrun, 'MOVIE_PROXY', proxy):
            env = {}
            clientrun.Inst.use_movie_log(inst, env, 'movie.jsonl')
            self.assertEqual(env, {'BINKW32LOG_FILE': 'movie.jsonl'})
            self.assertEqual((read('binkw32.dll'), read('binkw32real', 'binkw32.dll')), (b'proxy', b'the game\'s'))
            clientrun.Inst.use_movie_log(inst, env, 'movie.jsonl')      # a leftover proxy: the real one is kept
            self.assertEqual(read('binkw32real', 'binkw32.dll'), b'the game\'s')
            clientrun.Inst.unuse_movie_log(inst)
        self.assertEqual(read('binkw32.dll'), b'the game\'s')
        self.assertFalse(os.path.exists(os.path.join(rel, 'binkw32real')))
        clientrun.Inst.unuse_movie_log(inst)                            # nothing to do
        inst.name = None
        with self.assertRaises(SystemExit):
            clientrun.Inst.use_movie_log(inst, {}, 'x')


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
X long __stdcall BinkWait(Bink *b) { return ++Waits & 1; }
X long __stdcall BinkDoFrame(Bink *b) { return 0; }
X void __stdcall BinkNextFrame(Bink *b) { b->FrameNum++; }
X long __stdcall BinkCopyToBuffer(Bink *b, unsigned char *d, long pitch, unsigned long h, unsigned long x,
                                  unsigned long y, unsigned long flags)
{
    unsigned long r, k;
    for (r = 0; r < b->Height; r++)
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
typedef struct { unsigned long w[11]; } Bink;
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
    ((long (WINAPI *)(void *, unsigned long))GET("_BinkSetSoundSystem@8"))(GET("_BinkOpenDirectSound@4"), 0);
    b = ((Bink *(WINAPI *)(const char *, unsigned long))GET("_BinkOpen@8"))("..//data//client//mixfiles//EB_Sizzle.bik", 0);
    ((void (WINAPI *)(Bink *, long))GET("_BinkSetVolume@8"))(b, 32768);
    for (k = 0; k < 2; k++) {
        memset(buf, 0xEE, sizeof(buf));
        ((long (WINAPI *)(Bink *))GET("_BinkWait@4"))(b);
        ((long (WINAPI *)(Bink *))GET("_BinkDoFrame@4"))(b);
        /* pitch 12 over 8 visible bytes: the padding stays 0xEE and is not hashed */
        ((long (WINAPI *)(Bink *, void *, long, unsigned long, unsigned long, unsigned long, unsigned long))
            GET("_BinkCopyToBuffer@28"))(b, buf, 12, 2, 0, 0, 0x7000000A);
        ((void (WINAPI *)(Bink *))GET("_BinkNextFrame@4"))(b);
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
                         ['sound_system', 'open', 'volume', 'wait', 'do_frame', 'copy', 'next_frame', 'wait', 'do_frame',
                          'copy', 'next_frame', 'close'])
        self.assertEqual([e['f'] for e in log[1:]], list(range(7, 19)))
        by = {e['ev']: e for e in log[1:]}
        self.assertEqual(by['sound_system']['provider'], 'directsound')
        self.assertEqual((by['open']['file'], by['open']['w'], by['open']['frames'], by['open']['size']),
                         ('eb_sizzle.bik', 4, 3, 123))
        copies = [e for e in log if e.get('ev') == 'copy']
        import audiolog
        for n, c in enumerate(copies, 1):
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
