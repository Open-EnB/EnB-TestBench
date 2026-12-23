// Earth & Beyond client (reconstruction)
/*
** binkw32log: a binkw32.dll proxy that logs the client's Bink calls as JSON lines (test-plan C16).
**
** The harness (clientrun.Inst.use_movie_log, e2e.py / detrun.py --movie; off by default) copies the instance's
** binkw32.dll into its own subfolder binkw32real\ and this proxy over binkw32.dll. The real DLL keeps its file
** name on purpose: detclock names a caller in its frame record by module name and offset, so the real DLL's clock
** reads hash the same with and without the proxy, and detclock patches it as before (it is still under the
** program's folder). For the same reason the proxy reads no clock and never sleeps or waits on a timeout: it adds
** no call to the census. DllMain loads binkw32real\binkw32.dll and resolves its exports. Every export of the real
** DLL is exported here under the same decorated name: the ones in the generated block below are naked jumps
** through the resolved pointer, the ones logged are written out with bink.h's prototypes (all __stdcall).
**
** Environment:
**   BINKW32LOG_FILE  the log file (JSON lines). Unset: nothing is logged; set or not, every call reaches the real
**                    DLL with its own arguments and returns its result.
**
** The log: one object per line, keys in a fixed order: "i" (event index, 0 = the header), "f" (the client's frame
** being drawn, D3d8shot_Frame of the d3d8 proxy, as mss32log takes it; absent without it), "ev", then the event's
** fields. "n" is the movie frame number (BINK FrameNum, 1 based) as the call found it.
**   open          file (the base name, lower case), flags, ok; w, h, frames, rate, rate_div, size
**   wait          n, ret (BinkWait's answer: 0 the frame is due, 1 wait)
**   do_frame      n, ret
**   next_frame    n
**   goto          n, to, flags
**   copy          n, ret, flags, x, y, pitch, rows, hash (FNV-1a 64 of the rows written: width pixels a row, never
**                 the pitch's padding; null unless ret is 0, rows > 0, pitch is not 0 and the row lies inside |pitch|,
**                 and for a layout this proxy cannot size). A copy without BINKCOPYALL writes only the changed
**                 rectangles: the hash is of the buffer after the copy
**   sound_system  provider ("directsound" or "other")
**   volume        v
**   close         n
** tools/harness/movielog.py reads, summarizes and compares it.
*/

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>

/* ------------------------------------------------------------------ the forwarded exports (generated) */
#define D __declspec(dllexport)
/* GENERATED-BEGIN: python tools/harness/movielog.py gen (from the game's binkw32.dll exports) */
static FARPROC p_BinkBufferBlit;
D __declspec(naked) void __stdcall BinkBufferBlit(int a0, int a1, int a2) { __asm jmp dword ptr [p_BinkBufferBlit] }
static FARPROC p_BinkBufferCheckWinPos;
D __declspec(naked) void __stdcall BinkBufferCheckWinPos(int a0, int a1, int a2) { __asm jmp dword ptr [p_BinkBufferCheckWinPos] }
static FARPROC p_BinkBufferClear;
D __declspec(naked) void __stdcall BinkBufferClear(int a0, int a1) { __asm jmp dword ptr [p_BinkBufferClear] }
static FARPROC p_BinkBufferClose;
D __declspec(naked) void __stdcall BinkBufferClose(int a0) { __asm jmp dword ptr [p_BinkBufferClose] }
static FARPROC p_BinkBufferGetDescription;
D __declspec(naked) void __stdcall BinkBufferGetDescription(int a0) { __asm jmp dword ptr [p_BinkBufferGetDescription] }
static FARPROC p_BinkBufferGetError;
D __declspec(naked) void __stdcall BinkBufferGetError(void) { __asm jmp dword ptr [p_BinkBufferGetError] }
static FARPROC p_BinkBufferLock;
D __declspec(naked) void __stdcall BinkBufferLock(int a0) { __asm jmp dword ptr [p_BinkBufferLock] }
static FARPROC p_BinkBufferOpen;
D __declspec(naked) void __stdcall BinkBufferOpen(int a0, int a1, int a2, int a3) { __asm jmp dword ptr [p_BinkBufferOpen] }
static FARPROC p_BinkBufferSetDirectDraw;
D __declspec(naked) void __stdcall BinkBufferSetDirectDraw(int a0, int a1) { __asm jmp dword ptr [p_BinkBufferSetDirectDraw] }
static FARPROC p_BinkBufferSetHWND;
D __declspec(naked) void __stdcall BinkBufferSetHWND(int a0, int a1) { __asm jmp dword ptr [p_BinkBufferSetHWND] }
static FARPROC p_BinkBufferSetOffset;
D __declspec(naked) void __stdcall BinkBufferSetOffset(int a0, int a1, int a2) { __asm jmp dword ptr [p_BinkBufferSetOffset] }
static FARPROC p_BinkBufferSetResolution;
D __declspec(naked) void __stdcall BinkBufferSetResolution(int a0, int a1, int a2) { __asm jmp dword ptr [p_BinkBufferSetResolution] }
static FARPROC p_BinkBufferSetScale;
D __declspec(naked) void __stdcall BinkBufferSetScale(int a0, int a1, int a2) { __asm jmp dword ptr [p_BinkBufferSetScale] }
static FARPROC p_BinkBufferUnlock;
D __declspec(naked) void __stdcall BinkBufferUnlock(int a0) { __asm jmp dword ptr [p_BinkBufferUnlock] }
static FARPROC p_BinkCheckCursor;
D __declspec(naked) void __stdcall BinkCheckCursor(int a0, int a1, int a2, int a3, int a4) { __asm jmp dword ptr [p_BinkCheckCursor] }
static FARPROC p_BinkClose;
static FARPROC p_BinkCloseTrack;
D __declspec(naked) void __stdcall BinkCloseTrack(int a0) { __asm jmp dword ptr [p_BinkCloseTrack] }
static FARPROC p_BinkCopyToBuffer;
static FARPROC p_BinkDDSurfaceType;
D __declspec(naked) void __stdcall BinkDDSurfaceType(int a0) { __asm jmp dword ptr [p_BinkDDSurfaceType] }
static FARPROC p_BinkDX8SurfaceType;
D __declspec(naked) void __stdcall BinkDX8SurfaceType(int a0) { __asm jmp dword ptr [p_BinkDX8SurfaceType] }
static FARPROC p_BinkDoFrame;
static FARPROC p_BinkGetError;
D __declspec(naked) void __stdcall BinkGetError(void) { __asm jmp dword ptr [p_BinkGetError] }
static FARPROC p_BinkGetKeyFrame;
D __declspec(naked) void __stdcall BinkGetKeyFrame(int a0, int a1, int a2) { __asm jmp dword ptr [p_BinkGetKeyFrame] }
static FARPROC p_BinkGetRealtime;
D __declspec(naked) void __stdcall BinkGetRealtime(int a0, int a1, int a2) { __asm jmp dword ptr [p_BinkGetRealtime] }
static FARPROC p_BinkGetRects;
D __declspec(naked) void __stdcall BinkGetRects(int a0, int a1) { __asm jmp dword ptr [p_BinkGetRects] }
static FARPROC p_BinkGetSummary;
D __declspec(naked) void __stdcall BinkGetSummary(int a0, int a1) { __asm jmp dword ptr [p_BinkGetSummary] }
static FARPROC p_BinkGetTrackData;
D __declspec(naked) void __stdcall BinkGetTrackData(int a0, int a1) { __asm jmp dword ptr [p_BinkGetTrackData] }
static FARPROC p_BinkGetTrackID;
D __declspec(naked) void __stdcall BinkGetTrackID(int a0, int a1) { __asm jmp dword ptr [p_BinkGetTrackID] }
static FARPROC p_BinkGetTrackMaxSize;
D __declspec(naked) void __stdcall BinkGetTrackMaxSize(int a0, int a1) { __asm jmp dword ptr [p_BinkGetTrackMaxSize] }
static FARPROC p_BinkGetTrackType;
D __declspec(naked) void __stdcall BinkGetTrackType(int a0, int a1) { __asm jmp dword ptr [p_BinkGetTrackType] }
static FARPROC p_BinkGoto;
static FARPROC p_BinkIsSoftwareCursor;
D __declspec(naked) void __stdcall BinkIsSoftwareCursor(int a0, int a1) { __asm jmp dword ptr [p_BinkIsSoftwareCursor] }
static FARPROC p_BinkLogoAddress;
D __declspec(naked) void __stdcall BinkLogoAddress(void) { __asm jmp dword ptr [p_BinkLogoAddress] }
static FARPROC p_BinkNextFrame;
static FARPROC p_BinkOpen;
static FARPROC p_BinkOpenDirectSound;
D __declspec(naked) void __stdcall BinkOpenDirectSound(int a0) { __asm jmp dword ptr [p_BinkOpenDirectSound] }
static FARPROC p_BinkOpenMiles;
D __declspec(naked) void __stdcall BinkOpenMiles(int a0) { __asm jmp dword ptr [p_BinkOpenMiles] }
static FARPROC p_BinkOpenTrack;
D __declspec(naked) void __stdcall BinkOpenTrack(int a0, int a1) { __asm jmp dword ptr [p_BinkOpenTrack] }
static FARPROC p_BinkOpenWaveOut;
D __declspec(naked) void __stdcall BinkOpenWaveOut(int a0) { __asm jmp dword ptr [p_BinkOpenWaveOut] }
static FARPROC p_BinkPause;
D __declspec(naked) void __stdcall BinkPause(int a0, int a1) { __asm jmp dword ptr [p_BinkPause] }
static FARPROC p_BinkRestoreCursor;
D __declspec(naked) void __stdcall BinkRestoreCursor(int a0) { __asm jmp dword ptr [p_BinkRestoreCursor] }
static FARPROC p_BinkService;
D __declspec(naked) void __stdcall BinkService(int a0) { __asm jmp dword ptr [p_BinkService] }
static FARPROC p_BinkSetError;
D __declspec(naked) void __stdcall BinkSetError(int a0) { __asm jmp dword ptr [p_BinkSetError] }
static FARPROC p_BinkSetFrameRate;
D __declspec(naked) void __stdcall BinkSetFrameRate(int a0, int a1) { __asm jmp dword ptr [p_BinkSetFrameRate] }
static FARPROC p_BinkSetIO;
D __declspec(naked) void __stdcall BinkSetIO(int a0) { __asm jmp dword ptr [p_BinkSetIO] }
static FARPROC p_BinkSetIOSize;
D __declspec(naked) void __stdcall BinkSetIOSize(int a0) { __asm jmp dword ptr [p_BinkSetIOSize] }
static FARPROC p_BinkSetPan;
D __declspec(naked) void __stdcall BinkSetPan(int a0, int a1) { __asm jmp dword ptr [p_BinkSetPan] }
static FARPROC p_BinkSetSimulate;
D __declspec(naked) void __stdcall BinkSetSimulate(int a0) { __asm jmp dword ptr [p_BinkSetSimulate] }
static FARPROC p_BinkSetSoundOnOff;
D __declspec(naked) void __stdcall BinkSetSoundOnOff(int a0, int a1) { __asm jmp dword ptr [p_BinkSetSoundOnOff] }
static FARPROC p_BinkSetSoundSystem;
static FARPROC p_BinkSetSoundTrack;
D __declspec(naked) void __stdcall BinkSetSoundTrack(int a0) { __asm jmp dword ptr [p_BinkSetSoundTrack] }
static FARPROC p_BinkSetVideoOnOff;
D __declspec(naked) void __stdcall BinkSetVideoOnOff(int a0, int a1) { __asm jmp dword ptr [p_BinkSetVideoOnOff] }
static FARPROC p_BinkSetVolume;
static FARPROC p_BinkWait;
static FARPROC p_RADSetMemory;
D __declspec(naked) void __stdcall RADSetMemory(int a0, int a1) { __asm jmp dword ptr [p_RADSetMemory] }
static FARPROC p_RADTimerRead;
D __declspec(naked) void __stdcall RADTimerRead(void) { __asm jmp dword ptr [p_RADTimerRead] }
static FARPROC p_YUV_blit_16a1bpp;
D __declspec(naked) void __stdcall YUV_blit_16a1bpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_16a1bpp] }
static FARPROC p_YUV_blit_16a1bpp_mask;
D __declspec(naked) void __stdcall YUV_blit_16a1bpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_16a1bpp_mask] }
static FARPROC p_YUV_blit_16a4bpp;
D __declspec(naked) void __stdcall YUV_blit_16a4bpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_16a4bpp] }
static FARPROC p_YUV_blit_16a4bpp_mask;
D __declspec(naked) void __stdcall YUV_blit_16a4bpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_16a4bpp_mask] }
static FARPROC p_YUV_blit_16bpp;
D __declspec(naked) void __stdcall YUV_blit_16bpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_16bpp] }
static FARPROC p_YUV_blit_16bpp_mask;
D __declspec(naked) void __stdcall YUV_blit_16bpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_16bpp_mask] }
static FARPROC p_YUV_blit_24bpp;
D __declspec(naked) void __stdcall YUV_blit_24bpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_24bpp] }
static FARPROC p_YUV_blit_24bpp_mask;
D __declspec(naked) void __stdcall YUV_blit_24bpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_24bpp_mask] }
static FARPROC p_YUV_blit_24rbpp;
D __declspec(naked) void __stdcall YUV_blit_24rbpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_24rbpp] }
static FARPROC p_YUV_blit_24rbpp_mask;
D __declspec(naked) void __stdcall YUV_blit_24rbpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_24rbpp_mask] }
static FARPROC p_YUV_blit_32abpp;
D __declspec(naked) void __stdcall YUV_blit_32abpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_32abpp] }
static FARPROC p_YUV_blit_32abpp_mask;
D __declspec(naked) void __stdcall YUV_blit_32abpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_32abpp_mask] }
static FARPROC p_YUV_blit_32bpp;
D __declspec(naked) void __stdcall YUV_blit_32bpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_32bpp] }
static FARPROC p_YUV_blit_32bpp_mask;
D __declspec(naked) void __stdcall YUV_blit_32bpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_32bpp_mask] }
static FARPROC p_YUV_blit_32rabpp;
D __declspec(naked) void __stdcall YUV_blit_32rabpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_32rabpp] }
static FARPROC p_YUV_blit_32rabpp_mask;
D __declspec(naked) void __stdcall YUV_blit_32rabpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_32rabpp_mask] }
static FARPROC p_YUV_blit_32rbpp;
D __declspec(naked) void __stdcall YUV_blit_32rbpp(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_32rbpp] }
static FARPROC p_YUV_blit_32rbpp_mask;
D __declspec(naked) void __stdcall YUV_blit_32rbpp_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_32rbpp_mask] }
static FARPROC p_YUV_blit_UYVY;
D __declspec(naked) void __stdcall YUV_blit_UYVY(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_UYVY] }
static FARPROC p_YUV_blit_UYVY_mask;
D __declspec(naked) void __stdcall YUV_blit_UYVY_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_UYVY_mask] }
static FARPROC p_YUV_blit_YUY2;
D __declspec(naked) void __stdcall YUV_blit_YUY2(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_YUY2] }
static FARPROC p_YUV_blit_YUY2_mask;
D __declspec(naked) void __stdcall YUV_blit_YUY2_mask(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11) { __asm jmp dword ptr [p_YUV_blit_YUY2_mask] }
static FARPROC p_YUV_blit_YV12;
D __declspec(naked) void __stdcall YUV_blit_YV12(int a0, int a1, int a2, int a3, int a4, int a5, int a6, int a7, int a8, int a9, int a10, int a11, int a12) { __asm jmp dword ptr [p_YUV_blit_YV12] }
static FARPROC p_YUV_init;
D __declspec(naked) void __stdcall YUV_init(int a0) { __asm jmp dword ptr [p_YUV_init] }
static FARPROC p_radfree;
D __declspec(naked) void __stdcall radfree(int a0) { __asm jmp dword ptr [p_radfree] }
static FARPROC p_radmalloc;
D __declspec(naked) void __stdcall radmalloc(int a0) { __asm jmp dword ptr [p_radmalloc] }
static const struct { const char *name; FARPROC *p; } Table[] = {
    {"_BinkBufferBlit@12", &p_BinkBufferBlit},
    {"_BinkBufferCheckWinPos@12", &p_BinkBufferCheckWinPos},
    {"_BinkBufferClear@8", &p_BinkBufferClear},
    {"_BinkBufferClose@4", &p_BinkBufferClose},
    {"_BinkBufferGetDescription@4", &p_BinkBufferGetDescription},
    {"_BinkBufferGetError@0", &p_BinkBufferGetError},
    {"_BinkBufferLock@4", &p_BinkBufferLock},
    {"_BinkBufferOpen@16", &p_BinkBufferOpen},
    {"_BinkBufferSetDirectDraw@8", &p_BinkBufferSetDirectDraw},
    {"_BinkBufferSetHWND@8", &p_BinkBufferSetHWND},
    {"_BinkBufferSetOffset@12", &p_BinkBufferSetOffset},
    {"_BinkBufferSetResolution@12", &p_BinkBufferSetResolution},
    {"_BinkBufferSetScale@12", &p_BinkBufferSetScale},
    {"_BinkBufferUnlock@4", &p_BinkBufferUnlock},
    {"_BinkCheckCursor@20", &p_BinkCheckCursor},
    {"_BinkClose@4", &p_BinkClose},
    {"_BinkCloseTrack@4", &p_BinkCloseTrack},
    {"_BinkCopyToBuffer@28", &p_BinkCopyToBuffer},
    {"_BinkDDSurfaceType@4", &p_BinkDDSurfaceType},
    {"_BinkDX8SurfaceType@4", &p_BinkDX8SurfaceType},
    {"_BinkDoFrame@4", &p_BinkDoFrame},
    {"_BinkGetError@0", &p_BinkGetError},
    {"_BinkGetKeyFrame@12", &p_BinkGetKeyFrame},
    {"_BinkGetRealtime@12", &p_BinkGetRealtime},
    {"_BinkGetRects@8", &p_BinkGetRects},
    {"_BinkGetSummary@8", &p_BinkGetSummary},
    {"_BinkGetTrackData@8", &p_BinkGetTrackData},
    {"_BinkGetTrackID@8", &p_BinkGetTrackID},
    {"_BinkGetTrackMaxSize@8", &p_BinkGetTrackMaxSize},
    {"_BinkGetTrackType@8", &p_BinkGetTrackType},
    {"_BinkGoto@12", &p_BinkGoto},
    {"_BinkIsSoftwareCursor@8", &p_BinkIsSoftwareCursor},
    {"_BinkLogoAddress@0", &p_BinkLogoAddress},
    {"_BinkNextFrame@4", &p_BinkNextFrame},
    {"_BinkOpen@8", &p_BinkOpen},
    {"_BinkOpenDirectSound@4", &p_BinkOpenDirectSound},
    {"_BinkOpenMiles@4", &p_BinkOpenMiles},
    {"_BinkOpenTrack@8", &p_BinkOpenTrack},
    {"_BinkOpenWaveOut@4", &p_BinkOpenWaveOut},
    {"_BinkPause@8", &p_BinkPause},
    {"_BinkRestoreCursor@4", &p_BinkRestoreCursor},
    {"_BinkService@4", &p_BinkService},
    {"_BinkSetError@4", &p_BinkSetError},
    {"_BinkSetFrameRate@8", &p_BinkSetFrameRate},
    {"_BinkSetIO@4", &p_BinkSetIO},
    {"_BinkSetIOSize@4", &p_BinkSetIOSize},
    {"_BinkSetPan@8", &p_BinkSetPan},
    {"_BinkSetSimulate@4", &p_BinkSetSimulate},
    {"_BinkSetSoundOnOff@8", &p_BinkSetSoundOnOff},
    {"_BinkSetSoundSystem@8", &p_BinkSetSoundSystem},
    {"_BinkSetSoundTrack@4", &p_BinkSetSoundTrack},
    {"_BinkSetVideoOnOff@8", &p_BinkSetVideoOnOff},
    {"_BinkSetVolume@8", &p_BinkSetVolume},
    {"_BinkWait@4", &p_BinkWait},
    {"_RADSetMemory@8", &p_RADSetMemory},
    {"_RADTimerRead@0", &p_RADTimerRead},
    {"_YUV_blit_16a1bpp@52", &p_YUV_blit_16a1bpp},
    {"_YUV_blit_16a1bpp_mask@52", &p_YUV_blit_16a1bpp_mask},
    {"_YUV_blit_16a4bpp@52", &p_YUV_blit_16a4bpp},
    {"_YUV_blit_16a4bpp_mask@52", &p_YUV_blit_16a4bpp_mask},
    {"_YUV_blit_16bpp@48", &p_YUV_blit_16bpp},
    {"_YUV_blit_16bpp_mask@48", &p_YUV_blit_16bpp_mask},
    {"_YUV_blit_24bpp@48", &p_YUV_blit_24bpp},
    {"_YUV_blit_24bpp_mask@48", &p_YUV_blit_24bpp_mask},
    {"_YUV_blit_24rbpp@48", &p_YUV_blit_24rbpp},
    {"_YUV_blit_24rbpp_mask@48", &p_YUV_blit_24rbpp_mask},
    {"_YUV_blit_32abpp@52", &p_YUV_blit_32abpp},
    {"_YUV_blit_32abpp_mask@52", &p_YUV_blit_32abpp_mask},
    {"_YUV_blit_32bpp@48", &p_YUV_blit_32bpp},
    {"_YUV_blit_32bpp_mask@48", &p_YUV_blit_32bpp_mask},
    {"_YUV_blit_32rabpp@52", &p_YUV_blit_32rabpp},
    {"_YUV_blit_32rabpp_mask@52", &p_YUV_blit_32rabpp_mask},
    {"_YUV_blit_32rbpp@48", &p_YUV_blit_32rbpp},
    {"_YUV_blit_32rbpp_mask@48", &p_YUV_blit_32rbpp_mask},
    {"_YUV_blit_UYVY@48", &p_YUV_blit_UYVY},
    {"_YUV_blit_UYVY_mask@48", &p_YUV_blit_UYVY_mask},
    {"_YUV_blit_YUY2@48", &p_YUV_blit_YUY2},
    {"_YUV_blit_YUY2_mask@48", &p_YUV_blit_YUY2_mask},
    {"_YUV_blit_YV12@52", &p_YUV_blit_YV12},
    {"_YUV_init@4", &p_YUV_init},
    {"_radfree@4", &p_radfree},
    {"_radmalloc@4", &p_radmalloc},
};
/* GENERATED-END */

/* ------------------------------------------------------------------ the log */

typedef unsigned long u32;

/* the start of bink.h's BINK: the only fields read */
typedef struct {
    u32 Width, Height, Frames, FrameNum, LastFrameNum, FrameRate, FrameRateDiv, ReadError, OpenFlags, BinkType, Size;
} Bink;

#define SURFACE_MASK 15
#define COPY_SCALE_MASK 0x70000000UL
#define COPY_NOSCALING 0x70000000UL

typedef unsigned long (WINAPI *FrameFn)(void);

static HMODULE Real;
static int Missing;
static CRITICAL_SECTION Lock;
static HANDLE LogFile = INVALID_HANDLE_VALUE;
static int Enabled = -1;            /* -1 not decided yet, 0 off, 1 on */
static FrameFn Frame;
static unsigned long Index;
static char Line[1024];
static int Len;

static void Put(const char *s)
{
    int n = (int)strlen(s);
    if (Len + n < (int)sizeof(Line) - 4) {
        memcpy(Line + Len, s, n);
        Len += n;
    }
}

static void Kv_U(const char *k, u32 v)
{
    char b[64];
    sprintf(b, ",\"%s\":%lu", k, v);
    Put(b);
}

static void Kv_I(const char *k, long v)
{
    char b[64];
    sprintf(b, ",\"%s\":%ld", k, v);
    Put(b);
}

static void Kv_S(const char *k, const char *v)
{
    char b[600];
    int n = 0;
    sprintf(b, ",\"%s\":\"", k);
    Put(b);
    for (; *v && n < (int)sizeof(b) - 8; v++) {
        unsigned char c = (unsigned char)*v;
        if (c == '"' || c == '\\') { b[n++] = '\\'; b[n++] = (char)c; }
        else if (c < 0x20 || c > 0x7E) { sprintf(b + n, "\\u%04x", c); n += 6; }
        else b[n++] = (char)c;
    }
    b[n] = 0;
    Put(b);
    Put("\"");
}

static void Write_Line(void)
{
    DWORD w;
    Put("}\n");
    WriteFile(LogFile, Line, Len, &w, 0);
}

static void Open_Log(void)
{
    char path[MAX_PATH], b[160];
    DWORD n = GetEnvironmentVariableA("BINKW32LOG_FILE", path, sizeof(path));
    Enabled = 0;
    if (n == 0 || n >= sizeof(path))
        return;
    LogFile = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, 0, CREATE_ALWAYS,
                          FILE_ATTRIBUTE_NORMAL, 0);
    if (LogFile == INVALID_HANDLE_VALUE)
        return;
    Enabled = 1;
    Len = 0;
    sprintf(b, "{\"i\":0,\"ev\":\"log\",\"name\":\"binkw32log\",\"version\":1,\"exports\":%d,\"missing\":%d",
            (int)(sizeof(Table) / sizeof(Table[0])), Missing);
    Put(b);
    Write_Line();
}

static int Logging(void)
{
    int on;
    EnterCriticalSection(&Lock);
    if (Enabled < 0)
        Open_Log();
    on = Enabled;
    LeaveCriticalSection(&Lock);
    return on;
}

/* Starts an event line and takes the lock; returns 0 when logging is off. */
static int Ev(const char *ev)
{
    char b[64];
    EnterCriticalSection(&Lock);
    if (Enabled < 0)
        Open_Log();
    if (!Enabled) {
        LeaveCriticalSection(&Lock);
        return 0;
    }
    if (!Frame) {
        HMODULE d3d = GetModuleHandleA("d3d8.dll");
        if (d3d)
            Frame = (FrameFn)GetProcAddress(d3d, "D3d8shot_Frame");
    }
    Len = 0;
    sprintf(b, "{\"i\":%lu", ++Index);
    Put(b);
    if (Frame)
        Kv_U("f", Frame());
    Kv_S("ev", ev);
    return 1;
}

static void Ev_End(void)
{
    Write_Line();
    LeaveCriticalSection(&Lock);
}

/* ------------------------------------------------------------------ the logged exports */

typedef Bink *(WINAPI *OpenFn)(const char *, u32);
typedef void (WINAPI *BinkFn)(Bink *);
typedef long (WINAPI *BinkRetFn)(Bink *);
typedef long (WINAPI *CopyFn)(Bink *, void *, long, u32, u32, u32, u32);
typedef void (WINAPI *GotoFn)(Bink *, u32, long);
typedef void (WINAPI *VolumeFn)(Bink *, long);
typedef long (WINAPI *SoundSystemFn)(void *, u32);

D Bink *__stdcall BinkOpen(const char *name, u32 flags)
{
    Bink *b = ((OpenFn)p_BinkOpen)(name, flags);
    DWORD err = GetLastError();         /* the client sees the real call's, not the log's */
    if (Ev("open")) {
        char base[MAX_PATH];
        const char *s = name ? name : "", *p;
        int n;
        /* BINKFROMMEMORY: name is the file's bytes, not a string */
        if (flags & 0x04000000UL)
            s = "(memory)";
        for (p = s; *p; p++)
            if (*p == '/' || *p == '\\')
                s = p + 1;
        for (n = 0; s[n] && n < MAX_PATH - 1; n++)
            base[n] = (char)(s[n] >= 'A' && s[n] <= 'Z' ? s[n] + 32 : s[n]);
        base[n] = 0;
        Kv_S("file", base);
        Kv_U("flags", flags);
        Kv_U("ok", b ? 1 : 0);
        if (b) {
            Kv_U("w", b->Width);
            Kv_U("h", b->Height);
            Kv_U("frames", b->Frames);
            Kv_U("rate", b->FrameRate);
            Kv_U("rate_div", b->FrameRateDiv);
            Kv_U("size", b->Size);
        }
        Ev_End();
    }
    SetLastError(err);
    return b;
}

D void __stdcall BinkClose(Bink *b)
{
    u32 n = b ? b->FrameNum : 0;
    DWORD err;
    ((BinkFn)p_BinkClose)(b);
    err = GetLastError();
    if (Ev("close")) { Kv_U("n", n); Ev_End(); }
    SetLastError(err);
}

D long __stdcall BinkWait(Bink *b)
{
    u32 n = b ? b->FrameNum : 0;
    long r = ((BinkRetFn)p_BinkWait)(b);
    DWORD err = GetLastError();
    if (Ev("wait")) { Kv_U("n", n); Kv_I("ret", r); Ev_End(); }
    SetLastError(err);
    return r;
}

D long __stdcall BinkDoFrame(Bink *b)
{
    u32 n = b ? b->FrameNum : 0;
    long r = ((BinkRetFn)p_BinkDoFrame)(b);
    DWORD err = GetLastError();
    if (Ev("do_frame")) { Kv_U("n", n); Kv_I("ret", r); Ev_End(); }
    SetLastError(err);
    return r;
}

D void __stdcall BinkNextFrame(Bink *b)
{
    u32 n = b ? b->FrameNum : 0;
    DWORD err;
    ((BinkFn)p_BinkNextFrame)(b);
    err = GetLastError();
    if (Ev("next_frame")) { Kv_U("n", n); Ev_End(); }
    SetLastError(err);
}

D void __stdcall BinkGoto(Bink *b, u32 frame, long flags)
{
    u32 n = b ? b->FrameNum : 0;
    DWORD err;
    ((GotoFn)p_BinkGoto)(b, frame, flags);
    err = GetLastError();
    if (Ev("goto")) { Kv_U("n", n); Kv_U("to", frame); Kv_I("flags", flags); Ev_End(); }
    SetLastError(err);
}

static int Pixel_Bytes(u32 flags)
{
    switch (flags & SURFACE_MASK) {
    case 1: case 2: return 3;                                   /* 24, 24R */
    case 3: case 4: case 5: case 6: return 4;                   /* 32, 32R, 32A, 32RA */
    case 7: case 8: case 9: case 10: case 11: case 12:          /* 4444, 5551, 555, 565, 655, 664 */
    case 13: case 14: return 2;                                 /* YUY2, UYVY */
    default: return 0;                                          /* 8P, YV12 (planar) */
    }
}

/* FNV-1a 64 of ROWS rows of ROW bytes. Each piece is copied out first: the destination may be write-combined
   memory (a locked surface), which is slow to read a byte at a time. */
static void Fnv_Hex(const unsigned char *p, long pitch, u32 row, u32 rows, char *out)
{
    unsigned __int64 x = 0xcbf29ce484222325ui64;
    unsigned char scratch[2048];
    u32 i, k, at, n;
    for (i = 0; i < rows; i++, p += pitch)
        for (at = 0; at < row; at += n) {
            n = row - at < sizeof(scratch) ? row - at : (u32)sizeof(scratch);
            memcpy(scratch, p + at, n);
            for (k = 0; k < n; k++)
                x = (x ^ scratch[k]) * 0x100000001b3ui64;
        }
    sprintf(out, "%08lx%08lx", (u32)(x >> 32), (u32)x);
}

D long __stdcall BinkCopyToBuffer(Bink *b, void *dest, long pitch, u32 destheight, u32 x, u32 y, u32 flags)
{
    u32 n = b ? b->FrameNum : 0;
    long r = ((CopyFn)p_BinkCopyToBuffer)(b, dest, pitch, destheight, x, y, flags);
    DWORD err = GetLastError();
    u32 rows = 0;
    char hex[20];
    hex[0] = 0;
    if (b && destheight > y)
        rows = b->Height < destheight - y ? b->Height : destheight - y;
    /* hashed before the lock is taken */
    if (Logging() && r == 0 && b && dest && rows && pitch) {
        int bpp = Pixel_Bytes(flags);
        u32 scale = flags & COPY_SCALE_MASK, span = (u32)(pitch < 0 ? -pitch : pitch);
        /* a scaled copy (a file or a flag asking for 2x) is not sized here */
        if (bpp && (scale == COPY_NOSCALING || (scale == 0 && !(b->BinkType & COPY_SCALE_MASK)))
                && x <= span && b->Width <= span && (x + b->Width) * bpp <= span)
            Fnv_Hex((const unsigned char *)dest + (long)y * pitch + (long)x * bpp, pitch, b->Width * bpp, rows, hex);
    }
    if (Ev("copy")) {
        Kv_U("n", n);
        Kv_I("ret", r);
        Kv_U("flags", flags);
        Kv_U("x", x);
        Kv_U("y", y);
        Kv_I("pitch", pitch);
        Kv_U("rows", rows);
        if (hex[0])
            Kv_S("hash", hex);
        else
            Put(",\"hash\":null");
        Ev_End();
    }
    SetLastError(err);
    return r;
}

/* Whether OPEN is BinkOpenDirectSound as the client can name it: this proxy's export (an import declared
   __declspec(dllimport): the client passes the import table's value), or the client's own import thunk, a
   "jmp [slot]" (FF 25) whose slot holds that export (an import not declared so: the client passes the thunk's
   address). Either way the real DLL gets its own function. */
static int Is_Direct_Sound(const void *open)
{
    const unsigned char *p = (const unsigned char *)open;
    if (open == (const void *)BinkOpenDirectSound)
        return 1;
    return p && p[0] == 0xFF && p[1] == 0x25 && **(const void ***)(p + 2) == (const void *)BinkOpenDirectSound;
}

D long __stdcall BinkSetSoundSystem(void *open, u32 param)
{
    int ds = Is_Direct_Sound(open);
    long r = ((SoundSystemFn)p_BinkSetSoundSystem)(ds ? (void *)p_BinkOpenDirectSound : open, param);
    DWORD err = GetLastError();
    if (Ev("sound_system")) { Kv_S("provider", ds ? "directsound" : "other"); Ev_End(); }
    SetLastError(err);
    return r;
}

D void __stdcall BinkSetVolume(Bink *b, long v)
{
    DWORD err;
    ((VolumeFn)p_BinkSetVolume)(b, v);
    err = GetLastError();
    if (Ev("volume")) { Kv_I("v", v); Ev_End(); }
    SetLastError(err);
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved)
{
    char path[MAX_PATH + 32], *slash;
    int k;
    DWORD n;
    (void)reserved;
    if (reason != DLL_PROCESS_ATTACH)
        return TRUE;
    DisableThreadLibraryCalls(inst);
    InitializeCriticalSection(&Lock);
    n = GetModuleFileNameA(inst, path, MAX_PATH);
    if (!n || n >= MAX_PATH)        /* a cut path would load another DLL, or none */
        return FALSE;
    slash = strrchr(path, '\\');
    strcpy(slash ? slash + 1 : path, "binkw32real\\binkw32.dll");
    Real = LoadLibraryA(path);
    if (!Real)
        return FALSE;
    for (k = 0; k < (int)(sizeof(Table) / sizeof(Table[0])); k++) {
        *Table[k].p = GetProcAddress(Real, Table[k].name);
        if (!*Table[k].p)
            Missing++;          /* logged in the header: the log is then NOT COMPARABLE */
    }
    return TRUE;
}
