"""The draw-log values the device never reads, which the exact comparison (baseline.py drawlog_exact_diff: verify
--exact, compare-runs, detrun) does not compare: by field and rule, the same for retail and ours, as pktmask.py is for
the messages. docs/test-server.md section 10 has each row's evidence. A value belongs here only when the device never
reads it, whatever the client meant by it.

Rules:
  unread_columns  a texture stage's matrix (a draw's texm m and m_bits: D3DTS_TEXTUREn as GetTransform returns it, in
                  D3DMATRIX order _11 _12 _13 _14 _21 ... _44) under D3DTSS_TEXTURETRANSFORMFLAGS COUNT1, COUNT2 or
                  COUNT3 (1-3, no D3DTTFF_PROJECTED): the fixed-function texture transform multiplies the stage's input
                  coordinates, a row vector (u v w 1, or the generated camera-space position x y z 1), by the matrix
                  and passes on the first COUNT components of the result; component c is the input dotted with column c
                  (m[c], m[4 + c], m[8 + c], m[12 + c]), so the columns from COUNT on are never read. COUNT4, PROJECTED
                  (it divides by the last component passed on) and any other flags: nothing masked.

A masked value reads MARK in a difference's text; the flags (ttf) and the coordinate index (tci) are compared before
any matrix value is, so two logs whose flags differ are a difference whatever the matrix holds. What a comparison masked
is counted (new_report, count, add, report_text) and shown on its verdict line, SAME or DIFF, as pktmask's bytes are:
'draw-log masked: texm unread columns 48 elements of 6 records in 2 draw logs (12 differed)'."""
from typing import NamedTuple

MARK = '--'

D3DTTFF_COUNT1, D3DTTFF_COUNT3 = 1, 3


class Mask(NamedTuple):
    field: str
    rule: str
    applies: str
    reference: str


MASKS = (
    Mask('texm m / m_bits, the columns from COUNT on', 'unread_columns',
         'TEXTURETRANSFORMFLAGS COUNT1..COUNT3, not PROJECTED',
         'EnB-TestBench #38; docs/test-server.md section 10, "The texture matrices\' unread columns"'),
)


def texm_unread(ttf):
    """The matrix elements (0-15) the device never reads under these TEXTURETRANSFORMFLAGS: the columns COUNT..3 when
    the flags are COUNT1-3 alone, else none."""
    if isinstance(ttf, bool) or not isinstance(ttf, int) or not D3DTTFF_COUNT1 <= ttf <= D3DTTFF_COUNT3:
        return frozenset()
    return frozenset(r * 4 + c for r in range(4) for c in range(ttf, 4))


def mark(values, unread):
    """A matrix's 16 values (decimals or bits) with the unread ones read MARK; None (absent) stays None."""
    if values is None or not unread:
        return values
    return [MARK if i in unread else v for i, v in enumerate(values)]


def new_report():
    """A comparison's count of what the rule masked: elements, texm records, draw logs, and the masked elements whose
    two values differed."""
    return {'elements': 0, 'records': 0, 'logs': 0, 'differed': 0}


def count(report, unread, a, b):
    """One texm record compared under UNREAD: its masked elements, and how many of them differ between A and B (the
    16 values or bits of each side; None counts as all differing). Returns whether anything was masked."""
    if report is None or not unread:
        return bool(unread)
    report['elements'] += len(unread)
    report['records'] += 1
    if a is None or b is None:
        report['differed'] += len(unread) if a is not b else 0
    else:
        report['differed'] += sum(1 for i in unread if i < len(a) and i < len(b) and a[i] != b[i])
    return True


def add(total, report):
    """REPORT's counts added into TOTAL."""
    for k, v in report.items():
        total[k] = total.get(k, 0) + v


def report_text(report):
    """'draw-log masked: texm unread columns E elements of R records in L draw logs (D differed)', '' when nothing."""
    if not report or not report.get('elements'):
        return ''
    r = report
    return (f'draw-log masked: texm unread columns {r["elements"]} elements of {r["records"]} record'
            f'{"s" if r["records"] != 1 else ""} in {r["logs"]} draw log{"s" if r["logs"] != 1 else ""} '
            f'({r["differed"]} differed)')
