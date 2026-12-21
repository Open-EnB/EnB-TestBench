/*
** The retail state hook (docs/client-contract.md C-STA-3; included by d3d8shot.c): the state log of a program that
** does not write one itself, retail's client.exe and client-exact, read from its objects at the frame point and
** written through the same path as the D3D8Shot_State export (C-STA-4), so "f", "ms" and the frames written are the
** export's: one call a Present, at Hook_Present's entry, before the frame point begins (State_Frame_Begin), the
** place the transitional client's own call has (DX8Wrapper::End_Scene, just before its Present).
**
** D3D8SHOT_STATEHOOK: the file tools/harness/statehook.py writes for the exe (detswitches.py sets it under the virtual
** clock): '# d3d8shot-statehook 1', 'pe STAMP SIZE' (the exe's TimeDateStamp and SizeOfImage: another exe, off),
** 'S NAME ADDR' (KernelInstance, ActiveUI, LeftStuckOn) and 'V ADDR NAME' (a vtable and its class). Read at the first
** Present (not under the loader lock; Init only runs from Direct3DCreate8, but the file is read on the main thread
** at its first frame all the same), and only when the run asks for state frames as the transitional client's own
** log does (statelog.cpp StateLog_Start_If_Asked: ENB_STATE_LOG, D3D8SHOT_FRAMES or D3D8SHOT_QUEUE set). Unset, or
** empty: off, nothing read. A program that calls D3D8Shot_State itself turns the hook off at its first call (noted).
**
** What is read, EnB-Next's statelog_source.cpp field by field (its definitions; the offsets are retail's, each
** checked in the exe's code by statehook.py CHECKS before the file is written):
**   task    KernelClass::Instance (S KernelInstance) -> Current_Task (+0x04); its As_Login_Task (vtable +0x08) and
**           As_Client_Task (+0x0C) answers, read from their code, not called: 'mov eax, ecx; ret' is the task itself,
**           'xor eax, eax; ret' none (jmp thunks followed). "login", "client", else "none"
**   view    login: CharacterView (+0x10) -> "CharacterViewClass", none -> "none"; client: the task's Client (+0x78),
**           its CurrentView (+0x1350) named by the member it equals: MainView +0x1354 "MainViewClass", +0x1358
**           "MenuViewClass", StarbaseView +0x135C, Movie3DView +0x1360, ScriptedMovieView +0x1364, LoadingView +0x1368
**           (the class names); any other "none"
**   ship    null but in the client task with the main view current, no sector handoff (IsInitializing +0x1198 0),
**           the loading view not loading (LoadingView +0x68 0) and the avatar found: ClientClass::AvatarID +0x112C
**           in ObjectList (257 buckets at +0x38: key % 257; a node's key +0x14, flags +0x18 with bit 1 the last of
**           its bucket, next +0x04, record +0x10; Get_Avatar's own walk) with a RenderObject (+0xAC). pos and rot
**           from its Transform (+0x1C, three rows of four floats: rot the 3x3, pos the fourth column), as bits. vel:
**           not the hook's: it writes "00000000" three times and D3D8Shot_State puts the proxy's own in their place,
**           (pos - the previous line's pos) / (this line's ms - the previous line's ms), the same for every writer
**           (d3d8shot.c, State_Vel). EnB-Next's StateLog_Ship divides by ClientClass::CurrentTime (+0x10BC); the
**           two agree on every ship line of the default set (31871 in retail's)
**   target  MainView's cockpit (+0x1D0) -> scanner (+0xD4) -> object (+0x88) -> GameID (+0x90)
**           (MainViewClass::Get_Target_Object), null without one
**   windows the current view's InterfaceObjects (head +0x0C; a node's next +0x00, data +0x04) whose Active (+0x7C) is
**           set, in list order (ViewClass::Process), each by its vtable's class; "?" when no vtable of the file
**           names it (a template's, which statehook.py leaves unnamed)
**   focus   TextGadgetClass::_ActiveUI (S ActiveUI), else LeftStuckOn (S LeftStuckOn): its tooltip name (+0x24, a
**           char *) or, without one or with an empty one, its vtable's class ("?" when unnamed); null without
**           either gadget, or when a read of it faults
**   cursor  the virtual input's cursor (D3D8SHOT_INPUT=1: In_Cursor, the client pixels the program's GetCursorPos
**           and ScreenToClient give; (0, 0) until the first mouse message, C-INP-5); without the virtual input the
**           real cursor in the client pixels of the device's top-level window (the one CreateDevice got)
**   audio   written 0: D3D8Shot_State puts the proxy's own count there, as for every writer (Sh_Audio, called from
**           the export): the game's audio items stamped with the frame (open, start, stop, end, pause, resume,
**           close: mss32log.c calls D3d8shot_Audio_Item with each one's "f", logged or not). An item stamped with a frame
**           after that frame's line was written (another thread, between this hook and the frame count's step) is
**           noted in state_diag.txt: none in the default set's runs (every line equals audio.jsonl's count)
**   rng     not written (C-STA-1's optional counts: retail's generators are not hooked; O-STA-3 NOT COMPARED)
** Strings as statelog_format.cpp writes them: '"' and '\' escaped, a byte below 0x20 or from 0x7F as \u00XX.
**
** Only reads: no game function is called, nothing is written in the program. Every read goes through Sh_Get, under
** __try with this thread marked for that read only, so that Safe_Crash_Log leaves its fault alone; a field whose
** read faults is written null, and an object whose class no vtable names "?" (contract C-STA-1: null is "none"),
** each noted in state_diag.txt (once per kind, the counts at detach). Nothing read on a frame with no line, and no float arithmetic (the export's State_Vel saves the x87
** state around its own). Nothing is allocated after
** the first Present's load; a load that fails frees what it took.
*/

#define SH_WINDOWS		512			/* statelog_format.h STATELOG_MAX_WINDOWS: a frame with more is not written */
#define SH_TEXT			256			/* a tooltip name, at most (longer: cut, noted) */
#define SH_BUCKETS		257
/* ShCalling, ShExternal and ShGuard are d3d8shot.c's (D3D8Shot_State and Safe_Crash_Log read them) */
static int				ShState = 0;		/* 0 not looked at yet, 1 on, -1 off */
static DWORD			ShKernel = 0, ShActiveUI = 0, ShLeftStuckOn = 0;
static DWORD *			ShVt = NULL;		/* sorted vtable addresses */
static char **			ShVtName = NULL;
static int				ShVtCount = 0;
static int				ShBad = 0;			/* a read of this pass faulted */
static long				ShFaults = 0, ShNulls = 0, ShUnnamed = 0, ShLines = 0;
static unsigned			ShNoted = 0;		/* the kinds of note already written */
/* the audio items by frame (D3d8shot_Audio_Item): a ring of 16 frames, each slot tagged with its frame */
static CRITICAL_SECTION	ShAudioLock;
static volatile LONG	ShAudioInit = 0;	/* 0 not yet, 1 being initialised, 2 ready (Sh_Audio_Ready) */
static unsigned long	ShAudioFrame[16], ShAudioCount[16];
static unsigned long	ShAudioWritten = 0;	/* the last frame whose line took its count */
static volatile LONG	ShAudioReported = 0;	/* D3d8shot_Audio_Item has been called: a reporter is there */
static long				ShAudioLate = 0;	/* items logged for a frame after its line (ShAudioLock) */
static unsigned long	ShAudioLateFrame = 0;	/* the lowest such item's frame (ShAudioLock): the earliest line short */
#define SH_LATE_NOTES	100		/* late items noted one by one, at most; the total at detach */
/* Lock order: StateLock may be held when ShAudioLock is taken (Sh_Audio from D3D8Shot_State, Sh_Close_Note from
   State_Close), never the reverse: D3d8shot_Audio_Item releases ShAudioLock before its note takes StateLock */
/* the line being built */
static char				ShBuf[STATE_MAX + 1];
static int				ShLen = 0, ShOver = 0;

/* the kinds a comparison reads (contract O-STA-5): a faulting read (the ship 0x01, task or view 0x80, the target
   0x100, a window or the focus 0x200); written past state_diag.txt's cap. A late audio item is noted by Sh_Late_Note,
   always too */
#define SH_ALWAYS		(0x01 | 0x80 | 0x100 | 0x200)

/* a note of kind (a bit), once a run */
static void Sh_Note(unsigned kind, const char *format, const char *arg)
{
	EnterCriticalSection(&StateLock);
	if (!(ShNoted & kind)) {		/* ShNoted under the lock: two threads never both note one kind */
		ShNoted |= kind;
		if (StateReady) {
			if (kind & SH_ALWAYS) State_Note_Always(format, arg);
			else State_Note(format, arg);
		}
	}
	LeaveCriticalSection(&StateLock);
}

/* n bytes of the program at addr into out; 0 when the read faults (ShBad set) */
static int Sh_Get(DWORD addr, void *out, int n)
{
	int ok = 1;
	if (addr < 0x10000 || addr > 0x7FFF0000) { ShBad = 1; return 0; }
	ShGuard = GetCurrentThreadId();		/* Safe_Crash_Log leaves this read's fault alone, and only this read's */
	__try {
		memcpy(out, (const void *)addr, n);
	} __except (EXCEPTION_EXECUTE_HANDLER) {
		ok = 0;
	}
	ShGuard = 0;
	if (!ok) { ShBad = 1; ShFaults++; }
	return ok;
}

static DWORD Sh_D(DWORD addr)
{
	DWORD v = 0;
	return Sh_Get(addr, &v, 4) ? v : 0;
}

static int Sh_B(DWORD addr)
{
	unsigned char v = 0;
	return Sh_Get(addr, &v, 1) ? v : 0;
}

static int Sh_Vt_Cmp(const void *a, const void *b)
{
	DWORD x = ShVt[*(const int *)a], y = ShVt[*(const int *)b];
	return x < y ? -1 : x > y;
}

/* the class of an object, by its vtable; NULL when no vtable of the file is it */
static const char *Sh_Class(DWORD object)
{
	DWORD vt = Sh_D(object);
	int lo = 0, hi = ShVtCount - 1;
	if (ShBad) return NULL;		/* the object's read faulted: no class, not an unnamed one (the caller stops) */
	while (lo <= hi) {
		int mid = (lo + hi) / 2;
		if (ShVt[mid] == vt) return ShVtName[mid];
		if (ShVt[mid] < vt) lo = mid + 1;
		else hi = mid - 1;
	}
	ShUnnamed++;
	return NULL;
}

/* a vtable slot's answer, read from its code: 1 'mov eax, ecx; ret' (the object), 0 'xor eax, eax; ret', -1 else */
static int Sh_Self(DWORD object, int slot)
{
	DWORD at = Sh_D(Sh_D(object) + 4 * slot), rel;
	unsigned char c[3];
	int hops;
	for (hops = 0; hops < 4; hops++) {
		if (!Sh_Get(at, c, 1)) return -1;
		if (c[0] != 0xE9) break;
		if (!Sh_Get(at + 1, &rel, 4)) return -1;
		at = at + 5 + rel;		/* an incremental-link thunk */
	}
	if (!Sh_Get(at, c, 3)) return -1;		/* the 3-byte answers below: no read past them */
	if (c[0] == 0x8B && c[1] == 0xC1 && c[2] == 0xC3) return 1;
	if (c[0] == 0x33 && c[1] == 0xC0 && c[2] == 0xC3) return 0;
	return -1;
}

static void Sh_Put(const char *s)
{
	while (*s) {
		if (ShLen < STATE_MAX) ShBuf[ShLen++] = *s;
		else ShOver = 1;
		s++;
	}
}

static void Sh_Str(const char *s)
{
	static const char hex[] = "0123456789abcdef";
	char e[7];
	Sh_Put("\"");
	for (; *s; s++) {
		unsigned char c = (unsigned char)*s;
		if (c == '"' || c == '\\') { e[0] = '\\'; e[1] = (char)c; e[2] = 0; }
		else if (c < 0x20 || c >= 0x7F) { e[0] = '\\'; e[1] = 'u'; e[2] = '0'; e[3] = '0'; e[4] = hex[c >> 4]; e[5] = hex[c & 15]; e[6] = 0; }
		else { e[0] = (char)c; e[1] = 0; }
		Sh_Put(e);
	}
	Sh_Put("\"");
}

static void Sh_Name(const char *s)
{
	if (s) Sh_Str(s);
	else { Sh_Put("null"); ShNulls++; }
}

static void Sh_Floats(const DWORD *bits, int n)
{
	char b[16];
	int i;
	Sh_Put("[");
	for (i = 0; i < n; i++) {
		sprintf(b, "%s\"%08lx\"", i ? "," : "", bits[i]);
		Sh_Put(b);
	}
	Sh_Put("]");
}

/* the avatar (ClientClass::Get_Avatar's walk of ObjectList), or 0 */
static DWORD Sh_Avatar(DWORD client)
{
	DWORD id = Sh_D(client + 0x112C), node = Sh_D(client + 0x38 + 4 * (id % SH_BUCKETS));
	int n;
	for (n = 0; node && n < 100000 && !ShBad; n++) {
		if (Sh_D(node + 0x14) == id) return Sh_D(node + 0x10);
		if ((Sh_D(node + 0x18) >> 1) & 1) return 0;		/* the last of its bucket */
		node = Sh_D(node + 4);
	}
	return 0;
}

/* the ship's part of the line, null or {"pos":..,"rot":..,"vel":..}; vel "00000000" each: D3D8Shot_State writes the
   proxy's own there (State_Vel), as for every writer */
static void Sh_Ship_Field(DWORD client)
{
	DWORD view, main, loading, avatar = 0, ro = 0, m[12], pos[3], rot[9];
	int r, c;
	ShBad = 0;
	view = Sh_D(client + 0x1350);
	main = Sh_D(client + 0x1354);
	loading = Sh_D(client + 0x1368);
	if (!Sh_B(client + 0x1198) && !(loading && Sh_B(loading + 0x68)) && view && view == main) {
		avatar = Sh_Avatar(client);
		if (avatar) ro = Sh_D(avatar + 0xAC);
	}
	if (ro && !ShBad) Sh_Get(ro + 0x1C, m, sizeof(m));
	if (!ro || ShBad) {
		if (ShBad) {
			Sh_Note(0x01, "state hook: the ship not readable (a fault): null%s\n", "");
			ShNulls++;
		}
		Sh_Put("null");
		return;
	}
	for (r = 0; r < 3; r++) {
		for (c = 0; c < 3; c++) rot[r * 3 + c] = m[r * 4 + c];
		pos[r] = m[r * 4 + 3];
	}
	Sh_Put("{\"pos\":");
	Sh_Floats(pos, 3);
	Sh_Put(",\"rot\":");
	Sh_Floats(rot, 9);
	Sh_Put(",\"vel\":[\"00000000\",\"00000000\",\"00000000\"]}");
}

static void Sh_Windows(DWORD view)
{
	DWORD node = view ? Sh_D(view + 0x0C) : 0;
	int n = 0, steps;
	for (steps = 0; node && steps < 100000 && !ShBad; steps++) {
		DWORD w = Sh_D(node + 4);
		if (w && Sh_B(w + 0x7C)) {
			const char *name = Sh_Class(w);
			if (ShBad) break;		/* a fault: the list as far as it got (C-STA-3), no stray "?" */
			if (n++) Sh_Put(",");
			if (!name) Sh_Note(0x02, "state hook: a window whose vtable the file does not name: \"?\"%s\n", "");
			Sh_Str(name ? name : "?");
		}
		node = Sh_D(node);
	}
	if (n > SH_WINDOWS) ShOver = 1;
}

/* the focused gadget: its tooltip name, else (none, or an empty one) its class; null on any fault */
static void Sh_Focus(void)
{
	DWORD kb, held, g, tip;
	char text[SH_TEXT + 1];
	const char *name;
	int i;
	ShBad = 0;
	kb = Sh_D(ShActiveUI);
	held = Sh_D(ShLeftStuckOn);
	g = kb ? kb : held;
	if (ShBad) goto fault;
	if (!g) { Sh_Put("null"); return; }
	tip = Sh_D(g + 0x24);
	if (ShBad) goto fault;
	if (tip) {
		for (i = 0; i < SH_TEXT && Sh_Get(tip + i, text + i, 1) && text[i]; i++) ;
		if (ShBad) goto fault;
		if (i == SH_TEXT) Sh_Note(0x04, "state hook: a tooltip name over %s characters: cut\n", "256");
		text[i] = 0;
		if (text[0]) {
			Sh_Str(text);
			return;
		}
	}
	name = Sh_Class(g);
	if (ShBad) goto fault;
	if (!name) Sh_Note(0x08, "state hook: a focused gadget whose vtable the file does not name: \"?\"%s\n", "");
	Sh_Str(name ? name : "?");
	return;
fault:
	Sh_Note(0x200, "state hook: a window or the focus not readable (a fault)%s\n", "");
	Sh_Name(NULL);
}

static void Sh_Cursor(void)
{
	char b[40];
	POINT p;
	if (In_On) {
		p = In_Cursor;
	} else {
		HWND w = ShDeviceWindow;
		if (w) {		/* the top-level window, as In_Device takes it */
			typedef HWND (WINAPI *GetAncestorType)(HWND, UINT);
			GetAncestorType ancestor = (GetAncestorType)GetProcAddress(GetModuleHandleA("user32.dll"), "GetAncestor");
			HWND root = ancestor ? ancestor(w, 2 /* GA_ROOT */) : NULL;
			if (root) w = root;
		}
		if (!GetCursorPos(&p) || !w || !ScreenToClient(w, &p)) p.x = p.y = 0;
	}
	sprintf(b, "\"cursor\":[%ld,%ld]", (long)p.x, (long)p.y);
	Sh_Put(b);
}

/* the audio count's lock, initialised once by whichever thread comes first: mss32log may find d3d8.dll loaded and call
   before its DllMain ran (GetModuleHandleA sees a module the loader is still initialising) */
static int Sh_Audio_Ready(void)
{
	if (ShAudioInit == 2) return 1;
	if (InterlockedCompareExchange((PVOID *)&ShAudioInit, (PVOID)1, (PVOID)0) == (PVOID)0) {
		InitializeCriticalSection(&ShAudioLock);
		ShAudioInit = 2;
		return 1;
	}
	while (ShAudioInit != 2) Sleep(0);		/* another thread is initialising it now: microseconds */
	return 1;
}

/* frame's count, for its line (main thread, before frame point frame begins); an item logged for it later is late */
static unsigned long Sh_Audio(unsigned long frame)
{
	unsigned long n = 0;
	Sh_Audio_Ready();
	EnterCriticalSection(&ShAudioLock);
	if (ShAudioFrame[frame & 15] == frame) n = ShAudioCount[frame & 15];
	ShAudioWritten = frame;
	LeaveCriticalSection(&ShAudioLock);
	return n;		/* a late item is noted when it comes (D3d8shot_Audio_Item), not here */
}

/* a late audio item's note, at once (contract O-STA-5; past state_diag.txt's cap): the first SH_LATE_NOTES one by one,
   then one line that more follow. ShAudioLock not held (the lock order above) */
static void Sh_Late_Note(unsigned long frame, long count)
{
	if (!StateReady) return;		/* StateLock exists from Init on */
	EnterCriticalSection(&StateLock);
	if (StateReady) {
		if (count <= SH_LATE_NOTES)
			State_Note_Always("audio: an audio item logged for frame %lu after the frame's line (%ld so far): its "
				"\"audio\" is short of the audio log's\n", frame, count);
		else if (count == SH_LATE_NOTES + 1)
			State_Note_Always("audio: more late audio items, not noted one by one (the total at detach)\n");
	}
	LeaveCriticalSection(&StateLock);
}

/* the audio log's item stamped frame (mss32log.c, any thread). Exported by name (run_reference.py's .def) */
void WINAPI D3d8shot_Audio_Item(unsigned long frame)
{
	long late = 0;
	Sh_Audio_Ready();
	ShAudioReported = 1;
	EnterCriticalSection(&ShAudioLock);
	if (ShAudioFrame[frame & 15] != frame) {
		ShAudioFrame[frame & 15] = frame;
		ShAudioCount[frame & 15] = 0;
	}
	ShAudioCount[frame & 15]++;
	if (ShAudioWritten && frame <= ShAudioWritten) {
		if (!ShAudioLate || frame < ShAudioLateFrame) ShAudioLateFrame = frame;
		late = ++ShAudioLate;
	}
	LeaveCriticalSection(&ShAudioLock);
	if (late) Sh_Late_Note(frame, late);		/* noted now: a late item after the last line is noted too */
}

/* whether an audio reporter is loaded: mss32log, which loads the real Miles as mss32r.dll (the program's static import,
   so loaded before this proxy), or any report already made. Without one "audio" is not the game's count (O-STA-5) */
static int Sh_Reporter(void)
{
	return ShAudioReported || GetModuleHandleA("mss32r.dll") != NULL;
}

/* DllMain: the audio count's lock, before any thread can log a Miles call (Sh_Audio_Ready covers the earlier ones) */
static void Sh_Attach(void)
{
	Sh_Audio_Ready();
}

static int Sh_Env(const char *name)
{
	char v[4];
	return GetEnvironmentVariableA(name, v, sizeof(v)) != 0;
}

/* the first Present: on or off, the file read */
/* the vtable table, freed (a load that fails leaves nothing behind) */
static void Sh_Free(void)
{
	int i;
	for (i = 0; i < ShVtCount; i++) free(ShVtName[i]);
	free(ShVt);
	free(ShVtName);
	ShVt = NULL;
	ShVtName = NULL;
	ShVtCount = 0;
}

static void Sh_Load(void)
{
	char path[MAX_PATH], line[512], name[400];
	DWORD got, a, stamp = 0, size = 0;
	FILE *f;
	int cap = 0, header = 0, pe = 0, oom = 0;
	unsigned char *base = (unsigned char *)GetModuleHandleA(NULL);
	IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	ShState = -1;
	got = GetEnvironmentVariableA("D3D8SHOT_STATEHOOK", path, sizeof(path));
	if (!got || got >= sizeof(path) || !StateReady) return;
	if (!(Sh_Env("ENB_STATE_LOG") || Sh_Env("D3D8SHOT_FRAMES") || Sh_Env("D3D8SHOT_QUEUE"))) return;
	if (ShExternal) {
		Sh_Note(0x10, "state hook: off (the program calls D3D8Shot_State itself)%s\n", "");
		return;
	}
	if (!(f = fopen(path, "r"))) {
		Sh_Note(0x10, "state hook: off (%s can't be read)\n", path);
		return;
	}
	while (!oom && fgets(line, sizeof(line), f)) {
		if (!header) {
			header = strncmp(line, "# d3d8shot-statehook 1", 22) == 0;
			if (!header) break;
			continue;
		}
		if (sscanf(line, "pe %lx %lx", &stamp, &size) == 2) {
			pe = stamp == nt->FileHeader.TimeDateStamp && size == nt->OptionalHeader.SizeOfImage;
		} else if (sscanf(line, "S %399s %lx", name, &a) == 2) {
			a = Rebase_Exe(a);
			if (!strcmp(name, "KernelInstance")) ShKernel = a;
			else if (!strcmp(name, "ActiveUI")) ShActiveUI = a;
			else if (!strcmp(name, "LeftStuckOn")) ShLeftStuckOn = a;
		} else if (sscanf(line, "V %lx %399s", &a, name) == 2) {
			if (ShVtCount == cap) {
				int c2 = cap ? cap * 2 : 1024;
				DWORD *v = (DWORD *)realloc(ShVt, c2 * sizeof(DWORD));
				char **s;
				if (v) ShVt = v;
				s = v ? (char **)realloc(ShVtName, c2 * sizeof(char *)) : NULL;
				if (s) ShVtName = s;
				if (!v || !s) { oom = 1; break; }
				cap = c2;
			}
			ShVt[ShVtCount] = Rebase_Exe(a);
			if (!(ShVtName[ShVtCount] = _strdup(name))) { oom = 1; break; }
			ShVtCount++;
		}
	}
	fclose(f);
	if (oom) {
		Sh_Free();
		Sh_Note(0x10, "state hook: off (no memory for the vtables of %s)\n", path);
		return;
	}
	if (!header || !pe || !ShKernel || !ShActiveUI || !ShLeftStuckOn) {
		Sh_Free();
		Sh_Note(0x10, "state hook: off (%s is not this exe's: no header, another exe's 'pe' line, or a static "
			"missing)\n", path);
		return;
	}
	{	/* sorted by address, for Sh_Class */
		int *order = (int *)malloc((ShVtCount + 1) * sizeof(int)), i;
		DWORD *v = (DWORD *)malloc((ShVtCount + 1) * sizeof(DWORD));
		char **s = (char **)malloc((ShVtCount + 1) * sizeof(char *));
		if (!order || !v || !s) {
			free(order); free(v); free(s);
			Sh_Free();
			Sh_Note(0x10, "state hook: off (no memory for the vtables)%s\n", "");
			return;
		}
		for (i = 0; i < ShVtCount; i++) order[i] = i;
		qsort(order, ShVtCount, sizeof(int), Sh_Vt_Cmp);
		for (i = 0; i < ShVtCount; i++) { v[i] = ShVt[order[i]]; s[i] = ShVtName[order[i]]; }
		free(ShVt); free(ShVtName); free(order);
		ShVt = v;
		ShVtName = s;
	}
	ShState = 1;
	sprintf(line, "%d vtables", ShVtCount);
	Sh_Note(0x20, "state hook: on (%s)\n", line);
}

/* Hook_Present's entry, the main thread: the frame's line when it is a state frame (nothing read on any other: the
   ship's vel is the export's, from the lines it writes) */
static void Sh_Present(void)
{
	int f = Presented + 1, bad;
	DWORD kernel, task, login = 0, game = 0, client = 0, view = 0, mv, obj = 0, id = 0;
	const char *taskname = "none", *viewname = "none";
	char b[64];
	if (ShState == 0) Sh_Load();
	if (ShState != 1) return;
	if (ShExternal) {
		ShState = -1;
		Sh_Note(0x10, "state hook: off (the program calls D3D8Shot_State itself)%s\n", "");
		return;
	}
	if (!StateReady || StateFrame != f) return;
	ShBad = 0;
	ShLen = 0;
	ShOver = 0;
	kernel = Sh_D(ShKernel);
	task = kernel ? Sh_D(kernel + 4) : 0;
	if (task) {
		int l = Sh_Self(task, 2), c = l == 1 ? 0 : Sh_Self(task, 3);
		if (l < 0 || (l == 0 && c < 0)) {
			Sh_Note(0x40, "state hook: a task whose As_Login_Task / As_Client_Task is not a plain answer: "
				"\"none\"%s\n", "");
		}
		if (l == 1) login = task;
		else if (c == 1) game = task;
	}
	if (login) {
		taskname = "login";
		view = Sh_D(login + 0x10);
		if (view) viewname = "CharacterViewClass";
	} else if (game) {
		taskname = "client";
		client = Sh_D(game + 0x78);
		if (client) {
			DWORD cur = Sh_D(client + 0x1350);
			view = cur;
			if (!cur) viewname = "none";
			else if (cur == Sh_D(client + 0x1354)) viewname = "MainViewClass";
			else if (cur == Sh_D(client + 0x1358)) viewname = "MenuViewClass";
			else if (cur == Sh_D(client + 0x135C)) viewname = "StarbaseViewClass";
			else if (cur == Sh_D(client + 0x1360)) viewname = "Movie3DViewClass";
			else if (cur == Sh_D(client + 0x1364)) viewname = "ScriptedMovieViewClass";
			else if (cur == Sh_D(client + 0x1368)) viewname = "LoadingViewClass";
		}
	}
	if (ShBad) {
		Sh_Note(0x80, "state hook: task or view not readable (a fault): null%s\n", "");
		taskname = viewname = NULL;
		view = client = 0;
	}
	Sh_Put("{\"task\":");
	Sh_Name(taskname);
	Sh_Put(",\"view\":");
	Sh_Name(viewname);
	Sh_Put(",\"ship\":");
	if (client) Sh_Ship_Field(client);
	else Sh_Put("null");
	Sh_Put(",\"target\":");
	ShBad = 0;
	mv = client ? Sh_D(client + 0x1354) : 0;
	if (mv) {
		DWORD cpit = Sh_D(mv + 0x1D0), scan = cpit ? Sh_D(cpit + 0xD4) : 0;
		obj = scan ? Sh_D(scan + 0x88) : 0;
		if (obj) id = Sh_D(obj + 0x90);
	}
	if (ShBad) {
		Sh_Note(0x100, "state hook: the target not readable (a fault): null%s\n", "");
		Sh_Put("null");
		ShNulls++;
	} else if (obj) {
		sprintf(b, "%lu", id);
		Sh_Put(b);
	} else {
		Sh_Put("null");
	}
	Sh_Put(",\"ui\":{\"windows\":[");
	ShBad = 0;
	Sh_Windows(view);
	bad = ShBad;
	Sh_Put("],\"focus\":");
	ShBad = 0;
	Sh_Focus();
	if (bad) Sh_Note(0x200, "state hook: a window or the focus not readable (a fault)%s\n", "");
	Sh_Put(",");
	Sh_Cursor();
	Sh_Put("},\"audio\":0}");		/* D3D8Shot_State writes the count (Sh_Audio) */
	if (ShOver) {
		Sh_Note(0x400, "state hook: a frame over 16384 characters or 512 windows: not written%s\n", "");
		return;
	}
	ShBuf[ShLen] = 0;
	ShCalling = GetCurrentThreadId();
	D3D8Shot_State(ShBuf);
	ShCalling = 0;
	ShLines++;
}

/* State_Close (detach, StateLock held): the hook's counts when state_diag.txt is open, and the late audio items'
   total, which opens it if need be */
static void Sh_Close_Note(void)
{
	long late;
	unsigned long lateFrame;
	if (ShState == 1 && StateDiag)
		fprintf(StateDiag, "%10lu state hook: %ld lines, %ld faulting reads, %ld nulls written, %ld objects of no "
			"named vtable\n", GetTickCount(), ShLines, ShFaults, ShNulls, ShUnnamed);
	/* the total of late audio items, for every writer (the hook's and an export client's lines alike), the file
	   opened for it if need be (State_Note_Always; StateLock held, then ShAudioLock: the lock order) */
	Sh_Audio_Ready();
	EnterCriticalSection(&ShAudioLock);
	late = ShAudioLate;
	lateFrame = ShAudioLateFrame;
	LeaveCriticalSection(&ShAudioLock);
	if (late)
		State_Note_Always("audio: %ld audio items logged for a frame after its line (the earliest frame %lu): "
			"those lines' \"audio\" are short of the audio log's\n", late, lateFrame);
}
