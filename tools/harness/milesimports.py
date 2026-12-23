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
that cannot be read as a PE32 image, or that imports no mss32: nothing was checked, never a pass), or that imports a
name in UNDECIDED (not decided, never a pass).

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
                       'AIL_get_timer_highest_delay', 'AIL_DLS_get_info', 'DLSGetInfo', 'DLSMSSGetCPU'),
    'service and sequencer': ('AIL_service_stream', 'AIL_auto_update_3D_position', 'AIL_open_input',
                              'AIL_register_ICA_array', 'AIL_channel_notes', 'AIL_controller_value',
                              'AIL_sequence_tempo', 'AIL_sequence_volume', 'AIL_lock_channel'),
    # a provider's own entry points, which would go round the guard
    'provider interface': ('RIB_request_interface', 'RIB_request_interface_entry', 'RIB_enumerate_interface'),
}
NAMES = tuple(n for group in REALTIME.values() for n in group)
# Undecided, neither watched nor exempt: a real-time read that retail itself imports. AIL_background returns Miles'
# process-wide count of background (timer thread) service in progress, and WWAudio's delayed-release thread skips a
# pass while it is non-zero. Watching it would fail every run, so it waits for the owner of gate G5(c); an exe that
# imports it is NOT-COMPARABLE, never PASS. The guard does not record it; mss32log.c counts its non-zero answers
# (MSS32BACKGROUND_FILE, detrun's `background` note), the measurement the decision waits for.
UNDECIDED = ('AIL_background',)
# every other export the proxy forwards to the real Miles, with why it is not watched (test_milesimports.py fails on a
# forwarded export that is in none of these lists)
NOT_WATCHED = {
    'starts, stops or orders something; hands the game no state that moves on its own': '''
        stream_background AIL_serve AIL_auto_service_stream AIL_delay AIL_lock AIL_unlock AIL_lock_mutex
        AIL_unlock_mutex AIL_release_channel AIL_request_EOB_ASI_reset AIL_load_sample_buffer AIL_start_sequence
        AIL_stop_sequence AIL_end_sequence AIL_resume_sequence AIL_start_timer AIL_stop_timer AIL_start_all_timers
        AIL_stop_all_timers AIL_release_timer_handle AIL_release_all_timers AIL_update_3D_position AIL_midiOutOpen
        AIL_midiOutClose AIL_send_channel_voice_message AIL_send_sysex_message AIL_redbook_play AIL_redbook_pause
        AIL_redbook_resume AIL_redbook_stop AIL_redbook_eject AIL_redbook_retract AIL_quick_play AIL_quick_halt
        AIL_quick_load_and_play AIL_quick_set_ms_position''',
    'stores a value the caller gives (a processor or a file callback is Miles calling out, with no playback state)': '''
        AIL_set_3D_provider_preference AIL_set_3D_sample_info AIL_set_3D_sample_loop_block
        AIL_set_3D_sample_obstruction AIL_set_3D_sample_occlusion AIL_set_3D_sample_preference AIL_set_3D_user_data
        AIL_set_DLS_processor AIL_set_DirectSound_HWND AIL_set_XMIDI_master_volume AIL_set_digital_driver_processor
        AIL_set_error AIL_set_file_callbacks AIL_set_filter_DLS_preference AIL_set_filter_preference
        AIL_set_filter_stream_preference AIL_set_input_state AIL_set_redist_directory AIL_set_sample_address
        AIL_set_sample_adpcm_block_size AIL_set_sample_loop_block AIL_set_sample_reverb AIL_set_sample_type
        AIL_set_sample_user_data AIL_set_sequence_loop_count AIL_set_sequence_ms_position AIL_set_sequence_tempo
        AIL_set_sequence_user_data AIL_set_sequence_volume AIL_set_stream_processor AIL_set_stream_reverb
        AIL_set_stream_user_data AIL_set_timer_divisor AIL_set_timer_frequency AIL_set_timer_period
        AIL_set_timer_user AIL_quick_set_reverb AIL_quick_set_speed AIL_quick_set_volume AIL_redbook_set_volume
        AIL_DLS_set_reverb DLSSetAttribute''',
    'returns a value the caller or the driver set, which playback does not move': '''
        AIL_3D_orientation AIL_3D_position AIL_3D_velocity AIL_3D_room_type AIL_3D_sample_cone
        AIL_3D_sample_distances AIL_3D_sample_effects_level AIL_3D_sample_obstruction AIL_3D_sample_occlusion
        AIL_3D_sample_playback_rate AIL_3D_sample_volume AIL_3D_speaker_type AIL_3D_user_data AIL_sample_pan
        AIL_sample_playback_rate AIL_sample_volume AIL_sample_reverb AIL_sample_user_data AIL_sequence_user_data
        AIL_stream_pan AIL_stream_playback_rate AIL_stream_volume AIL_stream_reverb AIL_stream_user_data
        AIL_digital_master_volume AIL_XMIDI_master_volume AIL_redbook_volume AIL_DLS_get_reverb AIL_get_preference
        AIL_HWND AIL_last_error AIL_file_error''',
    'describes a driver, provider, filter or format, not a playing sound (provider attributes by name: the shipped '
    'providers were not searched for one that moves)': '''
        AIL_3D_provider_attribute AIL_3D_sample_attribute AIL_filter_attribute AIL_filter_sample_attribute
        AIL_filter_stream_attribute AIL_filter_DLS_attribute AIL_enumerate_3D_provider_attributes
        AIL_enumerate_3D_sample_attributes AIL_enumerate_filter_attributes AIL_enumerate_filter_sample_attributes
        AIL_MMX_available AIL_digital_configuration AIL_sample_granularity AIL_minimum_sample_buffer_size
        AIL_get_input_info AIL_true_sequence_channel AIL_redbook_id AIL_redbook_tracks AIL_redbook_track_info
        AIL_quick_type AIL_quick_ms_length AIL_quick_handles''',
    'opens, closes, loads or allocates on the caller\'s request': '''
        AIL_DLS_open AIL_DLS_close AIL_DLS_compact AIL_DLS_load_file AIL_DLS_load_memory AIL_DLS_unload DLSMSSOpen
        DLSClose DLSCompactMemory DLSLoadFile DLSLoadMemFile DLSUnloadFile DLSUnloadAll AIL_MIDI_handle_reacquire
        AIL_MIDI_handle_release AIL_allocate_file_sample AIL_allocate_sequence_handle AIL_release_sequence_handle
        AIL_init_sequence AIL_branch_index AIL_map_sequence_channel AIL_close_3D_object AIL_open_3D_object
        AIL_close_XMIDI_driver AIL_open_XMIDI_driver AIL_close_filter AIL_open_filter AIL_close_input
        AIL_digital_handle_reacquire AIL_digital_handle_release AIL_primary_digital_driver
        AIL_create_wave_synthesizer AIL_destroy_wave_synthesizer AIL_quick_startup AIL_quick_shutdown AIL_quick_load
        AIL_quick_load_mem AIL_quick_copy AIL_quick_unload AIL_redbook_open AIL_redbook_open_drive
        AIL_redbook_close''',
    'works on the caller\'s own data, files or memory': '''
        AIL_MIDI_to_XMI AIL_WAV_file_write AIL_WAV_info AIL_compress_ADPCM AIL_compress_ASI AIL_compress_DLS
        AIL_decompress_ADPCM AIL_decompress_ASI AIL_extract_DLS AIL_filter_DLS_with_XMI AIL_find_DLS AIL_list_DLS
        AIL_list_MIDI AIL_merge_DLS_with_XMI AIL_process_digital_audio AIL_size_processed_digital_audio
        AIL_file_read AIL_file_size AIL_file_type AIL_file_write AIL_mem_alloc_lock AIL_mem_free_lock AIL_debug_printf
        AIL_sprintf''',
    'the plug-in registry: providers, types and their data, no sound\'s state': '''
        RIB_alloc_provider_handle RIB_enumerate_providers RIB_error RIB_find_file_dec_provider RIB_find_file_provider
        RIB_find_files_provider RIB_find_provider RIB_free_provider_handle RIB_free_provider_library
        RIB_load_application_providers RIB_load_provider_library RIB_provider_library_handle
        RIB_provider_system_data RIB_provider_user_data RIB_register_interface RIB_set_provider_system_data
        RIB_set_provider_user_data RIB_type_string RIB_unregister_interface''',
}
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
    if optsize < 96 or opt + optsize + 40 * nsec > len(data):
        raise ValueError('the optional header or the section table is cut short')
    if struct.unpack_from('<H', data, opt)[0] != 0x10B:
        raise ValueError('not a PE32 image')
    base = struct.unpack_from('<I', data, opt + 28)[0]
    ndirs = struct.unpack_from('<I', data, opt + 92)[0]
    if 96 + 8 * ndirs > optsize:
        raise ValueError(f'{ndirs} data directories do not fit the optional header of {optsize} bytes')
    secs = []
    for k in range(nsec):
        vsize, va, rsize, raw = struct.unpack_from('<IIII', data, opt + optsize + 40 * k + 8)
        if rsize and raw + rsize > len(data):
            raise ValueError(f'section {k}\'s data reaches past the end of the file')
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
            lookup, stamp, _, name, iat = struct.unpack_from('<IIIII', data, o)
            o += 20
            if not name:
                break
            if stamp and not lookup:     # bound: the address table holds addresses, the names are nowhere else
                raise ValueError(f'{text(name)}: a bound import with no original thunk')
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
    """The watched (NAMES) and UNDECIDED names the image holds as whole strings, decorated or not."""
    names = b'|'.join(n.encode('ascii') for n in NAMES + UNDECIDED)
    return {m.group(1).decode('ascii')
            for m in re.finditer(rb'(?<![0-9A-Za-z_])_?(' + names + rb')(?:@\d+)?\0', data)}


def check(data):
    """-> (verdict 'PASS' | 'FAIL' | 'NOT-COMPARABLE', fail items, the mss32 imports' plain names)."""
    try:
        table = imports(data)
    except (ValueError, struct.error, IndexError) as e:
        return 'NOT-COMPARABLE', [f'unreadable: {e}'], []
    miles = [n for dll, names in table.items() if dll.lower().startswith('mss32') for n in names]
    imported = sorted({plain(n) for n in miles})
    fails = [f'import:{n}' for n in imported if n in NAMES or n.startswith('#')]
    held = [n for n in sorted(names_in_image(data)) if n not in imported]      # for a GetProcAddress by name
    fails += [f'string:{n}' for n in held if n in NAMES]
    if fails:
        return 'FAIL', fails, imported
    undecided = ([f'undecided:{n}' for n in imported if n in UNDECIDED]
                 + [f'undecided-string:{n}' for n in held if n in UNDECIDED])
    if undecided:
        return 'NOT-COMPARABLE', undecided, imported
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
            unchecked += [f'{label}:{i if i.startswith("undecided") else i.split(":")[0]}' for i in items]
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
