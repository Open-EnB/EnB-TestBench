"""Compares two LOD traces of the d3d8shot proxy (D3D8SHOT_LODTRACE=FIRST-LAST, d3d8shot.c Lod_Hook): every call of
PredictiveLODOptimizerClass::Optimize_LODs in two runs under the same virtual clock, retail against ours.

    python tools/harness/lodtrace.py diff A B [--context N]
    python tools/harness/lodtrace.py show A --frame FRAME [--call K]

A and B are trace files or run folders (their lodtrace.txt). diff reports the first call (frame, its number in the
frame) where the two differ, and how:

  * calls: a frame where one run calls the optimizer more often than the other;
  * args: max_cost, TotalCost or NumObjects at the entry;
  * order: the objects before the optimization are the same values in another array order (Add_Object's order:
    the scene's, a container keyed by address would show here);
  * before / after: an object's values differ (LOD level and count, cost, value, post-increment value, compared by
    bits), before the optimization or after it; or TotalCost at the end.

Pointers and vtables are printed, not compared (they are addresses: they differ between the exes).
"""
import argparse
import collections
import os
import sys

Obj = collections.namedtuple('Obj', 'i ptr vt lod count cost value post')
Call = collections.namedtuple('Call', 'frame call ra max_cost total count before after end_total end_count')


def trace_path(p):
    return os.path.join(p, 'lodtrace.txt') if os.path.isdir(p) else p


def fbits(tok):
    """A float token 'bits/decimal': its bits (what is compared)."""
    return tok.split('/', 1)[0]


def fshow(tok):
    return tok.split('/', 1)[1] if '/' in tok else tok


def obj(p):
    if len(p) == 3:            # a NULL entry
        return Obj(int(p[1]), p[2], '-', None, None, None, None, None)
    return Obj(int(p[1]), p[2], p[3], int(p[4]), int(p[5]), p[6], p[7], p[8])


def calls(path):
    """Yields each Call of the trace in order. A call whose E line is missing (an early return, or the client killed
    inside it) has after None."""
    cur = None
    with open(trace_path(path), encoding='latin1') as f:
        head = f.readline().split()
        if head[:3] != ['#', 'd3d8shot-lodtrace', '1']:
            raise SystemExit(f'{path}: not a d3d8shot LOD trace')
        for line in f:
            p = line.split()
            if not p or not line.endswith('\n'):
                continue
            if p[0] == 'O' and len(p) == 7:
                if cur:
                    yield cur
                cur = Call(int(p[1]), int(p[2]), p[3], p[4], p[5], int(p[6]), [], None, None, None)
            elif p[0] == 'B' and cur:
                cur.before.append(obj(p))
            elif p[0] == 'A' and cur:
                if cur.after is None:
                    cur = cur._replace(after=[])
                cur.after.append(obj(p))
            elif p[0] == 'E' and len(p) == 5 and cur:
                cur = cur._replace(after=cur.after or [], end_total=p[3], end_count=int(p[4]))
                yield cur
                cur = None
    if cur:
        yield cur


def values(o):
    """What is compared of an object: everything but its addresses."""
    return (o.lod, o.count, fbits(o.cost) if o.cost else None, fbits(o.value) if o.value else None,
            fbits(o.post) if o.post else None)


def show_obj(o):
    if o is None:
        return '(none)'
    if o.lod is None:
        return f'[{o.i}] NULL'
    return (f'[{o.i}] {o.ptr} vt {o.vt} lod {o.lod}/{o.count} cost {fshow(o.cost)} value {fshow(o.value)} '
            f'post {fshow(o.post)}')


def first_index(a, b):
    """The first index where two object lists differ in values, or None."""
    for i in range(max(len(a), len(b))):
        oa = a[i] if i < len(a) else None
        ob = b[i] if i < len(b) else None
        if oa is None or ob is None or values(oa) != values(ob):
            return i
    return None


def compare(ca, cb):
    """(kind, detail) of the first difference between two calls at the same place, or None."""
    for name in ('max_cost', 'total', 'count'):
        va, vb = getattr(ca, name), getattr(cb, name)
        if (fbits(va) if isinstance(va, str) else va) != (fbits(vb) if isinstance(vb, str) else vb):
            return 'args', f'{name}: A {va}, B {vb}'
    i = first_index(ca.before, cb.before)
    if i is not None:
        if sorted(map(values, ca.before), key=repr) == sorted(map(values, cb.before), key=repr):
            return 'order', i
        return 'before', i
    if (ca.after is None) != (cb.after is None):
        return 'after', f'only {"A" if ca.after is not None else "B"} reaches the Clear'
    if ca.after is not None:
        i = first_index(ca.after, cb.after)
        if i is not None:
            return 'after', i
        if fbits(ca.end_total or '') != fbits(cb.end_total or ''):
            return 'after', f'TotalCost at the end: A {ca.end_total}, B {cb.end_total}'
    return None


def by_frame(cs):
    out = collections.OrderedDict()
    for c in cs:
        out.setdefault(c.frame, []).append(c)
    return out


def diff(a, b, out=print, context=3):
    """Prints the first difference of two traces; returns (frame, call, kind) or None."""
    fa, fb = by_frame(calls(a)), by_frame(calls(b))
    common = [f for f in fa if f in fb]
    out(f'A: {len(fa)} frames with calls ({sum(map(len, fa.values()))} calls); '
        f'B: {len(fb)} frames ({sum(map(len, fb.values()))} calls); {len(common)} frames in both')
    for f in sorted(set(fa) | set(fb)):
        la, lb = fa.get(f, []), fb.get(f, [])
        for k in range(min(len(la), len(lb))):
            r = compare(la[k], lb[k])
            if r:
                report(f, k, la[k], lb[k], r, out, context)
                return f, k, r[0]
        if len(la) != len(lb):
            out(f'first difference: frame {f}: calls: A {len(la)}, B {len(lb)}')
            return f, min(len(la), len(lb)), 'calls'
    out('no difference')
    return None


def report(f, k, ca, cb, r, out, context):
    kind, detail = r
    out(f'first difference: frame {f} call {k}: {kind}')
    out(f'  A: ra {ca.ra} max_cost {ca.max_cost} TotalCost {ca.total} NumObjects {ca.count} -> '
        f'TotalCost {ca.end_total} NumObjects {ca.end_count}')
    out(f'  B: ra {cb.ra} max_cost {cb.max_cost} TotalCost {cb.total} NumObjects {cb.count} -> '
        f'TotalCost {cb.end_total} NumObjects {cb.end_count}')
    if not isinstance(detail, int):
        out(f'  {detail}')
        return
    lists = ('before', 'before') if kind in ('order', 'before') else ('after', 'after')
    la, lb = getattr(ca, lists[0]) or [], getattr(cb, lists[1]) or []
    out(f'  object [{detail}] {lists[0]} the optimization:')
    for i in range(max(0, detail - context), min(max(len(la), len(lb)), detail + context + 1)):
        mark = '>' if i == detail else ' '
        out(f'  {mark} A {show_obj(la[i] if i < len(la) else None)}')
        out(f'  {mark} B {show_obj(lb[i] if i < len(lb) else None)}')
    if kind == 'order':
        va = values(la[detail])
        where = [o.i for o in lb if values(o) == va]
        out(f'  A\'s [{detail}] is at B\'s {where}')
    if kind == 'after':
        oa, ob = la[detail] if detail < len(la) else None, lb[detail] if detail < len(lb) else None
        for side, c, o in (('A', ca, oa), ('B', cb, ob)):
            if o is not None and o.i < len(c.before):
                out(f'  {side} [{detail}] before: {show_obj(c.before[o.i])}')


def show(a, frame, call=None, out=print):
    for c in calls(a):
        if c.frame != frame or (call is not None and c.call != call):
            continue
        out(f'frame {c.frame} call {c.call}: ra {c.ra} max_cost {c.max_cost} TotalCost {c.total} NumObjects {c.count}'
            f' -> TotalCost {c.end_total} NumObjects {c.end_count}')
        for i, o in enumerate(c.before):
            after = c.after[i] if c.after and i < len(c.after) else None
            out(f'  B {show_obj(o)}')
            if after is not None and values(after) != values(o):
                out(f'  A {show_obj(after)}')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    d = sub.add_parser('diff')
    d.add_argument('a')
    d.add_argument('b')
    d.add_argument('--context', type=int, default=3)
    s = sub.add_parser('show')
    s.add_argument('a')
    s.add_argument('--frame', type=int, required=True)
    s.add_argument('--call', type=int)
    args = ap.parse_args(argv)
    if args.cmd == 'diff':
        diff(args.a, args.b, context=args.context)
    else:
        show(args.a, args.frame, args.call)


if __name__ == '__main__':
    sys.exit(main())
