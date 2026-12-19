"""The agent policy: one source for every provider (AGENTS.md, .agents/skills), with Claude's copies kept in step.

    python tools/agents.py sync     # copy .agents/skills/*/SKILL.md to .claude/skills/, removing stale copies
    python tools/agents.py check    # exit 1 on drift (tools/test_agents.py runs it in CI)

AGENTS.md is the canonical policy; CLAUDE.md only imports it ('@AGENTS.md'). Edit the canonical skill, then sync.
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, '.agents', 'skills')
DST = os.path.join(ROOT, '.claude', 'skills')


def skills(base):
    if not os.path.isdir(base):
        return {}
    return {n: os.path.join(base, n, 'SKILL.md') for n in sorted(os.listdir(base))
            if os.path.isfile(os.path.join(base, n, 'SKILL.md'))}


def read(path):
    with open(path, 'rb') as f:
        return f.read().replace(b'\r\n', b'\n')


def problems():
    out = []
    claude = os.path.join(ROOT, 'CLAUDE.md')
    if not os.path.isfile(claude) or read(claude).strip() != b'@AGENTS.md':
        out.append("CLAUDE.md must be exactly '@AGENTS.md'")
    if not os.path.isfile(os.path.join(ROOT, 'AGENTS.md')):
        out.append('AGENTS.md is missing')
    src, dst = skills(SRC), skills(DST)
    if not src:
        out.append('no canonical skills in .agents/skills')
    for name, path in src.items():
        head = read(path).split(b'\n', 3) + [b'', b'']
        if head[0] != b'---' or head[1] != b'name: ' + name.encode():
            out.append(f'{name}: SKILL.md must open with --- and name: {name}')
        if name not in dst or read(dst[name]) != read(path):
            out.append(f'{name}: .claude/skills copy differs; run python tools/agents.py sync')
    for name in dst:
        if name not in src:
            out.append(f'{name}: .claude/skills has no canonical source; run python tools/agents.py sync')
    return out


def sync():
    src = skills(SRC)
    if os.path.isdir(DST):
        for name in os.listdir(DST):
            stale = os.path.join(DST, name)
            if name not in src:
                shutil.rmtree(stale) if os.path.isdir(stale) else os.remove(stale)
    for name, path in src.items():
        os.makedirs(os.path.join(DST, name), exist_ok=True)
        with open(os.path.join(DST, name, 'SKILL.md'), 'wb') as f:
            f.write(read(path))
    return len(src)


def main(argv):
    if argv[1:] == ['sync']:
        print(f'{sync()} skills synced')
        return 0
    if argv[1:] == ['check']:
        p = problems()
        print('\n'.join(p) if p else 'agent policy in step')
        return 1 if p else 0
    print(__doc__.strip())
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
