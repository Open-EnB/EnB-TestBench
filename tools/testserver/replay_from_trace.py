"""Extracts a recorded avatar's sector sessions into a .replay file for the test server (tools/testserver).

    python tools/testserver/replay_from_trace.py CAPTURE.pcapng|TRACE.jsonl --out FILE [--avatar-index N] [--name NAME]

A capture is decoded first with the store's n7trace (machine.py n7trace, <baselines>/tools/n7trace/n7trace.exe; N7TRACE overrides);
the decoded trace is kept beside FILE. Matches Antares.Replay's RecordingReader: EA recordings use ea:* channels
(ClientToServer / ServerToClient), Net-7 recordings use proxy:* channels (ClientToProxy / ProxyToClient, skipping
sessions where the proxy sent nothing after LOGIN). Sector sessions are grouped by LOGIN's AvatarIdLow and sorted
by LOGIN time; each message's time is milliseconds since its session's LOGIN.
"""
import argparse
from datetime import datetime, timedelta
import json
import os
import re
import struct
import subprocess
import sys

HARNESS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'harness')


def n7trace_exe():
    """machine.py n7trace: the store's tools/n7trace/n7trace.exe unless N7TRACE or machine.json names another."""
    sys.path.insert(0, HARNESS)
    import machine
    return machine.get('n7trace')


def _parse_iso(text):
    # Python 3.10 fromisoformat accepts at most 6 fractional digits (.NET writes 7)
    m = re.sub(r'(\.\d{6})\d+', r'\1', text.strip())
    return datetime.fromisoformat(m)


def _login_date(payload):
    if len(payload) < 68 + 40 + 17:
        return None
    raw = payload[108:125].decode('ascii', 'replace')
    try:
        return datetime.strptime(raw, '%m/%d/%y %H:%M:%S')
    except ValueError:
        return None


def _sector_of(to_sector, msgs):
    if to_sector != 0:
        return to_sector
    for _, op, _, data in msgs:
        if op == 0x0042 and len(data) >= 70:
            return struct.unpack('<I', data[66:70])[0]
    return 0


def _avatar_name(sectors, avatar_id):
    all_msgs = [m for s in sectors for m in s['msgs']]
    ships = {struct.unpack('<i', data[:4])[0] for _, op, _, data in all_msgs if op == 0x0047 and len(data) >= 4}
    for _, op, _, data in all_msgs:
        if op == 0x0061 and len(data) >= 44 and struct.unpack('<i', data[:4])[0] in ships:
            first = data[4:24].split(b'\x00', 1)[0].decode('latin1').strip()
            last = data[24:44].split(b'\x00', 1)[0].decode('latin1').strip()
            if first:
                return f'{first} {last}' if last else first
    for _, op, _, data in all_msgs:
        if op == 0x00B2 and len(data) >= 36 and struct.unpack('<i', data[:4])[0] in ships:
            name = data[4:36].split(b'\x00', 1)[0].decode('latin1').strip()
            if name:
                return name
    return f'avatar 0x{avatar_id & 0xFFFFFFFF:08x}'


def extract_avatars(trace_path, meta_path=None, recording_name=None):
    """Reads trace_path (.trace.jsonl) and optional .json metadata -> list of avatar dicts sorted by first LOGIN."""
    meta = {}
    if meta_path and os.path.isfile(meta_path):
        meta = json.load(open(meta_path, encoding='utf-8'))
    is_ea = bool(meta.get('Reconstructed'))
    started = _parse_iso(meta['Started']) if (not is_ea and isinstance(meta.get('Started'), str)) else None

    by_channel = {}
    order = []
    for line in open(trace_path, encoding='utf-8'):
        if not line.strip():
            continue
        m = json.loads(line)
        ch = m['channel']
        if ch not in by_channel:
            by_channel[ch] = []
            order.append(ch)
        by_channel[ch].append(m)

    if not any(ch.startswith('ea:') for ch in order):
        is_ea_trace = False
    else:
        is_ea_trace = True
    kind = 'Ea' if (is_ea or is_ea_trace) else 'Net7'

    found = []
    for ch in order:
        if kind == 'Ea':
            if not ch.startswith('ea:'):
                continue
            c_dir, s_dir = 'ClientToServer', 'ServerToClient'
        else:
            if not ch.startswith('proxy:'):
                continue
            c_dir, s_dir = 'ClientToProxy', 'ProxyToClient'
        evs = by_channel[ch]
        first_c = next((e for e in evs if e['dir'] == c_dir and 'op' in e), None)
        if not first_c or int(first_c['op'], 16) != 0x0002:
            continue
        login_data = bytes.fromhex(first_c['data'])
        if len(login_data) < 24:
            continue
        av_low, to_sector = struct.unpack('>ii', login_data[16:24])
        login_t = float(first_c['t'])
        msgs = []
        for e in evs:
            if e['dir'] == s_dir and 'op' in e and float(e['t']) >= login_t:
                t_ms = max(0, round((float(e['t']) - login_t) * 1000))
                msgs.append((t_ms, int(e['op'], 16), e.get('name') or f"OPCODE_{int(e['op'], 16)}", bytes.fromhex(e['data'])))
        if kind == 'Net7' and not msgs:
            continue
        found.append({
            'avatar_id': av_low,
            'channel': ch,
            'sector_id': _sector_of(to_sector, msgs),
            'login_t': login_t,
            'login_date': _login_date(login_data),
            'dur_ms': msgs[-1][0] if msgs else 0,
            'msgs': msgs,
        })

    grouped = {}
    for s in found:
        grouped.setdefault(s['avatar_id'], []).append(s)

    avatars = []
    for av_id, sectors in grouped.items():
        sectors.sort(key=lambda s: s['login_t'])
        first = sectors[0]
        if started is not None:
            dt = started + timedelta(seconds=first['login_t'])
            date_text = dt.strftime('%Y-%m-%d %H:%M')
        elif first['login_date'] is not None:
            date_text = first['login_date'].strftime('%Y-%m-%d %H:%M')
        else:
            date_text = 'date unknown'
        avatars.append({
            'avatar_id': av_id,
            'name': _avatar_name(sectors, av_id),
            'date': date_text,
            'kind': kind,
            'file': recording_name or os.path.splitext(os.path.basename(trace_path))[0],
            'first_login_t': first['login_t'],
            'sectors': sectors,
        })
    avatars.sort(key=lambda a: a['first_login_t'])
    return avatars


def write_replay(avatar, out_path):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(f"# {avatar['file']} (tools/testserver/replay_from_trace.py)\n")
        f.write(f"avatar 0x{avatar['avatar_id'] & 0xFFFFFFFF:08x} {avatar['name']}\n")
        f.write(f"date {avatar['date']}\n")
        f.write(f"kind {avatar['kind']}\n")
        f.write(f"file {avatar['file']}\n")
        for s in avatar['sectors']:
            f.write(f"session {s['channel']} {s['sector_id']} {s['dur_ms']}\n")
            for t_ms, op, name, data in s['msgs']:
                f.write(f"{t_ms} s>c 0x{op:04x} {name} {data.hex()}\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source')
    ap.add_argument('--out', required=True)
    ap.add_argument('--avatar-index', type=int, default=0)
    ap.add_argument('--name', help='recording name stored in the header (e.g. ea/alex3)')
    a = ap.parse_args()
    trace = a.source
    meta = None
    if trace.lower().endswith('.pcapng'):
        meta = os.path.splitext(trace)[0] + '.json'
        trace = os.path.splitext(os.path.abspath(a.out))[0] + '.trace.jsonl'
        if not os.path.isfile(trace) or os.path.getmtime(trace) < os.path.getmtime(a.source):
            os.makedirs(os.path.dirname(os.path.abspath(trace)), exist_ok=True)
            r = subprocess.run([n7trace_exe(), 'decode', a.source, '--out', trace], capture_output=True, text=True)
            if r.returncode:
                raise SystemExit(f'n7trace decode failed: {r.stdout[-2000:]}{r.stderr[-2000:]}')
    else:
        stem = trace[:-len('.trace.jsonl')] if trace.lower().endswith('.trace.jsonl') else os.path.splitext(trace)[0]
        cand = stem + '.json'
        if os.path.isfile(cand):
            meta = cand
    rec_name = a.name or os.path.splitext(os.path.basename(a.source))[0]
    avatars = extract_avatars(trace, meta, rec_name)
    if a.avatar_index < 0 or a.avatar_index >= len(avatars):
        raise SystemExit(f'{a.source}: avatar-index {a.avatar_index} out of range (found {len(avatars)})')
    av = avatars[a.avatar_index]
    write_replay(av, a.out)
    total = sum(len(s['msgs']) for s in av['sectors'])
    print(f"{av['name']} ({av['date']}, {av['kind']}): {len(av['sectors'])} session(s), {total} messages -> {a.out}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
