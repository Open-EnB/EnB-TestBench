"""The evidence that loadevents.py's translation is sound, on the baseline store's runs (read only).

    python tools/harness/loadevents_proof.py [--store DIR] [--out DIR]

Writes the summary (the numbers of docs/determinism-census.md "Load events from retail's probes (step 0)") to
stdout and the per-run detail under --out (default .work/loadevents/). Needs the game data (machine.py client_data)
for SIZE, HASH and the archive indexes.

  a. wait-quiet's active frames: per run, the frames with a line wait-quiet counts (e2e.py Events.poll: not a
     harness line, not a real-time kind's, not the stub log's own open, not a draws-stable line), before and after
     the CreateFileA lines are replaced (the translated stub-log open, `write: ...stubs.log`, is left out likewise).
  b. self-exact: each unit's two runs' per-frame load events, without and with SRC; the transitional runs pairwise,
     and transitional against retail on default. A run's events are the ones a comparison takes (loadevents.events_of
     'auto'): a binding (b) run's own logged lines, a binding (a) run's derived ones.
  c. every mix load's NAME (basename, case-insensitive) is an entry of the archive it opened.
  d. every lookup with no open (`= missing`), classified.
  e. the scenarios' file patterns: each of the 33 patterns (95 steps) that matched CreateFileA lines before the
     rewrite (OLD_PATTERNS, contract 1.1's form) and its load / write rewrite match at the same frames in every
     stored run, and the scenarios now hold exactly the rewrites (no CreateFileA pattern left).
  f. e2e's live derivation (loadevents.Live, which the scenarios' load patterns are matched against on a probe-line
     run): fed each run's lines one at a time, it gives the batch translation's load and write lines, in the same
     order and at the same frames (SIZE and HASH aside: e2e reads no game data). The batch side is the derivation
     of the run's probes alone (`logged='drop'`, as Live): a binding (b) run's own lines are left out of both.
  g. logged vs translated: each binding (b) run's own load / write lines equal the derivation of its own probe
     lines, per frame, without and with SRC (`loadevents.py compare --use logged` against `--use translated`).

The exit status is 1 when a check fails: no runs, an empty group (a unit with fewer than 2 runs, no transitional or
retail default run), no scenario folder, a changed active frame, a self-exact difference, a `!` anomaly, a missing
lookup whose name the data has (in-archive, loose-exists), a scenario rewrite matching at other frames, a live
derivation differing from the batch one, or a binding (b) run's logged lines differing from its derived ones.
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import loadevents as le  # noqa: E402
import e2e  # noqa: E402
import machine  # noqa: E402

_SCN_PAT = re.compile(r"proxy '([^']*)'")

# the scenarios' file patterns before the rewrite onto load lines (contract 1.1: they matched CreateFileA lines),
# with their steps; check e: each rewrite() matches where it did, and the scenarios hold the rewrites
OLD_PATTERNS = {
    '(?i)fa_jweb00\\.ini", R, disposition 3\\) = ok': 1,
    'AMDEFAULTSKEL\\.ABANIM00-46': 2,
    'cht01\\.ini", R, disposition 3\\) = ok': 5,
    'cht03\\.ini", R, disposition 3\\) = ok': 1,
    'fa_ce02a\\.ini': 3,
    'fa_fe01a\\.ini': 1,
    'fa_hsi01a\\.ini", R, disposition 3\\) = ok': 11,
    'fa_hsi02a\\.ini", R, disposition 3\\) = ok': 3,
    'fa_hsi03a\\.ini", R, disposition 3\\) = ok': 1,
    'fa_hsi04a\\.ini", R, disposition 3\\) = ok': 2,
    'fa_log00a\\.ini", R, disposition 3\\) = ok': 2,
    'fa_opt01a\\.ini': 1,
    'fa_opt01a\\.ini", R, disposition 3\\) = ok': 6,
    'fa_opt02a\\.ini", R, disposition 3\\) = ok': 2,
    'fa_opt03a-chat\\.ini", R, disposition 3\\) = ok': 2,
    'fa_opt04a-graphics\\.ini", R, disposition 3\\) = ok': 3,
    'fa_opt04a-interface\\.ini", R, disposition 3\\) = ok': 3,
    'fa_opt04a-sound\\.ini", R, disposition 3\\) = ok': 3,
    'fa_opt06a\\.ini", R, disposition 3\\) = ok': 2,
    'fa_tsi25a\\.ini", R, disposition 3\\) = ok': 4,
    'fa_tsi27a\\.ini", R, disposition 3\\) = ok': 2,
    'fa_tsi28a\\.ini", R, disposition 3\\) = ok': 2,
    'fa_tsi29a\\.ini", R, disposition 3\\) = ok': 2,
    'fa_tsi36a\\.ini", R, disposition 3\\) = ok': 1,
    'fc_jweb01\\.ini", R, disposition 3\\) = ok': 12,
    'fc_map_load00': 1,
    'fc_option_font\\.ini", R, disposition 3\\) = ok': 4,
    'ini.fc_map_load00[.]ini.*= ok': 6,
    'mixfile_sound_01\\.mix': 1,
    'opt06a\\.ini", R, disposition 3\\) = ok': 2,
    'player117440576_options\\.ini': 1,
    'player\\d+_options\\.ini", W': 2,
    'slash_commands\\.ini", R, disposition 3\\) = ok': 1,
}


# a stored run of the 32-bit transitional client (the 64-bit one's folder is next-transitional-x64-SHA8)
TRANSITIONAL_RUN = re.compile(r'[\\/]next-transitional-[0-9a-f]{8}[\\/]')


def counted(frame, kind, text):
    """Does wait-quiet count this proxy line (e2e.py Events.poll)?"""
    if kind in e2e.REALTIME_THREADS or e2e._HARNESS_LINE.match(text) or e2e._OWN_OPEN.match(text):
        return False
    if e2e._STABLE_LINE.match(text):
        return False
    if re.match(r'^write: .*stubs\.log = ', text, re.I):
        return False
    return True


def active(lines):
    return {f for f, k, t in lines if counted(f, k, t)}


def rewrite(pat):
    """The load / write form of a scenario pattern that matches CreateFileA lines, or None."""
    flags = ''
    if pat.startswith('(?i)'):
        flags, pat = '(?i)', pat[4:]
    m = re.match(r'^(.*)", R, disposition 3\\\) = ok$', pat)
    if m:
        return f'{flags}^load: .*{m.group(1)} = ok '
    m = re.match(r'^(.*)", W$', pat)
    if m:
        return f'{flags}^write: .*{m.group(1)} = '
    m = re.match(r'^ini\.(.*)\.\*= ok$', pat)        # 'ini.fc_map_load00[.]ini.*= ok': the ini folder's copy
    if m:
        return f'{flags}^load: .*{m.group(1)} = ok data:client\\\\ini\\\\'
    if pat.endswith(r'\.mix'):
        return f'{flags}^load: .* = ok mix:.*{pat} '
    if pat.startswith('^'):
        return None
    if re.search(r'\\\.\w+$', pat):                  # a file name: the lookup of it, ok or missing
        return f'{flags}^load: .*{pat} = '
    return f'{flags}^load: .*{pat}'


def scenario_patterns():
    """{pattern: [file:line ...]} of every proxy pattern in tools/harness/e2e/*.scn."""
    out = collections.defaultdict(list)
    for p in sorted(glob.glob(os.path.join(HERE, 'e2e', '*.scn'))):
        for i, l in enumerate(open(p, encoding='utf-8'), 1):
            if l.lstrip().startswith('#'):
                continue
            for m in _SCN_PAT.finditer(l):
                out[m.group(1)].append(f'{os.path.basename(p)}:{i}')
    return out


def data_extensions(content):
    """Every file extension in the game data: loose files under the exe folder and the data root, archive entries."""
    exts = set()
    for d in (content.exe_dir, content.data_root):
        for _, _, files in os.walk(d):
            exts.update(os.path.splitext(f)[1].lower() for f in files)
    for a in content.archives():
        exts.update(os.path.splitext(n)[1] for n in content.index(a))
    exts.discard('')
    return exts


def classify_missing(name, content, exts, written):
    """A `= missing` lookup's class. in-archive and loose-exists would be wrong translations; the others say why
    nothing was opened: not-a-file (no extension any data file has: a skeleton's animation `SKEL.ANIM`), variant (a
    generated `#base!hNsNvN` name), written-by-run (a file the same run writes: options, camera, .pld), missing-file
    (a file name the data does not have)."""
    if content.find(name):
        return 'in-archive'
    for pre in set(p.lower() for p in le.SEARCH):
        if content.loose(le.src_of(pre + name)):
            return 'loose-exists'
    base = le.basename(name)
    ext = os.path.splitext(base)[1].lower()
    if not ext or ext not in exts:
        return 'not-a-file'
    if base.startswith('#'):
        return 'variant'
    if base.casefold() in written:
        return 'written-by-run'
    return 'missing-file'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--store', default=machine.get('baselines'))
    ap.add_argument('--out', default=os.path.join(REPO, '.work', 'loadevents'))
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    root = machine.get('client_data')
    content = le.Content(os.path.join(root, 'release'), os.path.join(root, 'Data'))
    runs = sorted(r for r in glob.glob(os.path.join(args.store, 'runs', '*', '*', '*', '*'))
                  if os.path.isfile(os.path.join(r, le.STAMPS)))
    print(f'{len(runs)} runs')
    failed = []
    if not runs:
        print('FAIL: no runs')
        return 1
    # orig: the stamps lines; trans: the derivation of the probes alone (a client's own load / write lines left out:
    # 'drop'); ev, origin: what a comparison takes (events_of 'auto': a binding (b) run's logged lines)
    orig, trans, reps, ev, origin = {}, {}, {}, {}, {}
    total = le.Report()
    for r in runs:
        lines = le.read_stamps(os.path.join(r, le.STAMPS))
        rep = le.Report()
        t = le.translate_lines(lines, content, rep, 'drop', roots=le.run_roots(r, content))
        orig[r], trans[r], reps[r] = lines, t, rep
        origin[r] = le.binding(lines)
        ev[r] = le.logged_lines(lines) if origin[r] == 'logged' else t
        total.merge(rep)
        rel = os.path.relpath(r, os.path.join(args.store, 'runs')).replace(os.sep, '__')
        with open(os.path.join(args.out, rel + '.loads.txt'), 'w', encoding='utf-8') as f:
            for fr, k, text in ev[r]:
                if le.event_key(text) is not None:
                    f.write(f'@{fr}{"/" + k if k else ""} {text}\n')
    content.save()
    nopen = sum(1 for r in runs for _, _, t in orig[r] if t.startswith('CreateFileA('))
    nb_runs = sum(1 for r in runs if origin[r] == 'logged')
    print(f'\n## translation: {nopen} CreateFileA lines; binding (b) runs (their own lines compared): {nb_runs}\n'
          f'{total.text()}')
    if total.anomalies():
        failed.append(f'anomalies {total.anomalies()}')

    # a. wait-quiet's active frames
    print('\n## a. wait-quiet active frames')
    bad = 0
    for r in runs:
        a, b = active(orig[r]), active(trans[r])
        if a != b:
            bad += 1
            print(f'  DIFF {os.path.relpath(r, args.store)}: only before {sorted(a - b)[:10]} only after {sorted(b - a)[:10]}')
    print(f'  {len(runs) - bad} of {len(runs)} runs: the same active frames')
    if bad:
        failed.append(f'{bad} runs with other active frames')

    # b. self-exact
    print('\n## b. self-exact load events')
    units = collections.defaultdict(list)
    for r in runs:
        units[os.path.dirname(r)].append(r)
    nb = collections.Counter()
    for u, rs in sorted(units.items()):
        name = os.path.relpath(u, os.path.join(args.store, 'runs'))
        if len(rs) < 2:
            failed.append(f'{name}: {len(rs)} run')
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                for src in (False, True):
                    d = le.compare(ev[rs[i]], ev[rs[j]], src, (origin[rs[i]], origin[rs[j]]))
                    nb[(src, not d)] += 1
                    if d:
                        failed.append(f'self-exact {name}')
                        print(f'  DIFF {name} {os.path.basename(rs[i])} {os.path.basename(rs[j])}'
                              f'{" (SRC)" if src else ""}: {len(d)} frames, first {d[0][0]}: '
                              f'-{sorted(d[0][1].elements(), key=str)[:3]} +{sorted(d[0][2].elements(), key=str)[:3]}')
    print(f'  pairs equal: {nb[(False, True)]} of {nb[(False, True)] + nb[(False, False)]}; with SRC '
          f'{nb[(True, True)]} of {nb[(True, True)] + nb[(True, False)]}')
    trs = [r for r in runs if TRANSITIONAL_RUN.search(r) and os.sep + 'default' + os.sep in r]
    rds = [r for r in runs if os.sep + 'retail-' in r and os.sep + 'default' + os.sep in r]
    if not trs or not rds:
        failed.append(f'default: {len(trs)} transitional, {len(rds)} retail runs')
    for t in trs:
        for r in rds:
            for src in (False, True):
                d = le.compare(ev[t], ev[r], src, (origin[t], origin[r]))
                if d and not src:
                    failed.append(f'transitional {os.path.basename(t)} vs retail {os.path.basename(r)} (default)')
                pt = per_frame_count(ev[t])
                pr = per_frame_count(ev[r])
                print(f'  transitional {os.path.basename(t)} vs retail {os.path.basename(r)}{" (SRC)" if src else ""}: '
                      f'{len(d)} frames differ (loads {pt} vs {pr})' + (f', first {d[0][0]}: -{sorted(d[0][1].elements(), key=str)[:2]} '
                                                                      f'+{sorted(d[0][2].elements(), key=str)[:2]}' if d else ''))

    # c. mix loads name an entry
    print('\n## c. mix loads')
    nmix, exact_case, stripped, several = 0, 0, 0, collections.Counter()
    for r in runs:
        for s, cls, line in reps[r].lookups:
            if cls != 'mix-ok':
                continue
            nmix += 1
            arch = le.parse_event(line)['src']
            ents = content.index(arch)
            e = ents.get(le.basename(s.name).casefold())
            if e and e[0] == le.basename(s.name):
                exact_case += 1
            if le.basename(s.name) != s.name:
                stripped += 1
            several[len(content.find(s.name))] += 1
    print(f'  {nmix} mix lookups; entry not found {total.counts["!mix-entry-none"]}, in several opened archives '
          f'{total.counts["!mix-entry-several"]}; same case {exact_case}, case differs {nmix - exact_case}; '
          f'NAME with a folder part {stripped}; archives holding the basename: {dict(sorted(several.items()))}')

    # d. lookups with no open
    print('\n## d. lookups with no open')
    exts = data_extensions(content)
    written = {r: {le.basename(e['target'].split(':', 1)[1]).casefold()
                   for e in (le.parse_event(t) for _, _, t in trans[r]) if e and e['ev'] == 'write'} for r in runs}
    dc, dn, ex = collections.Counter(), collections.defaultdict(set), collections.defaultdict(list)
    for r in runs:
        for s, cls, line in reps[r].lookups:
            if 'missing' not in cls:
                continue
            c = classify_missing(s.name, content, exts, written[r])
            dc[c] += 1
            dn[c].add(s.name.casefold())
            if len(ex[c]) < 8 and s.name not in ex[c]:
                ex[c].append(s.name)
    for c in sorted(dc):
        print(f'  {c}: {dc[c]} lookups, {len(dn[c])} names; e.g. {ex[c]}')
    if dc['in-archive'] or dc['loose-exists']:
        failed.append(f'missing names the data has: {dc["in-archive"]} in an archive, {dc["loose-exists"]} loose')
    # the content caveat: loose files of the instance's own output folder, hashed from client_data's copy
    out_loads, raw = 0, 0
    for r in runs:
        seen = set()
        for _, _, t in trans[r]:
            e = le.parse_event(t)
            if e and e['ev'] == 'write':
                seen.add(le.basename(e['target']).casefold())
            elif e and e['ok'] and e['src'].lower().startswith('data:client\\output\\'):
                out_loads += 1
                raw += le.basename(e['src']).casefold() in seen
    print(f'  loads from data:client\\output\\: {out_loads}, of them after the same run wrote the file: {raw}')
    with open(os.path.join(args.out, 'missing-names.json'), 'w', encoding='utf-8') as f:
        json.dump({c: sorted(v) for c, v in dn.items()}, f, indent=1)

    # e. scenario patterns
    print('\n## e. scenario patterns')
    if not os.path.isdir(os.path.join(HERE, 'e2e')):
        failed.append('no scenario folder')
    pats = scenario_patterns()
    left = sorted(p for p in pats if p in OLD_PATTERNS or (not re.match(r'(\(\?i\))?\^', p)
                                                           and re.search(r'disposition|\.ini|\.mix|ABANIM|CreateFile', p)))
    if left:
        failed.append(f'scenario patterns on CreateFileA lines: {left}')
    nsteps, npats = 0, 0
    for pat, steps in sorted(OLD_PATTERNS.items()):
        rx = re.compile(pat)
        hits = [r for r in runs if any(rx.search(t) for _, _, t in orig[r] if t.startswith('CreateFileA('))]
        new = rewrite(pat)
        nsteps += steps
        npats += 1
        same, differ = 0, []
        if new:
            nx = re.compile(new)
            for r in runs:
                fa = {f for f, _, t in orig[r] if t.startswith('CreateFileA(') and rx.search(t)}
                # what e2e matches: a binding (b) run's own logged lines, else the derivation
                fb = {f for f, _, t in ev[r] if nx.search(t)}
                if not fa and not fb:
                    continue
                if fa == fb:
                    same += 1
                else:
                    differ.append(f'{os.path.relpath(r, args.store)}: only old {sorted(fa - fb)[:5]} only new {sorted(fb - fa)[:5]}')
        held = len(pats.get(new, ())) if new else 0
        other = sum(1 for r in runs if origin[r] != 'logged' for _, _, t in orig[r]
                    if not t.startswith('CreateFileA(') and rx.search(t))
        print(f'  {steps:2} steps  {pat!r} -> {new!r}: runs with matches {len(hits)}, same frames {same}, '
              f'differ {len(differ)}; steps holding the rewrite {held}'
              + (f', also matches {other} non-CreateFileA lines' if other else ''))
        for d in differ[:5]:
            print(f'      {d}')
        if differ or not new:
            failed.append(f'scenario pattern {pat!r}')
    new_steps = sum(len(pats.get(n, ())) for n in {rewrite(p) for p in OLD_PATTERNS})
    print(f'  {npats} patterns, {nsteps} steps; the scenarios hold the rewrites in {new_steps} steps')
    if new_steps != nsteps:
        failed.append(f'the scenarios hold the rewrites in {new_steps} steps, not {nsteps}')

    # f. e2e's live derivation
    print('\n## f. live derivation (e2e: loadevents.Live)')
    bad = 0
    for r in runs:
        live = le.Live(le.run_roots(r, content))
        got = []
        for fr, k, t in orig[r]:
            got += live.feed(fr, k, t)
        got += live.translator.finish()
        want = [(fr, k, t) for fr, k, t in trans[r] if le.parse_event(t) is not None]
        got_k = [(fr, k, no_content(t)) for fr, k, t in got]
        want_k = [(fr, k, no_content(t)) for fr, k, t in want]
        if got_k != want_k or live.binding != 'derived':
            bad += 1
            i = next((i for i, (x, y) in enumerate(zip(got_k, want_k)) if x != y), min(len(got_k), len(want_k)))
            print(f'  DIFF {os.path.relpath(r, args.store)}: line {i} live {got_k[i:i + 1]} batch {want_k[i:i + 1]}')
    print(f'  {len(runs) - bad} of {len(runs)} runs: the live lines are the batch lines, order and frames')
    if bad:
        failed.append(f'live derivation differs in {bad} runs')

    # g. a binding (b) run's own lines against the derivation of its own probes
    print('\n## g. logged vs translated (binding (b) runs)')
    ng = collections.Counter()
    for r in runs:
        if origin[r] != 'logged':
            continue
        name = os.path.relpath(r, args.store)
        for src in (False, True):
            d = le.compare(ev[r], trans[r], src, ('logged', 'derived'))
            ng[(src, not d)] += 1
            if d:
                failed.append(f'logged vs translated {name}{" (SRC)" if src else ""}')
                print(f'  DIFF {name}{" (SRC)" if src else ""}: {len(d)} frames, first {d[0][0]}: '
                      f'logged only {sorted(d[0][1].elements(), key=str)[:3]} '
                      f'derived only {sorted(d[0][2].elements(), key=str)[:3]}')
    print(f'  {ng[(False, True)]} of {nb_runs} binding (b) runs: logged lines equal the derived ones; with SRC '
          f'{ng[(True, True)]} of {nb_runs}')

    print('\n## verdict')
    for f in failed:
        print(f'  FAIL: {f}')
    print('  FAIL' if failed else '  every check holds')
    return 1 if failed else 0


def no_content(text):
    """A load line without SIZE and HASH (e2e's live derivation reads no game data: `? ?`)."""
    e = le.parse_event(text)
    if e and e['ev'] == 'load' and e['ok']:
        return f'load: {e["name"]} = ok {e["src"]}'
    return text


def per_frame_count(events):
    return sum(1 for _, _, t in events if t.startswith('load: '))


if __name__ == '__main__':
    sys.exit(main())
