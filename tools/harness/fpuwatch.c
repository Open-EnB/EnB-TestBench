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
**   frame N at A ... m EXPR=BITS (D) z EXPR="TEXT" fsw W top T st0 H80 (D) ... stack: A+OFF>T ...
**                                            (2026-12-16, EnB-Next #37) more ':' options per probe, any of them making
**                                            it log every hit (up to 20000 lines a probe). ADDR may be any instruction,
**                                            not only an entry: the stub saves the whole FPU/SSE state (FXSAVE, then
**                                            FNINIT for its own use) and restores it (FXRSTOR) with the flags and
**                                            registers, so a probe between two x87 instructions changes nothing:
**                                            ':WFIRST-LAST' only in those frames (D3d8shot_Frame, as audio.jsonl's f)
**                                            ':MEXPR' (up to 32 :M and :Z) a DWORD as bits and float. EXPR: a base, then
**                                            '+HEX' / '-HEX' offsets, each one added and then read through: 'a1+60'
**                                            [arg1+0x60], 'ecx+10+2C' [[ecx+0x10]+0x2C], 'esp+24' [esp+0x24] (esp as at
**                                            the probed instruction), 'esi' esi itself, '#BFAE3C+0' [0xBFAE3C]. Bases:
**                                            a1-a8 (stack arguments at an entry), eax ecx edx ebx esp ebp esi edi, #ABS
**                                            ':ZEXPR' the value of EXPR as a pointer to a C string (at most 80 chars)
**                                            ':X' the x87 status word, its TOP and each valid ST(i) as its 80 bits
**                                            (sign and exponent first) and %.9g: the values an fcom compares
**                                            ':K' a stack scan: the word at esp (at an entry, the return address), then
**                                            up to 15 words above it that look like returns into the exe, each
**                                            ADDR+OFF>TARGET (TARGET the direct call's, '?' an indirect one), as
**                                            D3D8SHOT_STACK_AT's; symbolize.py MAPFILE fpuwatch.log names them
**                                            ':R' (at an entry only) the return too: the main thread's return address
**                                            is swapped for a stub (up to 64 calls deep) that logs
**   frame N ret A eax E edx D fsw W top T [st0 ...] cw ... ra R   the probe at A's function returned to R: eax,
**                                            edx, the x87 stack (a float result in st0), then goes on to R
**   frame N count C at A [first m EXPR=V last m EXPR=V] callers H   ':C' (2026-12-16, A10 triage): no line per hit
**                                            but one per frame with hits, the main thread's only: their count, the
**                                            first ':M' expression's value at the frame's first and last hit (e.g. the
**                                            CRT rand() seed: retail A28A36=8b481469c9fd430300:C:Meax+14) and an FNV-1a
**                                            of the words at esp in hit order (exe-specific: callers, not comparable
**                                            across exes). Written at the main thread's Present of that frame (so a
**                                            ':W' window's last frame too, and a client killed with taskkill /F loses
**                                            nothing), else at the next hit or at exit; within the 20000-line cap
**                                            ':QEXPR=HEX' (up to 4): only the hits where the DWORD EXPR reads equals HEX
**                                            (e.g. one colour's input bits inside a function called 10000 times). HEX
**                                            is one or more hex digits up to the option's end; anything else is
**                                            logged as 'is not EXPR=HEX: ignored'
**                                            A probe's BYTES must be whole, position-independent instructions (no
**                                            relative jump or call: they run from a copy) and no other code may jump
**                                            into them past ADDR (the bytes after the first 5 become int3).
**                                            tools/harness/probelog.py reads these lines (floats as bits, an 80-bit
**                                            register's exact value and the float an fstp would store)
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

#define PROBES			16
#define PROBE_LINES		200
#define PROBE_DEREF_LINES	20000	/* a probe with any ':' option logs every hit */
#define PROBE_MEMS		32
#define PROBE_OFFS		4
#define RET_DEPTH		64
typedef struct {
	char text[24];				/* as written: "a1+60", "esp+24", "ecx+10+2C" */
	int base;					/* 0-7: PUSHAD's slot (edi esi ebp esp ebx edx ecx eax), 8 + n: stack argument n, 16:
								   the number abs */
	int offs;					/* how many dereferences: each adds its offset, then reads a DWORD */
	long off[PROBE_OFFS];
	int str;					/* ':Z': the value is a pointer to a C string, logged as text */
	DWORD abs;					/* base 16: this number */
} Mem;
typedef struct {
	DWORD addr, arg1, arg2, field, tid;
	WORD cw;
	int lines;
	int str_arg, flt_arg;		/* ':Sn' / ':Fn': the stack argument logged as a string / as 3 floats (0: none) */
	unsigned long first, last;	/* ':WFIRST-LAST': only in those frames (0, 0: every frame) */
	int fpu, scan, ret, every;	/* ':X' the x87 stack, ':K' a stack scan, ':R' the return, every hit logged */
	int count;					/* ':C': one summary line per frame instead of a line per hit */
	int conds;					/* ':QEXPR=HEX': only hits where every such DWORD equals its value */
	Mem cond[4];
	DWORD condval[4];
	unsigned long cframe, chits;	/* ':C': the frame being counted, its hits */
	DWORD cfirst, clast, ccallers;	/* ':C': the first :M's value at the frame's first and last hit; FNV-1a of
								   the words at esp (at an entry, the return addresses) in hit order */
	int cvalid;
	int mems;
	Mem mem[PROBE_MEMS];		/* ':M...' */
} Probe;
static Probe			Probes[PROBES];
static int				ProbeCount = 0;
static DWORD			ExeLo = 0, ExeHi = 0;
static unsigned char *	RetStub = NULL;
static DWORD			RetRa[RET_DEPTH];		/* ':R': the hijacked return addresses of the main thread, innermost last */
static int				RetProbe[RET_DEPTH];
static int				RetDepth = 0;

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

static void Count_Flush_Done(unsigned long frame);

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
	if (tid == MainTid) Count_Flush_Done(frame);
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

/* the exe's image, for the stack scan */
static void Exe_Bounds(void)
{
	IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)GetModuleHandleA(NULL);
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)((char *)dos + dos->e_lfanew);
	ExeLo = (DWORD)dos;
	ExeHi = ExeLo + nt->OptionalHeader.SizeOfImage;
}

/* a word that points into the exe just after a call instruction (as d3d8shot.c's STACK_AT scan) */
static int Exe_Return(DWORD a)
{
	unsigned char *b = (unsigned char *)a;
	if (a < ExeLo + 0x1000 || a >= ExeHi || !Readable(b - 6, 6)) return 0;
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

/* an 80-bit register of the FXSAVE area as a double (the stub ran FNINIT: the FPU is ours here) */
static double Ext_Value(const unsigned char *p)
{
	double d;
	__asm {
		mov eax, p
		fld tbyte ptr [eax]
		fstp d
	}
	return d;
}

/* ':M' expression: the base's value, then for each offset [value + offset] */
static int Mem_Read(const Mem *m, const DWORD *regs, DWORD *out)
{
	DWORD v;
	int i;
	if (m->base < 8) v = m->base == 3 ? (DWORD)&regs[9] : regs[m->base];		/* esp: as at the probed instruction */
	else if (m->base == 16) v = m->abs;
	else v = regs[9 + (m->base - 8)];
	for (i = 0; i < m->offs; i++) {
		DWORD at = v + (DWORD)m->off[i];
		if (!Readable((const void *)at, 4)) return 0;
		v = *(const DWORD *)at;
	}
	*out = v;
	return 1;
}

/* " st0 4002c90fdaa22168c000 (3.14159265) st1 ..." (the valid registers of the FXSAVE area), with the control and
   status words */
static int Say_Fpu(char *out, const unsigned char *fx)
{
	WORD fcw = *(const WORD *)fx, fsw = *(const WORD *)(fx + 2);
	unsigned char ftw = fx[4];
	int top = (fsw >> 11) & 7, i, k, n = 0;
	n += sprintf(out + n, " fsw %04X top %d", fsw, top);
	for (i = 0; i < 8; i++) {
		const unsigned char *r = fx + 32 + 16 * i;
		if (!(ftw & (1 << ((top + i) & 7)))) continue;
		n += sprintf(out + n, " st%d ", i);
		for (k = 9; k >= 0; k--) n += sprintf(out + n, "%02x", r[k]);
		n += sprintf(out + n, " (%.9g)", Ext_Value(r));
	}
	(void)fcw;
	return n;
}

/* " stack: RA+0>TARGET ADDR+OFF>TARGET ..." from esp at the probe: the word there first (at an entry, the return
   address), then the words above it that look like returns into the exe (as D3D8SHOT_STACK_AT; '?' an indirect
   call), at most 16 */
static int Say_Stack(char *out, const DWORD *sp)
{
	DWORD top = Stack_Top();
	const DWORD *p;
	int n = 0, count = 0;
	if (!ExeLo) Exe_Bounds();
	n += sprintf(out + n, " stack:");
	for (p = sp; count < 16 && (DWORD)(p + 1) <= top && p < sp + 4096; p++) {
		DWORD a = *p;
		if (p != sp && !Exe_Return(a)) continue;
		n += sprintf(out + n, " %08lX+%lX", a, (DWORD)((p - sp) * 4));
		if (a >= ExeLo + 6 && a < ExeHi && Readable((const void *)(a - 5), 5) && ((unsigned char *)a)[-5] == 0xE8)
			n += sprintf(out + n, ">%08lX", a + *(DWORD *)(a - 4));
		else n += sprintf(out + n, ">?");
		count++;
	}
	return n;
}

static void Count_Flush(Probe *p);

/* ':C' probes, at the main thread's Present of frame (whose own code has run): each completed frame's line now, not at
   the next hit (a ':W' window's last frame) or at exit (taskkill /F skips DLL_PROCESS_DETACH) */
static void Count_Flush_Done(unsigned long frame)
{
	int k;
	for (k = 0; k < ProbeCount; k++)
		if (Probes[k].count && Probes[k].chits && Probes[k].cframe <= frame) Count_Flush(&Probes[k]);
}

/* ':C': the summary line of the frame counted so far (the count's, capped at PROBE_DEREF_LINES lines) */
static void Count_Flush(Probe *p)
{
	if (!p->chits) return;
	if (p->lines >= PROBE_DEREF_LINES) {	/* capped: nothing more, also not at exit or Present */
		p->chits = 0;
		return;
	}
	p->lines++;
	if (p->mems && p->cvalid)
		Line("frame %lu count %lu at %08lX first m %s=%08lx last m %s=%08lx callers %08lx\n", p->cframe, p->chits, p->addr,
			p->mem[0].text, p->cfirst, p->mem[0].text, p->clast, p->ccallers);
	else Line("frame %lu count %lu at %08lX callers %08lx\n", p->cframe, p->chits, p->addr, p->ccallers);
	p->chits = 0;
}

/* from a probe's stub, before the probed instruction. regs: PUSHAD's eight (edi esi ebp esp ebx edx ecx eax), the
   flags, the word at the probed esp (at an entry, the return address), the stack arguments. fx: the program's
   FXSAVE area (its FPU is restored from it after; the stub ran FNINIT, so this code may use the FPU) */
static void __cdecl Probe_Hit(int i, DWORD *regs, unsigned char *fx)
{
	Probe *p = &Probes[i];
	DWORD ecx = regs[6], tid = GetCurrentThreadId(), field = 0, err = GetLastError();
	WORD cw = *(const WORD *)fx;
	unsigned long frame = D3d8shot_Frame();
	char a[48], r[128];
	if (p->first && (frame < p->first || frame > p->last)) { SetLastError(err); return; }
	{
		int c;
		for (c = 0; c < p->conds; c++) {
			DWORD v;
			if (!Mem_Read(&p->cond[c], regs, &v) || v != p->condval[c]) { SetLastError(err); return; }
		}
	}
	if (Readable((const void *)(ecx + 0xB0), 4)) field = *(const DWORD *)(ecx + 0xB0);
	if (p->count) {			/* ':C': counted, a line per frame (on the frame's first hit after it, and at exit) */
		DWORD v = 0, ra = regs[9];
		int k, ok;
		if (tid != MainTid) { SetLastError(err); return; }		/* the main thread's hits only */
		ok = p->mems ? Mem_Read(&p->mem[0], regs, &v) : 0;
		if (p->chits && frame != p->cframe) Count_Flush(p);
		if (p->lines >= PROBE_DEREF_LINES) { SetLastError(err); return; }		/* capped: stop counting */
		if (!p->chits) { p->cframe = frame; p->cfirst = v; p->ccallers = 2166136261UL; p->cvalid = ok; }
		p->chits++;
		p->clast = v;
		p->cvalid = p->cvalid && ok;
		for (k = 0; k < 4; k++) { p->ccallers ^= (ra >> (8 * k)) & 0xFF; p->ccallers *= 16777619UL; }
		SetLastError(err);
		return;
	}
	if (p->every && p->lines < PROBE_DEREF_LINES) {
		static char extra[4096], stk[1024];	/* the main thread's (another thread: a rare race on a log line only) */
		int k = 0, j;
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
		for (j = 0; j < p->mems; j++) {
			DWORD v;
			if (!Mem_Read(&p->mem[j], regs, &v)) k += sprintf(extra + k, " m %s=unreadable", p->mem[j].text);
			else if (p->mem[j].str) {
				const char *str = (const char *)v;
				int c = 0;
				k += sprintf(extra + k, " z %s=\"", p->mem[j].text);
				while (c++ < 80 && Readable(str, 1) && *str) {
					extra[k++] = (*str > 32 && *str < 127 && *str != '"') ? *str : '?';
					str++;
				}
				k += sprintf(extra + k, "\"");
			}
			else k += sprintf(extra + k, " m %s=%08lx (%.9g)", p->mem[j].text, v, (double)*(const float *)&v);
		}
		if (p->fpu) k += Say_Fpu(extra + k, fx);
		if (p->ret && tid == MainTid && RetStub) {
			if (RetDepth < RET_DEPTH) {
				RetRa[RetDepth] = regs[9];
				RetProbe[RetDepth] = i;
				RetDepth++;
				regs[9] = (DWORD)RetStub;
			}
			else k += sprintf(extra + k, " (return not followed: %d deep)", RetDepth);
		}
		stk[0] = 0;
		if (p->scan) Say_Stack(stk, &regs[9]);
		p->lines++;
		Line("frame %lu at %08lX ecx %08lX args %08lx %08lx%s %s thread %lu%s ra %s%s\n", frame, p->addr, ecx,
			regs[10], regs[11], extra, Say_Word(a, cw), tid, tid == MainTid ? " (main)" : " (NOT the main thread)",
			Say_Ra(r, p->ret && regs[9] == (DWORD)RetStub ? RetRa[RetDepth - 1] : regs[9]), stk);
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
		Line("frame %lu at %08lX ecx %08lX args %08lx %08lx [ecx+B0] %08lx %s thread %lu%s ra %s\n", frame,
			p->addr, ecx, regs[10], regs[11], field, Say_Word(a, cw), tid, tid == MainTid ? " (main)" : " (NOT the main thread)",
			Say_Ra(r, regs[9]));
	}
	SetLastError(err);
}

/* ':R': the probed function returned (to RetStub, whose pushed slot regs[9] gets the real return address) */
static void __cdecl Ret_Hit(DWORD *regs, unsigned char *fx)
{
	DWORD err = GetLastError();
	char extra[512], a[48], r[128];
	int i, k = 0;
	if (!RetDepth) {		/* cannot happen: RetStub is only ever a return address pushed with an entry */
		Line("ret: no return address kept: the program cannot go on\n");
		ExitProcess(3);
	}
	RetDepth--;
	regs[9] = RetRa[RetDepth];
	i = RetProbe[RetDepth];
	k += Say_Fpu(extra + k, fx);
	Line("frame %lu ret %08lX eax %08lX edx %08lX%s %s thread %lu ra %s\n", D3d8shot_Frame(), Probes[i].addr, regs[7],
		regs[5], extra, Say_Word(a, *(const WORD *)fx), GetCurrentThreadId(), Say_Ra(r, regs[9]));
	SetLastError(err);
}

/* pushfd; pushad; FXSAVE to an aligned area; FNINIT; FN(args); FXRSTOR; popad; popfd. index < 0: no index argument
   (the return stub). Returns the next byte */
static unsigned char *Emit_Call(unsigned char *q, int index, void *fn)
{
	*q++ = 0x9C;							/* pushfd */
	*q++ = 0x60;							/* pushad */
	*q++ = 0x8B; *q++ = 0xC4;				/* mov eax, esp	(regs) */
	*q++ = 0x8B; *q++ = 0xDC;				/* mov ebx, esp	(kept across the call: callee-saved) */
	*q++ = 0x81; *q++ = 0xEC; *(DWORD *)q = 528; q += 4;		/* sub esp, 528 */
	*q++ = 0x83; *q++ = 0xE4; *q++ = 0xF0;	/* and esp, -16 */
	*q++ = 0x0F; *q++ = 0xAE; *q++ = 0x04; *q++ = 0x24;			/* fxsave [esp] */
	*q++ = 0xDB; *q++ = 0xE3;				/* fninit */
	*q++ = 0x8B; *q++ = 0xCC;				/* mov ecx, esp	(fx) */
	*q++ = 0x51;							/* push ecx */
	*q++ = 0x50;							/* push eax */
	if (index >= 0) { *q++ = 0x68; *(DWORD *)q = (DWORD)index; q += 4; }		/* push i */
	*q++ = 0xB8; *(DWORD *)q = (DWORD)fn; q += 4;				/* mov eax, fn */
	*q++ = 0xFF; *q++ = 0xD0;				/* call eax */
	*q++ = 0x83; *q++ = 0xC4; *q++ = (unsigned char)(index >= 0 ? 12 : 8);		/* add esp, 12 / 8 */
	*q++ = 0x0F; *q++ = 0xAE; *q++ = 0x0C; *q++ = 0x24;			/* fxrstor [esp] */
	*q++ = 0x8B; *q++ = 0xE3;				/* mov esp, ebx */
	*q++ = 0x61;							/* popad */
	*q++ = 0x9D;							/* popfd */
	return q;
}

/* the probe stub, then the n bytes of the program, then jmp back */
static int Probe_Put(DWORD at, const unsigned char *bytes, int n)
{
	unsigned char *s, *q;
	DWORD old;
	if (ProbeCount >= PROBES || !Readable((const void *)at, n) || memcmp((const void *)at, bytes, n)) return 0;
	s = (unsigned char *)VirtualAlloc(NULL, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
	if (!s) return 0;
	q = Emit_Call(s, ProbeCount, (void *)Probe_Hit);
	memcpy(q, bytes, n); q += n;
	*q++ = 0xE9; *(DWORD *)q = (at + n) - ((DWORD)q + 4);		/* jmp back */
	memset(&Probes[ProbeCount], 0, sizeof(Probe));
	Probes[ProbeCount++].addr = at;
	if (!VirtualProtect((void *)at, n, PAGE_EXECUTE_READWRITE, &old)) return 0;
	*(unsigned char *)at = 0xE9;
	*(DWORD *)(at + 1) = (DWORD)s - (at + 5);
	memset((void *)(at + 5), 0xCC, n - 5);
	VirtualProtect((void *)at, n, old, &old);
	FlushInstructionCache(GetCurrentProcess(), (void *)at, n);
	return 1;
}

/* push 0 (the slot Ret_Hit fills with the real return address); the call; ret */
static void Ret_Stub_Make(void)
{
	unsigned char *q;
	if (RetStub) return;
	RetStub = (unsigned char *)VirtualAlloc(NULL, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
	if (!RetStub) return;
	q = RetStub;
	*q++ = 0x6A; *q++ = 0x00;				/* push 0 */
	q = Emit_Call(q, -1, (void *)Ret_Hit);
	*q++ = 0xC3;							/* ret */
}

/* ':M' text: BASE[+OFF|-OFF]... (hex offsets), BASE a1-a8 or a register. 0: not one */
static int Mem_Parse(Mem *m, const char *text, int len)
{
	static const char *names[8] = { "edi", "esi", "ebp", "esp", "ebx", "edx", "ecx", "eax" };
	char t[64], *q = NULL;
	int i;
	if (len <= 0 || len >= (int)sizeof(m->text) || len >= (int)sizeof(t)) return 0;
	memcpy(t, text, len);
	t[len] = 0;
	strcpy(m->text, t);
	m->offs = 0;
	m->base = -1;
	for (i = 0; i < 8; i++) if (!_strnicmp(t, names[i], 3)) { m->base = i; q = t + 3; break; }
	if (m->base < 0 && t[0] == '#') {			/* an absolute address: '#BFAE3C+0' reads [0xBFAE3C] */
		m->base = 16;
		m->abs = strtoul(t + 1, &q, 16);
		if (q == t + 1) return 0;
	}
	else if (m->base < 0) {
		if ((t[0] != 'a' && t[0] != 'A') || t[1] < '1' || t[1] > '8') return 0;
		m->base = 8 + (t[1] - '0');
		q = t + 2;
	}
	while (*q == '+' || *q == '-') {
		int neg = *q == '-';
		char *e;
		unsigned long v = strtoul(q + 1, &e, 16);
		if (e == q + 1 || m->offs >= PROBE_OFFS) return 0;
		m->off[m->offs++] = neg ? -(long)v : (long)v;
		q = e;
	}
	return *q == 0;
}

void Fpuwatch_Patch(void)
{
	static int done = 0;
	static char v[4096];
	char *q;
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
			Probe *p = ok ? &Probes[ProbeCount - 1] : NULL;
			Line("probe %08lX: %s\n", at, ok ? "patched" : "not this program's code: left alone");
			while (*q == ':' && q[1]) {
				char kind = (char)toupper((unsigned char)q[1]);
				char *e = q + 2;
				while (*e && *e != ':' && *e != ',') e++;
				if (p && (kind == 'S' || kind == 'F')) {
					int arg = (int)strtoul(q + 2, NULL, 10);
					if (arg >= 1 && arg <= 8 && kind == 'S') p->str_arg = arg, p->every = 1;
					else if (arg >= 1 && arg <= 8) p->flt_arg = arg, p->every = 1;
				}
				else if (p && (kind == 'M' || kind == 'Z') && p->mems < PROBE_MEMS) {
					p->mem[p->mems].str = kind == 'Z';
					if (Mem_Parse(&p->mem[p->mems], q + 2, (int)(e - (q + 2)))) p->mems++, p->every = 1;
					else Line("probe %08lX: ':%c%.*s' is not BASE[+OFF]...: ignored\n", at, kind, (int)(e - (q + 2)), q + 2);
				}
				else if (p && kind == 'W') {
					char *d;
					p->first = strtoul(q + 2, &d, 10);
					p->last = *d == '-' ? strtoul(d + 1, NULL, 10) : p->first;
					if (!p->first) p->last = 0;
					p->every = 1;
				}
				else if (p && kind == 'X') p->fpu = 1, p->every = 1;
				else if (p && kind == 'K') p->scan = 1, p->every = 1;
				else if (p && kind == 'C') p->count = 1, p->every = 1;
				else if (p && kind == 'Q' && p->conds < 4) {
					char *eq = q + 2, *vend = NULL;
					DWORD val = 0;
					while (eq < e && *eq != '=') eq++;
					if (eq < e && eq + 1 < e && isxdigit((unsigned char)eq[1])) val = strtoul(eq + 1, &vend, 16);
					if (vend == e && Mem_Parse(&p->cond[p->conds], q + 2, (int)(eq - (q + 2)))) {
						p->condval[p->conds] = val;		/* the value first, then the count that makes it live */
						p->conds++;
						p->every = 1;
					}
					else Line("probe %08lX: ':Q%.*s' is not EXPR=HEX: ignored\n", at, (int)(e - (q + 2)), q + 2);
				}
				else if (p && kind == 'R') {
					Ret_Stub_Make();
					p->ret = 1, p->every = 1;
				}
				q = e;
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
	{
		int k;
		for (k = 0; k < ProbeCount; k++) if (Probes[k].count) Count_Flush(&Probes[k]);
	}
	Fpuwatch_On = 0;
	Line("detach at frame %lu: %s\n", D3d8shot_Frame(), Say_Word(a, Fpuwatch_Word()));
	fclose(File);
	File = NULL;
}
