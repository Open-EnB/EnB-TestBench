"""A recorded conversation (docs/test-server.md section 12) from a live run's antprox log.

    python tools/testserver/conv_from_antprox.py ANTPROX_LOG --out FILE.conv [--name NAME]

The run is `e2e.py --live ... --antprox-arg=/DUMP:0000,0001,...,00ed` (every game opcode): antprox-rs then logs
each message's payload both ways on the sector link, 'Sending [0xOPCODE] via UDP, N bytes: HEX' for the client's
(as it went to Net-7) and 'Received [0xOPCODE] for the client, N bytes: HEX' for the server's (as the client got it,
after antprox's own changes). Each client LOGIN begins a sector session; a message's time is its milliseconds since
that LOGIN (antprox's clock: real time). antprox's own Net-7 messages (0x2000 and up) are left out; the names are
Net-7's opcode table's (EnB docs/data/packet-factory.txt, e2e.opcode_names), OP_XXXX where it has none.

antprox-rs from RS28 logs the login connections too ('Global #N [0xOPCODE] from the client, ...' and '... for the
client, ...': the global server's messages as the client got them, after antprox's GLOBAL_LOGIN stand-in and its
galaxy address rewrite). They become the file's `session global 0`, every login connection in order, a message's
time its milliseconds since the first of them; the test server then plays the global side from it (character
creation's name checks and results) instead of its script.
"""
import argparse
import datetime
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'harness'))

_LINE = re.compile(r'^(\d\d)/(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d)\.(\d{3})(?: \[\s*\d+\])? '
                   r'(?:(Sending) \[0x([0-9a-fA-F]{4})\] via UDP|(Received) \[0x([0-9a-fA-F]{4})\] for the client), '
                   r'(\d+) bytes: ?([0-9a-fA-F]*)\s*$')
_GLOBAL = re.compile(r'^(\d\d)/(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d)\.(\d{3})(?: \[\s*\d+\])? '
                     r'Global #(\d+) \[0x([0-9a-fA-F]{4})\] (from|for) the client, (\d+) bytes: ?([0-9a-fA-F]*)\s*$')
_SECTOR = re.compile(r'sector (\d{3,6})\b')
LOGIN = 0x0002


def stamp_ms(m):
    d, mo, y, h, mi, s, ms = (int(x) for x in m.group(1, 2, 3, 4, 5, 6, 7))
    t = datetime.datetime(2000 + y, mo, d, h, mi, s)
    return int(t.timestamp() * 1000) + ms


def parse(lines, names=None):
    """[{'label', 'sector', 'messages': [(ms, 'c>s'|'s>c', opcode, name, hex)]}] of an antprox log's lines; the login
    connections' messages, when the log has them, are the first, labelled 'global' (sector 0)."""
    names = names or {}
    sessions, start, sector = [], None, 0
    glob, gstart = {'label': 'global', 'sector': 0, 'messages': []}, None
    for line in lines:
        g = _GLOBAL.match(line.rstrip('\r\n'))
        if g:
            op, size, data = int(g.group(9), 16), int(g.group(11)), g.group(12).lower()
            if len(data) != 2 * size:
                raise ValueError(f'{line.strip()[:80]}: {size} bytes said, {len(data) // 2} given')
            t = stamp_ms(g)
            gstart = t if gstart is None else gstart
            glob['messages'].append((max(0, t - gstart), 'c>s' if g.group(10) == 'from' else 's>c', op,
                                     names.get(op, 'OP_%04X' % op), data))
            continue
        m = _LINE.match(line.rstrip('\r\n'))
        if not m:
            ms = _SECTOR.search(line) if 'sector' in line.lower() and 'redirect' in line.lower() else None
            if ms:
                sector = int(ms.group(1))
            continue
        client = m.group(8) is not None
        op = int(m.group(9) if client else m.group(11), 16)
        size, data = int(m.group(12)), m.group(13).lower()
        if op >= 0x2000:
            continue
        if len(data) != 2 * size:
            raise ValueError(f'{line.strip()[:80]}: {size} bytes said, {len(data) // 2} given')
        t = stamp_ms(m)
        if client and op == LOGIN:
            sessions.append({'label': f'antprox#{len(sessions) + 1}', 'sector': sector, 'messages': []})
            start = t
        if not sessions:
            continue                    # before the first sector LOGIN (the master's): not the sector's
        name = names.get(op, 'OP_%04X' % op)
        sessions[-1]['messages'].append((max(0, t - start), 'c>s' if client else 's>c', op, name, data))
    return ([glob] if glob['messages'] else []) + sessions


def write(sessions, out, source):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', encoding='ascii', newline='\n') as f:
        f.write('conv 1\n')
        f.write(f'source {source}\n')
        for s in sessions:
            f.write(f'session {s["label"]} {s["sector"]}\n')
            for t, d, op, name, data in s['messages']:
                f.write(f'{t} {d} 0x{op:04x} {name} {data or "-"}\n')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('log')
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv)
    import e2e
    with open(args.log, encoding='utf-8', errors='replace') as f:
        sessions = parse(f, e2e.opcode_names())
    if not any(s['label'] != 'global' for s in sessions):
        print(f'{args.log}: no sector LOGIN with its payload (was the run made with /DUMP of every opcode?)')
        return 1
    write(sessions, args.out, os.path.basename(args.log))
    for s in sessions:
        ups = sum(1 for m in s['messages'] if m[1] == 'c>s')
        print(f'{s["label"]} sector {s["sector"]}: {ups} client messages, {len(s["messages"]) - ups} server messages, '
              f'{s["messages"][-1][0] / 1000:.1f} s')
    print(args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
