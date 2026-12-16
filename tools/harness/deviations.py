"""Declared deviations: where a build says it deliberately differs from retail, so that the exact comparison
(baseline.py verify --exact, compare-runs) reports the difference as declared - never as a plain SAME, never as a mask.

A mask (pktmask.MASKS) says a byte is garbage in both clients. A deviation says one build sends something else on
purpose. Its rules (docs/client-contract.md O-0.6 on):
  1. declared by the build, never by the harness: a native client's contract.json "deviations", or, for a build that
     writes none, its entry in deviations.json (keyed by build kind and exe file name);
  2. only between clients: the declaring build (next-transitional, next-portable) against retail or client-exact.
     Never a build against itself, two runs of one build, client-exact (it must match retail byte for byte) or retail
     against retail. Only the bytes named, and only while the declaring run's bytes are what the rule says it sends;
  3. reported: 'SAME (N declared deviation(s))', counted on the scenario's line and in the totals with the reference;
  4. reviewed like a mask row: adding or changing an entry of deviations.json goes through the same review as
     pktmask.MASKS and cites the client's own record of the deviation.

An entry: {"message": "LOGIN", "opcode": "0x0002", "size": 137 (the payload's wire size), "field": "Name",
"bytes": [68, 65] (the field's offset and length in the payload), "rule": "zeroed_after_nul",
"against": ["retail", "client-exact"], "reference": "<the client's record>"}. Only messages the client sends
('received' by the server). Rules, each a statement of what the declaring build sends:
  zeroed_after_nul  a string field: zeros after its first NUL. The text and the NUL are compared.
  zeroed            the named bytes are zero."""
import json
import os
import re
from typing import NamedTuple

import pktmask

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(HERE, 'deviations.json')
CONTRACT = 'contract.json'
RULES = ('zeroed_after_nul', 'zeroed')
DECLARING = ('next-transitional', 'next-portable')      # never retail, never client-exact
AGAINST = ('retail', 'client-exact')
KEYS = ('message', 'opcode', 'size', 'field', 'bytes', 'rule', 'against', 'reference')
MARK = '~~'                                             # a declared byte, in both payloads (a mask's is pktmask.MARK)


class Entry(NamedTuple):
    message: str
    opcode: int
    size: int
    field: str
    offset: int
    length: int
    rule: str
    against: tuple
    reference: str
    source: str                 # 'contract.json' or 'deviations.json'


class Build(NamedTuple):
    """What one run's build is and what it declares."""
    kind: str = None            # 'retail', 'client-exact', 'next-transitional', 'next-portable'; None: not known
    exe: str = None             # the exe's file name, lower case
    entries: tuple = ()
    problems: tuple = ()        # text: declarations refused (their differences stay DIFF)


def entry(raw, source):
    """One declaration -> Entry; ValueError says why it is refused."""
    if not isinstance(raw, dict):
        raise ValueError('not an object')
    missing = [k for k in KEYS if k not in raw]
    unknown = [k for k in raw if k not in KEYS]
    if missing or unknown:
        raise ValueError(', '.join([f'no "{k}"' for k in missing] + [f'unknown key "{k}"' for k in unknown]))
    for k in ('message', 'field', 'reference'):
        if not isinstance(raw[k], str) or not raw[k].strip():
            raise ValueError(f'"{k}" must be a text')
    op = raw['opcode']
    if isinstance(op, str) and re.fullmatch(r'0x[0-9a-fA-F]{1,4}', op):
        op = int(op, 16)
    size, span = raw['size'], raw['bytes']
    if type(op) is not int or type(size) is not int:
        raise ValueError('"opcode" must be "0x...." and "size" a number')
    if not (isinstance(span, list) and len(span) == 2 and all(type(v) is int for v in span)
            and span[0] >= 0 and span[1] > 0 and span[0] + span[1] <= size):
        raise ValueError(f'"bytes" must be [offset, length] inside the message\'s {size} bytes')
    if raw['rule'] not in RULES:
        raise ValueError(f'unknown rule {raw["rule"]!r}')
    against = raw['against']
    if not (isinstance(against, list) and against and all(a in AGAINST for a in against)):
        raise ValueError(f'"against" must list some of {", ".join(AGAINST)}')
    return Entry(raw['message'], op, size, raw['field'], span[0], span[1], raw['rule'], tuple(against),
                 raw['reference'], source)


def entries(raws, source):
    """(the accepted entries, [why each other one is refused])."""
    if not isinstance(raws, list):
        return (), (f'{source}: "deviations" is not a list',)
    good, bad = [], []
    for i, raw in enumerate(raws):
        try:
            good.append(entry(raw, source))
        except ValueError as e:
            bad.append(f'{source}: entry {i + 1} refused: {e}')
    return tuple(good), tuple(bad)


def table(kind, exe, path=None):
    """deviations.json's entries for a build of KIND whose exe file is EXE -> (entries, problems)."""
    path = path or TABLE
    if not os.path.isfile(path):
        return (), ()
    with open(path, encoding='utf-8') as f:
        rows = json.load(f)['builds']
    raws = [d for row in rows if row['kind'] == kind and row['exe'].lower() == exe for d in row['deviations']]
    return entries(raws, os.path.basename(path))


_EXE = re.compile(r' session of \d+: .*; exe (.+?), instance ')
_TAG = re.compile(r' pid \d+, client pid \d+.*, window tag (\S+)')


def _session(folder):
    """(exe file name, window tag) of a session folder's e2e.log, or None without a session line."""
    path = os.path.join(folder, 'e2e.log')
    if not os.path.isfile(path):
        return None
    exe = tag = None
    with open(path, encoding='utf-8', errors='replace') as f:
        for i, line in enumerate(f):
            m = _EXE.search(line)
            if m:
                exe = re.split(r'[\\/]+', m.group(1))[-1].lower()
            m = _TAG.search(line)
            if m:
                tag = m.group(1)
            if (exe and tag) or i > 100:
                break
    return (exe, tag) if exe else None


def _kind(exe, tag):
    """The build's kind from the exe's name and the window tag e2e logged (clientrun.window_tag)."""
    if exe == 'client-exact.exe':
        return 'client-exact'
    if tag in ('retail-net7', 'retail-ea'):
        return 'retail' if exe == 'client.exe' else None
    return tag if tag in DECLARING else None


def run_build(dirs, table_path=None):
    """The Build of an e2e run's session folders. Its contract.json, when it writes one, is what it declares (none in
    it: nothing); else deviations.json's entry for its kind and exe. A run whose sessions are not one build has no
    kind and declares nothing."""
    sessions = {s for s in (_session(d) for d in dirs) if s}
    contracts, problems = [], []
    for d in dirs:
        path = os.path.join(d, CONTRACT)
        if os.path.isfile(path):
            try:
                with open(path, encoding='utf-8') as f:
                    c = json.load(f)
                contracts.append((c.get('client'), c.get('deviations', [])))
            except (OSError, ValueError, AttributeError) as e:
                problems.append(f'{CONTRACT}: unreadable ({e})')
                contracts.append((None, []))
    if len(sessions) > 1:
        return Build(problems=tuple(problems))
    exe, tag = next(iter(sessions), (None, None))
    kind = _kind(exe, tag)
    if any(c != contracts[0] for c in contracts):
        return Build(kind, exe, (), tuple(problems) + (f'{CONTRACT}: the sessions\' declarations differ',))
    if contracts:
        client, raws = contracts[0]
        if kind is None and tag is None and client in DECLARING:     # an exe the harness does not know by its path
            kind = client
        good, bad = entries(raws, CONTRACT)
        if kind not in DECLARING:
            bad += (f'{CONTRACT}: a {kind or "build of unknown kind"} run declares nothing',) if raws else ()
            good = ()
        return Build(kind, exe, good, tuple(problems) + bad)
    good, bad = table(kind, exe, table_path) if kind in DECLARING else ((), ())
    return Build(kind, exe, good, bad)


def stored_build(client):
    """The Build of a stored run by its store name ('retail-XXXXXXXX'); a stored build declares nothing."""
    return Build('retail' if (client or '').startswith('retail-') else None)


def active(a, b):
    """What applies between the builds of two runs -> [(Entry, the declaring side: 0 for A, 1 for B)]."""
    if a is None or b is None:
        return []
    return [(e, side) for side, (mine, other) in enumerate(((a, b), (b, a)))
            if mine.kind in DECLARING and other.kind in AGAINST
            for e in mine.entries if other.kind in e.against]


def _split(item):
    """(head, direction, message, opcode, [byte]) of an exact packet line with a payload, or None."""
    head, bar, payload = item.partition(' | ')
    m = pktmask._HEAD.match(head) if bar else None
    if not m:
        return None
    return head, m.group(1), m.group(2), int(m.group(3), 16), [payload[i:i + 2] for i in range(0, len(payload), 2)]


def _covered(e, mine, theirs):
    """The payload offsets E covers in one message pair: MINE the declaring side's bytes as sent, THEIRS the other's."""
    lo, hi = e.offset, e.offset + e.length
    if e.rule == 'zeroed_after_nul':
        field = mine[lo:hi]
        if '00' not in field:
            return range(0)
        end = lo + field.index('00') + 1
        if theirs[lo:end] != mine[lo:end]:      # the text or its NUL differs: the whole difference stands
            return range(0)
        lo = end
    if any(mine[i] != '00' for i in range(lo, hi)):     # not what the build declares it sends
        return range(0)
    return range(lo, hi)


def apply(raw_a, raw_b, masked_a, masked_b, declared):
    """The two packet lists (as logged, and with the masks' bytes marked) under DECLARED (active()) -> (masked_a,
    masked_b, report): the bytes a declaration covers and that still differ marked MARK in both; report
    {Entry: [bytes, messages]}."""
    out_a, out_b, report = list(masked_a), list(masked_b), {}
    if not declared:
        return out_a, out_b, report
    for k in range(min(len(raw_a), len(raw_b))):
        raw = _split(raw_a[k]), _split(raw_b[k])
        if not all(raw) or raw[0][1:4] != raw[1][1:4]:
            continue
        _, direction, message, opcode, _ = raw[0]
        if direction != 'received':
            continue
        seen = [_split(masked_a[k]), _split(masked_b[k])]
        hit = False
        for e, side in declared:
            if (e.message, e.opcode) != (message, opcode) or any(len(r[4]) != e.size for r in raw):
                continue
            at = [i for i in _covered(e, raw[side][4], raw[1 - side][4]) if seen[0][4][i] != seen[1][4][i]]
            if not at:
                continue
            for i in at:
                seen[0][4][i] = seen[1][4][i] = MARK
            row = report.setdefault(e, [0, 0])
            row[0] += len(at)
            row[1] += 1
            hit = True
        if hit:
            out_a[k], out_b[k] = (s[0] + ' | ' + ''.join(s[4]) for s in seen)
    return out_a, out_b, report


def add(total, report):
    """REPORT's counts added into TOTAL."""
    for e, row in report.items():
        total[e] = [a + b for a, b in zip(total.get(e, (0, 0)), row)]


def report_text(report):
    """'declared: LOGIN Name 61 bytes of 1 message [deviations.json: EnB-Next ...]', '' when nothing was."""
    return 'declared: ' + ', '.join(
        f'{e.message} {e.field} {n} byte{"s" if n != 1 else ""} of {count} message{"s" if count != 1 else ""} '
        f'[{e.source}: {e.reference}]' for e, (n, count) in report.items()) if report else ''


def verdict(report):
    """'SAME', or 'SAME (N declared deviation(s))' when N entries covered a difference."""
    return f'SAME ({len(report)} declared deviation(s))' if report else 'SAME'
