"""The per-user roots e2e gives a client that honours them (contract 1.4 C-PRC-8, section 3, appendix C 1; T1).

A client kind listed in clientrun.USER_ROOT_KINDS (today next-transitional) gets ENB_USER_ROOT and ENB_TEMP_ROOT, two
empty folders outside the instance, and ENB_CREATOR_DIR, the folder D3D8SHOT_CREATOR_DIR names. The kind is the
window tag the run gives the client (clientrun.Inst.window_tag, --tag included), decided before launch: contract.json
is written after it. Retail and client-exact, and every kind not listed, never get them, and one inherited from
e2e's own environment is not passed through to them.

The roots' lifetime is the instance's (C-PRC-8: the user root is the instance's writable state):

  - a launch that restores the instance (clientrun.Inst.prepare(restore=True), the default, --separate included)
    gets fresh roots in its run folder, RUN\\user and RUN\\temp;
  - under --no-restore the instance carries over, and so do the roots: the launch takes the folders the instance's
    last launch used, named in the instance's POINTER file (clientrun.Inst.USER_ROOTS_FILE, beside its release
    folder: out of its pristine snapshot, removed by a restoring prepare and by `clientrun.py clean` with the
    instance). Without one (the first launch, the folders gone, or a file that does not name two absolute folders)
    the roots are fresh, and said so.

The roots are absolute paths: the client's working directory is the instance's, not e2e's.

ENB_E2E_USER_ROOT (test only) names the user root in place of a fresh one, as given: a path the client cannot set up
(under an existing file) checks the early-exit report (C-PRC-8's stop on a setup failure, EnB-Next U3a).

Standard library only; e2e.Session calls apply() before the launch (and forget() for a run without an instance,
whose pointer is under e2e's output folder; an instance's prepare removes its own).
"""
import json
import os

VARS = ('ENB_USER_ROOT', 'ENB_TEMP_ROOT', 'ENB_CREATOR_DIR')
POINTER = '.user_roots.json'        # in the instance's base folder: the roots its last launch used
OVERRIDE = 'ENB_E2E_USER_ROOT'      # test only: the user root as given (e2e's environment, never passed through)


def honours(kind, retail, kinds):
    """Whether e2e sets the roots for a client of this window tag: listed in kinds, and never a retail run
    (retail, or an exe run as retail: client-exact)."""
    return not retail and kind is not None and kind in kinds


NET_PROFILE = 'ENB_NET_PROFILE'     # the key the harness sets, to NET_PROFILE_VALUE, for a kind that takes the test profile
NET_PROFILE_VALUE = 'test'

BACKBUFFER = 'ENB_BACKBUFFER'       # C-HST-1: back buffer size WxH (overriding settings/client.ini [Display])
GPU_ADAPTER = 'ENB_GPU_ADAPTER'     # C-HST-6: GPU adapter name or index
DISPLAY_VARS = (BACKBUFFER, GPU_ADAPTER)
DEFAULT_BACKBUFFER = '1280x1024'    # default --det back buffer size for USER_ROOT_KINDS (matches default env)


def _is_retail_kind(kind, retail):
    """Whether this launch is retail or client-exact (whose launch environment stays unchanged per C-PRC-8)."""
    return bool(retail) or kind in ('client-exact', 'retail-net7', 'retail-ea') or (
        isinstance(kind, str) and kind.startswith('retail-'))


def display_config(env, kind, retail, kinds, det=False, native=False):
    """Configures ENB_BACKBUFFER and ENB_GPU_ADAPTER in env (C-HST-1, C-HST-6, C-PRC-8, TB-1, TB-3); returns notes for
    e2e.log.
    - Retail / client-exact: never set; any inherited ENB_BACKBUFFER or ENB_GPU_ADAPTER is stripped (keeping retail's
      launch environment unchanged).
    - Native binding, or USER_ROOT_KINDS under --det: defaults ENB_BACKBUFFER to 1280x1024 when not already set in env;
      preserves an explicit caller value.
    - Non-retail launches: preserves ENB_BACKBUFFER and ENB_GPU_ADAPTER when set by the caller."""
    if _is_retail_kind(kind, retail):
        inherited = [v for v in DISPLAY_VARS if v in env]
        for v in inherited:
            del env[v]
        if inherited:
            return [f'display: {", ".join(inherited)} from e2e\'s environment not passed to the client']
        return []
    notes = []
    if BACKBUFFER in env:
        notes.append(f'display: {BACKBUFFER} from e2e\'s environment kept (window tag {kind or "none"})')
    elif native or (det and honours(kind, retail, kinds)):
        env[BACKBUFFER] = DEFAULT_BACKBUFFER
        why = 'native default' if native else '--det default'
        notes.append(f'display: {BACKBUFFER}={DEFAULT_BACKBUFFER} (window tag {kind or "none"}: {why})')
    if GPU_ADAPTER in env:
        notes.append(f'display: {GPU_ADAPTER} from e2e\'s environment kept (window tag {kind or "none"})')
    return notes


def net_profile(env, kind, retail, kinds, native=False):
    """Sets ENB_NET_PROFILE=test in env, the client's environment, for a client of a kind listed in kinds or under the
    native binding (never a retail run, as for the roots); the lines to note in e2e.log. A value already in env is the
    caller's and is left alone, whatever the kind; nothing is noted for a kind that does not take it."""
    if not (honours(kind, retail, kinds) or (native and not _is_retail_kind(kind, retail))):
        return []
    if NET_PROFILE in env:
        return [f'net profile: {NET_PROFILE} from e2e\'s environment kept (window tag {kind or "none"})']
    env[NET_PROFILE] = NET_PROFILE_VALUE
    why = 'native binding' if native and not honours(kind, retail, kinds) else 'a kind that takes the test profile'
    return [f'net profile: {NET_PROFILE}={NET_PROFILE_VALUE} (window tag {kind or "none"}: {why})']


def forget(pointer):
    """A restoring launch without an instance: the last launch's roots are not carried into it (the next
    --no-restore launch then carries this launch's). An instance's prepare(restore=True) removes its own."""
    if pointer and os.path.exists(pointer):
        os.remove(pointer)


def _carried(pointer):
    """The roots the pointer names, when it names two absolute folders that still exist; else None (fresh roots)."""
    try:
        with open(pointer, encoding='utf-8') as f:
            got = json.load(f)
        user, temp = got['user'], got['temp']
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None
    if all(isinstance(p, str) and os.path.isabs(p) and os.path.isdir(p) for p in (user, temp)):
        return user, temp
    return None


def apply(env, kind, retail, kinds, run_dir, creator_dir, restore, pointer, override=None, native=False):
    """Sets (or strips) the roots in env, the client's environment, for one launch; the lines to note in e2e.log.
    Only the values e2e sets are written into a line: an inherited variable is named, never its value."""
    inherited = [v for v in VARS if v in env]
    if not (honours(kind, retail, kinds) or (native and not _is_retail_kind(kind, retail))):
        for v in inherited:
            del env[v]
        notes = [f'user roots: not set (window tag {kind or "none"}{", retail" if retail else ""}: not a kind that '
                 f'honours them)']
        if inherited:
            notes.append(f'user roots: {", ".join(inherited)} from e2e\'s environment not passed to the client')
        return notes
    notes = []
    carried = None if restore or override else _carried(pointer) if pointer else None
    if carried:
        user, temp = carried
        how = 'carried over (--no-restore: the instance\'s last launch\'s)'
    else:
        user, temp = os.path.abspath(os.path.join(run_dir, 'user')), os.path.abspath(os.path.join(run_dir, 'temp'))
        how = 'fresh' + ('' if restore else ' (--no-restore, but no earlier launch\'s roots to carry over)')
        for d in (temp,) if override else (user, temp):
            os.makedirs(d, exist_ok=True)
            if os.listdir(d):
                raise SystemExit(f'user roots: {d} is not empty (a fresh root must be)')
    if override:
        user, how = override, f'{how}; the user root from {OVERRIDE} (test only), as given'
    elif pointer and not carried:      # carried: it names these already
        with open(pointer, 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'user': user, 'temp': temp}, f)
    env.update(ENB_USER_ROOT=user, ENB_TEMP_ROOT=temp, ENB_CREATOR_DIR=os.path.abspath(creator_dir))
    if inherited:
        notes.append(f'user roots: {", ".join(inherited)} from e2e\'s environment overridden by e2e\'s own')
    notes.append(f'user roots ({how}; window tag {kind}): ENB_USER_ROOT={user} ENB_TEMP_ROOT={temp} '
                 f'ENB_CREATOR_DIR={creator_dir}')
    return notes


EXIT_MEANING = {73: 'user folder setup failed',     # EnB-Next U3a: 'enb: user folder setup failed: <folder>: ...'
                78: 'server URL refused (C-NET-9 (b))'}     # 'enb: server url refused: <reason>'


def exit_report(code, stderr_text, where=None, not_captured=None, limit=600):
    """The failure text for a client that exited before the session expected: 'the client exited (exit code N:
    meaning); its stderr: ...'. The stderr's lines are joined by ' | ' and cut at limit (e2e.log keeps more).
    code None: not known (no handle on the process). stderr_text None: not captured, not_captured says why; where:
    where the text came from, when that is not the client's own stderr file."""
    if code is None:
        head = 'the client exited (exit code not known)'
    else:
        meaning = EXIT_MEANING.get(code)
        shown = code if 0 <= code < 0x10000 else f'0x{code & 0xFFFFFFFF:08X}'
        head = f'the client exited (exit code {shown}' + (f': {meaning})' if meaning else ')')
    if stderr_text is None:
        return head + f'; its stderr not captured ({not_captured or "the client was not started by e2e"})'
    lines = [l.strip() for l in stderr_text.splitlines() if l.strip()]
    if not lines:
        return head + '; its stderr empty' + (f' ({where})' if where else '')
    text = ' | '.join(lines)
    if len(text) > limit:
        text = text[:limit] + ' ...'
    return f'{head}; its stderr' + (f' ({where})' if where else '') + f': {text}'
