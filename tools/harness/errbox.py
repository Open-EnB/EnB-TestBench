"""No Windows error box for a crash of a client that the harness starts.

A crash that reaches no handler shows a box that waits for a click: a hidden run would stand still until its time
limit. A child process inherits the error mode, so the harness sets its own before it starts a native client. The
client then ends with the exception's code, which the harness reads as a crash.

Two kinds of run are NOT covered:
- every client under the shim binding, retail and client-exact among them: their runs stay as they are. The shim
  answers dialogs and message boxes (contract C-PRC-4), not this box;
- e2e.py --live: antprox starts the client, with the system's default mode and not the inherited one.
"""
import sys

SEM_FAILCRITICALERRORS = 0x0001     # no box for a missing drive or a DLL that cannot be loaded
SEM_NOGPFAULTERRORBOX = 0x0002      # no box for an unhandled exception


def none():
    """Sets both bits for this process and every child started after; returns the mode before, None off Windows."""
    if sys.platform != 'win32':
        return None
    import ctypes
    kernel32 = ctypes.windll.kernel32
    before = kernel32.GetErrorMode()
    kernel32.SetErrorMode(before | SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX)
    return before
