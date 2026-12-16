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
