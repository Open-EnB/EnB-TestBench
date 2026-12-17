// Earth & Beyond client (reconstruction)
/*
** fpuwatch: the main thread's x87 control word under the d3d8 proxy (D3D8SHOT_FPUWATCH=1).
**
** x87 state is per thread, so only the main thread's word counts (the one that draws). fnstcw only reads it: the
** watch changes no FPU state, and it writes its own file (<D3D8SHOT_DIR>\fpuwatch.log), not d3d8shot.log, whose
** lines a harness reads and counts.
**
** Lines ("cw XXXX pc NN rc R": the raw word, the precision control's bits 8-9 as significand bits 24 / 53 / 64, the
** rounding control's bits 10-11):
**   proxy load: ...                          the word at DLL_PROCESS_ATTACH (after this DLL's own CRT startup)
**   frame N CreateDevice(flags F) = HR: before ..., after ...        (and Reset)
**   frame N cw ...                           every 50th Present and the first, changed or not
**   frame N CHANGE ... -> ... at WHAT ra A (module+offset); previous check: WHAT ra A (module+offset), frame M
**                                            the change happened between the two named calls of the main thread
**   frame N LoadLibraryA("x") ra A: before ..., after ...            the main thread's loads through a hooked import
**   frame N module x.dll loaded at B on thread T (main): cw at the notification ..., at the next check ...
**                                            the loader's own notification (LdrRegisterDllNotification): every module,
**                                            however it was loaded, before its DllMain runs
**   frame N projection m0 H m5 H cw ... thread T ra A                 each distinct projection the program sets
**   frame N at A ecx E args H H [ecx+B0] H cw ... thread T ra A       D3D8SHOT_FPUWATCH_AT=ADDR=BYTES[,ADDR=BYTES]
**                                            (hex): the entry of the function at ADDR, patched only where the code
**                                            there is BYTES exactly (whole instructions, 5 to 16 bytes, position
**                                            independent: they run from a copy); logged when the word, the thread, the
**                                            first two stack arguments or [ecx+B0] (CameraClass's aspect ratio for
**                                            Set_View_Plane) differ from that entry's last
**   frame N at A ... s1 "TEXT" f2 H H H (D, D, D)                    D3D8SHOT_FPUWATCH_AT=ADDR=BYTES:S1:F2 (2026-12-16):
**                                            ':Sn' logs stack argument n (1 the first) as a C string (at most 120
**                                            characters), ':Fn' the three floats it points to as bits and %.9g (a
**                                            const Vector3 &); a probe with either logs every hit (up to 5000 lines),
**                                            not only the changed ones. The entry's other fields as above
**
** C89 for VC6; no SDK headers beyond windows.h.
*/

#include <windows.h>
#include <ctype.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "fpuwatch.h"

extern unsigned long WINAPI D3d8shot_Frame(void);		/* d3d8shot.c: the frame being drawn */

typedef struct { USHORT Length, MaximumLength; WCHAR *Buffer; } Fw_Name;
typedef struct { ULONG Flags; const Fw_Name *Full, *Base; void *DllBase; ULONG SizeOfImage; } Fw_Note;
typedef void (CALLBACK *Fw_Notify)(ULONG, const Fw_Note *, void *);
typedef LONG (WINAPI *Fw_Register)(ULONG, Fw_Notify, void *, void **);
typedef LONG (WINAPI *Fw_Unregister)(void *);
typedef BOOL (WINAPI *Fw_HandleEx)(DWORD, LPCSTR, HMODULE *);

#define QUEUE	256
typedef struct {
	char name[64];
	DWORD base, tid;
	WORD cw;
	int gone;
} Loaded;

int						Fpuwatch_On = 0;
static FILE *			File = NULL;
static CRITICAL_SECTION	FileLock;
static CRITICAL_SECTION	QueueLock;			/* the notifications', held for nothing that takes another lock */
static Loaded			Queue[QUEUE];
static volatile int		Queued = 0;
static int				QueueLost = 0;
static DWORD			MainTid = 0;
static int				Presented = 0;
static WORD				Last = 0;
static const char *		PrevWhat = "proxy load";
static DWORD			PrevRa = 0;
static unsigned long	PrevFrame = 0;
static void *			Cookie = NULL;
static Fw_HandleEx		HandleEx = NULL;

#define PROJECTIONS		512
static DWORD			Proj[PROJECTIONS][2];
static int				ProjCount = 0;
static WORD				ProjWord = 0;
static DWORD			ProjTid = 0;

#define PROBES			4
#define PROBE_LINES		200
#define PROBE_DEREF_LINES	5000	/* a probe with ':Sn' / ':Fn' logs every hit */
typedef struct {
	DWORD addr, arg1, arg2, field, tid;
	WORD cw;
	int lines;
	int str_arg, flt_arg;		/* ':Sn' / ':Fn': the stack argument logged as a string / as 3 floats (0: none) */
} Probe;
static Probe			Probes[PROBES];
static int				ProbeCount = 0;

WORD Fpuwatch_Word(void)
{
	WORD cw;
	__asm { fnstcw cw }
	return cw;
}

/* "cw 027F pc 53 rc nearest" */
static const char *Say_Word(char *out, WORD cw)
{
	static const char *pc[4] = { "24", "??", "53", "64" };
	static const char *rc[4] = { "nearest", "down", "up", "chop" };
	sprintf(out, "cw %04X pc %s rc %s", cw, pc[(cw >> 8) & 3], rc[(cw >> 10) & 3]);
	return out;
}

/* "0079ABCD (client.exe+0x39ABCD)" */
static const char *Say_Ra(char *out, DWORD ra)
{
	HMODULE h = NULL;
	char path[MAX_PATH], *n;
	if (!ra) { strcpy(out, "-"); return out; }
	if (HandleEx && HandleEx(6 /* FROM_ADDRESS | UNCHANGED_REFCOUNT */, (LPCSTR)ra, &h) && h
			&& GetModuleFileNameA(h, path, sizeof(path))) {
		n = strrchr(path, '\\');
		_snprintf(out, 127, "%08lX (%s+0x%lX)", ra, n ? n + 1 : path, ra - (DWORD)h);
		out[127] = 0;
		return out;
	}
	sprintf(out, "%08lX (no module)", ra);
	return out;
}

static void Line(const char *format, ...)
{
	va_list va;
	if (!File) return;
	EnterCriticalSection(&FileLock);
	va_start(va, format);
	vfprintf(File, format, va);
	va_end(va);
	fflush(File);
	LeaveCriticalSection(&FileLock);
}

/* the loader's notification, under its lock and before the module's DllMain: kept, written by the main thread's next
   check */
static void CALLBACK Notify(ULONG reason, const Fw_Note *note, void *context)
{
	WORD cw = Fpuwatch_Word();
	Loaded *l;
	int i, n;
	EnterCriticalSection(&QueueLock);
	if (Queued < QUEUE) {
		l = &Queue[Queued];
		n = note->Base->Length / 2;
		for (i = 0; i < n && i < (int)sizeof(l->name) - 1; i++) l->name[i] = (char)note->Base->Buffer[i];
		l->name[i] = 0;
		l->base = (DWORD)note->DllBase;
		l->tid = GetCurrentThreadId();
		l->cw = cw;
		l->gone = reason != 1;
		Queued++;
	}
	else QueueLost++;
	LeaveCriticalSection(&QueueLock);
}

/* the queued modules, written with the word now; their names into list */
static void Flush_Modules(unsigned long frame, const char *what, WORD cw, char *list, int size)
{
	static Loaded done[QUEUE];			/* the main thread's only */
	char a[48], b[48];
	int i, n, lost;
	EnterCriticalSection(&QueueLock);
	n = Queued;
	lost = QueueLost;
	memcpy(done, Queue, n * sizeof(Loaded));
	Queued = 0;
	QueueLost = 0;
	LeaveCriticalSection(&QueueLock);
	list[0] = 0;
	for (i = 0; i < n; i++) {
		Loaded *l = &done[i];
		Line("frame %lu module %s %s at %08lX on thread %lu%s: cw at the notification %s; main's at the next check (%s) %s\n",
			frame, l->name, l->gone ? "unloaded" : "loaded", l->base, l->tid, l->tid == MainTid ? " (main)" : "",
			Say_Word(a, l->cw), what, Say_Word(b, cw));
		if ((int)(strlen(list) + strlen(l->name)) + 3 < size) {
			strcat(list, " ");
			if (l->gone) strcat(list, "-");
			strcat(list, l->name);
		}
	}
	if (lost) Line("frame %lu: %d module notifications lost (queue full)\n", frame, lost);
}

/* a check point of the main thread with something to say */
static void Report(const char *what, DWORD ra, WORD cw, unsigned long frame)
{
	char list[512], a[48], b[48], r[128], p[128];
	list[0] = 0;
	if (Queued) Flush_Modules(frame, what, cw, list, sizeof(list));
	if (cw != Last) {
		Line("frame %lu CHANGE %s -> %s at %s ra %s; previous check: %s ra %s, frame %lu%s%s\n", frame, Say_Word(a, Last),
			Say_Word(b, cw), what, Say_Ra(r, ra), PrevWhat, Say_Ra(p, PrevRa), PrevFrame,
			list[0] ? "; modules since the last check:" : "", list);
		Last = cw;
	}
}

void Fpuwatch_Check(const char *what, DWORD ra)
{
	WORD cw;
	unsigned long frame;
	DWORD err;
	if (!Fpuwatch_On || GetCurrentThreadId() != MainTid) return;
	cw = Fpuwatch_Word();
	frame = D3d8shot_Frame();
	if (cw != Last || Queued) {
		err = GetLastError();
		Report(what, ra, cw, frame);
		SetLastError(err);
	}
	PrevWhat = what;
	PrevRa = ra;
	PrevFrame = frame;
}

void Fpuwatch_Load(const char *what, const char *arg, DWORD ra, WORD before)
{
	WORD after = Fpuwatch_Word();
	char a[48], b[48], r[128];
	DWORD err;
	if (!Fpuwatch_On || GetCurrentThreadId() != MainTid) return;
	err = GetLastError();
	Line("frame %lu %s(\"%s\") ra %s: before %s, after %s%s\n", D3d8shot_Frame(), what, arg, Say_Ra(r, ra),
		Say_Word(a, before), Say_Word(b, after), before != after ? "  <-- CHANGED BY THIS CALL" : "");
	SetLastError(err);
	Fpuwatch_Check(what, ra);
}

void Fpuwatch_Device(const char *what, DWORD flags, HRESULT hr, DWORD ra, WORD before)
{
	WORD after = Fpuwatch_Word();
	char a[48], b[48], r[128];
	if (!Fpuwatch_On) return;
	Line("frame %lu %s(flags %08lX%s) = %08lX on thread %lu%s, ra %s: before %s, after %s\n", D3d8shot_Frame(), what, flags,
		flags & 2 ? " FPU_PRESERVE" : "", hr, GetCurrentThreadId(), GetCurrentThreadId() == MainTid ? " (main)" : "",
		Say_Ra(r, ra), Say_Word(a, before), Say_Word(b, after));
	Fpuwatch_Check(what, ra);
}

void Fpuwatch_Present(unsigned long frame, DWORD ra)
{
	char a[48];
	DWORD tid = GetCurrentThreadId();
	if (!Fpuwatch_On) return;
	if (!Presented) {
		Presented = 1;
		if (tid != MainTid) {
			Line("first Present on thread %lu, not %lu (the proxy's load): it is the main thread now, %s\n", tid, MainTid,
				Say_Word(a, Fpuwatch_Word()));
			MainTid = tid;
			Last = Fpuwatch_Word();
		}
	}
	Fpuwatch_Check("Present", ra);
	if (tid == MainTid && (frame == 1 || frame % 50 == 0)) Line("frame %lu %s\n", frame, Say_Word(a, Fpuwatch_Word()));
}

void Fpuwatch_Projection(const float *m, unsigned long frame, DWORD ra)
{
	DWORD m0, m5, tid = GetCurrentThreadId();
	WORD cw = Fpuwatch_Word();
	char a[48], r[128];
	int i;
	if (!Fpuwatch_On || !m) return;
	m0 = ((const DWORD *)m)[0];
	m5 = ((const DWORD *)m)[5];
	for (i = 0; i < ProjCount; i++) if (Proj[i][0] == m0 && Proj[i][1] == m5) break;
	if (i < ProjCount && cw == ProjWord && tid == ProjTid) return;
	if (i == ProjCount) {
		if (ProjCount >= PROJECTIONS) return;
		Proj[ProjCount][0] = m0;
		Proj[ProjCount][1] = m5;
		ProjCount++;
	}
	ProjWord = cw;
	ProjTid = tid;
	Line("frame %lu projection m0 %08lx m5 %08lx %s thread %lu%s ra %s\n", frame, m0, m5, Say_Word(a, cw), tid,
		tid == MainTid ? " (main)" : " (NOT the main thread)", Say_Ra(r, ra));
}

static int Readable(const void *p, DWORD n)
{
	MEMORY_BASIC_INFORMATION mi;
	if (!VirtualQuery(p, &mi, sizeof(mi)) || mi.State != MEM_COMMIT || (mi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return 0;
	return (DWORD)p + n <= (DWORD)mi.BaseAddress + mi.RegionSize;
}

/* from a probe's stub, before the function's own first instruction. regs: PUSHAD's eight (edi esi ebp esp ebx edx ecx
   eax), the flags, the return address, the stack arguments. Integer code only: the program's FPU is not touched */
static void __cdecl Probe_Hit(int i, DWORD *regs)
{
	Probe *p = &Probes[i];
	DWORD ecx = regs[6], tid = GetCurrentThreadId(), field = 0, err = GetLastError();
	WORD cw = Fpuwatch_Word();
	char a[48], r[128];
	if (Readable((const void *)(ecx + 0xB0), 4)) field = *(const DWORD *)(ecx + 0xB0);
	if ((p->str_arg || p->flt_arg) && p->lines < PROBE_DEREF_LINES) {
		char extra[256];
		int k = 0;
		extra[0] = 0;
		if (p->str_arg) {
			const char *str = (const char *)regs[9 + p->str_arg];
			k += sprintf(extra + k, " s%d \"", p->str_arg);
			while (k < 120 + 8 && Readable(str, 1) && *str) {
				extra[k++] = (*str >= 32 && *str < 127 && *str != '"') ? *str : '?';
				str++;
			}
			k += sprintf(extra + k, "\"");
		}
		if (p->flt_arg) {
			const DWORD *f = (const DWORD *)regs[9 + p->flt_arg];
			if (Readable(f, 12)) {
				k += sprintf(extra + k, " f%d %08lx %08lx %08lx (%.9g, %.9g, %.9g)", p->flt_arg, f[0], f[1], f[2],
					(double)*(const float *)&f[0], (double)*(const float *)&f[1], (double)*(const float *)&f[2]);
			} else {
				k += sprintf(extra + k, " f%d unreadable", p->flt_arg);
			}
		}
		p->lines++;
		Line("frame %lu at %08lX ecx %08lX args %08lx %08lx%s %s thread %lu%s ra %s\n", D3d8shot_Frame(), p->addr, ecx,
			regs[10], regs[11], extra, Say_Word(a, cw), tid, tid == MainTid ? " (main)" : " (NOT the main thread)",
			Say_Ra(r, regs[9]));
		SetLastError(err);
		return;
	}
	if (p->lines < PROBE_LINES && (!p->lines || p->cw != cw || p->tid != tid || p->arg1 != regs[10] || p->arg2 != regs[11]
			|| p->field != field)) {
		p->lines++;
		p->cw = cw;
		p->tid = tid;
		p->arg1 = regs[10];
		p->arg2 = regs[11];
		p->field = field;
		Line("frame %lu at %08lX ecx %08lX args %08lx %08lx [ecx+B0] %08lx %s thread %lu%s ra %s\n", D3d8shot_Frame(),
			p->addr, ecx, regs[10], regs[11], field, Say_Word(a, cw), tid, tid == MainTid ? " (main)" : " (NOT the main thread)",
			Say_Ra(r, regs[9]));
	}
	SetLastError(err);
}

/* pushfd; pushad; Probe_Hit(i, esp); popad; popfd; the n bytes of the function; jmp back */
static int Probe_Put(DWORD at, const unsigned char *bytes, int n)
{
	unsigned char *s, *q;
	DWORD old;
	if (ProbeCount >= PROBES || !Readable((const void *)at, n) || memcmp((const void *)at, bytes, n)) return 0;
	s = (unsigned char *)VirtualAlloc(NULL, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
	if (!s) return 0;
	q = s;
	*q++ = 0x9C;							/* pushfd */
	*q++ = 0x60;							/* pushad */
	*q++ = 0x8B; *q++ = 0xC4;				/* mov eax, esp */
	*q++ = 0x50;							/* push eax */
	*q++ = 0x68; *(DWORD *)q = ProbeCount; q += 4;				/* push i */
	*q++ = 0xB8; *(DWORD *)q = (DWORD)Probe_Hit; q += 4;		/* mov eax, Probe_Hit */
	*q++ = 0xFF; *q++ = 0xD0;				/* call eax */
	*q++ = 0x83; *q++ = 0xC4; *q++ = 0x08;	/* add esp, 8 */
	*q++ = 0x61;							/* popad */
	*q++ = 0x9D;							/* popfd */
	memcpy(q, bytes, n); q += n;
	*q++ = 0xE9; *(DWORD *)q = (at + n) - ((DWORD)q + 4);		/* jmp back */
	Probes[ProbeCount++].addr = at;
	if (!VirtualProtect((void *)at, n, PAGE_EXECUTE_READWRITE, &old)) return 0;
	*(unsigned char *)at = 0xE9;
	*(DWORD *)(at + 1) = (DWORD)s - (at + 5);
	memset((void *)(at + 5), 0xCC, n - 5);
	VirtualProtect((void *)at, n, old, &old);
	FlushInstructionCache(GetCurrentProcess(), (void *)at, n);
	return 1;
}

void Fpuwatch_Patch(void)
{
	static int done = 0;
	char v[256], *q;
	if (!Fpuwatch_On || done) return;
	done = 1;
	if (!GetEnvironmentVariableA("D3D8SHOT_FPUWATCH_AT", v, sizeof(v))) return;
	for (q = v; *q; ) {
		unsigned char bytes[16];
		DWORD at = strtoul(q, &q, 16);
		int n = 0;
		if (*q == '=') q++;
		while (n < 16 && isxdigit((unsigned char)q[0]) && isxdigit((unsigned char)q[1])) {
			char two[3];
			two[0] = q[0]; two[1] = q[1]; two[2] = 0;
			bytes[n++] = (unsigned char)strtoul(two, NULL, 16);
			q += 2;
		}
		if (at && n >= 5) {
			int ok = Probe_Put(at, bytes, n);
			Line("probe %08lX: %s\n", at, ok ? "patched" : "not this program's code: left alone");
			while (*q == ':' && q[1]) {
				char kind = (char)toupper((unsigned char)q[1]);
				int arg = (int)strtoul(q + 2, &q, 10);
				if (ok && arg >= 1 && arg <= 8 && kind == 'S') Probes[ProbeCount - 1].str_arg = arg;
				else if (ok && arg >= 1 && arg <= 8 && kind == 'F') Probes[ProbeCount - 1].flt_arg = arg;
			}
		}
		while (*q && *q != ',') q++;
		if (*q) q++;
	}
}

void Fpuwatch_Init(void)
{
	char v[8], dir[MAX_PATH], path[MAX_PATH + 32], a[48];
	Fw_Register reg;
	if (Fpuwatch_On || !GetEnvironmentVariableA("D3D8SHOT_FPUWATCH", v, sizeof(v)) || v[0] != '1') return;
	if (!GetEnvironmentVariableA("D3D8SHOT_DIR", dir, sizeof(dir))) GetCurrentDirectoryA(sizeof(dir), dir);
	_snprintf(path, sizeof(path) - 1, "%s\\fpuwatch.log", dir);
	path[sizeof(path) - 1] = 0;
	File = fopen(path, "w");
	if (!File) return;
	InitializeCriticalSection(&FileLock);
	InitializeCriticalSection(&QueueLock);
	HandleEx = (Fw_HandleEx)GetProcAddress(GetModuleHandleA("kernel32.dll"), "GetModuleHandleExA");
	MainTid = GetCurrentThreadId();
	Last = Fpuwatch_Word();
	Fpuwatch_On = 1;
	Line("proxy load: thread %lu (main), %s\n", MainTid, Say_Word(a, Last));
	reg = (Fw_Register)GetProcAddress(GetModuleHandleA("ntdll.dll"), "LdrRegisterDllNotification");
	if (!reg || reg(0, Notify, NULL, &Cookie) != 0) Line("no module notifications (LdrRegisterDllNotification)\n");
}

void Fpuwatch_Exit(void)
{
	Fw_Unregister unreg;
	char a[48];
	if (!Fpuwatch_On) return;
	unreg = (Fw_Unregister)GetProcAddress(GetModuleHandleA("ntdll.dll"), "LdrUnregisterDllNotification");
	if (unreg && Cookie) unreg(Cookie);
	Fpuwatch_On = 0;
	Line("detach at frame %lu: %s\n", D3d8shot_Frame(), Say_Word(a, Fpuwatch_Word()));
	fclose(File);
	File = NULL;
}
