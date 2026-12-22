"""The movie log (test-plan C16, MV-01): the binkw32.dll logging proxy's build and its log's reader and comparison.

    python tools/harness/movielog.py gen [--dll PATH]     regenerate binkw32log.c's forwarded-export block
    python tools/harness/movielog.py build [--pool K]     binkw32log.c -> build/binkw32log/binkw32.dll (VC6 VM)
    python tools/harness/movielog.py summary LOG          the movies, event counts, presents and frames
    python tools/harness/movielog.py compare A B [--cross-decoder]
                                                          two logs, present for present
    python tools/harness/movielog.py check LOG MANIFEST   the log's copy hashes against a decoder manifest
                                                          (bikref.py manifest: 565, the client's format)

LOG is a movie.jsonl (e2e.py --movie leaves it in the run folder) or a run folder holding one. The proxy
(tools/harness/binkw32log.c, its docstring has the schema) is placed by clientrun.Inst.use_movie_log in an instance.

compare: every event of both logs, in order, with its client frame "f" and all its fields (the movie frame number,
BinkWait's answer, the pixel hash), "i" left out: the movie frame index per present is exact, and for one decoder
the pixels are. --cross-decoder (two different decoders): the "hash" fields are left out and the verdict says so;
everything else stays exact. No tolerance.

Exit 0 SAME, 1 DIFF, 2 NOT COMPARABLE (no log, a broken or cut line, no client frame, a proxy that missed an
export, nothing to compare: no movie opened or no frame copied, or a copy without a hash when hashes are compared).
"""
import argparse
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(HERE, 'binkw32log.c')
OUT_DIR = os.environ.get('ENB_BINKW32LOG_OUT') or os.path.join(REPO, 'build', 'binkw32log')
LOG_NAME = 'movie.jsonl'
sys.path.insert(0, HERE)
import audiolog         # noqa: E402  (the PE export reader and the decorated names' C form)


class NotComparable(Exception):
    pass


def real_dll():
    import machine
    return os.path.join(machine.get('client_data'), 'release', 'binkw32.dll')


# ------------------------------------------------------------------ gen / build

def logged_names(text=None):
    """The C names binkw32log.c writes out itself."""
    if text is None:
        with open(SRC, encoding='utf-8') as f:
            text = f.read()
    text = re.sub(r'/\* GENERATED-BEGIN.*?GENERATED-END \*/', '', text, flags=re.S)
    return set(re.findall(r'^D [\w *]*?__stdcall \*?(Bink\w+)\(', text, flags=re.M))


def generated_block(names, logged):
    """The C block for the export names NAMES: a pointer each, a naked jump for every one not in LOGGED, the table.
    The logged exports are declared (BinkSetSoundSystem compares against the BinkOpenDirectSound jump)."""
    lines = ['/* GENERATED-BEGIN: python tools/harness/movielog.py gen (from the game\'s binkw32.dll exports) */']
    table, seen = [], set()
    for name in names:
        conv, cname, nbytes = audiolog.c_form(name)
        if conv != '__stdcall':
            raise SystemExit(f'{name}: not a __stdcall export')
        lines.append(f'static FARPROC p_{cname};')
        table.append(f'    {{"{name}", &p_{cname}}},')
        if cname in logged:
            seen.add(cname)
            continue
        args = ', '.join(f'int a{k}' for k in range(nbytes // 4)) or 'void'
        lines.append(f'D __declspec(naked) void {conv} {cname}({args}) {{ __asm jmp dword ptr [p_{cname}] }}')
    if logged - seen:
        raise SystemExit(f'binkw32log.c writes out names the DLL does not export: {sorted(logged - seen)}')
    lines.append('static const struct { const char *name; FARPROC *p; } Table[] = {')
    lines += table
    lines += ['};', '/* GENERATED-END */']
    return '\n'.join(lines)


def gen(dll):
    names = [n for _, n in audiolog.exports(dll)]
    with open(SRC, encoding='utf-8') as f:
        text = f.read()
    block = generated_block(names, logged_names(text))
    new = re.sub(r'/\* GENERATED-BEGIN.*?GENERATED-END \*/', lambda m: block, text, flags=re.S)
    with open(SRC, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)
    print(f'{SRC}: {len(names)} exports, {len(logged_names(text))} logged')


def build(pool):
    import machine
    sys.path.insert(0, machine.enb('tools', 'vc6'))      # VC6 builds the proxy (the EnB tree's tools)
    import vc6
    os.makedirs(OUT_DIR, exist_ok=True)
    shutil.copy(SRC, os.path.join(OUT_DIR, 'binkw32log.c'))     # what it was built from (builds.py)
    for f in ('binkw32.dll', 'build.log', 'exports.txt'):
        if os.path.exists(os.path.join(OUT_DIR, f)):
            os.remove(os.path.join(OUT_DIR, f))

    def go():
        w = vc6.WORK + '\\binkw32log'
        vc6.run_bat([f'if exist "{w}" rmdir /s /q "{w}"', f'mkdir "{w}"'])
        vc6.scp(os.path.join(OUT_DIR, 'binkw32log.c'), vc6.remote(w + '\\binkw32log.c'))
        vc6.run_bat([f'cd /d "{w}"',
                     'cl /nologo /c /MT /O2 /W3 binkw32log.c > build.log 2>&1',
                     'link /nologo /dll /machine:ix86 /out:binkw32.dll binkw32log.obj kernel32.lib >> build.log 2>&1',
                     'dumpbin /exports binkw32.dll > exports.txt 2>&1'])
        for f in ('binkw32.dll', 'build.log', 'exports.txt'):
            try:
                vc6.scp(vc6.remote(w + '\\' + f), os.path.join(OUT_DIR, f))
            except BaseException as e:      # noqa: BLE001 - report what the VM produced
                print(f'{f}: not copied ({e})')
        vc6.ssh(f'cmd /c rmdir /s /q "{w}"', check=False)

    if pool:
        import importer as I
        with I.pool_lease(pool):
            go()
    else:
        go()
    log = os.path.join(OUT_DIR, 'build.log')
    if os.path.exists(log):
        with open(log, encoding='latin1') as f:
            print(f.read().strip()[-1500:])
    built = os.path.join(OUT_DIR, 'binkw32.dll')
    if not os.path.exists(built):
        raise SystemExit('no binkw32.dll built')
    mine, real = {n for _, n in audiolog.exports(built)}, {n for _, n in audiolog.exports(real_dll())}
    print(f'exports: {len(mine)} built, {len(real)} real; missing {sorted(real - mine)[:10]}, '
          f'extra {sorted(mine - real)[:10]}')
    if mine != real:
        raise SystemExit('the export names differ from the real DLL\'s')


# ------------------------------------------------------------------ the log

def load(path):
    """The events of a movie.jsonl (or of the run folder holding one), the header first. Raises NotComparable."""
    if os.path.isdir(path):
        path = os.path.join(path, LOG_NAME)
    try:
        with open(path, encoding='utf-8') as f:
            lines = f.read().split('\n')
    except (OSError, UnicodeDecodeError) as e:
        raise NotComparable(f'{path}: {e}') from e
    if lines and lines[-1] == '':
        lines.pop()
    else:
        raise NotComparable(f'{path}: the last line is cut')
    events = []
    for k, line in enumerate(lines, 1):
        try:
            events.append(json.loads(line))
        except ValueError as e:
            raise NotComparable(f'{path}:{k}: not JSON') from e
    if not events or events[0].get('ev') != 'log' or events[0].get('name') != 'binkw32log':
        raise NotComparable(f'{path}: no binkw32log header')
    if events[0].get('missing'):
        raise NotComparable(f'{path}: the proxy missed {events[0]["missing"]} export(s) of the real DLL')
    for k, e in enumerate(events):
        if e.get('i') != k:
            raise NotComparable(f'{path}:{k + 1}: event index {e.get("i")} where {k} was expected (lines lost)')
        if k and not isinstance(e.get('f'), int):
            raise NotComparable(f'{path}:{k + 1}: no client frame "f" (the d3d8 proxy was not loaded)')
    return events


def _require_content(path, events, hashes):
    if not any(e.get('ev') == 'open' and e.get('ok') for e in events):
        raise NotComparable(f'{path}: NOTHING COMPARED: no movie opened')
    copies = [e for e in events if e.get('ev') == 'copy']
    if not copies:
        raise NotComparable(f'{path}: NOTHING COMPARED: no frame copied')
    if hashes and any(not e.get('hash') for e in copies):
        raise NotComparable(f'{path}: a copy without a pixel hash (a layout the proxy cannot size)')


def _strip(e, cross):
    return {k: v for k, v in e.items() if k != 'i' and not (cross and k == 'hash')}


def compare(a, b, cross=False):
    """(None, stats) when the two logs' events are equal, else ((index, event of A or None, of B or None), stats)."""
    ea = [_strip(e, cross) for e in a[1:]]
    eb = [_strip(e, cross) for e in b[1:]]
    stats = {'events': len(ea), 'presents': len({e['f'] for e in ea}),
             'copies': sum(e['ev'] == 'copy' for e in ea),
             'frames': len({e['n'] for e in ea if e['ev'] == 'copy'})}
    for k, (x, y) in enumerate(zip(ea, eb)):
        if x != y:
            return (k + 1, x, y), stats
    if len(ea) != len(eb):
        k = min(len(ea), len(eb))
        return (k + 1, ea[k] if k < len(ea) else None, eb[k] if k < len(eb) else None), stats
    return None, stats


def check(events, manifest):
    """(mismatches [(f, n, log hash, manifest hash)], copies checked) of the log's 565 copy hashes against the
    decoder manifest's frames. Raises NotComparable for another movie or a copy that is not a whole-frame 565."""
    opens = [e for e in events if e.get('ev') == 'open' and e.get('ok')]
    if not opens:
        raise NotComparable('NOTHING COMPARED: no movie opened')
    for o in opens:
        if (o['w'], o['h'], o['frames']) != (manifest['width'], manifest['height'], manifest['frame_count']) \
                or o['file'] != manifest['file'].lower():
            raise NotComparable(f'the log plays {o["file"]} {o["w"]}x{o["h"]} {o["frames"]} frames, the manifest is '
                                f'{manifest["file"]}')
    want = {fr['n']: fr['rgb565'] for fr in manifest['frames']}
    bad, count = [], 0
    for e in events:
        if e.get('ev') != 'copy':
            continue
        if e['flags'] & 15 != 10 or e['rows'] != manifest['height'] or e['x'] or e['y']:
            raise NotComparable(f'f={e["f"]}: a copy that is not a whole 565 frame')
        count += 1
        if e.get('hash') != want.get(e['n']):
            bad.append((e['f'], e['n'], e.get('hash'), want.get(e['n'])))
    if not count:
        raise NotComparable('NOTHING COMPARED: no frame copied')
    return bad, count


def summary(events):
    kinds = {}
    for e in events[1:]:
        kinds[e['ev']] = kinds.get(e['ev'], 0) + 1
    lines = [f'{len(events) - 1} events: ' + ', '.join(f'{k} {v}' for k, v in sorted(kinds.items()))]
    for e in events[1:]:
        if e['ev'] == 'open':
            lines.append(f'open f={e["f"]} {e["file"]} ' + (f'{e["w"]}x{e["h"]} {e["frames"]} frames '
                         f'{e["rate"]}/{e["rate_div"]} fps' if e['ok'] else 'FAILED'))
    copies = [e for e in events if e.get('ev') == 'copy']
    if copies:
        lines.append(f'copies: movie frames {copies[0]["n"]}..{copies[-1]["n"]} at client frames '
                     f'{copies[0]["f"]}..{copies[-1]["f"]}, {len({e["n"] for e in copies})} distinct')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    g = sub.add_parser('gen')
    g.add_argument('--dll')
    b = sub.add_parser('build')
    b.add_argument('--pool', type=int, default=0)
    s = sub.add_parser('summary')
    s.add_argument('log')
    c = sub.add_parser('compare')
    c.add_argument('a')
    c.add_argument('b')
    c.add_argument('--cross-decoder', action='store_true')
    k = sub.add_parser('check')
    k.add_argument('log')
    k.add_argument('manifest')
    a = ap.parse_args(argv)
    if a.cmd == 'gen':
        return gen(a.dll or real_dll())
    if a.cmd == 'build':
        return build(a.pool)
    try:
        if a.cmd == 'summary':
            print(summary(load(a.log)))
            return 0
        if a.cmd == 'check':
            with open(a.manifest, encoding='utf-8') as f:
                manifest = json.load(f)
            bad, count = check(load(a.log), manifest)
            if bad:
                f_, n, got, want = bad[0]
                print(f'MOVIE DIFF {len(bad)} of {count} copies; first at f={f_} movie frame {n}: {got} != {want}')
                return 1
            print(f'MOVIE SAME {count} copies equal to the manifest\'s 565 frames')
            return 0
        ea, eb = load(a.a), load(a.b)
        _require_content(a.a, ea, not a.cross_decoder)
        _require_content(a.b, eb, not a.cross_decoder)
        first, st = compare(ea, eb, a.cross_decoder)
    except (NotComparable, OSError, ValueError, KeyError) as e:
        print(f'MOVIE NOT COMPARABLE: {e}')
        return 2
    pixels = 'NOT COMPARED (--cross-decoder)' if a.cross_decoder else 'exact'
    if first:
        k, x, y = first
        print(f'MOVIE DIFF at event {k}:\n  A {json.dumps(x)}\n  B {json.dumps(y)}')
        return 1
    print(f'MOVIE SAME events={st["events"]} presents={st["presents"]} copies={st["copies"]} '
          f'movie_frames={st["frames"]} pixels={pixels}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
