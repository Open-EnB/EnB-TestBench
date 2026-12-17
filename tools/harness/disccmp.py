"""Discrete layers of two run sessions, and which of them a new build newly breaks (EnB-Next #37, 2026-12-16).

    python tools/harness/disccmp.py OURS RETAIL [--json]
        what differs between two sessions (run folders of one detrun/e2e session, same scenarios), layer by layer,
        ignoring float values: packets per scenario (baseline.exact_packets_dir: the test server's log), each shot's
        draw log as draw signatures (call, primitive type and counts, stride, FVF, the textures' content hashes, the
        integer render and stage states; matrices and float states left out), audio.jsonl's events per frame
        without their float fields (position/orientation events left out; volume/pan/rate apart, as they come from
        floats), and the file layers per frame as multisets (gate G2a; contract 1.2 section 13.5): the load events
        (loadevents.py: derived from the CreateFileA probe lines of a binding (a) session, retail's and client-exact's;
        a binding (b) session's own load / write lines), by the cross-client key, --src adding SRC (within one
        client); and for two binding (a) sessions also the probe lines themselves (d3d8shot_stamps.log's
        'CreateFileA("...", ...) = ok|failed' lines, stricter: retail's search order), reported apart. A binding (b)
        session's probe layer is NOT COMPARED (O-EVT-3), and said so. The order inside a frame is the texture
        loader's interleaving with the main thread and is not compared; which events a frame has is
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
import loadevents

FLOATY = {'position', 'orientation', 'velocity', 'cone', 'log'}
DERIVED = {'volume', 'pan', 'rate'}
CONTENT = None      # the game data for derived load events' SIZE / HASH: None, baseline.load_content() (tests: NoContent)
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


def _frames_diff(diffs, counts, keep=5):
    """loadevents' [(frame, only a, only b)] as opens_diff's {'frames', 'counts'}, None when empty."""
    if not diffs:
        return None
    return {'frames': {f: (sorted(x.elements(), key=str)[:keep], sorted(y.elements(), key=str)[:keep])
                       for f, x, y in diffs}, 'counts': counts}


def file_layers(a, b, src=False, content=None):
    """The file layers of sessions a and b (G2a): ({'files': the load events' differing frames or None, 'files_total',
    'probes': the probe lines' or None, or {'not_compared': why}, 'files_realtime': probe lines of threads on real
    time (not compared), 'binding'}). No stamps file: {'files': {'missing': [...]}}, never 'equal'."""
    pa, pb = (os.path.join(d, loadevents.STAMPS) for d in (a, b))
    missing = [side for side, p in (('ours', pa), ('theirs', pb)) if not os.path.isfile(p)]
    if missing:
        return {'files': {'missing': missing}, 'files_realtime': None, 'probes': None}
    content = content if content is not None else CONTENT if CONTENT is not None else baseline.load_content()
    ra, rb = loadevents.run_files(pa, content), loadevents.run_files(pb, content)
    res = loadevents.compare_files(ra, rb, None, src)
    ld, pr = res['load'], res['probes']
    out = {'files': _frames_diff(ld['diffs'], ld['events']),
           'files_total': (ld['events'][0], ld['events'][1], len(ra.per_frame(src, False))),
           'files_src': src, 'binding': (ra.binding, rb.binding)}
    if 'not_compared' in pr:
        out['probes'], out['files_realtime'] = {'not_compared': pr['not_compared']}, None
    else:
        out['probes'], out['files_realtime'] = _frames_diff(pr['diffs'], pr['lines']), pr['realtime']
        out['probes_total'] = pr['lines']
    return out


def compare(a, b, src=False, content=None):
    """The discrete differences of session a against session b (src: the load events with SRC, one client)."""
    a, b = session(a), session(b)
    res = {'packets': {}, 'draws': {}, 'audio': {}, 'files': None}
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
    res.update(file_layers(a, b, src, content))
    return res


def _frame_key(f):
    """Frames in order, the frame-less bucket (loads of threads on real time: loadevents.per_frame) first."""
    return -1 if f is None else f


def regression(old, new):
    """What new differs in that old did not ('new'), and what old differed in that new does not ('fixed')."""
    out = {}
    for kind, pick in (('new', lambda x, y: (x, y)), ('fixed', lambda x, y: (y, x))):
        n, o = pick(new, old)
        r = {'packets': sorted(set(n['packets']) - set(o['packets'])), 'draws': {}, 'audio': {},
             'files': sorted(set((n.get('files') or {}).get('frames', {})) - set((o.get('files') or {}).get('frames', {})),
                             key=_frame_key),
             'files_missing': (n.get('files') or {}).get('missing', []),
             'probes': sorted(set((n.get('probes') or {}).get('frames', {}))
                              - set((o.get('probes') or {}).get('frames', {})), key=_frame_key),
             'probes_not_compared': (n.get('probes') or {}).get('not_compared'),
             # opens a thread on real time made: the build's side (index 0) of each compare, new ones only
             'files_realtime': max(0, ((n.get('files_realtime') or (0, 0))[0]) - ((o.get('files_realtime') or (0, 0))[0]))}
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
    ap.add_argument('--src', action='store_true',
                    help='the load events with SRC (O-EVT-2): only between runs of one client')
    a = ap.parse_args(argv)
    if len(a.runs) != 2:
        ap.error('two runs')
    if a.against:
        res = regression(compare(a.runs[0], a.against, a.src), compare(a.runs[1], a.against, a.src))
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
            print(f'{kind}: load events: {len(r["files"])} frame(s) {r["files"][:20]}')
            if r['files_missing']:
                print(f'{kind}: file layers: NOTHING COMPARED (no d3d8shot_stamps.log in {" and ".join(r["files_missing"])})')
            elif r['probes_not_compared']:
                if kind == 'new':
                    print(f'{kind}: probe lines: NOT COMPARED ({r["probes_not_compared"]})')
            else:
                print(f'{kind}: probe lines: {len(r["probes"])} frame(s) {r["probes"][:20]}')
            if r['files_realtime']:
                print(f'{kind}: probe lines on a thread on real time: {r["files_realtime"]} more')
        new = res['new']
        return 1 if (new['packets'] or new['draws'] or new['audio'].get('events') or new['files']
                     or new['files_missing'] or new['probes'] or new['files_realtime']) else 0
    res = compare(*a.runs, src=a.src)
    if a.json:
        print(json.dumps(res, indent=1, default=str))
        return 0
    for s, d in sorted(res['packets'].items()):
        print(f'packets {s}: item {d["item"]} of {d["counts"]}: {str(d["ours"])[:90]} | {str(d["theirs"])[:90]}')
    for s, d in sorted(res['draws'].items()):
        first = sorted(d['draws'])[:3]
        print(f'shot {s}: ' + (f'count {d["count"]}; ' if 'count' in d else '') +
              '; '.join(f'draw {i} {",".join(d["draws"][i])}' for i in first) + (' ...' if len(d['draws']) > 3 else ''))
    for label, frames in res['audio'].items():
        print(f'audio {label}: {len(frames)} frame(s) {frames[:20]}')
    print(files_text(res))
    return 0


def files_text(res, show=3):
    """The file layers' lines of a compare (G2a): the load events (the count of differing frames, the first SHOW with
    what each side alone had there), then the probe lines (compared, or NOT COMPARED and why), and the probe lines of
    threads on real time (not compared)."""
    f = res.get('files')
    if f and 'missing' in f:
        return f'file layers: NOTHING COMPARED (no d3d8shot_stamps.log in {" and ".join(f["missing"])})'
    key = 'with SRC' if res.get('files_src') else 'cross-client key'
    lines = [_layer_text('load events', f, res.get('files_total'), key, show)]
    p = res.get('probes')
    if p and 'not_compared' in p:
        lines.append(f'probe lines: NOT COMPARED ({p["not_compared"]})')
    else:
        rt = res.get('files_realtime') or (0, 0)
        tail = f'; on real-time threads {rt[0]} / {rt[1]} (not compared)' if any(rt) else ''
        pt = res.get('probes_total')
        lines.append(_layer_text('probe lines', p, (pt[0], pt[1], None) if pt else None, None, show) + tail)
    return '\n'.join(lines)


def _layer_text(label, d, total, key, show):
    how = f', {key}' if key else ''
    if not d:
        return (f'{label}: every frame the same multiset' + (f' ({total[0]}{how})' if total else ''))
    out = [f'{label}: {len(d["frames"])} frame(s) differ ({d["counts"][0]} / {d["counts"][1]}{how}): '
           f'{sorted(d["frames"], key=_frame_key)[:20]}']
    for fr in sorted(d['frames'], key=_frame_key)[:show]:
        x, y = d['frames'][fr]
        out.append(f'  frame {fr}: only ours {x}; only theirs {y}')
    return '\n'.join(out)


if __name__ == '__main__':
    sys.exit(main())
