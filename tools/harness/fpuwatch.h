/*
** fpuwatch: the main thread's x87 control word (D3D8SHOT_FPUWATCH=1; d3d8shot.c's header says what is logged,
** fpuwatch.c how). Every hook of the proxy that the main thread runs through calls Fpuwatch_Check; a change since
** the call before is logged with both hooks' names and return addresses, which bracket what changed it.
**
** C89 for VC6.
*/
#ifndef FPUWATCH_H
#define FPUWATCH_H

#include <windows.h>

#ifdef __cplusplus
extern "C" {
#endif

/* 1 when D3D8SHOT_FPUWATCH=1 (set by Fpuwatch_Init); every function below does nothing while it is 0 */
extern int Fpuwatch_On;

/* DLL_PROCESS_ATTACH: opens <D3D8SHOT_DIR>\fpuwatch.log, takes the calling thread as the main one, logs its word and
   registers for the loader's module notifications */
void Fpuwatch_Init(void);
/* DLL_PROCESS_DETACH */
void Fpuwatch_Exit(void);
/* The calling thread's x87 control word (fnstcw: reads, changes nothing) */
WORD Fpuwatch_Word(void);
/* A check point: what (a string that stays valid: it is kept as the check before the next change) and the return
   address of the call (0: none) */
void Fpuwatch_Check(const char *what, DWORD ra);
/* After a LoadLibrary / FreeLibrary / CoCreateInstance: the words before and after the call, with its argument, then
   a check point named what */
void Fpuwatch_Load(const char *what, const char *arg, DWORD ra, WORD before);
/* At each Present (frame: the frame being presented): the first Present's thread is the main one; every 50th frame's
   word is logged whether it changed or not */
void Fpuwatch_Present(unsigned long frame, DWORD ra);
/* IDirect3D8::CreateDevice or IDirect3DDevice8::Reset returned: its words before and after, then a check point */
void Fpuwatch_Device(const char *what, DWORD flags, HRESULT hr, DWORD ra, WORD before);
/* SetTransform(D3DTS_PROJECTION): each distinct m[0], m[5] once, with the word in force and the thread */
void Fpuwatch_Projection(const float *m, unsigned long frame, DWORD ra);

/* D3D8SHOT_FPUWATCH_AT: check points at the entry of given functions of the program (patched once, at CreateDevice) */
void Fpuwatch_Patch(void);

#ifdef __cplusplus
}
#endif

/* the return address of the function this is written in: the inline assembly gives that function its EBP frame */
#define FPUWATCH_RA(ra)		__asm { __asm mov eax, [ebp + 4] __asm mov ra, eax }

/* a check point in a hook */
#define FPUWATCH_HOOK(what) \
	if (Fpuwatch_On) { DWORD fpu_ra_; FPUWATCH_RA(fpu_ra_); Fpuwatch_Check(what, fpu_ra_); }

#endif
