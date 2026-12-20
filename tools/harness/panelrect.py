"""WB-02, the panel rectangle against retail's, by a check and not by a copied number (test-plan section 4.5).

Retail's rectangle is what the engine was given: `IFEBrowserEngine2::CreateBrowser`'s x, y, w, h, logged by the
proxy to `panels.jsonl` in an `e2e.py --panels --retail` run (test-plan C17; d3d8shot_panel.c). A client without
that engine (EnB-Next's, whose panel service draws a native view or a web view itself) logs no rectangle, so the
check reads the pixels: the panel's view fills its rectangle, so the shot taken with the panel open differs from the
shot taken after it closed in (nearly) every pixel of retail's rectangle, and not outside the window it opens in.

    python tools/harness/panelrect.py rects RETAIL_RUN [--json]
        each panel's rectangle in retail's run (the first CreateBrowser of each name); exit 1 when one name was given
        two rectangles, 2 when there is none
    python tools/harness/panelrect.py check --retail RETAIL_RUN --size WxH [--min-coverage 0.9] [--threshold 8]
            [--tolerance 4] [--retail-shots NAME=OPEN,CLOSED ...] NAME=OPEN,CLOSED ...
        for each NAME (RNW, SUPPORT, BUG, PIT, CREDITS, HELP): OPEN and CLOSED are our two shots of that panel
        (.bmp or .png) taken in the same scene.
          coverage     the share of retail's rectangle whose pixels differ between OPEN and CLOSED (some channel by
                       more than --threshold of 255): at least --min-coverage
          containment  with --retail-shots, the box of the pixels that differ in ours lies inside the box of those
                       that differ in retail's own pair, widened by --tolerance pixels (the window frame belongs to
                       the game and is the same in both clients, so a panel drawn outside its rectangle shows here)
        --size is the resolution the run was taken at (an e2e run is one resolution: RD-04 has no selector yet, so
        "per resolution" is one invocation per resolution, each against retail's run of that resolution); a shot of
        another size is NOT COMPARABLE, never a pass.
    python tools/harness/panelrect.py relate --retail RETAIL_RUN --size WxH --rect NAME --same A=SHOT_A,B=SHOT_B ...
            --differ A=SHOT_A,B=SHOT_B ...
        the pixels of retail's rectangle of --rect NAME (the panels sit in one place) in SHOT_A against those in SHOT_B.
        `--same`: every pixel equal; `--differ`: at least --min-coverage of them differ. A path holds no comma. (no route and a refused route show the same view; the local credits view is
        another.)

Exit 0 every check passed, 1 a check failed, 2 NOT COMPARABLE (no rectangle, a size that is not --size, an
unreadable shot). One line a check; the last line the verdict.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PANELS = 'panels.jsonl'
NAMES = ('RNW', 'SUPPORT', 'BUG', 'PIT', 'CREDITS', 'HELP', 'PRIVACY', 'HTMLDIALOG')


def read_jsonl(path):
    out = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def retail_rects(run):
    """({NAME: (x, y, w, h)}, [conflicts]) from the run's panels.jsonl: the first CreateBrowser of each name; a name
    created again with another rectangle is listed (a resolution change inside one run, or a moving panel)."""
    path = run if os.path.isfile(run) else os.path.join(run, PANELS)
    rects, conflicts = {}, []
    if not os.path.isfile(path):
        return rects, conflicts
    for e in read_jsonl(path):
        if e.get('ev') != 'CreateBrowser' or not all(isinstance(e.get(k), int) for k in 'xywh'):
            continue
        name = str(e.get('name'))
        rect = (e['x'], e['y'], e['w'], e['h'])
        if name not in rects:
            rects[name] = rect
        elif rects[name] != rect:
            conflicts.append(f'{name}: {rects[name]} then {rect}')
    return rects, conflicts


def read_image(path):
    """(width, height, bytes per pixel, rows top-down) of a shot, a BMP or a PNG (e2e.py's readers)."""
    import e2e
    return e2e.read_png(path) if path.lower().endswith('.png') else e2e.read_bmp(path)


def differs(a, b, bpp, threshold):
    """Whether two pixels (bpp bytes each, B G R [A] or R G B) differ in a colour channel by more than threshold."""
    return any(abs(a[i] - b[i]) > threshold for i in range(min(bpp, 3)))


def changed_box(img_a, img_b, threshold=8):
    """(x0, y0, x1, y1 inclusive) of the pixels that differ between two images of one size, or None."""
    w, h, n, rows_a = img_a
    _, _, _, rows_b = img_b
    x0 = y0 = None
    x1 = y1 = -1
    for y in range(h):
        ra, rb = rows_a[y], rows_b[y]
        if ra == rb:
            continue
        xs = [x for x in range(w) if differs(ra[x * n:x * n + n], rb[x * n:x * n + n], n, threshold)]
        if not xs:
            continue
        y0 = y if y0 is None else y0
        y1 = y
        x0 = xs[0] if x0 is None else min(x0, xs[0])
        x1 = max(x1, xs[-1])
    return None if y0 is None else (x0, y0, x1, y1)


def coverage(img_a, img_b, rect, threshold=8):
    """The share (0..1) of the rectangle (x, y, w, h) whose pixels differ between two images, clipped to the image."""
    w, h, n, rows_a = img_a
    _, _, _, rows_b = img_b
    rx, ry, rw, rh = rect
    x0, y0, x1, y1 = max(rx, 0), max(ry, 0), min(rx + rw, w), min(ry + rh, h)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    total = (x1 - x0) * (y1 - y0)
    count = 0
    for y in range(y0, y1):
        ra, rb = rows_a[y][x0 * n:x1 * n], rows_b[y][x0 * n:x1 * n]
        if ra == rb:
            continue
        count += sum(differs(ra[i:i + n], rb[i:i + n], n, threshold) for i in range(0, len(ra), n))
    return count / total


def inside(box, outer, tolerance):
    """Whether box (x0, y0, x1, y1) lies in outer widened by tolerance pixels."""
    return (box[0] >= outer[0] - tolerance and box[1] >= outer[1] - tolerance and
            box[2] <= outer[2] + tolerance and box[3] <= outer[3] + tolerance)


def parse_size(text):
    m = re.fullmatch(r'(\d+)x(\d+)', text or '')
    if not m:
        raise ValueError(f'--size WxH (the resolution of the runs), not {text!r}')
    return int(m.group(1)), int(m.group(2))


def load(path, size):
    img = read_image(path)
    if (img[0], img[1]) != size:
        raise ValueError(f'{path}: {img[0]}x{img[1]}, not {size[0]}x{size[1]}')
    return img


def pair_spec(text):
    m = re.fullmatch(r'([A-Za-z]+)=(.+),(.+)', text)
    if not m or m.group(1).upper() not in NAMES:
        raise ValueError(f'{text!r}: NAME=OPEN,CLOSED (NAME one of {", ".join(NAMES)})')
    return m.group(1).upper(), m.group(2), m.group(3)


def check(retail_run, size, pairs, retail_pairs=(), min_coverage=0.9, threshold=8, tolerance=4):
    """-> (lines, code): one line per panel and check, then the verdict."""
    lines, bad = [], 0
    rects, conflicts = retail_rects(retail_run)
    if not rects:
        return ['NOT COMPARABLE: no CreateBrowser in retail\'s panels.jsonl (run retail with --panels)'], 2
    for c in conflicts:
        lines.append(f'FAIL retail gave one panel two rectangles: {c}')
        bad += 1
    retail_box = {}
    try:
        for spec in retail_pairs:
            name, o, c = pair_spec(spec)
            retail_box[name] = changed_box(load(o, size), load(c, size), threshold)
        for spec in pairs:
            name, o, c = pair_spec(spec)
            if name not in rects:
                lines.append(f'NOT COMPARABLE: {name}: retail\'s run has no rectangle for it')
                return lines, 2
            img_o, img_c = load(o, size), load(c, size)
            share = coverage(img_o, img_c, rects[name], threshold)
            ok = share >= min_coverage
            lines.append(f'{"ok  " if ok else "FAIL"} {name} coverage {share:.3f} of retail\'s {rects[name]} '
                         f'(at least {min_coverage:g})')
            bad += not ok
            if name in retail_box:
                ours = changed_box(img_o, img_c, threshold)
                if retail_box[name] is None or ours is None:
                    lines.append(f'FAIL {name} containment: {"retail" if retail_box[name] is None else "ours"} changed nothing')
                    bad += 1
                else:
                    ok = inside(ours, retail_box[name], tolerance)
                    lines.append(f'{"ok  " if ok else "FAIL"} {name} containment: ours changed {ours}, retail {retail_box[name]}'
                                 f' (tolerance {tolerance})')
                    bad += not ok
    except (OSError, ValueError) as e:
        lines.append(f'NOT COMPARABLE: {e}')
        return lines, 2
    lines.append(f'{"PASS" if not bad else "FAIL"}: {len(pairs)} panel(s), {bad} check(s) failed')
    return lines, 1 if bad else 0


def relate(retail_run, size, rect_name, same, differ, min_coverage=0.9, threshold=8):
    """Retail's rectangle of rect_name in the shots of --same and --differ pairs ('A:SHOT_A,B:SHOT_B')."""
    lines, bad = [], 0
    rects, _ = retail_rects(retail_run)
    if rect_name not in rects:
        return [f'NOT COMPARABLE: retail\'s run has no rectangle for {rect_name}'], 2
    try:
        for kind, specs in (('same', same), ('differ', differ)):
            for spec in specs:
                (na, pa), (nb, pb) = (part.split('=', 1) for part in spec.split(','))
                share = coverage(load(pa, size), load(pb, size), rects[rect_name], threshold)
                ok = share == 0.0 if kind == 'same' else share >= min_coverage
                lines.append(f'{"ok  " if ok else "FAIL"} {na} against {nb} in {rect_name}\'s rectangle: {share:.3f} differ '
                             f'({"none" if kind == "same" else "at least %g" % min_coverage} expected)')
                bad += not ok
    except (OSError, ValueError) as e:
        return lines + [f'NOT COMPARABLE: {e}'], 2
    lines.append(f'{"PASS" if not bad else "FAIL"}: {bad} check(s) failed')
    return lines, 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('rects')
    r.add_argument('run')
    r.add_argument('--json', action='store_true')
    c = sub.add_parser('check')
    c.add_argument('--retail', required=True)
    c.add_argument('--size', required=True)
    c.add_argument('--min-coverage', type=float, default=0.9)
    c.add_argument('--threshold', type=int, default=8)
    c.add_argument('--tolerance', type=int, default=4)
    c.add_argument('--retail-shots', nargs='*', default=[], metavar='NAME=OPEN,CLOSED')
    c.add_argument('pairs', nargs='+', metavar='NAME=OPEN,CLOSED')
    e = sub.add_parser('relate')
    e.add_argument('--retail', required=True)
    e.add_argument('--size', required=True)
    e.add_argument('--rect', required=True, metavar='NAME')
    e.add_argument('--min-coverage', type=float, default=0.9)
    e.add_argument('--threshold', type=int, default=8)
    e.add_argument('--same', nargs='*', default=[], metavar='A=SHOT,B=SHOT')
    e.add_argument('--differ', nargs='*', default=[], metavar='A=SHOT,B=SHOT')
    a = ap.parse_args(argv)
    if a.cmd == 'rects':
        rects, conflicts = retail_rects(a.run)
        if a.json:
            print(json.dumps({k: list(v) for k, v in rects.items()}, sort_keys=True))
        else:
            for k, v in sorted(rects.items()):
                print(f'{k}: x={v[0]} y={v[1]} w={v[2]} h={v[3]}')
        for cf in conflicts:
            print(f'CONFLICT {cf}')
        return 2 if not rects else (1 if conflicts else 0)
    try:
        size = parse_size(a.size)
    except ValueError as ex:
        print(f'panelrect: {ex}')
        return 2
    if a.cmd == 'check':
        lines, code = check(a.retail, size, a.pairs, a.retail_shots, a.min_coverage, a.threshold, a.tolerance)
    else:
        lines, code = relate(a.retail, size, a.rect.upper(), a.same, a.differ, a.min_coverage, a.threshold)
    print('\n'.join(lines))
    return code


if __name__ == '__main__':
    sys.exit(main())
