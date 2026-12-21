"""WB-01 / WB-02, what a panel shows and where, by checks and not by copied numbers (test-plan section 4.5).

Retail's rectangle is what its engine was given: `IFEBrowserEngine2::CreateBrowser`'s x, y, w, h, logged by the proxy to
`panels.jsonl` in an `e2e.py --panels --retail` run (test-plan C17; d3d8shot_panel.c). A client without that engine
(EnB-Next's, whose panel service draws a native view or a web view itself) logs no rectangle, so these checks read
its shots: the one with the panel open and the one after it closed, taken in one scene.

    python tools/harness/panelrect.py rects RETAIL_RUN [--json]
        each panel's rectangle in retail's run (the first CreateBrowser of each name); exit 1 when one name was given
        two rectangles, 2 when there is none

    python tools/harness/panelrect.py check --retail RETAIL_RUN --size WxH [--require NAMES] [--frame-band N]
            [--frame-differ F] [--max-unstable S] --retail-shots NAME=OPEN,CLOSED ... --ours NAME=OPEN,CLOSED ...
        WB-02. OPEN and CLOSED are the two shots of that panel (.bmp or .png), retail's and ours. The game's own window
        frame (title bar, border, close box) is the same in both clients and in every panel. The FRAME REGION is the ring
        around retail's rectangle, as wide on each side as the frame is there: --frame-band (one number for every side), or
        by default measured per side from retail's changes (the columns and rows beside that side that retail changed over
        at least half of it, in an unbroken run: the title bar is much taller than the other sides), the widest over retail's
        panels with this rectangle (PROVISIONAL). Each client's OPEN shot is compared with ITS OWN CLOSED shot, and the two
        clients' shots are at different frames, so the scene behind and below the window (a planet, an animated ship, the
        HUD) differs between open and closed in both and is none of the panel's: what changed beyond the frame region is
        SCENE, excluded from both sides and counted on the `frame region` line (a count, not a judgment). The frame itself
        animates a little where it is translucent or sits over the scene: UNSTABLE pixels, those of the frame region that
        differ (--unstable-threshold, default any difference) between retail's OPEN shot of this panel and its open shot of
        any other panel with the same rectangle (another frame of the same window), are dropped from retail's frame mask
        and from the ring comparison, and counted. Every retail panel with the rectangle must therefore be given in
        --retail-shots (not only the ones of --ours); with no second shot, a frame width of 0 on a side, an empty mask or
        more than --max-unstable (0.2, PROVISIONAL) of retail's frame pixels unstable, the verdict is NOT COMPARABLE (the
        share is printed), never a pass on '0 of 0'. Per panel:
          coverage     at least --min-coverage of retail's rectangle differs between our two shots (the view fills it)
          frame region in the ring what ours changed must match what retail changed (stable pixels), each pixel within
                       --tolerance pixels of one of the other's: a shifted window or frame fails, so does a frame ours
                       lacks. Scene (changes beyond the ring, either client) is not compared, only counted
          frame        retail's stable frame pixels (what retail's open shot changed in the ring) in OUR open shot: at most
                       --frame-differ (0.0: PROVISIONAL) of them may differ from retail's open shot by more than --threshold
                       (a view drawn over the frame fails here)
          window size  the window must not be bigger than retail's: measured by the same rule as the frame's width, the
                       columns and rows beside each side that ours changed over at least half of it must reach at most
                       --tolerance beyond retail's width on that side (a window or panel drawn bigger, its extra part in
                       what would be scene, changes a whole side's length; a planet or the HUD beside it does not)
          edges        the box of ours' changes inside the rectangle, plus what ours changed in the frame region that
                       retail's frame does not account for, has each of its four edges within --tolerance of retail's
                       rectangle itself (x, y, x + w - 1, y + h - 1)
        Coverage and edges assume the window leaves its browser box (the rectangle) open to the scene behind it, so that
        an unfilled view shows as unchanged pixels there: the first run shows whether it does; if the window has a
        backdrop inside the rectangle they are vacuous and the content crops (below) are the judge.
        All are required for a G3 judgment, so retail's shots and rectangle are too: without them, or without a panel of
        --require (default: the G3 set RNW,SUPPORT,BUG,HELP,CREDITS, the five that have a scenario; PIT's trigger is not
        covered), the verdict is NOT COMPARABLE, never a pass. An explicit --require that leaves one out prints
        `NOT G3: subset` on the verdict line. --min-coverage (0.9), --tolerance (4), --frame-differ, --max-unstable and the measured band are PROVISIONAL:
        a first calibration run replaces them with what the views really fill.

    python tools/harness/panelrect.py content --retail RETAIL_RUN --size WxH --refs DIR [--require NAMES] --ours NAME=SHOT ...
        WB-01, what the view says. A panel with no route (BUG, HELP) shows "This page is not available on this
        server."; so does SUPPORT, whose route (a host that is not loopback under the test profile) EnB-Next's client drops
        while reading ServerInfo (account layer, debugger-only log): the panel's own route_blocked view is never reached
        in the game, so SUPPORT is judged against the same reference as BUG and HELP. SUPPORT's refusal is: refused at
        ServerInfo, shown as no route; not separately evidenced (ENB_DIAG_LOG, contract 1.8 backlog); CREDITS with
        no route shows the local credits view; RNW, routed to the test server, shows its fixed page (`GET /panel/rnw`: a
        title and one line, the server's own). The harness has no text of any: the client writes its ServerInfo
        "ignored" lines to the debugger only (transitional/app/common/account_client.cpp: Log -> Vfs_Diagnostic), and the
        state log names no panel. So the view is compared with a STORED REFERENCE CROP of its rectangle,
        DIR/not_available_WxH.png (BUG, HELP, SUPPORT), DIR/credits_WxH.png and
        DIR/rnw_page_WxH.png (each the crop of retail's rectangle, w x h, WHOLE: the reason line under the headline is in it,
        of a shot the owner has looked at and accepted: make it with `crop`; the owner also checks that the view sits
        where retail's does in the full shot, a crop cannot show that). `--require` is as for check. Without the file: NOT COMPARABLE, with the name to store. At
        most --max-differ (0.0) of the crop's pixels may differ by more than --threshold. No evidence of the refusal
        itself exists beyond this view and the absence of a request at the test server (the scenario's expect-no): a
        client log line a run keeps (ENB_DIAG_LOG) is EnB-Next's to add, and the contract's 1.8 backlog.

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
KINDS = {'BUG': 'not_available', 'HELP': 'not_available', 'SUPPORT': 'not_available', 'CREDITS': 'credits', 'RNW': 'rnw_page'}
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


def intervals(xs):
    """Sorted x values -> merged inclusive intervals [(a, b), ...]."""
    out = []
    for x in sorted(xs):
        if out and x <= out[-1][1] + 1:
            out[-1] = (out[-1][0], x)
        else:
            out.append((x, x))
    return out


def merge(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def clip(iv, lo, hi):
    return [(max(a, lo), min(b, hi)) for a, b in iv if b >= lo and a <= hi]


def minus(iv, cut):
    """iv without cut (both merged, sorted)."""
    out = []
    for a, b in iv:
        for c, d in cut:
            if d < a or c > b:
                continue
            if c > a:
                out.append((a, c - 1))
            a = d + 1
            if a > b:
                break
        if a <= b:
            out.append((a, b))
    return out


def dilate(rows, tol, height):
    """{y: intervals} grown by tol pixels in every direction (Chebyshev), clipped to the image's rows."""
    out = {}
    for y in range(height):
        iv = []
        for dy in range(-tol, tol + 1):
            for a, b in rows.get(y + dy, ()):
                iv.append((a - tol, b + tol))
        if iv:
            out[y] = merge(iv)
    return out


def count(rows):
    return sum(b - a + 1 for iv in rows.values() for a, b in iv)


def sides(band):
    """A band as (top, bottom, left, right): one number is the same on every side."""
    return (band,) * 4 if isinstance(band, int) else tuple(band)


def split(pixels, rect, band):
    """{y: xs} -> (inside the rectangle, in the band around it, beyond the band), each {y: intervals}. `band`: pixels, or
    (top, bottom, left, right)."""
    rx, ry, rw, rh = rect
    top, bottom, left, right = sides(band)
    inside, around, far = {}, {}, {}
    for y, xs in pixels.items():
        iv = intervals(xs)
        outer = iv
        if ry <= y < ry + rh:
            got = clip(iv, rx, rx + rw - 1)
            if got:
                inside[y] = got
            outer = minus(iv, [(rx, rx + rw - 1)])
        near = clip(outer, rx - left, rx + rw - 1 + right) if ry - top <= y < ry + rh + bottom else []
        if near:
            around[y] = near
        rest = minus(outer, near)
        if rest:
            far[y] = rest
    return inside, around, far


def box_of_intervals(*groups):
    """(x0, y0, x1, y1) of {y: intervals} groups together, or None."""
    pts = [(y, iv[0][0], iv[-1][1]) for g in groups for y, iv in g.items() if iv]
    if not pts:
        return None
    return (min(p[1] for p in pts), min(p[0] for p in pts), max(p[2] for p in pts), max(p[0] for p in pts))


def measured_sides(changed, rect, min_share=0.5):
    """(top, bottom, left, right): the frame's width on each side of the rectangle, how many columns / rows beside that side
    `changed` ({y: xs}) covers over at least min_share of its length, in an unbroken run (0 when none). The window's frame
    runs the whole side; the scene beside it (a planet, the HUD) a part of it, or farther off: neither counts."""
    rx, ry, rw, rh = rect
    cols, rows = range(rx, rx + rw), range(ry, ry + rh)

    def reach(line_at, span, hit):
        n = 0
        while sum(1 for v in span if hit(line_at(n + 1), v)) >= min_share * len(span):
            n += 1
        return n

    def in_row(y, x):
        return x in changed.get(y, ())

    def in_col(x, y):
        return x in changed.get(y, ())
    return (reach(lambda k: ry - k, cols, in_row), reach(lambda k: ry + rh - 1 + k, cols, in_row),
            reach(lambda k: rx - k, rows, in_col), reach(lambda k: rx + rw - 1 + k, rows, in_col))


def measured_band(changed, rect, min_share=0.5):
    """The widest side of measured_sides."""
    return max(measured_sides(changed, rect, min_share))


def ring_region(rect, band, size):
    """{y: intervals} of the ring around the rectangle (per-side band), clipped to the image."""
    rx, ry, rw, rh = rect
    top, bottom, left, right = sides(band)
    out = {}
    for y in range(max(0, ry - top), min(size[1], ry + rh + bottom)):
        iv = [(max(0, rx - left), min(size[0] - 1, rx + rw - 1 + right))]
        out[y] = minus(iv, [(rx, rx + rw - 1)]) if ry <= y < ry + rh else iv
    return out


def unstable_pixels(img, others, region, threshold=0):
    """{y: intervals} of the region's pixels where img differs from at least one of the other images (shots of the
    same window state at other frames): animation, not frame."""
    out = {}
    for y, ivs in region.items():
        row, xs = img[3][y], set()
        for o in others:
            orow = o[3][y]
            if orow == row:
                continue
            for a, b in ivs:
                if orow[a * 3:(b + 1) * 3] != row[a * 3:(b + 1) * 3]:
                    xs.update(x for x in range(a, b + 1) if x not in xs and differs(row[x * 3:x * 3 + 3], orow[x * 3:x * 3 + 3], threshold))
        if xs:
            out[y] = intervals(xs)
    return out


def without(rows, cut):
    """{y: intervals} minus {y: intervals}."""
    out = {}
    for y, iv in rows.items():
        left = minus(iv, cut.get(y, []))
        if left:
            out[y] = left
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


def subset_note(require):
    return '' if set(n.upper() for n in require) >= set(G3_SET) else '; NOT G3: subset'


def check(retail_run, size, ours, retail_shots, require=None, min_coverage=0.9, threshold=8, tolerance=4, frame_band=None,
          frame_differ=0.0, max_unstable=0.2, unstable_threshold=0):
    """-> (lines, code): one line per panel and check, then the verdict. Without retail's rectangle and shots for a
    panel, or a panel of `require` (default the G3 set), NOT COMPARABLE; so too without a second retail shot of the same
    window (the frame's animation cannot be told), a frame width of 0, an empty frame mask or one mostly unstable."""
    lines, bad = [], 0
    rects, conflicts = retail_rects(retail_run)
    if not rects:
        return ["NOT COMPARABLE: no CreateBrowser in retail's panels.jsonl (run retail with --panels)"], 2
    try:
        mine, theirs = pairs_by_name(ours), pairs_by_name(retail_shots)
    except ValueError as e:
        return [f'NOT COMPARABLE: {e}'], 2
    wanted = [n.upper() for n in (G3_SET if require is None else require)]
    for n in wanted:
        if n not in mine:
            return [f'NOT COMPARABLE: --require {n}, and --ours has no shots of it'], 2
    if not mine:
        return ['NOT COMPARABLE: no panel given (--ours NAME=OPEN,CLOSED)'], 2
    for name in mine:
        if name not in rects:
            return [f"NOT COMPARABLE: {name}: retail's run has no rectangle for it"], 2
        if name not in theirs:
            return [f"NOT COMPARABLE: {name}: no --retail-shots for it (the frame is judged against retail's own)"], 2
    for c in conflicts:
        lines.append(f'FAIL retail gave one panel two rectangles: {c}')
        bad += 1
    cache = {}

    def shot(path):
        if path not in cache:
            cache[path] = load(path, size)
        return cache[path]
    try:
        for name, (o, c) in mine.items():
            rect = rects[name]
            img_o, img_c = shot(o), shot(c)
            share = coverage(img_o, img_c, rect, threshold)
            ok = share >= min_coverage
            lines.append(f'{"ok  " if ok else "FAIL"} {name} coverage {share:.3f} of retail\'s {rect} (at least {min_coverage:g})')
            bad += not ok
            ours_changed = changed_pixels(img_o, img_c, threshold)
            retail_open = shot(theirs[name][0])
            retail_changed = changed_pixels(retail_open, shot(theirs[name][1]), threshold)
            # the window is one: every retail panel with this rectangle shows its frame, and retail's own shots of them
            # (at other frames) say which frame pixels move by themselves
            same = [n for n in theirs if rects.get(n) == rect]
            others = [shot(theirs[n][0]) for n in same if n != name]
            if not others:
                return lines + [f"NOT COMPARABLE: {name}: the frame's animation is told from a second retail shot of the same window "
                                f'(--retail-shots of another panel with the rectangle {rect}); there is none'], 2
            if frame_band is None:
                per = [measured_sides(retail_changed if n == name else changed_pixels(shot(theirs[n][0]), shot(theirs[n][1]), threshold), rect)
                       for n in same]
                band = tuple(max(p[i] for p in per) for i in range(4))
            else:
                band = sides(frame_band)
            if min(band) <= 0:
                return lines + [f'NOT COMPARABLE: {name}: the frame is 0 px wide on a side (top, bottom, left, right: {band}): '
                                f'retail changed nothing beside it, or --frame-band 0'], 2
            unstable = unstable_pixels(retail_open, others, ring_region(rect, band, size), unstable_threshold)
            o_in, o_around, o_far = split(ours_changed, rect, band)
            _, r_around, r_far = split(retail_changed, rect, band)
            r_ring = count(r_around)
            r_mask, o_ring = without(r_around, unstable), without(o_around, unstable)
            dropped = r_ring - count(r_mask)
            if not count(r_mask) or dropped > max_unstable * r_ring:
                return lines + [f"NOT COMPARABLE: {name}: {dropped} of the {r_ring} px retail changed in the frame region are unstable "
                                f"(they differ between retail's shots of {', '.join(n for n in same)}: animation), "
                                f'{dropped / r_ring if r_ring else 1.0:.3f} of them, at most {max_unstable:g} allowed (provisional); '
                                f'{count(r_mask)} px are left to judge'], 2
            grown_retail, grown_ours = dilate(r_mask, tolerance, size[1]), dilate(o_ring, tolerance, size[1])
            extra = without(o_ring, grown_retail)
            missing = without(r_mask, grown_ours)
            n_extra, n_missing = count(extra), count(missing)
            ok = not (n_extra or n_missing)
            how = "measured from retail's frame, the widest of its panels'" if frame_band is None else 'given'
            names = f'a band of {band[0]} px' if len(set(band)) == 1 else \
                f'bands top {band[0]}, bottom {band[1]}, left {band[2]}, right {band[3]} px'
            lines.append(f'{"ok  " if ok else "FAIL"} {name} frame region, {names} around the rectangle ({how}, provisional): '
                         f"ours has {n_extra} px that retail's frame does not, retail's has {n_missing} that ours does not "
                         f'(each matched within {tolerance}); {dropped} of retail\'s {r_ring} dropped as unstable (animation, '
                         f'told from retail\'s open shots of {", ".join(n for n in same if n != name)}); '
                         f"scene beyond the region, excluded from both: {count(o_far)} px of ours, {count(r_far)} px of retail's")
            bad += not ok
            frame_px = count(r_mask)
            wrong = sum(1 for y, iv in r_mask.items() for a, b in iv for x in range(a, b + 1)
                        if differs(img_o[3][y][x * 3:x * 3 + 3], retail_open[3][y][x * 3:x * 3 + 3], threshold))
            ok = wrong <= frame_differ * frame_px
            lines.append(f'{"ok  " if ok else "FAIL"} {name} frame: {wrong} of retail\'s {frame_px} stable frame px differ in our open shot '
                         f'(at most {frame_differ:g} of them, provisional)')
            bad += not ok
            reach = measured_sides(ours_changed, rect)
            big = [(lab, r, w) for lab, r, w in zip(('top', 'bottom', 'left', 'right'), reach, band) if r > w + tolerance]
            ok = not big
            lines.append(f'{"ok  " if ok else "FAIL"} {name} window size: ours changes the full length of each side out to '
                         f'(top, bottom, left, right) {reach} px, retail\'s frame is {band} (at most {tolerance} more'
                         + ('' if ok else '; too large: ' + ', '.join(f'{lab} {r} > {w}' for lab, r, w in big)) + ')')
            bad += not ok
            box = box_of_intervals(o_in, extra)
            if box is None:
                lines.append(f'FAIL {name} edges: ours changed nothing')
                bad += 1
                continue
            ok, want = edges_within(box, rect, tolerance)
            lines.append(f'{"ok  " if ok else "FAIL"} {name} edges: ours {box}, retail\'s rectangle {want} (each edge within {tolerance})')
            bad += not ok
    except (OSError, ValueError) as e:
        lines.append(f'NOT COMPARABLE: {e}')
        return lines, 2
    lines.append(f'{"PASS" if not bad else "FAIL"}: {len(mine)} panel(s), {bad} check(s) failed ({PROVISIONAL})'
                 + (subset_note(wanted) if require is not None else ''))
    return lines, 1 if bad else 0


def crop(img, rect):
    """The rows (R G B bytes) of the rectangle of an image."""
    x, y, w, h = rect
    return [img[3][r][x * 3:(x + w) * 3] for r in range(y, y + h)]


def content(retail_run, size, refs, ours, threshold=8, max_differ=0.0, require=None):
    """A panel's view against its stored reference crop: DIR/KIND_WxH.png, KIND not_available, credits or rnw_page."""
    rects, _ = retail_rects(retail_run)
    lines, bad = [], 0
    if not rects:
        return ["NOT COMPARABLE: no CreateBrowser in retail's panels.jsonl (run retail with --panels)"], 2
    if not ours:
        return ['NOTHING COMPARED: no --ours NAME=SHOT'], 2
    wanted = [n.upper() for n in (G3_SET if require is None else require)]
    given = {spec.split('=', 1)[0].upper() for spec in ours}
    for n in wanted:
        if n not in given:
            return [f'NOT COMPARABLE: --require {n}, and --ours has no shot of it'], 2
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
    lines.append(f'{"PASS" if not bad else "FAIL"}: {bad} check(s) failed' + (subset_note(wanted) if require is not None else ''))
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
    c.add_argument('--require', default=None, help='comma separated panel names that must be judged (default: the G3 set %s)' % ','.join(G3_SET))
    c.add_argument('--max-unstable', type=float, default=0.2, help="share of retail's frame pixels that may be animation (default 0.2, provisional): more is NOT COMPARABLE")
    c.add_argument('--unstable-threshold', type=int, default=0, help="per-channel difference between retail's shots of one window that makes a pixel animation (default 0: any)")
    c.add_argument('--frame-differ', type=float, default=0.0, help="share of retail's frame pixels our open shot may get wrong (default 0, provisional)")
    c.add_argument('--frame-band', type=int, default=None, help='pixels around the rectangle that are the frame region (default: the frame width measured from retail, provisional)')
    c.add_argument('--retail-shots', nargs='*', default=[], metavar='NAME=OPEN,CLOSED')
    c.add_argument('--ours', nargs='*', default=[], metavar='NAME=OPEN,CLOSED')
    k = sub.add_parser('content')
    k.add_argument('--retail', required=True)
    k.add_argument('--size', required=True)
    k.add_argument('--refs', required=True)
    k.add_argument('--threshold', type=int, default=8)
    k.add_argument('--max-differ', type=float, default=0.0)
    k.add_argument('--require', default=None, help='comma separated panel names that must be judged (default: the G3 set)')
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
        require = None if a.require is None else [n for n in a.require.split(',') if n]
        lines, code = check(a.retail, size, a.ours, a.retail_shots, require, a.min_coverage, a.threshold, a.tolerance, a.frame_band,
                            a.frame_differ, a.max_unstable, a.unstable_threshold)
    elif a.cmd == 'content':
        require = None if a.require is None else [n for n in a.require.split(',') if n]
        lines, code = content(a.retail, size, a.refs, a.ours, a.threshold, a.max_differ, require)
    else:
        lines, code = relate(a.retail, size, a.rect.upper(), a.same, a.differ, a.min_coverage, a.threshold)
    print('\n'.join(lines))
    return code


if __name__ == '__main__':
    sys.exit(main())
