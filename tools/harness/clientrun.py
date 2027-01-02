"""Runs our client: the two-stage exact image (D326; enb_root's build/programs/client-exact/client-exact.exe,
`tools/vc6/build.py link --program client-exact`), run as retail is (the terms box clicked), or a copy of retail.

    python tools/harness/clientrun.py run [--instance NAME] [--exe PATH] [--seconds N] [--shots N,M,...] [-- CLIENT ARGS...]
    python tools/harness/dumpcmp.py A B           compares two draw dumps (d3d8shot D3D8SHOT_DUMP folders), see below
    python tools/harness/clientrun.py log         the last run's _except.txt (and a stubs.log, when an exe wrote one), digested
    python tools/harness/clientrun.py clean --instance NAME | --all | --older HOURS
                                                  delete instances (a builder its own before reporting; the
                                                  coordinator --all at handoff); junctions unlinked, never followed

The exe: --exe PATH (another build runs in ours-mode, its .map beside it), else the exact image of the EnB tree
(enb_root: ENB_ROOT, which tools/tests/testbench.py sets to the calling tree, a worktree's own); it must exist. The runtime data (the DLLs and Data the client loads) stays outside git in
CLIENT_DATA_ROOT, C:\\EnBDevelopment\\ClientPOC (release\\ and Data\\; the user's folder, its name kept): each run
copies the exe and its map into the folder it runs in (release\\, or an instance's release\\).

The window tag: every client this starts (run, and through Inst.use_proxy e2e.py's) shows which build it is
in its title bar, "<its title> [TAG]" (the d3d8shot proxy, D3D8SHOT_TITLE_TAG; window_tag below): client-exact;
retail (the copy of 249f8524) as retail-ea with --ea (EA's final data) and retail-net7 without (Net-7's edited set);
an EnB-Next build as next-transitional, next-transitional-x64 or next-portable, told from its path and its
PE header. Any other exe gets none. --tag TEXT
says it instead (--tag "" for none). The title bar is outside the back buffer: shots and draw logs are unchanged.

Several runs at once (builders): give each its own --instance NAME. The run then uses
CLIENT_DATA_ROOT\\inst\\NAME\\release beside its own inst\\NAME\\Data (so the client's ..\\Data paths
resolve): Data\\client\\ini and output are the instance's own copies, every other folder a junction to
CLIENT_DATA_ROOT\\Data's (antprox rewrote ini\\auth.ini's AAIUrl / LKeyUrl for its own replay server at each start:
with one shared auth.ini the first-started client sent its account login to the second's server, failed, and crashed
in the error message box; the test server leaves the files alone, detnet.c answers from memory). The release folder is filled from release\\ on each run (the exe and
its map; the DLLs and data files when they differ), with its own _except.txt and d3d8.dll proxy, and shots in
.work/poc/shots/NAME-HHMMSS. The PID of the client is printed ("client pid N"); kill it by that PID only.
The exe carries no test code for this: an instance's COPY of the exe gets its own mutex name (prepare() rewrites
the string "enb_mutex_lock" in the copy to a name of the same length made from the instance's name; antprox does
the same in memory for the retail build it knows), and the d3d8shot proxy beside it makes SetCursorPos / ClipCursor
no-ops (D3D8SHOT_CURSOR=off) or gives the client its virtual input (D3D8SHOT_INPUT=1).

--ea (with --instance, P-EA1-1): the instance lives in EA_DATA_ROOT\\inst\\NAME (C:\\EnBDevelopment\\ClientPOC_EA) over
that folder's Data and DLLs, EA's final set (hash-proven against EA's manifest; only the *.th6 thumbnails the client writes
are added). The exe is unchanged: the tree's client build, --exe's, or --retail's copy of 249f8524. Its
release\\client.exe is EA's own 82663b2f, kept as data and never run by this tool.

run: copies the exe into CLIENT_DATA_ROOT\\release (or the instance's) and starts it with that folder as working
directory (never the game's install), waits N seconds (default 40) and kills it by PID if it still runs; then prints
the digest. Windowed or full screen is the registry's setting (--fullscreen is accepted and has no effect). Deletes
stubs.log and _except.txt first (the client's exception report, written beside the exe).

`run` reports the exit code of the process itself. (The `replay` command, a client under antprox /REPLAY with posted
input, is gone with antprox's replay server, RS55: e2e.py --testserver replay is the replay run.)

--shots N,M: saves the client's own back buffer at those Present calls (1 = the first frame presented;
never a screen grab, D69) through the d3d8shot proxy (build/d3d8shot/d3d8.dll, built by
`run_reference.py build`): the proxy is copied beside the exe for the run and deleted after it, so later
runs load the system's d3d8.dll. The frames go to .work/poc/shots/<HHMMSS>/frame_NNNNN.png (converted
by bmp2png.py, the .bmp deleted) with the proxy's d3d8shot.log (the Present count, the files opened).

The digest: the d3d8shot proxy's first-chance CRASH: / CRASH regs: lines (the shot folder's d3d8shot.log; the first
CRASH: line's addresses named from client.map), the first lines of _except.txt; and when the exe wrote a stubs.log (the stand-in builds before the one
client build did; the client writes none), its lines in order, repeats folded ("x12"), each CRASH: line with its
addresses named from client.map (tools/harness/symbolize.py). Nothing is run against a server (antprox stays off: it writes the registry).

--input FILE: posts window messages to the client's top-level window (found by its PID) at the times the
file gives; never the real cursor or keyboard (PostMessage only: nothing reaches other programs). It sets
D3D8SHOT_INPUT=1: the d3d8shot proxy (tools/harness/d3d8shot.c Hook_Input, copied beside the exe for the run)
then gives the client a virtual cursor and keyboard, our build and the retail client alike (the
client reads GetCursorPos / GetMessagePos, not the message's coordinates, and takes input only while its
window is in the foreground). One step
a line, '#' comments; T is milliseconds after the window first appears (or has the US layout), X Y client-area pixels:
    T move X Y          WM_MOUSEMOVE
    T click X Y         WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP (50 ms apart)
    T rclick X Y        the same with the right button
    T down X Y          WM_MOUSEMOVE, WM_LBUTTONDOWN (a drag's start; 'move' steps, then 'up')
    T up X Y            WM_MOUSEMOVE (button held), WM_LBUTTONUP
    T key VK            WM_KEYDOWN / WM_KEYUP (VK decimal or 0x hex, e.g. 0x0D Enter, 0x09 Tab), or a key's
                        name (enter, f1, a letter: parse_keys), or a chord: shift+i, ctrl+alt+x (each key down in
                        order, up in reverse; Alt without Ctrl as WM_SYSKEYDOWN / WM_SYSKEYUP, as a keyboard)
    T keydown KEYS      T keyup KEYS   those keys only pressed / only let go (held across steps)
    T text STRING       WM_KEYDOWN / WM_KEYUP per character (the US layout's keys; Shift where they need it)
Each step is logged to stdout with the time it was sent.

--messages (run): starts the client with -ENABLE_MESSAGES and tools/harness/msglisten.py beside it (--pid: the client's own port), which writes the
client's debug messages (G_ASSERT / FAIL_IF and the reporters' others) to <shots dir>\\messages.log. The
client drops messages until msglisten is accepted (the kernel's first message-server run, after the sound
library starts), so the start-up asserts are not in it. An exe that tees its asserts to stubs.log (the stand-in
builds did) has every G_ASSERT / FAIL_IF line of stubs.log appended to messages.log under a '# stubs.log' header.
"""
import argparse
import hashlib
import json
import threading
import os
import random
import re
import shutil
import socket
import stat
import subprocess
import sys
import time
import ctypes
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))


def live_state_hook(env, exe):
    """Outside the virtual clock: with ENB_STATE_LOG set, the state hook's file for exe (D3D8SHOT_STATEHOOK, retail and
    client-exact, C-STA-3), so a live run writes state.jsonl on the real clock (TB3, statelog.py check --live); without
    it the proxy writes only state_clock.json. Its log line, or None (no state log asked for)."""
    if not env.get('ENB_STATE_LOG'):
        return None
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import statehook
    return statehook.apply(env, exe)
sys.path.insert(0, HERE)
import symbolize  # noqa: E402
import bmp2png  # noqa: E402

MSGLISTEN = os.path.join(HERE, 'msglisten.py')


MSG_PORTS = range(20000, 30000)        # below the system's own picks (49152 up)
MSG_WAIT_MS = 30000                    # the longest the client's splash waits for msglisten


def port_free(port):
    """True when nothing holds TCP port PORT on every interface or on the loopback msglisten dials."""
    for host in ('0.0.0.0', '127.0.0.1'):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                s.bind((host, port))
            except OSError:
                return False
    return True


def message_port(env, out):
    """A debug-message port of this launch's own (#46): a free one, given to the d3d8shot proxy (detnet.c section 5),
    which makes the client's bind of 9999-10009 on it and holds the splash until msglisten is there. Returns it; the
    client's actual port is out\\msgport.txt (start_listener reads it)."""
    pick = random.SystemRandom()
    port = next((p for p in (pick.choice(MSG_PORTS) for _ in range(200)) if port_free(p)), 0)     # 0: the system's
    env['D3D8SHOT_MSGPORT'] = str(port)
    env['D3D8SHOT_MSGWAIT'] = str(MSG_WAIT_MS)
    note = os.path.join(out, 'msgport.txt')
    if os.path.exists(note):
        os.remove(note)
    return port


def start_listener(pid, out, seconds):
    """msglisten.py for the client PID, writing out\\messages.log."""
    log = os.path.join(out, 'messages.log')
    print(f'messages: {log}', flush=True)
    return subprocess.Popen([sys.executable, MSGLISTEN, '--pid', str(pid), '--out', log, '--seconds', str(seconds),
                             '--port-file', os.path.join(out, 'msgport.txt')],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def stop_listener(listener, inst=None, out=None):
    """Waits for msglisten; then appends stubs.log's G_ASSERT / FAIL_IF lines (an exe's
    tee, when it has one) to messages.log: the client drops the start-up ones (no listener yet), so the log has every report."""
    if listener is None:
        return
    try:
        listener.wait(timeout=5)
    except subprocess.TimeoutExpired:
        listener.kill()
    if inst is None or out is None or not os.path.exists(inst.log):
        return
    lines = [l.rstrip() for l in open(inst.log, encoding='latin1') if l.startswith(('G_ASSERT: ', 'FAIL_IF: '))]
    with open(os.path.join(out, 'messages.log'), 'a', encoding='utf-8', newline='\n') as f:
        f.write(f'# stubs.log: {len(lines)} G_ASSERT / FAIL_IF reports, in order, the start-up ones included '
                '(the client sends a report only while a listener is connected)\n')
        for l in lines:
            f.write(l + '\n')

# The client's runtime data (release\ with the DLLs, Data\, inst\ instances): outside git, the user's folder (its
# name is kept); EA_DATA_ROOT the same over EA's final data set (--ea). The paths come from machine.py (env, the
# machine config file, else the defaults beside the main checkout: C:\EnBDevelopment\... on the user's machine).
import detswitches                              # noqa: E402
import machine                                  # noqa: E402
CLIENT_DATA_ROOT = machine.get('client_data')
EA_DATA_ROOT = machine.get('ea_data')
RELEASE = os.path.join(CLIENT_DATA_ROOT, 'release')
EA_RELEASE = os.path.join(EA_DATA_ROOT, 'release')
RETAIL = os.path.join(machine.get('retail_install'), 'release', 'client.exe')     # ENB_RETAIL_INSTALL overrides
EXE = os.path.join(RELEASE, 'client.exe')       # where a run without --instance copies the exe to
MAP = os.path.join(RELEASE, 'client.map')
LOG = os.path.join(RELEASE, 'stubs.log')
EXCEPT = os.path.join(RELEASE, '_except.txt')
# antprox (machine.py antprox): the Rust port, AntaresProxy-Rust\target\release\antprox-rs.exe, since 2026-11-24
# (before it, the C# 1.0.0 release of the retired AntaresProxy folder). ANTPROX_EXE overrides it. antprox is found
# and killed by PID, never by its file name. Only live runs (e2e --live) and e2e's `--front antprox` start it: antprox
# 1.3.0 has no /REPLAY (RS55), --testserver replay is every replay run.
ANTPROX = machine.get('antprox')


def antprox_exe():
    """The antprox a run starts (machine.py antprox; ANTPROX_EXE overrides it)."""
    return ANTPROX
ROOT = os.path.dirname(os.path.dirname(HERE))
PROXY = os.path.join(ROOT, 'build', 'd3d8shot', 'd3d8.dll')
# the log-only proxy (run_reference.py build-log): a native run's --draw-proxy alone
DRAW_PROXY = os.path.join(ROOT, 'build', 'd3d8log', 'd3d8.dll')
AUDIO_PROXY = (os.environ.get('ENB_AUDIO_PROXY')                         # test-plan C2 (audiolog.py build)
               or os.path.join(ROOT, 'build', 'mss32log', 'mss32.dll'))
MOVIE_PROXY = (os.environ.get('ENB_MOVIE_PROXY')                         # test-plan C16 (movielog.py build)
               or os.path.join(ROOT, 'build', 'binkw32log', 'binkw32.dll'))
MOVIE_REAL_DIR = 'binkw32real'          # beside the exe: the real binkw32.dll, under its own name (binkw32log.c)
SHOTS = os.path.join(ROOT, '.work', 'poc', 'shots')
# the one client build of this tree (a worktree's own build/ in a worktree): every run's default exe
# ours (D326): the reconstruction's two-stage exact image (enb_root), run as retail is: the terms box, no stubs.log.
# The one-stage link (build/programs/client/client.exe) is not a test target; --exe PATH runs it, or any other
# build (EnB-Next's), in ours-mode.
CLIENT_EXE = machine.enb('build', 'programs', 'client-exact', 'client-exact.exe')


def runs_as_retail(exe):
    """The exact image behaves as retail does (the terms box, no stubs.log, retail's mutex)."""
    return bool(exe) and os.path.basename(exe).lower() == 'client-exact.exe'


RETAIL_SHA = '249f8524'                  # the start of the retail client.exe's SHA-256 (D69)

# The client kinds (window_tag's names) that honour the user-file roots ENB_USER_ROOT, ENB_TEMP_ROOT and
# ENB_CREATOR_DIR (contract 1.4 C-PRC-8, section 3; docs/test-status.md section 1): e2e sets them only for these
# (userroots.py), never for retail or client-exact, whose launch environment stays unchanged.
USER_ROOT_KINDS = ('next-transitional', 'next-transitional-x64')

# The client kinds (window_tag's names) that take the test profile, ENB_NET_PROFILE=test (contract C-NET-9, section 3;
# docs/test-status.md section 1): e2e sets it only for these (userroots.net_profile), decided by kind before launch,
# never for retail or client-exact. EnB-Next's transitional client takes it from its Phase 3 step A2 (contract 1.7:
# every --testserver run of it), so its kind is listed; next-portable is not (docs/test-status.md records the list). A
# value in e2e's own environment wins (userroots.net_profile), and the effective value is recorded in the run's
# --manifest and in a stored run's manifest (`net_profile`).
NET_PROFILE_KINDS = ('next-transitional', 'next-transitional-x64')

# The file names EnB-Next gives its 64-bit transitional client: the build's and the package's.
X64_NAMES = ('enb_client_x64.exe', 'enb-next.exe')


def is_64_bit(exe):
    """True for a 64-bit program, by its own header (PE32+, 64-bit ELF, Mach-O or universal Mach-O),
    whatever its name or folder; False for any other file and for one that cannot be read."""
    try:
        with open(exe, 'rb') as f:
            head = f.read(64)
            if head[:2] == b'MZ' and len(head) == 64:
                f.seek(int.from_bytes(head[60:64], 'little'))
                pe = f.read(26)
                return pe[:4] == b'PE\0\0' and pe[24:26] == b'\x0b\x02'
    except OSError:
        return False
    return head[:5] == b'\x7fELF\x02' or head[:4] in (b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe')


def transitional_tag(exe):
    """The tag of an exe known to be EnB-Next's transitional client: by its bits (contract C-PRC-7)."""
    return 'next-transitional-x64' if is_64_bit(exe) else 'next-transitional'


def window_tag(exe, ea=False):
    """The build's name for the window's title bar (D3D8SHOT_TITLE_TAG), or None when the exe is not one known:
    client-exact, retail-ea / retail-net7 (the retail exe by its hash; ea: the run is over EA's data), and by its
    path an EnB-Next build: next-transitional, or next-transitional-x64 when its header says 64 bit
    (transitional_tag), / next-portable."""
    if not exe:
        return None
    if runs_as_retail(exe):
        return 'client-exact'
    if os.path.isfile(exe) and _sha256_file(exe).startswith(RETAIL_SHA):
        return 'retail-ea' if ea else 'retail-net7'
    parts = [p for p in re.split(r'[\\/]+', os.path.abspath(exe).lower()) if p]
    name, folders = parts[-1], parts[:-1]
    # under an EnB-Next checkout or worktree (a folder named so): the build folder says which
    under = next((i for i, p in enumerate(folders) if p.startswith('enb-next')), None)
    inside = [] if under is None else folders[under + 1:]
    found = set()
    if name in X64_NAMES and is_64_bit(exe):
        found.add('next-transitional-x64')
        inside = folders                # these names are taken anywhere, but never under a portable* folder
    if name.startswith('enb_transitional') or any(p.startswith('transitional') or 'tnext' in p for p in inside):
        found.add(transitional_tag(exe))
    if any(p.startswith('portable') for p in inside):
        found.add('next-portable')
    return found.pop() if len(found) == 1 else None


# beside a build's exe, DLLs the harness never takes from there: its own proxies win (d3d8.dll: use_proxy; Mss32.dll:
# the audio log, with the real one renamed mss32r.dll)
EXE_DLL_SKIP = ('d3d8.dll', 'mss32.dll', 'mss32r.dll')


def exe_dlls(exe, retail=False):
    """The DLLs a non-retail build brings beside its exe (EnB-Next's VFS bridge enb_vfs.dll, ...): every *.dll in the
    exe's folder but EXE_DLL_SKIP, sorted by name; [] for retail (or an exe that runs as retail), which takes its DLLs
    from the release folder only."""
    if retail or not exe or runs_as_retail(exe):
        return []
    d = os.path.dirname(os.path.abspath(exe))
    try:
        names = os.listdir(d)
    except OSError:
        return []
    return sorted((os.path.join(d, n) for n in names
                   if n.lower().endswith('.dll') and n.lower() not in EXE_DLL_SKIP and os.path.isfile(os.path.join(d, n))),
                  key=lambda p: os.path.basename(p).lower())


def exe_dll_record(exe, retail=False):
    """[{'file', 'sha256'}] of exe_dlls: what a run's manifest names beside the exe's own hash."""
    return [{'file': os.path.basename(p), 'sha256': _sha256_file(p)} for p in exe_dlls(exe, retail)]


class Inst:
    """Where a run happens: the release folder, or CLIENT_DATA_ROOT\\inst\\NAME\\release filled from it."""
    def __init__(self, name=None, exe=None, retail=False, ea=False, tag=None, data_root=None):
        self.name = name
        # the folder the instance's Data junctions lead to: the shared CLIENT_DATA_ROOT\\Data (beside the source
        # release folder), or for a read-only run (readonly.py, e2e --read-only) the instance's own copy of it
        self.data_root = data_root
        self.ea = ea
        self.tag_given = tag             # --tag: the window tag in place of window_tag's ('' for none)
        self.source = EA_RELEASE if ea else RELEASE      # the DLLs and, beside it, the shared Data
        if ea and not os.path.isdir(EA_RELEASE):
            raise SystemExit(f'--ea: no {EA_RELEASE} (see docs/progress.md, P-EA1-1)')
        if ea and not name:
            raise SystemExit('--ea needs --instance')
        self.base = None if not name else os.path.join(os.path.dirname(self.source), 'inst', name)
        self.dir = RELEASE if not name else os.path.join(self.base, 'release')
        self.pristine = None if not self.base else os.path.join(self.base, '.pristine')
        self.last_restore = None
        self.det_switches = None    # use_proxy under the virtual clock: what it set (one log line)
        self.mutex_name = None      # this launch's mutex name (own_mutex)
        self.stale_killed = []      # prepare(): clients of this instance found running and killed
        self.exe_dlls = []          # prepare(): [{'file', 'sha256'}] of the DLLs copied from beside src_exe
        # --retail --exe PATH: PATH run as retail is (the exact image: the terms dialog, no stubs.log); the exact
        # image, ours by default (D326), always runs so
        self.src_exe = (exe or RETAIL) if retail else (exe or CLIENT_EXE)
        self.retail = retail or runs_as_retail(self.src_exe)
        self.exe = os.path.join(self.dir, 'client.exe')
        self.map = os.path.join(self.dir, 'client.map')
        self.log = os.path.join(self.dir, 'stubs.log')
        self.exc = os.path.join(self.dir, '_except.txt')
        if name and not re.fullmatch(r'[A-Za-z0-9_.-]+', name):
            raise SystemExit('--instance: letters, digits, _ . - only')
        if retail and not name and not runs_as_retail(self.src_exe):
            raise SystemExit('--retail needs --instance (the release folder holds our client)')

    @property
    def window_tag(self):
        """What the client's title bar shows beside its title, or None (D3D8SHOT_TITLE_TAG)."""
        if self.tag_given is not None:
            return self.tag_given or None
        return window_tag(self.src_exe, self.ea)

    MANAGED_REL = {'release/client.exe', 'release/client.map', 'release/d3d8.dll'}
    EXE_DLLS_FILE = '.exe_dlls.json'    # in the instance's base: the DLLs the last prepare copied from beside its exe
    # in the instance's base: the user-file roots its last e2e launch used (userroots.py); harness state, never the
    # client's: out of the pristine snapshot, removed by a restoring prepare (the roots live as long as the instance)
    USER_ROOTS_FILE = '.user_roots.json'

    def _manifest_path(self):
        return os.path.join(self.pristine, 'manifest.json')

    def prepare(self, restore=True):
        if not os.path.isfile(self.src_exe):
            raise SystemExit(f'{self.src_exe}: missing (build it in the EnB tree: python tools/vc6/build.py link --program client-exact, '
                             f'or give --exe PATH)')
        info = {'restored': [], 'deleted': [], 'snapshot': False}
        if self.name and not self.ea:
            # first of all: an instance a live read-only run holds is not touched at all (its user roots, its client)
            import readonly
            owner = readonly.live_owner(self.name)
            if owner:
                raise SystemExit(f'instance {self.name}: a read-only run (pid {owner}) holds it: not prepared')
        if restore and self.base:
            # a restored instance starts without its last launch's user roots (userroots.py: the next --no-restore
            # launch carries this one's)
            roots = os.path.join(self.base, self.USER_ROOTS_FILE)
            if os.path.exists(roots):
                os.remove(roots)
        need_snapshot = False
        self.stale_killed = self.kill_stale() if self.name else []
        if self.name and not self.ea:
            # a read-only run's deny left on this instance (a crash: its journal; a lost journal: a scan of its
            # folders) is lifted before anything is written; a live read-only run's is never touched
            _, problems = readonly.lift_instance(self.name)
            if problems:
                raise SystemExit(f'instance {self.name}: a read-only deny could not be lifted: {"; ".join(problems)} '
                                 f'(python tools/harness/readonly.py lift --instance {self.name})')
        self.unuse_movie_log()          # a crashed --movie run's proxy, before the overlay and the restore
        self.exe_dlls = []
        lifted = self._lift_overlay() if self.name else []
        if self.name:
            manifest = self._manifest_path()
            if restore and os.path.isfile(manifest):
                info = self._restore_pristine()
            elif restore:
                need_snapshot = True
                self._reset_untracked_instance()
            os.makedirs(self.dir, exist_ok=True)
            self._data()
            skip = {'client.exe', 'client.map', 'd3d8.dll', 'stubs.log', '_except.txt', 'd3d8shot.log',
                    'authlogin.log', 'enb_client.log', 'stderr.txt'}
            for f in os.listdir(self.source):
                if f.lower() not in skip and os.path.isfile(os.path.join(self.source, f)):
                    self._copy(os.path.join(self.source, f), os.path.join(self.dir, f))
        self._copy(self.src_exe, self.exe)
        if self.name and not self.retail:
            self._own_mutex()
        if not self.retail:
            m = os.path.splitext(self.src_exe)[0] + '.map'
            if os.path.exists(m):
                self._copy(m, self.map)
            else:
                print(f'{m}: missing; crash addresses are not named', flush=True)
                if os.path.exists(self.map):
                    os.remove(self.map)          # another exe's map would name them wrong
        for f in (self.log, self.exc):
            if os.path.exists(f):
                os.remove(f)
        if need_snapshot:
            self._take_pristine()
            info['snapshot'] = True
        info['overlay'] = self._lay_overlay()             # after the snapshot: never part of it
        info['overlay_lifted'] = lifted
        self.last_restore = info
        return info

    def _copied_dlls(self):
        """The names of the DLLs the instance's last prepare copied from beside its exe (EXE_DLLS_FILE), [] for none."""
        try:
            with open(os.path.join(self.base, self.EXE_DLLS_FILE), encoding='utf-8') as f:
                return [str(n) for n in json.load(f).get('dlls', [])]
        except (OSError, ValueError, AttributeError):
            return []

    def _lift_overlay(self):
        """Before the restore: the last prepare's overlay (EXE_DLLS_FILE) taken off, so the instance's release folder
        is again what its pristine snapshot describes: a DLL that shadowed a release folder's file gets that file
        back (copied as the setup copies it, so the restore finds it unchanged), any other is removed, and the record
        goes. Returns the names lifted (reported as the overlay's, never as restored or deleted)."""
        names = self._copied_dlls()
        for n in names:
            here, there = os.path.join(self.dir, n), os.path.join(self.source, n)
            if os.path.isfile(there):
                _copy_pristine_file(there, here)
            elif os.path.isfile(here):
                _remove_file(here)
        marker = os.path.join(self.base, self.EXE_DLLS_FILE)
        if os.path.exists(marker):
            os.remove(marker)
        return names

    def _lay_overlay(self):
        """After the snapshot: a non-retail build's own DLLs (exe_dlls) laid over the instance's release folder beside
        its client.exe, a release folder's file of the same name (binkw32.dll, ...) shadowed for this run only;
        recorded in exe_dlls and in EXE_DLLS_FILE, which the next prepare lifts before its restore (_lift_overlay). So
        the pristine snapshot always describes the release folder without any exe DLL, and its restore never sees one.
        Without an instance nothing is copied into the shared release folder: said, and the run goes on without
        them. Returns the names laid."""
        dlls = exe_dlls(self.src_exe, self.retail)
        if not self.name:
            if dlls:
                print(f'{", ".join(os.path.basename(p) for p in dlls)} beside {self.src_exe}: not copied (no --instance: '
                      'the shared release folder is not changed)', flush=True)
            return []
        if not dlls:
            return []
        marker = os.path.join(self.base, self.EXE_DLLS_FILE)
        with open(marker, 'w', encoding='utf-8', newline='\n') as f:      # first: a run killed mid-copy is lifted too
            json.dump({'exe': self.src_exe, 'dlls': [os.path.basename(p) for p in dlls]}, f)
        for p in dlls:
            _copy_pristine_file(p, os.path.join(self.dir, os.path.basename(p)))
            self.exe_dlls.append({'file': os.path.basename(p), 'sha256': _sha256_file(p)})
        return [os.path.basename(p) for p in dlls]

    def _managed(self):
        """The instance paths (base-relative, lower case) that are the run's binaries, not its files: out of the
        pristine snapshot and its restore: MANAGED_REL and the exe-DLL overlay's record (EXE_DLLS_FILE). The overlay's
        DLLs themselves are never there when the snapshot is taken or restored (_lift_overlay, _lay_overlay)."""
        return self.MANAGED_REL | {self.EXE_DLLS_FILE, self.USER_ROOTS_FILE}

    def _reset_untracked_instance(self):
        """If an instance directory already exists without a pristine snapshot, clear owned Data subtrees and
        release files (except managed exe/map/proxy) so the snapshot taken right after setup is clean."""
        if not os.path.exists(self.base):
            return
        for own in self.OWN:
            p = os.path.join(self.base, 'Data', 'client', own)
            if os.path.isdir(p) and not _is_link(p):
                shutil.rmtree(p)
        if os.path.isdir(self.dir):
            for f in os.listdir(self.dir):
                if f.lower() not in ('client.exe', 'client.map', 'd3d8.dll'):
                    p = os.path.join(self.dir, f)
                    if os.path.isfile(p):
                        _remove_file(p)

    def _take_pristine(self):
        """Snapshot the instance's own files (skipping junctions and managed binaries) once into .pristine."""
        tmp = self.pristine + '.tmp'
        if os.path.exists(tmp):
            shutil.rmtree(tmp)
        files_dir = os.path.join(tmp, 'files')
        os.makedirs(files_dir, exist_ok=True)
        files, dirs = {}, []
        for dirpath, filenames, _ in _walk_own(self.base, skip_dirs=('.pristine', '.pristine.tmp')):
            rel_dir = os.path.relpath(dirpath, self.base).replace('\\', '/')
            if rel_dir != '.':
                dirs.append(rel_dir.lower())
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, self.base).replace('\\', '/')
                k = rel.lower()
                if k in self._managed():
                    continue
                dst = os.path.join(files_dir, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(full, dst)
                st = os.lstat(full)
                files[k] = {'rel': rel, 'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'sha256': _sha256_file(full)}
        with open(os.path.join(tmp, 'manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'files': files, 'dirs': sorted(set(dirs))}, f)
        if os.path.exists(self.pristine):
            shutil.rmtree(self.pristine)
        os.replace(tmp, self.pristine)

    def _restore_pristine(self):
        """Restore only files created, changed, or deleted since the instance's pristine snapshot."""
        with open(self._manifest_path(), encoding='utf-8') as f:
            man = json.load(f)
        m_files = man['files']
        m_dirs = set(man.get('dirs', ()))
        files_root = os.path.join(self.pristine, 'files')
        seen, extra_dirs = set(), []
        restored, deleted = [], []
        for dirpath, filenames, _ in _walk_own(self.base, skip_dirs=('.pristine', '.pristine.tmp')):
            rel_dir = os.path.relpath(dirpath, self.base).replace('\\', '/')
            if rel_dir != '.' and rel_dir.lower() not in m_dirs:
                extra_dirs.append(dirpath)
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, self.base).replace('\\', '/')
                k = rel.lower()
                if k in self._managed():
                    continue
                seen.add(k)
                if k not in m_files:
                    _remove_file(full)
                    deleted.append(rel)
                    continue
                entry = m_files[k]
                st = os.lstat(full)
                if st.st_size != entry['size'] or st.st_mtime_ns != entry['mtime_ns'] or _sha256_file(full) != entry['sha256']:
                    _copy_pristine_file(os.path.join(files_root, entry['rel']), full)
                    restored.append(entry['rel'])
        for k, entry in m_files.items():
            if k not in seen:
                dst = os.path.join(self.base, entry['rel'])
                _copy_pristine_file(os.path.join(files_root, entry['rel']), dst)
                restored.append(entry['rel'])
        for d in sorted(extra_dirs, key=len, reverse=True):
            try:
                os.rmdir(d)
            except OSError:
                pass
        return {'restored': sorted(restored), 'deleted': sorted(deleted), 'snapshot': False}

    def own_mutex(self):
        """A client started without antprox (the test server, tools/testserver/run.py start) gets a mutex name of its
        own however it runs: retail's copy and the exact image's too (prepare() leaves those alone, as antprox renames
        the mutex in memory for the retail build it knows, and knows it by its bytes). Their renamed copy is stamped
        a second older than the source, so the next prepare() copies the original back. ENB_OWN_MUTEX=0: not renamed
        (one such client at a time). Returns the name (None: not renamed)."""
        if self.name and os.environ.get('ENB_OWN_MUTEX', '1') != '0':
            return self._own_mutex(keep_time=not self.retail)
        return None

    _MUTEX_RE = re.compile(rb'enb_mutex_(?:lock|[0-9a-f]{4})\x00')
    _launches = 0

    def _own_mutex(self, keep_time=True):
        """The instance's copy of the exe gets a mutex name of its own (same length) for this launch, so several
        clients run side by side: WinMain refuses to start while another process holds its mutex ("Earth & Beyond is
        already running." and exit). A new name at every launch, one no live process holds (an older client of the
        same instance, or the Program Compatibility Assistant's relaunch of one, can never block the next). Only the
        copy is changed: the string is read by WinMain's CreateMutexA (0x526E3D) alone, and nothing a test compares
        holds it. Returns the name, also kept as self.mutex_name."""
        with open(self.exe, 'rb') as f:
            data = f.read()
        found = self._MUTEX_RE.findall(data)
        if len(found) != 1:
            print(f'{self.exe}: the mutex name found {len(found)} times: left alone '
                  f'(a second client will refuse to start)', flush=True)
            return None
        Inst._launches += 1
        for i in range(64):
            seed = f'{self.name}-{os.getpid()}-{time.time_ns()}-{Inst._launches}-{i}'.encode()
            name = b'enb_mutex_' + hashlib.sha1(seed).hexdigest()[:4].encode()
            if name + b'\x00' != found[0] and not mutex_exists(name.decode()):
                break
        st = os.stat(self.exe)
        with open(self.exe, 'wb') as f:
            f.write(data.replace(found[0], name + b'\x00'))
        # _copy compares size and time: kept, no recopy next run; else one second off, so prepare recopies
        mtime = st.st_mtime if keep_time else st.st_mtime - 1
        os.utime(self.exe, (st.st_atime, mtime))
        self.mutex_name = name.decode()
        return self.mutex_name

    def kill_stale(self):
        """Every client.exe still running from this instance's folder (an earlier run's left behind, or a
        relaunch of one by the Program Compatibility Assistant) is killed before a new one starts; [pids]."""
        if not self.base:
            return []
        stale = running_from(self.base)
        for p in stale:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(p)], capture_output=True)
        if stale:
            end = time.time() + 15
            while running_from(self.base) and time.time() < end:
                time.sleep(0.25)
            print(f'instance {self.name}: killed {len(stale)} client(s) still running from an earlier run '
                  f'(pid {", ".join(map(str, stale))})', flush=True)
        return stale

    def use_proxy(self, env, out, input=False, tag=False):
        """Copies the d3d8shot proxy beside the exe and sets its environment (the log and shots go to out): the
        virtual input when input, else the cursor guard for an instance. Returns the proxy's path (remove it after
        the run). Under D3D8SHOT_CLOCK=virtual* the env also gets the clock layer's per-exe switches
        (detswitches.py) for the exe about to start; det_switches is the line that says what."""
        if not os.path.exists(PROXY):
            raise SystemExit(f'{PROXY} missing: python tools/harness/run_reference.py build')
        proxy = os.path.join(self.dir, 'd3d8.dll')
        if os.path.exists(proxy) and self.dir == RELEASE:
            raise SystemExit(f'{proxy} exists already: not ours, not overwritten')
        shutil.copyfile(PROXY, proxy)
        env['D3D8SHOT_DIR'] = out
        env.pop('D3D8SHOT_MSGPORT', None)
        env['D3D8SHOT_NOREGISTER'] = '1'     # D249: the client's DllRegisterServer call for BrowserEngine.dll does nothing
        title = self.window_tag
        if title:
            env['D3D8SHOT_TITLE_TAG'] = title
        elif self.tag_given is not None:     # --tag "": none; an unknown exe keeps one set by hand
            env.pop('D3D8SHOT_TITLE_TAG', None)
        self.det_switches = None
        import userroots
        userroots.display_config(env, title, self.retail, USER_ROOT_KINDS, det=detswitches.virtual(env))
        if detswitches.virtual(env):
            # the virtual clock's wall time is UTC, but the client's CRT reads its time zone (__tzset) before
            # d3d8.dll and the layer load: without TZ, time() would run the host's bias ahead of ftime() and CORD's
            # idle count (time(0) - LastReceive_) start past 15 s, the chat panel's lag light on
            # (docs/determinism-census.md, the world's residues 2 and 5)
            env.setdefault('TZ', 'UTC0')
            # the addresses of the barriers, the lock spin and Get_Milliseconds' origin, of this exe
            self.det_switches = detswitches.apply(env, self.src_exe)
            print(self.det_switches, flush=True)
        else:
            line = live_state_hook(env, self.src_exe)
            if line:
                print(line, flush=True)
        if input:
            env['D3D8SHOT_INPUT'] = '1'
            if tag:
                env['D3D8SHOT_INPUT_TAG'] = '1'
                # only replayed input reaches the client: it never activates a window, captures the mouse or shows
                # a window on a monitor (d3d8shot.c Hook_Desktop; deskguard.py). D3D8SHOT_DESKTOP=on keeps it there.
                env.setdefault('D3D8SHOT_DESKTOP', 'off')
        elif self.name:
            env['D3D8SHOT_CURSOR'] = 'off'
        return proxy

    def use_native(self, env, out, input=False, tag=False):
        """Native binding (contract 1.8 C-ACT-2, C-PRC-8, C-CLK-6, TB-3): copies NO proxy DLLs (d3d8.dll / mss32.dll),
        removes any leftover proxy DLLs from the instance so -HARNESS and shim proxies are never mixed in one process,
        and sets the native harness environment keys without detswitches.apply or live_state_hook. Refused for retail
        and client-exact. Returns None (no proxy path to remove at close)."""
        import errbox
        import userroots
        if userroots._is_retail_kind(self.window_tag, self.retail) or runs_as_retail(self.src_exe):
            raise SystemExit('clientrun: native binding refused for retail / client-exact (shim-only binaries)')
        errbox.none()       # a crash that reaches no handler ends the client, never waits for a click
        proxy = os.path.join(self.dir, 'd3d8.dll')
        if os.path.exists(proxy):
            if self.dir == RELEASE:
                raise SystemExit(f'{proxy} exists in shared release folder: cannot run native binding beside d3d8.dll')
            _remove_file(proxy)
        self.unuse_movie_log()
        mss32r = os.path.join(self.dir, 'mss32r.dll')
        mss32 = os.path.join(self.dir, 'Mss32.dll')
        src_mss = os.path.join(self.source, 'Mss32.dll')
        if os.path.exists(mss32r):
            if os.path.isfile(src_mss):
                shutil.copy2(src_mss, mss32)
                _remove_file(mss32r)
            else:
                os.replace(mss32r, mss32)
        elif os.path.isfile(AUDIO_PROXY) and os.path.isfile(mss32) and _sha256_file(mss32) == _sha256_file(AUDIO_PROXY):
            if os.path.isfile(src_mss):
                shutil.copy2(src_mss, mss32)
            else:
                _remove_file(mss32)
        env['D3D8SHOT_DIR'] = out
        title = self.window_tag
        if title:
            env['D3D8SHOT_TITLE_TAG'] = title
        elif self.tag_given is not None:
            env.pop('D3D8SHOT_TITLE_TAG', None)
        self.det_switches = None
        env.setdefault('TZ', 'UTC0')
        data_dir = (os.path.join(self.base, 'Data') if self.base
                    else (self.data_root or os.path.join(os.path.dirname(self.source), 'Data')))
        env.setdefault('ENB_DATA_ROOT', os.path.abspath(data_dir))
        userroots.display_config(env, title, self.retail, USER_ROOT_KINDS, det=detswitches.virtual(env), native=True)
        if input:
            env['D3D8SHOT_INPUT'] = '1'
            if tag:
                env['D3D8SHOT_INPUT_TAG'] = '1'
                env.setdefault('D3D8SHOT_DESKTOP', 'off')
        return None

    def use_draw_proxy(self, env, out):
        """--draw-proxy (README.md, "The log-only d3d8 proxy"): after use_native, the log-only d3d8 proxy beside the
        exe as d3d8.dll, with D3D8LOG_DIR=out, where the client's D3D8Log_Frame calls put dev_NAME_<frame>.json.
        Instance only; refused for retail and client-exact. Returns its path (remove it after the run)."""
        import userroots
        if userroots._is_retail_kind(self.window_tag, self.retail) or runs_as_retail(self.src_exe):
            raise SystemExit('clientrun: the draw proxy is refused for retail / client-exact (native runs only)')
        if self.dir == RELEASE:
            raise SystemExit('clientrun: the draw proxy needs an instance (never the shared release folder)')
        if not os.path.exists(DRAW_PROXY):
            raise SystemExit(f'{DRAW_PROXY} missing: python tools/harness/run_reference.py build-log')
        proxy = os.path.join(self.dir, 'd3d8.dll')
        shutil.copyfile(DRAW_PROXY, proxy)
        env['D3D8LOG_DIR'] = os.path.abspath(out)
        return proxy

    def use_audio_log(self, env, log, passive=False):
        """The mss32log proxy (test-plan C2, tools/harness/mss32log.c, built by audiolog.py build): the source's
        Mss32.dll copied beside the exe as mss32r.dll, the proxy over Mss32.dll, MSS32LOG_FILE=log (log None: the
        proxy without its log, which still counts the audio items for the state log, contract C-STA-1). An instance
        only (never the shared release folder); unuse_audio_log puts the real DLL back.

        passive (e2e --audio-observer, an experiment, native binding only): MSS32LOG_PASSIVE=1 and the log in
        MSS32OBSERVER_FILE; MSS32LOG_FILE is left as it is, the native client's own audio log. Without passive both
        passive variables are removed from env, so one a person left set cannot turn an ordinary run passive."""
        if not self.name:
            raise SystemExit('the audio log needs --instance (it replaces the instance\'s Mss32.dll)')
        if not os.path.exists(AUDIO_PROXY):
            raise SystemExit(f'{AUDIO_PROXY} missing: python tools/harness/audiolog.py build')
        shutil.copyfile(os.path.join(self.source, 'Mss32.dll'), os.path.join(self.dir, 'mss32r.dll'))
        shutil.copyfile(AUDIO_PROXY, os.path.join(self.dir, 'Mss32.dll'))
        if passive:
            env['MSS32LOG_PASSIVE'] = '1'
            env['MSS32OBSERVER_FILE'] = log
            return
        env.pop('MSS32LOG_PASSIVE', None)
        env.pop('MSS32OBSERVER_FILE', None)
        if log:
            env['MSS32LOG_FILE'] = log
        else:
            env.pop('MSS32LOG_FILE', None)

    def unuse_audio_log(self):
        """The real Mss32.dll back in the instance (prepare would restore it too: its size differs)."""
        if self.name and os.path.exists(os.path.join(self.dir, 'mss32r.dll')):
            shutil.copy2(os.path.join(self.source, 'Mss32.dll'), os.path.join(self.dir, 'Mss32.dll'))
            os.remove(os.path.join(self.dir, 'mss32r.dll'))

    def use_movie_log(self, env, log):
        """The binkw32log proxy (test-plan C16, tools/harness/binkw32log.c, built by movielog.py build): the
        instance's binkw32.dll (the release folder's, or the one laid over it from beside the exe) moved into
        binkw32real\\ under its own name, the proxy over binkw32.dll, BINKW32LOG_FILE=log. Only e2e --movie calls it.
        An instance only (never the shared release folder); unuse_movie_log puts the DLL back."""
        if not self.name:
            raise SystemExit('the movie log needs --instance (it replaces the instance\'s binkw32.dll)')
        if not os.path.exists(MOVIE_PROXY):
            raise SystemExit(f'{MOVIE_PROXY} missing: python tools/harness/movielog.py build')
        self.unuse_movie_log()                          # an earlier run's proxy left behind
        target = os.path.join(self.dir, 'binkw32.dll')
        real = os.path.join(self.dir, MOVIE_REAL_DIR, 'binkw32.dll')
        os.makedirs(os.path.dirname(real), exist_ok=True)
        shutil.copy2(target, real + '.tmp')             # whole or not there: a run stopped here leaves no half DLL
        os.replace(real + '.tmp', real)
        shutil.copyfile(MOVIE_PROXY, target)
        env['BINKW32LOG_FILE'] = log

    def unuse_movie_log(self):
        """The instance's own binkw32.dll back over the proxy, checked by hash, and binkw32real\\ removed; nothing to
        do without that folder. Called at a session's close, and by prepare() and use_native() for what a crashed
        --movie run left."""
        if not self.name:
            return
        folder = os.path.join(self.dir, MOVIE_REAL_DIR)
        if not os.path.isdir(folder):
            return
        target = os.path.join(self.dir, 'binkw32.dll')
        real = os.path.join(folder, 'binkw32.dll')
        if not os.path.isfile(real):                    # stopped before the move: the target is still the game's
            real = os.path.join(self.source, 'binkw32.dll')
        want = _sha256_file(real)
        if not os.path.isfile(target) or _sha256_file(target) != want:
            shutil.copy2(real, target)
            if _sha256_file(target) != want:
                raise OSError(f'{target}: the real binkw32.dll was not put back')
        shutil.rmtree(folder)

    # Data\client's folders the instance gets its own copy of (antprox writes ini\auth.ini); the rest are junctions
    OWN = {'ini', 'output'}

    def _data(self):
        shared = self.data_root or os.path.join(os.path.dirname(self.source), 'Data')
        mine = os.path.join(self.base, 'Data')
        for top in os.listdir(shared):
            src, dst = os.path.join(shared, top), os.path.join(mine, top)
            if top.lower() != 'client' or not os.path.isdir(src):
                self._link(src, dst)
                continue
            os.makedirs(dst, exist_ok=True)
            for f in os.listdir(src):
                a, b = os.path.join(src, f), os.path.join(dst, f)
                if f.lower() in self.OWN and os.path.isdir(a):
                    if not os.path.exists(b):
                        shutil.copytree(a, b)
                else:
                    self._link(a, b)

    @staticmethod
    def _link(src, dst):
        """A junction to the shared folder src (a copy for a file), once; a junction that leads elsewhere (the
        shared data after a read-only run's copy, or the other way) is unlinked (never followed) and made again."""
        if os.path.lexists(dst):
            if not (os.path.isdir(src) and _is_link(dst)):
                return
            try:
                there = os.readlink(dst)
            except OSError:
                return
            if there.startswith('\\\\?\\'):
                there = there[4:]
            if os.path.normcase(os.path.abspath(there)) == os.path.normcase(os.path.abspath(src)):
                return
            os.rmdir(dst)                                    # the link only
        if os.path.isdir(src):
            r = subprocess.run(['cmd', '/c', 'mklink', '/J', dst, src], capture_output=True, text=True)
            if r.returncode:
                raise SystemExit(f'mklink /J {dst} {src}: {r.stdout}{r.stderr}')
        else:
            shutil.copy2(src, dst)

    @staticmethod
    def _copy(src, dst):
        a, b = os.stat(src), os.stat(dst) if os.path.exists(dst) else None
        if b is None or a.st_size != b.st_size or int(a.st_mtime) != int(b.st_mtime):
            shutil.copy2(src, dst)

    def shots_dir(self, prefix=''):
        tag = (self.name + '-' if self.name else '') + prefix
        return os.path.join(SHOTS, tag + time.strftime('%H%M%S'))


def descendants(pid):
    """(PID, image name) of every process below pid (Toolhelp32); pid None: every process."""
    class PE(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('pid', wintypes.DWORD),
                    ('heap', ctypes.c_void_p), ('mod', wintypes.DWORD), ('threads', wintypes.DWORD),
                    ('ppid', wintypes.DWORD), ('pri', wintypes.LONG), ('flags', wintypes.DWORD),
                    ('exe', ctypes.c_char * 260)]
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k.CreateToolhelp32Snapshot(2, 0)
    procs = []
    e = PE()
    e.dwSize = ctypes.sizeof(PE)
    ok = k.Process32First(snap, ctypes.byref(e))
    while ok:
        procs.append((e.pid, e.ppid, e.exe.decode('latin1').lower()))
        ok = k.Process32Next(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    if pid is None:                                     # every process
        return [(p, name) for p, _, name in procs]
    found, todo = [], [pid]
    while todo:
        cur = todo.pop()
        for p, pp, name in procs:
            if pp == cur and p != cur:
                found.append((p, name))
                todo.append(p)
    return found


def digest(inst=None, out=None):
    """stubs.log (an older stand-in exe's), the d3d8shot proxy's CRASH: lines (OUT/d3d8shot.log: first chance,
    the first named from the map) and _except.txt."""
    inst = inst or Inst()
    LOG, MAP, EXCEPT = inst.log, inst.map, inst.exc
    syms = symbolize.load(MAP) if os.path.exists(MAP) else []
    proxy_crashes(os.path.join(out, 'd3d8shot.log') if out else None, syms)
    if not os.path.exists(LOG):
        print_except(EXCEPT)
        return
    lines = [l.rstrip('\n') for l in open(LOG, encoding='latin1')]
    out, last, count = [], None, 0
    for line in lines + [None]:
        if line == last:
            count += 1
            continue
        if last is not None:
            out.append(last + (f'   x{count}' if count > 1 else ''))
        last, count = line, 1
    named = False
    for line in out:
        print(line)
        if line.startswith('CRASH:') and syms and not named:     # the first: later ones come from the report's own probing
            named = True
            for v in symbolize.crash_addrs(line)[:11]:
                print(f'    {v:08X} {symbolize.name_of(syms, v)}')
    print_except(EXCEPT)


def proxy_crashes(log, syms):
    """The d3d8shot proxy's CRASH: / CRASH regs: lines (d3d8shot.c Safe_Crash_Log, first chance: a fault the client
    then handles itself shows too); the first CRASH: line's addresses named from the map."""
    if not log or not os.path.exists(log):
        return
    named = False
    for line in open(log, encoding='latin1'):
        text = symbolize.crash_line(line) or (line.split(None, 1)[1].rstrip() if ' CRASH regs:' in line else None)
        if not text:
            continue
        print('d3d8shot.log:', text[:300])
        if text.startswith('CRASH:') and syms and not named:
            named = True
            for v in symbolize.crash_addrs(text)[:11]:
                print(f'    {v:08X} {symbolize.name_of(syms, v)}')


def print_except(path):
    """The first lines of the client's exception report, _except.txt (none: the run raised none)."""
    if os.path.exists(path):
        print('_except.txt:')
        for line in open(path, encoding='latin1').read().splitlines()[:4]:
            print('   ', line)
    else:
        print('no _except.txt')


WM = {'move': 0x200, 'ldown': 0x201, 'lup': 0x202, 'rdown': 0x204, 'rup': 0x205,
      'keydown': 0x100, 'keyup': 0x101, 'char': 0x102}


def read_input(path):
    steps = []
    for line in open(path, encoding='utf-8'):
        line = line.rstrip('\n')
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        t, op, rest = (line.split(None, 2) + ['', ''])[:3]
        steps.append((int(t), op, rest))
    return sorted(steps, key=lambda s: s[0])


def find_window(pid, skip_dialogs=False):
    """The process's first visible window, or None. Off Windows 0, "no handle": input reaches the client by its queue."""
    if os.name != 'nt':
        return 0
    user32 = ctypes.windll.user32
    found = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            k = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, k, 64)
            if not (skip_dialogs and k.value == '#32770'):      # the retail client's terms box
                found.append(hwnd)
        return True
    user32.EnumWindows(proc(cb), 0)
    return found[0] if found else None


# keys a keyboard sends with lParam's extended bit (24): the client's w32kbd.cpp reads the scan code and that bit,
# and an arrow without it is the numpad's (sp_flight 2026-11-21: Left with lParam 1 turned nothing)
EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x6F, 0x90, 0xA3, 0xA5}


# MapVirtualKeyW(vk, 0) on the US layout, every key that has a scan code there. Never asked of the system: it answers by
# the active layout, and the same scenario then types other keys (2027-01-01: '/' as Shift+7 on a Spanish layout, and the
# Shift turned the client's camera). C-HST-3: the layout is the US one.
SCAN_CODES = {0x03: 70, 0x08: 14, 0x09: 15, 0x0C: 76, 0x0D: 28, 0x10: 42, 0x11: 29, 0x12: 56, 0x14: 58, 0x1B: 1,
              0x20: 57, 0x21: 73, 0x22: 81, 0x23: 79, 0x24: 71, 0x25: 75, 0x26: 72, 0x27: 77, 0x28: 80, 0x2C: 84,
              0x2D: 82, 0x2E: 83, 0x2F: 99, 0x5B: 91, 0x5C: 92, 0x5D: 93, 0x5F: 95,
              0x60: 82, 0x61: 79, 0x62: 80, 0x63: 81, 0x64: 75, 0x65: 76, 0x66: 77, 0x67: 71, 0x68: 72, 0x69: 73,
              0x6A: 55, 0x6B: 78, 0x6D: 74, 0x6E: 83, 0x6F: 53, 0x7A: 87, 0x7B: 88,
              **{0x7C + i: 100 + i for i in range(11)}, 0x87: 118, 0x90: 69, 0x91: 70,
              0xA0: 42, 0xA1: 54, 0xA2: 29, 0xA3: 29, 0xA4: 56, 0xA5: 56, 0xA6: 106, 0xA7: 105, 0xA8: 103, 0xA9: 104,
              0xAA: 101, 0xAB: 102, 0xAC: 50, 0xAD: 32, 0xAE: 46, 0xAF: 48, 0xB0: 25, 0xB1: 16, 0xB2: 36, 0xB3: 34,
              0xB4: 108, 0xB5: 109, 0xB6: 107, 0xB7: 33,
              0xBA: 39, 0xBB: 13, 0xBC: 51, 0xBD: 12, 0xBE: 52, 0xBF: 53, 0xC0: 41, 0xC1: 115, 0xC2: 126,
              0xDB: 26, 0xDC: 43, 0xDD: 27, 0xDE: 40, 0xE2: 86, 0xE9: 113, 0xEA: 92, 0xEB: 123, 0xED: 111, 0xEE: 90,
              0xF1: 91, 0xF3: 95, 0xF5: 94, 0xF9: 93, 0xFB: 98,
              0x30: 11, **{0x31 + i: 2 + i for i in range(9)}, **{0x70 + i: 59 + i for i in range(10)},
              **{ord(c): 16 + i for i, c in enumerate('QWERTYUIOP')},
              **{ord(c): 30 + i for i, c in enumerate('ASDFGHJKL')},
              **{ord(c): 44 + i for i, c in enumerate('ZXCVBNM')}}


def scan_code(vk):
    """The key's scan code on the US layout; 0 for a key without one, as MapVirtualKeyW answers."""
    return SCAN_CODES.get(vk, 0)


# VkKeyScanW on the US layout: each sign's VK, alone and with Shift (letters and digits are their own VK)
CHAR_KEYS = {' ': 0x20, ';': 0xBA, '=': 0xBB, ',': 0xBC, '-': 0xBD, '.': 0xBE, '/': 0xBF, '`': 0xC0, '[': 0xDB, '\\': 0xDC,
             ']': 0xDD, "'": 0xDE}
SHIFT_KEYS = {':': 0xBA, '+': 0xBB, '<': 0xBC, '_': 0xBD, '>': 0xBE, '?': 0xBF, '~': 0xC0, '{': 0xDB, '|': 0xDC,
              '}': 0xDD, '"': 0xDE, **{c: 0x30 + i for i, c in enumerate(')!@#$%^&*(')}}


def char_key(ch):
    """(VK, with shift) of the key that types CH on the US layout, whatever layout the system has; a character that
    layout cannot type is refused."""
    if ch.isascii() and ch.isalnum():
        return ord(ch.upper()), ch.isupper()
    if ch in CHAR_KEYS:
        return CHAR_KEYS[ch], False
    if ch in SHIFT_KEYS:
        return SHIFT_KEYS[ch], True
    raise ValueError(f'{ch!r}: no key types it on the US layout (clientrun.CHAR_KEYS, SHIFT_KEYS)')


US_LAYOUT = 0x04090409
WM_INPUTLANGCHANGEREQUEST = 0x50
LAYOUT_SECONDS = 15     # the longest wait for the client's thread to take it


class ClientLayout:
    """The keyboard layout of the client's own thread, which turns the posted keys into text (ToAscii, 0x42EB80). It
    starts with the session's layout; C-HST-3 wants the US one. Another is changed by a WM_INPUTLANGCHANGEREQUEST
    posted to the client's window alone: nothing here loads or activates a layout. That a session on another layout
    keeps it is expected, not yet seen; state() logs it. Off Windows, and without a window, there is nothing to do."""

    def __init__(self, hwnd, user32=None):
        self.hwnd = hwnd
        self.user32 = user32 or (_layout_user32() if hwnd and os.name == 'nt' else None)

    def _of(self, hwnd):
        """The low 32 bits of the layout handle of a window's thread, or None: no window, or it is gone"""
        thread = self.user32.GetWindowThreadProcessId(hwnd, None) if self.user32 and hwnd else 0
        return (self.user32.GetKeyboardLayout(thread) or 0) & 0xFFFFFFFF if thread else None

    def ready(self):
        """True when keys can be typed: the thread has the US layout, or there is none to ask"""
        return self._of(self.hwnd) in (None, US_LAYOUT)

    def state(self):
        """For the log: the client's layout, and that of the window in front (the person's), which must not change"""
        say = lambda v: 'none' if v is None else f'0x{v:08X}'
        front = self._of(self.user32.GetForegroundWindow()) if self.user32 else None
        return f'client {say(self._of(self.hwnd))}, window in front {say(front)}'

    def ask(self):
        """Asks the client's thread for the US layout: None, or the reason it cannot be had"""
        n = self.user32.GetKeyboardLayoutList(0, None)
        loaded = (ctypes.c_void_p * n)()
        self.user32.GetKeyboardLayoutList(n, loaded)
        us = next((h for h in loaded if (h or 0) & 0xFFFFFFFF == US_LAYOUT), None)
        if us is None:
            return self.refusal('the US layout is not loaded in this session, and the harness does not add one')
        self.user32.PostMessageW(self.hwnd, WM_INPUTLANGCHANGEREQUEST, 0, us)
        return None

    def take(self, poll, note, seconds=LAYOUT_SECONDS):
        """Before an input step: returns None once the client's thread has the US layout, at once when it has it already.
        Otherwise asks for it and waits, with poll() between the looks; the reason when poll() gives one, when there is
        no US layout or when the thread has not taken it within SECONDS."""
        if self.ready():
            return None
        note(f'keyboard layout: {self.state()}: asked for the US one')
        why, end = self.ask(), time.time() + seconds
        while not why and not self.ready():
            why = poll() or (self.refusal() if time.time() > end else None)
            time.sleep(0.02)
        if not why:
            note(f'keyboard layout: {self.state()}')
        return why

    def refusal(self, why='the client did not take the US layout'):
        return f'keyboard layout: {why} ({self.state()}). No result: run again with the US layout active'


def _layout_user32():
    u = ctypes.WinDLL('user32')        # its own instance: these argtypes stay here
    u.GetForegroundWindow.restype = ctypes.c_void_p
    u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.GetKeyboardLayout.argtypes, u.GetKeyboardLayout.restype = [wintypes.DWORD], ctypes.c_void_p
    u.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.c_void_p]
    u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    return u


def key_lparam(vk, up=False):
    """A key message's lParam as the keyboard gives it: repeat 1, the scan code, the extended bit, up's bits 30-31."""
    lp = 1 | (scan_code(vk) << 16) | ((1 << 24) if vk in EXTENDED_VKS else 0)
    return lp | (3 << 30) if up else lp


# Modifier keys and chords (test-plan C6, IN-01). client.exe reads the modifiers only through user32: its key
# handler 0x4307A0 (w32kbd.cpp, registered for WM_KEYDOWN / WM_KEYUP / WM_SYSKEYDOWN / WM_SYSKEYUP) asks
# GetKeyState(VK_SHIFT / VK_CONTROL / VK_MENU) while the key's message is dispatched, its key test 0x430CA0
# GetAsyncKeyState, the mouse's 0x4314C0 GetKeyState; ToAscii (0x42EB80) gets a key state array built from the
# event's flags; no DirectInput, no GetKeyboardState. The d3d8shot proxy answers both from the key messages it
# passed on (In_Take), so a chord is the modifier's own key-down first, as a keyboard sends it.
VK_SHIFT, VK_CONTROL, VK_MENU = 0x10, 0x11, 0x12
MODIFIERS = {'shift': VK_SHIFT, 'ctrl': VK_CONTROL, 'control': VK_CONTROL, 'alt': VK_MENU}
# names a scenario may give a key (case ignored); besides these a letter is its own key and a number is a VK
# (decimal or 0x hex, as before: the digit keys are 0x30-0x39). The punctuation is control_keys.ini's list (its
# header), on the US layout.
KEY_NAMES = dict(MODIFIERS, backspace=0x08, tab=0x09, enter=0x0D, pause=0x13, caps=0x14, esc=0x1B,
                 escape=0x1B, space=0x20, pgup=0x21, pgdn=0x22, end=0x23, home=0x24, left=0x25, up=0x26,
                 right=0x27, down=0x28, ins=0x2D, insert=0x2D, delete=0x2E, numlock=0x90, scroll=0x91,
                 **{'return': 0x0D, 'del': 0x2E, "'": 0xDE, '-': 0xBD, ',': 0xBC, '.': 0xBE, '/': 0xBF,
                    '[': 0xDB, '\\': 0xDC, ']': 0xDD, '`': 0xC0, '=': 0xBB, ';': 0xBA},
                 **{f'f{i}': 0x6F + i for i in range(1, 25)}, **{f'num{i}': 0x60 + i for i in range(10)})
WM_SYSKEYDOWN, WM_SYSKEYUP = 0x104, 0x105


def parse_keys(spec):
    """'shift+i' -> [0x10, 0x49]: the keys of a chord in the order they go down. ValueError when a part is no key
    or a key is named twice."""
    vks = []
    for part in spec.split('+'):
        p = part.lower()
        if p in KEY_NAMES:
            vk = KEY_NAMES[p]
        elif len(p) == 1 and 'a' <= p <= 'z':
            vk = ord(p.upper())
        else:
            try:
                vk = int(p, 0)
            except ValueError:
                raise ValueError(f'{part!r} is no key (a name, a letter, or a VK number)')
            if not 0 < vk < 0xFF:
                raise ValueError(f'{part!r}: a VK is 1 to 254')
        if vk in vks:
            raise ValueError(f'{spec!r} names 0x{vk:02X} twice')
        vks.append(vk)
    return vks


def key_name(vk):
    """A VK as a scenario would write it."""
    for n, v in KEY_NAMES.items():
        if v == vk and n not in ('control', 'escape', 'insert', 'del'):
            return n
    return chr(vk).lower() if 0x41 <= vk <= 0x5A else f'0x{vk:02X}'


def key_message(vk, up, held):
    """(message, lParam) of one key going down or up as a keyboard sends it. held: the keys down before this edge
    (a key-down of a key already in it is an auto-repeat: lParam bit 30). Alt down (or Alt itself going down)
    without Ctrl gives WM_SYSKEYDOWN / WM_SYSKEYUP, and lParam's context bit 29 is set while Alt is down (Alt's own
    key-up: WM_SYSKEYUP with bit 29 clear); everything else WM_KEYDOWN / WM_KEYUP."""
    lp = key_lparam(vk, up)
    if not up and vk in held:
        lp |= 1 << 30
    others = set(held) - {vk}
    if VK_MENU in others or (vk == VK_MENU and not up):
        lp |= 1 << 29
    ctrl = VK_CONTROL in others or (vk == VK_CONTROL and not up)
    sys_ = (VK_MENU in others or vk == VK_MENU) and not ctrl
    if up:
        return (WM_SYSKEYUP if sys_ else WM['keyup']), lp
    return (WM_SYSKEYDOWN if sys_ else WM['keydown']), lp


def chord_edges(vks):
    """A chord's edges [(vk, up)]: each key down in order, then up in the reverse order."""
    return [(vk, False) for vk in vks] + [(vk, True) for vk in reversed(vks)]


def key_messages(edges, held):
    """[(message, vk, lParam)] for edges [(vk, up)], held (a set: the keys down before) updated as they go."""
    out = []
    for vk, up in edges:
        msg, lp = key_message(vk, up, held)
        out.append((msg, vk, lp))
        if up:
            held.discard(vk)
        else:
            held.add(vk)
    return out


HELD = set()            # the keys clientrun's own --input steps hold down (keydown / keyup)


def _poster(hwnd):
    user32 = ctypes.windll.user32
    return lambda m, w, l: user32.PostMessageW(hwnd, m, w, l)


def post_keys(hwnd, edges, held, tag=False, gap=0.05, send=None, pause=None):
    """Posts a chord's or a held key's edges [(vk, up)], gap seconds apart, the way a keyboard sends them; held
    (the caller's set of the keys down) is updated. send / pause: see post_step."""
    send = send or _poster(hwnd)
    pause = pause or time.sleep
    t = TAG if tag else 0
    for k, (msg, vk, lp) in enumerate(key_messages(edges, held)):
        if k:
            pause(gap)
        send(msg, vk | t, lp)


TAG = 0x5043 << 16      # tools/harness/d3d8shot.c's IN_TAG: the high word of a replayed message's wParam


def plan_step(op, rest, tag=False, held=None):
    """post_step without posting: [(seconds after the message before, message, wParam, lParam)] (framesched.py)."""
    out, gap = [], [0.0]

    def send(m, w, l):
        out.append((gap[0], m, w, l))
        gap[0] = 0.0

    def pause(secs):
        gap[0] += secs

    post_step(None, op, rest, tag, held, send, pause)
    return out


def post_step(hwnd, op, rest, tag=False, held=None, send=None, pause=None):
    """Posts one input step. tag: wParam's high word carries TAG (the d3d8shot proxy strips it and logs the message
    as 'replayed'; with D3D8SHOT_INPUT_TAG=1 it drops untagged input, a person's)."""
    t = TAG if tag else 0
    send = send or _poster(hwnd)
    pause = pause or time.sleep
    post = lambda m, w, l: send(m, w | t, l)
    if op in ('move', 'click', 'rclick'):
        x, y = (int(v) for v in rest.split()[:2])
        lp = (y << 16) | (x & 0xFFFF)
        post(WM['move'], 0, lp)
        if op != 'move':
            down, up, mk = (('ldown', 'lup', 1) if op == 'click' else ('rdown', 'rup', 2))
            pause(0.05)
            post(WM[down], mk, lp)
            pause(0.05)
            post(WM[up], 0, lp)
    elif op in ('down', 'up'):
        x, y = (int(v) for v in rest.split()[:2])
        lp = (y << 16) | (x & 0xFFFF)
        post(WM['move'], 0 if op == 'down' else 1, lp)
        pause(0.05)
        post(WM['ldown'] if op == 'down' else WM['lup'], 1 if op == 'down' else 0, lp)
    elif op in ('key', 'keydown', 'keyup'):
        # key SPEC: a key or a chord (shift+i), each key down in order, up in reverse; keydown / keyup SPEC: those
        # keys only pressed / only let go, in the order written (held across steps in `held`)
        vks = parse_keys(rest.split()[0])
        edges = (chord_edges(vks) if op == 'key' else [(vk, op == 'keyup') for vk in vks])
        post_keys(hwnd, edges, HELD if held is None else held, tag, send=send, pause=pause)
    elif op == 'text':
        for ch in rest:
            vk, shift = char_key(ch)
            if shift:
                post(WM['keydown'], 0x10, 1 | (scan_code(0x10) << 16))
            post_step(hwnd, 'key', str(vk), tag, held, send, pause)
            if shift:
                post(WM['keyup'], 0x10, 1 | (scan_code(0x10) << 16) | (3 << 30))
            pause(0.03)
    else:
        raise SystemExit(f'--input: unknown step {op!r}')


def click_agree(pid, seconds, offscreen=False):
    """The retail client's terms box: BM_CLICK to its "I Agree" button (the dialog's own input, no screen access).
    offscreen: the box is first moved past the right edge of the virtual screen, not activated (it comes before the
    d3d8shot proxy is loaded, whose D3D8SHOT_DESKTOP=off keeps the later windows there)."""
    user32 = ctypes.windll.user32
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    end = time.time() + seconds
    while time.time() < end:
        hits = []

        def cb(h, _):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(owner))
            k = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(h, k, 64)
            if owner.value == pid and k.value == '#32770' and user32.IsWindowVisible(h):
                hits.append(h)
            return True
        user32.EnumWindows(proc(cb), 0)
        for h in hits:
            b = user32.FindWindowExW(h, None, 'Button', 'I Agree')
            if b:
                if offscreen:
                    right = user32.GetSystemMetrics(76) + user32.GetSystemMetrics(78)
                    # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS
                    user32.SetWindowPos(wintypes.HWND(h), None, right + 64, 0, 0, 0, 0x1 | 0x4 | 0x10 | 0x4000)
                time.sleep(0.5)
                if offscreen:
                    # the box is not active (the client is launched not to take the foreground), and BM_CLICK may
                    # fail on an inactive dialog: the button's own notification, as its click would send it
                    cid = user32.GetDlgCtrlID(wintypes.HWND(b))
                    user32.PostMessageW(wintypes.HWND(h), 0x0111, cid & 0xFFFF, b)    # WM_COMMAND, BN_CLICKED (0)
                else:
                    user32.PostMessageW(b, 0x00F5, 0, 0)       # BM_CLICK
                print(f'clicked I Agree (dialog 0x{h:X})', flush=True)
                return
        time.sleep(0.01 if offscreen else 0.3)
    print('terms box not seen: no "I Agree" click' + (' (with the audio proxy it is answered before it opens: '
                                                      'early_dialogs.log)' if offscreen else ''), flush=True)


def run(seconds, fullscreen, args, shots=None, steps=None, inst=None, messages=False, restore=True):
    inst = inst or Inst()
    inst.prepare(restore=restore)
    RELEASE, EXE = inst.dir, inst.exe
    env = dict(os.environ)
    proxy = None
    hooks = True        # the proxy, always: shots, the virtual input, an instance's cursor guard, no DllRegisterServer (D249)
    if hooks or messages:
        out = inst.shots_dir()
        os.makedirs(out, exist_ok=True)
    if hooks:
        proxy = inst.use_proxy(env, out, input=bool(steps))
        if shots:
            env['D3D8SHOT_FRAMES'] = shots
    listener = None
    if messages:
        args = ['-ENABLE_MESSAGES'] + list(args)
        print(f'message port {message_port(env, out)}', flush=True)
    import rampguard
    rampguard.ensure()
    try:
        p = subprocess.Popen([EXE] + list(args), cwd=RELEASE, env=env)
        print(f'client pid {p.pid}, window tag {env.get("D3D8SHOT_TITLE_TAG") or "none"}', flush=True)
        if messages:
            listener = start_listener(p.pid, out, seconds + 5)
        start = time.time()
        end = start + seconds
        hwnd, t0, pending, refused = None, None, list(steps or []), None
        while time.time() < end and p.poll() is None:
            if pending and hwnd is None:
                hwnd = find_window(p.pid)
                if hwnd:
                    print(f'input: window 0x{hwnd:X} at {time.time() - start:.1f} s')
                    refused = ClientLayout(hwnd).take(
                        lambda: None if p.poll() is None else 'keyboard layout: the client ended before it had the US one',
                        lambda s: print(s, flush=True), min(LAYOUT_SECONDS, end - time.time()))
                    t0 = time.time()        # the steps' times count from here
                    if refused:
                        break
            while pending and hwnd and (time.time() - t0) * 1000 >= pending[0][0]:
                t, op, rest = pending.pop(0)
                post_step(hwnd, op, rest)
                print(f'input: {t} ms {op} {rest} (sent at {(time.time() - t0) * 1000:.0f} ms)')
            time.sleep(0.05 if pending else 0.5)
        if pending:
            print(f'input: {len(pending)} steps not sent')
        if p.poll() is None:
            print(f'still running after {time.time() - start:.0f} s: killing PID {p.pid}')
            subprocess.run(['taskkill', '/F', '/PID', str(p.pid)], capture_output=True)
            p.wait()
        else:
            print(f'exited with code {p.returncode} (0x{p.returncode & 0xFFFFFFFF:08X})')
    finally:
        if proxy and os.path.exists(proxy):
            os.remove(proxy)
        stop_listener(listener, inst, out if messages else None)
    digest(inst, out)
    if shots:
        convert_shots(out)
    if refused:
        raise SystemExit(refused)


def convert_shots(out):
    for name in sorted(os.listdir(out)):
        if name.endswith('.bmp'):
            bmp = os.path.join(out, name)
            png = bmp[:-4] + '.png'
            w, h, rows = bmp2png.read_bmp(bmp)
            bmp2png.write_png(png, w, h, rows)
            os.remove(bmp)
            print('shot:', png)
    log = os.path.join(out, 'd3d8shot.log')
    if os.path.exists(log):
        presents = [l for l in open(log, encoding='latin1') if 'frame' in l]
        print(f'd3d8shot.log: {len(presents)} frame lines; the last: {presents[-1].strip() if presents else "-"}')


def recordings_folder():
    """machine.py's recordings folder when it exists (the replay set the test server's scenarios are built from, whose
    identity a stored manifest records), else None."""
    path = machine.get('recordings')
    return path if path and os.path.isdir(path) else None


_CLIENTKIND_CACHE = {}


def antprox_knows_clientkind(path):
    """True when `path /DESCRIBE` (antprox 1.3.0 and later: JSON) exits 0 and lists the /CLIENTKIND option by name.
    antprox 1.2.1 rejects unknown switches and exits, so any failure (no exe, nonzero exit, no JSON, option absent) is
    False. A probe that answered (exit 0, JSON) is cached by path, mtime and size; a failed one (timeout, no exe, bad
    output) is not, so the next launch asks again."""
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    except (OSError, TypeError):
        return False
    if key not in _CLIENTKIND_CACHE:
        try:
            r = subprocess.run([path, '/DESCRIBE'], capture_output=True, text=True, timeout=20)
            if r.returncode != 0:
                return False
            doc = json.loads(r.stdout)
        except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
            return False
        _CLIENTKIND_CACHE[key] = _names_clientkind(doc)
    return _CLIENTKIND_CACHE[key]


def _names_clientkind(node):
    """A string of a /DESCRIBE document (dict key or value, at any depth) that is the option's name: CLIENTKIND,
    case ignored, with an optional leading '/' or '-' and trailing ':' or '='. A sentence that mentions it is not."""
    if isinstance(node, str):
        return node.strip().lstrip('/-').rstrip(':=').lower() == 'clientkind'
    if isinstance(node, dict):
        return any(_names_clientkind(k) or _names_clientkind(v) for k, v in node.items())
    if isinstance(node, (list, tuple)):
        return any(_names_clientkind(v) for v in node)
    return False


def start_antprox(inst, out, env, args, mode):
    """antprox starting inst's client for a live run (out\\antprox.out, out\\antprox-logs); (antprox, client PID or
    None, start time). Used by tools/harness/e2e.py --live. mode: antprox's arguments, a live server
    (['/SERVER:localhost', '/NET7BIN:...', '/OPCODES', ...]); required: antprox 1.3.0 has no /REPLAY (RS55), the
    replay server is the test server (--testserver replay)."""
    if not mode:
        raise ValueError('start_antprox: antprox has no replay server any more; use the test server (e2e --testserver replay)')
    logdir = os.path.join(out, 'antprox-logs')
    os.makedirs(logdir, exist_ok=True)
    # antprox 1.3.0 treats a /CLIENT exe as retail only when its SHA-256 is a retail image, else as EnB-Next's client
    # (no INI/registry setup, no patches). Callers reach here for retail and client-exact (inst.retail: both run as
    # retail) and, with --live, for any other --exe (EnB-Next builds, inst.retail False). So /CLIENTKIND:retail only
    # for inst.retail, and only if this antprox lists the option (1.2.1 exits on an unknown switch).
    exe = antprox_exe()
    kind = ['/CLIENTKIND:retail'] if getattr(inst, 'retail', False) and antprox_knows_clientkind(exe) else []
    a = subprocess.Popen([exe] + list(mode) + ['/CLIENT:' + inst.exe] + kind + ['/LOGDIR:' + logdir]
                         + ['/CLIENTOP:' + x.lstrip('-') for x in args], cwd=inst.dir, env=env,  # antprox adds the '-'
                         stdout=open(os.path.join(out, 'antprox.out'), 'w'), stderr=subprocess.STDOUT)
    to_job(a)           # antprox and the client it starts die with this process (job())
    start = time.time()
    pid = None
    try:
        while time.time() - start < 30 and pid is None and a.poll() is None:
            for p, name in descendants(a.pid):
                if name == 'client.exe':
                    pid = p
            if pid is None:     # found: back at once, so the caller opens a handle on it before a fast exit
                time.sleep(0.5)
    except BaseException:
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(a.pid)], capture_output=True)
        raise
    return a, pid, start


def running_from(folder):
    """PIDs of client.exe processes whose image lies under folder (QueryFullProcessImageNameW)."""
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    pids = [p for p, name in descendants(None) if name == 'client.exe']
    hit, root = [], os.path.normcase(os.path.abspath(folder)) + os.sep
    for p in pids:
        h = k.OpenProcess(0x1000, False, p)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) and \
                os.path.normcase(buf.value).startswith(root):
            hit.append(p)
        k.CloseHandle(h)
    return hit


def mutex_exists(name):
    """A live mutex of that name (OpenMutexW with SYNCHRONIZE answers it)."""
    if sys.platform != 'win32':
        return False
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenMutexW.restype = wintypes.HANDLE
    h = k.OpenMutexW(0x00100000, False, name)
    if h:
        k.CloseHandle(h)
        return True
    return ctypes.get_last_error() == 5                 # access denied: it exists


_JOB = None


def job():
    """This Python process's job object: every process put in it (the clients and test servers it starts) is
    killed when the process ends, however it ends (JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE): no client outlives its
    harness. None where it cannot be made."""
    global _JOB
    if _JOB is not None or sys.platform != 'win32':
        return _JOB or None

    class BASIC(ctypes.Structure):
        _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                    ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                    ('SchedulingClass', wintypes.DWORD)]

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ('r', 'w', 'o', 'rb', 'wb', 'ob')]

    class EXT(ctypes.Structure):
        _fields_ = [('Basic', BASIC), ('Io', IO), ('ProcessMemoryLimit', ctypes.c_size_t),
                    ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                    ('PeakJobMemoryUsed', ctypes.c_size_t)]
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    h = k.CreateJobObjectW(None, None)
    if not h:
        return None
    info = EXT()
    info.Basic.LimitFlags = 0x2000                      # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k.SetInformationJobObject(wintypes.HANDLE(h), 9, ctypes.byref(info), ctypes.sizeof(info)):
        k.CloseHandle(wintypes.HANDLE(h))
        return None
    _JOB = h                                            # never closed: the process's end closes it
    return _JOB


def to_job(proc):
    """Puts a Popen (or a pid) in this process's job (see job()); True when it is there."""
    j = job()
    if not j:
        return False
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    pid = proc if isinstance(proc, int) else proc.pid
    h = k.OpenProcess(0x0001 | 0x0100, False, pid)      # PROCESS_TERMINATE | PROCESS_SET_QUOTA
    if not h:
        return False
    ok = bool(k.AssignProcessToJobObject(wintypes.HANDLE(j), wintypes.HANDLE(h)))
    k.CloseHandle(wintypes.HANDLE(h))
    return ok


def refused_start(pid):
    """The text of a WinMain message box ('Error:' title) the client shows, or None: its own refusal to start
    ("Earth & Beyond is already running."), a modal box on the user's screen."""
    user32 = ctypes.windll.user32
    found = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(h):
            k, t = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(h, k, 64)
            user32.GetWindowTextW(h, t, 256)
            if k.value == '#32770' and t.value.startswith('Error'):
                texts = []
                child = user32.FindWindowExW(h, None, 'Static', None)
                while child:
                    b = ctypes.create_unicode_buffer(256)
                    user32.GetWindowTextW(child, b, 256)
                    if b.value:
                        texts.append(b.value)
                    child = user32.FindWindowExW(h, child, 'Static', None)
                found.append(f'{t.value} {" ".join(texts)}'.strip())
        return True
    user32.EnumWindows(proc(cb), 0)
    return found[0] if found else None


def watch_refused(pid, say, seconds=30.0):
    """A thread: if the client shows WinMain's 'Error:' box within seconds of its start, it is killed at once and
    say() gets a line saying so (the run then fails on the dead client)."""
    def run():
        end = time.time() + seconds
        while time.time() < end and _pid_alive(pid):
            text = refused_start(pid)
            if text:
                subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True)
                say(f'CLIENT REFUSED TO START: its box "{text}" (pid {pid}) killed: another process held its mutex')
                return
            time.sleep(0.1)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def _pid_alive(pid):
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return ctypes.get_last_error() != 87
    code = wintypes.DWORD()
    k.GetExitCodeProcess(wintypes.HANDLE(h), ctypes.byref(code))
    k.CloseHandle(wintypes.HANDLE(h))
    return code.value == 259


def guard_relaunch(folder, seconds=90.0, log=None):
    """After a session: a detached process that kills every client.exe starting from folder for the next seconds
    whose parent is not a harness (the Program Compatibility Assistant relaunches an exe it thinks failed, through
    explorer, without the harness's environment: on the user's screen, or stopped at WinMain's box). A client the next
    run starts in the same instance (its parent a live python) is left alone. Each kill is a line of log (default
    folder\\relaunch_guard.log)."""
    flags = 0x00000008 | 0x00000200 | 0x08000000        # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
    argv = [sys.executable, os.path.abspath(__file__), 'guard', folder, '--seconds', str(seconds)]
    if log:
        argv += ['--log', log]
    return subprocess.Popen(argv, creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, close_fds=True)


HARNESS_PARENTS = ('python.exe', 'pythonw.exe', 'antprox-rs.exe', 'antprox.exe')


def harness_started(pid, procs=None):
    """The process's parent is alive and a harness's (python, antprox): a client a run started."""
    procs = procs if procs is not None else _process_table()
    ppid = procs.get(pid, (None, ''))[0]
    return ppid in procs and procs[ppid][1] in HARNESS_PARENTS


def _process_table():
    """{pid: (ppid, image name)} of every process (Toolhelp32)."""
    class PE(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('pid', wintypes.DWORD),
                    ('heap', ctypes.c_void_p), ('mod', wintypes.DWORD), ('threads', wintypes.DWORD),
                    ('ppid', wintypes.DWORD), ('pri', wintypes.LONG), ('flags', wintypes.DWORD),
                    ('exe', ctypes.c_char * 260)]
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k.CreateToolhelp32Snapshot(2, 0)
    out, e = {}, PE()
    e.dwSize = ctypes.sizeof(PE)
    ok = k.Process32First(snap, ctypes.byref(e))
    while ok:
        out[e.pid] = (e.ppid, e.exe.decode('latin1').lower())
        ok = k.Process32Next(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    return out


def guard_victims(clients, procs):
    """Of the client pids found, those to kill: present in the process table (read AFTER the clients were listed: a
    client started in between is in it) and not started by a harness. A pid missing from the table is left alone."""
    return [p for p in clients if p in procs and not harness_started(p, procs)]


def _guard(folder, seconds, log=None):
    log = log or os.path.join(folder, 'relaunch_guard.log')
    end = time.time() + seconds
    while time.time() < end:
        clients = running_from(folder)
        if clients:
            procs = _process_table()            # after the listing: every client listed is in it, its parent too
            for p in guard_victims(clients, procs):
                subprocess.run(['taskkill', '/F', '/T', '/PID', str(p)], capture_output=True)
                try:
                    with open(log, 'a') as f:
                        f.write(f'{time.strftime("%H:%M:%S")} killed client.exe pid {p} in {folder} (parent '
                                f'{procs[p][0]}, {procs.get(procs[p][0], (0, "gone"))[1]}): not a harness\'s\n')
                except OSError:
                    pass
        time.sleep(0.25)


def _is_link(p):
    """A junction or symlink (os.walk would descend into a junction)."""
    return os.path.islink(p) or bool(getattr(os.lstat(p), 'st_reparse_tag', 0))


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _remove_file(path):
    for attempt in range(10):
        try:
            os.remove(path)
            return
        except PermissionError as e:
            if getattr(e, 'winerror', None) == 5:
                try:
                    os.chmod(path, stat.S_IWRITE)
                except OSError:
                    pass
            if attempt == 9:
                raise
            time.sleep(0.2)


def _copy_pristine_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    for attempt in range(10):
        try:
            shutil.copy2(src, dst)
            return
        except PermissionError as e:
            if getattr(e, 'winerror', None) == 5 and os.path.exists(dst):
                try:
                    os.chmod(dst, stat.S_IWRITE)
                except OSError:
                    pass
            if attempt == 9:
                raise
            time.sleep(0.2)


def _walk_own(base, skip_dirs=()):
    """os.walk over base that never enters a junction or skipped top-level dir; yields (dirpath, files, links)."""
    skip = {s.lower() for s in skip_dirs}
    for dirpath, dirnames, files in os.walk(base):
        links = [d for d in dirnames if _is_link(os.path.join(dirpath, d))]
        drop = set(links)
        if os.path.normcase(dirpath) == os.path.normcase(base):
            drop |= {d for d in dirnames if d.lower() in skip}
        dirnames[:] = [d for d in dirnames if d not in drop]
        yield dirpath, files, links


def remove_instance(base):
    """Delete an instance folder: its junctions into CLIENT_DATA_ROOT\\Data are unlinked first (os.rmdir on the junction
    itself), never followed, so the shared data stays; then the rest (its own copies, logs, exe) is deleted."""
    for dirpath, _, links in list(_walk_own(base)):
        for d in links:
            os.rmdir(os.path.join(dirpath, d))           # the link only
    shutil.rmtree(base)


def repoint_data(base, shared=None):
    """After a read-only run (readonly.py): every junction under the instance's Data that leads anywhere but its
    folder of the shared data (CLIENT_DATA_ROOT\\Data) is unlinked (never followed) and made again to it. Returns the
    relative paths re-pointed."""
    import readonly
    shared = shared or os.path.join(CLIENT_DATA_ROOT, 'Data')
    data = os.path.join(base, 'Data')
    moved = []
    if not os.path.isdir(data) or _is_link(data):
        return moved
    for dirpath, _, links in list(_walk_own(data)):
        for d in links:
            p = os.path.join(dirpath, d)
            want = os.path.join(shared, os.path.relpath(p, data))
            if os.path.isdir(want) and readonly.canon(p) != readonly.canon(want):
                os.rmdir(p)                                  # the link only
                Inst._link(want, p)
                moved.append(os.path.relpath(p, data))
    return moved


def _tree_size(top):
    return sum(os.path.getsize(os.path.join(d, f)) for d, fs, _ in _walk_own(top) for f in fs)


def clean(name=None, older=None):
    """Delete CLIENT_DATA_ROOT\\inst\\NAME and EA_DATA_ROOT\\inst\\NAME (or every instance, or those unused for `older`
    hours), skipping any whose client still runs. Shots and antprox logs stay in .work/poc/shots. A read-only run's
    deny (readonly.py) is lifted first and its data copy (CLIENT_DATA_ROOT\\rodata\\NAME) removed; an instance whose
    read-only run still runs is kept as busy; orphaned data copies (no instance) are swept (by --all, or the name)."""
    import readonly
    main_inst = os.path.join(os.path.dirname(RELEASE), 'inst')
    tops = [os.path.join(os.path.dirname(r), 'inst') for r in (RELEASE, EA_RELEASE)]
    if name:
        found = [os.path.join(t, name) for t in tops if os.path.isdir(os.path.join(t, name))]
        if not found:
            print(f'{name}: no such instance')
    else:
        found = [os.path.join(t, n) for t in tops if os.path.isdir(t) for n in sorted(os.listdir(t))]
        if older is None:
            # --all: every read-only deny a journal records is lifted too (a live run's is left alone), the instance
            # gone or not
            readonly.lift_all()
    freed = 0
    for base in found:
        n = os.path.basename(base)
        if older is not None and time.time() - os.stat(os.path.join(base, 'release')
                                                         if os.path.isdir(os.path.join(base, 'release'))
                                                         else base).st_mtime < older * 3600:
            continue
        busy = running_from(base)
        if busy:
            print(f'{n}: client.exe still running (pid {", ".join(map(str, busy))}); kept')
            continue
        ours = readonly.is_within(base, main_inst)          # an EA instance never has a read-only copy or deny
        if ours:
            owner = readonly.live_owner(n)
            if owner:
                print(f'{n}: its read-only run (pid {owner}) still runs; kept')
                continue
            _, problems = readonly.lift_instance(n)
            if problems:
                print(f'{n}: the read-only deny could not be lifted ({"; ".join(problems)}); kept')
                continue
        size = _tree_size(base)
        remove_instance(base)
        freed += size
        print(f'{n}: removed')
        if ours:
            freed += _remove_copy(n)
    if older is None:
        freed += sweep_copies(name)
    print(f'clean: {freed / 1048576:.0f} MB freed')


def _remove_copy(n):
    """Remove CLIENT_DATA_ROOT\\rodata\\N (its deny lifted first); its size, 0 when kept or absent."""
    import readonly
    copy = os.path.dirname(readonly.data_copy(n))
    if not os.path.isdir(copy) or readonly.is_link(copy):
        return 0
    if readonly.live_owner(n):
        print(f'{n}: its read-only data copy kept (its run still runs)')
        return 0
    _, problems = readonly.lift_instance(n)
    if problems:
        print(f'{n}: its read-only data copy kept (the deny could not be lifted: {"; ".join(problems)})')
        return 0
    size = _tree_size(copy)
    readonly._remove_any(copy)
    print(f'{n}: its read-only data copy removed')
    return size


def sweep_copies(name=None):
    """The data copies in CLIENT_DATA_ROOT\\rodata with no instance (name: only that one), removed; the bytes freed."""
    import readonly
    root = readonly.rodata_root()
    if not os.path.isdir(root):
        return 0
    freed = 0
    for n in sorted(os.listdir(root)):
        p = os.path.join(root, n)
        if n == 'journal' or not os.path.isdir(p) or (name and n != name):
            continue
        if os.path.isdir(os.path.join(os.path.dirname(RELEASE), 'inst', n)):
            continue                     # an instance of its own: removed with it
        freed += _remove_copy(n)
    return freed


def main():
    if sys.argv[1:2] == ['guard']:          # guard FOLDER --seconds N [--log FILE]: guard_relaunch's process
        a = sys.argv[2:]
        return _guard(a[0], float(a[a.index('--seconds') + 1]) if '--seconds' in a else 90.0,
                      a[a.index('--log') + 1] if '--log' in a else None)
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['run', 'log', 'clean'])
    ap.add_argument('--all', action='store_true', help='clean: every instance')
    ap.add_argument('--older', type=float, metavar='HOURS', help='clean: instances unused for HOURS')
    ap.add_argument('--seconds', type=int, default=40)
    ap.add_argument('--fullscreen', action='store_true', help='no effect (the registry sets windowed or full screen)')
    ap.add_argument('--shots', help='Present calls to save the back buffer at, e.g. 30,300,900 (d3d8shot)')
    ap.add_argument('--input', help='a file of timed window messages to post (see the docstring)')
    ap.add_argument('--instance', help='run in CLIENT_DATA_ROOT\\inst\\NAME\\release with its own logs, proxy and shots (several at once)')
    ap.add_argument('--exe', help='the exe to run (its .map beside it), e.g. another worktree\'s '
                    'build\\programs\\client\\client.exe (default: this tree\'s)')
    ap.add_argument('--tag', metavar='TEXT',
                    help='run: the window title\'s tag in place of the one told from the exe ("" for none)')
    ap.add_argument('--retail', action='store_true',
                    help='run a copy of the retail client under the d3d8shot input hooks (D190; needs --instance)')
    ap.add_argument('--ea', action='store_true',
                    help='run over EA\'s final data, ClientPOC_EA (needs --instance; the exe is still this tree\'s client, --exe\'s or --retail\'s)')
    ap.add_argument('--messages', action='store_true',
                    help='-ENABLE_MESSAGES and msglisten.py beside the client: <shots dir>\\messages.log')
    ap.add_argument('--no-restore', action='store_true',
                    help='run: keep files written by an earlier session in the instance (default: restore from pristine snapshot)')
    ap.add_argument('args', nargs='*')
    a = ap.parse_args()
    if a.command == 'clean':
        if not (a.instance or a.all or a.older is not None):
            raise SystemExit('clean needs --instance NAME, --all or --older HOURS')
        return clean(a.instance, a.older)
    if a.exe is not None and not os.path.isfile(a.exe):
        raise SystemExit(f'--exe {a.exe!r}: no such file (an empty --exe would run this tree\'s client instead)')
    inst = Inst(a.instance, a.exe, a.retail, a.ea, a.tag)
    if a.command == 'run':
        run(a.seconds, a.fullscreen, a.args, a.shots, read_input(a.input) if a.input else None, inst, a.messages,
            restore=not a.no_restore)
    else:
        digest(inst)


if __name__ == '__main__':
    main()
