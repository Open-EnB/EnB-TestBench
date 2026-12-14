"""The gadget keys of e2e/gadgets.txt from runs' gadget checks (test-plan C7).

python tools/harness/gadgetkeys.py RUN_DIR... [--apply] [--all]

A run with ENB_E2E_GADGETS=check writes, at every gadget click, which gadget a click at the gadgets.txt entry's
point goes to (e2e.log: 'gadget-check NAME X,Y: @KEY KEY [CLASS] (x0,y0)-(x1,y1) at PX,PY', the proxy's `at:X,Y`
probe; 'no gadget there' / 'no answer' when it found none). This collects those lines from the run folders given
(each RUN_DIR's e2e.log; a folder holding run folders is searched one level down) and prints, per entry, the keys
seen with their counts and a verdict:

  key       one key in every check, the entry has none: --apply writes it (` @KEY` after X Y)
  same      the entry's own key, seen again
  differs   the entry has another key than the one seen (never changed by --apply: look at the runs)
  several   more than one key across the checks (one entry clicked on several pages, or a point on a moving model)

A key seen beside misses still counts as one key: where the lookup finds no gadget for a key, e2e clicks the table's
point, as without one.
  generic   only a backdrop gadget answers there (a ViewButton, UIBackGadget): the point misses the gadget it names
  none      no gadget there / no answer only
  outside   the point lies outside the box the probe gave for the gadget it found (e2e would click the lookup's
            point instead and log OUTSIDE): listed with the box; still keyed by --apply when one key was seen

Without --all only the entries that the runs clicked are printed. --apply rewrites tools/harness/e2e/gadgets.txt in
place (LF, comments kept) for the `key` verdicts only.
"""
import collections
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GADGETS = os.path.join(HERE, 'e2e', 'gadgets.txt')
CHECK = re.compile(r'gadget-check (\S+) (\d+),(\d+): (?:@(\S+) .*?(?:\((\d+),(\d+)\)-\((\d+),(\d+)\) at \d+,\d+|not under any point)'
                   r'|(no gadget there|no answer))')
GENERIC = ('/ViewButton', '/UIBackGadget')


def logs(dirs):
    for d in dirs:
        own = os.path.join(d, 'e2e.log')
        if os.path.isfile(own):
            yield own
        else:
            yield from sorted(glob.glob(os.path.join(d, '*', 'e2e.log')))


def collect(dirs):
    """NAME -> Counter of key (or 'no gadget there' / 'no answer'), NAME -> {key: box or None}, NAME -> (x, y)."""
    seen = collections.defaultdict(collections.Counter)
    boxes = collections.defaultdict(dict)
    points = {}
    for log in logs(dirs):
        for line in open(log, encoding='utf-8', errors='replace'):
            m = CHECK.search(line)
            if not m:
                continue
            name, x, y = m.group(1), int(m.group(2)), int(m.group(3))
            points[name] = (x, y)
            if m.group(4):
                key = m.group(4)
                seen[name][key] += 1
                if m.group(5):
                    boxes[name][key] = tuple(int(m.group(i)) for i in range(5, 9))
                else:
                    boxes[name].setdefault(key, None)
            else:
                seen[name][m.group(9)] += 1
    return seen, boxes, points


def comment_split(line):
    """(body, '#' or '', comment): a comment starts at a '#' at the line's start or after a blank; a key's '#N' stays."""
    m = re.search(r'(?:^|\s)#', line)
    if not m:
        return line, '', ''
    at = line.index('#', m.start())
    return line[:at], '#', line[at + 1:]


def read_table():
    """gadgets.txt -> (lines, {NAME: (line index, x, y, key or None)})."""
    lines = open(GADGETS, encoding='utf-8').read().splitlines()
    table = {}
    for i, line in enumerate(lines):
        parts = comment_split(line)[0].split()
        if len(parts) >= 3 and parts[1].isdigit() and parts[2].isdigit():
            key = next((p[1:] for p in parts[3:] if p.startswith('@')), None)
            table[parts[0]] = (i, int(parts[1]), int(parts[2]), key)
    return lines, table


def verdict(name, counts, boxes, table):
    keys = [k for k in counts if k not in ('no gadget there', 'no answer')]
    own = table[name][3] if name in table else None
    if not keys:
        return 'none', None
    if len(keys) > 1:
        return 'several', None
    key = keys[0]
    if key.endswith(GENERIC):
        return 'generic', None
    if own:
        return ('same' if own == key else 'differs'), key
    return 'key', key


def outside(name, key, boxes, table):
    box = boxes[name].get(key) if key else None
    if name not in table or not key:
        return None
    if box is None:
        return 'not under any point'
    x, y = table[name][1], table[name][2]
    x0, y0, x1, y1 = box
    return None if x0 <= x <= x1 and y0 <= y <= y1 else f'({x0},{y0})-({x1},{y1})'


def main(argv):
    dirs = [a for a in argv if not a.startswith('--')]
    if not dirs:
        print(__doc__)
        return 2
    seen, boxes, points = collect(dirs)
    lines, table = read_table()
    tally = collections.Counter()
    apply = {}
    names = sorted(set(seen) | (set(table) if '--all' in argv else set()))
    for name in names:
        counts = seen.get(name, collections.Counter())
        if not counts:
            v, key = ('unkeyed, not clicked' if name in table and not table[name][3] else 'not clicked'), None
        else:
            v, key = verdict(name, counts, boxes, table)
        out = outside(name, key or (table[name][3] if name in table else None), boxes, table) if counts else None
        tally[v] += 1
        if out:
            tally['outside'] += 1
        if v == 'key':
            apply[name] = key
        where = '' if name in table else ' (not in gadgets.txt)'
        print(f'{v:8} {name}{where}: ' + ', '.join(f'{k} x{n}' for k, n in counts.most_common())
              + (f'; point {table[name][1]},{table[name][2]} OUTSIDE {out}' if out else ''))
    print(f'{len(names)} entries: ' + ', '.join(f'{n} {v}' for v, n in sorted(tally.items())))
    if '--apply' in argv and apply:
        for name, key in apply.items():
            i = table[name][0]
            body, sep, comment = comment_split(lines[i])
            lines[i] = f'{body.rstrip()} @{key}' + (f'  #{comment}' if sep else '')
        open(GADGETS, 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n')
        print(f'applied {len(apply)} keys to {GADGETS}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
