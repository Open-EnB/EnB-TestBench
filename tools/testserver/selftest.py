"""The test server's self-test: plays the client's side of the login in Python (no game client) against a running
testserver, as the client does it: GET /AuthLogin, the global connection's RSA key exchange and RC4 streams,
VERSION_REQUEST, GLOBAL_CONNECT (expects GLOBAL_LOGIN then GLOBAL_AVATAR_LIST) and GLOBAL_TICKET_REQUEST for
slot 0. Prints one line per step and the names in the avatar list; exit code 0 when every step passed.

    python tools/testserver/selftest.py --ready READY_FILE [--serverinfo absent|full|norenewal]
    python tools/testserver/selftest.py --ready READY_FILE --auth ANSWER
    python tools/testserver/selftest.py --ready READY_FILE --drop global|global_refuse|global_silent|global_connect

--serverinfo says what the scenario's [ServerInfo] is: absent (no section: GET /ServerInfo is a 404), full
(`serverinfo.ini`: answered, LKeyUrl at /renew/touch) or norenewal (`serverinfo_norenewal.ini`: LKeyUrl empty).
--auth ANSWER (`auth_ANSWER.ini`: [AuthLogin] Answer=, [Log] RawAuthRequest=1) checks that one failure answer on GET and
POST /AuthLogin and the raw request's log lines.
--drop MODE (`drop_MODE.ini`: [Drop], AUTH-02) logs in on the global server, makes the scripted drop happen (the first
GLOBAL_TICKET_REQUEST is answered, then the server closes the connection, or goes silent) and checks the reconnect and
the log's drop and reconnect lines. The master's and sector's drops are checked by the C++ self-test (`--drop`).
The serverinfo modes check only the HTTP side (ServerInfo, POST /AuthLogin, POST renewal and the log's lines).
"""
import argparse
import random
import socket
import struct
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


class Rc4:
    def __init__(self, key):
        s = list(range(256))
        j = 0
        for i in range(256):
            j = (j + s[i] + key[i % len(key)]) & 255
            s[i], s[j] = s[j], s[i]
        self.s, self.i, self.j = s, 0, 0

    def crypt(self, data):
        out = bytearray()
        s = self.s
        for b in data:
            self.i = (self.i + 1) & 255
            self.j = (self.j + s[self.i]) & 255
            s[self.i], s[self.j] = s[self.j], s[self.i]
            out.append(b ^ s[(s[self.i] + s[self.j]) & 255])
        return bytes(out)


def recv_exact(sock, n):
    data = b''
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise SystemExit(f'FAIL: the server closed after {len(data)} of {n} bytes')
        data += chunk
    return data


class Global:
    def __init__(self, address, port):
        self.sock = socket.create_connection((address, port), timeout=10)
        n_len = struct.unpack('>I', recv_exact(self.sock, 4))[0]
        n = int.from_bytes(recv_exact(self.sock, n_len), 'big')
        e_len = struct.unpack('>I', recv_exact(self.sock, 4))[0]
        e = int.from_bytes(recv_exact(self.sock, e_len), 'big')
        print(f'ok   public key: {n.bit_length()}-bit modulus, exponent {e}')
        r = random.Random(1)
        key = r.getrandbits(64)
        m = key | (r.getrandbits(n.bit_length() - 66) << 64)
        c = pow(m, e, n).to_bytes((n.bit_length() + 7) // 8, 'big')
        self.sock.sendall(struct.pack('>I', len(c)) + c)
        k = key.to_bytes(8, 'little')
        self.send_rc4, self.recv_rc4 = Rc4(k), Rc4(k)

    def send(self, opcode, payload):
        self.sock.sendall(self.send_rc4.crypt(struct.pack('<HH', len(payload) + 4, opcode) + payload))

    def receive(self):
        size, opcode = struct.unpack('<HH', self.recv_rc4.crypt(recv_exact(self.sock, 4)))
        return opcode, self.recv_rc4.crypt(recv_exact(self.sock, size - 4))


def prefixed(text):
    b = text.encode() + b'\0'
    return struct.pack('<I', len(b)) + b


def http(addr, port, path, data=None):
    """(status, body) of GET path, or of POST path with data (a dict, form-encoded)."""
    req = urllib.request.Request(
        f'http://{addr}:{port}{path}',
        data=None if data is None else urllib.parse.urlencode(data).encode(),
        headers={} if data is None else {'Content-Type': 'application/x-www-form-urlencoded'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def check(cond, what):
    if not cond:
        raise SystemExit(f'FAIL: {what}')
    print(f'ok   {what}')


def reply_lines(body):
    return [line.split('=', 1) for line in body.replace('\r\n', '\n').split('\n') if '=' in line]


def raw(addr, port, chunks, pause=0.3):
    """Sends the byte chunks with a pause between them; the whole reply as bytes."""
    import time
    sock = socket.create_connection((addr, int(port)), timeout=10)
    for c in chunks:
        sock.sendall(c)
        time.sleep(pause)
    data = b''
    try:
        while True:
            more = sock.recv(4096)
            if not more:
                break
            data += more
    except OSError:
        pass
    sock.close()
    return data


def post_head(length_lines, path='/AuthLogin'):
    return f'POST {path} HTTP/1.1\r\nHost: t\r\n{length_lines}Connection: close\r\n\r\n'.encode()


def wire_checks(addr, port, mode):
    # the right password behind an encoded name, split across segments: Valid=TRUE only if the whole body was read
    body = b'username=tester&mark=enc1&pass%77ord=secret-pw-value&serviceID=2184&version=2.5'
    r = raw(addr, port, [post_head(f'Content-Length: {len(body)}\r\n') + body[:10], body[10:30], body[30:]])
    check(b' 200 ' in r.split(b'\r\n')[0] and b'Valid=TRUE' in r, 'POST body in three segments: read whole, Valid=TRUE')
    r = raw(addr, port, [post_head('Content-Length: %d\r\n' % len(body)) + body], pause=0)
    check(b' 200 ' in r.split(b'\r\n')[0], 'POST body with its head: answered')
    r = raw(addr, port, [post_head(f'Content-Length: {len(body)}\r\n') + body[:20]], pause=0.5)
    check(b'200' not in r, 'POST body cut short: never answered')
    for bad in ('Content-Length: 1x\r\n', 'Content-Length: 1 2\r\n', 'Content-Length: -5\r\n', 'Content-Length: +5\r\n',
                'Content-Length: \r\n', 'Content-Length: 5\r\nContent-Length: 6\r\n'):
        r = raw(addr, port, [post_head(bad) + b'username=a'], pause=0)
        check(r.startswith(b'HTTP/1.1 400 '), f'POST with {bad.strip()!r}: 400')
    for big in ('16385', '99999999999999999999', '999999999'):
        r = raw(addr, port, [post_head(f'Content-Length: {big}\r\n')], pause=0)
        check(r.startswith(b'HTTP/1.1 413 ') or r.startswith(b'HTTP/1.1 400 '), f'POST with Content-Length {big}: refused')
    r = raw(addr, port, [post_head('Content-Length: 16385\r\n')], pause=0)
    check(r.startswith(b'HTTP/1.1 413 '), 'POST with Content-Length 16385: 413')
    r = raw(addr, port, [post_head('Content-Length: 5\r\ncontent-length: 5 \r\n') + b'a=b&c'], pause=0)
    check(r.startswith(b'HTTP/1.1 200 '), 'POST with the same Content-Length twice: answered')
    pad = b'username=tester&x=' + b'a' * (16384 - 18)
    r = raw(addr, port, [post_head('Content-Length: 16384\r\n') + pad], pause=0)
    check(len(pad) == 16384 and r.startswith(b'HTTP/1.1 200 '), 'POST of exactly 16 KiB: answered')
    r = raw(addr, port, [post_head('Content-Length: 5\r\n', '/base/path/AuthLogin') + b'a=b&c'], pause=0)
    check(r.startswith(b'HTTP/1.1 200 ') and b'Valid=' in r, 'POST <base>/AuthLogin: routed by its last segment')
    r = raw(addr, port, [post_head('Content-Length: %d\r\n' % len('l%6bey=lkeyvalue2'), '/b/misc/touchsession.jsp') + b'l%6bey=lkeyvalue2'],
            pause=0)
    check(r.startswith(b'HTTP/1.1 200 ') and r.endswith(b'Success'), 'POST <base>/touchsession.jsp, name l%6bey: Success')
    if mode != 'absent':
        status, _ = http(addr, port, '/some/base/ServerInfo')
        check(status == 200, 'GET <base>/ServerInfo: answered')


LEGACY_GET_REPLY = (b'HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nServer: AuthServer/2.5\r\nContent-Length: 32\r\n'
                    b'Connection: close\r\n\r\nValid=TRUE\r\nTicket=testbench-1\r\n')


POST_OK_REPLY = (b'HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nServer: AuthServer/2.5\r\nContent-Length: 40\r\n'
                 b'Connection: close\r\n\r\nValid=TRUE\r\nTicket=ticket-secret-value\r\n')
POST_FALSE_REPLY = (b'HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nServer: AuthServer/2.5\r\nContent-Length: 13\r\n'
                    b'Connection: close\r\n\r\nValid=FALSE\r\n')


def legacy_get(addr, port, log):
    """The retail GET /AuthLogin: its reply bytes and its two log lines are fixed strings (as on main)."""
    r = raw(addr, port, [b'GET /AuthLogin?username=tester&password=secret&serviceID=2184&version=2.5 HTTP/1.1\r\n'
                         b'Host: t\r\nConnection: close\r\n\r\n'], pause=0)
    check(r == LEGACY_GET_REPLY, 'legacy GET /AuthLogin: reply bytes unchanged')
    tails = log.replace('\r\n', '\n').split('\n')
    check(any(l.endswith('<- GET /AuthLogin password=(not logged) serviceid=2184 username=tester version=2.5') for l in tails),
          'legacy GET /AuthLogin: request log line unchanged')
    check(any(l.endswith('-> 200 Valid=TRUE Ticket=testbench-1') for l in tails),
          'legacy GET /AuthLogin: answer log line unchanged')
    check(' raw ' not in log, 'RawAuthRequest off: no raw lines in the log')


def http_checks(addr, port, mode, log_path):
    status, body = http(addr, port, '/ServerInfo')
    if mode == 'absent':
        check(status == 404, 'ServerInfo absent: 404')
    else:
        pairs = reply_lines(body)
        check(status == 200 and ['Features', 'post-auth'] in pairs, 'ServerInfo answered: Features=post-auth')
        want = '/renew/touch' if mode == 'full' else ''
        lkey = dict(pairs[::-1]).get('LKeyUrl')
        check(lkey is not None and lkey.endswith(want) and (mode == 'full') == bool(lkey),
              f'ServerInfo LKeyUrl {"set" if want else "empty (renewal off)"}')
    form = {'username': 'tester', 'password': 'secret-pw-value', 'serviceID': '2184', 'version': '2.5'}
    status, body = http(addr, port, '/AuthLogin', form)
    f = dict(reply_lines(body))
    check(status == 200 and f.get('Valid') == 'TRUE' and f.get('Ticket'), 'POST /AuthLogin: Valid=TRUE with a ticket')
    if mode != 'absent':  # a scenario with an account password
        status, body = http(addr, port, '/AuthLogin', dict(form, password='wrong'))
        check(status == 200 and dict(reply_lines(body)).get('Valid') == 'FALSE', 'POST /AuthLogin, wrong password: Valid=FALSE')
    if mode != 'absent':    # the POST /AuthLogin answers, as fixed strings (options off)
        for pw, want in (('secret-pw-value', POST_OK_REPLY), ('wrong', POST_FALSE_REPLY)):
            data = f'username=tester&password={pw}&serviceID=2184&version=2.5'.encode()
            r = raw(addr, port, [post_head(f'Content-Length: {len(data)}\r\n') + data], pause=0)
            check(r == want, f'POST /AuthLogin, {"right" if pw != "wrong" else "wrong"} password: reply bytes unchanged')
    touch = '/renew/touch' if mode == 'full' else '/misc/touchsession.jsp'
    status, body = http(addr, port, touch, {'lkey': 'session-key-value'})
    check(status == 200 and body.startswith('Success'), f'POST {touch}: Success')
    if mode == 'full':  # LKeyUrl's path exactly: another path with the same last segment is not the renewal
        try:
            status, body = http(addr, port, '/wrong/touch', {'lkey': 'session-key-value'})
        except Exception as e:      # an HTTP error status is a refusal too
            status, body = getattr(e, 'code', 0), ''
        check(not (status == 200 and body.startswith('Success')), 'POST /wrong/touch: not the renewal')
    status, body = http(addr, port, touch, {'lkey': ''})
    check(status == 200 and not body.startswith('Success'), f'POST {touch}, empty lkey: not Success')
    wire_checks(addr, port, mode)
    log = open(log_path, encoding='utf-8', errors='replace').read()
    for want in ('POST /AuthLogin password=(not logged) serviceid=2184 username=tester version=2.5',
                 f'POST {touch} lkey=(not logged)'):
        check(want in log, f'log has "{want}"')
    secrets = ['secret-pw-value', 'session-key-value', 'hunter2value', 'lkeyvalue2']
    if mode != 'absent':  # (the legacy GET /AuthLogin logs its ticket, as before; only these scenarios never send it)
        secrets.append('ticket-secret-value')
    check(not [v for v in secrets if v in log], 'log holds no password, lkey or ticket value')
    check('pass%77ord' not in log and 'mark=enc1 password=(not logged) serviceid=2184 username=tester' in log,
          'a percent-encoded name (pass%77ord, l%6bey) is decoded, then redacted')
    if mode != 'absent':
        tails = log.replace('\r\n', '\n').split('\n')
        check(sum(l.endswith('-> 200 Valid=TRUE Ticket=(not logged)') for l in tails) >= 2 and
              sum(l.endswith('-> 200 Valid=FALSE') for l in tails) >= 1 and ' raw ' not in log,
              'POST /AuthLogin answer log lines unchanged, no raw lines with the option off')
    if mode == 'absent':
        legacy_get(addr, port, log)


AUTH_GET = (b'GET /AuthLogin?username=tester&PassWord=get-secret-pw&Ticket=get-secret-ticket&l%4bey=get-secret-lkey'
            b'&serviceID=2184 HTTP/1.1\r\nuser-AGENT: EnBTestClient/1.0 (x)\r\nX-MiXeD-Case: Yes\r\nHost: t\r\n'
            b'Connection: close\r\n\r\n')
AUTH_BODY = b'username=tester&PassWord=post-secret-pw&TICKET=post-secret-ticket&l%4bey=post-secret-lkey&serviceID=2184'
AUTH_POST = (b'POST /AuthLogin HTTP/1.1\r\nHost: t\r\nUser-Agent: EnBTestClient/1.0 (x)\r\n'
             b'Content-Type: application/x-www-form-urlencoded\r\nContent-Length: %d\r\nConnection: close\r\n\r\n'
             % len(AUTH_BODY) + AUTH_BODY)
# (status line prefix, body) per answer; the scenarios give Code=3, Message=Account suspended, the default Location
AUTH_ANSWERS = {
    'raw': (b'HTTP/1.1 200 ', b'Valid=TRUE\r\nTicket=testbench-1\r\n'),   # auth_raw.ini: no fault answer
    'valid_false': (b'HTTP/1.1 200 ', b'Valid=FALSE\r\n'),
    'valid_false_code': (b'HTTP/1.1 200 ', b'Valid=FALSE\r\nCode=3\r\nMessage=Account suspended\r\n'),
    'valid_false_reason': (b'HTTP/1.1 200 ', b'Valid=FALSE\r\nreasoncode=3\r\nreasontext=Account suspended\r\n'
                           b'reasonurl=https://example.invalid/help\r\n'),
    'http500': (b'HTTP/1.1 500 ', b''),
    'no_valid': (b'HTTP/1.1 200 ', b'Ticket=x\r\n'),
    'redirect302': (b'HTTP/1.1 302 ', b''),
}


def hang_once(addr, port, request, what):
    """The request is read and never answered: nothing comes back within the client's own timeout; closing is the
    client giving up."""
    import time
    sock = socket.create_connection((addr, int(port)), timeout=10)
    sock.sendall(request)
    sock.settimeout(1.5)
    try:
        got = sock.recv(4096)
    except socket.timeout:
        got = None
    check(got is None, f'{what}: no answer within the client\'s 1.5 s timeout, the connection still open')
    sock.close()
    time.sleep(0.6)


def raw_extras(addr, port):
    """The raw log's harder inputs: credential headers, a JSON body, no Content-Type, repeated keys, + and
    %-encoded names, a form Content-Type with a parameter and another case."""
    def post(body, ctype, extra=''):
        ct = f'Content-Type: {ctype}\r\n' if ctype else ''
        return (f'POST /AuthLogin HTTP/1.1\r\nHost: t\r\n{extra}{ct}Content-Length: {len(body)}\r\n'
                f'Connection: close\r\n\r\n').encode() + body
    for r in (
        post(b'{"a":"json-secret"}', 'application/json', 'authorization: Bearer bearer-secret\r\nCookie: sid=cookie-secret\r\n'
             'Proxy-Authorization: Basic proxy-secret\r\nSet-Cookie: s=cookie-secret\r\n'),
        post(b'raw-secret', ''),
        post(b'a=1&a=2&b+c=3&d%20e=4&%2526f=5&PassWord=rep-secret&password=rep-secret',
             'Application/X-WWW-Form-Urlencoded; charset=UTF-8'),
        post(b'x=1&Ticket=rep-secret', 'application/x-www-form-urlencoded'),
        # a folded credential header: its continuation line is redacted too
        post(b'y=1', 'application/x-www-form-urlencoded', 'Authorization: Basic\r\n fold-secret\r\n'),
        # two Content-Types (a form one first): not read as a form
        post(b'dup-secret=1', 'application/x-www-form-urlencoded', 'Content-Type: application/json\r\n'),
        b'GET /AuthLogin?a=1&a=2&PASSWORD=rep-secret&Pass+word=1&password=rep-secret HTTP/1.1\r\nHost: t\r\n'
        b'Connection: close\r\n\r\n',
    ):
        raw(addr, port, [r], pause=0)


EXTRA_LOG = (
    'raw header: authorization: (not logged)', 'raw header: Cookie: (not logged)',
    'raw header: Proxy-Authorization: (not logged)', 'raw header: Set-Cookie: (not logged)',
    'raw body: 19 bytes, Content-Type application/json (not logged)',
    'raw body: 10 bytes, Content-Type (none) (not logged)',
    'raw header: (continuation, not logged)',
    'raw body: 12 bytes, Content-Type application/x-www-form-urlencoded (not logged)',
    'raw body keys: a,a,b+c,d%20e,%2526f,PassWord,password',
    'raw body keys: x,Ticket',
    'raw request line: GET /AuthLogin?a=1&a=2&PASSWORD=(not logged)&Pass+word=1&password=(not logged) HTTP/1.1')


def auth_checks(addr, port, cfg, answer, log_path):
    if answer == 'refuse':
        try:
            socket.create_connection((addr, int(port)), timeout=5).close()
            refused = False
        except ConnectionRefusedError:
            refused = True
        check(refused, 'refuse: the connection to the auth port is refused')
        socket.create_connection((addr, int(cfg['global_port'])), timeout=5).close()
        check(True, 'refuse: the global port still listens')
        return
    if answer == 'hang':
        hang_once(addr, port, AUTH_GET, 'hang, GET /AuthLogin')
        hang_once(addr, port, AUTH_POST, 'hang, POST /AuthLogin')
    else:
        status, body = AUTH_ANSWERS[answer]
        for what, request in (('GET', AUTH_GET), ('POST', AUTH_POST)):
            r = raw(addr, port, [request], pause=0)
            head, _, got = r.partition(b'\r\n\r\n')
            check(head.startswith(status), f'{answer}, {what} /AuthLogin: {status.decode().strip()}')
            check(got == body, f'{answer}, {what} /AuthLogin: body {body!r}')
            if answer == 'redirect302':
                check(b'\r\nLocation: /elsewhere/AuthLogin\r\n' in head, 'redirect302: Location /elsewhere/AuthLogin')
    if answer != 'hang':    # (a hang would hold each of these for the client's timeout)
        raw_extras(addr, port)
    log = open(log_path, encoding='utf-8', errors='replace').read()
    lines = log.replace('\r\n', '\n').split('\n')
    if answer == 'raw':     # no fault answer: the normal success, its ticket never logged
        check(sum(l.endswith('-> 200 Valid=TRUE Ticket=(not logged)') for l in lines) >= 2 and 'testbench-1' not in log,
              'raw, no fault answer: GET and POST success logs say Ticket=(not logged), the ticket is nowhere in the log')
    if answer == 'hang':
        check(sum(' closed by the client after ' in l and l.endswith('ms of the server\'s clock, unanswered') for l in lines) == 2,
              'hang: the log says when each client gave up, with the time elapsed')
    check(any(l.endswith('raw request line: GET /AuthLogin?username=tester&PassWord=(not logged)&Ticket=(not logged)&'
                         'l%4bey=(not logged)&serviceID=2184 HTTP/1.1') for l in lines),
          'raw log: the request line as received (key order and case), values redacted after decoding the names')
    check(any(l.endswith('raw request line: POST /AuthLogin HTTP/1.1') for l in lines), 'raw log: the POST request line')
    for want in ('raw header: user-AGENT: EnBTestClient/1.0 (x)', 'raw header: X-MiXeD-Case: Yes', 'raw header: Host: t',
                 'raw header: Content-Type: application/x-www-form-urlencoded', 'raw header: User-Agent: EnBTestClient/1.0 (x)',
                 'raw body keys: username,PassWord,TICKET,l%4bey,serviceID') + (() if answer == 'hang' else EXTRA_LOG):
        check(any(l.endswith(want) for l in lines), f'raw log: "{want}"')
    heads = [l.split('raw header: ', 1)[1] for l in lines if 'raw header: ' in l][:3]
    check(heads == ['user-AGENT: EnBTestClient/1.0 (x)', 'X-MiXeD-Case: Yes', 'Host: t'], 'raw log: headers in arrival order')
    check(not [v for v in ('get-secret', 'post-secret', 'bearer-secret', 'cookie-secret', 'proxy-secret', 'json-secret',
                           'raw-secret', 'rep-secret', 'fold-secret', 'dup-secret') if v in log], 'raw log: no password, lkey, ticket, credential header or odd-body value')


def control(cfg, line):
    """One line to the control port ('sync T': the clock to T, then the answer 't=T'); the answer."""
    with socket.create_connection((cfg['address'], int(cfg['control_port'])), timeout=10) as sock:
        sock.sendall(line.encode() + b'\n')
        return sock.recv(200).decode().strip()


def renewal_checks(addr, port, cfg, log_path):
    """[Renewal] FailFirst=2, [Clock] Marks=1000,5000, ServerInfo's @SERVER@ and the panel pages (renewal.ini)."""
    status, body = http(addr, port, '/ServerInfo')
    pairs = dict(reply_lines(body))
    check(status == 200 and pairs.get('LKeyUrl') == f'http://{addr}:{port}/renew/touch',
          '@SERVER@ in LKeyUrl becomes this server\'s host:port')
    check(pairs.get('Panel.HELP') == f'http://{addr}:{port}/panel/help' and '@' not in body.replace('@SERVER@x', ''),
          '@SERVER@ in Panel.HELP becomes this server\'s host:port, none is left')
    check(pairs.get('Panel.CREDITS') == 'https://example.invalid/panel/credits', 'a value without the placeholder is as written')
    status, body = http(addr, port, '/panel/help?characterid=1&lkey=never-logged-value')
    check(status == 200 and 'panel help' in body, 'GET /panel/help: a page that names the panel')
    # retail's GET touch without lkey= is answered as before and is not counted; with it, it shares the count with the POST
    status, body = http(addr, port, '/misc/touchsession.jsp')
    check(status == 200 and body.startswith('Success'), 'GET touchsession.jsp without lkey=: answered Success, not counted')
    answers = [http(addr, port, '/misc/touchsession.jsp?lkey=session-key-value')[1],
               http(addr, port, '/renew/touch', {'lkey': 'session-key-value'})[1],
               http(addr, port, '/renew/touch', {'lkey': 'session-key-value'})[1],
               http(addr, port, '/misc/touchsession.jsp?lkey=session-key-value')[1]]
    check([a.startswith('Success') for a in answers] == [False, False, True, True],
          'FailFirst=2: the first two keyed touches (GET and POST share the count) answer Failed, the later ones Success')
    status, body = http(addr, port, '/renew/touch', {'lkey': ''})
    check(status == 200 and not body.startswith('Success'), 'an empty lkey is still Failed, and is not counted')
    # the server runs --pace wall here, so its clock may be past T by the host's own ms: at least T, never less
    def synced(t):
        return int(control(cfg, f'sync {t}').split('=')[1].split()[0])
    check(synced(500) >= 500, 'sync 500: the clock is at 500 or a little more')
    log_now = open(log_path, encoding='utf-8', errors='replace').read()
    check('clock mark' not in log_now, 'no clock mark before the clock reaches the first (1000 ms)')
    check(synced(1000) >= 1000, 'sync 1000')
    check(synced(6000) >= 6000, 'sync 6000 (past the second mark)')
    check(synced(6000) >= 6000, 'sync 6000 again')
    log = open(log_path, encoding='utf-8', errors='replace').read()
    marks = [l.split(' ', 2)[2] for l in log.replace('\r\n', '\n').split('\n') if 'clock mark' in l]
    check([m.split('clock mark ')[1] for m in marks] == ['1000', '5000'], 'each clock mark is logged once, in order, when reached')
    first = next(l for l in log.split('\n') if 'clock mark 1000' in l)
    check(int(first.split()[0][2:]) >= 1000, 'the mark 1000 is logged at t=1000 or later')
    check('never-logged-value' not in log and 'GET /panel/help' in log and '200 panel help' in log,
          'the panel page is logged by its path only, with no query')
    # last: the server runs --pace wall, and a refused connect takes seconds on Windows (the clock marks above would be passed)
    panel_checks(addr, port, cfg, pairs, log_path)


def panel_checks(addr, port, cfg, pairs, log_path):
    """The panel listener (WebView2 reaches loopback at 127.0.0.1 only): @PANELHOST@ is 127.0.0.1 and the port the ready
    file names, the page is served there, and nothing else is."""
    panel = int(cfg.get('panel_port', 0))
    check(panel > 0 and panel != int(port), 'the ready file names a panel_port (the OS picked it, not the auth port)')
    check(pairs.get('Panel.RNW') == f'http://127.0.0.1:{panel}/panel/rnw',
          '@PANELHOST@ in Panel.RNW becomes 127.0.0.1:<panel_port>')
    status, body = http('127.0.0.1', panel, '/panel/rnw?characterid=1&lkey=never-logged-value')
    check(status == 200 and 'panel rnw' in body, 'GET /panel/rnw on 127.0.0.1:<panel_port>: the page that names the panel')
    status, body = http('127.0.0.1', panel, '/panel/anything')
    check(status == 200 and 'panel anything' in body, 'any /panel/NAME is served, as on the auth port')
    # a panel name that is another route's last segment is still a page, never that route's answer
    for name in ('serverinfo', 'authlogin', 'touchsession.jsp'):
        status, body = http('127.0.0.1', panel, f'/panel/{name}?lkey=session-key-value')
        check(status == 200 and f'panel {name}' in body and 'Features=' not in body and 'Valid=' not in body and 'Success' not in body,
              f'GET /panel/{name} on the panel listener: the panel page for "{name}", not that route\'s answer')
    for what, args in (('GET /AuthLogin', ('/AuthLogin?username=tester&password=secret-pw-value&serviceID=2184&version=2.5',)),
                       ('POST /AuthLogin', ('/AuthLogin', {'username': 'tester', 'password': 'secret-pw-value'})),
                       ('GET /ServerInfo', ('/ServerInfo',)),
                       ('POST /renew/touch', ('/renew/touch', {'lkey': 'session-key-value'})),
                       ('GET touchsession.jsp', ('/misc/touchsession.jsp?lkey=session-key-value',)),
                       ('GET /', ('/',))):
        status, body = http('127.0.0.1', panel, *args)
        check(status == 404 and not body, f'{what} on the panel listener: 404, nothing served')
    if addr == '127.0.0.1':     # macOS has no other loopback address: nowhere else to ask
        print('  not checked here: the panel listener is on 127.0.0.1 only (the server itself is on 127.0.0.1)')
    else:
        try:
            socket.create_connection((addr, panel), timeout=3).close()
            refused = False
        except OSError:
            refused = True
        check(refused, f'the panel listener is on 127.0.0.1 only: {addr}:<panel_port> is refused')
    log = open(log_path, encoding='utf-8', errors='replace').read().replace('\r\n', '\n').split('\n')
    start = next(l for l in log if 'listening on' in l)
    check(f', panel 127.0.0.1:{panel}' in start, 'the start-up line names the panel listener')
    mine = [l for l in log if ' panel#' in l]
    check(any(' panel#1 <- GET /panel/rnw' in l for l in mine) and any(' -> 200 panel rnw' in l for l in mine),
          'log: the page is logged on panel#N as on the auth port ("<- GET /panel/rnw", "-> 200 panel rnw")')
    answers = [l.split(' -> ', 1)[1] for l in mine if ' -> ' in l]
    check(any(' <- GET /AuthLogin' in l for l in mine) and answers.count('404') == 6 and
          all(a == '404' or a.startswith('200 panel ') for a in answers) and 'secret-pw-value' not in '\n'.join(log),
          'log: a refused request is "<- GET /AuthLogin" and "-> 404" on panel#N, no answer but 404 or a panel page, no secret')
    check(any(' panel#' in l and l.endswith(' -> 200 panel serverinfo') for l in log), 'log: /panel/serverinfo is "200 panel serverinfo" on panel#N')
    check(not any('never-logged-value' in l for l in log), 'the panel page is logged by its path only, with no query')


def global_login(addr, cfg, ticket):
    """A global connection as the client opens it, to the avatar list; the Global."""
    g = Global(addr, int(cfg['global_port']))
    g.send(0, struct.pack('>ii', 42, 0))
    op, p = g.receive()
    check(op == 1 and struct.unpack('<i', p)[0] == 0, 'VERSION_RESPONSE status 0')
    g.send(109, prefixed(ticket) + prefixed('123456'))
    ops = [g.receive()[0], g.receive()[0]]
    check(ops == [118, 112], 'GLOBAL_LOGIN, then GLOBAL_AVATAR_LIST')
    return g


def closed_by_server(sock, wait=5):
    """True when the server ended the connection (EOF or a reset) within wait seconds; False if it stayed silent."""
    sock.settimeout(wait)
    try:
        return sock.recv(1) == b''
    except socket.timeout:
        return False
    except OSError:
        return True


def ticket_request(g):
    g.send(110, struct.pack('>i', 0))
    op, p = g.receive()
    check(op == 111 and struct.unpack_from('>i', p)[0] == 0, 'GLOBAL_TICKET status 0')


def drop_checks(addr, cfg, mode, log_path):
    """AUTH-02, the global connection (scenarios drop_global, drop_global_refuse, drop_global_silent): the Nth
    (first) GLOBAL_TICKET_REQUEST is answered, then the server drops the connection."""
    import time
    ticket = http(addr, int(cfg['auth_port']), '/AuthLogin?username=tester&password=x&serviceID=2184&version=2.5')[1]
    ticket = dict(reply_lines(ticket))['Ticket']
    if mode == 'global_connect':             # When=before: GLOBAL_CONNECT is dropped unanswered (drop_global_connect.ini)
        g = Global(addr, int(cfg['global_port']))
        g.send(0, struct.pack('>ii', 42, 0))
        check(g.receive()[0] == 1, 'VERSION_RESPONSE before the drop')
        g.send(109, prefixed(ticket) + prefixed('123456'))
        check(closed_by_server(g.sock), 'drop (before): GLOBAL_CONNECT unanswered, the connection closed with no GLOBAL_LOGIN')
        g.sock.close()
        time.sleep(0.3)
        g2 = global_login(addr, cfg, ticket)
        ticket_request(g2)
        g2.sock.close()
        time.sleep(0.3)
        lines = open(log_path, encoding='utf-8', errors='replace').read().replace('\r\n', '\n').split('\n')
        drops = [l for l in lines if ' -- drop: ' in l]
        check(len(drops) == 1 and ' global#1 ' in drops[0] and drops[0].endswith(
            'drop: closed by the server at client message 1st GLOBAL_CONNECT (0x006d), not answered'),
            'log: one drop line, on global#1, "at client message 1st GLOBAL_CONNECT (0x006d), not answered"')
        check(sum('GLOBAL_LOGIN' in l and ' -> ' in l for l in lines) == 1 and
              sum('reconnect after the drop: accepted' in l and ' global#2 ' in l for l in lines) == 1,
              'log: GLOBAL_LOGIN sent once (to the reconnect), one reconnect line on global#2')
        return
    g = global_login(addr, cfg, ticket)
    ticket_request(g)                        # answered before the drop
    if mode == 'global_silent':
        check(not closed_by_server(g.sock, 1.5), 'drop (silent): the connection stays open, no EOF')
        g.send(110, struct.pack('>i', 0))
        g.sock.settimeout(1.5)
        try:
            got = g.sock.recv(1)
        except socket.timeout:
            got = None
        check(got is None, 'drop (silent): a second GLOBAL_TICKET_REQUEST is never answered')
    else:
        check(closed_by_server(g.sock), 'drop (close): the server closed the connection after the answer')
    g.sock.close()
    time.sleep(0.3)
    if mode == 'global_refuse':
        sock = socket.create_connection((addr, int(cfg['global_port'])), timeout=5)
        check(closed_by_server(sock), 'reconnect refused: closed with no RSA key sent')
        sock.close()
    else:
        g2 = global_login(addr, cfg, ticket)
        ticket_request(g2)                   # the second one is not the Nth: answered
        ticket_request(g2)                   # and the connection is not dropped again
        check(not closed_by_server(g2.sock, 0.5), 'reconnect: served, the connection is not dropped again')
        g2.sock.close()
    time.sleep(0.3)
    lines = open(log_path, encoding='utf-8', errors='replace').read().replace('\r\n', '\n').split('\n')
    drops = [l for l in lines if ' -- drop: ' in l]
    want = 'drop: silent from now on after ' if mode == 'global_silent' else 'drop: closed by the server after '
    check(len(drops) == 1 and want + 'client message 1st GLOBAL_TICKET_REQUEST (0x006e)' in drops[0] and ' global#1 ' in drops[0],
          'log: one drop line, on global#1, naming the message')
    re_ = [l for l in lines if 'reconnect after the drop' in l]
    check(len(re_) == 1 and ' global#2 ' in re_[0] and
          ('refused' in re_[0]) == (mode == 'global_refuse') and ('accepted' in re_[0]) == (mode != 'global_refuse'),
          f'log: one reconnect line, on global#2 ({"refused" if mode == "global_refuse" else "accepted"})')


def public_key_message():
    """The server's unaltered public-key message, built here from the key file: {u32 BE length, number} twice, each
    number with a leading 00 when its top bit is set (74 bytes for the test key)."""
    key = dict(line.strip().split('=', 1) for line in
               open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'keys', 'test_rsa.ini'))
               if '=' in line)
    out = b''
    for name in ('Modulus', 'Exponent'):
        v = int(key[name].strip(), 16)
        b = v.to_bytes(v.bit_length() // 8 + 1, 'big')
        out += struct.pack('>I', len(b)) + b
    return out


def fault_bytes(name):
    """What the client is to receive under scenarios/NAME.ini, and whether the server then closes."""
    whole = public_key_message()
    if name == 'silent_global':
        return b'', False
    if name == 'keyfault_truncated':
        return whole[:40], True
    field, value = name.split('_')[1:]
    at = 0 if field == 'mod' else 4 + struct.unpack('>I', whole[:4])[0]
    return whole[:at] + bytes.fromhex(value.rjust(8, '0')) + whole[at + 4:], False


def read_until_quiet(sock, wait=1.0):
    """(every byte received, whether the server closed): reads until EOF or `wait` seconds with nothing."""
    sock.settimeout(wait)
    data = b''
    while True:
        try:
            more = sock.recv(4096)
        except socket.timeout:
            return data, False
        if not more:
            return data, True
        data += more


def log_lines(log_path):
    return open(log_path, encoding='utf-8', errors='replace').read().replace('\r\n', '\n').split('\n')


def fault_checks(addr, cfg, name, log_path):
    """[KeyFault] and [Silent] Connection=global: exactly the named bytes, then silence or the close; every connection."""
    want, closes = fault_bytes(name)
    for n in (1, 2):
        sock = socket.create_connection((addr, int(cfg['global_port'])), timeout=5)
        got, closed = read_until_quiet(sock)
        check(got == want, f'global#{n}: the client received exactly the {len(want)} expected bytes: {got.hex() or "(none)"}')
        check(closed == closes, f'global#{n}: ' + ('then closed by the server' if closes else 'kept open, nothing more'))
        if not closes:
            sock.sendall(b'\0\0\0\1\2')       # a reply, as a client would send it
            check(read_until_quiet(sock) == (b'', False), f'global#{n}: nothing answers what the client sends')
        sock.close()
    time.sleep(0.5)
    lines = log_lines(log_path)
    if name == 'silent_global':
        check(any(l.endswith(' global#1 -- silent: accepted, 0 bytes sent, nothing will be sent') for l in lines),
              'log: the silent line names the fault and 0 bytes')
        check(any(' global#1 -- silent: closed by the client after ' in l and l.endswith(', 5 bytes received')
                  for l in lines), "log: the client's close, with the time and its bytes")
        return
    sent = [l for l in lines if ' global#1 -> keyfault ' in l]
    check(len(sent) == 1 and f': {len(want)} of {len(public_key_message())} bytes sent' in sent[0]
          and sent[0].split(' | ')[1].replace(' ', '').lower() == want.hex(),
          f'log: one keyfault line with the {len(want)} bytes sent: {sent[0].split(" global#1 -> ")[1] if sent else ""}')
    if closes:
        check(any(l.endswith(' global#1 -- keyfault: closed by the server') for l in lines), 'log: the close')


def silent_master_checks(addr, cfg, expect_reply, log_path):
    """[Silent] Connection=master: a SYN1 gets no datagram back (a normal scenario answers it: the control), and the log
    says so once it stops."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(1.0)
    syn1 = bytes((0x00, 0x14, 0x12, 0x34))
    replies = 0
    for _ in range(2):
        s.sendto(syn1, (addr, int(cfg['master_port'])))
        try:
            s.recvfrom(2048)
            replies += 1
        except socket.timeout:
            pass
    s.close()
    if expect_reply:
        check(replies > 0, 'control: the master answers this SYN1')
        return
    check(replies == 0, 'silent master: two SYN1s, nothing back')
    time.sleep(6.5)
    lines = log_lines(log_path)
    check(sum(l.endswith('nothing will be: 00141234') for l in lines) == 1 and not [l for l in lines if 'differs' in l],
          'log: the first datagram in hex; its identical repeat is not logged')
    # a new session number is a line; a repeat of it is not; then more than the cap's worth of different ones
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('0.0.0.0', 0))
    for d in [bytes((0, 0x14, 0x56, 0x78))] * 2 + [bytes((0, 0x14, i >> 8, i & 255)) + bytes(20) for i in range(210)]:
        s.sendto(d, (addr, int(cfg['master_port'])))
        time.sleep(0.005)
    s.close()
    time.sleep(0.5)
    differ = [l for l in log_lines(log_path) if ' master -- silent: datagram ' in l]
    check(differ and differ[0].endswith('silent: datagram 3 of 4 bytes differs: 00145678') and
          differ[1].endswith('silent: datagram 5 of 24 bytes differs: 00140000' + '00' * 12),
          'log: a differing datagram once, with its first 16 bytes')
    check(len(differ) == 200, f'log: at most 200 such lines ({len(differ)})')
    check(sum(" master -- silent: a client's datagram of 4 bytes, not answered: 0 bytes sent" in l for l in lines) == 1,
          'log: the silent line, once')
    check(sum(' master -- silent: no datagram from the client for 5000 ms; 2 read, none answered' in l
              for l in lines) == 1, 'log: the client stopped sending, once')


def timed(want_ms, what, f):
    """f()'s result, which must not come before want_ms of real time."""
    from time import perf_counter as monotonic    # monotonic() steps 15.6 ms on Windows; the server times finer
    t0 = monotonic()
    out = f()
    took = (monotonic() - t0) * 1000
    check(took >= want_ms - 1, f'{what}: not before {want_ms} ms (after {took:.0f} ms)')
    return out


def late_checks(addr, cfg, ms, log_path):
    """[Late] with Auth, Avatars, Ticket and Master = ms (0: the same scenario without [Late], no late line)."""
    import time
    auth = int(cfg['auth_port'])
    url = '/AuthLogin?username=tester&password=x&serviceID=2184&version=2.5'
    ticket = dict(reply_lines(timed(ms, 'GET /AuthLogin', lambda: http(addr, auth, url))[1]))['Ticket']
    status, _ = timed(ms, 'POST /AuthLogin', lambda: http(addr, auth, '/AuthLogin', {'username': 'tester', 'password': 'x'}))
    check(status == 200, 'POST /AuthLogin: answered')

    g = Global(addr, int(cfg['global_port']))
    g.send(0, struct.pack('>ii', 42, 0))
    check(g.receive()[0] == 1, 'VERSION_RESPONSE')

    def avatars():
        g.send(109, prefixed(ticket) + prefixed('123456'))
        check(g.receive()[0] == 118, 'GLOBAL_LOGIN')
        check(g.receive()[0] == 112, 'GLOBAL_AVATAR_LIST')
    timed(ms, 'GLOBAL_AVATAR_LIST', avatars)

    def ticket_twice():
        g.send(110, struct.pack('>i', 0))
        if ms:
            g.send(110, struct.pack('>i', 0))
        check(g.receive()[0] == 111, 'GLOBAL_TICKET')
    timed(ms, 'GLOBAL_TICKET', ticket_twice)
    g.sock.settimeout(1.0)
    try:
        more = g.sock.recv(1)
    except socket.timeout:
        more = None
    check(more is None, 'a repeated ticket request: one answer')
    g.sock.close()

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(5.0)
    syn1 = bytes((0x00, 0x14, 0x12, 0x34))

    def handshake():
        for _ in range(3 if ms else 1):
            s.sendto(syn1, (addr, int(cfg['master_port'])))
        s.recvfrom(2048)
    timed(ms, "the master's answer to SYN1", handshake)
    s.settimeout(0.5)
    try:
        s.recvfrom(2048)
        extra = True
    except socket.timeout:
        extra = False
    check(not extra, 'three SYN1s while held: one answer')
    s.close()

    if ms:      # a client that gives up while its answer waits
        sock = socket.create_connection((addr, auth), timeout=5)
        sock.sendall(AUTH_GET)
        time.sleep(0.05)
        sock.close()
        time.sleep(ms / 1000 + 0.2)
    lines = log_lines(log_path)
    if not ms:
        check(not [l for l in lines if ' late ' in l], 'no [Late]: nothing is held, no late line')
        return
    for point, n in (('Auth', 3), ('Avatars', 1), ('Ticket', 1), ('Master', 1)):
        held = [l for l in lines if l.endswith(f'late {point}: answer held for {ms} ms')]
        sent = [int(l.split(' after ')[1].split()[0]) for l in lines if f'late {point}: answer sent after ' in l]
        check(len(held) == n and len(sent) == (2 if point == 'Auth' else n) and min(sent) >= ms,
              f'log: {point} held {len(held)} time(s), sent after {sent} ms')
    check(sum(l.endswith('late Master: meanwhile silent: nothing sent to the client, 2 repeat(s) of its SYN1 unanswered')
              for l in lines) == 1, 'log: silent while the handshake waited, both repeats counted')
    check(sum('late Auth: connection closed after ' in l and l.endswith('answer not sent') for l in lines) == 1,
          'log: the connection closed by the client while held')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ready', required=True)
    ap.add_argument('--auth', choices=sorted(list(AUTH_ANSWERS) + ['refuse', 'hang']))
    ap.add_argument('--drop', choices=('global', 'global_refuse', 'global_silent', 'global_connect'))
    ap.add_argument('--fault', help='the server scenario keyfault_* or silent_global: the exact bytes the client gets')
    ap.add_argument('--master', choices=('silent', 'answers'), help='silent_master.ini, or the control: any normal one')
    ap.add_argument('--late', type=int, help="late_none.ini with [Late] of this many ms, or 0 without one")
    ap.add_argument('--serverinfo', choices=('absent', 'full', 'norenewal'), default='absent')
    ap.add_argument('--renewal', action='store_true', help='renewal.ini: FailFirst, clock marks, @SERVER@, @PANELHOST@, panel pages and the panel listener')
    a = ap.parse_args()
    cfg = dict(line.strip().split('=', 1) for line in open(a.ready) if '=' in line)
    addr = cfg['address']
    log_path = os.path.join(os.path.dirname(os.path.abspath(a.ready)), 'testserver.log')
    if a.late is not None:
        late_checks(addr, cfg, a.late, log_path)
        return 0
    if a.fault:
        fault_checks(addr, cfg, a.fault, log_path)
        return 0
    if a.master:
        silent_master_checks(addr, cfg, a.master == 'answers', log_path)
        return 0
    if a.renewal:
        renewal_checks(addr, cfg['auth_port'], cfg, os.path.join(os.path.dirname(os.path.abspath(a.ready)), 'testserver.log'))
        return 0
    if a.drop:
        drop_checks(addr, cfg, a.drop, os.path.join(os.path.dirname(os.path.abspath(a.ready)), 'testserver.log'))
        return 0
    if a.auth:
        auth_checks(addr, cfg['auth_port'], cfg, a.auth, os.path.join(os.path.dirname(os.path.abspath(a.ready)), 'testserver.log'))
        return 0
    if a.serverinfo != 'absent':
        check('panel_port' not in cfg, 'no panel listener without @PANELHOST@ in ServerInfo (no panel_port in the ready file)')
        http_checks(addr, cfg['auth_port'], a.serverinfo, os.path.join(os.path.dirname(os.path.abspath(a.ready)), 'testserver.log'))
        return 0
    url = f"http://{addr}:{cfg['auth_port']}/AuthLogin?username=tester&password=secret&serviceID=2184&version=2.5"
    body = urllib.request.urlopen(url, timeout=10).read().decode()
    fields = dict(line.split('=', 1) for line in body.split('\r\n') if '=' in line)
    if fields.get('Valid') != 'TRUE':
        raise SystemExit(f'FAIL: account login: {body!r}')
    ticket = fields['Ticket']
    print(f'ok   account login: ticket {ticket}')
    http_checks(addr, cfg['auth_port'], 'absent', os.path.join(os.path.dirname(os.path.abspath(a.ready)), 'testserver.log'))

    with socket.create_connection((addr, int(cfg['global_port'])), timeout=5) as sock:
        check(read_until_quiet(sock) == (public_key_message(), False),
              'no fault configured: the public-key message is the key file\'s, 74 bytes, the connection kept open')
    g = Global(addr, int(cfg['global_port']))
    g.send(0, struct.pack('>ii', 42, 0))
    op, p = g.receive()
    if op != 1 or struct.unpack('<i', p)[0] != 0:
        raise SystemExit(f'FAIL: VERSION_RESPONSE expected, got opcode {op} {p.hex()}')
    print('ok   VERSION_RESPONSE status 0')
    g.send(109, prefixed(ticket) + prefixed('123456'))
    op, p = g.receive()
    if op != 118:
        raise SystemExit(f'FAIL: GLOBAL_LOGIN expected, got opcode {op}')
    print(f'ok   GLOBAL_LOGIN, {len(p)} bytes')
    op, p = g.receive()
    if op != 112:
        raise SystemExit(f'FAIL: GLOBAL_AVATAR_LIST expected, got opcode {op}')
    names, at = [], 0
    for slot in range(5):
        hi, lo = struct.unpack_from('<II', p, at + 16)      # an int64: two little-endian halves, high first
        cid = (hi << 32) | lo
        first = p[at + 133:at + 153].split(b'\0')[0].decode()
        skel_at = at + 133 + 20 + 20 + 4 + 2 + 16 + 14 + 9 * 12 + 16
        skel_end = p.index(b'\0', skel_at)
        at = skel_end + 1 + 40
        names.append(f'{slot}:{first or "-"}({cid})')
    galaxies = struct.unpack_from('>i', p, at)[0]
    gal_addr = '.'.join(str(b) for b in reversed(p[at + 4 + 68:at + 4 + 72]))
    print(f'ok   GLOBAL_AVATAR_LIST, {len(p)} bytes: {" ".join(names)}; {galaxies} galaxy at {gal_addr}')
    g.send(110, struct.pack('>i', 0))
    op, p = g.receive()
    if op != 111 or struct.unpack_from('>i', p)[0] != 0:
        raise SystemExit(f'FAIL: GLOBAL_TICKET status 0 expected, got opcode {op} {p[:8].hex()}')
    print(f'ok   GLOBAL_TICKET, {len(p)} bytes')
    g.sock.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
