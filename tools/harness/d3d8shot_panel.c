// Earth & Beyond client (reconstruction)
/*
** d3d8shot_panel.c: the web panel capture (test-plan C17, minimal: WB-03), included at the end of d3d8shot.c (one
** translation unit) and started by Panel_Init() at DLL_PROCESS_ATTACH. Off unless D3D8SHOT_PANELPROXY or
** D3D8SHOT_PANELLOG is in the environment; nothing changes for a run without both.
**
** Retail's in-game browser is BrowserEngine.dll, an ATL COM server (FEBrowserEngine2, CLSID
** {2B2CC8B0-2DC0-48c6-B6FD-C07820A6477E}) that hosts the system's WebBrowser control (urlmon / WinINet). The class
** is registered to the install's DLL (HKLM, InprocServer32), so a proxy DLL beside the exe would never load. client.exe
** makes it with its own ole32!CoCreateInstance import, which is hooked here; the engine's IFEBrowserEngine2
** ({EE883B17-0778-4B18-A12B-E44C0D298412}, its typelib) is then logged by patching its vtable in memory:
**   7 Initialize(long *d3d_device)       9 CreateBrowser(BSTR name, BSTR url, long parentwindow, int x, int y,
**   10 DestroyBrowser(BSTR name)            int w, int h, long option_bitmask, IDispatch *gameinterface,
**   11 Navigate(BSTR name, BSTR url)        BSTR querydata)
**   17 SetUpdateRate(BSTR name, long)    19 / 21 / 23 / 25 put_BadPageURL / LoadingPageURL / MouseFileName /
**                                           MouseBusyFileName(BSTR)
** and the game's own IDispatch handed to CreateBrowser (gameinterface: the page's bridge into the game) by patching
** its GetIDsOfNames and Invoke slots: each name a page asks for, each call with its arguments and result.
**
** Fail-closed. Either variable present (whatever its value, even one too long to read) turns the capture on, and
** then the engine is made only when every step below is in place; otherwise CoCreateInstance answers
** REGDB_E_CLASSNOTREG, logged 'refused' with the reason, and no panel opens:
**   - D3D8SHOT_PANELPROXY=127.A.B.C:PORT, strictly (d3d8shot_panel_guard.h, Pn_Proxy_Valid): the local listener
**     (tools/harness/panelhost.py). D3D8SHOT_PANELLOG alone, or a proxy value that is not that, is refused.
**   - the guard on wininet.dll's WS2_32 imports (its delay-load table; connect by ordinal 4): getaddrinfo and
**     GetAddrInfoExW refuse any name but 'localhost' or a strict 127.A.B.C (a UTF-16 name with any character
**     >= 0x80 is refused, never folded); connect, and ConnectEx (handed out by WSAIoctl's
**     SIO_GET_EXTENSION_FUNCTION_POINTER, which is hooked to hand out ours), refuse any address outside
**     127.0.0.0/8 and ::1 with WSAEACCES. Each refusal is logged. At Panel_Init (in DllMain) the guard is set only if
**     wininet.dll and ws2_32.dll are already loaded (no LoadLibrary under the loader lock); otherwise, and in any
**     case before the engine is made, it is set from CoCreateInstance.
**   - urlmon's session proxy, this process only (UrlMkSetSessionOption INTERNET_OPTION_PROXY; never the user's or the
**     machine's settings). It is every WinINet session's in the process (authlogin.dll's too), so loopback
**     (PN_BYPASS) goes direct: the test server's or antprox's account login stays as it was.
**   - after the engine is made: its IFEBrowserEngine2 vtable hooked (one table only: a second one is refused), and
**     BrowserEngine.dll's own WinINet (the module that holds that vtable, by VirtualQuery) opening its sessions through
**     the proxy (its InternetOpenA import; RequestURL / Post_MultiPart_Form are page-driven). If either fails the
**     object is released and the call refused.
** Outside the guard: transports that are not WinINet (WinHTTP, the system's own name service, SMB and the like) and
** a client that does not import CoCreateInstance (logged 'start_failed'; retail and client-exact import it).
**
** The log: <D3D8SHOT_DIR>\panels.jsonl, one JSON object a line, "ev" its kind, "f" the frame being drawn. Strings
** are the BSTRs verbatim (non-ASCII and control characters as \uXXXX), with their lengths in characters.
**
** C89 for VC6.
*/

#include "d3d8shot_panel_guard.h"

/* loopback goes direct: the session proxy is the process's whole WinINet, so the test server's (or antprox's) account
   login and touchsession, on 127.x, must not reach the listener; a panel's host is never loopback. A name that only
   looks like it ('127.example', '127.0.0.1.') matches the pattern and goes direct, and the guard refuses its lookup. */
#define PN_BYPASS "127.*;localhost"

static FILE *Pn_Log = NULL;
static CRITICAL_SECTION Pn_Lock;		/* the log */
static CRITICAL_SECTION Pn_Hook_Lock;	/* the one-time patching and the engine's creation */
static int Pn_Active = 0;			/* either variable present */
static int Pn_Want_Proxy = 0;		/* D3D8SHOT_PANELPROXY present */
static int Pn_Proxy_Ok = 0;			/* ... and read whole, and 127.A.B.C:PORT */
static char Pn_Proxy[64];
static int Pn_Guard = 0;			/* all four WinINet slots patched */
static int Pn_Session = 0;			/* urlmon's session proxy: 0 not tried, 1 set, -1 failed */

static const GUID Pn_CLSID_Engine = { 0x2B2CC8B0, 0x2DC0, 0x48C6, { 0xB6, 0xFD, 0xC0, 0x78, 0x20, 0xA6, 0x47, 0x7E } };
static const GUID Pn_IID_Engine = { 0xEE883B17, 0x0778, 0x4B18, { 0xA1, 0x2B, 0xE4, 0x4C, 0x0D, 0x29, 0x84, 0x12 } };
static const GUID Pn_WSAID_ConnectEx = { 0x25A207B9, 0xDDF3, 0x4660, { 0x8E, 0xE9, 0x76, 0xE5, 0x8C, 0x74, 0x06, 0x3E } };
#define PN_SIO_GET_EXTENSION_FUNCTION_POINTER 0xC8000006UL

/* ---- the log ---- */

static void Pn_Begin(const char *ev)
{
	EnterCriticalSection(&Pn_Lock);
	if (Pn_Log) fprintf(Pn_Log, "{\"ev\":\"%s\",\"f\":%d", ev, Presented + 1);
}

static void Pn_End(void)
{
	if (Pn_Log) {
		fputs("}\n", Pn_Log);
		fflush(Pn_Log);
	}
	LeaveCriticalSection(&Pn_Lock);
}

static void Pn_Int(const char *key, long v)
{
	if (Pn_Log) fprintf(Pn_Log, ",\"%s\":%ld", key, v);
}

static void Pn_Hex(const char *key, unsigned long v)
{
	if (Pn_Log) fprintf(Pn_Log, ",\"%s\":\"0x%08lX\"", key, v);
}

/* N wide characters as a JSON string (no key) */
static void Pn_Json_W(const WCHAR *s, unsigned n)
{
	unsigned i;
	if (!Pn_Log) return;
	fputc('"', Pn_Log);
	for (i = 0; i < n; i++) {
		unsigned c = s[i];
		if (c == '"' || c == '\\') fprintf(Pn_Log, "\\%c", (int)c);
		else if (c >= 0x20 && c < 0x7F) fputc((int)c, Pn_Log);
		else fprintf(Pn_Log, "\\u%04X", c);
	}
	fputc('"', Pn_Log);
}

static void Pn_Json_A(const char *s, unsigned n)
{
	unsigned i;
	if (!Pn_Log) return;
	fputc('"', Pn_Log);
	for (i = 0; i < n; i++) {
		unsigned c = (unsigned char)s[i];
		if (c == '"' || c == '\\') fprintf(Pn_Log, "\\%c", (int)c);
		else if (c >= 0x20 && c < 0x7F) fputc((int)c, Pn_Log);
		else fprintf(Pn_Log, "\\u%04X", c);
	}
	fputc('"', Pn_Log);
}

/* a BSTR's length in characters, from its prefix (no oleaut32 import: the proxy links kernel32 and user32 only) */
static unsigned Pn_Len(BSTR s)
{
	return s ? (unsigned)(((const DWORD *)s)[-1] / sizeof(WCHAR)) : 0;
}

/* "key": the BSTR verbatim (null when NULL), and "key_len": its length in characters */
static void Pn_Bstr(const char *key, BSTR s)
{
	if (!Pn_Log) return;
	fprintf(Pn_Log, ",\"%s\":", key);
	if (!s) {
		fputs("null", Pn_Log);
		return;
	}
	Pn_Json_W(s, Pn_Len(s));
	fprintf(Pn_Log, ",\"%s_len\":%u", key, Pn_Len(s));
}

static void Pn_Str(const char *key, const char *s)
{
	if (!Pn_Log) return;
	fprintf(Pn_Log, ",\"%s\":", key);
	if (!s) fputs("null", Pn_Log);
	else Pn_Json_A(s, (unsigned)strlen(s));
}

static void Pn_StrW(const char *key, const WCHAR *s)
{
	if (!Pn_Log) return;
	fprintf(Pn_Log, ",\"%s\":", key);
	if (!s) fputs("null", Pn_Log);
	else Pn_Json_W(s, (unsigned)lstrlenW(s));
}

/* a VARIANT as {"vt":N,"v":...} (strings and integers; other types by their vt only) */
static void Pn_Variant(const VARIANT *v)
{
	VARTYPE vt;
	if (!Pn_Log) return;
	if (!v) {
		fputs("null", Pn_Log);
		return;
	}
	vt = v->vt;
	fprintf(Pn_Log, "{\"vt\":%u", (unsigned)vt);
	if (vt == VT_BSTR) {
		fputs(",\"v\":", Pn_Log);
		if (v->bstrVal) Pn_Json_W(v->bstrVal, Pn_Len(v->bstrVal));
		else fputs("null", Pn_Log);
	} else if (vt == VT_I4 || vt == VT_INT) fprintf(Pn_Log, ",\"v\":%ld", (long)v->lVal);
	else if (vt == VT_UI4 || vt == VT_UINT) fprintf(Pn_Log, ",\"v\":%lu", (unsigned long)v->ulVal);
	else if (vt == VT_I2) fprintf(Pn_Log, ",\"v\":%d", (int)v->iVal);
	else if (vt == VT_BOOL) fprintf(Pn_Log, ",\"v\":%d", v->boolVal ? 1 : 0);
	fputc('}', Pn_Log);
}

/* a sockaddr for the log: "a.b.c.d:port" for AF_INET, else its family */
static void Pn_Addr(const unsigned char *a, int n)
{
	if (!Pn_Log) return;
	if (a && n >= 16 && (a[0] | (a[1] << 8)) == PN_AF_INET)
		fprintf(Pn_Log, ",\"addr\":\"%u.%u.%u.%u:%u\"", a[4], a[5], a[6], a[7], (a[2] << 8) | a[3]);
	else if (a && n >= 2) fprintf(Pn_Log, ",\"family\":%u,\"len\":%d", a[0] | (a[1] << 8), n);
	else fputs(",\"addr\":null", Pn_Log);
}

/* ---- import slots ---- */

/* the import slot of NAME (or of ORDINAL, when the module imports it by number) from DLL in MODULE's ordinary or
   delay-load import table, or NULL */
typedef struct {
	DWORD Attributes, DllName, Module, IAT, INT_, BoundIAT, UnloadIAT, TimeStamp;
} PnDelay;

static void **Pn_Thunks(unsigned char *base, DWORD rebase, DWORD names_rva, DWORD funcs_rva, const char *name,
	WORD ordinal)
{
	IMAGE_THUNK_DATA *names = (IMAGE_THUNK_DATA *)(base + names_rva - rebase);
	IMAGE_THUNK_DATA *funcs = (IMAGE_THUNK_DATA *)(base + funcs_rva - rebase);
	for (; names->u1.AddressOfData; names++, funcs++) {
		if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) {
			if (ordinal && (WORD)(names->u1.Ordinal & 0xFFFF) == ordinal) return (void **)&funcs->u1.Function;
			continue;
		}
		if (strcmp((const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names->u1.AddressOfData - rebase))->Name,
			name) == 0)
			return (void **)&funcs->u1.Function;
	}
	return NULL;
}

static void **Pn_Import_Slot(HMODULE module, const char *dll, const char *name, WORD ordinal)
{
	unsigned char *base = (unsigned char *)module;
	IMAGE_NT_HEADERS *nt;
	IMAGE_DATA_DIRECTORY *dir;
	void **slot;
	if (!base) return NULL;
	nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	dir = &nt->OptionalHeader.DataDirectory[13];		/* IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT */
	if (dir->VirtualAddress) {
		PnDelay *d;
		for (d = (PnDelay *)(base + dir->VirtualAddress); d->DllName; d++) {
			DWORD rebase = (d->Attributes & 1) ? 0 : nt->OptionalHeader.ImageBase;	/* old form: addresses */
			if (stricmp((const char *)(base + d->DllName - rebase), dll) != 0 || !d->INT_) continue;
			if ((slot = Pn_Thunks(base, rebase, d->INT_, d->IAT, name, ordinal)) != NULL) return slot;
		}
	}
	dir = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
	if (dir->VirtualAddress) {
		IMAGE_IMPORT_DESCRIPTOR *imp;
		for (imp = (IMAGE_IMPORT_DESCRIPTOR *)(base + dir->VirtualAddress); imp->Name; imp++) {
			if (stricmp((const char *)(base + imp->Name), dll) != 0 || !imp->OriginalFirstThunk) continue;
			if ((slot = Pn_Thunks(base, 0, imp->OriginalFirstThunk, imp->FirstThunk, name, ordinal)) != NULL)
				return slot;
		}
	}
	return NULL;
}

/* MODULE's import of NAME from DLL pointed at HOOK, REAL the function it called (resolved from REAL_FROM when given,
   for a delay-load slot not yet bound); 1 if the slot is ours */
static int Pn_Hook(HMODULE module, const char *dll, const char *name, WORD ordinal, HMODULE real_from, void **real,
	void *hook)
{
	void **slot = Pn_Import_Slot(module, dll, name, ordinal);
	void *was;
	if (!slot) return 0;
	if (*slot == hook) return *real != NULL;
	was = real_from ? (void *)GetProcAddress(real_from, name) : *slot;
	if (!was) return 0;
	*real = was;
	Patch(slot, hook);
	return 1;
}

/* ---- the guard: WinINet's name lookups and connections ---- */

typedef int (WINAPI *PnGetaddrinfoType)(const char *, const char *, const void *, void **);
typedef int (WINAPI *PnGetAddrInfoExWType)(const WCHAR *, const WCHAR *, DWORD, GUID *, const void *, void **,
	void *, OVERLAPPED *, void *, HANDLE *);
typedef int (WINAPI *PnConnectType)(SOCKET, const struct sockaddr *, int);
typedef int (WINAPI *PnWSAIoctlType)(SOCKET, DWORD, void *, DWORD, void *, DWORD, DWORD *, OVERLAPPED *, void *);
typedef BOOL (PASCAL *PnConnectExType)(SOCKET, const struct sockaddr *, int, void *, DWORD, DWORD *, OVERLAPPED *);
static PnGetaddrinfoType Pn_Real_getaddrinfo;
static PnGetAddrInfoExWType Pn_Real_GetAddrInfoExW;
static PnConnectType Pn_Real_connect;
static PnWSAIoctlType Pn_Real_WSAIoctl;
static PnConnectExType Pn_Real_ConnectEx;

static int WINAPI Pn_getaddrinfo(const char *node, const char *service, const void *hints, void **res)
{
	if (!Pn_Loopback_Name(node)) {
		Pn_Begin("refused");
		Pn_Str("api", "getaddrinfo");
		Pn_Str("name", node);
		Pn_End();
		if (res) *res = NULL;
		return WSAHOST_NOT_FOUND;
	}
	return Pn_Real_getaddrinfo(node, service, hints, res);
}

static int WINAPI Pn_GetAddrInfoExW(const WCHAR *name, const WCHAR *service, DWORD ns, GUID *nsid, const void *hints,
	void **res, void *timeout, OVERLAPPED *ov, void *done, HANDLE *handle)
{
	if (!Pn_Loopback_NameW((const unsigned short *)name)) {
		Pn_Begin("refused");
		Pn_Str("api", "GetAddrInfoExW");
		Pn_StrW("name", name);
		Pn_End();
		if (res) *res = NULL;
		if (handle) *handle = NULL;
		return WSAHOST_NOT_FOUND;
	}
	return Pn_Real_GetAddrInfoExW(name, service, ns, nsid, hints, res, timeout, ov, done, handle);
}

static int WINAPI Pn_connect(SOCKET s, const struct sockaddr *a, int n)
{
	if (!Pn_Loopback_Addr((const unsigned char *)a, n)) {
		Pn_Begin("refused");
		Pn_Str("api", "connect");
		Pn_Addr((const unsigned char *)a, n);
		Pn_End();
		SetLastError(WSAEACCES);		/* WSASetLastError is SetLastError */
		return SOCKET_ERROR;
	}
	return Pn_Real_connect(s, a, n);
}

static BOOL PASCAL Pn_ConnectEx(SOCKET s, const struct sockaddr *a, int n, void *send, DWORD send_len, DWORD *sent,
	OVERLAPPED *ov)
{
	if (!Pn_Loopback_Addr((const unsigned char *)a, n)) {
		Pn_Begin("refused");
		Pn_Str("api", "ConnectEx");
		Pn_Addr((const unsigned char *)a, n);
		Pn_End();
		SetLastError(WSAEACCES);
		return FALSE;
	}
	return Pn_Real_ConnectEx(s, a, n, send, send_len, sent, ov);
}

/* ConnectEx comes from WSAIoctl: the pointer handed back is ours; a second, different provider's ConnectEx is refused
   (one real one is kept) */
static int WINAPI Pn_WSAIoctl(SOCKET s, DWORD code, void *in, DWORD in_len, void *out, DWORD out_len, DWORD *got,
	OVERLAPPED *ov, void *done)
{
	int r = Pn_Real_WSAIoctl(s, code, in, in_len, out, out_len, got, ov, done);
	if (r == 0 && code == PN_SIO_GET_EXTENSION_FUNCTION_POINTER && in && in_len >= sizeof(GUID)
		&& memcmp(in, &Pn_WSAID_ConnectEx, sizeof(GUID)) == 0 && out && out_len >= sizeof(void *)) {
		void *fn = *(void **)out;
		int ok;
		EnterCriticalSection(&Pn_Hook_Lock);
		if (!Pn_Real_ConnectEx && fn != (void *)Pn_ConnectEx) Pn_Real_ConnectEx = (PnConnectExType)fn;
		ok = fn == (void *)Pn_Real_ConnectEx || fn == (void *)Pn_ConnectEx;
		LeaveCriticalSection(&Pn_Hook_Lock);
		if (ok) *(void **)out = (void *)Pn_ConnectEx;
		else {
			*(void **)out = NULL;
			Pn_Begin("refused");
			Pn_Str("api", "WSAIoctl");
			Pn_Str("why", "a second ConnectEx");
			Pn_End();
			SetLastError(WSAEOPNOTSUPP);
			return SOCKET_ERROR;
		}
	}
	return r;
}

/* LOAD 0 (DllMain): only modules already loaded; 1: load them. Under Pn_Hook_Lock when LOAD is 1. */
static void Pn_Guard_Init(int load)
{
	HMODULE wininet = GetModuleHandleA("wininet.dll"), ws2 = GetModuleHandleA("ws2_32.dll");
	int a, b, c, d;
	if (Pn_Guard) return;
	if (load && !wininet) wininet = LoadLibraryA("wininet.dll");
	if (load && !ws2) ws2 = LoadLibraryA("ws2_32.dll");
	if (!wininet || !ws2) {
		Pn_Begin("guard");
		Pn_Str("deferred", !load ? "wininet.dll or ws2_32.dll not loaded yet: set before the engine is made" : NULL);
		Pn_Int("ok", 0);
		Pn_End();
		return;
	}
	a = Pn_Hook(wininet, "ws2_32.dll", "getaddrinfo", 0, ws2, (void **)&Pn_Real_getaddrinfo, (void *)Pn_getaddrinfo);
	b = Pn_Hook(wininet, "ws2_32.dll", "GetAddrInfoExW", 0, ws2, (void **)&Pn_Real_GetAddrInfoExW,
		(void *)Pn_GetAddrInfoExW);
	c = Pn_Hook(wininet, "ws2_32.dll", "connect", 4, ws2, (void **)&Pn_Real_connect, (void *)Pn_connect);
	d = Pn_Hook(wininet, "ws2_32.dll", "WSAIoctl", 0, ws2, (void **)&Pn_Real_WSAIoctl, (void *)Pn_WSAIoctl);
	Pn_Guard = a && b && c && d;
	Pn_Begin("guard");
	Pn_Int("getaddrinfo", a);
	Pn_Int("GetAddrInfoExW", b);
	Pn_Int("connect", c);
	Pn_Int("WSAIoctl", d);
	Pn_Int("ok", Pn_Guard);
	Pn_End();
}

/* ---- the proxy: urlmon's session (the WebBrowser control) and BrowserEngine.dll's own WinINet ---- */

typedef HRESULT (WINAPI *PnUrlMkSetSessionOptionType)(DWORD, LPVOID, DWORD, DWORD);

static int Pn_Session_Proxy(void)
{
	HMODULE urlmon;
	PnUrlMkSetSessionOptionType set;
	INTERNET_PROXY_INFO info;
	HRESULT hr = E_FAIL;
	if (Pn_Session) return Pn_Session > 0;
	urlmon = LoadLibraryA("urlmon.dll");
	set = urlmon ? (PnUrlMkSetSessionOptionType)GetProcAddress(urlmon, "UrlMkSetSessionOption") : NULL;
	if (set) {
		info.dwAccessType = INTERNET_OPEN_TYPE_PROXY;
		info.lpszProxy = (LPCTSTR)Pn_Proxy;
		info.lpszProxyBypass = (LPCTSTR)PN_BYPASS;
		hr = set(INTERNET_OPTION_PROXY, &info, sizeof(info), 0);
	}
	Pn_Session = SUCCEEDED(hr) ? 1 : -1;
	Pn_Begin("proxy");
	Pn_Str("proxy", Pn_Proxy);
	Pn_Hex("hr", (unsigned long)hr);
	Pn_Int("ok", Pn_Session > 0);
	Pn_End();
	return Pn_Session > 0;
}

typedef HINTERNET (WINAPI *PnInternetOpenAType)(LPCSTR, DWORD, LPCSTR, LPCSTR, DWORD);
typedef HINTERNET (WINAPI *PnHttpOpenRequestAType)(HINTERNET, LPCSTR, LPCSTR, LPCSTR, LPCSTR, LPCSTR *, DWORD, DWORD);
typedef BOOL (WINAPI *PnHttpSendRequestAType)(HINTERNET, LPCSTR, DWORD, LPVOID, DWORD);
typedef HINTERNET (WINAPI *PnInternetConnectAType)(HINTERNET, LPCSTR, INTERNET_PORT, LPCSTR, LPCSTR, DWORD, DWORD, DWORD);
static PnInternetOpenAType Pn_Real_InternetOpenA;
static PnHttpOpenRequestAType Pn_Real_HttpOpenRequestA;
static PnHttpSendRequestAType Pn_Real_HttpSendRequestA;
static PnInternetConnectAType Pn_Real_InternetConnectA;

static HINTERNET WINAPI Pn_InternetOpenA(LPCSTR agent, DWORD access, LPCSTR proxy, LPCSTR bypass, DWORD flags)
{
	/* the hook is in place only with a valid proxy (Pn_CoCreateInstance): always proxied */
	HINTERNET h = Pn_Real_InternetOpenA(agent, INTERNET_OPEN_TYPE_PROXY, Pn_Proxy, PN_BYPASS, flags);
	Pn_Begin("engine_wininet");
	Pn_Str("api", "InternetOpenA");
	Pn_Str("agent", agent);
	Pn_Int("access", (long)access);
	Pn_Int("proxied", 1);
	Pn_End();
	return h;
}

static HINTERNET WINAPI Pn_InternetConnectA(HINTERNET session, LPCSTR server, INTERNET_PORT port, LPCSTR user,
	LPCSTR password, DWORD service, DWORD flags, DWORD context)
{
	Pn_Begin("engine_wininet");
	Pn_Str("api", "InternetConnectA");
	Pn_Str("server", server);
	Pn_Int("port", port);
	Pn_End();
	return Pn_Real_InternetConnectA(session, server, port, user, password, service, flags, context);
}

static HINTERNET WINAPI Pn_HttpOpenRequestA(HINTERNET connect, LPCSTR verb, LPCSTR object, LPCSTR version,
	LPCSTR referrer, LPCSTR *accept, DWORD flags, DWORD context)
{
	Pn_Begin("engine_wininet");
	Pn_Str("api", "HttpOpenRequestA");
	Pn_Str("verb", verb);
	Pn_Str("object", object);
	Pn_Str("referrer", referrer);
	Pn_Hex("flags", flags);
	Pn_End();
	return Pn_Real_HttpOpenRequestA(connect, verb, object, version, referrer, accept, flags, context);
}

static BOOL WINAPI Pn_HttpSendRequestA(HINTERNET request, LPCSTR headers, DWORD headers_len, LPVOID body, DWORD body_len)
{
	Pn_Begin("engine_wininet");
	Pn_Str("api", "HttpSendRequestA");
	if (Pn_Log) {
		fputs(",\"headers\":", Pn_Log);
		if (headers) Pn_Json_A(headers, headers_len == (DWORD)-1 ? (unsigned)strlen(headers) : (unsigned)headers_len);
		else fputs("null", Pn_Log);
		fputs(",\"body\":", Pn_Log);
		if (body) Pn_Json_A((const char *)body, (unsigned)body_len);
		else fputs("null", Pn_Log);
	}
	Pn_End();
	return Pn_Real_HttpSendRequestA(request, headers, headers_len, body, body_len);
}

/* the engine module's WinINet imports, once a module (a module loaded again is hooked again); NULL when its
   InternetOpenA is ours, else why not. Under Pn_Hook_Lock. */
static HMODULE Pn_Engine_Mod = NULL;
static int Pn_Engine_Net_Ok = 0;

static const char *Pn_Engine_Imports(HMODULE engine)
{
	int open;
	void **slot;
	if (!engine) return "the engine's module was not found";
	slot = Pn_Import_Slot(engine, "wininet.dll", "InternetOpenA", 0);
	if (engine == Pn_Engine_Mod && Pn_Engine_Net_Ok && slot && *slot == (void *)Pn_InternetOpenA) return NULL;
	Pn_Engine_Mod = engine;
	open = Pn_Hook(engine, "wininet.dll", "InternetOpenA", 0, NULL, (void **)&Pn_Real_InternetOpenA,
		(void *)Pn_InternetOpenA);
	Pn_Hook(engine, "wininet.dll", "InternetConnectA", 0, NULL, (void **)&Pn_Real_InternetConnectA,
		(void *)Pn_InternetConnectA);
	Pn_Hook(engine, "wininet.dll", "HttpOpenRequestA", 0, NULL, (void **)&Pn_Real_HttpOpenRequestA,
		(void *)Pn_HttpOpenRequestA);
	Pn_Hook(engine, "wininet.dll", "HttpSendRequestA", 0, NULL, (void **)&Pn_Real_HttpSendRequestA,
		(void *)Pn_HttpSendRequestA);
	Pn_Engine_Net_Ok = open;
	Pn_Begin("engine_imports");
	Pn_Hex("module", (unsigned long)engine);
	Pn_Int("InternetOpenA", open);
	Pn_Int("HttpSendRequestA", Pn_Real_HttpSendRequestA != NULL);
	Pn_End();
	return open ? NULL : "the engine's InternetOpenA import could not be hooked";
}

/* ---- the game's IDispatch (gameinterface): the bridge a page calls ---- */

typedef HRESULT (STDMETHODCALLTYPE *PnGetIDsOfNamesType)(void *, REFIID, LPOLESTR *, UINT, LCID, DISPID *);
typedef HRESULT (STDMETHODCALLTYPE *PnInvokeType)(void *, DISPID, REFIID, LCID, WORD, DISPPARAMS *, VARIANT *,
	EXCEPINFO *, UINT *);
static void **Pn_Game_Vt = NULL;
static PnGetIDsOfNamesType Pn_Real_Game_GetIDsOfNames;
static PnInvokeType Pn_Real_Game_Invoke;

static HRESULT STDMETHODCALLTYPE Pn_Game_GetIDsOfNames(void *self, REFIID riid, LPOLESTR *names, UINT count, LCID lcid,
	DISPID *ids)
{
	HRESULT hr = Pn_Real_Game_GetIDsOfNames(self, riid, names, count, lcid, ids);
	UINT i;
	Pn_Begin("bridge_names");
	if (Pn_Log) {
		fputs(",\"names\":[", Pn_Log);
		for (i = 0; i < count; i++) {
			if (i) fputc(',', Pn_Log);
			if (names && names[i]) Pn_Json_W(names[i], (unsigned)lstrlenW(names[i]));
			else fputs("null", Pn_Log);
		}
		fputs("],\"ids\":[", Pn_Log);
		for (i = 0; i < count; i++) fprintf(Pn_Log, "%s%ld", i ? "," : "", SUCCEEDED(hr) && ids ? (long)ids[i] : -1L);
		fputc(']', Pn_Log);
	}
	Pn_Hex("hr", (unsigned long)hr);
	Pn_End();
	return hr;
}

static HRESULT STDMETHODCALLTYPE Pn_Game_Invoke(void *self, DISPID id, REFIID riid, LCID lcid, WORD flags,
	DISPPARAMS *params, VARIANT *result, EXCEPINFO *excep, UINT *argerr)
{
	HRESULT hr = Pn_Real_Game_Invoke(self, id, riid, lcid, flags, params, result, excep, argerr);
	UINT i;
	Pn_Begin("bridge_invoke");
	Pn_Int("dispid", (long)id);
	Pn_Int("flags", flags);
	if (Pn_Log) {
		fputs(",\"args\":[", Pn_Log);
		/* DISPPARAMS holds the arguments last first: written in call order */
		for (i = 0; params && params->rgvarg && i < params->cArgs; i++) {
			if (i) fputc(',', Pn_Log);
			Pn_Variant(&params->rgvarg[params->cArgs - 1 - i]);
		}
		fputs("],\"result\":", Pn_Log);
		Pn_Variant(SUCCEEDED(hr) ? result : NULL);
	}
	Pn_Hex("hr", (unsigned long)hr);
	Pn_End();
	return hr;
}

static void Pn_Game_Hook(IDispatch *game)
{
	void **vt;
	if (!game) return;
	EnterCriticalSection(&Pn_Hook_Lock);
	vt = *(void ***)game;
	if (vt == Pn_Game_Vt && vt[5] == (void *)Pn_Game_GetIDsOfNames) goto out;
	if (Pn_Game_Vt && vt != Pn_Game_Vt) {		/* another table: logged, not hooked (one game interface is expected) */
		Pn_Begin("bridge_other_vtable");
		Pn_Hex("vtable", (unsigned long)vt);
		Pn_End();
		goto out;
	}
	if (!Pn_Game_Vt) {
		Pn_Real_Game_GetIDsOfNames = (PnGetIDsOfNamesType)vt[5];
		Pn_Real_Game_Invoke = (PnInvokeType)vt[6];
	}
	Pn_Game_Vt = vt;
	Patch(&vt[5], (void *)Pn_Game_GetIDsOfNames);
	Patch(&vt[6], (void *)Pn_Game_Invoke);
out:
	LeaveCriticalSection(&Pn_Hook_Lock);
}

/* ---- IFEBrowserEngine2 ---- */

typedef HRESULT (STDMETHODCALLTYPE *PnInitializeType)(void *, long *);
typedef HRESULT (STDMETHODCALLTYPE *PnCreateBrowserType)(void *, BSTR, BSTR, long, int, int, int, int, long, IDispatch *, BSTR);
typedef HRESULT (STDMETHODCALLTYPE *PnNameType)(void *, BSTR);
typedef HRESULT (STDMETHODCALLTYPE *PnNameUrlType)(void *, BSTR, BSTR);
typedef HRESULT (STDMETHODCALLTYPE *PnNameLongType)(void *, BSTR, long);
static void **Pn_Engine_Vt = NULL;
static PnInitializeType Pn_Real_Initialize;
static PnCreateBrowserType Pn_Real_CreateBrowser;
static PnNameType Pn_Real_DestroyBrowser;
static PnNameUrlType Pn_Real_Navigate;
static PnNameLongType Pn_Real_SetUpdateRate;
static PnNameType Pn_Real_Put[4];		/* slots 19, 21, 23, 25 */
static const char *Pn_Put_Names[4] = { "BadPageURL", "LoadingPageURL", "MouseFileName", "MouseBusyFileName" };

static HRESULT STDMETHODCALLTYPE Pn_Initialize(void *self, long *device)
{
	HRESULT hr = Pn_Real_Initialize(self, device);
	Pn_Begin("Initialize");
	Pn_Hex("hr", (unsigned long)hr);
	Pn_End();
	return hr;
}

static HRESULT STDMETHODCALLTYPE Pn_CreateBrowser(void *self, BSTR name, BSTR url, long parent, int x, int y, int w,
	int h, long options, IDispatch *game, BSTR query)
{
	HRESULT hr;
	Pn_Game_Hook(game);
	Pn_Begin("CreateBrowser");
	Pn_Bstr("name", name);
	Pn_Bstr("url", url);
	Pn_Int("parent_is_window", parent && IsWindow((HWND)parent));
	Pn_Int("x", x);
	Pn_Int("y", y);
	Pn_Int("w", w);
	Pn_Int("h", h);
	Pn_Hex("options", (unsigned long)options);
	Pn_Int("gameinterface", game != NULL);
	Pn_Bstr("querydata", query);
	Pn_End();
	hr = Pn_Real_CreateBrowser(self, name, url, parent, x, y, w, h, options, game, query);
	Pn_Begin("CreateBrowser_done");
	Pn_Bstr("name", name);
	Pn_Hex("hr", (unsigned long)hr);
	Pn_End();
	return hr;
}

static HRESULT STDMETHODCALLTYPE Pn_DestroyBrowser(void *self, BSTR name)
{
	Pn_Begin("DestroyBrowser");
	Pn_Bstr("name", name);
	Pn_End();
	return Pn_Real_DestroyBrowser(self, name);
}

static HRESULT STDMETHODCALLTYPE Pn_Navigate(void *self, BSTR name, BSTR url)
{
	Pn_Begin("Navigate");
	Pn_Bstr("name", name);
	Pn_Bstr("url", url);
	Pn_End();
	return Pn_Real_Navigate(self, name, url);
}

static HRESULT STDMETHODCALLTYPE Pn_SetUpdateRate(void *self, BSTR name, long rate)
{
	Pn_Begin("SetUpdateRate");
	Pn_Bstr("name", name);
	Pn_Int("rate", rate);
	Pn_End();
	return Pn_Real_SetUpdateRate(self, name, rate);
}

static HRESULT Pn_Put(int i, void *self, BSTR v)
{
	Pn_Begin("put");
	Pn_Str("property", Pn_Put_Names[i]);
	Pn_Bstr("value", v);
	Pn_End();
	return Pn_Real_Put[i](self, v);
}
static HRESULT STDMETHODCALLTYPE Pn_Put0(void *self, BSTR v) { return Pn_Put(0, self, v); }
static HRESULT STDMETHODCALLTYPE Pn_Put1(void *self, BSTR v) { return Pn_Put(1, self, v); }
static HRESULT STDMETHODCALLTYPE Pn_Put2(void *self, BSTR v) { return Pn_Put(2, self, v); }
static HRESULT STDMETHODCALLTYPE Pn_Put3(void *self, BSTR v) { return Pn_Put(3, self, v); }

/* the engine object's IFEBrowserEngine2 vtable hooked (one table: a second is refused) and its module in *MODULE;
   NULL, else why not. Under Pn_Hook_Lock. */
static const char *Pn_Engine_Hook(IUnknown *object, HMODULE *module)
{
	IUnknown *engine = NULL;
	void **vt;
	void *puts_[4];
	MEMORY_BASIC_INFORMATION mbi;
	int i;
	puts_[0] = (void *)Pn_Put0, puts_[1] = (void *)Pn_Put1, puts_[2] = (void *)Pn_Put2, puts_[3] = (void *)Pn_Put3;
	*module = NULL;
	if (FAILED(object->lpVtbl->QueryInterface(object, &Pn_IID_Engine, (void **)&engine)) || !engine)
		return "the object has no IFEBrowserEngine2";
	vt = *(void ***)engine;
	if (Pn_Engine_Vt && vt != Pn_Engine_Vt) {
		engine->lpVtbl->Release(engine);
		return "a second IFEBrowserEngine2 vtable";
	}
	if (!Pn_Engine_Vt) {
		Pn_Real_Initialize = (PnInitializeType)vt[7];
		Pn_Real_CreateBrowser = (PnCreateBrowserType)vt[9];
		Pn_Real_DestroyBrowser = (PnNameType)vt[10];
		Pn_Real_Navigate = (PnNameUrlType)vt[11];
		Pn_Real_SetUpdateRate = (PnNameLongType)vt[17];
		for (i = 0; i < 4; i++) Pn_Real_Put[i] = (PnNameType)vt[19 + 2 * i];
		Pn_Engine_Vt = vt;
	}
	if (vt[9] != (void *)Pn_CreateBrowser) {	/* first time, or the module loaded again at the same address */
		Patch(&vt[7], (void *)Pn_Initialize);
		Patch(&vt[9], (void *)Pn_CreateBrowser);
		Patch(&vt[10], (void *)Pn_DestroyBrowser);
		Patch(&vt[11], (void *)Pn_Navigate);
		Patch(&vt[17], (void *)Pn_SetUpdateRate);
		for (i = 0; i < 4; i++) Patch(&vt[19 + 2 * i], puts_[i]);
	}
	if (VirtualQuery(vt, &mbi, sizeof(mbi)) == sizeof(mbi)) *module = (HMODULE)mbi.AllocationBase;
	if (!*module) *module = GetModuleHandleA("BrowserEngine.dll");
	engine->lpVtbl->Release(engine);
	Pn_Begin("engine_hook");
	Pn_Int("ok", 1);
	Pn_End();
	return NULL;
}

/* ---- client.exe's CoCreateInstance ---- */

typedef HRESULT (WINAPI *PnCoCreateInstanceType)(REFCLSID, LPUNKNOWN, DWORD, REFIID, LPVOID *);
static PnCoCreateInstanceType Pn_Real_CoCreateInstance;

static HRESULT Pn_Refuse(const char *why, LPVOID *out)
{
	Pn_Begin("refused");
	Pn_Str("api", "CoCreateInstance");
	Pn_Str("why", why);
	Pn_End();
	if (out) *out = NULL;
	return REGDB_E_CLASSNOTREG;
}

static HRESULT WINAPI Pn_CoCreateInstance(REFCLSID clsid, LPUNKNOWN outer, DWORD context, REFIID iid, LPVOID *out)
{
	HRESULT hr;
	const char *why = NULL;
	HMODULE module = NULL;
	if (!clsid || memcmp(clsid, &Pn_CLSID_Engine, sizeof(GUID)) != 0)
		return Pn_Real_CoCreateInstance(clsid, outer, context, iid, out);
	EnterCriticalSection(&Pn_Hook_Lock);
	if (!Pn_Proxy_Ok)
		why = Pn_Want_Proxy ? "D3D8SHOT_PANELPROXY is not 127.A.B.C:PORT (or does not fit)"
			: "D3D8SHOT_PANELLOG without D3D8SHOT_PANELPROXY";
	if (!why) {
		Pn_Guard_Init(1);
		if (!Pn_Guard) why = "the WinINet guard is not in place";
	}
	if (!why && !Pn_Session_Proxy()) why = "urlmon's session proxy was not set";
	if (why) {
		LeaveCriticalSection(&Pn_Hook_Lock);
		return Pn_Refuse(why, out);
	}
	hr = Pn_Real_CoCreateInstance(clsid, outer, context, iid, out);
	Pn_Begin("CoCreateInstance");
	Pn_Str("class", "FEBrowserEngine2");
	Pn_Hex("hr", (unsigned long)hr);
	Pn_End();
	if (SUCCEEDED(hr) && out && *out) {
		why = Pn_Engine_Hook((IUnknown *)*out, &module);
		if (!why) why = Pn_Engine_Imports(module);
		if (why) {
			((IUnknown *)*out)->lpVtbl->Release((IUnknown *)*out);
			LeaveCriticalSection(&Pn_Hook_Lock);
			return Pn_Refuse(why, out);
		}
	}
	LeaveCriticalSection(&Pn_Hook_Lock);
	return hr;
}

/* VALUE of NAME when it fits in BUF (1), present but empty or too long (0, BUF empty), or absent (-1) */
static int Pn_Env(const char *name, char *buf, DWORD size)
{
	DWORD n;
	SetLastError(0);
	n = GetEnvironmentVariableA(name, buf, size);
	if (n > 0 && n < size) return 1;
	buf[0] = 0;
	if (n == 0 && GetLastError() == ERROR_ENVVAR_NOT_FOUND) return -1;
	return 0;
}

static void Panel_Init(void)
{
	char path[MAX_PATH], v[8];
	HMODULE exe = GetModuleHandleA(NULL);
	int proxy = Pn_Env("D3D8SHOT_PANELPROXY", Pn_Proxy, sizeof(Pn_Proxy));
	int log = Pn_Env("D3D8SHOT_PANELLOG", v, sizeof(v));
	Pn_Want_Proxy = proxy >= 0;
	Pn_Active = Pn_Want_Proxy || log >= 0;
	if (!Pn_Active) return;
	Pn_Proxy_Ok = proxy > 0 && Pn_Proxy_Valid(Pn_Proxy);
	InitializeCriticalSection(&Pn_Lock);
	InitializeCriticalSection(&Pn_Hook_Lock);
	if (Pn_Env("D3D8SHOT_DIR", path, sizeof(path) - 16) <= 0) {
		DWORD n = GetCurrentDirectoryA(sizeof(path) - 16, path);
		if (n == 0 || n >= sizeof(path) - 16) path[0] = 0;
	}
	if (path[0]) {
		strcat(path, "\\panels.jsonl");
		Pn_Log = fopen(path, "w");
	}
	Pn_Begin("start");
	Pn_Str("proxy", Pn_Proxy_Ok ? Pn_Proxy : NULL);
	Pn_Int("proxy_present", Pn_Want_Proxy);
	Pn_Int("proxy_valid", Pn_Proxy_Ok);
	Pn_End();
	if (Pn_Proxy_Ok) Pn_Guard_Init(0);
	if (!Dn_Slot(exe, "ole32.dll", "CoCreateInstance")) {
		Pn_Begin("start_failed");
		Pn_Str("why", "the program has no ole32!CoCreateInstance import");
		Pn_End();
		return;
	}
	Dn_Hook(exe, "client", "ole32.dll", "CoCreateInstance", (void **)&Pn_Real_CoCreateInstance, (void *)Pn_CoCreateInstance);
}
