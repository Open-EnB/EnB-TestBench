"""loadevents.py: retail's probe lines as load events, on synthetic stamps text (no game data)."""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loadevents as le  # noqa: E402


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
        _, rep = run(probes('y.w3d', n=15) + [opn('..\\data\\client\\mixfiles\\mixfile_art_13.mix')], c)
        self.assertEqual(rep.counts['!mix-probes'], 1)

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
                 opn('C:\\ProgramData\\x\\Avatar4.dat', res='failed')]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], [
            'write: exe:enb_client.log = ok', 'write: exe:chat.log = ok',
            'write: data:client\\output\\login.ini = failed', 'load: tutorial.dat = ok exe:tutorial.dat ? ?',
            'load: C:\\ProgramData\\x\\Avatar4.dat = missing'])
        self.assertEqual(rep.counts['direct-ok'] + rep.counts['direct-missing'], 2)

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
        self.assertEqual(rep.counts['!spans-frames'], 1)
        self.assertEqual(out[0][2], 'load: a.dds = missing')
        self.assertEqual(out[1][2], 'x')
        self.assertEqual(out[2][:2], (5, None))

    def test_passthrough_order(self):
        lines = ['  1 @2 hello'] + probes('a.ini', frame=2, n=2) + ['  1 @2 world'] + probes('a.ini', frame=2)[2:]
        out, rep = run(lines)
        self.assertEqual([t for _, _, t in out], ['hello', 'load: a.ini = missing', 'world'])
        self.assertEqual(rep.counts['!gap'], 1)


class TestCompare(unittest.TestCase):
    def test_compare(self):
        a = [(5, None, 'load: A.ini = ok data:client\\ini\\A.ini 3 00'), (5, None, 'x'), (6, 't', 'load: r = missing')]
        b = [(5, None, 'load: a.INI = ok exe:a.ini 3 00'), (9, 't', 'load: r = missing')]
        self.assertEqual(le.compare(a, b), [])
        self.assertEqual(len(le.compare(a, b, src=True)), 1)
        c = [(6, None, 'load: a.ini = ok exe:a.ini 3 00')]
        self.assertEqual([f for f, _, _ in le.compare(a, c)], [None, 5, 6])

    def test_event_key(self):
        self.assertEqual(le.event_key('load: X = missing'), ('load', 'x', 'missing', None, None))
        self.assertEqual(le.event_key('write: exe:Chat.log = ok'), ('write', 'exe:chat.log', 'ok'))
        self.assertIsNone(le.event_key('CreateFileA("x", R, disposition 3) = ok'))


class TestContent(unittest.TestCase):
    def test_real_files(self):
        with tempfile.TemporaryDirectory() as d:
            exe, data = os.path.join(d, 'release'), os.path.join(d, 'Data')
            os.makedirs(os.path.join(data, 'client', 'mixfiles'))
            os.makedirs(os.path.join(data, 'client', 'ini'))
            os.makedirs(exe)
            with open(os.path.join(data, 'client', 'ini', 'a.ini'), 'wb') as f:
                f.write(b'hello')
            write_mix(os.path.join(data, 'client', 'mixfiles', 'm.mix'), {'One.w3d': b'1111', 'two.dds': b'22'})
            c = le.Content(exe, data, cache=os.path.join(d, 'cache.json'))
            lines = probes('a.ini', found=5) + probes('ONE.W3D', n=14) + [opn('..\\data\\client\\mixfiles\\m.mix')]
            out, rep = run(lines, c)
            self.assertEqual([t for _, _, t in out], [
                f'load: a.ini = ok data:client\\ini\\a.ini 5 {le.fnv64(b"hello"):016x}',
                f'load: ONE.W3D = ok mix:client\\mixfiles\\m.mix 4 {le.fnv64(b"1111"):016x}'])
            self.assertEqual(c.find('two.DDS'), ['mix:client\\mixfiles\\m.mix'])
            c.save()
            self.assertTrue(os.path.isfile(os.path.join(d, 'cache.json')))


if __name__ == '__main__':
    unittest.main()
