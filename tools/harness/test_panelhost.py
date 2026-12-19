"""panelhost.py (test-plan C17, minimal): the panels' local host logs each request verbatim, answers it itself, and
d3d8shot_panel.c's vtable slots are BrowserEngine.dll's (its typelib, when the retail install is on this machine)."""
import json
import os
import re
import socket
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import panelhost  # noqa: E402


def exchange(port, data, read_until_close=False):
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    try:
        s.sendall(data)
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


class FormFields(unittest.TestCase):
    def test_order_raw_and_decoded(self):
        self.assertEqual(panelhost.form_fields('lkey=A%2BB&characterid=12&x=a+b&flag'),
                         [['lkey', 'A%2BB', 'lkey', 'A+B'], ['characterid', '12', 'characterid', '12'],
                          ['x', 'a+b', 'x', 'a b'], ['flag', None, 'flag', None]])

    def test_empty(self):
        self.assertEqual(panelhost.form_fields(''), [])


class HostTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.host = panelhost.Host(self.dir.name, [panelhost.Rule('net-7.org/browser', 302,
                                                                  'https://www.net-7.org/browser')])
        self.port = self.host.start()

    def tearDown(self):
        self.host.close()
        self.dir.cleanup()

    def log(self):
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
        recs = [r for r in self.log() if r['ev'] == 'request']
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
        recs = [r for r in self.log() if r['ev'] == 'request']
        self.assertEqual([r['answer'] for r in recs], [302, 200])
        self.assertEqual(recs[0]['url_fields'], [['a', '1', 'a', '1']])

    def test_connect_refused_and_logged(self):
        out = exchange(self.port, b'CONNECT www.net-7.org:443 HTTP/1.1\r\nHost: www.net-7.org:443\r\n\r\n',
                       read_until_close=True)
        self.assertTrue(out.startswith(b'HTTP/1.1 502'))
        recs = self.log()
        self.assertEqual([r['method'] for r in recs if r['ev'] == 'request'], ['CONNECT'])

    def test_probe(self):
        out = exchange(self.port, b'GET http://www.net-7.org/__panelhost/probe?seq=1&external=object HTTP/1.1\r\n\r\n')
        self.assertTrue(out.startswith(b'HTTP/1.1 204'))
        recs = self.log()
        probe = [r for r in recs if r['ev'] == 'probe']
        self.assertEqual(probe[0]['url_fields'][1][2:], ['external', 'object'])

    def test_chunked_body_and_keep_alive(self):
        req = (b'POST http://a/ HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n2\r\nde\r\n0\r\n\r\n'
               b'GET http://a/b HTTP/1.1\r\n\r\n')
        exchange(self.port, req, read_until_close=False)
        import time
        for _ in range(50):
            recs = panelhost.read_jsonl(os.path.join(self.dir.name, panelhost.LOG))
            if len([r for r in recs if r['ev'] == 'request']) >= 2:
                break
            time.sleep(0.05)
        recs = [r for r in self.log() if r['ev'] == 'request']
        self.assertEqual(recs[0]['body'], 'abcde')
        self.assertEqual(recs[1]['request_line'], 'GET http://a/b HTTP/1.1')

    def test_summary_reads_both_logs(self):
        with open(os.path.join(self.dir.name, panelhost.PANELS), 'w') as f:
            f.write(json.dumps({'ev': 'CreateBrowser', 'f': 9, 'name': 'SUPPORT', 'url': 'http://support.net-7.org',
                                'x': 1, 'y': 2, 'w': 3, 'h': 4, 'options': '0x00000000', 'gameinterface': 1,
                                'querydata': 'lkey=0'}) + '\n')
        exchange(self.port, b'GET http://support.net-7.org/ HTTP/1.1\r\n\r\n')
        self.host.close()
        lines = panelhost.summary(self.dir.name)
        self.assertTrue(lines[0].startswith("f9 CreateBrowser name='SUPPORT'"))
        self.assertTrue(any(l.startswith('#1 request GET http://support.net-7.org/ HTTP/1.1 -> 200') for l in lines))


class EngineSlots(unittest.TestCase):
    """d3d8shot_panel.c patches IFEBrowserEngine2 by slot: the slots must be the typelib's."""

    SLOTS = {'Initialize': 7, 'CreateBrowser': 9, 'DestroyBrowser': 10, 'Navigate': 11, 'SetUpdateRate': 17}
    PUTS = {'BadPageURL': 19, 'LoadingPageURL': 21, 'MouseFileName': 23, 'MouseBusyFileName': 25}

    def test_source_uses_the_slots(self):
        with open(os.path.join(HERE, 'd3d8shot_panel.c'), encoding='utf-8') as f:
            src = f.read()
        for name, slot in self.SLOTS.items():
            self.assertIn(f'Patch(&vt[{slot}], (void *)Pn_{name});', src)
        self.assertIn('vt[19 + 2 * i]', src)
        self.assertIn('{ "BadPageURL", "LoadingPageURL", "MouseFileName", "MouseBusyFileName" }', src)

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
        info = None
        for i in range(tl.GetTypeInfoCount()):
            if tl.GetDocumentation(i)[0] == 'IFEBrowserEngine2':
                info = tl.GetTypeInfo(i)
        self.assertIsNotNone(info)
        ptr = 8 if sys.maxsize > 2 ** 32 else 4      # the typelib's offsets are this process's pointer size
        got, puts = {}, {}
        for f in range(info.GetTypeAttr().cFuncs):
            fd = info.GetFuncDesc(f)
            name = info.GetNames(fd.memid)[0]
            if fd.invkind == pythoncom.INVOKE_PROPERTYPUT:
                puts[name] = fd.oVft // ptr
            else:
                got.setdefault(name, fd.oVft // ptr)
        for name, slot in self.SLOTS.items():
            self.assertEqual(got[name], slot, name)
        for name, slot in self.PUTS.items():
            self.assertEqual(puts[name], slot, name)
        cb = [info.GetFuncDesc(f) for f in range(info.GetTypeAttr().cFuncs)
              if info.GetNames(info.GetFuncDesc(f).memid)[0] == 'CreateBrowser'][0]
        self.assertEqual(info.GetNames(cb.memid), ('CreateBrowser', 'browsername', 'url', 'parentwindow', 'x', 'y',
                                                   'w', 'h', 'option_bitmask', 'gameinterface', 'querydata'))
        self.assertEqual([a[0] for a in cb.args],
                         [pythoncom.VT_BSTR, pythoncom.VT_BSTR, pythoncom.VT_I4] + [pythoncom.VT_INT] * 4
                         + [pythoncom.VT_I4, pythoncom.VT_DISPATCH, pythoncom.VT_BSTR])


if __name__ == '__main__':
    unittest.main()
