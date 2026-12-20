"""Load events from retail's file probes: the event log's CreateFileA lines as one line per file-factory lookup.

    python tools/harness/loadevents.py translate RUN|STAMPS [--loads] [--logged keep|drop] [--data DIR] [--exe DIR]
                                                            [--no-content]
    python tools/harness/loadevents.py compare A B [--src] [--use auto|logged|translated] [--data DIR] ...
    python tools/harness/loadevents.py compare --logged-vs-translated RUN [--src] [--data DIR] ...

RUN is a run folder holding d3d8shot_stamps.log, STAMPS the file itself (C-EVT-1: `%10lu @F[/k] TEXT`).

The grammar (provisional, for contract 1.2; docs/determinism-census.md "Load events from retail's probes"):

    load: NAME = ok SRC SIZE HASH
    load: NAME = missing
    write: TAG:PATH = ok|failed

A load line is logged only for a lookup that walks the search list: one line per lookup of retail's file factory,
which probes its search list (SEARCH) in order. The first probe is always `.\\NAME` (the exe folder), so NAME is the
text after that `.\\`, the string the game passed; every further probe must be the next entry + NAME (a probe of NAME
out of that order is joined and reported, `!probe-order`). The lookup ends at the first `= ok` probe (a loose file,
SRC `exe:PATH` or `data:PATH`), at the archive opens that follow exactly 14 failed probes (SRC `mix:ARCHIVE`: the
entry is NAME's basename looked up case-insensitively in that archive's index; the 15th probe, the last
`client\\output`, comes only when no archive has the name), or, all 15 failed, `= missing`.

Folds (contract 1.2 section 9.1, the Folds row): a request, a lookup or a direct open, folds into the thread's last
lookup, and gets no line of its own, when it re-requests the name or opens the path that lookup just resolved
`= ok`, with no other file request or open on that thread in between. Only an `= ok` resolution starts a fold;
names and paths match case-insensitively. Paths (folds and probes alike) match normalised as SRC is: relative to the
exe folder (`.\\X` and `X` are one path), `..` and slashes resolved, case-insensitive, an absolute path under a known
root reduced to it. Any other file request or open on the thread ends the fold, also one that
logs no line: a `.th6` open (a mount, no event) and a write (W or RW) end it too. Under this binding (probe lines)
the derivation applies the rule as "until any other open on the thread": the further opens of a found loose file
(retail's ini readers open it 3 to 5 times in all), `.\\NAME` again after an exe-folder hit, and a mix lookup's
archive again (3 to 5 opens) fold; once any other open has come, an open of that path is a direct load of its own.
An archive open that does not follow exactly 14 failed probes, or a finished mix lookup's opens of another archive,
is no lookup's: a `.th6` (a texture-header cache, the start-up `global.th6`) is a mount, left out and counted; a
`.mix` is reported (`!archive-outside-lookup`).

SRC and TAG: paths are normalised (`art\\..\\X` is `X`) and relative to the exe folder (`exe:`), the data root
`..\\data` (`data:`) or the Character and Starship Creator's folder (`creator:NAME`, wherever the host puts it);
an absolute path under the run's exe folder or data root (its instance's release and Data, run_roots) takes
that root's tag with the path relative to it (`C:\\...\\release\\rfull.txt` is `exe:rfull.txt`; an archive under the
data root is an archive like `..\\data\\client\\mixfiles\\X.mix`): SRC does not depend on how the caller spelled
the path, NAME stays the string as opened (and, absolute, is reported: `!abs`, O-EVT-1). `abs:` is the fallback for
anything else and is always reported (`!abs`). SIZE is decimal bytes, HASH FNV-1a 64 over
the resource's whole content, 16 lowercase hex, computed offline from the game data (machine.py client_data: Data
and release), never from the run: `?` `?` when the content is not there (and with --no-content). A write is one per
open with W or RW access.

Other opens are no factory lookup and are reported, never dropped silently:
  mount       see above;
  direct      any other R open that is neither a probe nor a fold of the current lookup nor a `.\\` probe
              (`tutorial.dat`, the Creator's Avatar<N>.dat, the heightfields' .pgm / .pld, the options writer's
              existence check of `..\\data\\client\\output\\X` after a full series; also an open of a path an
              earlier lookup resolved, once its fold has ended): a lookup of its own, NAME the path as opened
              (`creator:NAME` for the Creator's files: no absolute host path in a NAME).
Every open on a thread (a mount, a write, a direct open, an unparsed CreateFile line) ends that thread's fold.
Lines that are not CreateFileA pass through unchanged, per thread kind (the stamp's /k: the loader thread's probes
interleave with the main thread's). A load line takes the frame and the place in the log of its resolution: the
walk's last probe or its (first) archive open, where a client logs it. Folds never move it: a re-open that comes
frames later (`login.ini` saved after input) leaves the line at the resolution frame. Non-open lines (`input:`,
`frame N: mark`, draws-stable) never end a fold; only another open or file request does. Inside the walk, before
resolution, a non-open line is reported if the walk continues after it (`!gap`), and a walk across a frame point is
reported (`spans-frames`, first and last frame). An `= ok` open where a missing walk's 15th probe would be
(`client\\output\\NAME` after 14 failed probes and no archive open; impossible in retail) is not absorbed: the
lookup closes missing and the open is a direct load (`!ok-after-walk`). A client's own logged `load:` / `write:`
lines (EnB-Next's) pass through (`--logged keep`, the default) or are left out (`drop`); translate() returns [(frame, kind, line)], the Report says what each CreateFileA line became.

compare: per frame (a real-time kind's lines at no frame), the multiset of each load's (NAME, ok or missing, SIZE,
HASH) and each write's (TARGET, ok or failed), casefolded. Across clients (the default) a writable root's load
(`data:client\\output\\...`, `creator:`) is (NAME, ok or missing) only: what the run wrote is not the data's;
an `abs:` SRC or TARGET, and an absolute NAME, count by their last component. --src (within one client) adds SRC;
a writable root's SIZE and HASH are compared only with --src when both sides are logged events (binding (b)), never
when either side is derived (binding (a), and --logged-vs-translated). --use picks what a run contributes: its
translated probes (`translated`), its own logged lines (`logged`), or `auto`, by its binding: a run whose event log
holds any `load: ` or `write: ` line is binding (b), its logged lines are used and its CreateFileA lines neither
compared nor derived; any other run is translated (contract 1.2 appendix A, O-EVT-3). The exit status
is 1 when a frame differs or a run has an anomaly (a `!` class), but `!abs` (INFO_ANOMALIES): every `abs:` SRC or
TARGET and every absolute NAME (under a known root too), derived or logged, is reported and compared by its last
component (O-EVT-1).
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
CACHE_VERSION = 2                               # 2: the key holds the entry's size (0-byte entries share offsets)
STAMPS = 'd3d8shot_stamps.log'

# retail's search list (the probes of a missing name, in order; three output entries)
SEARCH = ('.\\', '..\\data\\client\\art\\', '..\\data\\client\\avatar\\', '..\\data\\client\\Font\\',
          '..\\data\\client\\htmldocs\\', '..\\data\\client\\ini\\', '..\\data\\client\\movie\\',
          '..\\data\\client\\sound\\', '..\\data\\client\\sound\\talktree\\eng\\', '..\\data\\common\\',
          '..\\data\\common\\heightfields\\', '..\\data\\client\\', '..\\data\\client\\output\\',
          '..\\data\\client\\output\\', '..\\data\\client\\output\\')
MIX_PROBES = len(SEARCH) - 1                    # the probes before a lookup's archive opens
DATA_ROOT = '..\\data\\'
CREATOR = '\\character and starship creator\\'
WRITABLE = ('data:client\\output\\', 'creator:')
REALTIME = ('t',)
# `!` classes reported at every occurrence that do not by themselves fail a comparison: an `abs:` SRC or TARGET, or an
# absolute NAME (a direct open of a file named on the command line, under a known root or not), is compared by its last
# component (contract 1.2 O-EVT-1: "such a NAME, an `abs:` SRC and an `abs:` TARGET ... every such occurrence is
# reported")
INFO_ANOMALIES = ('!abs',)
INFO = ('mount', 'direct-ok', 'direct-missing', 'spans-frames', 'writable-content-unknown', 'logged')

_STAMP = re.compile(r'^\s*\d+ @(\d+)(?:/([a-z]))? (.*)$')
_OPEN = re.compile(r'^CreateFileA\("([^"]*)", (R|W|RW), disposition (\d+)\) = (ok|failed)$')
_LOAD = re.compile(r'^load: (.*?) = (?:ok (.+) (\S+) (\S+)|missing)$')
_WRITE = re.compile(r'^write: (.*) = (ok|failed)$')


def fnv64(data, x=0xcbf29ce484222325):
    for b in data:
        x = ((x ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return x


def src_of(path, roots=()):
    """A path as the game opened it (relative to the exe folder, or absolute) as SRC: creator:, exe:, data: or abs:,
    normalised. roots: [(tag, host folder)] of the run (`exe`, `data`): an absolute path under one of them takes its
    tag and the path relative to it (case-insensitive, after normalising `..` and slashes), so SRC does not depend on
    how the caller spelled the path; `abs:` only for a path outside every known root."""
    path = path.replace('/', '\\')
    i = path.lower().find(CREATOR)
    if i >= 0:
        return 'creator:' + ntpath.normpath(path[i + len(CREATOR):])
    if ntpath.isabs(path):
        p = ntpath.normpath(path)
        for tag, root in sorted(roots, key=lambda r: -len(r[1])):
            r = ntpath.normpath(root).rstrip('\\') + '\\'
            if p.lower().startswith(r.lower()):
                return f'{tag}:{p[len(r):]}'
        return 'abs:' + p
    p = ntpath.normpath(path)
    if p.lower().startswith(DATA_ROOT):
        return 'data:' + p[len(DATA_ROOT):]
    return 'exe:' + p


def is_archive(src, mix_only=False):
    """Is SRC an archive of the data root's client\\mixfiles (a .mix, or a .th6 unless mix_only)?"""
    low = src.lower()
    if not low.startswith('data:client\\mixfiles\\') or '\\' in low[len('data:client\\mixfiles\\'):]:
        return False
    return low.endswith('.mix') or (not mix_only and low.endswith('.th6'))


def run_roots(run, content=None):
    """[(tag, host folder)] of a run: its instance's release and Data (e2e.log's `instance NAME`, under machine.py
    client_data's inst), and the content's exe and data folders."""
    roots = []
    d = run if os.path.isdir(run) else os.path.dirname(run)
    try:
        with open(os.path.join(d, 'e2e.log'), encoding='utf-8', errors='replace') as f:
            m = re.search(r'\binstance ([^\s:,]+)', f.read(1 << 16))
        if m:
            if HERE not in sys.path:
                sys.path.insert(0, HERE)
            import machine
            inst = os.path.join(machine.get('client_data'), 'inst', m.group(1))
            roots += [('exe', os.path.join(inst, 'release')), ('data', os.path.join(inst, 'Data'))]
    except (OSError, ImportError, KeyError, SystemExit):
        pass
    if content is not None and getattr(content, 'exe_dir', None):
        roots.append(('exe', content.exe_dir))
    if content is not None and getattr(content, 'data_root', None):
        roots.append(('data', content.data_root))
    return roots


def writable(src):
    return (src or '').lower().startswith(WRITABLE)


def basename(name):
    return ntpath.basename(name.replace('/', '\\'))


def parse_event(text):
    """{'ev': 'load', name, ok, src, size, hash} / {'ev': 'write', target, ok} of a load / write line, or None."""
    m = _LOAD.match(text)
    if m:
        name, src, size, h = m.groups()
        return {'ev': 'load', 'name': name, 'ok': src is not None, 'src': src, 'size': size, 'hash': h}
    m = _WRITE.match(text)
    if m:
        return {'ev': 'write', 'target': m.group(1), 'ok': m.group(2) == 'ok'}
    return None


class Content:
    """The resources' content, from the game data: loose files under the exe folder's tree, archive entries."""
    known = True

    def __init__(self, exe_dir=None, data_root=None, cache=CACHE):
        self.exe_dir, self.data_root, self.cache_path = exe_dir, data_root, cache
        self._index = {}
        self.cache = {}
        try:
            d = {}
            if cache:
                with open(cache, encoding='utf-8') as f:
                    d = json.load(f)
            if d.get('version') == CACHE_VERSION:
                self.cache = d['hashes']
        except (OSError, ValueError, KeyError, AttributeError):
            pass
        self.dirty = False

    def _file(self, src):
        """The host path of a SRC (exe:, data: or mix:), or None: creator: and abs: are not the game data."""
        kind, _, rel = src.partition(':')
        base = {'exe': self.exe_dir, 'data': self.data_root, 'mix': self.data_root}.get(kind)
        return os.path.join(base, rel) if base else None

    def _hash(self, path, off=None, size=None):
        st = os.stat(path)
        key = f'{os.path.normcase(os.path.abspath(path))}|{st.st_size}|{st.st_mtime_ns}|{off}|{size}'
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
                if HERE not in sys.path:
                    sys.path.insert(0, HERE)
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
                json.dump({'version': CACHE_VERSION, 'hashes': self.cache}, f)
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
    __slots__ = ('name', 'frame', 'last_frame', 'kind', 'pos', 'last_pos', 'probes', 'loose', 'reopens', 'archives',
                 'gap', 'full', 'given')

    def __init__(self, name, frame, kind, pos):
        self.name, self.frame, self.last_frame, self.kind, self.pos = name, frame, frame, kind, pos
        self.last_pos = pos                     # its last line: where it resolves, the load line's frame and place
        self.probes, self.loose, self.reopens, self.archives = 0, None, 0, []
        self.gap = None                         # another line of its kind came inside the walk
        self.full = False                       # closed missing by `!ok-after-walk`
        self.given = False                      # its load line is out (Translator.give)


class Report:
    """What every CreateFileA line became: counts by class, examples, anomalies (`!`, never silent)."""

    def __init__(self):
        self.counts = collections.Counter()     # class -> lookups (or lines, for mount / write)
        self.lines = collections.Counter()      # class -> CreateFileA lines it covers
        self.examples = collections.defaultdict(list)
        self.lookups = []                       # (Lookup, class, line)
        self.anomaly_list = []                  # (frame, kind, class, example) of every `!` occurrence

    def add(self, cls, n_lines, example=None, at=None):
        """at: (frame, kind) of the occurrence, kept for a `!` class (compare_files reports them per scenario)."""
        self.counts[cls] += 1
        self.lines[cls] += n_lines
        if example is not None and len(self.examples[cls]) < 5:
            self.examples[cls].append(example)
        if cls.startswith('!'):
            frame, kind = at if at is not None else (None, None)
            self.anomaly_list.append((frame, kind, cls, example))

    def merge(self, other):
        for k, v in other.counts.items():
            self.counts[k] += v
            self.lines[k] += other.lines[k]
        for k, v in other.examples.items():
            self.examples[k] += v[:5 - len(self.examples[k])]

    def anomalies(self, failing=False):
        """{`!` class: count}; failing: only the classes that fail a comparison (not INFO_ANOMALIES)."""
        return {k: v for k, v in self.counts.items() if k.startswith('!') and not (failing and k in INFO_ANOMALIES)}

    def text(self):
        out = ['class                       lookups  lines']
        for k in sorted(self.counts):
            out.append(f'{k:<26} {self.counts[k]:8} {self.lines[k]:6}')
        for k in sorted(self.examples):
            if k.startswith('!') or k in INFO:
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


class Translator:
    """The derivation of binding (a), one line at a time (module doc). feed() each [(frame, kind, text)] line in
    order, then finish(). Batch (live False): finish() returns every line, the CreateFileA lines replaced, in the
    log's order (translate_lines). Live (live True, e2e's `proxy` source as it is read): feed() returns the load and
    write lines that became final with that line, at once: a lookup's line when it resolves (its `= ok` probe, its
    first archive open, its fifteenth failed probe), a write or direct open's at the open; folds after it change
    nothing in it. A lookup that never resolves (`!missing-partial`) is given when another open ends it. Live, only
    derived lines are returned (other lines, a client's own load lines included, are the caller's), and the Report
    counts a lookup's lines up to its resolution (its folds not)."""

    def __init__(self, content=None, report=None, logged='keep', roots=(), live=False):
        self.content = content or NoContent()
        self.report = report if report is not None else Report()
        self.logged, self.roots, self.live = logged, roots, live
        self.probe_cache = {}
        self.out = []                           # batch: (pos, frame, kind, text) of every line
        self.new = []                           # live: the derived lines final since the last feed
        self.cur = {}                           # kind -> open Lookup
        self.pos = 0

    def src_of(self, path):
        return src_of(path, self.roots)

    def path_key(self, path):
        """A path compared for folds and probes: its SRC (relative to the exe folder, `..` and slashes resolved, an
        absolute path under a known root reduced to it), casefolded: `.\\X`, `X` and `C:\\...\\release\\X` alike."""
        return self.src_of(path).casefold()

    def probe_keys(self, s):
        """The path keys of NAME's probes, SEARCH order; entry 0 (`.\\NAME`, which starts a lookup) never matches."""
        k = self.probe_cache.get(s.name)
        if k is None:
            k = self.probe_cache[s.name] = [None] + [self.path_key(e + s.name) for e in SEARCH[1:]]
            if len(self.probe_cache) > 4096:
                self.probe_cache.clear()
                self.probe_cache[s.name] = k
        return k

    def _put(self, pos, frame, kind, text, derived=True):
        """A line out: batch, kept for finish(); live, a derived line returned by the next feed() and nothing kept
        (the memory of a long session's derivation stays bounded: e2e keeps its own window of events)."""
        if not self.live:
            self.out.append((pos, frame, kind, text))
        elif derived:
            self.new.append((frame, kind, text))

    @staticmethod
    def size_hash(r):
        return f'{r[0]} {r[1]}' if r else '? ?'

    def unknown(self, line, src, at):
        if self.content.known:
            self.report.add('writable-content-unknown' if writable(src) else '!content-unknown', 0, line, at)

    def give(self, s):
        """The lookup's load line, put out once: at its resolution when live, else when it closes."""
        if s.given:
            return
        s.given = True
        content, report = self.content, self.report
        n = s.probes + s.reopens + len(s.archives)
        at = (s.last_frame, s.kind)
        if s.loose:
            src = self.src_of(s.loose)
            r = content.loose(src)
            line = f'load: {s.name} = ok {src} {self.size_hash(r)}'
            cls = 'exe-ok' if src.startswith('exe:') else 'loose-ok'
            if r is None:
                self.unknown(line, src, at)
        elif s.archives:
            first = {}
            for a in s.archives:                # case-insensitively, the first spelling
                first.setdefault(self.src_of(a).lower(), self.src_of(a))
            srcs = list(first.values())
            have = [a for a in srcs if basename(s.name).casefold() in content.index('mix:' + a[5:])]
            cls = 'mix-ok'
            arch = have[0] if len(have) == 1 else srcs[0]
            if len(have) != 1 and content.known:
                report.add('!mix-entry-none' if not have else '!mix-entry-several', 0, f'{s.name} in {srcs} @{s.frame}',
                           at)
            msrc = 'mix:' + arch[5:]
            line = f'load: {s.name} = ok {msrc} {self.size_hash(content.entry(msrc, s.name))}'
            if len(srcs) > 1:
                report.add('!mix-several-archives', 0, f'{s.name}: {srcs}', at)
        else:
            line = f'load: {s.name} = missing'
            cls = 'missing' if s.probes == len(SEARCH) or s.full else '!missing-partial'
        if s.last_frame != s.frame:
            report.add('spans-frames', 0, f'{s.name} @{s.frame}-{s.last_frame}')
        report.add(cls, n, line, at)
        if not self.live:                       # live: not kept (bounded memory; the Report's counts are)
            report.lookups.append((s, cls, line))
        self._put(s.last_pos, s.last_frame, s.kind, line)

    def close(self, kind):
        s = self.cur.pop(kind, None)
        if s is not None:
            self.give(s)

    def resolved_now(self, s):
        """Live: the lookup has just resolved (found, or its walk complete): its line is final."""
        if self.live:
            self.give(s)

    def direct(self, pos, frame, kind, path, ok):
        """A direct open: a lookup of its own, NAME the path as opened (the Creator's: creator:NAME)."""
        src = self.src_of(path)
        name = src if src.startswith('creator:') else path
        if ok:
            r = self.content.loose(src)
            line = f'load: {name} = ok {src} {self.size_hash(r)}'
            if r is None:
                self.unknown(line, src, (frame, kind))
        else:
            line = f'load: {name} = missing'
        if src.startswith('abs:') or ntpath.isabs(name):
            self.report.add('!abs', 0, line, (frame, kind))
        self.report.add('direct-ok' if ok else 'direct-missing', 1, line)
        self._put(pos, frame, kind, line)

    @staticmethod
    def resolved(s):
        return s.loose is not None or bool(s.archives)

    def joined(self, s, frame, pos):
        """A line of the walk itself (a probe, the resolving open): the lookup's line moves to it. After resolution
        (s.loose or s.archives set) folds call nothing: they never move the line, set gap or spans-frames."""
        s.last_frame, s.last_pos = frame, pos
        if s.gap is not None:
            self.report.add('!gap', 0, f'{s.name} @{s.frame}: continued after {s.gap!r}', (frame, s.kind))
            s.gap = None

    def feed(self, frame, kind, text):
        """One line of the log, in order. Live: the derived lines it made final, [(frame, kind, line)]."""
        pos = self.pos
        self.pos += 1
        self._feed(pos, frame, kind, text)
        if not self.live:
            return []
        new, self.new = self.new, []
        return new

    def _feed(self, pos, frame, kind, text):
        report, cur = self.report, self.cur
        m = _OPEN.match(text)
        if not m:
            if text.startswith('CreateFile'):
                report.add('!unparsed', 1, text, (frame, kind))
                self.close(kind)                # an open all the same: it ends a fold
            if parse_event(text) is not None:
                report.add('logged', 0, text)
                if self.logged == 'drop':
                    return
            elif kind in cur and cur[kind].gap is None and not self.resolved(cur[kind]):
                cur[kind].gap = text            # a walk interrupted (a resolved lookup's fold ignores other lines)
            self._put(pos, frame, kind, text, derived=False)
            return
        path, access, _, res = m.groups()
        ok = res == 'ok'
        s = cur.get(kind)
        if 'W' in access:
            self.close(kind)
            src = self.src_of(path)
            line = f'write: {src} = {res}'
            self._put(pos, frame, kind, line)
            report.add('write', 1, line)
            if src.startswith('abs:'):
                report.add('!abs', 0, line, (frame, kind))
            return
        key = self.path_key(path)
        # a fold: the path the lookup resolved `= ok`, again (before the `.\` rule: an exe-folder hit's re-open)
        if s is not None and ok and s.loose is not None and key == self.path_key(s.loose):
            s.reopens += 1                      # a fold: the line stays at the resolution
            return
        if s is not None and ok and s.archives and key == self.path_key(s.archives[-1]):
            s.archives.append(path)             # a fold: the line stays at the first archive open
            return
        if path.startswith('.\\'):
            self.close(kind)
            s = cur[kind] = Lookup(path[2:], frame, kind, pos)
            s.probes = 1
            if ok:
                s.loose = path
                self.resolved_now(s)
            return
        if (s is not None and s.loose is None and not s.archives and s.probes < len(SEARCH)
                and key in self.probe_keys(s)):
            if ok and s.probes == len(SEARCH) - 1:
                # `= ok` where a missing walk's 15th probe would be: impossible in retail (client\output is probed,
                # and would have been found, at 12). Not absorbed: the lookup closes missing, the open is direct.
                report.add('!ok-after-walk', 0, f'{s.name} @{frame}: {path} = ok', (frame, kind))
                s.full = True
                self.close(kind)
                self.direct(pos, frame, kind, path, ok)
                return
            if key != self.probe_keys(s)[s.probes]:
                report.add('!probe-order', 0, f'{s.name} @{frame}: probe {s.probes} is {path}', (frame, kind))
            s.probes += 1
            self.joined(s, frame, pos)
            if ok:
                s.loose = path
                self.resolved_now(s)
            elif s.probes == len(SEARCH):
                self.resolved_now(s)            # the walk is complete: missing
            return
        if (s is not None and ok and s.loose is None and not s.archives and s.probes == MIX_PROBES
                and is_archive(self.src_of(path), mix_only=True)):
            s.archives.append(path)
            self.joined(s, frame, pos)
            self.resolved_now(s)
            return
        self.close(kind)
        if is_archive(self.src_of(path)):
            if is_archive(self.src_of(path), mix_only=True):
                report.add('!archive-outside-lookup', 1, f'@{frame} {path} = {res}', (frame, kind))
            else:
                report.add('mount', 1, f'@{frame} {path} = {res}')
            return
        self.direct(pos, frame, kind, path, ok)

    def finish(self):
        """Close every open lookup. Batch: every line, the CreateFileA lines replaced, [(frame, kind, text)] in the
        log's order. Live: the derived lines that became final in closing."""
        for kind in list(self.cur):
            self.close(kind)
        self.content.save()
        if self.live:
            new, self.new = self.new, []
            return new
        self.out.sort(key=lambda t: t[0])
        return [(f, k, t) for _, f, k, t in self.out]


def translate_lines(lines, content=None, report=None, logged='keep', roots=()):
    """[(frame, kind, text)] with the CreateFileA lines replaced by load and write lines (module doc). logged:
    'keep' passes a client's own load / write lines through, 'drop' leaves them out (both counted)."""
    t = Translator(content, report, logged, roots)
    for frame, kind, text in lines:
        t.feed(frame, kind, text)
    return t.finish()


class Live:
    """e2e's derivation as the `proxy` source's lines come (contract 1.2 appendix C, 5): feed() each line (its
    frame, its thread kind, its text without the stamp) and get the load and write lines that became final with it
    (Translator live), until the caller takes the run as binding (b) (to_logged(): e2e.Events decides it, once, at
    the client's first frame-thread `load: ` / `write: ` line; a real-time thread's (`@N/t`) never decides it, its
    frame varying run to run; appendix A, "File events (interim declaration)"). From there on its CreateFileA lines
    are neither derived nor matched as load events (O-EVT-3); lines derived before it stay. A client's own load /
    write lines fed before the switch are left out (counted `logged`), never derived from nor a gap in a walk. No
    game data is read: SIZE and HASH are `? ?` (a scenario pattern matches NAME, the result and SRC).

    Order: the lines come in the order each became final, the batch translation's in the order of the line each is
    put at. The two differ only where a lookup never resolves (`!missing-partial`, given when another open of its
    kind ends it) while another thread kind's line is final in between: both are anomalies, reported; none in the
    91 runs of the store (loadevents_proof.py f)."""

    def __init__(self, roots=()):
        self.report = Report()
        self.translator = Translator(NoContent(), self.report, 'drop', roots, live=True)
        self.binding = 'derived'
        self.logged_at = None                   # (frame, line) of the switch to binding (b)

    def to_logged(self, frame=None, line=None):
        """The run is binding (b) from here on (the caller's decision): nothing more is derived."""
        if self.binding != 'logged':
            self.binding, self.logged_at = 'logged', (frame, line)

    def feed(self, frame, kind, text):
        if self.binding == 'logged':
            return []
        return self.translator.feed(frame, kind, text)

    def summary(self):
        """One line for e2e.log: the binding, what was derived, any anomaly (never silent): the failing ones apart
        from `!abs` (INFO_ANOMALIES: reported, compared by the last component, O-EVT-1)."""
        rep = self.report
        # the classes that cover lines (a lookup, an open, a write): not the tags added beside one (spans-frames,
        # !abs, !gap, !probe-order, !ok-after-walk, !content-unknown, ...), which would count it twice, nor `logged`
        n = sum(v for k, v in rep.counts.items() if rep.lines[k] > 0 and k != 'logged')
        how = (f'the client logs its own (binding (b)) from frame {self.logged_at[0]}; derived before it'
               if self.binding == 'logged' else 'derived from the CreateFileA lines (binding (a))')
        bad = rep.anomalies(failing=True)
        info = {k: v for k, v in rep.anomalies().items() if k in INFO_ANOMALIES}
        return (f'load events: {how}: {n} lookups, opens and writes'
                + (f'; ANOMALIES {dict(sorted(bad.items()))} (lookups the derivation could not follow; without --det the '
                   f'log has no thread kinds, so the loader\'s probes interleave with the main thread\'s)' if bad else '')
                + (f'; reported {dict(sorted(info.items()))} (absolute paths, compared by their last component)'
                   if info else ''))


def stamps_path(run):
    return os.path.join(run, STAMPS) if os.path.isdir(run) else run


def translate(stamps, content=None, report=None, logged='keep', roots=None):
    """The translated event log of a stamps file (or run folder): [(frame, kind, line)]. roots default: run_roots."""
    roots = run_roots(stamps, content) if roots is None else roots
    return translate_lines(read_stamps(stamps_path(stamps)), content, report, logged, roots)


def abs_event(text):
    """Is a load / write line one with an `abs:` SRC or TARGET, or an absolute NAME (even under a known root, SRC
    `exe:` or `data:`)? O-EVT-1: compared by its last component, every occurrence reported (the translation's `!abs`)."""
    e = parse_event(text)
    if e is None:
        return False
    if e['ev'] == 'write':
        return e['target'].startswith('abs:')
    return (e['src'] or '').startswith('abs:') or ntpath.isabs(e['name'])


def logged_lines(lines, report=None):
    """A client's own view: its logged load / write lines and every other line, its CreateFileA lines left out.
    Each `abs:` occurrence among its lines is reported (`!abs`, O-EVT-1)."""
    out = []
    for f, k, t in lines:
        if _OPEN.match(t):
            if report is not None:
                report.add('probe-line-left-out', 1)
            continue
        if report is not None and abs_event(t):
            report.add('!abs', 0, t, (f, k))
        out.append((f, k, t))
    return out


def binding(lines):
    """'logged' (binding (b)) when the event log holds any `load: ` or `write: ` line, else 'derived' (binding (a))
    (contract 1.2 appendix A, "File events (interim declaration)", and O-EVT-3)."""
    return 'logged' if any(parse_event(t) is not None for _, _, t in lines) else 'derived'


def events_of(stamps, content=None, report=None, use='auto'):
    """(events, origin): what a run contributes to a comparison and where its events come from. use 'logged': its
    own load / write lines (origin 'logged'); 'translated': its CreateFileA lines derived, its own lines left out
    (origin 'derived'); 'auto': by its binding: logged when it logs any load / write line (its CreateFileA lines then
    neither compared nor derived), translated otherwise."""
    lines = read_stamps(stamps_path(stamps))
    if use == 'auto':
        use = 'logged' if binding(lines) == 'logged' else 'translated'
    if use == 'logged':
        return logged_lines(lines, report), 'logged'
    return translate_lines(lines, content, report, 'drop', run_roots(stamps, content)), 'derived'


def _norm_name(name):
    """A NAME or path compared across hosts: a creator: / abs: path by its tagged / last component."""
    src = src_of(name) if ntpath.isabs(name) else None
    if src and src.startswith('creator:'):
        return src.casefold()
    if src:
        return 'abs:' + basename(name).casefold()
    return name.casefold()


def _norm_src(src):
    if src and src.startswith('abs:'):
        return 'abs:' + basename(src[4:]).casefold()
    return (src or '').casefold()


def event_key(text, src=False, writable_content=False):
    """The compared tuple of a load or write line, or None for any other line (module doc: compare). src adds SRC
    (and nothing else); a writable root's SIZE and HASH are compared only with writable_content, which compare() sets
    only with src when both sides' events are logged (binding (b)): derived events hash the game data's copy, not
    what the run read (section 9.1, Writable roots)."""
    e = parse_event(text)
    if e is None:
        return None
    if e['ev'] == 'write':
        return ('write', _norm_src(e['target']), 'ok' if e['ok'] else 'failed')
    t = ('load', _norm_name(e['name']), 'ok' if e['ok'] else 'missing')
    content = e['ok'] and (writable_content or not writable(e['src']))
    t += (e['size'], e['hash']) if content else (None, None)
    return t + (_norm_src(e['src']),) if src else t


def per_frame(events, src=False, writable_content=False):
    """{frame (None for a real-time kind): Counter of event_key}."""
    out = collections.defaultdict(collections.Counter)
    for frame, kind, text in events:
        k = event_key(text, src, writable_content)
        if k is not None:
            out[None if kind in REALTIME else frame][k] += 1
    return out


def compare(a, b, src=False, origins=('derived', 'derived')):
    """[(frame, only in a, only in b)] of two event logs, the frames that differ. origins: each side's ('logged' or
    'derived'); writable roots' SIZE and HASH count only with src and both logged."""
    wc = src and tuple(origins) == ('logged', 'logged')
    fa, fb = per_frame(a, src, wc), per_frame(b, src, wc)
    diffs = []
    for f in sorted(set(fa) | set(fb), key=lambda x: -1 if x is None else x):
        x, y = fa.get(f, collections.Counter()), fb.get(f, collections.Counter())
        if x != y:
            diffs.append((f, x - y, y - x))
    return diffs


_PROBE_OWN = re.compile(r'^CreateFileA\("[^"]*stubs\.log"', re.I)
_SCENARIO = re.compile(r'^\d\d:\d\d:\d\d scenario (\S+)')
_RESULT = re.compile(r'^\d\d:\d\d:\d\d result: (\{.*\})\s*$')
# e2e.log's notes that name a frame the schedule fixed (an input's target, a wait's anchor, a quiet, a shot's frame, a
# frame pilot's mark or pose): the same in every run of a deterministic session, unlike '(client at N)'
_STEP_FRAME = re.compile(r'^\d\d:\d\d:\d\d   (?:frames (\d+)-|anchor frame (\d+)|quiet at frame (\d+)|'
                         r'shot \S+ at frame (\d+)|(?:marked at|pose:) .*\(frame (\d+)\)$)')
LFS_HEAD = b'version https://git-lfs.github.com/spec/v1'


def is_lfs_pointer(path):
    """Is the file a Git LFS pointer (an unpulled store file), not the file? (baseline.is_lfs_pointer's test)"""
    try:
        with open(path, 'rb') as f:
            return f.read(len(LFS_HEAD)) == LFS_HEAD
    except OSError:
        return False


def scenario_starts(folder):
    """[(first frame, scenario)] of a session's e2e.log, in its order. A scenario's first frame is its result line's
    frame_start (e2e: the schedule's frame when the scenario began, max(anchor, end): the next scenario's begins where
    this one's frame_end is, the same in every run of a deterministic session); a scenario without one (no result
    line: its client died; or a run without the frame schedule) starts at the first frame its steps fixed (an input's
    frames, an anchor, a quiet, a shot, a frame pilot's mark or pose), the session's first scenario at 0 (its includes
    come first). A scenario with neither is left out. [] without e2e.log."""
    order, starts, step = [], {}, {}
    cur = None
    try:
        with open(os.path.join(folder, 'e2e.log'), encoding='utf-8', errors='replace') as f:
            for line in f:
                m = _SCENARIO.match(line)
                if m:
                    cur = m.group(1)
                    if cur not in order:
                        order.append(cur)
                    if len(order) == 1:
                        step.setdefault(cur, 0)
                    continue
                m = _RESULT.match(line)
                if m:
                    try:
                        r = json.loads(m.group(1))
                    except ValueError:
                        r = {}
                    if r.get('name') and r.get('frame_start') is not None:
                        starts[r['name']] = int(r['frame_start'])
                    continue
                m = _STEP_FRAME.match(line) if cur else None
                if m and cur not in step:
                    step[cur] = int(next(g for g in m.groups() if g))
    except OSError:
        return []
    out = []
    for n in order:
        f = starts.get(n, step.get(n))
        if f is not None:
            out.append((f, n))
    return out


class RunFiles:
    """One session's file layers for the comparisons (baseline.py compare-runs and verify --exact, disccmp.py G2a):
    its binding, its load events (events_of 'auto': logged for binding (b), derived for (a)), its probe lines per
    frame (the CreateFileA lines; a real-time kind's apart, not compared), its Report (the `!` anomalies, each with its
    frame) and its scenarios' first frames (scenario_starts: its e2e.log). The opens of the stub log (stubs.log) are
    the harness's, not the client's (C-EVT-1; e2e._OWN_OPEN): left out of the probes and the events alike."""

    def __init__(self, stamps, content=None):
        self.path = stamps_path(stamps)
        lines = [x for x in read_stamps(self.path) if not _PROBE_OWN.match(x[2])]
        self.report = Report()
        self.binding = binding(lines)
        if self.binding == 'logged':
            self.events = logged_lines(lines, self.report)
        else:
            self.events = translate_lines(lines, content, self.report, 'drop', run_roots(stamps, content))
        self.origin = self.binding
        self.n_events = sum(1 for _, _, t in self.events if event_key(t) is not None)
        self.probes = collections.defaultdict(collections.Counter)
        self.probes_realtime = collections.Counter()
        for f, k, t in lines:
            if t.startswith('CreateFile'):
                (self.probes_realtime if k in REALTIME else self.probes[f])[t] += 1
        self.marks = scenario_starts(os.path.dirname(self.path))     # [(first frame, scenario)]
        self._per = {}

    def per_frame(self, src, writable_content):
        key = (src, writable_content)
        if key not in self._per:
            self._per[key] = per_frame(self.events, src, writable_content)
        return self._per[key]

    def frames_of(self, scenario):
        """(first frame, end frame or None, first in the session) of SCENARIO, from its first frame to the next
        scenario's (scenario_starts). None: the whole session (no scenario named, a session of one, or none of its
        frames known)."""
        names = [n for _, n in self.marks]
        if scenario is None or scenario not in names or len(names) < 2:
            return None
        i = names.index(scenario)
        end = self.marks[i + 1][0] if i + 1 < len(self.marks) else None
        return self.marks[i][0], end, i == 0

    def anomalies(self, scenario=None):
        """[(frame, class, example)] of the report's `!` occurrences inside SCENARIO's frames (a real-time kind's
        with the session's first scenario, as per_frame's frame-less bucket)."""
        rng = self.frames_of(scenario)
        return [(f, c, e) for f, k, c, e in self.report.anomaly_list
                if _in_frames(None if k in REALTIME else f, rng)]


_RUN_FILES = {}


def _stat_key(path):
    try:
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def run_files(stamps, content=None):
    """RunFiles of a stamps file or run folder, read once per process for one stamps file, e2e.log (its scenarios,
    its instance's roots) and content (its kind and folders: SIZE / HASH and the roots come from it)."""
    path = os.path.abspath(stamps_path(stamps))
    cid = (type(content).__name__, getattr(content, 'known', None), getattr(content, 'exe_dir', None),
           getattr(content, 'data_root', None))
    key = (path, _stat_key(path), _stat_key(os.path.join(os.path.dirname(path), 'e2e.log')), cid)
    if key not in _RUN_FILES:
        _RUN_FILES[key] = RunFiles(path, content)
    return _RUN_FILES[key]


def sessions(paths, content=None, names=('first', 'second')):
    """(RunFiles of each, problem) of two sessions' stamps files, problem None when their file layers can be compared,
    else (state, text): 'diff' when one side has no stamps file (a layer one run has and the other lacks, like a shot
    or audio missing in one run) or a stamps file is a Git LFS pointer (run git lfs pull); 'nothing' (NOTHING COMPARED,
    never SAME: C-DCL-4) when neither run has one, or a session holds no file event at all (an empty stamps file, a
    client that logged none): a layer with nothing in it compares equal to anything empty, vacuously. The RunFiles are
    None where a problem keeps them unread."""
    missing = [n for p, n in zip(paths, names) if not p or not os.path.isfile(p)]
    if len(missing) == len(paths):
        return None, ('nothing', f'no {STAMPS} in either run')
    if missing:
        return None, ('diff', f'{STAMPS} missing in the {missing[0]} run')
    lfs = [n for p, n in zip(paths, names) if is_lfs_pointer(p)]
    if lfs:
        return None, ('diff', f'{STAMPS} of the {" and ".join(lfs)} run is a Git LFS pointer, not the file: run git '
                              'lfs pull')
    runs = [run_files(p, content) for p in paths]
    empty = [n for r, n in zip(runs, names) if not r.n_events]
    if empty:
        return runs, ('nothing', f'no file event in the {" and ".join(empty)} run\'s session')
    return runs, None


def _in_frames(f, rng):
    """Is frame F (None: the frame-less, real-time bucket) inside a scenario's range (frames_of; None: all)?"""
    if rng is None:
        return True
    start, end, first = rng
    return first if f is None else f >= start and (end is None or f < end)


def _in_range(per, rng):
    """The frames of a per-frame dict inside a scenario's range; the frame-less (real-time) bucket goes with the
    session's first scenario."""
    return {f: c for f, c in per.items() if _in_frames(f, rng)}


def _diff(x, y):
    out = []
    for f in sorted(set(x) | set(y), key=lambda v: -1 if v is None else v):
        a, b = x.get(f, collections.Counter()), y.get(f, collections.Counter())
        if a != b:
            out.append((f, a - b, b - a))
    return out


def _after(per, cut):
    """The frames of a per-frame dict after CUT (None: all); the frame-less (real-time) bucket always stays."""
    return per if cut is None else {f: c for f, c in per.items() if f is None or f > cut}


def _after_anomalies(an, cut):
    return an if cut is None else [x for x in an if x[0] is None or x[0] > cut]


def compare_files(a, b, scenario=None, src=False, cut=None):
    """The file layers of two sessions (RunFiles) over SCENARIO's frames (None: the whole session), contract 1.2
    section 13.5. 'load': the load events per frame (O-EVT-1; src: SRC too, O-EVT-2, within one client): {'diffs':
    [(frame, only a, only b)], 'events': (n a, n b), 'src', 'origins', 'anomalies': ([(frame, class, example)] of a,
    of b), 'failing': the anomalies of a failing class (all but INFO_ANOMALIES: they make the layer differ, as
    `loadevents.py compare` exits 1), 'abs': the `!abs` ones (each reported, O-EVT-1)}. 'probes': for two binding (a)
    sessions, their CreateFileA lines per frame (stricter: retail's search order), {'diffs', 'lines': (n a, n b),
    'realtime'}; otherwise {'not_compared': why} (O-EVT-3: a binding (b) client's probe lines are neither compared nor
    derived).
    CUT: (a's frame, b's frame), or None (the default: nothing is left out). With it only the frames after each
    side's cut are compared, load events, probe lines and anomalies alike (verify --exact --split-at); the real-time
    bucket, which has no frame, stays compared. What lies before the cut is pre_differences' list, not judged."""
    wc = src and (a.origin, b.origin) == ('logged', 'logged')
    ca, cb = cut if cut else (None, None)
    la = _after(_in_range(a.per_frame(src, wc), a.frames_of(scenario)), ca)
    lb = _after(_in_range(b.per_frame(src, wc), b.frames_of(scenario)), cb)
    an = (_after_anomalies(a.anomalies(scenario), ca), _after_anomalies(b.anomalies(scenario), cb))
    out = {'load': {'diffs': _diff(la, lb), 'events': (sum(sum(c.values()) for c in la.values()),
                                                         sum(sum(c.values()) for c in lb.values())),
                    'src': src, 'origins': (a.origin, b.origin), 'anomalies': an,
                    'failing': tuple([x for x in s if x[1] not in INFO_ANOMALIES] for s in an),
                    'abs': tuple([x for x in s if x[1] == '!abs'] for s in an)}}
    if (a.binding, b.binding) == ('derived', 'derived'):
        pa = _after(_in_range({f: c for f, c in a.probes.items()}, a.frames_of(scenario)), ca)
        pb = _after(_in_range({f: c for f, c in b.probes.items()}, b.frames_of(scenario)), cb)
        out['probes'] = {'diffs': _diff(pa, pb), 'lines': (sum(sum(c.values()) for c in pa.values()),
                                                            sum(sum(c.values()) for c in pb.values())),
                         'realtime': (sum(a.probes_realtime.values()), sum(b.probes_realtime.values()))}
    else:
        which = ' and '.join(s for s, r in (('first', a), ('second', b)) if r.binding == 'logged')
        out['probes'] = {'not_compared': f'binding (b) in the {which} run: its CreateFileA lines are neither '
                                         'compared nor derived (contract 1.2 O-EVT-3)'}
    return out


def pre_differences(a, b, cut, src=False, names=('first', 'second')):
    """[line] of the file layers' differences BEFORE the cut (verify --exact --split-at): the frames up to and including
    each side's CUT frame (a's, b's) of the whole session, the load events per frame, the probe lines per frame (two
    binding (a) sessions) and the failing anomalies, one line for each element only on one side. Listed, never
    judged. The real-time bucket has no frame: it is compared after the cut (compare_files), not here."""
    ca, cb = cut
    wc = src and (a.origin, b.origin) == ('logged', 'logged')

    def upto(per, c):
        return {f: v for f, v in per.items() if f is not None and f <= c}

    def lines(kind, pa, pb):
        out = []
        for f, x, y in _diff(pa, pb):
            for side, only in ((names[0], x), (names[1], y)):
                for k, n in sorted(only.items(), key=lambda kv: str(kv[0])):
                    out.append(f'{kind} frame {f}: only in the {side} run: {k if isinstance(k, str) else " ".join(map(str, k))}'
                               + (f' (x{n})' if n > 1 else ''))
        return out
    out = lines('load', upto(a.per_frame(src, wc), ca), upto(b.per_frame(src, wc), cb))
    if (a.binding, b.binding) == ('derived', 'derived'):
        out += lines('probe', upto(a.probes, ca), upto(b.probes, cb))
    for name, run, c in ((names[0], a, ca), (names[1], b, cb)):
        for f, k, cls, ex in run.report.anomaly_list:
            if cls not in INFO_ANOMALIES and f is not None and f <= c:
                out.append(f'anomaly frame {f}: in the {name} run: {cls} {ex}')
    return out


def anomaly_texts(load, names=('first', 'second')):
    """(the failing anomalies as difference texts, the `!abs` occurrences as notes, every one) of compare_files'
    'load'."""
    diffs, notes = [], []
    for side, fail, ab in zip(names, load['failing'], load['abs']):
        if fail:
            by = collections.Counter(c for _, c, _ in fail)
            f, c, e = fail[0]
            diffs.append(f'load event anomalies in the {side} run: '
                         + ', '.join(f'{k} {v}' for k, v in sorted(by.items())) + f'; first at frame {f}: {c} {e}')
        for f, c, e in ab:
            notes.append(f'abs: in the {side} run at frame {f} (compared by its last component, O-EVT-1): {e}')
    return diffs, notes


def files_text(res, names=('first', 'second')):
    """(the differences as texts, the notes of what was compared) of compare_files' result."""
    diffs, notes = [], []
    ld = res['load']
    key = 'with SRC' if ld['src'] else 'cross-client key'
    adiffs, anotes = anomaly_texts(ld, names)
    if ld['diffs']:
        f, x, y = ld['diffs'][0]
        diffs.append(f'load events: {len(ld["diffs"])} frame(s) differ ({key}), first {f}: only {names[0]} '
                     f'{sorted(x.elements(), key=str)[:3]}, only {names[1]} {sorted(y.elements(), key=str)[:3]}')
    elif not adiffs:
        notes.append(f'load events equal ({ld["events"][0]}, {key}; {ld["origins"][0]} / {ld["origins"][1]})')
    diffs += adiffs
    notes += anotes
    pr = res['probes']
    if 'not_compared' in pr:
        notes.append(f'probe lines NOT COMPARED ({pr["not_compared"]})')
    elif pr['diffs']:
        f, x, y = pr['diffs'][0]
        diffs.append(f'probe lines: {len(pr["diffs"])} frame(s) differ, first {f}: only {names[0]} '
                     f'{sorted(x.elements())[:2]}, only {names[1]} {sorted(y.elements())[:2]}')
    else:
        notes.append(f'probe lines equal ({pr["lines"][0]})')
    return diffs, notes


def default_content(args):
    if args.no_content:
        return NoContent()
    data, exe = args.data, args.exe
    if not data or not exe:
        if HERE not in sys.path:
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
        p.add_argument('runs', nargs=1 if name == 'translate' else '+')
        p.add_argument('--data', help='the data root (default machine.py client_data\\Data)')
        p.add_argument('--exe', help='the exe folder (default machine.py client_data\\release)')
        p.add_argument('--no-content', action='store_true', help='SIZE and HASH `?`: no game data read')
        if name == 'translate':
            p.add_argument('--loads', action='store_true', help='only the load and write lines')
            p.add_argument('--logged', choices=('keep', 'drop'), default='keep',
                           help="the run's own load / write lines: passed through (default) or left out")
        else:
            p.add_argument('--src', action='store_true', help='compare SRC too (within one client); writable SIZE / HASH only when both sides are logged')
            p.add_argument('--use', choices=('auto', 'logged', 'translated'), default='auto')
            p.add_argument('--logged-vs-translated', action='store_true',
                           help="one RUN: its own logged lines against the translation of its CreateFileA lines")
    args = ap.parse_args(argv)
    content = default_content(args)
    if args.cmd == 'translate':
        rep = Report()
        for frame, kind, text in translate(args.runs[0], content, rep, args.logged):
            if args.loads and event_key(text) is None:
                continue
            print(f'@{frame}{"/" + kind if kind else ""} {text}')
        print(rep.text(), file=sys.stderr)
        return 0
    if args.logged_vs_translated:
        if len(args.runs) != 1:
            ap.error('--logged-vs-translated takes one RUN')
        runs, uses = [args.runs[0]] * 2, ('logged', 'translated')
    else:
        if len(args.runs) != 2:
            ap.error('compare takes two runs A B')
        runs, uses = args.runs, (args.use, args.use)
    reps = [Report(), Report()]
    (a, oa), (b, ob) = (events_of(r, content, rep, u) for r, rep, u in zip(runs, reps, uses))
    bad = False
    for r, rep, u in zip(runs, reps, uses):
        print(f'{r} ({u}):\n{rep.text()}')
        bad |= bool(rep.anomalies(failing=True))
    diffs = compare(a, b, args.src, (oa, ob))
    for f, x, y in diffs:
        print(f'frame {f}: only A {sorted(x.elements(), key=str)} only B {sorted(y.elements(), key=str)}')
    print(f'{len(diffs)} frames differ' if diffs else 'load events equal per frame' + (' (with SRC)' if args.src else ''))
    if bad:
        print('anomalies (! classes but !abs, which is reported only) above')
    return 1 if diffs or bad else 0


if __name__ == '__main__':
    sys.exit(main())
