"""The passive audio observer (e2e --audio-observer, mss32log.c MSS32LOG_PASSIVE=1, audiolog.py observer): the proxy built
with the local MSVC x86 over a stub mss32r.dll and called by a stand-in exe (no game files, no Miles, no sound, no client);
the comparison of two logs; the option's refusals, its env and its marks. The baseline.py marks are tested with the
front's, in tools/test_baseline.py."""
import argparse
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
import audiolog  # noqa: E402
import clientrun  # noqa: E402
import detrun  # noqa: E402
import e2e  # noqa: E402
import test_aslr_rebase  # noqa: E402

VCVARS = test_aslr_rebase._find_vcvars32()

# Miles' answers: 5 loops left, position 1234 of 2000 ms, status 3; set_sample_volume leaves the last error 77
STUB = r'''
#include <windows.h>
#pragma comment(linker, "/export:_AIL_startup@0=_stub_startup@0")
#pragma comment(linker, "/export:_AIL_allocate_sample_handle@4=_stub_alloc@4")
#pragma comment(linker, "/export:_AIL_set_sample_file@12=_stub_set_file@12")
#pragma comment(linker, "/export:_AIL_sample_ms_position@12=_stub_ms_position@12")
#pragma comment(linker, "/export:_AIL_sample_playback_rate@4=_stub_rate@4")
#pragma comment(linker, "/export:_AIL_WAV_info@8=_stub_wav_info@8")
#pragma comment(linker, "/export:_AIL_set_sample_loop_count@8=_stub_set_loop@8")
#pragma comment(linker, "/export:_AIL_sample_loop_count@4=_stub_loop@4")
#pragma comment(linker, "/export:_AIL_set_sample_volume@8=_stub_set_volume@8")
#pragma comment(linker, "/export:_AIL_set_3D_position@16=_stub_set_3D_position@16")
#pragma comment(linker, "/export:_AIL_start_sample@4=_stub_start@4")
#pragma comment(linker, "/export:_AIL_sample_status@4=_stub_status@4")
#pragma comment(linker, "/export:_AIL_stop_sample@4=_stub_stop@4")
#pragma comment(linker, "/export:Stub_Queries=_stub_queries@0")
static long queries;
long __stdcall stub_startup(void) { return 1; }
long __stdcall stub_alloc(void *dig) { return 0x00500010; }
long __stdcall stub_set_file(void *s, const void *image, long block) { return 1; }
void __stdcall stub_ms_position(void *s, long *total, long *cur)
{
    queries++;
    if (total) *total = 2000;
    if (cur) *cur = 1234;
    SetLastError(99);
}
long __stdcall stub_rate(void *s) { return 22050; }
long __stdcall stub_wav_info(const void *p, void *info) { return 0; }
void __stdcall stub_set_loop(void *s, long v) { }
long __stdcall stub_loop(void *s) { return 5; }
void __stdcall stub_set_volume(void *s, long v) { SetLastError(77); }
void __stdcall stub_set_3D_position(void *o, float x, float y, float z) { }
void __stdcall stub_start(void *s) { }
long __stdcall stub_status(void *s) { return 3; }
void __stdcall stub_stop(void *s) { }
long __stdcall stub_queries(void) { return queries; }
'''

# a d3d8shot proxy's two exports: the frame 42, and a count of the audio items reported to it
D3D8 = r'''
#include <windows.h>
#pragma comment(linker, "/export:D3d8shot_Frame=_stub_frame@0")
#pragma comment(linker, "/export:D3d8shot_Audio_Item=_stub_item@4")
#pragma comment(linker, "/export:Stub_Items=_stub_items@0")
static long items;
unsigned long __stdcall stub_frame(void) { return 42; }
void __stdcall stub_item(unsigned long frame) { items++; }
long __stdcall stub_items(void) { return items; }
'''

# The client: the calls a native client makes of Miles, then what it saw. DialogBoxParamA of a resource that is not
# there is -1 (nothing is shown) unless the proxy's early dialog hook answers IDOK.
HOST = r'''
#include <windows.h>
#include <stdio.h>
typedef long (__stdcall *L1)(void *);
typedef long (__stdcall *L0)(void);
typedef void (__stdcall *V2)(void *, long);
typedef void (__stdcall *V3)(void *, long *, long *);
typedef void (__stdcall *P4)(void *, float, float, float);
typedef long (__stdcall *F3)(void *, const void *, long);
static HMODULE m;
static FARPROC P(const char *n) { return GetProcAddress(m, n); }
int main(int argc, char **argv)
{
    static const unsigned char riff[] = {'R','I','F','F',4,0,0,0,'W','A','V','E'};
    HMODULE d3d = LoadLibraryA("d3d8.dll");
    void *h;
    long total = 0, cur = 0, loop, q0, q1;
    DWORD err, stoperr;
    HMODULE real;
    L0 queries;
    m = LoadLibraryA("Mss32.dll");
    if (!m)
        return 2;
    real = LoadLibraryA("mss32r.dll");
    queries = (L0)GetProcAddress(real, "Stub_Queries");
    if (argc > 1) {         /* the first call the proxy sees is a stop: its position query comes before any event */
        SetLastError(1234);
        ((L1)P("_AIL_stop_sample@4"))((void *)0x00500010);
        stoperr = GetLastError();
        printf("stoperr=%lu queries=%ld\n", stoperr, queries());
        return 0;
    }
    ((L0)P("_AIL_startup@0"))();
    h = (void *)((L1)P("_AIL_allocate_sample_handle@4"))((void *)0x1234);
    ((F3)P("_AIL_set_sample_file@12"))(h, riff, -1);
    ((V2)P("_AIL_set_sample_loop_count@8"))(h, 3);
    ((L1)P("_AIL_start_sample@4"))(h);
    loop = ((L1)P("_AIL_sample_loop_count@4"))(h);
    ((V3)P("_AIL_sample_ms_position@12"))(h, &total, &cur);
    ((P4)P("_AIL_set_3D_position@16"))(h, -0.0f, 1.5f, 0.0f);
    SetLastError(0);
    ((V2)P("_AIL_set_sample_volume@8"))(h, 90);
    err = GetLastError();
    SetLastError(1234);
    q0 = queries();
    ((L1)P("_AIL_stop_sample@4"))(h);
    stoperr = GetLastError();
    q1 = queries();
    printf("loop=%ld pos=%ld/%ld status=%ld err=%lu stoperr=%lu queries=%ld dialog=%d items=%ld\n", loop, cur, total,
           ((L1)P("_AIL_sample_status@4"))(h), err, stoperr, q1 - q0,
           (int)DialogBoxParamA(NULL, MAKEINTRESOURCE(9999), NULL, NULL, 0),
           d3d ? ((L0)GetProcAddress(d3d, "Stub_Items"))() : -1L);
    return 0;
}
'''


@unittest.skipUnless(VCVARS, 'no MSVC x86 (vcvars32.bat)')
class Proxy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        for name, text in (('stub.c', STUB), ('d3d8.c', D3D8), ('host.c', HOST)):
            with open(os.path.join(cls.dir, name), 'w') as f:
                f.write(text)
        shutil.copy(os.path.join(HERE, 'mss32log.c'), cls.dir)
        with open(os.path.join(cls.dir, 'build.bat'), 'w', newline='\r\n') as f:
            f.write(f'@call "{VCVARS}" >nul\n@cd /d "{cls.dir}"\n'
                    '@cl /nologo /MT /O2 /LD stub.c /Fe:mss32r.dll || exit /b 1\n'
                    '@cl /nologo /MT /O2 /LD d3d8.c /Fe:d3d8.dll || exit /b 1\n'
                    '@cl /nologo /MT /O2 /LD mss32log.c /Fe:Mss32.dll /link user32.lib || exit /b 1\n'
                    '@cl /nologo /MT host.c user32.lib || exit /b 1\n')
        r = subprocess.run(['cmd', '/c', os.path.join(cls.dir, 'build.bat')], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f'MSVC build failed:\n{r.stdout}\n{r.stderr}')

    def path(self, name):
        return os.path.join(self.dir, name)

    def run_host(self, *host_args, **env_set):
        """-> (what the client saw as {key: value}, the proxy's guard file or None, the client's own log text, the
        observer's events, the main log's events). The env: only what is given (None removes), D3D8SHOT_DESKTOP=off."""
        names = {'guard': 'guard.txt', 'client': 'client.jsonl', 'observer': 'observer.jsonl', 'log': 'audio.jsonl'}
        for n in names.values():
            if os.path.exists(self.path(n)):
                os.remove(self.path(n))
        with open(self.path('client.jsonl'), 'w') as f:
            f.write('the native client\'s own log\n')
        env = {k: v for k, v in os.environ.items() if not k.startswith(('MSS32', 'D3D8SHOT'))}
        env.update(MSS32GUARD_FILE=self.path('guard.txt'), D3D8SHOT_DESKTOP='off')
        for k, v in env_set.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
        r = subprocess.run([self.path('host.exe'), *host_args], cwd=self.dir, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        seen = dict(kv.split('=') for kv in r.stdout.split())

        def events(name):
            if not os.path.exists(self.path(name)):
                return None
            with open(self.path(name)) as f:
                return [json.loads(line) for line in f]
        guard = None
        if os.path.exists(self.path('guard.txt')):
            with open(self.path('guard.txt')) as f:
                guard = f.read()
        with open(self.path('client.jsonl')) as f:
            client = f.read()
        return seen, guard, client, events('observer.jsonl'), events('audio.jsonl')

    PASSIVE = dict(MSS32LOG_PASSIVE='1', D3D8SHOT_CLOCK='virtual')

    def test_passive_forwards_and_answers_what_miles_does(self):
        seen, guard, client, obs, log = self.run_host(MSS32OBSERVER_FILE=self.path('observer.jsonl'), **self.PASSIVE)
        # Miles' own answers, though the virtual clock is on: 5 loops left (not the 3 set), the position 1234 (not 0)
        self.assertEqual(seen, {'loop': '5', 'pos': '1234/2000', 'status': '3', 'err': '77', 'stoperr': '1234',
                                'queries': '1', 'dialog': '-1', 'items': '0'})
        # the guard names the call that asks Miles for a status, and the client reads its own answer all the same
        self.assertEqual([line.split()[0] for line in guard.splitlines()], ['AIL_sample_status'])
        self.assertIsNone(log)

    def test_passive_log_has_no_frame_and_is_marked(self):
        _, _, _, obs, _ = self.run_host(MSS32OBSERVER_FILE=self.path('observer.jsonl'), **self.PASSIVE)
        head = obs[0]
        self.assertEqual((head['ev'], head['version'], head['exe'], head['frames'], head['passive']),
                         ('log', 1, 'host.exe', 0, 1))
        self.assertEqual(list(head)[-3:], ['frames', 'missing', 'passive'])
        self.assertEqual([e['ev'] for e in obs[1:]],
                         ['startup', 'alloc', 'load', 'loop', 'start', 'position', 'volume', 'stop'])
        self.assertFalse([e for e in obs if 'f' in e], 'a passive log never writes a frame, a d3d8 proxy or not')
        self.assertEqual([e['i'] for e in obs], list(range(len(obs))))

    def test_passive_logs_the_same_event_lines_as_the_default_mode(self):
        _, _, _, obs, _ = self.run_host(MSS32OBSERVER_FILE=self.path('observer.jsonl'), MSS32LOG_PASSIVE='1',
                                        D3D8SHOT_CLOCK=None)
        _, _, _, _, log = self.run_host(MSS32LOG_FILE=self.path('audio.jsonl'), D3D8SHOT_CLOCK=None)
        strip = ('t', 'tick', 'passive', 'f', 'frames')      # what differs: the clocks, the mark, and the d3d8 stub's frame
        self.assertEqual([{k: v for k, v in e.items() if k not in strip} for e in obs],
                         [{k: v for k, v in e.items() if k not in strip} for e in log])
        self.assertNotIn('passive', log[0])

    def test_passive_never_writes_the_clients_own_log(self):
        # MSS32LOG_FILE is the native client's; the proxy neither reads nor truncates it, with or without its own file
        _, _, client, obs, log = self.run_host(MSS32LOG_FILE=self.path('client.jsonl'),
                                               MSS32OBSERVER_FILE=self.path('observer.jsonl'), MSS32LOG_PASSIVE='1')
        self.assertEqual(client, 'the native client\'s own log\n')
        self.assertTrue(obs)
        _, _, client, obs, _ = self.run_host(MSS32LOG_FILE=self.path('client.jsonl'), MSS32LOG_PASSIVE='1')
        self.assertEqual(client, 'the native client\'s own log\n')
        self.assertIsNone(obs)                                  # no MSS32OBSERVER_FILE: nothing is logged

    def test_passive_leaves_the_clients_windows_and_dialogs_alone(self):
        seen = self.run_host(MSS32OBSERVER_FILE=self.path('observer.jsonl'), MSS32LOG_PASSIVE='1')[0]
        self.assertEqual(seen['dialog'], '-1')                  # not answered IDOK by the early hook (D3D8SHOT_DESKTOP=off)
        seen = self.run_host(MSS32LOG_FILE=self.path('audio.jsonl'))[0]
        self.assertEqual(seen['dialog'], '1')                   # the default mode does (unchanged)

    def test_passive_does_not_use_a_d3d8_proxy(self):
        seen, _, _, obs, _ = self.run_host(MSS32OBSERVER_FILE=self.path('observer.jsonl'), MSS32LOG_PASSIVE='1')
        self.assertEqual(seen['items'], '0')                    # no audio item reported to it
        self.assertFalse([e for e in obs if 'f' in e])
        seen, _, _, _, log = self.run_host(MSS32LOG_FILE=self.path('audio.jsonl'))
        self.assertEqual(seen['items'], '2')                    # the default mode reports its two items (start, stop)
        self.assertEqual({e['f'] for e in log if 'f' in e}, {42})

    def test_default_mode_is_unchanged(self):
        seen, guard, _, _, log = self.run_host(MSS32LOG_FILE=self.path('audio.jsonl'), D3D8SHOT_CLOCK='virtual')
        # the virtual clock answers from the sound's length and the loop count set, as before
        self.assertEqual((seen['loop'], seen['pos']), ('3', '0/2000'))
        self.assertIn('AIL_sample_status', guard)               # the real-time guard names the call
        self.assertNotIn('passive', log[0])
        self.assertEqual(list(log[0]), ['i', 't', 'tick', 'f', 'ev', 'version', 'real', 'exe', 'frames', 'missing'])
        self.assertEqual([e['ev'] for e in log[1:]],
                         ['startup', 'alloc', 'load', 'loop', 'start', 'position', 'volume', 'stop'])
        self.assertEqual({e['f'] for e in log if 'f' in e}, {42})   # the d3d8 stub is beside the exe

    def test_passive_gives_the_clients_last_error_back(self):
        # the first log line opens the file, which sets ERROR_ALREADY_EXISTS on an existing one: the client reads 77
        with open(self.path('observer.jsonl'), 'w') as f:
            f.write('old\n')
        seen = self.run_host(MSS32OBSERVER_FILE=self.path('observer.jsonl'), MSS32LOG_PASSIVE='1')[0]
        self.assertEqual(seen['err'], '77')

    def test_passive_position_query_leaves_the_clients_last_error_alone(self):
        # the stub's position query leaves 99; the client set 1234 before its stop and reads what the real stop leaves
        # (nothing): its own, not Miles' query's
        seen = self.run_host(MSS32OBSERVER_FILE=self.path('observer.jsonl'), MSS32LOG_PASSIVE='1')[0]
        self.assertEqual((seen['queries'], seen['stoperr']), ('1', '1234'))

    def test_passive_asks_miles_nothing_when_logging_is_off(self):
        # the stop is the first call the proxy sees, so logging is still undecided when its position query would come
        seen, _, _, obs, _ = self.run_host('stop-first', MSS32LOG_PASSIVE='1', MSS32LOG_FILE=self.path('client.jsonl'))
        self.assertEqual((seen['queries'], seen['stoperr']), ('0', '1234'))
        self.assertIsNone(obs)
        seen = self.run_host('stop-first', MSS32OBSERVER_FILE=self.path('nowhere') + '\\no\\such\\dir\\o.jsonl',
                             MSS32LOG_PASSIVE='1')[0]
        self.assertEqual(seen['queries'], '0')                  # a log that cannot be opened is off too
        seen, _, _, obs, _ = self.run_host('stop-first', MSS32OBSERVER_FILE=self.path('observer.jsonl'), MSS32LOG_PASSIVE='1')
        self.assertEqual((seen['queries'], seen['stoperr']), ('1', '1234'))      # on: the query, the error kept
        self.assertEqual([e['ev'] for e in obs], ['log', 'stop'])
        self.assertEqual(obs[1]['pos_ms'], 1234)

    def test_the_variable_is_read_as_exactly_1(self):
        for value in ('0', 'yes', '10', ''):
            seen, _, _, obs, log = self.run_host(MSS32LOG_FILE=self.path('audio.jsonl'),
                                                 MSS32OBSERVER_FILE=self.path('observer.jsonl'), MSS32LOG_PASSIVE=value)
            self.assertIsNone(obs, value)
            self.assertNotIn('passive', log[0], value)


def native_log(events):
    """Events as a native client writes them: i, t, tick, f, ev, fields; and a header."""
    head = {'i': 0, 't': 0, 'tick': 100, 'f': 0, 'ev': 'log', 'version': 1, 'exe': 'client.exe', 'frames': 1, 'missing': 0}
    return [head] + [dict({'i': k + 1, 't': 10 * k, 'tick': 100 + 10 * k, 'f': 5 + k}, **e) for k, e in enumerate(events)]


def observer_log(events, **head):
    """Events as the passive proxy writes them: no f."""
    h = {'i': 0, 't': 0, 'tick': 900, 'ev': 'log', 'version': 1, 'real': 'mss32r.dll', 'exe': 'client.exe', 'frames': 0,
         'missing': 0, 'passive': 1}
    h.update(head)
    return [{k: v for k, v in h.items() if v is not None}] + [dict({'i': k + 1, 't': 7 * k, 'tick': 900 + 7 * k}, **e)
                                                             for k, e in enumerate(events)]


CALLS = [dict(ev='startup', ret=1),
         dict(ev='alloc', h='s1', driver='u1'),
         dict(ev='load', h='s1', type='.wav', size=4, hash='00000000000000aa', block=-1, ret=1),
         dict(ev='volume', h='s1', snd='00000000000000aa:4', v=90),
         dict(ev='start', h='s1', snd='00000000000000aa:4'),
         dict(ev='position', h='s1', snd='00000000000000aa:4', x=1.0, y=2.5, z=3.0),
         dict(ev='stop', h='s1', snd='00000000000000aa:4', pos_ms=30, len_ms=100)]


def write(path, events):
    with open(path, 'w') as f:
        for e in events:
            f.write(json.dumps(e) + '\n')


class Compare(unittest.TestCase):
    def compare(self, native, observer, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, 'a.jsonl'), native)
            write(os.path.join(tmp, 'b.jsonl'), observer)
            return audiolog.observer_compare(audiolog.load(os.path.join(tmp, 'a.jsonl')),
                                             audiolog.load(os.path.join(tmp, 'b.jsonl')), **kw)

    def test_the_same_calls_are_the_same_but_positions_frames_and_clocks_are_not_compared(self):
        got = self.compare(native_log(CALLS), observer_log([dict(c, pos_ms=999) if 'pos_ms' in c else c for c in CALLS]))
        self.assertEqual((got['verdict'], got['rc']), ('SAME', 0))
        self.assertEqual((got['total']['pairs'], got['total']['equal']), (7, 7))
        said = '\n'.join(got['not_compared'])
        self.assertIn('frames "f": native has it on 7 of 7 events, the observer on 0 of 7', said)
        self.assertIn('lined up by order, not by frame', said)
        self.assertIn('real-time clocks', said)
        self.assertIn('positions and lengths (pos, len, pos_ms, len_ms)', said)
        self.assertIn('both have it in 1 events', said)
        self.assertIn('not compared:', '\n'.join(got['lines']))

    def test_a_different_value_is_counted_per_kind_with_an_example(self):
        seen = [dict(c, v=70) if c['ev'] == 'volume' else c for c in CALLS]
        got = self.compare(native_log(CALLS), observer_log(seen))
        self.assertEqual((got['verdict'], got['rc']), ('DIFFERENT', 1))
        k = got['kinds']['volume']
        self.assertEqual((k['pairs'], k['equal'], k['different'], k['fields']), (1, 0, 1, {'v': 1}))
        a, b, diffs = k['examples']['different'][0]
        self.assertEqual(diffs, {'v': (90, 70)})
        self.assertTrue(any('v: 90 (native) != 70 (observer)' in line for line in got['lines']))

    def test_an_event_only_in_one_log_and_a_kind_only_in_one(self):
        extra = dict(ev='pan', h='s1', snd='00000000000000aa:4', v=5)
        nat = CALLS[:4] + [extra] + CALLS[4:]                    # the native log has a call the proxy never saw
        got = self.compare(native_log(nat), observer_log(CALLS + [dict(ev='shutdown')]))
        self.assertEqual(got['verdict'], 'DIFFERENT')
        self.assertEqual((got['kinds']['pan']['native'], got['kinds']['pan']['only_native'], got['kinds']['pan']['pairs']),
                         (1, 1, 0))
        self.assertEqual((got['kinds']['shutdown']['observer'], got['kinds']['shutdown']['only_observer']), (1, 1))
        self.assertEqual(got['total']['pairs'], 7)               # the rest still lined up, in order
        self.assertEqual(got['total']['equal'], 7)
        self.assertIn('events of kinds only one log has', '\n'.join(got['not_compared']))
        self.assertIn('pan, shutdown', '\n'.join(got['not_compared']))

    def test_a_missing_event_of_a_common_kind_is_lined_past(self):
        got = self.compare(native_log(CALLS + CALLS[3:5]), observer_log(CALLS))      # native: a second volume and start
        k = got['kinds']
        self.assertEqual((k['volume']['only_native'], k['start']['only_native']), (1, 1))
        self.assertEqual((got['total']['pairs'], got['total']['equal'], got['total']['only_observer']), (7, 7, 0))

    def test_a_handle_that_differs_is_a_different_field_not_two_lone_events(self):
        seen = [dict(c, h='s2') if c['ev'] == 'start' else c for c in CALLS]
        got = self.compare(native_log(CALLS), observer_log(seen))
        self.assertEqual((got['kinds']['start']['different'], got['kinds']['start']['fields']), (1, {'h': 1}))
        self.assertEqual(got['total']['only_native'] + got['total']['only_observer'], 0)

    def test_negative_zero_is_its_own_count(self):
        nat = [dict(ev='position', h='t1', snd='x:1', x=-0.0, y=1.5, z=0.0)]
        obs = [dict(ev='position', h='t1', snd='x:1', x=0, y=1.5, z=0.0)]
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'a.jsonl'), 'w') as f:
                f.write(json.dumps(native_log(nat)[0]) + '\n')
                f.write('{"i":1,"t":0,"tick":1,"f":5,"ev":"position","h":"t1","snd":"x:1","x":-0,"y":1.5,"z":0.0}\n')
            write(os.path.join(tmp, 'b.jsonl'), observer_log(obs))
            got = audiolog.observer_compare(audiolog.load(os.path.join(tmp, 'a.jsonl')),
                                            audiolog.load(os.path.join(tmp, 'b.jsonl')))
        k = got['kinds']['position']
        self.assertEqual((k['pairs'], k['equal'], k['negzero'], k['different'], k['negzero_fields']), (1, 0, 1, 0, 1))
        self.assertEqual((got['verdict'], got['rc']), ('SAME EXCEPT -0', 0))
        self.assertNotEqual(got['verdict'], 'SAME')
        self.assertTrue(any(line.lstrip().startswith('-0:') and 'VC6' in line for line in got['lines']))
        # -0 beside another difference: the pair differs, and its -0 is still counted
        obs = [dict(obs[0], y=1.25)]
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'a.jsonl'), 'w') as f:
                f.write(json.dumps(native_log(nat)[0]) + '\n')
                f.write('{"i":1,"t":0,"tick":1,"f":5,"ev":"position","h":"t1","snd":"x:1","x":-0,"y":1.5,"z":0.0}\n')
            write(os.path.join(tmp, 'b.jsonl'), observer_log(obs))
            got = audiolog.observer_compare(audiolog.load(os.path.join(tmp, 'a.jsonl')),
                                            audiolog.load(os.path.join(tmp, 'b.jsonl')))
        self.assertEqual((got['verdict'], got['kinds']['position']['different'], got['kinds']['position']['fields']),
                         ('DIFFERENT', 1, {'y': 1}))

    def test_float_tolerance(self):
        nat = native_log([CALLS[5]])
        obs = observer_log([dict(CALLS[5], x=1.0000001)])
        self.assertEqual(self.compare(nat, obs)['verdict'], 'DIFFERENT')
        got = self.compare(nat, obs, float_tol=1e-6)
        self.assertEqual(got['verdict'], 'SAME')
        self.assertIn('closer than 1e-06', '\n'.join(got['not_compared']))

    def files(self, tmp, native_lines, observer_lines):
        """Two log files from text lines (what a client wrote, to the byte); -> their paths."""
        a, b = os.path.join(tmp, 'a.jsonl'), os.path.join(tmp, 'b.jsonl')
        for path, lines in ((a, native_lines), (b, observer_lines)):
            with open(path, 'w') as f:
                f.write('\n'.join(lines) + '\n')
        return a, b

    def compare_text(self, native_lines, observer_lines, **kw):
        """observer_compare over the files as the command reads them (audiolog.read_checked)."""
        with tempfile.TemporaryDirectory() as tmp:
            a, b = self.files(tmp, native_lines, observer_lines)
            (ev_n, bad_n), (ev_o, bad_o) = audiolog.read_checked(a), audiolog.read_checked(b)
            return audiolog.observer_compare(ev_n, ev_o, problems={'native': bad_n, 'observer': bad_o}, **kw)

    HEAD_N = '{"i":0,"t":0,"tick":1,"f":0,"ev":"log","version":1,"exe":"client.exe","frames":1,"missing":0}'
    HEAD_O = '{"i":0,"t":0,"tick":1,"ev":"log","version":1,"exe":"client.exe","frames":0,"missing":0,"passive":1}'

    def test_an_unreadable_line_is_not_comparable_and_named_but_the_table_is_printed(self):
        good = ['{"i":1,"t":0,"tick":1,"f":5,"ev":"startup","ret":1}', '{"i":2,"t":0,"tick":1,"f":5,"ev":"shutdown"}']
        goodo = ['{"i":1,"t":0,"tick":1,"ev":"startup","ret":1}', '{"i":2,"t":0,"tick":1,"ev":"shutdown"}']
        for where, bad in (('observer', '{"i":3,"t":9,"ev":"sta'), ('observer', '[1,2]'), ('observer', '3'),
                           ('observer', '{"i":3,"t":9}'), ('native', '{"i":3,"t":9,"ev":"sta')):
            nat = [self.HEAD_N] + good + ([bad] if where == 'native' else [])
            obs = [self.HEAD_O] + goodo + ([bad] if where == 'observer' else [])
            got = self.compare_text(nat, obs)
            self.assertEqual((got['verdict'], got['rc']), ('NOT COMPARABLE', 2), bad)
            self.assertIn(f'{where}: line 4', got['why'], bad)
            self.assertEqual((got['total']['pairs'], got['total']['equal']), (2, 2), bad)       # the table: still there
            self.assertIn('startup', '\n'.join(got['lines']))
            self.assertTrue(got['lines'][-1].startswith('OBSERVER NOT COMPARABLE: unreadable input'), bad)
            self.assertNotIn('SAME', got['lines'][-1])

    def test_a_native_log_without_its_header_is_not_comparable(self):
        got = self.compare_text(['{"i":1,"t":0,"tick":1,"f":5,"ev":"startup","ret":1}'],
                                [self.HEAD_O, '{"i":1,"t":0,"tick":1,"ev":"startup","ret":1}'])
        self.assertEqual((got['verdict'], got['rc'], got['total']['equal']), ('NOT COMPARABLE', 2, 1))
        self.assertIn('no header line', got['why'])

    def test_events_that_are_not_events_are_reported_not_a_traceback(self):
        got = audiolog.observer_compare(native_log(CALLS) + [3, 'x', None, {'i': 9}], observer_log(CALLS))
        self.assertEqual((got['verdict'], got['rc']), ('NOT COMPARABLE', 2))
        self.assertIn('event 8 is not a JSON object', got['why'])
        self.assertIn('has no "ev"', got['why'])
        self.assertEqual(got['total']['equal'], 7)

    def test_the_command_exits_2_with_a_cut_line(self):
        with tempfile.TemporaryDirectory() as run:
            write(os.path.join(run, 'audio.jsonl'), native_log(CALLS))
            write(os.path.join(run, audiolog.OBSERVER_NAME), observer_log(CALLS))
            with open(os.path.join(run, audiolog.OBSERVER_NAME), 'a') as f:
                f.write('{"i":9,"t":1,"ev":"sta')
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(sys, 'argv', ['audiolog.py', 'observer', run, run]):
                self.assertEqual(audiolog.main(), 2)
            self.assertIn('observer: line 9: not JSON', out.getvalue())
            self.assertIn('lined up in order', out.getvalue())

    def test_a_boolean_is_not_0_or_1(self):
        for nat, obs in ((True, 1), (False, 0), (1, True), (0, False)):
            got = self.compare(native_log([dict(ev='volume', h='s1', v=nat)]), observer_log([dict(ev='volume', h='s1', v=obs)]))
            self.assertEqual((got['verdict'], got['kinds']['volume']['different']), ('DIFFERENT', 1), (nat, obs))
        got = self.compare(native_log([dict(ev='volume', h='s1', v=True)]), observer_log([dict(ev='volume', h='s1', v=True)]))
        self.assertEqual(got['verdict'], 'SAME')

    def test_a_position_field_in_one_event_only_is_a_difference_its_value_is_not(self):
        stop = dict(ev='stop', h='s1', snd='x:1')
        for nat, obs, differs in ((dict(stop, pos_ms=1, len_ms=2), dict(stop, pos_ms=700, len_ms=9), False),
                                  (dict(stop, pos_ms=1, len_ms=2), dict(stop, len_ms=2), True),
                                  (dict(stop), dict(stop, pos_ms=1), True),
                                  (dict(stop, pos=3, len=4), dict(stop, len=4), True),
                                  (dict(stop, pos=3, len=4), dict(stop, pos=8, len=9), False)):
            got = self.compare(native_log([nat]), observer_log([obs]))
            self.assertEqual(got['verdict'], 'DIFFERENT' if differs else 'SAME', (nat, obs))
        got = self.compare(native_log([dict(stop, pos_ms=1, len_ms=2)]), observer_log([dict(stop, len_ms=2)]))
        self.assertEqual(got['kinds']['stop']['fields'], {'pos_ms': 1})

    def test_negative_zero_is_a_class_only_for_a_native_minus_zero_in_a_3d_float(self):
        def run(kind, field, native_text, observer_text, extra=''):
            nat = [self.HEAD_N, '{"i":1,"t":0,"tick":1,"f":5,"ev":"%s","h":"t1"%s,"%s":%s}' % (kind, extra, field, native_text)]
            obs = [self.HEAD_O, '{"i":1,"t":0,"tick":1,"ev":"%s","h":"t1"%s,"%s":%s}' % (kind, extra, field, observer_text)]
            return self.compare_text(nat, obs)
        got = run('position', 'x', '-0', '0')                       # the VC6 proxy's 0 against the client's -0
        self.assertEqual((got['verdict'], got['kinds']['position']['negzero']), ('SAME EXCEPT -0', 1))
        got = run('position', 'x', '-0.0', '0')
        self.assertEqual(got['verdict'], 'SAME EXCEPT -0')
        for kind, field in (('orientation', 'fx'), ('velocity', 'mag'), ('distances', 'min'), ('cone', 'inner'),
                            ('effects', 'v')):
            self.assertEqual(run(kind, field, '-0', '0')['verdict'], 'SAME EXCEPT -0', kind)
        got = run('position', 'x', '0', '-0')                       # the other way round: a difference
        self.assertEqual((got['verdict'], got['kinds']['position']['different'], got['kinds']['position']['negzero']),
                         ('DIFFERENT', 1, 0))
        self.assertEqual(run('position', 'x', '0', '-0.0')['verdict'], 'DIFFERENT')
        self.assertEqual(run('volume', 'v', '-0', '0')['verdict'], 'DIFFERENT')      # not a 3D float event
        self.assertEqual(run('cone', 'outer_v', '-0', '0')['verdict'], 'DIFFERENT')    # an integer field of a 3D event
        self.assertEqual(run('start', 'v', '-0', '0')['verdict'], 'DIFFERENT')
        self.assertEqual(run('position', 'x', '-0', '-0')['verdict'], 'SAME')
        self.assertEqual(run('position', 'x', '0', '0')['verdict'], 'SAME')

    def test_a_tie_between_dropping_a_native_and_an_observer_event_takes_the_better_line_up(self):
        vol = lambda h, v: dict(ev='volume', h=h, v=v)               # noqa: E731
        nat = [dict(ev='alloc', h='s1', driver='u1'), vol('s1', 100), vol('s2', 50), vol('s1', 10),
               dict(ev='start', h='s1')]
        obs = [nat[0], vol('s2', 50), vol('s1', 10), nat[4]]
        got = self.compare(native_log(nat), observer_log(obs))
        t = got['total']
        self.assertEqual((t['equal'], t['only_native'], t['only_observer'], t['different']), (4, 1, 0, 0))
        got = self.compare(native_log(obs), observer_log(nat))        # the same the other way round
        t = got['total']
        self.assertEqual((t['equal'], t['only_native'], t['only_observer'], t['different']), (4, 0, 1, 0))

    def test_an_insertion_longer_than_the_window_does_not_put_the_rest_out_of_step(self):
        real = [dict(ev='volume', h=f's{k % 5 + 1}', v=k) for k in range(200)]
        extra = [dict(ev='volume', h='s9', v=k) for k in range(65)]
        for nat, obs, side in ((extra + real, real, 'only_native'), (real, extra + real, 'only_observer'),
                               (real[:100] + extra + real[100:], real, 'only_native')):
            got = self.compare(native_log(nat), observer_log(obs))
            t = got['total']
            self.assertEqual((t['equal'], t[side], t['different'], got['verdict']), (200, 65, 0, 'DIFFERENT'), side)
            self.assertTrue(any('got back in step after more than 64 events' in n for n in got['not_compared']))
        got = self.compare(native_log(extra + real), observer_log(real), window=3)       # a small window: the same
        self.assertEqual((got['total']['equal'], got['total']['only_native']), (200, 65))

    def test_nothing_in_common_after_a_point_leaves_the_rest_unpaired(self):
        a = [dict(ev='volume', h='s1', v=1)] * 3 + [dict(ev='volume', h='s7', v=1)] * 4
        b = [dict(ev='volume', h='s1', v=1)] * 3 + [dict(ev='volume', h='s8', v=1)] * 4
        got = self.compare(native_log(a), observer_log(b))
        self.assertEqual(got['total']['equal'], 3)
        self.assertEqual(got['verdict'], 'DIFFERENT')

    def test_the_window_used_is_the_one_reported(self):
        got = self.compare(native_log(CALLS), observer_log(CALLS), window=7)
        self.assertEqual(got['window'], 7)
        self.assertIn('up to 7 events ahead', got['lines'][0])
        self.assertNotIn('64', got['lines'][0])

    def test_read_checked_names_every_kind_of_bad_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'a.jsonl')
            with open(path, 'w') as f:
                f.write(self.HEAD_N + '\n\n[1]\n"x"\n{"i":1}\n{"ev":5}\n{"i":2,"ev":"sta\n{"i":3,"ev":"start"}\n')
            events, problems = audiolog.read_checked(path)
            self.assertEqual([e['ev'] for e in events], ['log', 'start'])
            self.assertEqual([p[0] for p in problems], [3, 4, 5, 6, 7])
            self.assertEqual([p[1].split(' (')[0] for p in problems],
                             ['not a JSON object', 'not a JSON object', 'no "ev"', 'no "ev"', 'not JSON'])

    def test_never_same_when_nothing_was_compared(self):
        for nat, obs in (([], []),                                             # two headers only
                         (CALLS[:2], [dict(ev='shutdown')]),                   # no kind in common
                         ([dict(ev='start', h='s1')], [dict(ev='stop', h='s1')])):
            got = self.compare(native_log(nat), observer_log(obs))
            self.assertEqual((got['verdict'], got['rc'], got['pairs']), ('NOTHING COMPARED', 2, 0))
            self.assertNotIn('SAME', ' '.join(got['lines']))
        got = self.compare(native_log(CALLS), observer_log([]))
        self.assertEqual((got['verdict'], got['rc']), ('NOTHING COMPARED', 2))

    def test_an_observer_log_that_is_not_passive_is_refused(self):
        got = self.compare(native_log(CALLS), observer_log(CALLS, passive=None))     # a shim log: virtual positions, frames
        self.assertEqual((got['verdict'], got['rc']), ('NOT COMPARABLE', 2))
        self.assertIn('no passive header', got['why'])
        got = self.compare(observer_log(CALLS), observer_log(CALLS))                 # the observer given as the native log
        self.assertEqual((got['verdict'], got['rc']), ('NOT COMPARABLE', 2))
        self.assertIn('native log is a passive proxy log', got['why'])

    def test_lines_up_far_apart_logs_without_taking_long(self):
        many = [dict(ev='volume', h=f's{k % 50}', snd='x:1', v=k) for k in range(20000)]
        got = self.compare(native_log(many), observer_log(many[:10000] + [dict(ev='pan', h='s1', v=1)] + many[10000:]
                                                          + [dict(ev='pan', h='s2', v=1)]))
        self.assertEqual(got['total']['equal'], 20000)
        self.assertEqual(got['kinds']['pan']['only_observer'], 2)

    def test_a_cut_last_line_is_counted_not_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, 'a.jsonl'), native_log(CALLS))
            write(os.path.join(tmp, 'b.jsonl'), observer_log(CALLS))
            with open(os.path.join(tmp, 'b.jsonl'), 'a') as f:
                f.write('{"i":9,"t":1,"ev":"sta')
            got = audiolog.observer_compare(audiolog.load(os.path.join(tmp, 'a.jsonl')),
                                            audiolog.load(os.path.join(tmp, 'b.jsonl')))
        self.assertEqual((got['verdict'], got['rc']), ('NOT COMPARABLE', 2))
        self.assertIn('observer: ', got['why'])
        self.assertIn('not JSON', got['why'])
        self.assertEqual(got['total']['equal'], 7)               # the table is still printed
        self.assertIn('OBSERVER NOT COMPARABLE: unreadable input', got['lines'][-1])

    def test_the_command_reads_run_folders_and_never_an_audio_jsonl_as_the_observer(self):
        with tempfile.TemporaryDirectory() as run:
            write(os.path.join(run, 'audio.jsonl'), native_log(CALLS))
            write(os.path.join(run, audiolog.OBSERVER_NAME), observer_log(CALLS))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(sys, 'argv', ['audiolog.py', 'observer', run, run]):
                self.assertEqual(audiolog.main(), 0)
            self.assertIn('OBSERVER SAME: 7 of 7 lined-up events equal', out.getvalue())
            with self.assertRaises(SystemExit) as why, mock.patch.object(
                    sys, 'argv', ['audiolog.py', 'observer', run, os.path.join(run, 'audio.jsonl')]):
                audiolog.main()
            self.assertIn('is a run\'s audio.jsonl', str(why.exception))
            with self.assertRaises(SystemExit) as why, mock.patch.object(
                    sys, 'argv', ['audiolog.py', 'observer', os.path.join(run, audiolog.OBSERVER_NAME), run]):
                audiolog.main()
            self.assertIn('NATIVE is the client\'s own audio.jsonl', str(why.exception))

    def test_a_native_log_cannot_be_read_as_the_observers_by_the_run_readers(self):
        # nothing that reads a run's audio.jsonl reads the observer's file
        self.assertNotEqual(audiolog.OBSERVER_NAME, audiolog.LOG_NAME)
        with tempfile.TemporaryDirectory() as run:
            write(os.path.join(run, audiolog.OBSERVER_NAME), observer_log(CALLS))
            with self.assertRaises(FileNotFoundError):            # a folder is read as audio.jsonl: not there, nothing read
                audiolog.load(run)


class Wiring(unittest.TestCase):
    def args(self, **kw):
        base = dict(command='run', binding='native', retail=False, audio_observer=True)
        base.update(kw)
        return argparse.Namespace(**base)

    def test_refused_unless_native_run_and_not_retail(self):
        self.assertIsNone(e2e.observer_refusal(self.args()))
        self.assertIsNone(e2e.observer_refusal(self.args(audio_observer=False, binding='shim')))     # not asked: no word
        self.assertIn('needs --binding native', e2e.observer_refusal(self.args(binding='shim')))
        self.assertIn('retail', e2e.observer_refusal(self.args(retail=True)))
        self.assertIn('is for run', e2e.observer_refusal(self.args(command='retail')))

    def test_main_refuses_before_anything_starts(self):
        for argv, word in ((['run', 'x', '--audio-observer'], 'needs --binding native'),
                           (['run', 'x', '--audio-observer', '--binding', 'shim', '--retail'], 'needs --binding native'),
                           (['record', 'x', '--audio-observer', '--binding', 'native'], 'is for run')):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(e2e, 'settle_server', side_effect=AssertionError):
                self.assertEqual(e2e.main(argv), 2)
            self.assertIn(word, out.getvalue())

    def test_detrun_does_not_pass_it_on_nor_any_abbreviation_of_it(self):
        base = ['_det_idle', '--ours', '1', '--retail', '0', '--binding', 'native']
        for extra in (['--e2e-arg=--audio-observer'], ['--e2e-arg=--audio-obs'], ['--e2e-arg=--audio-o'],
                      ['--e2e-arg=--audio-'], ['--e2e-arg=--audio-obs=1'], ['--', '--audio-observer'],
                      ['--', '--audio-obs'], ['--', '--audio-o']):
            with self.assertRaises(SystemExit, msg=extra), contextlib.redirect_stderr(io.StringIO()) as err:
                detrun.parse_args(base + extra)
            self.assertIn('--audio-observer is an experiment of e2e.py alone', err.getvalue(), extra)
        # --audio is e2e's own, exact option, and what detrun always passes: not refused
        for ok in ('--audio', '--audio=1', '--audio-other', '--aud', '--front', '--audio-observers', '-audio-obs'):
            self.assertFalse(detrun.is_audio_observer_arg(ok), ok)

    def inst(self, tmp):
        src, base = os.path.join(tmp, 'src'), os.path.join(tmp, 'inst')
        os.makedirs(src)
        os.makedirs(base)
        open(os.path.join(src, 'Mss32.dll'), 'wb').close()
        proxy = os.path.join(tmp, 'proxy.dll')
        with open(proxy, 'wb') as f:
            f.write(b'proxy')
        fake = mock.Mock(source=src, dir=base)
        fake.name = 'dr-1'
        return fake, proxy, base

    def test_use_audio_log_passive_leaves_the_clients_log_variable_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake, proxy, base = self.inst(tmp)
            with mock.patch.object(clientrun, 'AUDIO_PROXY', proxy):
                env = {'MSS32LOG_FILE': 'client.jsonl'}
                clientrun.Inst.use_audio_log(fake, env, 'observer.jsonl', passive=True)
                self.assertEqual(env, {'MSS32LOG_FILE': 'client.jsonl', 'MSS32LOG_PASSIVE': '1',
                                       'MSS32OBSERVER_FILE': 'observer.jsonl'})
                with open(os.path.join(base, 'Mss32.dll'), 'rb') as f:
                    self.assertEqual(f.read(), b'proxy')
                self.assertTrue(os.path.exists(os.path.join(base, 'mss32r.dll')))

    def test_use_audio_log_default_removes_a_stale_passive_setting(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake, proxy, _ = self.inst(tmp)
            with mock.patch.object(clientrun, 'AUDIO_PROXY', proxy):
                env = {'MSS32LOG_PASSIVE': '1', 'MSS32OBSERVER_FILE': 'o.jsonl'}
                clientrun.Inst.use_audio_log(fake, env, 'audio.jsonl')
                self.assertEqual(env, {'MSS32LOG_FILE': 'audio.jsonl'})
                env = {'MSS32LOG_PASSIVE': '1'}
                clientrun.Inst.use_audio_log(fake, env, None)
                self.assertEqual(env, {})

    def test_a_passive_proxy_gets_the_guard_but_no_background_file(self):
        env = {'MSS32GUARD_FILE': 'stale', 'MSS32BACKGROUND_FILE': 'stale'}
        e2e.miles_env(env, 'out', 'mss32.dll', passive=True)                 # what e2e passes for the observer
        self.assertEqual(env, {'MSS32GUARD_FILE': os.path.join('out', e2e.MILES_GUARD_LOG)})

    def test_the_record_and_its_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            dll = os.path.join(tmp, 'mss32.dll')
            with open(dll, 'wb') as f:
                f.write(b'proxy')
            rec = audiolog.observer_record(dll)
            self.assertEqual((rec['mode'], rec['log'], rec['proxy']), ('passive', 'audio-observer.jsonl', dll))
            self.assertEqual(len(rec['proxy_sha256']), 64)
            self.assertEqual(audiolog.observer_label(rec), f'AUDIO-OBSERVER: passive mss32log {rec["proxy_sha256"][:8]}')
            self.assertEqual(audiolog.observer_label(audiolog.observer_record(os.path.join(tmp, 'none'))),
                             'AUDIO-OBSERVER: passive mss32log unknown')

    def test_the_manifest_carries_the_record(self):
        args = argparse.Namespace(audio_observer=True)
        with mock.patch.object(clientrun, 'AUDIO_PROXY', os.path.join(HERE, 'mss32log.c')):
            rec = e2e.run_audio_observer(args, [{'name': 'a'}])
        self.assertEqual(rec['mode'], 'passive')
        self.assertEqual(e2e.run_audio_observer(args, [{'name': 'a', 'audio_observer': {'mode': 'x'}}]), {'mode': 'x'})
        self.assertIsNone(e2e.run_audio_observer(argparse.Namespace(audio_observer=False), [{'name': 'a'}]))


if __name__ == '__main__':
    unittest.main()
