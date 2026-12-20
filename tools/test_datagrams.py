import os
import tempfile
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'testserver'))
import datagrams  # noqa: E402

LOG = (
    't=100 cum=80 size=80 ack=0 svc=master ops=-\n'
    't=100 cum=200 size=120 ack=0 svc=master ops=-\n'
    't=250 cum=260 size=60 ack=1 svc=sector ops=-\n'
    't=250 cum=400 size=140 ack=0 svc=sector ops=2,62\n'
    't=900 cum=450 size=50 ack=0 svc=sector ops=6\n'
)
GATE = (
    '3 100 200 t=100 out=u5000:90 in=200\n'
    '4 250 400 t=250 out=u5000:90 in=400\n'
)


def write(d, name, text):
    with open(os.path.join(d, name), 'w', newline='\n') as f:
        f.write(text)


def read(d):
    with open(os.path.join(d, 'datagrams.txt')) as f:
        return f.read().splitlines()


class JoinTest(unittest.TestCase):
    def test_each_datagram_gets_the_first_sync_that_accounts_for_it(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, 'datagrams.log', LOG)
            write(d, 'detnet_gate.txt', GATE)
            self.assertEqual(datagrams.join(d), (5, 1, 0, False, 0))
            self.assertEqual(read(d), [
                'sent_ms read_ms size ack_only opcodes',
                '100 100 80 0 -',
                '100 100 120 0 -',
                '250 250 60 1 -',
                '250 250 140 0 2,62',
                '- 900 50 0 6',   # beyond the last row: not matched
            ])

    def test_a_datagram_exactly_at_a_rows_sent_belongs_to_that_row(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, 'datagrams.log', 't=7 cum=200 size=10 ack=1 svc=sector ops=-\n')
            write(d, 'detnet_gate.txt', GATE)
            datagrams.join(d)
            self.assertEqual(read(d)[1], '100 7 10 1 -')

    def test_without_the_gate_file_every_line_is_unmatched(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, 'datagrams.log', LOG)
            self.assertEqual(datagrams.join(d), (5, 5, 0, True, 0))
            self.assertTrue(all(line.startswith('- ') for line in read(d)[1:]))

    def test_lines_that_are_not_datagram_lines_are_counted_and_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, 'datagrams.log', LOG + 'garbage\nt=1 cum=x\n')
            write(d, 'detnet_gate.txt', '# header\n' + GATE + 'short 1\n')
            self.assertEqual(datagrams.join(d), (5, 1, 2, False, 0))
            self.assertEqual(len(read(d)), 6)

    def test_the_summary_says_how_many_did_not_match(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            write(d, 'datagrams.log', LOG)
            write(d, 'detnet_gate.txt', GATE)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(datagrams.main(['join', d]), 0)
            self.assertIn('5 datagram(s), 4 matched, UNMATCHED 1', out.getvalue())

    def test_a_datagram_read_after_lost_bytes_is_marked_and_counted(self):
        import contextlib
        import io
        log = ('t=100 cum=100 lost=0 size=100 ack=0 svc=sector ops=-\n'
               't=250 cum=300 lost=40 size=60 ack=0 svc=sector ops=2\n'      # 40 bytes of an earlier datagram lost
               't=250 cum=360 lost=40 size=60 ack=1 svc=sector ops=-\n')
        gate = '1 100 100 t=100\n2 250 360 t=250\n'
        with tempfile.TemporaryDirectory() as d:
            write(d, 'datagrams.log', log)
            write(d, 'detnet_gate.txt', gate)
            self.assertEqual(datagrams.join(d), (3, 0, 0, False, 2))
            self.assertEqual(read(d)[1:], ['100 100 100 0 -', '250~ 250 60 0 2', '250~ 250 60 1 -'])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                datagrams.main(['join', d])
            self.assertIn('UNCERTAIN 2', out.getvalue())

    def test_a_log_without_the_lost_field_has_none_lost(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, 'datagrams.log', LOG)
            write(d, 'detnet_gate.txt', GATE)
            self.assertEqual(datagrams.join(d)[4], 0)

    def test_a_run_without_datagrams_log_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                datagrams.join(d)


if __name__ == '__main__':
    unittest.main()
