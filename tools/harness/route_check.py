"""Judges a run of _whole_route by its logs: testserver.log (what the client sent and got, in order), messages.log and
state.jsonl (what the client itself did), and for a crash d3d8shot.log, events.log, the client's own crash reports and its stderr;
and the runner's result.

    python route_check.py RUN_DIR            one line a step, then RES PASS / FAIL (exit 0 / 1)
    python route_check.py RUN_DIR --prove    a run that passes: every expected line taken out of a copy, one at a time,
                                             requests added or changed, and other damage; each copy must FAIL
A sector request that the test server finds missing in the recording, or different, fails unless KNOWN lists it for that session.
Pictures are never read. That the chat line is shown on the screen is not judged here."""
import glob
import json
import os
import re
import sys
import tempfile

ELANOR, ZANOR = 117440576, 100663360        # the recorded test characters' game ids
JUPITER, SATURN, STATION = 1070, 1071, 10701
GENERAL = r'\| [0-9a-f]{8}060000000000070047656e6572616c01002000000000$'


def said(text):
    """Zanor's chat line in General: player id, type 0, an empty string, the channel, the text, no data"""
    return r'\| 06000000' + '00000000' + '0000' + '0700' + b'General'.hex() + (len(text)).to_bytes(2, 'little').hex() + text.encode().hex() + '00000000$'


HI, BYE = said('hi'), said('bye')
S = r'^Sector connection #(?P<c>\d+): '
G = r'^Global connection #\d+: '


def enter(n, who, sector, first=False):
    """The way into recorded session n: the right character, the right sector, a new connection, the world acknowledged"""
    return [(f'{n}: join as the right character', rf'^Master connection #\d+: MASTER_JOIN for character {who}$', None),
            (f'{n}: sent to sector {sector}', rf'^Master connection #\d+: sent CLIENT_REDIRECT .*\(sector {sector} at ', None),
            (f'{n}: LOGIN', S + r'received LOGIN ', 'new'),
            (f'{n}: recorded session {n}', S + rf'conversation: LOGIN begins recorded session {n} ', 'same'),
            (f'{n}: START sent', S + r'sent START 0x0005', 'same'),
            (f'{n}: START_ACK', S + r'received START_ACK ', 'same')]


def on(text, pattern):
    return (text, S + pattern, 'same')


def leave(n):
    return [on(f'{n}: LOGOFF_REQUEST', 'received LOGOFF_REQUEST '), on(f'{n}: LOGOFF_CONFIRMATION', 'sent LOGOFF_CONFIRMATION ')]


IN_ROOM = r'received STARBASE_ROOM_CHANGE .*\| [0-9a-f]{8}00000000ffffffff$'
AUTH = r'^auth#\d+: received (GET|POST) /AuthLogin '
LIST = ('character list', G + 'sent GLOBAL_AVATAR_LIST ', None)
SERVER = (
    [('sign-in', AUTH, None), LIST] + enter(1, ELANOR, JUPITER) +
    [on('warp to the station', 'received WARP '), on('warp ends', 'sent WARP_INDEX '), on('dock asked', 'received ACTION '),
     on('docking camera', 'sent CAMERA_CONTROL '), on('docked: hand-off', 'sent SERVER_HANDOFF ')] + enter(2, ELANOR, STATION) +
    [on('in the station', IN_ROOM), on('launch: the room left', r'received STARBASE_ROOM_CHANGE .*\| [0-9a-f]{8}ffffffff00000000'),
     on('launch asked', 'received STARBASE_REQUEST '), on('launch: hand-off', 'sent SERVER_HANDOFF ')] + enter(3, ELANOR, JUPITER) +
    leave(3) + [LIST] + enter(4, ELANOR, JUPITER) +
    [on('warp to the gate', 'received WARP '), on('warp ends', 'sent WARP_INDEX '), on('jump asked', 'received ACTION '),
     on('gate opens', 'sent ACTIVATE_NEXT_RENDER_STATE '), on('transfer: hand-off', 'sent SERVER_HANDOFF ')] +
    enter(5, ELANOR, SATURN) + leave(5) + [LIST] + enter(6, ZANOR, STATION) +
    [on('in the station (6)', IN_ROOM), on('General joined', 'received CLIENT_CHAT_REQUEST .*' + GENERAL)] + leave(6) + [LIST] + enter(7, ZANOR, STATION) +
    [on('General joined again', 'received CLIENT_CHAT_REQUEST .*' + GENERAL),
     on('in the station (7)', IN_ROOM), on('chat line', 'received CLIENT_CHAT_REQUEST .*' + HI), on('chat answer', 'sent CLIENT_CHAT_EVENT .*' + '47656e6572616c0200686900'),
     on('second chat line', 'received CLIENT_CHAT_REQUEST .*' + BYE), on('connection cut', 'drop: closed by the server ')] +
    [('a new global connection', G + 'sent VERSION_RESPONSE ', None), ('sign-in after the cut', AUTH, None),
     LIST] + enter(8, ZANOR, STATION) +
    [on('General joined after the cut', 'received CLIENT_CHAT_REQUEST .*' + GENERAL),
     on('in the station (8)', IN_ROOM), on('chat line after the cut', 'received CLIENT_CHAT_REQUEST .*' + HI),
     on('chat answer after the cut', 'sent CLIENT_CHAT_EVENT .*' + '47656e6572616c0200686900')] + leave(8))
COUNTS = ((r'received LOGIN ', 8), (r'MASTER_JOIN for character ', 8), (r'sent CLIENT_REDIRECT ', 8), (r'received START_ACK ', 8),
          (r'received (GET|POST) /AuthLogin ', 5), (r'sent VERSION_RESPONSE ', 6), (r'received WARP ', 2), (r'received ACTION ', 4),
          (r'received STARBASE_REQUEST ', 1), (r'received STARBASE_ROOM_CHANGE ', 5), (r'received CLIENT_CHAT_REQUEST ', 24),
          (r'sent GLOBAL_AVATAR_LIST ', 5), (r'received LOGOFF_REQUEST ', 4), (r': drop: ', 1),
          (r'sent SERVER_HANDOFF ', 3), (r'Sector connection #\d+: reconnect after the drop: accepted', 1),
          (r'no recorded session left', 0))
# what the server says when a request is not the recording's, and the only such lines a run may have: at most one of each
# in the sessions named. A second VERB_REQUEST (the server's line does not name the target, so that is not checked) and the talk window closing after LOGOFF_REQUEST are in
# stored retail runs too; the first chat request starts with two bytes that change from run to run; "bye" is the
# scenario's own second line (the recording's has another text).
NOTES = r"not in the recording|again, the same as|passed over|NOT SENT|differ from the recording's|bytes, the recording's"
KNOWN = ((r'VERB_REQUEST not in the recording \(0 recorded triggers left\)', (1, 4)),
         (r'SELECT_TALK_TREE not in the recording \(0 recorded triggers left\)', (3, 5, 6)),
         (r'SELECT_TALK_TREE not in the recording \(1 recorded triggers left\)', (8,)),
         (r"CLIENT_CHAT_REQUEST is trigger 1: \d+ replies; (2 of 18 bytes differ from the recording's, the first at 0|1 of 18 bytes differ from the recording's, the first at [01])", (1, 4, 6, 7, 8)),
         (r"CLIENT_CHAT_REQUEST is trigger 8: 0 replies; 28 bytes, the recording's 25", (7,)))
MESSAGES = ['LoginTask: accepting focus', r'\(Elanor\) Changing room from -1 to 0', r'\(Elanor\) Changing room from 0 to -1',
            'LoginTask: accepting focus', 'LoginTask: accepting focus', r'\(Zanor\) Changing room from -1 to 0',
            'LoginTask: accepting focus', r'\(Zanor\) Changing room from -1 to 0', 'LoginTask: accepting focus',
            r'\(Zanor\) Changing room from -1 to 0', 'LoginTask: accepting focus']
SPACE, BASE, LOGIN = 'MainViewClass', 'StarbaseViewClass', 'login'
FIRST_CHAT = r'\| [0-9a-f]{4}00001e0{26}$'     # the first chat request: the two bytes that change, then always the same
NO_BOX = (1, 2, 3, 5, 7, 11)     # the views in which no message box may come
VIEWS = [LOGIN, SPACE, BASE, SPACE, LOGIN, SPACE, LOGIN, BASE, LOGIN, BASE, LOGIN, BASE, LOGIN]


def server_lines(path):
    """testserver.log without 't=MS #N '"""
    return [re.sub(r'^t=\d+ #\d+ ', '', x.rstrip('\r\n')) for x in open(path, encoding='utf-8', errors='replace')]


def state(path):
    """The client's own account: [view, frames, first ms, last ms, windows seen in order] for each stretch of one view"""
    out = []
    for line in open(path, encoding='utf-8', errors='replace'):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        view = LOGIN if o['task'] == 'login' else o['view'] if o['task'] == 'client' else None
        if view not in (LOGIN, SPACE, BASE):
            continue
        if not out or out[-1][0] != view:
            out.append([view, 0, o['ms'], o['ms'], []])
        last = out[-1]
        last[1] += 1
        last[3] = o['ms']
        for w in o['ui']['windows']:
            if w not in last[4][-40:]:
                last[4].append(w)
    return out


def unknown_notes(server):
    """The lines in which a request is not the recording's and that KNOWN does not allow"""
    session, chat, seen, out = {}, {}, set(), []
    for x in server:
        m = re.match(S, x)
        c = m and m['c']
        begins = re.search(r'LOGIN begins recorded session (\d+) ', x)
        if begins:
            session[c] = int(begins[1])
        if 'received CLIENT_CHAT_REQUEST ' in x:
            chat[c] = x
        if not re.search(NOTES, x):
            continue
        key = next((k for k, (pattern, sessions) in enumerate(KNOWN)
                    if session.get(c) in sessions and re.search('conversation: ' + pattern + '$', x)), None)
        first = 'CLIENT_CHAT_REQUEST is trigger 1:' in x
        if key is None or (key, c) in seen or first and not re.search(FIRST_CHAT, chat.get(c, '')):
            out.append(x)
        seen.add((key, c))
    return out


def judge(server, messages, views, crash, passed):
    """[(ok, text)], and {index of a server line: step} for the lines the steps used"""
    out, used, at, conn, seen = [], {}, 0, None, set()
    for name, pattern, bind in SERVER:
        rx, hit = re.compile(pattern), None
        for i in range(at, len(server)):
            m = rx.search(server[i])
            if m and not (bind == 'same' and m['c'] != conn) and not (bind == 'new' and m['c'] in seen):
                hit = i
                break
        if hit is None:
            out.append((False, f'server log: {name}: NOT FOUND after line {at}'))
            break
        if bind == 'new':
            conn = m['c']
            seen.add(conn)
        out.append((True, f'server log: {name}: line {hit + 1}'))
        used[hit] = name
        at = hit + 1
    for pattern, n in COUNTS:
        have = sum(bool(re.search(pattern, x)) for x in server)
        out.append((have == n, f'server log: {have} x "{pattern}", expected {n}'))
    conns = {m['c'] for m in map(re.compile(S).search, server) if m}
    out.append((len(conns) == 8, f'server log: {len(conns)} sector connections, expected 8'))
    odd = unknown_notes(server)
    out.append((not odd, f'server log: {len(odd)} requests that are not the recording\'s and not known' + ''.join(f'\n       {x[:200]}' for x in odd[:5])))
    at = 0
    for pattern in MESSAGES:
        hit = next((i for i in range(at, len(messages)) if re.search(pattern, messages[i])), None)
        out.append((hit is not None, f'messages: {pattern}' + ('' if hit is not None else ': NOT FOUND')))
        if hit is None:
            break
        at = hit + 1
    rooms = [x for x in messages if 'Changing room from' in x]
    out.append((len(rooms) == 5, f'messages: {len(rooms)} room changes, expected 5'))
    got = [v[0] for v in views]
    out.append((got == VIEWS, f'state log: views {got}'))
    if got == VIEWS:
        out.append(('DialogBoxInterface' in views[9][4], 'state log: a message box in the station where the connection was cut'))
        boxes = [i for i in NO_BOX if 'DialogBoxInterface' in views[i][4]]
        out.append((not boxes, f'state log: no message box anywhere else in the game {boxes}'))
        out.append(('LoginInterface' in views[10][4], 'state log: the login window after the cut'))
        end = views[12]
        out.append(('LoginInterface' in end[4] and end[3] - end[2] >= 3000,
                    f'state log: the login window at the end, {end[3] - end[2]} ms'))
    out.append((not crash, f'no crash line {crash[:2]}'))
    out.append((passed, 'the runner: every step passed, one client process started by it'))
    return out, used


def clicks(path):
    """The steps of e2e.log that needed more than one click"""
    step, out = '', []
    for x in open(path, encoding='utf-8', errors='replace'):
        m = re.search(r' step (\S+): click', x)
        n = re.search(r'^\S+\s+(\d+) click\(s\)', x)
        if ' step ' in x:
            step = m[1] if m else ''
        elif n and step and int(n[1]) > 1:
            out.append(f'{step} {n[1]} clicks')
    return out


REPORT = 'EnB-Next POSIX Crash Report'      # the first line of the client's report (EnB-Next's src/platform/posix/crash_posix.cpp)


def system(run):
    """The system the run came from, by its own log; never by the machine this runs on. -> sys.platform's word, or None"""
    log = open(os.path.join(run, 'e2e.log'), encoding='utf-8', errors='replace').read()
    m = re.search(r"(?m)^\S+ the client's system: (\S+)$", log)
    return m[1] if m else 'win32' if re.search(r'(?m)^\S+ .*; exe [A-Za-z]:[\\/]', log) else None


def crash_signs(run):
    """What only the client's own files say of a crash. macOS and Linux need them: there no CRASH: line is ever written."""
    out, folder, stderr = [], os.path.join(run, 'user', 'crashes'), os.path.join(run, 'client-stderr.txt')
    if os.path.isdir(folder):
        out += [f'user/crashes holds {name}' for name in sorted(os.listdir(folder))]
    else:
        out.append('user/crashes is missing: a crash would not be seen')
    if not os.path.isfile(stderr):
        out.append('client-stderr.txt is missing: a crash would not be seen')
    elif REPORT in open(stderr, encoding='utf-8', errors='replace').read():     # it could not make the file
        out.append('client-stderr.txt holds a crash report')
    if 'the client had ended' in open(os.path.join(run, 'e2e.log'), encoding='utf-8', errors='replace').read():    # route_run.py
        out.append('the client had ended before the runner ended it')
    return out


def load(run):
    server = server_lines(os.path.join(run, 'testserver.log'))
    messages = open(os.path.join(run, 'messages.log'), encoding='utf-8', errors='replace').read().splitlines()
    crash = []
    for name in ('d3d8shot.log', 'events.log'):
        path = os.path.join(run, name)
        if not os.path.isfile(path):
            crash.append(f'{name} is missing: a crash would not be seen')
        else:
            crash += [x[:120] for x in open(path, encoding='utf-8', errors='replace') if re.search(r'(^|\s)CRASH:', x)]
    crash += crash_signs(run)
    results = glob.glob(os.path.join(run, 'result-*.json'))
    started = len(re.findall(r'client pid \d+', open(os.path.join(run, 'e2e.log'), encoding='utf-8', errors='replace').read()))
    passed = len(results) == 1 and started == 1 and json.load(open(results[0], encoding='utf-8')).get('passed') is True
    return server, messages, state(os.path.join(run, 'state.jsonl')), crash, passed


def prove(server, messages, views, crash, passed):
    ok = lambda *a: all(x for x, _ in judge(*a)[0])
    if not ok(server, messages, views, crash, passed):
        print('PROOF NOT RUN: the undamaged run does not pass')
        return False
    bad, n = [], 0
    _, used = judge(server, messages, views, crash, passed)

    def must_fail(text, *a):
        nonlocal n
        n += 1
        if ok(*a):
            bad.append(text)
    for i, name in used.items():
        must_fail(f'without line {i + 1} ({name})', server[:i] + server[i + 1:], messages, views, crash, passed)
    logins = [i for i, x in enumerate(server) if 'received LOGIN ' in x]
    for i in logins:
        must_fail('a second LOGIN', server[:i + 1] + server[i:], messages, views, crash, passed)
    joins = [i for i, x in enumerate(server) if 'MASTER_JOIN for character' in x]
    for i in joins:
        x = server[i].replace(str(ELANOR), 'X').replace(str(ZANOR), str(ELANOR)).replace('X', str(ZANOR))
        must_fail('the other character', server[:i] + [x] + server[i + 1:], messages, views, crash, passed)
    for i, x in enumerate(server):
        m = re.search(r'conversation: (\S+) is trigger \d+: \d+ replies$', x)
        if m:
            must_fail(f'line {i + 1}, {m[1]} with another payload',
                      server[:i] + [x + "; 1 of 10 bytes differ from the recording's, the first at 6"] + server[i + 1:], messages, views, crash, passed)
        if re.search(NOTES, x):
            must_fail(f'line {i + 1} twice', server[:i + 1] + server[i:], messages, views, crash, passed)
    for i, c in [(i, re.search(S, server[i])['c']) for i in logins]:
        extra = f'Sector connection #{c}: conversation: WARP not in the recording (0 recorded triggers left)'
        must_fail(f'a WARP too many on connection {c}', server[:i + 2] + [extra] + server[i + 2:], messages, views, crash, passed)
    for i, x in enumerate(server):
        if re.search(r': received (WARP|ACTION|STARBASE_REQUEST|STARBASE_ROOM_CHANGE|CLIENT_CHAT_REQUEST|START_ACK) ', x):
            must_fail(f'line {i + 1} received twice', server[:i + 1] + server[i:], messages, views, crash, passed)
    must_fail('no cut', [x for x in server if ': drop: ' not in x], messages, views, crash, passed)
    must_fail('log ends at the cut', server[:next(i for i, x in enumerate(server) if ': drop: ' in x) + 1], messages, views, crash, passed)
    for i, x in enumerate(messages):
        if 'Changing room from' in x or 'LoginTask: accepting focus' in x:
            must_fail(f'without message "{x[-60:]}"', server, messages[:i] + messages[i + 1:], views, crash, passed)
    for i in range(len(views)):
        must_fail(f'without view {i}', server, messages, views[:i] + views[i + 1:], crash, passed)
    nobox = [v[:4] + [[w for w in v[4] if w != 'DialogBoxInterface']] for v in views]
    must_fail('no message box', server, messages, nobox, crash, passed)
    for i in NO_BOX:
        box = views[:i] + [views[i][:4] + [views[i][4] + ['DialogBoxInterface']]] + views[i + 1:]
        must_fail(f'a message box in view {i}', server, messages, box, crash, passed)
    must_fail('a crash', server, messages, views, ['CRASH:'], passed)
    ended = 'the folder the client worked in: not known, the client had ended\n'
    for name, text in (('user/crashes/crash-001.txt', ''), ('client-stderr.txt', REPORT + '\n'), ('e2e.log', ended),
                       ('user/crashes', None), ('client-stderr.txt', None)):       # None: taken away
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, name)
            os.makedirs(os.path.join(d, 'user', 'crashes'))
            for x in ('client-stderr.txt', 'e2e.log'):
                open(os.path.join(d, x), 'w').close()
            clean = crash_signs(d)
            if text is not None:
                with open(path, 'w') as f:
                    f.write(text)
            else:
                (os.rmdir if os.path.isdir(path) else os.remove)(path)
            must_fail(f'a crash told by {name}' if text is not None else f'without {name}', server, messages, views,
                      [x for x in crash_signs(d) if x not in clean], passed)
    must_fail('the runner failed', server, messages, views, crash, False)
    print(f'PROOF {n - len(bad)} of {n} damaged copies fail' + ''.join(f'\n  STILL PASSES: {x}' for x in bad))
    return not bad


def main():
    data = load(sys.argv[1])
    items, _ = judge(*data)
    for good, text in items:
        print('ok  ' if good else 'FAIL', text)
    of = system(sys.argv[1])
    print('system', of or 'not known (the log does not say it)',
          '' if of == 'win32' else '- on macOS and Linux "no crash line" says nothing: the crash reports are what counts')
    notes = [x[:200] for x in data[0] if re.search(NOTES, x)]
    for x in notes + clicks(os.path.join(sys.argv[1], 'e2e.log')):
        print('note', x)
    good = all(x for x, _ in items)
    if '--prove' in sys.argv[2:]:
        good = prove(*data) and good
    print('RES', 'PASS' if good else 'FAIL', f'{sum(x for x, _ in items)}/{len(items)} notes={len(notes)}')
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
