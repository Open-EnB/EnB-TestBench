"""Joins stored conversations into the recording that e2e/_whole_route.scn plays, and writes its server scenarios.

    python tools/harness/make_route.py STORE/inputs/conversations tools/testserver/scenarios/live.ini OUT_DIR

writes whole_route.conv, whole_route.ini (live.ini + the recording + the cut) and whole_route_nodrop.ini (no cut) to
OUT_DIR. The joined recording holds the stored recordings' packets: keep OUT_DIR out of every repository."""
import hashlib
import os
import sys

PARTS = (('sp_dock', (1, 2, 3)), ('sp_gate', (1, 2)), ('ui_chat_rejoin', (1, 2)), ('ui_chat_rejoin', (2,)))
CHAT = '0x00a3'


def sessions(path):
    out = []
    for line in open(path, encoding='utf-8').read().splitlines():
        if line.startswith('session '):
            if line.split()[1] == 'global':
                raise SystemExit(f'{path}: a global session: not for this route')
            out.append([])
        elif line.startswith(('chatter', 'lookahead')):
            raise SystemExit(f'{path}: "{line}" would apply to all sessions')
        elif out and line and not line.startswith('#'):
            out[-1].append(line)
    return out


def main(folder, live, out):
    os.makedirs(out, exist_ok=True)
    text, n, sent = ['conv 1', 'source joined by make_route.py'], 0, []
    for name, wanted in PARTS:
        path = os.path.join(folder, name + '.conv')
        have = sessions(path)
        print(name, hashlib.sha256(open(path, 'rb').read()).hexdigest(), f'{len(have)} sessions')
        for k in wanted:
            n += 1
            text.append(f'session {name}#{k} 0')
            text += have[k - 1]
            sent += [(n, x.split()[4]) for x in have[k - 1] if x.split()[1:3] == ['c>s', CHAT]]
    conv = os.path.join(os.path.abspath(out), 'whole_route.conv')
    open(conv, 'w', encoding='utf-8', newline='\n').write('\n'.join(text) + '\n')
    hi = next(i for i, (s, p) in enumerate(sent, 1) if s == 7 and p.endswith('0200686900000000'))
    print(f'{n} sessions; chat requests a session', [sum(s == k for s, _ in sent) for k in range(1, n + 1)],
          f'; the chat line is number {hi}, the cut number {hi + 1}')
    base = open(live, encoding='utf-8').read().rstrip('\n') + '\n\n[Conversation]\nFile=' + conv.replace('\\', '/') + '\n'
    open(os.path.join(out, 'whole_route_nodrop.ini'), 'w', encoding='utf-8', newline='\n').write(base)
    open(os.path.join(out, 'whole_route.ini'), 'w', encoding='utf-8', newline='\n').write(
        base + f'\n[Drop]\nConnection=sector\nOpcode=0xA3\nCount={hi + 1}\nHow=close\nWhen=after\nReconnect=1\n')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
