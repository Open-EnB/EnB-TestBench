// Earth & Beyond client (reconstruction)
/*
** detclock: the clock layer of the deterministic test bed (docs/test-plan.md section 11, phases 0 and 1;
** docs/determinism-census.md holds what it found). Built into the d3d8shot proxy (run_reference.py build) and
** called from it: Detclock_Init at DLL_PROCESS_ATTACH, Detclock_Present at each Present, Detclock_Exit at detach.
**
** Environment:
**   D3D8SHOT_CLOCK  unset (or anything else): off, nothing is patched and nothing changes.
**                   census: the program's imports below are counted per thread and per caller, the real
**                   functions answer. virtual: counted the same, and the clock imports answer from the virtual
**                   clock (below). virtual-fast: the same, and the main thread's Sleep returns at once.
**                   census60: census, and Present paced to 60 a real second from the first (the real clock's control
**                   for fixed-frame shots: the same frames cover the same real time as a virtual run's).
**   D3D8SHOT_CLOCK_TRACE A-B: every hooked call of the main thread in frames A..B (1 = the frame before the first
**                   Present) to detclock_calls.txt: frame, function, caller, argument, the virtual ms before the call (to attribute a frame two runs
**                   disagree on: tools/harness/detcensus.py calls)
**   D3D8SHOT_CLOCK_REBASE FLAG,ORIGIN (hex): virtual only: Get_Milliseconds' origin (ORIGIN, its first reading,
**                   taken before the layer loads) set to the virtual clock's start when its first-call flag (FLAG) is
**                   0: retail B72FF8,BE3A6C, ours B72FF8,BE3A5C (detcensus.py barrier)
**   D3D8SHOT_CLOCK_NOADVANCE ADDR[,ADDR...] (hex): the main thread's timed waits whose caller's caller returns to one
**                   of these do not move the virtual clock (a spin on a lock another thread holds: retail 9CF013, ours
**                   9CF023, FastCriticalSectionClass::Thread_Safe_Set_Flag; below at No_Advance)
**   D3D8SHOT_CLOCK_LOADPRESENT PACKETS,FRAME (hex): virtual only: a Present made by the loading screen's render
**                   inside the packet loop does not move the virtual clock. SpaceClientClass::Process_Packets (retail
**                   0x7427C0) renders the loading view once per packet while the loading screen is up; on the real
**                   clock each such frame costs a millisecond or two, at 60 Hz a whole frame, so a sector entry of
**                   1000 recorded packets took 14 s of virtual time and the recording ran ahead of the client
**                   (docs/determinism-census.md, the flight). PACKETS: the return address after that call (retail
**                   742835), FRAME: the return address after SpaceClientClass::Render's own call of it (retail
**                   7446FD, the frame's loading render, which keeps its step). The nearer of the two on the stack
**                   above the Present decides (below at Load_Present)
**   (always, virtual) the main thread's sleeps and timed waits called from Miles (mss32*, *.m3d, *.asi, *.flt) do
**                   not move the virtual clock either: Miles waiting for its own timer thread (Miles_Wait, below)
**   D3D8SHOT_BARRIER_LOADER SITE,QUEUE (hex): the frame barrier for the texture loader (phase 2, below). SITE: the
**                   return address in LoaderThreadClass::Thread_Function after its Switch_Thread call (the loader's
**                   wait, the census's ra2), QUEUE: the address of _BackgroundQueue's root node (empty when its Next
**                   points at itself). Retail 94A070,C01280; ours (client-exact) 94A080,C00FA0 (its map and code)
**   D3D8SHOT_BARRIER_EXIT START[,START...] (hex): one-shot worker threads with this start address (the address
**                   CreateThread is given: retail's LandClass::Lightmap_Thread is reached through its thunk 40C39C,
**                   0x46E01E) finish at the first Present after they were created (below)
**   D3D8SHOT_BARRIER_RELEASE START,SITE[,SITE...] (hex): virtual only: the WWAudio delayed-release thread's passes at
**                   Presents (below). START: WWAudioThreadsClass::Delayed_Release_Thread_Proc (the _beginthread start),
**                   SITE: the return addresses after its two WaitForSingleObject(event, 2000 + rand() % 1000) calls.
**                   Retail 9FBA30,9FBA57,9FBB49; ours (client-exact) 9FBA40,9FBA67,9FBB59
**   D3D8SHOT_DIR    where detclock.json (the census), detclock_frames.txt (one line per Present) and detclock.log go
**
** Reach. The import tables of the program and of every module loaded from the program's folder (its DLLs: binkw32,
** Mss32, authlogin, BrowserEngine, the Miles providers *.asi / *.m3d), those loaded now and those loaded later
** (LoadLibraryA/W, LoadLibraryExA/W and FreeLibrary are hooked in the same modules and the module list walked again
** after each). System modules are never patched: the driver's, Miles' system and Windows' own threads read the real
** clock. GetProcAddress (the same modules) hands out the hooks for the clock, sleep and wait functions, so a module
** that looks one up dynamically gets the hook too. A slot whose value is not the system function (another hook,
** e.g. d3d8shot's own GetProcAddress for D3D8SHOT_NOREGISTER, installed later over ours) is left alone.
**   kernel32: GetTickCount, QueryPerformanceCounter / Frequency, GetSystemTime, GetSystemTimeAsFileTime,
**             GetSystemTimePreciseAsFileTime (the current UCRT's _ftime), GetLocalTime, GetTimeZoneInformation, Sleep, SleepEx, WaitForSingleObject, WaitForMultipleObjects,
**             CreateThread (the static CRT's _beginthread calls it: client.exe 0xA26C2C passes threadstart and its
**             _tiddata, whose +0x48 is the real start, recorded as the thread's crt_start)
**   winmm:    timeGetTime          user32: GetMessageTime
**   virtual, the program's own imports only, outside the census: GetDiskFreeSpaceA, GetComputerNameA, GetUserNameA
**             and the GetCurrentProcessId after them answer constants (the random key seed, at Patch_Seed)
** The clock is reached from d3d8.dll's DLL_PROCESS_ATTACH: client.exe loads D3D8.DLL in WW3D::Init (dx8wrapper.cpp,
** WinMain 0x526DE0); WinMain's one earlier clock read (StartupTickCount = GetTickCount(), 0xBDBE4C) is never read
** back (client.py refs: its only reference is that write).
**
** The virtual clock (D3D8SHOT_CLOCK=virtual). Time is a count of units of 1/60000 s, starting at 0 at Init:
**   - the main thread's Sleep(n) / SleepEx(n, FALSE) adds n ms. It still sleeps n real ms (virtual-fast: returns at
**     once, after a real Sleep(0) to yield): the retail client's main loop sleeps 6 times in a whole world_entry
**     run, one of them WinMain's 4000 ms after the splash (0x526DE0+0x4D6), and the harness needs that real time
**     (msglisten connects to the client's debug channel during it: without it e2e misses 'Server initialized &
**     ready to go', 2026-12-15);
**   - the main thread's WaitForSingleObject / WaitForMultipleObjects with a finite timeout t > 0 adds t, whatever
**     the wait's result (the wait itself stays real). Without it the world's load never ended (2026-12-15): while
**     the sector initializes, SpaceClientClass::Render (0x744690) returns before drawing, so no Present comes, and
**     the main loop only cycles through ThreadClass::Switch_Thread's WaitForSingleObject(event, 1) (0x9DF050);
**   - each Present moves it to the next frame boundary (a multiple of 1000 units: exactly 60 Hz, no 16 ms steps),
**     except the loading screen's Presents from the packet loop (D3D8SHOT_CLOCK_LOADPRESENT), which leave it;
**   - a spin guard: the main thread's 10000th clock read since the last advance adds 1 ms (a loop that polls the
**     clock without sleeping or presenting would otherwise never end). It is deterministic when the main thread's
**     path is; detclock_frames.txt counts its advances per frame.
** Other threads read the same clock and never move it; their Sleep and waits stay real.
** Pacing (virtual, not virtual-fast): at each Present, when the virtual clock is ahead of the real time since Init,
** the main thread sleeps until the real time catches up, so the virtual clock never runs ahead of the wall clock
** (the network and the harness's waits are real: 2026-12-15, unpaced, the login screen ran at 1155 frames a
** second, 19 virtual seconds a real one). It changes no virtual value, only how fast the frames come.
** The frame barrier (D3D8SHOT_BARRIER_LOADER): the texture loader runs one task a loop and waits 1 ms between loops
** (LoaderThreadClass::Thread_Function 0x949FA0, ThreadClass::Switch_Thread 0x9DF050). Its thread is the first whose
** WaitForSingleObject has SITE above it; while it is in that wait it is parked (in no other: a FastCriticalSection's
** spin inside a task waits through the same Switch_Thread, with the task off the queue, and is not parked; nor is a
** loader that left the wait between the barrier's reads, LoaderWakes). At each Present and before each of
** the main thread's timed waits and sleeps moves the clock, the main thread waits until the loader is parked and the
** background queue is empty: every task queued until then is loaded before the virtual clock moves, so the
** foreground step (TextureLoader::Update, main thread) finds the same tasks done at the same frame in every run. A
** wait over GIVEUP_MS (10 real seconds; 2 until 2026-12-16) is given up (counted, logged with every thread's place).
** One-shot workers (D3D8SHOT_BARRIER_EXIT): LandClass::Update_Lightmap_Threaded (0x46DDD0) creates its worker and
** polls WaitForSingleObject(thread, 0) every frame, the first time right after CreateThread. Such a thread finishes,
** as the main thread sees it, exactly at the first Present after its creation: a zero-timeout wait on its handle in
** the frame it was created answers WAIT_TIMEOUT without asking; at the next Present the main thread waits until it
** has exited (bounded, 10 s), so every later poll finds it done.
** The release barrier (D3D8SHOT_BARRIER_RELEASE, 2026-12-16): WWAudioThreadsClass::Delayed_Release_Thread_Proc
** (retail 0x9FBA30, wwaudio Threads.cpp) loops on WaitForSingleObject(event, 2000 + rand() % 1000) and each pass frees
** the sounds whose release time (virtual: Add_Delayed_Release_Object's TIMEGETTIME() + delay) has passed. A 3D sound's
** destructor hands its attached render object (an HLOD with particle emitters) to Release_Later, which the main
** thread's WWAudioClass::On_Frame_Update flushes: so the frame at which those objects leave the scene was the frame
** the thread happened to wake in real time (play1: ours at 3275, retail 3269; the LOD optimizer's inputs and the
** particle batches parted from there). Under the barrier the thread's wait at a SITE counts virtual ms: it is due at
** BASE + its timeout, BASE being the clock when it was created (its first wait; the main thread's CreateThread call,
** read before the thread runs) or when its last pass was let go. It stays parked (a real wait on its event and the
** layer's own) until a Present of the main thread finds the clock at or past that: the main thread then lets it go and
** waits (real time, GIVEUP_MS at most, a give-up logged) until it is parked again or gone. So every pass, and every
** Release_Later it makes, falls at the same Present in every run and in every exe. Its event (End_Delayed_Release_
** Thread, at shutdown) still ends it at once. rand() is the static CRT's per-thread one (_getptd()->_holdrand, set to
** 1 by _initptd in _beginthread: 0xA2E19E), so the timeouts are 2041, 2467, 2334, ... in every run. A thread created
** and not yet parked is waited for (bounded) at the next Present, so its first deadline is known before it can pass.
** Each pass is logged: "release: pass N at frame F, virtual V ms (due D, timeout T ms): parked again after R ms"
** (detcensus.py releases compares runs).
** Watchdog: a thread of the layer's own; when no Present has come for 20 real seconds (after the first), each
** thread's EIP and the return addresses on its stack (those in patched modules) go to detclock.log, with the owners
** of the layer's lock and of the loader lock: where a hang is. Up to 3 dumps, 30 s apart. Not while the harness
** holds the program at a Present (Detclock_Hold, d3d8shot.c's hold).
** The main thread: the thread of DLL_PROCESS_ATTACH (WinMain's, which loads D3D8.DLL), checked at the first
** Present: when Present comes from another thread, that thread becomes the main thread (logged).
** The clocks read from it: timeGetTime and GetTickCount 0x60000000 ms + elapsed (above any real uptime under 18 days,
** so a value read before Init is never ahead of it); QueryPerformanceFrequency 3000000, QueryPerformanceCounter 50
** per unit; GetSystemTime(AsFileTime) 2004-03-16 12:00:00 UTC + elapsed; GetLocalTime the same (the time zone is
** UTC: GetTimeZoneInformation answers bias 0, TIME_ZONE_ID_UNKNOWN); GetMessageTime the virtual milliseconds.
**
** Output. detclock.json, rewritten every 300 Presents and at detach (an e2e run kills the client by PID: the last
** rewrite is what remains). It is written over itself through one handle (no .tmp and rename: a new file every 300
** Presents for the host's on-access scanner), so it is for reading once the program has ended, as its readers do
** (detrun's health line, baseline.py's copy, detcensus.py). It holds: the modules patched, every thread (start
** address, crt_start, creator, whether it ran before Init, the process's whole thread list from a snapshot), and per
** (function, thread, caller, outer caller)
** the count and, for Sleep / waits, the zero, INFINITE and finite-ms sums; and per_module: each patched module's
** hooked calls (by the caller ra's module) per function, every module listed with its total, 0 included, and the
** calls from outside them apart (detclock.log repeats it every 3000 Presents and at exit: "calls at Present N from
** MODULE: TOTAL (function count, ...)"; detcensus.py modules --expect-zero is the gate on a module's calls).
** A second module of the program's folder (EnB-Next's enb_vfs.dll) is patched and counted as client.exe is: every
** decision is by thread (MainTid, LoaderTid, RelTid) or by an exact return address (SITE, the no-advance and release
** sites, the load-present words), never by module, but for Miles' own waits (Miles_Wait: the caller's module name),
** so a hooked call from it moves the virtual clock, the spin guard, FrameCalls and the barrier exactly as the same call
** from client.exe would. The one place a module's load address entered a run's record, the frame hash (FrameHash,
** detclock_frames.txt), names the caller so that a module relocated by ASLR hashes the same
** in every run: client.exe's by its file VA (ra - ExeDelta, which is ra when un-relocated and stays identical
** across ASLR bases), any other module's by its identity and the
** RVA (its name's FNV-1a ^ (ra - base)). Every client.exe virtual-address switch (D3D8SHOT_BARRIER_LOADER,
** D3D8SHOT_BARRIER_EXIT, D3D8SHOT_BARRIER_RELEASE, D3D8SHOT_CLOCK_NOADVANCE, D3D8SHOT_CLOCK_REBASE,
** D3D8SHOT_CLOCK_LOADPRESENT) is rebased at Init by ExeDelta = loaded_exe_base - disk_ImageBase (0 when not
** relocated, leaving non-ASLR builds bit-identical). "relocated" (per_module, detclock.log) compares the base with the
** ImageBase in the module's file on disk: ASLR rewrites the in-memory header's to the random base. The file is read
** late, with no lock held (Read_Disk_Bases at the main thread's Present): Patch_All runs under the loader lock (at
** Init, inside DllMain) and must do no file I/O; until the read, "relocated" is null.
** "ra" is the return address of the call;
** "ra2" the first word above it on the stack that is a return address in a patched module (preceded by a call
** instruction): the caller's caller when the caller is a small wrapper such as Get_Milliseconds 0x4A3B40.
** tools/harness/detcensus.py names them (client.py for retail, the map for ours). detclock_frames.txt: per Present
** the frame, the virtual ms, the main thread's hooked calls in the frame (count and an FNV hash of their (function,
** caller) sequence), its Sleep ms, the spin guard's advances and the other threads' calls: two runs are compared
** line by line to find the first frame where they part. Each Present's line is flushed at that Present (one handle,
** one write a frame): the harness ends a session with taskkill /F, which skips DLL_PROCESS_DETACH and Detclock_Exit,
** so a buffer flushed only every 300 Presents lost the session's last frames. detclock.json is still rewritten every
** 300 Presents and at exit: its counts can stop up to 299 Presents short of the frame record's.
**
** C89 for VC6; no SDK beyond windows.h and tlhelp32.h.
*/

#include <windows.h>
#include <tlhelp32.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "detclock.h"
#include "fpuwatch.h"

enum {
	F_TIMEGETTIME, F_GETTICKCOUNT, F_QPC, F_QPF, F_GETSYSTEMTIME, F_GETSYSTEMTIMEASFILETIME, F_GETLOCALTIME,
	F_GETTIMEZONEINFORMATION, F_GETMESSAGETIME, F_SLEEP, F_SLEEPEX, F_WAITFORSINGLEOBJECT, F_WAITFORMULTIPLEOBJECTS,
	F_CREATETHREAD, F_LOADLIBRARYA, F_LOADLIBRARYW, F_LOADLIBRARYEXA, F_LOADLIBRARYEXW, F_FREELIBRARY,
	F_GETPROCADDRESS, F_GETSYSTEMTIMEPRECISEASFILETIME, F_COUNT
};

/* family: 0 kernel32, 1 winmm, 2 user32; clock: a read of the clock (the spin guard counts it); dyn: handed out
   by GetProcAddress */
typedef struct {
	const char *name;
	int family, clock, dyn;
	void *hook;
	void *real;
} Func;

static const char *Families[3] = { "kernel32", "winmm", "user32" };

#define MODULES		48
typedef struct {
	DWORD base, lo, hi, size;
	DWORD disk_base;		/* ImageBase in its file on disk (0: not read): loaded elsewhere, it was relocated (a clash, or
							   ASLR, which also rewrites the in-memory header's ImageBase, so only the file says) */
	int disk_state;			/* 0: the file not read yet (Read_Disk_Bases, outside every lock), 1 read, -1 unreadable */
	WCHAR path[MAX_PATH];	/* its file, from the loader's list */
	unsigned long tag;		/* FNV-1a of its name, lower case: its identity in the frame hash */
	int exe;				/* the program's own module */
	int dead;
	char name[64];
	DWORD calls[F_COUNT];	/* the hooked calls whose caller (ra) is in it, per function: the per-module census */
} Module;

#define THREADS		256
typedef struct {
	DWORD tid, start, crt_start, creator, param;
	int before, created;
	DWORD calls;
} Thread;

#define ENTRIES		16384
typedef struct {
	DWORD ra, ra2;
	short fn, thread, ramod, ra2mod;
	DWORD count, zero, inf;
	double ms;
} Entry;

#define DYNS		64
typedef struct {
	int fn;
	DWORD ra;
	DWORD count;
	int mod;				/* the caller's patched module when it asked (-1: none), so ra_where names it after an unload */
} Dyn;

#define U_PER_MS		60
#define U_PER_FRAME		1000
#define QPF_HZ			3000000
#define QPC_PER_U		50
#define START_MS		0x60000000UL
#define SPIN			10000

static int				Mode = 0;
static int				FastSleep = 0;		/* virtual-fast */
static int				Pace60 = 0;			/* census60 */
static HMODULE			Self = NULL;
static CRITICAL_SECTION	Lock;
static DWORD			Tls = TLS_OUT_OF_INDEXES;
static char				Dir[MAX_PATH];
static WCHAR			ExeDir[MAX_PATH];
static int				ExeDirLen = 0;
static DWORD			ExeBase = 0;
static DWORD			ExeDiskBase = 0;
static LONG				ExeDelta = 0;		/* loaded exe base minus PE file ImageBase (0 when not relocated) */
static FILE *			LogFile = NULL;
static FILE *			FrameFile = NULL;
static Func				Funcs[F_COUNT];
static Module			Modules[MODULES];
static int				ModuleCount = 0;
static DWORD			OtherCalls[F_COUNT];	/* hooked calls from outside every patched module (a dynamic hook's caller) */
static Thread			Threads[THREADS];
static int				ThreadCount = 0, ThreadLost = 0;
static Entry			Entries[ENTRIES];
static int				EntryCount = 0, EntryLost = 0;
static Dyn				Dyns[DYNS];
static int				DynCount = 0;
static DWORD			MainTid = 0;
static int				MainChecked = 0;
static DWORD			Presents = 0;
static unsigned __int64	Now = 0;			/* units of 1/60000 s since Init */
static volatile unsigned long StepMs = 0;	/* Now in whole ms as the last frame point's step left it (Detclock_Step_Ms) */
static unsigned __int64	Epoch = 0;			/* FILETIME of 2004-03-16 12:00:00 UTC */
static DWORD			SpinReads = 0;
static DWORD			SpinAdvances = 0, SpinTotal = 0;
static DWORD			SleepAdvanceMs = 0;
static unsigned __int64	PresentAdvance = 0, SleepAdvance = 0;
static DWORD			FrameCalls = 0, FrameOther = 0, FrameSleepMs = 0;
static unsigned long	FrameHash = 2166136261UL;
static DWORD			OffPresentCalls = 0;
static FILE *			CallFile = NULL;
static LARGE_INTEGER	RealFreq, RealStart;
static DWORD			LoaderSite = 0, LoaderQueue = 0, LoaderTid = 0;
static volatile LONG	LoaderParked = 0;
static volatile LONG	LoaderWakes = 0;		/* the loader's returns from its SITE wait (the barrier's check is stable across none) */
static int				LoaderAtSite = 0;		/* the loader's current WaitForSingleObject is at SITE (set by Count_Locked) */
static DWORD			LoaderSpins = 0;		/* the loader's waits elsewhere: a lock spin inside a task, not parked */
static DWORD			BarrierWaits = 0, BarrierTimeouts = 0, BarrierCalls = 0;
static double			BarrierMs = 0;
static DWORD			FrameBarrierWaits = 0;
#define EXITS			8
#define WORKERS			16
static DWORD			ExitStarts[EXITS];
static int				ExitStartCount = 0;
typedef struct {
	HANDLE handle, dup;
	DWORD created;		/* Presents when it was created */
} Worker;
static Worker			Workers[WORKERS];
static int				WorkerCount = 0;
static DWORD			WorkerWaits = 0, WorkerTimeouts = 0, WorkerEarly = 0, WorkerCreated = 0;
static volatile LONG	WatchPresents = 0;
static volatile LONG	WatchHeld = 0;			/* Detclock_Hold: the harness holds the program at a Present */
static DWORD			TraceFrom = 0, TraceTo = 0;
static DWORD			LoadPacketsRa = 0, LoadFrameRa = 0;	/* D3D8SHOT_CLOCK_LOADPRESENT */
static DWORD			LoadPresents = 0, FramePresents = 0;	/* Presents decided by each of the two */
static DWORD			LoadDepthMin = 0xFFFFFFFF, LoadDepthMax = 0, FrameDepthMin = 0xFFFFFFFF, FrameDepthMax = 0;
/* D3D8SHOT_BARRIER_RELEASE (the release barrier) */
#define RELSITES		4
static DWORD			RelStart = 0, RelSites[RELSITES];
static int				RelSiteCount = 0;
static HANDLE			RelGo = NULL;		/* auto-reset: the main thread lets the parked thread go */
static DWORD			RelTid = 0;			/* the thread (its first wait at a SITE) */
static DWORD			RelCreator = 0;		/* the thread that created it (0: not seen created) */
static DWORD			RelBornFrame = 0;
static unsigned __int64	RelBorn = 0;		/* the clock at its creation: its first wait's base */
static unsigned __int64	RelBase = 0;		/* the clock when its last pass was let go: the next wait's base */
static unsigned __int64	RelDue = 0;			/* when its current wait is due */
static DWORD			RelTimeout = 0;
static volatile LONG	RelParked = 0;
static volatile LONG	RelGone = 0;
static DWORD			RelWaits = 0, RelPasses = 0, RelGiveUps = 0, RelBirthWaits = 0;
static double			RelMs = 0;

typedef LONG (WINAPI *NtQueryInformationThreadType)(HANDLE, int, void *, ULONG, ULONG *);
typedef HANDLE (WINAPI *OpenThreadType)(DWORD, BOOL, DWORD);
typedef LONG (WINAPI *LdrLockType)(ULONG, ULONG *, ULONG *);
typedef LONG (WINAPI *LdrUnlockType)(ULONG, ULONG);
typedef BOOL (WINAPI *GetModuleHandleExAType)(DWORD, LPCSTR, HMODULE *);
static NtQueryInformationThreadType	NtQueryInformationThread_ = NULL;
static OpenThreadType				OpenThread_ = NULL;
static LdrLockType					LdrLockLoaderLock_ = NULL;
static LdrUnlockType				LdrUnlockLoaderLock_ = NULL;
static GetModuleHandleExAType		GetModuleHandleExA_ = NULL;

static void Write_Census(void);
static void Barrier(void);
static void Dump_Threads(const char *why);
static void Workers_Finish(void);
static DWORD WaitForSingleObject_Real(HANDLE h, DWORD ms);

/* ------------------------------------------------------------------------------------------------------------ */

static void Clog(const char *format, ...)
{
	va_list va;
	if (!LogFile) return;
	va_start(va, format);
	vfprintf(LogFile, format, va);
	va_end(va);
	fflush(LogFile);
}

static DWORD Rebase_Exe(DWORD addr)
{
	return addr ? addr + (DWORD)ExeDelta : 0;
}

static void Patch(void **slot, void *value)
{
	DWORD old;
	VirtualProtect(slot, sizeof(void *), PAGE_EXECUTE_READWRITE, &old);
	*slot = value;
	VirtualProtect(slot, sizeof(void *), old, &old);
}

/* p..p+n readable, asked of VirtualQuery: no exception (d3d8shot's first-chance handler logs every access violation
   as a CRASH line, IsBadReadPtr's included) */
static int Readable(const void *p, DWORD n)
{
	MEMORY_BASIC_INFORMATION mi;
	if (!VirtualQuery(p, &mi, sizeof(mi)) || mi.State != MEM_COMMIT) return 0;
	if (mi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) return 0;
	return (DWORD)p + n <= (DWORD)mi.BaseAddress + mi.RegionSize;
}

static DWORD Stack_Base(void)
{
	DWORD base;
	__asm {
		mov eax, fs:[4]
		mov base, eax
	}
	return base;
}

static int Module_Of(DWORD v)
{
	int i;
	for (i = 0; i < ModuleCount; i++) {
		if (!Modules[i].dead && v >= Modules[i].lo && v < Modules[i].hi) return i;
	}
	return -1;
}

/* v is a return address: the bytes before it are a call (rel32, [disp32], reg, [reg], [reg+disp8], [reg+disp32]) */
static int Looks_Like_Return(DWORD v, int mod)
{
	const unsigned char *b = (const unsigned char *)v;
	if (v < Modules[mod].lo + 7) return 0;
	if (b[-5] == 0xE8) return 1;
	if (b[-6] == 0xFF && b[-5] == 0x15) return 1;
	if (b[-2] == 0xFF && (b[-1] & 0x38) == 0x10 && ((b[-1] & 0xC0) == 0xC0 || ((b[-1] & 0xC0) == 0 && (b[-1] & 7) != 4 && (b[-1] & 7) != 5))) return 1;
	if (b[-3] == 0xFF && (b[-2] & 0x38) == 0x10 && (b[-2] & 0xC0) == 0x40 && (b[-2] & 7) != 4) return 1;
	if (b[-4] == 0xFF && (b[-3] & 0x38) == 0x10 && (b[-3] & 0xC0) == 0x40 && (b[-3] & 7) == 4) return 1;
	if (b[-6] == 0xFF && (b[-5] & 0x38) == 0x10 && (b[-5] & 0xC0) == 0x80 && (b[-5] & 7) != 4) return 1;
	return 0;
}

/* ------------------------------------------------------------------------------------------------------------ */
/* threads */

static DWORD Start_Of(HANDLE h)
{
	DWORD start = 0;
	if (NtQueryInformationThread_) NtQueryInformationThread_(h, 9, &start, sizeof(start), NULL);	/* ThreadQuerySetWin32StartAddress */
	return start;
}

static int Find_Thread(DWORD tid, int add)
{
	int i;
	for (i = 0; i < ThreadCount; i++) if (Threads[i].tid == tid) return i;
	if (!add) return -1;
	if (ThreadCount >= THREADS) { ThreadLost++; return THREADS - 1; }
	memset(&Threads[ThreadCount], 0, sizeof(Thread));
	Threads[ThreadCount].tid = tid;
	return ThreadCount++;
}

/* under Lock: this thread's slot */
static int Thread_Slot(void)
{
	int slot = (int)TlsGetValue(Tls);
	DWORD tid;
	if (slot) return slot - 1;
	tid = GetCurrentThreadId();
	slot = Find_Thread(tid, 1);
	if (!Threads[slot].start) Threads[slot].start = Start_Of(GetCurrentThread());
	TlsSetValue(Tls, (void *)(slot + 1));
	return slot;
}

/* ------------------------------------------------------------------------------------------------------------ */
/* the census: one call counted; returns the virtual time after the spin guard (under Lock) */

static void Count_Locked(int fn, DWORD *raslot, int nargs, DWORD arg, int kind)
{
	DWORD ra = raslot[0], ra2 = 0, top = Stack_Base(), h;
	DWORD *p;
	int slot, ramod, ra2mod = -1, i;
	Entry *e;
	slot = Thread_Slot();
	ramod = Module_Of(ra);
	for (i = 0, p = raslot + 1 + nargs; i < 12 && (DWORD)(p + 1) <= top; i++, p++) {
		int m = Module_Of(*p);
		if (m >= 0 && *p != ra && Looks_Like_Return(*p, m)) { ra2 = *p; ra2mod = m; break; }
	}
	Threads[slot].calls++;
	if (ramod >= 0) Modules[ramod].calls[fn]++;
	else OtherCalls[fn]++;
	if (LoaderSite && !LoaderTid && fn == F_WAITFORSINGLEOBJECT && ra2 == LoaderSite && Threads[slot].tid != MainTid) {
		LoaderTid = Threads[slot].tid;
		Clog("barrier: the texture loader is thread %lu (its wait at %08lX)\n", LoaderTid, ra);
	}
	if (LoaderTid && fn == F_WAITFORSINGLEOBJECT && Threads[slot].tid == LoaderTid) {
		LoaderAtSite = ra2 == LoaderSite;
		if (!LoaderAtSite && ++LoaderSpins <= 64)
			Clog("barrier: the loader waits mid-task at frame %lu (%08lX above it, a lock spin): not parked\n", Presents + 1, ra2);
	}
	h = (ra * 2654435761UL) ^ (ra2 * 40503UL) ^ ((DWORD)fn << 20) ^ ((DWORD)slot << 8);
	h ^= h >> 15;
	for (i = 0; i < ENTRIES; i++) {
		e = &Entries[(h + i) & (ENTRIES - 1)];
		if (!e->count) {
			if (EntryCount >= ENTRIES * 7 / 8) { EntryLost++; e = NULL; break; }
			e->ra = ra; e->ra2 = ra2; e->fn = (short)fn; e->thread = (short)slot;
			e->ramod = (short)ramod; e->ra2mod = (short)ra2mod;
			EntryCount++;
			break;
		}
		if (e->ra == ra && e->ra2 == ra2 && e->fn == fn && e->thread == slot) break;
	}
	if (i == ENTRIES) { EntryLost++; e = NULL; }
	if (e) {
		e->count++;
		if (kind == 1) {				/* a wait or sleep: arg is its ms */
			if (arg == 0) e->zero++;
			else if (arg == INFINITE) e->inf++;
			else e->ms += arg;
		}
	}
	if (Threads[slot].tid == MainTid) {
		unsigned char k[8];
		/* the caller: client.exe's by its file VA (ra - ExeDelta, equal to ra when un-relocated and identical across
		   ASLR bases), any other module's by its identity and RVA (name tag ^ (ra - base)): the same in every run
		   wherever the loader put it (ASLR, a clash) */
		DWORD hra = ramod >= 0
			? (Modules[ramod].exe ? (ra - (DWORD)ExeDelta) : ((ra - Modules[ramod].base) ^ Modules[ramod].tag))
			: ra;
		FrameCalls++;
		memcpy(k, &hra, 4);
		k[4] = (unsigned char)fn; k[5] = (unsigned char)(arg & 0xFF); k[6] = (unsigned char)((arg >> 8) & 0xFF); k[7] = 0;
		for (i = 0; i < 8; i++) { FrameHash ^= k[i]; FrameHash *= 16777619UL; }
		if (CallFile && Presents + 1 >= TraceFrom && Presents + 1 <= TraceTo) {
			fprintf(CallFile, "%lu %s %08lX %08lX %lu %.3f\n", Presents + 1, Funcs[fn].name, ra, ra2, arg,
				(double)(__int64)Now / U_PER_MS);
		}
		if (Mode == 2 && Funcs[fn].clock && ++SpinReads >= SPIN) {
			Now += U_PER_MS;
			SpinReads = 0;
			SpinAdvances++;
			SpinTotal++;
		}
	}
	else FrameOther++;
}

static unsigned __int64 Count(int fn, DWORD *raslot, int nargs, DWORD arg, int kind)
{
	unsigned __int64 now;
	DWORD err = GetLastError();
	if (Fpuwatch_On) Fpuwatch_Check(Funcs[fn].name, raslot[0]);		/* every hooked time read, sleep, wait */
	EnterCriticalSection(&Lock);
	Count_Locked(fn, raslot, nargs, arg, kind);
	now = Now;
	LeaveCriticalSection(&Lock);
	SetLastError(err);
	return now;
}

static DWORD Virtual_Ms(unsigned __int64 now)
{
	return START_MS + (DWORD)(now / U_PER_MS);
}

static void Virtual_FileTime(unsigned __int64 now, FILETIME *ft)
{
	unsigned __int64 t = Epoch + now * 500 / 3;			/* 100 ns per 1/60000 s: 166.67 */
	ft->dwLowDateTime = (DWORD)t;
	ft->dwHighDateTime = (DWORD)(t >> 32);
}

/* ------------------------------------------------------------------------------------------------------------ */
/* the hooks. RA_SLOT: the address of the return address (the word below the first argument; for the functions
   without one, [ebp + 4]: a function with inline assembly keeps its EBP frame in VC6) */

#define REAL(f, type)	((type)Funcs[f].real)

static DWORD WINAPI H_timeGetTime(void)
{
	DWORD *ra;
	unsigned __int64 now;
	__asm {
		lea eax, [ebp + 4]
		mov ra, eax
	}
	now = Count(F_TIMEGETTIME, ra, 0, 0, 0);
	if (Mode == 2) return Virtual_Ms(now);
	return REAL(F_TIMEGETTIME, DWORD (WINAPI *)(void))();
}

static DWORD WINAPI H_GetTickCount(void)
{
	DWORD *ra;
	unsigned __int64 now;
	__asm {
		lea eax, [ebp + 4]
		mov ra, eax
	}
	now = Count(F_GETTICKCOUNT, ra, 0, 0, 0);
	if (Mode == 2) return Virtual_Ms(now);
	return REAL(F_GETTICKCOUNT, DWORD (WINAPI *)(void))();
}

static LONG WINAPI H_GetMessageTime(void)
{
	DWORD *ra;
	unsigned __int64 now;
	__asm {
		lea eax, [ebp + 4]
		mov ra, eax
	}
	now = Count(F_GETMESSAGETIME, ra, 0, 0, 0);
	if (Mode == 2) return (LONG)Virtual_Ms(now);
	return REAL(F_GETMESSAGETIME, LONG (WINAPI *)(void))();
}

static BOOL WINAPI H_QueryPerformanceCounter(LARGE_INTEGER *c)
{
	unsigned __int64 now = Count(F_QPC, ((DWORD *)&c) - 1, 1, 0, 0);
	if (Mode == 2) {
		if (!c) return FALSE;
		c->QuadPart = (__int64)(now * QPC_PER_U);
		return TRUE;
	}
	return REAL(F_QPC, BOOL (WINAPI *)(LARGE_INTEGER *))(c);
}

static BOOL WINAPI H_QueryPerformanceFrequency(LARGE_INTEGER *f)
{
	Count(F_QPF, ((DWORD *)&f) - 1, 1, 0, 0);
	if (Mode == 2) {
		if (!f) return FALSE;
		f->QuadPart = QPF_HZ;
		return TRUE;
	}
	return REAL(F_QPF, BOOL (WINAPI *)(LARGE_INTEGER *))(f);
}

static void WINAPI H_GetSystemTimeAsFileTime(FILETIME *ft)
{
	unsigned __int64 now = Count(F_GETSYSTEMTIMEASFILETIME, ((DWORD *)&ft) - 1, 1, 0, 0);
	if (Mode == 2) { Virtual_FileTime(now, ft); return; }
	REAL(F_GETSYSTEMTIMEASFILETIME, void (WINAPI *)(FILETIME *))(ft);
}

/* the current UCRT's _ftime (and its system clock) reads the precise time, looked up with GetProcAddress: without
   this hook an exe built with it (the port's) reads the real wall clock under --det */
static void WINAPI H_GetSystemTimePreciseAsFileTime(FILETIME *ft)
{
	unsigned __int64 now = Count(F_GETSYSTEMTIMEPRECISEASFILETIME, ((DWORD *)&ft) - 1, 1, 0, 0);
	if (Mode == 2) { Virtual_FileTime(now, ft); return; }
	REAL(F_GETSYSTEMTIMEPRECISEASFILETIME, void (WINAPI *)(FILETIME *))(ft);
}

static void WINAPI H_GetSystemTime(SYSTEMTIME *st)
{
	unsigned __int64 now = Count(F_GETSYSTEMTIME, ((DWORD *)&st) - 1, 1, 0, 0);
	if (Mode == 2) {
		FILETIME ft;
		Virtual_FileTime(now, &ft);
		FileTimeToSystemTime(&ft, st);
		return;
	}
	REAL(F_GETSYSTEMTIME, void (WINAPI *)(SYSTEMTIME *))(st);
}

static void WINAPI H_GetLocalTime(SYSTEMTIME *st)
{
	unsigned __int64 now = Count(F_GETLOCALTIME, ((DWORD *)&st) - 1, 1, 0, 0);
	if (Mode == 2) {
		FILETIME ft;
		Virtual_FileTime(now, &ft);
		FileTimeToSystemTime(&ft, st);		/* the time zone is UTC */
		return;
	}
	REAL(F_GETLOCALTIME, void (WINAPI *)(SYSTEMTIME *))(st);
}

static DWORD WINAPI H_GetTimeZoneInformation(TIME_ZONE_INFORMATION *tz)
{
	static const char utc[] = "Coordinated Universal Time";
	Count(F_GETTIMEZONEINFORMATION, ((DWORD *)&tz) - 1, 1, 0, 0);
	if (Mode == 2) {
		int i;
		if (!tz) return (DWORD)-1;
		memset(tz, 0, sizeof(*tz));
		for (i = 0; utc[i] && i < 31; i++) {
			tz->StandardName[i] = (WCHAR)utc[i];
			tz->DaylightName[i] = (WCHAR)utc[i];
		}
		return 0;		/* TIME_ZONE_ID_UNKNOWN: no daylight saving */
	}
	return REAL(F_GETTIMEZONEINFORMATION, DWORD (WINAPI *)(TIME_ZONE_INFORMATION *))(tz);
}

static int Main_Sleep(DWORD ms)
{
	DWORD err;
	if (Mode != 2 || ms == INFINITE || GetCurrentThreadId() != MainTid) return 0;
	err = GetLastError();
	Barrier();
	EnterCriticalSection(&Lock);
	Now += (unsigned __int64)ms * U_PER_MS;
	SleepAdvance += (unsigned __int64)ms * U_PER_MS;
	SleepAdvanceMs += ms;
	FrameSleepMs += ms;
	SpinReads = 0;
	LeaveCriticalSection(&Lock);
	REAL(F_SLEEP, void (WINAPI *)(DWORD))(FastSleep ? 0 : ms);
	SetLastError(err);
	return 1;
}

/* How long a barrier waits in real time for a thread before it gives up (counted, logged with every thread's place:
   real time let in). 2 s until 2026-12-16: under a loaded host (16 CPU burners beside 10 clients, #36) one loader
   task took longer, and the give-up let that run's main thread on before the task was done. Not every give-up is a
   slow host: EnB-Next's transitional build gave up at Present 26408 of the default set in every run, and retail runs
   elsewhere (975, 2866, 28338): a main thread waiting at the barrier inside a lock spin while it held the lock the
   loader needed (resolved: a no-advance wait no longer waits at the barrier, Main_Wait_Ex). The thread dump at a
   give-up (detclock.log) is there to say which thread holds what */
#define GIVEUP_MS	10000

/* the loader parked at SITE with nothing queued. Parked is read between two reads of the wake count: a loader that
   left its wait between the reads of Parked and of the queue (and took the last task: the queue then empty, the
   loader at work) is not taken for idle */
static int Loader_Idle(void)
{
	LONG w = LoaderWakes;
	return LoaderParked && *(volatile DWORD *)LoaderQueue == LoaderQueue && LoaderWakes == w;
}

/* the frame barrier: the main thread waits until the loader is parked with nothing queued (real time, bounded) */
static void Barrier(void)
{
	LARGE_INTEGER t0, t;
	int spins = 0;
	if (!LoaderTid || !LoaderQueue || GetCurrentThreadId() != MainTid) return;
	BarrierCalls++;
	if (Loader_Idle()) return;
	BarrierWaits++;
	FrameBarrierWaits++;
	QueryPerformanceCounter(&t0);
	for (;;) {
		REAL(F_SLEEP, void (WINAPI *)(DWORD))(spins++ < 50 ? 0 : 1);
		if (Loader_Idle()) break;
		QueryPerformanceCounter(&t);
		if ((t.QuadPart - t0.QuadPart) * 1000 / RealFreq.QuadPart > GIVEUP_MS) {
			BarrierTimeouts++;
			Clog("barrier: the loader not parked after %d s at Present %lu (parked %ld, queue %s): given up\n", GIVEUP_MS / 1000, Presents,
				LoaderParked, *(volatile DWORD *)LoaderQueue == LoaderQueue ? "empty" : "not empty");
			if (BarrierTimeouts <= 3) Dump_Threads("barrier: given up");
			break;
		}
	}
	QueryPerformanceCounter(&t);
	BarrierMs += (double)((t.QuadPart - t0.QuadPart) * 1000) / (double)RealFreq.QuadPart;
}

/* the one-shot workers: at a Present, every one created before it has exited */
static void Workers_Finish(void)
{
	Worker done[WORKERS];
	int i, n = 0, count;
	if (!WorkerCount) return;
	EnterCriticalSection(&Lock);			/* the list taken (only the main thread adds or removes), waited on unlocked: */
	count = WorkerCount;					/* a worker's own hooked calls take Lock */
	memcpy(done, Workers, count * sizeof(Worker));
	LeaveCriticalSection(&Lock);
	for (i = 0; i < count; i++) {
		Worker *w = &done[i];
		if (WaitForSingleObject_Real(w->dup, 0) != WAIT_OBJECT_0) {
			WorkerWaits++;
			if (WaitForSingleObject_Real(w->dup, 10000) != WAIT_OBJECT_0) {
				WorkerTimeouts++;
				Clog("barrier: worker %p not done 10 s after Present %lu: left\n", w->handle, Presents);
				done[n++] = *w;
				continue;
			}
		}
		CloseHandle(w->dup);
	}
	EnterCriticalSection(&Lock);
	memmove(Workers + n, Workers + count, (WorkerCount - count) * sizeof(Worker));
	memcpy(Workers, done, n * sizeof(Worker));
	WorkerCount = n + (WorkerCount - count);
	LeaveCriticalSection(&Lock);
}

/* a main-thread zero-timeout wait on a worker created in this frame: WAIT_TIMEOUT without asking (1), else 0 */
static int Worker_Early(HANDLE h, DWORD ms)
{
	int i, early = 0;
	if (!WorkerCount || ms != 0 || GetCurrentThreadId() != MainTid) return 0;
	EnterCriticalSection(&Lock);
	for (i = 0; i < WorkerCount; i++) {
		if (Workers[i].handle == h && Workers[i].created == Presents) { early = 1; WorkerEarly++; break; }
	}
	LeaveCriticalSection(&Lock);
	return early;
}

/* D3D8SHOT_CLOCK_NOADVANCE: return addresses (the wait's caller's caller, found in the first 12 words above the
   wait's arguments) whose main-thread timed waits do not move the virtual clock: a spin on a lock another thread
   holds (retail FastCriticalSectionClass::Thread_Safe_Set_Flag's Switch_Thread, 9CF013; ours 9CF023), whose count is
   the other thread's real timing, not the program's pacing (docs/determinism-census.md, the world's residue 4) */
#define NOADVANCES	8
static DWORD			NoAdvance[NOADVANCES];
static int				NoAdvanceCount = 0;
static DWORD			NoAdvanceHits = 0;

static int No_Advance(DWORD *raslot, int nargs)
{
	DWORD *p, top = Stack_Base();
	int i, k;
	if (!NoAdvanceCount) return 0;
	for (i = 0, p = raslot + 1 + nargs; i < 12 && (DWORD)(p + 1) <= top; i++, p++) {
		for (k = 0; k < NoAdvanceCount; k++) if (*p == NoAdvance[k]) return 1;
	}
	return 0;
}

/* Miles' own waits on the main thread (2026-12-16, builder jitter): AIL_close_stream, from
   SoundStreamHandleClass::End_Sample (retail 0xA03320), sometimes Sleep(1)s inside Miles (mss32r.dll+0x219ED) until
   Miles' timer thread (real time) has left the stream's service; one ts_account run of five did, at frame 13192, and
   its in-frame clock reads were 1 ms on from there (a UV mapper 1 ulp apart at the next shot). The count is Miles'
   thread's timing, not the program's pacing: such a sleep or timed wait whose caller is in a Miles module waits at the
   barrier but does not move the clock (a no-advance wait does neither, Main_Wait_Ex) */
static int Miles_Wait(DWORD ra)
{
	int m = Module_Of(ra), n;
	const char *name;
	if (m < 0) return 0;
	name = Modules[m].name;
	n = (int)strlen(name);
	if (!_strnicmp(name, "mss32", 5)) return 1;
	return n > 4 && (!_stricmp(name + n - 4, ".m3d") || !_stricmp(name + n - 4, ".asi") || !_stricmp(name + n - 4, ".flt"));
}

/* the main thread's timed wait: the virtual clock moves by its timeout (the wait stays real); a Miles wait (above)
   only passes the barrier; a no-advance wait (a lock spin, advance -1) neither moves the clock nor waits at the
   barrier. The barrier is there so that what was queued is loaded before the clock moves, and this clock does not
   move; waiting there made a cycle: the main thread, holding SimpleFileFactoryClass::Get_File's CriticalSection,
   spins once on FastAllocatorGeneral's lock and waits at the barrier for a loader blocked on that CriticalSection
   (EnterCriticalSection, not hooked: never parked): 10 s and a give-up (2026-12-17, EnB-Next de9724ac9 at Presents
   976 and 28338; before, EnB-Next at 26408, retail at 975, 2866, 24019, 28338) */
static void Main_Wait_Ex(DWORD ms, int advance)
{
	DWORD err;
	if (Mode != 2 || ms == 0 || ms == INFINITE || GetCurrentThreadId() != MainTid) return;
	err = GetLastError();
	if (advance >= 0) Barrier();
	if (advance <= 0) {
		EnterCriticalSection(&Lock);
		NoAdvanceHits++;
		LeaveCriticalSection(&Lock);
		Clog("no-advance wait %lu ms at frame %lu\n", ms, Presents + 1);
		SetLastError(err);
		return;
	}
	EnterCriticalSection(&Lock);
	Now += (unsigned __int64)ms * U_PER_MS;
	SleepAdvance += (unsigned __int64)ms * U_PER_MS;
	SleepAdvanceMs += ms;
	FrameSleepMs += ms;
	SpinReads = 0;
	LeaveCriticalSection(&Lock);
	SetLastError(err);
}

/* D3D8SHOT_CLOCK_LOADPRESENT: whether this Present is the loading screen's render inside the packet loop
   (SpaceClientClass::Process_Packets), which does not move the virtual clock. The stack above the Present is
   scanned for the first word that is either return address: PACKETS (the packet loop's call of the loading view's
   Render) or FRAME (SpaceClientClass::Render's call of it, the frame's own loading render). Both calls reach the
   Present through the same functions (LoadingViewClass::Render, UIViewClass::Render, WW3D::End_Render ...), so the
   live return address sits at the same depth for both; a stale copy of the other word below it would show as a
   second depth in the census's load_present depths (one depth each is what the runs measured). */
#define LOADSCAN		4096	/* words */

static int Load_Present(void)
{
	DWORD *p, top = Stack_Base(), i;
	if (!LoadPacketsRa) return 0;
	__asm { mov p, esp }
	for (i = 0; i < LOADSCAN && (DWORD)(p + 1) <= top; i++, p++) {
		if (*p == LoadPacketsRa) {
			if (i < LoadDepthMin) LoadDepthMin = i;
			if (i > LoadDepthMax) LoadDepthMax = i;
			return 1;
		}
		if (LoadFrameRa && *p == LoadFrameRa) {
			if (i < FrameDepthMin) FrameDepthMin = i;
			if (i > FrameDepthMax) FrameDepthMax = i;
			FramePresents++;
			return 0;
		}
	}
	return 0;
}

static DWORD WaitForSingleObject_Real(HANDLE h, DWORD ms)
{
	return REAL(F_WAITFORSINGLEOBJECT, DWORD (WINAPI *)(HANDLE, DWORD))(h, ms);
}

static void WINAPI H_Sleep(DWORD ms)
{
	Count(F_SLEEP, ((DWORD *)&ms) - 1, 1, ms, 1);
	if (Miles_Wait(((DWORD *)&ms)[-1])) Main_Wait_Ex(ms, 0);
	else if (Main_Sleep(ms)) return;
	REAL(F_SLEEP, void (WINAPI *)(DWORD))(ms);
}

static DWORD WINAPI H_SleepEx(DWORD ms, BOOL alertable)
{
	Count(F_SLEEPEX, ((DWORD *)&ms) - 1, 2, ms, 1);
	if (Miles_Wait(((DWORD *)&ms)[-1])) Main_Wait_Ex(ms, 0);
	else if (!alertable && Main_Sleep(ms)) return 0;
	return REAL(F_SLEEPEX, DWORD (WINAPI *)(DWORD, BOOL))(ms, alertable);
}

/* ------------------------------------------------------------------------------------------------------------ */
/* the release barrier (D3D8SHOT_BARRIER_RELEASE; the header says why) */

/* a jmp rel32 thunk's target (incremental linking), else v */
static DWORD Thunk_Target(DWORD v)
{
	const unsigned char *b = (const unsigned char *)v;
	if (v && Readable(b, 5) && b[0] == 0xE9) return v + 5 + *(const LONG *)(b + 1);
	return v;
}

static int Release_Site(DWORD ra)
{
	int i;
	for (i = 0; i < RelSiteCount; i++) if (RelSites[i] == ra) return 1;
	return 0;
}

/* the release thread's wait at a SITE: due BASE + ms (virtual); parked until the main thread lets it go (WAIT_TIMEOUT,
   its pass runs) or its event comes (the program ends it: the real wait's answer) */
static DWORD Release_Wait(HANDLE h, DWORD ms, DWORD ra)
{
	HANDLE hs[2];
	DWORD r, tid = GetCurrentThreadId(), err = GetLastError();
	unsigned __int64 base;
	int first = 0;
	EnterCriticalSection(&Lock);
	if (RelTid && RelTid != tid) {			/* another thread at the site: not ours to hold */
		LeaveCriticalSection(&Lock);
		SetLastError(err);
		return WaitForSingleObject_Real(h, ms);
	}
	if (!RelTid) {
		RelTid = tid;
		first = 1;
		base = RelCreator ? RelBorn : Now;
	}
	else base = RelBase;
	RelDue = base + (unsigned __int64)ms * U_PER_MS;
	RelTimeout = ms;
	RelWaits++;
	LeaveCriticalSection(&Lock);
	if (first) {
		Clog("release: the delayed-release thread is %lu (its wait at %08lX), created by thread %lu at frame %lu; first due "
			"%.3f ms (timeout %lu ms)%s\n", tid, ra, RelCreator, RelBornFrame, (double)(__int64)RelDue / U_PER_MS,
			ms, RelCreator == 0 ? " (not seen created: its base is the clock at its first wait, which is not exact)" :
			RelCreator != MainTid ? " (created off the main thread: its base is not exact)" : "");
	}
	InterlockedExchange((LONG *)&RelParked, 1);
	hs[0] = h;
	hs[1] = RelGo;
	SetLastError(err);
	r = REAL(F_WAITFORMULTIPLEOBJECTS, DWORD (WINAPI *)(DWORD, const HANDLE *, BOOL, DWORD))(2, hs, FALSE, INFINITE);
	if (r == WAIT_OBJECT_0 + 1) return WAIT_TIMEOUT;		/* let go (the main thread cleared RelParked) */
	err = GetLastError();
	InterlockedExchange((LONG *)&RelParked, 0);
	InterlockedExchange((LONG *)&RelGone, 1);
	Clog("release: the thread's wait answered %lu at frame %lu (its event: the program ends it)\n", r, Presents);
	SetLastError(err);
	return r;
}

/* a real wait (GIVEUP_MS at most) until the release thread is parked again or gone; 0 on a give-up */
static int Release_Parked_Wait(LARGE_INTEGER *t0)
{
	LARGE_INTEGER t;
	int spins = 0;
	for (;;) {
		if (RelParked || RelGone) return 1;
		REAL(F_SLEEP, void (WINAPI *)(DWORD))(spins++ < 50 ? 0 : 1);
		QueryPerformanceCounter(&t);
		if ((t.QuadPart - t0->QuadPart) * 1000 / RealFreq.QuadPart > GIVEUP_MS) return RelParked || RelGone;
	}
}

/* at the main thread's Present, after the clock moved: a thread created and not yet parked is waited for; a parked
   one whose wait is due is let go, and waited for until it is parked again */
static void Release_Pass(void)
{
	LARGE_INTEGER t0, t;
	int due;
	unsigned __int64 when, deadline;
	DWORD n, timeout;
	double ms;
	if (!RelGo || GetCurrentThreadId() != MainTid || RelGone) return;
	if (RelCreator && !RelTid) {
		RelBirthWaits++;
		QueryPerformanceCounter(&t0);
		if (!Release_Parked_Wait(&t0)) {
			RelGiveUps++;
			Clog("release: the thread created at frame %lu not parked %d s after Present %lu: given up\n", RelBornFrame, GIVEUP_MS / 1000, Presents);
		}
	}
	EnterCriticalSection(&Lock);
	due = RelTid && !RelGone && RelParked && Now >= RelDue;
	if (due) {
		InterlockedExchange((LONG *)&RelParked, 0);
		RelBase = Now;
		RelPasses++;
	}
	when = Now;
	deadline = RelDue;
	timeout = RelTimeout;
	n = RelPasses;
	LeaveCriticalSection(&Lock);
	if (!due) return;
	QueryPerformanceCounter(&t0);
	SetEvent(RelGo);
	due = Release_Parked_Wait(&t0);
	QueryPerformanceCounter(&t);
	ms = (double)((t.QuadPart - t0.QuadPart) * 1000) / (double)RealFreq.QuadPart;
	RelMs += ms;
	if (!due) RelGiveUps++;
	Clog("release: pass %lu at frame %lu, virtual %.3f ms (due %.3f, timeout %lu ms): %s after %.2f ms\n", n, Presents,
		(double)(__int64)when / U_PER_MS, (double)(__int64)deadline / U_PER_MS, timeout,
		!due ? "NOT parked again (given up)" : RelGone ? "gone" : "parked again", ms);
}

static DWORD WINAPI H_WaitForSingleObject(HANDLE h, DWORD ms)
{
	DWORD r;
	Count(F_WAITFORSINGLEOBJECT, ((DWORD *)&h) - 1, 2, ms, 1);
	if (RelGo && ms != 0 && ms != INFINITE && GetCurrentThreadId() != MainTid && Release_Site(((DWORD *)&h)[-1]))
		return Release_Wait(h, ms, ((DWORD *)&h)[-1]);
	if (LoaderTid && GetCurrentThreadId() == LoaderTid) {
		/* parked only in the wait at SITE, between tasks: a wait elsewhere is inside a task (a FastCriticalSection's
		   spin, Switch_Thread from Thread_Safe_Set_Flag), with the task already off the queue */
		if (!LoaderAtSite) return REAL(F_WAITFORSINGLEOBJECT, DWORD (WINAPI *)(HANDLE, DWORD))(h, ms);
		InterlockedExchange((LONG *)&LoaderParked, 1);
		r = REAL(F_WAITFORSINGLEOBJECT, DWORD (WINAPI *)(HANDLE, DWORD))(h, ms);
		/* Parked cleared before the wake is counted: a barrier that read Parked 1 and then the queue empty passes only if
		   the count it read before is still the count after, and the loader cannot dequeue before the count moves */
		InterlockedExchange((LONG *)&LoaderParked, 0);
		InterlockedIncrement((LONG *)&LoaderWakes);
		return r;
	}
	if (Worker_Early(h, ms)) return WAIT_TIMEOUT;
	Main_Wait_Ex(ms, No_Advance(((DWORD *)&h) - 1, 2) ? -1 : !Miles_Wait(((DWORD *)&h)[-1]));
	return REAL(F_WAITFORSINGLEOBJECT, DWORD (WINAPI *)(HANDLE, DWORD))(h, ms);
}

static DWORD WINAPI H_WaitForMultipleObjects(DWORD n, const HANDLE *hs, BOOL all, DWORD ms)
{
	Count(F_WAITFORMULTIPLEOBJECTS, ((DWORD *)&n) - 1, 4, ms, 1);
	Main_Wait_Ex(ms, !Miles_Wait(((DWORD *)&n)[-1]));
	return REAL(F_WAITFORMULTIPLEOBJECTS, DWORD (WINAPI *)(DWORD, const HANDLE *, BOOL, DWORD))(n, hs, all, ms);
}

/* whether a CRT thread block names start as the thread's function: the static CRT of VC6 keeps it at +0x48 of its
   _tiddata, the current UCRT (the port's build) first in its __acrt_thread_parameter */
static int Start_In(void *param, DWORD start)
{
	if (Readable(param, 4) && Thunk_Target(*(DWORD *)param) == start) return 1;
	return Readable((char *)param + 0x48, 4) && Thunk_Target(*(DWORD *)((char *)param + 0x48)) == start;
}

static HANDLE WINAPI H_CreateThread(LPSECURITY_ATTRIBUTES sa, DWORD stack, LPTHREAD_START_ROUTINE start, LPVOID param,
	DWORD flags, LPDWORD tidp)
{
	DWORD tid = 0, ra = ((DWORD *)&sa)[-1];
	HANDLE h;
	unsigned __int64 now = Count(F_CREATETHREAD, ((DWORD *)&sa) - 1, 6, 0, 0);
	/* the release thread (the static CRT's _beginthread: its thread block's start, Start_In): its creation's clock, read
	   before it can run, is its first wait's base */
	if (RelGo && !RelCreator && param && Module_Of((DWORD)start) >= 0 && Module_Of((DWORD)param) < 0
		&& Start_In(param, RelStart)) {
		EnterCriticalSection(&Lock);
		RelCreator = GetCurrentThreadId();
		RelBorn = now;
		RelBornFrame = Presents + 1;
		LeaveCriticalSection(&Lock);
	}
	h = REAL(F_CREATETHREAD, HANDLE (WINAPI *)(LPSECURITY_ATTRIBUTES, DWORD, LPTHREAD_START_ROUTINE, LPVOID, DWORD, LPDWORD))(
		sa, stack, start, param, flags, &tid);
	if (tidp) *tidp = tid;
	if (h) {
		DWORD err = GetLastError();
		int slot, m = Module_Of((DWORD)start);
		EnterCriticalSection(&Lock);
		slot = Find_Thread(tid, 1);
		Threads[slot].start = (DWORD)start;
		Threads[slot].param = (DWORD)param;
		Threads[slot].creator = ra;
		Threads[slot].created = 1;
		/* the static CRT's _beginthread: CreateThread(threadstart, _tiddata) with _initaddr at +0x48 (client.exe
		   0xA26C59) */
		if (m >= 0 && param && Module_Of((DWORD)param) < 0) {
			DWORD init = Readable(param, 4) ? *(DWORD *)param : 0;
			if (Module_Of(init) != m && Readable((char *)param + 0x48, 4)) init = *(DWORD *)((char *)param + 0x48);
			if (Module_Of(init) == m) Threads[slot].crt_start = init;
		}
		for (m = 0; m < ExitStartCount; m++) {
			if (ExitStarts[m] == (DWORD)start && WorkerCount < WORKERS && GetCurrentThreadId() == MainTid) {
				Worker *w = &Workers[WorkerCount];
				if (DuplicateHandle(GetCurrentProcess(), h, GetCurrentProcess(), &w->dup, SYNCHRONIZE, FALSE, 0)) {
					w->handle = h;
					w->created = Presents;
					WorkerCount++;
					WorkerCreated++;
				}
			}
		}
		LeaveCriticalSection(&Lock);
		Clog("thread %lu created by %08lX: start %08lX%s%08lX\n", tid, ra, (DWORD)start,
			Threads[slot].crt_start ? ", crt start " : ", param ", Threads[slot].crt_start ? Threads[slot].crt_start : (DWORD)param);
		SetLastError(err);
	}
	return h;
}

static void Patch_All(void);

/* D3D8SHOT_FPUWATCH: the control word before a load and after it (fpuwatch.c) */
static WORD Fpu_Before(const char *what, DWORD ra)
{
	DWORD err;
	if (!Fpuwatch_On) return 0;
	err = GetLastError();
	Fpuwatch_Check(what, ra);
	SetLastError(err);
	return Fpuwatch_Word();
}

static void Fpu_After(const char *what, const char *name, DWORD ra, WORD before)
{
	Fpuwatch_Load(what, name ? name : "(null)", ra, before);
}

static void Fpu_AfterW(const char *what, const WCHAR *name, DWORD ra, WORD before)
{
	char n[MAX_PATH];
	DWORD err = GetLastError();
	if (!name || !WideCharToMultiByte(CP_ACP, 0, name, -1, n, sizeof(n), NULL, NULL)) strcpy(n, "?");
	n[sizeof(n) - 1] = 0;
	SetLastError(err);
	Fpuwatch_Load(what, n, ra, before);
}

static HMODULE WINAPI H_LoadLibraryA(LPCSTR name)
{
	WORD word = Fpu_Before("LoadLibraryA", ((DWORD *)&name)[-1]);
	HMODULE m = REAL(F_LOADLIBRARYA, HMODULE (WINAPI *)(LPCSTR))(name);
	DWORD err = GetLastError();
	if (Fpuwatch_On) Fpu_After("LoadLibraryA", name, ((DWORD *)&name)[-1], word);
	if (m) Patch_All();
	SetLastError(err);
	return m;
}

static HMODULE WINAPI H_LoadLibraryW(LPCWSTR name)
{
	WORD word = Fpu_Before("LoadLibraryW", ((DWORD *)&name)[-1]);
	HMODULE m = REAL(F_LOADLIBRARYW, HMODULE (WINAPI *)(LPCWSTR))(name);
	DWORD err = GetLastError();
	if (Fpuwatch_On) Fpu_AfterW("LoadLibraryW", name, ((DWORD *)&name)[-1], word);
	if (m) Patch_All();
	SetLastError(err);
	return m;
}

static HMODULE WINAPI H_LoadLibraryExA(LPCSTR name, HANDLE file, DWORD flags)
{
	WORD word = Fpu_Before("LoadLibraryExA", ((DWORD *)&name)[-1]);
	HMODULE m = REAL(F_LOADLIBRARYEXA, HMODULE (WINAPI *)(LPCSTR, HANDLE, DWORD))(name, file, flags);
	DWORD err = GetLastError();
	if (Fpuwatch_On) Fpu_After("LoadLibraryExA", name, ((DWORD *)&name)[-1], word);
	if (m) Patch_All();
	SetLastError(err);
	return m;
}

static HMODULE WINAPI H_LoadLibraryExW(LPCWSTR name, HANDLE file, DWORD flags)
{
	WORD word = Fpu_Before("LoadLibraryExW", ((DWORD *)&name)[-1]);
	HMODULE m = REAL(F_LOADLIBRARYEXW, HMODULE (WINAPI *)(LPCWSTR, HANDLE, DWORD))(name, file, flags);
	DWORD err = GetLastError();
	if (Fpuwatch_On) Fpu_AfterW("LoadLibraryExW", name, ((DWORD *)&name)[-1], word);
	if (m) Patch_All();
	SetLastError(err);
	return m;
}

static BOOL WINAPI H_FreeLibrary(HMODULE m)
{
	WORD word = Fpu_Before("FreeLibrary", ((DWORD *)&m)[-1]);
	char name[24];
	BOOL ok;
	DWORD err;
	if (Fpuwatch_On) sprintf(name, "%08lX", (DWORD)m);
	ok = REAL(F_FREELIBRARY, BOOL (WINAPI *)(HMODULE))(m);
	err = GetLastError();
	if (Fpuwatch_On) Fpu_After("FreeLibrary", name, ((DWORD *)&m)[-1], word);
	Patch_All();			/* marks a module gone from the loader's list dead (no reads of its code) */
	SetLastError(err);
	return ok;
}

static FARPROC WINAPI H_GetProcAddress(HMODULE module, LPCSTR name)
{
	FARPROC p = REAL(F_GETPROCADDRESS, FARPROC (WINAPI *)(HMODULE, LPCSTR))(module, name);
	int i;
	if (!p) return p;
	for (i = 0; i < F_COUNT; i++) {
		/* by name too: the UCRT asks an API set module, whose answer is not kernel32's address */
		if (Funcs[i].dyn && (Funcs[i].real == (void *)p || (i == F_GETSYSTEMTIMEPRECISEASFILETIME && Funcs[i].real
			&& HIWORD(name) && !strcmp(name, Funcs[i].name)))) {
			DWORD ra = ((DWORD *)&module)[-1], err = GetLastError();
			int k;
			EnterCriticalSection(&Lock);
			for (k = 0; k < DynCount; k++) if (Dyns[k].fn == i && Dyns[k].ra == ra) break;
			if (k == DynCount && DynCount < DYNS) {
				Dyns[k].fn = i; Dyns[k].ra = ra; Dyns[k].count = 0; Dyns[k].mod = Module_Of(ra); DynCount++;
			}
			if (k < DynCount) Dyns[k].count++;
			LeaveCriticalSection(&Lock);
			SetLastError(err);
			return (FARPROC)Funcs[i].hook;
		}
	}
	return p;
}

/* ------------------------------------------------------------------------------------------------------------ */
/* patching */

static void Set_Func(int i, const char *name, int family, int clock, int dyn, void *hook)
{
	Funcs[i].name = name;
	Funcs[i].family = family;
	Funcs[i].clock = clock;
	Funcs[i].dyn = dyn;
	Funcs[i].hook = hook;
	Funcs[i].real = NULL;
}

static void Resolve_Reals(void)
{
	HMODULE mods[3];
	int i;
	mods[0] = GetModuleHandleA("kernel32.dll");
	mods[1] = GetModuleHandleA("winmm.dll");
	mods[2] = GetModuleHandleA("user32.dll");
	for (i = 0; i < F_COUNT; i++) {
		if (!Funcs[i].real && mods[Funcs[i].family]) Funcs[i].real = (void *)GetProcAddress(mods[Funcs[i].family], Funcs[i].name);
	}
}

static int Patch_Module(Module *mod)
{
	unsigned char *base = (unsigned char *)mod->base;
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	IMAGE_DATA_DIRECTORY *dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	IMAGE_IMPORT_DESCRIPTOR *imp;
	int patched = 0;
	if (!dir->VirtualAddress) return 0;
	Resolve_Reals();
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		const char *dll = (const char *)(base + imp->Name);
		IMAGE_THUNK_DATA *names, *funcs;
		int family, k;
		if (!strnicmp(dll, "kernel32", 8)) family = 0;
		else if (!strnicmp(dll, "winmm", 5)) family = 1;
		else if (!strnicmp(dll, "user32", 6)) family = 2;
		else continue;
		names = imp->OriginalFirstThunk ? (IMAGE_THUNK_DATA *)(base + imp->OriginalFirstThunk) : NULL;
		funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk);
		for (k = 0; funcs[k].u1.Function; k++) {
			void *value = (void *)funcs[k].u1.Function;
			const char *n = NULL;
			int i;
			if (names && !(names[k].u1.Ordinal & IMAGE_ORDINAL_FLAG)) {
				n = (const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names[k].u1.AddressOfData))->Name;
			}
			for (i = 0; i < F_COUNT; i++) {
				if (Funcs[i].family != family) continue;
				if (!(n && !strcmp(n, Funcs[i].name)) && value != Funcs[i].real) continue;
				if (value == Funcs[i].hook) break;
				if (value != Funcs[i].real) {
					Clog("%s: %s's slot holds %08lX, not the system's %08lX: left alone\n", mod->name, Funcs[i].name,
						(DWORD)value, (DWORD)Funcs[i].real);
					break;
				}
				Patch((void **)&funcs[k].u1.Function, Funcs[i].hook);
				patched++;
				break;
			}
		}
	}
	return patched;
}

/* ------------------------------------------------------------------------------------------------------------ */
/* the random key seed (virtual only) */

/* SecureRandomClass::Generate_Seed (client.exe 0x9E36E0, run once, by the first SecureRandomClass) seeds the key
   generator from GetDiskFreeSpaceA, GetComputerNameA, GetUserNameA (all 128 bytes of each name buffer, the stack
   garbage behind the NUL too), time(), GetCurrentProcessId and GetTickCount: the keys, and so the bytes on the
   wire, differed between runs. The two clocks are virtual already; the program's own imports of the other four
   answer constants. GetCurrentProcessId is constant only for the call that follows GetUserNameA on the same thread
   (Generate_Seed's, its only other input there; anything else gets the real id). */
static DWORD	SeedPidThread;

static BOOL WINAPI H_GetDiskFreeSpaceA(LPCSTR root, LPDWORD spc, LPDWORD bps, LPDWORD free_clusters, LPDWORD total)
{
	if (spc) *spc = 8;
	if (bps) *bps = 512;
	if (free_clusters) *free_clusters = 0x00100000;
	if (total) *total = 0x00200000;
	return TRUE;
}

/* the name, then zeros to the buffer's end */
static BOOL Seed_Name(LPSTR buf, LPDWORD size, const char *name, DWORD counted_nul)
{
	DWORD n = (DWORD)strlen(name);
	if (!size || !buf || *size <= n) { SetLastError(ERROR_BUFFER_OVERFLOW); if (size) *size = n + 1; return FALSE; }
	memset(buf, 0, *size);
	memcpy(buf, name, n);
	*size = n + counted_nul;
	return TRUE;
}

static BOOL WINAPI H_GetComputerNameA(LPSTR buf, LPDWORD size)
{
	return Seed_Name(buf, size, "DETCLOCK", 0);
}

static BOOL WINAPI H_GetUserNameA(LPSTR buf, LPDWORD size)
{
	SeedPidThread = GetCurrentThreadId();
	return Seed_Name(buf, size, "detclock", 1);
}

static DWORD WINAPI H_GetCurrentProcessId(void)
{
	if (SeedPidThread && SeedPidThread == GetCurrentThreadId()) {
		SeedPidThread = 0;
		return 1000;
	}
	return GetCurrentProcessId();
}

static void Patch_Seed(Module *mod)
{
	static const struct { const char *name; void *hook; } Seed[4] = {
		{ "GetDiskFreeSpaceA", (void *)H_GetDiskFreeSpaceA }, { "GetComputerNameA", (void *)H_GetComputerNameA },
		{ "GetUserNameA", (void *)H_GetUserNameA }, { "GetCurrentProcessId", (void *)H_GetCurrentProcessId },
	};
	unsigned char *base = (unsigned char *)mod->base;
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	IMAGE_DATA_DIRECTORY *dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	IMAGE_IMPORT_DESCRIPTOR *imp;
	int patched = 0;
	if (!dir->VirtualAddress) return;
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		IMAGE_THUNK_DATA *names, *funcs;
		int i, k;
		if (!imp->OriginalFirstThunk) continue;
		names = (IMAGE_THUNK_DATA *)(base + imp->OriginalFirstThunk);
		funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk);
		for (k = 0; names[k].u1.AddressOfData; k++) {
			const char *n;
			if (names[k].u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
			n = (const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names[k].u1.AddressOfData))->Name;
			for (i = 0; i < 4; i++) {
				if (strcmp(n, Seed[i].name)) continue;
				Patch((void **)&funcs[k].u1.Function, Seed[i].hook);
				patched++;
				break;
			}
		}
	}
	Clog("key seed (SecureRandomClass::Generate_Seed): %d of %s's imports answer constants\n", patched, mod->name);
}

/* every module of the program's folder in the loader's list, patched once; one no longer listed marked dead */
/* the ImageBase a module's file on disk names (the loader rewrites the in-memory header's under ASLR); 0 when unread.
   File I/O: never called under the loader lock or Lock (Read_Disk_Bases) */
static DWORD Disk_Image_Base(const WCHAR *path)
{
	unsigned char h[4096];
	DWORD n = 0, pe;
	HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING,
		0, NULL);
	if (f == INVALID_HANDLE_VALUE) return 0;
	if (!ReadFile(f, h, sizeof(h), &n, NULL)) n = 0;
	CloseHandle(f);
	if (n < 64) return 0;
	pe = *(DWORD *)(h + 0x3C);						/* e_lfanew */
	if (pe > n - 56 || *(DWORD *)(h + pe) != IMAGE_NT_SIGNATURE) return 0;	/* signature, file header, ImageBase */
	return *(DWORD *)(h + pe + 24 + 28);			/* IMAGE_OPTIONAL_HEADER32.ImageBase */
}

/* the on-disk ImageBase of every module registered since the last call (relocated, for the census and the log only;
   nothing on the hot path reads it). Patch_All runs under the loader lock and Lock, at Init inside DllMain, so it
   only notes the paths; the files are read here, with neither lock held: at the main thread's Present and before a
   census rewrite at a Present (never at exit, which is DLL_PROCESS_DETACH under the loader lock). A module whose
   file is not read yet reads "relocated": null */
static void Read_Disk_Bases(void)
{
	static WCHAR paths[MODULES][MAX_PATH];
	DWORD bases[MODULES];
	int idx[MODULES], n = 0, i;
	EnterCriticalSection(&Lock);
	for (i = 0; i < ModuleCount; i++) {
		if (Modules[i].disk_state || Modules[i].dead) continue;
		memcpy(paths[n], Modules[i].path, sizeof(paths[n]));
		idx[n++] = i;
	}
	LeaveCriticalSection(&Lock);
	if (!n) return;
	for (i = 0; i < n; i++) bases[i] = Disk_Image_Base(paths[i]);
	EnterCriticalSection(&Lock);
	for (i = 0; i < n; i++) {
		Module *m = &Modules[idx[i]];
		m->disk_base = bases[i];
		m->disk_state = bases[i] ? 1 : -1;
		Clog("module %s: its file's ImageBase %08lX, loaded at %08lX%s\n", m->name, bases[i], m->base,
			!bases[i] ? " (the file unreadable)" : bases[i] != m->base ? ": relocated" : "");
	}
	LeaveCriticalSection(&Lock);
}

static void Patch_All(void)
{
	ULONG cookie = 0;
	unsigned char *peb, *ldr;
	LIST_ENTRY *head, *e;
	int i, seen[MODULES];
	if (!Mode) return;
	if (LdrLockLoaderLock_) LdrLockLoaderLock_(0, NULL, &cookie);
	EnterCriticalSection(&Lock);
	for (i = 0; i < MODULES; i++) seen[i] = 0;
	__asm {
		mov eax, fs:[0x30]
		mov peb, eax
	}
	ldr = *(unsigned char **)(peb + 0x0C);
	head = (LIST_ENTRY *)(ldr + 0x0C);			/* InLoadOrderModuleList */
	for (e = head->Flink; e != head; e = e->Flink) {
		unsigned char *entry = (unsigned char *)e;
		DWORD base = *(DWORD *)(entry + 0x18), size = *(DWORD *)(entry + 0x20);
		WCHAR *full = *(WCHAR **)(entry + 0x24 + 4);
		USHORT len = *(USHORT *)(entry + 0x24);
		int k;
		if (!base || (HMODULE)base == Self || !full) continue;
		for (k = 0; k < ModuleCount; k++) if (Modules[k].base == base && !Modules[k].dead) break;
		if (k < ModuleCount) { seen[k] = 1; continue; }
		if ((int)(len / 2) <= ExeDirLen || _wcsnicmp(full, ExeDir, ExeDirLen) != 0) continue;
		if (ModuleCount >= MODULES) continue;
		{
			Module *m = &Modules[ModuleCount];
			IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
			WCHAR *name = full + len / 2;
			int j;
			while (name > full && name[-1] != L'\\') name--;
			memset(m, 0, sizeof(*m));
			for (j = 0; name[j] && name + j < full + len / 2 && j < 63; j++) m->name[j] = (char)name[j];
			m->name[j] = 0;
			m->base = base;
			for (j = 0; j < (int)(len / 2) && j < MAX_PATH - 1; j++) m->path[j] = full[j];
			m->path[j] = 0;							/* its file: read later, with no lock held (Read_Disk_Bases) */
			m->exe = (HMODULE)base == GetModuleHandleA(NULL);
			m->tag = 2166136261UL;
			for (j = 0; m->name[j]; j++) {
				m->tag ^= (unsigned char)(m->name[j] >= 'A' && m->name[j] <= 'Z' ? m->name[j] + 32 : m->name[j]);
				m->tag *= 16777619UL;
			}
			m->size = size;
			m->lo = base + nt->OptionalHeader.BaseOfCode;
			m->hi = m->lo + nt->OptionalHeader.SizeOfCode;
			if (!nt->OptionalHeader.SizeOfCode) { m->lo = base; m->hi = base + size; }
			seen[ModuleCount] = 1;
			ModuleCount++;
			Clog("module %s at %08lX (code %08lX-%08lX): %d imports patched\n", m->name, base, m->lo, m->hi,
				Patch_Module(m));
			if (Mode == 2 && (HMODULE)base == GetModuleHandleA(NULL)) Patch_Seed(m);
		}
	}
	for (i = 0; i < ModuleCount; i++) {
		if (!seen[i] && !Modules[i].dead) { Modules[i].dead = 1; Clog("module %s gone\n", Modules[i].name); }
	}
	LeaveCriticalSection(&Lock);
	if (LdrUnlockLoaderLock_) LdrUnlockLoaderLock_(0, cookie);
}

/* ------------------------------------------------------------------------------------------------------------ */
/* the census file */

static void Where(char *out, DWORD v, int mod)
{
	HMODULE h = NULL;
	char path[MAX_PATH], *n;
	if (!v) { strcpy(out, ""); return; }
	if (mod < 0) mod = Module_Of(v);
	if (mod >= 0) { sprintf(out, "%s+0x%lX", Modules[mod].name, v - Modules[mod].base); return; }
	if (GetModuleHandleExA_ && GetModuleHandleExA_(6, (LPCSTR)v, &h) && h && GetModuleFileNameA(h, path, sizeof(path))) {
		n = strrchr(path, '\\');
		sprintf(out, "%s+0x%lX", n ? n + 1 : path, v - (DWORD)h);
		return;
	}
	strcpy(out, "?");
}

/* detclock.json's text, built whole in memory (with the CRLF line ends a text-mode stream gave it) and written at
   once over the file, which stays open */
static HANDLE	CensusFile = INVALID_HANDLE_VALUE;
static char *	CensusText = NULL;
static DWORD	CensusLen = 0, CensusCap = 0;

static void Census_Add(const char *format, ...)
{
	char piece[4096], *grown;
	va_list va;
	int n, i;
	va_start(va, format);
	n = _vsnprintf(piece, sizeof(piece), format, va);
	va_end(va);
	if (n < 0 || n > (int)sizeof(piece)) n = (int)sizeof(piece);
	if (CensusLen + 2 * n > CensusCap) {
		DWORD cap = CensusCap ? CensusCap * 2 : 65536;
		while (cap < CensusLen + 2 * n) cap *= 2;
		grown = (char *)realloc(CensusText, cap);
		if (!grown) return;
		CensusText = grown;
		CensusCap = cap;
	}
	for (i = 0; i < n; i++) {
		if (piece[i] == '\n') CensusText[CensusLen++] = '\r';
		CensusText[CensusLen++] = piece[i];
	}
}

/* detclock.log: the hooked calls per module (the census's per_module), one line each, every module patched with its
   total, 0 included, so a gate can read "0 calls from X" (at every 3000th Present and at exit: an e2e run is killed
   by PID, so the last of these lines, like detclock.json's last rewrite, is what remains) */
static void Log_Modules(void)
{
	char line[1024];
	int i, f, n, any;
	EnterCriticalSection(&Lock);
	for (i = 0; i <= ModuleCount; i++) {
		DWORD *c = i < ModuleCount ? Modules[i].calls : OtherCalls, total = 0;
		for (f = 0; f < F_COUNT; f++) total += c[f];
		if (i == ModuleCount && !total) break;
		n = _snprintf(line, sizeof(line) - 1, "calls at Present %lu from %s: %lu", Presents,
			i < ModuleCount ? Modules[i].name : "(outside the patched modules)", total);
		for (f = 0, any = 0; f < F_COUNT && n > 0 && n < (int)sizeof(line) - 64; f++) {
			if (!c[f]) continue;
			n += _snprintf(line + n, sizeof(line) - 1 - n, "%s%s %lu", any ? ", " : " (", Funcs[f].name, c[f]);
			any = 1;
		}
		if (any && n > 0 && n < (int)sizeof(line) - 2) { line[n++] = ')'; line[n] = 0; }
		line[sizeof(line) - 1] = 0;
		Clog("%s\n", line);
	}
	LeaveCriticalSection(&Lock);
}

static void Write_Census(void)
{
	char path[MAX_PATH + 32], w1[128], w2[128];
	DWORD written;
	int i, first;
	HANDLE snap;
	ULONG cookie = 0;
	if (!Mode || !Dir[0]) return;
	_snprintf(path, sizeof(path) - 1, "%s\\detclock.json", Dir);
	path[sizeof(path) - 1] = 0;
	if (CensusFile == INVALID_HANDLE_VALUE) {
		CensusFile = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
		if (CensusFile == INVALID_HANDLE_VALUE) return;
	}
	CensusLen = 0;
	if (LdrLockLoaderLock_) LdrLockLoaderLock_(0, NULL, &cookie);		/* Patch_All's order: the loader lock, then Lock */
	EnterCriticalSection(&Lock);
	Census_Add("{\n\"mode\": \"%s\", \"main_tid\": %lu, \"presents\": %lu, \"virtual_ms\": %.3f, \"sleep_advance_ms\": %lu,\n"
		"\"spin_advances\": %lu, \"present_advance_ms\": %.3f, \"entries\": %d, \"entries_lost\": %d, \"threads_lost\": %d,\n"
		"\"present_off_main\": %lu, \"barrier\": {\"loader_tid\": %lu, \"calls\": %lu, \"waits\": %lu, \"timeouts\": %lu, \"ms\": %.1f, \"workers\": %lu, \"worker_waits\": %lu, \"worker_timeouts\": %lu, \"worker_early\": %lu, \"loader_spins\": %lu},\n",
		Mode == 2 ? "virtual" : "census", MainTid, Presents, (double)(__int64)Now / U_PER_MS, SleepAdvanceMs, SpinTotal,
		(double)(__int64)PresentAdvance / U_PER_MS, EntryCount, EntryLost, ThreadLost, OffPresentCalls,
		LoaderTid, BarrierCalls, BarrierWaits, BarrierTimeouts, BarrierMs, WorkerCreated, WorkerWaits, WorkerTimeouts, WorkerEarly, LoaderSpins);
	Census_Add("\"load_present\": {\"packets\": \"0x%08lX\", \"frame\": \"0x%08lX\", \"no_advance\": %lu, \"depths\": [%ld, %ld], "
		"\"frame_presents\": %lu, \"frame_depths\": [%ld, %ld]},\n",
		LoadPacketsRa, LoadFrameRa, LoadPresents, LoadPresents ? (long)LoadDepthMin : -1L, LoadPresents ? (long)LoadDepthMax : -1L,
		FramePresents, FramePresents ? (long)FrameDepthMin : -1L, FramePresents ? (long)FrameDepthMax : -1L);
	Census_Add("\"release\": {\"start\": \"0x%08lX\", \"tid\": %lu, \"creator\": %lu, \"born_frame\": %lu, \"waits\": %lu, "
		"\"passes\": %lu, \"give_ups\": %lu, \"birth_waits\": %lu, \"gone\": %ld, \"ms\": %.1f},\n",
		RelStart, RelTid, RelCreator, RelBornFrame, RelWaits, RelPasses, RelGiveUps, RelBirthWaits, RelGone, RelMs);
	Census_Add("\"modules\": [");
	for (i = 0; i < ModuleCount; i++) {
		Census_Add("%s\n {\"name\": \"%s\", \"base\": \"0x%08lX\", \"code\": \"0x%08lX-0x%08lX\", \"dead\": %d}", i ? "," : "",
			Modules[i].name, Modules[i].base, Modules[i].lo, Modules[i].hi, Modules[i].dead);
	}
	Census_Add("],\n\"per_module\": [");
	for (i = 0; i <= ModuleCount; i++) {
		DWORD *c = i < ModuleCount ? Modules[i].calls : OtherCalls, total = 0;
		int f, any = 0;
		for (f = 0; f < F_COUNT; f++) total += c[f];
		Census_Add("%s\n {\"module\": \"%s\", \"relocated\": %s, \"total\": %lu, \"calls\": {", i ? "," : "",
			i < ModuleCount ? Modules[i].name : "(outside the patched modules)",
			i < ModuleCount && Modules[i].disk_state != 1 ? "null"
				: i < ModuleCount && Modules[i].disk_base != Modules[i].base ? "1" : "0", total);
		for (f = 0; f < F_COUNT; f++) {
			if (!c[f]) continue;
			Census_Add("%s\"%s\": %lu", any ? ", " : "", Funcs[f].name, c[f]);
			any = 1;
		}
		Census_Add("}}");
	}
	Census_Add("],\n\"threads\": [");
	for (i = 0; i < ThreadCount; i++) {
		Thread *t = &Threads[i];
		Where(w1, t->crt_start ? t->crt_start : t->start, -1);
		Where(w2, t->creator, -1);
		Census_Add("%s\n {\"slot\": %d, \"tid\": %lu, \"start\": \"0x%08lX\", \"crt_start\": \"0x%08lX\", \"start_where\": \"%s\", "
			"\"creator\": \"0x%08lX\", \"creator_where\": \"%s\", \"before_init\": %d, \"created\": %d, \"main\": %d, \"calls\": %lu}",
			i ? "," : "", i, t->tid, t->start, t->crt_start, w1, t->creator, w2, t->before, t->created, t->tid == MainTid, t->calls);
	}
	Census_Add("],\n\"dynamic\": [");
	for (i = 0; i < DynCount; i++) {
		Where(w1, Dyns[i].ra, Dyns[i].mod);
		Census_Add("%s\n {\"fn\": \"%s\", \"ra\": \"0x%08lX\", \"ra_where\": \"%s\", \"count\": %lu}", i ? "," : "",
			Funcs[Dyns[i].fn].name, Dyns[i].ra, w1, Dyns[i].count);
	}
	Census_Add("],\n\"calls\": [");
	first = 1;
	for (i = 0; i < ENTRIES; i++) {
		Entry *e = &Entries[i];
		if (!e->count) continue;
		Where(w1, e->ra, e->ramod);
		Where(w2, e->ra2, e->ra2mod);
		Census_Add("%s\n {\"fn\": \"%s\", \"thread\": %d, \"ra\": \"0x%08lX\", \"ra_where\": \"%s\", \"ra2\": \"0x%08lX\", "
			"\"ra2_where\": \"%s\", \"count\": %lu, \"zero\": %lu, \"inf\": %lu, \"ms\": %.0f}",
			first ? "" : ",", Funcs[e->fn].name, e->thread, e->ra, w1, e->ra2, w2, e->count, e->zero, e->inf, e->ms);
		first = 0;
	}
	LeaveCriticalSection(&Lock);
	Census_Add("],\n\"all_threads\": [");
	first = 1;
	snap = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
	if (snap != INVALID_HANDLE_VALUE) {
		THREADENTRY32 te;
		DWORD pid = GetCurrentProcessId();
		te.dwSize = sizeof(te);
		if (Thread32First(snap, &te)) {
			do {
				DWORD start = 0;
				HANDLE h;
				if (te.th32OwnerProcessID != pid) continue;
				h = OpenThread_ ? OpenThread_(0x40 /* THREAD_QUERY_INFORMATION */, FALSE, te.th32ThreadID) : NULL;
				if (h) { start = Start_Of(h); CloseHandle(h); }
				Where(w1, start, -1);
				Census_Add("%s\n {\"tid\": %lu, \"start\": \"0x%08lX\", \"start_where\": \"%s\", \"priority\": %ld}", first ? "" : ",",
					te.th32ThreadID, start, w1, te.tpBasePri);
				first = 0;
				te.dwSize = sizeof(te);
			} while (Thread32Next(snap, &te));
		}
		CloseHandle(snap);
	}
	Census_Add("]\n}\n");
	if (LdrUnlockLoaderLock_) LdrUnlockLoaderLock_(0, cookie);
	/* one write over the old text, then what is left of a longer old text cut off, only after a whole write. A
	   program killed by PID finishes a write it is in, but may be killed between the write and the cut: then, when the
	   new text is shorter than the old (threads or modules gone: seldom), the file is left with the old one's tail and
	   does not parse (detrun's health line counts nothing from it) */
	SetFilePointer(CensusFile, 0, NULL, FILE_BEGIN);
	if (CensusLen && WriteFile(CensusFile, CensusText, CensusLen, &written, NULL) && written == CensusLen) {
		SetEndOfFile(CensusFile);
	}
}

/* ------------------------------------------------------------------------------------------------------------ */
/* the watchdog: no Present for 20 s (a barrier's give-up, GIVEUP_MS, dumps at 10 s), every thread's stack to the log. One thread suspended at a time; nothing that
   takes a lock (heap, stdio, ours) is called while it is: the text is kept in a static buffer and written after */

static char DumpText[65536];

/* One dump at a time: the main thread (a barrier's give-up) and the watchdog can both call it, and each suspends
   the other threads, so two at once could suspend each other for good and would share DumpText. Interlocked, not a
   critical section (the threads it suspends could hold one); the loser skips its dump */
static volatile LONG	DumpBusy = 0;
static void Dump_Threads_Locked(const char *why);
static void Dump_Threads(const char *why)
{
	if (InterlockedExchange((LONG *)&DumpBusy, 1)) return;
	Dump_Threads_Locked(why);
	InterlockedExchange((LONG *)&DumpBusy, 0);
}

static void Dump_Threads_Locked(const char *why)
{
	int n = 0, i;
	DWORD self = GetCurrentThreadId(), pid = GetCurrentProcessId();
	HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
	unsigned char *peb;
	CRITICAL_SECTION *ldr;
	THREADENTRY32 te;
	__asm {
		mov eax, fs:[0x30]
		mov peb, eax
	}
	ldr = *(CRITICAL_SECTION **)(peb + 0xA0);
	n += sprintf(DumpText + n, "%s after Present %lu; the layer's lock owned by %lu (count %ld), the loader lock by %lu%s\n",
		why, Presents, (DWORD)Lock.OwningThread, Lock.RecursionCount, ldr ? (DWORD)ldr->OwningThread : 0,
		LoaderTid ? "" : "; no texture loader found");
	if (LoaderTid) n += sprintf(DumpText + n, "  the texture loader is thread %lu\n", LoaderTid);
	{	/* this thread's own stack (at a barrier's give-up: the main thread, which may hold what the loader waits for) */
		DWORD *stk;
		int found = 0;
		__asm { mov stk, esp }
		n += sprintf(DumpText + n, "  thread %lu (this one%s): esp %08lX:", self, self == MainTid ? ", main" : "", (DWORD)stk);
		for (i = 0; i < 16384 && found < 32; i++) {
			int m;
			if ((i == 0 || ((DWORD)(stk + i) & 0xFFF) == 0) && !Readable(stk + i, 4)) break;
			m = Module_Of(stk[i]);
			if (m >= 0 && Looks_Like_Return(stk[i], m)) { n += sprintf(DumpText + n, " %08lX", stk[i]); found++; }
		}
		n += sprintf(DumpText + n, "\n");
	}
	if (snap == INVALID_HANDLE_VALUE) return;
	te.dwSize = sizeof(te);
	if (Thread32First(snap, &te)) {
		do {
			HANDLE h;
			CONTEXT c;
			if (te.th32OwnerProcessID != pid || te.th32ThreadID == self || n > (int)sizeof(DumpText) - 1024) { te.dwSize = sizeof(te); continue; }
			h = OpenThread_ ? OpenThread_(0x0002 | 0x0008 | 0x0040, FALSE, te.th32ThreadID) : NULL;	/* suspend, get context, query */
			if (!h) { te.dwSize = sizeof(te); continue; }
			n += sprintf(DumpText + n, "  thread %lu%s start %08lX:", te.th32ThreadID, te.th32ThreadID == MainTid ? " (main)" : "", Start_Of(h));
			if (SuspendThread(h) != (DWORD)-1) {
				memset(&c, 0, sizeof(c));
				c.ContextFlags = CONTEXT_CONTROL | CONTEXT_INTEGER;
				if (GetThreadContext(h, &c)) {
					DWORD *sp = (DWORD *)c.Esp;
					int found = 0;
					n += sprintf(DumpText + n, " eip %08lX esp %08lX:", c.Eip, c.Esp);
					for (i = 0; i < 16384 && found < 24; i++) {
						int m;
						if ((i == 0 || ((DWORD)(sp + i) & 0xFFF) == 0) && !Readable(sp + i, 4)) break;
						m = Module_Of(sp[i]);
						if (m >= 0 && Looks_Like_Return(sp[i], m)) { n += sprintf(DumpText + n, " %08lX", sp[i]); found++; }
					}
				}
				ResumeThread(h);
			}
			n += sprintf(DumpText + n, "\n");
			CloseHandle(h);
			te.dwSize = sizeof(te);
		} while (Thread32Next(snap, &te));
	}
	CloseHandle(snap);
	Clog("%s", DumpText);
}

static DWORD WINAPI Watchdog(void *unused)
{
	LONG last = -1;
	int quiet = 0, dumps = 0;
	for (;;) {
		REAL(F_SLEEP, void (WINAPI *)(DWORD))(1000);
		if (WatchHeld || WatchPresents == 0 || WatchPresents != last) { last = WatchPresents; quiet = 0; continue; }
		/* 20 s: past a barrier's give-up (GIVEUP_MS), so a barrier wait is dumped by the barrier, not twice */
		if (++quiet == 20 && dumps < 3) { Dump_Threads("watchdog: no Present for 20 s"); dumps++; }
		if (quiet >= 50) quiet = 0;
	}
	return 0;
}

/* ------------------------------------------------------------------------------------------------------------ */
/* the interface */

int Detclock_Mode(void)
{
	return Mode;
}

/* the virtual clock in whole ms since Init (detnet.c's network gate sends it to the test server) */
unsigned long Detclock_Now_Ms(void)
{
	return (unsigned long)(Now / U_PER_MS);
}

/* the virtual ms the last frame point's clock step left (0 before the first, and with the layer off): the state log's
   "ms" for the frame after it (d3d8shot.c D3D8Shot_State; docs/client-contract.md C-STA-2), recorded at the step
   under the lock, so a sleep or wait of the next frame does not move it */
unsigned long Detclock_Step_Ms(void)
{
	return StepMs;
}

void Detclock_Init(HMODULE self)
{
	char v[32], p[MAX_PATH + 32];
	WCHAR exe[MAX_PATH];
	HMODULE ntdll = GetModuleHandleA("ntdll.dll"), k32 = GetModuleHandleA("kernel32.dll");
	SYSTEMTIME st;
	FILETIME ft;
	HANDLE snap;
	int n;
	if (Mode || Self) return;
	Self = self;
	if (!GetEnvironmentVariableA("D3D8SHOT_CLOCK", v, sizeof(v))) return;
	if (!stricmp(v, "census")) Mode = 1;
	else if (!stricmp(v, "virtual")) Mode = 2;
	else if (!stricmp(v, "virtual-fast")) { Mode = 2; FastSleep = 1; }
	else if (!stricmp(v, "census60")) { Mode = 1; Pace60 = 1; }
	else return;
	InitializeCriticalSection(&Lock);
	Tls = TlsAlloc();
	if (!GetEnvironmentVariableA("D3D8SHOT_DIR", Dir, sizeof(Dir))) GetCurrentDirectoryA(sizeof(Dir), Dir);
	_snprintf(p, sizeof(p) - 1, "%s\\detclock.log", Dir);
	p[sizeof(p) - 1] = 0;
	LogFile = fopen(p, "w");
	_snprintf(p, sizeof(p) - 1, "%s\\detclock_frames.txt", Dir);
	p[sizeof(p) - 1] = 0;
	FrameFile = fopen(p, "w");
	if (FrameFile) {
		setvbuf(FrameFile, NULL, _IOFBF, 1 << 16);
		fprintf(FrameFile, "# frame virtual_ms main_calls main_hash main_sleep_ms spin_advances other_calls barrier_waits load\n");
	}
	n = (int)GetModuleFileNameW(NULL, exe, MAX_PATH);
	ExeBase = (DWORD)GetModuleHandleA(NULL);
	if (n > 0 && n < MAX_PATH) ExeDiskBase = Disk_Image_Base(exe);
	if (ExeBase && ExeDiskBase) ExeDelta = (LONG)(ExeBase - ExeDiskBase);
	else if (ExeBase && !ExeDiskBase)
		Clog("detclock: exe base %08lX: disk ImageBase unread; ASLR rebasing off\n", ExeBase);
	if (ExeDelta)
		Clog("detclock: exe base %08lX (disk ImageBase %08lX, delta %+ld)\n", ExeBase, ExeDiskBase, ExeDelta);
	while (n > 0 && exe[n - 1] != L'\\') n--;
	memcpy(ExeDir, exe, n * sizeof(WCHAR));
	ExeDir[n] = 0;
	ExeDirLen = n;
	if (Mode == 2 && GetEnvironmentVariableA("D3D8SHOT_CLOCK_REBASE", v, sizeof(v))) {
		/* Get_Milliseconds (client.exe 0x4A3B40) returns timeGetTime() minus its first reading; that first call
		   comes before d3d8.dll loads, so its origin is the host's real tick and every later value (WW3D::Sync,
		   the texture mappers, the login backdrop) is virtual minus a random number. Its origin is set to the
		   virtual clock's start (START_MS: Get_Milliseconds is then the virtual ms since install) when the first
		   call has happened (its flag byte 0); docs/determinism-census.md, the login page */
		char *q = v;
		DWORD flag = Rebase_Exe((DWORD)strtoul(q, &q, 16)), origin = 0;
		if (*q == ',') origin = Rebase_Exe((DWORD)strtoul(q + 1, NULL, 16));
		if (flag && origin && Readable((void *)flag, 1) && Readable((void *)origin, 4)) {
			DWORD old, was = *(DWORD *)origin;
			if (*(unsigned char *)flag == 0 && VirtualProtect((void *)origin, 4, PAGE_READWRITE, &old)) {
				*(DWORD *)origin = START_MS;
				VirtualProtect((void *)origin, 4, old, &old);
				Clog("rebase (D3D8SHOT_CLOCK_REBASE): Get_Milliseconds' origin %08lX was %08lX (the real tick), now %08lX\n",
					origin, was, START_MS);
			} else Clog("rebase: the first call has not happened (flag %u): nothing to do\n", *(unsigned char *)flag);
		} else Clog("rebase: %s not readable\n", v);
	}
	if (GetEnvironmentVariableA("D3D8SHOT_CLOCK_NOADVANCE", v, sizeof(v))) {
		char *q = v;
		while (*q && NoAdvanceCount < NOADVANCES) {
			DWORD a = Rebase_Exe((DWORD)strtoul(q, &q, 16));
			if (a) NoAdvance[NoAdvanceCount++] = a;
			while (*q == ',' || *q == ' ') q++;
			if (*q && !strchr("0123456789abcdefABCDEF", *q)) break;
		}
		Clog("no-advance waits (D3D8SHOT_CLOCK_NOADVANCE): %d return addresses\n", NoAdvanceCount);
	}
	if (Mode == 2 && GetEnvironmentVariableA("D3D8SHOT_CLOCK_LOADPRESENT", v, sizeof(v))) {
		char *q = v;
		LoadPacketsRa = Rebase_Exe((DWORD)strtoul(q, &q, 16));
		if (*q == ',') LoadFrameRa = Rebase_Exe((DWORD)strtoul(q + 1, NULL, 16));
		Clog("load presents (D3D8SHOT_CLOCK_LOADPRESENT): the packet loop's %08lX leaves the clock, the frame's %08lX moves it\n",
			LoadPacketsRa, LoadFrameRa);
	}
	if (GetEnvironmentVariableA("D3D8SHOT_CLOCK_TRACE", v, sizeof(v)) && strchr(v, '-')) {
		TraceFrom = (DWORD)atol(v);
		TraceTo = (DWORD)atol(strchr(v, '-') + 1);
		_snprintf(p, sizeof(p) - 1, "%s\\detclock_calls.txt", Dir);
		p[sizeof(p) - 1] = 0;
		CallFile = fopen(p, "w");
		if (CallFile) setvbuf(CallFile, NULL, _IOFBF, 1 << 16);
	}
	if (GetEnvironmentVariableA("D3D8SHOT_BARRIER_EXIT", p, sizeof(p))) {
		char *q = p;
		while (*q && ExitStartCount < EXITS) {
			DWORD a = (DWORD)strtoul(q, &q, 16);
			if (a) ExitStarts[ExitStartCount++] = Rebase_Exe(a);
			while (*q == ',' || *q == ' ') q++;
			if (*q && !strchr("0123456789abcdefABCDEF", *q)) break;
		}
	}
	if (Mode == 2 && GetEnvironmentVariableA("D3D8SHOT_BARRIER_RELEASE", v, sizeof(v)) && strchr(v, ',')) {
		char *q = v;
		RelStart = Thunk_Target(Rebase_Exe((DWORD)strtoul(q, &q, 16)));
		while (*q == ',' || *q == ' ') q++;
		while (*q && RelSiteCount < RELSITES) {
			DWORD a = Rebase_Exe((DWORD)strtoul(q, &q, 16));
			if (a) RelSites[RelSiteCount++] = a;
			while (*q == ',' || *q == ' ') q++;
			if (*q && !strchr("0123456789abcdefABCDEF", *q)) break;
		}
		if (RelStart && RelSiteCount) RelGo = CreateEventA(NULL, FALSE, FALSE, NULL);
		Clog("release barrier (D3D8SHOT_BARRIER_RELEASE): start %08lX, %d wait sites%s\n", RelStart, RelSiteCount,
			RelGo ? "" : ": off");
	}
	if (GetEnvironmentVariableA("D3D8SHOT_BARRIER_LOADER", v, sizeof(v)) && strchr(v, ',')) {
		LoaderSite = Rebase_Exe((DWORD)strtoul(v, NULL, 16));
		LoaderQueue = Rebase_Exe((DWORD)strtoul(strchr(v, ',') + 1, NULL, 16));
	}
	NtQueryInformationThread_ = (NtQueryInformationThreadType)GetProcAddress(ntdll, "NtQueryInformationThread");
	LdrLockLoaderLock_ = (LdrLockType)GetProcAddress(ntdll, "LdrLockLoaderLock");
	LdrUnlockLoaderLock_ = (LdrUnlockType)GetProcAddress(ntdll, "LdrUnlockLoaderLock");
	OpenThread_ = (OpenThreadType)GetProcAddress(k32, "OpenThread");
	GetModuleHandleExA_ = (GetModuleHandleExAType)GetProcAddress(k32, "GetModuleHandleExA");
	st.wYear = 2004; st.wMonth = 3; st.wDayOfWeek = 2; st.wDay = 16;
	st.wHour = 12; st.wMinute = 0; st.wSecond = 0; st.wMilliseconds = 0;
	SystemTimeToFileTime(&st, &ft);
	Epoch = ((unsigned __int64)ft.dwHighDateTime << 32) | ft.dwLowDateTime;
	MainTid = GetCurrentThreadId();

	Set_Func(F_TIMEGETTIME, "timeGetTime", 1, 1, 1, (void *)H_timeGetTime);
	Set_Func(F_GETTICKCOUNT, "GetTickCount", 0, 1, 1, (void *)H_GetTickCount);
	Set_Func(F_QPC, "QueryPerformanceCounter", 0, 1, 1, (void *)H_QueryPerformanceCounter);
	Set_Func(F_QPF, "QueryPerformanceFrequency", 0, 0, 1, (void *)H_QueryPerformanceFrequency);
	Set_Func(F_GETSYSTEMTIME, "GetSystemTime", 0, 1, 1, (void *)H_GetSystemTime);
	Set_Func(F_GETSYSTEMTIMEASFILETIME, "GetSystemTimeAsFileTime", 0, 1, 1, (void *)H_GetSystemTimeAsFileTime);
	Set_Func(F_GETLOCALTIME, "GetLocalTime", 0, 1, 1, (void *)H_GetLocalTime);
	Set_Func(F_GETTIMEZONEINFORMATION, "GetTimeZoneInformation", 0, 0, 1, (void *)H_GetTimeZoneInformation);
	Set_Func(F_GETMESSAGETIME, "GetMessageTime", 2, 1, 1, (void *)H_GetMessageTime);
	Set_Func(F_SLEEP, "Sleep", 0, 0, 1, (void *)H_Sleep);
	Set_Func(F_SLEEPEX, "SleepEx", 0, 0, 1, (void *)H_SleepEx);
	Set_Func(F_WAITFORSINGLEOBJECT, "WaitForSingleObject", 0, 0, 1, (void *)H_WaitForSingleObject);
	Set_Func(F_WAITFORMULTIPLEOBJECTS, "WaitForMultipleObjects", 0, 0, 1, (void *)H_WaitForMultipleObjects);
	Set_Func(F_CREATETHREAD, "CreateThread", 0, 0, 1, (void *)H_CreateThread);
	Set_Func(F_LOADLIBRARYA, "LoadLibraryA", 0, 0, 0, (void *)H_LoadLibraryA);
	Set_Func(F_LOADLIBRARYW, "LoadLibraryW", 0, 0, 0, (void *)H_LoadLibraryW);
	Set_Func(F_LOADLIBRARYEXA, "LoadLibraryExA", 0, 0, 0, (void *)H_LoadLibraryExA);
	Set_Func(F_LOADLIBRARYEXW, "LoadLibraryExW", 0, 0, 0, (void *)H_LoadLibraryExW);
	Set_Func(F_FREELIBRARY, "FreeLibrary", 0, 0, 0, (void *)H_FreeLibrary);
	Set_Func(F_GETPROCADDRESS, "GetProcAddress", 0, 0, 0, (void *)H_GetProcAddress);
	Set_Func(F_GETSYSTEMTIMEPRECISEASFILETIME, "GetSystemTimePreciseAsFileTime", 0, 1, 1,
		(void *)H_GetSystemTimePreciseAsFileTime);
	Resolve_Reals();

	/* the threads already running: marked before_init */
	snap = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
	if (snap != INVALID_HANDLE_VALUE) {
		THREADENTRY32 te;
		DWORD pid = GetCurrentProcessId();
		te.dwSize = sizeof(te);
		if (Thread32First(snap, &te)) {
			do {
				if (te.th32OwnerProcessID == pid) {
					int slot = Find_Thread(te.th32ThreadID, 1);
					HANDLE h = OpenThread_ ? OpenThread_(0x40, FALSE, te.th32ThreadID) : NULL;
					Threads[slot].before = 1;
					if (h) { Threads[slot].start = Start_Of(h); CloseHandle(h); }
				}
				te.dwSize = sizeof(te);
			} while (Thread32Next(snap, &te));
		}
		CloseHandle(snap);
	}
	Clog("detclock: %s; main thread %lu; program folder %S; %d threads before init; loader barrier %08lX,%08lX\n",
		Mode == 2 ? "virtual" : "census", MainTid, ExeDir, ThreadCount, LoaderSite, LoaderQueue);
	QueryPerformanceFrequency(&RealFreq);
	QueryPerformanceCounter(&RealStart);
	Patch_All();
	Write_Census();
	{
		DWORD tid;
		HANDLE h = CreateThread(NULL, 0, Watchdog, NULL, 0, &tid);		/* this module's import: never patched */
		if (h) { Clog("watchdog thread %lu\n", tid); CloseHandle(h); }
	}
}

void Detclock_Hold(int on)
{
	InterlockedExchange((LONG *)&WatchHeld, on ? 1 : 0);
}

int Detclock_Thread_Kind(void)
{
	DWORD tid;
	if (!Mode) return 0;
	tid = GetCurrentThreadId();
	if (tid == MainTid) return 'm';
	if (LoaderTid && tid == LoaderTid) return 'l';
	if (RelTid && tid == RelTid) return 'r';
	return 't';
}

void Detclock_Present(void)
{
	DWORD tid = GetCurrentThreadId();
	unsigned __int64 before;
	int load;
	if (!Mode) return;
	if (tid == MainTid) Read_Disk_Bases();		/* new modules' files, with no lock held */
	load = Mode == 2 && tid == MainTid && Load_Present();
	Barrier();
	Workers_Finish();
	EnterCriticalSection(&Lock);
	if (!MainChecked) {
		MainChecked = 1;
		if (tid != MainTid) {
			Clog("first Present from thread %lu, not %lu (DLL_PROCESS_ATTACH's): it is the main thread now\n", tid, MainTid);
			MainTid = tid;
		}
		else Clog("first Present from the main thread %lu\n", tid);
	}
	if (tid != MainTid) OffPresentCalls++;
	Presents++;
	before = Now;
	if (load) {
		LoadPresents++;
	} else if (Mode == 2) {
		Now = (Now / U_PER_FRAME + 1) * U_PER_FRAME;
		PresentAdvance += Now - before;
		SpinReads = 0;
	}
	StepMs = (unsigned long)(Now / U_PER_MS);
	if (FrameFile) {
		fprintf(FrameFile, "%lu %.3f %lu %08lx %lu %lu %lu %lu %d\n", Presents, (double)(__int64)Now / U_PER_MS, FrameCalls, FrameHash,
			FrameSleepMs, SpinAdvances, FrameOther, FrameBarrierWaits, load);
		fflush(FrameFile);		/* complete at a taskkill /F (no Detclock_Exit): the file-head comment */
	}
	if (CallFile) fflush(CallFile);
	FrameCalls = 0;
	FrameBarrierWaits = 0;
	FrameOther = 0;
	FrameSleepMs = 0;
	SpinAdvances = 0;
	FrameHash = 2166136261UL;
	LeaveCriticalSection(&Lock);
	if (Mode == 2) Release_Pass();
	InterlockedIncrement((LONG *)&WatchPresents);
	if (Mode == 2 && !FastSleep && RealFreq.QuadPart) {
		LARGE_INTEGER t;
		__int64 virt_ms = (__int64)(Now / U_PER_MS), real_ms;
		QueryPerformanceCounter(&t);
		real_ms = (t.QuadPart - RealStart.QuadPart) * 1000 / RealFreq.QuadPart;
		if (virt_ms > real_ms) REAL(F_SLEEP, void (WINAPI *)(DWORD))((DWORD)(virt_ms - real_ms));
	}
	if (Pace60 && RealFreq.QuadPart) {
		static LARGE_INTEGER first;
		LARGE_INTEGER t;
		__int64 due_ms, real_ms;
		QueryPerformanceCounter(&t);
		if (!first.QuadPart) first = t;
		due_ms = (__int64)Presents * 1000 / 60;
		real_ms = (t.QuadPart - first.QuadPart) * 1000 / RealFreq.QuadPart;
		if (due_ms > real_ms) REAL(F_SLEEP, void (WINAPI *)(DWORD))((DWORD)(due_ms - real_ms));
	}
	if (Presents % 300 == 0) {
		Write_Census();
		if (Presents % 3000 == 0) Log_Modules();
	}
}

void Detclock_Exit(void)
{
	if (!Mode) return;
	if (FrameFile) { fflush(FrameFile); fclose(FrameFile); FrameFile = NULL; }
	if (CallFile) { fflush(CallFile); fclose(CallFile); CallFile = NULL; }
	Write_Census();
	Log_Modules();
	if (CensusFile != INVALID_HANDLE_VALUE) { CloseHandle(CensusFile); CensusFile = INVALID_HANDLE_VALUE; }
	Clog("detclock: exit after %lu Presents, virtual %.3f ms\n", Presents, (double)(__int64)Now / U_PER_MS);
	if (LogFile) { fclose(LogFile); LogFile = NULL; }
}
