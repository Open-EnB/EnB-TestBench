"""The web panels' local host (test-plan C17, minimal: WB-03): a logging HTTP proxy on loopback that answers every
request a panel makes itself and forwards nothing.

    python tools/harness/panelhost.py serve --out DIR [--port N] [--redirect-once MATCH STATUS LOCATION ...]
    python tools/harness/panelhost.py summary DIR         the run's panels.jsonl and panelhost.jsonl, digested

The d3d8 proxy (d3d8shot_panel.c) points the client's panels at it with D3D8SHOT_PANELPROXY=127.0.0.1:PORT: urlmon's
session proxy for the client process only, and BrowserEngine.dll's own WinINet sessions. Requests then arrive in proxy
form ("POST http://www.net-7.org/browser HTTP/1.1"), so the panel's own host names never need resolving, and the proxy
refuses WinINet's name lookups in the client besides (fail-closed). e2e.py --panels starts one in the session
(Host, below) and sets both variables.

Each request is one line of DIR/panelhost.jsonl, in arrival order: the request line and the headers verbatim, in
order, the body (bytes as latin-1 code points, so nothing is lost), its length, and the form fields of an
application/x-www-form-urlencoded body and of the URL's query, in order, each raw and decoded. The answer:
  - CONNECT (an https URL through the proxy): logged, answered 502, closed (the tunnel's content is never seen).
  - a request the host cannot frame (a bad request line, header line, Content-Length or chunk size): logged 'bad',
    answered 400, closed; a body over MAX_BODY: logged (body_too_large), 413, closed; an incomplete one: logged
    (body_incomplete), closed. A 'Connection: close' (or an HTTP/1.0 request without keep-alive) closes after any
    answer.
  - a request whose absolute URL contains MATCH of a --redirect-once rule, the first time only: STATUS with
    Location: LOCATION (to see what a redirect makes the panel send next, e.g. 302 to https, 307 to http).
  - a request to a path under /__panelhost/: 204 (the probe page's report, below).
  - anything else: 200, a small HTML page that shows what was received and reports, as GET /__panelhost/probe?...,
    what the page's script sees of window.external (BrowserEngine's FEBrowserInstance2) and of the game's interface.

Synthetic data only: the server listens on 127.0.0.1 and opens no connection of its own.
"""
import argparse
import json
import os
import re
import socket
import socketserver
import sys
import threading
import time
from urllib.parse import unquote_plus, urlsplit

LOG = 'panelhost.jsonl'
PANELS = 'panels.jsonl'          # d3d8shot_panel.c's log, beside it in the run folder
PROBE_PREFIX = '/__panelhost/'
MAX_HEAD = 64 * 1024
MAX_BODY = 4 * 1024 * 1024

# What the panel page's script reads (property gets only; no method of the game's is called). InstallFolder,
# CommandLineArgs and the SysInfo_* properties are left out: they describe the machine, not the panel.
EXTERNAL_PROPS = ('Name', 'querydata', 'AppendQueryData', 'EnableNavigation', 'UpdateRate', 'EngineVersion',
                  'IsReleaseBuild')

PAGE = """<html><head><title>panelhost</title></head>
<body style="background:#123;color:#eee;font:12px monospace">
<div>panelhost #{seq}: {method} {target}</div><div>body {body_len} bytes</div>
<script type="text/javascript">
window.onerror = function () {{ return true; }};
function q(k, v) {{ return '&' + encodeURIComponent(k) + '=' + encodeURIComponent(String(v)); }}
var r = 'seq={seq}';
try {{ r += q('href', document.location.href); }} catch (e) {{ r += q('href!', e.message); }}
try {{ r += q('referrer', document.referrer); }} catch (e) {{}}
try {{ r += q('cookie', document.cookie); }} catch (e) {{}}
var x = null;
try {{ x = window.external; r += q('external', typeof x); }} catch (e) {{ r += q('external!', e.message); }}
var props = [{props}];
for (var i = 0; x && i < props.length; i++) {{
  try {{ r += q('external.' + props[i], x[props[i]]); }} catch (e) {{ r += q('external.' + props[i] + '!', e.message); }}
}}
try {{ r += q('typeof external.AudioInfo', typeof x.AudioInfo); }} catch (e) {{ r += q('external.AudioInfo!', e.message); }}
var g = null;
try {{ g = x.gameinterface; r += q('gameinterface', typeof g); }} catch (e) {{ r += q('gameinterface!', e.message); }}
try {{ if (g) r += q('typeof gameinterface.AudioInfo', typeof g.AudioInfo); }} catch (e) {{ r += q('gameinterface.AudioInfo!', e.message); }}
new Image().src = '{probe}probe?' + r;
</script></body></html>"""


def form_fields(text):
    """[[raw_name, raw_value, name, value], ...] of an x-www-form-urlencoded string, in order ('' -> [])."""
    out = []
    for part in text.split('&') if text else []:
        name, eq, value = part.partition('=')
        out.append([name, value if eq else None, unquote_plus(name, encoding='latin-1'),
                    unquote_plus(value, encoding='latin-1') if eq else None])
    return out


class BadRequest(ValueError):
    """A request the host cannot frame: logged 'bad', answered 400, the connection closed."""


def parse_head(head):
    """(method, target, version, [[name, value], ...]) of a request head (bytes up to the blank line). The request
    line splits at its first and last space, so a target with unescaped spaces is kept whole."""
    lines = head.decode('latin-1').split('\r\n')
    method, sp, rest = lines[0].partition(' ')
    target, sp2, version = rest.rpartition(' ')
    if not sp or not sp2 or not method or not target or not version.startswith('HTTP/'):
        raise BadRequest(f'bad request line {lines[0]!r}')
    headers = []
    for line in lines[1:]:
        if not line:
            continue
        name, colon, value = line.partition(':')
        if not colon or not name.strip():
            raise BadRequest(f'bad header line {line!r}')
        headers.append([name, value.strip(' \t')])
    return method, target, version, headers


def header(headers, name):
    for k, v in headers:
        if k.lower() == name.lower():
            return v
    return None


class Rule:
    """--redirect-once MATCH STATUS LOCATION: the first request whose absolute URL contains MATCH is redirected."""

    def __init__(self, match, status, location):
        self.match, self.status, self.location, self.used = match, int(status), location, False

    def take(self, url):
        if self.used or self.match not in url:
            return None
        self.used = True
        return self

    def as_json(self):
        return {'match': self.match, 'status': self.status, 'location': self.location}


REASONS = {200: 'OK', 204: 'No Content', 301: 'Moved Permanently', 302: 'Found', 303: 'See Other',
           307: 'Temporary Redirect', 308: 'Permanent Redirect', 400: 'Bad Request', 413: 'Payload Too Large',
           502: 'Bad Gateway'}


class Host:
    """The listener: Host(out, rules).start() -> port; .close(). Thread-safe log, one line per request."""

    def __init__(self, out, rules=(), port=0):
        self.out, self.rules, self.port = out, list(rules), port
        self.lock = threading.Lock()
        self.seq = 0
        self.log = None
        self.server = None

    def start(self):
        os.makedirs(self.out, exist_ok=True)
        self.log = open(os.path.join(self.out, LOG), 'w', encoding='utf-8', newline='\n')
        host = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                host._connection(self.request)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = False

        self.server = Server(('127.0.0.1', self.port), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, name='panelhost', daemon=True).start()
        self._write({'ev': 'listen', 'port': self.port, 'rules': [r.as_json() for r in self.rules]})
        return self.port

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        with self.lock:
            if self.log:
                self.log.close()
                self.log = None

    def _write(self, obj):
        with self.lock:
            if self.log:
                self.log.write(json.dumps(obj, ensure_ascii=False) + '\n')
                self.log.flush()

    def _next(self):
        with self.lock:
            self.seq += 1
            return self.seq

    def _connection(self, sock):
        sock.settimeout(30)
        buf = b''
        try:
            conn = f'{sock.getpeername()[1]}'
        except OSError:
            return
        while True:
            while b'\r\n\r\n' not in buf:
                if len(buf) > MAX_HEAD:
                    self._write({'ev': 'bad', 'seq': self._next(), 'conn': conn, 'error': 'request head too long'})
                    self._send(sock, 400, close=True)
                    return
                chunk = self._recv(sock)
                if not chunk:
                    return
                buf += chunk
            head, buf = buf.split(b'\r\n\r\n', 1)
            seq = self._next()
            try:
                method, target, version, headers = parse_head(head)
                body, buf, state = self._body(sock, headers, buf)
            except BadRequest as e:
                self._write({'ev': 'bad', 'seq': seq, 'conn': conn, 'error': str(e)})
                self._send(sock, 400, close=True)
                return
            rec = {'ev': 'request', 'seq': seq, 'conn': conn, 't': round(time.time(), 3), 'method': method,
                   'target': target, 'version': version, 'request_line': f'{method} {target} {version}',
                   'headers': headers, 'body': body.decode('latin-1'), 'body_len': len(body)}
            ctype = header(headers, 'Content-Type') or ''
            if ctype.split(';')[0].strip().lower() == 'application/x-www-form-urlencoded':
                rec['body_fields'] = form_fields(body.decode('latin-1'))
            if state != 'ok':
                # framing lost: nothing after it on this connection can be read as a request
                rec['body_incomplete' if state == 'incomplete' else 'body_too_large'] = True
                rec['answer'] = None if state == 'incomplete' else 413
                self._write(rec)
                if state != 'incomplete':
                    self._send(sock, 413, close=True)
                return
            conn_hdr = (header(headers, 'Proxy-Connection') or header(headers, 'Connection') or '').lower()
            close = conn_hdr == 'close' or (version == 'HTTP/1.0' and conn_hdr != 'keep-alive')
            if method == 'CONNECT':
                rec['answer'] = 502
                self._write(rec)
                self._send(sock, 502, close=True)
                return
            url = urlsplit(target)
            rec['url_fields'] = form_fields(url.query)
            path = url.path or '/'
            if path.startswith(PROBE_PREFIX):
                rec['ev'] = 'probe'
                rec['answer'] = 204
                self._write(rec)
                self._send(sock, 204, close=close)
            else:
                with self.lock:
                    rule = next((r for r in self.rules if r.take(target)), None)
                if rule:
                    rec['answer'] = rule.status
                    rec['location'] = rule.location
                    self._write(rec)
                    self._send(sock, rule.status, extra=[('Location', rule.location)], close=close)
                else:
                    page = PAGE.format(seq=seq, method=method, target=_html(target), body_len=len(body),
                                       props=', '.join(f"'{p}'" for p in EXTERNAL_PROPS), probe=PROBE_PREFIX)
                    rec['answer'] = 200
                    self._write(rec)
                    self._send(sock, 200, page.encode('ascii', 'replace'), [('Content-Type', 'text/html'),
                                                                             ('Cache-Control', 'no-store')], close=close)
            if close:
                return

    def _fill(self, sock, buf, n):
        """buf grown to at least n bytes from sock: (buf, complete?)."""
        while len(buf) < n:
            more = self._recv(sock)
            if not more:
                return buf, False
            buf += more
        return buf, True

    def _line(self, sock, buf):
        """(the line before the next CRLF, the bytes after it, complete?); a line longer than MAX_HEAD is a BadRequest."""
        while b'\r\n' not in buf:
            if len(buf) > MAX_HEAD:
                raise BadRequest('chunk line too long')
            more = self._recv(sock)
            if not more:
                return b'', b'', False
            buf += more
        line, buf = buf.split(b'\r\n', 1)
        return line, buf, True

    def _body(self, sock, headers, buf):
        """(body, the bytes after it, 'ok' | 'incomplete' | 'too_large') by Content-Length or chunked transfer coding
        (its trailers read and dropped); a length that is not a non-negative number is a BadRequest. Over MAX_BODY,
        or incomplete, the connection's framing is lost and the caller closes it."""
        te = (header(headers, 'Transfer-Encoding') or '').lower()
        if 'chunked' in te:
            body = b''
            while True:
                line, buf, ok = self._line(sock, buf)
                if not ok:
                    return body, b'', 'incomplete'
                size_txt = line.split(b';')[0].strip()
                if not re.fullmatch(rb'[0-9A-Fa-f]{1,8}', size_txt):
                    raise BadRequest(f'bad chunk size {line[:40]!r}')
                size = int(size_txt, 16)
                if size == 0:
                    while True:         # the trailers, up to the empty line
                        line, buf, ok = self._line(sock, buf)
                        if not ok:
                            return body, b'', 'incomplete'
                        if not line:
                            return body, buf, 'ok'
                if len(body) + size > MAX_BODY:
                    return body, b'', 'too_large'
                buf, ok = self._fill(sock, buf, size + 2)
                if not ok:
                    return body + buf[:size], b'', 'incomplete'
                if buf[size:size + 2] != b'\r\n':
                    raise BadRequest('chunk data not followed by CRLF')
                body, buf = body + buf[:size], buf[size + 2:]
        length = header(headers, 'Content-Length')
        if length is None:
            return b'', buf, 'ok'
        if not re.fullmatch(r'[0-9]{1,12}', length.strip()):
            raise BadRequest(f'bad Content-Length {length[:40]!r}')
        n = int(length)
        if n > MAX_BODY:
            return buf[:MAX_BODY], b'', 'too_large'
        buf, ok = self._fill(sock, buf, n)
        if not ok:
            return buf, b'', 'incomplete'
        return buf[:n], buf[n:], 'ok'

    @staticmethod
    def _recv(sock):
        try:
            return sock.recv(65536)
        except OSError:
            return b''

    @staticmethod
    def _send(sock, status, body=b'', extra=(), close=False):
        lines = [f'HTTP/1.1 {status} {REASONS.get(status, "Status")}', f'Content-Length: {len(body)}']
        lines += [f'{k}: {v}' for k, v in extra]
        if close:
            lines.append('Connection: close')
        try:
            sock.sendall(('\r\n'.join(lines) + '\r\n\r\n').encode('latin-1') + body)
        except OSError:
            pass


def _html(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def read_jsonl(path):
    out = []
    if not os.path.isfile(path):
        return out
    with open(path, encoding='utf-8', errors='replace') as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                out.append({'ev': 'unreadable', 'line': n, 'text': line[:200]})
    return out


def summary(run):
    """The lines `summary` prints: the proxy's panel events, then the requests, in order."""
    lines = []
    for e in read_jsonl(os.path.join(run, PANELS)):
        ev = e.get('ev')
        if ev == 'CreateBrowser':
            lines.append(f"f{e.get('f')} CreateBrowser name={e.get('name')!r} url={e.get('url')!r} "
                         f"rect={e.get('x')},{e.get('y')},{e.get('w')}x{e.get('h')} options={e.get('options')} "
                         f"gameinterface={e.get('gameinterface')} querydata={e.get('querydata')!r}")
        elif ev in ('refused', 'guard', 'proxy', 'start_failed', 'engine_hook', 'CoCreateInstance'):
            lines.append(f"f{e.get('f')} {ev} " + ' '.join(f'{k}={v}' for k, v in e.items() if k not in ('ev', 'f')))
        elif ev in ('DestroyBrowser', 'Navigate', 'SetUpdateRate', 'put', 'bridge_names', 'bridge_invoke',
                    'engine_wininet', 'CreateBrowser_done'):
            lines.append(f"f{e.get('f')} {ev} " + json.dumps({k: v for k, v in e.items() if k not in ('ev', 'f')},
                                                             ensure_ascii=False))
    for r in read_jsonl(os.path.join(run, LOG)):
        if r.get('ev') in ('request', 'probe'):
            lines.append(f"#{r['seq']} {r['ev']} {r['request_line']} -> {r.get('answer')}"
                         + (f" Location: {r['location']}" if r.get('location') else '')
                         + f" body {r.get('body_len')} bytes")
            for k, v in r.get('headers', []):
                lines.append(f'    {k}: {v}')
            if r.get('body'):
                lines.append(f"    body: {r['body']!r}")
            if r['ev'] == 'probe':
                for raw_k, _, k, v in r.get('url_fields', []):
                    lines.append(f'    probe {k} = {v!r}')
        elif r.get('ev') == 'bad':
            lines.append(f"#{r['seq']} bad: {r.get('error')}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('serve', help='listen on 127.0.0.1 until interrupted')
    s.add_argument('--out', required=True)
    s.add_argument('--port', type=int, default=0)
    s.add_argument('--redirect-once', nargs=3, action='append', default=[], metavar=('MATCH', 'STATUS', 'LOCATION'))
    m = sub.add_parser('summary', help="a run folder's panel events and requests")
    m.add_argument('run')
    a = ap.parse_args(argv)
    if a.cmd == 'summary':
        for line in summary(a.run):
            print(line)
        return 0
    h = Host(a.out, [Rule(*r) for r in a.redirect_once], a.port)
    port = h.start()
    print(f'panelhost: 127.0.0.1:{port}, log {os.path.join(a.out, LOG)}', flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        h.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
