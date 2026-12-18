/*
** modprobe: a D3D8 program with a second module beside it, for tools/harness/test_detclock_modules.py (detclock.c's
** per-module census and its frame hash): it loads d3d8.dll (the d3d8shot proxy beside it, with the clock layer),
** then modprobe_dll.dll, creates a windowed device off screen and presents FRAMES frames, calling the DLL's Work()
** before each Present. Usage: modprobe [plain|block] [FRAMES]. block reserves the DLL's preferred base first, so the
** loader relocates it: two runs load it at two bases. No D3D headers (VC6 has none): the few vtable slots by index.
** Exit 0, or 2..6 at the step that failed. Built by run_reference.py build. C89 for VC6.
*/
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef void *(WINAPI *CreateType)(UINT);
typedef DWORD (__cdecl *WorkType)(int);
typedef ULONG (WINAPI *ReleaseType)(void *);
typedef HRESULT (WINAPI *ModeType)(void *, UINT, void *);
typedef HRESULT (WINAPI *CreateDeviceType)(void *, UINT, DWORD, HWND, DWORD, void *, void **);
typedef HRESULT (WINAPI *PresentType)(void *, const RECT *, const RECT *, HWND, const void *);

#define SLOT(obj, i) ((*(void ***)(obj))[i])

static DWORD Preferred_Base(const char *path)
{
	unsigned char h[4096];
	DWORD n = 0, pe;
	HANDLE f = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
	if (f == INVALID_HANDLE_VALUE) return 0;
	ReadFile(f, h, sizeof(h), &n, NULL);
	CloseHandle(f);
	if (n < 0x200) return 0;
	pe = *(DWORD *)(h + 0x3C);
	if (pe + 0x40 > n) return 0;
	return *(DWORD *)(h + pe + 24 + 28);		/* OptionalHeader.ImageBase */
}

int main(int argc, char **argv)
{
	int block = argc > 1 && !strcmp(argv[1], "block");
	int frames = argc > 2 ? atoi(argv[2]) : 120, i;
	HMODULE d3d, dll;
	CreateType create;
	WorkType work;
	void *d3d8, *dev = NULL;
	DWORD mode[4], pp[13], base;
	HWND w;
	char path[MAX_PATH], *slash;
	GetModuleFileNameA(NULL, path, sizeof(path));
	slash = strrchr(path, '\\');
	strcpy(slash ? slash + 1 : path, "modprobe_dll.dll");
	/* LoadLibraryW for the proxy, LoadLibraryA for the DLL: two imports, so the second call reads its IAT slot after
	   the proxy patched it (one import called twice, VC6 keeps the slot's first value in a register) */
	d3d = LoadLibraryW(L"d3d8.dll");
	if (!d3d) return 2;
	if (block && (base = Preferred_Base(path)) != 0)
		VirtualAlloc((void *)base, 0x10000, MEM_RESERVE, PAGE_NOACCESS);
	dll = LoadLibraryA(path);
	if (!dll) return 3;
	work = (WorkType)GetProcAddress(dll, "Work");
	create = (CreateType)GetProcAddress(d3d, "Direct3DCreate8");
	if (!work || !create) return 4;
	printf("modprobe_dll.dll at %08lX (preferred %08lX)\n", (DWORD)dll, Preferred_Base(path));
	w = CreateWindowA("STATIC", "modprobe", WS_POPUP, -2000, -2000, 64, 64, NULL, NULL, NULL, NULL);
	d3d8 = create(220);
	if (!d3d8 || ((ModeType)SLOT(d3d8, 8))(d3d8, 0, mode) != 0) return 5;
	memset(pp, 0, sizeof(pp));
	pp[0] = 64; pp[1] = 64; pp[2] = mode[3]; pp[3] = 1;	/* width, height, the display's format, one back buffer */
	pp[5] = 1;											/* D3DSWAPEFFECT_DISCARD */
	pp[6] = (DWORD)w; pp[7] = TRUE;						/* the window, windowed */
	if (((CreateDeviceType)SLOT(d3d8, 15))(d3d8, 0, 1, w, 0x20, pp, &dev) != 0 || !dev) return 6;
	for (i = 1; i <= frames; i++) {
		work(i);
		((PresentType)SLOT(dev, 15))(dev, NULL, NULL, NULL, NULL);
	}
	((ReleaseType)SLOT(dev, 2))(dev);
	((ReleaseType)SLOT(d3d8, 2))(d3d8);
	DestroyWindow(w);
	return 0;
}
