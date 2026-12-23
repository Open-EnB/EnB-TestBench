"""The offline movie decoder comparison (test-plan C16, MV-02): every .bik through the game's binkw32.dll and through
ffmpeg, frame for frame, and the frame-hash manifest a native decoder is checked against with no Bink present.

    python tools/harness/bikref.py compare [--bik FILE] [--dll PATH] [--candidates-every N] [--out DIR]
                                            decode with both and report; also writes the manifest
    python tools/harness/bikref.py manifest [--bik FILE] [--dll PATH] [--out DIR]     Bink only
    python tools/harness/bikref.py check REFERENCE.json CANDIDATE.json                two manifests

Without --bik: every .bik (distinct content) under machine.py's client_data and ea_data Data folders and the retail
install. The DLL is retail_install's release\\binkw32.dll. Both are read in place. Output in .work/movie/ (game
content's hashes and figures: not committed). Needs Windows, MSVC x86 (the helper bikdump.c, built into build/bikdump/),
ffmpeg and ffprobe on PATH and, for compare, numpy.

The manifest ("enb-movie-manifest" 1): width, height, frame_count, rate / rate_div, frames [{n, t (seconds, the
movie's own (n-1)*rate_div/rate), y, u, v, rgb565, bgrx, audio_bytes}], audio {rate, channels, format, samples (per
channel), sha256 of the whole PCM}. Every frame hash is FNV-1a 64 of the visible pixels, rows top down, no padding:
y (w x h), u and v (w/2 x h/2: Cb and Cr), rgb565 (little endian, what the client uploads and what movie.jsonl's
"copy" hashes), bgrx (bytes B, G, R, 0). A native decoder writes the same file for the fields it has; check compares
those, names the ones it lacks as NOT COMPARED and never uses a tolerance.

compare reports, per frame, PSNR per channel (null: equal) and the maximum absolute error, for:
    planes       ffmpeg's decoded Y, U, V against Bink's own planes
    bink_tables  Bink's conversion restated (bink_rgb below) on ffmpeg's planes, against Bink's 32-bit and 565 output
    swscale      ffmpeg's own bgra and rgb565le output
    matrices     BT.601 / BT.709, limited / full range, chroma replicated or interpolated, rounded (every Nth frame)
and for the audio: sample counts, offset, SNR and the samples that differ by more than one step of 16 bits.
Exit 0 (a report, not a gate: it sets no threshold); 2 when nothing could be compared. check: 0 SAME, 1 DIFF,
2 NOT COMPARABLE.
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

SRC = os.path.join(HERE, 'bikdump.c')
HELPER_DIR = os.path.join(REPO, 'build', 'bikdump')
OUT = os.path.join(REPO, '.work', 'movie')
FORMAT = 'enb-movie-manifest'
FRAME_FIELDS = ('y', 'u', 'v', 'rgb565', 'bgrx', 'audio_bytes')
HEAD_FIELDS = ('width', 'height', 'frame_count', 'rate', 'rate_div')
AUDIO_FIELDS = ('rate', 'channels', 'samples', 'sha256')


class NotComparable(Exception):
    pass


# ------------------------------------------------------------------ Bink's conversion, restated

def bink_rgb(y, u, v):
    """Bink 1.0's YUV -> RGB as binkw32.dll (SHA-256 8a7afe9b...) does it, found by matching its 32-bit output
    against its own planes: BT.601 limited range in truncating tables, the luma term clamped at 0 only (not at 235),
    each chroma term truncated toward zero on its own, the sum clamped to 0..255. numpy arrays (chroma already at
    full size: each sample covers its 2x2 block); returns (r, g, b) int32. The 565 form is its truncation."""
    import numpy as np
    yt = np.maximum(0, np.floor(1.164383 * (y.astype(np.float64) - 16))).astype(np.int32)
    cu = u.astype(np.float64) - 128
    cv = v.astype(np.float64) - 128

    def t(x):
        return np.trunc(x).astype(np.int32)
    return (np.clip(yt + t(1.596027 * cv), 0, 255),
            np.clip(yt - t(0.391762 * cu) - t(0.812968 * cv), 0, 255),
            np.clip(yt + t(2.017253 * cu), 0, 255))


def to565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def expand565(x):
    """(r, g, b) 8-bit of 565 words, by bit replication."""
    r, g, b = x >> 11, (x >> 5) & 63, x & 31
    return (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)


MATRICES = {            # name: (ky, rv, gu, gv, bu, luma offset)
    'bt601-limited': (255 / 219, 1.596027, 0.391762, 0.812968, 2.017232, 16),
    'bt601-full': (1.0, 1.402, 0.344136, 0.714136, 1.772, 0),
    'bt709-limited': (255 / 219, 1.792741, 0.213249, 0.532909, 2.112402, 16),
    'bt709-full': (1.0, 1.5748, 0.187324, 0.468124, 1.8556, 0),
}


def matrix_rgb(y, u, v, name):
    import numpy as np
    ky, rv, gu, gv, bu, off = MATRICES[name]
    yy = ky * (y.astype(np.float32) - off)
    cu, cv = u.astype(np.float32) - 128, v.astype(np.float32) - 128

    def r(x):
        return np.clip(np.floor(x + 0.5), 0, 255).astype(np.int32)
    return r(yy + rv * cv), r(yy - gu * cu - gv * cv), r(yy + bu * cu)


def upsample(c, bilinear):
    """A chroma plane at twice the size: replicated, or interpolated between centred samples (MPEG-1 siting)."""
    import numpy as np
    if not bilinear:
        return np.repeat(np.repeat(c, 2, 0), 2, 1)
    a = c.astype(np.float32)
    for axis in (0, 1):
        n = a.shape[axis]
        prev = np.take(a, np.r_[0, 0:n - 1], axis=axis)
        nxt = np.take(a, np.r_[1:n, n - 1], axis=axis)
        lo, hi = 0.75 * a + 0.25 * prev, 0.75 * a + 0.25 * nxt
        shape = list(a.shape)
        shape[axis] *= 2
        a = np.stack([lo, hi], axis=axis + 1).reshape(shape)
    return a


def error(a, b):
    """(PSNR in dB over 8-bit, None when equal; maximum absolute error) of two arrays."""
    import numpy as np
    d = a.astype(np.float64) - b.astype(np.float64)
    mse = float(np.mean(d * d))
    return (None if mse == 0 else round(10 * math.log10(255 * 255 / mse), 3)), int(round(float(np.max(np.abs(d)))))


def rgb_error(got, want):
    """{'r': [psnr, maxabs], 'g': ..., 'b': ...} of two (r, g, b) triples."""
    return {k: list(error(x, y)) for k, x, y in zip('rgb', got, want)}


def summarize(per_frame):
    """{channel: {'exact_frames', 'frames', 'min_psnr', 'mean_psnr' (of the unequal frames), 'max_abs'}}."""
    out = {}
    for ch in (per_frame[0] if per_frame else {}):
        vals = [f[ch] for f in per_frame]
        unequal = [p for p, _ in vals if p is not None]
        out[ch] = {'frames': len(vals), 'exact_frames': len(vals) - len(unequal),
                   'min_psnr': min(unequal) if unequal else None,
                   'mean_psnr': round(sum(unequal) / len(unequal), 3) if unequal else None,
                   'max_abs': max(m for _, m in vals)}
    return out


def audio_compare(bink, other, rate, max_lag=1 << 16):
    """BINK int16 [n, ch] against OTHER float [n, ch] in int16 units: counts, the lag (samples OTHER is behind, by
    cross-correlation of the first channel), SNR and the differences after OTHER is rounded and clipped to 16 bits."""
    import numpy as np
    n = min(len(bink), len(other))
    size = 1
    while size < min(n, 1 << 22) * 2:
        size *= 2
    a = bink[:size // 2, 0].astype(np.float64)
    c = other[:size // 2, 0].astype(np.float64)
    x = np.fft.irfft(np.fft.rfft(c, size) * np.conj(np.fft.rfft(a, size)), size)
    lags = np.r_[0:max_lag, -max_lag:0]
    lag = int(lags[np.argmax(x[lags])])
    a = bink[max(-lag, 0):].astype(np.float64)
    c = other[max(lag, 0):].astype(np.float64)
    m = min(len(a), len(c))
    a, c = a[:m], np.clip(np.floor(c[:m] + 0.5), -32768, 32767)
    d = a - c
    noise = float(np.sum(d * d))
    over = np.nonzero(np.max(np.abs(d), axis=1) > 1)[0]
    ranges = []
    for i in over.tolist():
        if ranges and i - ranges[-1][1] <= rate // 10:
            ranges[-1][1] = i
        else:
            ranges.append([i, i])
    return {'bink_samples': len(bink), 'other_samples': len(other), 'compared': m, 'offset': lag,
            'snr_db': None if noise == 0 else round(10 * math.log10(float(np.sum(a * a)) / noise), 2),
            'max_abs': int(np.max(np.abs(d))) if m else 0, 'differ': int(np.count_nonzero(d)),
            'over_one_step': int(np.count_nonzero(np.abs(d) > 1)),
            'over_one_step_seconds': [[round(s / rate, 3), round(e / rate, 3)] for s, e in ranges[:20]]}


# ------------------------------------------------------------------ the manifest

def check(ref, cand):
    """(mismatches [str], compared [field], not_compared [field]) of a candidate manifest against the reference."""
    for m in (ref, cand):
        if m.get('format') != FORMAT or m.get('version') != 1:
            raise NotComparable(f'not an {FORMAT} 1')
    bad, compared, missing = [], [], []
    for k in HEAD_FIELDS:
        if k not in cand:
            missing.append(k)
        elif ref[k] != cand[k]:
            bad.append(f'{k}: {ref[k]} != {cand[k]}')
    rf, cf = ref['frames'], cand.get('frames') or []
    if not rf or not cf:
        raise NotComparable('NOTHING COMPARED: no frames')
    if len(rf) != len(cf) or [f['n'] for f in rf] != [f.get('n') for f in cf]:
        bad.append(f'frames: {len(rf)} != {len(cf)} (or other frame numbers)')
    else:
        for k in FRAME_FIELDS:
            have = [k in f for f in rf]
            got = [k in f for f in cf]
            if not all(have) or not any(got):
                missing.append(k)
                continue
            if not all(got):
                bad.append(f'{k}: only {sum(got)} of {len(cf)} frames have it')
                continue
            diff = [a['n'] for a, b in zip(rf, cf) if a[k] != b[k]]
            compared.append(k)
            if diff:
                bad.append(f'{k}: {len(diff)} of {len(rf)} frames differ, first {diff[0]}')
    ra, ca = ref.get('audio') or {}, cand.get('audio') or {}
    for k in AUDIO_FIELDS:
        if k not in ra or k not in ca:
            missing.append('audio.' + k)
        else:
            compared.append('audio.' + k)
            if ra[k] != ca[k]:
                bad.append(f'audio.{k}: {ra[k]} != {ca[k]}')
    if not any(k in compared for k in ('y', 'u', 'v', 'rgb565', 'bgrx')):
        raise NotComparable('NOTHING COMPARED: no pixel field in both')
    return bad, compared, missing


# ------------------------------------------------------------------ decoding

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def helper():
    """build/bikdump/bikdump.exe, rebuilt when the source's copy beside it differs."""
    exe, copy = os.path.join(HELPER_DIR, 'bikdump.exe'), os.path.join(HELPER_DIR, 'bikdump.c')
    if os.path.isfile(exe) and os.path.isfile(copy) and sha256_file(copy) == sha256_file(SRC):
        return exe
    import test_aslr_rebase
    vcvars = test_aslr_rebase._find_vcvars32()
    if not vcvars:
        raise SystemExit('bikref: no MSVC x86 (vcvars32.bat) to build the 32-bit helper')
    os.makedirs(HELPER_DIR, exist_ok=True)
    if os.path.exists(exe):
        os.remove(exe)
    shutil.copy(SRC, copy)
    bat = os.path.join(HELPER_DIR, 'build.bat')
    with open(bat, 'w') as f:
        f.write(f'@call "{vcvars}" >nul 2>&1\n@cd /d "%~dp0"\n@cl /nologo /MT /O2 /W3 bikdump.c >build.log\n')
    subprocess.run(['cmd', '/c', bat], capture_output=True, check=False)
    if not os.path.isfile(exe):
        raise SystemExit(f'bikref: the helper did not build (see {HELPER_DIR}\\build.log)')
    return exe


def read_exact(stream, n, what):
    data = stream.read(n)
    if len(data) != n:
        raise NotComparable(f'{what}: the stream ended {n - len(data)} bytes short')
    return data


def bink_audio(exe, dll, bik):
    """(pcm bytes, [bytes per frame], {'rate', 'channels', 'bits', 'track_id'}) of track 0."""
    r = subprocess.run([exe, 'audio', dll, bik], capture_output=True, check=False)
    if r.returncode:
        raise NotComparable(f'bikdump audio: {r.stderr.decode(errors="replace").strip()[-300:]}')
    lines = r.stderr.decode().split('\n')
    rate, bits, channels, track, _ = map(int, lines[0].split()[1:])          # BinkOpenTrack's BINKTRACK
    info = {'rate': rate, 'bits': bits, 'channels': channels, 'track_id': track}
    sizes = [int(x.split()[1]) for x in lines[1:] if x.strip()]
    if sum(sizes) != len(r.stdout):
        raise NotComparable('bikdump audio: the packet sizes and the PCM disagree')
    return r.stdout, sizes, info


def probe(bik):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=index,codec_type,codec_name,sample_rate,'
                        'channels', '-show_entries', 'packet=stream_index,pts_time', '-of', 'json', bik],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def ffmpeg_raw(bik, pix_fmt):
    return subprocess.Popen(['ffmpeg', '-v', 'error', '-i', bik, '-map', '0:v:0', '-fps_mode', 'passthrough',
                             '-f', 'rawvideo', '-pix_fmt', pix_fmt, '-'], stdout=subprocess.PIPE)


def decode(exe, dll, bik, work, on_frame):
    """Runs the helper over BIK; on_frame(n, r565 bytes, bgrx bytes, planes bytes) per frame. Returns
    (width, height, frames, rate, rate_div, [(n, rgb565, bgrx, y, u, v, kept565_equals_full)])."""
    hashes = os.path.join(work, 'hashes.txt')
    w, h = bik_size(bik)
    sizes = (w * h * 2, w * h * 4, w * h + 2 * (w // 2) * (h // 2))
    with open(os.path.join(work, 'helper.err'), 'wb') as err:
        p = subprocess.Popen([exe, 'video', dll, bik, hashes], stdout=subprocess.PIPE, stderr=err)
        try:
            n = 0
            while True:
                first = p.stdout.read(sizes[0])
                if not first:
                    break
                if len(first) != sizes[0]:
                    raise NotComparable('bikdump: a cut frame')
                n += 1
                full = read_exact(p.stdout, sizes[1], 'bikdump')
                planes = read_exact(p.stdout, sizes[2], 'bikdump')
                if on_frame:
                    on_frame(n, first, full, planes)
        finally:
            p.stdout.close()
            if p.wait() and sys.exc_info()[0] is None:
                with open(os.path.join(work, 'helper.err'), errors='replace') as f:
                    raise NotComparable(f'bikdump: exit {p.returncode}: {f.read().strip()[-300:]}')
    with open(hashes) as f:
        lines = f.read().split('\n')
    head = lines[0].split()
    mw, mh, frames, rate, div = map(int, head[1:6])
    rows = []
    for line in lines[1:]:
        if line:
            n_, h565, h32, hy, h2, h3, same = line.split()
            # the decoder's memory holds Cr before Cb: u is the third plane, v the second
            rows.append((int(n_), h565, h32, hy, h3, h2, int(same)))
    if (mw, mh) != (w, h) or len(rows) != frames or n != frames:
        raise NotComparable(f'bikdump: {n} frames of {frames}')
    return mw, mh, frames, rate, div, rows


def bik_size(path):
    """(width, height) of a .bik's header."""
    with open(path, 'rb') as f:
        head = f.read(28)
    if head[:3] != b'BIK':
        raise NotComparable(f'{path}: not a Bink 1 file')
    return int.from_bytes(head[20:24], 'little'), int.from_bytes(head[24:28], 'little')


def make_manifest(bik, dll, frames_meta, audio):
    w, h, frames, rate, div, rows = frames_meta
    pcm, sizes, info = audio if audio else (b'', [], None)
    out = {'format': FORMAT, 'version': 1, 'file': os.path.basename(bik), 'bik_sha256': sha256_file(bik),
           'decoder': f'binkw32.dll {sha256_file(dll)}', 'width': w, 'height': h, 'frame_count': frames, 'rate': rate,
           'rate_div': div,
           'frames': [dict({'n': n, 't': round((n - 1) * div / rate, 6), 'y': y, 'u': u, 'v': v, 'rgb565': a,
                            'bgrx': b}, **({'audio_bytes': sizes[n - 1]} if info else {}))
                      for n, a, b, y, u, v, _ in rows]}
    if info:
        out['audio'] = dict(info, format='s16le' if info['bits'] == 16 else 'u8',
                            samples=len(pcm) // (info['channels'] * info['bits'] // 8),
                            sha256=hashlib.sha256(pcm).hexdigest())
    return out


def run_compare(exe, dll, bik, every, work):
    import numpy as np
    w, h = bik_size(bik)
    cw, ch = w // 2, h // 2
    procs = {f: ffmpeg_raw(bik, f) for f in ('yuv420p', 'bgra', 'rgb565le')}
    per = {}
    counts = {'ffmpeg_frames_short': 0}

    def add(key, value):
        per.setdefault(key, []).append(value)

    def frame(n, r565, bgrx, planes):
        yuv = procs['yuv420p'].stdout.read(w * h + 2 * cw * ch)
        rgb = procs['bgra'].stdout.read(w * h * 4)
        s565 = procs['rgb565le'].stdout.read(w * h * 2)
        if len(yuv) != w * h + 2 * cw * ch or len(rgb) != w * h * 4 or len(s565) != w * h * 2:
            counts['ffmpeg_frames_short'] += 1
            return
        f = np.frombuffer(yuv, np.uint8)
        b = np.frombuffer(planes, np.uint8)
        y = f[:w * h].reshape(h, w)
        u = f[w * h:w * h + cw * ch].reshape(ch, cw)
        v = f[w * h + cw * ch:].reshape(ch, cw)
        add('planes', {'y': list(error(y, b[:w * h].reshape(h, w))),
                       'u': list(error(u, b[w * h + cw * ch:].reshape(ch, cw))),
                       'v': list(error(v, b[w * h:w * h + cw * ch].reshape(ch, cw)))})
        full = np.frombuffer(bgrx, np.uint8).reshape(h, w, 4)
        want = tuple(full[..., k].astype(np.int32) for k in (2, 1, 0))
        k565 = np.frombuffer(r565, '<u2').reshape(h, w).astype(np.int32)
        want565 = expand565(k565)
        u2, v2 = upsample(u, False), upsample(v, False)
        got = bink_rgb(y, u2, v2)
        add('bink_tables', rgb_error(got, want))
        add('bink_tables_565', rgb_error(expand565(to565(*got)), want565))
        sw = np.frombuffer(rgb, np.uint8).reshape(h, w, 4)
        add('swscale', rgb_error(tuple(sw[..., k] for k in (2, 1, 0)), want))
        add('swscale_565', rgb_error(expand565(np.frombuffer(s565, '<u2').reshape(h, w).astype(np.int32)), want565))
        add('bink_565_truncates_32', rgb_error(expand565(to565(*want)), want565))
        if (n - 1) % every == 0:
            for bil in (False, True):
                cu, cv = (upsample(u, True), upsample(v, True)) if bil else (u2, v2)
                for name in MATRICES:
                    add(f'matrix {name} chroma={"bilinear" if bil else "nearest"}',
                        rgb_error(matrix_rgb(y, cu, cv, name), want))

    try:
        meta = decode(exe, dll, bik, work, frame)
        extra = {f: len(p.stdout.read()) for f, p in procs.items()}
    finally:
        for p in procs.values():
            p.kill()
            p.stdout.close()
            p.wait()
    frames = meta[2]
    info = probe(bik)
    video = next(s for s in info['streams'] if s['codec_type'] == 'video')
    pts = [float(p['pts_time']) for p in info['packets'] if p['stream_index'] == video['index']]
    rate, div = meta[3], meta[4]
    report = {'frames': {'bink': frames, 'ffmpeg': frames - counts['ffmpeg_frames_short']
                         + extra['yuv420p'] // (w * h + 2 * cw * ch), 'ffprobe_video_packets': len(pts)},
              'timestamps': {'rate': rate, 'rate_div': div, 'max_abs_difference_s':
                             round(max((abs(t - k * div / rate) for k, t in enumerate(pts)), default=0), 9)},
              'kept_565_buffer_equals_a_full_copy': sum(r[6] for r in meta[5]),
              'summary': {k: summarize(v) for k, v in per.items()}, 'candidates_every': every, 'per_frame': per}
    return meta, report


def movies():
    """Every .bik (distinct content) of the machine config's data folders and the retail install."""
    import machine
    seen, out = set(), []
    for root in (os.path.join(machine.get('client_data'), 'Data'), os.path.join(machine.get('ea_data'), 'Data'),
                 machine.get('retail_install')):
        for top, dirs, files in os.walk(root):
            dirs.sort()
            for f in sorted(files):
                if f.lower().endswith('.bik'):
                    p = os.path.join(top, f)
                    sha = sha256_file(p)
                    if sha not in seen:
                        seen.add(sha)
                        out.append(p)
    return out


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, separators=(',', ':'))


def brief(report):
    lines = [f'  frames {report["frames"]}', f'  timestamps {report["timestamps"]}',
             f'  kept 565 buffer = full copy in {report["kept_565_buffer_equals_a_full_copy"]} frames']
    for key, chans in report['summary'].items():
        lines.append(f'  {key}: ' + '; '.join(
            f'{c} exact {s["exact_frames"]}/{s["frames"]}' + ('' if s['min_psnr'] is None else
            f' psnr min {s["min_psnr"]} mean {s["mean_psnr"]}') + f' maxabs {s["max_abs"]}' for c, s in chans.items()))
    if 'audio' in report:
        lines.append(f'  audio {report["audio"]}')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('compare', 'manifest'):
        s = sub.add_parser(name)
        s.add_argument('--bik')
        s.add_argument('--dll')
        s.add_argument('--out', default=OUT)
        if name == 'compare':
            s.add_argument('--candidates-every', type=int, default=16,
                           help='the matrix candidates are measured on every Nth frame (default 16; 1: all)')
    c = sub.add_parser('check')
    c.add_argument('reference')
    c.add_argument('candidate')
    a = ap.parse_args(argv)
    if a.cmd == 'check':
        try:
            with open(a.reference, encoding='utf-8') as f:
                ref = json.load(f)
            with open(a.candidate, encoding='utf-8') as f:
                cand = json.load(f)
            bad, compared, missing = check(ref, cand)
        except (NotComparable, OSError, ValueError, KeyError) as e:
            print(f'MANIFEST NOT COMPARABLE: {e}')
            return 2
        note = f' compared={",".join(compared)}' + (f' NOT COMPARED={",".join(missing)}' if missing else '')
        print(('MANIFEST DIFF ' + '; '.join(bad) if bad else 'MANIFEST SAME') + note)
        return 1 if bad else 0
    import machine
    dll = a.dll or os.path.join(machine.get('retail_install'), 'release', 'binkw32.dll')
    biks = [a.bik] if a.bik else movies()
    if not biks:
        print('bikref: NOTHING COMPARED: no .bik found')
        return 2
    exe = helper()
    status = 0
    for bik in biks:
        bik = os.path.abspath(bik)
        stem = f'{os.path.splitext(os.path.basename(bik))[0].lower()}-{sha256_file(bik)[:8]}'
        try:
            with tempfile.TemporaryDirectory() as work:
                report = None
                if a.cmd == 'compare':
                    meta, report = run_compare(exe, dll, bik, max(1, a.candidates_every), work)
                else:
                    meta = decode(exe, dll, bik, work, None)
                has_audio = any(s['codec_type'] == 'audio' for s in probe(bik)['streams'])
                audio = bink_audio(exe, dll, bik) if has_audio else None
            manifest = make_manifest(bik, dll, meta, audio)
            write_json(os.path.join(a.out, stem + '.manifest.json'), manifest)
            print(f'{bik}: {meta[0]}x{meta[1]} {meta[2]} frames {meta[3]}/{meta[4]} fps; manifest '
                  f'{os.path.join(a.out, stem + ".manifest.json")}')
            if report is None:
                continue
            if audio and audio[2]['bits'] == 16:
                import numpy as np
                ch = audio[2]['channels']
                other = subprocess.run(['ffmpeg', '-v', 'error', '-i', bik, '-map', '0:a:0', '-f', 'f32le', '-'],
                                       capture_output=True, check=True).stdout
                report['audio'] = audio_compare(np.frombuffer(audio[0], '<i2').reshape(-1, ch),
                                                np.frombuffer(other, '<f4').reshape(-1, ch) * 32768.0,
                                                audio[2]['rate'])
            report['bik_sha256'], report['decoder'] = manifest['bik_sha256'], manifest['decoder']
            report['ffmpeg'] = subprocess.run(['ffmpeg', '-version'], capture_output=True, text=True,
                                              check=True).stdout.split('\n')[0]
            write_json(os.path.join(a.out, stem + '.report.json'), report)
            print(brief(report))
            print(f'  report {os.path.join(a.out, stem + ".report.json")}')
        except (NotComparable, OSError, subprocess.CalledProcessError) as e:
            print(f'{bik}: NOT COMPARABLE: {e}')
            status = 2
    return status


if __name__ == '__main__':
    sys.exit(main())
