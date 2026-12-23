// Earth & Beyond client (reconstruction)
/*
** bikdump: decodes a .bik through a binkw32.dll, offline (test-plan C16, MV-02; tools/harness/bikref.py builds it
** as a 32-bit program and reads it). No window, no sound device, no game.
**
**   bikdump video DLL FILE.bik HASHES    every frame, in order. To stdout, per frame:
**       w*h*2      BINKSURFACE565 | BINKCOPYNOSCALING into one buffer kept across frames: the client's own call
**                  (BINKMovie.cpp), so what the client uploads
**       w*h*4      BINKSURFACE32 | NOSCALING | COPYALL (bytes B, G, R, x)
**       Y, U, V    the decoder's own planes (BINK's YPlane), cut to the visible size: w*h, then two of
**                  (w/2)*(h/2), the second and third planes of its memory in that order (bikref.py names them)
**     and to HASHES one line per frame: n, FNV-1a 64 of the 565, of the 32, of Y, of the second and third planes,
**     and 1 when a fresh 565 COPYALL equals the kept buffer (else 0). First line: "movie W H FRAMES RATE DIV".
**   bikdump convert DLL FILE.bik         the DLL's converter over planes of the caller's (bikref.py prove): FILE's
**     first frame is decoded, then for each block of w*h (Y) + two (w/2)*(h/2) (U, V) bytes on stdin, those are put
**     in the decoder's planes and copied out: 565 (w*h*2) then 32-bit (w*h*4), NOSCALING | COPYALL, flushed.
**   bikdump audio DLL FILE.bik           track 0's decompressed PCM (BinkGetTrackData, every frame) to stdout;
**     to stderr "track FREQUENCY BITS CHANNELS ID MAXBYTES" and per frame "n BYTES".
*/
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned long u32;

/* bink.h 1.0p's BINK up to the plane sizes (BINKRECT FrameRects[8] is 32 words) */
typedef struct {
    u32 Width, Height, Frames, FrameNum, LastFrameNum, FrameRate, FrameRateDiv, ReadError, OpenFlags, BinkType,
        Size, FrameSize, SndSize;
    u32 FrameRects[32];
    u32 NumRects, PlaneNum;
    unsigned char *YPlane[2];
    void *APlane[2];
    u32 YWidth, YHeight, UVWidth, UVHeight;
} Bink;

#define SURFACE32 3
#define SURFACE565 10
#define NOSCALING 0x70000000UL
#define COPYALL 0x80000000UL

static Bink *(WINAPI *Open)(const char *, u32);
static void (WINAPI *Close)(Bink *);
static long (WINAPI *DoFrame)(Bink *);
static void (WINAPI *NextFrame)(Bink *);
static long (WINAPI *Copy)(Bink *, void *, long, u32, u32, u32, u32);
static const u32 *(WINAPI *OpenTrack)(Bink *, u32);
static void (WINAPI *CloseTrack)(void *);
static u32 (WINAPI *GetTrackData)(void *, void *);
static u32 (WINAPI *TrackMaxSize)(Bink *, u32);
static u32 (WINAPI *TrackID)(Bink *, u32);

static void Die(const char *what)
{
    fprintf(stderr, "bikdump: %s\n", what);
    exit(2);
}

static void Load(const char *dll)
{
    HMODULE m = LoadLibraryA(dll);
    if (!m)
        Die("the DLL does not load");
#define GET(v, n) if (!(*(FARPROC *)&v = GetProcAddress(m, n))) Die("no export " n)
    GET(Open, "_BinkOpen@8");
    GET(Close, "_BinkClose@4");
    GET(DoFrame, "_BinkDoFrame@4");
    GET(NextFrame, "_BinkNextFrame@4");
    GET(Copy, "_BinkCopyToBuffer@28");
    GET(OpenTrack, "_BinkOpenTrack@8");
    GET(CloseTrack, "_BinkCloseTrack@4");
    GET(GetTrackData, "_BinkGetTrackData@8");
    GET(TrackMaxSize, "_BinkGetTrackMaxSize@8");
    GET(TrackID, "_BinkGetTrackID@8");
}

static unsigned __int64 Fnv(const unsigned char *p, size_t n)
{
    unsigned __int64 x = 0xcbf29ce484222325ui64;
    size_t i;
    for (i = 0; i < n; i++)
        x = (x ^ p[i]) * 0x100000001b3ui64;
    return x;
}

static void Out(const void *p, size_t n)
{
    if (fwrite(p, 1, n, stdout) != n)
        Die("stdout closed");
}

static void *Alloc(size_t n)
{
    void *p = calloc(n, 1);
    if (!p)
        Die("out of memory");
    return p;
}

/* a decode or a copy that answers nonzero skipped the frame: what is in the buffer is then not this frame */
static void Decode(Bink *b)
{
    if (DoFrame(b) || b->ReadError)
        Die("BinkDoFrame skipped a frame or read it badly");
}

static void Copy_Frame(Bink *b, void *dest, long pitch, u32 flags)
{
    if (Copy(b, dest, pitch, b->Height, 0, 0, flags))
        Die("BinkCopyToBuffer did not copy");
}

static unsigned char *Planes(Bink *b)
{
    u32 w = b->Width, h = b->Height;
    unsigned char *y = b->YPlane[b->PlaneNum & 1];
    if (!y || b->YWidth < w || b->YHeight < h || b->UVWidth < w / 2 || b->UVHeight < h / 2)
        Die("the planes are not where BINK's layout says");
    return y;
}

static int Convert(Bink *b)
{
    u32 w = b->Width, h = b->Height, cw = w / 2, ch = h / 2, r;
    size_t need = (size_t)w * h + 2 * (size_t)cw * ch, got;
    unsigned char *in = Alloc(need), *out16 = Alloc((size_t)w * h * 2), *out32 = Alloc((size_t)w * h * 4), *y, *c;
    Decode(b);
    y = Planes(b);
    c = y + b->YWidth * b->YHeight;
    _setmode(_fileno(stdin), _O_BINARY);
    fprintf(stderr, "size %lu %lu\n", w, h);
    while ((got = fread(in, 1, need, stdin)) == need) {
        for (r = 0; r < h; r++)
            memcpy(y + r * b->YWidth, in + r * w, w);
        for (r = 0; r < ch; r++) {      /* stdin: U (Cb) then V (Cr); the decoder's memory: Cr then Cb */
            memcpy(c + r * b->UVWidth, in + w * h + cw * ch + r * cw, cw);
            memcpy(c + b->UVWidth * b->UVHeight + r * b->UVWidth, in + w * h + r * cw, cw);
        }
        Copy_Frame(b, out16, w * 2, SURFACE565 | NOSCALING | COPYALL);
        Copy_Frame(b, out32, w * 4, SURFACE32 | NOSCALING | COPYALL);
        Out(out16, (size_t)w * h * 2);
        Out(out32, (size_t)w * h * 4);
        if (fflush(stdout))
            Die("stdout closed");
    }
    if (got || ferror(stdin))
        Die("a cut block of planes on stdin");
    return 0;
}

static int Video(Bink *b, const char *hashes)
{
    FILE *h = fopen(hashes, "w");
    u32 w = b->Width, hgt = b->Height, cw = w / 2, ch = hgt / 2, n, r;
    unsigned char *kept = Alloc(w * hgt * 2), *fresh = Alloc(w * hgt * 2), *full = Alloc(w * hgt * 4);
    unsigned char *planes = Alloc(w * hgt + 2 * cw * ch);
    if (!h)
        Die("no hash file");
    memset(kept, 0xEE, w * hgt * 2);
    fprintf(h, "movie %lu %lu %lu %lu %lu\n", w, hgt, b->Frames, b->FrameRate, b->FrameRateDiv);
    for (n = 1; n <= b->Frames; n++) {
        const unsigned char *y, *c;
        if (b->FrameNum != n)
            Die("the frame number does not follow");
        Decode(b);
        Copy_Frame(b, kept, w * 2, SURFACE565 | NOSCALING);
        memset(fresh, (n & 1) ? 0x00 : 0xFF, w * hgt * 2);
        Copy_Frame(b, fresh, w * 2, SURFACE565 | NOSCALING | COPYALL);
        Copy_Frame(b, full, w * 4, SURFACE32 | NOSCALING | COPYALL);
        y = Planes(b);
        for (r = 0; r < hgt; r++)
            memcpy(planes + r * w, y + r * b->YWidth, w);
        c = y + b->YWidth * b->YHeight;
        for (r = 0; r < ch; r++) {
            memcpy(planes + w * hgt + r * cw, c + r * b->UVWidth, cw);
            memcpy(planes + w * hgt + cw * ch + r * cw, c + b->UVWidth * b->UVHeight + r * b->UVWidth, cw);
        }
        Out(kept, w * hgt * 2);
        Out(full, w * hgt * 4);
        Out(planes, w * hgt + 2 * cw * ch);
        fprintf(h, "%lu %016I64x %016I64x %016I64x %016I64x %016I64x %d\n", n, Fnv(kept, w * hgt * 2),
                Fnv(full, w * hgt * 4), Fnv(planes, w * hgt), Fnv(planes + w * hgt, cw * ch),
                Fnv(planes + w * hgt + cw * ch, cw * ch), memcmp(kept, fresh, w * hgt * 2) == 0);
        if (n < b->Frames)
            NextFrame(b);
    }
    if (ferror(h) || fclose(h))
        Die("the hash file was not written");
    return 0;
}

static int Audio(Bink *b)
{
    u32 max = TrackMaxSize(b, 0), n, got;
    const u32 *track = OpenTrack(b, 0);      /* bink.h's BINKTRACK: Frequency, Bits, Channels, MaxSize */
    unsigned char *buf;
    if (!track)
        Die("no audio track 0");
    buf = Alloc((size_t)max + 65536);
    fprintf(stderr, "track %lu %lu %lu %lu %lu\n", track[0], track[1], track[2], TrackID(b, 0), max);
    for (n = 1; n <= b->Frames; n++) {
        got = GetTrackData((void *)track, buf);
        if (got > max + 65536)
            Die("a track packet over its maximum");
        fprintf(stderr, "%lu %lu\n", n, got);
        Out(buf, got);
        if (n < b->Frames)
            NextFrame(b);
    }
    CloseTrack((void *)track);
    return 0;
}

int main(int argc, char **argv)
{
    Bink *b;
    int r;
    if (argc < 4 || (strcmp(argv[1], "video") && strcmp(argv[1], "audio") && strcmp(argv[1], "convert"))
            || argc != (argv[1][0] == 'v' ? 5 : 4))
        Die("usage: bikdump video DLL FILE HASHES | bikdump convert DLL FILE | bikdump audio DLL FILE");
    _setmode(_fileno(stdout), _O_BINARY);
    Load(argv[2]);
    b = Open(argv[3], 0);
    if (!b)
        Die("BinkOpen failed");
    r = argv[1][0] == 'v' ? Video(b, argv[4]) : argv[1][0] == 'c' ? Convert(b) : Audio(b);
    if (fflush(stdout))
        Die("stdout closed");
    Close(b);
    return r;
}
