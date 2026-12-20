"""The AUTH-03 check (test plan section 4.4, G3) on a finished run of `e2e/_ts_noregistration.scn`, or of any run against
the test server with the state log on: EnB-Next's client (registration removed at its Phase 3 step A3) reaches the login
screen with no registration screen first, and the test server's log shows no registration request. Opt-in; nothing calls
it by itself.

    python tools/harness/noregistration.py check RUN_DIR [--login TEXT] [--registration TEXT] [--server-routed]

RUN_DIR holds `testserver.log` (the test server's log of every message) and `state.jsonl` (the client's state log: run
with `ENB_STATE_LOG=A-B`, client contract C-STA-1; read here in the folder and its sub-folders two levels down). Three
checks:

  server-log      no line of testserver.log is a request to the account server other than /AuthLogin, /ServerInfo and
                  the renewal (touchsession.jsp), or names the registration server (regdata, regserver, registrat).
                  The same patterns as the scenario's `expect-no antprox` lines (a test pins them equal); a scenario
                  whose LKeyUrl is a path of its own (serverinfo.ini) is outside this check.
                  A hit is a FAIL. NO hit is not a pass, though, unless the run routes the client's registration
                  requests to the test server: nothing does that for retail's `rg_regdata.ini` `regserverurl` (the
                  proxy's detnet.c serves network.ini and auth.ini only, so a registration request goes where that
                  file says, never to testserver.log). Without --server-routed the item is left out of the count and
                  the RES line says `server-log=NOT-COMPARABLE`. --server-routed says the client's
                  requests all go to the one test-server URL (the test profile, C-NET-9 (a)); it is accepted only
                  when the run shows it was under that profile (readonly.py's own evidence check, #108: detnet.log
                  is evidence, and neither network.ini nor auth.ini was opened), else the whole check is NOT
                  COMPARABLE (`server-routed-unproven`). Accepted, the clean item counts and the RES line says
                  `server-log=routed`. The positive control (tools/test_testserver.py): a registration request sent to the built
                  server is in its log and this check fires on it
  no-registration no frame's `ui.windows` holds a class whose name contains --registration (default `Registration`:
                  retail's RegistrationInterface), case ignored
  login-screen    some frame's `ui.windows` holds a class whose name contains --login (default `Login`: retail's
                  LoginInterface), so the login screen was drawn; the names seen are on the RES line when it was not

A file missing, or a state log with no frame, is NOT COMPARABLE (exit 2), never a pass. Retail's registration is not
scripted (C-NET-3: it is fixed as registered), so a retail run proves nothing here: it is for EnB-Next's client only,
and this tool does not know the client kind.

The last line is `RES PASS|FAIL <clean>/<counted> exit=N fail=[...] run=RUN_DIR [server-log=NOT-COMPARABLE]` (resline.py); exit 0 PASS, 1 FAIL, 2 NOT COMPARABLE.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import resline  # noqa: E402

# The scenario's `expect-no antprox` patterns (e2e/_ts_noregistration.scn): kept equal by test_noregistration.py
REQUEST = r'auth#\d+ <- (?:GET|POST) (?!\S*(?:AuthLogin|ServerInfo|touchsession\.jsp)(?:\s|$))'
NAMED = r'(?i)regdata|regserver|registrat'
DEPTH = 2


def find(run_dir, name):
    """The files of that name in RUN_DIR and its sub-folders down to DEPTH levels, shallowest first."""
    base = os.path.abspath(run_dir)
    found = []
    for root, dirs, files in os.walk(base):
        depth = 0 if root == base else len(os.path.relpath(root, base).split(os.sep))
        if depth >= DEPTH:
            dirs[:] = []
        if name in files:
            found.append((depth, os.path.join(root, name)))
    return [p for _, p in sorted(found)]


def server_log_hits(path):
    """[(line number, line)] of the lines that are a registration request or name the registration server."""
    request, named = re.compile(REQUEST), re.compile(NAMED)
    hits = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip('\r\n')
            if request.search(line) or named.search(line):
                hits.append((n, line))
    return hits


def windows_by_frame(path):
    """[(frame, [window class names])] of a state log's lines; a line that is not JSON or has no ui.windows list is
    skipped (statelog.py check is the format's)."""
    out = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            ui = obj.get('ui') if isinstance(obj, dict) else None
            windows = ui.get('windows') if isinstance(ui, dict) else None
            if isinstance(windows, list):
                out.append((obj.get('f'), [w for w in windows if isinstance(w, str)]))
    return out


def test_profile_evidence(run_dir):
    """Why the run is not shown to have been under the test profile, or None when it is: readonly.py's own check
    (#108; C-NET-9 (a), C-PRC-11): detnet.log must be evidence (readable, `detnet: hooks installed`, the file imports
    present) and neither network.ini nor auth.ini may have been opened, by detnet.log or by the event and probe lines
    beside it. Every folder of the run that holds a detnet.log must pass."""
    import readonly
    folders = [os.path.dirname(p) for p in find(run_dir, 'detnet.log')]
    if not folders:
        return 'no detnet.log in the run'
    for folder in folders:
        text, why = readonly.read_detnet(folder)
        why = why or readonly.detnet_evidence(folder, text)
        if why:
            return why
        other = [l for n in ('events.log', 'd3d8shot.log', 'd3d8shot_stamps.log')
                 for l in readonly._lines(os.path.join(folder, n))]
        opened = [n for n, v in readonly.detnet_served(folder, other, True, text).items() if v is not None]
        if opened:
            return f'{" and ".join(opened)} opened: the client is not under the test profile'
    return None


def check(run_dir, login='Login', registration='Registration', server_routed=False):
    """(verdict, clean, checked, fail items, notes): PASS, FAIL or NOT-COMPARABLE. The server-log item counts when
    it has a hit, or when server_routed says the run's registration requests would have reached the test server and
    the run shows it was under the test profile (test_profile_evidence): else NOT-COMPARABLE, since a clean log is then
    no evidence. A hit is a FAIL either way."""
    logs, states = find(run_dir, 'testserver.log'), find(run_dir, 'state.jsonl')
    missing = [n for n, found in (('testserver.log', logs), ('state.jsonl', states)) if not found]
    if missing:
        return 'NOT-COMPARABLE', 0, 0, [f'missing:{n}' for n in missing], []
    frames = [fr for p in states for fr in windows_by_frame(p)]
    if not frames:
        return 'NOT-COMPARABLE', 0, 0, ['no-frames-in-state.jsonl'], []
    fails, notes = [], []
    hits = [h for p in logs for h in server_log_hits(p)]
    counted = 3
    if hits:
        fails.append('server-log')
        notes.append(f'testserver.log:{hits[0][0]}: "{hits[0][1][:160]}"')
    elif not server_routed:
        counted = 2
        notes.append('server-log=NOT-COMPARABLE')
    else:
        why = test_profile_evidence(run_dir)
        if why:
            return 'NOT-COMPARABLE', 0, 0, ['server-routed-unproven'], [f'--server-routed needs the test profile\'s evidence: {why}']
        notes.append('server-log=routed')
    reg = next(((f, w) for f, ws in frames for w in ws if registration.lower() in w.lower()), None)
    if reg:
        fails.append('no-registration')
        notes.append(f'frame {reg[0]}: window {reg[1]}')
    if not any(login.lower() in w.lower() for _, ws in frames for w in ws):
        fails.append('login-screen')
        seen = sorted({w for _, ws in frames for w in ws})
        notes.append('windows seen: ' + (','.join(seen[:8]) or '(none)'))
    return ('FAIL' if fails else 'PASS'), counted - len(fails), counted, fails, notes


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help='no registration request and no registration screen before the login screen')
    c.add_argument('run')
    c.add_argument('--login', default='Login', help='a substring of the login screen\'s class name in ui.windows')
    c.add_argument('--registration', default='Registration', help='a substring of the registration screen\'s class name')
    c.add_argument('--server-routed', action='store_true', help='the run routes the client\'s registration requests to the test server: a clean server log counts')
    a = ap.parse_args(argv)
    if not os.path.isdir(a.run):
        print(f'RES NOT-COMPARABLE 0/0 exit=2 fail=[no-run-folder] run={a.run}')
        return 2
    verdict, clean, checked, fails, notes = check(a.run, a.login, a.registration, a.server_routed)
    if verdict == 'NOT-COMPARABLE':
        print(f'RES NOT-COMPARABLE {clean}/{checked} exit=2 fail=[{",".join(fails)}] run={a.run}')
        return 2
    rc = 0 if verdict == 'PASS' else 1
    print(resline.res_line(rc, clean, checked, fails, a.run, notes))
    return rc


if __name__ == '__main__':
    sys.exit(main())
