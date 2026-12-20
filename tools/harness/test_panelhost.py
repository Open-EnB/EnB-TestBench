"""The web panel capture (test-plan C17, minimal): panelhost.py logs each request verbatim and answers it itself (its
error paths close the connection); d3d8shot_panel.c's vtable slots, GUIDs and method types are BrowserEngine.dll's
(its typelib, when the retail install is on this machine); the guard's checks (d3d8shot_panel_guard.h) refuse every
name and address that is not loopback (compiled with clang-cl where it is installed); e2e's panel_setup."""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import panelhost  # noqa: E402


def read(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as f:
        return f.read()


def exchange(port, data, read_until_close=False, shut=False):
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    try:
        s.sendall(data)
        if shut:
            s.shutdown(socket.SHUT_WR)
        out = b''
        while True:
            try:
                chunk = s.recv(65536)
            except socket.timeout:
                break
            if not chunk:
                break
            out += chunk
            if not read_until_close and b'\r\n\r\n' in out:
                head, _, rest = out.partition(b'\r\n\r\n')
                m = re.search(rb'Content-Length: (\d+)', head)
                if m and len(rest) >= int(m.group(1)):
                    break
        return out
    finally:
        s.close()


def closed_after(port, data):
    """(the answer, True if the host closed the connection after it): the answer read whole, then one more recv."""
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    try:
        s.sendall(data)
        out = b''
        while b'\r\n\r\n' not in out:
            out += s.recv(65536)
        head, _, rest = out.partition(b'\r\n\r\n')
        n = int(re.search(rb'Content-Length: (\d+)', head).group(1))
        while len(rest) < n:
            rest += s.recv(65536)
        try:
            more = s.recv(1)
        except socket.timeout:
            return out, False
        return out, more == b''
    finally:
        s.close()


class FormFields(unittest.TestCase):
    def test_order_raw_and_decoded(self):
        self.assertEqual(panelhost.form_fields('lkey=A%2BB&characterid=12&x=a+b&flag'),
                         [['lkey', 'A%2BB', 'lkey', 'A+B'], ['characterid', '12', 'characterid', '12'],
                          ['x', 'a+b', 'x', 'a b'], ['flag', None, 'flag', None]])

    def test_empty(self):
        self.assertEqual(panelhost.form_fields(''), [])


class ParseHead(unittest.TestCase):
    def test_target_with_spaces_kept_whole(self):
        m, t, v, h = panelhost.parse_head(b'GET http://a/b c?d=e f HTTP/1.1\r\nHost: a')
        self.assertEqual((m, t, v, h), ('GET', 'http://a/b c?d=e f', 'HTTP/1.1', [['Host', 'a']]))

    def test_bad(self):
        for head in (b'GET', b'GET /', b'GET / FTP/1.0', b' / HTTP/1.1', b'GET / HTTP/1.1\r\nno colon',
                     b'GET / HTTP/1.1\r\n: empty name'):
            with self.assertRaises(panelhost.BadRequest, msg=head):
                panelhost.parse_head(head)


class HostTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.host = panelhost.Host(self.dir.name, [panelhost.Rule('net-7.org/browser', 302,
                                                                  'https://www.net-7.org/browser')])
        self.port = self.host.start()

    def tearDown(self):
        self.host.close()
        self.dir.cleanup()

    def log(self, wait_for=0):
        for _ in range(100):
            recs = panelhost.read_jsonl(os.path.join(self.dir.name, panelhost.LOG))
            if len(recs) - 1 >= wait_for:
                break
            time.sleep(0.05)
        self.host.close()
        return panelhost.read_jsonl(os.path.join(self.dir.name, panelhost.LOG))

    def test_loopback_only(self):
        self.assertEqual(self.host.server.server_address[0], '127.0.0.1')

    def test_post_logged_verbatim_and_answered(self):
        body = b'lkey=SYNTH%2D1&characterid=42'
        req = (b'POST http://support.net-7.org/ HTTP/1.1\r\nAccept: */*\r\nReferer: x\r\n'
               b'Content-Type: application/x-www-form-urlencoded\r\nContent-Length: ' + str(len(body)).encode()
               + b'\r\nProxy-Connection: Keep-Alive\r\n\r\n' + body)
        out = exchange(self.port, req)
        self.assertTrue(out.startswith(b'HTTP/1.1 200 OK'))
        self.assertIn(b'/__panelhost/probe?', out)
        recs = [r for r in self.log(1) if r['ev'] == 'request']
        self.assertEqual(len(recs), 1)
        r = recs[0]
        self.assertEqual(r['request_line'], 'POST http://support.net-7.org/ HTTP/1.1')
        self.assertEqual([k for k, _ in r['headers']], ['Accept', 'Referer', 'Content-Type', 'Content-Length',
                                                        'Proxy-Connection'])
        self.assertEqual(r['body'], body.decode())
        self.assertEqual(r['body_fields'], [['lkey', 'SYNTH%2D1', 'lkey', 'SYNTH-1'],
                                            ['characterid', '42', 'characterid', '42']])
        self.assertEqual(r['answer'], 200)

    def test_redirect_once_then_page(self):
        req = b'GET http://www.net-7.org/browser?a=1 HTTP/1.1\r\nHost: www.net-7.org\r\n\r\n'
        first = exchange(self.port, req)
        self.assertTrue(first.startswith(b'HTTP/1.1 302 Found'))
        self.assertIn(b'Location: https://www.net-7.org/browser\r\n', first)
        second = exchange(self.port, req)
        self.assertTrue(second.startswith(b'HTTP/1.1 200 OK'))
        recs = [r for r in self.log(2) if r['ev'] == 'request']
        self.assertEqual([r['answer'] for r in recs], [302, 200])
        self.assertEqual(recs[0]['url_fields'], [['a', '1', 'a', '1']])

    def test_redirect_once_under_concurrency(self):
        import concurrent.futures
        req = b'GET http://www.net-7.org/browser HTTP/1.1\r\nConnection: close\r\n\r\n'
        with concurrent.futures.ThreadPoolExecutor(8) as ex:
            outs = list(ex.map(lambda _: exchange(self.port, req, read_until_close=True), range(16)))
        self.assertEqual(sum(o.startswith(b'HTTP/1.1 302') for o in outs), 1)

    def test_connect_refused_and_logged(self):
        out = exchange(self.port, b'CONNECT www.net-7.org:443 HTTP/1.1\r\nHost: www.net-7.org:443\r\n\r\n',
                       read_until_close=True)
        self.assertTrue(out.startswith(b'HTTP/1.1 502'))
        self.assertEqual([r['method'] for r in self.log(1) if r['ev'] == 'request'], ['CONNECT'])

    def test_probe(self):
        out = exchange(self.port, b'GET http://www.net-7.org/__panelhost/probe?seq=1&external=object HTTP/1.1\r\n\r\n')
        self.assertTrue(out.startswith(b'HTTP/1.1 204'))
        probe = [r for r in self.log(1) if r['ev'] == 'probe']
        self.assertEqual(probe[0]['url_fields'][1][2:], ['external', 'object'])

    def test_chunked_body_trailers_and_keep_alive(self):
        req = (b'POST http://a/ HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n2;x=y\r\nde\r\n0\r\n'
               b'X-Trailer: 1\r\n\r\nGET http://a/b HTTP/1.1\r\n\r\n')
        exchange(self.port, req)
        recs = [r for r in self.log(2) if r['ev'] == 'request']
        self.assertEqual(recs[0]['body'], 'abcde')
        self.assertEqual(recs[1]['request_line'], 'GET http://a/b HTTP/1.1')

    def _bad(self, req, error):
        out = exchange(self.port, req, read_until_close=True)
        self.assertTrue(out.startswith(b'HTTP/1.1 400'), out[:40])
        self.assertIn(b'Connection: close', out)
        bad = [r for r in self.log(1) if r['ev'] == 'bad']
        self.assertEqual(len(bad), 1)
        self.assertIn(error, bad[0]['error'])

    def test_bad_request_line(self):
        self._bad(b'GARBAGE\r\n\r\n', 'bad request line')

    def test_negative_content_length(self):
        self._bad(b'POST http://a/ HTTP/1.1\r\nContent-Length: -5\r\n\r\nabc', 'bad Content-Length')

    def test_text_content_length(self):
        self._bad(b'POST http://a/ HTTP/1.1\r\nContent-Length: 1x\r\n\r\nabc', 'bad Content-Length')

    def test_bad_chunk_size(self):
        self._bad(b'POST http://a/ HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\nabc\r\n0\r\n\r\n',
                  'bad chunk size')

    def test_chunk_without_crlf(self):
        self._bad(b'POST http://a/ HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabcXY0\r\n\r\n',
                  'not followed by CRLF')

    def test_oversized_bodies_413_and_closed(self):
        old = panelhost.MAX_BODY
        panelhost.MAX_BODY = 8
        try:
            a = exchange(self.port, b'POST http://a/ HTTP/1.1\r\nContent-Length: 9\r\n\r\n123456789'
                                    b'GET http://a/next HTTP/1.1\r\n\r\n', read_until_close=True)
            b = exchange(self.port, b'POST http://a/ HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n'
                                    b'5\r\n12345\r\n5\r\n67890\r\n0\r\n\r\n', read_until_close=True)
        finally:
            panelhost.MAX_BODY = old
        for out in (a, b):
            self.assertTrue(out.startswith(b'HTTP/1.1 413'), out[:40])
            self.assertEqual(out.count(b'HTTP/1.1'), 1)        # nothing after it read as a request
        recs = [r for r in self.log(2) if r['ev'] == 'request']
        self.assertEqual(len(recs), 2)
        self.assertTrue(all(r.get('body_too_large') and r['answer'] == 413 for r in recs))

    def test_incomplete_body_logged_and_closed(self):
        out = exchange(self.port, b'POST http://a/ HTTP/1.1\r\nContent-Length: 10\r\n\r\nabc', read_until_close=True,
                       shut=True)
        self.assertEqual(out, b'')
        recs = [r for r in self.log(1) if r['ev'] == 'request']
        self.assertTrue(recs[0]['body_incomplete'])
        self.assertEqual(recs[0]['body'], 'abc')

    def test_connection_close_after_every_answer(self):
        for req in (b'GET http://a/__panelhost/probe?x=1 HTTP/1.1\r\nConnection: close\r\n\r\n',
                    b'GET http://www.net-7.org/browser HTTP/1.1\r\nProxy-Connection: close\r\n\r\n',
                    b'GET http://a/ HTTP/1.1\r\nConnection: close\r\n\r\n',
                    b'GET http://a/ HTTP/1.0\r\n\r\n'):
            out, closed = closed_after(self.port, req)
            self.assertTrue(closed, req)
            self.assertIn(b'Connection: close', out)
        out, closed = closed_after(self.port, b'GET http://a/ HTTP/1.1\r\n\r\n')
        self.assertFalse(closed)

    def test_summary_reads_both_logs(self):
        with open(os.path.join(self.dir.name, panelhost.PANELS), 'w') as f:
            f.write(json.dumps({'ev': 'CreateBrowser', 'f': 9, 'name': 'SUPPORT', 'url': 'http://support.net-7.org',
                                'x': 1, 'y': 2, 'w': 3, 'h': 4, 'options': '0x00000000', 'gameinterface': 1,
                                'querydata': 'lkey=0'}) + '\n')
        exchange(self.port, b'GET http://support.net-7.org/ HTTP/1.1\r\n\r\n')
        self.log(1)
        lines = panelhost.summary(self.dir.name)
        self.assertTrue(lines[0].startswith("f9 CreateBrowser name='SUPPORT'"))
        self.assertTrue(any(l.startswith('#1 request GET http://support.net-7.org/ HTTP/1.1 -> 200') for l in lines))


def c_guid(src, name):
    """The GUID d3d8shot_panel.c defines as NAME, as the registry writes it."""
    m = re.search(name + r' = \{ 0x([0-9A-F]+), 0x([0-9A-F]+), 0x([0-9A-F]+), \{ ([^}]*) \} \};', src)
    tail = [int(x, 16) for x in m.group(4).split(',')]
    return '{%08X-%04X-%04X-%02X%02X-%s}' % (int(m.group(1), 16), int(m.group(2), 16), int(m.group(3), 16),
                                             tail[0], tail[1], ''.join('%02X' % b for b in tail[2:]))


class EngineSlots(unittest.TestCase):
    """d3d8shot_panel.c patches IFEBrowserEngine2 by slot: the slots, GUIDs and method types must be the typelib's."""

    # name -> (slot, the C hook's typedef, the typelib's argument types)
    METHODS = {'Initialize': (7, 'PnInitializeType', [('ptr', 'I4')]),
               'CreateBrowser': (9, 'PnCreateBrowserType', ['BSTR', 'BSTR', 'I4', 'INT', 'INT', 'INT', 'INT', 'I4',
                                                            'DISPATCH', 'BSTR']),
               'DestroyBrowser': (10, 'PnNameType', ['BSTR']),
               'Navigate': (11, 'PnNameUrlType', ['BSTR', 'BSTR']),
               'SetUpdateRate': (17, 'PnNameLongType', ['BSTR', 'I4'])}
    PUTS = {'BadPageURL': 19, 'LoadingPageURL': 21, 'MouseFileName': 23, 'MouseBusyFileName': 25}
    TYPEDEFS = {'PnInitializeType': '(void *, long *)',
                'PnCreateBrowserType': '(void *, BSTR, BSTR, long, int, int, int, int, long, IDispatch *, BSTR)',
                'PnNameType': '(void *, BSTR)', 'PnNameUrlType': '(void *, BSTR, BSTR)',
                'PnNameLongType': '(void *, BSTR, long)'}

    def setUp(self):
        self.src = read('d3d8shot_panel.c')

    def test_source_uses_the_slots(self):
        for name, (slot, typedef, _) in self.METHODS.items():
            self.assertIn(f'Patch(&vt[{slot}], (void *)Pn_{name});', self.src)
            self.assertIn(f'Pn_Real_{name} = ({typedef})vt[{slot}];', self.src)
        for typedef, args in self.TYPEDEFS.items():
            self.assertIn(f'typedef HRESULT (STDMETHODCALLTYPE *{typedef}){args};', self.src)
        self.assertIn('Pn_Real_Put[i] = (PnNameType)vt[19 + 2 * i];', self.src)
        self.assertIn('Patch(&vt[19 + 2 * i], puts_[i]);', self.src)
        self.assertIn('{ "BadPageURL", "LoadingPageURL", "MouseFileName", "MouseBusyFileName" }', self.src)

    def test_typelib(self):
        try:
            import pythoncom
            import machine
        except ImportError as e:
            self.skipTest(f'no pythoncom / machine ({e})')
        dll = os.path.join(machine.get('retail_install') or '', 'release', 'BrowserEngine.dll')
        if not os.path.isfile(dll):
            self.skipTest('no retail BrowserEngine.dll on this machine')
        tl = pythoncom.LoadTypeLib(dll)
        infos = {tl.GetDocumentation(i)[0]: tl.GetTypeInfo(i) for i in range(tl.GetTypeInfoCount())}
        self.assertEqual(str(infos['FEBrowserEngine2'].GetTypeAttr().iid).upper(),
                         c_guid(self.src, 'Pn_CLSID_Engine'))
        self.assertEqual(str(infos['IFEBrowserEngine2'].GetTypeAttr().iid).upper(), c_guid(self.src, 'Pn_IID_Engine'))
        info = infos['IFEBrowserEngine2']
        vt = {pythoncom.VT_BSTR: 'BSTR', pythoncom.VT_I4: 'I4', pythoncom.VT_INT: 'INT',
              pythoncom.VT_DISPATCH: 'DISPATCH'}

        def kind(a):
            t = a[0]
            if isinstance(t, tuple) and t[0] == pythoncom.VT_PTR:
                return ('ptr', vt.get(t[1], t[1]))
            return vt.get(t, t)

        ptr = 8 if sys.maxsize > 2 ** 32 else 4      # the typelib's offsets are this process's pointer size
        got, puts = {}, {}
        for f in range(info.GetTypeAttr().cFuncs):
            fd = info.GetFuncDesc(f)
            name = info.GetNames(fd.memid)[0]
            entry = (fd.oVft // ptr, [kind(a) for a in fd.args])
            if fd.invkind == pythoncom.INVOKE_PROPERTYPUT:
                puts[name] = entry
            else:
                got.setdefault(name, entry)
        for name, (slot, _, args) in self.METHODS.items():
            self.assertEqual(got[name], (slot, args), name)
        for name, slot in self.PUTS.items():
            self.assertEqual(puts[name], (slot, ['BSTR']), name)
        cb = [info.GetFuncDesc(f) for f in range(info.GetTypeAttr().cFuncs)
              if info.GetNames(info.GetFuncDesc(f).memid)[0] == 'CreateBrowser'][0]
        self.assertEqual(info.GetNames(cb.memid), ('CreateBrowser', 'browsername', 'url', 'parentwindow', 'x', 'y',
                                                   'w', 'h', 'option_bitmask', 'gameinterface', 'querydata'))


def _clang_cl():
    for c in (shutil.which('clang-cl'), r'C:\Program Files\LLVM\bin\clang-cl.exe'):
        if c and os.path.exists(c):
            return c
    return None


GUARD_DRIVER = r'''
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "d3d8shot_panel_guard.h"
/* one case a line: "N text" (NULL for "N"), "W hex-utf16", "A hex-bytes", "P text"; prints 0 or 1 a line */
int main(void)
{
	char line[2048];
	while (fgets(line, sizeof(line), stdin)) {
		size_t n = strlen(line);
		while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
		if (line[0] == 'N') printf("%d\n", Pn_Loopback_Name(n > 1 ? line + 2 : NULL));
		else if (line[0] == 'P') printf("%d\n", Pn_Proxy_Valid(line + 2));
		else {
			unsigned char b[1024];
			int k = 0;
			const char *p = line + 2;
			while (p[0] && p[1]) { unsigned v; sscanf(p, "%2x", &v); b[k++] = (unsigned char)v; p += 2; }
			if (line[0] == 'A') printf("%d\n", Pn_Loopback_Addr(b, k));
			else { b[k] = 0; b[k + 1] = 0; printf("%d\n", Pn_Loopback_NameW((const unsigned short *)b)); }
		}
	}
	return 0;
}
'''


@unittest.skipUnless(_clang_cl(), 'clang-cl not installed: the guard is compiled only on the VC6 VM')
class Guard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='panelguard-')
        shutil.copy(os.path.join(HERE, 'd3d8shot_panel_guard.h'), cls.tmp)
        with open(os.path.join(cls.tmp, 'driver.c'), 'w', newline='\n') as f:
            f.write(GUARD_DRIVER)
        r = subprocess.run([_clang_cl(), '-m32', '/arch:IA32', '/nologo', '/W3', '-Wno-deprecated-declarations',
                            '-Wno-unused-function', 'driver.c', '/Fedriver.exe'], cwd=cls.tmp, capture_output=True,
                           text=True)
        cls.build = r.stdout + r.stderr
        cls.exe = os.path.join(cls.tmp, 'driver.exe')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_cases(self, cases):
        self.assertTrue(os.path.exists(self.exe), self.build)
        r = subprocess.run([self.exe], input='\n'.join(cases) + '\n', capture_output=True, text=True, timeout=30)
        return [int(x) for x in r.stdout.split()]

    def check(self, kind, good, bad, enc=lambda s: s):
        got = self.run_cases([f'{kind} {enc(s)}' for s in good + bad])
        self.assertEqual(dict(zip(good + bad, got)), {**{s: 1 for s in good}, **{s: 0 for s in bad}})

    NAMES_GOOD = ['localhost', 'LocalHost', 'LOCALHOST', '127.0.0.1', '127.255.255.255', '127.0.0.0', '127.10.200.3']
    NAMES_BAD = ['127.', '127..1', '127.0.0', '127.0.0.1.', '127.0.0.1.2', '.127.0.0.1', '127.999.0.1', '127.0.0.256',
                 '127.0.0.01', '0127.0.0.1', '127.0.0.1 ', '127.0.0.1:80', '128.0.0.1', '10.0.0.1', '127.example',
                 'localhost.', 'localhost.example', 'www.net-7.org', '', '1270.0.0.1', '127.0.0.1x', '127.-1.0.0',
                 '127.0.0.0001']

    def test_name(self):
        self.check('N', self.NAMES_GOOD, self.NAMES_BAD)
        self.assertEqual(self.run_cases(['N']), [1])           # NULL: no node name

    def test_name_w(self):
        hexw = lambda s: s.encode('utf-16-le').hex()
        self.check('W', self.NAMES_GOOD, self.NAMES_BAD, hexw)
        # best-fit look-alikes: fullwidth digits and letters, a Cyrillic 'о', must not pass as loopback
        self.check('W', [], ['\uff11\uff12\uff17.0.0.1', 'l\u043ecalhost', '\uff4c\uff4f\uff43\uff41\uff4c\uff48\uff4f'
                             '\uff53\uff54', '127.0.0.1\u200b'], hexw)

    def test_addr(self):
        v4 = lambda a, b, c, d, n=16: (bytes([2, 0, 0, 80, a, b, c, d]) + bytes(8))[:n].hex()
        v6 = lambda addr, n=28: (bytes([23, 0, 0, 80, 0, 0, 0, 0]) + addr + bytes(4))[:n].hex()
        loop6 = bytes(15) + b'\x01'
        mapped = bytes(10) + b'\xff\xff' + bytes([127, 0, 0, 1])
        cases = {v4(127, 0, 0, 1): 1, v4(127, 9, 9, 9): 1, v4(10, 0, 0, 1): 0, v4(93, 184, 216, 34): 0,
                 v4(127, 0, 0, 1, 15): 0, v4(0, 0, 0, 0): 0, v6(loop6): 1, v6(loop6, 23): 0,
                 v6(bytes(16)): 0, v6(mapped): 0, v6(bytes([0x20, 1]) + bytes(14)): 0,
                 (bytes([1, 0]) + bytes(14)).hex(): 0, '02': 0}
        got = self.run_cases([f'A {h}' for h in cases])
        self.assertEqual(dict(zip(cases, got)), cases)

    def test_proxy(self):
        self.check('P', ['127.0.0.1:1', '127.0.0.1:65535', '127.1.2.3:8080'],
                   ['127.0.0.1', '127.0.0.1:', '127.0.0.1:0', '127.0.0.1:65536', '127.0.0.1:080', '127.0.0.1:123456',
                    '10.0.0.1:80', 'localhost:80', '127.0.0.1:80x', '127.0.0.1:80:81', ':80', '127.0.0.1.:80'])


NEGCHECK = r"""
#include <winsock2.h>
#include <windows.h>
#include <wininet.h>
#include <stdio.h>
/* argv: d3d8.dll, then 'url URL...' (WinINet with no proxy: the guard must refuse each) or 'cocreate' (the engine's
   CoCreateInstance: refused unless the proxy is valid). Loads wininet and ws2_32 before the proxy, as client.exe does. */
static const GUID engine = { 0x2B2CC8B0, 0x2DC0, 0x48C6, { 0xB6, 0xFD, 0xC0, 0x78, 0x20, 0xA6, 0x47, 0x7E } };
int main(int argc, char **argv)
{
	WSADATA w;
	HINTERNET s;
	DWORD ms = 3000;
	int i;
	WSAStartup(0x202, &w);
	s = InternetOpenA("negcheck", INTERNET_OPEN_TYPE_DIRECT, NULL, NULL, 0);
	InternetSetOptionA(s, INTERNET_OPTION_CONNECT_TIMEOUT, &ms, sizeof(ms));
	if (!LoadLibraryA(argv[1])) { printf("load %lu\n", GetLastError()); return 3; }
	if (strcmp(argv[2], "slots") == 0) {
		/* wininet's own (delay-load) WS2_32 slots, called as wininet would: connect (ordinal 4) and WSAIoctl's
		   ConnectEx, to 198.51.100.7:9 (RFC 5737) */
		unsigned char *base = (unsigned char *)GetModuleHandleA("wininet.dll");
		IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
		DWORD *d = (DWORD *)(base + nt->OptionalHeader.DataDirectory[13].VirtualAddress);
		void *fconnect = NULL, *fioctl = NULL;
		struct sockaddr_in a;
		SOCKET k;
		int r;
		for (; d[1]; d += 8) {
			IMAGE_THUNK_DATA *names, *funcs;
			if (_stricmp((char *)(base + d[1]), "ws2_32.dll") != 0) continue;
			names = (IMAGE_THUNK_DATA *)(base + d[4]);
			funcs = (IMAGE_THUNK_DATA *)(base + d[3]);
			for (; names->u1.AddressOfData; names++, funcs++) {
				if (names->u1.Ordinal & IMAGE_ORDINAL_FLAG) {
					if ((names->u1.Ordinal & 0xFFFF) == 4) fconnect = (void *)funcs->u1.Function;
				} else if (strcmp(((IMAGE_IMPORT_BY_NAME *)(base + names->u1.AddressOfData))->Name, "WSAIoctl") == 0)
					fioctl = (void *)funcs->u1.Function;
			}
		}
		memset(&a, 0, sizeof(a));
		a.sin_family = AF_INET;
		a.sin_port = htons(9);
		a.sin_addr.s_addr = inet_addr("198.51.100.7");
		k = socket(AF_INET, SOCK_STREAM, 0);
		r = fconnect ? ((int (WINAPI *)(SOCKET, const struct sockaddr *, int))fconnect)(k, (struct sockaddr *)&a, sizeof(a)) : 99;
		printf("connect %d %d\n", r, WSAGetLastError());
		if (fioctl) {
			GUID cx = { 0x25A207B9, 0xDDF3, 0x4660, { 0x8E, 0xE9, 0x76, 0xE5, 0x8C, 0x74, 0x06, 0x3E } };
			BOOL (PASCAL *connectex)(SOCKET, const struct sockaddr *, int, void *, DWORD, DWORD *, OVERLAPPED *) = NULL;
			DWORD got = 0;
			struct sockaddr_in any;
			OVERLAPPED ov;
			SOCKET k2 = socket(AF_INET, SOCK_STREAM, 0);
			r = ((int (WINAPI *)(SOCKET, DWORD, void *, DWORD, void *, DWORD, DWORD *, OVERLAPPED *, void *))fioctl)(
				k2, 0xC8000006UL, &cx, sizeof(cx), &connectex, sizeof(connectex), &got, NULL, NULL);
			memset(&any, 0, sizeof(any));
			any.sin_family = AF_INET;
			bind(k2, (struct sockaddr *)&any, sizeof(any));
			memset(&ov, 0, sizeof(ov));
			r = connectex ? connectex(k2, (struct sockaddr *)&a, sizeof(a), NULL, 0, NULL, &ov) : 99;
			printf("connectex %d %d\n", r, WSAGetLastError());
		}
		return 0;
	}
	if (strcmp(argv[2], "cocreate") == 0) {
		IUnknown *u = NULL;
		HRESULT hr;
		CoInitialize(NULL);
		hr = CoCreateInstance(&engine, NULL, CLSCTX_INPROC_SERVER, &IID_IUnknown, (void **)&u);
		printf("hr %08lX\n", (unsigned long)hr);
		if (u) u->lpVtbl->Release(u);
		return 0;
	}
	for (i = 3; i < argc; i++) {
		HINTERNET h = InternetOpenUrlA(s, argv[i], NULL, 0, INTERNET_FLAG_RELOAD | INTERNET_FLAG_NO_CACHE_WRITE, 0);
		printf("%s %s %lu\n", argv[i], h ? "opened" : "failed", h ? 0UL : GetLastError());
		if (h) InternetCloseHandle(h);
	}
	return 0;
}
"""

PROXY_DLL = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'build', 'd3d8shot', 'd3d8.dll')


@unittest.skipUnless(_clang_cl() and os.path.isfile(PROXY_DLL),
                     'clang-cl or the built proxy (run_reference.py build) missing')
class BuiltGuard(unittest.TestCase):
    """The built proxy in a 32-bit process of ours: WinINet's direct requests to a non-loopback literal (IPv4 and IPv6)
    or an invalid 127. name are refused and logged; the engine is refused without a valid proxy. Every address is a
    documentation one (RFC 5737, RFC 3849): nothing is reached even if the guard failed."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='panelneg-')
        with open(os.path.join(cls.tmp, 'neg.c'), 'w', newline='\n') as f:
            f.write(NEGCHECK)
        r = subprocess.run([_clang_cl(), '-m32', '/nologo', '/W3', '-Wno-deprecated-declarations', 'neg.c',
                            '/Feneg.exe', '/link', 'wininet.lib', 'ws2_32.lib', 'ole32.lib'], cwd=cls.tmp,
                           capture_output=True, text=True)
        cls.build = r.stdout + r.stderr
        cls.exe = os.path.join(cls.tmp, 'neg.exe')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def drive(self, args, **env_set):
        self.assertTrue(os.path.exists(self.exe), self.build)
        run = tempfile.mkdtemp(dir=self.tmp)
        env = {k: v for k, v in os.environ.items() if not k.startswith(('D3D8SHOT_', 'DETNET_'))}
        env.update(D3D8SHOT_DIR=run, **env_set)
        r = subprocess.run([self.exe, PROXY_DLL] + args, env=env, capture_output=True, text=True, timeout=120)
        return r.stdout, panelhost.read_jsonl(os.path.join(run, panelhost.PANELS))

    def test_direct_requests_refused(self):
        urls = ['http://198.51.100.7:9/', 'http://[2001:db8::7]:9/', 'http://127./', 'http://127.0.0.1.example/']
        out, log = self.drive(['url'] + urls, D3D8SHOT_PANELPROXY='127.0.0.1:9', D3D8SHOT_PANELLOG='1')
        guard = [e for e in log if e['ev'] == 'guard']
        self.assertEqual(guard[-1]['ok'], 1, log)
        for u in urls:
            self.assertIn(f'{u} failed', out)
        refused = [e for e in log if e['ev'] == 'refused']
        # this WinINet looks literals up too (GetAddrInfoExW), so they stop at the name guard; a WinINet that parses
        # them itself stops at connect (test_connect_slots)
        for literal, family in (('198.51.100.7', 2), ('[2001:db8::7]', 23)):
            self.assertTrue(any(e.get('name') == literal or (e['api'] in ('connect', 'ConnectEx') and (
                e.get('addr', '').startswith(literal) or e.get('family') == family)) for e in refused), refused)
        names = {e.get('name') for e in refused if e['api'] in ('getaddrinfo', 'GetAddrInfoExW')}
        self.assertTrue({'127.', '127.0.0.1.example'} <= names, refused)

    def test_connect_slots(self):
        out, log = self.drive(['slots'], D3D8SHOT_PANELPROXY='127.0.0.1:9', D3D8SHOT_PANELLOG='1')
        self.assertIn('connect -1 10013', out)          # SOCKET_ERROR, WSAEACCES
        self.assertIn('connectex 0 10013', out)         # FALSE, WSAEACCES
        refused = [(e['api'], e.get('addr')) for e in log if e['ev'] == 'refused']
        self.assertEqual(refused, [('connect', '198.51.100.7:9'), ('ConnectEx', '198.51.100.7:9')])

    def test_engine_refused_without_a_valid_proxy(self):
        for env, why in (({'D3D8SHOT_PANELLOG': '1'}, 'D3D8SHOT_PANELLOG without D3D8SHOT_PANELPROXY'),
                         ({'D3D8SHOT_PANELPROXY': '10.0.0.1:80'}, 'D3D8SHOT_PANELPROXY is not'),
                         ({'D3D8SHOT_PANELPROXY': '127.0.0.1:' + '1' * 80}, 'D3D8SHOT_PANELPROXY is not'),
                         ({'D3D8SHOT_PANELLOG': 'x' * 40}, 'D3D8SHOT_PANELLOG without')):
            out, log = self.drive(['cocreate'], **env)
            self.assertIn('hr 80040154', out, env)          # REGDB_E_CLASSNOTREG
            refused = [e for e in log if e['ev'] == 'refused' and e['api'] == 'CoCreateInstance']
            self.assertEqual(len(refused), 1, (env, log))
            self.assertTrue(refused[0]['why'].startswith(why), refused)


class PanelSetup(unittest.TestCase):
    """e2e.panel_setup: without --panels the proxy's variables are taken out of the launch environment."""

    def setUp(self):
        import importlib
        self.e2e = importlib.import_module('e2e')

    def test_off_pops_inherited(self):
        import argparse
        env = {'D3D8SHOT_PANELLOG': '1', 'D3D8SHOT_PANELPROXY': '127.0.0.1:9', 'OTHER': 'x'}
        self.assertIsNone(self.e2e.panel_setup(env, argparse.Namespace(), 'unused'))
        self.assertEqual(env, {'OTHER': 'x'})

    def test_on_sets_both_and_listens(self):
        import argparse
        with tempfile.TemporaryDirectory() as d:
            env = {}
            host = self.e2e.panel_setup(env, argparse.Namespace(panels=True, panel_redirect=[['a', '302', 'b']]), d)
            try:
                self.assertEqual(env['D3D8SHOT_PANELLOG'], '1')
                self.assertEqual(env['D3D8SHOT_PANELPROXY'], f'127.0.0.1:{host.port}')
                self.assertEqual(host.rules[0].as_json(), {'match': 'a', 'status': 302, 'location': 'b'})
            finally:
                host.close()

    def test_redirect_needs_panels(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, 'e2e.py'), 'run', 'x', '--panel-redirect', 'a', '302',
                            'b'], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn('--panel-redirect needs --panels', r.stdout)


if __name__ == '__main__':
    unittest.main()
