/*
** detclock: the deterministic test bed's clock layer (docs/test-plan.md section 11, phases 0 and 1).
**
** Off unless D3D8SHOT_CLOCK is set; then the program's time, sleep, wait and thread imports (in the program and in
** every module loaded from its folder, now or later) are counted per thread and caller, and with
** D3D8SHOT_CLOCK=virtual answered from a virtual clock. detclock.c says how.
**
** C89 for VC6.
*/
#ifndef DETCLOCK_H
#define DETCLOCK_H

#include <windows.h>

#ifdef __cplusplus
extern "C" {
#endif

/* DLL_PROCESS_ATTACH of the module carrying the layer (self: that module, never patched) */
void Detclock_Init(HMODULE self);
/* At each Present, before the real one: the frame ends (the virtual clock moves to the next 60 Hz frame) */
void Detclock_Present(void);
/* DLL_PROCESS_DETACH: the census written a last time */
void Detclock_Exit(void);
/* 0 off, 1 census (the real clock, counted), 2 virtual */
int Detclock_Mode(void);
/* The virtual clock in whole ms since Init (0 unless Detclock_Mode() is 2) */
unsigned long Detclock_Now_Ms(void);
/* The harness holds the program at a Present (d3d8shot.c Hold_Wait): 1 at its start, 0 at its end. The watchdog
   does not count a held stretch as the program hung */
void Detclock_Hold(int on);

#ifdef __cplusplus
}
#endif

#endif
