// Earth & Beyond client (reconstruction)
/*
** mileslen_helper: the lengths Miles itself reports, for tools/harness/mileslen.py (32-bit, loads the install's
** real mss32.dll). Nothing is ever started, so nothing plays; the driver's master volume is 0 as well.
**
**     mileslen_helper MSS32.DLL LIST OUT
**
** LIST: one "id<TAB>name<TAB>path" line per sound (name: the file name the game gives Miles). OUT: one line per
** sound, "id<TAB>sample_ok<TAB>sample_ms<TAB>sample_rate<TAB>stream_ok<TAB>stream_ms<TAB>stream_rate".
** The calls are the ones mss32log.c's Virt_Sample_Meta makes (AIL_sample_ms_position / AIL_stream_ms_position,
** AIL_*_playback_rate) after the game's own load calls (WWAudio: AIL_set_named_sample_file with the file name,
** AIL_open_stream_by_sample).
*/
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static HMODULE Mss;

static FARPROC Need(const char *name)
{
    FARPROC p = GetProcAddress(Mss, name);
    if (!p) {
        fprintf(stderr, "mileslen_helper: %s not exported\n", name);
        exit(2);
    }
    return p;
}

#define F(type, var, name) type var = (type)Need(name)

typedef void (__stdcall *T_v_v)(void);
typedef long (__stdcall *T_l_v)(void);
typedef long (__stdcall *T_l_ll)(long, long);
typedef void *(__stdcall *T_p_s)(const char *);
typedef long (__stdcall *T_wave)(void **, void *, long, void *);
typedef void (__stdcall *T_v_hl)(void *, long);
typedef void (__stdcall *T_v_h)(void *);
typedef long (__stdcall *T_l_h)(void *);
typedef void *(__stdcall *T_h_h)(void *);
typedef long (__stdcall *T_named)(void *, const char *, const void *, long, long);
typedef void (__stdcall *T_mspos)(void *, long *, long *);
typedef void *(__stdcall *T_stream_s)(void *, void *, const char *, long);

static unsigned char *Slurp(const char *path, long *size)
{
    FILE *f = fopen(path, "rb");
    unsigned char *p;
    if (!f)
        return 0;
    fseek(f, 0, SEEK_END);
    *size = ftell(f);
    fseek(f, 0, SEEK_SET);
    p = (unsigned char *)calloc(1, *size + 8192);
    if (p && fread(p, 1, *size, f) != (size_t)*size) {
        free(p);
        p = 0;
    }
    fclose(f);
    return p;
}

int main(int argc, char **argv)
{
    char dir[MAX_PATH], line[2048], *slash;
    PCMWAVEFORMAT fmt;
    void *dig = 0, *s;
    FILE *in, *out;

    if (argc != 4) {
        fprintf(stderr, "usage: mileslen_helper MSS32.DLL LIST OUT\n");
        return 2;
    }
    Mss = LoadLibraryA(argv[1]);
    if (!Mss) {
        fprintf(stderr, "mileslen_helper: LoadLibrary %s: %lu\n", argv[1], GetLastError());
        return 2;
    }
    strncpy(dir, argv[1], sizeof(dir) - 1);
    dir[sizeof(dir) - 1] = 0;
    slash = strrchr(dir, '\\');
    if (slash)
        *slash = 0;
    {
        F(T_p_s, set_redist, "_AIL_set_redist_directory@4");
        F(T_l_v, startup, "_AIL_startup@0");
        F(T_l_ll, preference, "_AIL_set_preference@8");
        F(T_wave, wave_open, "_AIL_waveOutOpen@16");
        F(T_v_hl, master, "_AIL_set_digital_master_volume@8");
        F(T_h_h, alloc, "_AIL_allocate_sample_handle@4");
        F(T_v_h, init, "_AIL_init_sample@4");
        F(T_named, named, "_AIL_set_named_sample_file@20");
        F(T_mspos, sample_pos, "_AIL_sample_ms_position@12");
        F(T_l_h, sample_rate, "_AIL_sample_playback_rate@4");
        F(T_stream_s, open_stream, "_AIL_open_stream_by_sample@16");
        F(T_mspos, stream_pos, "_AIL_stream_ms_position@12");
        F(T_l_h, stream_rate, "_AIL_stream_playback_rate@4");
        F(T_v_h, close_stream, "_AIL_close_stream@4");
        F(T_v_h, release, "_AIL_release_sample_handle@4");
        F(T_v_h, wave_close, "_AIL_waveOutClose@4");
        F(T_v_v, shutdown, "_AIL_shutdown@0");

        set_redist(dir);
        startup();
        preference(15 /* DIG_USE_WAVEOUT */, 1);
        fmt.wf.wFormatTag = WAVE_FORMAT_PCM;
        fmt.wf.nChannels = 2;
        fmt.wf.nSamplesPerSec = 44100;
        fmt.wf.nBlockAlign = 4;
        fmt.wf.nAvgBytesPerSec = 44100 * 4;
        fmt.wBitsPerSample = 16;
        if (wave_open(&dig, 0, -1 /* WAVE_MAPPER */, &fmt) || !dig) {
            fprintf(stderr, "mileslen_helper: AIL_waveOutOpen failed\n");
            return 2;
        }
        master(dig, 0);

        in = fopen(argv[2], "r");
        out = fopen(argv[3], "w");
        if (!in || !out) {
            fprintf(stderr, "mileslen_helper: cannot open the list or the output\n");
            return 2;
        }
        while (fgets(line, sizeof(line), in)) {
            char *id = strtok(line, "\t"), *name = strtok(0, "\t"), *path = strtok(0, "\t\r\n");
            long size = 0, total = -1, cur = 0, rate = 0, mtotal = -1, mrate = 0, ok = 0, mok = 0;
            unsigned char *data;
            void *m;
            if (!id || !name || !path)
                continue;
            data = Slurp(path, &size);
            if (!data) {
                fprintf(stderr, "mileslen_helper: cannot read %s\n", path);
                return 2;
            }
            s = alloc(dig);
            if (!s) {
                fprintf(stderr, "mileslen_helper: no sample handle\n");
                return 2;
            }
            init(s);
            ok = named(s, name, data, size, 0);
            if (ok) {
                sample_pos(s, &total, &cur);
                rate = sample_rate(s);
            }
            init(s);
            m = open_stream(dig, s, path, 0);
            if (m) {
                mok = 1;
                stream_pos(m, &mtotal, &cur);
                mrate = stream_rate(m);
                close_stream(m);
            }
            release(s);
            free(data);
            fprintf(out, "%s\t%ld\t%ld\t%ld\t%ld\t%ld\t%ld\n", id, ok ? 1L : 0L, total, rate, mok, mtotal, mrate);
            fflush(out);
        }
        fclose(in);
        fclose(out);
        wave_close(dig);
        shutdown();
    }
    return 0;
}
