"""WB-01 / WB-02, what a panel shows and where, by checks and not by copied numbers (test-plan section 4.5).

Retail's rectangle is what its engine was given: `IFEBrowserEngine2::CreateBrowser`'s x, y, w, h, logged by the proxy to
`panels.jsonl` in an `e2e.py --panels --retail` run (test-plan C17; d3d8shot_panel.c). A client without that engine
(EnB-Next's, whose panel service draws a native view or a web view itself) logs no rectangle, so these checks read
its shots: the one with the panel open and the one after it closed, taken in one scene.

    python tools/harness/panelrect.py rects RETAIL_RUN [--json]
        each panel's rectangle in retail's run (the first CreateBrowser of each name); exit 1 when one name was given
        two rectangles, 2 when there is none

    python tools/harness/panelrect.py check --retail RETAIL_RUN --size WxH --require RNW,SUPPORT,BUG,HELP,CREDITS
            --retail-shots NAME=OPEN,CLOSED ... --ours NAME=OPEN,CLOSED ...
        WB-02. OPEN and CLOSED are the two shots of that panel (.bmp or .png), retail's and ours. The game's own window
        frame is the same in both clients, so what retail changed OUTSIDE its rectangle is the frame; what ours changed
        outside retail's rectangle and not in that set is ours drawing out of its place. Per panel:
          coverage     at least --min-coverage of retail's rectangle differs between our two shots (the view fills it)
          edges        the box of ours' changes inside the rectangle plus those extra pixels has each of its four edges
                       within --tolerance pixels of retail's rectangle itself (x, y, x + w - 1, y + h - 1)
        Both are required for a G3 judgment, so retail's shots and rectangle are too: without them, or without a panel
        of --require (the G3 set is the five that have a scenario; PIT's trigger is not covered), the verdict is
        NOT COMPARABLE, never a pass. --min-coverage (0.9) and --tolerance (4) are PROVISIONAL: they are what a first
        calibration run is to replace with what the views really fill.

    python tools/harness/panelrect.py content --retail RETAIL_RUN --size WxH --refs DIR --ours NAME=SHOT ...
        WB-01, what the view says. A panel with no route (BUG, HELP) and the one whose route was refused (SUPPORT, a host
        that is not loopback under the test profile) show "This page is not available on this server."; CREDITS with
        no route shows the local credits view. The harness has no text of either: the client writes its ServerInfo
        "ignored" lines to the debugger only (transitional/app/common/account_client.cpp: Log -> Vfs_Diagnostic), and the
        state log names no panel. So the view is compared with a STORED REFERENCE CROP of its rectangle,
        DIR/not_available_WxH.png and DIR/credits_WxH.png (the crop of retail's rectangle, w x h, of a shot the owner
        has looked at and accepted: make it with `crop`). Without the file: NOT COMPARABLE, with the name to store. At
        most --max-differ (0.0) of the crop's pixels may differ by more than --threshold. No evidence of the refusal
        itself exists beyond this view and the absence of a request at the test server (the scenario's expect-no): a
        client log line a run keeps is EnB-Next's to add.

    python tools/harness/panelrect.py crop SHOT --rect X,Y,W,H --out FILE.png     the reference crop of a shot

    python tools/harness/panelrect.py relate --retail RETAIL_RUN --size WxH --rect NAME --same A=SHOT_A,B=SHOT_B ...
            --differ A=SHOT_A,B=SHOT_B ...
        the pixels of retail's rectangle of --rect NAME in SHOT_A against those in SHOT_B. `--same`: every pixel
        equal; `--differ`: at least --min-coverage of them differ. A path holds no comma. With neither: exit 2,
        NOTHING COMPARED.

--size is the resolution the runs were taken at (an e2e run is one resolution: RD-04 has no selector yet, so "per
resolution" is one invocation per resolution, each against retail's run of that resolution); a shot of another size is
NOT COMPARABLE.

Exit 0 every check passed, 1 a check failed, 2 NOT COMPARABLE or NOTHING COMPARED (no rectangle, a missing shot, pair or
reference, a size that is not --size). One line a check; the last line the verdict.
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
G3_SET = ('RNW', 'SUPPORT', 'BUG', 'HELP', 'CREDITS')      # PIT: its trigger (a starbase web terminal) is not covered
KINDS = {'BUG': 'not_available', 'HELP': 'not_available', 'SUPPORT': 'not_available', 'CREDITS': 'credits'}
PROVISIONAL = 'thresholds provisional until calibrated on the first real run'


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
    """(width, height, 3, rows top-down) of a shot, a BMP or a PNG (e2e.py's readers), always R G B."""
    import e2e
    w, h, n, rows = e2e.read_png(path) if path.lower().endswith('.png') else e2e.read_bmp(path)
    bgr = not path.lower().endswith('.png')
    out = []
    for row in rows:
        px = bytearray(w * 3)
        px[0::3], px[1::3], px[2::3] = (row[2::n], row[1::n], row[0::n]) if bgr else (row[0::n], row[1::n], row[2::n])
        out.append(bytes(px))
    return w, h, 3, out


def differs(a, b, threshold):
    return abs(a[0] - b[0]) > threshold or abs(a[1] - b[1]) > threshold or abs(a[2] - b[2]) > threshold


def changed_pixels(img_a, img_b, threshold=8):
    """{y: set of x} of the pixels that differ between two images of one size."""
    w, h, _, rows_a = img_a
    _, _, _, rows_b = img_b
    out = {}
    for y in range(h):
        ra, rb = rows_a[y], rows_b[y]
        if ra == rb:
            continue
        xs = {x for x in range(w) if differs(ra[x * 3:x * 3 + 3], rb[x * 3:x * 3 + 3], threshold)}
        if xs:
            out[y] = xs
    return out


def box_of(pixels):
    """(x0, y0, x1, y1 inclusive) of {y: xs}, or None."""
    if not pixels:
        return None
    ys = sorted(pixels)
    return (min(min(xs) for xs in pixels.values()), ys[0], max(max(xs) for xs in pixels.values()), ys[-1])


def own_pixels(ours, retail, rect):
    """What ours changed inside retail's rectangle, and outside it what retail did not change (the game's frame)."""
    rx, ry, rw, rh = rect
    out = {}
    for y, xs in ours.items():
        inside_rows = ry <= y < ry + rh
        keep = {x for x in xs if (inside_rows and rx <= x < rx + rw) or x not in retail.get(y, ())}
        if keep:
            out[y] = keep
    return out


def coverage(img_a, img_b, rect, threshold=8):
    """The share (0..1) of the rectangle (x, y, w, h) whose pixels differ between two images, clipped to the image."""
    w, h, _, rows_a = img_a
    _, _, _, rows_b = img_b
    rx, ry, rw, rh = rect
    x0, y0, x1, y1 = max(rx, 0), max(ry, 0), min(rx + rw, w), min(ry + rh, h)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    count = 0
    for y in range(y0, y1):
        ra, rb = rows_a[y][x0 * 3:x1 * 3], rows_b[y][x0 * 3:x1 * 3]
        if ra != rb:
            count += sum(differs(ra[i:i + 3], rb[i:i + 3], threshold) for i in range(0, len(ra), 3))
    return count / ((x1 - x0) * (y1 - y0))


def edges_within(box, rect, tolerance):
    """Whether each edge of box (x0, y0, x1, y1) is within tolerance of the rectangle's (x, y, w, h) own edges."""
    want = (rect[0], rect[1], rect[0] + rect[2] - 1, rect[1] + rect[3] - 1)
    return all(abs(a - b) <= tolerance for a, b in zip(box, want)), want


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


def pairs_by_name(specs):
    out = {}
    for spec in specs:
        name, o, c = pair_spec(spec)
        out[name] = (o, c)
    return out


def check(retail_run, size, ours, retail_shots, require=(), min_coverage=0.9, threshold=8, tolerance=4):
    """-> (lines, code): one line per panel and check, then the verdict. Without retail's rectangle and shots for a
    panel, or a panel of `require`, NOT COMPARABLE."""
    lines, bad = [], 0
    rects, conflicts = retail_rects(retail_run)
    if not rects:
        return ["NOT COMPARABLE: no CreateBrowser in retail's panels.jsonl (run retail with --panels)"], 2
    try:
        mine, theirs = pairs_by_name(ours), pairs_by_name(retail_shots)
    except ValueError as e:
        return [f'NOT COMPARABLE: {e}'], 2
    wanted = [n.upper() for n in require]
    for n in wanted:
        if n not in mine:
            return [f'NOT COMPARABLE: --require {n}, and --ours has no shots of it'], 2
    if not mine:
        return ['NOT COMPARABLE: no panel given (--ours NAME=OPEN,CLOSED)'], 2
    for name in mine:
        if name not in rects:
            return [f"NOT COMPARABLE: {name}: retail's run has no rectangle for it"], 2
        if name not in theirs:
            return [f"NOT COMPARABLE: {name}: no --retail-shots for it (the edges are judged against retail's own frame)"], 2
    for c in conflicts:
        lines.append(f'FAIL retail gave one panel two rectangles: {c}')
        bad += 1
    try:
        for name, (o, c) in mine.items():
            img_o, img_c = load(o, size), load(c, size)
            share = coverage(img_o, img_c, rects[name], threshold)
            ok = share >= min_coverage
            lines.append(f'{"ok  " if ok else "FAIL"} {name} coverage {share:.3f} of retail\'s {rects[name]} (at least {min_coverage:g})')
            bad += not ok
            retail_changed = changed_pixels(load(theirs[name][0], size), load(theirs[name][1], size), threshold)
            box = box_of(own_pixels(changed_pixels(img_o, img_c, threshold), retail_changed, rects[name]))
            if box is None:
                lines.append(f'FAIL {name} edges: ours changed nothing')
                bad += 1
                continue
            ok, want = edges_within(box, rects[name], tolerance)
            lines.append(f'{"ok  " if ok else "FAIL"} {name} edges: ours {box}, retail\'s rectangle {want} (each edge within {tolerance})')
            bad += not ok
    except (OSError, ValueError) as e:
        lines.append(f'NOT COMPARABLE: {e}')
        return lines, 2
    lines.append(f'{"PASS" if not bad else "FAIL"}: {len(mine)} panel(s), {bad} check(s) failed ({PROVISIONAL})')
    return lines, 1 if bad else 0


def crop(img, rect):
    """The rows (R G B bytes) of the rectangle of an image."""
    x, y, w, h = rect
    return [img[3][r][x * 3:(x + w) * 3] for r in range(y, y + h)]


def content(retail_run, size, refs, ours, threshold=8, max_differ=0.0):
    """A panel's view against its stored reference crop: DIR/KIND_WxH.png, KIND not_available or credits."""
    rects, _ = retail_rects(retail_run)
    lines, bad = [], 0
    if not rects:
        return ["NOT COMPARABLE: no CreateBrowser in retail's panels.jsonl (run retail with --panels)"], 2
    if not ours:
        return ['NOTHING COMPARED: no --ours NAME=SHOT'], 2
    try:
        for spec in ours:
            m = re.fullmatch(r'([A-Za-z]+)=(.+)', spec)
            name = m.group(1).upper() if m else ''
            if name not in KINDS:
                return lines + [f'NOT COMPARABLE: {spec!r}: NAME=SHOT with NAME one of {", ".join(sorted(KINDS))}'], 2
            if name not in rects:
                return lines + [f"NOT COMPARABLE: {name}: retail's run has no rectangle for it"], 2
            ref_path = os.path.join(refs, f'{KINDS[name]}_{size[0]}x{size[1]}.png')
            if not os.path.isfile(ref_path):
                return lines + [f'NOT COMPARABLE: {name}: no stored reference crop {ref_path} (the crop of retail\'s rectangle '
                                f'{rects[name]} of a shot of the {KINDS[name]} view that the owner has accepted: '
                                f'`panelrect.py crop SHOT --rect {",".join(map(str, rects[name]))} --out {ref_path}`)'], 2
            mine = crop(load(m.group(2), size), rects[name])
            ref = read_image(ref_path)
            if (ref[0], ref[1]) != (rects[name][2], rects[name][3]):
                return lines + [f'NOT COMPARABLE: {ref_path} is {ref[0]}x{ref[1]}, retail\'s rectangle {rects[name][2]}x{rects[name][3]}'], 2
            total = ref[0] * ref[1]
            count = sum(differs(mine[y][x * 3:x * 3 + 3], ref[3][y][x * 3:x * 3 + 3], threshold)
                        for y in range(ref[1]) if mine[y] != ref[3][y] for x in range(ref[0]))
            ok = count / total <= max_differ
            lines.append(f'{"ok  " if ok else "FAIL"} {name} shows the {KINDS[name]} view: {count / total:.4f} of its crop differs '
                         f'from {os.path.basename(ref_path)} (at most {max_differ:g})')
            bad += not ok
    except (OSError, ValueError) as e:
        return lines + [f'NOT COMPARABLE: {e}'], 2
    lines.append(f'{"PASS" if not bad else "FAIL"}: {bad} check(s) failed')
    return lines, 1 if bad else 0


def relate(retail_run, size, rect_name, same, differ, min_coverage=0.9, threshold=8):
    """Retail's rectangle of rect_name in the shots of --same and --differ pairs ('A=SHOT_A,B=SHOT_B')."""
    lines, bad = [], 0
    rects, _ = retail_rects(retail_run)
    if rect_name not in rects:
        return [f"NOT COMPARABLE: retail's run has no rectangle for {rect_name}"], 2
    if not same and not differ:
        return ['NOTHING COMPARED: neither --same nor --differ given'], 2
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
    lines.append(f'{"PASS" if not bad else "FAIL"}: {bad} check(s) failed ({PROVISIONAL})')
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
    c.add_argument('--require', default='', help='comma separated panel names that must be judged (the G3 set: %s)' % ','.join(G3_SET))
    c.add_argument('--retail-shots', nargs='*', default=[], metavar='NAME=OPEN,CLOSED')
    c.add_argument('--ours', nargs='*', default=[], metavar='NAME=OPEN,CLOSED')
    k = sub.add_parser('content')
    k.add_argument('--retail', required=True)
    k.add_argument('--size', required=True)
    k.add_argument('--refs', required=True)
    k.add_argument('--threshold', type=int, default=8)
    k.add_argument('--max-differ', type=float, default=0.0)
    k.add_argument('--ours', nargs='*', default=[], metavar='NAME=SHOT')
    p = sub.add_parser('crop')
    p.add_argument('shot')
    p.add_argument('--rect', required=True)
    p.add_argument('--out', required=True)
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
            for name, v in sorted(rects.items()):
                print(f'{name}: x={v[0]} y={v[1]} w={v[2]} h={v[3]}')
        for cf in conflicts:
            print(f'CONFLICT {cf}')
        return 2 if not rects else (1 if conflicts else 0)
    if a.cmd == 'crop':
        import bmp2png
        try:
            rect = tuple(int(v) for v in a.rect.split(','))
            img = read_image(a.shot)
            if len(rect) != 4 or rect[2] <= 0 or rect[3] <= 0 or rect[0] < 0 or rect[1] < 0 \
                    or rect[0] + rect[2] > img[0] or rect[1] + rect[3] > img[1]:
                raise ValueError(f'--rect X,Y,W,H inside the {img[0]}x{img[1]} shot, not {a.rect!r}')
        except (OSError, ValueError) as ex:
            print(f'panelrect: {ex}')
            return 2
        bmp2png.write_png(a.out, rect[2], rect[3], crop(img, rect))
        print(f'{a.out}: {rect[2]}x{rect[3]}')
        return 0
    try:
        size = parse_size(a.size)
    except ValueError as ex:
        print(f'panelrect: {ex}')
        return 2
    if a.cmd == 'check':
        require = [n for n in a.require.split(',') if n]
        lines, code = check(a.retail, size, a.ours, a.retail_shots, require, a.min_coverage, a.threshold, a.tolerance)
    elif a.cmd == 'content':
        lines, code = content(a.retail, size, a.refs, a.ours, a.threshold, a.max_differ)
    else:
        lines, code = relate(a.retail, size, a.rect.upper(), a.same, a.differ, a.min_coverage, a.threshold)
    print('\n'.join(lines))
    return code


if __name__ == '__main__':
    sys.exit(main())
