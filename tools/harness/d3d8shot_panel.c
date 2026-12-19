// Earth & Beyond client (reconstruction)
/*
** d3d8shot_panel.c: the web panel capture (test-plan C17, minimal: WB-03), included at the end of d3d8shot.c (one
** translation unit) and started by Panel_Init() at DLL_PROCESS_ATTACH. Off unless D3D8SHOT_PANELPROXY or
** D3D8SHOT_PANELLOG is set; nothing changes for a run without them.
**
** Retail's in-game browser is BrowserEngine.dll, an ATL COM server (FEBrowserEngine2, CLSID
** {2B2CC8B0-2DC0-48c6-B6FD-C07820A6477E}) that hosts the system's WebBrowser control (urlmon / WinINet). The class
** is registered to the install's DLL (HKLM, InprocServer32), so a proxy DLL beside the exe would never load. client.exe
** makes it with its own ole32!CoCreateInstance import, which is hooked here; the engine's IFEBrowserEngine2
** ({EE883B17-0778-4B18-A12B-E44C0D298412}, its typelib) is then logged by patching its vtable in memory:
**   7 Initialize(long d3d_device)        9 CreateBrowser(BSTR name, BSTR url, long parentwindow, int x, int y,
**   10 DestroyBrowser(BSTR name)            int w, int h, long option_bitmask, IDispatch *gameinterface,
**   11 Navigate(BSTR name, BSTR url)        BSTR querydata)
**   17 SetUpdateRate(BSTR name, long)    19 / 21 / 23 / 25 put_BadPageURL / LoadingPageURL / MouseFileName /
**                                           MouseBusyFileName(BSTR)
** and the game's own IDispatch handed to CreateBrowser (gameinterface: the page's bridge into the game) by patching
** its GetIDsOfNames and Invoke slots: each name a page asks for, each call with its arguments and result.
**
** D3D8SHOT_PANELPROXY=127.0.0.1:PORT points every request the panels make at a local listener (tools/harness/
** panelhost.py), per process, and fails closed:
**   - at Panel_Init: WinINet's own name lookups (wininet.dll's delay imports of ws2_32 getaddrinfo and
**     GetAddrInfoExW) are refused for any name but a numeric 127.x address or 'localhost', and logged, so no request
**     of this process through WinINet reaches a host on the network by name. A slot that cannot be patched: the
**     engine is refused (below).
**   - before the engine is made: urlmon's session proxy for this process only (UrlMkSetSessionOption
**     INTERNET_OPTION_PROXY; never the user's or the machine's settings). It is every WinINet session's in the
**     process (authlogin.dll's too), so loopback (127.*, localhost) bypasses it: the test server's or antprox's
**     account login stays direct. If it fails, or the guard is not in place, CoCreateInstance answers
**     REGDB_E_CLASSNOTREG: no panel opens.
**   - BrowserEngine.dll's own WinINet (its RequestURL / Post_MultiPart_Form, page-driven) opens its sessions through
**     the same proxy (its InternetOpenA import), and its HttpOpenRequestA / HttpSendRequestA calls are logged.
**
** The log: <D3D8SHOT_DIR>\panels.jsonl, one JSON object a line, "ev" its kind, "f" the frame being drawn. Strings
** are the BSTRs verbatim (non-ASCII and control characters as \uXXXX), with their lengths in characters.
**
** C89 for VC6.
*/

/* loopback goes direct: the session proxy is the process's whole WinINet, so the test server's (or antprox's) account
   login and touchsession, on 127.x, must not reach the listener; a panel's host is never loopback */
#define PN_BYPASS "127.*;localhost"

static FILE *Pn_Log = NULL;
static CRITICAL_SECTION Pn_Lock;
static char Pn_Proxy[64];
static int Pn_Guard = 0;			/* both WinINet lookup slots patched */
static int Pn_Session = 0;			/* urlmon's session proxy: 0 not tried, 1 set, -1 failed */

static const GUID Pn_CLSID_Engine = { 0x2B2CC8B0, 0x2DC0, 0x48C6, { 0xB6, 0xFD, 0xC0, 0x78, 0x20, 0xA6, 0x47, 0x7E } };
static const GUID Pn_IID_Engine = { 0xEE883B17, 0x0778, 0x4B18, { 0xA1, 0x2B, 0xE4, 0x4C, 0x0D, 0x29, 0x84, 0x12 } };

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
static void Pn_Json_W(const WCHAR *s, int n)
{
	int i;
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

static void Pn_Json_A(const char *s, int n)
{
	int i;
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
	Pn_Json_W(s, (int)Pn_Len(s));
	fprintf(Pn_Log, ",\"%s_len\":%u", key, Pn_Len(s));
}

static void Pn_Str(const char *key, const char *s)
{
	if (!Pn_Log) return;
	fprintf(Pn_Log, ",\"%s\":", key);
	if (!s) fputs("null", Pn_Log);
	else Pn_Json_A(s, (int)strlen(s));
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
		if (v->bstrVal) Pn_Json_W(v->bstrVal, (int)Pn_Len(v->bstrVal));
		else fputs("null", Pn_Log);
	} else if (vt == VT_I4 || vt == VT_INT) fprintf(Pn_Log, ",\"v\":%ld", (long)v->lVal);
	else if (vt == VT_UI4 || vt == VT_UINT) fprintf(Pn_Log, ",\"v\":%lu", (unsigned long)v->ulVal);
	else if (vt == VT_I2) fprintf(Pn_Log, ",\"v\":%d", (int)v->iVal);
	else if (vt == VT_BOOL) fprintf(Pn_Log, ",\"v\":%d", v->boolVal ? 1 : 0);
	fputc('}', Pn_Log);
}

/* ---- the fail-closed guard: WinINet's name lookups ---- */

typedef int (WINAPI *PnGetaddrinfoType)(const char *, const char *, const void *, void **);
typedef int (WINAPI *PnGetAddrInfoExWType)(const WCHAR *, const WCHAR *, DWORD, GUID *, const void *, void **,
	void *, OVERLAPPED *, void *, HANDLE *);
static PnGetaddrinfoType Pn_Real_getaddrinfo;
static PnGetAddrInfoExWType Pn_Real_GetAddrInfoExW;

/* a name the guard lets through: 'localhost' or a dotted number starting 127. */
static int Pn_Loopback_Name(const char *s)
{
	const char *p;
	if (!s) return 1;		/* no name: a numeric lookup of the service only */
	if (stricmp(s, "localhost") == 0) return 1;
	if (strncmp(s, "127.", 4) != 0) return 0;
	for (p = s; *p; p++) if (!((*p >= '0' && *p <= '9') || *p == '.')) return 0;
	return 1;
}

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
	char a[256];
	int n = 0;
	if (name) {
		n = WideCharToMultiByte(CP_ACP, 0, name, -1, a, sizeof(a), NULL, NULL);
		if (n <= 0) a[0] = 'x', a[1] = 0;	/* unconvertible: not a loopback name */
	}
	if (name && !Pn_Loopback_Name(a)) {
		Pn_Begin("refused");
		Pn_Str("api", "GetAddrInfoExW");
		Pn_Str("name", a);
		Pn_End();
		if (res) *res = NULL;
		return WSAHOST_NOT_FOUND;
	}
	return Pn_Real_GetAddrInfoExW(name, service, ns, nsid, hints, res, timeout, ov, done, handle);
}

/* NAME's slot in MODULE's delay-load import table for DLL (an ordinary import's slot when it has none), or NULL */
typedef struct {
	DWORD Attributes, DllName, Module, IAT, INT_, BoundIAT, UnloadIAT, TimeStamp;
} PnDelay;

static void **Pn_Delay_Slot(HMODULE module, const char *dll, const char *name)
{
	unsigned char *base = (unsigned char *)module;
	IMAGE_NT_HEADERS *nt;
	IMAGE_DATA_DIRECTORY *dir;
	PnDelay *d;
	if (!base) return NULL;
	nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
	dir = &nt->OptionalHeader.DataDirectory[13];		/* IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT */
	if (dir->VirtualAddress) {
		for (d = (PnDelay *)(base + dir->VirtualAddress); d->DllName; d++) {
			DWORD rebase = (d->Attributes & 1) ? 0 : nt->OptionalHeader.ImageBase;	/* old form: addresses */
			IMAGE_THUNK_DATA *names, *funcs;
			if (stricmp((const char *)(base + d->DllName - rebase), dll) != 0 || !d->INT_) continue;
			names = (IMAGE_THUNK_DATA *)(base + d->INT_ - rebase);
			funcs = (IMAGE_THUNK_DATA *)(base + d->IAT - rebase);
			for (; names->u1.AddressOfData; names++, funcs++) {
				if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
				if (strcmp((const char *)((IMAGE_IMPORT_BY_NAME *)(base + (DWORD)names->u1.AddressOfData - rebase))->Name,
					name) == 0)
					return (void **)&funcs->u1.Function;
			}
		}
	}
	return Dn_Slot(module, dll, name);
}

static int Pn_Guard_One(HMODULE wininet, HMODULE ws2, const char *name, void **real, void *hook)
{
	void **slot = Pn_Delay_Slot(wininet, "ws2_32.dll", name);
	if (!slot) slot = Pn_Delay_Slot(wininet, "WS2_32.dll", name);
	if (!slot) return 0;
	if (*slot == hook) return 1;
	*real = (void *)GetProcAddress(ws2, name);		/* the real one, whether the delay load has run or not */
	if (!*real) return 0;
	Patch(slot, hook);
	return 1;
}

static void Pn_Guard_Init(void)
{
	HMODULE wininet = GetModuleHandleA("wininet.dll"), ws2 = GetModuleHandleA("ws2_32.dll");
	int a, b;
	if (!wininet) wininet = LoadLibraryA("wininet.dll");		/* client.exe imports it: already loaded */
	if (!ws2) ws2 = LoadLibraryA("ws2_32.dll");
	a = Pn_Guard_One(wininet, ws2, "getaddrinfo", (void **)&Pn_Real_getaddrinfo, (void *)Pn_getaddrinfo);
	b = Pn_Guard_One(wininet, ws2, "GetAddrInfoExW", (void **)&Pn_Real_GetAddrInfoExW, (void *)Pn_GetAddrInfoExW);
	Pn_Guard = a && b;
	Pn_Begin("guard");
	Pn_Int("getaddrinfo", a);
	Pn_Int("GetAddrInfoExW", b);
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
	HINTERNET h;
	if (Pn_Proxy[0]) h = Pn_Real_InternetOpenA(agent, INTERNET_OPEN_TYPE_PROXY, Pn_Proxy, PN_BYPASS, flags);
	else h = Pn_Real_InternetOpenA(agent, access, proxy, bypass, flags);
	Pn_Begin("engine_wininet");
	Pn_Str("api", "InternetOpenA");
	Pn_Str("agent", agent);
	Pn_Int("access", (long)access);
	Pn_Int("proxied", Pn_Proxy[0] != 0);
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
		if (headers) Pn_Json_A(headers, headers_len == (DWORD)-1 ? (int)strlen(headers) : (int)headers_len);
		else fputs("null", Pn_Log);
		fputs(",\"body\":", Pn_Log);
		if (body) Pn_Json_A((const char *)body, (int)body_len);
		else fputs("null", Pn_Log);
	}
	Pn_End();
	return Pn_Real_HttpSendRequestA(request, headers, headers_len, body, body_len);
}

static void Pn_Engine_Imports(void)
{
	HMODULE engine = GetModuleHandleA("BrowserEngine.dll");
	static int done = 0;
	if (!engine || done) return;
	done = 1;
	Dn_Hook(engine, "BrowserEngine", "wininet.dll", "InternetOpenA", (void **)&Pn_Real_InternetOpenA, (void *)Pn_InternetOpenA);
	Dn_Hook(engine, "BrowserEngine", "wininet.dll", "InternetConnectA", (void **)&Pn_Real_InternetConnectA,
		(void *)Pn_InternetConnectA);
	Dn_Hook(engine, "BrowserEngine", "wininet.dll", "HttpOpenRequestA", (void **)&Pn_Real_HttpOpenRequestA,
		(void *)Pn_HttpOpenRequestA);
	Dn_Hook(engine, "BrowserEngine", "wininet.dll", "HttpSendRequestA", (void **)&Pn_Real_HttpSendRequestA,
		(void *)Pn_HttpSendRequestA);
	Pn_Begin("engine_imports");
	Pn_Int("InternetOpenA", Pn_Real_InternetOpenA != NULL);
	Pn_Int("HttpSendRequestA", Pn_Real_HttpSendRequestA != NULL);
	Pn_End();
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
			if (names && names[i]) Pn_Json_W(names[i], lstrlenW(names[i]));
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
		for (i = 0; params && i < params->cArgs; i++) {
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
	vt = *(void ***)game;
	if (vt == Pn_Game_Vt || vt[5] == (void *)Pn_Game_GetIDsOfNames) return;
	if (Pn_Game_Vt) {		/* another table: logged, not hooked (one game interface is expected) */
		Pn_Begin("bridge_other_vtable");
		Pn_Hex("vtable", (unsigned long)vt);
		Pn_End();
		return;
	}
	Pn_Game_Vt = vt;
	Pn_Real_Game_GetIDsOfNames = (PnGetIDsOfNamesType)vt[5];
	Pn_Real_Game_Invoke = (PnInvokeType)vt[6];
	Patch(&vt[5], (void *)Pn_Game_GetIDsOfNames);
	Patch(&vt[6], (void *)Pn_Game_Invoke);
}

/* ---- IFEBrowserEngine2 ---- */

typedef HRESULT (STDMETHODCALLTYPE *PnInitializeType)(void *, long);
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

static HRESULT STDMETHODCALLTYPE Pn_Initialize(void *self, long device)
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

static void Pn_Engine_Hook(IUnknown *object)
{
	IUnknown *engine = NULL;
	void **vt;
	static void *puts_[4];
	int i;
	puts_[0] = (void *)Pn_Put0, puts_[1] = (void *)Pn_Put1, puts_[2] = (void *)Pn_Put2, puts_[3] = (void *)Pn_Put3;
	if (FAILED(object->lpVtbl->QueryInterface(object, &Pn_IID_Engine, (void **)&engine)) || !engine) {
		Pn_Begin("engine_hook");
		Pn_Int("ok", 0);
		Pn_End();
		return;
	}
	vt = *(void ***)engine;
	if (vt != Pn_Engine_Vt && vt[9] != (void *)Pn_CreateBrowser) {
		Pn_Engine_Vt = vt;
		Pn_Real_Initialize = (PnInitializeType)vt[7];
		Pn_Real_CreateBrowser = (PnCreateBrowserType)vt[9];
		Pn_Real_DestroyBrowser = (PnNameType)vt[10];
		Pn_Real_Navigate = (PnNameUrlType)vt[11];
		Pn_Real_SetUpdateRate = (PnNameLongType)vt[17];
		Patch(&vt[7], (void *)Pn_Initialize);
		Patch(&vt[9], (void *)Pn_CreateBrowser);
		Patch(&vt[10], (void *)Pn_DestroyBrowser);
		Patch(&vt[11], (void *)Pn_Navigate);
		Patch(&vt[17], (void *)Pn_SetUpdateRate);
		for (i = 0; i < 4; i++) {
			Pn_Real_Put[i] = (PnNameType)vt[19 + 2 * i];
			Patch(&vt[19 + 2 * i], puts_[i]);
		}
	}
	engine->lpVtbl->Release(engine);
	Pn_Begin("engine_hook");
	Pn_Int("ok", 1);
	Pn_End();
}

/* ---- client.exe's CoCreateInstance ---- */

typedef HRESULT (WINAPI *PnCoCreateInstanceType)(REFCLSID, LPUNKNOWN, DWORD, REFIID, LPVOID *);
static PnCoCreateInstanceType Pn_Real_CoCreateInstance;

static HRESULT WINAPI Pn_CoCreateInstance(REFCLSID clsid, LPUNKNOWN outer, DWORD context, REFIID iid, LPVOID *out)
{
	HRESULT hr;
	if (!IsEqualGUID(clsid, &Pn_CLSID_Engine)) return Pn_Real_CoCreateInstance(clsid, outer, context, iid, out);
	if (Pn_Proxy[0] && (!Pn_Guard || !Pn_Session_Proxy())) {
		Pn_Begin("refused");
		Pn_Str("api", "CoCreateInstance");
		Pn_Str("why", !Pn_Guard ? "the WinINet lookup guard is not in place" : "urlmon's session proxy was not set");
		Pn_End();
		if (out) *out = NULL;
		return REGDB_E_CLASSNOTREG;
	}
	hr = Pn_Real_CoCreateInstance(clsid, outer, context, iid, out);
	Pn_Begin("CoCreateInstance");
	Pn_Str("class", "FEBrowserEngine2");
	Pn_Hex("hr", (unsigned long)hr);
	Pn_End();
	if (SUCCEEDED(hr) && out && *out) {
		Pn_Engine_Hook((IUnknown *)*out);
		Pn_Engine_Imports();
	}
	return hr;
}

static void Panel_Init(void)
{
	char path[MAX_PATH], v[8];
	HMODULE exe = GetModuleHandleA(NULL);
	int log = GetEnvironmentVariableA("D3D8SHOT_PANELLOG", v, sizeof(v)) && v[0] == '1';
	if (!GetEnvironmentVariableA("D3D8SHOT_PANELPROXY", Pn_Proxy, sizeof(Pn_Proxy))) Pn_Proxy[0] = 0;
	if (!log && !Pn_Proxy[0]) return;
	InitializeCriticalSection(&Pn_Lock);
	if (!GetEnvironmentVariableA("D3D8SHOT_DIR", path, sizeof(path) - 16)) GetCurrentDirectoryA(sizeof(path) - 16, path);
	strcat(path, "\\panels.jsonl");
	Pn_Log = fopen(path, "w");
	Pn_Begin("start");
	Pn_Str("proxy", Pn_Proxy[0] ? Pn_Proxy : NULL);
	Pn_End();
	if (Pn_Proxy[0]) Pn_Guard_Init();
	if (!Dn_Slot(exe, "ole32.dll", "CoCreateInstance")) {
		Pn_Begin("start_failed");
		Pn_Str("why", "the program has no ole32!CoCreateInstance import");
		Pn_End();
		return;
	}
	Dn_Hook(exe, "client", "ole32.dll", "CoCreateInstance", (void **)&Pn_Real_CoCreateInstance, (void *)Pn_CoCreateInstance);
}
