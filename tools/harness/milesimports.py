"""Whether a client can see real-time Miles playback state: its exe's imports of Miles against an explicit list
(contract C-AUD-6, gate G5(c)).

    python tools/harness/milesimports.py check EXE [EXE ...]

REALTIME names every export of Miles 6.1a that hands the game state which advances on real time and that the
mss32log proxy does not answer from the virtual clock: the status queries, the registration of callbacks Miles
would run on its own threads, the positions, counts and clocks. A client passes when it imports none of them (the
import table and the delay-load table of every mss32 DLL) and holds none of their names as a string (a
GetProcAddress by name). Not in the list, and why:
  - the playback getters the proxy answers from the virtual clock (VIRTUAL);
  - AIL_set_file_callbacks, which every WWAudio client registers: Miles calls the game's open / close / seek / read
    functions; they return no playback state.
An import by ordinal fails too: what it names cannot be told.

The last line is the RES line (resline.py): exit 0 PASS, 1 FAIL (the imports named), 2 NOT-COMPARABLE (a file
that cannot be read as a PE32 image, or that imports no mss32: nothing was checked, never a pass).

The same list is mss32log.c's run-time guard (audiolog.py gen): a call of one of these from the main exe, however
it was looked up, is written to MSS32GUARD_FILE and fails the run.
"""
import argparse
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import resline  # noqa: E402

REALTIME = {
    'status': ('AIL_sample_status', 'AIL_stream_status', 'AIL_3D_sample_status', 'AIL_sequence_status',
               'AIL_quick_status', 'AIL_redbook_status'),
    'callback': ('AIL_register_3D_EOS_callback', 'AIL_register_EOB_callback', 'AIL_register_EOF_callback',
                 'AIL_register_EOS_callback', 'AIL_register_SOB_callback', 'AIL_register_beat_callback',
                 'AIL_register_event_callback', 'AIL_register_prefix_callback', 'AIL_register_sequence_callback',
                 'AIL_register_stream_callback', 'AIL_register_timbre_callback', 'AIL_register_timer',
                 'AIL_register_trigger_callback', 'AIL_set_file_async_callbacks'),
    'position': ('AIL_sample_position', 'AIL_stream_position', 'AIL_stream_info', 'AIL_sample_buffer_ready',
                 'AIL_sample_buffer_info', 'AIL_sequence_position', 'AIL_sequence_ms_position',
                 'AIL_sequence_loop_count', 'AIL_quick_ms_position', 'AIL_redbook_position', 'AIL_redbook_track',
                 'AIL_get_DirectSound_info'),
    'count or clock': ('AIL_active_sample_count', 'AIL_active_3D_sample_count', 'AIL_active_sequence_count',
                       'AIL_ms_count', 'AIL_us_count', 'AIL_digital_CPU_percent', 'AIL_digital_latency',
                       'AIL_get_timer_highest_delay'),
}
NAMES = tuple(n for group in REALTIME.values() for n in group)
# answered from the virtual clock by mss32log.c (contract C-AUD-5); reported, never a failure
VIRTUAL = ('AIL_sample_ms_position', 'AIL_stream_ms_position', 'AIL_3D_sample_offset', 'AIL_3D_sample_length',
           'AIL_sample_loop_count', 'AIL_stream_loop_count', 'AIL_3D_sample_loop_count')


def plain(name):
    """An exported or imported name without its __stdcall decoration: _AIL_serve@0 -> AIL_serve."""
    m = re.fullmatch(r'_(\w+)@\d+', name)
    return m.group(1) if m else name


def imports(data):
    """{dll name: [imported name, '#N' for an ordinal]} of a PE32 image's import and delay-load tables."""
    if data[:2] != b'MZ':
        raise ValueError('not an MZ image')
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    if data[pe:pe + 4] != b'PE\0\0':
        raise ValueError('no PE header')
    nsec, optsize = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
    opt = pe + 24
    if struct.unpack_from('<H', data, opt)[0] != 0x10B:
        raise ValueError('not a PE32 image')
    base = struct.unpack_from('<I', data, opt + 28)[0]
    ndirs = struct.unpack_from('<I', data, opt + 92)[0]
    secs = []
    for k in range(nsec):
        vsize, va, rsize, raw = struct.unpack_from('<IIII', data, opt + optsize + 40 * k + 8)
        secs.append((va, max(vsize, rsize), raw, rsize))

    def off(rva):
        for va, size, raw, rsize in secs:
            if va <= rva < va + size and rva - va < rsize:
                return rva - va + raw
        raise ValueError(f'rva {rva:#x} outside the sections\' data')

    def text(rva):
        o = off(rva)
        return data[o:data.index(b'\0', o)].decode('latin1')

    def thunks(rva, base_off):
        names = []
        o = off(rva)
        while True:
            v = struct.unpack_from('<I', data, o)[0]
            o += 4
            if not v:
                return names
            names.append(f'#{v & 0xFFFF}' if v & 0x80000000 else text(v - base_off + 2))

    out = {}
    imp = struct.unpack_from('<I', data, opt + 96 + 8)[0] if ndirs > 1 else 0
    if imp:
        o = off(imp)
        while True:
            lookup, _, _, name, iat = struct.unpack_from('<IIIII', data, o)
            o += 20
            if not name:
                break
            out.setdefault(text(name), []).extend(thunks(lookup or iat, 0))
    delay = struct.unpack_from('<I', data, opt + 96 + 8 * 13)[0] if ndirs > 13 else 0
    if delay:
        o = off(delay)
        while True:
            attrs, name, _, _, names_rva = struct.unpack_from('<IIIII', data, o)
            o += 32
            if not name:
                break
            sub = 0 if attrs & 1 else base       # the old form holds addresses, not RVAs
            out.setdefault(text(name - sub), []).extend(thunks(names_rva - sub, sub))
    return out


def names_in_image(data):
    """The REALTIME names the image holds as whole strings, decorated or not."""
    found = set()
    for m in re.finditer(rb'(?<![\w])_?((?:AIL)_\w+?)(?:@\d+)?\0', data):
        name = m.group(1).decode('ascii')
        if name in NAMES:
            found.add(name)
    return found


def check(data):
    """-> (verdict 'PASS' | 'FAIL' | 'NOT-COMPARABLE', fail items, the mss32 imports' plain names)."""
    try:
        table = imports(data)
    except (ValueError, struct.error, IndexError) as e:
        return 'NOT-COMPARABLE', [f'unreadable: {e}'], []
    miles = [n for dll, names in table.items() if dll.lower().startswith('mss32') for n in names]
    imported = sorted({plain(n) for n in miles})
    fails = [f'import:{n}' for n in imported if n in NAMES or n.startswith('#')]
    fails += [f'string:{n}' for n in sorted(names_in_image(data)) if n not in imported]
    if fails:
        return 'FAIL', fails, imported
    if not miles:
        return 'NOT-COMPARABLE', ['no-mss32-import'], imported
    return 'PASS', [], imported


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help='PASS when no real-time Miles getter or callback registration is reachable')
    c.add_argument('exe', nargs='+')
    a = ap.parse_args(argv)
    fails, clean, unchecked = [], 0, []
    for path in a.exe:
        try:
            with open(path, 'rb') as f:
                data = f.read()
        except OSError as e:
            verdict, items, imported = 'NOT-COMPARABLE', [f'unreadable: {e.strerror}'], []
        else:
            verdict, items, imported = check(data)
        label = os.path.basename(path)
        print(f'milesimports: {path}: {verdict}; {len(imported)} mss32 imports; virtual-clock getters: '
              f'{", ".join(n for n in imported if n in VIRTUAL) or "none"}; file callbacks: '
              f'{"yes" if "AIL_set_file_callbacks" in imported else "no"}'
              + (f'; {", ".join(items)}' if items else ''))
        if verdict == 'PASS':
            clean += 1
        elif verdict == 'FAIL':
            fails += [f'{label}:{i}' for i in items]
        else:
            unchecked += [f'{label}:{i.split(":")[0]}' for i in items]
    run = ';'.join(a.exe)
    if fails:
        print(resline.res_line(1, clean, len(a.exe), fails + unchecked, run))
        return 1
    if unchecked:
        print(f'RES NOT-COMPARABLE {clean}/{len(a.exe)} exit=2 fail=[{",".join(unchecked)}] run={run}')
        return 2
    print(resline.res_line(0, clean, len(a.exe), [], run))
    return 0


if __name__ == '__main__':
    sys.exit(main())
