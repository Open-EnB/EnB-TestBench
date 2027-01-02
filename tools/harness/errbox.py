"""No Windows error box for a crash of a client that the harness starts.

A crash that reaches no handler shows a box that waits for a click: a hidden run would stand still until its time
limit. A child process inherits the error mode, so the harness sets its own before it starts a native client. The
client then ends with the exception's code, which the harness reads as a crash. Not for retail and client-exact: their
runs stay as they are (the shim has its own, contract C-PRC-4).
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
