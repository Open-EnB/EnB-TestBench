"""Load events from retail's file probes: the event log's CreateFileA lines as one line per file-factory lookup.

    python tools/harness/loadevents.py translate RUN|STAMPS [--loads] [--data DIR] [--exe DIR] [--no-content]
    python tools/harness/loadevents.py compare A B [--src] [--data DIR] [--exe DIR] [--no-content]

RUN is a run folder holding d3d8shot_stamps.log, STAMPS the file itself (C-EVT-1: `%10lu @F[/k] TEXT`).

The grammar (provisional, for contract 1.2; docs/determinism-census.md "Load events from retail's probes"):

    load: NAME = ok SRC SIZE HASH
    load: NAME = missing
    write: TAG:PATH = ok|failed

One load line per lookup of retail's file factory, which probes its search list (SEARCH) in order: the first probe is
always `.\\NAME` (the exe folder), so NAME is the text after that `.\\`, the string the game passed. The lookup ends
at the first `= ok` probe (a loose file, SRC `exe:PATH` or `data:PATH`; the open repeats), at the archive opens
that follow the first 14 probes failed (SRC `mix:ARCHIVE`, the entry is NAME's basename looked up case-insensitively
in that archive's index), or, all 15 failed, `= missing` (the last `client\\output` probe comes only when no archive
has the name). SRC paths are normalised (`art\\..\\X`
is `X`) and relative to the exe folder (exe:) or to the data root `..\\data` (data:); a path outside both is `abs:`.
SIZE is decimal bytes, HASH FNV-1a 64 over the resource's whole content, 16 lowercase hex, computed offline from the
game data (machine.py client_data: Data and release): never from the run, so `?` `?` when the content is not there
(and with --no-content). A write is one per open with W or RW access, TAG as SRC's.

Lines that are not CreateFileA pass through unchanged. Lines of one thread kind (the stamp's /k) form their own
lookups: the loader thread's probes interleave with the main thread's. A load line takes the frame of its lookup's
first probe and its place in the log. Two kinds of open are no lookup and are reported, never dropped silently:
  mount    an archive open (`..\\data\\client\\mixfiles\\*.mix|*.th6`) with no failed probe series before it (the
           start-up opens of global.th6): left out of the translated log, counted in the report;
  direct   an R open that is neither a probe of the current lookup nor a `.\\` probe (`tutorial.dat`, the creator's
           Avatar<N>.dat, the options writer's existence check of `..\\data\\client\\output\\X` after a full
           series): translated as a lookup of its own with NAME the path as opened.
translate() returns [(frame, kind, line)]; the Report says what each CreateFileA line became.

compare: per frame (a real-time kind's lines at no frame), the multiset of (NAME casefolded, ok or missing, SIZE,
HASH) of the load lines and (TARGET casefolded, ok or failed) of the write lines; --src adds SRC (within a client:
another client may serve a name from another place).
"""
import argparse
import collections
import json
import ntpath
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
CACHE = os.path.join(REPO, '.work', 'loadevents', 'content.json')
STAMPS = 'd3d8shot_stamps.log'

# retail's search list (the probes of a missing name, in order; three output entries)
SEARCH = ('.\\', '..\\data\\client\\art\\', '..\\data\\client\\avatar\\', '..\\data\\client\\Font\\',
          '..\\data\\client\\htmldocs\\', '..\\data\\client\\ini\\', '..\\data\\client\\movie\\',
          '..\\data\\client\\sound\\', '..\\data\\client\\sound\\talktree\\eng\\', '..\\data\\common\\',
          '..\\data\\common\\heightfields\\', '..\\data\\client\\', '..\\data\\client\\output\\',
          '..\\data\\client\\output\\', '..\\data\\client\\output\\')
_SEARCH_LOW = tuple(sorted({p.lower() for p in SEARCH}, key=len, reverse=True))
DATA_ROOT = '..\\data\\'
REALTIME = ('t',)

_STAMP = re.compile(r'^\s*\d+ @(\d+)(?:/([a-z]))? (.*)$')
_OPEN = re.compile(r'^CreateFileA\("([^"]*)", (R|W|RW), disposition (\d+)\) = (ok|failed)$')
_ARCHIVE = re.compile(r'^\.\.\\data\\client\\mixfiles\\[^\\]+\.(?:mix|th6)$', re.I)
_MIX = re.compile(r'\.mix$', re.I)
_LOAD = re.compile(r'^load: (.*) = (?:(ok) (\S+) (\S+) (\S+)|(missing))$')
_WRITE = re.compile(r'^write: (.*) = (ok|failed)$')


def fnv64(data, x=0xcbf29ce484222325):
    for b in data:
        x = ((x ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return x


def src_of(path):
    """A probed path (relative to the exe folder) as SRC: exe:, data: or abs:, normalised."""
    if ntpath.isabs(path):
        return 'abs:' + ntpath.normpath(path)
    p = ntpath.normpath(path)
    if p.lower().startswith(DATA_ROOT):
        return 'data:' + p[len(DATA_ROOT):]
    return 'exe:' + p


def basename(name):
    return ntpath.basename(name.replace('/', '\\'))


class Content:
    """The resources' content, from the game data: loose files under the exe folder's tree, archive entries."""
    known = True

    def __init__(self, exe_dir=None, data_root=None, cache=CACHE):
        self.exe_dir, self.data_root, self.cache_path = exe_dir, data_root, cache
        self._index = {}
        try:
            self.cache = json.load(open(cache, encoding='utf-8')) if cache else {}
        except (OSError, ValueError):
            self.cache = {}
        self.dirty = False

    def _file(self, src):
        """The host path of a SRC (exe:, data: or mix:), or None: an abs: path is the host's, not the game data's."""
        kind, _, rel = src.partition(':')
        base = {'exe': self.exe_dir, 'data': self.data_root, 'mix': self.data_root}.get(kind)
        return os.path.join(base, rel) if base else None

    def _hash(self, path, off=None, size=None):
        st = os.stat(path)
        key = f'{os.path.normcase(os.path.abspath(path))}|{st.st_size}|{st.st_mtime_ns}|{off}'
        if key not in self.cache:
            x = 0xcbf29ce484222325
            with open(path, 'rb') as f:
                if off is not None:
                    f.seek(off)
                left = st.st_size if size is None else size
                while left > 0:
                    chunk = f.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    x = fnv64(chunk, x)
                    left -= len(chunk)
            self.cache[key], self.dirty = f'{x:016x}', True
        return self.cache[key]

    def loose(self, src):
        """(SIZE, HASH) of a loose file's SRC, or None when it is not in the data."""
        p = self._file(src)
        if not p or not os.path.isfile(p):
            return None
        return os.path.getsize(p), self._hash(p)

    def index(self, archive_src):
        """{entry name casefolded: (name, offset, size)} of a mix: SRC's archive, {} if none; *.th6 has none."""
        if archive_src not in self._index:
            p = self._file(archive_src)
            ents = {}
            if p and os.path.isfile(p):
                from audiolog import _mix_entries
                try:
                    for nm, off, sz in _mix_entries(p):
                        ents.setdefault(nm.casefold(), (nm, off, sz))
                except (OSError, struct.error, IndexError):
                    pass
            self._index[archive_src] = ents
        return self._index[archive_src]

    def entry(self, archive_src, name):
        """(SIZE, HASH) of NAME's entry in the archive (its basename, case-insensitive), or None."""
        e = self.index(archive_src).get(basename(name).casefold())
        if not e:
            return None
        return e[2], self._hash(self._file(archive_src), e[1], e[2])

    def archives(self):
        """mix:SRC of every archive under the data root's client\\mixfiles."""
        d = os.path.join(self.data_root or '', 'client', 'mixfiles')
        if not self.data_root or not os.path.isdir(d):
            return []
        return ['mix:client\\mixfiles\\' + f for f in sorted(os.listdir(d)) if f.lower().endswith('.mix')]

    def find(self, name):
        """Every archive holding NAME's basename."""
        k = basename(name).casefold()
        return [a for a in self.archives() if k in self.index(a)]

    def save(self):
        if self.dirty and self.cache_path:
            os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
            tmp = self.cache_path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.cache, f)
            os.replace(tmp, self.cache_path)
            self.dirty = False


class NoContent:
    """No game data: every SIZE and HASH is `?`."""
    known = False

    def loose(self, src):
        return None

    def entry(self, archive_src, name):
        return None

    def index(self, archive_src):
        return {}

    def save(self):
        pass


class Lookup:
    """One probe series of one thread kind."""
    __slots__ = ('name', 'frame', 'last_frame', 'kind', 'pos', 'probes', 'loose', 'reopens', 'archives', 'gap')

    def __init__(self, name, frame, kind, pos):
        self.name, self.frame, self.last_frame, self.kind, self.pos = name, frame, frame, kind, pos
        self.probes, self.loose, self.reopens, self.archives = 0, None, 0, []
        self.gap = None                         # another line of its kind came after its last open


class Report:
    """What every CreateFileA line became: counts by class, examples, anomalies (never silent)."""

    def __init__(self):
        self.counts = collections.Counter()     # class -> lookups (or lines, for mount / write)
        self.lines = collections.Counter()      # class -> CreateFileA lines it covers
        self.examples = collections.defaultdict(list)
        self.lookups = []                       # (Lookup, class, line)

    def add(self, cls, n_lines, example=None):
        self.counts[cls] += 1
        self.lines[cls] += n_lines
        if example is not None and len(self.examples[cls]) < 5:
            self.examples[cls].append(example)

    def anomalies(self):
        return {k: v for k, v in self.counts.items() if k.startswith('!')}

    def text(self):
        out = ['class                       lookups  lines']
        for k in sorted(self.counts):
            out.append(f'{k:<26} {self.counts[k]:8} {self.lines[k]:6}')
        for k in sorted(self.examples):
            if k.startswith('!') or k in ('mount', 'direct-ok', 'direct-missing'):
                for e in self.examples[k]:
                    out.append(f'  {k}: {e}')
        return '\n'.join(out)


def read_stamps(path):
    """[(frame, kind or None, text)] of a stamps file (unstamped lines get the frame before, kind None)."""
    out, frame = [], 0
    with open(path, encoding='latin1') as f:
        for l in f:
            l = l.rstrip('\r\n')
            m = _STAMP.match(l)
            if m:
                frame = int(m.group(1))
                out.append((frame, m.group(2), m.group(3)))
            elif l:
                out.append((frame, None, l))
    return out


def _probe_of(path, name):
    """Is path a search-list probe of NAME (some SEARCH entry + NAME, case-insensitive)?"""
    low, n = path.lower(), name.lower()
    return low.endswith(n) and low[:len(low) - len(n)] in _SEARCH_LOW


def translate_lines(lines, content=None, report=None):
    """[(frame, kind, text)] with the CreateFileA lines replaced by load and write lines (module doc)."""
    content = content or NoContent()
    report = report if report is not None else Report()
    out = []                                    # (pos, frame, kind, text)
    cur = {}                                    # kind -> open Lookup

    def size_hash(r):
        return f'{r[0]} {r[1]}' if r else '? ?'

    def close(kind):
        s = cur.pop(kind, None)
        if s is None:
            return
        n = s.probes + s.reopens + len(s.archives)
        if s.loose:
            src = src_of(s.loose)
            r = content.loose(src)
            line = f'load: {s.name} = ok {src} {size_hash(r)}'
            cls = 'exe-ok' if src.startswith('exe:') else 'loose-ok'
            if r is None and content.known:
                report.add('!content-unknown', 0, line)
        elif s.archives:
            if s.probes != len(SEARCH) - 1:
                report.add('!mix-probes', 0, f'{s.name} @{s.frame}: {s.probes} probes before the archive')
            srcs = list(dict.fromkeys(src_of(a) for a in s.archives))
            mixes = [a for a in srcs if a.lower().endswith('.mix')]
            have = [a for a in mixes if basename(s.name).casefold() in content.index('mix:' + a[5:])]
            cls = 'mix-ok'
            if len(have) == 1:
                arch = have[0]
            else:
                arch = (mixes or srcs)[0]
                if content.known:
                    report.add('!mix-entry-none' if not have else '!mix-entry-several', 0,
                               f'{s.name} in {srcs} @{s.frame}')
            msrc = 'mix:' + arch[5:]
            line = f'load: {s.name} = ok {msrc} {size_hash(content.entry(msrc, s.name))}'
            if len(set(a.lower() for a in srcs)) > 1:
                report.add('mix-several-archives', 0, f'{s.name}: {srcs}')
        else:
            line = f'load: {s.name} = missing'
            cls = 'missing' if s.probes == len(SEARCH) else '!missing-partial'
        if s.last_frame != s.frame:
            report.add('!spans-frames', 0, f'{s.name} @{s.frame}-{s.last_frame}')
        report.add(cls, n, line)
        report.lookups.append((s, cls, line))
        out.append((s.pos, s.frame, s.kind, line))

    def _gap(s):
        if s.gap is not None:
            report.add('!gap', 0, f'{s.name} @{s.frame}: continued after {s.gap!r}')
            s.gap = None

    for pos, (frame, kind, text) in enumerate(lines):
        m = _OPEN.match(text)
        if not m:
            if text.startswith('CreateFile'):
                report.add('!unparsed', 1, text)
            if kind in cur and cur[kind].gap is None:
                cur[kind].gap = text
            out.append((pos, frame, kind, text))
            continue
        path, access, _, res = m.groups()
        ok = res == 'ok'
        if 'W' in access:
            out.append((pos, frame, kind, f'write: {src_of(path)} = {res}'))
            report.add('write', 1, out[-1][3])
            continue
        s = cur.get(kind)
        if path.startswith('.\\'):
            close(kind)
            s = cur[kind] = Lookup(path[2:], frame, kind, pos)
            s.probes = 1
            if ok:
                s.loose = path
            continue
        if (s is not None and s.loose is None and not s.archives and s.probes < len(SEARCH)
                and _probe_of(path, s.name)):
            s.probes += 1
            s.last_frame = frame
            _gap(s)
            if ok:
                s.loose = path
            continue
        if s is not None and s.loose is not None and ok and path.lower() == s.loose.lower():
            s.reopens += 1
            s.last_frame = frame
            _gap(s)
            continue
        if s is not None and s.loose is None and ok and _ARCHIVE.match(path) and _MIX.search(path):
            s.archives.append(path)
            s.last_frame = frame
            _gap(s)
            continue
        close(kind)
        if _ARCHIVE.match(path):
            report.add('mount', 1, f'@{frame} {path} = {res}')
            continue
        # a direct open: a lookup of its own, NAME the path as opened
        src = src_of(path)
        if ok:
            r = content.loose(src)
            line = f'load: {path} = ok {src} {size_hash(r)}'
            if r is None and content.known:
                report.add('!content-unknown', 0, line)
        else:
            line = f'load: {path} = missing'
        report.add('direct-ok' if ok else 'direct-missing', 1, line)
        out.append((pos, frame, kind, line))
    for kind in list(cur):
        close(kind)
    content.save()
    out.sort(key=lambda t: t[0])
    return [(f, k, t) for _, f, k, t in out]


def stamps_path(run):
    return os.path.join(run, STAMPS) if os.path.isdir(run) else run


def translate(stamps, content=None, report=None):
    """The translated event log of a stamps file (or run folder): [(frame, kind, line)]."""
    return translate_lines(read_stamps(stamps_path(stamps)), content, report)


def event_key(text, src=False):
    """The compared tuple of a load or write line, or None for any other line."""
    m = _LOAD.match(text)
    if m:
        name, ok, s, size, h, missing = m.groups()
        t = ('load', name.casefold(), 'ok' if ok else 'missing', size, h)
        return t + ((s or '').casefold(),) if src else t
    m = _WRITE.match(text)
    if m:
        return ('write', m.group(1).casefold(), m.group(2))
    return None


def per_frame(events, src=False):
    """{frame (None for a real-time kind): Counter of event_key}."""
    out = collections.defaultdict(collections.Counter)
    for frame, kind, text in events:
        k = event_key(text, src)
        if k is not None:
            out[None if kind in REALTIME else frame][k] += 1
    return out


def compare(a, b, src=False):
    """[(frame, only in a, only in b)] of two translated logs, the frames that differ."""
    fa, fb = per_frame(a, src), per_frame(b, src)
    diffs = []
    for f in sorted(set(fa) | set(fb), key=lambda x: -1 if x is None else x):
        x, y = fa.get(f, collections.Counter()), fb.get(f, collections.Counter())
        if x != y:
            diffs.append((f, x - y, y - x))
    return diffs


def default_content(args):
    if args.no_content:
        return NoContent()
    data, exe = args.data, args.exe
    if not data or not exe:
        sys.path.insert(0, HERE)
        import machine
        root = machine.get('client_data')
        data = data or os.path.join(root, 'Data')
        exe = exe or os.path.join(root, 'release')
    return Content(exe, data)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('translate', 'compare'):
        p = sub.add_parser(name)
        p.add_argument('runs', nargs=1 if name == 'translate' else 2)
        p.add_argument('--data', help='the data root (default machine.py client_data\\Data)')
        p.add_argument('--exe', help='the exe folder (default machine.py client_data\\release)')
        p.add_argument('--no-content', action='store_true', help='SIZE and HASH `?`: no game data read')
        if name == 'translate':
            p.add_argument('--loads', action='store_true', help='only the load and write lines')
        else:
            p.add_argument('--src', action='store_true', help='compare SRC too (within one client)')
    args = ap.parse_args(argv)
    content = default_content(args)
    if args.cmd == 'translate':
        rep = Report()
        for frame, kind, text in translate(args.runs[0], content, rep):
            if args.loads and event_key(text) is None:
                continue
            print(f'@{frame}{"/" + kind if kind else ""} {text}')
        print(rep.text(), file=sys.stderr)
        return 0
    reps = [Report(), Report()]
    a, b = (translate(r, content, rep) for r, rep in zip(args.runs, reps))
    for r, rep in zip(args.runs, reps):
        print(f'{r}:\n{rep.text()}')
    diffs = compare(a, b, args.src)
    for f, x, y in diffs:
        print(f'frame {f}: only A {sorted(x.elements())} only B {sorted(y.elements())}')
    print(f'{len(diffs)} frames differ' if diffs else 'load events equal per frame' + (' (with SRC)' if args.src else ''))
    return 1 if diffs else 0


if __name__ == '__main__':
    sys.exit(main())
