"""The offline movie decoder comparison (test-plan C16, MV-02): every .bik through the game's binkw32.dll and through
ffmpeg, frame for frame, and the frame-hash manifest a native decoder is checked against with no Bink present.

    python tools/harness/bikref.py compare [--bik FILE] [--dll PATH] [--candidates-every N] [--out DIR]
                                            decode with both and report; also writes the manifest
    python tools/harness/bikref.py manifest [--bik FILE] [--dll PATH] [--out DIR]     Bink only
    python tools/harness/bikref.py check REFERENCE.json CANDIDATE.json                two manifests
    python tools/harness/bikref.py prove [--bik FILE] [--dll PATH]
                                            bink_rgb against the DLL's converter over every (Y, U, V)

Without --bik: every .bik (distinct content) under machine.py's client_data and ea_data Data folders and the retail
install. The DLL is retail_install's release\\binkw32.dll. Both are read in place. Output in .work/movie/ (game
content's hashes and figures: not committed). Needs Windows, MSVC x86 (the helper bikdump.c, built into build/bikdump/),
ffmpeg and ffprobe on PATH and, for compare, numpy.

The manifest ("enb-movie-manifest" 1): width, height, frame_count, rate / rate_div, frames [{n, t (seconds, the
movie's own (n-1)*rate_div/rate), y, u, v, rgb565, bgrx, audio_bytes}], audio {rate, channels, format, samples (per
channel), sha256 of the whole PCM}. Every frame hash is FNV-1a 64 of the visible pixels, rows top down, no padding:
y (w x h), u and v (w/2 x h/2: Cb and Cr), rgb565 (little endian, what the client uploads and what movie.jsonl's
"copy" hashes), bgrx (bytes B, G, R, 0). A native decoder writes the same file for the fields it has; width, height,
frame_count, rate and rate_div must be there; check compares the rest it has, names the ones it lacks as NOT
COMPARED and never uses a tolerance. Another frame count or numbering is a DIFF.

compare reports, per frame, PSNR per channel (null: equal) and the maximum absolute error, for:
    planes       ffmpeg's decoded Y, U, V against Bink's own planes
    bink_tables  Bink's conversion restated (bink_rgb below) on ffmpeg's planes, against Bink's 32-bit and 565 output
    swscale      ffmpeg's own bgra and rgb565le output
    matrices     BT.601 / BT.709, limited / full range, chroma replicated or interpolated, rounded (every Nth frame)
and for the audio: sample counts, offset, SNR and the samples that differ by more than one step of 16 bits.
Exit 0 (a report, not a gate: it sets no threshold); 2 when a comparison is not whole: nothing to compare, ffmpeg
failed or complained, a frame short or over, another packet count, or less audio than Bink's (more is reported).
check: 0 SAME, 1 DIFF, 2 NOT COMPARABLE. prove: 0 equal everywhere, 1 a difference, 2 NOT COMPARABLE.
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
FRAME_FIELDS = ('t', 'y', 'u', 'v', 'rgb565', 'bgrx', 'audio_bytes')
PIXEL_FIELDS = ('y', 'u', 'v', 'rgb565', 'bgrx')
HEAD_FIELDS = ('width', 'height', 'frame_count', 'rate', 'rate_div')
AUDIO_FIELDS = ('rate', 'channels', 'bits', 'format', 'samples', 'sha256')
# Bink's conversion in the DLL's own constants (_YUV_init's, over 32768): luma, R from V, G from U and V, B from U
KY, KRV, KGU, KGV, KBU = 38154, 52299, 12837, 26639, 66101
# prove's layouts: (which of the triple's parts runs fastest, rotation of Y over the 2x2 block, blocks shifted)
LAYOUTS = (('y', 0, 0), ('uv', 1, 1), ('y', 2, 2), ('uv', 3, 3))


class NotComparable(Exception):
    pass


# ------------------------------------------------------------------ Bink's conversion, restated

def bink_rgb(y, u, v):
    """Bink 1.0's YUV -> RGB as binkw32.dll (SHA-256 8a7afe9b...) does it, in integers. numpy arrays (chroma already
    at full size: each sample covers its 2x2 block); returns (r, g, b) int32. With T(x) = x / 32768 truncated toward
    zero, each chroma term on its own:

        yt = (max(0, Y - 16) * 38154) >> 15                 (no clamp at 235)
        R = clamp(yt + T(52299 * (V - 128)))
        G = clamp(yt - T(12837 * (U - 128)) - T(26639 * (V - 128)))
        B = clamp(yt + T(66101 * (U - 128)))                clamp: to 0..255

    565 is its truncation. `bikref.py prove` compares it with the DLL's converter over all 2^24 (Y, U, V)."""
    import numpy as np
    yt = (np.maximum(y.astype(np.int32) - 16, 0) * KY) >> 15
    cu = u.astype(np.int32) - 128
    cv = v.astype(np.int32) - 128

    def term(k, c):
        x = k * c
        return np.where(x < 0, -((-x) >> 15), x >> 15)
    return (np.clip(yt + term(KRV, cv), 0, 255),
            np.clip(yt - term(KGU, cu) - term(KGV, cv), 0, 255),
            np.clip(yt + term(KBU, cu), 0, 255))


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
    cross-correlation of the first channel; 0 for a silent one), SNR (None when equal, or Bink's is silent: see
    'silent') and the differences after OTHER is rounded and clipped to 16 bits."""
    import numpy as np
    if bink.shape[1:] != other.shape[1:]:
        raise NotComparable(f'audio: {bink.shape[1:]} channels against {other.shape[1:]}')
    n = min(len(bink), len(other), 1 << 22)
    if not n:
        raise NotComparable('NOTHING COMPARED: an empty audio track')
    size = 1
    while size < n * 2:
        size *= 2
    a = bink[:n, 0].astype(np.float64)
    c = other[:n, 0].astype(np.float64)
    x = np.fft.irfft(np.fft.rfft(c, size) * np.conj(np.fft.rfft(a, size)), size)
    reach = min(max_lag, n - 1)
    lags = np.r_[0:reach + 1, -reach:0]
    lag = int(lags[np.argmax(x[lags])])
    a = bink[max(-lag, 0):].astype(np.float64)
    c = other[max(lag, 0):].astype(np.float64)
    m = min(len(a), len(c))
    a, c = a[:m], np.clip(np.floor(c[:m] + 0.5), -32768, 32767)
    d = a - c
    noise, signal = float(np.sum(d * d)), float(np.sum(a * a))
    over = np.nonzero(np.max(np.abs(d), axis=1) > 1)[0]
    ranges = []
    for i in over.tolist():
        if ranges and i - ranges[-1][1] <= rate // 10:
            ranges[-1][1] = i
        else:
            ranges.append([i, i])
    return {'bink_samples': len(bink), 'other_samples': len(other), 'compared': m, 'offset': lag,
            'snr_db': None if not noise or not signal else round(10 * math.log10(signal / noise), 2),
            'silent': not signal, 'max_abs': int(np.max(np.abs(d))), 'differ': int(np.count_nonzero(d)),
            'over_one_step': int(np.count_nonzero(np.abs(d) > 1)),
            'over_one_step_seconds': [[round(s / rate, 3), round(e / rate, 3)] for s, e in ranges[:20]]}


# ------------------------------------------------------------------ the manifest

def check(ref, cand):
    """(mismatches [str], compared [field], not_compared [field]) of a candidate manifest against the reference."""
    for m in (ref, cand):
        if not isinstance(m, dict) or m.get('format') != FORMAT or m.get('version') != 1:
            raise NotComparable(f'not an {FORMAT} 1')
        frames = m.get('frames')
        if not isinstance(frames, list) or not frames or not all(isinstance(f, dict) for f in frames):
            raise NotComparable('NOTHING COMPARED: no frames')
        if not isinstance(m.get('audio', {}), dict):
            raise NotComparable('audio is not an object')
        lacks = [k for k in HEAD_FIELDS if m.get(k) is None]
        if lacks:
            raise NotComparable(f'header without {", ".join(lacks)}')
    bad = [f'{k}: {ref[k]} != {cand[k]}' for k in HEAD_FIELDS if ref[k] != cand[k]]
    compared, missing = [], []
    rf, cf = ref['frames'], cand['frames']
    if [f.get('n') for f in rf] != [f.get('n') for f in cf]:
        bad.append(f'frames: {len(rf)} != {len(cf)}, or other frame numbers')
    else:
        for k in FRAME_FIELDS:
            have = [f.get(k) is not None for f in rf]
            got = [f.get(k) is not None for f in cf]
            if not all(have) or not any(got):
                missing.append(k)
                continue
            if not all(got):
                bad.append(f'{k}: only {sum(got)} of {len(cf)} frames have it')
                continue
            diff = [a.get('n') for a, b in zip(rf, cf) if a[k] != b[k]]
            compared.append(k)
            if diff:
                bad.append(f'{k}: {len(diff)} of {len(rf)} frames differ, first {diff[0]}')
    ra, ca = ref.get('audio', {}), cand.get('audio', {})
    for k in AUDIO_FIELDS:
        if ra.get(k) is None or ca.get(k) is None:
            missing.append('audio.' + k)
        else:
            compared.append('audio.' + k)
            if ra[k] != ca[k]:
                bad.append(f'audio.{k}: {ra[k]} != {ca[k]}')
    if not bad and not any(k in compared for k in PIXEL_FIELDS):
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


def ffmpeg_raw(bik, pix_fmt, err):
    return subprocess.Popen(['ffmpeg', '-v', 'error', '-i', bik, '-map', '0:v:0', '-fps_mode', 'passthrough',
                             '-f', 'rawvideo', '-pix_fmt', pix_fmt, '-'], stdout=subprocess.PIPE, stderr=err)


def against_ffmpeg(exe, dll, bik, work, pix_fmt, size, on_frame):
    """One pass in lockstep: the helper's decode beside ffmpeg's frames of PIX_FMT (SIZE bytes each), so at most the
    two run. on_frame(n, ffmpeg's bytes, 565, bgrx, planes). Raises NotComparable unless ffmpeg gave exactly Bink's
    frames, exited 0 and said nothing. Returns decode's figures."""
    log = os.path.join(work, f'ffmpeg-{pix_fmt}.err')
    with open(log, 'wb') as err:
        ff = ffmpeg_raw(bik, pix_fmt, err)

        def frame(n, *bink):
            data = ff.stdout.read(size)
            if len(data) != size:
                raise NotComparable(f'ffmpeg {pix_fmt}: frame {n} is {len(data)} bytes of {size}')
            on_frame(n, data, *bink)

        try:
            meta = decode(exe, dll, bik, work, frame)
            if ff.stdout.read(1):
                raise NotComparable(f'ffmpeg {pix_fmt}: more than Bink\'s {meta[2]} frames')
            code = ff.wait()
        finally:
            ff.kill()
            ff.stdout.close()
            ff.wait()
    with open(log, errors='replace') as f:
        said = f.read().strip()
    if code or said:
        raise NotComparable(f'ffmpeg {pix_fmt}: exit {code}: {said[-300:]}')
    return meta


def ffmpeg_audio(bik, channels, samples):
    """ffmpeg's float PCM of the first audio track: at least Bink's SAMPLES a channel, whole, exit 0 and silent."""
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', bik, '-map', '0:a:0', '-f', 'f32le', '-'], capture_output=True,
                       check=False)
    said = r.stderr.decode(errors='replace').strip()
    if r.returncode or said:
        raise NotComparable(f'ffmpeg audio: exit {r.returncode}: {said[-300:]}')
    if len(r.stdout) % (4 * channels) or len(r.stdout) < samples * 4 * channels:
        raise NotComparable(f'ffmpeg audio: {len(r.stdout)} bytes, short of Bink\'s {samples} samples a channel')
    return r.stdout


def check_packets(pts, frames):
    if len(pts) != frames:
        raise NotComparable(f'ffprobe: {len(pts)} video packets against Bink\'s {frames} frames')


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
    per = {}

    def add(key, value):
        per.setdefault(key, []).append(value)

    def pixels(bgrx):
        full = np.frombuffer(bgrx, np.uint8).reshape(h, w, 4)
        return tuple(full[..., k].astype(np.int32) for k in (2, 1, 0))

    def words(r565):
        return expand565(np.frombuffer(r565, '<u2').reshape(h, w).astype(np.int32))

    def yuv(n, data, r565, bgrx, planes):
        f = np.frombuffer(data, np.uint8)
        b = np.frombuffer(planes, np.uint8)
        y = f[:w * h].reshape(h, w)
        u = f[w * h:w * h + cw * ch].reshape(ch, cw)
        v = f[w * h + cw * ch:].reshape(ch, cw)
        add('planes', {'y': list(error(y, b[:w * h].reshape(h, w))),
                       'u': list(error(u, b[w * h + cw * ch:].reshape(ch, cw))),
                       'v': list(error(v, b[w * h:w * h + cw * ch].reshape(ch, cw)))})
        want, want565 = pixels(bgrx), words(r565)
        u2, v2 = upsample(u, False), upsample(v, False)
        got = bink_rgb(y, u2, v2)
        add('bink_tables', rgb_error(got, want))
        add('bink_tables_565', rgb_error(expand565(to565(*got)), want565))
        add('bink_565_truncates_32', rgb_error(expand565(to565(*want)), want565))
        if (n - 1) % every == 0:
            for bil in (False, True):
                cu, cv = (upsample(u, True), upsample(v, True)) if bil else (u2, v2)
                for name in MATRICES:
                    add(f'matrix {name} chroma={"bilinear" if bil else "nearest"}',
                        rgb_error(matrix_rgb(y, cu, cv, name), want))

    def bgra(n, data, r565, bgrx, planes):
        add('swscale', rgb_error(pixels(data), pixels(bgrx)))

    def rgb565(n, data, r565, bgrx, planes):
        add('swscale_565', rgb_error(words(data), words(r565)))

    meta = None
    for pix_fmt, size, on_frame in (('yuv420p', w * h + 2 * cw * ch, yuv), ('bgra', w * h * 4, bgra),
                                    ('rgb565le', w * h * 2, rgb565)):
        got = against_ffmpeg(exe, dll, bik, work, pix_fmt, size, on_frame)
        if meta is not None and got != meta:
            raise NotComparable('the helper did not decode the same twice')
        meta = got
    frames, rate, div = meta[2], meta[3], meta[4]
    info = probe(bik)
    video = next(s for s in info['streams'] if s['codec_type'] == 'video')
    pts = [float(p['pts_time']) for p in info['packets'] if p['stream_index'] == video['index']]
    check_packets(pts, frames)
    report = {'frames': {'bink': frames, 'ffmpeg': frames, 'ffprobe_video_packets': len(pts)},
              'timestamps': {'rate': rate, 'rate_div': div, 'max_abs_difference_s':
                             round(max(abs(t - k * div / rate) for k, t in enumerate(pts)), 9)},
              'kept_565_buffer_equals_a_full_copy': sum(r[6] for r in meta[5]),
              'summary': {k: summarize(v) for k, v in per.items()}, 'candidates_every': every, 'per_frame': per}
    return meta, report


# ------------------------------------------------------------------ the rule, over every input

def synth_frames(w, h):
    """The frames one layout needs to send all 2^24 (Y, U, V): one triple per luma pixel."""
    return -(-(1 << 22) // ((w // 2) * (h // 2)))


def synth_planes(layout, frame, w, h):
    """Frame FRAME (0 based) of a layout: (Y [h, w], U, V [h/2, w/2]). A block's four Y are four consecutive values
    and one (U, V); over synth_frames frames every triple is sent (the last frame's tail repeats the first)."""
    import numpy as np
    order, rot, shift = layout
    cw, ch = w // 2, h // 2
    blocks = (np.arange(cw * ch) + frame * cw * ch - shift) % (1 << 22)
    if order == 'y':                    # Y changes from block to block, (U, V) every 64
        pair, k = blocks // 64, blocks % 64
    else:                               # (U, V) changes from block to block
        pair, k = blocks % 65536, blocks // 65536
    u = (pair >> 8).astype(np.uint8).reshape(ch, cw)
    v = (pair & 255).astype(np.uint8).reshape(ch, cw)
    y = np.zeros((h, w), np.uint8)
    for q, (dy, dx) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        y[dy::2, dx::2] = (4 * k + (q + rot) % 4).reshape(ch, cw)
    return y, u, v


def prove(convert, w, h, layouts=LAYOUTS, frames=None):
    """CONVERT(y, u, v) -> (565 words [h, w], bgrx [h, w, 4]) against bink_rgb over the layouts, a frame at a time.
    {'pixels', 'mismatch_32', 'mismatch_565', 'first': [(layout, Y, U, V, got, want)]}."""
    import numpy as np
    out = {'pixels': 0, 'mismatch_32': 0, 'mismatch_565': 0, 'first': []}
    for li, layout in enumerate(layouts):
        for n in range(frames or synth_frames(w, h)):
            y, u, v = synth_planes(layout, n, w, h)
            words, bgrx = convert(y, u, v)
            u2, v2 = upsample(u, False), upsample(v, False)
            want = bink_rgb(y, u2, v2)
            got = tuple(bgrx[..., k].astype(np.int32) for k in (2, 1, 0))
            bad = (got[0] != want[0]) | (got[1] != want[1]) | (got[2] != want[2]) | (bgrx[..., 3] != 0)
            out['pixels'] += y.size
            out['mismatch_32'] += int(bad.sum())
            out['mismatch_565'] += int((words != to565(*want)).sum())
            for j, i in np.argwhere(bad)[:max(0, 10 - len(out['first']))].tolist():
                out['first'].append((li, int(y[j, i]), int(u2[j, i]), int(v2[j, i]),
                                     tuple(int(c[j, i]) for c in got), tuple(int(c[j, i]) for c in want)))
    return out


def run_prove(exe, dll, bik, work):
    """prove() with the DLL's converter (bikdump convert) as CONVERT."""
    import numpy as np
    w, h = bik_size(bik)
    with open(os.path.join(work, 'convert.err'), 'wb') as err:
        p = subprocess.Popen([exe, 'convert', dll, bik], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)

        def convert(y, u, v):
            p.stdin.write(y.tobytes() + u.tobytes() + v.tobytes())
            p.stdin.flush()
            words = np.frombuffer(read_exact(p.stdout, w * h * 2, 'bikdump convert'), '<u2').reshape(h, w)
            bgrx = np.frombuffer(read_exact(p.stdout, w * h * 4, 'bikdump convert'), np.uint8).reshape(h, w, 4)
            return words, bgrx

        try:
            out = prove(convert, w, h)
            p.stdin.close()
            code = p.wait()
        finally:
            p.kill()
            p.stdout.close()
            p.wait()
    if code:
        raise NotComparable(f'bikdump convert: exit {code}')
    return out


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
    pr = sub.add_parser('prove')
    pr.add_argument('--bik')
    pr.add_argument('--dll')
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
        except (NotComparable, OSError, ValueError, KeyError, TypeError, AttributeError) as e:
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
    if a.cmd == 'prove':
        try:
            with tempfile.TemporaryDirectory() as work:
                got = run_prove(exe, dll, os.path.abspath(biks[0]), work)
        except (NotComparable, OSError) as e:
            print(f'RULE NOT COMPARABLE: {e}')
            return 2
        diff = got['mismatch_32'] or got['mismatch_565']
        print(f'RULE {"DIFF" if diff else "SAME"} pixels={got["pixels"]} layouts={len(LAYOUTS)} (every (Y,U,V) in '
              f'each) mismatch_32={got["mismatch_32"]} mismatch_565={got["mismatch_565"]} dll={sha256_file(dll)[:16]}')
        for row in got['first']:
            print(f'  layout {row[0]} YUV {row[1:4]} dll {row[4]} rule {row[5]}')
        return 1 if diff else 0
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
            if audio:
                import numpy as np
                if audio[2]['bits'] != 16:
                    raise NotComparable(f'audio: {audio[2]["bits"]}-bit, not compared')
                ch = audio[2]['channels']
                other = ffmpeg_audio(bik, ch, manifest['audio']['samples'])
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
