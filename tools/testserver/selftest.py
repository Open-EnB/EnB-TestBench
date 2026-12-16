"""The test server's self-test: plays the client's side of the login in Python (no game client) against a running
testserver, as the client does it: GET /AuthLogin, the global connection's RSA key exchange and RC4 streams,
VERSION_REQUEST, GLOBAL_CONNECT (expects GLOBAL_LOGIN then GLOBAL_AVATAR_LIST) and GLOBAL_TICKET_REQUEST for
slot 0. Prints one line per step and the names in the avatar list; exit code 0 when every step passed.

    python tools/testserver/selftest.py --ready READY_FILE
"""
import argparse
import random
import socket
import struct
import sys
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ready', required=True)
    a = ap.parse_args()
    cfg = dict(line.strip().split('=', 1) for line in open(a.ready) if '=' in line)
    addr = cfg['address']
    url = f"http://{addr}:{cfg['auth_port']}/AuthLogin?username=tester&password=secret&serviceID=2184&version=2.5"
    body = urllib.request.urlopen(url, timeout=10).read().decode()
    fields = dict(line.split('=', 1) for line in body.split('\r\n') if '=' in line)
    if fields.get('Valid') != 'TRUE':
        raise SystemExit(f'FAIL: account login: {body!r}')
    ticket = fields['Ticket']
    print(f'ok   account login: ticket {ticket}')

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
