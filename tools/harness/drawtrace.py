"""Compares two draw traces of the d3d8shot proxy (D3D8SHOT_DRAWTRACE=FIRST-LAST, d3d8shot.c Trace_Draw) frame by
frame: two runs under the same virtual clock, retail against ours.

    python tools/harness/drawtrace.py diff A B [--at FRAME] [--list N]

A and B are trace files or run folders (their drawtrace.txt). The report:

  * the first frame where the draws differ in presence (a draw one trace has and the other not), in order, in the
    camera (the view matrices of matching draws), and in a texture-transform offset;
  * with --at FRAME, for every object whose offset differs at that frame: the first frame each trace draws it, the
    frames where one draws it and the other not (or draws it more often), and the first frame its stage 0 or stage 1
    offset differs.

A draw is matched across the two traces by what it draws, not by its index (which shifts): call, primitive type and
counts, vertex format, the textures' content hashes and the world matrix. An object is followed across frames by the
same without the world matrix, plus the world matrix's translation to the nearest unit (a turning object keeps it).
"""
import argparse
import collections
import os
import sys

Draw = collections.namedtuple('Draw', 'i call prim prims verts stride fvf tex0 tex1 world view pos s0 s1')


def trace_path(p):
    return os.path.join(p, 'drawtrace.txt') if os.path.isdir(p) else p


def frames(path):
    """Yields (frame, [Draw]) for each frame of the trace, in order. A texture is named by its content hash and size
    (its id when it has none), so ids, which follow each run's own order of first use, don't matter. A frame with no
    F line (the client killed inside the range) is left out."""
    tex = {'-1': '-', '-2': '?'}
    draws = []
    with open(trace_path(path), encoding='latin1') as f:
        head = f.readline().split()
        if head[:3] != ['#', 'd3d8shot-drawtrace', '1']:
            raise SystemExit(f'{path}: not a d3d8shot draw trace')
        for line in f:
            p = line.split()
            if not p or not line.endswith('\n'):
                continue
            if p[0] == 'D' and len(p) == 18:
                d = Draw(int(p[2]), p[3], int(p[4]), int(p[5]), int(p[6]), int(p[7]), int(p[8]), tex.get(p[9], p[9]),
                         tex.get(p[10], p[10]), p[11], p[12], (float(p[13]), float(p[14]), float(p[15])), p[16], p[17])
                draws.append(d)
            elif p[0] == 'T' and len(p) == 7:
                tex[p[1]] = f'{p[2] if p[2] != "-" else "id" + p[1]}/{p[3]}x{p[4]}'
            elif p[0] == 'F' and len(p) == 3:
                if len(draws) != int(p[2]):
                    raise SystemExit(f'{path}: frame {p[1]} has {len(draws)} draw lines, its F line says {p[2]}')
                yield int(p[1]), draws
                draws = []


def ident(d):
    """What a draw draws: the key draws are matched by between the traces."""
    return (d.call, d.prim, d.prims, d.verts, d.fvf, d.tex0, d.tex1, d.world)


def obj(d):
    """The same draw from frame to frame."""
    return (d.call, d.prim, d.prims, d.verts, d.fvf, d.tex0, d.tex1, tuple(int(round(v)) for v in d.pos))


def offsets(s):
    """'flags:m8,m9:dec8,dec9:hash' -> the offsets' bits 'm8,m9' with their decimals, or '-'."""
    if s == '-':
        return '-'
    p = s.split(':')
    return f'{p[1]} ({p[2]})'


def bits(s):
    return '-' if s == '-' else s.split(':')[1]


def match(a, b):
    """Pairs the draws of one frame by ident, in order of occurrence: (pairs, only in a, only in b). A mesh drawn under
    several views is paired view by view; what is left is paired whatever its view (the camera differs)."""
    pairs, only_a = [], []
    left = list(b)
    rest = list(a)
    for key in (lambda d: (ident(d), d.view), ident):
        queues = collections.defaultdict(collections.deque)
        for d in left:
            queues[key(d)].append(d)
        unpaired = []
        for d in rest:
            q = queues.get(key(d))
            if q:
                pairs.append((d, q.popleft()))
            else:
                unpaired.append(d)
        rest = unpaired
        left = sorted((d for q in queues.values() for d in q), key=lambda d: d.i)
    pairs.sort(key=lambda p: p[0].i)
    return pairs, rest, left


def describe(d):
    return (f'#{d.i} {d.call} prims {d.prims} verts {d.verts} tex {d.tex0} {d.tex1} at '
            f'({d.pos[0]:.1f}, {d.pos[1]:.1f}, {d.pos[2]:.1f}) world {d.world} s0 {offsets(d.s0)} s1 {offsets(d.s1)}')


def ranges(nums):
    """[1,2,3,7] -> '1-3, 7'."""
    out = []
    for n in nums:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ', '.join(str(a) if a == b else f'{a}-{b}' for a, b in out)


def both(path_a, path_b):
    """The frames the two traces have, side by side; the frames only one has are returned at the end."""
    ga, gb = frames(path_a), frames(path_b)
    fa, fb = next(ga, None), next(gb, None)
    while fa and fb:
        if fa[0] == fb[0]:
            yield fa[0], fa[1], fb[1]
            fa, fb = next(ga, None), next(gb, None)
        elif fa[0] < fb[0]:
            fa = next(ga, None)
        else:
            fb = next(gb, None)


def first_differences(path_a, path_b):
    """{kind: (frame, detail)} for the first frame of each kind of difference, and the frames compared."""
    found, compared = {}, []
    for n, a, b in both(path_a, path_b):
        compared.append(n)
        if len(found) == 4:
            continue
        pairs, only_a, only_b = match(a, b)
        if (only_a or only_b) and 'presence' not in found:
            found['presence'] = (n, {'only_a': only_a, 'only_b': only_b, 'draws': (len(a), len(b))})
        if 'order' not in found and not only_a and not only_b:
            for x, y in zip(a, b):
                if ident(x) != ident(y):
                    found['order'] = (n, {'a': x, 'b': y})
                    break
        if 'camera' not in found:
            diff = [(x, y) for x, y in pairs if x.view != y.view]
            if diff:
                found['camera'] = (n, {'pairs': diff})
        if 'offset' not in found:
            diff = [(x, y) for x, y in pairs if (bits(x.s0), bits(x.s1)) != (bits(y.s0), bits(y.s1))]
            if diff:
                found['offset'] = (n, {'pairs': diff})
    return found, compared


def differing_at(path_a, path_b, at):
    """The matched pairs of frame `at` whose offsets differ; None when a trace doesn't have the frame."""
    for n, a, b in both(path_a, path_b):
        if n == at:
            return [(x, y) for x, y in match(a, b)[0] if (bits(x.s0), bits(x.s1)) != (bits(y.s0), bits(y.s1))]
        if n > at:
            break
    return None


def follow(path_a, path_b, objects):
    """For each object key: first frame drawn per trace, the frames whose draw counts differ, per stage the first
    frame where the offsets (compared as sorted lists when the counts are equal) differ, and the frames where the
    object's mesh, at any place, is drawn a different number of times (instances of a mesh share its material, so its
    texture offset depends on all of them)."""
    out = {k: {'first_a': None, 'first_b': None, 'frames_a': 0, 'frames_b': 0, 'only_a': [], 'only_b': [],
               's0': None, 's1': None, 'mesh_a': [], 'mesh_b': []} for k in objects}
    meshes = {k[:-1] for k in objects}
    for n, a, b in both(path_a, path_b):
        here = [collections.defaultdict(list), collections.defaultdict(list)]
        mesh = [collections.Counter(), collections.Counter()]
        for side, draws in enumerate((a, b)):
            for d in draws:
                k = obj(d)
                if k in out:
                    here[side][k].append(d)
                if k[:-1] in meshes:
                    mesh[side][k[:-1]] += 1
        for k, r in out.items():
            x, y = mesh[0][k[:-1]], mesh[1][k[:-1]]
            if x != y:
                r['mesh_a' if x > y else 'mesh_b'].append(n)
        for k, r in out.items():
            x, y = here[0].get(k, []), here[1].get(k, [])
            if x:
                r['frames_a'] += 1
                r['first_a'] = r['first_a'] or n
            if y:
                r['frames_b'] += 1
                r['first_b'] = r['first_b'] or n
            if len(x) > len(y):
                r['only_a'].append(n)
            elif len(y) > len(x):
                r['only_b'].append(n)
            elif x:
                for stage in ('s0', 's1'):
                    u = sorted(bits(getattr(d, stage)) for d in x)
                    v = sorted(bits(getattr(d, stage)) for d in y)
                    if u != v and r[stage] is None:
                        r[stage] = (n, u, v)
    return out


def report(path_a, path_b, at=None, limit=12, say=print):
    found, compared = first_differences(path_a, path_b)
    if not compared:
        say('no frame in both traces')
        return 1
    say(f'A {trace_path(path_a)}')
    say(f'B {trace_path(path_b)}')
    say(f'frames compared: {ranges(compared)}')
    for kind, what in (('presence', 'presence (a draw only one has)'), ('order', 'order (same draws)'),
                       ('camera', 'camera (view matrix of a matched draw)'), ('offset', 'texture offset')):
        if kind not in found:
            say(f'first difference in {what}: none')
            continue
        n, d = found[kind]
        say(f'first difference in {what}: frame {n}')
        if kind == 'presence':
            say(f'  draws: A {d["draws"][0]}, B {d["draws"][1]}')
            for side in ('only_a', 'only_b'):
                say(f'  {side[-1].upper()} only: {len(d[side])}')
                for x in d[side][:limit]:
                    say(f'    {describe(x)}')
        elif kind == 'order':
            say(f'  A {describe(d["a"])}')
            say(f'  B {describe(d["b"])}')
        else:
            say(f'  {len(d["pairs"])} matched draws')
            for x, y in d['pairs'][:limit]:
                say(f'    A {describe(x)}' + (f' view {x.view}' if kind == 'camera' else ''))
                say(f'    B {describe(y)}' + (f' view {y.view}' if kind == 'camera' else ''))
    if at is not None:
        pairs = differing_at(path_a, path_b, at)
        if pairs is None:
            say(f'frame {at} is not in both traces')
            return 1
        say(f'\nframe {at}: {len(pairs)} matched draws whose offsets differ')
        objects = {}
        for x, y in pairs:
            objects.setdefault(obj(x), []).append((x.i, y.i, x, y))
        followed = follow(path_a, path_b, objects)
        for k, draws in sorted(objects.items(), key=lambda kv: kv[1][0][0]):
            x, y = draws[0][2], draws[0][3]
            r = followed[k]
            say(f'object: draws A {[d[0] for d in draws]} B {[d[1] for d in draws]}, prims {x.prims} verts {x.verts} '
                f'tex {x.tex0} {x.tex1} at ({x.pos[0]:.1f}, {x.pos[1]:.1f}, {x.pos[2]:.1f})')
            say(f'  at {at}: A s0 {offsets(x.s0)}  B s0 {offsets(y.s0)}')
            say(f'  first drawn: A {r["first_a"]} ({r["frames_a"]} frames), B {r["first_b"]} ({r["frames_b"]} frames)')
            say(f'  drawn more often in A: {ranges(r["only_a"]) or "never"}; in B: {ranges(r["only_b"]) or "never"}')
            say(f'  its mesh, at any place, drawn more often in A: {ranges(r["mesh_a"]) or "never"}; in B: '
                f'{ranges(r["mesh_b"]) or "never"}')
            for stage in ('s0', 's1'):
                if r[stage]:
                    n, u, v = r[stage]
                    say(f'  first {stage} offset difference: frame {n}: A {u} B {v}')
                else:
                    say(f'  first {stage} offset difference: none')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=['diff'])
    ap.add_argument('a')
    ap.add_argument('b')
    ap.add_argument('--at', type=int, help='follow the objects whose offsets differ at this frame')
    ap.add_argument('--list', type=int, default=12, help='draws listed under each first difference (default 12)')
    args = ap.parse_args(argv)
    return report(args.a, args.b, args.at, args.list)


if __name__ == '__main__':
    sys.exit(main())
