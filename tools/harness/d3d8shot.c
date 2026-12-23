// Earth & Beyond client (reconstruction)
/*
** d3d8shot: a d3d8.dll proxy that saves a D3D8 program's own frames (M2.1 reference captures).
**
** Put the built d3d8.dll next to the program (in a copy of its folder). The program's
** LoadLibrary("D3D8.DLL") finds it first; it loads the system's d3d8.dll and passes every call on.
** It patches two vtable slots: IDirect3D8::CreateDevice, to find the device, and
** IDirect3DDevice8::Present, to copy the back buffer of chosen frames into a system-memory
** surface before it is presented. Only the program's own back buffer is read: never the screen.
** It also logs the program's CreateFileA and CreateFileW calls (its import table entries) to show which
** files it opens (open question O1 in docs/vidtest.md). Both write one line format, 'CreateFileA("PATH", ..)',
** the W path converted to the ANSI code page: the lines are the game's file opens (e2e's proxy patterns and
** wait-quiet; docs/client-contract.md C-EVT-2), whichever API opened them. CreateFileW is what a client linked
** with the current MSVC CRT calls for fopen and _open (EnB-Next's transitional build: enb_client.log). Retail
** (VC6's CRT: CreateFileA) and client-exact import CreateFileW too but called it 0 times in the default set
** (2026-12-16): their logs are unchanged by the hook.
**
** Environment:
**   D3D8SHOT_DIR    folder for the log and the screenshots (default: the current directory)
**   D3D8SHOT_EVERY  save every Nth presented frame (default 0: none)
**   D3D8SHOT_FRAMES also save these frames, comma-separated (1 = the first frame presented); with D3D8SHOT_DRAWLOG=1
**                   and the clock layer on (D3D8SHOT_CLOCK) each is draw-logged too, as shot_frame_NNNNN.json and .bmp
**                   (a shot at a fixed frame: what the clock layer's runs are compared at, detclock.c)
**   D3D8SHOT_MAX    at most this many screenshots (default 200)
**   D3D8SHOT_DRAWTRACE FIRST-LAST: a compact line per draw call of every frame FIRST..LAST (frames numbered as the
**                   shots are) to D3D8SHOT_DRAWTRACE_FILE (default <D3D8SHOT_DIR>\drawtrace.txt), for comparing two
**                   runs frame by frame (tools/harness/drawtrace.py; the format at Trace_Draw). Off: nothing changes
**   D3D8SHOT_DRAWTRACE_VERTS 1: each draw trace line also hashes what the draw reads of its vertices (positions,
**                   diffuse colours) and indices, so a particle drawn with the same state but another colour or place
**                   shows (the 'v:' field at Trace_Draw). It shadows the buffers from the start as D3D8SHOT_DUMP=0
**                   does. Off (default): the lines are as before
**   D3D8SHOT_DRAWTRACE_PEEK ADDR:LEN[,ADDR:LEN...] (hex address, decimal length up to 64; at most 8): with the draw
**                   trace, the program's memory there at the end of each traced frame as an 'M' line (a static such as
**                   a random generator's state, from the exe's map; the address is the exe's own). Off: no M lines
**   D3D8SHOT_LODTRACE FIRST-LAST: PredictiveLODOptimizerClass::Optimize_LODs at its entry and its exit in every frame
**                   FIRST..LAST: max_cost, TotalCost, NumObjects and each object of its array (pointer, vtable, LOD level,
**                   cost, value, post-increment value) before and after, to D3D8SHOT_LODTRACE_FILE (default
**                   <D3D8SHOT_DIR>\lodtrace.txt; tools/harness/lodtrace.py compares two). Needs D3D8SHOT_LODTRACE_AT
**                   (the exe's addresses; detswitches.py sets it under the virtual clock). Off: the code is not patched
**   D3D8SHOT_DUMP   dump every draw call of these frames, comma-separated (M2.4: the land's geometry). With it set
**                   (0: no frame, only the buffers shadowed from the start), a trigger shot named dump_* also dumps
**                   the frame after the shot (an e2e 'shot dump_NAME' step: a dump on an event, not a frame number)
**   D3D8SHOT_STACK_AT FRAME:DRAW[,FRAME:DRAW...] (at most 8; default none): who set the world matrix of a draw. In
**                   a draw-logged frame (D3D8SHOT_FRAMES or a shot), at that draw (its index "i" in the draw log),
**                   'stackat' lines in d3d8shot.log: the last SetTransform(D3DTS_WORLD) calls up to it (at most 4 since
**                   the previous draw, else the one latest), whether each set the draw's world, and each one's return
**                   addresses into the program's image (a stack scan, innermost first; the first is the caller itself,
**                   the rest may hold stale words). ADDR+OFF>TARGET: the word OFF bytes above the caller's, after a
**                   direct call of TARGET ('?': an indirect call). tools/harness/symbolize.py MAPFILE LOGFILE names them
**   D3D8SHOT_TRIGGER a file path: when it exists at a Present (looked at every 8th), that frame is saved as
**                   shot_<the file's first line>_NNNNN.bmp and the file deleted (tools/harness/e2e.py's 'shot' step:
**                   a shot on an event, not at a frame number). A first line 'mark NAME' is a marker instead:
**                   logged, and passed to the program's exported Stub_Log_Mark when it has one (the other way,
**                   the program's own lines into this log: the D3D8Shot_Event export, below). A first line
**                   'gadgets ...' is the UI layout query (d3d8shot_ui.c, test-plan C7): its answer file, no shot
**   D3D8SHOT_CREATOR_DIR a folder: the Character and Starship Creator's Avatar<N>.dat are opened there instead of in
**                   the machine's Common AppData folder (one per run: the machine's is shared by every client on the
**                   host); the CreateFileA log line keeps the client's own path. CreateFileW, DeleteFileA and
**                   DeleteFileW of such a path too (the Creator's Delete_Avatar, RawFileClass::Delete; #45). A
**                   value that does not fit fails every open of a Creator file (logged), never the machine's
**   D3D8SHOT_DRAWLOG 1: a trigger shot is taken one frame later, and that frame's draw calls, textures and view
**                   and projection matrices go to shot_<name>_NNNNN.json beside it (the draw log, below
**                   Log_Draw; test-plan C3). Off: nothing changes
**   D3D8SHOT_CAMERAMAP a named shared memory block (the camera channel, below): at every 2nd Present the frame's view
**                   matrices are published into it as text, one line each ('frame N view K of M:' and the 16 floats of
**                   the K-th SetTransform(D3DTS_VIEW) of the frame, the first 4 distinct ones): where the program's camera
**                   is, for a harness that steers by it (tools/harness/e2e.py's pose / walk steps; camchan.py reads it
**                   and writes camera.txt, the last publication, at the session's end). No file is written: a file
**                   rewritten every 2 frames was created, scanned and renamed by Defender's on-access scanner each time
**                   (2026-12-16, README "Defender and file churn")
**   D3D8SHOT_QUEUE  frame-scheduled input and shots (test-plan section 11, phase 4; e2e.py under the clock layer):
**                   a file e2e appends to, read on at every Present through one handle (no open a frame), one entry a
**                   line, released in file order:
**                   "m FRAME HWND MSG WPARAM LPARAM" (hex but FRAME): the message posted to HWND at the Present
**                   before frame FRAME is drawn (frames numbered as the shots are); "s FRAME NAME": shot_NAME_FRAME.
**                   An entry read after its frame is released at once and logged "schedule: LATE"
**   D3D8SHOT_STAMPS a file that gets every d3d8shot.log line again with "@N " after the tick: the frame being
**                   drawn when it was logged (e2e derives its target frames from it). Under the clock layer a line
**                   another thread than the main one logged reads "@N/K " (detclock.h Detclock_Thread_Kind): K 'l' the
**                   texture loader, 'r' WWAudio's release thread (both act only at frames the barriers fix, so N is
**                   the same in every run), 't' any other thread (N is when it happened to run: real time)
**   D3D8SHOT_LOSTWAIT 0: a Present that finds the device lost returns at once, as without the layer. Default
**                   under D3D8SHOT_CLOCK=virtual*: the proxy waits (real time, the virtual clock standing) until
**                   TestCooperativeLevel no longer says D3DERR_DEVICELOST, so the program, told the device is lost,
**                   resets it at once (DX8Wrapper::Unknown_Restore_Device) and never sleeps on it (End_Scene's
**                   Sleep_Ms(200), the kernel's sleeps while it cannot render: real time into the virtual clock,
**                   Open-EnB/EnB-TestBench#36). Every failed Present and every Reset is logged ('frame N: Present
**                   failed ...', 'frame N: Reset ...') with or without it; detrun counts a lost device as real time
**                   let in (the frame it struck at is the host's)
**   D3D8SHOT_DRAWTAG_SKIN START,END (hex): a logged draw made from inside DX8SkinFVFCategoryContainer::Render
**                   (a return address in START..END on the stack) is tagged "skin":1 (#37; at Skin_Caller)
**   D3D8SHOT_LOSE_AT FRAME[:MS] (a test of the above): the Present of frame FRAME answers D3DERR_DEVICELOST, and
**                   TestCooperativeLevel answers D3DERR_DEVICELOST for MS real ms (default 0) after it, then
**                   D3DERR_DEVICENOTRESET until the program's Reset: a host's lost device as the program sees it,
**                   without losing the machine's other devices (a real loss strikes every client on the host)
**   D3D8SHOT_FRAMEMAP a named shared memory block (8 bytes): the first LONG kept at the number of frames presented;
**                   the second, written by the harness, the last frame the program may draw (0: no limit). At the
**                   Present after which the next frame would pass it, the program is held (the hold, below) until the
**                   harness raises it: e2e queues a step before the program can pass the step's frame, whatever
**                   e2e's own pace. Held, the program answers 'gadgets' and 'mark' trigger requests (and only then,
**                   while a limit is set: the probe's frame is the schedule's, not e2e's pace)
**   D3D8SHOT_HOLD_MAX the hold's bound in real ms (default 300000): past it the frame is drawn anyway, logged
**   D3D8SHOT_INPUT  1: the program's user32 imports (GetMessageA, PeekMessageA, GetCursorPos, GetKeyState, ...)
**                   read the messages a harness posts: a virtual cursor and keyboard, the real ones never read
**                   or moved. The same for the retail client and the project's own builds. The input's window is
**                   the device's top-level window from CreateDevice on (In_Device; a later device's window
**                   replaces it while no message has been posted since, or once it is destroyed), then the posted
**                   messages' one. A value longer than its buffer is refused and logged ('input: NAME refused')
**   D3D8SHOT_CURSORLOG N (diagnostic, with D3D8SHOT_INPUT=1): the first N GetCursorPos answers to
**                   <D3D8SHOT_DIR>\cursor.txt, in screen and in the window's client coordinates; never this log.
**                   Closed when N are written, or at detach
**   D3D8SHOT_INPUT_TAG 1: only messages carrying the harness's tag (IN_TAG in wParam's high word) are input;
**                   untagged mouse and key messages, a person's, are dropped and logged 'NOT REPLAYED'
**   D3D8SHOT_CURSOR off (without D3D8SHOT_INPUT): SetCursorPos and ClipCursor do nothing, so several clients
**                   side by side leave the real cursor alone
**   D3D8SHOT_DESKTOP off: the program never activates a window, captures the mouse or shows a window on a
**                   monitor (Hook_Desktop): several clients run while a person works at the machine
**   D3D8SHOT_NOREGISTER 1: the program's GetProcAddress(module, "DllRegisterServer") gets a function that does
**                   nothing and returns S_OK. The client registers BrowserEngine.dll's COM class at every start
**                   (ww3d2 dx8webbrowser.cpp, DX8WebBrowser::Initialize); the keys are that DLL's own
**                   (HKCR CLSID {2B2CC8B0-2DC0-48c6-B6FD-C07820A6477E} InprocServer32 = the registering copy's
**                   path, BrowserEngine.FEBrowserEngine2, its type library), and a test run must not write the
**                   registry (D69, D249): the class the install registered stays as it is
**   D3D8SHOT_DIALOGS 1: the program's DialogBoxParamA and MessageBoxA are its own. Without it (always, from
**                   DLL_PROCESS_ATTACH, before WinMain) neither opens anything: logged, IDOK returned (D69).
**                   Always: a first-chance 'CRASH:' / 'CRASH regs:' pair of lines in this log (Hook_Safety)
**   D3D8SHOT_TITLE_TAG which build this is, in the window's title bar: "<the program's title> [<tag>]", the tag
**                   alone for an empty title (tools/harness/clientrun.py window_tag sets it). Set on the window
**                   CreateDevice gets, looked at again every 64th Present, by DefWindowProcW(WM_SETTEXT) on the
**                   window's own thread: no code of the program runs, and the title bar is not in the back buffer,
**                   so shots and draw logs are unchanged. A fullscreen window has no title bar. Unset: nothing
**   D3D8SHOT_FPUWATCH 1: the main thread's x87 control word (fpuwatch.c; x87 state is per thread, and fnstcw changes
**                   none of it), to <D3D8SHOT_DIR>\fpuwatch.log: at the proxy's load, around CreateDevice and Reset
**                   (CreateDevice without D3DCREATE_FPU_PRESERVE sets 24-bit precision), every 50th Present, and a
**                   'CHANGE' line whenever it differs from the check before, with both calls and their return
**                   addresses. Checked at every Present (entry, before and after the real one), the draw and
**                   SetTransform calls, CreateTexture, CreateFileA, the virtual input's user32 imports, the program's
**                   CoCreateInstance, and, under D3D8SHOT_CLOCK, every hooked time read, sleep, wait, CreateThread and
**                   LoadLibrary / FreeLibrary (before and after, with the name). Every module the loader maps is named
**                   too (LdrRegisterDllNotification), and each distinct projection matrix's m[0] and m[5] with the word
**                   in force and the thread that set it. Unset: nothing
**   D3D8SHOT_FPUWATCH_AT ADDR=BYTES[,...] (hex, with D3D8SHOT_FPUWATCH=1): the word, thread and arguments at the entry of
**                   the program's function at ADDR, patched at CreateDevice where its code is BYTES exactly (fpuwatch.c).
**                   Retail and a rebuilt exe can share one value: an address that does not match is left alone.
**                   ADDR=BYTES:OPT:OPT... (2026-12-16, EnB-Next #37; fpuwatch.c's header has the details; all off
**                   unless written): ':WFIRST-LAST' only those frames; ':MEXPR' a DWORD read through registers,
**                   arguments or an absolute address ('a1+60', 'esp+24', 'ecx+10+2C', '#BFAE3C+0'); ':ZEXPR' a
**                   string through a pointer; ':X' the x87 registers (80 bits); ':K' a stack scan of the callers;
**                   ':R' the function's return (eax, edx, st0); ':C' one line per frame (hits, first and last
**                   value of the first ':M', callers' hash); ':QEXPR=HEX' only hits where EXPR's DWORD is HEX. ADDR may be any instruction boundary: the probe
**                   saves and restores the whole FPU/SSE state. tools/harness/probelog.py reads the lines
** Output: d3d8shot.log, frame_NNNNN.bmp (24-bit), draws_NNNNN.bin.
**
** Exports beside Direct3DCreate8 (by name, undecorated: run_reference.py's .def): D3d8shot_Frame (the frame being
** drawn, for mss32log.c) and D3D8Shot_Event, void __cdecl D3D8Shot_Event(const char *line): a client's semantic
** file events in this log, through Log() (its lock, so any thread; its "@N" / "@N/k" frame stamps in the
** D3D8SHOT_STAMPS file). Only lines starting 'load: ' or 'write: ' (the provisional C-EVT-6 vocabulary) are
** logged; trailing CR/LF is stripped and one newline added (an inner CR or LF becomes a space); a line over
** EVENT_MAX (1024) characters is cut there and marked ' (truncated)'. NULL or any other line logs
** 'D3D8Shot_Event: refused (REASON)'. Before Init, or with no log open, nothing happens. The client (EnB-Next's transitional build) looks it up once at start-up,
** GetProcAddress(GetModuleHandleA("d3d8.dll"), "D3D8Shot_Event"), and logs nothing when it is absent (retail's
** d3d8.dll, an older proxy).
**
** D3D8Shot_State, void __cdecl D3D8Shot_State(const char *json) (docs/client-contract.md C-STA-1, C-STA-2, C-STA-4):
** the state log, state.jsonl in D3D8SHOT_DIR, one line a frame for these frames only: ENB_STATE_LOG=A-B (inclusive,
** frames numbered as the shots are; read once at Init; absent, or not A-B with 1 <= A <= B: no range), the
** D3D8SHOT_FRAMES list, and the frames of the queue's shots (D3D8SHOT_QUEUE 's F NAME') whose line was read by the
** frame point before frame F (C-FRM-3 (e): e2e queues them then; a trigger shot is not ahead of time). Which frame
** a call may write is decided at that frame point, so any other call reads two ints and returns: no lock, no
** allocation, nothing read of its text. The client calls it once a frame, after its update and before its Present,
** with one JSON object of C-STA-1's fields other than "f" and "ms". The rules:
**   - leading whitespace and then the text are each at most STATE_MAX (16384) characters, read no further; the text
**     to its NUL starts '{' and ends '}' (trailing whitespace and CR/LF ignored). Nothing else of it is checked
**     (statelog.py does); only "ship" is looked for, by a bounded scan, for its vel (next);
**   - "ship.vel" is the proxy's, whatever the caller passed (one arithmetic for the program and the retail state
**     hook): (pos - the previous written line's pos) / (this line's ms - its ms), per axis, of the lines written
**     only, the correctly rounded binary32 difference and quotient: computed at 53-bit precision, round to nearest
**     even, exceptions masked, whatever the caller's x87 state (kept), each rounded once to binary32; the ms
**     difference is the integer one, converted once (exact below 2^24); "00000000" on the first line, on the first
**     line after a null, absent or malformed ship, when the ms stood, went back or moved by 2^24 or more, when
**     either position is not finite, and when the result is not; and a component whose exponent bits are 0 (+-0, or
**     a subnormal: a native client may flush it, FTZ / DAZ) is written "00000000" too, so -0 never appears. A
**     ship that is not exactly null or an object with pos and vel of three hex floats keeps its vel as passed (noted);
**   - "audio" is the proxy's too, whatever the caller passed: the value of the object's own "audio" member is
**     replaced by the count of the game's audio items mss32log reported for the frame (D3d8shot_Audio_Item,
**     d3d8shot_state.c Sh_Audio); a line without the member is written without it (noted). With no audio reporter
**     loaded (mss32log) at the first line, "no audio reporter" is noted; an item reported for a frame after its
**     line is noted (contract O-STA-5: either makes a comparison not comparable; these notes pass the 200 cap);
**   - the line written is '{"f":N,"ms":M,' then the text after its '{' (leading whitespace dropped), every inner CR
**     or LF a space, and '\n' ('{"f":N,"ms":M}' for '{}'). N is the frame being drawn at the call (the stamps file's
**     @F: frames presented + 1); M is detclock's Detclock_Step_Ms() as frame point N - 1 left it (C-STA-2: the clock
**     after that step, not at the call; 0 for frame 1, the clock at activation; with the clock layer off (Detclock_Mode() 0: a live run, harness-only until
**     contract 1.6) the real ms since activation from timeGetTime(), frame 1 0, and with ENB_STATE_LOG a range the
**     side file state_clock.json beside state.jsonl: both clocks at activation, so state.jsonl's lines are unchanged);
**   - one line a frame: a second call in a frame is refused and the first line stands;
**   - refused (NULL, too long, not '{' .. '}', a second call) is counted and noted in state_diag.txt (at most 200
**     lines, the counts at detach), opened at the first refusal. Never d3d8shot.log or the stamps file: wait-quiet
**     counts every line of those as activity (C-EVT-1);
**   - state.jsonl is opened at the first accepted call ("wb": LF only), kept open through one handle, flushed after
**     each line, and closed under the lock at detach: a run whose client never calls (retail) writes no file.
** Any thread may call; the frame is the one being drawn when it calls. Before Init and after detach it does nothing.
** The frame point clears the decision under the state lock before it counts the frame and publishes it on the frame
** map, and sets the next one under the lock at its end; a call writes only under the lock, for the frame it was
** called in, with the ms read there: a line of frame N is whole before frame N is published (C-HLD-8), and never
** carries N + 1's ms (the ordering, above STATE_MAX).
** Looked up as D3D8Shot_Event is; tools/harness/statelog.py reads and checks the file.
** A program that does not call it (retail's client.exe, client-exact) gets its lines from the retail state hook
** (d3d8shot_state.c, C-STA-3), which reads its objects at each Present's entry and calls it there:
**   D3D8SHOT_STATEHOOK the file tools/harness/statehook.py derives for the exe (detswitches.py sets it under the
**                   virtual clock): the statics and vtables the hook reads by. Unset or empty: off. The hook also
**                   needs the frames asked for (ENB_STATE_LOG, D3D8SHOT_FRAMES or D3D8SHOT_QUEUE), and goes off at
**                   the program's own first call. Its notes and counts go to state_diag.txt.
** D3d8shot_Audio_Item, void __stdcall D3d8shot_Audio_Item(unsigned long frame): mss32log.c's audio items (open, start,
** stop, end, pause, resume, close) with each one's "f", counted by frame for the hook's "audio".
**
** The draw dump (D3D8SHOT_DUMP): every vertex and index buffer the program locks is shadowed (the
** bytes it wrote are copied at Unlock, so dynamic write-only buffers can be read back), and each
** DrawIndexedPrimitive of a chosen frame writes one record to draws_NNNNN.bin (little endian):
**   "DIP2", primitive type, min index, vertex count, start index, primitive count, base vertex
**   index, stream 0 stride, vertex shader (FVF), index size (2 or 4), texture 0 and 1 (pointer,
**   width, height, format), world, view and projection matrices (16 floats each, D3D's row
**   vectors), the render states in DumpStates (uint32 each), the texture stage states in
**   DumpStageStates for stages 0 and 1, the index count n, n indices (uint32), then the vertices
**   min..min+count-1 (relative to the base vertex index), stride bytes each.
** DrawPrimitive and the UP calls of those frames are only counted in the log.
**
** A second DLL from this source, /DD3D8LOG_ONLY (run_reference.py build-log -> build/d3d8log/d3d8.dll; README.md): the
** draw log alone, for a client that loads d3d8.dll itself and has its own clock, input and files. Its entry points are
** at the end of this file.
** C89 for VC6; no SDK headers: the few D3D8 types and vtable slots used are declared here.
*/

#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <float.h>
#include <errno.h>
#ifndef D3D8LOG_ONLY
#include "detclock.h"		/* the clock layer (D3D8SHOT_CLOCK, test-plan section 11) */
#include "fpuwatch.h"		/* the x87 control word watch (D3D8SHOT_FPUWATCH) */
#else
/* The log-only build (/DD3D8LOG_ONLY; its entry points are at the end of this file): the draw log and nothing else */
static int				LogAsked = 0;		/* D3D8Log_Frame asked for the frame being drawn */
static int				DrawsSeen = 0;		/* draw calls of the frame being drawn */
static int				BufFailed = 0;		/* a Buf_Add ran out of memory: the log is not whole */
static int				LogWritten = 0;		/* Write_Draw_Log wrote the whole file */
#endif

/* IDirect3D8 slot 15 CreateDevice; IDirect3DDevice8 slots 15 Present, 16 GetBackBuffer,
   27 CreateImageSurface, 28 CopyRects; IDirect3DSurface8 slots 2 Release, 8 GetDesc,
   9 LockRect, 10 UnlockRect */
#define SLOT_CREATEDEVICE		15
#define SLOT_PRESENT			15
#define SLOT_GETBACKBUFFER		16
#define SLOT_CREATEIMAGESURFACE	27
#define SLOT_COPYRECTS			28
#define SLOT_RELEASE			2
#define SLOT_GETDESC			8
#define SLOT_LOCKRECT			9
#define SLOT_UNLOCKRECT			10

typedef struct {
	UINT Format, Type;
	DWORD Usage;
	UINT Pool, Size, MultiSampleType, Width, Height;
} SurfaceDesc;

typedef struct {
	INT Pitch;
	void *Bits;
} LockedRect;

typedef void **Object;		/* a COM object: its first member is the vtable */
#define VT(obj, slot)	((*(void ***)(obj))[slot])

typedef void *(WINAPI *CreateType)(UINT);
typedef HRESULT (STDMETHODCALLTYPE *CreateDeviceType)(void *, UINT, UINT, HWND, DWORD, void *, void **);
typedef HRESULT (STDMETHODCALLTYPE *PresentType)(void *, const RECT *, const RECT *, HWND, const void *);
typedef HRESULT (STDMETHODCALLTYPE *GetBackBufferType)(void *, UINT, UINT, void **);
typedef HRESULT (STDMETHODCALLTYPE *CreateImageSurfaceType)(void *, UINT, UINT, UINT, void **);
typedef HRESULT (STDMETHODCALLTYPE *CopyRectsType)(void *, void *, const RECT *, UINT, void *, const POINT *);
typedef ULONG (STDMETHODCALLTYPE *ReleaseType)(void *);
typedef HRESULT (STDMETHODCALLTYPE *GetDescType)(void *, SurfaceDesc *);
typedef HRESULT (STDMETHODCALLTYPE *LockRectType)(void *, LockedRect *, const RECT *, DWORD);
typedef HRESULT (STDMETHODCALLTYPE *UnlockRectType)(void *);
typedef HANDLE (WINAPI *CreateFileAType)(LPCSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef HANDLE (WINAPI *CreateFileWType)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);

static HMODULE			Real = NULL;
static CreateType		RealCreate = NULL;
static CreateDeviceType	RealCreateDevice = NULL;
static PresentType		RealPresent = NULL;
static CreateFileAType	RealCreateFileA = NULL;
static CreateFileWType	RealCreateFileW = NULL;
static FILE *			LogFile = NULL;
static char				Dir[MAX_PATH];
static int				Every = 0;
static int				Max = 200;
static int				Saved = 0;
static int				Frames[64];
static int				FrameCount = 0;
static int				Presented = 0;
static char				Trigger[MAX_PATH];		/* D3D8SHOT_TRIGGER, empty: none */
static char				TriggerName[64];		/* the shot's name while it is saved */
static CRITICAL_SECTION	LogLock;

/* Frame-scheduled input and shots (D3D8SHOT_QUEUE; test-plan section 11, phase 4) */
typedef struct {
	int		Shot;			/* 1: a shot, else a message */
	int		Frame;			/* the frame it belongs to (numbered as the shots are) */
	HWND	Window;
	UINT	Message;
	WPARAM	WParam;
	LPARAM	LParam;
	char	Name[64];
} QueueEntry;
#define QUEUE_MAX 512
static char				Queue[MAX_PATH];		/* D3D8SHOT_QUEUE, empty: none */
static long				QueuePos = 0;			/* the bytes of it read */
static FILE *			QueueFile = NULL;		/* open from the first Present that finds it */
static QueueEntry		Pending[QUEUE_MAX];
static int				PendingHead = 0, PendingCount = 0;
static FILE *			StampFile = NULL;		/* D3D8SHOT_STAMPS */
static volatile LONG *	FrameMap = NULL;		/* D3D8SHOT_FRAMEMAP */
static int				FrameMapLongs = 0;		/* its LONGs: 2 with the hold's limit, 1 from an older harness */
static void Schedule_Present(void *dev);
static void State_Shot(int frame);			/* the state log (D3D8Shot_State): a queued shot's frame */
static void State_Frame_Begin(void);
static void State_Frame_Point(void);
/* the retail state hook (d3d8shot_state.c, C-STA-3): its call at Hook_Present's entry, the audio items' lock (DllMain),
   its counts at detach; ShCalling marks its own D3D8Shot_State call, ShExternal a call of the program's (the hook then
   goes off), ShGuard the thread whose reads may fault (Safe_Crash_Log leaves those alone) */
static void Sh_Present(void);
static void Sh_Attach(void);
static void Sh_Close_Note(void);
/* the audio items stamped with a frame (C-STA-1 "audio", the proxy's for every writer), and whether an audio reporter
   (mss32log) is loaded: d3d8shot_state.c */
static unsigned long Sh_Audio(unsigned long frame);
static int Sh_Reporter(void);
static volatile DWORD	ShCalling = 0;		/* the thread of the hook's own call, else 0 */
static volatile int		ShExternal = 0;
static volatile DWORD	ShGuard = 0;
static HWND				ShDeviceWindow = NULL;	/* the device's window, for the cursor without the virtual input */
/* the hold: a limit is set (the frame map's second LONG) */
#define HOLDING()		(FrameMapLongs > 1 && FrameMap[1] > 0)
static void Hold_Wait(void);

/* The draw log (D3D8SHOT_DRAWLOG): the frame being logged (0: none), and the SetTransform hook's part */
static int				DrawLog = 0;
static int				LogFrame = 0;
static FILE *			TexLog;					/* D3D8SHOT_TEXLOG (defined at Tex_Log) */
static void Log_Set(DWORD state, const float *m);
static int StableFrames;
static void Stable_View(const float *m);

/* The draw trace (D3D8SHOT_DRAWTRACE; defined at Trace_Draw) */
static int				TraceOn = 0;			/* the frame being drawn is one of the range */
static void Trace_Draw(void *dev, int call, UINT type, UINT prims, UINT verts, UINT stride, UINT first,
	const void *data, const void *idx, UINT idxfmt);
static int				TraceVerts = 0;			/* D3D8SHOT_DRAWTRACE_VERTS=1: the 'v:' field */
static void Trace_Forget(void *tex);

/* The UI layout query (d3d8shot_ui.c, test-plan C7): a trigger line 'gadgets ...' */
static void Ui_Request(void);

/* The draw dump (D3D8SHOT_DUMP) */
static void Log(const char *format, ...);
static void Patch(void **slot, void *value);

#ifndef D3D8LOG_ONLY
/* ASLR rebasing for client.exe virtual-address switches (D3D8SHOT_DRAWTAG_SKIN, D3D8SHOT_LODTRACE_AT,
   D3D8SHOT_DRAWTRACE_PEEK, D3D8SHOT_STATEHOOK): delta = loaded_exe_base - disk_ImageBase (0 when not relocated, so
   non-ASLR builds keep every address bit-identical). */
static DWORD			ExeBase = 0;
static DWORD			ExeDiskBase = 0;
static LONG				ExeDelta = 0;

static DWORD Disk_Image_Base(const WCHAR *path)
{
	unsigned char h[4096];
	DWORD n = 0, pe;
	HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
		OPEN_EXISTING, 0, NULL);
	if (f == INVALID_HANDLE_VALUE) return 0;
	if (!ReadFile(f, h, sizeof(h), &n, NULL)) n = 0;
	CloseHandle(f);
	if (n < 64) return 0;
	pe = *(DWORD *)(h + 0x3C);						/* e_lfanew */
	if (pe > n - 56 || *(DWORD *)(h + pe) != IMAGE_NT_SIGNATURE) return 0;
	return *(DWORD *)(h + pe + 24 + 28);			/* IMAGE_OPTIONAL_HEADER32.ImageBase */
}

static void Init_Exe_Delta(void)
{
	WCHAR exe[MAX_PATH];
	DWORD n = GetModuleFileNameW(NULL, exe, MAX_PATH);
	ExeBase = (DWORD)GetModuleHandleA(NULL);
	if (n > 0 && n < MAX_PATH) ExeDiskBase = Disk_Image_Base(exe);
	if (ExeBase && ExeDiskBase) ExeDelta = (LONG)(ExeBase - ExeDiskBase);
	if (ExeDelta)
		Log("d3d8shot: exe base %08lX (disk ImageBase %08lX, delta %+ld)\n", ExeBase, ExeDiskBase, ExeDelta);
}

static DWORD Rebase_Exe(DWORD addr)
{
	return addr ? addr + (DWORD)ExeDelta : 0;
}
#endif	/* D3D8LOG_ONLY */
#define SLOT_SETTRANSFORM		37
#define SLOT_SETTEXTURE			61
#define SLOT_DRAWPRIMITIVE		70
#define SLOT_DRAWINDEXED		71
#define SLOT_DRAWPRIMITIVEUP	72
#define SLOT_DRAWINDEXEDUP		73
#define SLOT_SETVERTEXSHADER	76
#define SLOT_SETSTREAMSOURCE	83
#define SLOT_SETINDICES			85
#define SLOT_CREATEVB			23
#define SLOT_CREATEIB			24
#define SLOT_BUF_GETTYPE		10		/* IDirect3DResource8 */
#define SLOT_BUF_LOCK			11		/* vertex and index buffers */
#define SLOT_BUF_UNLOCK			12
#define SLOT_BUF_GETDESC		13
#define SLOT_TEX_GETLEVELDESC	14

typedef HRESULT (STDMETHODCALLTYPE *SetTransformType)(void *, DWORD, const float *);
typedef HRESULT (STDMETHODCALLTYPE *SetTextureType)(void *, DWORD, void *);
typedef HRESULT (STDMETHODCALLTYPE *DrawPrimitiveType)(void *, UINT, UINT, UINT);
typedef HRESULT (STDMETHODCALLTYPE *DrawIndexedType)(void *, UINT, UINT, UINT, UINT, UINT);
typedef HRESULT (STDMETHODCALLTYPE *DrawPrimitiveUPType)(void *, UINT, UINT, const void *, UINT);
typedef HRESULT (STDMETHODCALLTYPE *DrawIndexedUPType)(void *, UINT, UINT, UINT, UINT, const void *, UINT, const void *, UINT);
typedef HRESULT (STDMETHODCALLTYPE *SetVertexShaderType)(void *, DWORD);
typedef HRESULT (STDMETHODCALLTYPE *SetStreamSourceType)(void *, UINT, void *, UINT);
typedef HRESULT (STDMETHODCALLTYPE *SetIndicesType)(void *, void *, UINT);
typedef HRESULT (STDMETHODCALLTYPE *CreateBufferType)(void *, UINT, DWORD, DWORD, UINT, void **);
typedef UINT (STDMETHODCALLTYPE *GetTypeType)(void *);
typedef HRESULT (STDMETHODCALLTYPE *BufLockType)(void *, UINT, UINT, unsigned char **, DWORD);
typedef HRESULT (STDMETHODCALLTYPE *BufUnlockType)(void *);
typedef HRESULT (STDMETHODCALLTYPE *BufGetDescType)(void *, UINT *);	/* Format, Type, Usage, Pool, Size[, FVF] */
typedef HRESULT (STDMETHODCALLTYPE *GetLevelDescType)(void *, UINT, SurfaceDesc *);

static SetTransformType		RealSetTransform;
static SetTextureType		RealSetTexture;
static DrawPrimitiveType	RealDrawPrimitive;
static DrawIndexedType		RealDrawIndexed;
static DrawPrimitiveUPType	RealDrawPrimitiveUP;
static DrawIndexedUPType	RealDrawIndexedUP;
static SetVertexShaderType	RealSetVertexShader;
static SetStreamSourceType	RealSetStreamSource;
static SetIndicesType		RealSetIndices;
static CreateBufferType		RealCreateVB, RealCreateIB;

static int				Dumps[64];
static int				DumpCount = 0;
static FILE *			DumpFile = NULL;
static int				DumpFrame = 0;
static int				DumpDraws = 0, DumpOther = 0;
static float			Matrices[3][16];		/* world (256), view (2), projection (3) */
static void *			Textures[2];
static void *			Stream0 = NULL;
static UINT				Stride0 = 0;
static void *			Indices = NULL;
static UINT				BaseVertex = 0;
static DWORD			Shader = 0;
static int				Calls[4];			/* SetTexture, SetVertexShader, SetStreamSource, SetIndices */

/* the shadows of the buffers (open addressing on the object pointer) */
typedef struct {
	void *			Obj;
	unsigned char *	Data;
	UINT			Size;
	unsigned char *	LockPtr;
	UINT			LockOff, LockSize;
	UINT			Index32;
} Shadow;
#define SHADOWS	16384
static Shadow			Shadows[SHADOWS];

/* the real Lock/Unlock per buffer vtable (the runtime may use several buffer classes) */
typedef struct { void **Vtbl; BufLockType Lock; BufUnlockType Unlock; } BufVtbl;
static BufVtbl			BufVtbls[16];
static int				BufVtblCount = 0;

/* D3D8SHOT_STACK_AT: the world matrix sets of a draw-logged frame, kept until the wanted draw */
#define STACKAT_WANTS	8
#define STACKAT_SETS	4
#define STACKAT_FRAMES	24
typedef struct {
	int			Draw;						/* the draws before the set */
	float		M[16];
	int			Count;
	DWORD		Addr[STACKAT_FRAMES], Off[STACKAT_FRAMES], Target[STACKAT_FRAMES];
} StackSet;
static struct { int Frame, Draw; } StackWants[STACKAT_WANTS];
static int				StackWantCount = 0;
static StackSet			StackSets[STACKAT_SETS];
static int				StackSetCount = 0, StackSetNext = 0;

static void StackAt_Set(const float *m, DWORD *frame_ra);

#ifndef D3D8LOG_ONLY
static int Dumping(int frame)
{
	int i;
	for (i = 0; i < DumpCount; i++) {
		if (Dumps[i] == frame) return 1;
	}
	return 0;
}

static Shadow *Find_Shadow(void *obj, int add)
{
	unsigned h = ((unsigned)obj >> 4) % SHADOWS, n;
	for (n = 0; n < SHADOWS; n++, h = (h + 1) % SHADOWS) {
		if (Shadows[h].Obj == obj) return &Shadows[h];
		if (Shadows[h].Obj == NULL) {
			if (!add) return NULL;
			Shadows[h].Obj = obj;
			return &Shadows[h];
		}
	}
	return NULL;
}

static BufVtbl *Find_Vtbl(void *obj)
{
	int i;
	for (i = 0; i < BufVtblCount; i++) {
		if (BufVtbls[i].Vtbl == *(void ***)obj) return &BufVtbls[i];
	}
	return NULL;
}

static HRESULT STDMETHODCALLTYPE Hook_Buf_Lock(void *buf, UINT off, UINT size, unsigned char **data, DWORD flags)
{
	BufVtbl *v = Find_Vtbl(buf);
	HRESULT hr = v->Lock(buf, off, size, data, flags);
	Shadow *s = Find_Shadow(buf, 0);
	if (SUCCEEDED(hr) && s && s->Data && data) {
		if (size == 0 || off + size > s->Size) size = (off < s->Size) ? s->Size - off : 0;
		s->LockPtr = *data;
		s->LockOff = off;
		s->LockSize = (flags & 0x10 /* D3DLOCK_READONLY */) ? 0 : size;
	}
	return hr;
}

static HRESULT STDMETHODCALLTYPE Hook_Buf_Unlock(void *buf)
{
	BufVtbl *v = Find_Vtbl(buf);
	Shadow *s = Find_Shadow(buf, 0);
	if (s && s->Data && s->LockPtr && s->LockSize) {
		memcpy(s->Data + s->LockOff, s->LockPtr, s->LockSize);
	}
	if (s) s->LockPtr = NULL;
	return v->Unlock(buf);
}

/* A new buffer: (re)make its shadow and hook its vtable's Lock and Unlock once */
static void Track_Buffer(void *buf, int index)
{
	UINT desc[6];
	Shadow *s;
	BufVtbl *v;
	memset(desc, 0, sizeof(desc));
	((BufGetDescType)VT(buf, SLOT_BUF_GETDESC))(buf, desc);
	s = Find_Shadow(buf, 1);
	if (!s) return;
	free(s->Data);
	s->Size = desc[4];
	s->Data = (unsigned char *)calloc(1, s->Size ? s->Size : 1);
	s->LockPtr = NULL;
	s->Index32 = index && desc[0] == 102;		/* D3DFMT_INDEX32 */
	v = Find_Vtbl(buf);
	if (!v && BufVtblCount < 16) {
		v = &BufVtbls[BufVtblCount++];
		v->Vtbl = *(void ***)buf;
		v->Lock = (BufLockType)VT(buf, SLOT_BUF_LOCK);
		v->Unlock = (BufUnlockType)VT(buf, SLOT_BUF_UNLOCK);
		Patch(&VT(buf, SLOT_BUF_LOCK), (void *)Hook_Buf_Lock);
		Patch(&VT(buf, SLOT_BUF_UNLOCK), (void *)Hook_Buf_Unlock);
		Log("buffer vtable %p hooked (%s)\n", v->Vtbl, index ? "index" : "vertex");
	}
}

static HRESULT STDMETHODCALLTYPE Hook_Create_VB(void *dev, UINT len, DWORD usage, DWORD fvf, UINT pool, void **vb)
{
	HRESULT hr = RealCreateVB(dev, len, usage, fvf, pool, vb);
	if (SUCCEEDED(hr) && vb && *vb) Track_Buffer(*vb, 0);
	return hr;
}

static HRESULT STDMETHODCALLTYPE Hook_Create_IB(void *dev, UINT len, DWORD usage, DWORD format, UINT pool, void **ib)
{
	HRESULT hr = RealCreateIB(dev, len, usage, format, pool, ib);
	if (SUCCEEDED(hr) && ib && *ib) Track_Buffer(*ib, 1);
	return hr;
}

#endif	/* D3D8LOG_ONLY */
/* The camera channel (D3D8SHOT_CAMERAMAP): a named shared memory block the harness creates and reads (camchan.py;
   the layout is its too). Two text slots: the newest is slot Count & 1, and Count is raised only after the slot is
   complete, so a reader that sees Count unchanged after copying a slot has a whole one, and a program killed while
   writing leaves the last publication intact */
#define CAMERA_TEXT		4096
typedef struct {
	volatile LONG	Count;			/* publications so far; 0: none */
	LONG			Len[2];
	LONG			Pad;
	char			Text[2][CAMERA_TEXT];
} CameraBlock;
static CameraBlock *CameraMap = NULL;
static float Views[4][16];
static int ViewCount = 0, ViewSets = 0;
static HRESULT STDMETHODCALLTYPE Hook_Set_Transform(void *dev, DWORD state, const float *m)
{
	int k = state == 256 ? 0 : state == 2 ? 1 : state == 3 ? 2 : -1;
#ifndef D3D8LOG_ONLY
	if (Fpuwatch_On) {
		DWORD ra;
		FPUWATCH_RA(ra);
		Fpuwatch_Check("SetTransform", ra);
		if (state == 3) Fpuwatch_Projection(m, Presented + 1, ra);
	}
#endif	/* D3D8LOG_ONLY */
	if (k >= 0 && m) memcpy(Matrices[k], m, sizeof(Matrices[k]));
#ifndef D3D8LOG_ONLY
	if (StackWantCount && k == 0 && m && LogFrame && Presented + 1 == LogFrame) StackAt_Set(m, (DWORD *)&dev - 1);
#endif	/* D3D8LOG_ONLY */
	if (LogFrame && m && (k == 1 || k == 2) && Presented + 1 == LogFrame) Log_Set(state, m);
#ifndef D3D8LOG_ONLY
	if (TexLog && LogFrame && m && state >= 16 && state <= 23 && Presented + 1 == LogFrame) {
		/* D3D8SHOT_TEXLOG with a draw-logged frame: every SetTransform of a texture stage (the draw log has each
		** draw's state only) */
		Log("frame %d texture matrix %lu: %.7g %.7g %.7g %.7g %.7g %.7g %.7g %.7g %.7g %.7g %.7g %.7g\n", LogFrame, state - 16,
			m[0], m[1], m[2], m[3], m[4], m[5], m[6], m[7], m[8], m[9], m[10], m[11]);
	}
	if (k == 1 && m && StableFrames) Stable_View(m);
	if (k == 1 && m && CameraMap) {
		int i;
		ViewSets++;
		for (i = 0; i < ViewCount; i++) if (!memcmp(Views[i], m, sizeof(Views[i]))) break;
		if (i == ViewCount && ViewCount < 4) memcpy(Views[ViewCount++], m, sizeof(Views[0]));
	}
#endif	/* D3D8LOG_ONLY */
	return RealSetTransform(dev, state, m);
}

#ifndef D3D8LOG_ONLY
static HRESULT STDMETHODCALLTYPE Hook_Set_Texture(void *dev, DWORD stage, void *tex)
{
	Calls[0]++;
	if (stage < 2) Textures[stage] = tex;
	return RealSetTexture(dev, stage, tex);
}

static HRESULT STDMETHODCALLTYPE Hook_Set_Vertex_Shader(void *dev, DWORD handle)
{
	Calls[1]++;
	Shader = handle;
	return RealSetVertexShader(dev, handle);
}

static HRESULT STDMETHODCALLTYPE Hook_Set_Stream_Source(void *dev, UINT n, void *vb, UINT stride)
{
	Calls[2]++;
	if (n == 0) { Stream0 = vb; Stride0 = stride; }
	return RealSetStreamSource(dev, n, vb, stride);
}

static HRESULT STDMETHODCALLTYPE Hook_Set_Indices(void *dev, void *ib, UINT base)
{
	Calls[3]++;
	Indices = ib;
	BaseVertex = base;
	return RealSetIndices(dev, ib, base);
}

static void Open_Dump(int frame)
{
	char name[MAX_PATH];
	if (DumpFile && DumpFrame == frame) return;
	if (DumpFile) {
		Log("frame %d: dumped %d indexed draws (%d other draws)\n", DumpFrame, DumpDraws, DumpOther);
		fclose(DumpFile);
	}
	_snprintf(name, sizeof(name) - 1, "%s\\draws_%05d.bin", Dir, frame);
	name[sizeof(name) - 1] = 0;
	DumpFile = fopen(name, "wb");
	DumpFrame = frame;
	DumpDraws = DumpOther = 0;
}

static void Close_Dump(void)
{
	if (!DumpFile) return;
	Log("frame %d: dumped %d indexed draws (%d other draws); calls so far: SetTexture %d, SetVertexShader %d, "
		"SetStreamSource %d, SetIndices %d\n", DumpFrame, DumpDraws, DumpOther, Calls[0], Calls[1], Calls[2], Calls[3]);
	fclose(DumpFile);
	DumpFile = NULL;
}

/*
** The 32-bit textures (A8R8G8B8, X8R8G8B8) a dumped frame draws with are saved once each as
** tex_<frame>_<pointer>.bmp (level 0, 24-bit, alpha dropped), read with LockRect(READONLY): this
** works for managed textures (WW3D's), whose system-memory copy the runtime keeps. The DXT1-5 ones
** are saved as tex_<frame>_<pointer>.dds: a DDS header and level 0's blocks as the program sees them
** (tools/harness/texname.py names a file by them; a recoloured texture keeps its source's indices).
*/
#endif	/* D3D8LOG_ONLY */
#define SLOT_TEX_LOCKRECT		16
#define SLOT_TEX_UNLOCKRECT		17
typedef HRESULT (STDMETHODCALLTYPE *TexLockRectType)(void *, UINT, LockedRect *, const RECT *, DWORD);
typedef HRESULT (STDMETHODCALLTYPE *TexUnlockRectType)(void *, UINT);
#ifndef D3D8LOG_ONLY
static void *			SavedTextures[256];
static int				SavedTextureCount = 0;

#endif	/* D3D8LOG_ONLY */
#define SLOT_TEX_GETSURFACELEVEL	15
typedef HRESULT (STDMETHODCALLTYPE *GetSurfaceLevelType)(void *, UINT, void **);

#ifndef D3D8LOG_ONLY
/* a DXT texture's level 0 as a .dds file (managed textures only: LockRect READONLY) */
static void Save_Texture_Dds(void *tex, const SurfaceDesc *d)
{
	LockedRect lr;
	DWORD head[32];
	char name[MAX_PATH];
	FILE *fp;
	UINT block = d->Format == 0x31545844 ? 8 : 16, row = ((d->Width + 3) / 4) * block, rows = (d->Height + 3) / 4, y;
	if (FAILED(((TexLockRectType)VT(tex, SLOT_TEX_LOCKRECT))(tex, 0, &lr, NULL, 0x10 /* READONLY */))) {
		Log("texture %p: not readable as DXT\n", tex);
		return;
	}
	_snprintf(name, sizeof(name) - 1, "%s\\tex_%05d_%p.dds", Dir, DumpFrame, tex);
	name[sizeof(name) - 1] = 0;
	fp = fopen(name, "wb");
	if (fp) {
		memset(head, 0, sizeof(head));
		head[0] = 0x20534444;				/* "DDS " */
		head[1] = 124;
		head[2] = 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000;	/* CAPS HEIGHT WIDTH PIXELFORMAT LINEARSIZE */
		head[3] = d->Height;
		head[4] = d->Width;
		head[5] = row * rows;
		head[7] = 1;						/* one level */
		head[19] = 32;
		head[20] = 0x4;						/* DDPF_FOURCC */
		head[21] = d->Format;
		head[27] = 0x1000;					/* DDSCAPS_TEXTURE */
		fwrite(head, sizeof(head), 1, fp);
		for (y = 0; y < rows; y++) fwrite((const unsigned char *)lr.Bits + lr.Pitch * (int)y, row, 1, fp);
		fclose(fp);
		Log("texture %p (%ux%u, format %08x) saved: %s\n", tex, d->Width, d->Height, d->Format, name);
	}
	((TexUnlockRectType)VT(tex, SLOT_TEX_UNLOCKRECT))(tex, 0);
}

static void Save_Texture(void *dev, void *tex, const SurfaceDesc *d)
{
	void *copy = NULL;
	LockedRect lr;
	char name[MAX_PATH];
	FILE *fp;
	int i, x, y, stride;
	unsigned char *rgb;
	static int saved_frame = 0;
	if (saved_frame != DumpFrame) {			/* once per texture and dumped frame */
		saved_frame = DumpFrame;
		SavedTextureCount = 0;
	}
	for (i = 0; i < SavedTextureCount; i++) {
		if (SavedTextures[i] == tex) return;
	}
	if (SavedTextureCount >= 256) return;
	if (d->Format >= 0x31545844 && d->Format <= 0x35545844 && (d->Format & 0xFFFFFF) == 0x545844) {
		SavedTextures[SavedTextureCount++] = tex;
		Save_Texture_Dds(tex, d);
		return;
	}
	if (d->Format != 21 && d->Format != 22) return;
	SavedTextures[SavedTextureCount++] = tex;
	if (FAILED(((TexLockRectType)VT(tex, SLOT_TEX_LOCKRECT))(tex, 0, &lr, NULL, 0x10 /* READONLY */))) {
		/* a default-pool texture: copy level 0 into an image surface first, as the back buffer */
		void *level = NULL;
		HRESULT hr = ((GetSurfaceLevelType)VT(tex, SLOT_TEX_GETSURFACELEVEL))(tex, 0, &level);
		if (SUCCEEDED(hr)) hr = ((CreateImageSurfaceType)VT(dev, SLOT_CREATEIMAGESURFACE))(dev, d->Width, d->Height, d->Format, &copy);
		if (SUCCEEDED(hr)) hr = ((CopyRectsType)VT(dev, SLOT_COPYRECTS))(dev, level, NULL, 0, copy, NULL);
		if (level) ((ReleaseType)VT(level, SLOT_RELEASE))(level);
		if (SUCCEEDED(hr)) hr = ((LockRectType)VT(copy, SLOT_LOCKRECT))(copy, &lr, NULL, 0x10);
		if (FAILED(hr)) {
			Log("texture %p: not readable (%08lX)\n", tex, hr);
			if (copy) ((ReleaseType)VT(copy, SLOT_RELEASE))(copy);
			return;
		}
	}
	stride = ((d->Width * 3) + 3) & ~3;
	rgb = (unsigned char *)calloc(stride, d->Height);
	for (y = 0; rgb && y < (int)d->Height; y++) {
		const unsigned char *src = (const unsigned char *)lr.Bits + lr.Pitch * y;
		unsigned char *dst = rgb + stride * (d->Height - 1 - y);
		for (x = 0; x < (int)d->Width; x++) {
			dst[x * 3] = src[x * 4];
			dst[x * 3 + 1] = src[x * 4 + 1];
			dst[x * 3 + 2] = src[x * 4 + 2];
		}
	}
	if (copy) {
		((UnlockRectType)VT(copy, SLOT_UNLOCKRECT))(copy);
		((ReleaseType)VT(copy, SLOT_RELEASE))(copy);
	} else {
		((TexUnlockRectType)VT(tex, SLOT_TEX_UNLOCKRECT))(tex, 0);
	}
	_snprintf(name, sizeof(name) - 1, "%s\\tex_%05d_%p.bmp", Dir, DumpFrame, tex);
	name[sizeof(name) - 1] = 0;
	fp = rgb ? fopen(name, "wb") : NULL;
	if (fp) {
		BITMAPFILEHEADER fh;
		BITMAPINFOHEADER bi;
		memset(&fh, 0, sizeof(fh));
		memset(&bi, 0, sizeof(bi));
		bi.biSize = sizeof(bi);
		bi.biWidth = d->Width;
		bi.biHeight = d->Height;
		bi.biPlanes = 1;
		bi.biBitCount = 24;
		bi.biCompression = BI_RGB;
		fh.bfType = 0x4D42;
		fh.bfOffBits = sizeof(fh) + sizeof(bi);
		fh.bfSize = fh.bfOffBits + stride * d->Height;
		fwrite(&fh, sizeof(fh), 1, fp);
		fwrite(&bi, sizeof(bi), 1, fp);
		fwrite(rgb, stride * d->Height, 1, fp);
		fclose(fp);
		Log("texture %p (%ux%u, format %u) saved: %s\n", tex, d->Width, d->Height, d->Format, name);
	}
	free(rgb);
}

static void Write_Texture(void *dev, void *tex)
{
	UINT rec[4];
	SurfaceDesc d;
	memset(rec, 0, sizeof(rec));
	rec[0] = (UINT)tex;
	if (tex && ((GetTypeType)VT(tex, SLOT_BUF_GETTYPE))(tex) == 3 /* D3DRTYPE_TEXTURE */) {
		memset(&d, 0, sizeof(d));
		if (SUCCEEDED(((GetLevelDescType)VT(tex, SLOT_TEX_GETLEVELDESC))(tex, 0, &d))) {
			rec[1] = d.Width; rec[2] = d.Height; rec[3] = d.Format;
			Save_Texture(dev, tex, &d);
		}
	}
	fwrite(rec, sizeof(rec), 1, DumpFile);
}

#endif	/* D3D8LOG_ONLY */
/*
** The device state at a dumped draw, read back with the Get calls: the runtime keeps a per-device
** copy of the device vtable and rewrites some of its slots after CreateDevice (SetTexture,
** SetVertexShader, SetStreamSource, SetIndices were never called through hooks set there), so the
** Set hooks alone don't see every change. The Get calls AddRef what they return.
*/
#define SLOT_GETTRANSFORM		38
#define SLOT_GETTEXTURE			60
#define SLOT_GETVERTEXSHADER	77
#define SLOT_GETSTREAMSOURCE	84
#define SLOT_GETINDICES			86
typedef HRESULT (STDMETHODCALLTYPE *GetTransformType)(void *, DWORD, float *);
typedef HRESULT (STDMETHODCALLTYPE *GetTextureType)(void *, DWORD, void **);
typedef HRESULT (STDMETHODCALLTYPE *GetVertexShaderType)(void *, DWORD *);
typedef HRESULT (STDMETHODCALLTYPE *GetStreamSourceType)(void *, UINT, void **, UINT *);
typedef HRESULT (STDMETHODCALLTYPE *GetIndicesType)(void *, void **, UINT *);

/* the render states and texture stage states written with each dumped draw (drawdump.py names them) */
#define SLOT_GETRENDERSTATE		51
#define SLOT_GETSTAGESTATE		62
typedef HRESULT (STDMETHODCALLTYPE *GetRenderStateType)(void *, DWORD, DWORD *);
typedef HRESULT (STDMETHODCALLTYPE *GetStageStateType)(void *, DWORD, DWORD, DWORD *);
static const DWORD DumpStates[] = {
	7 /* ZENABLE */, 14 /* ZWRITEENABLE */, 15 /* ALPHATESTENABLE */, 19 /* SRCBLEND */, 20 /* DESTBLEND */,
	22 /* CULLMODE */, 27 /* ALPHABLENDENABLE */, 28 /* FOGENABLE */, 34 /* FOGCOLOR */, 35 /* FOGTABLEMODE */,
	36 /* FOGSTART */, 37 /* FOGEND */, 47 /* ZBIAS */, 60 /* TEXTUREFACTOR */, 137 /* LIGHTING */,
	139 /* AMBIENT */, 140 /* FOGVERTEXMODE */, 141 /* COLORVERTEX */, 145 /* DIFFUSEMATERIALSOURCE */,
	147 /* AMBIENTMATERIALSOURCE */, 148 /* EMISSIVEMATERIALSOURCE */, 48 /* RANGEFOGENABLE */,
	9 /* SHADEMODE */, 24 /* ALPHAREF */
};
static const DWORD DumpStageStates[] = {
	1 /* COLOROP */, 2 /* COLORARG1 */, 3 /* COLORARG2 */, 4 /* ALPHAOP */, 5 /* ALPHAARG1 */, 6 /* ALPHAARG2 */,
	11 /* TEXCOORDINDEX */, 24 /* TEXTURETRANSFORMFLAGS */
};

static void Query_State(void *dev)
{
	static const DWORD states[3] = { 256, 2, 3 };
	void *obj;
	int k;
	for (k = 0; k < 3; k++) ((GetTransformType)VT(dev, SLOT_GETTRANSFORM))(dev, states[k], Matrices[k]);
	for (k = 0; k < 2; k++) {
		obj = NULL;
		((GetTextureType)VT(dev, SLOT_GETTEXTURE))(dev, k, &obj);
		Textures[k] = obj;
		if (obj) ((ReleaseType)VT(obj, SLOT_RELEASE))(obj);
	}
	((GetVertexShaderType)VT(dev, SLOT_GETVERTEXSHADER))(dev, &Shader);
	obj = NULL;
	((GetStreamSourceType)VT(dev, SLOT_GETSTREAMSOURCE))(dev, 0, &obj, &Stride0);
	Stream0 = obj;
	if (obj) ((ReleaseType)VT(obj, SLOT_RELEASE))(obj);
	obj = NULL;
	((GetIndicesType)VT(dev, SLOT_GETINDICES))(dev, &obj, &BaseVertex);
	Indices = obj;
	if (obj) ((ReleaseType)VT(obj, SLOT_RELEASE))(obj);
}

#ifndef D3D8LOG_ONLY
/* the material and the enabled lights at a dumped draw, written to d3d8shot.log (D3DMATERIAL8 17 floats,
** D3DLIGHT8 26 dwords) */
#define SLOT_GETMATERIAL		43
#define SLOT_GETLIGHT			45
#define SLOT_GETLIGHTENABLE		47
typedef HRESULT (STDMETHODCALLTYPE *GetMaterialType)(void *, float *);
typedef HRESULT (STDMETHODCALLTYPE *GetLightType)(void *, DWORD, float *);
typedef HRESULT (STDMETHODCALLTYPE *GetLightEnableType)(void *, DWORD, BOOL *);
static void Log_Lights(void *dev, int draw)
{
	float m[17], l[26];
	char line[1024];
	int n = 0;
	DWORD i;
	memset(m, 0, sizeof(m));
	((GetMaterialType)VT(dev, SLOT_GETMATERIAL))(dev, m);
	n += _snprintf(line + n, sizeof(line) - n, "draw %d: material D %.2f %.2f %.2f A %.2f %.2f %.2f E %.2f %.2f %.2f;",
		draw, m[0], m[1], m[2], m[4], m[5], m[6], m[12], m[13], m[14]);
	for (i = 0; i < 4; i++) {
		BOOL on = FALSE;
		if (((GetLightEnableType)VT(dev, SLOT_GETLIGHTENABLE))(dev, i, &on) != 0 || !on) continue;
		memset(l, 0, sizeof(l));
		((GetLightType)VT(dev, SLOT_GETLIGHT))(dev, i, l);
		n += _snprintf(line + n, sizeof(line) - n, " L%u type %u D %.2f %.2f %.2f A %.2f %.2f %.2f dir %.2f %.2f %.2f;",
			i, *(DWORD *)&l[0], l[1], l[2], l[3], l[9], l[10], l[11], l[16], l[17], l[18]);
	}
	Log("%s\n", line);
}

#endif	/* D3D8LOG_ONLY */
/*
** The draw log (D3D8SHOT_DRAWLOG=1; tools/harness/e2e.py sets it for every session; test-plan C3). A trigger shot
** is then taken one frame later than without it: the trigger seen at Present N arms frame N+1, every draw call of
** that frame is logged, and at Present N+1 shot_NAME_<N+1>.json is written, then the back buffer saved as
** shot_NAME_<N+1>.bmp, then the trigger file deleted (e2e waits for that). Between shots the hooks only compare
** the frame number. The JSON (one draw per line, fixed key order). Format "d3d8shot-drawlog 2" (client contract
** C-DRW-1, C-DRW-3, O-DRW-3: floats are compared as bits): every float is written twice, its decimal for reading
** ("%.7g" with -0 written 0, NaN and infinity null: format 1's text, which does not round-trip a binary32) and, in a
** field named after it with "_bits", its exact IEEE-754 binary32 bits as 8 lower-case hex digits (-0 is "80000000", a
** NaN keeps its payload). A compare uses the bits when both logs have them, else the decimals (baseline.py
** load_drawlog). The float fields: views and views_bits, projections and projections_bits (arrays of 16), each
** draw's world and world_bits (16), its texm's m and m_bits (16), and the float render states of rs (FOGSTART,
** FOGEND), whose bits are the draw's rs_bits {name: bits}. Format 1 is the same without the _bits fields.
**   format, shot, frame; counts {draws, DIP, DP, DPUP, DIPUP, views, projections, textures, lost};
**   render_states, stage_states: the names of the values in each draw's rs and ts[stage] (stages 0 and 1);
**   textures: each texture drawn in the frame, in first-draw order: id, type (3 texture, 4 volume, 5 cube),
**     w, h, format, levels, usage, pool and hash (FNV-1a 64 of level 0's rows read now, the X bits of X8R8G8B8,
**     X1R5G5B5 and X4R4G4B4 masked; null when the format or the surface can't be read) and, for an uncompressed
**       format that is not palettized, rgba8 (FNV-1a 64 of the same level converted to RGBA8, d3d8shot_rgba8.h;
**       contract section 13.3; a log written before it lacks the key, and the exact comparison does not read it);
**   views, projections: the distinct view and projection matrices of the frame (16 floats, D3D's rows);
**   sets: each SetTransform(VIEW / PROJECTION) of the frame in order: {draw: the draws before it, view|proj: index};
**   draws: i, call (DIP DrawIndexedPrimitive, DP DrawPrimitive, DPUP, DIPUP), prim (D3DPRIMITIVETYPE), prims,
**     verts (DIP / DIPUP: NumVertices; DP / DPUP: from the primitive count), stride (stream 0's, or the UP call's),
**     fvf (the vertex shader: an FVF code), tex [stage 0, stage 1] (an index into textures, -1 none), view and proj
**     (indices into views and projections, read back with GetTransform), world (16 floats), world_bits, rs, rs_bits,
**     ts, and texm only
**     when a stage (0-7) has TEXTURETRANSFORMFLAGS other than DISABLE: one {s stage, ttf those flags, tci
**     TEXCOORDINDEX, m D3DTS_TEXTUREs matrix, m_bits} for each such stage (texture_matrices 1 in the head says so).
** Pointers and buffer offsets (start index, base vertex, min index) are left out: they differ run to run.
*/
#define LOG_MATS	256
#define LOG_TEX		1024
typedef struct { char *Text; int Len, Cap; } Buf;
typedef struct {
	void *Tex;
	UINT Type, Width, Height, Format, Levels, Usage, Pool;
	int Hashed, HashedRgba8;
	unsigned __int64 Hash, Rgba8;
} LogTex;
static Buf				LogDraws, LogSets;
static int				LogDrawCount, LogCalls[4], LogLost;
static float			LogViews[LOG_MATS][16], LogProjs[LOG_MATS][16];
static int				LogViewCount, LogProjCount;
static LogTex			LogTexs[LOG_TEX];
static int				LogTexCount;
static const DWORD LogStates[] = {
	7, 14, 15, 19, 20, 22, 27, 28, 34, 35, 36, 37, 47, 60, 137, 139, 140, 141, 145, 147, 148, 48, 9, 24,
	8, 23, 25, 26, 29, 52, 143, 146, 168, 171
};
static const char *LogStateNames[] = {
	"ZENABLE", "ZWRITEENABLE", "ALPHATESTENABLE", "SRCBLEND", "DESTBLEND", "CULLMODE", "ALPHABLENDENABLE",
	"FOGENABLE", "FOGCOLOR", "FOGTABLEMODE", "FOGSTART", "FOGEND", "ZBIAS", "TEXTUREFACTOR", "LIGHTING", "AMBIENT",
	"FOGVERTEXMODE", "COLORVERTEX", "DIFFUSEMATERIALSOURCE", "AMBIENTMATERIALSOURCE", "EMISSIVEMATERIALSOURCE",
	"RANGEFOGENABLE", "SHADEMODE", "ALPHAREF",
	"FILLMODE", "ZFUNC", "ALPHAFUNC", "DITHERENABLE", "SPECULARENABLE", "STENCILENABLE", "NORMALIZENORMALS",
	"SPECULARMATERIALSOURCE", "COLORWRITEENABLE", "BLENDOP"
};
static const DWORD LogStageStates[] = { 1, 2, 3, 4, 5, 6, 11, 24, 13, 14, 16, 17, 18 };
static const char *LogStageStateNames[] = {
	"COLOROP", "COLORARG1", "COLORARG2", "ALPHAOP", "ALPHAARG1", "ALPHAARG2", "TEXCOORDINDEX",
	"TEXTURETRANSFORMFLAGS", "ADDRESSU", "ADDRESSV", "MAGFILTER", "MINFILTER", "MIPFILTER"
};
#define SLOT_TEX_GETLEVELCOUNT	13
typedef DWORD (STDMETHODCALLTYPE *GetLevelCountType)(void *);

static void Buf_Add(Buf *b, const char *format, ...)
{
	va_list va;
	int n;
	for (;;) {
		if (b->Text && b->Cap - b->Len > 1) {
			va_start(va, format);
			n = _vsnprintf(b->Text + b->Len, b->Cap - b->Len - 1, format, va);
			va_end(va);
			if (n >= 0 && n < b->Cap - b->Len - 1) {
				b->Len += n;
				b->Text[b->Len] = 0;
				return;
			}
		}
		{
			int cap = b->Cap ? b->Cap * 2 : 1 << 16;
			char *t = (char *)realloc(b->Text, cap);
#ifdef D3D8LOG_ONLY
			if (!t) BufFailed = 1;
#endif
			if (!t) return;
			b->Text = t;
			b->Cap = cap;
		}
	}
}

static void Fmt_Float(char *t, float f)
{
	double d = f;
	if (!_finite(d)) strcpy(t, "null");
	else if (d == 0) strcpy(t, "0");
	else { _snprintf(t, 31, "%.7g", d); t[31] = 0; }
}

static void Buf_Floats(Buf *b, const float *m, int n)
{
	char t[32];
	int i;
	Buf_Add(b, "[");
	for (i = 0; i < n; i++) {
		Fmt_Float(t, m[i]);
		Buf_Add(b, i ? ",%s" : "%s", t);
	}
	Buf_Add(b, "]");
}

/* the same floats as their binary32 bits, 8 hex digits each: exact, where Fmt_Float's 7 digits are not (O-DRW-3) */
static void Buf_Bits(Buf *b, const float *m, int n)
{
	int i;
	Buf_Add(b, "[");
	for (i = 0; i < n; i++) Buf_Add(b, i ? ",\"%08lx\"" : "\"%08lx\"", *(const DWORD *)&m[i]);
	Buf_Add(b, "]");
}

static int Log_Matrix(float (*list)[16], int *count, const float *m)
{
	int i;
	for (i = 0; i < *count; i++) if (!memcmp(list[i], m, sizeof(list[i]))) return i;
	if (*count >= LOG_MATS) { LogLost++; return -1; }
	memcpy(list[*count], m, sizeof(list[0]));
	return (*count)++;
}

static void Log_Set(DWORD state, const float *m)
{
	int k = state == 2 ? Log_Matrix(LogViews, &LogViewCount, m) : Log_Matrix(LogProjs, &LogProjCount, m);
	Buf_Add(&LogSets, "%s{\"draw\":%d,\"%s\":%d}", LogSets.Len ? ",\n" : "", LogDrawCount,
		state == 2 ? "view" : "proj", k);
}

#include "d3d8shot_rgba8.h"

/* level 0's bytes as the program sees them: FNV-1a 64 over the rows (pitch padding left out). rgba8, when not NULL
   and Rgba8_Bpp knows the format, gets the same level's FNV-1a 64 as RGBA8 (d3d8shot_rgba8.h) */
static int Hash_Texture(void *dev, void *tex, const SurfaceDesc *d, unsigned __int64 *hash, unsigned __int64 *rgba8)
{
	void *copy = NULL;
	LockedRect lr;
	unsigned __int64 h = 0xcbf29ce484222325ui64, c8 = 0xcbf29ce484222325ui64;
	UINT bpp = 0, block = 0, row, rows, x, y, mask = 0;
	switch (d->Format) {
	case 21: bpp = 4; break;
	case 22: bpp = 4; mask = 3; break;						/* X8R8G8B8: every 4th byte (x % 4 == 3) */
	case 20: bpp = 3; break;
	case 23: case 25: case 26: case 29: case 41: case 51: bpp = 2; break;
	case 24: case 30: bpp = 2; mask = 1; break;				/* X1R5G5B5, X4R4G4B4: the high byte's X bits */
	case 27: case 28: case 40: case 50: case 52: bpp = 1; break;
	case 0x31545844: block = 8; break;						/* DXT1 */
	case 0x32545844: case 0x33545844: case 0x34545844: case 0x35545844: block = 16; break;
	}
	if (block) { row = ((d->Width + 3) / 4) * block; rows = (d->Height + 3) / 4; }
	else if (bpp) { row = d->Width * bpp; rows = d->Height; }
	else return 0;
	if (FAILED(((TexLockRectType)VT(tex, SLOT_TEX_LOCKRECT))(tex, 0, &lr, NULL, 0x10 /* READONLY */))) {
		void *level = NULL;
		HRESULT hr = ((GetSurfaceLevelType)VT(tex, SLOT_TEX_GETSURFACELEVEL))(tex, 0, &level);
		if (SUCCEEDED(hr)) hr = ((CreateImageSurfaceType)VT(dev, SLOT_CREATEIMAGESURFACE))(dev, d->Width, d->Height, d->Format, &copy);
		if (SUCCEEDED(hr)) hr = ((CopyRectsType)VT(dev, SLOT_COPYRECTS))(dev, level, NULL, 0, copy, NULL);
		if (level) ((ReleaseType)VT(level, SLOT_RELEASE))(level);
		if (SUCCEEDED(hr)) hr = ((LockRectType)VT(copy, SLOT_LOCKRECT))(copy, &lr, NULL, 0x10);
		if (FAILED(hr)) {
			if (copy) ((ReleaseType)VT(copy, SLOT_RELEASE))(copy);
			return 0;
		}
	}
	for (y = 0; y < rows; y++) {
		const unsigned char *p = (const unsigned char *)lr.Bits + lr.Pitch * (int)y;
		for (x = 0; x < row; x++) {
			unsigned char c = p[x];
			if (mask == 3 && (x & 3) == 3) c = 0;
			else if (mask == 1 && (x & 1) == 1) c = (unsigned char)(d->Format == 24 ? c & 0x7F : c & 0x0F);
			h ^= c;
			h *= 0x100000001b3ui64;
		}
		if (rgba8 && Rgba8_Bpp(d->Format)) c8 = Rgba8_Fnv(c8, d->Format, p, d->Width);
	}
	if (copy) {
		((UnlockRectType)VT(copy, SLOT_UNLOCKRECT))(copy);
		((ReleaseType)VT(copy, SLOT_RELEASE))(copy);
	} else {
		((TexUnlockRectType)VT(tex, SLOT_TEX_UNLOCKRECT))(tex, 0);
	}
	*hash = h;
	if (rgba8) *rgba8 = c8;
	return 1;
}

static int Log_Texture(void *dev, void *tex)
{
	LogTex *t;
	SurfaceDesc d;
	int i;
	if (!tex) return -1;
	for (i = 0; i < LogTexCount; i++) if (LogTexs[i].Tex == tex) return i;
	if (LogTexCount >= LOG_TEX) { LogLost++; return -1; }
	t = &LogTexs[LogTexCount];
	memset(t, 0, sizeof(*t));
	t->Tex = tex;
	t->Type = ((GetTypeType)VT(tex, SLOT_BUF_GETTYPE))(tex);
	if (t->Type == 3 /* D3DRTYPE_TEXTURE */) {
		memset(&d, 0, sizeof(d));
		if (SUCCEEDED(((GetLevelDescType)VT(tex, SLOT_TEX_GETLEVELDESC))(tex, 0, &d))) {
			t->Width = d.Width; t->Height = d.Height; t->Format = d.Format; t->Usage = d.Usage; t->Pool = d.Pool;
			t->Hashed = Hash_Texture(dev, tex, &d, &t->Hash, &t->Rgba8);
			t->HashedRgba8 = t->Hashed && Rgba8_Bpp(d.Format);
		}
		t->Levels = ((GetLevelCountType)VT(tex, SLOT_TEX_GETLEVELCOUNT))(tex);
	}
	return LogTexCount++;
}

static UINT Prim_Verts(UINT type, UINT prims)
{
	return type == 1 ? prims : type == 2 ? prims * 2 : type == 3 ? prims + 1 : type == 4 ? prims * 3 : prims + 2;
}

/* ",\"texm\":[...]": the stages that transform their texture coordinates, nothing when none does */
static void Log_Tex_Matrices(void *dev, Buf *b)
{
	int n, found = 0;
	for (n = 0; n < 8; n++) {
		DWORD flags = 0, index = 0;
		float m[16];
		((GetStageStateType)VT(dev, SLOT_GETSTAGESTATE))(dev, n, 24 /* TEXTURETRANSFORMFLAGS */, &flags);
		if (!flags /* D3DTTFF_DISABLE */) continue;
		((GetStageStateType)VT(dev, SLOT_GETSTAGESTATE))(dev, n, 11 /* TEXCOORDINDEX */, &index);
		memset(m, 0, sizeof(m));
		((GetTransformType)VT(dev, SLOT_GETTRANSFORM))(dev, 16 + n /* D3DTS_TEXTUREn */, m);
		Buf_Add(b, "%s{\"s\":%d,\"ttf\":%lu,\"tci\":%lu,\"m\":", found ? "," : ",\"texm\":[", n, flags, index);
		Buf_Floats(b, m, 16);
		Buf_Add(b, ",\"m_bits\":");
		Buf_Bits(b, m, 16);
		Buf_Add(b, "}");
		found = 1;
	}
	if (found) Buf_Add(b, "]");
}

static void StackAt_Log(int frame, int draw);

#ifndef D3D8LOG_ONLY
/* D3D8SHOT_DRAWTAG_SKIN=START,END (hex; detswitches.py sets it from detcensus.py barrier): the code range of
   DX8SkinFVFCategoryContainer::Render. A logged draw made while a return address into it is on the stack (a scan of
   the live stack above the draw hook, at most 2048 words, to the thread's stack base) gets "skin":1 in the draw log:
   baseline.py's skin rule (#37) relaxes the order of tagged draws only. Off: no tag, the draw log as before */
static DWORD			SkinLo = 0, SkinHi = 0;
static int Skin_Caller(void)
{
	DWORD *p, *top;
	int i;
	if (!SkinLo) return 0;
	__asm {
		mov eax, fs:[4]
		mov top, eax
	}
	p = (DWORD *)&i;
	for (i = 0; i < 2048 && p + i < top; i++) {
		if (p[i] >= SkinLo && p[i] < SkinHi) return 1;
	}
	return 0;
}

#endif	/* D3D8LOG_ONLY */
static void Log_Draw(void *dev, int call, UINT type, UINT prims, UINT verts, UINT stride)
{
	static const char *calls[4] = { "DIP", "DP", "DPUP", "DIPUP" };
	int v, p, t0, t1, n;
	UINT i;
	char t[32];
	DWORD fog[2] = { 0, 0 };	/* FOGSTART, FOGEND as read: rs_bits */
	Query_State(dev);
#ifndef D3D8LOG_ONLY
	if (StackWantCount) StackAt_Log(LogFrame, LogDrawCount);
#endif	/* D3D8LOG_ONLY */
	v = Log_Matrix(LogViews, &LogViewCount, Matrices[1]);
	p = Log_Matrix(LogProjs, &LogProjCount, Matrices[2]);
	t0 = Log_Texture(dev, Textures[0]);
	t1 = Log_Texture(dev, Textures[1]);
	Buf_Add(&LogDraws, "%s{\"i\":%d,\"call\":\"%s\",\"prim\":%u,\"prims\":%u,\"verts\":%u,\"stride\":%u,\"fvf\":%lu,"
		"\"tex\":[%d,%d],\"view\":%d,\"proj\":%d,\"world\":", LogDrawCount ? ",\n" : "", LogDrawCount, calls[call],
		type, prims, verts, call < 2 ? Stride0 : stride, Shader, t0, t1, v, p);
	Buf_Floats(&LogDraws, Matrices[0], 16);
	Buf_Add(&LogDraws, ",\"world_bits\":");
	Buf_Bits(&LogDraws, Matrices[0], 16);
	Buf_Add(&LogDraws, ",\"rs\":[");
	for (i = 0; i < sizeof(LogStates) / sizeof(LogStates[0]); i++) {
		DWORD x = 0;
		((GetRenderStateType)VT(dev, SLOT_GETRENDERSTATE))(dev, LogStates[i], &x);
		if (LogStates[i] == 36 || LogStates[i] == 37) {		/* FOGSTART, FOGEND: floats */
			fog[LogStates[i] - 36] = x;
			Fmt_Float(t, *(float *)&x);
			Buf_Add(&LogDraws, i ? ",%s" : "%s", t);
		} else {
			Buf_Add(&LogDraws, i ? ",%lu" : "%lu", x);
		}
	}
	Buf_Add(&LogDraws, "],\"rs_bits\":{\"FOGSTART\":\"%08lx\",\"FOGEND\":\"%08lx\"},\"ts\":[", fog[0], fog[1]);
	for (n = 0; n < 2; n++) {
		Buf_Add(&LogDraws, n ? ",[" : "[");
		for (i = 0; i < sizeof(LogStageStates) / sizeof(LogStageStates[0]); i++) {
			DWORD x = 0;
			((GetStageStateType)VT(dev, SLOT_GETSTAGESTATE))(dev, n, LogStageStates[i], &x);
			Buf_Add(&LogDraws, i ? ",%lu" : "%lu", x);
		}
		Buf_Add(&LogDraws, "]");
	}
	Buf_Add(&LogDraws, "]");
	Log_Tex_Matrices(dev, &LogDraws);
#ifndef D3D8LOG_ONLY
	if (Skin_Caller()) Buf_Add(&LogDraws, ",\"skin\":1");
#endif	/* D3D8LOG_ONLY */
	Buf_Add(&LogDraws, "}");
	LogDrawCount++;
	LogCalls[call]++;
}

static void Start_Draw_Log(int frame)
{
	LogFrame = frame;
	LogDraws.Len = LogSets.Len = 0;
	LogDrawCount = LogLost = LogViewCount = LogProjCount = LogTexCount = 0;
	StackSetCount = StackSetNext = 0;
	memset(LogCalls, 0, sizeof(LogCalls));
}

static void Tex_Life(Buf *b, int frame);

#ifdef D3D8LOG_ONLY
#define DRAWLOG_PREFIX	"dev"
#else
#define DRAWLOG_PREFIX	"shot"
#endif
static void Write_Draw_Log(int frame)
{
	Buf b;
	char name[MAX_PATH];
	FILE *fp;
	int i;
	memset(&b, 0, sizeof(b));
	Buf_Add(&b, "{\"format\":\"d3d8shot-drawlog 2\",\"texture_matrices\":1,\"shot\":\"%s\",\"frame\":%d,\n",
		TriggerName, frame);
	Buf_Add(&b, "\"counts\":{\"draws\":%d,\"DIP\":%d,\"DP\":%d,\"DPUP\":%d,\"DIPUP\":%d,\"views\":%d,\"projections\":%d,"
		"\"textures\":%d,\"lost\":%d},\n", LogDrawCount, LogCalls[0], LogCalls[1], LogCalls[2], LogCalls[3],
		LogViewCount, LogProjCount, LogTexCount, LogLost);
	Tex_Life(&b, frame);
	Buf_Add(&b, "\"render_states\":[");
	for (i = 0; i < (int)(sizeof(LogStateNames) / sizeof(LogStateNames[0])); i++) Buf_Add(&b, i ? ",\"%s\"" : "\"%s\"", LogStateNames[i]);
	Buf_Add(&b, "],\n\"stage_states\":[");
	for (i = 0; i < (int)(sizeof(LogStageStateNames) / sizeof(LogStageStateNames[0])); i++) Buf_Add(&b, i ? ",\"%s\"" : "\"%s\"", LogStageStateNames[i]);
	Buf_Add(&b, "],\n\"textures\":[\n");
	for (i = 0; i < LogTexCount; i++) {
		LogTex *t = &LogTexs[i];
		Buf_Add(&b, "%s{\"id\":%d,\"type\":%u,\"w\":%u,\"h\":%u,\"format\":%u,\"levels\":%u,\"usage\":%lu,\"pool\":%u,\"hash\":",
			i ? ",\n" : "", i, t->Type, t->Width, t->Height, t->Format, t->Levels, t->Usage, t->Pool);
		if (t->Hashed) Buf_Add(&b, "\"%016I64x\"", t->Hash);
		else Buf_Add(&b, "null");
		if (t->HashedRgba8) Buf_Add(&b, ",\"rgba8\":\"%016I64x\"", t->Rgba8);	/* added after format 2's fields */
		Buf_Add(&b, "}");
	}
	Buf_Add(&b, "],\n\"views\":[\n");
	for (i = 0; i < LogViewCount; i++) { if (i) Buf_Add(&b, ",\n"); Buf_Floats(&b, LogViews[i], 16); }
	Buf_Add(&b, "],\n\"views_bits\":[\n");
	for (i = 0; i < LogViewCount; i++) { if (i) Buf_Add(&b, ",\n"); Buf_Bits(&b, LogViews[i], 16); }
	Buf_Add(&b, "],\n\"projections\":[\n");
	for (i = 0; i < LogProjCount; i++) { if (i) Buf_Add(&b, ",\n"); Buf_Floats(&b, LogProjs[i], 16); }
	Buf_Add(&b, "],\n\"projections_bits\":[\n");
	for (i = 0; i < LogProjCount; i++) { if (i) Buf_Add(&b, ",\n"); Buf_Bits(&b, LogProjs[i], 16); }
	Buf_Add(&b, "],\n\"sets\":[\n%s],\n\"draws\":[\n%s]}\n", LogSets.Text ? LogSets.Text : "",
		LogDraws.Text ? LogDraws.Text : "");
	_snprintf(name, sizeof(name) - 1, "%s\\" DRAWLOG_PREFIX "_%s_%05d.json", Dir, TriggerName, frame);
	name[sizeof(name) - 1] = 0;
	fp = b.Text ? fopen(name, "wb") : NULL;
	if (fp) {
#ifdef D3D8LOG_ONLY
		LogWritten = fwrite(b.Text, b.Len, 1, fp) == 1 && !BufFailed;
		if (fclose(fp)) LogWritten = 0;
		if (!LogWritten) DeleteFileA(name);
#else
		fwrite(b.Text, b.Len, 1, fp);
		fclose(fp);
#endif
	}
	Log("frame %d: draw log %s: %d draws (DIP %d, DP %d, DPUP %d, DIPUP %d), %d textures, %d views, %d projections, "
		"%d lost, %d bytes\n", frame, fp ? name : "NOT WRITTEN", LogDrawCount, LogCalls[0], LogCalls[1], LogCalls[2],
		LogCalls[3], LogTexCount, LogViewCount, LogProjCount, LogLost, b.Len);
	free(b.Text);
	LogFrame = 0;
}

#ifndef D3D8LOG_ONLY
/* The draws-stable event (D3D8SHOT_STABLE=FRAMES[,MS[,KIND]], 2026-12-14): each frame's draw calls give a
   signature (the sum of each draw's FNV-1a over its call, primitive type, primitive and vertex counts and stage-0
   texture, so the draws' order does not count;
   KIND 0 every draw, 1 the draws under a view without rotation, moved back along z (the 2D layer: windows, HUD,
   cursor; Stable_View), 2 those and
   their world translation). When it has been the same for FRAMES frames and MS ms with no replayed input taken
   since, one line 'frame N: draws stable F frames M ms (D draws, U flat, sig S, K known)'. A frame whose signature
   is one of the last 16 seen since the input is no change (a caret's blink, a HUD part alternating between two
   states: the world's flat layer flips between two signatures every few frames on retail); a new one, or a
   replayed input (which forgets them), starts the count again. e2e.py's wait-quiet proxy waits on it: a window that opens no file is
   drawn, not just S seconds after the click. D3D8SHOT_STABLE_TRACE=PATH also writes every signature change there
   (and, after 'ptr', the kind's draws hashed with the texture pointer as before 2026-12-16, for comparison). MS is
   virtual ms under the virtual clock; the texture is its creation serial (Stable_Draw) */
static int				StableFrames = 0, StableMs = 0, StableKind = 1;
static unsigned long	StableSig[3] = { 0, 0, 0 }, StablePrev = 0;
static int				StableDraws = 0, StableFlat = 0, StableSame = 0, StableLogged = 0;
static DWORD			StableSince = 0;
static int				StableInput = 0, StableViewFlat = 0;
static FILE *			StableTrace = NULL;
#define STABLE_RING		16		/* signatures seen since the input: a frame with one of them is no change (a blink, a 2-state HUD) */
static unsigned long	StableRing[STABLE_RING];
static int				StableRingCount = 0;
static unsigned long	StablePtrSig = 0, StablePtrPrev = 0;	/* the trace's: the same draws hashed with the texture pointer */
static UINT Tex_Serial(void *tex);
static unsigned long Fnv(unsigned long h, const void *data, int n)
{
	const unsigned char *b = (const unsigned char *)data;
	while (n-- > 0) h = (h ^ *b++) * 16777619UL;
	return h;
}
static void Stable_Draw(int call, UINT type, UINT prims, UINT verts)
{
	UINT d[5];
	unsigned long h;
	/* the stage-0 texture by its creation serial, not its pointer (2026-12-16, builder jitter): when the program
	   releases a texture and creates its successor, the new object lands at the freed address in one run and
	   elsewhere in the next (the heap's state is other threads' too); by pointer the draws then 'changed' in one
	   run only, and 'stable' came 77 frames apart (ts_account's slot click at FE01C-6.w3d's load, frame 5017) */
	d[0] = (UINT)call; d[1] = type; d[2] = prims; d[3] = verts; d[4] = Tex_Serial(Textures[0]);
	h = Fnv(2166136261UL, d, sizeof(d));
	StableDraws++;
	StableSig[0] += h;		/* a sum: the draws' order is no change (alpha-sorted draws reorder as things move) */
	if (StableViewFlat) {
		StableFlat++;
		StableSig[1] += h;
		StableSig[2] += Fnv(h, &Matrices[0][12], 3 * sizeof(float));
	}
	if (StableTrace && (StableKind == 0 || StableViewFlat)) {
		d[4] = (UINT)Textures[0];
		StablePtrSig += Fnv(2166136261UL, d, sizeof(d));
	}
}
static void Stable_View(const float *m)
{
	/* D3DTS_VIEW set: no rotation (the 3x3 is the identity) and moved back along z: the client's 2D layer (its
	   windows and HUD at z -320, the cursor at z -1). The identity view itself is not it: the client draws its
	   camera-relative effects under it (2026-12-14, play1_windows' draw logs: views 1, 2, 4) */
	StableViewFlat = m[0] == 1.0f && m[1] == 0.0f && m[2] == 0.0f && m[4] == 0.0f && m[5] == 1.0f && m[6] == 0.0f
		&& m[8] == 0.0f && m[9] == 0.0f && m[10] == 1.0f && m[14] != 0.0f;
}
static void Stable_Present(void)
{
	unsigned long sig = StableSig[StableKind] ^ (unsigned long)(StableKind == 0 ? StableDraws : StableFlat);
	/* MS on the virtual clock when there is one (2026-12-16, builder jitter): the real ms between frames is the
	   machine's pace, not the program's, and 'stable for MS' then held in one run and not in the next at the same
	   frames (ts_account's slot click: the line at frame 5031 or not until 5108, the run's later steps 32-73 frames
	   apart). Called after Detclock_Present: the frame's own virtual ms */
	DWORD now = Detclock_Mode() == 2 ? Detclock_Now_Ms() : GetTickCount();
	int i, known = 0;
	if (StableInput) StableRingCount = 0;
	for (i = 0; i < StableRingCount; i++) if (StableRing[i] == sig) known = 1;
	if (StableTrace && (sig != StablePrev || StablePtrSig != StablePtrPrev || StableInput)) {
		fprintf(StableTrace, "%lu %d %d %d %08lx %08lx %08lx ptr %08lx%s%s\n", now, Presented, StableDraws, StableFlat,
			StableSig[0], StableSig[1], StableSig[2], StablePtrSig, known ? "" : " new", StableInput ? " input" : "");
		fflush(StableTrace);
	}
	StablePtrPrev = StablePtrSig;
	StablePtrSig = 0;
	StablePrev = sig;
	if (!known) {			/* a signature not among the recent ones (or the first since an input): count again */
		if (StableRingCount < STABLE_RING) StableRing[StableRingCount++] = sig;
		else { memmove(StableRing, StableRing + 1, (STABLE_RING - 1) * sizeof(StableRing[0])); StableRing[STABLE_RING - 1] = sig; }
		StableSame = 0;
		StableSince = now;
		StableLogged = 0;
		StableInput = 0;
	} else if (!StableLogged && ++StableSame >= StableFrames && now - StableSince >= (DWORD)StableMs) {
		Log("frame %d: draws stable %d frames %lu ms (%d draws, %d flat, sig %08lx, %d known)\n", Presented, StableSame,
			now - StableSince, StableDraws, StableFlat, sig, StableRingCount);
		StableLogged = 1;
	}
	StableSig[0] = StableSig[1] = StableSig[2] = 0;
	StableDraws = StableFlat = 0;
}

/*
** The draw trace (D3D8SHOT_DRAWTRACE=FIRST-LAST): every draw call of a range of frames as one text line, the state
** read back with the Get calls, so two runs under the same virtual clock can be compared frame by frame
** (tools/harness/drawtrace.py). Buffered, flushed and closed at the Present of frame LAST (or at detach): a client
** killed before that loses the tail. Lines, space-separated:
**   # d3d8shot-drawtrace 1 FIRST LAST
**   T id hash width height format levels    a texture, before the first draw that binds it: FNV-1a 64 of level 0's
**       rows read at that draw ('-' when it can't be read), the run's ids in first-drawn order (an address used
**       again by a new CreateTexture gets a new id)
**   D frame draw call prim prims verts stride fvf tex0 tex1 world view x y z s0 s1    one draw: call as the draw log's
**       (DIP, DP, DPUP, DIPUP); tex0 / tex1 the T ids (-1 none); world and view FNV-1a 32 of the 16 floats; x y z the
**       world matrix's translation (%.9g); s0 / s1 are '-' when that stage's TEXTURETRANSFORMFLAGS is DISABLE, else
**       flags:m8,m9:dec8,dec9:hash, the D3DTS_TEXTUREn matrix's m[8] and m[9] (the offsets of a 2D transform) as
**       bits (8 hex digits) and %.9g, and FNV-1a 32 of its 16 floats
**       With D3D8SHOT_DRAWTRACE_VERTS=1 one more field, v:pos:col:idx:n, what the draw reads: pos the FNV-1a 32 of
**       its vertices' positions (each vertex's first 12 bytes, 16 for XYZRHW), col of their diffuse colours (the
**       D3DFVF_DIFFUSE dword; '-' without one), idx of its indices as 32-bit values ('-' for DP / DPUP), n the
**       vertices hashed. DIP and DP read the stream 0 buffer's shadow (vertices min index.. + count from the base
**       vertex; DP start..), DIPUP / DPUP the program's own pointers. 'v:-' when a buffer has no shadow (created
**       before the device was hooked) or a range falls outside it.
**   F frame draws      after a frame's draws: the frame presented and how many draws it had (0: none)
**   M frame addr hex   before the F line, with D3D8SHOT_DRAWTRACE_PEEK: LEN bytes at addr (hex, '-' unreadable)
*/
static FILE *			TraceFile = NULL;
#define TRACE_PEEKS		8
static struct { DWORD Addr; int Len; } TracePeeks[TRACE_PEEKS];
static int				TracePeekCount = 0;
static int				TraceFirst = 0, TraceLast = 0;
static int				TraceDraws = 0;			/* this frame's */
static long				TraceTotal = 0;
#define TRACE_TEXES		32768
typedef struct { void *Obj; int Id; } TraceTex;		/* open addressing on the texture pointer; Id -1: forgotten */
static TraceTex			TraceTexes[TRACE_TEXES];
static int				TraceTexCount = 0;

static TraceTex *Trace_Find(void *obj, int add)
{
	UINT h = (UINT)(((size_t)obj >> 4) * 2654435761u) & (TRACE_TEXES - 1), n;
	for (n = 0; n < TRACE_TEXES; n++, h = (h + 1) & (TRACE_TEXES - 1)) {
		if (TraceTexes[h].Obj == obj) return &TraceTexes[h];
		if (!TraceTexes[h].Obj) {
			if (!add) return NULL;
			TraceTexes[h].Obj = obj;
			TraceTexes[h].Id = -1;
			return &TraceTexes[h];
		}
	}
	return NULL;
}

/* a new texture at this address (Hook_Create_Texture): the old id is not its */
static void Trace_Forget(void *tex)
{
	TraceTex *e = Trace_Find(tex, 0);
	if (e) e->Id = -1;
}

static int Trace_Texture(void *dev, void *tex)
{
	TraceTex *e;
	SurfaceDesc d;
	unsigned __int64 hash = 0;
	int hashed = 0;
	UINT levels = 0;
	if (!tex) return -1;
	e = Trace_Find(tex, 1);
	if (!e) return -2;			/* the table is full */
	if (e->Id >= 0) return e->Id;
	memset(&d, 0, sizeof(d));
	if (((GetTypeType)VT(tex, SLOT_BUF_GETTYPE))(tex) == 3 /* D3DRTYPE_TEXTURE */
		&& SUCCEEDED(((GetLevelDescType)VT(tex, SLOT_TEX_GETLEVELDESC))(tex, 0, &d))) {
		hashed = Hash_Texture(dev, tex, &d, &hash, NULL);
		levels = ((GetLevelCountType)VT(tex, SLOT_TEX_GETLEVELCOUNT))(tex);
	}
	e->Id = TraceTexCount++;
	if (hashed) fprintf(TraceFile, "T %d %016I64x %u %u %u %u\n", e->Id, hash, d.Width, d.Height, d.Format, levels);
	else fprintf(TraceFile, "T %d - %u %u %u %u\n", e->Id, d.Width, d.Height, d.Format, levels);
	return e->Id;
}

static void Trace_Stage(void *dev, int stage, char *out)
{
	DWORD flags = 0;
	float m[16];
	((GetStageStateType)VT(dev, SLOT_GETSTAGESTATE))(dev, stage, 24 /* TEXTURETRANSFORMFLAGS */, &flags);
	if (!flags) { strcpy(out, "-"); return; }
	memset(m, 0, sizeof(m));
	((GetTransformType)VT(dev, SLOT_GETTRANSFORM))(dev, 16 + stage, m);
	sprintf(out, "%lu:%08lx,%08lx:%.9g,%.9g:%08lx", flags, *(DWORD *)&m[8], *(DWORD *)&m[9], (double)m[8], (double)m[9],
		Fnv(2166136261UL, m, sizeof(m)));
}

/* the position size of an FVF (12 XYZ, 16 XYZRHW, 12 + 4 per blend weight); 0: not one we read */
static UINT Fvf_Pos(DWORD fvf)
{
	DWORD p = fvf & 0x00E;
	return p == 0x002 ? 12 : p == 0x004 ? 16 : p >= 0x006 ? 12 + 4 * ((p - 0x004) / 2) : 0;
}

/* 'v:pos:col:idx:n' of one draw (D3D8SHOT_DRAWTRACE_VERTS): vb the vertices it reads (n of stride bytes, NULL:
   unknown), ib its indices (count of them, 2 or 4 bytes each; NULL: none) */
static void Trace_Verts(DWORD fvf, const unsigned char *vb, UINT n, UINT stride, const unsigned char *ib, UINT count,
	UINT isz, char *out)
{
	UINT k, possize = Fvf_Pos(fvf), col = 0;
	unsigned long hp = 2166136261UL, hc = 2166136261UL, hi = 2166136261UL;
	int hascol = (fvf & 0x040) != 0;
	if (!vb || !possize || stride < possize) { strcpy(out, "v:-"); return; }
	col = possize + ((fvf & 0x010) ? 12 : 0) + ((fvf & 0x020) ? 4 : 0);	/* after the position, normal, point size */
	if (hascol && col + 4 > stride) hascol = 0;
	for (k = 0; k < n; k++) {
		hp = Fnv(hp, vb + k * stride, (int)(possize == 16 && (fvf & 0x00E) == 0x004 ? 16 : 12));
		if (hascol) hc = Fnv(hc, vb + k * stride + col, 4);
	}
	if (ib) {
		for (k = 0; k < count; k++) {
			UINT v = isz == 4 ? ((const UINT *)ib)[k] : ((const unsigned short *)ib)[k];
			hi = Fnv(hi, &v, 4);
		}
	}
	sprintf(out, "v:%08lx:", hp);
	if (hascol) sprintf(out + strlen(out), "%08lx:", hc);
	else strcat(out, "-:");
	if (ib) sprintf(out + strlen(out), "%08lx:%u", hi, n);
	else sprintf(out + strlen(out), "-:%u", n);
}

/* the 'v:' field of a draw from the stream 0 / index buffer shadows (DIP, DP) or the program's pointers (UP calls) */
static void Trace_Draw_Verts(void *dev, int call, UINT type, UINT prims, UINT verts, UINT stride, UINT first,
	const void *data, const void *idx, UINT idxfmt, DWORD fvf, char *out)
{
	UINT nidx = type == 4 ? prims * 3 : type == 5 || type == 6 ? prims + 2 : type == 2 ? prims * 2 : type == 3 ? prims + 1 : prims;
	if (call < 2) {
		Shadow *vs, *is;
		void *obj = NULL, *ib = NULL;
		UINT s = 0, base = 0, at, isz;
		((GetStreamSourceType)VT(dev, SLOT_GETSTREAMSOURCE))(dev, 0, &obj, &s);
		if (obj) ((ReleaseType)VT(obj, SLOT_RELEASE))(obj);
		vs = obj ? Find_Shadow(obj, 0) : NULL;
		if (call == 0) {
			((GetIndicesType)VT(dev, SLOT_GETINDICES))(dev, &ib, &base);
			if (ib) ((ReleaseType)VT(ib, SLOT_RELEASE))(ib);
		}
		at = (call == 0 ? base + first : first) * s;
		if (!vs || !vs->Data || !s || at + verts * s > vs->Size) { strcpy(out, "v:-"); return; }
		if (call == 1) { Trace_Verts(fvf, vs->Data + at, verts, s, NULL, 0, 0, out); return; }
		is = ib ? Find_Shadow(ib, 0) : NULL;
		isz = (is && is->Index32) ? 4 : 2;
		if (!is || !is->Data || (idxfmt + nidx) * isz > is->Size) { strcpy(out, "v:-"); return; }
		/* idxfmt carries DIP's start index here */
		Trace_Verts(fvf, vs->Data + at, verts, s, is->Data + idxfmt * isz, nidx, isz, out);
	} else if (call == 2) {
		Trace_Verts(fvf, (const unsigned char *)data, verts, stride, NULL, 0, 0, out);
	} else {
		Trace_Verts(fvf, data ? (const unsigned char *)data + first * stride : NULL, verts, stride,
			(const unsigned char *)idx, nidx, idxfmt == 102 ? 4 : 2, out);
	}
}

static void Trace_Draw(void *dev, int call, UINT type, UINT prims, UINT verts, UINT stride, UINT first,
	const void *data, const void *idx, UINT idxfmt)
{
	static const char *calls[4] = { "DIP", "DP", "DPUP", "DIPUP" };
	float world[16], view[16];
	DWORD fvf = 0;
	void *obj, *tex[2];
	UINT s0 = 0;
	int id[2], k;
	char a[96], b[96], v[64];
	UINT ustride = stride;
	memset(world, 0, sizeof(world));
	memset(view, 0, sizeof(view));
	((GetTransformType)VT(dev, SLOT_GETTRANSFORM))(dev, 256, world);
	((GetTransformType)VT(dev, SLOT_GETTRANSFORM))(dev, 2, view);
	((GetVertexShaderType)VT(dev, SLOT_GETVERTEXSHADER))(dev, &fvf);
	if (call < 2) {
		obj = NULL;
		((GetStreamSourceType)VT(dev, SLOT_GETSTREAMSOURCE))(dev, 0, &obj, &s0);
		if (obj) ((ReleaseType)VT(obj, SLOT_RELEASE))(obj);
		stride = s0;
	}
	for (k = 0; k < 2; k++) {
		tex[k] = NULL;
		((GetTextureType)VT(dev, SLOT_GETTEXTURE))(dev, k, &tex[k]);
		id[k] = Trace_Texture(dev, tex[k]);
		if (tex[k]) ((ReleaseType)VT(tex[k], SLOT_RELEASE))(tex[k]);
	}
	Trace_Stage(dev, 0, a);
	Trace_Stage(dev, 1, b);
	v[0] = 0;
	if (TraceVerts) {
		v[0] = ' ';
		Trace_Draw_Verts(dev, call, type, prims, verts, ustride, first, data, idx, idxfmt, fvf, v + 1);
	}
	fprintf(TraceFile, "D %d %d %s %u %u %u %u %lu %d %d %08lx %08lx %.9g %.9g %.9g %s %s%s\n", Presented + 1, TraceDraws,
		calls[call], type, prims, verts, stride, fvf, id[0], id[1], Fnv(2166136261UL, world, sizeof(world)),
		Fnv(2166136261UL, view, sizeof(view)), (double)world[12], (double)world[13], (double)world[14], a, b, v);
	TraceDraws++;
	TraceTotal++;
}

static void Trace_Close(const char *why)
{
	if (!TraceFile) return;
	fclose(TraceFile);
	TraceFile = NULL;
	TraceOn = 0;
	Log("drawtrace: closed %s at frame %d: %ld draws, %d textures\n", why, Presented, TraceTotal, TraceTexCount);
}

/* at each Present, Presented already counting it: the frame's F line, then whether the next one is traced */
static void Trace_Present(void)
{
	if (!TraceFile) return;
	if (TraceOn) {
		int k, j;
		for (k = 0; k < TracePeekCount; k++) {
			const unsigned char *m = (const unsigned char *)TracePeeks[k].Addr;
			fprintf(TraceFile, "M %d %08lx ", Presented, TracePeeks[k].Addr);
			if (IsBadReadPtr(m, TracePeeks[k].Len)) fputc('-', TraceFile);
			else for (j = 0; j < TracePeeks[k].Len; j++) fprintf(TraceFile, "%02x", m[j]);
			fputc('\n', TraceFile);
		}
		fprintf(TraceFile, "F %d %d\n", Presented, TraceDraws);
	}
	TraceDraws = 0;
	if (Presented >= TraceLast) Trace_Close("after the range,");
	else TraceOn = Presented + 1 >= TraceFirst;
}

/* D3D8SHOT_DRAWTRACE's value and the file (Init) */
static void Trace_Init(const char *range, const char *dir)
{
	char path[MAX_PATH];
	if (sscanf(range, "%d-%d", &TraceFirst, &TraceLast) != 2 || TraceFirst < 1 || TraceLast < TraceFirst) {
		Log("drawtrace: D3D8SHOT_DRAWTRACE '%s' is not FIRST-LAST: off\n", range);
		return;
	}
	if (!GetEnvironmentVariableA("D3D8SHOT_DRAWTRACE_FILE", path, sizeof(path))) {
		_snprintf(path, sizeof(path) - 1, "%s\\drawtrace.txt", dir);
		path[sizeof(path) - 1] = 0;
	}
	TraceFile = fopen(path, "w");
	if (!TraceFile) { Log("drawtrace: %s can't be written: off\n", path); return; }
	setvbuf(TraceFile, NULL, _IOFBF, 1 << 20);
	fprintf(TraceFile, "# d3d8shot-drawtrace 1 %d %d\n", TraceFirst, TraceLast);
	TraceOn = TraceFirst == 1;
	Log("drawtrace: frames %d-%d to %s\n", TraceFirst, TraceLast, path);
}

/*
** The LOD trace (D3D8SHOT_LODTRACE=FIRST-LAST): PredictiveLODOptimizerClass::Optimize_LODs (ww3d2 predlod.cpp, a
** static: max_cost on the stack) at its entry and where its inlined Clear() starts, in every frame FIRST..LAST (frames
** numbered as the shots are), to D3D8SHOT_LODTRACE_FILE (default <D3D8SHOT_DIR>\lodtrace.txt): the optimizer's
** statics and, for each object of its ObjectArray in array order, what its LOD getters return before the optimization
** and after it (the objects are still referenced there: Clear() releases them). D3D8SHOT_LODTRACE_AT=ENTRY,EXIT,
** OBJECTS,COUNT,COST (hex) are the addresses in the exe: the function, its Clear()'s first instruction, ObjectArray,
** NumObjects and TotalCost (retail 96F180,96F4B5,C07540,C07548,C0754C); tools/harness/detcensus.py barrier finds them
** in an exe's code and detswitches.py sets them under the virtual clock. Without them, off.
** Both places are the same 5-byte instruction, mov eax, [ObjectArray] (A1 + the address; checked before patching,
** else off), replaced by a jmp to a stub that saves the registers, the flags and the FPU (fnsave, then the program's
** own control word loaded again, so the getters compute as they do in the program), calls Lod_Hook, restores them,
** does the mov and jumps back. Lod_Hook calls only const getters, through the vtable (RenderObjClass slots 0x114
** Get_Cost, 0x118 Get_Value, 0x11C Get_Post_Increment_Value, 0x124 Get_LOD_Level, 0x128 Get_LOD_Count; the same in
** retail and ours): Optimize_LODs itself calls the first three; none writes the object (HLodClass,
** ParticleBufferClass, the ring / sphere / line classes and the app's proxies read members or Get_Num_Polys). Lines:
**   # d3d8shot-lodtrace 1 FIRST LAST ENTRY EXIT OBJECTS COUNT COST
**   O frame call ra max_cost total_cost count    at the entry: the frame, the call's number in the frame (from 0), the
**       return address (the caller, as the exe's address), the max_cost argument, TotalCost, NumObjects
**   B i object vtable lod lod_count cost value post    an object before (at the entry), i its ObjectArray index
**   A i object vtable lod lod_count cost value post    the same after (at the Clear)
**   E frame call total_cost count                       at the Clear: TotalCost, NumObjects
** A float is its bits (8 hex digits) '/' %.9g. An early return (no array, no objects) has an O line alone. Buffered,
** closed at the Present of frame LAST (or at detach). Off: the code is not patched.
*/
static FILE *			LodFile = NULL;
static int				LodFirst = 0, LodLast = 0;
static DWORD			LodEntry, LodExit, LodObjects, LodCount, LodCost;		/* D3D8SHOT_LODTRACE_AT */
static DWORD			LodEntryBack, LodExitBack;		/* the instructions after the two patched ones */
static int				LodFrame = -1, LodCall = 0;		/* the frame of the last entry, and its calls so far */
static int				LodOpen = 0;					/* an entry logged, its exit not yet */
static long				LodLines = 0;
#define LOD_SLOT_COST		(0x114 / 4)
#define LOD_SLOT_VALUE		(0x118 / 4)
#define LOD_SLOT_POST		(0x11C / 4)
#define LOD_SLOT_LEVEL		(0x124 / 4)
#define LOD_SLOT_COUNT		(0x128 / 4)
/* a thiscall method of no arguments called as __fastcall: `this` in ECX, EDX unused, the result in ST0 / EAX */
typedef float (__fastcall *LodFloatType)(void *self, void *unused);
typedef int (__fastcall *LodIntType)(void *self, void *unused);

static void Lod_Float(char *out, float f)
{
	sprintf(out, "%08lx/%.9g", *(DWORD *)&f, (double)f);
}

static void Lod_Objects(char kind)
{
	void **array = *(void ***)LodObjects;
	int n = *(int *)LodCount, i;
	char c[40], v[40], p[40];
	if (!array) return;
	for (i = 0; i < n; i++) {
		void *o = array[i];
		if (!o) { fprintf(LodFile, "%c %d 00000000\n", kind, i); continue; }
		Lod_Float(c, ((LodFloatType)VT(o, LOD_SLOT_COST))(o, NULL));
		Lod_Float(v, ((LodFloatType)VT(o, LOD_SLOT_VALUE))(o, NULL));
		Lod_Float(p, ((LodFloatType)VT(o, LOD_SLOT_POST))(o, NULL));
		fprintf(LodFile, "%c %d %08lx %08lx %d %d %s %s %s\n", kind, i, (DWORD)o, (DWORD)*(void **)o,
			((LodIntType)VT(o, LOD_SLOT_LEVEL))(o, NULL), ((LodIntType)VT(o, LOD_SLOT_COUNT))(o, NULL), c, v, p);
		LodLines++;
	}
}

/* sp: the stack pointer at the patched instruction; at the entry sp[0] is the return address, sp[1] max_cost */
static void __cdecl Lod_Hook(DWORD *sp, int exit)
{
	int frame = Presented + 1;
	char m[40], t[40];
	if (!LodFile || frame < LodFirst || frame > LodLast) return;
	Lod_Float(t, *(float *)LodCost);
	if (!exit) {
		if (frame != LodFrame) { LodFrame = frame; LodCall = 0; }
		else LodCall++;
		Lod_Float(m, *(float *)&sp[1]);
		fprintf(LodFile, "O %d %d %08lx %s %s %d\n", frame, LodCall, sp[0], m, t, *(int *)LodCount);
		Lod_Objects('B');
		LodOpen = 1;
	} else if (LodOpen) {
		Lod_Objects('A');
		fprintf(LodFile, "E %d %d %s %d\n", frame, LodCall, t, *(int *)LodCount);
		LodOpen = 0;
	}
}

static __declspec(naked) void Lod_Entry_Stub(void)
{
	__asm {
		pushfd
		pushad
		sub esp, 108
		fnsave [esp]
		fldcw word ptr [esp]		/* the program's control word (fnsave left the FPU initialized) */
		lea eax, [esp + 108 + 36]	/* the stack pointer at the patched instruction */
		push 0
		push eax
		call Lod_Hook
		add esp, 8
		frstor [esp]
		add esp, 108
		popad
		popfd
		mov eax, LodObjects
		mov eax, [eax]				/* the patched instruction: mov eax, [ObjectArray] */
		jmp dword ptr [LodEntryBack]
	}
}

static __declspec(naked) void Lod_Exit_Stub(void)
{
	__asm {
		pushfd
		pushad
		sub esp, 108
		fnsave [esp]
		fldcw word ptr [esp]
		lea eax, [esp + 108 + 36]
		push 1
		push eax
		call Lod_Hook
		add esp, 8
		frstor [esp]
		add esp, 108
		popad
		popfd
		mov eax, LodObjects
		mov eax, [eax]
		jmp dword ptr [LodExitBack]
	}
}

/* at: mov eax, [ObjectArray] (A1 + the address), else nothing is patched */
static int Lod_Patchable(DWORD at)
{
	MEMORY_BASIC_INFORMATION mi;
	unsigned char *p = (unsigned char *)at;
	if (!VirtualQuery(p, &mi, sizeof(mi)) || mi.State != MEM_COMMIT || (mi.Protect & (PAGE_NOACCESS | PAGE_GUARD))
		|| at + 5 > (DWORD)mi.BaseAddress + mi.RegionSize) return 0;
	return p[0] == 0xA1 && *(DWORD *)(p + 1) == LodObjects;
}

static void Lod_Jump(DWORD at, void *stub)
{
	unsigned char *p = (unsigned char *)at;
	DWORD old;
	VirtualProtect(p, 5, PAGE_EXECUTE_READWRITE, &old);
	p[0] = 0xE9;
	*(DWORD *)(p + 1) = (DWORD)stub - (at + 5);
	VirtualProtect(p, 5, old, &old);
	FlushInstructionCache(GetCurrentProcess(), p, 5);
}

static void Lod_Close(const char *why)
{
	if (!LodFile) return;
	fclose(LodFile);
	LodFile = NULL;
	Log("lodtrace: closed %s at frame %d: %ld object lines\n", why, Presented, LodLines);
}

/* D3D8SHOT_LODTRACE's value, D3D8SHOT_LODTRACE_AT and the file (Init) */
static void Lod_Init(const char *range, const char *dir)
{
	char path[MAX_PATH], at[128];
	if (sscanf(range, "%d-%d", &LodFirst, &LodLast) != 2 || LodFirst < 1 || LodLast < LodFirst) {
		Log("lodtrace: D3D8SHOT_LODTRACE '%s' is not FIRST-LAST: off\n", range);
		return;
	}
	if (!GetEnvironmentVariableA("D3D8SHOT_LODTRACE_AT", at, sizeof(at))
		|| sscanf(at, "%lx,%lx,%lx,%lx,%lx", &LodEntry, &LodExit, &LodObjects, &LodCount, &LodCost) != 5) {
		Log("lodtrace: no D3D8SHOT_LODTRACE_AT=ENTRY,EXIT,OBJECTS,COUNT,COST (detswitches.py sets it under the "
			"virtual clock): off\n");
		return;
	}
	LodEntry = Rebase_Exe(LodEntry);
	LodExit = Rebase_Exe(LodExit);
	LodObjects = Rebase_Exe(LodObjects);
	LodCount = Rebase_Exe(LodCount);
	LodCost = Rebase_Exe(LodCost);
	if (!Lod_Patchable(LodEntry) || !Lod_Patchable(LodExit)) {
		Log("lodtrace: %08lx / %08lx are not mov eax, [%08lx] in this exe: off\n", LodEntry, LodExit, LodObjects);
		return;
	}
	if (!GetEnvironmentVariableA("D3D8SHOT_LODTRACE_FILE", path, sizeof(path))) {
		_snprintf(path, sizeof(path) - 1, "%s\\lodtrace.txt", dir);
		path[sizeof(path) - 1] = 0;
	}
	LodFile = fopen(path, "w");
	if (!LodFile) { Log("lodtrace: %s can't be written: off\n", path); return; }
	setvbuf(LodFile, NULL, _IOFBF, 1 << 18);
	fprintf(LodFile, "# d3d8shot-lodtrace 1 %d %d %08lx %08lx %08lx %08lx %08lx\n", LodFirst, LodLast, LodEntry,
		LodExit, LodObjects, LodCount, LodCost);
	LodEntryBack = LodEntry + 5;
	LodExitBack = LodExit + 5;
	Lod_Jump(LodEntry, Lod_Entry_Stub);
	Lod_Jump(LodExit, Lod_Exit_Stub);
	Log("lodtrace: frames %d-%d to %s (Optimize_LODs %08lx, its Clear %08lx)\n", LodFirst, LodLast, path, LodEntry,
		LodExit);
}

#endif	/* D3D8LOG_ONLY */
#ifdef D3D8LOG_ONLY
/* LogFrame is set every frame, so that the frame's view and projection sets are kept from its start; its draws are
   logged only when asked */
#define LOGGING()	(LogAsked && LogFrame && Presented + 1 == LogFrame)
#else
#define LOGGING()	(LogFrame && Presented + 1 == LogFrame)
#endif

static HRESULT STDMETHODCALLTYPE Hook_Draw_Indexed(void *dev, UINT type, UINT minidx, UINT count, UINT start, UINT prims)
{
	int frame = Presented + 1;
#ifndef D3D8LOG_ONLY
	FPUWATCH_HOOK("DrawIndexedPrimitive");
#endif	/* D3D8LOG_ONLY */
#ifdef D3D8LOG_ONLY
	DrawsSeen++;
#endif
	if (LOGGING()) Log_Draw(dev, 0, type, prims, count, 0);
#ifndef D3D8LOG_ONLY
	if (TraceOn) Trace_Draw(dev, 0, type, prims, count, 0, minidx, NULL, NULL, start);
	if (StableFrames) Stable_Draw(0, type, prims, count);
	if (Dumping(frame)) {
		Shadow *vs, *is;
		UINT head[10], n, i, isz;
		Query_State(dev);
		vs = Find_Shadow(Stream0, 0);
		is = Find_Shadow(Indices, 0);
		isz = (is && is->Index32) ? 4 : 2;
		Open_Dump(frame);
		memcpy(head, "DIP2", 4);
		head[1] = type; head[2] = minidx; head[3] = count; head[4] = start; head[5] = prims;
		head[6] = BaseVertex; head[7] = Stride0; head[8] = Shader; head[9] = isz;
		fwrite(head, sizeof(head), 1, DumpFile);
		Write_Texture(dev, Textures[0]);
		Write_Texture(dev, Textures[1]);
		fwrite(Matrices, sizeof(Matrices), 1, DumpFile);
		for (i = 0; i < sizeof(DumpStates) / sizeof(DumpStates[0]); i++) {
			DWORD v = 0;
			((GetRenderStateType)VT(dev, SLOT_GETRENDERSTATE))(dev, DumpStates[i], &v);
			fwrite(&v, 4, 1, DumpFile);
		}
		for (n = 0; n < 2; n++) {
			for (i = 0; i < sizeof(DumpStageStates) / sizeof(DumpStageStates[0]); i++) {
				DWORD v = 0;
				((GetStageStateType)VT(dev, SLOT_GETSTAGESTATE))(dev, n, DumpStageStates[i], &v);
				fwrite(&v, 4, 1, DumpFile);
			}
		}
		n = type == 4 ? prims * 3 : type == 5 || type == 6 ? prims + 2 : type == 2 ? prims * 2 : prims;
		fwrite(&n, 4, 1, DumpFile);
		for (i = 0; i < n; i++) {
			UINT v = 0, at = (start + i) * isz;
			if (is && is->Data && at + isz <= is->Size) {
				v = isz == 4 ? *(UINT *)(is->Data + at) : *(unsigned short *)(is->Data + at);
			}
			fwrite(&v, 4, 1, DumpFile);
		}
		for (i = 0; i < count; i++) {
			unsigned char zero[256];
			UINT at = (BaseVertex + minidx + i) * Stride0;
			memset(zero, 0, sizeof(zero));
			if (vs && vs->Data && Stride0 <= 256 && at + Stride0 <= vs->Size) fwrite(vs->Data + at, Stride0, 1, DumpFile);
			else fwrite(zero, Stride0 <= 256 ? Stride0 : 256, 1, DumpFile);
		}
		Log_Lights(dev, DumpDraws);
		DumpDraws++;
	} else if (DumpFile) {
		Close_Dump();
	}
#endif	/* D3D8LOG_ONLY */
	return RealDrawIndexed(dev, type, minidx, count, start, prims);
}

static HRESULT STDMETHODCALLTYPE Hook_Draw_Primitive(void *dev, UINT type, UINT start, UINT prims)
{
#ifndef D3D8LOG_ONLY
	FPUWATCH_HOOK("DrawPrimitive");
#endif	/* D3D8LOG_ONLY */
#ifdef D3D8LOG_ONLY
	DrawsSeen++;
#endif
	if (LOGGING()) Log_Draw(dev, 1, type, prims, Prim_Verts(type, prims), 0);
#ifndef D3D8LOG_ONLY
	if (TraceOn) Trace_Draw(dev, 1, type, prims, Prim_Verts(type, prims), 0, start, NULL, NULL, 0);
	if (StableFrames) Stable_Draw(1, type, prims, Prim_Verts(type, prims));
	if (Dumping(Presented + 1)) { Open_Dump(Presented + 1); DumpOther++; }
#endif	/* D3D8LOG_ONLY */
	return RealDrawPrimitive(dev, type, start, prims);
}

static HRESULT STDMETHODCALLTYPE Hook_Draw_Primitive_UP(void *dev, UINT type, UINT prims, const void *data, UINT stride)
{
#ifndef D3D8LOG_ONLY
	FPUWATCH_HOOK("DrawPrimitiveUP");
#endif	/* D3D8LOG_ONLY */
#ifdef D3D8LOG_ONLY
	DrawsSeen++;
#endif
	if (LOGGING()) Log_Draw(dev, 2, type, prims, Prim_Verts(type, prims), stride);
#ifndef D3D8LOG_ONLY
	if (TraceOn) Trace_Draw(dev, 2, type, prims, Prim_Verts(type, prims), stride, 0, data, NULL, 0);
	if (StableFrames) Stable_Draw(2, type, prims, Prim_Verts(type, prims));
	if (Dumping(Presented + 1)) { Open_Dump(Presented + 1); DumpOther++; }
#endif	/* D3D8LOG_ONLY */
	return RealDrawPrimitiveUP(dev, type, prims, data, stride);
}

static HRESULT STDMETHODCALLTYPE Hook_Draw_Indexed_UP(void *dev, UINT type, UINT minidx, UINT count, UINT prims,
	const void *idx, UINT fmt, const void *data, UINT stride)
{
#ifndef D3D8LOG_ONLY
	FPUWATCH_HOOK("DrawIndexedPrimitiveUP");
#endif	/* D3D8LOG_ONLY */
#ifdef D3D8LOG_ONLY
	DrawsSeen++;
#endif
	if (LOGGING()) Log_Draw(dev, 3, type, prims, count, stride);
#ifndef D3D8LOG_ONLY
	if (TraceOn) Trace_Draw(dev, 3, type, prims, count, stride, minidx, data, idx, fmt);
	if (StableFrames) Stable_Draw(3, type, prims, count);
	if (Dumping(Presented + 1)) { Open_Dump(Presented + 1); DumpOther++; }
#endif	/* D3D8LOG_ONLY */
	return RealDrawIndexedUP(dev, type, minidx, count, prims, idx, fmt, data, stride);
}

#define HOOK(dev, slot, real, type, hook) \
	if (VT(dev, slot) != (void *)(hook)) { real = (type)VT(dev, slot); Patch(&VT(dev, slot), (void *)(hook)); }

/* The textures' lives (draw log, 2026-11-26, CS8: test-plan SP-05 / B-12): every IDirect3DDevice8::CreateTexture
   since the device's creation and every texture's last Release (the texture's own vtable slot 2 returning 0), counted
   per kind (size, levels, format, usage, pool); each draw log's "texture_life" holds the counts so far, so a leak is
   the difference of two shots' created - released, a texture a client never gives back */
#define SLOT_CREATETEXTURE		20
typedef HRESULT (STDMETHODCALLTYPE *CreateTextureType)(void *, UINT, UINT, UINT, DWORD, UINT, UINT, void **);
static CreateTextureType	RealCreateTexture;
typedef struct { UINT W, H, Levels, Format, Pool; DWORD Usage; int Created, Released; } TexKind;
#define TEXKINDS	256
static TexKind			TexKinds[TEXKINDS];
static int				TexKindCount = 0, TexKindLost = 0;
typedef struct { void *Obj; int Kind, Serial; } TexLive;	/* open addressing on the texture pointer; Kind -1: a tombstone;
														   Serial: its CreateTexture's number (1 the first) */
#define TEXLIVES	32768
static TexLive			TexLives[TEXLIVES];
static int				TexCreated = 0, TexReleased = 0, TexUntracked = 0;
typedef struct { void **Vtbl; ReleaseType Release; } TexVtbl;
static TexVtbl			TexVtbls[8];
static int				TexVtblCount = 0;

static int Tex_Kind(UINT w, UINT h, UINT levels, DWORD usage, UINT format, UINT pool)
{
	int i;
	for (i = 0; i < TexKindCount; i++) {
		TexKind *k = &TexKinds[i];
		if (k->W == w && k->H == h && k->Levels == levels && k->Usage == usage && k->Format == format && k->Pool == pool) return i;
	}
	if (TexKindCount >= TEXKINDS) { TexKindLost++; return -1; }
	TexKinds[TexKindCount].W = w; TexKinds[TexKindCount].H = h; TexKinds[TexKindCount].Levels = levels;
	TexKinds[TexKindCount].Usage = usage; TexKinds[TexKindCount].Format = format; TexKinds[TexKindCount].Pool = pool;
	TexKinds[TexKindCount].Created = TexKinds[TexKindCount].Released = 0;
	return TexKindCount++;
}

static TexLive *Tex_Find(void *obj, int add)
{
	UINT h = (UINT)(((size_t)obj >> 4) * 2654435761u) & (TEXLIVES - 1), n;
	TexLive *free_slot = NULL;
	for (n = 0; n < TEXLIVES; n++, h = (h + 1) & (TEXLIVES - 1)) {
		TexLive *e = &TexLives[h];
		if (e->Obj == obj && e->Kind >= 0) return e;
		if (e->Obj && e->Kind < 0) { if (!free_slot) free_slot = e; continue; }	/* a tombstone */
		if (!e->Obj) { if (!free_slot) free_slot = e; break; }
	}
	if (!add || !free_slot) return NULL;
	free_slot->Obj = obj;
	free_slot->Kind = 0;
	free_slot->Serial = 0;
	return free_slot;
}

/* a texture's identity the same in every run: its creation serial (the CreateTexture hook's count; the program
   creates every texture on its main thread, in an order the frames fix). A texture made before the hook (none in
   the client: the hook is on from the first Present) keeps its pointer */
static UINT Tex_Serial(void *tex)
{
	TexLive *e;
	if (!tex) return 0;
	e = Tex_Find(tex, 0);
	return e && e->Serial ? 0x80000000u | (UINT)e->Serial : (UINT)tex;
}

static ULONG STDMETHODCALLTYPE Hook_Tex_Release(void *tex)
{
	ReleaseType real = NULL;
	ULONG n;
	int i;
	for (i = 0; i < TexVtblCount; i++) if (TexVtbls[i].Vtbl == *(void ***)tex) { real = TexVtbls[i].Release; break; }
	if (!real) return 0;		/* cannot happen: only a vtable it saved points here */
	n = real(tex);
	if (n == 0) {
		TexLive *e = Tex_Find(tex, 0);
		if (e) {
			if (e->Kind >= 1) TexKinds[e->Kind - 1].Released++;
			TexReleased++;
			e->Kind = -1;
#ifndef D3D8LOG_ONLY
			if (TexLog) {
				EnterCriticalSection(&LogLock);
				fprintf(TexLog, "%d released obj %08lX serial %d\n", Presented, (DWORD)tex, e->Serial);
				fflush(TexLog);
				LeaveCriticalSection(&LogLock);
			}
#endif	/* D3D8LOG_ONLY */
		}
	}
	return n;
}

/* D3D8SHOT_TEXLOG=1: every CreateTexture to texlog.txt (determinism census, builder clock2): the Present count, the
   thread (main: the device's creator), the size, levels, format, the kind's index, the object and its serial (the
   draws-stable signature's identity), and the client's return addresses (the call's and the first five words on the
   stack that look like returns into the program's image: a scan); and each texture's last Release ('N released obj
   P serial S') */
static FILE *			TexLog = NULL;
static DWORD			TexMainTid = 0;
static DWORD			ImageLo = 0, ImageHi = 0;

#ifndef D3D8LOG_ONLY
static int Looks_Like_Image_Return(DWORD a)
{
	unsigned char *b = (unsigned char *)a;
	if (a < ImageLo + 6 || a >= ImageHi) return 0;
	if (b[-5] == 0xE8) return 1;									/* call rel32 */
	if (b[-6] == 0xFF && (b[-5] & 0x38) == 0x10) return 1;		/* call [disp32] / [reg+disp32] */
	if (b[-3] == 0xFF && (b[-2] & 0x38) == 0x10) return 1;		/* call [reg+disp8] */
	if (b[-2] == 0xFF && (b[-1] & 0x38) == 0x10) return 1;		/* call reg / [reg] */
	return 0;
}

static DWORD Stack_Top(void)
{
	DWORD top;
	__asm {
		mov eax, fs:[4]
		mov top, eax
	}
	return top;
}

static void Image_Bounds(void)
{
	IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)GetModuleHandleA(NULL);
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)((char *)dos + dos->e_lfanew);
	ImageLo = (DWORD)dos;
	ImageHi = ImageLo + nt->OptionalHeader.SizeOfImage;
}

/* D3D8SHOT_STACK_AT: one SetTransform(WORLD) of the logged frame. frame_ra: the hook's return address slot */
static void StackAt_Set(const float *m, DWORD *frame_ra)
{
	StackSet *s = &StackSets[StackSetNext];
	DWORD *p = frame_ra;
	DWORD top = Stack_Top();
	if (!ImageLo) Image_Bounds();
	s->Draw = LogDrawCount;
	memcpy(s->M, m, sizeof(s->M));
	for (s->Count = 0; s->Count < STACKAT_FRAMES && (DWORD)(p + 1) <= top && p < frame_ra + 2048; p++) {
		DWORD a = *p;
		if (p != frame_ra && !Looks_Like_Image_Return(a)) continue;
		s->Addr[s->Count] = a;
		s->Off[s->Count] = (DWORD)((p - frame_ra) * 4);
		s->Target[s->Count] = 0;
		if (a >= ImageLo + 6 && a < ImageHi && ((unsigned char *)a)[-5] == 0xE8) s->Target[s->Count] = a + *(DWORD *)(a - 4);
		s->Count++;
	}
	StackSetNext = (StackSetNext + 1) % STACKAT_SETS;
	if (StackSetCount < STACKAT_SETS) StackSetCount++;
}

/* at a draw, after Query_State (Matrices[0]: the draw's world as the device holds it) */
static void StackAt_Log(int frame, int draw)
{
	int i, j, n, shown = 0, since = 0;
	for (i = 0; i < StackWantCount; i++) if (StackWants[i].Frame == frame && StackWants[i].Draw == draw) break;
	if (i == StackWantCount) return;
	for (n = 0; n < StackSetCount; n++) {
		if (StackSets[(StackSetNext - 1 - n + 2 * STACKAT_SETS) % STACKAT_SETS].Draw == draw) since++;
	}
	if (!since) since = StackSetCount ? 1 : 0;
	Log("stackat frame %d draw %d: %d world set(s) shown%s\n", frame, draw, since,
		since ? "" : " (none in this frame up to the draw)");
	for (n = since - 1; n >= 0; n--, shown++) {
		StackSet *s = &StackSets[(StackSetNext - 1 - n + 2 * STACKAT_SETS) % STACKAT_SETS];
		char line[1024];
		int len = 0;
		for (j = 0; j < s->Count && len < (int)sizeof(line) - 40; j++) {
			len += sprintf(line + len, " %08lX+%lX", s->Addr[j], s->Off[j]);
			if (s->Target[j]) len += sprintf(line + len, ">%08lX", s->Target[j]);
			else len += sprintf(line + len, ">?");
		}
		line[len] = 0;
		Log("stackat frame %d draw %d set %d (after draw %d, %s the draw's world):%s\n", frame, draw, shown, s->Draw - 1,
			memcmp(s->M, Matrices[0], sizeof(s->M)) ? "NOT" : "is", line);
	}
}

static void Tex_Log(DWORD *frame_ra, UINT w, UINT h, UINT levels, UINT format, UINT pool, int kind, void *obj, int serial)
{
	DWORD found[6];
	int n = 0, i;
	DWORD *p = frame_ra;
	DWORD top = Stack_Top();
	if (!ImageLo) Image_Bounds();
	found[n++] = *p;
	for (p = p + 1; n < 6 && (DWORD)(p + 1) <= top && p < frame_ra + 400; p++) {
		if (*p != found[n - 1] && Looks_Like_Image_Return(*p)) found[n++] = *p;
	}
	EnterCriticalSection(&LogLock);
	fprintf(TexLog, "%d %s %ux%u L%u fmt %u pool %u kind %d obj %08lX serial %d", Presented,
		GetCurrentThreadId() == TexMainTid ? "main" : "other", w, h, levels, format, pool, kind + 1, (DWORD)obj, serial);
	for (i = 0; i < n; i++) fprintf(TexLog, " %08lX", found[i]);
	fprintf(TexLog, "\n");
	fflush(TexLog);
	LeaveCriticalSection(&LogLock);
}

#endif	/* D3D8LOG_ONLY */
static HRESULT STDMETHODCALLTYPE Hook_Create_Texture(void *dev, UINT w, UINT h, UINT levels, DWORD usage, UINT format,
	UINT pool, void **tex)
{
	HRESULT hr;
#ifndef D3D8LOG_ONLY
	FPUWATCH_HOOK("CreateTexture");
#endif	/* D3D8LOG_ONLY */
	hr = RealCreateTexture(dev, w, h, levels, usage, format, pool, tex);
	if (SUCCEEDED(hr) && tex && *tex) {
		void **vtbl = *(void ***)*tex;
		int i, kind = Tex_Kind(w, h, levels, usage, format, pool);
		TexLive *e;
		for (i = 0; i < TexVtblCount; i++) if (TexVtbls[i].Vtbl == vtbl) break;
		if (i == TexVtblCount && TexVtblCount < 8 && vtbl[SLOT_RELEASE] != (void *)Hook_Tex_Release) {
			TexVtbls[TexVtblCount].Vtbl = vtbl;
			TexVtbls[TexVtblCount].Release = (ReleaseType)vtbl[SLOT_RELEASE];
			TexVtblCount++;
			Patch(&vtbl[SLOT_RELEASE], (void *)Hook_Tex_Release);
		}
#ifndef D3D8LOG_ONLY
		if (TraceFile) Trace_Forget(*tex);
#endif	/* D3D8LOG_ONLY */
		e = Tex_Find(*tex, 1);
		TexCreated++;
		if (e) {
			e->Kind = kind + 1;		/* 0: no kind (the table was full) */
			e->Serial = TexCreated;
		}
		else TexUntracked++;
		if (kind >= 0) TexKinds[kind].Created++;
#ifndef D3D8LOG_ONLY
		if (TexLog) Tex_Log((DWORD *)&dev - 1, w, h, levels, format, pool, kind, *tex, TexCreated);
#endif	/* D3D8LOG_ONLY */
	}
	return hr;
}

/* the draw log's "texture_life" and its d3d8shot.log line: the counts since the device's creation */
static void Tex_Life(Buf *b, int frame)
{
	int i;
	Buf_Add(b, "\"texture_life\":{\"created\":%d,\"released\":%d,\"live\":%d,\"untracked\":%d,\"kinds_lost\":%d,\"kinds\":[",
		TexCreated, TexReleased, TexCreated - TexReleased, TexUntracked, TexKindLost);
	for (i = 0; i < TexKindCount; i++) {
		TexKind *k = &TexKinds[i];
		Buf_Add(b, "%s\n{\"w\":%u,\"h\":%u,\"levels\":%u,\"format\":%u,\"usage\":%lu,\"pool\":%u,\"created\":%d,\"released\":%d}",
			i ? "," : "", k->W, k->H, k->Levels, k->Format, k->Usage, k->Pool, k->Created, k->Released);
	}
	Buf_Add(b, "]},\n");
	Log("frame %d: textures created %d, released %d, live %d (%d kinds)\n", frame, TexCreated, TexReleased,
		TexCreated - TexReleased, TexKindCount);
}

#ifndef D3D8LOG_ONLY
static void Hook_Dump(void *dev)
{
	HOOK(dev, SLOT_SETTRANSFORM, RealSetTransform, SetTransformType, Hook_Set_Transform);
	HOOK(dev, SLOT_SETTEXTURE, RealSetTexture, SetTextureType, Hook_Set_Texture);
	HOOK(dev, SLOT_DRAWPRIMITIVE, RealDrawPrimitive, DrawPrimitiveType, Hook_Draw_Primitive);
	HOOK(dev, SLOT_DRAWINDEXED, RealDrawIndexed, DrawIndexedType, Hook_Draw_Indexed);
	HOOK(dev, SLOT_DRAWPRIMITIVEUP, RealDrawPrimitiveUP, DrawPrimitiveUPType, Hook_Draw_Primitive_UP);
	HOOK(dev, SLOT_DRAWINDEXEDUP, RealDrawIndexedUP, DrawIndexedUPType, Hook_Draw_Indexed_UP);
	HOOK(dev, SLOT_SETVERTEXSHADER, RealSetVertexShader, SetVertexShaderType, Hook_Set_Vertex_Shader);
	HOOK(dev, SLOT_SETSTREAMSOURCE, RealSetStreamSource, SetStreamSourceType, Hook_Set_Stream_Source);
	HOOK(dev, SLOT_SETINDICES, RealSetIndices, SetIndicesType, Hook_Set_Indices);
	HOOK(dev, SLOT_CREATEVB, RealCreateVB, CreateBufferType, Hook_Create_VB);
	HOOK(dev, SLOT_CREATEIB, RealCreateIB, CreateBufferType, Hook_Create_IB);
	if (!Presented) Log("draw dump hooks installed (%d frames)\n", DumpCount);
}

#endif	/* D3D8LOG_ONLY */
/* the draw log's hooks (D3D8SHOT_DRAWLOG): the draw calls and SetTransform, no buffer shadows */
static void Hook_Draw_Log(void *dev)
{
	HOOK(dev, SLOT_SETTRANSFORM, RealSetTransform, SetTransformType, Hook_Set_Transform);
	HOOK(dev, SLOT_DRAWPRIMITIVE, RealDrawPrimitive, DrawPrimitiveType, Hook_Draw_Primitive);
	HOOK(dev, SLOT_DRAWINDEXED, RealDrawIndexed, DrawIndexedType, Hook_Draw_Indexed);
	HOOK(dev, SLOT_DRAWPRIMITIVEUP, RealDrawPrimitiveUP, DrawPrimitiveUPType, Hook_Draw_Primitive_UP);
	HOOK(dev, SLOT_DRAWINDEXEDUP, RealDrawIndexedUP, DrawIndexedUPType, Hook_Draw_Indexed_UP);
	HOOK(dev, SLOT_CREATETEXTURE, RealCreateTexture, CreateTextureType, Hook_Create_Texture);
}

static void Log(const char *format, ...)
{
	va_list va;
	if (!LogFile) return;
	EnterCriticalSection(&LogLock);
	if (!LogFile) {				/* closed at detach while this thread waited for the lock */
		LeaveCriticalSection(&LogLock);
		return;
	}
	fprintf(LogFile, "%10lu ", GetTickCount());
	va_start(va, format);
	vfprintf(LogFile, format, va);
	va_end(va);
	fflush(LogFile);
#ifndef D3D8LOG_ONLY
	if (StampFile) {
		int kind = Detclock_Thread_Kind();
		if (kind && kind != 'm') fprintf(StampFile, "%10lu @%d/%c ", GetTickCount(), Presented + 1, kind);
		else fprintf(StampFile, "%10lu @%d ", GetTickCount(), Presented + 1);
		va_start(va, format);
		vfprintf(StampFile, format, va);
		va_end(va);
		fflush(StampFile);
	}
#endif	/* D3D8LOG_ONLY */
	LeaveCriticalSection(&LogLock);
}

#ifndef D3D8LOG_ONLY
/* The D3D8Shot_Event export (the header): a client's 'load: ' / 'write: ' line into this log, with Log()'s lock and
   frame stamps. Exported by name (run_reference.py's .def). */
#define EVENT_MAX 1024
void __cdecl D3D8Shot_Event(const char *line)
{
	static const char *const prefixes[] = {"load: ", "write: "};
	char buf[EVENT_MAX + 1];
	size_t n, i;
	int known = 0, cut = 0;
	if (!LogFile) return;
	if (!line) {
		Log("D3D8Shot_Event: refused (NULL line)\n");
		return;
	}
	for (i = 0; i < sizeof(prefixes) / sizeof(prefixes[0]); i++)
		if (!strncmp(line, prefixes[i], strlen(prefixes[i]))) known = 1;
	/* the line's own length without its trailing CR/LF decides the cut, so a full-length line ending in a newline is
	   not marked truncated, and an inner newline at the cut becomes a space like any other */
	n = strlen(line);
	while (n && (line[n - 1] == '\r' || line[n - 1] == '\n')) n--;
	if (n > EVENT_MAX) {
		n = EVENT_MAX;
		cut = 1;
	}
	memcpy(buf, line, n);
	buf[n] = 0;
	for (i = 0; i < n; i++) if (buf[i] == '\r' || buf[i] == '\n') buf[i] = ' ';	/* one event, one log line */
	if (!known) {
		if (n > 40) strcpy(buf + 40, "...");
		Log("D3D8Shot_Event: refused (not 'load: ' or 'write: '): \"%s\"\n", buf);
		return;
	}
	Log("%s%s\n", buf, cut ? " (truncated)" : "");
}

/* The state log (the D3D8Shot_State export; docs/client-contract.md C-STA-1, C-STA-2, C-STA-4; the header has the
   rules). Which frame a call may write is decided at the frame point before it (State_Frame_Point, main thread):
   StateFrame is that frame or 0, StateMs its "ms". A call for any other frame reads two ints and returns: no lock,
   no allocation, no look at the text.
   The ordering, so a line of frame N carries N's ms and is written before frame point N publishes N (FrameMap[0],
   C-HLD-8): StateFrame and StateMs change only under StateLock, and only on the main thread. Frame point N begins
   (State_Frame_Begin, first in Hook_Present, before Presented++ and the frame map) by setting StateFrame to 0 under
   the lock: a call that holds the lock finishes its line first, and no call gets one after. The point ends
   (State_Frame_Point) by setting N + 1's StateMs and StateFrame under the lock. A call takes the lock, reads the
   frame (Presented + 1) again, and writes only if it is still the frame it was called in and equals StateFrame; it
   copies StateMs there and writes the whole line before it lets go. So the unlocked fast path may only be wrong
   towards locking needlessly or returning for a frame whose point has begun, never towards a wrong line.
   Nothing here writes d3d8shot.log or the stamps file: wait-quiet counts
   every line of them as activity (C-EVT-1). Refusals go to state_diag.txt, opened at the first one. */
#define STATE_MAX		16384		/* the client's object, at most, from its '{' to its NUL */
#define STATE_SHOTS		512			/* queued shot frames not yet passed (QUEUE_MAX) */
#define STATE_NOTES		200			/* state_diag.txt lines, at most, before the count at detach */
static CRITICAL_SECTION	StateLock;
static volatile int		StateReady = 0;		/* Init has run and detach has not: StateLock is usable */
static FILE *			StateFile = NULL;	/* <D3D8SHOT_DIR>\state.jsonl, opened at the first accepted call, kept */
static int				StateOpenFailed = 0;
static FILE *			StateDiag = NULL;	/* <D3D8SHOT_DIR>\state_diag.txt, opened at the first refusal, kept */
static int				StateNotes = 0;
static int				StateDiagFailed = 0;	/* state_diag.txt could not be opened: not tried again */
static int				StateReporterSeen = 0;	/* the audio reporter looked for, at the first line written */
static int				StateFirst = 0, StateLast = 0;	/* ENB_STATE_LOG=A-B; 0: no range */
static int				StateShots[STATE_SHOTS];		/* the queue's 's F NAME' frames, F not yet drawn */
static int				StateShotCount = 0, StateShotsFull = 0;
static volatile int		StateFrame = 0;		/* the frame being drawn, when its call is to be written; else 0 */
static volatile unsigned long StateMs = 0;	/* its "ms": the virtual clock after the previous frame point's step */
static int				StateReal = 0;		/* the clock layer is off: "ms" is the real ms since activation (State_Real_Ms) */
static DWORD			StateBase = 0;		/* timeGetTime() at activation (State_Init) */
static DWORD (WINAPI *StateTime)(void) = NULL;	/* timeGetTime, by GetProcAddress (GetTickCount if winmm is missing) */
static int				StateDone = 0;		/* the last frame a line was written for */
static long				StateLines = 0, StateRefused = 0, StateRepeats = 0, StateVelBad = 0;
static int				StateVelKnown = 0;	/* the last line written had a ship: its pos and ms below (StateLock) */
static unsigned long	StateVelMs = 0;
static DWORD			StateVelPos[3];

/* a line of state_diag.txt; StateLock held. always: one of the notes a comparison reads (contract O-STA-5: a faulting
   read, a late audio item, no audio reporter), written past the STATE_NOTES cap and not counted against it */
static void State_Note_Va(int always, const char *format, va_list va)
{
	char path[MAX_PATH];
	if (!always && StateNotes > STATE_NOTES) return;
	if (!StateDiag) {
		if (StateDiagFailed) return;
		_snprintf(path, sizeof(path) - 1, "%s\\state_diag.txt", Dir);
		path[sizeof(path) - 1] = 0;
		if (!(StateDiag = fopen(path, "w"))) {
			StateDiagFailed = 1;
			return;
		}
	}
	if (!always && StateNotes++ == STATE_NOTES) {
		fprintf(StateDiag, "%10lu (no more lines; the counts at detach)\n", GetTickCount());
	} else {
		fprintf(StateDiag, "%10lu frame %d: ", GetTickCount(), Presented + 1);
		vfprintf(StateDiag, format, va);
	}
	fflush(StateDiag);
}

static void State_Note(const char *format, ...)
{
	va_list va;
	va_start(va, format);
	State_Note_Va(0, format, va);
	va_end(va);
}

static void State_Note_Always(const char *format, ...)
{
	va_list va;
	va_start(va, format);
	State_Note_Va(1, format, va);
	va_end(va);
}

/* the queue's shot 's FRAME NAME' (Schedule_Read, main thread): its frame gets a state line when the call comes */
static void State_Shot(int frame)
{
	int i;
	if (!StateReady || frame <= Presented) return;		/* drawn already, or this one: not ahead of time */
	for (i = 0; i < StateShotCount; i++) if (StateShots[i] == frame) return;
	if (StateShotCount < STATE_SHOTS) {
		StateShots[StateShotCount++] = frame;
	} else if (!StateShotsFull) {
		StateShotsFull = 1;
		EnterCriticalSection(&StateLock);
		if (StateReady)		/* detach may have closed the files while this waited */
			State_Note("D3D8Shot_State: %d queued shot frames pending; frame %d and later ones get no state line "
				"unless ENB_STATE_LOG has them\n", STATE_SHOTS, frame);
		LeaveCriticalSection(&StateLock);
	}
}

static int State_Wanted(int frame)
{
	int i;
	if (StateFirst && frame >= StateFirst && frame <= StateLast) return 1;
	for (i = 0; i < FrameCount; i++) if (Frames[i] == frame) return 1;		/* D3D8SHOT_FRAMES */
	for (i = 0; i < StateShotCount; i++) if (StateShots[i] == frame) return 1;
	return 0;
}

/* the start of the frame point (Hook_Present, before Frame_Present's Presented++ and the frame map's write), main
   thread: no call writes a line from here until State_Frame_Point decides the next frame */
static void State_Frame_Begin(void)
{
	if (!StateReady) return;
	EnterCriticalSection(&StateLock);
	StateFrame = 0;
	LeaveCriticalSection(&StateLock);
}

/* The real-clock state log (harness-only, not a contract claim until 1.6): with the clock layer off, "ms" is the real
   ms since activation from timeGetTime(), the clock the client reads (frame 1 is 0), and state_clock.json beside
   state.jsonl holds both clocks at activation. With the layer on none of this runs. */
static unsigned long State_Real_Ms(void)
{
	return (unsigned long)(StateTime() - StateBase);		/* DWORD arithmetic: wraps like the clock */
}

/* state_clock.json: {"timeGetTime":N,"wall":"YYYY-MM-DD HH:MM:SS.mmm"} (local time), written once at activation.
   GetSystemTimePreciseAsFileTime by GetProcAddress (Windows 8 and later), else GetSystemTimeAsFileTime. */
static void State_Clock_File(DWORD tgt)
{
	typedef void (WINAPI *FileTimeFn)(LPFILETIME);
	FileTimeFn fn = NULL;
	HMODULE k32 = GetModuleHandleA("kernel32.dll");
	FILETIME ft, lt;
	SYSTEMTIME st;
	char path[MAX_PATH];
	FILE *f;
	if (k32) fn = (FileTimeFn)GetProcAddress(k32, "GetSystemTimePreciseAsFileTime");
	if (!fn) fn = GetSystemTimeAsFileTime;
	fn(&ft);
	if (!FileTimeToLocalFileTime(&ft, &lt) || !FileTimeToSystemTime(&lt, &st)) {
		State_Note("D3D8Shot_State: state_clock.json: the wall clock could not be converted: no side file\n");
		return;
	}
	_snprintf(path, sizeof(path) - 1, "%s\\state_clock.json", Dir);
	path[sizeof(path) - 1] = 0;
	if (!(f = fopen(path, "wb"))) {
		State_Note("D3D8Shot_State: cannot open %s (%d): no side file\n", path, errno);
		return;
	}
	fprintf(f, "{\"timeGetTime\":%lu,\"wall\":\"%04u-%02u-%02u %02u:%02u:%02u.%03u\"}\n", (unsigned long)tgt,
		(unsigned)st.wYear, (unsigned)st.wMonth, (unsigned)st.wDay, (unsigned)st.wHour, (unsigned)st.wMinute,
		(unsigned)st.wSecond, (unsigned)st.wMilliseconds);
	fclose(f);
}

/* at the end of the frame point (Hook_Present, after the queue is read: C-FRM-3 (e)), main thread: whether the next
   frame's call is written, with the ms the clock step left (detclock.c records it at the step, under its lock) */
static void State_Frame_Point(void)
{
	int i, j, next = Presented + 1;
	if (!StateReady) return;
	for (i = j = 0; i < StateShotCount; i++) if (StateShots[i] >= next) StateShots[j++] = StateShots[i];
	StateShotCount = j;
	if (j < STATE_SHOTS) StateShotsFull = 0;
	EnterCriticalSection(&StateLock);
	if (StateReady) {
		if (StateReal) {
			StateMs = State_Real_Ms();
		} else {
			StateMs = Detclock_Step_Ms();
		}
		StateFrame = State_Wanted(next) ? next : 0;
	}
	LeaveCriticalSection(&StateLock);
}

/* Init: ENB_STATE_LOG, the lock, and frame 1's decision (its ms: the clock at activation, 0) */
static void State_Init(void)
{
	char v[64];
	DWORD got;
	int a = 0, b = 0;
	static int done = 0;
	if (done) return;
	done = 1;
	InitializeCriticalSection(&StateLock);
	got = GetEnvironmentVariableA("ENB_STATE_LOG", v, sizeof(v));
	if (got >= sizeof(v)) {		/* too long: the buffer holds nothing usable; not parsed */
		State_Note("D3D8Shot_State: ENB_STATE_LOG is %lu characters, more than %u: no range\n", (unsigned long)got,
			(unsigned)sizeof(v) - 1);
	} else if (got && v[0]) {
		char tail = 0;
		if (sscanf(v, "%d-%d%c", &a, &b, &tail) == 2 && a >= 1 && b >= a) {
			StateFirst = a;
			StateLast = b;
		} else {
			State_Note("D3D8Shot_State: ENB_STATE_LOG '%s' is not A-B (1 <= A <= B): no range\n", v);
		}
	}
	StateMs = 0;
	if (Detclock_Mode() == 0) {		/* the clock layer is off: the real clock (a live run) */
		HMODULE mm = GetModuleHandleA("winmm.dll");
		if (!mm) mm = LoadLibraryA("winmm.dll");
		StateTime = mm ? (DWORD (WINAPI *)(void))GetProcAddress(mm, "timeGetTime") : NULL;
		if (!StateTime) {
			StateTime = GetTickCount;
			State_Note("D3D8Shot_State: no timeGetTime: \"ms\" from GetTickCount\n");
		}
		StateReal = 1;
		StateBase = StateTime();
		if (StateFirst) State_Clock_File(StateBase);
	}
	StateFrame = State_Wanted(1) ? 1 : 0;
	StateReady = 1;
}

/* DLL_PROCESS_DETACH: the counts to state_diag.txt when it exists, both files closed under the lock */
static void State_Close(void)
{
	if (!StateReady) return;
	EnterCriticalSection(&StateLock);
	StateFrame = 0;
	Sh_Close_Note();		/* the hook's counts and the late audio items' total (opens state_diag.txt for those) */
	StateReady = 0;
	if (StateDiag) {
		fprintf(StateDiag, "%10lu detach: %ld lines written, %ld calls refused, %ld second calls in a frame refused, "
			"%ld ships whose vel was written as passed\n", GetTickCount(), StateLines, StateRefused, StateRepeats,
			StateVelBad);
		fclose(StateDiag);
		StateDiag = NULL;
	}
	if (StateFile) {
		fclose(StateFile);
		StateFile = NULL;
	}
	LeaveCriticalSection(&StateLock);
}

/* The ship's vel (C-STA-1 "ship.vel"), the proxy's own for every writer, the program's and the retail state hook's
   alike: what the caller passed is overwritten, so the arithmetic is one. vel = (pos - the previous line's pos) /
   (the line's ms - the previous line's ms), per axis, of the lines written (not every frame: a frame with no line is
   not seen); "00000000" (0) on the first line, on the first line after a null, absent or malformed "ship", when
   the ms stood, when either position is not finite, when the ms went back or on by 2^24 or more (not exact as a
   float), when a result is not finite, and for a component whose exponent bits are 0 (+-0 or a subnormal: flushed,
   as a native client under FTZ / DAZ would). The correctly rounded binary32 results whatever the caller's x87
   state: 53-bit precision, round to nearest even, every exception masked, the difference stored as binary32 and
   the quotient as a double, each rounded once to binary32 (53 >= 2 * 24 + 2: a portable client's arithmetic), the
   caller's whole x87 state saved and restored around them. StateLock held; the ship found by a
   bounded scan of the text, [b, e) the object '{' .. '}': nothing allocated, nothing read past e. */

static const char *Js_Ws(const char *p, const char *e)
{
	while (p < e && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) p++;
	return p;
}

/* past one JSON value at p (a string, an object or array with what it holds, or a scalar), or NULL if it is not
   whole before e */
static const char *Js_Skip(const char *p, const char *e)
{
	int depth = 0;
	if (p >= e) return NULL;
	if (*p == '"') {
		for (p++; p < e; p++) {
			if (*p == '\\') p++;
			else if (*p == '"') return p + 1;
		}
		return NULL;
	}
	if (*p != '{' && *p != '[') {
		const char *q = p;
		while (q < e && *q != ',' && *q != '}' && *q != ']' && *q != ' ' && *q != '\t' && *q != '\r' && *q != '\n')
			q++;
		return q > p ? q : NULL;
	}
	while (p < e) {
		if (*p == '"') {
			if (!(p = Js_Skip(p, e))) return NULL;
			continue;
		}
		if (*p == '{' || *p == '[') depth++;
		else if (*p == '}' || *p == ']') {
			if (--depth == 0) return p + 1;
		}
		p++;
	}
	return NULL;
}

/* the value of the member KEY of the object at obj ('{'), or NULL: obj not an object, KEY not there, or the object
   not well formed. Keys are matched as written: an escaped spelling of KEY ("ship") is not KEY */
static const char *Js_Member(const char *obj, const char *e, const char *key)
{
	const char *p, *k, *q;
	size_t n = strlen(key);
	if (!obj || obj >= e || *obj != '{') return NULL;
	p = Js_Ws(obj + 1, e);
	if (p < e && *p == '}') return NULL;
	while (p < e && *p == '"') {
		k = p + 1;
		if (!(q = Js_Skip(p, e))) return NULL;
		p = Js_Ws(q, e);
		if (p >= e || *p != ':') return NULL;
		p = Js_Ws(p + 1, e);
		if ((size_t)(q - 1 - k) == n && !memcmp(k, key, n)) return p;
		if (!(p = Js_Skip(p, e))) return NULL;
		p = Js_Ws(p, e);
		if (p >= e || *p != ',') return NULL;
		p = Js_Ws(p + 1, e);
	}
	return NULL;
}

/* [p] an array of three floats as C-DRW-3 hex bits ("%08lx", either case): their bits, and where each one's eight
   digits start (at NULL: not wanted); 0 if it is not that */
static int Js_Hex3(const char *p, const char *e, DWORD *bits, const char **at)
{
	int i, d;
	if (!p || p >= e || *p != '[') return 0;
	p++;
	for (i = 0; i < 3; i++) {
		p = Js_Ws(p, e);
		if (i) {
			if (p >= e || *p != ',') return 0;
			p = Js_Ws(p + 1, e);
		}
		if (e - p < 10 || *p != '"' || p[9] != '"') return 0;
		if (at) at[i] = p + 1;
		p++;
		bits[i] = 0;
		for (d = 0; d < 8; d++, p++) {
			int c = *p, v;
			if (c >= '0' && c <= '9') v = c - '0';
			else if (c >= 'a' && c <= 'f') v = c - 'a' + 10;
			else if (c >= 'A' && c <= 'F') v = c - 'A' + 10;
			else return 0;
			bits[i] = (bits[i] << 4) | (DWORD)v;
		}
		p++;
	}
	p = Js_Ws(p, e);
	return p < e && *p == ']';
}

static int State_Finite(DWORD bits) { return (bits & 0x7F800000) != 0x7F800000; }

/* this line's vel from the last line's pos and ms; pos and ms then become the last line's. StateLock held */
static void State_Vel(const DWORD *pos, unsigned long ms, DWORD *vel)
{
	unsigned char fpu[108];
	WORD cw;
	unsigned long dt = ms - StateVelMs;
	int k, finite = 1;
	float out;
	double d;
	volatile float diff;		/* stored: the difference rounded once to binary32 */
	DWORD bits;					/* diff's bits, read back as an integer: VC6 /O2 stores a volatile float and goes on
								   with the x87 register's unrounded value (1 ulp off about once in 4,500 moving
								   components, 2026-12-22, statelog.py vel); an integer load has to see memory */
	volatile double q;			/* stored: the quotient at 53 bits, then rounded once to binary32 below */
	for (k = 0; k < 3; k++) {
		vel[k] = 0;
		finite = finite && State_Finite(pos[k]) && State_Finite(StateVelPos[k]);
	}
	if (StateVelKnown && finite && dt != 0 && dt < 0x01000000) {
		/* the caller's whole x87 state saved (fnsave then initialises the FPU); its control word with 53-bit
		   precision (PC 10), round to nearest even (RC 00) and every exception masked: the same bits whatever
		   the caller's precision or rounding, no exception raised; its registers and flags as they were after.
		   A binary32 difference or quotient computed at 53 bits and rounded once to binary32 is the correctly
		   rounded binary32 result (53 >= 2 * 24 + 2), the subnormal range included; at 24 bits the x87 would
		   round a subnormal quotient twice */
		__asm fnsave fpu
		cw = (WORD)((*(WORD *)fpu & ~0x0F00) | 0x0200 | 0x003F);
		__asm fldcw cw
		d = (double)(int)dt;		/* exact: dt < 2^24 */
		for (k = 0; k < 3; k++) {
			diff = *(const float *)&pos[k] - *(const float *)&StateVelPos[k];
			bits = *(volatile DWORD *)&diff;
			q = (double)*(volatile float *)&bits / d;
			out = (float)q;
			vel[k] = *(DWORD *)&out;
			/* not finite, or exponent bits 0 (+-0, subnormal: magnitude below 2^-126): 0 */
			if (!State_Finite(vel[k]) || !(vel[k] & 0x7F800000)) vel[k] = 0;
		}
		__asm frstor fpu
	}
	for (k = 0; k < 3; k++) StateVelPos[k] = pos[k];
	StateVelMs = ms;
	StateVelKnown = 1;
}

void __cdecl D3D8Shot_State(const char *json)
{
	const char *b, *e, *p, *ship, *shipEnd, *velAt[3], *audio, *audioEnd;
	size_t n;
	int f, k, shipVel = 0;
	unsigned long ms;
	DWORD pos[3], vel[3];
	char hex[3][9], count[16];
	if (ShCalling != GetCurrentThreadId()) ShExternal = 1;	/* the program writes its own state log: the hook goes off */
	if (!StateReady) return;
	f = Presented + 1;
	if (!StateFrame || f != StateFrame) return;		/* not a state frame: nothing read, nothing locked */
	EnterCriticalSection(&StateLock);
	/* under the lock (the ordering above): detached, or a frame point begun while this waited, writes nothing */
	if (!StateReady || f != Presented + 1 || f != StateFrame) goto out;
	ms = StateMs;
	if (f == StateDone) {
		StateRepeats++;
		State_Note("D3D8Shot_State: refused (a second call in the frame; the first one's line stands)\n");
		goto out;
	}
	if (!json) {
		StateRefused++;
		State_Note("D3D8Shot_State: refused (NULL)\n");
		goto out;
	}
	for (n = 0; n <= STATE_MAX && (json[n] == ' ' || json[n] == '\t' || json[n] == '\r' || json[n] == '\n'); n++) ;
	b = json + n;		/* bounded: whitespace past STATE_MAX is refused below as too long */
	if (n <= STATE_MAX) for (n = 0; n <= STATE_MAX && b[n]; n++) ;		/* bounded: not read to its end */
	if (n > STATE_MAX) {
		StateRefused++;
		State_Note("D3D8Shot_State: refused (over %d characters)\n", STATE_MAX);
		goto out;
	}
	e = b + n;
	while (e > b && (e[-1] == ' ' || e[-1] == '\t' || e[-1] == '\r' || e[-1] == '\n')) e--;
	if (e - b < 2 || *b != '{' || e[-1] != '}') {
		char preview[41];
		size_t k = n < 40 ? n : 40;
		memcpy(preview, b, k);
		preview[k] = 0;
		for (k = 0; preview[k]; k++)		/* one note, one line */
			if (preview[k] == '\r' || preview[k] == '\n') preview[k] = ' ';
		StateRefused++;
		State_Note("D3D8Shot_State: refused (not one JSON object: '{' .. '}'): \"%s%s\"\n", preview, n > 40 ? "..." : "");
		goto out;
	}
	if (!StateFile && !StateOpenFailed) {
		char path[MAX_PATH];
		_snprintf(path, sizeof(path) - 1, "%s\\state.jsonl", Dir);
		path[sizeof(path) - 1] = 0;
		if (!(StateFile = fopen(path, "wb"))) {
			StateOpenFailed = 1;
			State_Note("D3D8Shot_State: cannot open %s (%d): no state log this run\n", path, errno);
		}
	}
	if (!StateFile) goto out;
	/* the ship's vel, the proxy's (above): an object with pos and vel of three hex floats gets it in place of the
	   caller's, both read within the ship's own text; null (exactly) or absent starts the next ship afresh; any
	   other value (an array, a scalar, an object without them) too, noted and counted */
	ship = Js_Member(b, e, "ship");
	shipEnd = ship ? Js_Skip(ship, e) : NULL;
	if (shipEnd && *ship == '{' && Js_Hex3(Js_Member(ship, shipEnd, "pos"), shipEnd, pos, NULL)
		&& Js_Hex3(Js_Member(ship, shipEnd, "vel"), shipEnd, vel, velAt)) {
		State_Vel(pos, ms, vel);
		for (k = 0; k < 3; k++) sprintf(hex[k], "%08lx", vel[k]);
		shipVel = 1;
	} else {
		if (ship && !(shipEnd == ship + 4 && !memcmp(ship, "null", 4))) {
			StateVelBad++;
			State_Note("D3D8Shot_State: \"ship\" is not null or an object with pos and vel of three hex floats: its "
				"vel written as passed\n");
		}
		StateVelKnown = 0;
	}
	/* "audio", the proxy's (C-STA-1, C-STA-4): the value of the object's own "audio" member replaced by the count of
	   the audio items stamped with this frame (d3d8shot_state.c Sh_Audio, mss32log's reports), for every writer; the
	   late items it notes from here on. Absent: the line is written without it (noted; statelog.py check reports it).
	   No audio reporter loaded (mss32log): the count is not the game's, noted once (O-STA-5: not comparable) */
	sprintf(count, "%lu", Sh_Audio((unsigned long)f));
	audio = Js_Member(b, e, "audio");
	audioEnd = audio ? Js_Skip(audio, e) : NULL;
	if (!audioEnd) {
		audio = NULL;
		State_Note("D3D8Shot_State: no \"audio\" member (or not well formed): the line written without the proxy's\n");
	}
	if (!StateReporterSeen) {
		StateReporterSeen = 1;
		if (!Sh_Reporter())
			State_Note_Always("D3D8Shot_State: no audio reporter (mss32log not loaded): \"audio\" is not the game's "
				"count\n");
	}
	/* {"f":N,"ms":M, then the client's members as written; an empty object gives {"f":N,"ms":M} */
	fprintf(StateFile, "{\"f\":%d,\"ms\":%lu", f, ms);
	for (b++, e--; b < e && (*b == ' ' || *b == '\t' || *b == '\r' || *b == '\n'); b++) ;
	if (b < e) fputc(',', StateFile);
	for (p = b, k = 0; p < e; p++) {
		if (shipVel && k < 3 && p == velAt[k]) {		/* the vel's eight digits, the proxy's */
			fputs(hex[k++], StateFile);
			p += 7;
			continue;
		}
		if (audio && p == audio) {						/* the audio count, the proxy's */
			fputs(count, StateFile);
			p = audioEnd - 1;
			continue;
		}
		fputc(*p == '\r' || *p == '\n' ? ' ' : *p, StateFile);	/* one frame, one line */
	}
	fputs("}\n", StateFile);
	fflush(StateFile);
	StateDone = f;
	StateLines++;
out:
	LeaveCriticalSection(&StateLock);
}

#endif	/* D3D8LOG_ONLY */
static void Patch(void **slot, void *value)
{
	DWORD old;
	VirtualProtect(slot, sizeof(void *), PAGE_EXECUTE_READWRITE, &old);
	*slot = value;
	VirtualProtect(slot, sizeof(void *), old, &old);
}

#ifndef D3D8LOG_ONLY

static int FrameLog = 0;		/* the pending draw log is a listed frame's, not a trigger's */
static int Listed(int frame)
{
	int i;
	if (Saved >= Max) return 0;
	for (i = 0; i < FrameCount; i++) if (Frames[i] == frame) return 1;
	return 0;
}

static int Wanted(int frame)
{
	int i;
	if (Saved >= Max) return 0;
	if (Every > 0 && frame % Every == 0) return 1;
	for (i = 0; i < FrameCount; i++) {
		if (Frames[i] == frame) return 1;
	}
	return 0;
}

static void Save_Back_Buffer(void *dev, int frame)
{
	void *bb = NULL, *copy = NULL;
	SurfaceDesc desc;
	LockedRect lr;
	HRESULT hr;
	int w, h, stride, x, y, ok = 1;
	unsigned char *rgb;
	char name[MAX_PATH];
	FILE *fp;

	hr = ((GetBackBufferType)VT(dev, SLOT_GETBACKBUFFER))(dev, 0, 0, &bb);
	if (FAILED(hr) || !bb) {
		Log("frame %d: GetBackBuffer failed %08lX\n", frame, hr);
		return;
	}
	((GetDescType)VT(bb, SLOT_GETDESC))(bb, &desc);
	hr = ((CreateImageSurfaceType)VT(dev, SLOT_CREATEIMAGESURFACE))(dev, desc.Width, desc.Height, desc.Format, &copy);
	if (SUCCEEDED(hr)) {
		hr = ((CopyRectsType)VT(dev, SLOT_COPYRECTS))(dev, bb, NULL, 0, copy, NULL);
	}
	((ReleaseType)VT(bb, SLOT_RELEASE))(bb);
	if (FAILED(hr)) {
		Log("frame %d: back buffer copy failed %08lX (format %u)\n", frame, hr, desc.Format);
		if (copy) ((ReleaseType)VT(copy, SLOT_RELEASE))(copy);
		return;
	}
	hr = ((LockRectType)VT(copy, SLOT_LOCKRECT))(copy, &lr, NULL, 0x10 /* D3DLOCK_READONLY */);
	if (FAILED(hr)) {
		Log("frame %d: LockRect failed %08lX\n", frame, hr);
		((ReleaseType)VT(copy, SLOT_RELEASE))(copy);
		return;
	}
	w = desc.Width;
	h = desc.Height;
	stride = ((w * 3) + 3) & ~3;
	rgb = (unsigned char *)calloc(stride, h);
	for (y = 0; y < h && rgb; y++) {
		const unsigned char *src = (const unsigned char *)lr.Bits + lr.Pitch * y;
		unsigned char *dst = rgb + stride * (h - 1 - y);
		for (x = 0; x < w; x++) {
			unsigned r, g, b, v;
			if (desc.Format == 22 || desc.Format == 21) {			/* X8R8G8B8, A8R8G8B8 */
				b = src[x * 4]; g = src[x * 4 + 1]; r = src[x * 4 + 2];
			} else if (desc.Format == 23) {						/* R5G6B5 */
				v = ((const unsigned short *)src)[x];
				r = (v >> 11) & 31; g = (v >> 5) & 63; b = v & 31;
				r = (r << 3) | (r >> 2); g = (g << 2) | (g >> 4); b = (b << 3) | (b >> 2);
			} else if (desc.Format == 24 || desc.Format == 25) {	/* X1R5G5B5, A1R5G5B5 */
				v = ((const unsigned short *)src)[x];
				r = (v >> 10) & 31; g = (v >> 5) & 31; b = v & 31;
				r = (r << 3) | (r >> 2); g = (g << 3) | (g >> 2); b = (b << 3) | (b >> 2);
			} else {
				ok = 0;
				r = g = b = 0;
			}
			dst[x * 3] = (unsigned char)b;
			dst[x * 3 + 1] = (unsigned char)g;
			dst[x * 3 + 2] = (unsigned char)r;
		}
	}
	((UnlockRectType)VT(copy, SLOT_UNLOCKRECT))(copy);
	((ReleaseType)VT(copy, SLOT_RELEASE))(copy);
	if (!rgb || !ok) {
		Log("frame %d: format %u not handled\n", frame, desc.Format);
		free(rgb);
		return;
	}
	if (TriggerName[0]) {
		_snprintf(name, sizeof(name) - 1, "%s\\shot_%s_%05d.bmp", Dir, TriggerName, frame);
	} else {
		_snprintf(name, sizeof(name) - 1, "%s\\frame_%05d.bmp", Dir, frame);
	}
	name[sizeof(name) - 1] = 0;
	fp = fopen(name, "wb");
	if (fp) {
		BITMAPFILEHEADER fh;
		BITMAPINFOHEADER bi;
		memset(&fh, 0, sizeof(fh));
		memset(&bi, 0, sizeof(bi));
		bi.biSize = sizeof(bi);
		bi.biWidth = w;
		bi.biHeight = h;
		bi.biPlanes = 1;
		bi.biBitCount = 24;
		bi.biCompression = BI_RGB;
		fh.bfType = 0x4D42;
		fh.bfOffBits = sizeof(fh) + sizeof(bi);
		fh.bfSize = fh.bfOffBits + stride * h;
		fwrite(&fh, sizeof(fh), 1, fp);
		fwrite(&bi, sizeof(bi), 1, fp);
		fwrite(rgb, stride * h, 1, fp);
		fclose(fp);
		Saved++;
		Log("frame %d: saved %s (%dx%d, format %u)\n", frame, name, w, h, desc.Format);
	}
	free(rgb);
}

/* a 'mark NAME' trigger in TriggerName: a marker, not a shot: logged here, and passed to the program's own
   Stub_Log_Mark when it exports one (stubs/stub_log.cpp: the stand-ins' first-call flags start over, so each part of
   a session lists the stand-ins it hits); the retail client has none */
static void Trigger_Mark(void)
{
	typedef void (__cdecl *MarkType)(const char *);
	MarkType mark = (MarkType)GetProcAddress(GetModuleHandleA(NULL), "Stub_Log_Mark");
	int i;
	for (i = 5; TriggerName[i] && TriggerName[i] != '\r' && TriggerName[i] != '\n'; i++) ;
	TriggerName[i] = 0;
	DeleteFileA(Trigger);
	Log("frame %d: mark %s%s\n", Presented, TriggerName + 5, mark ? "" : " (no Stub_Log_Mark export)");
	if (mark) mark(TriggerName + 5);
	TriggerName[0] = 0;
}

static void Msgport_Present(void);	/* detnet.c section 5: the message server listens here */

/* This frame's views, as the harness reads them: CRLF lines, what camera.txt was written as */
static void Camera_Publish(void)
{
	LONG count = CameraMap->Count;
	int slot = (int)((count + 1) & 1), i, j, n = 0, w;
	char *text = CameraMap->Text[slot];
	for (i = 0; i < ViewCount; i++) {
		w = _snprintf(text + n, CAMERA_TEXT - n, "frame %d view %d of %d:", Presented, i, ViewSets);
		if (w < 0) break;
		n += w;
		for (j = 0; j < 16; j++) {
			w = _snprintf(text + n, CAMERA_TEXT - n, " %.5f", Views[i][j]);
			if (w < 0) break;
			n += w;
		}
		if (j < 16 || n + 2 > CAMERA_TEXT) break;
		text[n++] = '\r';
		text[n++] = '\n';
	}
	CameraMap->Len[slot] = n;
	InterlockedExchange((LONG *)&CameraMap->Count, count + 1);		/* a full barrier: the slot is written first */
}

static void Frame_Present(void *dev)
{
	Msgport_Present();
	Detclock_Present();
	Presented++;
	if (TraceFile) {
		Hook_Draw_Log(dev);		/* again: the runtime rewrites slots of its vtable copy */
		Trace_Present();
	}
	if (LodFile && Presented >= LodLast) Lod_Close("after the range,");
	if (CameraMap) {
		HOOK(dev, SLOT_SETTRANSFORM, RealSetTransform, SetTransformType, Hook_Set_Transform);
		if ((Presented & 1) == 0 && ViewCount > 0) Camera_Publish();
		ViewCount = 0;
		ViewSets = 0;
	}
	if (DumpFile && !Dumping(Presented + 1)) Close_Dump();
	if (DumpCount > 0) Hook_Dump(dev);		/* again: the runtime rewrites slots of its vtable copy */
	if (DrawLog) Hook_Draw_Log(dev);
	if (Fpuwatch_On) HOOK(dev, SLOT_SETTRANSFORM, RealSetTransform, SetTransformType, Hook_Set_Transform);
	if (StableFrames) {
		Hook_Draw_Log(dev);
		HOOK(dev, SLOT_SETTEXTURE, RealSetTexture, SetTextureType, Hook_Set_Texture);
		Stable_Present();
	}
	if (Wanted(Presented) && !(FrameLog && LogFrame == Presented)) {
		Save_Back_Buffer(dev, Presented);
	}
	if (LogFrame && LogFrame <= Presented) {	/* the logged frame is the one being presented: its log, then its shot */
		Write_Draw_Log(Presented);
		Save_Back_Buffer(dev, Presented);
		if (!FrameLog) DeleteFileA(Trigger);
		FrameLog = 0;
		TriggerName[0] = 0;
		return;
	}
	if (DrawLog && !LogFrame && Detclock_Mode() && Listed(Presented + 1)) {	/* a listed frame next: draw-logged as shot_frame_N */
		strcpy(TriggerName, "frame");
		FrameLog = 1;
		Start_Draw_Log(Presented + 1);
		return;
	}
	if (Trigger[0] && !LogFrame && (Presented & 7) == 0 && GetFileAttributesA(Trigger) != (DWORD)-1) {
		FILE *t = fopen(Trigger, "r");
		int i;
		TriggerName[0] = 0;
		if (t) {
			if (!fgets(TriggerName, sizeof(TriggerName), t)) TriggerName[0] = 0;
			fclose(t);
		}
		if (!t || !TriggerName[0] || TriggerName[0] == '\r' || TriggerName[0] == '\n') {
			/* the file is there but not readable yet (just renamed into place by e2e's os.replace, or held open by
			   a scanner): read it again at a later Present. Taken now it was saved as shot_shot_N, its name lost
			   (2026-11-25: sb_rooms' room1_npc on retail); e2e writes every trigger with its name */
			TriggerName[0] = 0;
			return;
		}
		if (!strncmp(TriggerName, "gadgets ", 8)) {		/* the UI layout query: its answer file, no shot */
			if (HOLDING()) {		/* answered at the hold (Hold_Wait): at the schedule's frame, not e2e's pace */
				TriggerName[0] = 0;
				return;
			}
			Ui_Request();
			TriggerName[0] = 0;
			return;
		}
		if (!strncmp(TriggerName, "mark ", 5)) {
			Trigger_Mark();
			return;
		}
		for (i = 0; TriggerName[i]; i++) {		/* a file name: letters, digits, '-' and '_' only */
			char c = TriggerName[i];
			if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' || c == '_')) {
				TriggerName[i] = 0;
				break;
			}
		}
		if (!TriggerName[0]) strcpy(TriggerName, "shot");
		if (DumpCount > 0 && DumpCount < 64 && !strncmp(TriggerName, "dump_", 5)) {
			Dumps[DumpCount++] = Presented + 1 + DrawLog;		/* the frame after the shot */
			Log("frame %d: dumping frame %d\n", Presented, Presented + 1 + DrawLog);
		}
		if (DrawLog) {			/* the next frame is logged and saved; the trigger file stays until then */
			Log("frame %d: trigger %s (draw log: frame %d)\n", Presented, TriggerName, Presented + 1);
			Start_Draw_Log(Presented + 1);
			return;
		}
		DeleteFileA(Trigger);
		Log("frame %d: trigger %s\n", Presented, TriggerName);
		Save_Back_Buffer(dev, Presented);
		TriggerName[0] = 0;
	}
}

/* The queue's new lines into Pending: complete lines only (e2e appends while this reads); a full Pending leaves the
   rest for a later frame, so nothing is lost or reordered. The file stays open: opened and closed at every Present it
   was a file open a frame for the host's on-access scanner. The seek drops the stream's buffer and end-of-file mark,
   so what was appended since (and a line that was half written) is read from the file */
static void Schedule_Read(void)
{
	char line[256], name[64];
	if (PendingCount >= QUEUE_MAX) return;
	if (!QueueFile && !(QueueFile = fopen(Queue, "rb"))) return;
	fseek(QueueFile, QueuePos, SEEK_SET);
	while (PendingCount < QUEUE_MAX && fgets(line, sizeof(line), QueueFile)) {
		QueueEntry *e = &Pending[(PendingHead + PendingCount) % QUEUE_MAX];
		unsigned long w = 0, m = 0, wp = 0, lp = 0;
		int frame = 0;
		if (!strchr(line, '\n')) break;		/* still being written */
		QueuePos = ftell(QueueFile);
		if (line[0] == 'm' && sscanf(line + 1, "%d %lx %lx %lx %lx", &frame, &w, &m, &wp, &lp) == 5) {
			e->Shot = 0;
			e->Window = (HWND)w;
			e->Message = (UINT)m;
			e->WParam = (WPARAM)wp;
			e->LParam = (LPARAM)lp;
		} else if (line[0] == 's' && sscanf(line + 1, "%d %63s", &frame, name) == 2) {
			e->Shot = 1;
			strcpy(e->Name, name);
			State_Shot(frame);
		} else {
			Log("schedule: bad queue line: %s", line);
			continue;
		}
		e->Frame = frame;
		PendingCount++;
	}
}

/* At the end of each Present (Presented: the frames drawn): the due entries, head first. Presented + 1 is the frame
   drawn next, which sees the messages posted here */
static void Schedule_Present(void *dev)
{
	Schedule_Read();
	while (PendingCount > 0) {
		QueueEntry *e = &Pending[PendingHead];
		if (!e->Shot) {
			if (e->Frame > Presented + 1) break;
			if (!PostMessageA(e->Window, e->Message, e->WParam, e->LParam)) {
				Log("schedule: PostMessage failed (%lu), frame %d: again next frame\n", GetLastError(), Presented + 1);
				break;
			}
			if (e->Frame < Presented + 1) Log("schedule: LATE input: frame %d, not %d\n", Presented + 1, e->Frame);
		} else if (DrawLog) {					/* the next frame is logged and saved */
			if (e->Frame > Presented + 1) break;
			if (LogFrame && LogFrame != Presented + 1) break;	/* another log pending: the frame after it */
			strcpy(TriggerName, e->Name);
			if (!LogFrame) Start_Draw_Log(Presented + 1);
			FrameLog = 1;						/* the trigger file is not this shot's */
			Log("schedule: %sshot %s at frame %d\n", e->Frame < Presented + 1 ? "LATE " : "", e->Name, Presented + 1);
		} else {
			if (e->Frame > Presented) break;
			strcpy(TriggerName, e->Name);
			Log("schedule: %sshot %s at frame %d\n", e->Frame < Presented ? "LATE " : "", e->Name, Presented);
			Save_Back_Buffer(dev, Presented);
			TriggerName[0] = 0;
		}
		PendingHead = (PendingHead + 1) % QUEUE_MAX;
		PendingCount--;
	}
}

/* The hold (D3D8SHOT_FRAMEMAP's second LONG; 2026-12-16, builder jitter). e2e queues each step at a frame it
   computes from the run's own frames, then the program has to be before that frame when the line is read; it was
   not always: after a shot e2e has GAP frames (50 ms) to queue the next key, after an expect-ink less than it
   takes, and the step went out a frame or more late ('LATE' in e2e.log: pda_pages' key, browser_manual's, every
   play1_windows tab; the default set's one-frame jitter of 2026-12-16). With a limit set, the Present after which
   the next frame would pass it waits (real time; the virtual clock stands, so nothing the program sees moves) until
   e2e raises it; e2e raises it only after queueing what is due before it. Held, the 'gadgets' and 'mark' triggers
   are answered (e2e's lookups ask for them while the program waits). One line per hold in hold.txt (frame, limit,
   real ms): not d3d8shot.log, whose lines e2e's wait-quiet counts as activity */
static int				HoldMax = 300000;
static FILE *			HoldFile = NULL;
static void Hold_Trigger(void)
{
	FILE *t;
	if (!Trigger[0] || LogFrame || GetFileAttributesA(Trigger) == (DWORD)-1) return;
	t = fopen(Trigger, "r");
	if (!t) return;
	if (!fgets(TriggerName, sizeof(TriggerName), t)) TriggerName[0] = 0;
	fclose(t);
	if (!strncmp(TriggerName, "gadgets ", 8)) Ui_Request();
	else if (!strncmp(TriggerName, "mark ", 5)) Trigger_Mark();
	TriggerName[0] = 0;					/* anything else (a shot) waits for a Present that draws */
}
static void Hold_Wait(void)
{
	DWORD t0, now;
	LONG limit;
	if (!HOLDING() || Presented + 1 <= FrameMap[1]) return;
	t0 = GetTickCount();
	Detclock_Hold(1);
	for (;;) {
		limit = FrameMap[1];
		if (limit <= 0 || Presented + 1 <= limit) break;
		Hold_Trigger();
		now = GetTickCount();
		if (now - t0 > (DWORD)HoldMax) {
			Log("schedule: hold after frame %d given up after %lu ms (limit %ld)\n", Presented, now - t0, limit);
			break;
		}
		Sleep(1);						/* this module's import: the real Sleep, the virtual clock stands */
	}
	Detclock_Hold(0);
	if (!HoldFile) {
		char path[MAX_PATH];
		_snprintf(path, sizeof(path) - 1, "%s\\hold.txt", Dir);
		path[sizeof(path) - 1] = 0;
		HoldFile = fopen(path, "w");
		if (HoldFile) fprintf(HoldFile, "# frame (presented) limit (when released) real_ms\n");
	}
	if (HoldFile) {
		fprintf(HoldFile, "%d %ld %lu\n", Presented, limit, GetTickCount() - t0);
		fflush(HoldFile);
	}
}

/* D3D8SHOT_TITLE_TAG: the build's name in the title bar. SetWindowText or a posted WM_SETTEXT would run the
   program's window procedure, so the text goes to DefWindowProcW directly, and is read back by InternalGetWindowText
   (GetWindowText sends WM_GETTEXT). Both, and GetAncestor, are newer than VC6's headers: found by name. */
static WCHAR	TitleTag[64];		/* empty: off */
static HWND		TitleWindow = NULL;

static void Title_Apply(void)
{
	typedef int (WINAPI *InternalGetWindowTextType)(HWND, LPWSTR, int);
	static InternalGetWindowTextType read_title = NULL;
	WCHAR now[256], wanted[336];
	char shown[336];
	int n, suffix;
	if (!TitleTag[0] || !TitleWindow || !IsWindow(TitleWindow)) return;
	if (GetWindowThreadProcessId(TitleWindow, NULL) != GetCurrentThreadId()) return;	/* its own thread only */
	if (!read_title) {
		read_title = (InternalGetWindowTextType)GetProcAddress(GetModuleHandleA("user32.dll"), "InternalGetWindowText");
		if (!read_title) return;
	}
	now[0] = 0;
	n = read_title(TitleWindow, now, 256);
	suffix = (int)wcslen(TitleTag) + 3;		/* " [tag]" */
	if (wcscmp(now, TitleTag) == 0) return;
	if (n >= suffix && now[n - suffix] == L' ' && now[n - suffix + 1] == L'[' && now[n - 1] == L']'
			&& wcsncmp(now + n - suffix + 2, TitleTag, suffix - 3) == 0) return;
	if (n > 0) _snwprintf(wanted, 335, L"%s [%s]", now, TitleTag);
	else wcscpy(wanted, TitleTag);
	wanted[335] = 0;
	DefWindowProcW(TitleWindow, WM_SETTEXT, 0, (LPARAM)wanted);
	WideCharToMultiByte(CP_ACP, 0, wanted, -1, shown, sizeof(shown), NULL, NULL);
	shown[sizeof(shown) - 1] = 0;
	Log("title: window %p: \"%s\"\n", TitleWindow, shown);
}

/* The window to tag: the top-level one of the window CreateDevice (or a Present) was given */
static void Title_Window(HWND wnd)
{
	typedef HWND (WINAPI *GetAncestorType)(HWND, UINT);
	GetAncestorType ancestor;
	HWND root = NULL;
	if (!TitleTag[0] || !wnd) return;
	ancestor = (GetAncestorType)GetProcAddress(GetModuleHandleA("user32.dll"), "GetAncestor");
	if (ancestor) root = ancestor(wnd, 2 /* GA_ROOT */);
	TitleWindow = root ? root : wnd;
	Title_Apply();
}

/* A Present that failed (Open-EnB/EnB-TestBench#36). D3DERR_DEVICELOST comes from the host, at a real moment: in
   builder live's phase-8 batches every client on the machine lost its device at the same real tick (not one of them
   caused it). The program then sleeps on the real clock until it can reset (DX8Wrapper::End_Scene: Sleep_Ms(200);
   KernelClass::Run_One_Cycle: a task interval's Sleep each cycle while it cannot render), and under the virtual clock
   every such sleep moves the clock: 1.7-2.2 virtual s at the login page, and every later step on other frames. So
   under the virtual clock (unless D3D8SHOT_LOSTWAIT=0) the proxy waits here, the clock standing, until
   TestCooperativeLevel no longer answers D3DERR_DEVICELOST (D3DERR_DEVICENOTRESET: the program may reset; D3D_OK),
   bounded by LOSTWAIT_MAX; the program, told the device is lost, finds it resettable at once
   (Unknown_Restore_Device), resets in this frame and does not sleep. The frame the loss struck at stays the host's,
   so a run with a lost device is still not exact (detrun counts the 'device lost' line) */
#define SLOT_TESTCOOPERATIVELEVEL	3
#define LOSTWAIT_MAX				600000
#define D3DERR_DEVICELOST_			0x88760868L
#define D3DERR_DEVICENOTRESET_		0x88760869L
typedef HRESULT (STDMETHODCALLTYPE *TestCooperativeLevelType)(void *);
static int LostWait = -1;		/* D3D8SHOT_LOSTWAIT; -1: not read yet */
static int LostCount = 0;
/* D3D8SHOT_LOSE_AT: the simulated loss (0 none; 1 lost, TestCooperativeLevel lost until LoseT0 + LoseMs, then not
   reset; 2 over: the program reset) */
static int LoseFrame = 0, LoseState = 0;
static DWORD LoseMs = 0, LoseT0 = 0;
static TestCooperativeLevelType RealTestCooperativeLevel = NULL;
static HRESULT STDMETHODCALLTYPE Hook_Test_Cooperative_Level(void *dev)
{
	if (LoseState == 1) return GetTickCount() - LoseT0 < LoseMs ? D3DERR_DEVICELOST_ : D3DERR_DEVICENOTRESET_;
	return RealTestCooperativeLevel(dev);
}
static void Present_Failed(void *dev, HRESULT hr)
{
	TestCooperativeLevelType tcl = (TestCooperativeLevelType)VT(dev, SLOT_TESTCOOPERATIVELEVEL);
	DWORD t0 = GetTickCount(), polls = 0;
	HRESULT now;
	if (LostWait < 0) {
		char v[8];
		LostWait = Detclock_Mode() == 2 && !(GetEnvironmentVariableA("D3D8SHOT_LOSTWAIT", v, sizeof(v)) && v[0] == '0');
	}
	if (hr != D3DERR_DEVICELOST_) {
		Log("frame %d: Present failed %08lX\n", Presented, hr);
		return;
	}
	LostCount++;
	if (!LostWait) {
		Log("frame %d: Present failed %08lX (device lost %d; not waited out)\n", Presented, hr, LostCount);
		return;
	}
	/* logged before the wait (a client killed during it still shows the loss: detrun counts '(device lost '), and
	   after it without that pattern (counted once) */
	Log("frame %d: Present failed %08lX (device lost %d): waiting until TestCooperativeLevel no longer says lost\n",
		Presented, hr, LostCount);
	Detclock_Hold(1);
	for (;;) {
		now = tcl(dev);
		polls++;
		if (now != D3DERR_DEVICELOST_ || GetTickCount() - t0 > LOSTWAIT_MAX) break;
		Sleep(20);
	}
	Detclock_Hold(0);
	Log("frame %d: lost device %d waited out: %lu ms (%lu polls) until TestCooperativeLevel = %08lX%s\n",
		Presented, LostCount, GetTickCount() - t0, polls, now,
		now == D3DERR_DEVICENOTRESET_ ? " (resettable)" : now == D3DERR_DEVICELOST_ ? " (given up)" : "");
}

static HRESULT STDMETHODCALLTYPE Hook_Present(void *dev, const RECT *src, const RECT *dst, HWND wnd, const void *dirty)
{
	DWORD ra = 0;
	HRESULT hr;
	if (Fpuwatch_On) {
		FPUWATCH_RA(ra);
		Fpuwatch_Present(Presented + 1, ra);
	}
	if (TitleTag[0]) {
		if (!TitleWindow) Title_Window(wnd);
		else if ((Presented & 63) == 0) Title_Apply();
	}
	Sh_Present();				/* the retail state hook (D3D8SHOT_STATEHOOK): its line before the frame point begins */
	State_Frame_Begin();		/* the state log: no line from here until State_Frame_Point (the ordering at it) */
	Frame_Present(dev);
	if (FrameMap) *FrameMap = Presented;
	if (FrameMap) Hold_Wait();
	if (Queue[0]) Schedule_Present(dev);
	State_Frame_Point();		/* the state log: whether the next frame's D3D8Shot_State call is written */
	if (Fpuwatch_On) Fpuwatch_Check("the real Present (entry)", ra);
	if (LoseState == 1) hr = D3DERR_DEVICELOST_;			/* the simulated loss lasts until the program resets */
	else hr = RealPresent(dev, src, dst, wnd, dirty);
	if (Fpuwatch_On) Fpuwatch_Check("the real Present (return)", ra);
	if (LoseFrame && !LoseState && Presented == LoseFrame) {
		LoseState = 1;
		LoseT0 = GetTickCount();
		Log("frame %d: a lost device simulated (D3D8SHOT_LOSE_AT, lost for %lu real ms)\n", Presented, LoseMs);
		hr = D3DERR_DEVICELOST_;
	}
	if (FAILED(hr)) Present_Failed(dev, hr);
	return hr;
}

/* IDirect3DDevice8::Reset: logged (a reset after a lost device, #36: the program re-creates its default-pool
   resources, so the texture serials and file opens after it differ from a run without one); under D3D8SHOT_FPUWATCH
   it sets the FPU up again */
typedef HRESULT (STDMETHODCALLTYPE *ResetType)(void *, void *);
static ResetType RealReset = NULL;
#define SLOT_RESET				14
static HRESULT STDMETHODCALLTYPE Hook_Reset(void *dev, void *params)
{
	DWORD ra = 0;
	WORD before = 0;
	HRESULT hr;
	if (Fpuwatch_On) {
		FPUWATCH_RA(ra);
		Fpuwatch_Check("Reset (entry)", ra);
		before = Fpuwatch_Word();
	}
	hr = RealReset(dev, params);
	if (Fpuwatch_On) Fpuwatch_Device("Reset", 0, hr, ra, before);
	if (LoseState == 1) LoseState = 2;
	Log("frame %d: Reset = %08lX\n", Presented, hr);
	return hr;
}

static void In_Device(HWND wnd);
static HRESULT STDMETHODCALLTYPE Hook_Create_Device(void *d3d, UINT adapter, UINT type, HWND wnd, DWORD flags,
	void *params, void **device)
{
	HRESULT hr;
	DWORD ra = 0;
	WORD before = 0;
	if (Fpuwatch_On) {
		FPUWATCH_RA(ra);
		Fpuwatch_Check("CreateDevice (entry)", ra);
		before = Fpuwatch_Word();
	}
	hr = RealCreateDevice(d3d, adapter, type, wnd, flags, params, device);
	if (Fpuwatch_On) Fpuwatch_Device("CreateDevice", flags, hr, ra, before);		/* right after the real call */
	Log("CreateDevice(adapter %u, type %u, flags %08lX) = %08lX\n", adapter, type, flags, hr);
	TexMainTid = GetCurrentThreadId();
	if (SUCCEEDED(hr) && device && *device) {
		void **slot = &VT(*device, SLOT_PRESENT);
		if (*slot != (void *)Hook_Present) {
			RealPresent = (PresentType)*slot;
			Patch(slot, (void *)Hook_Present);
		}
		if (DumpCount > 0) Hook_Dump(*device);
		if (DrawLog || TraceFile) Hook_Draw_Log(*device);
		HOOK(*device, SLOT_RESET, RealReset, ResetType, Hook_Reset);
		if (LoseFrame) HOOK(*device, SLOT_TESTCOOPERATIVELEVEL, RealTestCooperativeLevel, TestCooperativeLevelType,
			Hook_Test_Cooperative_Level);
		if (Fpuwatch_On) {
			HOOK(*device, SLOT_SETTRANSFORM, RealSetTransform, SetTransformType, Hook_Set_Transform);
			Fpuwatch_Patch();
		}
		/* the focus window, else D3DPRESENT_PARAMETERS' hDeviceWindow (its 7th DWORD) */
		Title_Window(wnd ? wnd : params ? (HWND)((DWORD *)params)[6] : NULL);
		In_Device(wnd ? wnd : params ? (HWND)((DWORD *)params)[6] : NULL);
		ShDeviceWindow = wnd ? wnd : params ? (HWND)((DWORD *)params)[6] : NULL;
	}
	return hr;
}

/* D3D8SHOT_NOREGISTER: no COM self-registration from a test run */
typedef FARPROC (WINAPI *GetProcAddressType)(HMODULE, LPCSTR);
static GetProcAddressType RealGetProcAddress = NULL;
static HRESULT WINAPI No_Register_Server(void)
{
	Log("DllRegisterServer: not called (D3D8SHOT_NOREGISTER); S_OK returned\n");
	return 0;
}
static FARPROC WINAPI Hook_GetProcAddress(HMODULE module, LPCSTR name)
{
	if (((DWORD)name >> 16) != 0 && strcmp(name, "DllRegisterServer") == 0) {		/* a name, not an ordinal */
		char path[MAX_PATH];
		path[0] = 0;
		GetModuleFileNameA(module, path, sizeof(path));
		Log("GetProcAddress(%s, DllRegisterServer): the no-op given\n", path);
		return (FARPROC)No_Register_Server;
	}
	return RealGetProcAddress(module, name);
}

/* the event-log line of one file open (CreateFileA's or CreateFileW's) */
static void Log_Open(const char *name, DWORD access, DWORD disposition, HANDLE h)
{
	Log("CreateFileA(\"%s\", %s%s, disposition %lu) = %s\n", name,
		(access & GENERIC_READ) ? "R" : "", (access & GENERIC_WRITE) ? "W" : "", disposition,
		h == INVALID_HANDLE_VALUE ? "failed" : "ok");
}

/* D3D8SHOT_CREATOR_DIR: the Character and Starship Creator's files (<Common AppData>\Westwood Studios\Earth and
   Beyond\Character and Starship Creator\Avatar<N>.dat, read for every empty slot of character select and written by
   the creation pages) are opened in this folder instead, one per run: the machine's folder is shared by every client
   on the host, and a file one run leaves there (a creation's, a creator-avatar header's) shows as a character in
   another's character select (EnB-TestBench #41). The log line keeps the client's own path. It fails closed: a
   folder name that does not fit (CreatorBad, Init logs it) or a redirected path that does not fit makes every open of
   a Creator file fail (an empty path), never fall back to the machine's folder. */
static char CreatorDir[MAX_PATH];
static int CreatorBad = 0;
#include "creator_path.h"
static const char *Creator_Path(const char *name, char *out, size_t size)
{
	int r;
	if (!name || (!CreatorDir[0] && !CreatorBad)) return name;
	r = Creator_Map(CreatorBad ? "" : CreatorDir, name, out, size);
	if (r == CREATOR_NOT) return name;
	if (r == CREATOR_REFUSED) Log("D3D8SHOT_CREATOR_DIR: %s refused (a leaf that is not a flat file name, a path that "
		"does not fit, or no usable folder): the call fails\n", name);
	return out;
}
/* a wide path that holds the Creator folder (matched in WCHAR, so a name WideCharToMultiByte cannot convert, a long
   \\?\ path, still fails closed rather than going to the machine's folder) */
static int Creator_InW(LPCWSTR name)
{
	static const WCHAR key[] = L"\\character and starship creator\\";
	size_t n = sizeof(key) / sizeof(key[0]) - 1, i;
	if (!name || (!CreatorDir[0] && !CreatorBad)) return 0;
	for (i = 0; name[i]; i++) if (_wcsnicmp(name + i, key, n) == 0) return 1;
	return 0;
}

/* The Creator's Delete_Avatar (0x78DAF0) ends in RawFileClass::Delete (wwlib rawfile.cpp): Is_Available opens the
   file (CreateFileA, redirected), then DeleteFile(Filename) with the client's path. Without this the run's file would
   stay and the machine's be deleted (or the call fail into RawFileClass::Error) (#45; builder split's ddb9156). */
typedef BOOL (WINAPI *DeleteFileAType)(LPCSTR);
typedef BOOL (WINAPI *DeleteFileWType)(LPCWSTR);
static DeleteFileAType RealDeleteFileA = NULL;
static DeleteFileWType RealDeleteFileW = NULL;
static BOOL WINAPI Hook_DeleteFileA(LPCSTR name)
{
	char moved[2 * MAX_PATH];
	const char *path = Creator_Path(name, moved, sizeof(moved));
	BOOL ok = RealDeleteFileA(path);
	if (path != name) {
		DWORD err = GetLastError();
		Log("DeleteFileA(\"%s\") = %s (in D3D8SHOT_CREATOR_DIR)\n", name, ok ? "ok" : "failed");
		SetLastError(err);
	}
	return ok;
}
static BOOL WINAPI Hook_DeleteFileW(LPCWSTR name)
{
	char ansi[1024], moved[2 * MAX_PATH];
	WCHAR wide[2 * MAX_PATH];
	const char *to;
	BOOL ok;
	DWORD err;
	if (!name || !WideCharToMultiByte(CP_ACP, 0, name, -1, ansi, sizeof(ansi), NULL, NULL)) {
		if (Creator_InW(name)) {	/* a Creator path we cannot map: fail closed */
			Log("DeleteFileW: an unconvertible Creator path refused\n");
			SetLastError(ERROR_ACCESS_DENIED);
			return FALSE;
		}
		return RealDeleteFileW(name);
	}
	to = Creator_Path(ansi, moved, sizeof(moved));
	if (to == ansi) return RealDeleteFileW(name);
	if (!to[0] || !MultiByteToWideChar(CP_ACP, 0, to, -1, wide, sizeof(wide) / sizeof(wide[0]))) wide[0] = 0;
	ok = RealDeleteFileW(wide);
	err = GetLastError();
	Log("DeleteFileW(\"%s\") = %s (in D3D8SHOT_CREATOR_DIR)\n", ansi, ok ? "ok" : "failed");
	SetLastError(err);
	return ok;
}

static HANDLE WINAPI Hook_CreateFileA(LPCSTR name, DWORD access, DWORD share, LPSECURITY_ATTRIBUTES sa,
	DWORD disposition, DWORD flags, HANDLE templ)
{
	HANDLE h;
	char moved[2 * MAX_PATH];
	FPUWATCH_HOOK("CreateFileA");
	h = RealCreateFileA(Creator_Path(name, moved, sizeof(moved)), access, share, sa, disposition, flags, templ);
	Log_Open(name ? name : "(null)", access, disposition, h);
	return h;
}

/* The UCRT reads GetLastError after CreateFileW (a failed open's errno), so it is kept across the logging */
static HANDLE WINAPI Hook_CreateFileW(LPCWSTR name, DWORD access, DWORD share, LPSECURITY_ATTRIBUTES sa,
	DWORD disposition, DWORD flags, HANDLE templ)
{
	HANDLE h;
	DWORD err;
	char ansi[1024], moved[2 * MAX_PATH];
	WCHAR wide[2 * MAX_PATH];
	const char *path = "(null)", *to;
	LPCWSTR open = name;
	if (name) {
		path = WideCharToMultiByte(CP_ACP, 0, name, -1, ansi, sizeof(ansi), NULL, NULL) ? ansi : "(unconvertible)";
		/* the same redirect as CreateFileA's, for a build whose CRT opens files wide (EnB-Next's transitional
		   client): a Creator path goes to the run's folder, or fails */
		to = path == ansi ? Creator_Path(ansi, moved, sizeof(moved)) : ansi;
		if (path != ansi && Creator_InW(name)) {	/* a Creator path we cannot map: fail closed */
			Log("CreateFileW: an unconvertible Creator path refused\n");
			wide[0] = 0;
			open = wide;
		} else if (to != ansi) {
			wide[0] = 0;
			if (!to[0] || !MultiByteToWideChar(CP_ACP, 0, to, -1, wide, sizeof(wide) / sizeof(wide[0]))) wide[0] = 0;
			open = wide;
		}
	}
	h = RealCreateFileW(open, access, share, sa, disposition, flags, templ);
	err = GetLastError();
	Log_Open(path, access, disposition, h);
	SetLastError(err);
	return h;
}

/* The program's own CreateFileA and CreateFileW imports (the main module's import table) */
static void Hook_Imports(void)
{
	unsigned char *base = (unsigned char *)GetModuleHandleA(NULL);
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	IMAGE_DATA_DIRECTORY *dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	IMAGE_IMPORT_DESCRIPTOR *imp;
	char v[8];
	int noregister = GetEnvironmentVariableA("D3D8SHOT_NOREGISTER", v, sizeof(v)) && v[0] == '1';
	if (!dir->VirtualAddress) return;
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		IMAGE_THUNK_DATA *names, *funcs;
		if (stricmp((const char *)(base + imp->Name), "kernel32.dll") != 0) continue;
		if (!imp->OriginalFirstThunk) continue;
		names = (IMAGE_THUNK_DATA *)(base + imp->OriginalFirstThunk);
		funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk);
		for (; names->u1.AddressOfData; names++, funcs++) {
			IMAGE_IMPORT_BY_NAME *ibn;
			if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
			ibn = (IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names->u1.AddressOfData);
			if (strcmp((const char *)ibn->Name, "CreateFileA") == 0) {
				RealCreateFileA = (CreateFileAType)funcs->u1.Function;
				Patch((void **)&funcs->u1.Function, (void *)Hook_CreateFileA);
				Log("hooked the program's CreateFileA import\n");
			}
			if (strcmp((const char *)ibn->Name, "CreateFileW") == 0) {
				RealCreateFileW = (CreateFileWType)funcs->u1.Function;
				Patch((void **)&funcs->u1.Function, (void *)Hook_CreateFileW);
				Log("hooked the program's CreateFileW import\n");
			}
			if (strcmp((const char *)ibn->Name, "DeleteFileA") == 0) {
				RealDeleteFileA = (DeleteFileAType)funcs->u1.Function;
				Patch((void **)&funcs->u1.Function, (void *)Hook_DeleteFileA);
				Log("hooked the program's DeleteFileA import (D3D8SHOT_CREATOR_DIR's deletes)\n");
			}
			if (strcmp((const char *)ibn->Name, "DeleteFileW") == 0) {
				RealDeleteFileW = (DeleteFileWType)funcs->u1.Function;
				Patch((void **)&funcs->u1.Function, (void *)Hook_DeleteFileW);
				Log("hooked the program's DeleteFileW import (D3D8SHOT_CREATOR_DIR's deletes)\n");
			}
			if (noregister && strcmp((const char *)ibn->Name, "GetProcAddress") == 0) {
				RealGetProcAddress = (GetProcAddressType)funcs->u1.Function;
				Patch((void **)&funcs->u1.Function, (void *)Hook_GetProcAddress);
				Log("hooked the program's GetProcAddress import (DllRegisterServer gets a no-op)\n");
			}
		}
	}
}


/* Virtual input, for the retail client and for the project's own builds alike (the exe carries no test code):
   with D3D8SHOT_INPUT=1 the program's user32 imports read the messages a harness posts, never the real cursor
   or keyboard (an unattended run must not touch the desktop) */
static POINT In_Cursor = { 0, 0 };
/* The window the harness posts to. Set at CreateDevice, before the first frame (In_Device), so the cursor and the
   "is my window active" answers are the window's from the start, not the host's screen origin and NULL until the
   first input (C-INP-5, C-INP-7, C-HST); In_Take still follows the posted messages' window */
static HWND In_Window = NULL;
static int In_From_Device = 0;		/* In_Window is In_Device's, no posted message's since */
static int In_Taken = 0;		/* In_Take has set In_Window at least once */
static int In_On = 0;			/* D3D8SHOT_INPUT=1 (not the cursor guard) */
static int In_Trace = 0;		/* D3D8SHOT_CURSORLOG=N: the first N GetCursorPos answers, to cursor.txt */
static FILE *In_Trace_File = NULL;
static HWND In_Device_Window = NULL;	/* the device's top-level window (In_Device) */
/* In_Window's decisions (In_Device on the device's thread, In_Take on the message loop's) and the cursor trace's count
   and file, initialised in Hook_Input (Init) */
static CRITICAL_SECTION In_Lock;
static int In_Lock_Ready = 0;
static BYTE In_Keys[256];
typedef BOOL (WINAPI *GetMessageType)(LPMSG, HWND, UINT, UINT);
typedef BOOL (WINAPI *PeekMessageType)(LPMSG, HWND, UINT, UINT, UINT);
static GetMessageType Real_GetMessageA = NULL;
static PeekMessageType Real_PeekMessageA = NULL;
static void In_Screen(POINT *p) { *p = In_Cursor; if (In_Window) ClientToScreen(In_Window, p); }
/* The harness's tag (tools/harness/clientrun.py post_step(tag=True), e2e.py): IN_TAG in the high word of a mouse
   or key message's wParam (MK_ flags and virtual keys fit the low word), stripped here before the program sees
   the message. With D3D8SHOT_INPUT_TAG=1 an untagged mouse or key message (a person's click or keystroke in the
   test window, or the real cursor crossing it) is logged and dropped, so only replayed input reaches the program. */
#define IN_TAG 0x5043
static int In_Tag_Only = 0;
/* A keyboard's Shift, Ctrl and Alt come as VK_SHIFT / VK_CONTROL / VK_MENU; GetKeyState also knows which side:
   right Shift by its scan code (0x36), right Ctrl and Alt by lParam's extended bit (24). client.exe asks only the
   generic three (0x4307A0, 0x430CA0, 0x4314C0); the sides are kept as a keyboard would for any other program. */
static void In_Side(LPMSG msg, BYTE down)
{
	int k = (int)(msg->wParam & 0xFF), side;
	if (k == VK_SHIFT) side = ((msg->lParam >> 16) & 0xFF) == 0x36 ? VK_RSHIFT : VK_LSHIFT;
	else if (k == VK_CONTROL) side = (msg->lParam & (1 << 24)) ? VK_RCONTROL : VK_LCONTROL;
	else if (k == VK_MENU) side = (msg->lParam & (1 << 24)) ? VK_RMENU : VK_LMENU;
	else return;
	if (down && !(In_Keys[side] & 0x80)) In_Keys[side] ^= 0x01;
	In_Keys[side] = (BYTE)((In_Keys[side] & ~0x80) | down);
}
static void In_Take(LPMSG msg)
{
	POINT p;
	const char *who = "untagged";
	int input;
	if (msg->hwnd == NULL) return;
	input = (msg->message >= WM_MOUSEFIRST && msg->message <= WM_MBUTTONDBLCLK) || msg->message == WM_KEYDOWN
		|| msg->message == WM_KEYUP || msg->message == WM_SYSKEYDOWN || msg->message == WM_SYSKEYUP;
	if (input && HIWORD(msg->wParam) == IN_TAG) {
		msg->wParam &= 0xFFFF;
		who = "replayed";
		StableInput = 1;
	} else if (input && In_Tag_Only) {
		if (msg->message != WM_MOUSEMOVE) {
			Log("input: NOT REPLAYED (dropped) 0x%X wparam 0x%X lparam 0x%X\n", msg->message, (unsigned)msg->wParam,
				(unsigned)msg->lParam);
		}
		msg->message = WM_NULL;
		return;
	}
	if (msg->message == WM_KEYDOWN || msg->message == WM_SYSKEYDOWN) {
		/* the modifiers down at this key (test-plan C6: what the program's GetKeyState / GetAsyncKeyState answer
		   while it handles the key), and sys for WM_SYSKEYDOWN; nothing added for a plain key (the scenarios
		   match '^input: replayed key 0xVK') */
		unsigned k = (unsigned)msg->wParam & 0xFF;
		Log("input: %s key 0x%X%s%s%s%s%s\n", who, k, (In_Keys[VK_SHIFT] & 0x80) && k != VK_SHIFT ? " +shift" : "",
			(In_Keys[VK_CONTROL] & 0x80) && k != VK_CONTROL ? " +ctrl" : "",
			(In_Keys[VK_MENU] & 0x80) && k != VK_MENU ? " +alt" : "", msg->message == WM_SYSKEYDOWN ? " sys" : "",
			(msg->lParam & 0x40000000) ? " repeat" : "");
	} else if (msg->message == WM_KEYUP || msg->message == WM_SYSKEYUP) {
		Log("input: %s key-up 0x%X%s\n", who, (unsigned)msg->wParam & 0xFF, msg->message == WM_SYSKEYUP ? " sys" : "");
	}
	if ((msg->message >= WM_MOUSEFIRST && msg->message <= WM_MBUTTONDBLCLK) || msg->message == WM_KEYDOWN
		|| msg->message == WM_CHAR) {
		EnterCriticalSection(&In_Lock);
		if (In_Window != msg->hwnd) Log("input: window %p\n", msg->hwnd);
		In_Window = msg->hwnd;		/* the harness posts to the main window */
		In_From_Device = 0;
		In_Taken = 1;
		LeaveCriticalSection(&In_Lock);
	}
	if (msg->message >= WM_MOUSEFIRST && msg->message <= WM_MBUTTONDBLCLK) {
		In_Cursor.x = (short)LOWORD(msg->lParam);
		In_Cursor.y = (short)HIWORD(msg->lParam);
		if (msg->message == WM_LBUTTONDOWN) In_Keys[VK_LBUTTON] |= 0x80;
		if (msg->message == WM_LBUTTONUP) In_Keys[VK_LBUTTON] &= ~0x80;
		if (msg->message == WM_RBUTTONDOWN) In_Keys[VK_RBUTTON] |= 0x80;
		if (msg->message == WM_RBUTTONUP) In_Keys[VK_RBUTTON] &= ~0x80;
		if (msg->message != WM_MOUSEMOVE) Log("input: %s mouse 0x%X at %d, %d\n", who, msg->message, In_Cursor.x, In_Cursor.y);
	} else if (msg->message == WM_KEYDOWN || msg->message == WM_SYSKEYDOWN) {
		if (!(In_Keys[msg->wParam & 0xFF] & 0x80)) In_Keys[msg->wParam & 0xFF] ^= 0x01;
		In_Keys[msg->wParam & 0xFF] |= 0x80;
		In_Side(msg, 0x80);
	} else if (msg->message == WM_KEYUP || msg->message == WM_SYSKEYUP) {
		In_Keys[msg->wParam & 0xFF] &= ~0x80;
		In_Side(msg, 0);
	}
	In_Screen(&p);
	msg->pt = p;
}
static BOOL WINAPI In_GetMessageA(LPMSG msg, HWND w, UINT a, UINT b)
{
	BOOL r;
	FPUWATCH_HOOK("GetMessageA");
	r = Real_GetMessageA(msg, w, a, b);
	FPUWATCH_HOOK("GetMessageA (return)");		/* it runs the sent messages' window procedures */
	if (r > 0) In_Take(msg);
	return r;
}
static BOOL WINAPI In_PeekMessageA(LPMSG msg, HWND w, UINT a, UINT b, UINT f)
{
	BOOL r;
	FPUWATCH_HOOK("PeekMessageA");
	r = Real_PeekMessageA(msg, w, a, b, f);
	FPUWATCH_HOOK("PeekMessageA (return)");
	if (r && (f & PM_REMOVE)) In_Take(msg);
	return r;
}
/* D3D8SHOT_CURSORLOG (diagnostic): each answer in screen coordinates and as the program sees it in its window's
   client area (ScreenToClient of the window's root), with the window's screen origin; to cursor.txt, never the log */
static void In_Trace_Cursor(const POINT *p)
{
	HWND w;
	POINT c = *p, o = { 0, 0 };
	char path[MAX_PATH + 16];
	if (In_Trace <= 0 || !In_Lock_Ready) return;
	EnterCriticalSection(&In_Lock);
	if (In_Trace <= 0) goto out;
	In_Trace--;
	if (!In_Trace_File) {
		_snprintf(path, sizeof(path) - 1, "%s\\cursor.txt", Dir);
		path[sizeof(path) - 1] = 0;
		if (!(In_Trace_File = fopen(path, "w"))) { In_Trace = 0; goto out; }
	}
	w = In_Window ? In_Window : In_Device_Window;	/* the window the program's ScreenToClient would use */
	if (w) { ScreenToClient(w, &c); ClientToScreen(w, &o); }
	fprintf(In_Trace_File, "frame %d: GetCursorPos screen %ld, %ld; window %s; client %ld, %ld; window origin %ld, %ld\n",
		Presented + 1, p->x, p->y, In_Window ? "set" : "NULL", c.x, c.y, o.x, o.y);
	fflush(In_Trace_File);
	if (In_Trace == 0) { fclose(In_Trace_File); In_Trace_File = NULL; }
out:
	LeaveCriticalSection(&In_Lock);
}
/* DLL_PROCESS_DETACH: cursor.txt closed if the count was not used up */
static void In_Close(int exiting)
{
	if (!In_Lock_Ready || !In_Trace_File) return;
	/* at process exit the other threads are gone and may have died holding In_Lock: every line is already flushed,
	   so the file is left to the system rather than waiting on a lock no one will release */
	if (exiting) return;
	EnterCriticalSection(&In_Lock);
	In_Trace = 0;
	if (In_Trace_File) { fclose(In_Trace_File); In_Trace_File = NULL; }
	LeaveCriticalSection(&In_Lock);
}
static BOOL WINAPI In_GetCursorPos(LPPOINT p) { FPUWATCH_HOOK("GetCursorPos"); In_Screen(p); In_Trace_Cursor(p); return TRUE; }
static DWORD WINAPI In_GetMessagePos(void)
{
	POINT p;
	FPUWATCH_HOOK("GetMessagePos");
	In_Screen(&p);
	return MAKELONG((short)p.x, (short)p.y);
}
static BOOL WINAPI In_SetCursorPos(int x, int y)
{
	POINT p; p.x = x; p.y = y;
	FPUWATCH_HOOK("SetCursorPos");
	if (In_Window) ScreenToClient(In_Window, &p);
	In_Cursor = p;
	return TRUE;
}
static HWND WINAPI In_GetForegroundWindow(void) { FPUWATCH_HOOK("GetForegroundWindow"); return In_Window; }
static HWND WINAPI In_GetActiveWindow(void) { FPUWATCH_HOOK("GetActiveWindow"); return In_Window; }
static SHORT WINAPI In_GetKeyState(int k) { BYTE s; FPUWATCH_HOOK("GetKeyState"); s = In_Keys[k & 0xFF]; return (SHORT)(((s & 0x80) ? 0x8000 : 0) | (s & 1)); }
static SHORT WINAPI In_GetAsyncKeyState(int k) { FPUWATCH_HOOK("GetAsyncKeyState"); return (SHORT)((In_Keys[k & 0xFF] & 0x80) ? 0x8000 : 0); }
static BOOL WINAPI In_ClipCursor(const RECT *r) { return TRUE; }
static BOOL WINAPI In_NoSetCursorPos(int x, int y) { return TRUE; }
/* At CreateDevice: the window the device draws to (the focus window, else D3DPRESENT_PARAMETERS' hDeviceWindow), its
   top-level one, which is the window the harness posts to (clientrun.find_window: the process's visible top-level
   window). A set-up line, before the first frame (appendix B.2) */
static void In_Device(HWND wnd)
{
	typedef HWND (WINAPI *GetAncestorType)(HWND, UINT);
	GetAncestorType ancestor;
	HWND root = NULL;
	if (!In_On || !wnd || !In_Lock_Ready) return;
	ancestor = (GetAncestorType)GetProcAddress(GetModuleHandleA("user32.dll"), "GetAncestor");
	if (ancestor) root = ancestor(wnd, 2 /* GA_ROOT */);
	if (!root) root = wnd;
	/* decided under the lock, so a window In_Take set is never overwritten while it lives: taken when there is none,
	   when it is gone (a device re-created on a new window), or when it is an earlier device's with no posted message
	   since; the same window again is silent */
	EnterCriticalSection(&In_Lock);
	In_Device_Window = root;
	if (In_Window != root && (!In_Window || !IsWindow(In_Window) || In_From_Device)) {
		In_Window = root;
		In_From_Device = 1;
		Log("input: window %p (the device's%s)\n", root, In_Taken ? "" : ", before any input");
	}
	LeaveCriticalSection(&In_Lock);
}
/* An environment variable into V (SIZE bytes): 1 when set and it fits; a longer value is refused, logged as a set-up
   line, and V left empty (GetEnvironmentVariableA leaves a too-small buffer as it was) */
static int In_Env(const char *name, char *v, DWORD size)
{
	DWORD got = GetEnvironmentVariableA(name, v, size);
	if (got >= size) Log("input: %s refused (%lu characters, at most %lu)\n", name, got - 1, size - 1);
	if (!got || got >= size) { v[0] = 0; return 0; }
	return 1;
}

static void Hook_Input(void)
{
	char v[8];
	unsigned char *base = (unsigned char *)GetModuleHandleA(NULL);
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	IMAGE_DATA_DIRECTORY *dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	IMAGE_IMPORT_DESCRIPTOR *imp;
	int hooked = 0, guard = 0;
	/* D3D8SHOT_INPUT=1: the virtual cursor and keyboard. D3D8SHOT_CURSOR=off (without it): only SetCursorPos and
	   ClipCursor become no-ops, so several clients side by side do not fight over the real cursor (the client
	   warps it back each frame, 0x431C30) */
	/* In_Lock is initialised in DllMain's DLL_PROCESS_ATTACH, before any thread of the program can call a hook */
	if (!In_Env("D3D8SHOT_INPUT", v, sizeof(v)) || v[0] != '1') {
		if (!In_Env("D3D8SHOT_CURSOR", v, sizeof(v)) || stricmp(v, "off") != 0) return;
		guard = 1;
	}
	In_Tag_Only = In_Env("D3D8SHOT_INPUT_TAG", v, sizeof(v)) && v[0] == '1';
	In_On = !guard;
	if (In_On && In_Env("D3D8SHOT_CURSORLOG", v, sizeof(v))) In_Trace = atoi(v);
	if (!dir->VirtualAddress) return;
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		IMAGE_THUNK_DATA *names, *funcs;
		if (stricmp((const char *)(base + imp->Name), "user32.dll") != 0) continue;
		if (!imp->OriginalFirstThunk) continue;
		names = (IMAGE_THUNK_DATA *)(base + imp->OriginalFirstThunk);
		funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk);
		for (; names->u1.AddressOfData; names++, funcs++) {
			const char *n;
			void *to = NULL;
			if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
			n = (const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names->u1.AddressOfData))->Name;
			if (guard) {
				if (!strcmp(n, "SetCursorPos")) to = (void *)In_NoSetCursorPos;
				else if (!strcmp(n, "ClipCursor")) to = (void *)In_ClipCursor;
			}
			else if (!strcmp(n, "GetMessageA")) { Real_GetMessageA = (GetMessageType)funcs->u1.Function; to = (void *)In_GetMessageA; }
			else if (!strcmp(n, "PeekMessageA")) { Real_PeekMessageA = (PeekMessageType)funcs->u1.Function; to = (void *)In_PeekMessageA; }
			else if (!strcmp(n, "GetCursorPos")) to = (void *)In_GetCursorPos;
			else if (!strcmp(n, "GetMessagePos")) to = (void *)In_GetMessagePos;
			else if (!strcmp(n, "SetCursorPos")) to = (void *)In_SetCursorPos;
			else if (!strcmp(n, "GetForegroundWindow")) to = (void *)In_GetForegroundWindow;
			else if (!strcmp(n, "GetActiveWindow")) to = (void *)In_GetActiveWindow;
			else if (!strcmp(n, "GetKeyState")) to = (void *)In_GetKeyState;
			else if (!strcmp(n, "GetAsyncKeyState")) to = (void *)In_GetAsyncKeyState;
			else if (!strcmp(n, "ClipCursor")) to = (void *)In_ClipCursor;
			if (to) { Patch((void **)&funcs->u1.Function, to); Log("input: hooked %s\n", n); hooked++; }
		}
	}
	if (guard) Log("input: cursor guard, %d user32 imports redirected\n", hooked);
	else Log("input: virtual input, %d user32 imports redirected; tagged input read%s\n", hooked,
		In_Tag_Only ? ", untagged dropped" : "");
}

/* D3D8SHOT_DESKTOP=off: the user's desktop is left alone while clients run (several side by side, a person working
   at the machine; tools/harness/deskguard.py watches it from outside). The program's own user32 imports:
   ShowWindow's activating commands become their non-activating twins (SW_SHOWNORMAL, SW_RESTORE, SW_SHOWDEFAULT ->
   SW_SHOWNOACTIVATE; SW_SHOW -> SW_SHOWNA; SW_MINIMIZE, SW_SHOWMINIMIZED -> SW_SHOWMINNOACTIVE), SetWindowPos gets
   SWP_NOACTIVATE, SetCapture and ReleaseCapture do nothing (the real mouse is never captured: the input is the
   posted, tagged one), and every top-level window is placed past the right edge of the virtual screen (its
   requested position plus Dk_X: CreateWindowExA, SetWindowPos, MoveWindow; the windows that exist when the proxy
   starts are moved there at once), and gets WS_EX_NOACTIVATE (the system never hands it the foreground when another
   window closes); a SetFocus that leaves the program in the foreground gives it back (Dk_SetFocus). The client's own coordinates (the posted messages, its client area) do not
   change; screen coordinates are moved by Dk_X. The launch's STARTUPINFO (SW_SHOWNOACTIVATE, deskguard.py) covers
   the program's first window, which comes before this proxy is loaded. */
typedef BOOL (WINAPI *ShowWindowType)(HWND, int);
typedef BOOL (WINAPI *SetWindowPosType)(HWND, HWND, int, int, int, int, UINT);
typedef BOOL (WINAPI *MoveWindowType)(HWND, int, int, int, int, BOOL);
typedef HWND (WINAPI *CreateWindowExAType)(DWORD, LPCSTR, LPCSTR, DWORD, int, int, int, int, HWND, HMENU, HINSTANCE,
	LPVOID);
static ShowWindowType Dk_Real_ShowWindow = NULL;
static SetWindowPosType Dk_Real_SetWindowPos = NULL;
static MoveWindowType Dk_Real_MoveWindow = NULL;
static CreateWindowExAType Dk_Real_CreateWindowExA = NULL;
static int Dk_X = 0;
static int Dk_Right = 0;	/* the virtual screen's right edge: a position already past it is the program's own copy of a moved one */
static unsigned Dk_Logged = 0;		/* one log line per kind of change */
static int Dk_Top(HWND h) { return h && !(GetWindowLongA(h, GWL_STYLE) & WS_CHILD); }
static void Dk_Once(unsigned bit, const char *what, int a, int b)
{
	if (Dk_Logged & bit) return;
	Dk_Logged |= bit;
	Log("desktop: %s %d -> %d\n", what, a, b);
}
static BOOL WINAPI Dk_ShowWindow(HWND h, int cmd)
{
	int to = cmd;
	switch (cmd) {
	case SW_SHOWNORMAL: case SW_RESTORE: case SW_SHOWDEFAULT: to = SW_SHOWNOACTIVATE; break;
	case SW_SHOW: to = SW_SHOWNA; break;
	case SW_MINIMIZE: case SW_SHOWMINIMIZED: to = SW_SHOWMINNOACTIVE; break;
	}
	if (to != cmd) Dk_Once(1u << (cmd & 15), "ShowWindow", cmd, to);
	return Dk_Real_ShowWindow(h, to);
}
static BOOL WINAPI Dk_SetWindowPos(HWND h, HWND after, int x, int y, int cx, int cy, UINT flags)
{
	if (Dk_Top(h) && !(flags & SWP_NOMOVE) && x < Dk_Right) { Dk_Once(1u << 16, "SetWindowPos x", x, x + Dk_X); x += Dk_X; }
	return Dk_Real_SetWindowPos(h, after, x, y, cx, cy, flags | SWP_NOACTIVATE);
}
static BOOL WINAPI Dk_MoveWindow(HWND h, int x, int y, int cx, int cy, BOOL repaint)
{
	if (Dk_Top(h) && x < Dk_Right) { Dk_Once(1u << 17, "MoveWindow x", x, x + Dk_X); x += Dk_X; }
	return Dk_Real_MoveWindow(h, x, y, cx, cy, repaint);
}
static HWND WINAPI Dk_CreateWindowExA(DWORD ex, LPCSTR cls, LPCSTR name, DWORD style, int x, int y, int cx, int cy,
	HWND parent, HMENU menu, HINSTANCE inst, LPVOID param)
{
	if (!(style & WS_CHILD) && x != CW_USEDEFAULT && x < Dk_Right) { Dk_Once(1u << 18, "CreateWindowExA x", x, x + Dk_X); x += Dk_X; }
	if (!(style & WS_CHILD)) ex |= 0x08000000L;		/* WS_EX_NOACTIVATE: never handed the foreground by the system */
	return Dk_Real_CreateWindowExA(ex, cls, name, style, x, y, cx, cy, parent, menu, inst, param);
}
typedef HWND (WINAPI *SetFocusType)(HWND);
static SetFocusType Dk_Real_SetFocus = NULL;
/* SetFocus activates the program's window, and when Windows lets any process take the foreground that makes the
   program the foreground process: the window that had it gets it back at once (mss32log.c Early_SetFocus does the same
   before this proxy is loaded) */
static HWND WINAPI Dk_SetFocus(HWND h)
{
	DWORD pid = 0, apid = 0, me = GetCurrentProcessId();
	HWND before = GetForegroundWindow(), after, r;
	if (before) GetWindowThreadProcessId(before, &pid);
	r = Dk_Real_SetFocus(h);
	after = GetForegroundWindow();
	if (after) GetWindowThreadProcessId(after, &apid);
	if (before && pid != me && apid == me && IsWindow(before)) {
		SetForegroundWindow(before);
		Log("desktop: SetFocus took the foreground: given back to %p\n", before);
	}
	return r;
}
static HWND WINAPI Dk_SetCapture(HWND h) { Dk_Once(1u << 19, "SetCapture (not taken)", 0, 0); return NULL; }
static BOOL WINAPI Dk_ReleaseCapture(void) { return TRUE; }
static BOOL CALLBACK Dk_Move_Existing(HWND h, LPARAM self)
{
	DWORD pid = 0, tid = GetWindowThreadProcessId(h, &pid);
	RECT r;
	if (pid != (DWORD)self) return TRUE;
	if (!(GetWindowLongA(h, GWL_STYLE) & WS_CHILD) && !(GetWindowLongA(h, GWL_EXSTYLE) & 0x08000000L)) {
		/* WS_EX_NOACTIVATE: when the foreground window closes, the system hands the foreground to the next visible
		   top-level window; never to this one (a window made before this proxy, without mss32log's early hook) */
		SetWindowLongA(h, GWL_EXSTYLE, GetWindowLongA(h, GWL_EXSTYLE) | 0x08000000L);
		Log("desktop: window %p made WS_EX_NOACTIVATE\n", h);
	}
	if (!IsWindowVisible(h) || !GetWindowRect(h, &r) || r.left >= Dk_Right) return TRUE;
	/* another thread's window is moved without waiting for that thread (it may be waiting on this one) */
	SetWindowPos(h, NULL, r.left + Dk_X, r.top, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
		| (tid == GetCurrentThreadId() ? 0 : SWP_ASYNCWINDOWPOS));
	Log("desktop: window %p moved from %ld, %ld to %ld, %ld\n", h, r.left, r.top, r.left + Dk_X, r.top);
	return TRUE;
}
static void Hook_Desktop(void)
{
	char v[8];
	unsigned char *base = (unsigned char *)GetModuleHandleA(NULL);
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	IMAGE_DATA_DIRECTORY *dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	IMAGE_IMPORT_DESCRIPTOR *imp;
	int hooked = 0;
	if (!GetEnvironmentVariableA("D3D8SHOT_DESKTOP", v, sizeof(v)) || stricmp(v, "off") != 0) return;
	/* past the right edge of every monitor: SM_XVIRTUALSCREEN + SM_CXVIRTUALSCREEN, and a margin */
	Dk_Right = GetSystemMetrics(76) + GetSystemMetrics(78);
	Dk_X = Dk_Right + 64;
	if (!dir->VirtualAddress) return;
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		IMAGE_THUNK_DATA *names, *funcs;
		if (stricmp((const char *)(base + imp->Name), "user32.dll") != 0) continue;
		if (!imp->OriginalFirstThunk) continue;
		names = (IMAGE_THUNK_DATA *)(base + imp->OriginalFirstThunk);
		funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk);
		for (; names->u1.AddressOfData; names++, funcs++) {
			const char *n;
			void *to = NULL;
			if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
			n = (const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names->u1.AddressOfData))->Name;
			if (!strcmp(n, "ShowWindow")) { Dk_Real_ShowWindow = (ShowWindowType)funcs->u1.Function; to = (void *)Dk_ShowWindow; }
			else if (!strcmp(n, "SetWindowPos")) { Dk_Real_SetWindowPos = (SetWindowPosType)funcs->u1.Function; to = (void *)Dk_SetWindowPos; }
			else if (!strcmp(n, "MoveWindow")) { Dk_Real_MoveWindow = (MoveWindowType)funcs->u1.Function; to = (void *)Dk_MoveWindow; }
			else if (!strcmp(n, "CreateWindowExA")) { Dk_Real_CreateWindowExA = (CreateWindowExAType)funcs->u1.Function; to = (void *)Dk_CreateWindowExA; }
			else if (!strcmp(n, "SetCapture")) to = (void *)Dk_SetCapture;
			else if (!strcmp(n, "SetFocus")) { Dk_Real_SetFocus = (SetFocusType)funcs->u1.Function; to = (void *)Dk_SetFocus; }
			else if (!strcmp(n, "ReleaseCapture")) to = (void *)Dk_ReleaseCapture;
			if (to) { Patch((void **)&funcs->u1.Function, to); hooked++; }
		}
	}
	Log("desktop: off (no activation, no capture, windows at x + %d), %d user32 imports redirected\n", Dk_X, hooked);
	EnumWindows(Dk_Move_Existing, (LPARAM)GetCurrentProcessId());
}

/* D3D8SHOT_FPUWATCH: the program's CoCreateInstance (COM loads a DLL and runs its setup) */
typedef LONG (WINAPI *CoCreateInstanceType)(const GUID *, void *, DWORD, const GUID *, void **);
static CoCreateInstanceType RealCoCreateInstance = NULL;
static LONG WINAPI Hook_CoCreateInstance(const GUID *clsid, void *outer, DWORD context, const GUID *iid, void **out)
{
	DWORD ra;
	WORD before;
	LONG hr;
	char name[48];
	FPUWATCH_RA(ra);
	Fpuwatch_Check("CoCreateInstance (entry)", ra);
	before = Fpuwatch_Word();
	hr = RealCoCreateInstance(clsid, outer, context, iid, out);
	_snprintf(name, sizeof(name) - 1, "{%08lX-%04X-%04X-%02X%02X-%02X%02X%02X%02X%02X%02X}", clsid->Data1, clsid->Data2,
		clsid->Data3, clsid->Data4[0], clsid->Data4[1], clsid->Data4[2], clsid->Data4[3], clsid->Data4[4], clsid->Data4[5],
		clsid->Data4[6], clsid->Data4[7]);
	name[sizeof(name) - 1] = 0;
	Fpuwatch_Load("CoCreateInstance", name, ra, before);
	return hr;
}

static void Hook_Com(void)
{
	unsigned char *base = (unsigned char *)GetModuleHandleA(NULL);
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	IMAGE_DATA_DIRECTORY *dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	IMAGE_IMPORT_DESCRIPTOR *imp;
	if (!Fpuwatch_On || !dir->VirtualAddress) return;
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		IMAGE_THUNK_DATA *names, *funcs;
		if (stricmp((const char *)(base + imp->Name), "ole32.dll") != 0 || !imp->OriginalFirstThunk) continue;
		names = (IMAGE_THUNK_DATA *)(base + imp->OriginalFirstThunk);
		funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk);
		for (; names->u1.AddressOfData; names++, funcs++) {
			if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
			if (strcmp((const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names->u1.AddressOfData))->Name,
					"CoCreateInstance") != 0) continue;
			RealCoCreateInstance = (CoCreateInstanceType)funcs->u1.Function;
			Patch((void **)&funcs->u1.Function, (void *)Hook_CoCreateInstance);
			Log("hooked the program's CoCreateInstance import (D3D8SHOT_FPUWATCH)\n");
		}
	}
}

static int Safety_On = 0, Safety_Auth = 0, Safety_Auth_Count = 0;		/* Hook_Safety patched the exe; authlogin.dll found and patched */
static void Safety_Auth_Patch(void);
static void Init(void)
{
	char path[MAX_PATH], log[MAX_PATH], frames[512];
	char *p;
	InitializeCriticalSection(&LogLock);
	if (!GetEnvironmentVariableA("D3D8SHOT_DIR", Dir, sizeof(Dir))) {
		GetCurrentDirectoryA(sizeof(Dir), Dir);
	}
	_snprintf(log, sizeof(log) - 1, "%s\\d3d8shot.log", Dir);
	log[sizeof(log) - 1] = 0;
	/* the stamps file first: LogFile is what Log() and D3D8Shot_Event test, so it is published only once both files
	   a line goes to are open (a client thread may log before Direct3DCreate8) */
	if (GetEnvironmentVariableA("D3D8SHOT_STAMPS", path, sizeof(path))) StampFile = fopen(path, "w");
	LogFile = fopen(log, "w");
	Init_Exe_Delta();
	if (GetEnvironmentVariableA("D3D8SHOT_DRAWTAG_SKIN", path, sizeof(path))) {
		char *comma = strchr(path, ',');
		DWORD lo = (DWORD)strtoul(path, NULL, 16);
		DWORD hi = comma ? (DWORD)strtoul(comma + 1, NULL, 16) : 0;
		if (hi > lo) {
			SkinLo = Rebase_Exe(lo);
			SkinHi = Rebase_Exe(hi);
		} else {
			SkinLo = SkinHi = 0;
		}
	}
	if (GetEnvironmentVariableA("D3D8SHOT_LOSE_AT", path, sizeof(path))) {
		char *colon = strchr(path, ':');
		LoseFrame = atoi(path);
		if (colon) LoseMs = (DWORD)atol(colon + 1);
	}
	if (!GetEnvironmentVariableA("D3D8SHOT_QUEUE", Queue, sizeof(Queue))) Queue[0] = 0;
	if (GetEnvironmentVariableA("D3D8SHOT_FRAMEMAP", path, sizeof(path))) {
		HANDLE map = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, 2 * sizeof(LONG), path);
		if (map) {
			FrameMap = (volatile LONG *)MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, 2 * sizeof(LONG));
			FrameMapLongs = 2;
			if (!FrameMap) {		/* an older harness's 4-byte block: the frame count, no hold */
				FrameMap = (volatile LONG *)MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, sizeof(LONG));
				FrameMapLongs = 1;
			}
		}
		if (!FrameMap) Log("schedule: no frame map %s (%lu)\n", path, GetLastError());
		else Log("schedule: frame map %s, %s\n", path, FrameMapLongs > 1 ? "the hold on (its limit from the harness)" : "no hold (4 bytes)");
	}
	if (GetEnvironmentVariableA("D3D8SHOT_HOLD_MAX", path, sizeof(path)) && atoi(path) > 0) HoldMax = atoi(path);
	if (Queue[0]) Log("schedule: input and shots by frame from %s\n", Queue);
	if (GetEnvironmentVariableA("D3D8SHOT_EVERY", frames, sizeof(frames))) Every = atoi(frames);
	if (GetEnvironmentVariableA("D3D8SHOT_MAX", frames, sizeof(frames))) Max = atoi(frames);
	if (GetEnvironmentVariableA("D3D8SHOT_FRAMES", frames, sizeof(frames))) {
		for (p = strtok(frames, ","); p && FrameCount < 64; p = strtok(NULL, ",")) {
			Frames[FrameCount++] = atoi(p);
		}
	}
	State_Init();		/* after D3D8SHOT_FRAMES: frame 1 may be listed */
	if (!GetEnvironmentVariableA("D3D8SHOT_TRIGGER", Trigger, sizeof(Trigger))) Trigger[0] = 0;
	{
		DWORD got = GetEnvironmentVariableA("D3D8SHOT_CREATOR_DIR", CreatorDir, sizeof(CreatorDir));
		if (got >= sizeof(CreatorDir)) {	/* too long: the buffer holds nothing usable; fail closed */
			CreatorDir[0] = 0;
			CreatorBad = 1;
			Log("D3D8SHOT_CREATOR_DIR: %lu characters, more than %u: the Creator's files are NOT redirected and every "
				"open of one fails\n", (unsigned long)got, (unsigned)sizeof(CreatorDir) - 1);
		} else if (!got) {
			CreatorDir[0] = 0;
		}	/* (no line when it works: the proxy's log stays as the stored runs' have it) */
	}
	{
		DWORD got = GetEnvironmentVariableW(L"D3D8SHOT_TITLE_TAG", TitleTag, 64);
		if (got == 0 || got >= 64) TitleTag[0] = 0;
	}
	if (GetEnvironmentVariableA("D3D8SHOT_CAMERAMAP", path, sizeof(path))) {
		HANDLE map = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, sizeof(CameraBlock), path);
		if (map) CameraMap = (CameraBlock *)MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, sizeof(CameraBlock));
		if (!CameraMap) Log("camera: no map %s (%lu)\n", path, GetLastError());
	}
	if (GetEnvironmentVariableA("D3D8SHOT_DUMP", frames, sizeof(frames))) {
		for (p = strtok(frames, ","); p && DumpCount < 64; p = strtok(NULL, ",")) {
			Dumps[DumpCount++] = atoi(p);
		}
	}
	if (GetEnvironmentVariableA("D3D8SHOT_STACK_AT", frames, sizeof(frames))) {
		for (p = strtok(frames, ","); p && StackWantCount < STACKAT_WANTS; p = strtok(NULL, ",")) {
			if (sscanf(p, "%d:%d", &StackWants[StackWantCount].Frame, &StackWants[StackWantCount].Draw) == 2) StackWantCount++;
			else Log("stackat: D3D8SHOT_STACK_AT '%s' is not FRAME:DRAW: ignored\n", p);
		}
	}
	if (GetEnvironmentVariableA("D3D8SHOT_DRAWTRACE", frames, sizeof(frames))) {
		Trace_Init(frames, Dir);
		if (TraceFile && GetEnvironmentVariableA("D3D8SHOT_DRAWTRACE_VERTS", frames, sizeof(frames)) && frames[0] == '1') {
			TraceVerts = 1;
			if (DumpCount == 0) Dumps[DumpCount++] = 0;		/* the buffers shadowed from the start, no frame dumped */
			Log("drawtrace: vertex hashes on (D3D8SHOT_DRAWTRACE_VERTS)\n");
		}
		if (TraceFile && GetEnvironmentVariableA("D3D8SHOT_DRAWTRACE_PEEK", frames, sizeof(frames))) {
			for (p = strtok(frames, ","); p && TracePeekCount < TRACE_PEEKS; p = strtok(NULL, ",")) {
				DWORD addr = 0;
				int len = 0;
				if (sscanf(p, "%lx:%d", &addr, &len) == 2 && addr && len > 0 && len <= 64) {
					addr = Rebase_Exe(addr);
					TracePeeks[TracePeekCount].Addr = addr;
					TracePeeks[TracePeekCount].Len = len;
					TracePeekCount++;
					Log("drawtrace: peek %08lx, %d bytes, each frame\n", addr, len);
				} else {
					Log("drawtrace: D3D8SHOT_DRAWTRACE_PEEK '%s' is not ADDR:LEN (LEN 1-64): ignored\n", p);
				}
			}
		}
	}
	if (GetEnvironmentVariableA("D3D8SHOT_LODTRACE", frames, sizeof(frames))) Lod_Init(frames, Dir);
	DrawLog = GetEnvironmentVariableA("D3D8SHOT_DRAWLOG", frames, sizeof(frames)) && frames[0] == '1';
	if (DrawLog) Log("draw log on (D3D8SHOT_DRAWLOG): a trigger shot is taken one frame later, with its JSON\n");
	if (GetEnvironmentVariableA("D3D8SHOT_STABLE", frames, sizeof(frames))) {
		StableFrames = atoi(frames);
		p = strchr(frames, ',');
		if (p) { StableMs = atoi(p + 1); p = strchr(p + 1, ','); }
		if (p) StableKind = atoi(p + 1);
		if (StableKind < 0 || StableKind > 2) StableKind = 1;
		if (Detclock_Mode() == 2) StableMs = 0;	/* the virtual clock: frames alone, so the event's frame repeats */
		if (StableFrames > 0) Log("draws-stable event on (D3D8SHOT_STABLE): %d frames, %d ms, kind %d\n", StableFrames, StableMs, StableKind);
	}
	if (StableFrames > 0 && GetEnvironmentVariableA("D3D8SHOT_STABLE_TRACE", path, sizeof(path))) StableTrace = fopen(path, "w");
	if (GetEnvironmentVariableA("D3D8SHOT_TEXLOG", frames, sizeof(frames)) && frames[0] == '1') {
		_snprintf(path, sizeof(path) - 1, "%s\\texlog.txt", Dir); path[sizeof(path) - 1] = 0;
		TexLog = fopen(path, "w");
	}
	GetSystemDirectoryA(path, sizeof(path));
	strcat(path, "\\d3d8.dll");
	Real = LoadLibraryA(path);
	if (Real) RealCreate = (CreateType)GetProcAddress(Real, "Direct3DCreate8");
	Log("d3d8shot: real %s = %p, Direct3DCreate8 = %p; every %d, %d listed frames, max %d\n", path, Real,
		RealCreate, Every, FrameCount, Max);
	Hook_Imports();
	Hook_Input();
	Hook_Desktop();
	Hook_Com();
	Safety_Auth_Patch();
}

/* Safety (D69), installed at DLL_PROCESS_ATTACH (the program imports d3d8.dll, so before its WinMain): the
   program's (and authlogin.dll's) DialogBoxParamA, MessageBoxA/W/ExA/IndirectA imports open nothing (a dialog answers IDOK, logged: the client's
   EULA / ROC text 0x847D20 and -MENU 0x846C90 dialogs go on; a message box's text is logged), unless
   D3D8SHOT_DIALOGS=1. And a first-chance vectored handler writes one 'CRASH:' line (the code, the faulting
   address, the exe's code addresses on the stack) and one 'CRASH regs:' line to d3d8shot.log before the
   program's own filter runs: tools/harness/symbolize.py names them with the exe's map. It only logs. */
typedef int (WINAPI *DialogBoxParamType)(HINSTANCE, LPCSTR, HWND, DLGPROC, LPARAM);
static int WINAPI Safe_DialogBoxParamA(HINSTANCE inst, LPCSTR tmpl, HWND parent, DLGPROC proc, LPARAM param)
{
	if (!Real) Init();
	if (((DWORD)tmpl >> 16) == 0) Log("DialogBoxParamA(resource %lu): not shown (D69), IDOK returned\n", (DWORD)tmpl);
	else Log("DialogBoxParamA(%s): not shown (D69), IDOK returned\n", tmpl);
	return IDOK;
}
/* The module a call came from, by its return address (the first argument's address less one word: every Safe_
   function is __stdcall, so the return address sits just below the arguments): the file name only. */
static const char *Safe_Caller(DWORD ret, char *buf, int size)
{
	MEMORY_BASIC_INFORMATION mbi;
	char path[MAX_PATH];
	const char *slash;
	buf[0] = 0;
	if (!VirtualQuery((void *)ret, &mbi, sizeof(mbi)) || !mbi.AllocationBase
			|| !GetModuleFileNameA((HMODULE)mbi.AllocationBase, path, sizeof(path))) {
		_snprintf(buf, size, "%08lX", ret);
		buf[size - 1] = 0;
		return buf;
	}
	slash = strrchr(path, '\\');
	_snprintf(buf, size, "%s", slash ? slash + 1 : path);
	buf[size - 1] = 0;
	return buf;
}
static void Safe_Box_Log(const char *api, DWORD ret, const char *caption, const char *text, UINT type)
{
	char who[MAX_PATH];
	Log("%s(\"%s\", \"%s\", type 0x%X) from %s: not shown (D69), IDOK returned\n", api, caption ? caption : "",
		text ? text : "", type, Safe_Caller(ret, who, sizeof(who)));
}
static int WINAPI Safe_MessageBoxA(HWND wnd, LPCSTR text, LPCSTR caption, UINT type)
{
	if (!Real) Init();
	Safe_Box_Log("MessageBoxA", *((DWORD *)&wnd - 1), caption, text, type);
	return IDOK;
}
static int WINAPI Safe_MessageBoxExA(HWND wnd, LPCSTR text, LPCSTR caption, UINT type, WORD lang)
{
	if (!Real) Init();
	Safe_Box_Log("MessageBoxExA", *((DWORD *)&wnd - 1), caption, text, type);
	return IDOK;
}
/* A wide string as UTF-8 (the log is UTF-8 text): cut at the buffer ("(truncated)" says so); one that does not
   convert is named by its length, never logged as an empty string. */
static const char *Safe_Wide(LPCWSTR w, char *out, int size)
{
	int len, wl, n;
	out[0] = 0;
	if (!w) return out;
	len = wl = lstrlenW(w);
	for (;;) {
		n = wl ? WideCharToMultiByte(CP_UTF8, 0, w, wl, out, size - 16, NULL, NULL) : 0;
		if (n > 0 || wl == 0) break;
		if (GetLastError() != ERROR_INSUFFICIENT_BUFFER) { wl = 0; break; }
		wl /= 2;
	}
	if (len && wl == 0) { _snprintf(out, size, "(text not convertible, %d wide chars)", len); out[size - 1] = 0; return out; }
	out[n] = 0;
	if (wl < len) strcat(out, " (truncated)");
	return out;
}
static int WINAPI Safe_MessageBoxW(HWND wnd, LPCWSTR text, LPCWSTR caption, UINT type)
{
	char t[1024], c[512];
	if (!Real) Init();
	Safe_Box_Log("MessageBoxW", *((DWORD *)&wnd - 1), Safe_Wide(caption, c, sizeof(c)), Safe_Wide(text, t, sizeof(t)), type);
	return IDOK;
}
/* MessageBoxIndirectA's text and caption may be string resource ids of p->hInstance */
static const char *Safe_Res(HINSTANCE inst, LPCSTR s, char *out, int size)
{
	DWORD id = (DWORD)s;
	if (!s) return "";
	if ((id >> 16) != 0) return s;
	if (LoadStringA(inst, id, out, size) > 0) return out;
	_snprintf(out, size, "(resource %lu)", id);
	out[size - 1] = 0;
	return out;
}
static int WINAPI Safe_MessageBoxIndirectA(const MSGBOXPARAMSA *p)
{
	char t[1024], c[512];
	if (!Real) Init();
	if (!p) return IDOK;
	/* the call's return address is the word below its one argument */
	Safe_Box_Log("MessageBoxIndirectA", *((DWORD *)&p - 1), Safe_Res(p->hInstance, p->lpszCaption, c, sizeof(c)),
		Safe_Res(p->hInstance, p->lpszText, t, sizeof(t)), p->dwStyle);
	return IDOK;
}

static DWORD Exe_Lo = 0, Exe_Hi = 0;
static LONG CALLBACK Safe_Crash_Log(EXCEPTION_POINTERS *info)
{
	static int count = 0;
	DWORD code = info->ExceptionRecord->ExceptionCode;
	CONTEXT *c = info->ContextRecord;
	char line[1024];
	int n, i, found = 0, r;
	unsigned *sp;
	const char *names[7] = { "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp" };
	DWORD regs[7];
	if (ShGuard && ShGuard == GetCurrentThreadId()) return EXCEPTION_CONTINUE_SEARCH;	/* the state hook's read */
	if ((code != EXCEPTION_ACCESS_VIOLATION && code != EXCEPTION_ILLEGAL_INSTRUCTION && code != EXCEPTION_INT_DIVIDE_BY_ZERO
			&& code != EXCEPTION_STACK_OVERFLOW && code != EXCEPTION_PRIV_INSTRUCTION) || count >= 4 || !LogFile) {
		return EXCEPTION_CONTINUE_SEARCH;
	}
	count++;
	n = sprintf(line, "CRASH: code %08lX at %08lX (address %08lX) stack:", code, (DWORD)c->Eip,
		code == EXCEPTION_ACCESS_VIOLATION ? (DWORD)info->ExceptionRecord->ExceptionInformation[1] : 0);
	sp = (unsigned *)c->Esp;
	for (i = 0; i < 2048 && found < 24 && n < (int)sizeof(line) - 12; i++) {
		if (IsBadReadPtr(sp + i, 4)) break;
		if (sp[i] >= Exe_Lo && sp[i] < Exe_Hi) { n += sprintf(line + n, " %08X", sp[i]); found++; }
	}
	Log("%s\n", line);
	regs[0] = c->Eax; regs[1] = c->Ebx; regs[2] = c->Ecx; regs[3] = c->Edx; regs[4] = c->Esi; regs[5] = c->Edi; regs[6] = c->Ebp;
	n = sprintf(line, "CRASH regs:");
	for (r = 0; r < 7; r++) {
		unsigned *p = (unsigned *)regs[r];
		n += sprintf(line + n, " %s=%08lX", names[r], regs[r]);
		if (regs[r] >= 0x10000 && !IsBadReadPtr(p, 16)) n += sprintf(line + n, "[%08X %08X %08X %08X]", p[0], p[1], p[2], p[3]);
	}
	Log("%s\n", line);
	fflush(LogFile);
	return EXCEPTION_CONTINUE_SEARCH;
}

typedef PVOID (WINAPI *AddVectoredHandlerType)(ULONG, LONG (CALLBACK *)(EXCEPTION_POINTERS *));
/* One module's user32 imports: the dialog and message box entries go to the Safe_ functions above. */
static char Safety_Names[160];
static int Safety_Patch_Module(unsigned char *base, int extra)
{
	int count = 0;
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	IMAGE_DATA_DIRECTORY *dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	IMAGE_IMPORT_DESCRIPTOR *imp;
	if (!dir->VirtualAddress) return 0;
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		IMAGE_THUNK_DATA *names, *funcs;
		if (stricmp((const char *)(base + imp->Name), "user32.dll") != 0) continue;
		if (!imp->OriginalFirstThunk) continue;
		names = (IMAGE_THUNK_DATA *)(base + imp->OriginalFirstThunk);
		funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk);
		for (; names->u1.AddressOfData; names++, funcs++) {
			const char *n;
			void *to = NULL;
			if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
			n = (const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names->u1.AddressOfData))->Name;
			if (!strcmp(n, "DialogBoxParamA")) to = (void *)Safe_DialogBoxParamA;
			else if (!strcmp(n, "MessageBoxA")) to = (void *)Safe_MessageBoxA;
			else if (extra && !strcmp(n, "MessageBoxW")) to = (void *)Safe_MessageBoxW;
			else if (extra && !strcmp(n, "MessageBoxExA")) to = (void *)Safe_MessageBoxExA;
			else if (extra && !strcmp(n, "MessageBoxIndirectA")) to = (void *)Safe_MessageBoxIndirectA;
			if (!to) continue;
			Patch((void **)&funcs->u1.Function, to);
			count++;
			if (extra && strlen(Safety_Names) + strlen(n) + 3 < sizeof(Safety_Names)) {
				if (Safety_Names[0]) strcat(Safety_Names, ", ");
				strcat(Safety_Names, n);
			}
		}
	}
	return count;
}

static void Hook_Safety(void)
{
	char v[8];
	unsigned char *base = (unsigned char *)GetModuleHandleA(NULL);
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	AddVectoredHandlerType add;
	Exe_Lo = (DWORD)base + nt->OptionalHeader.BaseOfCode;
	Exe_Hi = Exe_Lo + nt->OptionalHeader.SizeOfCode;
	add = (AddVectoredHandlerType)GetProcAddress(GetModuleHandleA("kernel32.dll"), "AddVectoredExceptionHandler");
	if (add) add(1, Safe_Crash_Log);
	if (GetEnvironmentVariableA("D3D8SHOT_DIALOGS", v, sizeof(v)) && v[0] == '1') return;
	Safety_Patch_Module(base, 0);		/* the exe: its two imports only, as before authlogin.dll (existing runs do not change) */
	Safety_On = 1;
	Safety_Auth_Patch();
}

/* authlogin.dll (the sign-in's HTTP answer and its message boxes) is patched the same way when it is loaded.
   Called at the proxy's attach (Hook_Safety) and again at the end of Init (the first Direct3DCreate8, when the
   exe has loaded more); the second call logs once whether it was found, as the log is not open at attach. A
   LoadLibrary of authlogin.dll after Init is NOT patched: its boxes would show. The log line says which. */
static void Safety_Auth_Patch(void)
{
	HMODULE auth;
	if (!Safety_On) return;
	if (!Safety_Auth && (auth = GetModuleHandleA("authlogin.dll")) != NULL) {
		Safety_Auth_Count = Safety_Patch_Module((unsigned char *)auth, 1);
		Safety_Auth = 1;
	}
	if (!LogFile) return;
	if (!Safety_Auth) Log("safety: authlogin.dll not loaded at init (a later LoadLibrary is not patched)\n");
	else if (!Safety_Auth_Count) Log("safety: authlogin.dll found, none of its imports patched\n");
	else Log("safety: authlogin.dll found, %d of its user32 imports patched (%s)\n", Safety_Auth_Count, Safety_Names);
}

void * WINAPI Direct3DCreate8(UINT version)
{
	void *d3d;
	if (!Real) Init();
	if (!RealCreate) return NULL;
	d3d = RealCreate(version);
	Log("Direct3DCreate8(%u) = %p\n", version, d3d);
	FPUWATCH_HOOK("Direct3DCreate8 (return)");
	if (d3d) {
		void **slot = &VT(d3d, SLOT_CREATEDEVICE);
		if (*slot != (void *)Hook_Create_Device) {
			RealCreateDevice = (CreateDeviceType)*slot;
			Patch(slot, (void *)Hook_Create_Device);
		}
	}
	return d3d;
}

/* The frame being drawn, numbered as the shots are (shot_NAME_<frame>: Presented + 1, the frame whose draws a
** draw log records): the mss32log proxy (mss32log.c) reads it for each audio event's "f". Exported by name
** (run_reference.py's .def). */
unsigned long WINAPI D3d8shot_Frame(void)
{
	return (unsigned long)(Presented + 1);
}

static void Detnet_Init(void);
static void Msgport_Init(void);
static void Panel_Init(void);
BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved)
{
	if (reason == DLL_PROCESS_ATTACH) {
		/* Stay loaded: the hooked vtable slots point here, and a program may free its d3d8.dll
		   (WW3D::Shutdown) while D3D objects are still used */
		char self[MAX_PATH];
		if (GetModuleFileNameA(inst, self, sizeof(self))) LoadLibraryA(self);
		InitializeCriticalSection(&In_Lock);		/* the virtual input's lock (In_Device, In_Take, the cursor trace) */
		In_Lock_Ready = 1;
		Sh_Attach();		/* the state hook's audio count (D3d8shot_Audio_Item), before a Miles call can be logged */
		Hook_Safety();
		Fpuwatch_Init();		/* before the clock layer, whose hooks check the word; off without D3D8SHOT_FPUWATCH */
		Detclock_Init(inst);
		Detnet_Init();		/* the test server redirect (detnet.c), off without DETNET_SERVER */
		Msgport_Init();		/* the message server's port (detnet.c), off without D3D8SHOT_MSGPORT */
		Panel_Init();		/* the web panel capture (d3d8shot_panel.c, C17), off without D3D8SHOT_PANELPROXY / _PANELLOG */
	}
	if (reason == DLL_PROCESS_DETACH) Fpuwatch_Exit();
	if (reason == DLL_PROCESS_DETACH) Detclock_Exit();
	if (reason == DLL_PROCESS_DETACH) State_Close();
	if (reason == DLL_PROCESS_DETACH) In_Close(reserved != NULL);
	if (reason == DLL_PROCESS_DETACH && LogFile) {
		Close_Dump();
		Trace_Close("at detach,");
		Lod_Close("at detach,");
		Log("detach: %d frames presented, %d saved\n", Presented, Saved);
		EnterCriticalSection(&LogLock);		/* no Log() is mid-write when the file goes */
		fclose(LogFile);
		LogFile = NULL;
		LeaveCriticalSection(&LogLock);
	}
	return TRUE;
}

#include "d3d8shot_ui.c"
#include "d3d8shot_state.c"
#include "detnet.c"
#include "d3d8shot_panel.c"	/* after detnet.c: its Dn_Slot, Dn_Hook and <wininet.h> */

#else	/* D3D8LOG_ONLY */

/*
** The log-only build's entry points (README.md "The log-only d3d8 proxy"). Exports: Direct3DCreate8 and
**   void __cdecl D3D8Log_Frame(int frame, const char *name)
** which the client calls on its render thread before the first draw of frame FRAME (the Present count + 1) to have
** that frame logged as <D3D8LOG_DIR>\dev_NAME_FFFFF.json ("d3d8shot-drawlog 2", the writer above). NAME is cleaned as
** a trigger's is. A call that cannot be honoured writes dev_NAME_FFFFF.error with one line saying why, and no log. An
** accepted call writes that .error file too ("no Present closed this log") and removes it once the log is written, so
** a client that dies in the frame leaves it. Without D3D8LOG_DIR nothing is hooked: the system's d3d8.dll only.
*/
static int				LogOn = 0;				/* D3D8LOG_DIR set and its log open: hooks are installed */
static void *			LogDevice = NULL;
static int				KeepError = 0;			/* the frame's .error file records a refused call: not removed */

static void Dev_Path(char *path, const char *name, int frame, const char *ext)
{
	_snprintf(path, MAX_PATH - 1, "%s\\dev_%s_%05d.%s", Dir, name, frame, ext);
	path[MAX_PATH - 1] = 0;
}

static void Dev_Error(const char *name, int frame, const char *why)
{
	char path[MAX_PATH];
	FILE *fp;
	Dev_Path(path, name, frame, "error");
	fp = fopen(path, "w");
	if (fp) {
		fprintf(fp, "%s\n", why);
		fclose(fp);
	}
	Log("frame %d: %s: %s%s\n", frame, name, why, fp ? "" : " (the .error file could not be written)");
}

void __cdecl D3D8Log_Frame(int frame, const char *name)
{
	char clean[64], path[MAX_PATH], why[200];
	int i;
	if (!LogOn) return;
	for (i = 0; name && i < (int)sizeof(clean) - 1; i++) {	/* a file name: letters, digits, '-' and '_' only */
		char c = name[i];
		if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' || c == '_')) break;
		clean[i] = c;
	}
	clean[i] = 0;
	if (!clean[0]) strcpy(clean, "shot");
	why[0] = 0;
	if (!LogDevice) {
		strcpy(why, "no device yet");
	} else if (frame != Presented + 1) {
		_snprintf(why, sizeof(why) - 1, "called for frame %d, but the frame being drawn is %d (Presents counted + 1)",
			frame, Presented + 1);
	} else if (LogAsked && strcmp(clean, TriggerName)) {
		_snprintf(why, sizeof(why) - 1, "a log of this frame is already open under the name %s", TriggerName);
	} else if (DrawsSeen) {
		_snprintf(why, sizeof(why) - 1, "%d draws of this frame were made before the call", DrawsSeen);
		if (LogAsked) LogAsked = 0;		/* the same name again: no log */
	}
	why[sizeof(why) - 1] = 0;
	if (why[0]) {
		Dev_Error(clean, frame, why);
		return;
	}
	if (LogAsked) return;				/* the same name again, before any draw */
	strcpy(TriggerName, clean);
	Hook_Draw_Log(LogDevice);			/* again: the runtime rewrites slots of its vtable copy */
	Dev_Path(path, clean, frame, "error");
	KeepError = GetFileAttributesA(path) != (DWORD)-1;
	if (!KeepError) Dev_Error(clean, frame, "no Present closed this log");
	LogAsked = 1;
}

static HRESULT STDMETHODCALLTYPE Hook_Present(void *dev, const RECT *src, const RECT *dst, HWND wnd, const void *dirty)
{
	Presented++;
	if (LogAsked) {
		char path[MAX_PATH];
		LogWritten = 0;
		Write_Draw_Log(Presented);
		if (!LogWritten) {
			Dev_Error(TriggerName, Presented, "the log could not be written whole");
		} else if (!KeepError) {
			Dev_Path(path, TriggerName, Presented, "error");
			DeleteFileA(path);
		}
		LogAsked = 0;
	}
	DrawsSeen = 0;
	BufFailed = 0;
	Start_Draw_Log(Presented + 1);
	Hook_Draw_Log(dev);					/* again: the runtime rewrites slots of its vtable copy */
	return RealPresent(dev, src, dst, wnd, dirty);
}

static HRESULT STDMETHODCALLTYPE Hook_Create_Device(void *d3d, UINT adapter, UINT type, HWND wnd, DWORD flags,
	void *params, void **device)
{
	HRESULT hr = RealCreateDevice(d3d, adapter, type, wnd, flags, params, device);
	Log("CreateDevice(adapter %u, type %u, flags %08lX) = %08lX\n", adapter, type, flags, hr);
	if (SUCCEEDED(hr) && device && *device) {
		void **slot = &VT(*device, SLOT_PRESENT);
		if (*slot != (void *)Hook_Present) {
			RealPresent = (PresentType)*slot;
			Patch(slot, (void *)Hook_Present);
		}
		LogDevice = *device;
		Start_Draw_Log(Presented + 1);
		Hook_Draw_Log(*device);
	}
	return hr;
}

static void Init(void)
{
	char path[MAX_PATH];
	DWORD n = GetSystemDirectoryA(path, MAX_PATH);
	if (!n || n > MAX_PATH - 16) return;
	strcat(path, "\\d3d8.dll");
	Real = LoadLibraryA(path);
	if (!Real) return;
	RealCreate = (CreateType)GetProcAddress(Real, "Direct3DCreate8");
	n = GetEnvironmentVariableA("D3D8LOG_DIR", Dir, sizeof(Dir));
	if (!n || n >= sizeof(Dir) - 90) return;			/* room for \dev_NAME_FFFFF.error */
	_snprintf(path, sizeof(path) - 1, "%s\\d3d8log.log", Dir);
	path[sizeof(path) - 1] = 0;
	InitializeCriticalSection(&LogLock);
	LogFile = fopen(path, "a");
	if (!LogFile) return;
	LogOn = 1;
	Log("d3d8log: the draw log alone (D3D8LOG_DIR)\n");
}

void * WINAPI Direct3DCreate8(UINT version)
{
	void *d3d;
	if (!Real) Init();
	if (!RealCreate) return NULL;
	d3d = RealCreate(version);
	if (d3d && LogOn) {
		void **slot = &VT(d3d, SLOT_CREATEDEVICE);
		Log("Direct3DCreate8(%u) = %p\n", version, d3d);
		if (*slot != (void *)Hook_Create_Device) {
			RealCreateDevice = (CreateDeviceType)*slot;
			Patch(slot, (void *)Hook_Create_Device);
		}
	}
	return d3d;
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved)
{
	if (reason == DLL_PROCESS_ATTACH) {
		/* Stay loaded: the hooked vtable slots point here, and a program may free its d3d8.dll while D3D objects are
		   still used */
		char self[MAX_PATH];
		if (GetModuleFileNameA(inst, self, sizeof(self))) LoadLibraryA(self);
	}
	return TRUE;
}
#endif	/* D3D8LOG_ONLY */
