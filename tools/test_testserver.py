"""Offline tests of the test server's Python tools (tools/testserver: logcmp.py, world_from_trace.py): no server
binary, no client, no game data; the tests of the built server (skipped without it) start it alone.

python -m unittest discover -s tools -p "test_*.py" (or run this file).
"""
import contextlib
import glob
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'testserver'))
sys.path.insert(0, os.path.join(HERE, 'harness'))
import builds  # noqa: E402
import logcmp  # noqa: E402

LOG_A = ('t=0 #1 server -- scenario "s", listening on 127.0.0.2: auth 3800, global 3805, pace manual\n'
         't=5 #2 master#1 -> CLIENT_REDIRECT (0x0036) 10 bytes (sector 1070 at 127.0.0.2:3500) | 2e0400000200007fac0d\n'
         't=9 #3 sector#1 <- LOGIN (0x0002) 8 bytes on channel 1 | 0011223344556677\n')


class LogcmpTest(unittest.TestCase):
    def write(self, folder, text):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'testserver.log'), 'w', encoding='utf-8') as f:
            f.write(text)
        return folder

    def run_cmp(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            old = sys.argv
            sys.argv = ['logcmp.py'] + list(args)
            try:
                rc = logcmp.main()
            finally:
                sys.argv = old
        return rc, out.getvalue()

    def test_own_address_masked(self):
        """Two runs on different loopback addresses compare SAME: the address and its packed bytes are masked."""
        with tempfile.TemporaryDirectory() as d:
            a = self.write(os.path.join(d, 'a'), LOG_A)
            b = self.write(os.path.join(d, 'b'), LOG_A.replace('127.0.0.2', '127.0.0.3').replace('0200007f', '0300007f'))
            rc, out = self.run_cmp(a, b, '--time')
            self.assertEqual(rc, 0, out)
            self.assertIn('SAME (3 lines)', out)

    def test_panel_port_masked(self):
        """Two runs of a scenario with a panel listener compare SAME: its OS-picked port is masked on the start-up line."""
        first = LOG_A.replace(', pace manual', ', panel 127.0.0.1:50321, pace manual')
        with tempfile.TemporaryDirectory() as d:
            a = self.write(os.path.join(d, 'a'), first)
            b = self.write(os.path.join(d, 'b'), first.replace(':50321', ':61000'))
            rc, out = self.run_cmp(a, b, '--time')
            self.assertEqual(rc, 0, out)
            c = self.write(os.path.join(d, 'c'), first.replace('3500)', '3501)'))
            self.assertEqual(self.run_cmp(a, c, '--time')[0], 1)

    def test_address_only_in_its_messages(self):
        """The address's bytes are masked in the galaxy entry and CLIENT_REDIRECT only, byte-aligned: a recorded
        payload that holds the same bytes by chance (sb_vendor's ITEM_BASE) stays as it is."""
        log = ['t=0 #1 server -- scenario "s", listening on 127.0.0.4: auth 3800\n',
               't=1 #2 master#1 -> CLIENT_REDIRECT (0x0036) 10 bytes | 2e040400007f0d0c\n',
               't=2 #3 Sector connection #1: sent ITEM_BASE 0x0025, 8 bytes | 000400007f410000\n',
               't=3 #4 master#1 -> CLIENT_REDIRECT (0x0036) 10 bytes | 0040400007f0\n']
        out = logcmp.mask(log, False)
        self.assertTrue(out[1].endswith('| 2e04xxxxxxxx0d0c'))
        self.assertTrue(out[2].endswith('| 000400007f410000'))
        self.assertTrue(out[3].endswith('| 0040400007f0'))       # not byte-aligned

    def test_time_column(self):
        """The time column counts only with --time."""
        with tempfile.TemporaryDirectory() as d:
            a = self.write(os.path.join(d, 'a'), LOG_A)
            b = self.write(os.path.join(d, 'b'), LOG_A.replace('t=9 ', 't=10 '))
            self.assertEqual(self.run_cmp(a, b)[0], 0)
            rc, out = self.run_cmp(a, b, '--time')
            self.assertEqual(rc, 1)
            self.assertIn('line 3', out)

    def test_payload_byte_ranges(self):
        """A line that differs only in its payload names the differing bytes."""
        with tempfile.TemporaryDirectory() as d:
            a = self.write(os.path.join(d, 'a'), LOG_A)
            b = self.write(os.path.join(d, 'b'), LOG_A.replace('0011223344556677', '00ff223344aabb77'))
            rc, out = self.run_cmp(a, b)
            self.assertEqual(rc, 1)
            self.assertIn('bytes 1, 5-6', out)

    def test_byte_ranges_longer(self):
        self.assertEqual(logcmp.byte_ranges('0011', '001122'), 'bytes 2')


class WorldFromTraceTest(unittest.TestCase):
    def test_one_channel_in_order(self):
        """One channel's messages, in order, as 's>c' / 'c>s' lines; other channels left out."""
        trace = [
            {'channel': 'proxy:1#9', 'dir': 'ClientToProxy', 'op': '0x0002', 'name': 'LOGIN', 'data': 'aa'},
            {'channel': 'proxy:1#8', 'dir': 'ProxyToClient', 'op': '0x0005', 'name': 'START', 'data': 'ff'},
            {'channel': 'proxy:1#9', 'dir': 'ProxyToClient', 'op': '0x0034', 'name': 'CLIENT_SET_TIME', 'data': '0102'},
            {'channel': 'proxy:1#9', 'dir': 'ProxyToClient', 'op': '0x0005', 'name': 'START', 'data': '03'},
        ]
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 't.trace.jsonl')
            with open(src, 'w', encoding='utf-8') as f:
                f.writelines(json.dumps(m) + '\n' for m in trace)
            out = os.path.join(d, 'w.world')
            r = subprocess.run([sys.executable, os.path.join(HERE, 'testserver', 'world_from_trace.py'), src,
                                '--channel', 'proxy:1#9', '--out', out], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = [ln for ln in open(out).read().splitlines() if not ln.startswith('#')]
            self.assertEqual(lines, ['c>s 0x0002 LOGIN aa', 's>c 0x0034 CLIENT_SET_TIME 0102', 's>c 0x0005 START 03'])


class ReplayFromTraceTest(unittest.TestCase):
    def test_net7_sessions_and_empty_skipped(self):
        """Groups Net-7 sector sessions by avatar, skips empty sessions, and records ms offsets from LOGIN."""
        import struct
        login_4520 = b'\x00' * 16 + struct.pack('>ii', 0x40000070, 4520) + b'\x00' * 113
        login_4510 = b'\x00' * 16 + struct.pack('>ii', 0x40000070, 4510) + b'\x00' * 113
        login_1910 = b'\x00' * 16 + struct.pack('>ii', 0x40000070, 1910) + b'\x00' * 113
        ship = struct.pack('<i', 0x40000070)
        av_desc = ship + b'Zanor\x00' + b'\x00' * 14 + b'\x00' * 20
        trace = [
            {'t': 10.0, 'channel': 'proxy:1#3', 'dir': 'ClientToProxy', 'op': '0x0002', 'name': 'LOGIN', 'data': login_4520.hex()},
            {'t': 10.25, 'channel': 'proxy:1#3', 'dir': 'ProxyToClient', 'op': '0x0047', 'name': 'CLIENT_SHIP', 'data': ship.hex()},
            {'t': 10.30, 'channel': 'proxy:1#3', 'dir': 'ProxyToClient', 'op': '0x0061', 'name': 'AVATAR_DESCRIPTION', 'data': av_desc.hex()},
            {'t': 20.0, 'channel': 'proxy:1#4', 'dir': 'ClientToProxy', 'op': '0x0002', 'name': 'LOGIN', 'data': login_4510.hex()},
            {'t': 21.5, 'channel': 'proxy:1#4', 'dir': 'ProxyToClient', 'op': '0x0005', 'name': 'START', 'data': ship.hex()},
            {'t': 25.0, 'channel': 'proxy:1#5', 'dir': 'ClientToProxy', 'op': '0x0002', 'name': 'LOGIN', 'data': login_1910.hex()},
        ]
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'cap.trace.jsonl')
            with open(src, 'w', encoding='utf-8') as f:
                f.writelines(json.dumps(m) + '\n' for m in trace)
            with open(os.path.join(d, 'cap.json'), 'w', encoding='utf-8') as f:
                json.dump({'Started': '2026-10-19T02:31:39.2408037-07:00', 'ServerAddress': '216.219.87.147'}, f)
            out = os.path.join(d, 'out.replay')
            r = subprocess.run([sys.executable, os.path.join(HERE, 'testserver', 'replay_from_trace.py'), src,
                                '--name', 'cap', '--out', out], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = [ln for ln in open(out).read().splitlines() if not ln.startswith('#')]
            self.assertEqual(lines, [
                'avatar 0x40000070 Zanor',
                'date 2026-10-19 02:31',
                'kind Net7',
                'file cap',
                'session proxy:1#3 4520 300',
                f'250 s>c 0x0047 CLIENT_SHIP {ship.hex()}',
                f'300 s>c 0x0061 AVATAR_DESCRIPTION {av_desc.hex()}',
                'session proxy:1#4 4510 1500',
                f'1500 s>c 0x0005 START {ship.hex()}',
            ])


class MadeOnceTest(unittest.TestCase):
    """run.py's lock around making recorded files: one maker at a time, a dead holder's lock taken over."""

    def setUp(self):
        import importlib
        self.tmp = tempfile.TemporaryDirectory()
        self.run = importlib.import_module('run')
        self.repo, self.run.REPO = self.run.REPO, self.tmp.name

    def tearDown(self):
        self.run.REPO = self.repo
        self.tmp.cleanup()

    def test_one_at_a_time(self):
        import threading
        import time
        inside, most = [0], [0]

        def make():
            with self.run.MadeOnce('replay'):
                inside[0] += 1
                most[0] = max(most[0], inside[0])
                time.sleep(0.2)
                inside[0] -= 1
        ts = [threading.Thread(target=make) for _ in range(3)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(most[0], 1)
        self.assertFalse(os.path.exists(self.run.MadeOnce('replay').dir))

    def test_stale_lock_taken_over(self):
        lock = self.run.MadeOnce('world')
        os.makedirs(lock.dir)
        old = os.path.getmtime(lock.dir) - 2 * lock.STALE
        os.utime(lock.dir, (old, old))
        with lock:
            self.assertTrue(os.path.isdir(lock.dir))
        self.assertFalse(os.path.exists(lock.dir))


class ConvFromAntproxTest(unittest.TestCase):
    """conv_from_antprox.py: an antprox-rs /DUMP log into a recorded conversation (docs/test-server.md section 12)."""
    LOG = ('16/12/26 18:04:50.100 [ 1] Sending [0x0035] via UDP, 2 bytes: abcd\n'          # the master's, before LOGIN
           '16/12/26 18:04:51.000 [ 1] Sending [0x0002] via UDP, 3 bytes: 010203\n'
           '16/12/26 18:04:51.193 [ 1] Received [0x0034] for the client, 2 bytes: 0a0b\n'
           '16/12/26 18:04:51.200 [ 1] Sending [0x2021] via UDP, 1 bytes: 00\n'           # antprox's own: left out
           '16/12/26 18:04:52.000 [ 1] some other line\n'
           '16/12/26 18:04:53.500 [ 1] Received [0x0005] for the client, 0 bytes: \n'
           '16/12/26 18:05:00.000 [ 1] Sending [0x0002] via UDP, 1 bytes: ff\n'
           '16/12/26 18:05:00.050 [ 1] Received [0x0004] for the client, 1 bytes: 01\n')

    def test_the_thread_id_column_is_optional(self):
        # antprox-rs from RS29 (TB4) drops the `[ n]` column: the same log without it parses the same
        import conv_from_antprox
        names = {2: 'LOGIN', 0x34: 'CLIENT_SET_TIME', 5: 'START'}
        old = conv_from_antprox.parse(io.StringIO(self.LOG), names)
        new = conv_from_antprox.parse(io.StringIO(self.LOG.replace(' [ 1]', '')), names)
        self.assertEqual([x['messages'] for x in new], [x['messages'] for x in old])

    def test_sessions_times_names(self):
        import conv_from_antprox
        sessions = conv_from_antprox.parse(io.StringIO(self.LOG), {2: 'LOGIN', 0x34: 'CLIENT_SET_TIME', 5: 'START'})
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sessions[0]['messages'], [(0, 'c>s', 2, 'LOGIN', '010203'),
                                                   (193, 's>c', 0x34, 'CLIENT_SET_TIME', '0a0b'),
                                                   (2500, 's>c', 5, 'START', '')])
        self.assertEqual(sessions[1]['messages'][1], (50, 's>c', 4, 'OP_0004', '01'))
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'x.conv')
            conv_from_antprox.write(sessions, out, 'log')
            text = open(out).read()
        self.assertTrue(text.startswith('conv 1\nsource log\nsession antprox#1 0\n0 c>s 0x0002 LOGIN 010203\n'))
        self.assertIn('2500 s>c 0x0005 START -\n', text)

    def test_login_connections(self):
        # RS28's login connection lines: the file's first session, 'global', its times from the first of them
        import conv_from_antprox
        log = ('16/12/26 18:04:40.000 [ 1] Global #1 [0x0000] from the client, 1 bytes: 01\n'
               '16/12/26 18:04:40.004 [ 1] Global #1 [0x0001] for the client, 1 bytes: 00\n'
               '16/12/26 18:04:45.000 [ 1] Global #3 [0x0072] from the client, 2 bytes: 0a0b\n'
               '16/12/26 18:04:45.020 [ 1] Global #3 [0x0075] for the client, 1 bytes: 08\n') + self.LOG
        sessions = conv_from_antprox.parse(io.StringIO(log), {0x72: 'GLOBAL_CREATE_CHARACTER'})
        self.assertEqual([s['label'] for s in sessions], ['global', 'antprox#1', 'antprox#2'])
        self.assertEqual(sessions[0]['messages'], [(0, 'c>s', 0, 'OP_0000', '01'), (4, 's>c', 1, 'OP_0001', '00'),
                                                   (5000, 'c>s', 0x72, 'GLOBAL_CREATE_CHARACTER', '0a0b'),
                                                   (5020, 's>c', 0x75, 'OP_0075', '08')])
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'x.conv')
            conv_from_antprox.write(sessions, out, 'log')
            self.assertTrue(open(out).read().startswith('conv 1\nsource log\nsession global 0\n0 c>s 0x0000 OP_0000 01\n'))

    def test_size_mismatch_refused(self):
        import conv_from_antprox
        with self.assertRaises(ValueError):
            conv_from_antprox.parse(['16/12/26 18:04:51.000 [ 1] Sending [0x0002] via UDP, 3 bytes: 0102\n'])


class SlotsFromDbTest(unittest.TestCase):
    """slots_from_db.py: a character's net7_user rows as a [SlotN] section, as Net-7's AccountManager reads them."""
    SQL = ("INSERT INTO `avatar_info` (`avatar_id`, `account_id`, `slot`, `sector`, `galaxy`, `count`, `admin`, "
           "`combat`, `explore`, `trade`, `engine_trail_type`) VALUES (6,1,0,10701,1,5,100,50,40,30,NULL);\n"
           "INSERT INTO `avatar_data` (`avatar_id`, `first_name`, `last_name`, `type`, `version`, `race`, `prof`, "
           "`gender`, `mood`, `personality`, `nlp`, `body`, `pants`, `head`, `hair`, `ear`, `goggle`, `beard`, "
           "`weapon_hip`, `weapon_unique`, `weapon_back`, `head_texture`, `tattoo_texture`, `tattoo_X`, `tattoo_Y`, "
           "`tattoo_Z`, " + ', '.join(f'`{p}_{c}`' for p in ('hair', 'beard', 'eye', 'skin', 'shirt_p', 'shirt_s',
                                                              'pants_p', 'pants_s') for c in 'HSV') +
           ", `shirt_p_metal`, `shirt_s_metal`, `pants_p_metal`, `pants_s_metal`, `height_weight_0`, "
           "`height_weight_1`, `height_weight_2`, `height_weight_3`, `height_weight_4`) VALUES (6,'Zan''or','',0,2,1,"
           "2,0,0,0,0,0,2,0,1,4,1,2,0,0,0,1,13,0.94,0.02,0.8," + ','.join(['0.5'] * 24) + ",2,2,0,2,0,0.27,0.73,0,0);\n")

    def test_slot_section(self):
        import slots_from_db
        info = slots_from_db.rows(self.SQL, 'avatar_info')[0]
        data = slots_from_db.rows(self.SQL, 'avatar_data')[0]
        self.assertEqual(data['first_name'], "Zan'or")
        text = slots_from_db.slot_section(info, data)
        for line in ('[Slot0]', 'Id=6', 'Sector=10701', "SectorName=Jove's Fury", 'LevelExplore=40', 'Race=1',
                     'Profession=2', 'TattooOffset=0.94,0.02,0.8', 'HairColor=0.5,0.5,0.5', 'PantsSecondaryMetal=2',
                     'BodyWeight=0,0.27,0.73,0,0', 'TicketToSector=10701', 'TicketCharacterId=0x06000040'):
            self.assertIn(line + '\n', text)


class ConversationScriptTest(unittest.TestCase):
    """The recorded conversation's script in C++ (testserver_conv_test: conversation.cpp's own checks), when built."""

    def test_conv_test_binary(self):
        exe = builds.testserver_program('testserver_conv_test')
        if not os.path.isfile(exe):
            self.skipTest('not built (python tools/testserver/run.py build)')
        r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_stored_conversations_replay_as_recorded(self):
        """The masked-secret substitution leaves every stored conversation's GLOBAL_LOGIN, GLOBAL_TICKET and
        SERVER_HANDOFF byte for byte (the store's files, read-only)."""
        exe = builds.testserver_program('testserver_conv_test')
        if not os.path.isfile(exe):
            self.skipTest('not built (python tools/testserver/run.py build)')
        sys.path.insert(0, os.path.join(HERE, 'harness'))
        import machine
        folder = os.path.join(machine.get('baselines') or '', 'inputs', 'conversations')
        files = sorted(glob.glob(os.path.join(folder, '*.conv')))
        if not files:
            self.skipTest('no stored conversations (' + folder + ')')
        r = subprocess.run([exe] + files, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        m = re.search(r'(\d+) secret-bearing messages unchanged', r.stdout)
        self.assertIsNotNone(m, 'the check printed no count: ' + r.stdout)
        count = int(m.group(1))
        self.assertGreaterEqual(count, 1, 'the check exercised no GLOBAL_LOGIN/GLOBAL_TICKET/SERVER_HANDOFF message')
        self.assertEqual(count, 36, f'the store now holds {count} secret-bearing messages, not the 36 this test knew: '
                         'a store change; check the new ones replay unchanged, then update the number')


class CreatorPathTest(unittest.TestCase):
    """The d3d8shot proxy's Creator path mapping (tools/harness/creator_path.h: testserver_creator_test), when built."""

    def test_creator_test_binary(self):
        exe = builds.testserver_program('testserver_creator_test')
        if not os.path.isfile(exe):
            self.skipTest('not built (python tools/testserver/run.py build)')
        r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class ClientGuardTest(unittest.TestCase):
    """The built server takes the game's datagrams and connections from the client it was told of only (#47,
    client_guard.h): this process is another run's client when the server is told of a different one."""

    def _run(self, client_pid):
        """A server told its client is client_pid, then one TCP connection and one datagram from this process:
        (the connection was kept, the datagram was answered, the server's console, its log, its address)."""
        import run as testserver
        if not os.path.isfile(testserver.EXE):
            self.skipTest('not built (python tools/testserver/run.py build)')
        with tempfile.TemporaryDirectory() as out:
            server, ready = testserver.start_server(out, 'jupiter_karen', expect_client=True)
            try:
                address = ready['address']
                testserver.control(ready, f'client {client_pid}')
                with socket.create_connection((address, int(ready['global_port'])), timeout=5) as tcp:
                    tcp.settimeout(3)
                    try:
                        kept = bool(tcp.recv(100))      # the global server speaks first: its RSA key
                    except OSError:
                        kept = False
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                    udp.settimeout(2)
                    # a client data datagram (5) with no session: the client is answered GO_AWAY, anyone else nothing
                    udp.sendto(bytes([5, 0, 1]) + bytes(13), (address, 3101))     # the master's data port
                    try:
                        answered = bool(udp.recv(100))
                    except OSError:
                        answered = False
            finally:
                server.kill()
                server.wait()
            with open(os.path.join(out, 'testserver.out')) as f:
                console = f.read()
            with open(os.path.join(out, 'testserver.log')) as f:
                log = f.read()
        return kept, answered, console, log, address

    def test_another_client_is_refused_and_named(self):
        kept, answered, console, log, address = self._run(os.getppid())
        self.assertFalse(kept)
        self.assertFalse(answered)
        self.assertRegex(console, rf'rejected: global: a connection from port \d+ of PID {os.getpid()} ')
        self.assertRegex(console, rf'rejected: master: a datagram from port \d+ of PID {os.getpid()} ')
        self.assertNotIn('connected', log)          # nothing of it in the message log the runs are compared by
        self.assertNotIn('datagram', log)
        self.assertRegex(address, r'^127\.0\.0\.1$' if sys.platform == 'darwin' else r'^127\.[12]\d\d\.[12]\d\d\.[12]\d\d$')

    def test_the_clients_own_socket_closed_at_once_is_not_refused(self):
        """The client's socket may close while its owner is looked up: it is nobody else's then (Linux reads the ports
        and the owners one after the other)."""
        import run as testserver
        if not os.path.isfile(testserver.EXE):
            self.skipTest('not built (python tools/testserver/run.py build)')
        with tempfile.TemporaryDirectory() as out:
            server, ready = testserver.start_server(out, 'jupiter_karen', expect_client=True)
            try:
                testserver.control(ready, f'client {os.getpid()}')
                # macOS looks through every process for a socket that is gone, some 5 ms each (and reads a process's
                # sockets in one step, so it has not this race)
                for i in range(300 if sys.platform == 'darwin' else 3000):
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                        udp.sendto(bytes([5, 0, 1]) + bytes(13), (ready['address'], 3101))
                        until = time.perf_counter() + (i % 50) * 4e-6       # open for 0 to 0.2 ms more
                        while time.perf_counter() < until:
                            pass
                testserver.control(ready, 'sync 0')     # what has been received is served
            finally:
                server.kill()
                server.wait()
            with open(os.path.join(out, 'testserver.out')) as f:
                self.assertNotIn('rejected', f.read())

    def test_nothing_is_served_before_the_client_is_named(self):
        """With --expect-client a connection made before "client PID" waits, and is judged once the client is known."""
        import run as testserver
        if not os.path.isfile(testserver.EXE):
            self.skipTest('not built (python tools/testserver/run.py build)')
        with tempfile.TemporaryDirectory() as out:
            server, ready = testserver.start_server(out, 'jupiter_karen', expect_client=True)
            try:
                with socket.create_connection((ready['address'], int(ready['auth_port'])), timeout=5) as stray:
                    stray.sendall(b'GET /AuthLogin?username=stray HTTP/1.1\r\n\r\n')
                    stray.settimeout(1.5)
                    with self.assertRaises(socket.timeout):     # not accepted, so not answered
                        stray.recv(100)
                    with open(os.path.join(out, 'testserver.log')) as f:
                        self.assertNotIn('auth#', f.read())
                    testserver.control(ready, f'client {os.getppid()}')
                    stray.settimeout(5)
                    try:
                        reply = stray.recv(100)
                    except ConnectionError:
                        reply = b''
                    self.assertEqual(reply, b'')                # refused, not served
            finally:
                server.kill()
                server.wait()
            with open(os.path.join(out, 'testserver.out')) as f:
                self.assertRegex(f.read(), rf'rejected: auth: a connection from port \d+ of PID {os.getpid()} ')
            with open(os.path.join(out, 'testserver.log')) as f:
                self.assertNotIn('auth#', f.read())

    def test_the_client_is_served(self):
        kept, answered, console, log, _address = self._run(os.getpid())
        self.assertTrue(kept)
        self.assertTrue(answered, console + log)
        self.assertNotIn('rejected', console)


class LateScenarioTest(unittest.TestCase):
    """[Late]: each late scenario is its comparison run with the holds added, and nothing else."""

    def text(self, name):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'testserver', 'scenarios', name + '.ini')
        with open(path, encoding='utf-8') as f:
            lines = [l for l in f.read().split('\n') if l and not l.startswith(';') and not l.startswith('Name=')]
        return '\n'.join(lines).split('\n[Late]\n')

    def test_late_scenarios(self):
        for late, base, points, ms in (('late_login', 'late_none', ('Auth', 'Avatars', 'Ticket', 'Master', 'Sector'), 8000),
                                       ('late_sector', 'live', ('Handoff', 'Sector'), 8000),
                                       ('late_sector_80', 'late_none', ('Sector',), 80000)):
            body, held = self.text(late)
            self.assertEqual([body], self.text(base))
            self.assertEqual(held.split('\n'), [f'{p}={ms}' for p in points])


class DropScenarioTest(unittest.TestCase):
    """AUTH-02: [Drop] (docs/test-server.md section 4) in the built server. The global connection's drop and reconnect
    run through selftest.py (no game client); the master's and sector's are the C++ self-test's (`run.py selftest`)."""

    def setUp(self):
        import run as testserver
        if not os.path.isfile(testserver.EXE):
            self.skipTest('not built (python tools/testserver/run.py build)')
        self.testserver = testserver

    def bad_scenario(self, drop):
        """The server's exit code and console for a scenario with this [Drop] section."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'bad.ini')
            with open(os.path.join(self.testserver.HERE, 'scenarios', 'charselect_two.ini'), encoding='utf-8') as f:
                text = f.read()
            with open(path, 'w', encoding='utf-8') as f:
                f.write(text + '\n[Drop]\n' + drop)
            r = subprocess.run([self.testserver.EXE, '--scenario', path, '--key', self.testserver.KEY, '--pace', 'manual',
                                '--root', self.testserver.REPO, '--log', os.path.join(d, 'x.log'), '--ready', os.path.join(d, 'x.ready')],
                               capture_output=True, text=True, timeout=20, cwd=d)
        return r.returncode, r.stdout + r.stderr

    def test_the_scenarios_are_there(self):
        for name in ('drop_global', 'drop_global_refuse', 'drop_global_silent', 'drop_master', 'drop_sector',
                     'drop_sector_refuse', 'drop_sector_silent', 'drop_global_connect', 'drop_master_join', 'drop_sector_login'):
            with open(os.path.join(self.testserver.HERE, 'scenarios', name + '.ini'), encoding='utf-8') as f:
                text = f.read()
            self.assertIn('[Drop]', text, name)
            self.assertIn(f'Name={name}', text, name)

    def test_bad_drop_sections_do_not_start(self):
        for drop, why in (('Connection=sector\nOpcode=2\nWhen=during\n', 'Drop.When'),
                          ('Connection=lkey\nOpcode=2\n', 'Drop.Connection'),
                          ('Connection=sector\nOpcode=LOGIN\n', 'Drop.Opcode'),
                          ('Connection=sector\nOpcode=70000\n', 'Drop.Opcode'),
                          ('Connection=sector\nOpcode=2\nCount=0\n', 'Drop.Count'),
                          ('Connection=sector\nOpcode=2\nHow=explode\n', 'Drop.How'),
                          ('Opcode=2\n', 'Drop.Connection')):
            rc, out = self.bad_scenario(drop)
            self.assertNotEqual(rc, 0, drop)
            self.assertIn(why, out, drop)

    def test_global_drop_and_reconnect(self):
        for mode in ('global', 'global_refuse', 'global_silent', 'global_connect'):
            rc, _ = self.testserver.selftest_once('drop_' + mode, python=True, drop=mode)
            self.assertEqual(rc, 0, mode)

    def test_a_registration_request_reaches_the_log_and_the_item_fires(self):
        """H2's positive control: a registration request that does hit the server is in testserver.log, and the AUTH-03
        server-log check (noregistration.py, the scenario's patterns) fires on it, and not on the sign-in routes."""
        sys.path.insert(0, os.path.join(HERE, 'harness'))
        import noregistration
        with tempfile.TemporaryDirectory() as out:
            server, ready = self.testserver.start_server(out, 'charselect_two')
            try:
                port = int(ready['auth_port'])
                import urllib.request
                for path in ('/AuthLogin?username=tester&password=x&serviceID=2184&version=2.5', '/ServerInfo',
                             '/misc/touchsession.jsp?lkey=x'):
                    try:
                        urllib.request.urlopen(f'http://{ready["address"]}:{port}{path}', timeout=10).read()
                    except Exception:      # a 404 is an answer too
                        pass
                with open(os.path.join(out, 'testserver.log'), encoding='utf-8') as f:
                    quiet = noregistration.server_log_hits(os.path.join(out, 'testserver.log'))
                self.assertEqual(quiet, [], 'the sign-in routes are not registration requests')
                body = b'regserverurl=x&firstname=a'
                req = urllib.request.Request(f'http://{ready["address"]}:{port}/reg/complete', data=body,
                                             headers={'Content-Type': 'application/x-www-form-urlencoded'})
                try:
                    urllib.request.urlopen(req, timeout=10).read()
                except Exception:
                    pass
                self.testserver.control(ready, 'quit')
                server.wait(10)
            finally:
                if server.poll() is None:
                    server.kill()
            log = os.path.join(out, 'testserver.log')
            hits = noregistration.server_log_hits(log)
            self.assertEqual(len(hits), 1, hits)
            self.assertIn('POST /reg/complete', hits[0][1])
            # and through the whole check: a run folder holding this log (and a state log) FAILs on server-log
            with open(os.path.join(out, 'state.jsonl'), 'w') as f:
                f.write('{"f":1,"ms":0,"ui":{"windows":["LoginInterface"]}}\n')
            verdict, _, _, fails, _ = noregistration.check(out)
            self.assertEqual((verdict, fails), ('FAIL', ['server-log']))

    def test_no_drop_section_no_drop(self):
        """A scenario without [Drop] never drops: the ordinary Python self-test holds two global logins in a row."""
        rc, out = self.testserver.selftest_once('charselect_two', python=True)
        self.assertEqual(rc, 0)
        with open(os.path.join(out, 'testserver.log'), encoding='utf-8') as f:
            log = f.read()
        self.assertNotIn('drop:', log)
        self.assertNotIn('reconnect after the drop', log)


if __name__ == '__main__':
    unittest.main()
