"""What agent sessions cost, from Claude Code's local transcripts: run at the end of a phase (AGENTS.md).

    python tools/agentcost.py [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--root DIR] [--match TEXT] [--json]

Reads ~/.claude/projects/*EnB-TestBench*/*.jsonl (--root: another projects folder), one row per session: model,
model calls, tokens re-read from the cache, written to it and output, the largest context, commands agents_guard.py
refuses (polling, a hand-detached run) and reads of images. FLAG marks a session that broke docs/runner.md: a
context past 200K tokens, such a command, or an image read.
--match keeps the sessions whose opening (the brief) names TEXT (a coordinator's thread id: its children). Reads transcripts
only; never prints their text. Other providers keep no such transcripts here.
"""
import argparse
import glob
import json
import os
import re
import sys

CONTEXT_LIMIT = 200_000
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agents_guard  # noqa: E402   the one rule for what counts as polling or detaching

IMAGE = re.compile(r'\.(?:png|bmp|jpe?g|tga|dds)"', re.I)


def session(path, match=None):
    """One transcript's totals, or None if it is outside --match or has no model call."""
    with open(path, encoding='utf-8', errors='replace') as f:
        text = f.read()
    if match and match not in text[:200_000]:                 # the brief: the session's opening records
        return None
    lines = text.splitlines()
    row = dict(session=os.path.basename(path)[:8], model='', first='', calls=0, cache_read=0, cache_write=0,
               output=0, max_context=0, polls=0, image_reads=0)
    seen = set()
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        row['first'] = row['first'] or (r.get('timestamp') or '')[:16]
        m = r.get('message') or {}
        if r.get('type') != 'assistant':
            continue
        u = m.get('usage')
        if u and m.get('id') not in seen:
            seen.add(m.get('id'))
            row['calls'] += 1
            row['model'] = m.get('model') or row['model']
            read, write = u.get('cache_read_input_tokens') or 0, u.get('cache_creation_input_tokens') or 0
            row['cache_read'] += read
            row['cache_write'] += write
            row['output'] += u.get('output_tokens') or 0
            row['max_context'] = max(row['max_context'], read + write + (u.get('input_tokens') or 0))
        for b in m.get('content') or []:
            if isinstance(b, dict) and b.get('type') == 'tool_use':
                arg = json.dumps(b.get('input'))
                if b.get('name') in ('Bash', 'PowerShell'):
                    row['polls'] += agents_guard.refusal((b.get('input') or {}).get('command') or '') is not None
                row['image_reads'] += b.get('name') == 'Read' and bool(IMAGE.search(arg))
    if not row['calls']:
        return None
    row['flag'] = (row['max_context'] > CONTEXT_LIMIT or row['polls'] > 0 or row['image_reads'] > 0)
    return row


def collect(root, since=None, until=None, match=None):
    rows = []
    for path in glob.glob(os.path.join(root, '*EnB-TestBench*', '*.jsonl')):
        row = session(path, match)
        if row and (not since or row['first'][:10] >= since) and (not until or row['first'][:10] <= until):
            rows.append(row)
    return sorted(rows, key=lambda r: -r['cache_read'])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--since')
    ap.add_argument('--until')
    ap.add_argument('--match')
    ap.add_argument('--root', default=os.path.join(os.path.expanduser('~'), '.claude', 'projects'))
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    rows = collect(args.root, args.since, args.until, args.match)
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    m = 1_000_000
    for r in rows:
        print(f"{'FLAG' if r['flag'] else '    '} {r['session']} {r['first']} {r['model'][:20]:<20} calls={r['calls']:<5} "
              f"read={r['cache_read'] / m:.1f}M write={r['cache_write'] / m:.2f}M out={r['output'] / m:.2f}M "
              f"maxctx={r['max_context'] // 1000}K polls={r['polls']} images={r['image_reads']}")
    total = sum(r['cache_read'] for r in rows)
    print(f'agentcost: {len(rows)} sessions, {total / m:.1f}M tokens re-read, '
          f'{sum(r["flag"] for r in rows)} flagged (context > {CONTEXT_LIMIT // 1000}K, polling or an image read)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
