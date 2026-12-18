/*
** modprobe_dll: the second module of tools/harness/modprobe.c's folder (a stand-in for EnB-Next's enb_vfs.dll), for
** tools/harness/test_detclock_modules.py: its Work() calls GetTickCount and Sleep, the clock layer's hooked imports,
** from a DLL loaded beside the exe (detclock.c Patch_All patches its imports). Built by run_reference.py build.
** C89 for VC6.
*/
#include <windows.h>

__declspec(dllexport) DWORD __cdecl Work(int frame)
{
	DWORD t = GetTickCount();
	if (frame % 3 == 0) Sleep(1);
	return t;
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved)
{
	(void)inst; (void)reason; (void)reserved;
	return TRUE;
}
