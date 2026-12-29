"""loadevents.py: retail's probe lines as load events, on synthetic stamps text (no game data)."""
import json
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loadevents as le  # noqa: E402
import loadevents_proof  # noqa: E402


def probes(name, frame=5, kind=None, found=None, n=None):
    """Stamps lines of one lookup of NAME: the search list in order, `= ok` at the entry `found` (index), else all
    failed (n entries, default the whole list)."""
    k = f'/{kind}' if kind else ''
    out = []
    for i, pre in enumerate(le.SEARCH[:n or len(le.SEARCH)]):
        res = 'ok' if found == i else 'failed'
        out.append(f'  1000 @{frame}{k} CreateFileA("{pre}{name}", R, disposition 3) = {res}')
        if res == 'ok':
            break
    return out


def opn(path, frame=5, kind=None, access='R', res='ok'):
    k = f'/{kind}' if kind else ''
    return f'  1000 @{frame}{k} CreateFileA("{path}", {access}, disposition 3) = {res}'


def write_mix(path, entries):
    """A MIX1 archive of {name: bytes} (audiolog._mix_entries' layout)."""
    body, idx, off = b'', [], 16
    for nm, data in entries.items():
        idx.append((0, off + len(body), len(data)))
        body += data
    ho = 16 + len(body)
    head_tab = struct.pack('<I', len(idx)) + b''.join(struct.pack('<III', *e) for e in idx)
    no = ho + len(head_tab)
    names = struct.pack('<I', len(entries)) + b''.join(bytes([len(n) + 1]) + n.encode() + b'\0' for n in entries)
    with open(path, 'wb') as f:
        f.write(b'MIX1' + struct.pack('<II', ho, no) + b'\0' * 4 + body + head_tab + names)


class FakeContent(le.NoContent):
    known = True

    def __init__(self, loose=None, mixes=None):
        self.l, self.m = loose or {}, mixes or {}

    def loose(self, src):
        d = self.l.get(src.lower())
        return (len(d), f'{le.fnv64(d):016x}') if d is not None else None

    def index(self, archive_src):
        return {n.casefold(): (n, 0, len(d)) for n, d in self.m.get(archive_src.lower(), {}).items()}

    def entry(self, archive_src, name):
        for n, d in self.m.get(archive_src.lower(), {}).items():
            if n.casefold() == le.basename(name).casefold():
                return len(d), f'{le.fnv64(d):016x}'
        return None


def run(lines, content=None):
    rep = le.Report()
    out = le.translate_lines([(int(f), k, t) for f, k, t in
                              (le._STAMP.match(l).groups() for l in lines)], content, rep)
    return out, rep


class TestTranslate(unittest.TestCase):
    def test_fnv(self):
        self.assertEqual(f'{le.fnv64(b"a"):016x}', 'af63dc4c8601ec8c')
        self.assertEqual(f'{le.fnv64(b""):016x}', 'cbf29ce484222325')

    def test_src(self):
        self.assertEqual(le.src_of('..\\data\\client\\ini\\x.ini'), 'data:client\\ini\\x.ini')
        self.assertEqual(le.src_of('..\\data\\client\\art\\..\\X.w3d'), 'data:client\\X.w3d')
        self.assertEqual(le.src_of('.\\tutorial.dat'), 'exe:tutorial.dat')
        self.assertEqual(le.src_of('..\\data\\client\\mixfiles\\m.mix'), 'data:client\\mixfiles\\m.mix')
        self.assertEqual(le.src_of('C:\\x\\a.dat'), 'abs:C:\\x\\a.dat')

    def test_absolute_paths_take_their_root(self):
        roots = [('exe', 'C:\\Inst\\release'), ('data', 'C:\\Inst\\Data')]
        self.assertEqual(le.src_of('C:\\inst\\RELEASE\\rfull.txt', roots), 'exe:rfull.txt')
        self.assertEqual(le.src_of('C:/Inst/release/../Data/client/ini/a.ini', roots), 'data:client\\ini\\a.ini')
        self.assertEqual(le.src_of('C:\\Other\\x.txt', roots), 'abs:C:\\Other\\x.txt')
        self.assertEqual(le.src_of('D:\\Any\\Character and Starship Creator\\Avatar4.dat', roots),
                         'creator:Avatar4.dat')
        # in a translation: NAME stays as opened, SRC takes the root; an absolute archive joins its lookup as mix:
        lines = [opn('C:\\Inst\\release\\rfull.txt'), opn('c:\\inst\\data\\common\\x_256.pgm')] + \
            probes('t.dds', n=14) + [opn('C:\\Inst\\Data\\client\\mixfiles\\m.mix'),
                                     opn('C:\\Inst\\Data\\client\\mixfiles\\global.th6')]
        rep = le.Report()
        out = le.translate_lines([(int(f), k, t) for f, k, t in (le._STAMP.match(l).groups() for l in lines)],
                                 None, rep, roots=roots)
        self.assertEqual([t for _, _, t in out], [
            'load: C:\\Inst\\release\\rfull.txt = ok exe:rfull.txt ? ?',
            'load: c:\\inst\\data\\common\\x_256.pgm = ok data:common\\x_256.pgm ? ?',
            'load: t.dds = ok mix:client\\mixfiles\\m.mix ? ?'])
        # each absolute NAME is reported (O-EVT-1), informational: its SRC is the root's all the same
        self.assertEqual((rep.counts['mount'], rep.counts.get('!abs', 0)), (1, 2))
        self.assertEqual([c for _, _, c, _ in rep.anomaly_list], ['!abs', '!abs'])
        self.assertEqual(rep.anomalies(failing=True), {})
        # a client's own lines alike: an absolute NAME under a known root, an abs: SRC, an abs: TARGET
        rep = le.Report()
        le.logged_lines([(3, None, 'load: C:\\Inst\\release\\rfull.txt = ok exe:rfull.txt ? ?'),
                         (4, None, 'load: z.txt = ok abs:C:\\Other\\z.txt ? ?'),
                         (5, None, 'write: abs:C:\\Other\\w.log = ok'),
                         (6, None, 'load: a.ini = ok exe:a.ini ? ?')], rep)
        self.assertEqual([(f, c) for f, _, c, _ in rep.anomaly_list], [(3, '!abs'), (4, '!abs'), (5, '!abs')])

    def test_fold_by_normalised_path(self):
        roots = [('exe', 'C:\\Inst\\release'), ('data', 'C:\\Inst\\Data')]

        def tr(lines):
            rep = le.Report()
            out = le.translate_lines([(int(f), k, t) for f, k, t in (le._STAMP.match(l).groups() for l in lines)],
                                     None, rep, roots=roots)
            return [t for _, _, t in out], rep
        # an exe-folder hit, re-opened as `root.ini` and by its absolute path: one lookup
        out, rep = tr(probes('root.ini', found=0) + [opn('root.ini'), opn('C:\\inst\\RELEASE\\root.ini')])
        self.assertEqual(out, ['load: root.ini = ok exe:root.ini ? ?'])
        self.assertEqual(rep.lines['exe-ok'], 3)
        # a data hit, re-opened through `..` and by its absolute path, another case
        out, rep = tr(probes('a.ini', found=5) + [opn('..\\data\\client\\art\\..\\ini\\A.INI'),
                                                  opn('C:/Inst/Data/client/ini/a.ini')])
        self.assertEqual(out, ['load: a.ini = ok data:client\\ini\\a.ini ? ?'])
        self.assertEqual(rep.lines['loose-ok'], 8)
        # a missing lookup absorbs its last probe spelled absolutely; a mix lookup its archive re-opened absolutely
        last = probes('m.ini')[-1].replace('..\\data', 'C:\\Inst\\Data')
        out, rep = tr(probes('m.ini')[:-1] + [last])
        self.assertEqual((out, rep.anomalies()), (['load: m.ini = missing'], {}))
        arch = '..\\data\\client\\mixfiles\\t.mix'
        out, rep = tr(probes('t.dds', n=14) + [opn(arch), opn('C:\\Inst\\Data\\client\\mixfiles\\T.MIX')])
        self.assertEqual(out, ['load: t.dds = ok mix:client\\mixfiles\\t.mix ? ?'])
        self.assertEqual(rep.lines['mix-ok'], 16)
        # another path does not fold
        out, _ = tr(probes('root.ini', found=0) + [opn('C:\\Inst\\release\\other.ini')])
        self.assertEqual(len(out), 2)

    def test_loose_with_reopens(self):
        ini = le.SEARCH.index('..\\data\\client\\ini\\')
        lines = probes('DAZZLE.INI', found=ini) + [opn('..\\data\\client\\ini\\DAZZLE.INI')] * 3
        c = FakeContent(loose={'data:client\\ini\\dazzle.ini': b'abc'})
        out, rep = run(lines, c)
        self.assertEqual(out, [(5, None, f'load: DAZZLE.INI = ok data:client\\ini\\DAZZLE.INI 3 {le.fnv64(b"abc"):016x}')])
        self.assertEqual(rep.lines['loose-ok'], ini + 1 + 3)

    def test_exe_folder(self):
        out, rep = run(probes('a.ini', found=0), FakeContent(loose={'exe:a.ini': b'x'}))
        self.assertEqual(out[0][2], f'load: a.ini = ok exe:a.ini 1 {le.fnv64(b"x"):016x}')
        self.assertEqual(rep.counts['exe-ok'], 1)

    def test_mix(self):
        lines = probes('ABANIM00-46.w3d', n=14) + [opn('..\\data\\client\\mixfiles\\mixfile_art_13.mix')] * 4
        c = FakeContent(mixes={'mix:client\\mixfiles\\mixfile_art_13.mix': {'abanim00-46.W3D': b'w3d!'}})
        out, rep = run(lines, c)
        self.assertEqual(out, [(5, None, 'load: ABANIM00-46.w3d = ok mix:client\\mixfiles\\mixfile_art_13.mix 4 '
                                         f'{le.fnv64(b"w3d!"):016x}')])
        self.assertEqual(rep.anomalies(), {})

    def test_archive_open_not_after_14_probes(self):
        arch = opn('..\\data\\client\\mixfiles\\mixfile_art_13.mix')
        c = FakeContent(mixes={'mix:client\\mixfiles\\mixfile_art_13.mix': {'y.w3d': b'y'}})
        for n in (15, 13):                      # a full missing series, a partial one: the open is no lookup's
            out, rep = run(probes('y.w3d', n=n) + [arch], c)
            self.assertEqual([t for _, _, t in out], ['load: y.w3d = missing'])
            self.assertEqual(rep.counts['!archive-outside-lookup'], 1)
        # after a finished mix lookup: its own archive again is a re-open, another archive is no lookup's
        other = opn('..\\data\\client\\mixfiles\\mixfile_art_14.mix')
        out, rep = run(probes('y.w3d', n=14) + [arch, opn('..\\DATA\\CLIENT\\MIXFILES\\MIXFILE_ART_13.MIX'), other], c)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0][2].startswith('load: y.w3d = ok mix:client\\mixfiles\\mixfile_art_13.mix 1 '))
        self.assertEqual(rep.lines['mix-ok'], 16)
        self.assertEqual(rep.counts['!archive-outside-lookup'], 1)
        self.assertEqual(rep.counts['!mix-several-archives'], 0)

    def test_mix_entry_missing_reported(self):
        lines = probes('x.w3d', n=14) + [opn('..\\data\\client\\mixfiles\\a.mix')]
        out, rep = run(lines, FakeContent(mixes={'mix:client\\mixfiles\\a.mix': {'y.w3d': b''}}))
        self.assertEqual(out[0][2], 'load: x.w3d = ok mix:client\\mixfiles\\a.mix ? ?')
        self.assertEqual(rep.counts['!mix-entry-none'], 1)

    def test_missing_and_not_a_file(self):
        lines = probes('AMDEFAULTSKEL.ABANIM00-46', frame=7) + probes('next.ini', frame=7, found=5)
        out, rep = run(lines)
        self.assertEqual(out[0], (7, None, 'load: AMDEFAULTSKEL.ABANIM00-46 = missing'))
        self.assertEqual(out[1], (7, None, 'load: next.ini = ok data:client\\ini\\next.ini ? ?'))
        self.assertEqual(rep.counts['missing'], 1)

    def test_relative_name(self):
        out, _ = run(probes('..\\AMTEAR00.w3d'))
        self.assertEqual(out[0][2], 'load: ..\\AMTEAR00.w3d = missing')

    def test_loader_thread_interleaved(self):
        a, b = probes('main.ini', found=5), probes('tex.dds', kind='l', n=14)
        lines = [x for pair in zip(a, b) for x in pair] + b[len(a):] + [opn('..\\data\\client\\mixfiles\\t.mix', kind='l')]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out],
                         ['load: main.ini = ok data:client\\ini\\main.ini ? ?',
                          'load: tex.dds = ok mix:client\\mixfiles\\t.mix ? ?'])
        self.assertEqual(out[1][1], 'l')
        self.assertEqual(rep.counts['mix-ok'], 1)

    def test_mount_not_lost(self):
        lines = [opn('..\\data\\client\\mixfiles\\global.th6', frame=1)] * 2 + probes('input.ini', frame=1) + \
            ['  1000 @1 CreateDevice(adapter 0) = 0', opn('..\\data\\client\\mixfiles\\global.th6', frame=1)]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], ['load: input.ini = missing', 'CreateDevice(adapter 0) = 0'])
        self.assertEqual(rep.counts['mount'], 3)

    def test_writes_and_direct(self):
        lines = [opn('enb_client.log', access='W'), opn('chat.log', access='RW'),
                 opn('..\\data\\client\\output\\login.ini', access='W', res='failed'), opn('tutorial.dat'),
                 opn('C:\\ProgramData\\x\\Avatar4.dat', res='failed'),
                 opn('C:\\ProgramData\\Westwood Studios\\Earth and Beyond\\Character and Starship Creator\\Avatar4.dat'),
                 opn('C:\\Data\\Character and Starship Creator\\Avatar5.dat', access='RW')]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], [
            'write: exe:enb_client.log = ok', 'write: exe:chat.log = ok',
            'write: data:client\\output\\login.ini = failed', 'load: tutorial.dat = ok exe:tutorial.dat ? ?',
            'load: C:\\ProgramData\\x\\Avatar4.dat = missing',
            'load: creator:Avatar4.dat = ok creator:Avatar4.dat ? ?',
            'write: creator:Avatar5.dat = ok'])
        self.assertEqual(rep.counts['direct-ok'] + rep.counts['direct-missing'], 3)
        self.assertEqual(rep.counts['!abs'], 1)             # only the path outside every known root

    def test_exe_hit_reopens(self):
        lines = probes('a.ini', found=0) + [opn('.\\a.ini')] * 2 + [opn('tutorial.dat')] + probes('a.ini', found=0)
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], ['load: a.ini = ok exe:a.ini ? ?',
                                                  'load: tutorial.dat = ok exe:tutorial.dat ? ?',
                                                  'load: a.ini = ok exe:a.ini ? ?'])
        self.assertEqual(rep.lines['exe-ok'], 4)

    def test_write_ends_fold(self):
        path = '..\\data\\client\\output\\login.ini'
        lines = probes('login.ini', found=12) + [opn(path), opn(path, access='W'), opn(path)]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], [
            'load: login.ini = ok data:client\\output\\login.ini ? ?', 'write: data:client\\output\\login.ini = ok',
            'load: ..\\data\\client\\output\\login.ini = ok data:client\\output\\login.ini ? ?'])
        self.assertEqual(rep.lines['loose-ok'], 14)          # the probes and the one re-open before the write
        self.assertEqual(rep.counts['direct-ok'], 1)         # after it: a direct load of its own

    def test_mount_ends_fold(self):
        path = '..\\data\\client\\ini\\a.ini'
        th6 = opn('..\\data\\client\\mixfiles\\global.th6')
        out, rep = run(probes('a.ini', found=5) + [opn(path), th6, opn(path)])
        self.assertEqual([t for _, _, t in out], ['load: a.ini = ok data:client\\ini\\a.ini ? ?',
                                                  'load: ..\\data\\client\\ini\\a.ini = ok data:client\\ini\\a.ini ? ?'])
        self.assertEqual(rep.lines['loose-ok'], 7)
        self.assertEqual((rep.counts['mount'], rep.counts['direct-ok']), (1, 1))

    def test_open_after_fold_is_direct(self):
        """A lookup resolves P, another open, then an open of P: a direct load (the heightfields' .pgm / .pld)."""
        path = '..\\data\\common\\heightfields\\x_256.pgm'
        lines = probes('x_256.pgm', found=10) + [opn('..\\data\\client\\output\\x_256.pld', res='failed'), opn(path)]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], [
            'load: x_256.pgm = ok data:common\\heightfields\\x_256.pgm ? ?',
            'load: ..\\data\\client\\output\\x_256.pld = missing',
            'load: ..\\data\\common\\heightfields\\x_256.pgm = ok data:common\\heightfields\\x_256.pgm ? ?'])
        self.assertEqual(rep.counts['direct-ok'], 1)
        # Gemini's input: another thread's open ends nothing on this one, a non-open line ends no fold; the line
        # stays at the resolution, no anomaly
        out, rep = run(probes('x_256.pgm', found=10) + [opn('tutorial.dat', kind='l'), '  1 @5 note', opn(path)])
        self.assertEqual([t for _, _, t in out], ['load: x_256.pgm = ok data:common\\heightfields\\x_256.pgm ? ?',
                                                  'load: tutorial.dat = ok exe:tutorial.dat ? ?', 'note'])
        self.assertEqual((rep.anomalies(), rep.lines['loose-ok']), ({}, 12))

    def test_fold_frames_later(self):
        """Gemini's input: login.ini resolved at 5, saved after input at 9: one line at 5, no anomaly."""
        path = '..\\data\\client\\output\\login.ini'
        lines = probes('login.ini', found=12) + ['  1 @6 input: replayed key 0x41', '  1 @7 frame 7: mark x',
                                                 opn(path, frame=9), opn(path, frame=9, access='W')]
        out, rep = run(lines)
        self.assertEqual(out, [(5, None, 'load: login.ini = ok data:client\\output\\login.ini ? ?'),
                               (6, None, 'input: replayed key 0x41'), (7, None, 'frame 7: mark x'),
                               (9, None, 'write: data:client\\output\\login.ini = ok')])
        self.assertEqual(rep.anomalies(), {})
        self.assertEqual((rep.counts['spans-frames'], rep.lines['loose-ok']), (0, 14))

    def test_ok_after_walk(self):
        """`= ok` where a missing walk's 15th probe would be: the lookup closes missing, the open is direct."""
        last = probes('q.ini')[-1].replace('= failed', '= ok')
        out, rep = run(probes('q.ini', n=14) + [last])
        self.assertEqual([t for _, _, t in out], ['load: q.ini = missing',
                                                  'load: ..\\data\\client\\output\\q.ini = ok data:client\\output\\q.ini ? ?'])
        self.assertEqual((rep.counts['!ok-after-walk'], rep.counts['missing'], rep.counts['direct-ok']), (1, 1, 1))

    def test_probe_order(self):
        lines = probes('a.ini', n=3)
        lines[1], lines[2] = lines[2], lines[1]
        out, rep = run(lines + probes('a.ini')[3:])
        self.assertEqual([t for _, _, t in out], ['load: a.ini = missing'])
        self.assertEqual(rep.counts['!probe-order'], 2)

    def test_existence_check_after_full_series(self):
        lines = probes('player1_options.ini') + [opn('..\\data\\client\\output\\player1_options.ini', res='failed'),
                                                 opn('..\\data\\client\\output\\player1_options.ini', access='W')]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], [
            'load: player1_options.ini = missing', 'load: ..\\data\\client\\output\\player1_options.ini = missing',
            'write: data:client\\output\\player1_options.ini = ok'])

    def test_partial_and_spans_reported(self):
        lines = probes('a.dds', n=3) + ['  1 @5 x'] + probes('c.dds', n=4) + \
            [l.replace('@5', '@6') for l in probes('c.dds')[4:]]
        out, rep = run(lines)
        self.assertEqual(rep.counts['!missing-partial'], 1)
        self.assertEqual(rep.counts['spans-frames'], 1)
        self.assertEqual(out[0][2], 'load: a.dds = missing')
        self.assertEqual(out[1][2], 'x')
        self.assertEqual(out[2][:2], (6, None))         # the frame it resolves at, not its first probe's
        self.assertEqual(rep.examples['spans-frames'], ['c.dds @5-6'])

    def test_passthrough_order(self):
        lines = ['  1 @2 hello'] + probes('a.ini', frame=2, n=2) + ['  1 @2 world'] + probes('a.ini', frame=2)[2:]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], ['hello', 'world', 'load: a.ini = missing'])   # at its last probe
        self.assertEqual(rep.counts['!gap'], 1)


class TestCompare(unittest.TestCase):
    def test_compare(self):
        a = [(5, None, 'load: A.ini = ok data:client\\ini\\A.ini 3 00'), (5, None, 'x'), (6, 't', 'load: r = missing')]
        b = [(5, None, 'load: a.INI = ok exe:a.ini 3 00'), (9, 't', 'load: r = missing')]
        self.assertEqual(le.compare(a, b), [])
        self.assertEqual(len(le.compare(a, b, src=True)), 1)
        c = [(6, None, 'load: a.ini = ok exe:a.ini 3 00')]
        self.assertEqual([f for f, _, _ in le.compare(a, c)], [None, 5, 6])

    def test_src_with_spaces(self):
        line = 'load: C:\\P D\\Character and Starship Creator\\Avatar4.dat = ok creator:My Avatar4.dat 12 00ab'
        self.assertEqual(le.parse_event(line)['src'], 'creator:My Avatar4.dat')
        self.assertEqual(le.event_key(line, src=True),            # --src alone: no writable SIZE / HASH
                         ('load', 'creator:avatar4.dat', 'ok', None, None, 'creator:my avatar4.dat'))
        self.assertEqual(le.event_key(line, src=True, writable_content=True),
                         ('load', 'creator:avatar4.dat', 'ok', '12', '00ab', 'creator:my avatar4.dat'))
        self.assertEqual(le.event_key('load: x = ok abs:C:\\a b\\x.dat 1 00')[3:], ('1', '00'))

    def test_writable_roots_and_abs(self):
        a = [(5, None, 'load: o.ini = ok data:client\\output\\o.ini 3 aa'), (5, None, 'load: z = ok abs:C:\\x\\z 1 0'),
             (5, None, 'write: abs:C:\\x\\w.log = ok')]
        b = [(5, None, 'load: o.ini = ok data:client\\output\\o.ini 9 bb'), (5, None, 'load: z = ok abs:D:\\y\\Z 1 0'),
             (5, None, 'write: abs:D:\\w.LOG = ok')]
        self.assertEqual(le.compare(a, b), [])
        # writable SIZE / HASH: never when either side is derived, with --src too; only both logged and --src
        for origins in (('derived', 'derived'), ('logged', 'derived'), ('derived', 'logged')):
            self.assertEqual(le.compare(a, b, src=True, origins=origins), [])
        self.assertEqual(le.compare(a, b, origins=('logged', 'logged')), [])
        d = le.compare(a, b, src=True, origins=('logged', 'logged'))
        self.assertEqual(len(d), 1)
        self.assertEqual([k[1] for k in d[0][1]], ['o.ini'])

    def test_event_key(self):
        self.assertEqual(le.event_key('load: X = missing'), ('load', 'x', 'missing', None, None))
        self.assertEqual(le.event_key('write: exe:Chat.log = ok'), ('write', 'exe:chat.log', 'ok'))
        self.assertIsNone(le.event_key('CreateFileA("x", R, disposition 3) = ok'))


class TestLogged(unittest.TestCase):
    def test_logged_lines(self):
        lines = ['  1 @5 load: a.ini = ok data:client\\ini\\a.ini ? ?'] + probes('a.ini', found=5) + ['  1 @5 hi']
        parsed = [(int(f), k, t) for f, k, t in (le._STAMP.match(l).groups() for l in lines)]
        rep = le.Report()
        keep = le.translate_lines(parsed, None, rep)
        self.assertEqual([t for _, _, t in keep], ['load: a.ini = ok data:client\\ini\\a.ini ? ?'] * 2 + ['hi'])
        self.assertEqual(rep.counts['logged'], 1)
        self.assertEqual(rep.anomalies(), {})
        drop = le.translate_lines(parsed, None, None, logged='drop')
        own = le.logged_lines(parsed)
        self.assertEqual(le.compare(own, drop), [])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, le.STAMPS)
            with open(p, 'w') as f:
                f.write('\n'.join(lines) + '\n')
            self.assertEqual(le.main(['compare', '--logged-vs-translated', d, '--no-content']), 0)
            self.assertEqual(le.main(['compare', '--logged-vs-translated', d, '--no-content', '--src']), 0)
            # binding (b): a run that logs load lines contributes them; its CreateFileA lines are not derived
            self.assertEqual(le.events_of(d, use='auto'), (own, 'logged'))
            with open(p, 'w') as f:
                f.write('\n'.join(lines[1:]) + '\n')
            self.assertEqual(le.events_of(d, use='auto'),                           # binding (a): derived
                             (le.translate_lines(parsed[1:], None, None, logged='drop'), 'derived'))


class TestContent(unittest.TestCase):
    def test_real_files(self):
        with tempfile.TemporaryDirectory() as d:
            exe, data = os.path.join(d, 'release'), os.path.join(d, 'Data')
            os.makedirs(os.path.join(data, 'client', 'mixfiles'))
            os.makedirs(os.path.join(data, 'client', 'ini'))
            os.makedirs(exe)
            with open(os.path.join(data, 'client', 'ini', 'a.ini'), 'wb') as f:
                f.write(b'hello')
            write_mix(os.path.join(data, 'client', 'mixfiles', 'm.mix'),
                      {'zero.w3d': b'', 'One.w3d': b'1111', 'two.dds': b'22'})   # zero shares One's offset
            with open(os.path.join(d, 'cache.json'), 'w') as f:
                json.dump({'stale|key': '0'}, f)                                # an old, unversioned cache
            c = le.Content(exe, data, cache=os.path.join(d, 'cache.json'))
            lines = probes('a.ini', found=5) + probes('ONE.W3D', n=14) + [opn('..\\data\\client\\mixfiles\\m.mix')]
            out, rep = run(lines, c)
            self.assertEqual([t for _, _, t in out], [
                f'load: a.ini = ok data:client\\ini\\a.ini 5 {le.fnv64(b"hello"):016x}',
                f'load: ONE.W3D = ok mix:client\\mixfiles\\m.mix 4 {le.fnv64(b"1111"):016x}'])
            self.assertEqual(c.find('two.DDS'), ['mix:client\\mixfiles\\m.mix'])
            self.assertEqual(c.entry('mix:client\\mixfiles\\m.mix', 'zero.w3d'), (0, f'{le.fnv64(b""):016x}'))
            self.assertEqual(c.entry('mix:client\\mixfiles\\m.mix', 'one.w3d'), (4, f'{le.fnv64(b"1111"):016x}'))
            self.assertNotIn('stale|key', c.cache)
            c.save()
            self.assertTrue(os.path.isfile(os.path.join(d, 'cache.json')))



class TestLive(unittest.TestCase):
    """Translator(live=True) and Live: each load / write line given at the line that makes it final, the same lines
    and frames as the batch translation."""

    def lines(self):
        return ([opn('..\\data\\client\\mixfiles\\global.th6', frame=1)]
                + probes('a.ini', frame=2, found=5) + [opn('..\\data\\client\\ini\\a.ini', frame=3)]
                + probes('t.dds', frame=4, kind='l', n=14)
                + probes('m.w3d', frame=4)                                  # the main thread's walk, missing
                + [opn('..\\data\\client\\mixfiles\\m.mix', frame=5, kind='l'),
                   opn('..\\data\\client\\mixfiles\\m.mix', frame=5, kind='l')]
                + [opn('..\\data\\client\\output\\p_options.ini', frame=6, access='W')]
                + probes('x.ini', frame=7, n=3)                             # a partial walk: closed by the next open
                + [opn('tutorial.dat', frame=8, res='failed')])

    def test_live_lines_at_resolution(self):
        parsed = [(int(f), k, t) for f, k, t in (le._STAMP.match(l).groups() for l in self.lines())]
        t = le.Translator(live=True)
        at = []                                     # (index of the line that made it final, frame, line)
        for i, (f, k, text) in enumerate(parsed):
            for fr, kind, line in t.feed(f, k, text):
                at.append((i, fr, line))
        at += [(len(parsed), fr, line) for fr, _, line in t.finish()]
        batch = [(f, x) for f, _, x in le.translate_lines(parsed, None, None, 'drop') if le.parse_event(x)]
        self.assertEqual([(f, x) for _, f, x in at], batch)
        first = {line: i for i, _, line in reversed(at)}
        self.assertEqual(first['load: a.ini = ok data:client\\ini\\a.ini ? ?'], 1 + 5)         # its `= ok` probe
        self.assertEqual(first['load: m.w3d = missing'], 1 + 6 + 1 + 14 + 14)                    # its 15th probe
        self.assertEqual(first['load: t.dds = ok mix:client\\mixfiles\\m.mix ? ?'], 1 + 6 + 1 + 14 + 15)
        self.assertEqual(first['write: data:client\\output\\p_options.ini = ok'], 1 + 6 + 1 + 14 + 15 + 2)
        self.assertEqual(first['load: x.ini = missing'], len(parsed) - 1)    # given when tutorial.dat ends it
        self.assertEqual(first['load: tutorial.dat = missing'], len(parsed) - 1)

    def test_live_binding(self):
        live = le.Live()
        out = []
        for f, k, text in [(int(f), k, t) for f, k, t in (le._STAMP.match(l).groups() for l in probes('a.ini', found=5))]:
            out += live.feed(f, k, text)
        self.assertEqual([x for _, _, x in out], ['load: a.ini = ok data:client\\ini\\a.ini ? ?'])
        # a client's own line is not derived from and does not switch the binding: the caller decides (e2e.Events)
        self.assertEqual(live.feed(5, 't', 'load: x.mp3 = ok data:x.mp3 1 0123456789abcdef'), [])
        self.assertEqual(live.binding, 'derived')
        live.to_logged(5, 'load: a.ini = ok data:client\\ini\\a.ini 1 0123456789abcdef')
        self.assertEqual((live.binding, live.logged_at[0]), ('logged', 5))
        later = [(int(f), k, t) for f, k, t in (le._STAMP.match(l).groups() for l in probes('b.ini', found=5))]
        self.assertEqual([x for f, k, t in later for x in live.feed(f, k, t)], [])
        self.assertIn('binding (b)', live.summary())

    def test_live_summary_counts_each_lookup_once(self):
        """the summary counts a lookup or open once, not its tags (spans-frames, !abs, ...) beside it"""
        for lines in (probes('a.ini', frame=1, found=3)[:2] + probes('a.ini', frame=2, found=3)[2:],   # spans frames
                      [opn('C:\\other\\cfg.ini', frame=2)]):                                         # !abs, direct
            live = le.Live()
            for f, k, text in [(int(f), k, t) for f, k, t in (le._STAMP.match(l).groups() for l in lines)]:
                live.feed(f, k, text)
            live.translator.finish()
            self.assertIn(': 1 lookups, opens and writes', live.summary(), lines)

    def test_live_bounded_and_summary(self):
        """live: no line or lookup kept (bounded memory); the summary reports a failing anomaly apart from `!abs`"""
        live = le.Live()
        lines = (probes('x.ini', frame=1, n=3) + [opn('C:\\other\\cfg.ini', frame=2)]   # !missing-partial, !abs
                 + probes('a.ini', frame=3, found=5))
        for f, k, text in [(int(f), k, t) for f, k, t in (le._STAMP.match(l).groups() for l in lines)]:
            live.feed(f, k, text)
        self.assertEqual((live.translator.out, live.report.lookups), ([], []))
        self.assertEqual([(f, c) for f, _, c, _ in live.report.anomaly_list], [(1, '!missing-partial'), (2, '!abs')])
        text = live.summary()
        self.assertIn("ANOMALIES {'!missing-partial': 1}", text)
        self.assertIn("reported {'!abs': 1}", text)
        self.assertNotIn("'!abs': 1} (lookups", text)


class ProofTest(unittest.TestCase):
    def test_a_64_bit_run_is_no_32_bit_transitional_run(self):
        for kind, want in (('next-transitional-6de744a8', True), ('next-transitional-x64-6de744a8', False),
                           ('client-exact-6de744a8', False)):
            for sep in '/\\':
                path = sep.join(('runs', kind, 'pc-1024x768', 'default', 'r1'))
                self.assertEqual(bool(loadevents_proof.TRANSITIONAL_RUN.search(path)), want, path)


if __name__ == '__main__':
    unittest.main()
