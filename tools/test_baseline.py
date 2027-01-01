"""machine.py's resolution order and baseline.py's store checks on a synthetic store (no game, any OS):
python -m unittest discover -s tools -p "test_*.py" (or run this file). Also the draw logs' structural compare
(d3d8shot D3D8SHOT_DRAWLOG, test-plan C3) on synthetic logs."""
import argparse
import contextlib
import functools
import gzip
import io
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import subprocess
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'harness'))
import baseline  # noqa: E402
import bmp2png  # noqa: E402
import builds as buildinfo  # noqa: E402
import e2e  # noqa: E402
import machine  # noqa: E402
import loadevents  # noqa: E402
try:
    import splitgc  # noqa: E402
except ImportError:      # origin/main's tree, which regenerates the option-off fixture (test_option_off_is_byte_identical)
    splitgc = None

baseline._CONTENT[:] = [loadevents.NoContent()]     # the load events' SIZE / HASH: no game data read (`? ?`)


class Resolution(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.tmp.name, 'machine.json')
        with open(self.cfg, 'w', encoding='utf-8') as f:
            json.dump({'net7_bin': 'srv', 'label': 'box'}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_env_wins(self):
        env = {'ENB_MACHINE': self.cfg, 'ENB_NET7_BIN': r'X:\n7'}
        self.assertEqual(machine.resolve('net7_bin', env), (r'X:\n7', 'env ENB_NET7_BIN'))

    def test_config_then_default(self):
        env = {'ENB_MACHINE': self.cfg}
        v, src = machine.resolve('net7_bin', env)
        self.assertEqual(v, os.path.join(self.tmp.name, 'srv'))        # relative to the config file
        self.assertTrue(src.startswith('config '))
        self.assertEqual(machine.resolve('label', env)[0], 'box')
        v, src = machine.resolve('baselines', env)
        self.assertEqual((v, src), (os.path.join(machine.base(), 'baselines-det'), 'default'))

    def test_old_env_names(self):
        env = {'ENB_MACHINE': self.cfg, 'ENB_RETAIL_INSTALL': r'Y:\EnB', 'ANTPROX_EXE': r'Y:\a.exe'}
        self.assertEqual(machine.resolve('retail_install', env)[0], r'Y:\EnB')
        self.assertEqual(machine.resolve('antprox', env)[0], r'Y:\a.exe')

    def test_replay_proxy_keys_are_retired(self):
        # antprox 1.3.0 has no replay server (RS55): the two keys of /REPLAY runs are gone, and an old machine.json
        # that still names them loads (read and ignored)
        for k in ('antprox_replay', 'antreplay'):
            self.assertNotIn(k, machine.KEYS)
            self.assertNotIn(k, machine.defaults())
            self.assertIn(k, machine.RETIRED)
        with open(self.cfg, 'w', encoding='utf-8') as f:
            json.dump({'antprox_replay': r'Q:\old.exe', 'antreplay': r'Q:\old2.exe', 'label': 'box'}, f)
        self.assertEqual(machine.resolve('label', {'ENB_MACHINE': self.cfg})[0], 'box')

    def test_recordings_follow_baselines(self):
        env = {'ENB_MACHINE': self.cfg, 'ENB_BASELINES': r'Z:\store'}
        self.assertEqual(machine.resolve('recordings', env), (os.path.join(r'Z:\store', 'inputs', 'captures'),
                                                             'default'))
        env['ENB_RECORDINGS'] = r'Z:\recs'
        self.assertEqual(machine.resolve('recordings', env), (r'Z:\recs', 'env ENB_RECORDINGS'))

    def test_proxies_from_antprox_dir_else_fallback(self):
        store = os.path.join(self.tmp.name, 'store')
        env = {'ENB_MACHINE': self.cfg, 'ENB_BASELINES': store}
        d = os.path.join(store, 'tools', 'antprox')
        self.assertEqual(machine.resolve('antprox_dir', env)[0], d)
        v, src = machine.resolve('antprox', env)                     # no folder: the old default, said so
        self.assertEqual(v, machine.defaults()['antprox'])
        self.assertIn('fallback', src)
        os.makedirs(d)
        self.assertEqual(machine.resolve('antprox', env)[0], os.path.join(d, 'antprox-rs.exe'))
        self.assertNotIn('antprox_live', machine.KEYS)

    def test_n7trace_in_the_store(self):
        store = os.path.join(self.tmp.name, 'store')
        env = {'ENB_MACHINE': self.cfg, 'ENB_BASELINES': store}
        self.assertEqual(machine.resolve('n7trace', env),
                         (os.path.join(store, 'tools', 'n7trace', 'n7trace.exe'), 'default'))
        env['N7TRACE'] = r'Z:\n7trace.exe'
        self.assertEqual(machine.resolve('n7trace', env), (r'Z:\n7trace.exe', 'env N7TRACE'))

    def test_antprox_fallback_ignores_a_missing_antprox_dir(self):
        store = os.path.join(self.tmp.name, 'store')
        env = {'ENB_MACHINE': self.cfg, 'ENB_BASELINES': store,
               'ENB_ANTPROX_DIR': os.path.join(self.tmp.name, 'no-such-dir')}
        v, src = machine.resolve('antprox', env)
        self.assertEqual(v, machine.defaults()['antprox'])
        self.assertIn('fallback', src)

    def test_captures_is_retired(self):
        store = os.path.join(self.tmp.name, 'store')
        env = {'ENB_MACHINE': self.cfg, 'ENB_BASELINES': store}
        self.assertNotIn('captures', machine.KEYS)
        self.assertNotIn('captures', machine.defaults())
        with open(self.cfg, 'w', encoding='utf-8') as f:     # an old machine.json that still names it loads
            json.dump({'captures': r'Q:\old', 'label': 'box'}, f)
        self.assertEqual(machine.resolve('label', env)[0], 'box')
        with open(self.cfg, 'w', encoding='utf-8') as f:
            json.dump({'bogus': 1}, f)
        with self.assertRaises(SystemExit):
            machine.resolve('label', env)

    def test_clientrun_has_no_replay_path(self):
        try:
            import clientrun
        except (ImportError, AttributeError, OSError):
            self.skipTest('clientrun needs Windows')
        self.assertEqual(clientrun.antprox_exe(), clientrun.ANTPROX)
        for gone in ('ANTPROX_REPLAY', 'replay_exe_args', 'replay', 'exit_report'):
            self.assertFalse(hasattr(clientrun, gone), gone)

    def test_clientrun_recordings_folder_only_when_present(self):
        try:
            import clientrun
        except (ImportError, AttributeError, OSError):
            self.skipTest('clientrun needs Windows')
        from unittest import mock
        with mock.patch.dict(os.environ, {'ENB_RECORDINGS': self.tmp.name}):
            self.assertEqual(clientrun.recordings_folder(), self.tmp.name)
        with mock.patch.dict(os.environ, {'ENB_RECORDINGS': os.path.join(self.tmp.name, 'absent')}):
            self.assertIsNone(clientrun.recordings_folder())

    def test_unknown_key_in_config(self):
        with open(self.cfg, 'w', encoding='utf-8') as f:
            json.dump({'bogus': 1}, f)
        with self.assertRaises(SystemExit):
            machine.resolve('net7_bin', {'ENB_MACHINE': self.cfg})

    def test_worktree_follows_gitdir(self):
        main = os.path.join(self.tmp.name, 'dev', 'EnB')
        gitdir = os.path.join(main, '.git', 'worktrees', 'wt1')
        os.makedirs(gitdir)
        with open(os.path.join(gitdir, 'commondir'), 'w') as f:
            f.write('../..\n')
        wt = os.path.join(self.tmp.name, 'elsewhere', 'wt1')
        os.makedirs(wt)
        with open(os.path.join(wt, '.git'), 'w') as f:
            f.write('gitdir: ' + gitdir.replace('\\', '/') + '\n')
        self.assertEqual(os.path.normcase(machine.main_checkout(wt)), os.path.normcase(os.path.abspath(main)))
        self.assertEqual(os.path.normcase(machine.base(wt)), os.path.normcase(os.path.join(self.tmp.name, 'dev')))
        self.assertEqual(machine.main_checkout(main), os.path.abspath(main))


def png(path, w, h, value=0, box=None):
    """A w x h RGB PNG of grey value, with box (x0, y0, x1, y1) white."""
    rows = []
    for y in range(h):
        row = bytearray([value] * (3 * w))
        if box and box[1] <= y < box[3]:
            for x in range(box[0], box[2]):
                row[3 * x: 3 * x + 3] = b'\xff\xff\xff'
        rows.append(bytes(row))
    bmp2png.write_png(path, w, h, rows)


def stamps(d, lines=('@1 CreateFileA(".\\a.ini", R, disposition 3) = ok',)):
    """The session's d3d8shot_stamps.log: by default one load event (a.ini found in the exe folder), the same in
    every run (the file layers' comparison needs a file event: none reads NOTHING COMPARED)."""
    with open(os.path.join(d, 'd3d8shot_stamps.log'), 'w') as f:
        f.write(''.join(f'  1 {x}\n' for x in lines))


_ONE_STAMPS = []


def one_stamps():
    """A stamps file with the default load event (stamps()), for a scenario dict built by hand."""
    if not _ONE_STAMPS:
        d = tempfile.mkdtemp()
        stamps(d)
        _ONE_STAMPS.append(os.path.join(d, 'd3d8shot_stamps.log'))
    return _ONE_STAMPS[0]


def make_run(scen_dir, run, scenario='scn', box=None, packets=('A 4', 'B 8'), drawlog=None):
    d = os.path.join(scen_dir, run)
    os.makedirs(d)
    png(os.path.join(d, 'shot_one_00010.png'), 64, 64, 10, box)
    if drawlog is not None:
        baseline.write_json(os.path.join(d, 'shot_one_00010.json'), drawlog)
    with open(os.path.join(d, 'e2e.log'), 'w') as f:
        f.write(f'00:00:00 scenario {scenario}\n00:00:01   shot one taken\n')
    with open(os.path.join(d, f'result-{scenario}.json'), 'w') as f:
        json.dump({'name': scenario, 'passed': True, 'expected_fail': None}, f)
    baseline.write_json(os.path.join(d, 'packets.json'), {scenario: list(packets)})
    stamps(d)
    files = {f: {'sha256': baseline.sha256_file(os.path.join(d, f)), 'bytes': os.path.getsize(os.path.join(d, f))}
             for f in sorted(os.listdir(d))}
    baseline.write_json(os.path.join(d, 'manifest.json'),
                        {'schema': 1, 'scenario': scenario, 'verdict': 'PASS', 'client': {'name': 'retail-00000000'},
                         'env': 'box-64x64', 'shots': [['one', 'shot_one_00010.png']], 'files': files,
                         **({'drawlogs': [['one', 'shot_one_00010.json']]} if drawlog is not None else {})})
    return d


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = self.tmp.name
        self.scen = os.path.join(self.store, 'runs', 'retail-00000000', 'box-64x64', 'scn')
        self.runs = [make_run(self.scen, '20261124-000001'),
                     make_run(self.scen, '20261124-000002', box=(0, 0, 8, 8)),
                     make_run(self.scen, '20261124-000003', box=(0, 0, 16, 8))]
        self.noise = baseline.write_noise(self.scen)

    def tearDown(self):
        self.tmp.cleanup()

    def verify(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(['verify', '--store', self.store] + list(extra))
        return rc, out.getvalue()

    def test_noise(self):
        s = self.noise['shots']['one']
        self.assertEqual(len(s['pairs']), 3)
        self.assertEqual(s['max_differ'], 8)        # 16x16 cells of 4x4 pixels: the 16x8 box covers 4 x 2
        self.assertTrue(self.noise['packets_equal'] and self.noise['verdicts_equal'])

    def test_clean_store_verifies(self):
        rc, out = self.verify()
        self.assertEqual(rc, 0, out)
        self.assertIn('3 runs', out)

    def test_corrupt_file(self):
        with open(os.path.join(self.runs[0], 'e2e.log'), 'a') as f:
            f.write('x')
        rc, out = self.verify()
        self.assertEqual(rc, 1)
        self.assertIn('SHA-256 differs', out)

    def test_lfs_pointer(self):
        with open(os.path.join(self.runs[1], 'shot_one_00010.png'), 'wb') as f:
            f.write(b'version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 1\n')
        rc, out = self.verify()
        self.assertEqual(rc, 1)
        self.assertIn('git lfs pull', out)
        self.assertNotIn('corrupt', out)

    def test_missing_and_extra(self):
        os.remove(os.path.join(self.runs[2], 'packets.json'))
        with open(os.path.join(self.runs[2], 'stray.txt'), 'w') as f:
            f.write('x')
        rc, out = self.verify()
        self.assertEqual(rc, 1)
        self.assertIn('packets.json: missing', out)
        self.assertIn('stray.txt: not in the manifest', out)

    def test_verify_run_same_and_diff(self):
        other = os.path.join(self.tmp.name, 'other')
        same = make_run(other, 'a', box=(0, 0, 4, 4))
        rc, out = self.verify('--run', same, '--client', 'retail-00000000', '--env', 'box-64x64')
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME', out)
        diff = make_run(other, 'b', box=(0, 0, 64, 64), packets=('A 4',))
        rc, out = self.verify('--run', diff)
        self.assertEqual(rc, 1)
        self.assertIn('scn: DIFF', out)
        self.assertIn('packets', out)

    def test_verify_run_against_a_replaced_folder(self):
        same = make_run(os.path.join(self.tmp.name, 'other'), 'a', box=(0, 0, 4, 4))
        baseline.write_json(os.path.join(self.scen, baseline.REPLACED_FILE), {'by': 'x-11111111', 'why': 'a repair'})
        rc, out = self.verify('--run', same, '--client', 'retail-00000000', '--env', 'box-64x64')
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: NOT COMPARABLE no reference any more: replaced by x-11111111 (a repair)', out)
        self.assertNotIn('scn: SAME', out)

    def test_verify_stored_run_leaves_itself_out(self):
        # retail against retail from the store: a stored run given by its manifest.json is compared with the other
        # stored runs and their own noise, not with itself (it would be its own best match, 0 cells); its nearest other
        # (000003, 16x8) differs in 256 - 8 cells
        odd = make_run(self.scen, '20261124-000004', box=(0, 0, 64, 64))
        baseline.write_noise(self.scen)
        rc, out = self.verify('--run', os.path.join(odd, 'manifest.json'))
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF shot one 248 cells (noise max 8)', out)
        self.assertIn('3 runs, the run itself left out', out)
        self.assertIn('left out of its own comparison in 1', out)

    def test_verify_stored_run_noise_is_the_others(self):
        # the noise is measured over the other runs alone: 000002 (box 8x8) against 000001 (none) and 000003 (16x8)
        # differs by 4 cells, within their 8; the stored noise.json (with 000002) would also allow 8, so the verdict
        # holds and the line says the run was left out
        rc, out = self.verify('--run', os.path.join(self.runs[1], 'manifest.json'))
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME', out)
        self.assertIn('2 runs, the run itself left out', out)
        nz = baseline.scenario_noise([e for e in baseline.run_entries(self.scen, 'scn')
                                      if not e['dir'].endswith('000002')])
        self.assertEqual(nz['shots']['one']['max_differ'], 8)
        self.assertEqual(nz['shots']['one']['runs'], ['20261124-000001', '20261124-000003'])

    def test_verify_only_stored_run_has_nothing_to_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            scen = os.path.join(tmp, 'runs', 'retail-00000000', 'box-64x64', 'scn')
            only = make_run(scen, '20261124-000001')
            baseline.write_noise(scen)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = baseline.main(['verify', '--store', tmp, '--run', os.path.join(only, 'manifest.json')])
            self.assertEqual(rc, 1, out.getvalue())
            self.assertIn('no other stored run to compare with', out.getvalue())

    def test_verify_run_outside_the_store_keeps_every_stored_run(self):
        other = os.path.join(self.tmp.name, 'other')
        same = make_run(other, 'a', box=(0, 0, 4, 4))
        rc, out = self.verify('--run', os.path.join(same, 'manifest.json'), '--client', 'retail-00000000',
                              '--env', 'box-64x64')
        self.assertEqual(rc, 0, out)
        self.assertIn('3 runs]', out)
        self.assertNotIn('left out', out)

    def test_verify_run_audio_only(self):
        # AU-01: --audio-only prints the audio verdict alone; packets and shots that differ do not count
        other = os.path.join(self.tmp.name, 'other')
        diff = make_run(other, 'b', box=(0, 0, 64, 64), packets=('A 4',))
        rc, out = self.verify('--run', diff, '--audio-only')
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: AUDIO NONE no audio stored', out)
        self.assertNotIn('packets', out)
        self.assertIn('--audio-only: 0 SAME, 0 RETAIL-UNSTABLE, 0 DIFF, 1 NONE', out)
        self.assertEqual(baseline.AUDIO_ONLY_WORD[baseline.RETAIL_UNSTABLE], 'RETAIL-UNSTABLE')


IDENT = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


def drawlog(n=4, fog=0, view_x=0.0, extra_at=None, cull=1, tex_hash='00000000000000aa'):
    """A synthetic d3d8shot draw log of n draws (d3d8shot.c Log_Draw's schema)."""
    view = list(IDENT)
    view[12] = view_x
    draws = []
    for i in range(n):
        draws.append({'i': i, 'call': 'DIP', 'prim': 4, 'prims': 10 + i, 'verts': 30 + i, 'stride': 32,
                      'fvf': 0x152, 'tex': [0, -1], 'view': 0, 'proj': 0, 'world': IDENT,
                      'rs': [1, cull, fog], 'ts': [[4, 2, 0], [1, 2, 1]]})
        if extra_at == i:
            draws.append({'i': i, 'call': 'DPUP', 'prim': 5, 'prims': 2, 'verts': 4, 'stride': 28, 'fvf': 0x144,
                          'tex': [-1, -1], 'view': 0, 'proj': 0, 'world': IDENT, 'rs': [0, 1, fog],
                          'ts': [[1, 2, 0], [1, 2, 1]]})
    return {'format': 'd3d8shot-drawlog 1', 'shot': 'one', 'frame': 10, 'counts': {'draws': len(draws)},
            'render_states': ['ZENABLE', 'CULLMODE', 'FOGCOLOR'], 'stage_states': ['COLOROP', 'COLORARG1', 'TEXCOORDINDEX'],
            'textures': [{'id': 0, 'type': 3, 'w': 64, 'h': 64, 'format': 21, 'levels': 1, 'usage': 0, 'pool': 1,
                          'hash': tex_hash}],
            'views': [view], 'projections': [IDENT], 'sets': [{'draw': 0, 'view': 0}, {'draw': 0, 'proj': 0}],
            'draws': draws}


def bits_of(x):
    """A float's binary32 bits as the draw log writes them."""
    return struct.pack('>f', x).hex()


def with_bits(lg):
    """drawlog() as a format 2 log: every float's bits beside its decimal (d3d8shot.c Buf_Bits)."""
    lg['format'] = 'd3d8shot-drawlog 2'
    for k in ('views', 'projections'):
        lg[f'{k}_bits'] = [[bits_of(x) for x in m] for m in lg[k]]
    for d in lg['draws']:
        d['world_bits'] = [bits_of(x) for x in d['world']]
        d['rs_bits'] = {n: bits_of(float(d['rs'][i])) for i, n in enumerate(lg['render_states'])
                        if n in baseline.FLOAT_STATES}
        for t in d.get('texm', []):
            t['m_bits'] = [bits_of(x) for x in t['m']]
    return lg


def one_ulp(h):
    return f'{int(h, 16) + 1:08x}'


SCENE_VIEW = [0.5176, 0.1964, -0.8327, 0, -0.8556, 0.1188, -0.5038, 0, 0.0, 0.9733, 0.2296, 0, 14.6, -18.1, 36.5, 1]
UI_VIEW = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 10.0, 1]       # the 2D layer's: rotation identity, z moved


def skin_log(order=range(6), n=6, tagged=True, blend=0, zwrite=1, view=SCENE_VIEW, views_at=None, fvf=0x252,
             world=IDENT, bits=True, zenable=1, prim=4, projs_at=None):
    """A draw log with N skin-renderer-like draws (DIP, triangle list, FVF 0x252, stride 44, identity world, opaque,
    Z-writing, a scene camera, tagged "skin" as d3d8shot.c D3D8SHOT_DRAWTAG_SKIN writes it) in ORDER, then one other
    draw; views_at: {draw: view index} to put some draws under a second view."""
    draws = []
    for k in range(n):
        d = {'i': k, 'call': 'DIP', 'prim': prim, 'prims': 20 + k, 'verts': 40 + k, 'stride': 44, 'fvf': fvf,
             'tex': [0, -1], 'view': (views_at or {}).get(k, 0), 'proj': (projs_at or {}).get(k, 0),
             'world': list(world), 'rs': [zenable, zwrite, blend], 'ts': [[4, 2, 0], [1, 2, 1]]}
        if tagged:
            d['skin'] = 1
        draws.append(d)
    draws = [draws[k] for k in order]
    draws.append({'i': n, 'call': 'DIP', 'prim': 4, 'prims': 99, 'verts': 9, 'stride': 32, 'fvf': 0x152,
                  'tex': [0, -1], 'view': 0, 'proj': 0, 'world': list(IDENT), 'rs': [1, 1, 0], 'ts': [[4, 2, 0], [1, 2, 1]]})
    lg = {'format': 'd3d8shot-drawlog 1', 'shot': 'one', 'frame': 10, 'counts': {'draws': len(draws)},
          'render_states': ['ZENABLE', 'ZWRITEENABLE', 'ALPHABLENDENABLE'],
          'stage_states': ['COLOROP', 'COLORARG1', 'TEXCOORDINDEX'],
          'textures': [{'id': 0, 'type': 3, 'w': 64, 'h': 64, 'format': 21, 'levels': 1, 'usage': 0, 'pool': 1,
                        'hash': '4036a224c44a3f5f'}],
          'views': [list(view), list(SCENE_VIEW[:12]) + [1.0, 2.0, 3.0, 1]],
          'projections': [list(IDENT), [2.0] + list(IDENT[1:])],
          'sets': [], 'draws': draws}
    return with_bits(lg) if bits else lg


class SkinRule(unittest.TestCase):
    """#37: the skin renderer's draws may come in another order (baseline.skin_block_reorder); nothing else may"""
    MOVED = (0, 1, 3, 4, 2, 5)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, lg):
        self.n += 1
        path = os.path.join(self.tmp.name, f'log{self.n}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(lg, f)
        return baseline.load_drawlog(path)

    def diff(self, **kw):
        notes = []
        a = self.load(skin_log(**kw))
        b = self.load(skin_log(order=self.MOVED, **kw))
        return baseline.drawlog_exact_diff(a, b, notes), notes

    def test_tagged_skin_block_reordered(self):
        d, notes = self.diff()
        self.assertIsNone(d)
        self.assertEqual(notes, ['3 skin draws in another order'])
        self.assertEqual(baseline.skin_note(['bought: ' + notes[0]]),
                         'skin draw order (#37): bought: 3 skin draws in another order')
        self.assertEqual(baseline.skin_note([]), '')

    def test_another_draw_in_the_block_differs(self):
        a = self.load(skin_log())
        lg = skin_log(order=self.MOVED)
        lg['draws'][2]['prims'] = 77
        self.assertIn('prims', baseline.drawlog_exact_diff(a, self.load(lg)))

    def test_not_relaxed(self):
        cases = {'untagged (a log from before the tag)': dict(tagged=False),
                 'alpha blended (the sorting renderer, particles)': dict(blend=1),
                 'not Z-writing': dict(zwrite=0),
                 'the 2D layer\'s view': dict(view=UI_VIEW),
                 'the identity view (camera-space particles)': dict(view=IDENT),
                 'another FVF': dict(fvf=0x152),
                 'a world of its own': dict(world=IDENT[:12] + [1.0, 0.0, 0.0, 1]),
                 'format 1 (decimals only)': dict(bits=False, tagged=False),
                 'Z test off': dict(zenable=0),
                 'not a triangle list (a strip)': dict(prim=5)}
        for what, kw in cases.items():
            with self.subTest(what):
                d, notes = self.diff(**kw)
                self.assertIsNotNone(d)
                self.assertEqual(notes, [])

    def test_a_view_change_splits_the_run(self):
        # draws 3-5 under the second view: 2 and 3 swapped across the change are not one run, so not relaxed
        d, notes = self.diff(views_at={3: 1, 4: 1, 5: 1})
        self.assertIsNotNone(d)
        # a reorder inside each camera's own run still is
        a = self.load(skin_log(views_at={3: 1, 4: 1, 5: 1}))
        b = self.load(skin_log(order=(1, 0, 2, 4, 3, 5), views_at={3: 1, 4: 1, 5: 1}))
        notes = []
        self.assertIsNone(baseline.drawlog_exact_diff(a, b, notes))
        self.assertEqual(notes, ['4 skin draws in another order'])

    def test_a_projection_change_splits_the_run(self):
        d, notes = self.diff(projs_at={3: 1, 4: 1, 5: 1})
        self.assertIsNotNone(d)
        self.assertEqual(notes, [])

    def test_one_sided_tag(self):
        """a tag in one log only: no reorder, and the tag itself is no difference"""
        untagged = self.load(skin_log(tagged=False))
        self.assertIsNone(baseline.drawlog_exact_diff(untagged, self.load(skin_log())))
        notes = []
        self.assertIsNotNone(baseline.drawlog_exact_diff(untagged, self.load(skin_log(order=self.MOVED)), notes))
        self.assertIsNotNone(baseline.drawlog_exact_diff(self.load(skin_log(order=self.MOVED)), untagged, notes))
        self.assertEqual(notes, [])

    def run_of(self, lg, verdict='PASS'):
        path = os.path.join(self.tmp.name, f'run{self.n}.json')
        self.n += 1
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(lg, f)
        return {'verdict': verdict, 'packets_2way': [], 'packets_1way': [], 'shots': {}, 'drawlogs': {'bought': path},
                'audio_by_cut': {'stored': None}, 'db': {}, 'build': None, 'stamps': one_stamps()}

    def test_note_on_same_and_diff_lines(self):
        a, b = self.run_of(skin_log()), self.run_of(skin_log(order=self.MOVED))
        same, diffs, summary = baseline.exact_compare_scenario(a, b, mask={})
        self.assertTrue(same)
        self.assertIn('skin draw order (#37): bought: 3 skin draws in another order', summary)
        c = self.run_of(skin_log(order=self.MOVED), verdict='FAIL')
        same, diffs, summary = baseline.exact_compare_scenario(a, c, mask={})
        self.assertFalse(same)
        self.assertIn('verdict PASS vs FAIL', diffs[0])
        self.assertIn('skin draw order (#37)', summary)            # the DIFF line keeps the note

    def test_exact_pairs_keep_the_note_on_diff(self):
        def run(lg, verdict='PASS'):
            return {'scenarios': {'sb_buysell': self.run_of(lg, verdict)}, 'build': None, 'audio_cut': 'end'}
        pairs = baseline.exact_pairs([('r1', run(skin_log())), ('r2', run(skin_log(order=self.MOVED))),
                                      ('r3', run(skin_log(order=self.MOVED), 'FAIL'))])
        res = {(a, b): r['sb_buysell'] for a, b, r in pairs}
        self.assertTrue(res[('r1', 'r2')][0])
        self.assertIn('skin draw order (#37)', res[('r1', 'r2')][1])
        self.assertFalse(res[('r1', 'r3')][0])
        self.assertIn('verdict PASS vs FAIL', res[('r1', 'r3')][1])
        self.assertIn('(', res[('r1', 'r3')][1])
        self.assertIn('skin draw order (#37)', res[('r1', 'r3')][1])

    def test_verify_line_takes_the_note_of_another_stored_run(self):
        plain = ({'run': 'a'}, True, [], '149 packets, 3 shots equal', {})
        ruled = ({'run': 'b'}, True, [], '149 packets, 3 shots equal, skin draw order (#37): bought: 5 skin draws '
                 'in another order', {})
        self.assertEqual(baseline.same_line(plain, [plain, ruled]), ruled[3])
        self.assertEqual(baseline.same_line(ruled, [plain, ruled]), ruled[3])
        self.assertEqual(baseline.same_line(plain, [plain]), plain[3])

    def test_format1_world_with_none(self):
        lg = skin_log(bits=False)
        lg['draws'][0]['world'] = [None] * 16
        a = self.load(lg)
        self.assertFalse(baseline._skin_draw(a['draws'][0]))      # no crash, not a skin draw
        lg = skin_log(bits=False)
        self.assertTrue(baseline._skin_draw(self.load(lg)['draws'][0]))     # decimals alone suffice when tagged


class DrawLogBits(unittest.TestCase):
    """d3d8shot-drawlog 2 (O-DRW-3): floats compared as bits when both logs have them, else the decimals."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def log(self, edit=None, bits=True, **kw):
        """load_drawlog of drawlog(**kw), with a float render state and a texture matrix; EDIT(log) before writing."""
        lg = drawlog(**kw)
        lg['render_states'] = lg['render_states'] + ['FOGSTART']
        for d in lg['draws']:
            d['rs'] = d['rs'] + [100.0]
        lg['texture_matrices'] = 1
        lg['draws'][1]['texm'] = [{'s': 1, 'ttf': 2, 'tci': 0, 'm': [0.9] + IDENT[1:]}]
        for d in lg['draws']:                   # drawlog() shares IDENT: EDIT writes into these
            d['world'] = list(d['world'])
        lg['projections'] = [list(IDENT)]
        lg['draws'][2]['world'] = IDENT[:12] + [0.70710677, 0.0, -0.0, 1]
        if bits:
            with_bits(lg)
        if edit:
            edit(lg)
        return self.load(lg)

    def load(self, lg):
        self.n += 1
        path = os.path.join(self.tmp.name, f'log{self.n}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(lg, f)
        return baseline.load_drawlog(path)

    def diff(self, edit, **kw):
        return baseline.drawlog_exact_diff(self.log(), self.log(edit, **kw))

    def test_parsed(self):
        a = self.log()
        self.assertTrue(a['has_bits'])
        b = a['draws'][2][1]['bits']
        self.assertEqual(b['world'][12:15], ('3f3504f3', '00000000', '80000000'))
        self.assertEqual(b['view'][0], '3f800000')
        self.assertEqual(b['rs.FOGSTART'], '42c80000')
        self.assertEqual(a['draws'][1][1]['bits']['texm'][1][0], '3f666666')
        self.assertEqual(a['set_bits'], [b['view'], b['proj']])
        self.assertEqual(a['draws'][2][1]['world'][12], 0.70710677)           # the decimals are still there
        self.assertEqual(baseline.float_of_bits('bf3504f3'), -baseline.float_of_bits('3f3504f3'))
        self.assertAlmostEqual(baseline.float_of_bits('3f3504f3'), 0.7071067, places=6)
        old = self.log(bits=False)
        self.assertFalse(old['has_bits'])
        self.assertNotIn('set_bits', old)
        self.assertNotIn('bits', old['draws'][0][1])

    def test_a_format_2_log_without_bits_is_an_error(self):
        for key in ('views_bits', 'projections_bits'):
            with self.assertRaises(SystemExit, msg=key):
                self.log(lambda lg: lg.pop(key))
        for name, edit in (('world_bits', lambda d: d.pop('world_bits')),
                           ('short', lambda d: d['world_bits'].pop()),
                           ('not hex', lambda d: d['world_bits'].__setitem__(0, '1.0')),
                           ('rs_bits', lambda d: d.pop('rs_bits'))):
            with self.assertRaises(SystemExit, msg=name):
                self.log(lambda lg: edit(lg['draws'][0]))
        with self.assertRaises(SystemExit):
            self.log(lambda lg: lg['draws'][1]['texm'][0].pop('m_bits'))
        with self.assertRaises(SystemExit):
            self.log(lambda lg: lg.__setitem__('format', 'd3d8shot-drawlog 3'))

    def test_one_ulp_the_decimals_do_not_show(self):
        def edit(lg):
            w = lg['draws'][2]['world_bits']
            w[12] = one_ulp(w[12])              # the decimal stays: "%.7g" prints both the same
        self.assertEqual(self.diff(edit), 'draw 2 world[12]: 0.70710677 (3f3504f3) vs 0.70710677 (3f3504f4)')
        for name, m in (('views_bits', 'draw 0 view[0]'), ('projections_bits', 'draw 0 proj[0]')):
            def cam(lg, name=name):
                lg[name][0][0] = one_ulp(lg[name][0][0])
            self.assertEqual(self.diff(cam), f'{m}: 1 (3f800000) vs 1 (3f800001)')

        def texm(lg):
            lg['draws'][1]['texm'][0]['m_bits'][0] = '3f666667'
        self.assertEqual(self.diff(texm), 'draw 1 texm stage 1 m[0]: 0.9 (3f666666) vs 0.9 (3f666667)')

        def fog(lg):
            lg['draws'][3]['rs_bits']['FOGSTART'] = '42c80001'
        self.assertEqual(self.diff(fog), 'draw 3 rs.FOGSTART: 100.0 (42c80000) vs 100.0 (42c80001)')

    def test_sets_compare_bits(self):
        a, b = self.log(), self.log()
        b['set_bits'][1] = ('3f800001',) + b['set_bits'][1][1:]
        self.assertEqual(baseline.drawlog_exact_diff(a, b), 'sets[1] proj[0]: 1 (3f800000) vs 1 (3f800001)')

    def test_signed_zero_and_nan(self):
        def zero(lg):
            lg['draws'][2]['world_bits'][14] = '00000000'       # -0 became +0: the same decimal, other bits
        self.assertIn('(80000000) vs -0.0 (00000000)', self.diff(zero))

        def nan(lg):
            lg['draws'][0]['world'] = [None] + IDENT[1:]
            lg['draws'][0]['world_bits'][0] = '7fc00000'
        self.assertIsNone(baseline.drawlog_exact_diff(self.log(nan), self.log(nan)))

    def test_old_and_new_compare_decimals(self):
        old = self.log(bits=False)

        def ulp(lg):
            lg['draws'][2]['world_bits'][12] = '3f3504f4'
        for a, b in ((old, self.log(ulp)), (self.log(ulp), old), (old, self.log(bits=False))):
            self.assertIsNone(baseline.drawlog_exact_diff(a, b))
            c = baseline.compare_drawlogs(a, b)
            self.assertEqual((c['fields'], c['bad'], c['unmatched']), ({}, {}, 0))
        moved = self.log(lambda lg: lg['draws'][0]['world'].__setitem__(12, 5.0), bits=False)
        self.assertEqual(baseline.drawlog_exact_diff(self.log(), moved), 'draw 0 world[12]: 0 vs 5.0')

    def test_tolerant_compare_reads_the_bits(self):
        def far(lg):                            # a translation whose 7 digits hide 0.004
            lg['draws'][0]['world'][12] = 50000.0
            lg['draws'][0]['world_bits'][12] = bits_of(50000.0)

        def farther(lg):
            far(lg)
            lg['draws'][0]['world_bits'][12] = one_ulp(bits_of(50000.0))
        c = baseline.compare_drawlogs(self.log(far), self.log(farther))
        self.assertEqual(c['matrix']['world'], 0.00390625)
        self.assertEqual(c['bad']['world'][:2], [1, 0])

        def fog(lg):
            lg['draws'][3]['rs_bits']['FOGSTART'] = '42c80001'
        self.assertEqual(baseline.compare_drawlogs(self.log(), self.log(fog))['fields'], {'rs.FOGSTART': 3})
        nan = lambda lg: lg['draws'][0]['world_bits'].__setitem__(0, '7fc00000')       # noqa: E731
        self.assertEqual(baseline.compare_drawlogs(self.log(), self.log(nan))['matrix']['world'], float('inf'))
        self.assertIs(baseline.multiset_verdict(self.log(), [self.log()])[0], True)
        reasons = set()
        self.assertIs(baseline.multiset_verdict(self.log(fog), [self.log()], reasons)[0], False)
        self.assertIn('states:rs.FOGSTART', reasons)
        self.assertIs(baseline.multiset_verdict(self.log(fog), [self.log(bits=False)])[0], True)

    def test_noise_identical(self):
        def write(name, edit=None, bits=True):
            d = os.path.join(self.tmp.name, name)
            os.makedirs(d)
            lg = with_bits(drawlog()) if bits else drawlog()
            if edit:
                edit(lg)
            path = os.path.join(d, 'shot_one_00010.json')
            baseline.write_json(path, lg)
            return path

        def ulp(lg):
            lg['draws'][0]['world_bits'][0] = '3f800001'
        a, b, c, old = write('a'), write('b'), write('c', ulp), write('old', bits=False)
        self.assertTrue(baseline.drawlog_noise({'a': a, 'b': b}, ['a', 'b'])['identical'])
        self.assertFalse(baseline.drawlog_noise({'a': a, 'c': c}, ['a', 'c'])['identical'])
        self.assertTrue(baseline.drawlog_noise({'a': a, 'c': c, 'old': old}, ['a', 'c', 'old'])['identical'])


class DrawLogs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = self.tmp.name
        self.scen = os.path.join(self.store, 'runs', 'retail-00000000', 'box-64x64', 'scn')

    def tearDown(self):
        self.tmp.cleanup()

    def stored(self, *logs):
        for k, lg in enumerate(logs):
            make_run(self.scen, f'20261124-00000{k + 1}', drawlog=lg)
        return baseline.write_noise(self.scen)['shots']['one'].get('drawlog')

    def check(self, log):
        other = os.path.join(self.tmp.name, 'other')
        mine = make_run(other, f'r{len(os.listdir(other)) if os.path.isdir(other) else 0}', drawlog=log)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(['verify', '--store', self.store, '--run', mine, '--client', 'retail-00000000',
                                '--env', 'box-64x64'])
        return rc, out.getvalue()

    def test_identical_runs(self):
        nz = self.stored(drawlog(), drawlog(), drawlog())
        self.assertTrue(nz['identical'])
        self.assertEqual((nz['draws'], nz['varying'], nz['unmatched_max']), ([4, 4], [], 0))
        self.assertEqual(nz['matrix_spread']['view'], 0.0)
        rc, out = self.check(drawlog())
        self.assertEqual(rc, 0, out)
        self.assertIn('draw logs 1 of 1 the same', out)

    def test_frame_number_is_not_a_difference(self):
        a, b = drawlog(), drawlog()
        b['frame'] = 99
        self.assertTrue(self.stored(a, b)['identical'])

    def test_varying_field_allowed_other_field_not(self):
        nz = self.stored(drawlog(fog=0), drawlog(fog=0), drawlog(fog=7))
        self.assertFalse(nz['identical'])
        self.assertEqual(nz['varying'], ['rs.FOGCOLOR'])
        rc, out = self.check(drawlog(fog=9))            # a value no stored run had, in a field that varies
        self.assertEqual(rc, 0, out)
        rc, out = self.check(drawlog(cull=3))
        self.assertEqual(rc, 1, out)
        self.assertIn('draw log one', out)
        self.assertIn('first difference draw 0', out)
        self.assertIn('rs.CULLMODE', out)
        self.assertIn('1 fields differ in 4 of 4 paired draws', out)
        self.assertIn('as a multiset: 1 draw states not stored, 1 stored ones missing', out)

    def test_multiset_draw_order_and_lod(self):
        def lod(log, i, prims):                         # draw i at another LOD (asteroids of a playback)
            log['draws'][i]['prims'], log['draws'][i]['verts'] = prims, 3 * prims
            return log

        def tex(log, i):                                # draw i with a texture of its own (a separate object)
            log['textures'].append(dict(log['textures'][0], id=1, hash=f'{i:016x}'))
            log['draws'][i]['tex'] = [len(log['textures']) - 1, -1]
            return log
        base = lambda: tex(tex(tex(drawlog(), 1), 2), 3)        # noqa: E731
        self.stored(base(), base(), base())
        moved = base()
        moved['draws'] = moved['draws'][::-1]           # the same draws in another order
        rc, out = self.check(moved)
        self.assertEqual(rc, 0, out)
        self.assertIn('draw logs 1 of 1 the same (1 as a multiset)', out)
        rc, out = self.check(lod(base(), 2, 99))
        self.assertEqual(rc, 0, out)
        self.assertIn('(1 as a multiset)', out)
        ok, text = baseline.drawlog_verdict(baseline.drawlog_path(os.path.join(self.tmp.name, 'other', 'r1',
                                                                               'shot_one_00010.png')),
                                            [os.path.join(self.scen, r, 'shot_one_00010.json')
                                             for r in baseline.stored_runs(self.scen)], None)
        self.assertTrue(ok, text)
        self.assertIn('in order: first difference draw 2', text)
        self.assertIn('2 fields differ in 1 of 4 paired draws', text)

    def test_multiset_counts_and_still_draws(self):
        self.stored(drawlog(), drawlog())
        rc, out = self.check(drawlog(n=6))               # two draws more of a state: no stored run varies so
        self.assertEqual(rc, 1, out)
        self.assertIn('draw counts per state 2 apart (stored runs up to 0)', out)
        log = drawlog()
        log['draws'] = log['draws'][::-1]
        log['draws'][0]['world'] = IDENT[:12] + [5.0, 0, 0, 1]
        rc, out = self.check(log)
        self.assertEqual(rc, 1, out)
        self.assertIn('world matrices of 1 draws out of the stored spread', out)

    def test_texture_identity(self):
        self.stored(drawlog(), drawlog())
        rc, out = self.check(drawlog(tex_hash='00000000000000bb'))
        self.assertEqual(rc, 1, out)
        self.assertIn('tex0.hash', out)

    def test_matrix_tolerance_from_the_spread(self):
        nz = self.stored(drawlog(view_x=0.0), drawlog(view_x=0.01), drawlog(view_x=0.005))
        self.assertAlmostEqual(nz['matrix_spread']['view'], 0.01, places=6)
        self.assertEqual(nz['varying'], [])             # matrices are not fields
        rc, out = self.check(drawlog(view_x=0.024))     # 0.014 from the nearest stored run: within 1.5 x 0.01
        self.assertEqual(rc, 0, out)
        rc, out = self.check(drawlog(view_x=0.5))
        self.assertEqual(rc, 1, out)
        self.assertIn('view in 4 draws from draw 0', out)

    def test_matrix_tolerance_is_per_draw(self):
        def moved(log, i, x):                           # draw i's world translated by x (an object that moves)
            log['draws'][i]['world'] = IDENT[:12] + [x, 0, 0, 1]
            return log
        nz = self.stored(moved(drawlog(), 2, 0.0), moved(drawlog(), 2, 100.0), moved(drawlog(), 2, 300.0))
        self.assertEqual(nz['matrix_spread']['world'], 300.0)
        self.assertEqual(sorted(nz['matrix_draws']['20261124-000001']), ['2'])
        rc, out = self.check(moved(drawlog(), 2, 500.0))     # the moving draw within its own spread
        self.assertEqual(rc, 0, out)
        rc, out = self.check(moved(moved(drawlog(), 2, 0.0), 1, 1.0))   # a still draw moved: the floor holds it
        self.assertEqual(rc, 1, out)
        self.assertIn('matrices world in 1 draws from draw 1', out)

    def test_extra_draw_aligned_not_shifted(self):
        self.stored(drawlog(), drawlog())
        rc, out = self.check(drawlog(extra_at=1))
        self.assertEqual(rc, 1, out)
        self.assertIn('5 draws, stored 4', out)
        self.assertIn('1 without a partner from draw 2', out)
        self.assertNotIn('first difference', out)       # the draws after the extra one still pair up

    def test_draw_count_varying_in_the_store_allowed(self):
        nz = self.stored(drawlog(), drawlog(extra_at=1), drawlog())
        self.assertEqual((nz['draws'], nz['unmatched_max']), ([4, 5], 1))
        rc, out = self.check(drawlog(extra_at=1))
        self.assertEqual(rc, 0, out)

    def test_old_runs_without_draw_logs(self):
        self.stored(None, None)
        rc, out = self.check(drawlog())
        self.assertEqual(rc, 0, out)
        self.assertIn('no draw log stored for 1', out)
        self.assertNotIn('drawlog', json.dumps(baseline.read_json(os.path.join(self.scen, 'noise.json'))))

    def test_run_without_its_draw_log(self):
        self.stored(drawlog(), drawlog())
        rc, out = self.check(None)
        self.assertEqual(rc, 1, out)
        self.assertIn('no draw log in the run', out)

    def test_retail_unstable_when_retail_fails_its_own_leave_one_out_the_same_way(self):
        # brief CS2 (c2): one stored run has two draws more of the one state; left out, it fails the others' draw
        # counts. A run far out in the draw counts only is RETAIL-UNSTABLE (exit 4), never SAME, never DIFF
        self.stored(drawlog(4), drawlog(4), drawlog(6))
        loo = baseline.drawlog_stability([os.path.join(self.scen, r, 'shot_one_00010.json')
                                          for r in sorted(os.listdir(self.scen)) if r.startswith('2026')])
        self.assertEqual([(r, w) for r, _, w in loo], [('20261124-000003', {'draws'})])
        rc, out = self.check(drawlog(12))
        self.assertEqual(rc, 4, out)
        self.assertIn('scn: RETAIL-UNSTABLE draw log one', out)
        self.assertIn('leave one out, for draws: 20261124-000003', out)
        self.assertIn('1 RETAIL-UNSTABLE', out)
        rc, out = self.check(drawlog(6))                # within what two stored runs differ by: SAME
        self.assertEqual(rc, 0, out)

    def test_retail_stable_mismatch_stays_diff(self):
        self.stored(drawlog(4), drawlog(4), drawlog(4))
        self.assertEqual(baseline.drawlog_stability(
            [os.path.join(self.scen, r, 'shot_one_00010.json') for r in sorted(os.listdir(self.scen))
             if r.startswith('2026')]), [])
        rc, out = self.check(drawlog(12))
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF draw log one', out)
        self.assertNotIn('RETAIL-UNSTABLE', out)

    def test_unstable_elsewhere_does_not_cover_another_difference(self):
        # retail's third run differs in FOGCOLOR (left out it fails), the run in CULLMODE, which retail agrees on
        self.stored(drawlog(fog=0), drawlog(fog=0), drawlog(fog=7))
        rc, out = self.check(drawlog(cull=3))
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF draw log one', out)
        self.assertIn('the stored runs, leave one out, differ only in draws, states:rs.FOGCOLOR)', out)
        self.assertFalse(baseline.drawlog_unstable(set(), [('r', '', {'draws'})]))
        self.assertTrue(baseline.drawlog_unstable({'draws'}, [('r', '', {'draws', 'cams'})]))
        self.assertFalse(baseline.drawlog_unstable({'draws', 'textures'}, [('r', '', {'draws'})]))


LOOT = ['SET_TARGET 12', 'LOOT_HULK_PERMISSION 8']


def loot(takes, size=20):
    return LOOT + [f'INVENTORY_MOVE {size}'] * takes + ['OPEN_INTERFACE 6']


class TextureMatrices(unittest.TestCase):
    """The draw log's texm record (d3d8shot.c Log_Tex_Matrices): read by load_drawlog, compared by the exact
    comparison, left to the exact comparison by the tolerant one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, texm=None, logged=True, draw=2):
        """drawlog() with draw DRAW's texm [(stage, ttf, tci, m[12])], written by a logger that records it or not."""
        lg = drawlog()
        if logged:
            lg['texture_matrices'] = 1
        if texm:
            lg['draws'][draw]['texm'] = [{'s': s, 'ttf': ttf, 'tci': tci, 'm': IDENT[:12] + [x] + IDENT[13:]}
                                         for s, ttf, tci, x in texm]
        path = os.path.join(self.tmp.name, 'log.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(lg, f)
        return baseline.load_drawlog(path)

    def test_loaded(self):
        a = self.load([(1, 2, 0x20000, 0.5)])
        self.assertTrue(a['texm_logged'])
        self.assertEqual(a['draws'][2][1]['texm'][1][:2], (2, 0x20000))
        self.assertEqual(a['draws'][2][1]['texm'][1][2][12], 0.5)
        self.assertNotIn('texm', a['draws'][0][1])
        self.assertFalse(self.load(logged=False)['texm_logged'])

    def test_exact_compare(self):
        a = self.load([(0, 2, 0, 0.858)])
        self.assertIsNone(baseline.drawlog_exact_diff(a, self.load([(0, 2, 0, 0.858)])))
        self.assertEqual(baseline.drawlog_exact_diff(a, self.load([(0, 2, 0, 0.326)])),
                         'draw 2 texm stage 0 m[12]: 0.858 vs 0.326')
        self.assertEqual(baseline.drawlog_exact_diff(a, self.load([(0, 3, 0, 0.858)])),
                         'draw 2 texm stage 0 ttf: 2 vs 3')
        self.assertEqual(baseline.drawlog_exact_diff(a, self.load([(0, 2, 1, 0.858)])),
                         'draw 2 texm stage 0 tci: 0 vs 1')
        self.assertIn('draw 2 texm stage 1: only in B (the other stage has it off)',
                      baseline.drawlog_exact_diff(a, self.load([(0, 2, 0, 0.858), (1, 2, 0, 0.0)])))

    def test_a_log_without_texture_matrices_is_not_the_same(self):
        a, old = self.load([(0, 2, 0, 0.5)]), self.load(logged=False)
        self.assertIn('written without texture matrices', baseline.drawlog_exact_diff(a, old))
        self.assertIsNone(baseline.drawlog_exact_diff(self.load(), old))       # no stage transforms: nothing missing

    def unread(self, ttf, at, value, bits=False):
        """A log whose draw 2 has stage 1 under TTF with the camera-space position (0x20000), m[AT] = VALUE."""
        lg = drawlog()
        lg['texture_matrices'] = 1
        m = list(IDENT)
        m[at] = value
        t = {'s': 1, 'ttf': ttf, 'tci': 0x20000, 'm': m}
        lg['draws'][2]['texm'] = [t]
        if bits:
            lg['format'] = 'd3d8shot-drawlog 2'
            for k in ('views', 'projections'):
                lg[k + '_bits'] = [[struct.pack('>f', x).hex() for x in v] for v in lg.get(k, [])]
            for d in lg['draws']:
                d['world_bits'] = [struct.pack('>f', x).hex() for x in d['world']]
                for tt in d.get('texm', []):
                    tt['m_bits'] = [struct.pack('>f', x).hex() for x in tt['m']]
        path = os.path.join(self.tmp.name, f'u{ttf}-{at}-{value}-{bits}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(lg, f)
        return baseline.load_drawlog(path)

    def test_unread_columns_are_not_compared(self):
        # sp_land's draw 42 (#38): stage 1, COUNT2 over the camera-space position, the unwritten elements of columns
        # 2 and 3 hold stack garbage (pointer-like, as floats) that differs from run to run
        for bits in (False, True):
            for at in (2, 3, 6, 7, 10, 11, 14, 15):
                self.assertIsNone(baseline.drawlog_exact_diff(self.unread(2, at, 1.7e-34, bits),
                                                              self.unread(2, at, 3.9e-31, bits)), (at, bits))
            for at in (0, 1, 4, 5, 8, 9, 12, 13):           # columns 0 and 1 are read
                self.assertIn(f'texm stage 1 m[{at}]', baseline.drawlog_exact_diff(
                    self.unread(2, at, 0.25, bits), self.unread(2, at, 0.5, bits)) or '', (at, bits))
        # COUNT1 reads column 0 only; COUNT3 columns 0-2
        self.assertIsNone(baseline.drawlog_exact_diff(self.unread(1, 1, 0.25), self.unread(1, 1, 0.5)))
        self.assertIsNotNone(baseline.drawlog_exact_diff(self.unread(3, 2, 0.25), self.unread(3, 2, 0.5)))
        self.assertIsNone(baseline.drawlog_exact_diff(self.unread(3, 3, 0.25), self.unread(3, 3, 0.5)))
        # COUNT4, and COUNT2 | PROJECTED (0x102): every element compared
        for ttf in (4, 0x102):
            self.assertIsNotNone(baseline.drawlog_exact_diff(self.unread(ttf, 15, 0.25), self.unread(ttf, 15, 0.5)))
        # the flags themselves are compared first
        self.assertEqual(baseline.drawlog_exact_diff(self.unread(2, 15, 0.25), self.unread(3, 15, 0.25)),
                         'draw 2 texm stage 1 ttf: 2 vs 3')

    def test_unread_rule_negatives(self):
        # COUNT1 reads column 0: a difference there stays one
        for at in (0, 4, 8, 12):
            self.assertIn(f'texm stage 1 m[{at}]', baseline.drawlog_exact_diff(self.unread(1, at, 0.25),
                                                                             self.unread(1, at, 0.5)) or '')
        # PROJECTED with COUNT1 or COUNT3: nothing masked, the unread columns compared too
        for ttf, at in ((0x101, 3), (0x101, 1), (0x103, 3), (0x103, 15)):
            self.assertIn(f'texm stage 1 m[{at}]', baseline.drawlog_exact_diff(self.unread(ttf, at, 0.25),
                                                                             self.unread(ttf, at, 0.5)) or '', ttf)
        # a coordinate index that differs is a difference, whatever the masked columns hold
        a, b = self.unread(2, 3, 0.25), self.unread(2, 3, 0.25)
        b['draws'][2][1]['texm'][1] = (2, 0x10000, b['draws'][2][1]['texm'][1][2])
        self.assertEqual(baseline.drawlog_exact_diff(a, b), 'draw 2 texm stage 1 tci: 131072 vs 65536')

    def test_unread_rule_counted(self):
        import drawmask
        r = drawmask.new_report()
        self.assertIsNone(baseline.drawlog_exact_diff(self.unread(2, 6, 0.25, True), self.unread(2, 6, 0.5, True), report=r))
        self.assertEqual(r, {'elements': 8, 'records': 1, 'logs': 1, 'differed': 1})
        self.assertEqual(drawmask.report_text(r),
                         'draw-log masked: texm unread columns 8 elements of 1 record in 1 draw log (1 differed)')
        r2 = drawmask.new_report()
        self.assertIsNone(baseline.drawlog_exact_diff(self.unread(4, 6, 0.25), self.unread(4, 6, 0.25), report=r2))
        self.assertEqual(drawmask.report_text(r2), '')                  # COUNT4: nothing masked, nothing said

    def test_unread_rule_on_the_verdict_line(self):
        """exact_compare_scenario names what drawmask masked on a SAME line and on a DIFF line's notes."""
        def write(name, lg):
            path = os.path.join(self.tmp.name, name)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(lg, f)
            return path

        def run(value, shot_extra=None):
            lg = drawlog()
            lg['texture_matrices'] = 1
            m = list(IDENT)
            m[11] = value
            lg['draws'][2]['texm'] = [{'s': 1, 'ttf': 2, 'tci': 0x20000, 'm': m}]
            if shot_extra:                          # one draw more: a difference found after every pair compared
                lg['draws'].append(dict(lg['draws'][0]))
            return {'verdict': 'PASS', 'unread': [], 'packets_2way': [], 'packets_1way': [], 'shots': {},
                    'drawlogs': {'x': write(f'v{value}{shot_extra}.json', lg)}, 'audio_by_cut': {}, 'db': [],
                    'frames': 0, 'stamps': one_stamps()}
        total = {}
        same, diffs, summary = baseline.exact_compare_scenario(run(0.25), run(0.5), mask={}, draw_masked=total)
        self.assertTrue(same, diffs)
        self.assertIn('draw-log masked: texm unread columns 8 elements of 1 record in 1 draw log (1 differed)', summary)
        same, diffs, summary = baseline.exact_compare_scenario(run(0.25), run(0.5, True), mask={}, draw_masked=total)
        self.assertFalse(same)
        self.assertIn('draw-log masked: texm unread columns 8 elements of 1 record', summary)   # the DIFF's notes
        self.assertIn('draws vs', diffs[0])
        self.assertEqual(total, {'elements': 16, 'records': 2, 'logs': 2, 'differed': 2})

    def test_crash_record_compared(self):
        """The exact comparison compares the crash record (code, faulting instruction, address), not only the
        verdict, and names an expected crash on the line (#48's review)."""
        res = {'crash': ['CRASH: code C0000005 at 0075CC75 (address 00000005) stack: 00ACD0B3 0080ECE2'],
               'expect_crash': '^CRASH: code C0000005 at 0075CC75'}
        rec = baseline.crash_record(res)
        self.assertEqual(rec, ('code C0000005 at 0075CC75 (address 00000005)', res['expect_crash']))
        self.assertEqual(baseline.crash_record({'crash': []}), (None, None))

        def run(crash):
            return {'verdict': 'PASS', 'unread': [], 'packets_2way': [], 'packets_1way': [], 'shots': {},
                    'drawlogs': {}, 'audio_by_cut': {}, 'db': [], 'frames': 0, 'crash': crash, 'stamps': one_stamps()}
        same, diffs, summary = baseline.exact_compare_scenario(run(rec), run(rec), mask={})
        self.assertTrue(same, diffs)
        self.assertIn('crashed as expected (expect-crash): code C0000005 at 0075CC75 (address 00000005)', summary)
        other = ('code C0000005 at 0075CC80 (address 00000005)', res['expect_crash'])
        same, diffs, _ = baseline.exact_compare_scenario(run(rec), run(other), mask={})
        self.assertFalse(same)
        self.assertEqual(diffs[0], 'crash: code C0000005 at 0075CC75 (address 00000005) vs '
                                   'code C0000005 at 0075CC80 (address 00000005)')
        same, diffs, _ = baseline.exact_compare_scenario(run(rec), run((None, None)), mask={})
        self.assertIn('crash: code C0000005 at 0075CC75 (address 00000005) vs none', diffs)

    def test_drawmask_table(self):
        import drawmask
        self.assertEqual(sorted(drawmask.texm_unread(2)), [2, 3, 6, 7, 10, 11, 14, 15])
        self.assertEqual(sorted(drawmask.texm_unread(3)), [3, 7, 11, 15])
        for ttf in (0, 4, 0x100, 0x102, None, '2', True, False):
            self.assertEqual(drawmask.texm_unread(ttf), frozenset(), ttf)
        self.assertEqual(drawmask.mark([1, 2, 3], {1}), [1, drawmask.MARK, 3])
        self.assertIsNone(drawmask.mark(None, {1}))

    def test_tolerant_compare_ignores_them(self):
        c = baseline.compare_drawlogs(self.load([(0, 2, 0, 0.858)]), self.load([(0, 2, 0, 0.326)]))
        self.assertEqual((c['fields'], c['bad'], c['unmatched']), ({}, {}, 0))


class Packets(unittest.TestCase):
    """Brief CS3 (c9): a packet difference of the kind the stored retail runs differ in among themselves, leave one
    out (sp_combat's random loot: the number of INVENTORY_MOVE takes), is RETAIL-UNSTABLE; any other is DIFF."""

    def test_reasons(self):
        self.assertEqual(baseline.packet_reasons(loot(3), loot(3)), set())
        self.assertEqual(baseline.packet_reasons(loot(3), loot(5)), {'count:INVENTORY_MOVE'})
        self.assertEqual(baseline.packet_reasons(loot(3), loot(3, 24)), {'size:INVENTORY_MOVE'})
        swapped = [LOOT[1], LOOT[0]] + loot(3)[2:]
        self.assertEqual(baseline.packet_reasons(swapped, loot(3)), {'order'})
        # a count difference does not hide another packet's order
        self.assertEqual(baseline.packet_reasons([LOOT[1], LOOT[0]] + loot(2)[2:], loot(3)),
                         {'count:INVENTORY_MOVE', 'order'})
        self.assertEqual(baseline.packet_reasons(loot(3), loot(3)[:-1]), {'count:OPEN_INTERFACE'})

    def test_stability(self):
        stored = [('r1', loot(3)), ('r2', loot(3)), ('r3', loot(5))]
        self.assertEqual(baseline.packet_stability(stored), [('r3', {'count:INVENTORY_MOVE'}, 'r1')])
        self.assertEqual(baseline.packet_stability([('r1', loot(3)), ('r2', loot(3))]), [])
        self.assertEqual(baseline.packet_stability([('r1', loot(3))]), [])

    def test_verdict(self):
        stored = [('r1', loot(3)), ('r2', loot(4)), ('r3', loot(5))]
        self.assertIs(baseline.packet_verdict(loot(4), stored)[0], True)
        ok, text = baseline.packet_verdict(loot(7), stored)        # more takes: the kind retail varies in
        self.assertEqual(ok, baseline.RETAIL_UNSTABLE, text)
        self.assertIn('INVENTORY_MOVE x7 (x5)', text)
        self.assertIn('3 of the 3 stored runs, leave one out', text)
        ok, text = baseline.packet_verdict(loot(4, 24), stored)    # another size: retail agrees on it
        self.assertIs(ok, False, text)
        self.assertIn('INVENTORY_MOVE sizes 24 (20)', text)
        self.assertIn('differ only in count:INVENTORY_MOVE', text)
        ok, text = baseline.packet_verdict(loot(7) + ['CLIENT_CHAT 30'], stored)  # a packet retail never sends
        self.assertIs(ok, False, text)
        self.assertIn('CLIENT_CHAT x1 (x0)', text)
        stable = [('r1', loot(3)), ('r2', loot(3)), ('r3', loot(3))]
        ok, text = baseline.packet_verdict(loot(4), stable)         # retail always took three
        self.assertIs(ok, False, text)
        self.assertIn('the stored runs agree', text)
        self.assertIs(baseline.packet_verdict(loot(4), [('r1', loot(3))])[0], False)

    def test_verify_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            scen = os.path.join(tmp, 'runs', 'retail-00000000', 'box-64x64', 'scn')
            for k, n in enumerate((3, 3, 5)):
                make_run(scen, f'20261124-00000{k + 1}', packets=loot(n))
            baseline.write_noise(scen)

            def check(pk, name):
                run = make_run(os.path.join(tmp, 'other'), name, packets=pk)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = baseline.main(['verify', '--store', tmp, '--run', run])
                return rc, out.getvalue()
            rc, out = check(loot(6), 'a')
            self.assertEqual(rc, 4, out)
            self.assertIn('scn: RETAIL-UNSTABLE packets 9, stored 6/6/8: against 20261124-000003 only in INVENTORY_MOVE x6 (x5)', out)
            rc, out = check(loot(6) + ['CLIENT_CHAT 30'], 'b')
            self.assertEqual(rc, 1, out)
            self.assertIn('scn: DIFF packets 10', out)
            rc, out = check(loot(5), 'c')
            self.assertEqual(rc, 0, out)


class TestServerPackets(unittest.TestCase):
    """compare-runs' exact packets of a test server run (--testserver): both directions with their payloads, the
    scenario of each line from events.log, the line itself from testserver.log."""

    def run_dir(self, tmp, name, address, login='0a0b0c', t=100, tail=True):
        d = os.path.join(tmp, name)
        os.makedirs(d)
        packed = bytes(int(x) for x in reversed(address.split('.'))).hex()
        server = [f't=0 #1 server -- scenario "s", listening on {address}: auth 3800',
                  f't={t} #2 global#1 -- connected',
                  f't={t} #3 global#1 <- GLOBAL_CONNECT (0x006d) 3 bytes | 010203',
                  f't={t} #4 sector#1 -> CLIENT_REDIRECT (0x0036) 6 bytes (sector 1070 at {address}:3500) | 2e04{packed}',
                  f't={t} #5 Global connection #1: received LOGIN 0x0002, 3 bytes | {login}']
        with open(os.path.join(d, 'testserver.log'), 'w', newline='\r\n') as f:
            f.write('\n'.join(server) + '\n')
        read = server[:4] if tail else server        # e2e stops reading before the server's last line
        with open(os.path.join(d, 'events.log'), 'w') as f:
            f.write(f'    0.00 antprox {read[0]}\n    0.00 e2e     scenario a\n'
                    + ''.join(f'    1.00 antprox {x}\n' for x in read[1:]))
        return d

    def test_both_ways_with_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = baseline.exact_packets_dir(self.run_dir(tmp, 'one', '127.0.0.2'))
            self.assertEqual(one['a'], [
                'received global#1 GLOBAL_CONNECT (0x006d) 3 bytes | 010203',
                'sent sector#1 CLIENT_REDIRECT (0x0036) 6 bytes (sector 1070 at ADDR:3500) | 2e04xxxxxxxx',
                'received Global connection #1 LOGIN 0x0002, 3 bytes | 0a0b0c'])
            # another loopback address, another pace and e2e having read every line: the same
            two = baseline.exact_packets_dir(self.run_dir(tmp, 'two', '127.0.0.7', t=900, tail=False))
            self.assertIsNone(baseline.packet_exact_diff(one['a'], two['a']))
            three = baseline.exact_packets_dir(self.run_dir(tmp, 'three', '127.0.0.2', login='0a0bff'))
            self.assertEqual(baseline.packet_exact_diff(one['a'], three['a']),
                             'packets 3 vs 3: message 2: received Global connection #1 LOGIN 0x0002, 3 bytes: bytes 2')

    def test_without_the_server_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = self.run_dir(tmp, 'one', '127.0.0.2', tail=False)
            os.remove(os.path.join(d, 'testserver.log'))     # a stored run keeps events.log
            self.assertEqual(len(baseline.exact_packets_dir(d)['a']), 3)


class TestKeyExchanges(unittest.TestCase):
    """compare-runs --exact and verify --exact: the client's key exchanges, every byte (contract O-NET-1: every line the
    test server's log holds). The server logs them as no message, so exact_packets_dir leaves them out."""
    TCP, EA, LATE = '0102030405', 'a1a2a3a4a5', 'b1b2b3b4b5'

    def run_dir(self, tmp, name, tcp=TCP, ea=EA, late=LATE, scenarios=('a', 'b'), log=True, conn='global#1', early=False,
                events=True):
        """Scenario 1: the sign-in, a TCP and an EA-UDP exchange; scenario 2: one more, written after e2e's last read."""
        d = os.path.join(tmp, name)
        os.makedirs(d)
        said = lambda key: f' | {key}' if key else ''
        server = ['t=0 #1 server -- scenario "s", listening on 127.0.0.2: auth 3800',
                  f't=90 #2 {conn} -- key exchange done: RC4 both ways{said(tcp)}',
                  't=100 #3 global#1 <- GLOBAL_CONNECT (0x006d) 3 bytes | 010203',
                  f"t=120 #4 master#1 -- handshake done (session key exchanged with the server's RSA key)"
                  f'{said(ea)}',
                  't=130 #5 global#1 <- GLOBAL_PING (0x006e) 1 bytes | 01']
        if late is not None:
            server.append(f"t=140 #6 SectorServer connection #2: handshake done (session key exchanged with the server's "
                          f'RSA key){said(late)}')
        if log:
            with open(os.path.join(d, 'testserver.log'), 'w', newline='\r\n') as f:
                f.write('\n'.join(server) + '\n')
        with open(os.path.join(d, 'events.log'), 'w') as f:
            before = 2 if early else 1                      # early: the sign-in came before the first scenario's line
            f.write(''.join(f'    0.00 antprox {x}\n' for x in server[:before])
                    + f'    0.00 e2e     scenario {scenarios[0]}\n'
                    + ''.join(f'    1.00 antprox {x}\n' for x in server[before:4])
                    + ''.join(f'    2.00 e2e     scenario {n}\n' for n in scenarios[1:])
                    + f'    2.00 antprox {server[4]}\n')
        if not events:
            os.remove(os.path.join(d, 'events.log'))
        return d

    def diff(self, scenario='a', one=None, two=None):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = (baseline.scenario_keys(baseline.exact_keys_dir(d), d, scenario)
                    for d in (self.run_dir(tmp, 'one', **(one or {})), self.run_dir(tmp, 'two', **(two or {}))))
            return baseline.key_exchange_diff(a, b)

    def test_each_exchange_belongs_to_its_scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            keys = baseline.exact_keys_dir(self.run_dir(tmp, 'one'))
            self.assertEqual([n for n, _ in keys['a']['keys']], [2, 4])
            self.assertEqual([n for n, _ in keys['b']['keys']], [6])        # after e2e's last read
            self.assertEqual((keys['a']['after'], keys['b']['after']), ((), ('a',)))
            keys = baseline.exact_keys_dir(self.run_dir(tmp, 'two', early=True))    # a sign-in before the first scenario
            self.assertEqual([n for n, _ in keys['a']['keys']], [2, 4])

    def test_equal(self):
        self.assertEqual(self.diff(), (None, '2 key exchanges equal'))
        self.assertEqual(self.diff('b'), (None, '1 key exchanges equal'))

    def test_one_byte_is_a_diff_and_no_byte_is_printed(self):
        for scenario, change, conn in (('a', {'tcp': '01020304ff'}, 'global#1'),
                                       ('a', {'ea': 'a1a2a3a4ff'}, 'master#1'),
                                       ('b', {'late': 'b1b2b3b4ff'}, 'SectorServer connection #2')):
            diff, note = self.diff(scenario, two=change)
            self.assertIsNone(note)
            self.assertIn(conn, diff)
            self.assertIn('bytes 4', diff)
            for key in (self.TCP, self.EA, self.LATE, *change.values()):
                self.assertNotIn(key, diff)

    def test_the_same_bytes_on_another_connection(self):
        diff, _ = self.diff(two={'conn': 'global#2'})
        self.assertIn('global#1', diff)
        self.assertIn('global#2', diff)

    def test_another_length_or_no_bytes_on_one_side(self):
        for change in ({'tcp': self.TCP + '06'}, {'tcp': ''}):
            diff, _ = self.diff(two=change)
            self.assertIsNotNone(diff)
            self.assertNotIn(self.TCP, diff)

    def test_an_exchange_more_is_a_diff(self):
        for one, two, side in (({}, {'late': None}, 'first'), ({'late': None}, {}, 'second')):
            diff, _ = self.diff('b', one, two)
            self.assertIn(f'only in {side}', diff)
            self.assertNotIn(self.LATE, diff)

    def test_not_compared_is_said(self):
        for one, two, why in (({'log': False}, {}, 'no testserver.log or no events.log in the first run'),
                              ({}, {'log': False}, 'no testserver.log or no events.log in the second run'),
                              ({'tcp': '', 'ea': ''}, {'tcp': '', 'ea': ''}, 'no key bytes')):
            diff, note = self.diff('a', one, two)
            self.assertIsNone(diff)
            self.assertIn('NOT COMPARED', note)
            self.assertIn(why, note)
        # a server log that no events.log assigns to scenarios, in both runs: said; no server log at all: no test server
        diff, note = self.diff(one={'events': False}, two={'events': False})
        self.assertIsNone(diff)
        self.assertIn('NOT COMPARED (no testserver.log or no events.log in either run)', note)
        self.assertEqual(self.diff(one={'log': False}, two={'log': False}), (None, None))

    def test_after_other_scenarios(self):
        """The draws follow the session's clock: after other scenarios equal keys are equal; others are no DIFF, but said."""
        other = {'scenarios': ('c', 'b')}
        self.assertEqual(self.diff('b', {}, other), (None, '1 key exchanges equal'))
        for change, what in (({'late': 'b1b2b3b4ff'}, 'bytes 4'), ({'late': None}, 'only in first')):
            diff, note = self.diff('b', {}, dict(other, **change))
            self.assertIsNone(diff)
            self.assertIn('NOT COMPARED (the sessions ran other scenarios before this one; they differ: ', note)
            self.assertIn(what, note)
            self.assertNotIn(self.LATE, note)

    def test_the_split_lists_the_exchanges_before_it(self):
        """--split-at GLOBAL_CONNECT: the exchange before it (the sign-in) is not judged, each one after it is."""
        from types import SimpleNamespace as Of
        sp = Of(point=lambda folder: (Of(number=3, frame=7), None), auth=lambda folder: (set(), None),
                numbered=lambda folder: {})
        with tempfile.TemporaryDirectory() as tmp:
            for name, change, equal in (('tcp', {'tcp': '01020304ff'}, True), ('ea', {'ea': 'a1a2a3a4ff'}, False)):
                runs = [{'stamps': os.path.join(d, 'x'), 'packets_2way': [], 'keys': baseline.exact_keys_dir(d)['a']}
                        for d in (self.run_dir(tmp, name + '1'), self.run_dir(tmp, name + '2', **change))]
                mine, other, _ = baseline.split_scenarios(sp, *runs, 'a')
                diff, note = baseline.key_exchange_diff(mine['keys'], other['keys'])
                self.assertEqual((diff is None, note), (equal, '1 key exchanges equal' if equal else None))
                self.assertEqual(len(runs[0]['keys']['keys']), 2)       # the run itself is left whole


def make_set_run(sdir, run, order=('a', 'b'), box=None, packets=None, stored=True, logs=None):
    """A run of a set: one session folder holding every scenario's result, shots and draw logs; stored=True adds the
    store's manifest (set, order, scenarios) and packets.json."""
    d = os.path.join(sdir, run)
    os.makedirs(d)
    lines, scen = [], []
    for k, n in enumerate(order):
        f = f'shot_{n}1_{10 + k:05d}.png'
        png(os.path.join(d, f), 64, 64, 10, box if n == 'b' else None)
        lines += [f'00:00:0{k} scenario {n}', f'00:00:0{k}   shot {n}1 taken']
        with open(os.path.join(d, f'result-{n}.json'), 'w') as fh:
            json.dump({'name': n, 'passed': True, 'expected_fail': None}, fh)
        e = {'name': n, 'verdict': 'PASS', 'shots': [[f'{n}1', f]], 'drawlogs': []}
        if logs is not None:
            baseline.write_json(os.path.join(d, f[:-4] + '.json'), logs)
            e['drawlogs'] = [[f'{n}1', f[:-4] + '.json']]
        scen.append(e)
    with open(os.path.join(d, 'e2e.log'), 'w') as fh:
        fh.write('\n'.join(lines) + '\n')
    baseline.write_json(os.path.join(d, 'packets.json'), packets or {n: [f'{n.upper()} 4'] for n in order})
    stamps(d)
    if stored:
        files = {f: {'sha256': baseline.sha256_file(os.path.join(d, f)), 'bytes': os.path.getsize(os.path.join(d, f))}
                 for f in sorted(os.listdir(d))}
        baseline.write_json(os.path.join(d, 'manifest.json'),
                            {'schema': 1, 'scenario': 'default', 'set': 'default', 'verdict': 'PASS',
                             'order': list(order), 'scenarios': scen, 'client': {'name': 'retail-00000000'},
                             'env': 'box-64x64', 'files': files})
    return d


class Sets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = self.tmp.name
        base = os.path.join(self.store, 'runs', 'retail-00000000', 'box-64x64')
        self.sdir = os.path.join(base, 'default')
        for k in range(3):
            make_set_run(self.sdir, f'20261125-00000{k}', box=(0, 0, 4 * k, 4), logs=drawlog())
        self.nz = baseline.write_noise(self.sdir)
        make_run(os.path.join(base, 'a'), '20261124-000001', scenario='a')     # a scenario stored alone too
        baseline.write_noise(os.path.join(base, 'a'))

    def tearDown(self):
        self.tmp.cleanup()

    def run_verify(self, run, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(['verify', '--store', self.store, '--run', run] + list(extra))
        return rc, out.getvalue()

    def test_noise_per_set_by_scenario_then_shot(self):
        self.assertEqual(self.nz['set'], 'default')
        self.assertEqual(sorted(self.nz['scenarios']), ['a', 'b'])
        self.assertEqual(self.nz['scenarios']['b']['shots']['b1']['max_differ'], 2)
        self.assertTrue(self.nz['scenarios']['a']['shots']['a1']['drawlog']['identical'])
        self.assertTrue(self.nz['order_equal'])
        self.assertIn('set of 2 scenarios', baseline.noise_summary(self.nz))
        rc, out = io.StringIO(), None
        with contextlib.redirect_stdout(rc):
            code = baseline.main(['verify', '--store', self.store])
        self.assertEqual(code, 0, rc.getvalue())

    def test_verify_run_by_scenario_inside_the_set(self):
        mine = make_set_run(os.path.join(self.tmp.name, 'mine'), 's1', stored=False, logs=drawlog())
        rc, out = self.run_verify(mine)
        self.assertEqual(rc, 0, out)
        self.assertIn('a: SAME', out)
        self.assertIn('b: SAME', out)
        self.assertIn('/default, 3 runs', out)          # the set, not a's own folder: the run has two scenarios
        self.assertNotIn('order differs', out)

    def test_order_differs_is_said(self):
        mine = make_set_run(os.path.join(self.tmp.name, 'mine'), 's2', order=('b', 'a'), stored=False, logs=drawlog())
        rc, out = self.run_verify(mine)
        self.assertEqual(rc, 0, out)
        self.assertIn('scenario order differs', out)

    def test_order_differs_with_differences_is_not_comparable(self):
        mine = make_set_run(os.path.join(self.tmp.name, 'mine'), 's3', order=('b', 'a'), stored=False,
                            logs=drawlog(cull=3), packets={'a': ['A 4', 'X 1'], 'b': ['B 4']})
        rc, out = self.run_verify(mine)
        self.assertEqual(rc, 3, out)
        self.assertIn('a: NOT COMPARABLE (scenario order differs', out)
        self.assertIn('packets 2, stored 1/1/1', out)
        self.assertIn('0 of 2 scenarios the same as the baseline, 2 not comparable', out)
        with open(os.path.join(mine, 'result-a.json'), 'w') as fh:     # a verdict is not the order's
            json.dump({'name': 'a', 'passed': False, 'expected_fail': None, 'failure': 'x'}, fh)
        rc, out = self.run_verify(mine)
        self.assertEqual(rc, 1, out)
        self.assertIn('a: DIFF verdict FAIL', out)
        same_order = make_set_run(os.path.join(self.tmp.name, 'mine'), 's4', stored=False, logs=drawlog(cull=3))
        rc, out = self.run_verify(same_order)          # the stored order: a difference is a DIFF
        self.assertEqual(rc, 1, out)
        self.assertIn('a: DIFF draw log a1', out)

    def test_runs_of_an_older_scenario_text_are_left_out(self):
        for k, run in enumerate(sorted(os.listdir(self.sdir))):
            mp = os.path.join(self.sdir, run, 'manifest.json')
            if not os.path.isfile(mp):
                continue
            man = baseline.read_json(mp)
            man['scenario_files'] = {'tools/harness/e2e/b.scn': 'old' if k < 2 else 'new',
                                     'tools/harness/e2e/a.scn': 'same'}
            baseline.write_json(mp, man)
        self.assertEqual([e['run'] for e in baseline.run_entries(self.sdir, 'b')], ['20261125-000002'])
        self.assertEqual(len(baseline.run_entries(self.sdir, 'a')), 3)
        mine = make_set_run(os.path.join(self.tmp.name, 'mine'), 's5', stored=False, logs=drawlog())
        rc, out = self.run_verify(mine)
        self.assertIn('/default, 1 runs; 2 of an older b.scn left out]', out)
        self.assertIn('/default, 3 runs]', out)

    def test_single_scenario_run_prefers_its_own_folder(self):
        mine = make_run(os.path.join(self.tmp.name, 'one'), 'r', scenario='a')
        rc, out = self.run_verify(mine)
        self.assertIn('box-64x64/a, 1 runs', out)
        rc, out = self.run_verify(mine, '--set', 'default')
        self.assertIn('box-64x64/default, 3 runs', out)


def make_session(out, stamp, order, listed, failed=()):
    """An e2e session folder <stamp>-session under an e2e --out folder: make_set_run's, with e2e's head line
    ('session of N: ...; exe ...', the scenarios it was given) and FAILED's results failed."""
    d = make_set_run(out, f'{stamp}-session', order=order, stored=False, logs=drawlog())
    with open(os.path.join(d, 'e2e.log')) as fh:
        body = fh.read()
    with open(os.path.join(d, 'e2e.log'), 'w') as fh:
        fh.write(f'00:00:00 session of {len(listed)}: {", ".join(listed)}; exe C:/x/client.exe, instance t, '
                 f'out {d}\n' + body)
    for n in failed:
        with open(os.path.join(d, f'result-{n}.json'), 'w') as fh:
            json.dump({'name': n, 'passed': False, 'expected_fail': None, 'failure': 'x'}, fh)
    return d


class OutFolders(unittest.TestCase):
    """verify --run with e2e's --out folder (a run continued in a fresh session after a failure: a session folder
    each) and the set's scenarios a run leaves out (2026-11-25: the station set, 5 of 9 compared, 4 unnamed)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = self.tmp.name
        self.sdir = os.path.join(self.store, 'runs', 'retail-00000000', 'box-64x64', 'default')
        for k in range(3):
            make_set_run(self.sdir, f'20261125-00000{k}', order=('a', 'b', 'c'), logs=drawlog())
        baseline.write_noise(self.sdir)
        self.out = os.path.join(self.tmp.name, 'out')
        make_session(self.out, '20261125-010000', ('a', 'b'), ('a', 'b', 'c'), failed=('b',))
        make_session(self.out, '20261125-010500', ('c',), ('c',))
        os.makedirs(os.path.join(self.out, '20261125-010000-db-snapshot'))     # e2e --db-snapshot's: no e2e.log

    def tearDown(self):
        self.tmp.cleanup()

    def run_verify(self, run, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(['verify'] + list(extra) + ['--store', self.store, '--run', run, '--set', 'default',
                                                           '--allow-stale'])
        return rc, out.getvalue()

    def test_out_folder_compares_every_session(self):
        rc, out = self.run_verify(self.out)
        self.assertIn('an e2e --out folder: 2 session(s)', out)
        self.assertIn('a: SAME', out)
        self.assertIn('b: DIFF verdict FAIL', out)
        self.assertIn('c: SAME', out)
        self.assertIn('run after the login (a fresh session), stored after b', out)
        self.assertIn('2 of 3 scenarios the same', out)
        self.assertNotIn('SKIP', out)

    def test_an_earlier_run_in_the_same_out_folder_is_left_out(self):
        make_session(self.out, '20261124-230000', ('a', 'b', 'c'), ('a', 'b', 'c'))
        rc, out = self.run_verify(self.out)
        self.assertIn('1 older session folder(s) of an earlier run left out (20261124-230000-session', out)
        self.assertIn('2 of 3 scenarios the same', out)

    def test_one_session_names_the_scenarios_it_lacks(self):
        rc, out = self.run_verify(os.path.join(self.out, '20261125-010000-session'))
        self.assertEqual(rc, 1)
        self.assertIn('SKIP: c (1 of the set\'s 3: listed in session 20261125-010000-session, which ended after b '
                      'failed', out)
        self.assertIn('1 of 2 scenarios the same as the baseline; 1 stored scenario(s) of the set not in the run', out)

    def test_never_listed_and_not_named(self):
        rc, out = self.run_verify(os.path.join(self.out, '20261125-010500-session'))
        self.assertIn("SKIP: a, b (2 of the set's 3: never listed in the run's sessions", out)
        rc, out = self.run_verify(self.out, 'a')
        self.assertIn('not compared: b, c (in the run, not named on the command line)', out)
        self.assertEqual(rc, 0, out)


def write(path, data=b'x'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


class Inputs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = self.tmp.name
        os.makedirs(os.path.join(self.store, 'runs'))
        top = os.path.join(self.store, 'inputs')
        write(os.path.join(top, 'captures', 'ea', 'alex3.pcapng'), b'pcap')
        write(os.path.join(top, 'captures', 'ea', 'alex3.json'), b'{}')
        write(os.path.join(top, 'records', '20261115-202650', 'track.txt'), b'track')
        write(os.path.join(top, 'db', 'avatar6.sql'), b'-- six')
        write(os.path.join(top, 'db', 'account1.sql'), b'-- account')
        write(os.path.join(top, 'db', 'content', 'jobs.sql'), b'-- jobs')
        self.top = top

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(list(argv) + ['--store', self.store])
        return rc, out.getvalue()

    def test_manifest_written_and_checked(self):
        rc, out = self.run_main('inputs', '--write')
        self.assertEqual(rc, 0, out)
        man = baseline.read_json(os.path.join(self.store, baseline.INPUTS_MANIFEST))
        cap = man['files']['captures/ea/alex3.pcapng']
        self.assertEqual(cap['replay_ids'], [1])
        self.assertIn('play1', cap['scenarios'])                    # the real scenarios name /play 1
        self.assertIn('sb_buysell', man['files']['records/20261115-202650/track.txt']['scenarios'])
        self.assertEqual(man['sets']['captures']['sha256'],
                         baseline.folder_set_hash(os.path.join(self.top, 'captures')))
        self.assertEqual(man['sets']['db']['files'], 3)
        rc, out = self.run_main('verify')
        self.assertEqual(rc, 0, out)
        self.assertIn('inputs/captures: 2 files', out)

    def test_positions_set_keeps_its_fields(self):
        fields = {'recorded': '2026-11-16 12:55', 'proxy': 'C# antprox 1.0.0.0', 'mode': '/POSITIONS:both',
                  'holds': "the proxy's session log"}
        write(os.path.join(self.top, 'positions', 'flight.log'), b'log')
        write(os.path.join(self.top, 'positions', 'flight.positions.jsonl'), b'{}')
        self.run_main('inputs', '--write')
        base = baseline.read_json(os.path.join(self.store, baseline.INPUTS_MANIFEST))
        self.assertNotIn('recorded', base['files']['positions/flight.log'])    # nothing to keep yet
        self.assertEqual(base['sets']['positions']['files'], 2)
        self.assertEqual(base['sets']['positions']['sha256'],
                         baseline.folder_set_hash(os.path.join(self.top, 'positions')))
        base['files']['positions/flight.log'].update(fields)
        base['files']['captures/ea/alex3.json']['recorded'] = 'not kept: not a positions file'
        baseline.write_json(os.path.join(self.store, baseline.INPUTS_MANIFEST), base)
        rc, out = self.run_main('inputs', '--write')
        self.assertEqual(rc, 0, out)
        man = baseline.read_json(os.path.join(self.store, baseline.INPUTS_MANIFEST))
        self.assertEqual({k: man['files']['positions/flight.log'][k] for k in fields}, fields)
        self.assertNotIn('recorded', man['files']['positions/flight.positions.jsonl'])
        self.assertNotIn('recorded', man['files']['captures/ea/alex3.json'])    # other sets: unchanged output
        write(os.path.join(self.top, 'positions', 'flight.log'), b'changed')
        rc, out = self.run_main('verify')
        self.assertEqual(rc, 1)
        self.assertIn('flight.log: SHA-256 differs', out)

    def test_changed_missing_and_extra_inputs_fail_verify(self):
        self.run_main('inputs', '--write')
        write(os.path.join(self.top, 'captures', 'ea', 'alex3.pcapng'), b'changed')
        os.remove(os.path.join(self.top, 'records', '20261115-202650', 'track.txt'))
        write(os.path.join(self.top, 'db', 'avatar9.sql'), b'-- nine')
        rc, out = self.run_main('verify')
        self.assertEqual(rc, 1)
        self.assertIn('alex3.pcapng: SHA-256 differs', out)
        self.assertIn('track.txt: missing', out)
        self.assertIn('avatar9.sql: not in the manifest', out)
        rc, _ = self.run_main('inputs')
        self.assertEqual(rc, 1)

    def test_tools_folder_checked(self):
        src = os.path.join(self.tmp.name, 'src', 'antreplay.exe')
        write(src, b'MZ replay')
        rc, out = self.run_main('tools', '--add', src)
        self.assertEqual(rc, 0, out)
        man = baseline.read_json(os.path.join(self.store, baseline.TOOLS_MANIFEST))
        self.assertEqual(man['files']['antreplay.exe']['bytes'], 9)
        self.run_main('inputs', '--write')
        rc, out = self.run_main('verify')
        self.assertEqual(rc, 0, out)
        self.assertIn('tools/antprox: 1 files ok', out)
        write(os.path.join(self.store, 'tools', 'antprox', 'antreplay.exe'), b'MZ other')
        rc, out = self.run_main('verify')
        self.assertEqual(rc, 1)
        self.assertIn('antreplay.exe: SHA-256 differs', out)

    def test_db_state_order(self):
        names = [os.path.basename(p) for p in baseline.db_state_files(self.store)]
        self.assertEqual(names, ['account1.sql', 'avatar6.sql'])      # content/ is applied once by hand



def _ev(i, tick, ev, h, snd=None, **kw):
    e = {'i': i, 't': tick - 1000, 'tick': tick, 'f': tick // 10, 'ev': ev, 'h': h}
    if snd:
        e['snd'] = snd
    e.update(kw)
    return e


def _session(hover=1):
    """A two-scenario session: a stream and a 3D sample in each, HOVER 2D hover sounds in the second."""
    ev = [{'i': 0, 't': 0, 'tick': 1000, 'f': 1, 'ev': 'log'},
          _ev(1, 1100, 'open', 'm1', file='music.mp3'), _ev(2, 1100, 'loop', 'm1', 'music.mp3', v=0),
          _ev(3, 1101, 'start', 'm1', 'music.mp3'), _ev(4, 1150, 'volume', 'm1', 'music.mp3', v=90),
          _ev(5, 1190, 'load', 't1', type='door.wav', size=10, hash='aa'), _ev(6, 1191, 'start', 't1', 'aa:10'),
          _ev(7, 1200, 'position', 't1', 'aa:10', x=1)]
    i = 8
    for k in range(hover):
        ev += [_ev(i, 1300 + k, 'start', 's1', 'bb:5'), _ev(i + 1, 1301 + k, 'end', 's1', 'bb:5')]
        i += 2
    ev += [_ev(i, 1400, 'stop', 'm1', 'music.mp3'), _ev(i + 1, 1400, 'close', 'm1', 'music.mp3'),
           _ev(i + 2, 2500, 'shutdown', 'd1')]
    res = [('a', {'tick_end': 1250}), ('b', {'tick_end': 1450})]
    return ev, res


class Audio(unittest.TestCase):
    def summ(self, hover=1):
        ev, res = _session(hover)
        names = baseline.audio_names(ev)
        return {n: baseline.audio_summary(e, names) for n, e in baseline.audio_slices(ev, res).items()}

    def test_slices_by_scenario_ticks(self):
        a = self.summ()
        self.assertEqual([x[0] for x in a['a']['sequence']], ['open', 'start', 'start'])
        self.assertEqual([x[0] for x in a['b']['sequence']], ['start', 'end', 'stop', 'close'])
        self.assertEqual(a['a']['sequence'][1][3], 0)                   # the stream's loop count at its start
        self.assertEqual(a['a']['names'], {'aa:10': 'door.wav'})
        self.assertEqual(a['a']['counts']['music.mp3'], {'loop': 1, 'open': 1, 'start': 1, 'volume': 1})
        self.assertNotIn('volume', [x[0] for x in a['a']['sequence']])  # the per-frame stream is not in it
        self.assertTrue(a['a']['frames'])

    def test_one_scenario_without_ticks_takes_the_whole_log(self):
        ev, _ = _session()
        out = baseline.audio_slices(ev, [('x', {})])
        self.assertEqual(len(out['x']), len(ev) - 1)

    def test_noise_and_verdict(self):
        r1, r2, r3 = self.summ(1)['b'], self.summ(2)['b'], self.summ(4)['b']
        d = tempfile.mkdtemp()
        ents = []
        for k, a in enumerate((r1, r2)):
            path = os.path.join(d, f'a{k}.json')
            baseline.write_json(path, a)
            ents.append({'run': f'r{k}', 'audio': path})
        nz = baseline.audio_noise(ents)
        self.assertTrue(nz['strict_identical'])
        self.assertFalse(nz['loose_equal'])
        self.assertEqual(nz['loose']['start s bb:5'], [1, 2])
        self.assertTrue(baseline.audio_verdict(r2, [r1, r2], nz)[0])
        ok, text = baseline.audio_verdict(r3, [r1, r2], nz)              # four hovers: out of the 1-2 range
        self.assertFalse(ok)
        self.assertIn('2D', text)
        other = json.loads(json.dumps(r1))
        other['sequence'][-1][2] = 'other.mp3'                           # a stream event differs: strict
        ok, text = baseline.audio_verdict(other, [r1, r2], nz)
        self.assertFalse(ok)
        self.assertIn('streams/3D item', text)
        self.assertEqual(baseline.audio_verdict(r1, [], None), (None, 'no audio stored'))
        self.assertIsNone(baseline.audio_noise([{'run': 'r', 'audio': None}]))

    @staticmethod
    def seq(*items):
        """An audio summary of strict items (event, kind, sound): a stream 'm' or a 3D sample 't'."""
        return {'sequence': [[ev, k, snd, 0 if ev == 'start' else None, 1, 1] for ev, k, snd in items],
                'names': {'aa:10': 'door.wav', 'cc:7': 'bell.wav'}, 'events': len(items)}

    def test_retail_unstable_per_stream(self):
        # brief CS2 (c2): the stored runs disagree on the 3D door (stopped in one, ended in the other two): a run that
        # differs there only is RETAIL-UNSTABLE, named by its sound; one differing in the music retail agrees on: DIFF
        music = [('open', 'm', 'music.mp3'), ('start', 'm', 'music.mp3')]
        s1 = self.seq(*music, ('start', 't', 'aa:10'), ('end', 't', 'aa:10'))
        s2 = self.seq(*music, ('start', 't', 'aa:10'), ('stop', 't', 'aa:10'))
        stored = [s1, s1, s2]
        stab = baseline.audio_stability(stored)
        self.assertEqual(stab['shapes'], {'m music.mp3': True, 't door.wav': False})
        self.assertFalse(stab['order'])
        run = self.seq(*music, ('start', 't', 'aa:10'))                 # the door never ends: retail varies there
        ok, text = baseline.audio_verdict(run, stored, None)
        self.assertEqual(ok, baseline.RETAIL_UNSTABLE, text)
        self.assertIn('t door.wav differ, and so do the 3 stored runs', text)
        run = self.seq(('open', 'm', 'music.mp3'), ('start', 't', 'aa:10'), ('end', 't', 'aa:10'))
        ok, text = baseline.audio_verdict(run, stored, None)            # the music never starts: retail agrees on it
        self.assertIs(ok, False)
        self.assertIn('stable in the 3 stored runs and different: m music.mp3', text)
        new = self.seq(*music, ('start', 't', 'aa:10'), ('end', 't', 'aa:10'), ('start', 't', 'cc:7'))
        ok, text = baseline.audio_verdict(new, stored, None)            # a sound no stored run has
        self.assertIs(ok, False)
        self.assertIn('t bell.wav', text)
        self.assertIs(baseline.audio_verdict(run, [s1], None)[0], False)  # one stored run: nothing measured, DIFF

    def test_random_variants_by_family(self):
        # sp_combat 2026-11-25: the space music is a random variant (retail: TerranWander07-2 twice, 04-2 once; a
        # fourth retail run and ours: 01-5): another variant where retail's own runs vary is RETAIL-UNSTABLE; where
        # every stored run played the same variant, another one is DIFF; another shape (a stop) is DIFF either way
        def music(track, end='stop'):
            return self.seq(('open', 'm', track), ('start', 'm', track), (end, 'm', track))
        stored = [music('Wander07-2.mp3'), music('Wander07-2.mp3'), music('Wander04-2.mp3')]
        self.assertEqual(baseline.audio_family(stored[0], 'Wander07-2.mp3'), 'Wander#-#.mp3')
        self.assertEqual(baseline.audio_family(stored[0], 'aa:10'), 'door.wav')
        self.assertEqual(baseline.audio_family(stored[0], 'ee:3'), 'ee:3')            # no name: the sample itself
        ok, text = baseline.audio_verdict(music('Wander01-5.mp3'), stored, None)
        self.assertEqual(ok, baseline.RETAIL_UNSTABLE, text)
        self.assertIn('m Wander#-#.mp3 (Wander01-5.mp3) differ, and so do the 3 stored runs', text)
        ok, text = baseline.audio_verdict(music('Wander01-5.mp3'), stored[:2], None)
        self.assertIs(ok, False)                                       # the stored runs always played 07-2
        self.assertIn('stable in the 2 stored runs and different: m Wander#-#.mp3', text)
        ok, text = baseline.audio_verdict(music('Wander01-5.mp3', 'end'), stored, None)
        self.assertIs(ok, False)                                       # every stored run stops it, the run's ends

    def test_random_set_the_login_greeting(self):
        # brief CS7 (c14): 0x5ADA50 speaks ReturningUser(time(NULL) % 3), 323Se / 325Se / 324Se: sp_combat's five
        # retail runs drew 323 / 325 only (leave one out: stable) and ours 324, which read DIFF; any of the three is
        # the same run, another shape of it is still DIFF, and the tutorial's other voice lines keep their own family
        def login(line, end='close'):
            return self.seq(('open', 'm', 'AvatarSelect1.mp3'), ('open', 'm', line), ('start', 'm', line),
                            (end, 'm', line), ('open', 'm', '1492_90_001Se.mp3'))
        stored = [login('1492_00_325Se.mp3'), login('1492_00_325Se.mp3'), login('1492_00_323Se.mp3'),
                  login('1492_00_323Se.mp3'), login('1492_00_325Se.mp3')]
        self.assertEqual(baseline.audio_random_set(stored[0], '1492_00_324se.mp3'), '1492_00_32{3,4,5}Se.mp3')
        self.assertIsNone(baseline.audio_random_set(stored[0], '1492_00_326Se.mp3'))
        self.assertEqual(baseline.audio_family(stored[0], '1492_00_324Se.mp3'), '1492_00_32{3,4,5}Se.mp3')
        self.assertEqual(baseline.audio_family(stored[0], '1492_90_001Se.mp3'), '#_#_#Se.mp3')
        self.assertEqual(sorted(baseline.audio_streams(stored[0])),
                         ['m #_#_#Se.mp3', 'm 1492_00_32{3,4,5}Se.mp3', 'm AvatarSelect#.mp3'])
        ok, text = baseline.audio_verdict(login('1492_00_324Se.mp3'), stored, None)
        self.assertIs(ok, True, text)
        ok, text = baseline.audio_verdict(login('1492_00_324Se.mp3', 'stop'), stored, None)
        self.assertIs(ok, False)                                       # the greeting stopped, never closed
        self.assertIn('m 1492_00_32{3,4,5}Se.mp3', text)
        ok, text = baseline.audio_verdict(login('1492_00_326Se.mp3'), stored, None)
        self.assertIs(ok, False, text)                                 # no variant of the set: another sound
        named = self.seq(('start', 't', 'ff:9'))                       # a sample named by its load: the same set
        named['names']['ff:9'] = '1492_00_323se.mp3'
        self.assertEqual(baseline.audio_strict(named)[0][2], '1492_00_32{3,4,5}Se.mp3')
        d = tempfile.mkdtemp()                                         # retail's noise: the variants are no noise
        ents = []
        for k, a in enumerate(stored):
            path = os.path.join(d, f'a{k}.json')
            baseline.write_json(path, a)
            ents.append({'run': f'r{k}', 'audio': path})
        self.assertTrue(baseline.audio_noise(ents)['strict_identical'])

    def test_samples_named_from_the_data(self):
        import audiolog
        d = tempfile.mkdtemp()
        body = b'RIFF' + bytes(range(40))
        with open(os.path.join(d, 'sfx_foot_glass_4.wav'), 'wb') as f:
            f.write(body)
        key = f'{audiolog.fnv64(body)}:{len(body)}'
        old, audiolog.NAMES = audiolog.NAMES, os.path.join(d, 'names.json')
        try:
            a = self.seq(('start', 't', key), ('end', 't', key))
            named = baseline.name_samples([a, None], d)
        finally:
            audiolog.NAMES = old
        self.assertEqual(named[0]['names'][key], 'sfx_foot_glass_4.wav')
        self.assertIsNone(named[1])
        self.assertNotIn(key, a['names'])                               # a copy: the stored summary is untouched
        self.assertEqual(baseline.audio_family(named[0], key), 'sfx_foot_glass_#.wav')

    def test_retail_unstable_order_only(self):
        a, b = ('start', 'm', 'music.mp3'), ('start', 't', 'aa:10')
        ok, text = baseline.audio_verdict(self.seq(b, a), [self.seq(a, b), self.seq(a, b), self.seq(b, a, b)], None)
        self.assertEqual(ok, baseline.RETAIL_UNSTABLE, text)           # the third stored run starts the door twice
        ok, text = baseline.audio_verdict(self.seq(b, a), [self.seq(a, b), self.seq(a, b)], None)
        self.assertIs(ok, False)                                       # order only, retail's order stable: DIFF
        self.assertIn('the order differs, the 2 stored runs agree on it', text)
        c = ('start', 't', 'cc:7')
        stored = [self.seq(a, b, c), self.seq(a, b, c), self.seq(b, a, c), self.seq(a, c, b)]
        self.assertFalse(baseline.audio_stability(stored)['order'])
        ok, text = baseline.audio_verdict(self.seq(c, a, b), stored, None)
        self.assertEqual(ok, baseline.RETAIL_UNSTABLE, text)
        self.assertIn('the order differs, and so do the 4 stored runs', text)

    def test_slices_cut_at_the_next_scenarios_first_input(self):
        # brief CS2 (c3): what scenario a's last input started and the client played after a's end (sp_galaxymap's
        # message_1.wav, 1 ms into sp_warp's slice) stays with a when b's first input came later
        ev, res = _session()
        ev.insert(-3, _ev(99, 1260, 'start', 't2', 'cc:7'))             # after a's end (1250), before b's input
        res[1][1]['tick_input'] = 1280
        self.assertEqual(baseline.audio_cut_of(res), 'input')
        self.assertEqual(baseline.audio_cut_of([res[0], ('b', {'tick_end': 1450})]), 'end')
        end = baseline.audio_slices(ev, res, 'end')
        inp = baseline.audio_slices(ev, res, 'input')
        self.assertNotIn(1260, [e['tick'] for e in end['a']])
        self.assertIn(1260, [e['tick'] for e in end['b']])
        self.assertIn(1260, [e['tick'] for e in inp['a']])
        self.assertNotIn(1260, [e['tick'] for e in inp['b']])
        self.assertEqual(len(inp['a']) + len(inp['b']), len(end['a']) + len(end['b']))
        self.assertEqual(baseline.audio_cut_stored([{'cut': 'input'}, {'cut': 'input'}]), 'input')
        self.assertEqual(baseline.audio_cut_stored([{'cut': 'input'}, {}]), 'end')     # older stored runs: 'end'


class DbDumps(unittest.TestCase):
    # brief CS7 item 2: ui_charcreate's stored runs carry db-created.sql (the character the server stored); a run's
    # dump equal to a stored run's but for the login time is the same, any other column is a difference
    DUMP = ("-- avatar 9\n"
            "INSERT INTO `avatar_info` (`avatar_id`, `slot`, `engine_trail_type`, `last_login`) VALUES "
            "(9,3,NULL,'{login}');\n"
            "INSERT INTO `avatar_data` (`avatar_id`, `first_name`, `prof`) VALUES (9,'{name}',{prof});\n"
            "INSERT INTO `faction_data` (`id`, `avatar_id`, `faction_value`) VALUES (52,9,0),(53,9,-2500);\n")

    def dump(self, d, f='db-created.sql', login='2026-11-26 17:38:03', name="O\\'Neil, Jr", prof=2):
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, f), 'w', encoding='utf-8') as fo:
            fo.write(self.DUMP.format(login=login, name=name, prof=prof))
        return d

    def test_rows_and_verdict(self):
        t = tempfile.mkdtemp()
        stored = [baseline.db_dumps_in(self.dump(os.path.join(t, f's{k}'), login=f'2026-11-26 17:4{k}:00'))
                  for k in range(3)]
        rows = baseline.sql_dump_rows(stored[0]['db-created.sql'])
        self.assertEqual(rows['avatar_data'], [(('avatar_id', '9'), ('first_name', "O'Neil, Jr"), ('prof', '2'))])
        self.assertEqual(rows['avatar_info'], [(('avatar_id', '9'), ('slot', '3'), ('engine_trail_type', None))])
        self.assertEqual(len(rows['faction_data']), 2)
        ok, text = baseline.db_dump_verdict(baseline.db_dumps_in(self.dump(os.path.join(t, 'o1'))), stored)
        self.assertIs(ok, True, text)
        self.assertIn('db-created.sql the same (4 rows in 3 tables', text)
        ok, text = baseline.db_dump_verdict(baseline.db_dumps_in(self.dump(os.path.join(t, 'o2'), prof=1)), stored)
        self.assertIs(ok, False)
        self.assertIn('avatar_data.prof 1, stored 2', text)
        self.assertEqual(baseline.db_dump_verdict({}, stored)[0], False)                    # the run made none
        self.assertEqual(baseline.db_dump_verdict({}, [{}, {}]), (None, 'no database dump stored'))
        self.assertEqual(list(baseline.db_dumps_in(self.dump(os.path.join(t, 'o3'), f='db-x.sql'))), ['db-x.sql'])


class LiveSets(unittest.TestCase):
    def test_session_first_and_scripts_hash(self):
        self.assertIn('sb_emote_dock', baseline.SESSION_OWN)
        h = baseline.scripts_hash({'inputs/db/a.sql': '1', 'inputs/db/b.sql': '2'})
        self.assertNotEqual(h, baseline.scripts_hash({'inputs/db/b.sql': '2', 'inputs/db/a.sql': '1'}))

    def test_names_after_the_set_option(self):
        # brief CS3: 'capture --set space sp_flight ...' (the README's form) stopped at argparse's
        # 'unrecognized arguments' before any client started; the names now parse after an option too
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = baseline.main(['capture', '--store', tmp, '--set', 'space', 'sp_flight', 'sp_warp'])
            self.assertEqual(rc, 2)
            self.assertIn('is not a checkout of the store', out.getvalue())


class Messages(unittest.TestCase):
    """messages.log stored filtered above MESSAGES_RAW_MAX (a space session's is 49-58 MB of asserts a frame)."""
    LOG = ('00:00:01.000000 INFO  -: starting  main_client.cpp(596)\n'
           '00:00:02.000000 STAT  Render: Frame Rate =  239  frameint.cpp(269) @0,0\n'
           '00:00:02.001000 ERROR G_ASSERT: ASSERTION FAILED: a == b  effect_description.cpp(348)\n'
           '00:00:02.001000 ERROR G_ASSERT: ASSERTION FAILED: c == d  effect_description.cpp(318)\n'
           '00:00:02.005000 STAT  Render: Frame Rate =  241  frameint.cpp(269) @0,0\n'
           '00:00:02.006000 ERROR G_ASSERT: ASSERTION FAILED: a == b  effect_description.cpp(348)\n'
           '00:00:02.006000 ERROR G_ASSERT: ASSERTION FAILED: c == d  effect_description.cpp(318)\n'
           '00:00:02.009000 ERROR G_ASSERT: ASSERTION FAILED: a == b  effect_description.cpp(348)\n'
           '00:00:03.000000 INFO  input: ( 100, 45, 120001) => ( 45 0) : ------ w32kbd.cpp(270)\n'
           '00:00:03.001000 ERROR G_ASSERT: ASSERTION FAILED: a == b  effect_description.cpp(348)\n')

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.src = os.path.join(self.d, 'messages.log')
        write(self.src, self.LOG.encode())

    def test_filter_drops_frame_rate_and_folds_repeats(self):
        dst = os.path.join(self.d, 'out.log')
        info = baseline.filter_messages(self.src, dst)
        lines = open(dst, encoding='utf-8').read().splitlines()
        self.assertEqual(info['lines'], 10)
        self.assertEqual(info['dropped'], 2)
        self.assertEqual(info['folded'], 3)
        self.assertFalse(info['cut'])
        self.assertEqual(info['sha256'], baseline.sha256_file(self.src))   # the full log's hash, not the copy's
        self.assertEqual(info['stored_bytes'], os.path.getsize(dst))
        self.assertFalse(any('Frame Rate' in ln for ln in lines))
        self.assertEqual(lines[3], '00:00:02.009000 [repeated 2 x] ERROR G_ASSERT: ASSERTION FAILED: a == b  '
                                   'effect_description.cpp(348)')
        self.assertEqual(lines[4], '00:00:02.006000 [repeated 1 x] ERROR G_ASSERT: ASSERTION FAILED: c == d  '
                                   'effect_description.cpp(318)')
        self.assertTrue(lines[5].endswith('w32kbd.cpp(270)'))
        self.assertTrue(lines[6].startswith('00:00:03.001000 ERROR G_ASSERT'))   # after another line: kept again
        self.assertEqual(len(lines), 7)

    def test_cut_at_the_limit(self):
        dst = os.path.join(self.d, 'out.log')
        info = baseline.filter_messages(self.src, dst, limit=120)
        text = open(dst, encoding='utf-8').read()
        self.assertTrue(info['cut'])
        self.assertTrue(text.splitlines()[-1].startswith('[cut: '))
        self.assertEqual(len(text.splitlines()), 2)                      # the one line that fits, then the cut

    def test_store_keeps_a_small_log_whole(self):
        dest = os.path.join(self.d, 'dest')
        os.makedirs(dest)
        m = baseline.store_messages(self.d, dest)
        self.assertEqual(m['kept'], 'full')
        self.assertEqual(open(os.path.join(dest, 'messages.log'), 'rb').read(), self.LOG.encode())
        old = baseline.MESSAGES_RAW_MAX
        baseline.MESSAGES_RAW_MAX = 10
        try:
            m = baseline.store_messages(self.d, dest)
        finally:
            baseline.MESSAGES_RAW_MAX = old
        self.assertEqual(m['kept'], 'filtered')
        self.assertLess(m['stored_bytes'], m['bytes'])
        self.assertIsNone(baseline.store_messages(dest + '-none', dest))


def fake_pe(path, stamp):
    """A file with an MZ header, e_lfanew 0x80 and a PE signature whose COFF TimeDateStamp is STAMP."""
    import struct
    data = bytearray(0x100)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 0x3C, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<I', data, 0x88, stamp)
    write(path, bytes(data))


class StaleGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, 'run')
        self.exe = os.path.join(self.tmp.name, 'client.exe')
        fake_pe(self.exe, 1_000_000)

    def tearDown(self):
        self.tmp.cleanup()

    def log(self, retail=False):
        write(os.path.join(self.run, 'e2e.log'),
              (f'23:16:59 session of 2: a, b; exe {self.exe}, instance bl, out {self.run}\n'
               f'23:17:03 antprox pid 1, client pid 2' + (' (the retail client)' if retail else '') + '\n').encode())

    def guard(self, times, allow=False, retail=False):
        self.log(retail)
        exe, ret = baseline.run_exe([self.run])
        lines = []
        ok = baseline.build_guard(exe, ret, allow, times=times, out=lines.append)
        return ok, lines

    def test_pe_stamp_read(self):
        self.assertEqual(baseline.pe_link_time(self.exe), (1_000_000, 'pe'))
        plain = os.path.join(self.tmp.name, 'plain.bin')
        write(plain, b'not a pe')
        self.assertEqual(baseline.pe_link_time(plain)[1], 'mtime')

    def test_exe_from_log(self):
        self.log()
        self.assertEqual(baseline.run_exe([self.run]), (self.exe, False))

    def test_run_dlls_from_log_and_guard(self):
        import clientrun
        self.log()
        with open(os.path.join(self.run, 'e2e.log'), 'a') as f:
            f.write("23:17:00 exe DLLs (laid over the instance's release folder from beside the exe): enb_vfs.dll "
                    + 'a' * 64 + '\n')
        dlls = baseline.run_exe_dlls([self.run])
        self.assertEqual(dlls, [{'file': 'enb_vfs.dll', 'sha256': 'a' * 64}])
        exe, ret = baseline.run_exe([self.run])
        lines = []
        with mock.patch.object(clientrun, 'exe_dll_record', return_value=dlls):
            self.assertTrue(baseline.build_guard(exe, ret, False, times=[], out=lines.append, run_dlls=dlls))
        self.assertIn('DLLs enb_vfs.dll aaaaaaaaaaaa', lines[-1])
        lines = []
        with mock.patch.object(clientrun, 'exe_dll_record', return_value=[{'file': 'enb_vfs.dll', 'sha256': 'b' * 64}]):
            self.assertFalse(baseline.build_guard(exe, ret, False, times=[], out=lines.append, run_dlls=dlls))
            self.assertTrue(baseline.build_guard(exe, ret, True, times=[], out=lines.append, run_dlls=dlls))
        self.assertTrue(lines[0].startswith("STALE BUILD: the DLLs beside the exe are not the run's"))
        # names compared as client_id_hash names them: case does not matter
        lines = []
        with mock.patch.object(clientrun, 'exe_dll_record', return_value=[{'file': 'ENB_VFS.DLL', 'sha256': 'A' * 64}]):
            self.assertTrue(baseline.build_guard(exe, ret, False, times=[], out=lines.append, run_dlls=dlls))
        self.assertFalse(any(l.startswith('STALE') for l in lines))

    def test_verify_guards_once_with_the_dlls(self):
        """verify (not --exact) guards an e2e run with its DLLs, and verify_exact_run, if verify goes on there, does
        not guard again"""
        self.log()
        args = argparse.Namespace(run=self.run, store=self.tmp.name, client=None, env=None, names=[], set=None,
                                  allow_stale=False, audio_only=False)
        calls = []
        with mock.patch.object(baseline, 'build_guard', side_effect=lambda *a, **k: calls.append(k) or False):
            self.assertEqual(baseline.verify_run(args), 2)
        self.assertEqual(len(calls), 1)
        self.assertIn('run_dlls', calls[0])
        calls.clear()
        args.guarded = True
        with mock.patch.object(baseline, 'build_guard', side_effect=lambda *a, **k: calls.append(k) or False), \
                mock.patch.object(baseline, '_load_run_exact', return_value={'dirs': [self.run], 'man': None,
                                                                            'results': {}, 'build': None}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                baseline.verify_exact_run(args)
        self.assertEqual(calls, [])

    def test_stale_fails_first_line(self):
        ok, lines = self.guard([1_000_300, 1_000_200, 999_000])
        self.assertFalse(ok)
        self.assertTrue(lines[0].startswith('STALE BUILD: exe linked '))
        self.assertIn('(2 commits since)', lines[0])
        self.assertIn('sha256 ', lines[1])

    def test_allow_stale_still_prints(self):
        ok, lines = self.guard([1_000_300], allow=True)
        self.assertTrue(ok)
        self.assertTrue(lines[0].startswith('STALE BUILD:'))

    def test_fresh_passes(self):
        ok, lines = self.guard([999_000])
        self.assertTrue(ok)
        self.assertFalse(any(x.startswith('STALE') for x in lines))
        self.assertIn('linked', lines[0])

    def test_retail_exempt(self):
        ok, lines = self.guard([2_000_000], retail=True)
        self.assertTrue(ok)
        self.assertIn('(retail)', lines[0])

    def test_missing_exe_fails_closed(self):
        os.remove(self.exe)
        ok, lines = self.guard([1])
        self.assertFalse(ok)
        self.assertIn('not found', lines[0])


class ExactMode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _run_dir(self, parent, name, scenario='scn', pixel=None, world_x=0, audio_items=None,
                 events_pkts=None, stored=False, box=None, tag=None):
        d = os.path.join(parent, name)
        os.makedirs(d, exist_ok=True)
        shot_name = 'shot_one_00010.png'
        shot_path = os.path.join(d, shot_name)
        rows = []
        for y in range(64):
            row = bytearray([10] * (3 * 64))
            if box and box[1] <= y < box[3]:
                for x in range(box[0], box[2]):
                    row[3 * x: 3 * x + 3] = b'\xff\xff\xff'
            if pixel and y == pixel[1]:
                x = pixel[0]
                row[3 * x: 3 * x + 3] = b'\xfe\x00\x00'
            rows.append(bytes(row))
        bmp2png.write_png(shot_path, 64, 64, rows)
        lg = drawlog()
        lg['draws'][0]['world'] = list(IDENT[:12]) + [world_x] + list(IDENT[13:])
        baseline.write_json(os.path.join(d, 'shot_one_00010.json'), lg)
        with open(os.path.join(d, 'e2e.log'), 'w', encoding='utf-8') as f:
            if tag:
                f.write(f'00:00:00 session of 1: {scenario}; exe C:\\x\\EnBTransitional.exe, instance x\n'
                        f'00:00:00 antprox pid 1, client pid 2, window tag {tag}\n')
            f.write(f'00:00:00 scenario {scenario}\n00:00:01   shot one taken\n')
        with open(os.path.join(d, f'result-{scenario}.json'), 'w', encoding='utf-8') as f:
            json.dump({'name': scenario, 'passed': True, 'expected_fail': None, 'tick_end': 500}, f)
        if events_pkts is None:
            events_pkts = [
                '00:00:00.100 Sector connection #1: received LOGIN 0x0002, 137 bytes',
                '00:00:00.110 Sector connection #1: sent CLIENT_SET_TIME 0x0034, 12 bytes',
                '00:00:00.120 Sector connection #1: received KEEP_ALIVE 0x0001, 4 bytes',
                '00:00:00.130 Sector connection #1: sent START 0x0005, 4 bytes',
            ]
        with open(os.path.join(d, 'events.log'), 'w', encoding='utf-8') as f:
            f.write(f'  0.01 e2e     scenario {scenario}\n')
            for line in events_pkts:
                f.write(f'  0.10 antprox 15/12/26 {line}\n')
        baseline.write_json(os.path.join(d, 'packets.json'), {scenario: ['LOGIN 137']})
        if audio_items is None:
            audio_items = [
                {'ev': 'open', 'h': 'm1', 'file': '1492_00_323Se.mp3', 'tick': 100, 'f': 1, 't': 10},
                {'ev': 'start', 'h': 'm1', 'snd': '1492_00_323Se.mp3', 'tick': 110, 'f': 1, 't': 20},
                {'ev': 'start', 'h': 's1', 'snd': 'aa:10', 'tick': 120, 'f': 2, 't': 30},
            ]
        with open(os.path.join(d, 'audio.jsonl'), 'w', encoding='utf-8') as f:
            f.write(json.dumps({'ev': 'load', 'hash': 'aa', 'size': 10, 'type': 'click.wav'}) + '\n')
            for ev in audio_items:
                f.write(json.dumps(ev) + '\n')
        stamps(d)
        if stored:
            aud_file = f'audio-{scenario}.json'
            summ = baseline.session_audio(d, [(scenario, {'tick_end': 500})], 'end')[0][scenario]
            baseline.write_json(os.path.join(d, aud_file), summ)
            files = {fn: {'sha256': baseline.sha256_file(os.path.join(d, fn)),
                          'bytes': os.path.getsize(os.path.join(d, fn))}
                     for fn in sorted(os.listdir(d))}
            baseline.write_json(os.path.join(d, 'manifest.json'), {
                'schema': 1, 'scenario': scenario, 'verdict': 'PASS',
                'client': {'name': 'retail-00000000'}, 'env': 'box-64x64',
                'shots': [['one', shot_name]], 'drawlogs': [['one', 'shot_one_00010.json']],
                'audio': aud_file, 'files': files,
            })
        return d

    def _run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(list(argv))
        return rc, out.getvalue()

    def test_compare_runs_copy_is_same(self):
        a = self._run_dir(self.tmp.name, 'a')
        b = os.path.join(self.tmp.name, 'b')
        shutil.copytree(a, b)
        rc, out = self._run_cli('compare-runs', a, b)
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME', out)
        self.assertIn('4 packets, 1 shots equal, 1 draw logs equal, audio equal (3 items)', out)
        self.assertIn('baseline compare-runs: 1 of 1 scenarios the same', out)

    def test_compare_runs_reports_dlls_differ(self):
        a = self._run_dir(self.tmp.name, 'a')
        b = os.path.join(self.tmp.name, 'b')
        shutil.copytree(a, b)
        with open(os.path.join(b, 'e2e.log'), 'a', encoding='utf-8') as f:
            f.write("00:00:01 exe DLLs (laid over the instance's release folder from beside the exe): enb_vfs.dll "
                    + 'c' * 64 + '\n')
        rc, out = self._run_cli('compare-runs', a, b)
        self.assertEqual(rc, 0, out)            # a report, as verify's: the layers decide
        self.assertIn('baseline compare-runs: DLLS DIFFER: the first run laid none; the second enb_vfs.dll cccccccccccc', out)
        self.assertIn('; DLLS DIFFER (above)', out)
        rc, out = self._run_cli('compare-runs', b, b)
        self.assertNotIn('DLLS DIFFER', out)

    def test_diff_one_pixel_and_shot_mask(self):
        a = self._run_dir(self.tmp.name, 'a')
        b = self._run_dir(self.tmp.name, 'b', pixel=(10, 20))
        rc, out = self._run_cli('compare-runs', a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF', out)
        self.assertIn('shot one: 1 pixel(s) differ, box 10,20-11,21', out)
        # pure-Python fallback matches numpy path
        pa = os.path.join(a, 'shot_one_00010.png')
        pb = os.path.join(b, 'shot_one_00010.png')
        wa, ha, na, ra = e2e.read_shot(pa)
        wb, hb, nb, rb = e2e.read_shot(pb)
        self.assertEqual(baseline.shot_exact_diff(pa, pb), {'differ': 1, 'box': (10, 20, 11, 21)})
        self.assertEqual(baseline._shot_exact_diff_py(wa, ha, na, ra, wb, hb, nb, rb),
                         (1, (10, 20, 11, 21)))
        # pixel inside shot_mask is ignored, pixel outside is reported
        self.assertEqual(baseline.shot_exact_diff(pa, pb, ignore=[(8, 16, 16, 24)]),
                         {'differ': 0, 'box': None})
        self.assertEqual(baseline._shot_exact_diff_py(wa, ha, na, ra, wb, hb, nb, rb, ignore=[(8, 16, 16, 24)]),
                         (0, None))

    def test_masked_pixels_are_said(self):
        """A difference under shot_mask.txt's rectangles is not judged, but never silent: on the SAME line, on the DIFF
        line, in the total, on verify's RES line; with numpy and without."""
        rule = [('one', (8, 16, 16, 24)), ('one', (30, 30, 40, 40)), ('other', (0, 0, 64, 64))]
        a = self._run_dir(self.tmp.name, 'a')
        b = self._run_dir(self.tmp.name, 'b', pixel=(10, 20))
        c = self._run_dir(self.tmp.name, 'c', pixel=(10, 20), world_x=1e-6)
        d = self._run_dir(self.tmp.name, 'd', box=(14, 20, 18, 22))         # 4 pixels in the mask, 4 beside it
        note = 'masked pixels differ (shot_mask.txt; not judged): shot one 1 px in 8,16-16,24'
        total = 'baseline compare-runs: masked pixels differ, not judged, in 1 scenario(s): scn'
        for np in {baseline._np, None}:
            with mock.patch.object(baseline, '_np', np), mock.patch.object(e2e, 'load_shot_mask', return_value=rule):
                rc, out = self._run_cli('compare-runs', a, b)
                self.assertEqual(rc, 0, out)
                self.assertRegex(out, r'(?m)^scn: SAME .*' + re.escape(note))
                self.assertIn(total, out)
                rc, out = self._run_cli('compare-runs', a, c)
                self.assertEqual(rc, 1, out)
                self.assertRegex(out, r'(?m)^scn: DIFF draw log .*' + re.escape(note))
                self.assertIn(total, out)
                rc, out = self._run_cli('compare-runs', a, d)
                self.assertEqual(rc, 1, out)
                self.assertIn('shot one: 4 pixel(s) differ, box 16,20-18,22', out)
                self.assertIn('shot one 4 px in 8,16-16,24', out)
                rc, out = self._run_cli('compare-runs', a, a)
                self.assertEqual(rc, 0, out)
                self.assertNotIn('masked pixels', out)

    def test_one_clients_runs_have_no_mask(self):
        """Two runs of one client: a pixel under the mask is a DIFF. Two clients, or one unknown: said, not judged."""
        from deviations import Build
        a, b = (baseline._load_run_exact(self._run_dir(self.tmp.name, n, **kw))['scenarios']['scn']
                for n, kw in (('a', {}), ('b', {'pixel': (10, 20)})))
        rule = [('one', (8, 16, 16, 24))]
        for x, y, want in (('next-transitional', 'next-transitional', False), ('retail', 'retail', False),
                           ('next-transitional', 'retail', True), ('next-transitional', 'next-transitional-x64', True),
                           (None, 'retail', True), (None, None, True)):
            with self.subTest(x=x, y=y):
                same, diffs, summary = baseline.exact_compare_scenario(
                    dict(a, build=Build(x)), dict(b, build=Build(y)), mask=rule)
                self.assertEqual(same, want, diffs)
                self.assertEqual('masked pixels' in summary, want)
                self.assertEqual(diffs, [] if want else ['shot one: 1 pixel(s) differ, box 10,20-11,21'])

    def test_one_clients_runs_have_no_mask_in_any_command(self):
        """The build comes from each run's own e2e.log, on both sides, in compare-runs, capture's pairs and verify."""
        def run(n, tag, **kw):
            return self._run_dir(self.tmp.name, n, tag=tag, **kw)
        old, x64 = 'next-transitional', 'next-transitional-x64'
        a = run('a', old)
        with mock.patch.object(e2e, 'load_shot_mask', return_value=[('one', (8, 16, 16, 24))]):
            for n, tag, rc_want in (('b', old, 1), ('c', x64, 0), ('d', None, 0)):
                b = run(n, tag, pixel=(10, 20))
                for x, y in ((a, b), (b, a)):
                    with self.subTest(tag=tag, first=x):
                        rc, out = self._run_cli('compare-runs', x, y)
                        self.assertEqual(rc, rc_want, out)
                        self.assertEqual('masked pixels' in out, not rc_want)
                        loaded = [(p, baseline._load_run_exact(p)) for p in (x, y)]
                        same, text = baseline.exact_pairs(loaded)[0][2]['scn']
                        self.assertEqual(same, not rc_want, text)
                store = os.path.join(self.tmp.name, 'store-' + n)
                self._run_dir(os.path.join(store, 'runs', f'{old}-00000000', 'box-64x64', 'scn'), '20261211-000001',
                              stored=True, tag=old)
                rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', b, '--client', f'{old}-00000000',
                                        '--allow-stale')            # the exe of these runs does not exist
                self.assertEqual(rc, rc_want, out)

    def test_a_shot_that_differs_from_another_stored_run_is_said(self):
        store = os.path.join(self.tmp.name, 'store')
        unit = os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn')
        self._run_dir(unit, '20261211-000001', stored=True)
        self._run_dir(unit, '20261211-000002', pixel=(10, 20), stored=True)
        mine = self._run_dir(self.tmp.name, 'mine', world_x=1e-6)
        with mock.patch.object(e2e, 'load_shot_mask', return_value=[]):
            rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', mine, '--client', 'retail-00000000')
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r'(?m)^scn: DIFF against 20261211-000001: draw log one.*'
                              r'against 20261211-000002: shot one: 1 pixel\(s\) differ')

    def test_masked_pixels_on_verify(self):
        rule = [('one', (8, 16, 16, 24))]
        store = os.path.join(self.tmp.name, 'store')
        self._run_dir(os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn'), '20261211-000001', stored=True)
        for name, kw, rc_want in (('same', {}, 0), ('diff', {'world_x': 1e-6}, 1)):
            mine = self._run_dir(self.tmp.name, name, pixel=(10, 20), **kw)
            with mock.patch.object(e2e, 'load_shot_mask', return_value=rule):
                rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', mine,
                                        '--client', 'retail-00000000')
            self.assertEqual(rc, rc_want, out)
            self.assertIn('shot one 1 px in 8,16-16,24', out)
            self.assertIn('baseline verify --exact --run: masked pixels differ, not judged, in 1 scenario(s): scn', out)
            self.assertRegex(out, r'(?m)^RES .* masked-pixels=1$')

    def test_masked_pixels_against_another_stored_run(self):
        """Two stored runs, one equal and one different under the mask: said with its run, SAME and DIFF."""
        store = os.path.join(self.tmp.name, 'store')
        unit = os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn')
        self._run_dir(unit, '20261211-000001', stored=True)
        self._run_dir(unit, '20261211-000002', pixel=(10, 20), stored=True)
        for name, kw, rc_want in (('same', {}, 0), ('diff', {'world_x': 1e-6}, 1)):
            mine = self._run_dir(self.tmp.name, name, **kw)
            with mock.patch.object(e2e, 'load_shot_mask', return_value=[('one', (8, 16, 16, 24))]):
                rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', mine,
                                        '--client', 'retail-00000000')
            self.assertEqual(rc, rc_want, out)
            self.assertIn('against 20261211-000002: masked pixels differ (shot_mask.txt; not judged): shot one 1 px', out)
            self.assertRegex(out, r'(?m)^RES .* masked-pixels=1$')

    def test_a_replaced_reference(self):
        """A folder marked replaced.json is never compared with, whatever the run; without the mark the same run is SAME."""
        store = os.path.join(self.tmp.name, 'store')
        unit = os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn')
        a = self._run_dir(unit, '20261211-000001', stored=True)
        self._run_dir(unit, '20261211-000002', stored=True)
        mark = os.path.join(unit, baseline.REPLACED_FILE)
        mine = self._run_dir(self.tmp.name, 'mine')

        def verify(run):
            return self._run_cli('verify', '--exact', '--store', store, '--run', run, '--client', 'retail-00000000')
        rc, out = verify(mine)
        self.assertEqual(rc, 0, out)
        self.assertNotIn('replaced', self._run_cli('list', '--store', store)[1])
        baseline.write_json(mark, {'by': 'x-11111111', 'why': 'a repair'})
        for run in (mine, a):
            rc, out = verify(run)
            self.assertEqual(rc, 2, out)
            self.assertIn('scn: NOT COMPARABLE no reference any more: replaced by x-11111111 (a repair)  '
                          '[retail-00000000/box-64x64/scn]', out)
            self.assertNotIn('SAME', out)
            self.assertIn('0 of 1 scenarios the same', out)
            self.assertRegex(out, r'(?m)^RES .* 0/1 exit=2 fail=\[scn:NOT-COMPARABLE\]')
        self.assertIn('; replaced by x-11111111 (a repair)', self._run_cli('list', '--store', store)[1])
        self.assertEqual(self._run_cli('compare-runs', '--exact', a, mine)[0], 0)       # the history stays readable
        import audio3d
        import ssim
        for tool in (ssim, audio3d):
            said = []
            self.assertEqual(tool.compare(mine, store, names=['scn'], out=said.append), ([], 1))
            self.assertEqual(said, ['scn: NOT COMPARABLE no reference any more: replaced by x-11111111 (a repair)  '
                                    '[retail-00000000/box-64x64/scn]'])
        baseline.write_exact(unit)
        rc, out = self._run_cli('verify', '--store', store)     # the store's own check: the name must lead somewhere
        self.assertEqual(rc, 1, out)
        self.assertIn('replaced.json: this store has no x-11111111/box-64x64/scn', out)
        new = os.path.join(store, 'runs', 'x-11111111', 'box-64x64', 'scn')
        self._run_dir(new, '20261212-000001', stored=True)
        baseline.write_exact(new)
        self.assertNotIn('replaced.json', self._run_cli('verify', '--store', store)[1])
        for bad in ('', '[]', '{}', '{"by": "x-11111111"}', '{"by": "", "why": "a"}', '{"by": 1, "why": "a"}',
                    '{"by": "x", "why": null}'):
            with self.subTest(bad):
                with open(mark, 'w', encoding='utf-8') as f:
                    f.write(bad)
                rc, out = verify(mine)
                self.assertEqual(rc, 2, out)
                self.assertIn('replaced.json cannot be read', out)
                self.assertIn('replaced.json cannot be read', self._run_cli('verify', '--store', store)[1])

    def test_one_replaced_scenario_of_two(self):
        """The other scenario of the run is still compared and named, and the run does not pass."""
        store = os.path.join(self.tmp.name, 'store')
        run = os.path.join(self.tmp.name, 'out')
        for n in ('one_scn', 'two_scn'):
            self._run_dir(os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', n), '20261211-000001', n, stored=True)
            self._run_dir(run, '20261212-00000' + str(len(n)) + n, n)
        baseline.write_json(os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'one_scn', baseline.REPLACED_FILE),
                            {'by': 'x-11111111', 'why': 'a repair'})
        rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', run, '--client', 'retail-00000000')
        self.assertEqual(rc, 2, out)
        self.assertIn('one_scn: NOT COMPARABLE no reference any more', out)
        self.assertRegex(out, r'(?m)^two_scn: SAME')
        self.assertRegex(out, r'(?m)^RES .* 1/2 exit=2 fail=\[one_scn:NOT-COMPARABLE\]')

    def test_the_audio_entry_does_not_move_the_reported_run(self):
        """verify reports the stored run with the fewest differences: an item and a value difference count as one, so
        naming both cannot turn a DIFF (exit 1) into another run's NOT COMPARABLE (exit 2)."""
        store = os.path.join(self.tmp.name, 'store')
        unit = os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn')
        self._run_dir(unit, '20261211-000001', stored=True)
        self._run_dir(unit, '20261211-000002', stored=True)
        mine = self._run_dir(self.tmp.name, 'mine')
        real, calls = baseline.exact_compare_scenario, []

        def compare(*a, **kw):
            calls.append(1)
            if len(calls) == 2:
                return False, ['state: NOT COMPARABLE (x)'], ''
            with mock.patch.object(baseline, 'audio_exact_diff', return_value='item 3: x vs y'), \
                    mock.patch.object(baseline, 'audio_values_diff', return_value='frame 9 volume 1 vs 2'):
                return real(*a, **kw)
        with mock.patch.object(baseline, 'exact_compare_scenario', compare):
            rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', mine, '--client', 'retail-00000000')
        self.assertEqual(rc, 1, out)
        self.assertIn('audio: item 3: x vs y; audio values: frame 9 volume 1 vs 2', out)

    def test_a_diff_says_what_was_not_compared(self):
        a = baseline._load_run_exact(self._run_dir(self.tmp.name, 'a'))['scenarios']['scn']
        b = baseline._load_run_exact(self._run_dir(self.tmp.name, 'b', pixel=(10, 20)))['scenarios']['scn']
        old = {k: dict(v, schema=1) for k, v in b['audio_by_cut'].items() if v}
        self.assertTrue(old)
        same, _, notes = baseline.exact_compare_scenario(a, dict(b, audio_by_cut=old), mask=[])
        self.assertFalse(same)
        self.assertIn('audio values: NOTHING COMPARED', notes)
        con = {'profiles': ['pixels']}
        same, _, notes = baseline.exact_compare_scenario(dict(a, contract=con), dict(b, contract=con), mask=[])
        self.assertFalse(same)
        self.assertEqual(baseline.not_declared_layers(notes), ['network', 'draw', 'audio', 'state'])

    def test_every_differing_layer_and_file_is_named(self):
        """No difference hides another: every shot and draw log by name, audio values beside a differing item."""
        a = self._run_dir(self.tmp.name, 'a')
        b = self._run_dir(self.tmp.name, 'b', pixel=(10, 20), world_x=1e-6)
        la, lb = baseline._load_run_exact(a), baseline._load_run_exact(b)
        sa, sb = la['scenarios']['scn'], lb['scenarios']['scn']
        for s in (sa, sb):
            for layer in ('shots', 'drawlogs'):
                s[layer].update({k: s[layer]['one'] for k in ('two', 'three')})
        same, diffs, _ = baseline.exact_compare_scenario(sa, sb, mask=[])
        self.assertFalse(same)
        self.assertTrue(diffs[0].endswith(' (+2 more shots: three, two)'), diffs)
        self.assertTrue(diffs[1].endswith(' (+2 more draw logs: three, two)'), diffs)
        with mock.patch.object(baseline, 'audio_exact_diff', return_value='item 3: x vs y'), \
                mock.patch.object(baseline, 'audio_values_diff', return_value='frame 9 volume 1 vs 2'):
            same, diffs, _ = baseline.exact_compare_scenario(sa, sa, mask=[])
        self.assertFalse(same)
        self.assertEqual(diffs, ['audio: item 3: x vs y; audio values: frame 9 volume 1 vs 2'])   # one entry

    def test_diff_matrix_value_no_slack_no_multiset(self):
        a = self._run_dir(self.tmp.name, 'a')
        b = self._run_dir(self.tmp.name, 'b', world_x=1e-6)
        rc, out = self._run_cli('compare-runs', a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('draw log one: draw 0 world[12]: 0 vs 1e-06', out)
        # draw order / extra draw is DIFF (no multiset fallback)
        c = self._run_dir(self.tmp.name, 'c')
        baseline.write_json(os.path.join(c, 'shot_one_00010.json'), drawlog(extra_at=0))
        rc, out = self._run_cli('compare-runs', a, c)
        self.assertEqual(rc, 1, out)
        self.assertIn('draw log one: draw 1 call:', out)

    def test_diff_audio_item_strict_2d_and_random_set(self):
        a = self._run_dir(self.tmp.name, 'a')
        # 2D item changed (click.wav -> other): exact mode catches it
        b = self._run_dir(self.tmp.name, 'b', audio_items=[
            {'ev': 'open', 'h': 'm1', 'file': '1492_00_323Se.mp3', 'tick': 100, 'f': 1, 't': 10},
            {'ev': 'start', 'h': 'm1', 'snd': '1492_00_323Se.mp3', 'tick': 110, 'f': 1, 't': 20},
            {'ev': 'stop', 'h': 's1', 'snd': 'aa:10', 'tick': 120, 'f': 2, 't': 30},
        ])
        rc, out = self._run_cli('compare-runs', a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('audio: item 2: start s click.wav at frame 2 vs stop s click.wav at frame 2', out)
        # AUDIO_RANDOM_SETS variant (323Se vs 324Se) is NOT tolerated in exact mode
        c = self._run_dir(self.tmp.name, 'c', audio_items=[
            {'ev': 'open', 'h': 'm1', 'file': '1492_00_324Se.mp3', 'tick': 100, 'f': 1, 't': 10},
            {'ev': 'start', 'h': 'm1', 'snd': '1492_00_324Se.mp3', 'tick': 110, 'f': 1, 't': 20},
            {'ev': 'start', 'h': 's1', 'snd': 'aa:10', 'tick': 120, 'f': 2, 't': 30},
        ])
        rc, out = self._run_cli('compare-runs', a, c)
        self.assertEqual(rc, 1, out)
        self.assertIn('audio: item 0: open m 1492_00_323Se.mp3 at frame 1 vs open m 1492_00_324Se.mp3 at frame 1', out)

    def test_diff_packet_both_ways_and_keepalive(self):
        a = self._run_dir(self.tmp.name, 'a')
        # server -> client ('sent') packet changed
        b = self._run_dir(self.tmp.name, 'b', events_pkts=[
            '00:00:00.100 Sector connection #1: received LOGIN 0x0002, 137 bytes',
            '00:00:00.110 Sector connection #1: sent CLIENT_SET_TIME 0x0034, 16 bytes',
            '00:00:00.120 Sector connection #1: received KEEP_ALIVE 0x0001, 4 bytes',
            '00:00:00.130 Sector connection #1: sent START 0x0005, 4 bytes',
        ])
        rc, out = self._run_cli('compare-runs', a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('packets 4 vs 4: message 1: sent CLIENT_SET_TIME 12 vs sent CLIENT_SET_TIME 16', out)
        # KEEP_ALIVE is not skipped in exact mode
        c = self._run_dir(self.tmp.name, 'c', events_pkts=[
            '00:00:00.100 Sector connection #1: received LOGIN 0x0002, 137 bytes',
            '00:00:00.110 Sector connection #1: sent CLIENT_SET_TIME 0x0034, 12 bytes',
            '00:00:00.130 Sector connection #1: sent START 0x0005, 4 bytes',
        ])
        rc, out = self._run_cli('compare-runs', a, c)
        self.assertEqual(rc, 1, out)
        self.assertIn('packets 4 vs 3: message 2: received KEEP_ALIVE 4 vs sent START 4', out)

    def test_compare_runs_masks_the_clients_garbage_and_says_so(self):
        def payload(pointers, after):
            p = bytearray(137)
            p[96:104] = bytes.fromhex(pointers * 2)
            p[128] = after
            return p.hex()

        def run(name, hexes):
            d = self._run_dir(self.tmp.name, name)
            with open(os.path.join(d, 'events.log'), 'w') as f:      # a test server run's: no date before t=
                f.write('  0.01 e2e     scenario scn\n'
                        '  0.10 antprox t=1 #1 Sector connection #1: received LOGIN 0x0002, 137 bytes on channel 1\n')
            with open(os.path.join(d, 'testserver.log'), 'w') as f:
                f.write(f't=1 #1 Sector connection #1: received LOGIN 0x0002, 137 bytes on channel 1 | {hexes}\n')
            return d

        a = run('a', payload('28827515', 0xB8))
        rc, out = self._run_cli('compare-runs', a, run('b', payload('00877509', 0xB8)))
        self.assertEqual(rc, 0, out)
        self.assertIn('fixed frames, masked: LOGIN 8 bytes of 1 message (6 differed)', out)
        self.assertIn('client garbage, all scenarios: masked: LOGIN 8 bytes of 1 message (6 differed)', out)
        rc, out = self._run_cli('compare-runs', a, run('c', payload('60f76215', 0x60)))
        self.assertEqual(rc, 1, out)
        self.assertIn('on channel 1: bytes 128 (masked: LOGIN 8 bytes of 1 message', out)

    def test_semantic_logs_never_stand_in_for_device_logs(self):
        # no contract.json: the device logs are compared, whatever sem logs lie beside them
        import test_capture_native
        a, b = self._run_dir(self.tmp.name, 'a'), self._run_dir(self.tmp.name, 'b', world_x=5)
        same = self._run_dir(self.tmp.name, 'same')
        for d in (a, b):
            with open(os.path.join(d, 'sem_one_00010.json'), 'w', encoding='utf-8') as f:
                f.write(test_capture_native.sem_log(shot='one', frame=10))
        self.assertEqual(self._run_cli('compare-runs', a, b)[0], 1)
        rc, out = self._run_cli('compare-runs', a, same)
        self.assertEqual(rc, 0, out)
        native = {'contract': '1.8', 'binding': 'native', 'profiles': sorted(baseline.STORED_LAYERS)}
        for d in (a, b):                                    # declared, and both kinds there: both are compared
            baseline.write_json(os.path.join(d, 'contract.json'), native)
        self.assertIn('draw log one: ', self._run_cli('compare-runs', a, b)[1])

    def test_verify_exact_reads_stored_semantic_draw_logs(self):
        import test_capture_native
        native = {'contract': '1.8', 'binding': 'native', 'profiles': ['core', 'draw', 'pixels']}

        def put(d, text, gz):
            os.remove(os.path.join(d, 'shot_one_00010.json'))
            baseline.write_json(os.path.join(d, 'contract.json'), native)
            if text:
                with (gzip.open(os.path.join(d, 'sem_one_00010.json.gz'), 'wt', encoding='utf-8') if gz
                      else open(os.path.join(d, 'sem_one_00010.json'), 'w', encoding='utf-8')) as f:
                    f.write(text)
            return d
        store, good = os.path.join(self.tmp.name, 'store'), test_capture_native.sem_log(shot='one', frame=10)
        d = put(self._run_dir(os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn'), '20261216-000001',
                              stored=True), good, True)
        man = baseline.read_json(os.path.join(d, 'manifest.json'))
        baseline.write_json(os.path.join(d, 'manifest.json'), dict(man, drawlogs=[]))
        other = test_capture_native.sem_log(shot='one', frame=10, w=641)
        for n, (text, want, said) in enumerate(((good, 0, '1 draw logs equal'), (other, 1, 'viewport'),
                                                (None, 1, 'draw log one: missing in '))):
            rc, out = self._run_cli('verify', '--exact', '--store', store, '--run',
                                    put(self._run_dir(self.tmp.name, f'mine{n}'), text, False),
                                    '--client', 'retail-00000000', '--env', 'box-64x64')
            self.assertEqual(rc, want, out)
            self.assertIn(said, out)

    def test_verify_exact_run_against_store_and_set(self):
        store = os.path.join(self.tmp.name, 'store')
        scen_dir = os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn')
        # Note: intentionally no noise.json written; verify --exact must not need it
        s1 = self._run_dir(scen_dir, '20261216-000001', stored=True)
        self._run_dir(scen_dir, '20261216-000002', stored=True)
        mine = self._run_dir(self.tmp.name, 'mine')
        rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', mine,
                                '--client', 'retail-00000000', '--env', 'box-64x64')
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME', out)
        self.assertIn('2 runs]', out)
        # stored run leaves itself out and still passes against the other identical stored run
        rc, out = self._run_cli('verify', '--exact', '--store', store,
                                '--run', os.path.join(s1, 'manifest.json'))
        self.assertEqual(rc, 0, out)
        self.assertIn('1 runs, the run itself left out', out)
        # set mode with missing scenario fails
        set_dir = os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'myset')
        make_set_run(set_dir, '20261216-000003', order=('a', 'b'), logs=drawlog())
        partial = make_set_run(self.tmp.name, 'partial', order=('a',), stored=False, logs=drawlog())
        rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', partial, '--set', 'myset')
        self.assertEqual(rc, 1, out)
        self.assertIn('a: SAME', out)
        self.assertIn('SKIP: b', out)

    def test_cli_validation(self):
        with self.assertRaises(SystemExit):
            baseline.main(['verify', '--exact'])
        with self.assertRaises(SystemExit):
            baseline.main(['compare-runs', 'only_one'])


class AudioValues(unittest.TestCase):
    """The audio summary's schema 2 (contract C-AUD-4's values, O-AUD-2; issue #77): the integer settings as changes
    per (handle, sound), the items' positions, the 3D floats' digest per frame; a schema-1 summary gives the values
    NOTHING COMPARED, never a plain SAME; resummarize rebuilds schema 2 from a kept raw log; check-recapture."""
    _run_dir = ExactMode._run_dir
    _run_cli = ExactMode._run_cli

    ITEMS = [
        {'ev': 'open', 'h': 'm1', 'file': 'a.mp3', 'tick': 100, 'f': 1, 't': 10},
        {'ev': 'volume', 'h': 'm1', 'snd': 'a.mp3', 'v': 63, 'tick': 100, 'f': 1, 't': 10},
        {'ev': 'start', 'h': 'm1', 'snd': 'a.mp3', 'tick': 110, 'f': 1, 't': 20},
        {'ev': 'stop', 'h': 'm1', 'snd': 'a.mp3', 'pos_ms': 40, 'len_ms': 900, 'tick': 120, 'f': 2, 't': 30},
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def items(self, **change):
        """ITEMS with the volume event's fields changed."""
        return [dict(e, **change) if e['ev'] == 'volume' else e for e in self.ITEMS]

    def raw(self, d, lines):
        with open(os.path.join(d, 'audio.jsonl'), 'w', encoding='utf-8') as f:
            f.write(''.join(ln + '\n' for ln in lines))

    def test_schema_2_fields_from_a_log(self):
        path = os.path.join(self.tmp.name, 'audio.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('{"i":0,"t":0,"tick":5,"f":3,"ev":"volume","h":"m1","snd":"a.mp3","v":100}\n'
                    '{"i":1,"t":0,"tick":5,"f":3,"ev":"loop_block","h":"m1","snd":"a.mp3","start":0,"end":-1}\n'
                    '{"i":2,"t":0,"tick":5,"f":3,"ev":"start","h":"m1","snd":"a.mp3"}\n'
                    '{"i":3,"t":9,"tick":7,"f":4,"ev":"position","h":"t1","snd":"bb:10","x":1.5,"y":-2,'
                    '"z":3.42285418e-008}\n'
                    '{"i":4,"t":9,"tick":7,"f":4,"ev":"effects","h":"t1","snd":"bb:10","v":0.25}\n'
                    '{"i":5,"t":9,"tick":7,"f":5,"ev":"stop","h":"t1","snd":"bb:10","pos":7,"len":30}\n'
                    '{"i":6,"t":9,"tick":7,"f":5,"ev":"pause","h":"m1","snd":"a.mp3","pos_ms":12,"len_ms":800}\n')
        import audiolog
        ev = audiolog.load(path)
        self.assertEqual(ev[3]['z'].text, '3.42285418e-008')    # the logged text kept, the value a float
        a = baseline.audio_summary(ev, {})
        self.assertEqual(a['schema'], 2)
        self.assertEqual(a['values'], [[3, 'volume', 'm', 'a.mp3', 100], [3, 'loop_block', 'm', 'a.mp3', 0, -1]])
        self.assertEqual([x[6] for x in a['sequence']], [None, [7, 30], [12, 800]])
        self.assertEqual(a['floats']['lines'], 2)
        text = 'position t1 bb:10 x=1.5 y=-2 z=3.42285418e-008\neffects t1 bb:10 v=0.25'
        self.assertEqual(a['floats']['frames'], [[4, audiolog.fnv64(text.encode())]])
        self.assertEqual(baseline.audio_schema1(a)['sequence'][1], ['stop', 't', 'bb:10', None, 5, 9])
        self.assertNotIn('values', baseline.audio_schema1(a))

    def test_values_fold_to_change_points_per_handle_and_sound(self):
        ev = [{'ev': 'volume', 'h': 's1', 'snd': 'x', 'v': 5, 'f': 1},
              {'ev': 'volume', 'h': 's1', 'snd': 'x', 'v': 5, 'f': 2},      # a repeat: not a change
              {'ev': 'pan', 'h': 's1', 'snd': 'x', 'v': 5, 'f': 2},         # another setting
              {'ev': 'volume', 'h': 's2', 'snd': 'x', 'v': 5, 'f': 3},      # another handle
              {'ev': 'volume', 'h': 's1', 'snd': 'y', 'v': 5, 'f': 4},      # the handle's next sound
              {'ev': 'volume', 'h': 's1', 'snd': 'x', 'v': 5, 'f': 5},      # back to x at 5: no change on (s1, x)
              {'ev': 'volume', 'h': 's1', 'snd': 'x', 'v': 6, 'f': 6}]
        self.assertEqual(baseline.audio_summary(ev, {})['values'],
                         [[1, 'volume', 's', 'x', 5], [2, 'pan', 's', 'x', 5], [3, 'volume', 's', 'x', 5],
                          [4, 'volume', 's', 'y', 5], [6, 'volume', 's', 'x', 6]])

    def test_a_volume_only_change_is_a_diff(self):          # issue #77
        a = self._run_dir(self.tmp.name, 'a', audio_items=self.items())
        b = self._run_dir(self.tmp.name, 'b', audio_items=self.items(v=64))
        rc, out = self._run_cli('compare-runs', a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF audio values: frame 1 volume m a.mp3 63 vs 64', out)
        rc, out = self._run_cli('compare-runs', a, self._run_dir(self.tmp.name, 'c', audio_items=self.items()))
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME ', out)
        self.assertIn('audio values equal (1 changes, 1 positions, 0 float frames)', out)
        stop = [dict(e, pos_ms=41) if e['ev'] == 'stop' else e for e in self.ITEMS]
        rc, out = self._run_cli('compare-runs', a, self._run_dir(self.tmp.name, 'd', audio_items=stop))
        self.assertEqual(rc, 1, out)
        self.assertIn('audio values: frame 2 item 2 stop m a.mp3 position 40/900 vs 41/900', out)

    def test_a_schema_1_reference_is_nothing_compared_not_same(self):
        store = os.path.join(self.tmp.name, 'store')
        scen = os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn')
        for r in ('20261216-000001', '20261216-000002'):
            d = self._run_dir(scen, r, stored=True, audio_items=self.items())
            old = baseline.audio_schema1(baseline.read_json(os.path.join(d, 'audio-scn.json')))
            baseline.write_json(os.path.join(d, 'audio-scn.json'), dict(old, schema=1))
            man = baseline.read_json(os.path.join(d, 'manifest.json'))
            man['files']['audio-scn.json']['sha256'] = baseline.sha256_file(os.path.join(d, 'audio-scn.json'))
            baseline.write_json(os.path.join(d, 'manifest.json'), man)
        # a volume the schema-1 reference cannot see: the items equal, the values not compared
        mine = self._run_dir(self.tmp.name, 'mine', audio_items=self.items(v=64))
        rc, out = self._run_cli('verify', '--exact', '--store', store, '--run', mine, '--client', 'retail-00000000')
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME (audio values NOTHING COMPARED) ', out)
        self.assertIn('audio values: NOTHING COMPARED (reference summaries are schema 1)', out)
        self.assertNotIn('scn: SAME 4', out)
        self.assertIn('0 of 1 scenarios the same as the baseline, 1 more SAME with the audio values NOTHING COMPARED',
                      out)
        rc, out = self._run_cli('compare-runs', os.path.join(scen, '20261216-000001'), mine)
        self.assertIn("scn: SAME (audio values NOTHING COMPARED) ", out)
        self.assertIn("audio values: NOTHING COMPARED (the first run's summaries are schema 1)", out)
        self.assertIn('0 of 1 scenarios the same, 1 more SAME with the audio values NOTHING COMPARED', out)
        self.assertEqual(baseline.same_word({'x': (1, 'r')}, 'audio values: NOTHING COMPARED (...)'),
                         'SAME (1 declared deviation(s), audio values NOTHING COMPARED)')

    def test_a_float_digest_change_names_the_first_frame(self):
        def run(name, z):
            d = self._run_dir(self.tmp.name, name)
            self.raw(d, ['{"ev":"start","h":"t1","snd":"aa:10","tick":100,"f":1,"t":10}',
                         '{"ev":"position","h":"t1","snd":"aa:10","x":1,"y":2,"z":3,"tick":100,"f":2,"t":10}',
                         f'{{"ev":"position","h":"t1","snd":"aa:10","x":1,"y":2,"z":{z},"tick":100,"f":3,"t":10}}',
                         '{"ev":"orientation","h":"l1","fx":0.5,"fy":0,"fz":1,"ux":0,"uy":1,"uz":0,"tick":100,"f":4,'
                         '"t":10}'])
            return d
        a = run('a', '4.5')
        rc, out = self._run_cli('compare-runs', a, run('b', '4.5'))
        self.assertEqual(rc, 0, out)
        self.assertIn('audio values equal (0 changes, 0 positions, 3 float frames)', out)
        rc, out = self._run_cli('compare-runs', a, run('c', '4.50000048'))
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r'scn: DIFF audio values: frame 3 3D floats digest [0-9a-f]{16} vs [0-9a-f]{16}')

    def test_resummarize_round_trip(self):
        scen = os.path.join(self.tmp.name, 'store', 'runs', 'retail-00000000', 'box-64x64', 'scn')
        d = self._run_dir(scen, '20261216-000001', stored=True, audio_items=self.items())
        new = baseline.read_json(os.path.join(d, 'audio-scn.json'))
        baseline.write_json(os.path.join(d, 'audio-scn.json'), dict(baseline.audio_schema1(new), schema=1))
        rc, out = self._run_cli('resummarize', d)
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: schema 1 fields equal; schema 2: 1 changes, 1 positions, 0 float frames', out)
        self.assertIn('(checked only; --write replaces the summaries)', out)
        self.assertEqual(baseline.read_json(os.path.join(d, 'audio-scn.json'))['schema'], 1)
        rc, out = self._run_cli('resummarize', scen, '--write')
        self.assertEqual(rc, 0, out)
        self.assertEqual(baseline.read_json(os.path.join(d, 'audio-scn.json')), new)
        man = baseline.read_json(os.path.join(d, 'manifest.json'))
        self.assertEqual(man['files']['audio-scn.json']['sha256'],
                         baseline.sha256_file(os.path.join(d, 'audio-scn.json')))
        self.assertEqual(man['audio_resummarized']['from'], 'audio.jsonl')
        # a stored summary the raw log does not give, or no raw log: refused
        baseline.write_json(os.path.join(d, 'audio-scn.json'), dict(new, events=99))
        rc, out = self._run_cli('resummarize', d)
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF the rebuilt summary differs from the stored one in events', out)
        os.remove(os.path.join(d, 'audio.jsonl'))
        rc, out = self._run_cli('resummarize', d)
        self.assertEqual(rc, 1, out)
        self.assertIn('NOT REBUILT: no raw audio log kept', out)

    def test_the_store_keeps_a_large_raw_log_gzipped(self):
        src = self._run_dir(self.tmp.name, 'session', scenario='_det_idle', audio_items=self.items())
        store = os.path.join(self.tmp.name, 'store')
        common = {'exe_sha256': '0' * 64, 'data': {}, 'registry': {}, 'machine': {}, 'proxy': {}, 'antprox': {},
                  'enb': {}, 'server': {}, 'method': 'det', 'contract': {}, 'builds': {}}
        res = baseline.read_json(os.path.join(src, 'result-_det_idle.json'))
        with mock.patch.object(baseline, 'AUDIO_RAW_MAX', 0):
            dest, again = [baseline.store_run(store, 'retail-00000000', 'box', '_det_idle', src, res, 0, common, {},
                                              None, lambda s: None) for _ in range(2)]
        self.assertFalse(os.path.exists(os.path.join(dest, 'audio.jsonl')))
        man = baseline.read_json(os.path.join(dest, 'manifest.json'))
        self.assertEqual((man['audio_log']['kept'], man['audio_log']['gz']), (False, 'audio.jsonl.gz'))
        self.assertEqual(baseline.sha256_file(os.path.join(dest, 'audio.jsonl.gz')),
                         baseline.sha256_file(os.path.join(again, 'audio.jsonl.gz')))     # no time in the header
        self.assertEqual(baseline.read_json(os.path.join(dest, 'audio-_det_idle.json'))['schema'], 2)
        rc, out = self._run_cli('resummarize', dest)
        self.assertEqual(rc, 0, out)                # read from the .gz, its SHA-256 the manifest's
        self.assertIn('schema 1 fields equal', out)

    def schema1(self, d):
        """Turns stored run D's summary into schema 1, as a run stored before schema 2 has it."""
        a = baseline.read_json(os.path.join(d, 'audio-scn.json'))
        baseline.write_json(os.path.join(d, 'audio-scn.json'), dict(baseline.audio_schema1(a), schema=1))
        man = baseline.read_json(os.path.join(d, 'manifest.json'))
        man['files']['audio-scn.json']['sha256'] = baseline.sha256_file(os.path.join(d, 'audio-scn.json'))
        baseline.write_json(os.path.join(d, 'manifest.json'), man)

    def store(self, *schemas):
        scen = os.path.join(self.tmp.name, 'store', 'runs', 'retail-00000000', 'box-64x64', 'scn')
        for k, schema in enumerate(schemas):
            d = self._run_dir(scen, f'20261216-00000{k + 1}', stored=True, audio_items=self.items())
            if schema == 1:
                self.schema1(d)
        return os.path.join(self.tmp.name, 'store'), scen

    def verify(self, store, items):
        mine = self._run_dir(self.tmp.name, f'mine{len(os.listdir(self.tmp.name))}', audio_items=items)
        return self._run_cli('verify', '--exact', '--store', store, '--run', mine, '--client', 'retail-00000000')

    def test_verify_exact_against_a_schema_2_baseline(self):
        store, _ = self.store(2, 2)
        rc, out = self.verify(store, self.items())
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME 4 packets', out)
        self.assertIn('audio values equal (1 changes, 1 positions, 0 float frames)', out)
        rc, out = self.verify(store, self.items(ev='rate', v=22050))
        self.assertEqual(rc, 1, out)
        self.assertIn('audio values: change 0: frame 1 rate m a.mp3 22050 vs frame 1 volume m a.mp3 63', out)
        # a volume and a position difference: each class's first, neither hiding the other
        both = [dict(e, pos_ms=41) if e['ev'] == 'stop' else e for e in self.items(v=64)]
        rc, out = self.verify(store, both)
        self.assertEqual(rc, 1, out)
        self.assertIn('audio values: frame 1 volume m a.mp3 64 vs 63; frame 2 item 2 stop m a.mp3 position 41/900 vs '
                      '40/900', out)

    def test_a_folder_of_schema_1_and_schema_2_runs(self):
        store, _ = self.store(1, 2)
        rc, out = self.verify(store, self.items())
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME 4 packets', out)               # from the run whose values were compared
        self.assertIn('audio values equal (1 changes', out)
        self.assertIn('audio values not compared against 20261216-000001 (schema 1 summaries; compared against '
                      'another stored run)', out)
        self.assertIn('1 of 1 scenarios the same as the baseline', out)
        rc, out = self.verify(store, self.items(v=64))
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF against 20261216-000002: audio values: frame 1 volume m a.mp3 64 vs 63', out)

    def test_totals_with_declared_deviations_and_nothing_compared(self):
        self.assertEqual(baseline.nothing_total_text(1, 1), '')
        self.assertEqual(baseline.nothing_total_text(3, 1), '; the audio values NOTHING COMPARED in 3 SAME scenario(s) '
                                                            'in all, 2 of them among the declared ones')
        import detrun
        rows = {('ours-1', 'retail-1'): {
            'a': ('SAME (2 declared deviation(s), audio values NOTHING COMPARED)', ''),
            'b': ('SAME (audio values NOTHING COMPARED)', ''), 'c': ('SAME', '')}}
        table = detrun.format_table(['a', 'b', 'c'], ['retail-1'], ['ours-1'], rows)
        self.assertIn('detrun: 1 of 3 comparisons SAME, 1 more SAME only by declared deviations, 1 more SAME with the '
                      'audio values NOTHING COMPARED; the audio values NOTHING COMPARED in 2 SAME comparison(s) in all, '
                      '1 of them among the declared ones', table)
        self.assertIn('ours vs retail-1: 1/3 SAME, 1 declared, 2 audio values NOTHING COMPARED', table)

    def test_the_3d_floats_are_not_compared_against_retail(self):
        from deviations import Build
        self.assertEqual(baseline.floats_across_clients(Build('next-transitional'), Build('retail')), 'retail')
        self.assertEqual(baseline.floats_across_clients(Build('client-exact'), Build('next-portable')), 'client-exact')
        for a, b in (('client-exact', 'retail'), ('next-transitional', 'next-transitional'), (None, 'retail')):
            self.assertIsNone(baseline.floats_across_clients(Build(a), Build(b)))

        def run(name, z):
            d = self._run_dir(self.tmp.name, name)
            self.raw(d, ['{"ev":"start","h":"t1","snd":"aa:10","tick":100,"f":1,"t":10}',
                         '{"ev":"volume","h":"t1","snd":"aa:10","v":5,"tick":100,"f":1,"t":10}',
                         f'{{"ev":"position","h":"t1","snd":"aa:10","x":1,"y":2,"z":{z},"tick":100,"f":2,"t":10}}'])
            return baseline._load_run_exact(d)['scenarios']['scn']
        a, b = run('a', '4.5'), run('b', '4.25')
        ours, retail = Build('next-transitional'), Build('retail')
        same, diffs, summary = baseline.exact_compare_scenario(dict(a, build=ours), dict(b, build=retail))
        self.assertTrue(same, diffs)
        self.assertIn('audio 3D floats NOT COMPARED (against retail, O-AUD-2)', summary)
        self.assertIn('audio values equal (1 changes, 0 positions, 3D floats not compared)', summary)
        same, diffs, _ = baseline.exact_compare_scenario(dict(a, build=Build('client-exact')), dict(b, build=retail))
        self.assertFalse(same)
        self.assertIn('audio values: frame 2 3D floats digest', diffs[0])
        c = run('c', '4.25')
        c['audio_by_cut']['end']['values'][0][4] = 6            # an integer value still differs against retail
        same, diffs, summary = baseline.exact_compare_scenario(dict(a, build=ours), dict(c, build=retail))
        self.assertFalse(same)
        self.assertIn('audio values: frame 1 volume t aa:10 5 vs 6', diffs[0])
        self.assertIn('audio 3D floats NOT COMPARED (against retail, O-AUD-2)', summary)

    def test_a_negative_zero_keeps_its_text(self):
        path = os.path.join(self.tmp.name, 'audio.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('{"f":1,"ev":"position","h":"l1","x":-0,"y":0,"z":1.5}\n')
        import audiolog
        e = audiolog.load(path)[0]
        self.assertEqual((e['x'], e['x'].text, json.dumps(e['x'])), (0, '-0', '0'))
        self.assertIn('x=-0 y=0 z=1.5', baseline._afloat_text(e))

    def test_resummarize_write_catches_stored_runs_that_differ(self):
        scen = os.path.join(self.tmp.name, 'store', 'runs', 'retail-00000000', 'box-64x64', 'scn')
        for k, v in ((1, 63), (2, 64)):       # schema 1 hid the volume: the stored runs read exact
            d = self._run_dir(scen, f'20261216-00000{k}', stored=True, audio_items=self.items(v=v))
            self.schema1(d)
            man = baseline.read_json(os.path.join(d, 'manifest.json'))
            baseline.write_json(os.path.join(d, 'manifest.json'), dict(man, method='det'))
        rc, out = self._run_cli('resummarize', scen, '--write')
        self.assertEqual(rc, 1, out)
        self.assertIn('baseline: DIFF scn 20261216-000001 vs 20261216-000002: scn: audio values: frame 1 volume', out)
        self.assertIn('exact.json rewritten: 1 pair(s) of stored runs DIFF', out)

    def test_resummarize_refuses_a_corrupt_or_lfs_log(self):
        scen = os.path.join(self.tmp.name, 'store', 'runs', 'retail-00000000', 'box-64x64', 'scn')
        d = self._run_dir(scen, '20261216-000001', stored=True, audio_items=self.items())
        os.remove(os.path.join(d, 'audio.jsonl'))
        with open(os.path.join(d, 'audio.jsonl.gz'), 'wb') as f:
            f.write(b'\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03garbage')
        rc, out = self._run_cli('resummarize', d)
        self.assertEqual(rc, 1, out)
        self.assertIn('NOT REBUILT: audio.jsonl.gz unreadable', out)
        with open(os.path.join(d, 'audio.jsonl.gz'), 'wb') as f:
            f.write(baseline.LFS_HEAD + b'\noid sha256:00\n')
        rc, out = self._run_cli('resummarize', d)
        self.assertIn('NOT REBUILT: audio.jsonl.gz is a Git LFS pointer: run git lfs pull', out)

    def test_check_recapture_error_paths(self):
        empty = os.path.join(self.tmp.name, 'empty')
        os.makedirs(empty)
        old = os.path.join(self.tmp.name, 'old')
        d = self._run_dir(os.path.join(old, 'scn'), '1', stored=True, audio_items=self.items())
        self.schema1(d)
        for new in (empty, os.path.join(self.tmp.name, 'missing')):
            rc, out = self._run_cli('check-recapture', new, old)
            self.assertEqual(rc, 1, out)
            self.assertIn('baseline check-recapture: no stored runs in', out)
        rc, out = self._run_cli('check-recapture', old, empty)
        self.assertEqual(rc, 1, out)
        # a NEW folder named otherwise is paired with OLD's, and its runs that disagree fail
        new = os.path.join(self.tmp.name, 'new-take')
        self._run_dir(new, 'a', stored=True, audio_items=self.items())
        self._run_dir(new, 'b', stored=True, audio_items=self.items(v=64))
        rc, out = self._run_cli('check-recapture', new, os.path.join(old, 'scn'))
        self.assertEqual(rc, 1, out)
        self.assertIn("scn/scn: DIFF the re-capture's runs a vs b differ: scn: audio values: frame 1 volume m a.mp3 "
                      '63 vs 64', out)
        shutil.rmtree(os.path.join(new, 'b'))
        rc, out = self._run_cli('check-recapture', new, os.path.join(old, 'scn'))
        self.assertEqual(rc, 0, out)
        # an OLD run whose kept raw log cannot be rebuilt is a DIFF, never a silent schema 1
        with open(os.path.join(d, 'audio.jsonl'), 'a', encoding='utf-8') as f:
            f.write('{"ev":"start","h":"m9","snd":"x"}\n')                 # no longer the manifest's log
        man = baseline.read_json(os.path.join(d, 'manifest.json'))
        baseline.write_json(os.path.join(d, 'manifest.json'), dict(man, audio_log={'sha256': '0' * 64}))
        rc, out = self._run_cli('check-recapture', new, os.path.join(old, 'scn'))
        self.assertEqual(rc, 1, out)
        self.assertIn('stored run 1: its raw audio log cannot be rebuilt: audio.jsonl is not the log the manifest '
                      'names', out)

    def test_same_line_takes_the_skin_clause_and_names_every_schema_1_sibling(self):
        nothing = 'audio values: NOTHING COMPARED (reference summaries are schema 1)'
        most = ({'run': 'r2'}, True, [], '4 packets, audio values equal (1 changes, 1 positions, 0 float frames)', {})
        older = [({'run': r}, True, [], f'4 packets, {baseline.SKIN_NOTE}: 1 draw, {nothing}', {}) for r in ('r1', 'r3')]
        line = baseline.same_line(most, [older[0], most, older[1]])
        self.assertIn(f', {baseline.SKIN_NOTE}: 1 draw', line)
        self.assertNotIn(baseline.VALUES_NOTHING, line)         # the sibling's note never downgrades the SAME
        self.assertEqual(baseline.same_word({}, line), 'SAME')
        self.assertIn('audio values not compared against r1, r3 (schema 1 summaries; compared against another stored '
                      'run)', line)

    def test_unread_files_reads_the_raw_log_only_when_needed(self):
        d = self._run_dir(self.tmp.name, 'a', audio_items=self.items())
        summ = baseline.session_audio(d, [('scn', {'tick_end': 500})], 'end')[0]
        for f in ('shot_one_00010.png', 'shot_one_00010.json'):         # the audio alone
            os.remove(os.path.join(d, f))
        with mock.patch('audiolog.load', side_effect=AssertionError('read')):
            self.assertEqual(baseline.unread_files(d, [], [], summ), [])      # every scenario cut, items in them
        os.remove(os.path.join(d, 'audio.jsonl'))
        with open(os.path.join(d, 'audio.jsonl.gz'), 'wb') as f:
            f.write(b'\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03garbage')
        self.assertEqual(baseline.unread_files(d, [], [], summ), [])
        out = baseline.unread_files(d, [], [], {'scn': None})
        self.assertTrue(out and out[0].startswith('NOTHING COMPARED: audio.jsonl.gz unreadable'), out)
        with open(os.path.join(d, 'audio.jsonl.gz'), 'wb') as f:
            f.write(baseline.LFS_HEAD + b'\n')
        self.assertEqual(baseline.unread_files(d, [], [], {'scn': None}),
                         ['NOTHING COMPARED: audio.jsonl.gz is a Git LFS pointer (run git lfs pull)'])

    def test_check_recapture_counts_and_a_rebuilt_summary_that_is_not_the_stored_one(self):
        new, old = (os.path.join(self.tmp.name, x, 'retail-00000000', 'box-64x64') for x in ('new', 'old'))
        self._run_dir(os.path.join(new, 'scn'), '3', stored=True, audio_items=self.items())
        o = self._run_dir(os.path.join(old, 'scn'), '1', stored=True, audio_items=self.items())
        self._run_dir(os.path.join(old, 'other'), '1', stored=True, audio_items=self.items())
        rc, out = self._run_cli('check-recapture', new, old)
        self.assertEqual(rc, 1, out)
        self.assertIn('other: DIFF only in the stored runs', out)
        self.assertIn('baseline check-recapture: 1 of 1 scenarios exact against the stored runs with every schema-1 '
                      'audio field equal; 1 DIFF', out)
        shutil.rmtree(os.path.join(old, 'other'))
        a = baseline.read_json(os.path.join(o, 'audio-scn.json'))       # stored, but not what the raw log gives
        baseline.write_json(os.path.join(o, 'audio-scn.json'), dict(a, frames=False))
        rc, out = self._run_cli('check-recapture', new, old)
        self.assertEqual(rc, 1, out)
        self.assertIn('scn/scn: DIFF stored run 1: its raw audio log cannot be rebuilt: scn: the rebuilt summary '
                      'differs from the stored one in frames', out)
        for side in (new, old):                 # paired runs with no scenario in them
            for root, _, files in os.walk(side):
                for f in files:
                    if f.startswith('result-'):
                        os.remove(os.path.join(root, f))
        rc, out = self._run_cli('check-recapture', new, old)
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF no scenarios in the runs; stored run 1: its raw audio log cannot be rebuilt', out)
        self.assertIn('baseline check-recapture: 0 of 0 scenarios exact', out)

    def test_check_recapture(self):
        def unit(root, run, schema1=False, keep_raw=True, **change):
            d = self._run_dir(os.path.join(root, 'scn'), run, stored=True, audio_items=self.items(**change))
            if schema1:
                a = baseline.read_json(os.path.join(d, 'audio-scn.json'))
                baseline.write_json(os.path.join(d, 'audio-scn.json'), dict(baseline.audio_schema1(a), schema=1))
            if not keep_raw:
                os.remove(os.path.join(d, 'audio.jsonl'))
            return d
        old = os.path.join(self.tmp.name, 'old')
        new = os.path.join(self.tmp.name, 'new')
        unit(old, '1', schema1=True, keep_raw=False)
        unit(old, '2', schema1=True, keep_raw=False)
        unit(new, '3')
        unit(new, '4')
        rc, out = self._run_cli('check-recapture', new, old)
        self.assertEqual(rc, 0, out)
        self.assertIn("scn/scn: SAME (audio values NOTHING COMPARED), schema-1 audio fields equal (4 pairs)", out)
        # a stored run that kept its raw log: its values are rebuilt and compared
        unit(old, '5', schema1=True, v=64)
        rc, out = self._run_cli('check-recapture', new, old)
        self.assertEqual(rc, 1, out)
        self.assertIn('scn/scn: DIFF 3 vs 5: audio values: frame 1 volume m a.mp3 63 vs 64', out)
        shutil.rmtree(os.path.join(old, 'scn', '5'))
        # a schema-1 field that differs
        d = os.path.join(old, 'scn', '2')
        a = baseline.read_json(os.path.join(d, 'audio-scn.json'))
        baseline.write_json(os.path.join(d, 'audio-scn.json'), dict(a, counts={}))
        rc, out = self._run_cli('check-recapture', os.path.join(new, 'scn'), os.path.join(old, 'scn'))
        self.assertEqual(rc, 1, out)
        self.assertIn('DIFF 3 vs 2: schema-1 audio field counts differs', out)


class VirtualClock(unittest.TestCase):
    """verify --exact / compare-runs over runs captured under the virtual clock: the audio is cut by frames, the
    fixed-frame and frame-scheduled shots are compared, and nothing left unread may read as SAME."""
    EPOCH = 0x60000000                  # the virtual clock's ticks; a result's tick_start / tick_end stay real
    PACKETS = 'e2e     scenario'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _audio(self, d, events):
        with open(os.path.join(d, 'audio.jsonl'), 'w', encoding='utf-8') as f:
            for ev, frame, snd in events:
                f.write(json.dumps({'ev': ev, 'h': 'm1', 'snd': snd, 'tick': self.EPOCH + frame * 17,
                                    'f': frame, 't': frame * 17}) + '\n')

    def _run(self, name, scenarios=(('scn', {'frame_end': 600}),), frames=(), scheduled=(), audio=None,
             pixel=None):
        """scenarios: [(name, the result's extra keys)]; frames: D3D8SHOT_FRAMES's; scheduled: [(shot, frame)] of
        the first scenario's frame-scheduled steps."""
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        log = []
        for k, (sn, extra) in enumerate(scenarios):
            log.append(f'00:00:0{k} scenario {sn}')
            if k == 0:
                log += [f'00:00:01   shot {shot} at frame {frame}' for shot, frame in scheduled]
            res = {'name': sn, 'passed': True, 'expected_fail': None, 'clock': 'virtual',
                   'tick_start': 1000, 'tick_input': None, 'tick_end': 5000}
            res.update(extra)
            baseline.write_json(os.path.join(d, f'result-{sn}.json'), res)
        with open(os.path.join(d, 'e2e.log'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(log) + '\n')
        stems = [f'shot_frame_{f:05d}' for f in frames] + [f'shot_{n}_{f:05d}' for n, f in scheduled]
        for stem in stems:
            png(os.path.join(d, stem + '.png'), 16, 16, 10,
                (1, 1, 2, 2) if pixel and stem.endswith(f'{pixel:05d}') else None)
            baseline.write_json(os.path.join(d, stem + '.json'), drawlog())
        self._audio(d, audio if audio is not None else
                    [('open', 100, 'a.mp3'), ('start', 100, 'a.mp3'), ('stop', 500, 'a.mp3')])
        stamps(d)
        return d

    def _compare(self, a, b):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(['compare-runs', a, b])
        return rc, out.getvalue()

    def test_virtual_audio_is_cut_by_frames(self):
        ev = [{'ev': 'start', 'h': 'm1', 'snd': s, 'tick': self.EPOCH + f, 'f': f} for f, s in
              ((10, 'a'), (600, 'b'), (601, 'c'), (899, 'd'), (900, 'e'), (1200, 'f'), (1201, 'after'))]
        res = [('a', {'clock': 'virtual', 'tick_end': 5000, 'frame_end': 600}),
               ('b', {'clock': 'virtual', 'tick_end': 9000, 'frame_end': 1200, 'frame_input': 900})]
        sounds = lambda cut: {n: [e['snd'] for e in evs] for n, evs in baseline.audio_slices(ev, res, cut).items()}
        self.assertEqual(sounds('end'), {'a': ['a', 'b'], 'b': ['c', 'd', 'e', 'f']})
        self.assertEqual(baseline.audio_cut_of(res), 'input')
        # what the input of frame 900 causes is read in frame 900: the second scenario's
        self.assertEqual(sounds('input'), {'a': ['a', 'b', 'c', 'd'], 'b': ['e', 'f']})
        self.assertEqual(baseline.audio_slices(ev, [('a', {'clock': 'virtual', 'tick_end': 5000})]), {})

    def test_compare_counts_every_kind(self):
        a = self._run('a', frames=(30, 60), scheduled=(('login', 390),))
        b = self._run('b', frames=(30, 60), scheduled=(('login', 390),))
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 0, out)
        self.assertIn('0 packets, 3 shots equal, 3 draw logs equal, audio equal (3 items), 0 database dumps, '
                      'of the shots 2 fixed frames', out)

    def test_a_fixed_or_scheduled_shot_that_differs_or_is_missing(self):
        a = self._run('a', frames=(30, 60), scheduled=(('login', 390),))
        rc, out = self._compare(a, self._run('b', frames=(30, 60), scheduled=(('login', 390),), pixel=60))
        self.assertEqual(rc, 1, out)
        self.assertIn('shot frame_00060: 1 pixel(s) differ', out)
        rc, out = self._compare(a, self._run('c', frames=(30,), scheduled=(('login', 390),)))
        self.assertEqual(rc, 1, out)
        self.assertIn('shot frame_00060: missing in second run', out)
        self.assertIn('draw log frame_00060: missing in second run', out)
        rc, out = self._compare(a, self._run('d', frames=(30, 60), scheduled=(('login', 390),), pixel=390))
        self.assertEqual(rc, 1, out)
        self.assertIn('shot login: 1 pixel(s) differ', out)

    def test_scheduled_shot_with_the_late_line(self):
        d = self._run('a', scheduled=(('login', 390),))
        with open(os.path.join(d, 'e2e.log'), 'w', encoding='utf-8') as f:
            f.write("00:00:00 scenario scn\n00:00:01   shot login: queued for frame 388, files [390]\n")
        self.assertEqual(baseline.indexed_shots([d]),
                         {'scn': [('login', os.path.join(d, 'shot_login_00390.png'))]})

    def test_audio_outside_the_bounds_is_nothing_compared(self):
        for k, extra in enumerate(({}, {'frame_end': 50})):     # no bounds at all; bounds that hold no event
            a = self._run(f'a{k}', scenarios=(('scn', extra),))
            b = self._run(f'b{k}', scenarios=(('scn', extra),))
            rc, out = self._compare(a, b)
            self.assertEqual(rc, 1, out)
            self.assertIn('scn: DIFF NOTHING COMPARED: 3 audio event(s) on disk', out)
            self.assertNotIn('SAME', out)

    def test_a_real_clock_bound_on_a_virtual_log_is_nothing_compared(self):
        # the run that showed it: virtual ticks in audio.jsonl, a result with real ticks and no 'clock'
        bounds = {'clock': None, 'tick_start': 342455250, 'tick_end': 342556375}
        a = self._run('a', scenarios=(('scn', bounds),))
        b = self._run('b', scenarios=(('scn', bounds),))
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('NOTHING COMPARED: 3 audio event(s) on disk, 0 inside the scenario bounds in first run', out)

    def test_shots_nothing_reads_are_nothing_compared(self):
        a = self._run('a', scheduled=(('login', 390),))
        b = self._run('b', scheduled=(('login', 390),))
        for d in (a, b):                        # an e2e.log the indexer cannot read
            with open(os.path.join(d, 'e2e.log'), 'w', encoding='utf-8') as f:
                f.write('00:00:00 scenario scn\n00:00:01   shot login somewhere\n')
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('NOTHING COMPARED: 1 shot(s) on disk, none read (shot_login_00390 ...) in first run', out)
        self.assertIn('NOTHING COMPARED: 1 draw log(s) on disk, none read', out)
        png(os.path.join(a, 'shot_stray_00001.png'), 16, 16)
        rc, out = self._compare(a, a)
        self.assertEqual(rc, 1, out)
        self.assertIn('NOTHING COMPARED: 2 shot(s) on disk', out)

    def test_a_stored_virtual_run_keeps_its_fixed_and_scheduled_shots(self):
        a = self._run('a', scenarios=(('_det_idle', {'frame_end': 600}),), frames=(30,),
                      scheduled=(('login', 390),))
        open(os.path.join(a, 'events.log'), 'w').close()
        store = os.path.join(self.tmp.name, 'store')
        common = {'exe_sha256': '0' * 64, 'data': {}, 'registry': {}, 'machine': {}, 'proxy': {}, 'antprox': {},
                  'enb': {}, 'server': {}, 'method': 'det', 'contract': {}, 'builds': {}}     # det: stamps kept
        res = baseline.read_json(os.path.join(a, 'result-_det_idle.json'))
        dest = baseline.store_run(store, 'retail-00000000', 'box', '_det_idle', a, res, 0, common, {}, None,
                                  lambda s: None)
        man = baseline.read_json(os.path.join(dest, 'manifest.json'))
        self.assertEqual([k for k, _ in man['shots']], ['login'])
        self.assertEqual(man['frame_shots'], [['frame_00030', 'shot_frame_00030.png']])
        self.assertEqual(man['frame_drawlogs'], [['frame_00030', 'shot_frame_00030.json']])
        mine = os.path.join(self.tmp.name, 'mine')
        shutil.copytree(a, mine)
        for run in (mine, dest):
            rc, out = self._compare(dest if run == mine else a, run)
            self.assertEqual(rc, 0, out)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(['verify', '--exact', '--store', store, '--run', mine, '--allow-stale'])
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn('2 shots equal, 2 draw logs equal, audio equal (3 items)', out.getvalue())

    def test_a_stored_manifest_records_the_net_profile_and_an_older_one_without_it_still_compares(self):
        """The effective ENB_NET_PROFILE (e2e's result-*.json 'net_profile') is the stored manifest's `net_profile`: the
        value, or null for a client that had none or a result that predates the field. A stored run whose manifest
        lacks the key (an older reference) loads, verifies and compares as before."""
        self.assertEqual(baseline.stored_net_profile([{'net_profile': 'test'}]), 'test')
        self.assertEqual(baseline.stored_net_profile([{'net_profile': None}, {'net_profile': 'other'}]), 'other')
        self.assertIsNone(baseline.stored_net_profile([{'net_profile': None}]))
        self.assertIsNone(baseline.stored_net_profile([{}, None]))
        a = self._run('a', scenarios=(('_det_idle', {'frame_end': 600}),), frames=(30,), scheduled=(('login', 390),))
        open(os.path.join(a, 'events.log'), 'w').close()
        store = os.path.join(self.tmp.name, 'store')
        common = {'exe_sha256': '0' * 64, 'data': {}, 'registry': {}, 'machine': {}, 'proxy': {}, 'antprox': {},
                  'enb': {}, 'server': {}, 'method': 'det', 'contract': {}, 'builds': {}}
        res = baseline.read_json(os.path.join(a, 'result-_det_idle.json'))
        dest = baseline.store_run(store, 'retail-00000000', 'box', '_det_idle', a, dict(res, net_profile='test'), 0,
                                  common, {}, None, lambda s: None)
        self.assertEqual(baseline.read_json(os.path.join(dest, 'manifest.json'))['net_profile'], 'test')
        older = baseline.store_run(store, 'retail-00000000', 'box', '_det_idle', a,
                                   {k: v for k, v in res.items() if k != 'net_profile'}, 1, common, {}, None,
                                   lambda s: None)
        man = baseline.read_json(os.path.join(older, 'manifest.json'))
        self.assertIsNone(man['net_profile'])
        del man['net_profile']                  # a manifest stored before the field existed
        baseline.write_json(os.path.join(older, 'manifest.json'), man)
        self.assertIsNone(baseline.read_json(os.path.join(older, 'manifest.json')).get('net_profile'))
        for run in (dest, older):
            rc, out = self._compare(a, run)
            self.assertEqual(rc, 0, out)

    def test_stored_manifest_records_client_ini_when_present_and_omits_when_absent(self):
        """TB-1 (contract 1.8 C-PRC-8): settings/client.ini from ENB_USER_ROOT is recorded under settings['client_ini']
        with hash, bytes, text and parsed sections when present, and omitted cleanly when absent."""
        a = self._run('ci', scenarios=(('_det_idle', {'frame_end': 600}),), frames=(30,), scheduled=(('login', 390),))
        open(os.path.join(a, 'events.log'), 'w').close()
        store = os.path.join(self.tmp.name, 'store-ci')
        common = {'exe_sha256': '0' * 64, 'data': {}, 'registry': {}, 'machine': {}, 'proxy': {}, 'antprox': {},
                  'enb': {}, 'server': {}, 'method': 'det', 'contract': {}, 'builds': {}}
        res = baseline.read_json(os.path.join(a, 'result-_det_idle.json'))

        # Absent: omitted from settings (preserving existing manifest compatibility)
        self.assertIsNone(baseline.client_ini_settings(a))
        dest_absent = baseline.store_run(store, 'retail-00000000', 'box', '_det_idle', a, res, 0,
                                         common, {}, None, lambda s: None)
        man_absent = baseline.read_json(os.path.join(dest_absent, 'manifest.json'))
        self.assertNotIn('client_ini', man_absent['settings'])

        # Present under RUN\user\settings\client.ini: recorded with sha256, bytes, text and parsed sections
        ini_text = '[Display]\nWidth=1280\nHeight=1024\nWindowMode=windowed\n\n[Sound]\nVolume=100\n'
        ini_path = os.path.join(a, 'user', 'settings', 'client.ini')
        os.makedirs(os.path.dirname(ini_path), exist_ok=True)
        with open(ini_path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(ini_text)
        dest_present = baseline.store_run(store, 'next-transitional-00000000', 'box', '_det_idle', a, res, 1,
                                          common, {}, None, lambda s: None)
        man_present = baseline.read_json(os.path.join(dest_present, 'manifest.json'))
        cini = man_present['settings']['client_ini']
        self.assertEqual(cini['sha256'], baseline.sha256_file(ini_path))
        self.assertEqual(cini['bytes'], os.path.getsize(ini_path))
        self.assertEqual(cini['text'], ini_text)
        self.assertEqual(cini['parsed'], {'Display': {'Width': '1280', 'Height': '1024', 'WindowMode': 'windowed'},
                                          'Sound': {'Volume': '100'}})

        # Explicit user_root argument overrides RUN\user and handles malformed INI gracefully
        alt_root = os.path.join(self.tmp.name, 'alt-user')
        alt_ini = os.path.join(alt_root, 'settings', 'client.ini')
        os.makedirs(os.path.dirname(alt_ini), exist_ok=True)
        with open(alt_ini, 'w', encoding='utf-8', newline='\n') as f:
            f.write('not a section header\n')
        got_alt = baseline.client_ini_settings(a, user_root=alt_root)
        self.assertEqual(got_alt['sha256'], baseline.sha256_file(alt_ini))
        self.assertEqual(got_alt['text'], 'not a section header\n')
        self.assertIsNone(got_alt['parsed'])

        # Both manifests still compare cleanly
        for run in (dest_absent, dest_present):
            rc, out = self._compare(a, run)
            self.assertEqual(rc, 0, out)


class DetStore(unittest.TestCase):
    """A --det store: exact.json in place of noise.json; verify --run compares exactly or says NOT COMPARABLE."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = os.path.join(self.tmp.name, 'store')
        self.scen = os.path.join(self.store, 'runs', 'retail-00000000', 'box-64x64', 'scn')

    def tearDown(self):
        self.tmp.cleanup()

    def stored(self, name, box=None):
        d = make_run(self.scen, name, box=box)
        man = baseline.read_json(os.path.join(d, 'manifest.json'))
        baseline.write_json(os.path.join(d, 'manifest.json'), dict(man, method='det'))
        return d

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(list(argv) + ['--store', self.store])
        return rc, out.getvalue()

    def test_exact_json_replaces_noise(self):
        self.stored('20261216-000001')
        self.stored('20261216-000002')
        rc, out = self.run_cli('verify')
        self.assertIn('exact.json missing', out)
        pairs = baseline.write_exact(self.scen)
        self.assertEqual([(a, b, res['scn'][0]) for a, b, res in pairs],
                         [('20261216-000001', '20261216-000002', True)])
        rc, out = self.run_cli('verify')
        self.assertEqual(rc, 0, out)
        self.assertIn('det, every pair exact', self.run_cli('list')[1])
        self.stored('20261216-000003')
        self.assertIn('covers', self.run_cli('verify')[1])

    def test_differing_stored_runs_fail_verify(self):
        self.stored('20261216-000001')
        self.stored('20261216-000002', box=(0, 0, 8, 8))
        baseline.write_exact(self.scen)
        rc, out = self.run_cli('verify')
        self.assertEqual(rc, 1, out)
        self.assertIn('scn differs', out)

    def test_run_not_under_det_is_not_comparable(self):
        self.stored('20261216-000001')
        loose = os.path.join(self.tmp.name, 'loose')
        make_run(loose, 'r')
        os.remove(os.path.join(loose, 'r', 'manifest.json'))
        rc, out = self.run_cli('verify', '--run', os.path.join(loose, 'r'))
        self.assertEqual(rc, 3, out)
        self.assertIn('NOT COMPARABLE', out)

    def test_live_capture_refuses_the_det_store(self):
        self.stored('20261216-000001')
        rc, out = self.run_cli('capture', '--live', 'localhost', 'scn')
        self.assertEqual(rc, 2, out)
        self.assertIn('old method', out)


class CaptureExe(unittest.TestCase):
    """capture --exe: a build other than retail is stored as <kind>-<sha8> with the exe's record, and is compared
    with only when named."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.exe = self.write(os.path.join('bin', 'enb_transitional_client.exe'), b'MZ freeze')

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, data):
        p = os.path.join(self.tmp.name, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)
        return p

    def test_client_name_and_record(self):
        sha = baseline.sha256_file(self.exe)
        client, exe, exe_sha, info = baseline.capture_client(self.exe)
        self.assertEqual((client, exe, exe_sha), (f'next-transitional-{sha[:8]}', self.exe, sha))
        self.assertEqual(info, {'file': 'enb_transitional_client.exe', 'revision': None, 'map_sha256': None,
                                'dlls': []})
        self.write(os.path.join('bin', 'REVISION.txt'), b'\xef\xbb\xbf8d16e046\r\n')
        m = self.write(os.path.join('bin', 'enb_transitional_client.map'), b'map')
        info = baseline.capture_client(self.exe)[3]
        self.assertEqual((info['revision'], info['map_sha256']), ('8d16e046', baseline.sha256_file(m)))
        # every DLL the build brings beside its exe (clientrun.exe_dlls), by name and SHA-256; the proxies' names not
        v = self.write(os.path.join('bin', 'enb_vfs.dll'), b'VFS')
        self.write(os.path.join('bin', 'd3d8.dll'), b'proxy')
        self.assertEqual(baseline.capture_client(self.exe)[3]['dlls'],
                         [{'file': 'enb_vfs.dll', 'sha256': baseline.sha256_file(v)}])

    def test_client_id_names_the_dlls(self):
        """no DLL: '<kind>-<sha8 of the exe>' as ever; with DLLs the id moves with each DLL's bytes (the exe kept)"""
        sha = baseline.sha256_file(self.exe)
        self.assertEqual(baseline.capture_client(self.exe)[0], f'next-transitional-{sha[:8]}')
        self.write(os.path.join('bin', 'enb_vfs.dll'), b'VFS1')
        one = baseline.capture_client(self.exe)[0]
        self.assertNotEqual(one, f'next-transitional-{sha[:8]}')
        self.write(os.path.join('bin', 'enb_vfs.dll'), b'VFS2')
        two = baseline.capture_client(self.exe)[0]
        self.assertNotEqual(one, two)
        self.assertTrue(two.startswith('next-transitional-') and len(two) == len('next-transitional-') + 8)
        dlls = baseline.capture_client(self.exe)[3]['dlls']
        self.assertEqual(two, 'next-transitional-' + baseline.client_id_hash(sha, dlls)[:8])
        self.assertEqual(baseline.client_id_hash(sha, []), sha)
        # name order and the name's case do not matter
        a = [{'file': 'B.dll', 'sha256': '2'}, {'file': 'a.dll', 'sha256': '1'}]
        self.assertEqual(baseline.client_id_hash(sha, a), baseline.client_id_hash(sha, [{'file': 'A.DLL', 'sha256': '1'},
                                                                                     {'file': 'b.dll', 'sha256': '2'}]))

    def test_stored_client_dlls(self):
        d = os.path.join(self.tmp.name, 'store', 'set')
        for run, dlls in (('20260101-000000', None), ('20260102-000000', [{'file': 'z.dll', 'sha256': 'b'},
                                                                         {'file': 'a.dll', 'sha256': 'a'}])):
            os.makedirs(os.path.join(d, run))
            with open(os.path.join(d, run, 'manifest.json'), 'w') as f:
                json.dump({'client': dict({'name': 'x'}, **({'dlls': dlls} if dlls else {}))}, f)
        self.assertEqual([x['file'] for x in baseline.stored_client_dlls(d)], ['a.dll', 'z.dll'])

    def test_refused(self):
        other = self.write(os.path.join('bin', 'something.exe'), b'MZ')
        for bad, why in ((other, 'cannot name'), ('', 'no such file'), (other + 'x', 'no such file')):
            with self.assertRaises(SystemExit) as e:
                baseline.capture_client(bad)
            self.assertIn(why.replace('cannot', 'can'), str(e.exception))

    def test_stored_run_names_the_exe_and_declares_against_retail(self):
        client, _, sha, info = baseline.capture_client(self.exe)
        session = make_run(os.path.join(self.tmp.name, 'sessions'), 'r', scenario='_det_idle')
        os.remove(os.path.join(session, 'manifest.json'))
        open(os.path.join(session, 'events.log'), 'w').close()
        with open(os.path.join(session, 'e2e.log'), 'w') as f:
            f.write(f'00:00:00 session of 1: _det_idle; exe {self.exe}, instance x\n'
                    '00:00:01 antprox pid 1, client pid 2, window tag next-transitional\n')
        common = {'method': 'det', 'exe_sha256': sha, 'client_exe': info, 'data': {}, 'registry': {}, 'machine': {},
                  'proxy': {}, 'enb': {}, 'server': {}, 'contract': {}, 'builds': {}}
        dest = baseline.store_run(os.path.join(self.tmp.name, 'store'), client, 'box', '_det_idle', session,
                                  baseline.read_json(os.path.join(session, 'result-_det_idle.json')), 0, common, {}, None,
                                  lambda s: None, extra={'reruns': ['_det_idle-1: e2e exit 1']})
        man = baseline.read_json(os.path.join(dest, 'manifest.json'))
        self.assertEqual(os.path.relpath(dest, self.tmp.name).split(os.sep)[:3], ['store', 'runs', client])
        self.assertEqual(man['client'], dict(info, name=client, exe_sha256=sha))
        self.assertEqual(man['reruns'], ['_det_idle-1: e2e exit 1'])
        build = baseline._load_run_exact(os.path.join(dest, 'manifest.json'))['build']
        self.assertEqual(build.kind, 'next-transitional')
        retail = baseline.deviations.stored_build('retail-00000000')
        self.assertTrue(baseline.deviations.active(build, retail))
        self.assertEqual(baseline.deviations.active(build, build), [])          # a self-comparison declares nothing

    def test_compare_without_client_is_with_retail(self):
        holders = [('next-transitional-1', 'e', 's', 'd', ['a']), ('retail-2', 'e', 's', 'd', ['a'])]
        self.assertEqual(baseline.oracle_only(holders, None), holders[1:])
        self.assertEqual(baseline.oracle_only(holders, 'next-transitional-1'), holders)
        self.assertEqual(baseline.oracle_only(holders[:1], None), [])           # no fallback to a build of ours

    def test_retail_exe_refused_and_client_exact_accepted(self):
        import clientrun
        copy = self.write(os.path.join('bin', 'client.exe'), b'MZ retail')
        with mock.patch.object(clientrun, '_sha256_file', return_value=clientrun.RETAIL_SHA + '0' * 56):
            with self.assertRaises(SystemExit) as e:
                baseline.capture_client(copy)
        self.assertIn('retail client', str(e.exception))
        ours = self.write(os.path.join('build', 'client-exact.exe'), b'MZ exact')
        self.assertEqual(baseline.capture_client(ours)[0], f'client-exact-{baseline.sha256_file(ours)[:8]}')

    def test_blank_revision_is_none(self):
        self.write(os.path.join('bin', 'REVISION.txt'), b'\r\n  \r\n')
        self.assertIsNone(baseline.capture_client(self.exe)[3]['revision'])

    def test_stored_contract_json_is_kept(self):
        self.assertIn('contract.json', baseline.DET_LOGS)

    def test_exe_is_not_for_live_capture(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            baseline.main(['capture', '--live', 'localhost', '--exe', self.exe, 'scn'])


class DetCapture(unittest.TestCase):
    def test_units_and_servers(self):
        args = argparse.Namespace(set='default', names=['play1', 'sb_emote_dock'], alone=['_det_idle', 'ts_account'])
        units = baseline.det_units(args)
        self.assertEqual(units, [('default', ['play1']), ('sb_emote_dock', ['sb_emote_dock']),
                                 ('_det_idle', ['_det_idle']), ('ts_account', ['ts_account'])])
        # a live scenario has its own recorded conversation on the live account (docs/test-server.md section 12)
        self.assertEqual([baseline.det_server(n) for _, n in units],
                         ['replay', 'live/sb_emote_dock', 'replay', 'jupiter_karen'])
        self.assertEqual([baseline.det_server([n]) for n in ('form_join', 'gate_stay', 'form_plain')],
                         ['formations/form_join', 'formations/gate_stay', 'formations_plain/form_plain'])
        with self.assertRaises(SystemExit):
            baseline.det_server(['sb_talk', 'sb_buysell'])          # one conversation a session
        with self.assertRaises(SystemExit):
            baseline.det_server(['play1', 'ts_account'])
        units = baseline.det_units(argparse.Namespace(set='default', names=[], alone=None))
        self.assertEqual(baseline.det_server(units[0][1]), 'replay')
        self.assertFalse([n for n in units[0][1] if n.startswith('ts_')])

    def test_event_log_probes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'd3d8shot.log'), 'w') as f:
                f.write(" 1 hooked the program's CreateFileA import\n"
                        ' 2 CreateFileA(".\\a.ini", R, disposition 3) = failed\n'
                        ' 3 CreateFileA("..\\a.ini", R, disposition 3) = ok\n')
            self.assertEqual(baseline.event_log_probes(tmp)['createfile_lines'], 2)
            self.assertTrue(baseline.event_log_probes(tmp)['file_probes'])

    def test_frames_header(self):
        sc = e2e.parse('frames: 30, 4650\nalive 1\n', 'x', {}, e2e.file_loader)
        self.assertEqual(sc['frames'], [30, 4650])
        with self.assertRaises(e2e.ScenarioError):
            e2e.parse('frames: soon\nalive 1\n', 'x', {}, e2e.file_loader)

    def test_copied_build_goes_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, 'src', 'a.c')
            dll = os.path.join(tmp, 'build', 'a.dll')
            for p, text in ((src, 'v1'), (dll, 'dll'), (os.path.join(tmp, 'build', 'a.c'), 'v1')):
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w') as f:
                    f.write(text)
            self.assertEqual(buildinfo.copied_build(dll, [src])['stale'], [])
            with open(src, 'w') as f:
                f.write('v2')
            self.assertIn('built from another a.c', buildinfo.copied_build(dll, [src])['stale'][0])
            os.remove(dll)
            self.assertIn('not built', buildinfo.copied_build(dll, [src])['stale'][0])


def walk(name, frame, found=5):
    """A lookup's probe lines in retail's search order, NAME found at entry FOUND (5: client\\ini)."""
    return [f'@{frame} CreateFileA("{e}{name}", R, disposition 3) = {"ok" if i == found else "failed"}'
            for i, e in enumerate(loadevents.SEARCH[:found + 1])]


class FileLayersTest(unittest.TestCase):
    """baseline.file_layers: the load events per scenario (derived for binding (a), logged for (b)), SRC within one
    build kind; the probe lines for two binding (a) runs, NOT COMPARED for a binding (b) run; a stamps file in one
    run only, or a Git LFS pointer, a difference; none in either run, or a session without a file event, NOTHING
    COMPARED, never SAME; the derivation's anomalies a difference, each `abs:` occurrence a note."""

    def setUp(self):
        self.le = loadevents
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_dir(self, name, lines, log=''):
        d = os.path.join(self.tmp, name)
        os.makedirs(d)
        stamps(d, lines)
        with open(os.path.join(d, 'e2e.log'), 'w') as f:
            f.write(log)
        return os.path.join(d, 'd3d8shot_stamps.log')

    def walk(self, name, frame, found=5):
        return walk(name, frame, found)

    def side(self, stamps_file, kind, name='two'):
        return {'stamps': stamps_file, 'name': name, 'build': baseline.deviations.Build(kind=kind)}

    LOG = ('00:00:01 scenario one\n00:00:02   frames 5-6 (client at 4)\n'
           '00:00:03 scenario two (own steps only)\n00:00:04   frames 100-106 (client at 99)\n')

    def test_per_scenario_and_bindings(self):
        a = self.run_dir('a', self.walk('x.ini', 10) + self.walk('y.ini', 120), self.LOG)
        b = self.run_dir('b', self.walk('x.ini', 11) + self.walk('y.ini', 120), self.LOG)
        # scenario two (frames 100 on) is equal; one differs (x.ini at 10 / 11)
        diffs, notes = baseline.file_layers(self.side(a, 'retail'), self.side(b, 'retail'))
        self.assertEqual(diffs, [])
        self.assertEqual(notes, ['load events equal (1, with SRC; derived / derived)', 'probe lines equal (6)'])
        diffs, notes = baseline.file_layers(self.side(a, 'retail', 'one'), self.side(b, 'retail', 'one'))
        self.assertTrue(diffs[0].startswith('load events: 2 frame(s) differ (with SRC), first 10'), diffs)
        self.assertTrue(diffs[1].startswith('probe lines: 2 frame(s) differ'), diffs)
        # the 32-bit and the 64-bit build of the transitional client are one client for SRC, no other pair is
        old, x64 = 'next-transitional', 'next-transitional-x64'
        for ka, kb, src in ((old, x64, True), (x64, old, True), (x64, x64, True), (x64, 'retail', False),
                            (x64, 'next-portable', False), (None, None, False)):
            _, notes = baseline.file_layers(self.side(a, ka), self.side(b, kb))
            self.assertIn('with SRC' if src else 'cross-client key', notes[0], (ka, kb))
        # binding (b): its own lines; the probe layer NOT COMPARED
        c = self.run_dir('c', self.walk('y.ini', 120)[:2] + ['@120 load: y.ini = ok data:client\\ini\\y.ini ? ?'],
                         self.LOG)
        diffs, notes = baseline.file_layers(self.side(c, 'next-transitional'), self.side(a, 'retail'))
        self.assertEqual(diffs, [])
        self.assertEqual(notes[0], 'load events equal (1, cross-client key; logged / derived)')
        self.assertTrue(notes[1].startswith('probe lines NOT COMPARED (binding (b) in the first run'), notes)

    def test_missing_stamps(self):
        """one run without a stamps file: a difference (as a shot or the audio missing in one run); neither run: NOTHING
        COMPARED, a difference too (never SAME)"""
        a = self.run_dir('m', self.walk('x.ini', 10))
        nowhere = os.path.join(self.tmp, 'none', 'd3d8shot_stamps.log')
        self.assertEqual(baseline.file_layers(self.side(a, 'retail'), self.side(nowhere, 'retail')),
                         (['file layers: d3d8shot_stamps.log missing in the second run'], []))
        self.assertEqual(baseline.file_layers(self.side(None, 'retail'), self.side(a, 'retail')),
                         (['file layers: d3d8shot_stamps.log missing in the first run'], []))
        self.assertEqual(baseline.file_layers(self.side(None, 'retail'), self.side(nowhere, 'retail')),
                         (['file layers: NOTHING COMPARED (no d3d8shot_stamps.log in either run)'], []))

    def test_empty_lfs_and_eventless_sessions(self):
        a = self.run_dir('full', self.walk('x.ini', 10))
        for name, text, want in (
                ('empty', '', 'file layers: NOTHING COMPARED (no file event in the second run\'s session)'),
                ('quiet', '  1 @3 input: replayed click\n  2 @4 frame 4: mark\n',
                 'file layers: NOTHING COMPARED (no file event in the second run\'s session)'),
                ('lfs', 'version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1\n',
                 'file layers: d3d8shot_stamps.log of the second run is a Git LFS pointer, not the file: run git lfs '
                 'pull')):
            d = os.path.join(self.tmp, name)
            os.makedirs(d)
            p = os.path.join(d, 'd3d8shot_stamps.log')
            with open(p, 'w') as f:
                f.write(text)
            self.assertEqual(baseline.file_layers(self.side(a, 'retail'), self.side(p, 'retail')), ([want], []))
        empty = os.path.join(self.tmp, 'empty', 'd3d8shot_stamps.log')
        self.assertEqual(baseline.file_layers(self.side(empty, 'retail'), self.side(empty, 'retail'))[0],
                         ['file layers: NOTHING COMPARED (no file event in the first and second run\'s session)'])

    def test_a_scenario_without_events_in_a_session_with_some(self):
        """a scenario's slice with no file event, inside a session that has some: compared, equal"""
        log = self.LOG + '00:00:05 scenario three\n00:00:06   frames 300-306 (client at 299)\n'
        a = self.run_dir('a', self.walk('x.ini', 10), log)
        b = self.run_dir('b', self.walk('x.ini', 10), log)
        diffs, notes = baseline.file_layers(self.side(a, 'retail', 'three'), self.side(b, 'retail', 'three'))
        self.assertEqual((diffs, notes[0]), ([], 'load events equal (0, with SRC; derived / derived)'))

    def test_anomalies_and_abs(self):
        """a derivation anomaly makes the layer differ, in the scenario it falls in; each `abs:` occurrence, derived or
        logged, is a note and no difference (compared by its last component, O-EVT-1)"""
        a = self.run_dir('a', self.walk('x.ini', 10) + self.walk('y.ini', 120), self.LOG)
        b = self.run_dir('b', self.walk('x.ini', 10) + self.walk('y.ini', 120)
                         + ['@121 CreateFileA("..\\data\\client\\mixfiles\\m.mix", R, disposition 3) = ok'], self.LOG)
        diffs, notes = baseline.file_layers(self.side(a, 'retail', 'two'), self.side(b, 'retail', 'two'))
        self.assertTrue(any(d.startswith('load event anomalies in the second run: !archive-outside-lookup 1; first at '
                                         'frame 121') for d in diffs), diffs)
        diffs, _ = baseline.file_layers(self.side(a, 'retail', 'one'), self.side(b, 'retail', 'one'))
        self.assertEqual(diffs, [])                         # not in scenario one's frames
        c = self.run_dir('c', self.walk('x.ini', 10) + ['@20 CreateFileA("C:\\Other\\z.txt", R, disposition 3) = ok'])
        e = self.run_dir('e', ['@10 load: x.ini = ok data:client\\ini\\x.ini ? ?',
                               '@20 load: C:\\Else\\z.txt = ok abs:C:\\Else\\z.txt ? ?'])
        diffs, notes = baseline.file_layers(self.side(e, 'next-transitional'), self.side(c, 'retail'))
        self.assertEqual(diffs, [])
        self.assertEqual([n for n in notes if n.startswith('abs:')], [
            'abs: in the first run at frame 20 (compared by its last component, O-EVT-1): load: C:\\Else\\z.txt = ok '
            'abs:C:\\Else\\z.txt ? ?',
            'abs: in the second run at frame 20 (compared by its last component, O-EVT-1): load: C:\\Other\\z.txt = ok '
            'abs:C:\\Other\\z.txt ? ?'])

    def test_writable_size_hash(self):
        """a writable root's SIZE / HASH: compared within one build kind between two logged runs (SRC compared),
        never when one run's events are derived"""
        w = '@5 load: o.ini = ok data:client\\output\\o.ini {} {}'
        a = self.run_dir('a', [w.format(4, '0123456789abcdef')])
        b = self.run_dir('b', [w.format(5, 'fedcba9876543210')])
        kind = 'next-transitional'
        self.assertTrue(baseline.file_layers(self.side(a, kind), self.side(b, kind))[0][0].startswith(
            'load events: 1 frame(s) differ (with SRC)'))
        self.assertEqual(baseline.file_layers(self.side(a, kind), self.side(b, 'retail'))[0], [])
        d = self.run_dir('d', [f'@5 CreateFileA("{e}o.ini", R, disposition 3) = {"ok" if i == 12 else "failed"}'
                               for i, e in enumerate(self.le.SEARCH[:13])])
        self.assertEqual(baseline.file_layers(self.side(a, kind), self.side(d, kind))[0], [])

    def test_stub_log_opens_are_no_events(self):
        """the stub log's opens (the harness's, C-EVT-1): neither probe lines nor load / write events"""
        a = self.run_dir('a', self.walk('x.ini', 10) + ['@11 CreateFileA(".\\stubs.log", W, disposition 4) = ok'])
        b = self.run_dir('b', self.walk('x.ini', 10))
        self.assertEqual(baseline.file_layers(self.side(a, 'retail'), self.side(b, 'retail'))[0], [])
        self.assertFalse(any('stubs' in t for _, _, t in self.le.run_files(a).events))

    def test_run_files_cache_key(self):
        """read again when e2e.log or the content changes (the scenarios, the roots, SIZE / HASH)"""
        a = self.run_dir('a', self.walk('x.ini', 10), self.LOG)
        one = self.le.run_files(a, self.le.NoContent())
        self.assertIs(self.le.run_files(a, self.le.NoContent()), one)
        with open(os.path.join(os.path.dirname(a), 'e2e.log'), 'a') as f:
            f.write('00:00:05 scenario three\n00:00:06   frames 300-306 (client at 299)\n')
        two = self.le.run_files(a, self.le.NoContent())
        self.assertIsNot(two, one)
        self.assertEqual([n for _, n in two.marks], ['one', 'two', 'three'])
        other = self.le.Content(self.tmp, self.tmp, cache=os.path.join(self.tmp, 'c.json'))
        self.assertIsNot(self.le.run_files(a, other), two)

    def test_scenario_starts(self):
        a = self.run_dir('s', [], self.LOG + '00:00:05 scenario three\n00:00:06   shot x at frame 300\n')
        self.assertEqual(self.le.scenario_starts(os.path.dirname(a)), [(0, 'one'), (100, 'two'), (300, 'three')])

    def test_scenario_starts_from_results_and_pilot_steps(self):
        """a scenario's first frame from its result line's frame_start; without one, from its first step's fixed frame,
        a frame pilot's mark and pose among them (sb_dismantle's own steps)"""
        log = ('00:00:01 scenario world_entry\n00:00:02   frames 120-126 (client at 2)\n'
               '00:00:03 result: {"name": "world_entry", "passed": true, "frame_start": 0, "frame_end": 1494}\n'
               '00:00:04 scenario sb_dismantle (own steps only: the session is in the world)\n'
               '00:00:05 step sb_dismantle:3: walk-to 10 20\n'
               '00:00:06   marked at 1.0, 2.0 heading 90 z 3.0 (frame 1500)\n'
               '00:00:07   frames 1600-1606 (client at 1599)\n'
               '00:00:08 result: {"name": "sb_dismantle", "passed": true, "frame_start": 1494, "frame_end": 2000}\n'
               '00:00:09 scenario sb_pose (own steps only: the session is in the world)\n'
               '00:00:10   pose: 1.0, 2.0 heading 90 (frame 2050)\n'
               '00:00:11 scenario sb_alive (own steps only: the session is in the world)\n'
               '00:00:12 step sb_alive:2: alive\n'
               '00:00:13 result: {"name": "sb_alive", "passed": true, "frame_start": 2100, "frame_end": 2200}\n')
        a = self.run_dir('p', [], log)
        self.assertEqual(self.le.scenario_starts(os.path.dirname(a)),
                         [(0, 'world_entry'), (1494, 'sb_dismantle'), (2050, 'sb_pose'), (2100, 'sb_alive')])

    def test_same_line_keeps_another_runs_not_compared(self):
        plain = ({'run': 'a'}, True, [], '149 packets, load events equal (3, with SRC; derived / derived), probe '
                 'lines equal (9)', {})
        left = ({'run': 'b'}, True, [], '149 packets, load events equal (3, cross-client key; logged / derived), '
                'probe lines NOT COMPARED (binding (b) in the second run: its CreateFileA lines are neither compared '
                'nor derived (contract 1.2 O-EVT-3))', {})
        line = baseline.same_line(plain, [plain, left])
        self.assertTrue(line.startswith(plain[3]), line)
        self.assertIn(', against b: probe lines NOT COMPARED (binding (b) in the second run', line)
        self.assertEqual(baseline.same_line(left, [plain, left]), left[3])
        self.assertEqual(baseline.same_line(left, [left, left]), left[3])


class FileLayersCli(unittest.TestCase):
    """compare-runs and verify --exact fail on a load-event difference and on a probe-line difference."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_dir(self, parent, name, lines=None, stored=False):
        d = ExactMode._run_dir(self, parent, name, stored=stored)
        if lines is not None:
            stamps(d, lines)
        return d

    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(list(argv))
        return rc, out.getvalue()

    def test_exit_1_on_load_and_probe_differences(self):
        base = walk('x.ini', 10)
        a = self.run_dir(self.tmp.name, 'a', base)
        moved = self.run_dir(self.tmp.name, 'moved', walk('x.ini', 11))           # load events and probes
        reprobed = self.run_dir(self.tmp.name, 'reprobed', base + base[-1:])     # a re-open (a fold): probes only
        rc, out = self.cli('compare-runs', a, self.run_dir(self.tmp.name, 'same', base))
        self.assertEqual(rc, 0, out)
        self.assertIn('load events equal (1, cross-client key; derived / derived), probe lines equal (6)', out)
        rc, out = self.cli('compare-runs', a, moved)
        self.assertEqual(rc, 1, out)
        self.assertIn('load events: 2 frame(s) differ', out)
        rc, out = self.cli('compare-runs', a, reprobed)
        self.assertEqual(rc, 1, out)
        self.assertIn('probe lines: 1 frame(s) differ', out)
        self.assertNotIn('load events: ', out.split('probe lines')[0].split('DIFF')[1])
        store = os.path.join(self.tmp.name, 'store')
        scen_dir = os.path.join(store, 'runs', 'retail-00000000', 'box-64x64', 'scn')
        self.run_dir(scen_dir, '20261216-000001', base, stored=True)
        for mine, want in ((moved, 'load events: 2 frame(s) differ'), (reprobed, 'probe lines: 1 frame(s) differ')):
            rc, out = self.cli('verify', '--exact', '--store', store, '--run', mine, '--client', 'retail-00000000',
                               '--env', 'box-64x64')
            self.assertEqual(rc, 1, out)
            self.assertIn(want, out)
        rc, out = self.cli('verify', '--exact', '--store', store, '--run', a, '--client', 'retail-00000000',
                           '--env', 'box-64x64')
        self.assertEqual(rc, 0, out)

def lg(frame, name):
    """A client's own load line (binding (b))."""
    return f'@{frame} load: {name} = ok data:client\\ini\\{name} 5 00000000000000ab'


class SplitAtGlobalConnect(unittest.TestCase):
    """verify --exact --split-at GLOBAL_CONNECT: the network and events layers judged from each run's GLOBAL_CONNECT on,
    what comes before listed in a file and not a DIFF; a run without a GLOBAL_CONNECT NOT COMPARABLE; without the
    option nothing changes."""

    CLIENT, ENV = 'retail-00000000', 'box-64x64'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = os.path.join(self.tmp.name, 'store')
        self.scen_dir = os.path.join(self.store, 'runs', self.CLIENT, self.ENV, 'scn')

    def session(self, parent, name, pre, loads, post=('LOGIN_OK',), gc=True, clock=True, gc_t=1000, raw=(),
                events=True, serverlog=True, clock_text=None, stamp_lines=()):
        """A run folder of the test server: PRE the sign-in's server log lines (before the GLOBAL_CONNECT), the
        GLOBAL_CONNECT at virtual ms GC_T (frame 11 of a clock of 100 ms a frame), POST the messages after it, LOADS
        [(frame, file name)] the client's file lookups."""
        d = ExactMode._run_dir(self, parent, name, stored=False)
        server = ['t=0 #1 server -- scenario "s", listening on 127.0.0.2: auth 3800']
        for k, text in enumerate(pre):
            server.append(f't={500 + 100 * k} #{len(server) + 1} {text}')
        if gc:
            server.append(f't={gc_t} #{len(server) + 1} global#1 <- GLOBAL_CONNECT (0x006d) 3 bytes | 010203')
        for text in post:
            server.append(f't={gc_t + 100} #{len(server) + 1} sector#1 -> {text} (0x0001) 4 bytes | 00000000')
        for text in raw:                                  # whole lines, `#N` filled in
            server.append(f't={gc_t + 200} #{len(server) + 1} {text}')
        if serverlog:
            with open(os.path.join(d, 'testserver.log'), 'w', newline='\n') as f:
                f.write('\n'.join(server) + '\n')
        if events is True:
            with open(os.path.join(d, 'events.log'), 'w') as f:
                f.write('  0.01 e2e     scenario scn\n' + ''.join(f'  1.00 antprox {x}\n' for x in server))
        elif events is False:
            os.remove(os.path.join(d, 'events.log'))
        else:                                             # its text
            with open(os.path.join(d, 'events.log'), 'w') as f:
                f.write(events)
        if clock:
            with open(os.path.join(d, 'detclock_frames.txt'), 'w') as f:
                f.write(clock_text if clock_text is not None
                        else '# frame virtual_ms\n' + ''.join(f'{n} {100.0 * n}\n' for n in range(1, 60)))
        stamps(d, [y for l in loads for y in ([l] if isinstance(l, str) else walk(l[1], l[0]))] + list(stamp_lines))
        return d

    def stored(self, name, pre, loads, **kw):
        d = self.session(self.scen_dir, name, pre, loads, **kw)
        # the manifest and audio summary of a stored run (ExactMode._run_dir(stored=True), after this session's files)
        shot = 'shot_one_00010.png'
        aud = 'audio-scn.json'
        summ = baseline.session_audio(d, [('scn', {'tick_end': 500})], 'end')[0]['scn']
        baseline.write_json(os.path.join(d, aud), summ)
        files = {fn: {'sha256': baseline.sha256_file(os.path.join(d, fn)), 'bytes': os.path.getsize(os.path.join(d, fn))}
                 for fn in sorted(os.listdir(d))}
        baseline.write_json(os.path.join(d, 'manifest.json'), {
            'schema': 1, 'scenario': 'scn', 'verdict': 'PASS', 'client': {'name': self.CLIENT}, 'env': self.ENV,
            'shots': [['one', shot]], 'drawlogs': [['one', 'shot_one_00010.json']], 'audio': aud, 'files': files})
        return d

    def verify(self, mine, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(['verify', '--exact', '--store', self.store, '--run', mine, '--client', self.CLIENT,
                                '--env', self.ENV] + list(extra))
        return rc, out.getvalue()

    OLD = ('auth#1 <- GET /AuthLogin user=a', 'auth#1 -> 200 Valid=TRUE')
    NEW = ('auth#1 <- GET /ServerInfo', 'auth#1 -> 200 ServerInfo', 'auth#1 <- POST /AuthLogin user=a',
           'auth#1 -> 200 Valid=TRUE')
    # the reference reads network.ini and auth.ini before the GLOBAL_CONNECT (frames 3, 11), the run does not
    REF_LOADS = [(3, 'network.ini'), (11, 'auth.ini'), (20, 'a.ini'), (30, 'b.ini')]
    RUN_LOADS = [(20, 'a.ini'), (30, 'b.ini')]
    # the same as the client's own `load:` lines (binding (b): the probe layer is not compared)
    LREF = [lg(3, 'network.ini'), lg(11, 'auth.ini'), lg(20, 'a.ini'), lg(30, 'b.ini')]
    LRUN = [lg(20, 'a.ini'), lg(30, 'b.ini')]

    def test_identical_after_the_split_with_differences_before(self):
        self.stored('20261219-000001', self.OLD, self.LREF)
        mine = self.session(self.tmp.name, 'mine', self.NEW, self.LRUN)
        rc, out = self.verify(mine)                                  # without the option: the whole comparison
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF', out)
        self.assertNotIn('split', out)
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME', out)
        self.assertIn('split=GLOBAL_CONNECT at frame 11 (the reference 11)', out)
        res = out.strip().splitlines()[-1]
        self.assertRegex(res, r'^RES PASS 1/1 exit=0 fail=\[\] run=.* split=GLOBAL_CONNECT pre=\d+$')
        n = int(res.rsplit('pre=', 1)[1])
        with open(os.path.join(mine, 'split-pre-20261219-000001.txt'), encoding='utf-8') as fh:
            listed = fh.read()
        self.assertIn(f'# {n} difference(s)', listed)
        self.assertEqual(n, 6)                                       # 4 network lines, the two INI loads
        self.assertIn('network only in the run run: auth#1 <- POST /AuthLogin user=a', listed)
        self.assertIn('network only in the reference run: auth#1 <- GET /AuthLogin user=a', listed)
        self.assertRegex(listed, r'events load frame 3: only in the reference run: load network\.ini ok')
        self.assertRegex(listed, r'events load frame 11: only in the reference run: load auth\.ini ok')
        self.assertIn(f', {n} listed difference(s)', out)
        self.assertIn(f'{n} difference(s) listed, not judged (not a full comparison)', out)

    FRONT = {'exe': 'C:\\a\\antprox-rs.exe', 'sha256': 'ab12cd34' + '0' * 56,
             'listening': {'address': '127.1.2.3', 'global': 5, 'master': 6, 'sector': 7, 'front': None}}

    def mark_front(self, run):
        """result-scn.json of RUN carries e2e's `front` record (an e2e --front run, RS56)."""
        p = os.path.join(run, 'result-scn.json')
        res = baseline.read_json(p) if os.path.isfile(p) else {'name': 'scn', 'passed': True}
        baseline.write_json(p, dict(res, front=self.FRONT))

    def test_a_front_run_is_an_experiment_never_a_pass(self):
        self.stored('20261219-000001', self.OLD, self.LREF)
        plain = self.session(self.tmp.name, 'plain', self.OLD, self.LREF)
        rc, out = self.verify(plain)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip().splitlines()[-1], r'^RES PASS 1/1 exit=0 ')
        self.assertNotIn('FRONT:', out)
        front = self.session(self.tmp.name, 'front', self.OLD, self.LREF)
        self.mark_front(front)
        rc, out = self.verify(front)                       # matched: exit 0, same counts, but the token says what it is
        self.assertEqual(rc, 0, out)
        self.assertIn('FRONT: antprox ab12cd34', out)
        res = out.strip().splitlines()[-1]
        self.assertRegex(res, r'^RES EXPERIMENT 1/1 exit=0 fail=\[\] run=.* front=antprox-ab12cd34$')
        self.assertNotIn('RES PASS', out)
        diff = self.session(self.tmp.name, 'frontdiff', self.NEW, self.LREF)
        self.mark_front(diff)
        rc, out = self.verify(diff)                        # a difference: exit 1, still EXPERIMENT, not FAIL
        self.assertEqual(rc, 1, out)
        self.assertRegex(out.strip().splitlines()[-1], r'^RES EXPERIMENT 0/1 exit=1 fail=\[scn\] ')

    def test_compare_runs_names_the_front_of_either_run(self):
        a = self.session(self.tmp.name, 'a', self.OLD, self.LREF)
        b = self.session(self.tmp.name, 'b', self.OLD, self.LREF)
        self.mark_front(b)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            baseline.main(['compare-runs', a, b])
        self.assertIn('second run: FRONT: antprox ab12cd34', out.getvalue())
        self.assertNotIn('first run: FRONT', out.getvalue())

    def test_capture_refuses_a_front_run(self):
        job = {'rc': 0, 'manifest': os.path.join(self.tmp.name, 'm.json'), 'names': ['scn'], 'out': self.tmp.name}
        baseline.write_json(job['manifest'], {'scenarios': [], 'front': self.FRONT})
        session, why = baseline.det_run_check(job)
        self.assertIsNone(session)
        self.assertIn('--front', why)

    OBSERVER = {'mode': 'passive', 'log': 'audio-observer.jsonl', 'proxy': 'C:\\b\\mss32.dll',
                'proxy_sha256': 'cd34ef56' + '0' * 56}

    def mark_observer(self, run):
        """result-scn.json of RUN carries e2e's `audio_observer` record (an e2e --audio-observer run)."""
        p = os.path.join(run, 'result-scn.json')
        res = baseline.read_json(p) if os.path.isfile(p) else {'name': 'scn', 'passed': True}
        baseline.write_json(p, dict(res, audio_observer=self.OBSERVER))

    def test_an_audio_observer_run_is_an_experiment_never_a_pass(self):
        self.stored('20261219-000001', self.OLD, self.LREF)
        observed = self.session(self.tmp.name, 'observed', self.OLD, self.LREF)
        self.mark_observer(observed)
        rc, out = self.verify(observed)                    # matched: exit 0, same counts, but the token says what it is
        self.assertEqual(rc, 0, out)
        self.assertIn('AUDIO-OBSERVER: passive mss32log cd34ef56', out)
        self.assertRegex(out.strip().splitlines()[-1],
                         r'^RES EXPERIMENT 1/1 exit=0 fail=\[\] run=.* audio-observer=cd34ef56$')
        self.assertNotIn('RES PASS', out)
        diff = self.session(self.tmp.name, 'observeddiff', self.NEW, self.LREF)
        self.mark_observer(diff)
        rc, out = self.verify(diff)                        # a difference: exit 1, still EXPERIMENT, not FAIL
        self.assertEqual(rc, 1, out)
        self.assertRegex(out.strip().splitlines()[-1], r'^RES EXPERIMENT 0/1 exit=1 fail=\[scn\] ')

    def test_compare_runs_names_the_audio_observer_of_either_run(self):
        a = self.session(self.tmp.name, 'a', self.OLD, self.LREF)
        b = self.session(self.tmp.name, 'b', self.OLD, self.LREF)
        self.mark_observer(a)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            baseline.main(['compare-runs', a, b])
        self.assertIn('first run: AUDIO-OBSERVER: passive mss32log cd34ef56', out.getvalue())
        self.assertNotIn('second run: AUDIO-OBSERVER', out.getvalue())

    def test_capture_refuses_an_audio_observer_run(self):
        job = {'rc': 0, 'manifest': os.path.join(self.tmp.name, 'm.json'), 'names': ['scn'], 'out': self.tmp.name}
        baseline.write_json(job['manifest'], {'scenarios': [], 'audio_observer': self.OBSERVER})
        session, why = baseline.det_run_check(job)
        self.assertIsNone(session)
        self.assertIn('--audio-observer', why)

    def test_the_two_ini_loads_are_listed_wherever_they_fall(self):
        # auth.ini read again after the GLOBAL_CONNECT (a second login of a pre-A2 build), in either run, any case
        self.stored('20261219-000001', self.OLD, self.LREF + [lg(40, 'AUTH.INI')])
        mine = self.session(self.tmp.name, 'mine', self.OLD, self.LREF)
        rc, out = self.verify(mine)
        self.assertEqual(rc, 1, out)
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 0, out)
        with open(os.path.join(mine, 'split-pre-20261219-000001.txt'), encoding='utf-8') as fh:
            self.assertRegex(fh.read(), r'events load frame 40: only in the reference run: load auth\.ini ok')
        # on the run's side too, and only as a load: event
        shutil.rmtree(self.scen_dir)
        self.stored('20261219-000001', self.OLD, self.LREF)
        more = self.session(self.tmp.name, 'more', self.OLD, self.LREF + [lg(41, 'network.ini')])
        rc, out = self.verify(more, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 0, out)
        # any other load event differing before the GLOBAL_CONNECT is a DIFF
        for frame in (5, 30):
            other = self.session(self.tmp.name, f'other{frame}', self.OLD, self.LREF + [lg(frame, 'x.ini')])
            rc, out = self.verify(other, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 1, out)
            self.assertIn('scn: DIFF load events', out)
        # a base name only: another file called like it is judged
        near = self.session(self.tmp.name, 'near', self.OLD, self.LREF + [lg(5, 'xauth.ini')])
        rc, out = self.verify(near, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 1, out)

    def test_auth_connection_lines_after_the_split_are_listed(self):
        """the sign-in's HTTP lines of a second login or a renewal: listed wherever they fall, SAME; the game's are judged"""
        self.stored('20261219-000001', self.OLD, self.LREF)
        late = ('auth#2 -- connected', 'auth#2 <- POST /AuthLogin user=a', 'auth#2 -> 200 Valid=TRUE', 'auth#2 -- closed')
        mine = self.session(self.tmp.name, 'mine', self.OLD, self.LREF, raw=late)
        rc, out = self.verify(mine)
        self.assertEqual(rc, 1, out)                                  # without the option the whole log is judged
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME', out)
        n = int(out.strip().splitlines()[-1].rsplit('pre=', 1)[1])
        self.assertEqual(n, 4)
        with open(os.path.join(mine, 'split-pre-20261219-000001.txt'), encoding='utf-8') as fh:
            listed = fh.read()
        self.assertIn('network (auth connection, after the split) only in the run run: auth#2 <- POST /AuthLogin user=a', listed)
        self.assertIn('only in the run run: auth#2 -- connected', listed)
        # the same lines in the reference too: nothing to list
        shutil.rmtree(self.scen_dir)
        self.stored('20261219-000001', self.OLD, self.LREF, raw=late)
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 0, out)
        self.assertTrue(out.strip().endswith('pre=0'), out)

    def test_a_game_connection_difference_after_the_split_is_judged(self):
        self.stored('20261219-000001', self.OLD, self.LREF)
        for name, raw in (('sector', ('sector#1 -> LOGIN_BAD (0x0001) 4 bytes | 00000000',)),
                          ('mixed', ('auth#2 <- GET /AuthLogin user=a', 'sector#1 -> LOGIN_BAD (0x0001) 4 bytes | 00000000'))):
            mine = self.session(self.tmp.name, name, self.OLD, self.LREF, raw=raw)
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 1, (name, out))
            self.assertIn('scn: DIFF packets', out)

    def test_a_duplicate_line_number_with_an_auth_line_is_not_comparable(self):
        self.stored('20261219-000001', self.OLD, self.LREF)
        mine = self.session(self.tmp.name, 'dup', self.OLD, self.LREF)
        for name in ('testserver.log', 'events.log'):
            path = os.path.join(mine, name)
            with open(path, encoding='utf-8') as f:
                text = f.read()
            last = text.rstrip('\n').split('\n')[-1]
            num = int(last.split('#', 1)[1].split()[0])
            dup = f't=2000 #{num + 1} auth#2 <- GET /AuthLogin user=a'
            dup2 = f't=2100 #{num + 1} sector#1 -> LOGIN_BAD (0x0001) 4 bytes | 00000000'
            if name == 'events.log':
                dup, dup2 = f'  1.00 antprox {dup}', f'  1.00 antprox {dup2}'
            with open(path, 'a', encoding='utf-8', newline='\n') as f:
                f.write(dup + '\n' + dup2 + '\n')
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 2, out)
        self.assertIn('NOT COMPARABLE', out)
        self.assertIn('duplicate line number #', out)
        self.assertNotIn('SAME', out)

    def test_a_line_that_only_mentions_auth_is_judged(self):
        self.stored('20261219-000001', self.OLD, self.LREF)
        for text in ('sector#1 -> auth#1 <- GET /AuthLogin user=a (0x0001) 4 bytes | 00000000',
                     'global#1 <- say auth#2: received x (0x0002) 4 bytes | 00000000',
                     'sector#1 <- xauth#3 <- GET /ServerInfo (0x0002) 4 bytes | 00000000'):
            mine = self.session(self.tmp.name, 'm', self.OLD, self.LREF, raw=(text,))
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 1, (text, out))
            self.assertIn('scn: DIFF packets', out)
            shutil.rmtree(mine)
        for yes in ('auth#1 <- GET /ServerInfo', 'auth#12 -> 200 x', 'auth#1 -- closed', 'auth#1: received GET', 'auth#1: closed'):
            self.assertTrue(splitgc.auth_line(yes), yes)
        for no in ('xauth#1 <- GET /x', 'global#1 <- auth#1 <- x', 'auth#x <- y', 'auth#1', 'auth#1 <-x', 'server -- auth#1 -- up'):
            self.assertFalse(splitgc.auth_line(no), no)

    def test_the_ini_files_probe_lines_are_still_judged(self):
        """only the `load:` events are exempt: the probe lines of the same reads (two binding (a) runs) are compared"""
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        mine = self.session(self.tmp.name, 'mine', self.NEW, self.RUN_LOADS)
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 1, out)
        self.assertIn('probe lines: ', out)
        self.assertNotIn('load events: ', out)

    def test_a_difference_after_the_split_is_a_diff(self):
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        late = self.session(self.tmp.name, 'late', self.NEW, [(20, 'a.ini'), (31, 'b.ini')])
        rc, out = self.verify(late, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF load events', out)
        self.assertIn('RES FAIL 0/1 exit=1 fail=[scn]', out)
        self.assertTrue(out.strip().endswith('split=GLOBAL_CONNECT pre=' + out.rsplit('pre=', 1)[1].strip()))
        msg = self.session(self.tmp.name, 'msg', self.NEW, self.RUN_LOADS, post=('LOGIN_BAD',))
        rc, out = self.verify(msg, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF packets', out)

    def test_no_global_connect_is_not_comparable(self):
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        for name, kw in (('nogc', dict(gc=False)), ('noclock', dict(clock=False))):
            mine = self.session(self.tmp.name, name, self.OLD, self.REF_LOADS, **kw)
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 2, out)
            self.assertIn('scn: NOT COMPARABLE split=GLOBAL_CONNECT: the run has no ', out)
            self.assertNotIn('SAME', out)
            self.assertRegex(out.strip().splitlines()[-1],
                             r'^RES FAIL 0/1 exit=2 fail=\[scn:NOT-COMPARABLE\] run=.* split=GLOBAL_CONNECT pre=0$')
        shutil.rmtree(self.scen_dir)                                  # the reference without one
        self.stored('20261219-000001', self.OLD, self.REF_LOADS, gc=False)
        mine = self.session(self.tmp.name, 'ok', self.OLD, self.REF_LOADS)
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 2, out)
        self.assertIn("NOT COMPARABLE split=GLOBAL_CONNECT: the reference has no client GLOBAL_CONNECT", out)

    def test_without_the_option_nothing_changes(self):
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        same = self.session(self.tmp.name, 'same', self.OLD, self.REF_LOADS)
        rc, out = self.verify(same)
        self.assertEqual(rc, 0, out)
        self.assertNotIn('split', out)
        self.assertFalse([f for f in os.listdir(same) if f.startswith('split')])
        rc2, out2 = self.verify(same, '--split-at', 'GLOBAL_CONNECT')      # identical runs: only the notes differ
        self.assertEqual(rc2, 0, out2)
        self.assertIn('split=GLOBAL_CONNECT', out2)
        diffs = self.session(self.tmp.name, 'diffs', self.NEW, self.RUN_LOADS)
        rc, out = self.verify(diffs)
        self.assertEqual(rc, 1, out)
        self.assertNotIn('split', out)

    def test_a_wrong_key_byte_fails_both_commands(self):
        """The whole way: one digit of one key exchange, in compare-runs --exact and in verify --exact --run."""
        line = "master#1 -- handshake done (session key exchanged with the server's RSA key) | a1a2a3a4"
        ref = self.stored('20261219-000001', self.OLD, self.REF_LOADS, raw=(line + 'a5',))
        for name, last, rc_wanted in (('same', 'a5', 0), ('wrong', 'a6', 1)):
            mine = self.session(self.tmp.name, name, self.OLD, self.REF_LOADS, raw=(line + last,))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = baseline.main(['compare-runs', '--exact', ref, mine])
            for rc, text in ((rc, out.getvalue()), self.verify(mine), self.verify(mine, '--split-at', 'GLOBAL_CONNECT')):
                self.assertEqual(rc, rc_wanted, text)
                self.assertIn('scn: DIFF key exchanges 1 vs 1: key 0: master#1' if rc_wanted else '1 key exchanges equal', text)
                self.assertNotIn('a1a2a3a4', text)

    OFF_FIXTURE = os.path.join(HERE, 'fixtures', 'verify_exact_option_off.txt')

    def test_option_off_is_byte_identical(self):
        """The whole output of verify --exact --run without --split-at, on fixed fixtures, against the text origin/main's
        baseline.py printed for them (SPLIT_REGEN=1 rewrites the fixture: run this test from a checkout of origin/main
        with this file copied over its tools/test_baseline.py)."""
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        runs = (('same', self.OLD, self.REF_LOADS, {}), ('signin', self.NEW, self.RUN_LOADS, {}),
                ('late', self.NEW, [(20, 'a.ini'), (31, 'b.ini')], {}), ('msg', self.NEW, self.RUN_LOADS, dict(post=('LOGIN_BAD',))),
                ('nogc', self.OLD, self.REF_LOADS, dict(gc=False)), ('noevents', self.OLD, self.REF_LOADS, dict(events=False)))
        text = ''
        for name, pre, loads, kw in runs:
            mine = self.session(self.tmp.name, name, pre, loads, **kw)
            rc, out = self.verify(mine)
            for root in (self.tmp.name, self.tmp.name.replace('\\', '/')):
                out = out.replace(root, '<TMP>')
            text += f'### {name} rc={rc}\n' + out.replace('\r\n', '\n')
        if os.environ.get('SPLIT_REGEN'):
            os.makedirs(os.path.dirname(self.OFF_FIXTURE), exist_ok=True)
            with open(self.OFF_FIXTURE, 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
        with open(self.OFF_FIXTURE, encoding='utf-8', newline='') as f:
            self.assertEqual(text, f.read().replace('\r\n', '\n'))

    def test_only_for_verify_exact_run(self):
        out = io.StringIO()
        for argv in (['compare-runs', 'a', 'b', '--split-at', 'GLOBAL_CONNECT'],
                     ['verify', '--run', 'a', '--split-at', 'GLOBAL_CONNECT']):
            with contextlib.redirect_stderr(out), self.assertRaises(SystemExit):
                baseline.main(argv)

    def test_the_point(self):
        steps = {n: 100 * n for n in range(1, 12)}
        self.assertEqual(splitgc.first_frame_at(steps, 1000), (11, None))   # frame 11 runs at the clock after step 10
        self.assertEqual(splitgc.first_frame_at(steps, 150), (3, None))
        self.assertEqual(splitgc.first_frame_at(steps, 0), (1, None))
        self.assertEqual(splitgc.first_frame_at({}, 0)[0], None)             # t=0 needs a real record
        self.assertIn('empty', splitgc.first_frame_at({}, 500)[1])
        self.assertIn('never reaches', splitgc.first_frame_at(steps, 5000)[1])
        self.assertIn('no record of frame 12', splitgc.first_frame_at(steps, 1100)[1])    # F's own record is missing
        self.assertIn('gap', splitgc.first_frame_at({1: 100, 2: 200, 4: 400, 5: 500}, 450)[1])
        pt = splitgc.Point(5, 4, 1000, 11)
        self.assertEqual(splitgc.post_items([(3, 'a'), (5, 'b'), (None, 'c'), (9, 'd')], pt), ['b', 'c', 'd'])

    def test_the_clock_must_be_whole(self):
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        header = '# frame virtual_ms\n'
        for name, text, want in (
                ('empty', '', 'is empty'), ('headeronly', header, 'is empty'),
                ('gap', header + ''.join(f'{n} {100.0 * n}\n' for n in range(1, 60) if n != 5), 'gap'),
                ('short', header + ''.join(f'{n} {100.0 * n}\n' for n in range(1, 6)), 'never reaches'),
                ('nolast', header + ''.join(f'{n} {100.0 * n}\n' for n in range(1, 11)), 'no record of frame 11'),
                ('t0', header, 'is empty')):
            mine = self.session(self.tmp.name, name, self.OLD, self.REF_LOADS, clock_text=text,
                                gc_t=0 if name == 't0' else 1000)
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 2, (name, out))
            self.assertIn('NOT COMPARABLE', out)
            self.assertNotIn('SAME', out)
            self.assertIn(want, out, name)

    def test_the_split_line_is_a_client_message(self):
        """a diagnostic line that only mentions GLOBAL_CONNECT is no split point"""
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        mine = self.session(self.tmp.name, 'diag', self.OLD, self.REF_LOADS, gc=False,
                            raw=('server: note GLOBAL_CONNECT expected here',
                                 'global#1 -> GLOBAL_CONNECT (0x006d) 3 bytes | 010203',      # sent, not received
                                 'global#1 <- NOT_GLOBAL_CONNECT (0x006d) 3 bytes | 010203'))
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 2, out)
        self.assertIn('has no client GLOBAL_CONNECT message', out)
        # the replay format's line is one too
        ok = self.session(self.tmp.name, 'replay', self.OLD, self.REF_LOADS, gc=False,
                          raw=('Global connection #1: received GLOBAL_CONNECT 0x006d, 27 bytes | 0c00',))
        self.assertEqual(splitgc.find_point(ok, baseline._split_parts, baseline._events_log_messages)[0].number, 5)

    def test_a_diagnostic_line_in_the_replay_form_is_no_split_point(self):
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        mine = self.session(self.tmp.name, 'diag', self.OLD, self.REF_LOADS, gc=False,
                            raw=('diagnostic: Global connection #1: received GLOBAL_CONNECT 0x006d, 27 bytes | 0c00',
                                 'note Global connection #1: received GLOBAL_CONNECT 0x006d, 27 bytes | 0c00'))
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 2, out)
        self.assertIn('has no client GLOBAL_CONNECT message', out)
        # the network comparison's parser is not the split's: it still reads such a line as a message
        self.assertIsNotNone(baseline._testserver_parts('diagnostic: Global connection #1: received X 0x6d, 4 bytes'))
        self.assertIsNone(baseline._split_parts('diagnostic: Global connection #1: received X 0x6d, 4 bytes'))
        self.assertIsNotNone(baseline._split_parts('Sector connection #2: received X 0x6d, 4 bytes'))

    def test_the_message_must_be_in_events_log_inside_a_scenario(self):
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        good = self.session(self.tmp.name, 'good', self.OLD, self.REF_LOADS)
        with open(os.path.join(good, 'events.log'), encoding='utf-8') as f:
            body = f.read()
        lines = body.splitlines(True)
        gc = next(x for x in lines if 'GLOBAL_CONNECT' in x)
        scen = lines[0]
        for name, text in (
                ('outside', ''.join([gc, scen] + [x for x in lines[1:] if x is not gc])),     # before any scenario
                ('other', body.replace('<- GLOBAL_CONNECT', '-> GLOBAL_CONNECT')),                # sent, not received
                ('renumbered', body.replace(' #4 global#1 <- GLOBAL_CONNECT', ' #44 global#1 <- GLOBAL_CONNECT'))):
            mine = self.session(self.tmp.name, name, self.OLD, self.REF_LOADS, events=text)
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 2, (name, out))
            self.assertIn('has an events.log without the GLOBAL_CONNECT message', out)
            self.assertNotIn('SAME', out)

    def test_events_log_missing_empty_or_without_the_message(self):
        self.stored('20261219-000001', self.OLD, self.REF_LOADS)
        cases = (('noevents', dict(events=False), 'has an events.log without the GLOBAL_CONNECT message'),
                 ('emptyevents', dict(events=''), 'has an events.log without the GLOBAL_CONNECT message'),
                 ('junkevents', dict(events='  0.01 e2e     scenario scn\nnot a log line\n'),
                  'has an events.log without the GLOBAL_CONNECT message'),
                 ('noserver', dict(serverlog=False), 'has no testserver.log'))
        for name, kw, want in cases:
            mine = self.session(self.tmp.name, name, self.OLD, self.REF_LOADS, **kw)
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 2, (name, out))
            self.assertIn('NOT COMPARABLE', out)
            self.assertNotIn('SAME', out)
            self.assertIn(want, out, name)

    def test_the_first_global_connect_counts(self):
        again = ('global#2 <- GLOBAL_CONNECT (0x006d) 3 bytes | 010203', 'global#2 -> LOGIN_OK (0x0001) 4 bytes | 00')
        self.stored('20261219-000001', self.OLD, self.LREF, raw=again)
        mine = self.session(self.tmp.name, 'mine', self.NEW, self.LRUN, raw=again)       # sign-in differs only
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 0, out)
        # a difference after the second GLOBAL_CONNECT is judged
        late = self.session(self.tmp.name, 'late', self.NEW, self.LRUN,
                            raw=('global#2 <- GLOBAL_CONNECT (0x006d) 3 bytes | 010203', 'global#2 -> LOGIN_BAD (0x0001) 4 bytes | 00'))
        rc, out = self.verify(late, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF packets', out)
        # and one between the first and the second (the first counts: what lies between is judged, not pre-split)
        between = self.session(self.tmp.name, 'between', self.NEW, self.LRUN, post=('LOGIN_BAD',), raw=again)
        rc, out = self.verify(between, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF packets', out)

    def test_unequal_split_frames_are_reported_not_cut(self):
        self.stored('20261219-000001', self.OLD, [lg(12, 'x.ini'), lg(30, 'b.ini')])         # F = 11
        mine = self.session(self.tmp.name, 'mine', self.OLD, [lg(12, 'x.ini'), lg(30, 'b.ini')], gc_t=1200)   # F = 13
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 0, out)                                 # the events are whole: frame 12 is in both
        self.assertIn('split=GLOBAL_CONNECT at frame 13 (the reference 11)', out)
        shifted = self.session(self.tmp.name, 'shifted', self.OLD, [lg(13, 'x.ini'), lg(30, 'b.ini')], gc_t=1200)
        rc, out = self.verify(shifted, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 1, out)                                 # a frame shift of an event is a DIFF
        self.assertIn('scn: DIFF load events', out)

    def test_real_time_events_are_judged(self):
        self.stored('20261219-000001', self.OLD, self.LREF)
        mine = self.session(self.tmp.name, 'mine', self.NEW, self.LRUN, stamp_lines=[lg(5, 'rt.ini').replace('@5', '@5/t')])
        rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 1, out)                                 # no frame: never left out
        self.assertIn('scn: DIFF load events', out)

    def test_probe_lines_and_anomalies_are_judged_before_and_after_the_split(self):
        base = [(20, 'a.ini'), (30, 'b.ini')]
        self.stored('20261219-000001', self.OLD, base)
        for frame in (5, 30):                                        # before the GLOBAL_CONNECT's frame 11, and after
            extra = ['@%d ' % frame + walk('b.ini', 30)[-1].split(' ', 1)[1]]      # one more open: a probe only
            mine = self.session(self.tmp.name, f'probe{frame}', self.NEW, base, stamp_lines=extra)
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 1, out)
            self.assertIn('probe lines: ', out)
            odd = ['@%d CreateFileA("..\\data\\client\\mixfiles\\mixfile_art_01.mix", R, disposition 3) = ok' % frame]
            mine = self.session(self.tmp.name, f'anomaly{frame}', self.NEW, base, stamp_lines=odd)
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
            self.assertEqual(rc, 1, out)
            self.assertIn('anomalies', out)

    def test_the_list_is_never_written_into_the_store(self):
        info = ((self.tmp.name, splitgc.Point(4, 3, 1000, 11)), (self.tmp.name, splitgc.Point(4, 3, 1000, 11)))
        store = os.path.join(self.tmp.name, 'st')
        inside = os.path.join(store, 'runs', 'c', 'e', 'set', 'run1')
        os.makedirs(inside)
        work = os.path.join(self.tmp.name, 'repo')
        with mock.patch.object(baseline, 'ROOT', work):
            for folder in (inside, os.path.join(store, 'runs', 'c', '..', 'c', 'e', 'set', 'run1'),
                           os.path.join(inside, '..', 'new'), store):
                path = baseline.write_split_pre(folder, 'ref/1', info, ['x'], [store])
                self.assertTrue(path.startswith(os.path.join(work, '.work', 'split-at')), path)
                self.assertIn('split-pre-ref_1.txt', path)
            self.assertEqual(os.listdir(inside), [])
            self.assertFalse(os.path.exists(os.path.join(store, 'runs', 'c', 'e', 'set', 'new')))
            outside = os.path.join(self.tmp.name, 'out')
            self.assertEqual(os.path.dirname(baseline.write_split_pre(outside, 'r', info, ['x'], [store])), outside)
            # no safe place left: nothing is written
            self.assertIsNone(baseline.write_split_pre(outside, 'r', info, ['x'], [self.tmp.name]))
            link = os.path.join(self.tmp.name, 'link')
            made = subprocess.run(['cmd', '/c', 'mklink', '/J', link, inside], capture_output=True).returncode == 0 \
                if os.name == 'nt' else (os.symlink(inside, link) or True)
            if made:
                path = baseline.write_split_pre(link, 'r', info, ['x'], [store])
                self.assertTrue(path.startswith(os.path.join(work, '.work', 'split-at')), path)
                self.assertEqual(os.listdir(inside), [])
        # a hard link: the file is replaced, never written through (the linked file keeps its content), or diverted
        hard = os.path.join(self.tmp.name, 'hard')
        os.makedirs(hard)
        keep = os.path.join(store, 'precious.txt')
        with open(keep, 'w') as f:
            f.write('store file')
        os.link(keep, os.path.join(hard, 'split-pre-r.txt'))
        with mock.patch.object(baseline, 'ROOT', work):
            path = baseline.write_split_pre(hard, 'r', info, ['x'], [store])
        with open(keep) as f:
            self.assertEqual(f.read(), 'store file')
        self.assertTrue(path.startswith(os.path.join(work, '.work', 'split-at')), path)
        self.assertEqual(os.listdir(hard), ['split-pre-r.txt'])
        with mock.patch.object(baseline, 'ROOT', work):                 # a plain rewrite leaves no temp file
            again = baseline.write_split_pre(os.path.join(self.tmp.name, 'plain'), 'r', info, ['x'], [store])
            baseline.write_split_pre(os.path.join(self.tmp.name, 'plain'), 'r', info, ['y'], [store])
        self.assertEqual(os.listdir(os.path.dirname(again)), ['split-pre-r.txt'])
        # through the command: a run folder inside the store
        self.stored('20261219-000001', self.OLD, self.LREF)
        mine = self.session(os.path.join(self.store, 'other'), 'mine', self.NEW, self.LRUN)
        with mock.patch.object(baseline, 'ROOT', work):
            rc, out = self.verify(mine, '--split-at', 'GLOBAL_CONNECT')
        self.assertEqual(rc, 0, out)
        self.assertFalse([f for f in os.listdir(mine) if f.startswith('split')])
        self.assertTrue(os.path.isfile(os.path.join(work, '.work', 'split-at', 'mine', 'split-pre-20261219-000001.txt')))


class ContractDeclaration(unittest.TestCase):
    """contract.json reading, NOT DECLARED, NOTHING COMPARED, and state.jsonl comparison (C-DCL-4, O-STA-4/5)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _state_line(self, f, ms, task='login', view='MenuViewClass', audio=0):
        return json.dumps({
            'f': f, 'ms': ms, 'task': task, 'view': view, 'ship': None, 'target': None,
            'ui': {'windows': ['Login'], 'focus': 'Login', 'cursor': [0, 0]}, 'audio': audio,
        })

    def _make_native_run(self, name, contract=None, with_shot=True, with_draw=False, with_state=None,
                         with_e2e_result=False, with_diag=None, with_server_log=True, with_events_log=False):
        d = os.path.join(self.tmp, name)
        os.makedirs(d, exist_ok=True)
        if contract is not None:
            baseline.write_json(os.path.join(d, 'contract.json'), contract)
        if with_shot:
            png(os.path.join(d, 'shot_one_00010.png'), 32, 32, 10)
            if with_draw:
                baseline.write_json(os.path.join(d, 'shot_one_00010.json'), {
                    'format': 'd3d8shot-drawlog 2', 'shot': 'one', 'frame': 10,
                    'counts': {'draws': 0}, 'views': [], 'projections': [], 'textures': [], 'draws': [],
                })
        e2e_lines = ['00:00:00 scenario scn\n']
        if with_shot:
            e2e_lines.append('00:00:01   shot one taken\n')
        if with_e2e_result:
            e2e_lines.append('00:00:00 session of 1: scn; exe client.exe, instance i\n')
            e2e_lines.append('00:00:02 result: ' + json.dumps({
                'name': 'scn', 'passed': True, 'frame_start': 0, 'frame_end': 2,
            }) + '\n')
        with open(os.path.join(d, 'e2e.log'), 'w', encoding='utf-8') as f:
            f.writelines(e2e_lines)
        baseline.write_json(os.path.join(d, 'result-scn.json'), {'name': 'scn', 'passed': True, 'expected_fail': False})
        baseline.write_json(os.path.join(d, 'packets.json'), {'scn': ['A 4']})
        if with_server_log:
            with open(os.path.join(d, 'testserver.log'), 'w', encoding='utf-8') as f:
                f.write('t=1 #1 Global connection #1: received A 0x0001, 4 bytes | 00000000\n')
        if with_events_log:
            with open(os.path.join(d, 'events.log'), 'w', encoding='utf-8') as f:
                f.write('  0.01 e2e     scenario scn\n')
        stamps(d)
        if with_state is not None:
            with open(os.path.join(d, 'state.jsonl'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(with_state) + '\n')
        if with_diag is not None:
            with open(os.path.join(d, 'state_diag.txt'), 'w', encoding='utf-8') as f:
                f.write(with_diag)
        return d

    def _compare(self, a, b):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = baseline.compare_runs_cmd(argparse.Namespace(names=[a, b]))
        return rc, buf.getvalue()

    def test_read_contract_valid_and_minor_versions(self):
        d = os.path.join(self.tmp, 'c1')
        os.makedirs(d)
        self.assertIsNone(baseline.read_contract(d))
        baseline.write_json(os.path.join(d, 'contract.json'), {
            'contract': '1.8', 'binding': 'native', 'client': 'next-transitional',
            'build': 'abc123', 'profiles': ['core', 'network', 'state', 'pixels'],
            'file_events': 'load',
        })
        c = baseline.read_contract(d)
        self.assertEqual(c['contract'], '1.8')
        self.assertEqual(c['major'], 1)
        self.assertEqual(c['minor'], 8)
        self.assertEqual(c['binding'], 'native')
        self.assertEqual(c['profiles'], frozenset({'core', 'network', 'state', 'pixels'}))
        self.assertEqual(c['file_events'], 'load')

        # Any minor version 1.x is accepted
        baseline.write_json(os.path.join(d, 'contract.json'), {
            'contract': '1.99', 'binding': 'shim', 'profiles': ['core'],
        })
        c2 = baseline.read_contract(d)
        self.assertEqual((c2['major'], c2['minor']), (1, 99))

    def test_read_contract_unknown_major_refused(self):
        d = os.path.join(self.tmp, 'c2')
        os.makedirs(d)
        baseline.write_json(os.path.join(d, 'contract.json'), {
            'contract': '2.0', 'binding': 'native', 'profiles': ['core'],
        })
        with self.assertRaises(baseline.ContractError):
            baseline.read_contract(d)

        # Through compare-runs -> NOT COMPARABLE, exit 2
        a = self._make_native_run('maj_a', contract={'contract': '2.0', 'binding': 'native', 'profiles': ['core']})
        b = self._make_native_run('maj_b', contract={'contract': '1.8', 'binding': 'native', 'profiles': ['core']})
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 2, out)
        self.assertIn('NOT COMPARABLE', out)
        self.assertIn('2.0', out)

    def test_undeclared_layers_reported_not_declared_never_same_or_diff(self):
        # Phase 4 native runs: core, network, state, pixels declared; draw and audio omitted
        contract = {'contract': '1.8', 'binding': 'native', 'profiles': ['core', 'network', 'state', 'pixels']}
        slines = [self._state_line(1, 0), self._state_line(2, 16)]
        a = self._make_native_run('p4_a', contract=contract, with_draw=False, with_state=slines, with_e2e_result=True)
        b = self._make_native_run('p4_b', contract=contract, with_draw=False, with_state=slines, with_e2e_result=True)
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 0, out)
        self.assertIn('draw: NOT DECLARED', out)
        self.assertIn('audio: NOT DECLARED', out)
        self.assertIn('state: SAME (2 frames)', out)
        self.assertIn('SAME (draw, audio NOT DECLARED)', out)
        self.assertNotIn('draw: NOTHING COMPARED', out)
        self.assertNotIn('audio: NOTHING COMPARED', out)
        self.assertNotIn('scn: SAME 1 packets', out)  # never a plain SAME
        self.assertIn('0 of 1 scenarios the same', out)

    def test_declared_layer_missing_files_reports_nothing_compared(self):
        # draw IS declared, but no draw logs on disk -> NOTHING COMPARED (never SAME)
        contract = {'contract': '1.8', 'binding': 'native', 'profiles': ['core', 'network', 'draw', 'pixels']}
        a = self._make_native_run('nc_a', contract=contract, with_draw=False)
        b = self._make_native_run('nc_b', contract=contract, with_draw=False)
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('draw: NOTHING COMPARED', out)
        self.assertNotIn('scn: SAME', out)

    def test_native_draw_logs_are_compared_exactly(self):
        import test_capture_native
        sem_log = functools.partial(test_capture_native.sem_log, shot='one', frame=10)
        contract = {'contract': '1.8', 'binding': 'native', 'profiles': ['core', 'network', 'draw', 'pixels', 'state']}
        slines = [self._state_line(1, 0), self._state_line(2, 16)]

        def run(name, text, gz=False, extra=None, **kw):
            d = self._make_native_run(name, contract=contract, with_state=slines, with_e2e_result=True, **kw)
            for leaf, t in (('sem_one_00010.json', text), (extra, text)):
                if leaf and t:
                    with (gzip.open(os.path.join(d, leaf + '.gz'), 'wt', encoding='utf-8') if gz
                          else open(os.path.join(d, leaf), 'w', encoding='utf-8')) as f:
                        f.write(t)
            return d
        a = run('sem_a', sem_log())
        for b in (run('sem_b', sem_log()), run('sem_gz', sem_log(), gz=True)):       # a stored run's is gzipped
            rc, out = self._compare(a, b)
            self.assertEqual(rc, 0, out)
            self.assertIn(' 1 draw logs equal', out)
        for n, (text, said) in enumerate(((sem_log(w=641), 'viewport'), (None, 'missing in second run'),
                                          ('{', 'not readable'), (sem_log(state=False), 'draw log one'))):
            rc, out = self._compare(a, run(f'sem_bad{n}', text))
            self.assertEqual(rc, 2 if n > 1 else 1, out)
            self.assertIn(said, out)
            self.assertNotIn('draw logs equal', out)
        # a log no shot of the scenario names is said, and never SAME
        rc, out = self._compare(a, run('sem_more', sem_log(), extra='sem_two_00011.json'))
        self.assertEqual(rc, 1, out)
        self.assertIn('NOT COMPARED: 1 of 2 semantic draw log(s)', out)
        # both kinds on one side, the semantic ones equal: the device log is not passed over
        self.assertEqual(self._compare(a, run('sem_and_dev', sem_log(), with_draw=True))[0], 1)
        both = run('sem_both', sem_log())
        shutil.copy(os.path.join(run('sem_gz2', sem_log(), gz=True), 'sem_one_00010.json.gz'), both)
        rc, out = self._compare(a, both)
        self.assertEqual(rc, 2, out)
        self.assertIn('with and without .gz', out)
        # the shim's device logs are another format
        rc, out = self._compare(a, run('sem_dev', None, with_draw=True))
        self.assertEqual(rc, 1, out)
        self.assertIn('draw: NOT COMPARED', out)

    def test_state_diff_and_not_comparable(self):
        contract = {'contract': '1.8', 'binding': 'native', 'profiles': ['core', 'network', 'state', 'pixels']}
        s_a = [self._state_line(1, 0, audio=0), self._state_line(2, 16, audio=1), self._state_line(3, 33, audio=99)]
        s_b = [self._state_line(1, 0, audio=0), self._state_line(2, 16, audio=1)]
        # Frame 3 is after frame_end=2 in e2e.log -> O-STA-4 bounds it, so SAME!
        a = self._make_native_run('st_a', contract=contract, with_state=s_a, with_e2e_result=True)
        b = self._make_native_run('st_b', contract=contract, with_state=s_b, with_e2e_result=True)
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 0, out)
        self.assertIn('state: SAME (2 frames)', out)

        # State DIFF inside the bound
        s_c = [self._state_line(1, 0, audio=0), self._state_line(2, 16, audio=5)]
        c = self._make_native_run('st_c', contract=contract, with_state=s_c, with_e2e_result=True)
        rc2, out2 = self._compare(b, c)
        self.assertEqual(rc2, 1, out2)
        self.assertIn('state: DIFF', out2)

        # state_diag.txt fault -> O-STA-5 NOT COMPARABLE (exit 2)
        d = self._make_native_run('st_d', contract=contract, with_state=s_b, with_e2e_result=True,
                                  with_diag='  10 frame 1: state hook: no audio reporter\n')
        rc3, out3 = self._compare(b, d)
        self.assertEqual(rc3, 2, out3)
        self.assertIn('state: NOT COMPARABLE', out3)

    def test_runs_without_contract_unchanged(self):
        # No contract.json, no drawlogs, no audio -> plain SAME (existing shim behavior)
        a = self._make_native_run('shim_a', contract=None, with_draw=False)
        b = self._make_native_run('shim_b', contract=None, with_draw=False)
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME ', out)
        self.assertNotIn('NOT DECLARED', out)
        self.assertIn('state: NOT COMPARED (no state.jsonl in either run)', out)

    def test_shim_runs_compare_state_logs(self):
        # issue #152: two shim runs (no contract.json) that differ only in state.jsonl
        s_a = [self._state_line(1, 0), self._state_line(2, 16, audio=1)]
        s_b = [self._state_line(1, 0), self._state_line(2, 16, audio=2)]
        a = self._make_native_run('sh_a', with_state=s_a, with_e2e_result=True)
        b = self._make_native_run('sh_b', with_state=s_b, with_e2e_result=True)
        rc, out = self._compare(a, a)
        self.assertEqual(rc, 0, out)
        self.assertIn('state: SAME (2 frames)', out)
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF state: DIFF (1 field(s), first audio at frame 2', out)

        # one side without the log: said, and the verdict as before
        c = self._make_native_run('sh_c', with_e2e_result=True)
        for first, second, where in ((a, c, 'second'), (c, a, 'first')):
            rc, out = self._compare(first, second)
            self.assertEqual(rc, 0, out)
            self.assertIn(f'state: NOT COMPARED (no state.jsonl in {where} run)', out)

    def test_read_contract_missing_profiles_refused(self):
        # Missing "profiles" (with "contract", or "binding" alone) must raise ContractError / NOT COMPARABLE
        for name, obj in (
            ('mp1', {'contract': '1.8', 'binding': 'native'}),
            ('mp2', {'binding': 'native'}),
            ('mp3', {'client': 'next-portable', 'deviations': []}),
        ):
            d = os.path.join(self.tmp, name)
            os.makedirs(d)
            baseline.write_json(os.path.join(d, 'contract.json'), obj)
            with self.assertRaises(baseline.ContractError):
                baseline.read_contract(d)
        # Only exact {'deviations'} legacy fallback returns None
        d_leg = os.path.join(self.tmp, 'mp_leg')
        os.makedirs(d_leg)
        baseline.write_json(os.path.join(d_leg, 'contract.json'), {'deviations': []})
        self.assertIsNone(baseline.read_contract(d_leg))

        a = self._make_native_run('mp_a', contract={'contract': '1.8', 'binding': 'native'})
        b = self._make_native_run('mp_b', contract={'contract': '1.8', 'binding': 'native', 'profiles': ['core']})
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 2, out)
        self.assertIn('NOT COMPARABLE', out)
        self.assertIn('profiles', out)

    def test_network_declared_without_server_log_reports_nothing_compared(self):
        # Even with events.log present (yielding empty packets_2way=[]), no testserver.log/antprox.out -> NOTHING COMPARED
        contract = {'contract': '1.8', 'binding': 'native', 'profiles': ['core', 'network', 'pixels']}
        a = self._make_native_run('ns_a', contract=contract, with_server_log=False, with_events_log=True)
        b = self._make_native_run('ns_b', contract=contract, with_server_log=False, with_events_log=True)
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('network: NOTHING COMPARED', out)
        self.assertNotIn('0 packets', out)
        self.assertNotIn('scn: SAME', out)

    def test_pixels_declared_run_level_shots(self):
        # Zero shots across the entire run -> pixels: NOTHING COMPARED
        contract = {'contract': '1.8', 'binding': 'native', 'profiles': ['core', 'network', 'pixels']}
        a = self._make_native_run('px_a', contract=contract, with_shot=False)
        b = self._make_native_run('px_b', contract=contract, with_shot=False)
        rc, out = self._compare(a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('pixels: NOTHING COMPARED', out)


if __name__ == '__main__':
    unittest.main()
