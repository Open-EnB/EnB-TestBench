// Earth & Beyond client (reconstruction)
/*
** detnet.c: the client pointed at the test server in-process (docs/test-server.md), included at the end of
** d3d8shot.c (one translation unit) and started by one call, Detnet_Init(), at DLL_PROCESS_ATTACH. Nothing on
** disk, in the registry or in client.exe's code is changed; the client is the retail one (or ours) as it is.
**
** Off unless DETNET_SERVER names the server's address (tools/testserver/run.py sets it from the server's ready
** file; each server has a loopback address of its own, 127.0.0.2 .. 254, picked as antprox picks its own):
**
**   DETNET_SERVER=127.0.0.N   DETNET_AUTH_PORT (3800)  DETNET_GLOBAL_PORT (3805)  DETNET_MASTER_PORT (3801)
**
** 1. The configuration reads. client.exe reads its ini files with its own INIClass (no GetPrivateProfileString):
**    INIClass::Load(const char *) 0x9C82E0 -> the file factory -> RawFileClass::Open 0x6841A0 -> the program's
**    CreateFileA import, then ReadFile / GetFileSize / SetFilePointer / CloseHandle (and
**    GetFileInformationByHandle for a date). Two files name the servers:
**      network.ini (NetworkINIClass::Get_Network_INI 0x821B40, read by Create_Connection(server_type) 0x821000):
**        [<server type>] Name and Port for MasterServer, GlobalServer_Client and the nine others antprox sets
**      auth.ini (LoginTaskClass::Fetch_EA_Ticket 0x76A7B0): [General] AAIUrl (authlogin.dll's account server)
**        and LKeyUrl (the session keep-alive URL, a full URL)
**    The program's CreateFileA import is hooked; a read-only open of a file named network.ini or auth.ini is
**    answered with a handle of our own whose bytes are the real file with those entries replaced (or added),
**    held in memory; the five calls above serve it, and pass every other handle through.
** 2. The account login. authlogin.dll (3.3.0.6) asks AAIUrl over HTTPS on port 443 through WinINet and accepts
**    no untrusted certificate; the test server speaks plain HTTP. authlogin.dll's own WININET imports are
**    hooked: InternetConnectA to DETNET_SERVER gets DETNET_AUTH_PORT, and HttpOpenRequestA on that connection
**    loses INTERNET_FLAG_SECURE (antreplay's byte patch of authlogin.dll, 0x8328 / 0x82AD, done at the import
**    table instead). InternetSetOptionA on such a request (its certificate flags) answers TRUE unasked.
**
** 3. What antprox sets up at launch, done here instead: the registration state (client.exe reads
**    HKLM\Software\Westwood Studios\Earth and Beyond\Registration's "Registered" and "Trial" through RegistryClass,
**    0x5FAD50 / 0x5FADE0; antprox writes Registered=1 to the registry). A RegCreateKeyExA / RegOpenKeyExA of that
**    key gets a handle of ours that never reaches the registry: "Registered" reads 1, "Trial" 0, any other value is
**    missing, a write is dropped (and logged). client.exe does not import d3d8.dll: the renderer loads it, after
**    WinMain's first reads (its Trial read 0x526E68 and CreateMutexA("enb_mutex_lock") 0x526E3D come before this
**    proxy is in the process), so the mutex name stays as antprox and clientrun handle it (not here).
**
** 4. The network gate (DETNET_CONTROL_PORT, the virtual clock): the client reads only what the server sent for
**    times up to the virtual clock (Dn_Gate below; docs/test-server.md section 9).
**
** A log of what it did: <D3D8SHOT_DIR>\detnet.log.
*/
#include <stdarg.h>
#include <wininet.h>

static char Dn_Server[64];
static int Dn_Auth_Port = 3800, Dn_Global_Port = 3805, Dn_Master_Port = 3801;
static FILE *Dn_Log = NULL;

static void Dn_Print(const char *format, ...)
{
	va_list args;
	if (!Dn_Log) return;
	va_start(args, format);
	vfprintf(Dn_Log, format, args);
	va_end(args);
	fflush(Dn_Log);
}

static void Dn_Patch(void **slot, void *value)
{
	DWORD old;
	VirtualProtect(slot, sizeof(void *), PAGE_EXECUTE_READWRITE, &old);
	*slot = value;
	VirtualProtect(slot, sizeof(void *), old, &old);
}

/* The import slot of NAME from DLL in MODULE's import table, or NULL */
static void **Dn_Slot(HMODULE module, const char *dll, const char *name)
{
	unsigned char *base = (unsigned char *)module;
	IMAGE_NT_HEADERS *nt;
	IMAGE_DATA_DIRECTORY *dir;
	IMAGE_IMPORT_DESCRIPTOR *imp;
	if (!base) return NULL;
	nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	if (!dir->VirtualAddress) return NULL;
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		IMAGE_THUNK_DATA *names, *funcs;
		if (stricmp((const char *)(base + imp->Name), dll) != 0 || !imp->OriginalFirstThunk) continue;
		names = (IMAGE_THUNK_DATA *)(base + imp->OriginalFirstThunk);
		funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk);
		for (; names->u1.AddressOfData; names++, funcs++) {
			if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
			if (strcmp((const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names->u1.AddressOfData))->Name, name) == 0)
				return (void **)&funcs->u1.Function;
		}
	}
	return NULL;
}

/* ---- 1. the ini files, served from memory ---- */

typedef HANDLE (WINAPI *DnCreateFileAType)(LPCSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef BOOL (WINAPI *DnReadFileType)(HANDLE, LPVOID, DWORD, LPDWORD, LPOVERLAPPED);
typedef DWORD (WINAPI *DnGetFileSizeType)(HANDLE, LPDWORD);
typedef DWORD (WINAPI *DnSetFilePointerType)(HANDLE, LONG, PLONG, DWORD);
typedef BOOL (WINAPI *DnCloseHandleType)(HANDLE);
typedef BOOL (WINAPI *DnGetFileInformationByHandleType)(HANDLE, LPBY_HANDLE_FILE_INFORMATION);
static DnCreateFileAType Dn_Real_CreateFileA;
static DnReadFileType Dn_Real_ReadFile;
static DnGetFileSizeType Dn_Real_GetFileSize;
static DnSetFilePointerType Dn_Real_SetFilePointer;
static DnCloseHandleType Dn_Real_CloseHandle;
static DnGetFileInformationByHandleType Dn_Real_GetFileInformationByHandle;

#define DN_FILES 16
typedef struct {
	HANDLE handle;		/* an event of our own: a unique value the process can close */
	char *data;
	DWORD size, pos;
	BY_HANDLE_FILE_INFORMATION info;
} DnFile;
static DnFile Dn_Files[DN_FILES];
static CRITICAL_SECTION Dn_Lock;

static DnFile *Dn_Find(HANDLE h)
{
	int i;
	if (h == NULL || h == INVALID_HANDLE_VALUE) return NULL;
	for (i = 0; i < DN_FILES; i++) if (Dn_Files[i].handle == h) return &Dn_Files[i];
	return NULL;
}

/* The overrides of one file: section, entry, value */
typedef struct { const char *section; const char *entry; char value[160]; int done; } DnEntry;
static DnEntry Dn_Network[] = {
	{ "MasterServer", "Name" }, { "MasterServer", "Port" },
	{ "GlobalServer_Client", "Name" }, { "GlobalServer_Client", "Port" },
	{ "RegisterServer", "Name" }, { "ReporterServer", "Name" }, { "GlobalServer_Directory", "Name" },
	{ "GlobalServer_Register", "Name" }, { "GlobalServer_Parent", "Name" }, { "ChatServer", "Name" },
	{ "ChatServer_Basic", "Name" }, { "GroupServer", "Name" }, { "GuildServer", "Name" },
	{ NULL }
};
static DnEntry Dn_Auth[] = { { "General", "AAIUrl" }, { "General", "LKeyUrl" }, { NULL } };

static void Dn_Fill_Values(void)
{
	int i;
	for (i = 0; Dn_Network[i].section; i++) {
		if (!strcmp(Dn_Network[i].entry, "Name")) strcpy(Dn_Network[i].value, Dn_Server);
		else sprintf(Dn_Network[i].value, "%d", !strcmp(Dn_Network[i].section, "MasterServer") ? Dn_Master_Port : Dn_Global_Port);
	}
	strcpy(Dn_Auth[0].value, Dn_Server);
	_snprintf(Dn_Auth[1].value, sizeof(Dn_Auth[1].value) - 1, "http://%s:%d/misc/touchsession.jsp?lkey=%%s", Dn_Server, Dn_Auth_Port);
}

typedef struct { char *p; DWORD n, cap; } DnText;
static void Dn_Add(DnText *t, const char *s, DWORD n)
{
	if (t->n + n + 1 > t->cap) {
		t->cap = (t->n + n + 1) * 2;
		t->p = (char *)realloc(t->p, t->cap);
	}
	memcpy(t->p + t->n, s, n);
	t->n += n;
	t->p[t->n] = 0;
}
static void Dn_Add_Entry(DnText *t, DnEntry *e)
{
	Dn_Add(t, e->entry, (DWORD)strlen(e->entry));
	Dn_Add(t, "=", 1);
	Dn_Add(t, e->value, (DWORD)strlen(e->value));
	Dn_Add(t, "\r\n", 2);
	e->done = 1;
	Dn_Print("  [%s] %s=%s\n", e->section, e->entry, e->value);
}
/* The entries of section (len chars) not yet written, at the end of that section */
static void Dn_Flush_Section(DnText *t, DnEntry *table, const char *section, int len)
{
	int i;
	for (i = 0; table[i].section; i++)
		if (!table[i].done && (int)strlen(table[i].section) == len && !strnicmp(table[i].section, section, len))
			Dn_Add_Entry(t, &table[i]);
}

/* src's lines with table's entries replaced; entries of sections src lacks are added at the end */
static char *Dn_Rewrite(const char *src, DWORD size, DnEntry *table, DWORD *out_size)
{
	DnText t = { NULL, 0, 0 };
	const char *p = src, *end = src + size, *section = NULL;
	int section_len = 0, i;
	for (i = 0; table[i].section; i++) table[i].done = 0;
	while (p < end) {
		const char *eol = p, *q, *eq;
		int replaced = 0;
		while (eol < end && *eol != '\n') eol++;
		for (q = p; q < eol && (*q == ' ' || *q == '\t'); q++) {}
		if (q < eol && *q == '[') {
			const char *close = q + 1;
			while (close < eol && *close != ']') close++;
			if (section) Dn_Flush_Section(&t, table, section, section_len);
			section = q + 1;
			section_len = (int)(close - section);
		} else if (section && q < eol && *q != ';') {
			for (eq = q; eq < eol && *eq != '='; eq++) {}
			if (eq < eol) {
				const char *ke = eq;
				while (ke > q && (ke[-1] == ' ' || ke[-1] == '\t')) ke--;
				for (i = 0; table[i].section; i++) {
					if (!table[i].done && (int)strlen(table[i].section) == section_len
						&& !strnicmp(table[i].section, section, section_len)
						&& (int)strlen(table[i].entry) == (int)(ke - q) && !strnicmp(table[i].entry, q, ke - q)) {
						Dn_Add_Entry(&t, &table[i]);
						replaced = 1;
						break;
					}
				}
			}
		}
		if (!replaced) Dn_Add(&t, p, (DWORD)((eol < end ? eol + 1 : eol) - p));
		p = eol < end ? eol + 1 : eol;
	}
	if (section) {
		if (t.n && t.p[t.n - 1] != '\n') Dn_Add(&t, "\r\n", 2);
		Dn_Flush_Section(&t, table, section, section_len);
	}
	for (i = 0; table[i].section; i++) {
		if (!table[i].done) {
			int j;
			Dn_Add(&t, "[", 1);
			Dn_Add(&t, table[i].section, (DWORD)strlen(table[i].section));
			Dn_Add(&t, "]\r\n", 3);
			for (j = i; table[j].section; j++)
				if (!table[j].done && !stricmp(table[j].section, table[i].section)) Dn_Add_Entry(&t, &table[j]);
		}
	}
	if (!t.p) Dn_Add(&t, "", 0);
	*out_size = t.n;
	return t.p;
}

static const char *Dn_Base_Name(const char *path)
{
	const char *b = path, *p;
	for (p = path; *p; p++) if (*p == '\\' || *p == '/' || *p == ':') b = p + 1;
	return b;
}

static HANDLE WINAPI Dn_CreateFileA(LPCSTR name, DWORD access, DWORD share, LPSECURITY_ATTRIBUTES sa,
	DWORD disposition, DWORD flags, HANDLE templ)
{
	DnEntry *table = NULL;
	HANDLE real;
	DWORD size, got = 0;
	char *src;
	int i;
	if (name && !(access & GENERIC_WRITE) && disposition == OPEN_EXISTING) {
		if (!stricmp(Dn_Base_Name(name), "network.ini")) table = Dn_Network;
		else if (!stricmp(Dn_Base_Name(name), "auth.ini")) table = Dn_Auth;
	}
	real = Dn_Real_CreateFileA(name, access, share, sa, disposition, flags, templ);
	if (!table || real == INVALID_HANDLE_VALUE) return real;
	size = Dn_Real_GetFileSize(real, NULL);
	src = (char *)malloc(size + 1);
	if (!src || !Dn_Real_ReadFile(real, src, size, &got, NULL)) got = 0;
	EnterCriticalSection(&Dn_Lock);
	for (i = 0; i < DN_FILES && Dn_Files[i].handle; i++) {}
	if (i == DN_FILES) {
		LeaveCriticalSection(&Dn_Lock);
		Dn_Print("%s: no free slot; the real file is read\n", name);
		free(src);
		Dn_Real_SetFilePointer(real, 0, NULL, FILE_BEGIN);
		return real;
	}
	Dn_Real_GetFileInformationByHandle(real, &Dn_Files[i].info);
	Dn_Real_CloseHandle(real);
	Dn_Print("%s: served from memory with\n", name);
	Dn_Files[i].data = Dn_Rewrite(src, got, table, &Dn_Files[i].size);
	Dn_Files[i].pos = 0;
	Dn_Files[i].info.nFileSizeHigh = 0;
	Dn_Files[i].info.nFileSizeLow = Dn_Files[i].size;
	Dn_Files[i].handle = CreateEventA(NULL, TRUE, FALSE, NULL);
	real = Dn_Files[i].handle;
	LeaveCriticalSection(&Dn_Lock);
	free(src);
	return real;
}

static BOOL WINAPI Dn_ReadFile(HANDLE h, LPVOID buffer, DWORD want, LPDWORD got, LPOVERLAPPED ov)
{
	DnFile *f = Dn_Find(h);
	DWORD n;
	if (!f) return Dn_Real_ReadFile(h, buffer, want, got, ov);
	n = f->pos < f->size ? f->size - f->pos : 0;
	if (n > want) n = want;
	memcpy(buffer, f->data + f->pos, n);
	f->pos += n;
	if (got) *got = n;
	return TRUE;
}

static DWORD WINAPI Dn_GetFileSize(HANDLE h, LPDWORD high)
{
	DnFile *f = Dn_Find(h);
	if (!f) return Dn_Real_GetFileSize(h, high);
	if (high) *high = 0;
	return f->size;
}

static DWORD WINAPI Dn_SetFilePointer(HANDLE h, LONG move, PLONG high, DWORD method)
{
	DnFile *f = Dn_Find(h);
	LONG base;
	if (!f) return Dn_Real_SetFilePointer(h, move, high, method);
	base = method == FILE_BEGIN ? 0 : method == FILE_CURRENT ? (LONG)f->pos : (LONG)f->size;
	if (base + move < 0) return (DWORD)-1;		/* INVALID_SET_FILE_POINTER (not in VC6's headers) */
	f->pos = (DWORD)(base + move);
	if (high) *high = 0;
	return f->pos;
}

static BOOL WINAPI Dn_GetFileInformationByHandle(HANDLE h, LPBY_HANDLE_FILE_INFORMATION info)
{
	DnFile *f = Dn_Find(h);
	if (!f) return Dn_Real_GetFileInformationByHandle(h, info);
	*info = f->info;
	return TRUE;
}

static BOOL WINAPI Dn_CloseHandle(HANDLE h)
{
	DnFile *f = Dn_Find(h);
	if (f) {
		EnterCriticalSection(&Dn_Lock);
		free(f->data);
		f->data = NULL;
		f->handle = NULL;
		LeaveCriticalSection(&Dn_Lock);
	}
	return Dn_Real_CloseHandle(h);
}

/* ---- 3. the registration key ---- */

typedef LONG (WINAPI *DnRegCreateKeyExAType)(HKEY, LPCSTR, DWORD, LPSTR, DWORD, REGSAM, LPSECURITY_ATTRIBUTES, PHKEY, LPDWORD);
typedef LONG (WINAPI *DnRegOpenKeyExAType)(HKEY, LPCSTR, DWORD, REGSAM, PHKEY);
typedef LONG (WINAPI *DnRegQueryValueExAType)(HKEY, LPCSTR, LPDWORD, LPDWORD, LPBYTE, LPDWORD);
typedef LONG (WINAPI *DnRegSetValueExAType)(HKEY, LPCSTR, DWORD, DWORD, CONST BYTE *, DWORD);
typedef LONG (WINAPI *DnRegCloseKeyType)(HKEY);
static DnRegCreateKeyExAType Dn_Real_RegCreateKeyExA;
static DnRegOpenKeyExAType Dn_Real_RegOpenKeyExA;
static DnRegQueryValueExAType Dn_Real_RegQueryValueExA;
static DnRegSetValueExAType Dn_Real_RegSetValueExA;
static DnRegCloseKeyType Dn_Real_RegCloseKey;

#define DN_KEYS 8
static HANDLE Dn_Keys[DN_KEYS];		/* events of ours standing for the registration key */

static int Dn_Is_Key(HKEY key)
{
	int i;
	for (i = 0; i < DN_KEYS; i++) if (key && Dn_Keys[i] == (HANDLE)key) return 1;
	return 0;
}

/* The registration key: a handle of ours, or 0 for any other key */
static int Dn_Registration(HKEY root, LPCSTR sub, PHKEY out)
{
	static const char tail[] = "earth and beyond\\registration";
	size_t n = sub ? strlen(sub) : 0, t = sizeof(tail) - 1;
	int i;
	if (root != HKEY_LOCAL_MACHINE || n < t || stricmp(sub + n - t, tail) != 0) return 0;
	EnterCriticalSection(&Dn_Lock);
	for (i = 0; i < DN_KEYS && Dn_Keys[i]; i++) {}
	if (i < DN_KEYS) Dn_Keys[i] = CreateEventA(NULL, TRUE, FALSE, NULL);
	LeaveCriticalSection(&Dn_Lock);
	if (i == DN_KEYS) return 0;
	*out = (HKEY)Dn_Keys[i];
	return 1;
}

static LONG WINAPI Dn_RegCreateKeyExA(HKEY root, LPCSTR sub, DWORD reserved, LPSTR cls, DWORD options, REGSAM sam,
	LPSECURITY_ATTRIBUTES sa, PHKEY out, LPDWORD disposition)
{
	if (out && Dn_Registration(root, sub, out)) {
		if (disposition) *disposition = REG_OPENED_EXISTING_KEY;
		return ERROR_SUCCESS;
	}
	return Dn_Real_RegCreateKeyExA(root, sub, reserved, cls, options, sam, sa, out, disposition);
}

static LONG WINAPI Dn_RegOpenKeyExA(HKEY root, LPCSTR sub, DWORD options, REGSAM sam, PHKEY out)
{
	if (out && Dn_Registration(root, sub, out)) return ERROR_SUCCESS;
	return Dn_Real_RegOpenKeyExA(root, sub, options, sam, out);
}

static LONG WINAPI Dn_RegQueryValueExA(HKEY key, LPCSTR name, LPDWORD reserved, LPDWORD type, LPBYTE data, LPDWORD size)
{
	DWORD value;
	if (!Dn_Is_Key(key)) return Dn_Real_RegQueryValueExA(key, name, reserved, type, data, size);
	if (!name || (stricmp(name, "Registered") != 0 && stricmp(name, "Trial") != 0)) return ERROR_FILE_NOT_FOUND;
	value = stricmp(name, "Registered") == 0 ? 1 : 0;
	if (type) *type = REG_DWORD;
	if (data) {
		if (!size || *size < sizeof(DWORD)) {
			if (size) *size = sizeof(DWORD);
			return ERROR_MORE_DATA;
		}
		memcpy(data, &value, sizeof(DWORD));
	}
	if (size) *size = sizeof(DWORD);
	Dn_Print("registration: %s read as %lu\n", name, value);
	return ERROR_SUCCESS;
}

static LONG WINAPI Dn_RegSetValueExA(HKEY key, LPCSTR name, DWORD reserved, DWORD type, CONST BYTE *data, DWORD size)
{
	if (!Dn_Is_Key(key)) return Dn_Real_RegSetValueExA(key, name, reserved, type, data, size);
	Dn_Print("registration: a write of %s dropped (the registry is not changed)\n", name ? name : "(default)");
	return ERROR_SUCCESS;
}

static LONG WINAPI Dn_RegCloseKey(HKEY key)
{
	int i;
	if (!Dn_Is_Key(key)) return Dn_Real_RegCloseKey(key);
	EnterCriticalSection(&Dn_Lock);
	for (i = 0; i < DN_KEYS; i++) if (Dn_Keys[i] == (HANDLE)key) Dn_Keys[i] = NULL;
	LeaveCriticalSection(&Dn_Lock);
	CloseHandle((HANDLE)key);
	return ERROR_SUCCESS;
}

/* ---- 2. authlogin.dll's account login over plain HTTP ---- */

typedef HINTERNET (WINAPI *DnInternetConnectAType)(HINTERNET, LPCSTR, INTERNET_PORT, LPCSTR, LPCSTR, DWORD, DWORD, DWORD);
typedef HINTERNET (WINAPI *DnHttpOpenRequestAType)(HINTERNET, LPCSTR, LPCSTR, LPCSTR, LPCSTR, LPCSTR *, DWORD, DWORD);
typedef BOOL (WINAPI *DnInternetSetOptionAType)(HINTERNET, DWORD, LPVOID, DWORD);
static DnInternetConnectAType Dn_Real_InternetConnectA;
static DnHttpOpenRequestAType Dn_Real_HttpOpenRequestA;
static DnInternetSetOptionAType Dn_Real_InternetSetOptionA;
static HINTERNET Dn_Connect = NULL, Dn_Request = NULL;

static HINTERNET WINAPI Dn_InternetConnectA(HINTERNET session, LPCSTR server, INTERNET_PORT port, LPCSTR user,
	LPCSTR password, DWORD service, DWORD flags, DWORD context)
{
	HINTERNET h;
	int ours = server && !stricmp(server, Dn_Server);
	INTERNET_PORT to = port;
	if (ours) to = (INTERNET_PORT)Dn_Auth_Port;
	h = Dn_Real_InternetConnectA(session, server, to, user, password, service, flags, context);
	Dn_Print("authlogin InternetConnectA(%s, %u)%s = %p\n", server ? server : "(null)", port,
		ours ? " -> the test server's HTTP port" : "", h);
	if (ours) Dn_Connect = h;
	return h;
}

static HINTERNET WINAPI Dn_HttpOpenRequestA(HINTERNET connect, LPCSTR verb, LPCSTR object, LPCSTR version,
	LPCSTR referrer, LPCSTR *accept, DWORD flags, DWORD context)
{
	HINTERNET h;
	int ours = connect && connect == Dn_Connect;
	if (ours) flags &= ~(DWORD)INTERNET_FLAG_SECURE;
	h = Dn_Real_HttpOpenRequestA(connect, verb, object, version, referrer, accept, flags, context);
	/* the object is the path and its query: the account name and password stay out of the log */
	Dn_Print("authlogin HttpOpenRequestA(%s, flags 0x%08lx%s) = %p\n", verb ? verb : "GET", flags,
		ours ? ", INTERNET_FLAG_SECURE cleared" : "", h);
	if (ours) Dn_Request = h;
	return h;
}

static BOOL WINAPI Dn_InternetSetOptionA(HINTERNET h, DWORD option, LPVOID buffer, DWORD length)
{
	BOOL ok = Dn_Real_InternetSetOptionA(h, option, buffer, length);
	if (!ok && h && h == Dn_Request) {
		Dn_Print("authlogin InternetSetOptionA(option %lu) on the plain request failed (%lu): TRUE returned\n",
			option, GetLastError());
		return TRUE;
	}
	return ok;
}

static void Dn_Hook(HMODULE module, const char *who, const char *dll, const char *name, void **real, void *hook)
{
	void **slot = Dn_Slot(module, dll, name);
	if (!slot) {
		Dn_Print("%s: no %s!%s import\n", who, dll, name);
		return;
	}
	if (*slot == hook) return;
	*real = *slot;
	Dn_Patch(slot, hook);
}

/* ---- 4. the network gate's client half (test-plan section 11 point 4, docs/test-server.md section 9) ----
**
** On with DETNET_CONTROL_PORT (run.py sets it, and starts the server with --pace gate, when D3D8SHOT_CLOCK is
** virtual) and the clock layer's virtual clock. The server then reads its game sockets only inside a "sync": so
** the client never sees a server message arrive mid-frame, at a moment the host's scheduling picks. Here, the
** client's first network read (select, recv, recvfrom, ioctlsocket FIONREAD) after the virtual clock has moved
** sends "sync T N" to the control port first (T the virtual ms, N every byte the client has sent the server's
** game sockets); the server takes those N bytes in, serves them at T, answers with what it has sent each client
** port in all ("t=T out=tPORT:BYTES,uPORT:BYTES in=R"), and the read waits until the client's sockets hold it
** (bytes read + FIONREAD), so what the client reads at T is everything the server sent for times up to T,
** whatever the host. A connect to the server returns once the connection is made (loopback: the server's backlog),
** so the client's next select sees it in every run. The account login (authlogin.dll's WinINet) is not gated.
*/

typedef int (WINAPI *DnConnectType)(SOCKET, const struct sockaddr *, int);
typedef int (WINAPI *DnSendType)(SOCKET, const char *, int, int);
typedef int (WINAPI *DnSendtoType)(SOCKET, const char *, int, int, const struct sockaddr *, int);
typedef int (WINAPI *DnRecvType)(SOCKET, char *, int, int);
typedef int (WINAPI *DnRecvfromType)(SOCKET, char *, int, int, struct sockaddr *, int *);
typedef int (WINAPI *DnSelectType)(int, fd_set *, fd_set *, fd_set *, const struct timeval *);
typedef int (WINAPI *DnIoctlsocketType)(SOCKET, long, u_long *);
typedef int (WINAPI *DnClosesocketType)(SOCKET);
typedef SOCKET (WINAPI *DnSocketType)(int, int, int);
typedef int (WINAPI *DnGetsocknameType)(SOCKET, struct sockaddr *, int *);
typedef int (WINAPI *DnSetsockoptType)(SOCKET, int, int, const char *, int);
typedef int (WINAPI *DnWSAGetLastErrorType)(void);
typedef void (WINAPI *DnWSASetLastErrorType)(int);
typedef unsigned long (WINAPI *DnInetAddrType)(const char *);
static DnConnectType Dn_Real_connect;
static DnSendType Dn_Real_send;
static DnSendtoType Dn_Real_sendto;
static DnRecvType Dn_Real_recv;
static DnRecvfromType Dn_Real_recvfrom;
static DnSelectType Dn_Real_select;
static DnIoctlsocketType Dn_Real_ioctlsocket;
static DnClosesocketType Dn_Real_closesocket;
static DnSocketType Dn_socket;
static DnGetsocknameType Dn_getsockname;
static DnSetsockoptType Dn_setsockopt;
static DnWSAGetLastErrorType Dn_WSAGetLastError;
static DnWSASetLastErrorType Dn_WSASetLastError;

#define DN_SOCKETS 32
typedef struct {
	SOCKET s;
	int tcp;
	unsigned short port;			/* the client's local port, host order (0: not known yet) */
	unsigned long got;				/* bytes the client has read from it */
} DnSock;
static DnSock Dn_Socks[DN_SOCKETS];
static int Dn_Gate_On = 0, Dn_Control_Port = 0;
static unsigned long Dn_Server_Addr;	/* network order */
static unsigned long Dn_Sent = 0;		/* bytes the client has sent the server's game sockets */
static unsigned long Dn_Gate_Ms = 0xFFFFFFFFUL;
static SOCKET Dn_Control = INVALID_SOCKET;
static CRITICAL_SECTION Dn_Gate_Lock;
static unsigned long Dn_Syncs = 0, Dn_Waited = 0, Dn_Short = 0, Dn_Spins_Max = 0, Dn_Sync_Real_Us = 0;
static LARGE_INTEGER Dn_Freq;
static FILE *Dn_Gate_File = NULL;		/* <D3D8SHOT_DIR>\detnet_gate.txt: each sync that moved bytes */
static char Dn_Gate_Last[1024];

/* The import slot in MODULE's table (from DLL) that holds TARGET, by name or by ordinal (client.exe imports
** ws2_32.dll by ordinal), or NULL */
static void **Dn_Slot_Of(HMODULE module, const char *dll, void *target)
{
	unsigned char *base = (unsigned char *)module;
	IMAGE_NT_HEADERS *nt;
	IMAGE_DATA_DIRECTORY *dir;
	IMAGE_IMPORT_DESCRIPTOR *imp;
	if (!base || !target) return NULL;
	nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	if (!dir->VirtualAddress) return NULL;
	for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
		IMAGE_THUNK_DATA *funcs;
		if (stricmp((const char *)(base + imp->Name), dll) != 0) continue;
		for (funcs = (IMAGE_THUNK_DATA *)(base + imp->FirstThunk); funcs->u1.Function; funcs++)
			if ((void *)funcs->u1.Function == target) return (void **)&funcs->u1.Function;
	}
	return NULL;
}

static int Dn_Hook_Of(HMODULE module, HMODULE ws, const char *name, void **real, void *hook)
{
	void *target = (void *)GetProcAddress(ws, name);
	void **slot = Dn_Slot_Of(module, "ws2_32.dll", target);
	if (!slot) return 0;
	if (hook) {
		*real = *slot;
		Dn_Patch(slot, hook);
	}
	return 1;
}

static int Dn_Is_Server(const struct sockaddr *a, int n)
{
	return a && n >= (int)sizeof(struct sockaddr_in) && a->sa_family == AF_INET
		&& ((const struct sockaddr_in *)a)->sin_addr.s_addr == Dn_Server_Addr;
}

static DnSock *Dn_Sock(SOCKET s)
{
	int i;
	for (i = 0; i < DN_SOCKETS; i++) if (Dn_Socks[i].s == s && s != INVALID_SOCKET) return &Dn_Socks[i];
	return NULL;
}

static void Dn_Port(DnSock *k)
{
	struct sockaddr_in a;
	int n = sizeof(a);
	if (!k->port && Dn_getsockname(k->s, (struct sockaddr *)&a, &n) == 0) k->port = (unsigned short)((a.sin_port >> 8 | a.sin_port << 8) & 0xFFFF);
}

static DnSock *Dn_Mark(SOCKET s, int tcp)
{
	int i;
	DnSock *k = Dn_Sock(s);
	if (k) return k;
	for (i = 0; i < DN_SOCKETS; i++) {
		if (Dn_Socks[i].s == INVALID_SOCKET || Dn_Socks[i].s == 0) {
			k = &Dn_Socks[i];
			k->s = s; k->tcp = tcp; k->port = 0; k->got = 0;
			Dn_Port(k);
			Dn_Print("gate: socket %lu (%s, port %u) talks to the server\n", (unsigned long)s, tcp ? "TCP" : "UDP", k->port);
			return k;
		}
	}
	Dn_Print("gate: no room for socket %lu\n", (unsigned long)s);
	return NULL;
}

static int Dn_Control_Open(void)
{
	struct sockaddr_in a;
	int on = 1, ms = 10000;
	Dn_Control = Dn_socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
	if (Dn_Control == INVALID_SOCKET) return 0;
	memset(&a, 0, sizeof(a));
	a.sin_family = AF_INET;
	a.sin_addr.s_addr = Dn_Server_Addr;
	a.sin_port = (unsigned short)(((Dn_Control_Port & 0xFF) << 8) | ((Dn_Control_Port >> 8) & 0xFF));
	Dn_setsockopt(Dn_Control, IPPROTO_TCP, TCP_NODELAY, (const char *)&on, sizeof(on));
	Dn_setsockopt(Dn_Control, SOL_SOCKET, SO_RCVTIMEO, (const char *)&ms, sizeof(ms));
	if (Dn_Real_connect(Dn_Control, (struct sockaddr *)&a, sizeof(a)) != 0) {
		Dn_Print("gate: the control port %s:%d refused (%d): the gate is off\n", Dn_Server, Dn_Control_Port, Dn_WSAGetLastError());
		Dn_Real_closesocket(Dn_Control);
		Dn_Control = INVALID_SOCKET;
		return 0;
	}
	Dn_Print("gate: the control port %s:%d connected\n", Dn_Server, Dn_Control_Port);
	return 1;
}

/* The client's sockets hold everything listed in OUT ("tPORT:BYTES,uPORT:BYTES ..."): 1, or 0 (what is missing
** logged when LOG) */
static int Dn_All_In(const char *out, int log)
{
	int all = 1;
	while (out && (*out == 't' || *out == 'u')) {
		int tcp = *out == 't', i;
		unsigned long port = strtoul(out + 1, (char **)&out, 10), bytes = 0, have = 0;
		DnSock *k = NULL;
		if (*out == ':') bytes = strtoul(out + 1, (char **)&out, 10);
		if (*out == ',') out++;
		for (i = 0; i < DN_SOCKETS; i++) {
			if (Dn_Socks[i].s && Dn_Socks[i].s != INVALID_SOCKET && Dn_Socks[i].tcp == tcp) {
				Dn_Port(&Dn_Socks[i]);
				if (Dn_Socks[i].port == port) { k = &Dn_Socks[i]; break; }
			}
		}
		if (!k) continue;		/* a port the client has closed (or never had): nothing to wait for */
		{
			u_long pending = 0;
			Dn_Real_ioctlsocket(k->s, FIONREAD, &pending);
			have = k->got + pending;
		}
		if (have < bytes) {
			all = 0;
			if (log) {
				Dn_Print("gate: T=%lu %s port %lu: %lu bytes sent by the server, %lu in the client's socket after 2 s: the rest counted lost\n",
					Dn_Gate_Ms, tcp ? "TCP" : "UDP", port, bytes, have);
				k->got += bytes - have;
			}
		}
	}
	return all;
}

static void Dn_Gate(void)
{
	char line[64], reply[1024];
	int n = 0, r, spins = 0;
	unsigned long t;
	const char *out;
	LARGE_INTEGER t0, t1;
	if (!Dn_Gate_On) return;
	t = Detclock_Now_Ms();
	if (t == Dn_Gate_Ms) return;
	EnterCriticalSection(&Dn_Gate_Lock);
	if (t == Dn_Gate_Ms) { LeaveCriticalSection(&Dn_Gate_Lock); return; }
	Dn_Gate_Ms = t;
	QueryPerformanceCounter(&t0);
	if (Dn_Control == INVALID_SOCKET && !Dn_Control_Open()) {
		Dn_Gate_On = 0;
		LeaveCriticalSection(&Dn_Gate_Lock);
		return;
	}
	sprintf(line, "sync %lu %lu\n", t, Dn_Sent);
	if (Dn_Real_send(Dn_Control, line, (int)strlen(line), 0) != (int)strlen(line)) n = -1;
	while (n >= 0 && n < (int)sizeof(reply) - 1) {
		r = Dn_Real_recv(Dn_Control, reply + n, (int)sizeof(reply) - 1 - n, 0);
		if (r <= 0) { n = -1; break; }
		n += r;
		if (reply[n - 1] == '\n') break;
	}
	if (n < 0) {
		Dn_Print("gate: T=%lu: the control port did not answer (%d): the gate is off\n", t, Dn_WSAGetLastError());
		Dn_Gate_On = 0;
		LeaveCriticalSection(&Dn_Gate_Lock);
		return;
	}
	reply[n] = 0;
	Dn_Syncs++;
	/* a sync that moved bytes: "FRAMES T SENT ANSWER" (FRAMES: the frames presented before it, the last one drawn
	** before the client's reads saw what the server sent; e2e anchors a wait on a server log line there: its t=
	** column is the sync's T. Not the frame being built: the client may never present it, e.g. in the sector's load) */
	if (Dn_Gate_File && (strcmp(strchr(reply, ' ') ? strchr(reply, ' ') : "", Dn_Gate_Last) != 0)) {
		fprintf(Dn_Gate_File, "%d %lu %lu %s", Presented, t, Dn_Sent, reply);
		fflush(Dn_Gate_File);
		strcpy(Dn_Gate_Last, strchr(reply, ' ') ? strchr(reply, ' ') : "");
	}
	out = strstr(reply, "out=");
	if (out) {
		out += 4;
		if (!Dn_All_In(out, 0)) {
			Dn_Waited++;
			for (;;) {
				Sleep(spins++ < 50 ? 0 : 1);
				if (Dn_All_In(out, 0)) break;
				QueryPerformanceCounter(&t1);
				if ((t1.QuadPart - t0.QuadPart) * 1000 / Dn_Freq.QuadPart > 2000) {
					Dn_Short++;
					Dn_All_In(out, 1);
					break;
				}
			}
			if ((unsigned long)spins > Dn_Spins_Max) Dn_Spins_Max = spins;
		}
	}
	QueryPerformanceCounter(&t1);
	Dn_Sync_Real_Us += (unsigned long)((t1.QuadPart - t0.QuadPart) * 1000000 / Dn_Freq.QuadPart);
	if (Dn_Syncs == 1 || Dn_Syncs % 2000 == 0) {
		Dn_Print("gate: %lu syncs (T=%lu, sent %lu: %s), %lu waited for bytes (most spins %lu), %lu short, %lu us in all\n",
			Dn_Syncs, t, Dn_Sent, reply, Dn_Waited, Dn_Spins_Max, Dn_Short, Dn_Sync_Real_Us);
	}
	LeaveCriticalSection(&Dn_Gate_Lock);
}

static int WINAPI Dn_connect(SOCKET s, const struct sockaddr *a, int n)
{
	int r = Dn_Real_connect(s, a, n), err = Dn_WSAGetLastError();
	if (Dn_Is_Server(a, n)) {
		EnterCriticalSection(&Dn_Gate_Lock);
		Dn_Mark(s, 1);
		LeaveCriticalSection(&Dn_Gate_Lock);
		if (r != 0 && err == WSAEWOULDBLOCK) {
			fd_set w, e;
			struct timeval tv;
			tv.tv_sec = 2; tv.tv_usec = 0;
			FD_ZERO(&w); FD_ZERO(&e); FD_SET(s, &w); FD_SET(s, &e);
			Dn_Real_select(0, NULL, &w, &e, &tv);
			EnterCriticalSection(&Dn_Gate_Lock);
			{ DnSock *k = Dn_Sock(s); if (k) Dn_Port(k); }
			LeaveCriticalSection(&Dn_Gate_Lock);
		}
		Dn_WSASetLastError(err);
	}
	return r;
}

static int WINAPI Dn_send(SOCKET s, const char *b, int n, int f)
{
	int r = Dn_Real_send(s, b, n, f), err = Dn_WSAGetLastError();
	if (r > 0) {
		EnterCriticalSection(&Dn_Gate_Lock);
		if (Dn_Sock(s)) Dn_Sent += (unsigned long)r;
		LeaveCriticalSection(&Dn_Gate_Lock);
	}
	Dn_WSASetLastError(err);
	return r;
}

static int WINAPI Dn_sendto(SOCKET s, const char *b, int n, int f, const struct sockaddr *a, int an)
{
	int r = Dn_Real_sendto(s, b, n, f, a, an), err = Dn_WSAGetLastError();
	if (r > 0 && Dn_Is_Server(a, an)) {
		EnterCriticalSection(&Dn_Gate_Lock);
		Dn_Mark(s, 0);
		Dn_Sent += (unsigned long)r;
		LeaveCriticalSection(&Dn_Gate_Lock);
	}
	Dn_WSASetLastError(err);
	return r;
}

static void Dn_Got(SOCKET s, int r)
{
	DnSock *k;
	if (r <= 0) return;
	EnterCriticalSection(&Dn_Gate_Lock);
	k = Dn_Sock(s);
	if (k) k->got += (unsigned long)r;
	LeaveCriticalSection(&Dn_Gate_Lock);
}

static int WINAPI Dn_recv(SOCKET s, char *b, int n, int f)
{
	int r, err;
	Dn_Gate();
	r = Dn_Real_recv(s, b, n, f);
	err = Dn_WSAGetLastError();
	if (!(f & MSG_PEEK)) Dn_Got(s, r);
	Dn_WSASetLastError(err);
	return r;
}

static int WINAPI Dn_recvfrom(SOCKET s, char *b, int n, int f, struct sockaddr *a, int *an)
{
	int r, err;
	Dn_Gate();
	r = Dn_Real_recvfrom(s, b, n, f, a, an);
	err = Dn_WSAGetLastError();
	if (!(f & MSG_PEEK)) Dn_Got(s, r);
	Dn_WSASetLastError(err);
	return r;
}

static int WINAPI Dn_select(int nfds, fd_set *r, fd_set *w, fd_set *e, const struct timeval *tv)
{
	Dn_Gate();
	return Dn_Real_select(nfds, r, w, e, tv);
}

static int WINAPI Dn_ioctlsocket(SOCKET s, long cmd, u_long *arg)
{
	if (cmd == FIONREAD) Dn_Gate();
	return Dn_Real_ioctlsocket(s, cmd, arg);
}

static int WINAPI Dn_closesocket(SOCKET s)
{
	DnSock *k;
	EnterCriticalSection(&Dn_Gate_Lock);
	k = Dn_Sock(s);
	if (k) {
		Dn_Print("gate: socket %lu (%s, port %u) closed after %lu bytes read\n", (unsigned long)s, k->tcp ? "TCP" : "UDP",
			k->port, k->got);
		k->s = INVALID_SOCKET;
	}
	LeaveCriticalSection(&Dn_Gate_Lock);
	return Dn_Real_closesocket(s);
}

static void Dn_Gate_Init(HMODULE exe)
{
	char v[32];
	HMODULE ws = GetModuleHandleA("ws2_32.dll");
	DnInetAddrType inet = NULL;
	if (!GetEnvironmentVariableA("DETNET_CONTROL_PORT", v, sizeof(v)) || !atoi(v)) return;
	if (Detclock_Mode() != 2) {
		Dn_Print("gate: DETNET_CONTROL_PORT without the virtual clock (D3D8SHOT_CLOCK=virtual): the gate is off\n");
		return;
	}
	if (!ws) ws = LoadLibraryA("ws2_32.dll");
	if (ws) inet = (DnInetAddrType)GetProcAddress(ws, "inet_addr");
	Dn_socket = ws ? (DnSocketType)GetProcAddress(ws, "socket") : NULL;
	Dn_getsockname = ws ? (DnGetsocknameType)GetProcAddress(ws, "getsockname") : NULL;
	Dn_setsockopt = ws ? (DnSetsockoptType)GetProcAddress(ws, "setsockopt") : NULL;
	Dn_WSAGetLastError = ws ? (DnWSAGetLastErrorType)GetProcAddress(ws, "WSAGetLastError") : NULL;
	Dn_WSASetLastError = ws ? (DnWSASetLastErrorType)GetProcAddress(ws, "WSASetLastError") : NULL;
	if (!inet || !Dn_socket || !Dn_getsockname || !Dn_setsockopt || !Dn_WSAGetLastError || !Dn_WSASetLastError) {
		Dn_Print("gate: ws2_32.dll's functions not found: the gate is off\n");
		return;
	}
	/* all eight or none */
	if (!Dn_Hook_Of(exe, ws, "connect", NULL, NULL) || !Dn_Hook_Of(exe, ws, "send", NULL, NULL)
		|| !Dn_Hook_Of(exe, ws, "sendto", NULL, NULL) || !Dn_Hook_Of(exe, ws, "recv", NULL, NULL)
		|| !Dn_Hook_Of(exe, ws, "recvfrom", NULL, NULL) || !Dn_Hook_Of(exe, ws, "select", NULL, NULL)
		|| !Dn_Hook_Of(exe, ws, "ioctlsocket", NULL, NULL) || !Dn_Hook_Of(exe, ws, "closesocket", NULL, NULL)) {
		Dn_Print("gate: the program lacks one of the eight socket imports: the gate is off\n");
		return;
	}
	Dn_Control_Port = atoi(v);
	Dn_Server_Addr = inet(Dn_Server);
	InitializeCriticalSection(&Dn_Gate_Lock);
	QueryPerformanceFrequency(&Dn_Freq);
	Dn_Hook_Of(exe, ws, "connect", (void **)&Dn_Real_connect, (void *)Dn_connect);
	Dn_Hook_Of(exe, ws, "send", (void **)&Dn_Real_send, (void *)Dn_send);
	Dn_Hook_Of(exe, ws, "sendto", (void **)&Dn_Real_sendto, (void *)Dn_sendto);
	Dn_Hook_Of(exe, ws, "recv", (void **)&Dn_Real_recv, (void *)Dn_recv);
	Dn_Hook_Of(exe, ws, "recvfrom", (void **)&Dn_Real_recvfrom, (void *)Dn_recvfrom);
	Dn_Hook_Of(exe, ws, "select", (void **)&Dn_Real_select, (void *)Dn_select);
	Dn_Hook_Of(exe, ws, "ioctlsocket", (void **)&Dn_Real_ioctlsocket, (void *)Dn_ioctlsocket);
	Dn_Hook_Of(exe, ws, "closesocket", (void **)&Dn_Real_closesocket, (void *)Dn_closesocket);
	{
		char path[MAX_PATH];
		if (!GetEnvironmentVariableA("D3D8SHOT_DIR", path, sizeof(path) - 20)) GetCurrentDirectoryA(sizeof(path) - 20, path);
		strcat(path, "\\detnet_gate.txt");
		Dn_Gate_File = fopen(path, "w");
	}
	Dn_Gate_On = 1;
	Dn_Print("gate: on (the control port %d, the virtual clock)\n", Dn_Control_Port);
}


static void Detnet_Init(void)
{
	char v[32], path[MAX_PATH];
	HMODULE exe = GetModuleHandleA(NULL), auth;
	if (!GetEnvironmentVariableA("DETNET_SERVER", Dn_Server, sizeof(Dn_Server)) || !Dn_Server[0]) return;
	if (GetEnvironmentVariableA("DETNET_AUTH_PORT", v, sizeof(v))) Dn_Auth_Port = atoi(v);
	if (GetEnvironmentVariableA("DETNET_GLOBAL_PORT", v, sizeof(v))) Dn_Global_Port = atoi(v);
	if (GetEnvironmentVariableA("DETNET_MASTER_PORT", v, sizeof(v))) Dn_Master_Port = atoi(v);
	if (!GetEnvironmentVariableA("D3D8SHOT_DIR", path, sizeof(path) - 16)) GetCurrentDirectoryA(sizeof(path) - 16, path);
	strcat(path, "\\detnet.log");
	Dn_Log = fopen(path, "w");
	InitializeCriticalSection(&Dn_Lock);
	Dn_Fill_Values();
	Dn_Print("detnet: the test server at %s (auth %d, global %d, master %d)\n", Dn_Server, Dn_Auth_Port,
		Dn_Global_Port, Dn_Master_Port);
	/* all six or none: a handle of ours must never reach the real ReadFile */
	if (Dn_Slot(exe, "kernel32.dll", "CreateFileA") && Dn_Slot(exe, "kernel32.dll", "ReadFile")
		&& Dn_Slot(exe, "kernel32.dll", "GetFileSize") && Dn_Slot(exe, "kernel32.dll", "SetFilePointer")
		&& Dn_Slot(exe, "kernel32.dll", "CloseHandle") && Dn_Slot(exe, "kernel32.dll", "GetFileInformationByHandle")) {
		Dn_Hook(exe, "client", "kernel32.dll", "ReadFile", (void **)&Dn_Real_ReadFile, (void *)Dn_ReadFile);
		Dn_Hook(exe, "client", "kernel32.dll", "GetFileSize", (void **)&Dn_Real_GetFileSize, (void *)Dn_GetFileSize);
		Dn_Hook(exe, "client", "kernel32.dll", "SetFilePointer", (void **)&Dn_Real_SetFilePointer, (void *)Dn_SetFilePointer);
		Dn_Hook(exe, "client", "kernel32.dll", "CloseHandle", (void **)&Dn_Real_CloseHandle, (void *)Dn_CloseHandle);
		Dn_Hook(exe, "client", "kernel32.dll", "GetFileInformationByHandle",
			(void **)&Dn_Real_GetFileInformationByHandle, (void *)Dn_GetFileInformationByHandle);
		Dn_Hook(exe, "client", "kernel32.dll", "CreateFileA", (void **)&Dn_Real_CreateFileA, (void *)Dn_CreateFileA);
	} else {
		Dn_Print("detnet: the program lacks one of the six file imports: the ini files are read as they are\n");
	}
	/* the registration key: all five or none, so a handle of ours never reaches the real registry */
	if (Dn_Slot(exe, "advapi32.dll", "RegCreateKeyExA") && Dn_Slot(exe, "advapi32.dll", "RegOpenKeyExA")
		&& Dn_Slot(exe, "advapi32.dll", "RegQueryValueExA") && Dn_Slot(exe, "advapi32.dll", "RegSetValueExA")
		&& Dn_Slot(exe, "advapi32.dll", "RegCloseKey")) {
		Dn_Hook(exe, "client", "advapi32.dll", "RegQueryValueExA", (void **)&Dn_Real_RegQueryValueExA, (void *)Dn_RegQueryValueExA);
		Dn_Hook(exe, "client", "advapi32.dll", "RegSetValueExA", (void **)&Dn_Real_RegSetValueExA, (void *)Dn_RegSetValueExA);
		Dn_Hook(exe, "client", "advapi32.dll", "RegCloseKey", (void **)&Dn_Real_RegCloseKey, (void *)Dn_RegCloseKey);
		Dn_Hook(exe, "client", "advapi32.dll", "RegCreateKeyExA", (void **)&Dn_Real_RegCreateKeyExA, (void *)Dn_RegCreateKeyExA);
		Dn_Hook(exe, "client", "advapi32.dll", "RegOpenKeyExA", (void **)&Dn_Real_RegOpenKeyExA, (void *)Dn_RegOpenKeyExA);
	} else {
		Dn_Print("detnet: the program lacks one of the five registry imports: the registration state is the registry's\n");
	}
	Dn_Gate_Init(exe);		/* the network gate (section 4), off without DETNET_CONTROL_PORT */
	auth = GetModuleHandleA("authlogin.dll");
	if (!auth) {
		Dn_Print("detnet: authlogin.dll is not loaded: the account login is not redirected\n");
		return;
	}
	Dn_Hook(auth, "authlogin", "wininet.dll", "InternetConnectA", (void **)&Dn_Real_InternetConnectA, (void *)Dn_InternetConnectA);
	Dn_Hook(auth, "authlogin", "wininet.dll", "HttpOpenRequestA", (void **)&Dn_Real_HttpOpenRequestA, (void *)Dn_HttpOpenRequestA);
	Dn_Hook(auth, "authlogin", "wininet.dll", "InternetSetOptionA", (void **)&Dn_Real_InternetSetOptionA, (void *)Dn_InternetSetOptionA);
	Dn_Print("detnet: hooks installed\n");
}

/* ---- 5. the message server's port (#46; not part of the redirect, on with D3D8SHOT_MSGPORT alone) ----
**
** With -ENABLE_MESSAGES the client's message server listens on the first free TCP port of 9999-10009
** (0x4BCCB0). With D3D8SHOT_MSGPORT (clientrun.py: a free port picked for this launch) its bind of such a port is
** made on that one (on another free one of the system's choice if it was taken since), so no two launches share
** one, and <D3D8SHOT_DIR>\msgport.txt says which. The listener (msglisten.py) must be accepted by the server's
** second pump, after WinMain's 4000 ms splash sleep: without one the client drops what it reports, "Server
** initialized & ready to go" included, and on a loaded host msglisten came later than that. So with
** D3D8SHOT_MSGWAIT (ms) the listen itself is made at the first Present (the splash's: after the server's first
** pump, which so never accepts), and that Present waits, in real time, until a connection is there.
*/
typedef int (WINAPI *MgBindType)(SOCKET, const struct sockaddr *, int);
typedef int (WINAPI *MgListenType)(SOCKET, int);
typedef int (WINAPI *MgSelectType)(int, fd_set *, fd_set *, fd_set *, const struct timeval *);
typedef int (WINAPI *MgGetsocknameType)(SOCKET, struct sockaddr *, int *);
typedef int (WINAPI *MgGetsockoptType)(SOCKET, int, int, char *, int *);
static MgBindType Mg_Real_bind;
static MgListenType Mg_Real_listen;
static MgSelectType Mg_select;
static MgGetsocknameType Mg_getsockname;
static MgGetsockoptType Mg_getsockopt;
static SOCKET Mg_Socket = INVALID_SOCKET;
static int Mg_Port = 0, Mg_Backlog = 0, Mg_Deferred = 0;
static DWORD Mg_Wait = 0;
static char Mg_File[MAX_PATH];

#define MG_SWAP(p) ((unsigned short)((((p) >> 8) | ((p) << 8)) & 0xFFFF))

static void Mg_Say(const char *mode, const char *format, ...)
{
	va_list args;
	FILE *f = fopen(Mg_File, mode);
	if (!f) return;
	va_start(args, format);
	vfprintf(f, format, args);
	va_end(args);
	fclose(f);
}

static int WINAPI Mg_bind(SOCKET s, const struct sockaddr *a, int n)
{
	struct sockaddr_in to;
	int type = 0, len = sizeof(type), got = sizeof(to), port;
	if (Mg_Socket != INVALID_SOCKET || !a || n < (int)sizeof(to) || a->sa_family != AF_INET) return Mg_Real_bind(s, a, n);
	to = *(const struct sockaddr_in *)a;
	port = MG_SWAP(to.sin_port);
	if (to.sin_addr.s_addr != 0 || port < 9999 || port > 10009
		|| Mg_getsockopt(s, SOL_SOCKET, SO_TYPE, (char *)&type, &len) != 0 || type != SOCK_STREAM)
		return Mg_Real_bind(s, a, n);
	to.sin_port = MG_SWAP(Mg_Port);
	if (Mg_Real_bind(s, (const struct sockaddr *)&to, sizeof(to)) != 0) {
		to.sin_port = 0;
		if (Mg_Real_bind(s, (const struct sockaddr *)&to, sizeof(to)) != 0) return Mg_Real_bind(s, a, n);
	}
	if (Mg_getsockname(s, (struct sockaddr *)&to, &got) != 0) return 0;
	Mg_Socket = s;
	Mg_Say("w", "%d\n", MG_SWAP(to.sin_port));
	return 0;
}

static int WINAPI Mg_listen(SOCKET s, int backlog)
{
	if (s == Mg_Socket && s != INVALID_SOCKET && Mg_Wait) {
		Mg_Backlog = backlog;
		Mg_Deferred = 1;
		return 0;
	}
	return Mg_Real_listen(s, backlog);
}

static void Msgport_Present(void)
{
	fd_set reads;
	struct timeval tv;
	DWORD t0;
	int ready;
	if (!Mg_Deferred) return;
	Mg_Deferred = 0;
	if (Mg_Real_listen(Mg_Socket, Mg_Backlog) != 0) {
		Mg_Say("a", "listen failed\n");
		return;
	}
	t0 = GetTickCount();
	Detclock_Hold(1);			/* the harness holds the program here: no hang for the watchdog */
	FD_ZERO(&reads);
	FD_SET(Mg_Socket, &reads);
	tv.tv_sec = Mg_Wait / 1000;
	tv.tv_usec = (Mg_Wait % 1000) * 1000;
	ready = Mg_select(0, &reads, NULL, NULL, &tv);
	Detclock_Hold(0);
	Mg_Say("a", "%s after %lu ms\n", ready == 1 ? "a listener connected" : "no listener came: gone on",
		(unsigned long)(GetTickCount() - t0));
}

static void Msgport_Init(void)
{
	char v[32];
	HMODULE exe = GetModuleHandleA(NULL), ws;
	void **bind_slot, **listen_slot;
	DWORD n;
	if (!GetEnvironmentVariableA("D3D8SHOT_MSGPORT", v, sizeof(v))) return;
	Mg_Port = atoi(v);
	if (GetEnvironmentVariableA("D3D8SHOT_MSGWAIT", v, sizeof(v)) && atoi(v) > 0) Mg_Wait = (DWORD)atoi(v);
	n = GetEnvironmentVariableA("D3D8SHOT_DIR", Mg_File, sizeof(Mg_File) - 16);
	if (n == 0 || n >= sizeof(Mg_File) - 16) return;		/* too long: nothing was copied */
	strcat(Mg_File, "\\msgport.txt");
	ws = GetModuleHandleA("ws2_32.dll");
	if (!ws) ws = LoadLibraryA("ws2_32.dll");
	if (!ws) return;
	Mg_select = (MgSelectType)GetProcAddress(ws, "select");
	Mg_getsockname = (MgGetsocknameType)GetProcAddress(ws, "getsockname");
	Mg_getsockopt = (MgGetsockoptType)GetProcAddress(ws, "getsockopt");
	bind_slot = Dn_Slot_Of(exe, "ws2_32.dll", (void *)GetProcAddress(ws, "bind"));
	listen_slot = Dn_Slot_Of(exe, "ws2_32.dll", (void *)GetProcAddress(ws, "listen"));
	if (!Mg_select || !Mg_getsockname || !Mg_getsockopt || !bind_slot || !listen_slot) return;
	Mg_Real_bind = (MgBindType)*bind_slot;
	Mg_Real_listen = (MgListenType)*listen_slot;
	Dn_Patch(bind_slot, (void *)Mg_bind);
	Dn_Patch(listen_slot, (void *)Mg_listen);
}
