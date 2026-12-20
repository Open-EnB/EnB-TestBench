"""The client's datagrams with their send times (docs/test-server.md, "The client datagram file").

    python tools/testserver/datagrams.py join RUN

The test server's `[Log] Datagrams=1` writes RUN/datagrams.log, one line per datagram it read from the client on the
game's UDP sockets:

    t=<virtual ms read> cum=<game-socket bytes read so far, this datagram's included, and those counted lost> lost=<bytes counted lost so far> size=<bytes> ack=<0|1> svc=<name> ops=<opcodes|->

The server cannot know when the client sent a datagram; only the det network gate can. RUN/detnet_gate.txt has a row
`FRAMES T SENT ANSWER` for each sync that moved bytes: SENT is every byte the client had sent on all its sockets at the
sync at virtual ms T. A datagram whose `cum` is at most a row's SENT, and above the row before's, was sent in the
interval before that sync: its send time is that row's T (the first moment the gate saw it; it left the client after the
row before's T). `join` writes RUN/datagrams.txt, a header line and one line per datagram:

    sent_ms read_ms size ack_only opcodes

and prints how many lines it could not match: a datagram beyond the last gate row (or a run without detnet_gate.txt)
gets sent_ms `-`, a datagram read after the server counted client bytes lost (a sync that gave up on them: `lost=` above 0) gets its\nsent_ms marked `~` and is counted as UNCERTAIN, and a datagrams.log line that is not a datagram line is counted apart\nand left out.
"""
import argparse
import os
import re
import sys

LINE = re.compile(r'^t=(\d+) cum=(\d+)(?: lost=(\d+))? size=(\d+) ack=([01]) svc=(\S+) ops=(\S+)$')
HEADER = 'sent_ms read_ms size ack_only opcodes'


def read_gate(path):
    """[(T, SENT)] of detnet_gate.txt's rows in file order (a line that is not 'FRAMES T SENT ...' is skipped), or
    None without the file."""
    if not os.path.isfile(path):
        return None
    rows = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            w = line.split()
            if len(w) >= 3 and w[0].isdigit() and w[1].isdigit() and w[2].isdigit():
                rows.append((int(w[1]), int(w[2])))
    return rows


def read_datagrams(path):
    """([(read_ms, cum, size, ack, ops)], the count of lines that are not datagram lines)."""
    out, bad = [], 0
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.rstrip('\r\n')
            if not line:
                continue
            m = LINE.match(line)
            if not m:
                bad += 1
                continue
            out.append((int(m[1]), int(m[2]), int(m[4]), int(m[5]), m[7], int(m[3] or 0)))
    return out, bad


def match(datagrams, gate):
    """[(sent_ms or None, datagram)]: the T of the first gate row whose SENT reaches the datagram's cum."""
    rows = []
    for d in datagrams:
        sent = None
        for t, total in gate or ():
            if total >= d[1]:
                sent = t
                break
        rows.append((sent, d))
    return rows


def join(run):
    """Writes RUN/datagrams.txt; (datagram count, unmatched count, unparsed count, no gate file, uncertain count)."""
    log = os.path.join(run, 'datagrams.log')
    if not os.path.isfile(log):
        raise SystemExit(f'{log}: no such file (the scenario needs [Log] Datagrams=1)')
    datagrams, bad = read_datagrams(log)
    gate = read_gate(os.path.join(run, 'detnet_gate.txt'))
    rows = match(datagrams, gate)
    uncertain = 0
    with open(os.path.join(run, 'datagrams.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(HEADER + '\n')
        for sent, (read_ms, _cum, size, ack, ops, lost) in rows:
            text = '-' if sent is None else str(sent)
            if sent is not None and lost:
                text += '~'     # read after a short sync counted bytes lost: the match is not sure
                uncertain += 1
            f.write(f'{text} {read_ms} {size} {ack} {ops}\n')
    return len(rows), sum(1 for s, _ in rows if s is None), bad, gate is None, uncertain


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    j = sub.add_parser('join', help="add the send time from detnet_gate.txt to each line of RUN's datagrams.log")
    j.add_argument('run')
    a = ap.parse_args(argv)
    total, unmatched, bad, no_gate, uncertain = join(a.run)
    if no_gate:
        print('detnet_gate.txt: not in the run folder; no send time can be found')
    print(f'datagrams.txt: {total} datagram(s), {total - unmatched} matched, UNMATCHED {unmatched}'
          + (f', UNCERTAIN {uncertain} (sent_ms marked ~: read after the server counted client bytes lost)' if uncertain else '')
          + (f', {bad} line(s) of datagrams.log are not datagram lines and were left out' if bad else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
