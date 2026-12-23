"""The lengths Miles itself reports for a sample of the client data's sounds (test-plan phase 5, C-AUD-6's decoder).

    python tools/harness/mileslen.py [--per-category N] [--data DIR] [--mss DLL] [--out DIR]

An independent check for a decoder that replaces Miles (it must report Miles' integer len_ms). Offline: no client is
started, the game data and the install's mss32.dll are read in place, and mileslen_helper.c (built 32-bit with MSVC
into OUT) loads that DLL and loads each sound as the game does, never starting it.

The sample, repeatable: every .wav / .mp3 under DIR (loose files, then the entries of its MIX1 files in path order;
the first of a name wins) is classified by its own header into the categories of CATEGORIES; each category takes
the N names with the smallest SHA-256 of the lower-cased name. A sound in two picks is measured once.

Writes OUT/mileslen.json (default .work/mileslen) with, per sound, the audio log's key (mss32log.c: "hash:size" of a
memory sample, FNV-1a 64 of its bytes; the file name of a stream), the header facts and Miles' length in ms and
playback rate as a 2D sample and as a stream. Prints the file's SHA-256 and how many of the sample each candidate
formula gets right. The table holds game-derived data: it is never committed.
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import audiolog  # noqa: E402
import machine  # noqa: E402

HELPER_SRC = os.path.join(HERE, 'mileslen_helper.c')

CATEGORIES = ('mp3-id3', 'mp3-mpeg1', 'mp3-mpeg2', 'mp3-mpeg2.5', 'mp3-vbr', 'pcm-named-mp3', 'mp3-named-wav',
              'wav-float32', 'wav-pcm8', 'wav-pcm16', 'wav-adpcm')

_BITRATES = {1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),     # MPEG-1 layer III
             2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}         # MPEG-2 / 2.5 layer III
_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
_VERSION = {3: '1', 2: '2', 0: '2.5'}


def frame_at(data, at):
    """(length, version bits, bitrate kbit/s, sample rate, channels, samples) of a layer III frame at AT, else None."""
    if at + 4 > len(data) or data[at] != 0xFF or data[at + 1] & 0xE0 != 0xE0:
        return None
    ver, layer = (data[at + 1] >> 3) & 3, (data[at + 1] >> 1) & 3
    bi, ri = data[at + 2] >> 4, (data[at + 2] >> 2) & 3
    if ver == 1 or layer != 1 or bi in (0, 15) or ri == 3:
        return None
    kbit = _BITRATES[1 if ver == 3 else 2][bi]
    rate = _RATES[ver][ri]
    samples = 1152 if ver == 3 else 576
    length = samples // 8 * kbit * 1000 // rate + ((data[at + 2] >> 1) & 1)
    return length, ver, kbit, rate, 1 if data[at + 3] >> 6 == 3 else 2, samples


def mp3_info(data, start=0, end=None):
    """The header facts of the MPEG layer III stream in data[start:end], else None. A leading ID3v2 tag and a trailing
    ID3v1 tag are not audio. A Xing / Info / VBRI first frame holds no audio: not in `frames`."""
    end = len(data) if end is None else end
    at, id3v2, id3v1 = start, 0, 0
    if data[at:at + 3] == b'ID3' and at + 10 <= end:
        n = data[at + 6] << 21 | data[at + 7] << 14 | data[at + 8] << 7 | data[at + 9]
        id3v2 = 10 + n + (10 if data[at + 5] & 0x10 else 0)
        at += id3v2
    if end - start >= 128 and data[end - 128:end - 125] == b'TAG':
        id3v1, end = 128, end - 128
    first = None
    for k in range(at, min(end, at + 65536)):
        f = frame_at(data, k)
        if f and (k + f[0] >= end or frame_at(data, k + f[0])):     # two frames in a row: no false sync
            first, at = f, k
            break
    if not first:
        return None
    _, ver, _, rate, channels, samples = first
    info = {'mpeg': _VERSION[ver], 'rate': rate, 'channels': channels, 'id3v2': id3v2, 'id3v1': id3v1,
            'junk': at - start - id3v2, 'first_frame': at, 'xing': None, 'lame': None, 'delay': None, 'padding': None}
    side = (32 if channels == 2 else 17) if ver == 3 else (17 if channels == 2 else 9)
    tag = data[at + 4 + side:at + 8 + side]
    header_frame = False
    if tag in (b'Xing', b'Info'):
        info['xing'], header_frame = tag.decode(), True
        flags = struct.unpack_from('>I', data, at + 8 + side)[0] if at + 12 + side <= end else 0
        o = at + 12 + side + (4 if flags & 1 else 0) + (4 if flags & 2 else 0) + (100 if flags & 4 else 0) \
            + (4 if flags & 8 else 0)
        if flags & 1 and at + 16 + side <= end:
            info['xing_frames'] = struct.unpack_from('>I', data, at + 12 + side)[0]
        if data[o:o + 4] in (b'LAME', b'Lavf', b'Lavc'):
            info['lame'] = data[o:o + 9].decode('latin1').rstrip('\0 ')
            d = data[o + 21:o + 24]
            if len(d) == 3:
                info['delay'], info['padding'] = d[0] << 4 | d[1] >> 4, (d[1] & 15) << 8 | d[2]
    elif data[at + 36:at + 40] == b'VBRI':
        info['xing'], header_frame = 'VBRI', True
    frames, nbytes, kbit_sum, rates, k = 0, 0, 0, set(), at
    if header_frame:
        k += first[0]
    while k < end:
        f = frame_at(data, k)
        if not f or k + f[0] > end:
            break
        frames += 1
        nbytes += f[0]
        rates.add(f[2])
        kbit_sum += f[2]
        k += f[0]
    info.update(frames=frames, frame_bytes=nbytes, kbit_sum=kbit_sum, tail=end - k, bitrates=sorted(rates),
                first_bitrate=first[2], samples_per_frame=samples, vbr=len(rates) > 1)
    return info


def wav_info(data):
    """The fmt / data / fact facts of a RIFF WAVE image, else None."""
    if data[:4] != b'RIFF' or data[8:12] != b'WAVE':
        return None
    at, info = 12, {}
    while at + 8 <= len(data):
        cid, n = data[at:at + 4], struct.unpack_from('<I', data, at + 4)[0]
        if cid == b'fmt ' and n >= 16:
            tag, ch, rate, avg, align, bits = struct.unpack_from('<HHIIHH', data, at + 8)
            info.update(tag=tag, channels=ch, rate=rate, avg_bytes=avg, block_align=align, bits=bits)
        elif cid == b'data':
            info.update(data_at=at + 8, data_bytes=n, data_present=min(n, len(data) - at - 8))
        elif cid == b'fact' and n >= 4:
            info['fact_samples'] = struct.unpack_from('<I', data, at + 8)[0]
        at += 8 + n + (n & 1)
    return info if 'tag' in info and 'data_bytes' in info else None


def classify(name, data):
    """-> (categories, info). info['format']: 'wav' (info['wav']), 'mp3' (info['mp3']) or 'other'."""
    ext = os.path.splitext(name)[1].lower()
    cats = []
    w = wav_info(data)
    if w:
        info = {'format': 'wav', 'wav': w}
        pcm = w['tag'] == 1
        if pcm and ext == '.mp3':
            cats.append('pcm-named-mp3')
        if w['tag'] == 3 and w['bits'] == 32:
            cats.append('wav-float32')
        if pcm and w['bits'] in (8, 16):
            cats.append(f'wav-pcm{w["bits"]}')
        if w['tag'] in (2, 0x11):
            cats.append('wav-adpcm')
        if w['tag'] == 0x55:
            info['mp3'] = mp3_info(data, w['data_at'], w['data_at'] + w['data_present'])
            if ext == '.wav':
                cats.append('mp3-named-wav')
        return cats, info
    m = mp3_info(data)
    if not m:
        return cats, {'format': 'other'}
    if m['id3v2'] or m['id3v1']:
        cats.append('mp3-id3')
    cats.append(f'mp3-mpeg{m["mpeg"]}')
    if m['vbr'] or m['xing'] in ('Xing', 'VBRI'):
        cats.append('mp3-vbr')
    if ext == '.wav':
        cats.append('mp3-named-wav')
    return cats, {'format': 'mp3', 'mp3': m}


def pick(names_by_category, per_category):
    """The repeatable rule: each category's PER_CATEGORY names with the smallest SHA-256 of the lower-cased name."""
    key = lambda n: hashlib.sha256(n.lower().encode('utf-8')).hexdigest()   # noqa: E731
    return {c: sorted(names, key=key)[:per_category] for c, names in names_by_category.items()}


def corpus(data_dir):
    """Yield (name, bytes, source) of every .wav / .mp3 under data_dir, loose files first, the first of a name."""
    seen, mixes = set(), []
    for top, dirs, files in os.walk(data_dir):
        dirs.sort()
        for f in sorted(files):
            low = f.lower()
            p = os.path.join(top, f)
            if low.endswith(('.wav', '.mp3')) and low not in seen:
                seen.add(low)
                with open(p, 'rb') as fh:
                    yield f, fh.read(), os.path.relpath(p, data_dir)
            elif low.endswith('.mix'):
                mixes.append(p)
    for p in mixes:
        with open(p, 'rb') as fh:
            for name, off, size in audiolog._mix_entries(p):
                low = name.lower()
                if low.endswith(('.wav', '.mp3')) and low not in seen:
                    seen.add(low)
                    fh.seek(off)
                    yield name, fh.read(size), os.path.relpath(p, data_dir)


def half_up(num, den):
    return (2 * num + den) // (2 * den)


def half_even(num, den):
    q, r = divmod(num, den)
    return q + (2 * r > den or (2 * r == den and q % 2 == 1))


ROUNDINGS = (('round', half_up), ('round-even', half_even))      # exact halves up, or to even


def formulas(row):
    """{formula name: ms} candidates for one sound, from its header facts only."""
    out = {}
    w, m = row.get('wav'), row.get('mp3')
    if w and w['tag'] in (1, 3):
        unit = w['rate'] * w['channels'] * (w['bits'] // 8)
        if unit:                        # a header with a zero rate, channel count or sample size fits no formula
            out['wav: data*1000//(rate*ch*bytes)'] = w['data_present'] * 1000 // unit
            for word, rounded in ROUNDINGS:
                out[f'wav: {word}(data*1000/(rate*ch*bytes))'] = rounded(w['data_present'] * 1000, unit)
        if w['block_align'] and w['rate']:
            out['wav: (data//align)*1000//rate'] = (w['data_present'] // w['block_align']) * 1000 // w['rate']
    if m:
        br, size = m['first_bitrate'], row['size']
        out['mp3: size*8//first_kbit'] = size * 8 // br
        for word, rounded in ROUNDINGS:
            out[f'mp3: {word}(size*8/first_kbit)'] = rounded(size * 8, br)
            out[f'mp3: {word}((size-id3v2)*8/first_kbit)'] = rounded((size - m['id3v2']) * 8, br)
            if m['frames']:             # the mean over the frames: a bitrate counts as often as its frames
                out[f'mp3: {word}(size*8/mean_kbit)'] = rounded(size * 8 * m['frames'], m['kbit_sum'])
        out['mp3: (size-id3v2)*8//first_kbit'] = (size - m['id3v2']) * 8 // br
        out['mp3: (size-first_frame-id3v1)*8//first_kbit'] = (size - m['first_frame'] - m['id3v1']) * 8 // br
        out['mp3: frame_bytes*8//first_kbit'] = m['frame_bytes'] * 8 // br
        out['mp3: frames*spf*1000//rate'] = m['frames'] * m['samples_per_frame'] * 1000 // m['rate']
    return out


def score(rows, kind):
    """[(formula, hits, tried)] over the rows Miles loaded as KIND ('sample' or 'stream'), best first."""
    hits, tried = {}, {}
    for r in rows:
        if not r[kind]['ok']:
            continue
        for name, ms in formulas(r).items():
            tried[name] = tried.get(name, 0) + 1
            hits[name] = hits.get(name, 0) + (ms == r[kind]['ms'])
    return sorted(((n, hits[n], tried[n]) for n in tried), key=lambda x: (x[0][:3], -x[1], x[0]))


def build_helper(out_dir):
    """mileslen_helper.c -> OUT/mileslen_helper.exe with the local MSVC x86."""
    import test_aslr_rebase
    vcvars = test_aslr_rebase._find_vcvars32()
    if not vcvars:
        raise SystemExit('mileslen: no vcvars32.bat (MSVC x86) on this machine')
    shutil.copy(HELPER_SRC, os.path.join(out_dir, 'mileslen_helper.c'))
    bat = os.path.join(out_dir, 'build.bat')
    with open(bat, 'w', newline='\r\n') as f:
        f.write(f'@call "{vcvars}" >nul\n@cd /d "{out_dir}"\n'
                '@cl /nologo /MT /O2 /W3 /D_CRT_SECURE_NO_WARNINGS mileslen_helper.c /link user32.lib\n')
    r = subprocess.run(['cmd', '/c', bat], capture_output=True, text=True)
    exe = os.path.join(out_dir, 'mileslen_helper.exe')
    if r.returncode or not os.path.isfile(exe):
        raise SystemExit(f'mileslen: the helper did not build:\n{r.stdout}\n{r.stderr}')
    return exe


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--per-category', type=int, default=6)
    ap.add_argument('--data', help='the data folder (default: machine.py client_data\'s Data)')
    ap.add_argument('--mss', help='the real mss32.dll (default: the retail install\'s release\\mss32.dll)')
    ap.add_argument('--out', default=os.path.join(REPO, '.work', 'mileslen'))
    a = ap.parse_args(argv)
    data_dir = a.data or os.path.join(machine.get('client_data'), 'Data')
    mss = os.path.abspath(a.mss or os.path.join(machine.get('retail_install'), 'release', 'mss32.dll'))
    out_dir = os.path.abspath(a.out)
    files = os.path.join(out_dir, 'files')
    os.makedirs(out_dir, exist_ok=True)
    shutil.rmtree(files, ignore_errors=True)

    names_by_category, meta, total, other = {c: [] for c in CATEGORIES}, {}, 0, 0
    for name, data, source in corpus(data_dir):
        total += 1
        cats, info = classify(name, data)
        meta[name] = (info, source)
        other += info['format'] == 'other'
        for c in cats:
            names_by_category[c].append(name)
    picks = pick(names_by_category, a.per_category)
    wanted = sorted({n for ns in picks.values() for n in ns}, key=str.lower)

    exe = build_helper(out_dir)         # before any game file is copied out
    try:
        rows = measure(data_dir, wanted, meta, picks, files, exe, mss, out_dir)
    finally:
        shutil.rmtree(files, ignore_errors=True)        # copies of game files: never kept
    return report(rows, data_dir, mss, out_dir, total, other, names_by_category, picks, a.per_category)


def measure(data_dir, wanted, meta, picks, files, exe, mss, out_dir):
    """Copy the picked sounds to FILES, run the helper over them; the table's rows."""
    os.makedirs(files, exist_ok=True)
    rows = []
    for name, data, source in corpus(data_dir):
        if name not in wanted:
            continue
        with open(os.path.join(files, name), 'wb') as f:
            f.write(data)
        info = meta[name][0]
        rows.append(dict({'key': f'{audiolog.fnv64(data)}:{len(data)}', 'stream_key': name, 'size': len(data),
                          'source': source, 'categories': [c for c in CATEGORIES if name in picks[c]]}, **info))
    rows.sort(key=lambda r: r['stream_key'].lower())

    listing, result = os.path.join(out_dir, 'list.tsv'), os.path.join(out_dir, 'result.tsv')
    with open(listing, 'w', encoding='mbcs') as f:
        for i, r in enumerate(rows):
            f.write(f'{i}\t{r["stream_key"]}\t{os.path.join(files, r["stream_key"])}\n')
    p = subprocess.run([exe, mss, listing, result], capture_output=True, text=True, timeout=600)
    if p.returncode:
        raise SystemExit(f'mileslen: the helper failed (exit {p.returncode}): {p.stderr.strip()[-600:]}')
    got = {}
    with open(result) as f:
        for line in f:
            i, ok, ms, rate, mok, mms, mrate = map(int, line.split('\t'))
            got[i] = ({'ok': bool(ok), 'ms': ms, 'rate': rate}, {'ok': bool(mok), 'ms': mms, 'rate': mrate})
    if len(got) != len(rows):
        raise SystemExit(f'mileslen: {len(got)} of {len(rows)} sounds measured')
    for i, r in enumerate(rows):
        r['sample'], r['stream'] = got[i]
    return rows


def report(rows, data_dir, mss, out_dir, total, other, names_by_category, picks, per_category):
    """Write OUT/mileslen.json and print the summary."""

    with open(mss, 'rb') as f:
        mss_sha = hashlib.sha256(f.read()).hexdigest()
    doc = {'mss32_sha256': mss_sha, 'data': data_dir, 'sounds_in_data': total, 'unclassified': other,
           'categories': {c: {'in_data': len(names_by_category[c]), 'picked': len(picks[c])} for c in CATEGORIES},
           'per_category': per_category, 'sounds': rows}
    table = os.path.join(out_dir, 'mileslen.json')
    with open(table, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(doc, f, indent=1)
    with open(table, 'rb') as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    print(f'mileslen: {total} sounds in {data_dir}; {other} unclassified; {len(rows)} measured; mss32 {mss_sha[:16]}')
    for c in CATEGORIES:
        print(f'  {c:15} {len(picks[c]):3} of {len(names_by_category[c])}')
    for kind in ('sample', 'stream'):
        print(f'{kind}: {sum(r[kind]["ok"] for r in rows)} of {len(rows)} loaded')
        for name, h, n in score(rows, kind):
            print(f'  {h:3}/{n:<3} {name}')
    failed = [r['stream_key'] for r in rows if not r['sample']['ok'] or not r['stream']['ok']]
    if failed:
        print(f'Miles refused: {", ".join(failed)}')
    both = [r for r in rows if r['sample']['ok'] and r['stream']['ok']]
    print(f'sample and stream ms equal: {sum(r["sample"]["ms"] == r["stream"]["ms"] for r in both)} of {len(both)}')
    print(f'table: {table}\nsha256: {sha}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
