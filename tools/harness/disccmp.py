"""Discrete layers of two run sessions, and which of them a new build newly breaks (EnB-Next #37, 2026-12-16).

    python tools/harness/disccmp.py OURS RETAIL [--json]
        what differs between two sessions (run folders of one detrun/e2e session, same scenarios), layer by layer,
        ignoring float values: packets per scenario (baseline.exact_packets_dir: the test server's log), each shot's
        draw log as draw signatures (call, primitive type and counts, stride, FVF, the textures' content hashes, the
        integer render and stage states; matrices and float states left out), and audio.jsonl's events per frame
        without their float fields (position/orientation events left out; volume/pan/rate apart, as they come from
        floats)
    python tools/harness/disccmp.py --against RETAIL OLD NEW
        the regression check of a primitive change: what NEW newly differs in against RETAIL that OLD did not (and
        what it newly matches): scenarios, shots and their draws, audio frames

A camera that differs by an ulp makes every float differ; this says whether anything discrete moved
(unit tests: tools/harness/test_disccmp.py).
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict

import baseline

FLOATY = {'position', 'orientation', 'velocity', 'cone', 'log'}
DERIVED = {'volume', 'pan', 'rate'}
FIELDS = ('call', 'prim', 'prims', 'verts', 'stride', 'fvf', 'tex', 'rs', 'ts')


def session(path):
    """A session folder: PATH itself when it holds audio.jsonl or shots, else the one folder below it that does."""
    if glob.glob(os.path.join(path, 'shot_*.json')) or os.path.isfile(os.path.join(path, 'audio.jsonl')):
        return path
    for root, _, files in os.walk(path):
        if 'audio.jsonl' in files or any(f.startswith('shot_') and f.endswith('.json') for f in files):
            return root
    raise SystemExit(f'disccmp: no session under {path}')


def shots(d):
    """{shot name: draw log path} (shot_<name>_<frame>.json)."""
    return {re.sub(r'_\d+\.json$', '', os.path.basename(p))[5:]: p for p in glob.glob(os.path.join(d, 'shot_*.json'))}


def draw_sigs(path):
    """The draw log's draws as tuples of FIELDS (textures by content hash)."""
    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    tex = {t['id']: t.get('hash') for t in d.get('textures', [])}
    return [(x['call'], x['prim'], x['prims'], x['verts'], x.get('stride'), x.get('fvf'),
             tuple(tex.get(t, t) for t in x.get('tex', [])), tuple(x.get('rs', [])),
             tuple(tuple(s) for s in x.get('ts', []))) for x in d.get('draws', [])]


def draw_diff(a, b):
    """{'count': (len a, len b) when they differ, 'draws': {index: [differing FIELDS]}}, or None when equal."""
    if a == b:
        return None
    out = {'draws': {}}
    if len(a) != len(b):
        out['count'] = (len(a), len(b))
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            out['draws'][i] = [f for f, u, v in zip(FIELDS, x, y) if u != v]
    return out


def audio_frames(d):
    """({frame: [event json]} of the discrete events, the same of volume/pan/rate), float fields left out."""
    ev, der = defaultdict(list), defaultdict(list)
    path = os.path.join(d, 'audio.jsonl')
    if not os.path.isfile(path):
        return ev, der
    with open(path, encoding='utf-8') as f:
        for line in f:
            e = json.loads(line)
            if e.get('ev') in FLOATY:
                continue
            k = {x: y for x, y in e.items() if x not in ('i', 'tick', 't') and not isinstance(y, float)}
            (der if e['ev'] in DERIVED else ev)[e.get('f')].append(json.dumps(k, sort_keys=True))
    return ev, der


def compare(a, b):
    """The discrete differences of session a against session b."""
    a, b = session(a), session(b)
    res = {'packets': {}, 'draws': {}, 'audio': {}}
    pa, pb = baseline.exact_packets_dir(a), baseline.exact_packets_dir(b)
    for s in sorted(set(pa) | set(pb)):
        x, y = pa.get(s, []), pb.get(s, [])
        if x != y:
            i = next((i for i, (u, v) in enumerate(zip(x, y)) if u != v), min(len(x), len(y)))
            res['packets'][s] = {'item': i, 'counts': (len(x), len(y)),
                                 'ours': x[i] if i < len(x) else None, 'theirs': y[i] if i < len(y) else None}
    sa, sb = shots(a), shots(b)
    for s in sorted(set(sa) & set(sb)):
        dd = draw_diff(draw_sigs(sa[s]), draw_sigs(sb[s]))
        if dd:
            res['draws'][s] = dd
    (ea, da), (eb, db) = audio_frames(a), audio_frames(b)
    for label, u, v in (('events', ea, eb), ('volume_pan_rate', da, db)):
        res['audio'][label] = sorted(f for f in set(u) | set(v) if u.get(f) != v.get(f) and f is not None)
    return res


def regression(old, new):
    """What new differs in that old did not ('new'), and what old differed in that new does not ('fixed')."""
    out = {}
    for kind, pick in (('new', lambda x, y: (x, y)), ('fixed', lambda x, y: (y, x))):
        n, o = pick(new, old)
        r = {'packets': sorted(set(n['packets']) - set(o['packets'])), 'draws': {}, 'audio': {}}
        for s, d in n['draws'].items():
            od = o['draws'].get(s, {'draws': {}})
            idx = sorted(int(i) for i in d['draws'] if str(i) not in {str(k) for k in od['draws']})
            if idx or ('count' in d and 'count' not in od):
                r['draws'][s] = {'draws': idx, **({'count': d['count']} if 'count' in d else {})}
        for label in n['audio']:
            r['audio'][label] = sorted(set(n['audio'][label]) - set(o['audio'].get(label, [])))
        out[kind] = r
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs', nargs='+', help='OURS RETAIL, or with --against: OLD NEW')
    ap.add_argument('--against', metavar='RETAIL', help='regression check of NEW against OLD, both against RETAIL')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if len(a.runs) != 2:
        ap.error('two runs')
    if a.against:
        res = regression(compare(a.runs[0], a.against), compare(a.runs[1], a.against))
        if a.json:
            print(json.dumps(res, indent=1))
            return 0
        for kind in ('new', 'fixed'):
            r = res[kind]
            print(f'{kind}: packets {r["packets"] or "-"}')
            for s, d in sorted(r['draws'].items()):
                print(f'{kind}: shot {s}: draws {d["draws"]}' + (f', count {d["count"]}' if 'count' in d else ''))
            for label, frames in r['audio'].items():
                print(f'{kind}: audio {label}: {len(frames)} frame(s) {frames[:20]}')
        new = res['new']
        return 1 if new['packets'] or new['draws'] or new['audio'].get('events') else 0
    res = compare(*a.runs)
    if a.json:
        print(json.dumps(res, indent=1))
        return 0
    for s, d in sorted(res['packets'].items()):
        print(f'packets {s}: item {d["item"]} of {d["counts"]}: {str(d["ours"])[:90]} | {str(d["theirs"])[:90]}')
    for s, d in sorted(res['draws'].items()):
        first = sorted(d['draws'])[:3]
        print(f'shot {s}: ' + (f'count {d["count"]}; ' if 'count' in d else '') +
              '; '.join(f'draw {i} {",".join(d["draws"][i])}' for i in first) + (' ...' if len(d['draws']) > 3 else ''))
    for label, frames in res['audio'].items():
        print(f'audio {label}: {len(frames)} frame(s) {frames[:20]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
