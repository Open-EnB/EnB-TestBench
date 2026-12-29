"""Unit tests of deviations.py (python -m unittest discover -s tools/harness -p "test_*.py")."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baseline  # noqa: E402
import detrun  # noqa: E402
import deviations  # noqa: E402
import loadevents  # noqa: E402

EXE = {'next-transitional': r'C:\n\build\x\enb_transitional_client.exe',
       'next-transitional-x64': r'C:\n\build\x\enb_client_x64.exe',
       'next-portable': r'C:\EnB-Next\build\portable\enb.exe',
       'client-exact': r'C:\EnB\build\programs\client-exact\client-exact.exe',
       'retail': r'C:\EA\release\client.exe'}
TAG = {'next-transitional': 'next-transitional', 'next-portable': 'next-portable', 'client-exact': 'client-exact',
       'retail': 'retail-net7', 'next-transitional-x64': 'next-transitional-x64'}
REF = "EnB-Next 6568256db, docs/migration/ledger.md row 'LOGIN name bytes'"
ONE = 'SAME (1 declared deviation(s))'


def login(name=b'', stale=True, ticket=0, last=0, zeros=True):
    """A LOGIN payload's hex: ticket[64], TimeSent, Name[65] at 68, an int at 133. STALE: the bytes after the NUL
    are stack garbage (retail); else zeros (the transitional client). LAST: byte 128."""
    p = bytearray(137)
    p[0] = ticket
    p[68:68 + len(name)] = name
    if stale:
        p[69 + len(name):133] = bytes((i * 7 + 3) % 255 + 1 for i in range(69 + len(name), 133))
    if last:
        p[128] = last
    return p.hex()


RETAIL = login(stale=True)
NEXT = login(stale=False)


class Runs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.n = 0
        baseline._CONTENT[:] = [loadevents.NoContent()]     # no game data read for the load events
        self.addCleanup(baseline._CONTENT.clear)

    def tearDown(self):
        self.tmp.cleanup()

    def run_dir(self, kind, payload, contract=None, exe=None, tag=None, scenario='scn'):
        self.n += 1
        d = os.path.join(self.tmp.name, f'{self.n}-{kind}')
        os.makedirs(d)
        line = f't=1 #1 Sector connection #1: received LOGIN 0x0002, 137 bytes on channel 1'
        with open(os.path.join(d, 'e2e.log'), 'w', encoding='utf-8') as f:
            f.write(f'00:00:00 session of 1: {scenario}; exe {exe or EXE[kind]}, instance i, out {d}\n'
                    f'00:00:01 test server pid 1, client pid 2, window tag {tag or TAG[kind]}\n'
                    f'00:00:02 scenario {scenario}\n')
        with open(os.path.join(d, f'result-{scenario}.json'), 'w', encoding='utf-8') as f:
            json.dump({'name': scenario, 'passed': True, 'expected_fail': None}, f)
        with open(os.path.join(d, 'events.log'), 'w', encoding='utf-8') as f:
            f.write(f'  0.01 e2e     scenario {scenario}\n  0.10 antprox {line}\n')
        with open(os.path.join(d, 'testserver.log'), 'w', encoding='utf-8') as f:
            f.write(f'{line} | {payload}\n')
        with open(os.path.join(d, loadevents.STAMPS), 'w', encoding='utf-8') as f:     # one load event, equal
            f.write('  1 @1 CreateFileA(".\\a.ini", R, disposition 3) = ok\n')
        if contract is not None:
            with open(os.path.join(d, 'contract.json'), 'w', encoding='utf-8') as f:
                json.dump(contract, f)
        return d

    def compare(self, a, b):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main(['compare-runs', a, b])
        return rc, out.getvalue()

    def assert_same_declared(self, a, b):
        rc, out = self.compare(a, b)
        self.assertEqual(rc, 0, out)
        self.assertIn(f'scn: {ONE} ', out)
        return out

    def assert_diff_undeclared(self, a, b):
        rc, out = self.compare(a, b)
        self.assertEqual(rc, 1, out)
        self.assertIn('scn: DIFF', out)
        self.assertNotIn('declared:', out)
        return out


class Applies(Runs):
    def test_transitional_against_retail_either_way_round(self):
        a, b = self.run_dir('next-transitional', NEXT), self.run_dir('retail', RETAIL)
        for x, y in ((a, b), (b, a)):
            out = self.assert_same_declared(x, y)
            n = sum(NEXT[2 * i:2 * i + 2] != RETAIL[2 * i:2 * i + 2] for i in range(137))
            what = f'declared: LOGIN Name {n} bytes of 1 message [deviations.json: {REF}]'
            self.assertIn(what, out.splitlines()[0])                                # on the scenario's line
            self.assertIn(f'baseline compare-runs: all scenarios: {what}', out)     # and in the totals
            self.assertIn('baseline compare-runs: 0 of 1 scenarios the same, '
                          '1 more SAME only by declared deviations', out)

    def test_transitional_against_client_exact(self):
        self.assert_same_declared(self.run_dir('next-transitional', NEXT), self.run_dir('client-exact', RETAIL))

    def test_an_equal_pair_is_plain_same(self):
        rc, out = self.compare(self.run_dir('next-transitional', NEXT), self.run_dir('retail', NEXT))
        self.assertEqual(rc, 0, out)
        self.assertIn('scn: SAME 1 packets', out)
        self.assertNotIn('declared', out)


class DoesNotApply(Runs):
    def test_transitional_against_transitional(self):
        self.assert_diff_undeclared(self.run_dir('next-transitional', NEXT), self.run_dir('next-transitional', RETAIL))

    def test_client_exact_against_retail(self):
        self.assert_diff_undeclared(self.run_dir('client-exact', NEXT), self.run_dir('retail', RETAIL))

    def test_retail_against_retail(self):
        self.assert_diff_undeclared(self.run_dir('retail', NEXT), self.run_dir('retail', RETAIL))

    def test_transitional_against_portable(self):
        self.assert_diff_undeclared(self.run_dir('next-transitional', NEXT), self.run_dir('next-portable', RETAIL))

    def test_an_unknown_build_against_retail(self):
        a = self.run_dir('next-transitional', NEXT, exe=r'C:\x\other.exe', tag='none')
        self.assert_diff_undeclared(a, self.run_dir('retail', RETAIL))

    def test_another_exe_of_the_kind_has_no_entry(self):
        a = self.run_dir('next-transitional', NEXT, exe=r'C:\x\tnext_probe.exe')
        self.assert_diff_undeclared(a, self.run_dir('retail', RETAIL))

    def test_a_retail_tag_on_another_exe_is_not_retail(self):
        a = self.run_dir('next-transitional', NEXT)
        b = self.run_dir('next-transitional', RETAIL, tag='retail-net7')      # --tag retail-net7
        self.assert_diff_undeclared(a, b)


class Scope(Runs):
    def diff_of(self, mine, theirs):
        return self.compare(self.run_dir('next-transitional', mine), self.run_dir('retail', theirs))

    def test_the_name_is_compared(self):
        for mine, theirs in ((b'Pilot', b'Pilos'), (b'Pilot', b'Pilo'), (b'Pilo', b'Pilot'), (b'', b'Pilot')):
            rc, out = self.diff_of(login(mine, stale=False), login(theirs))
            self.assertEqual(rc, 1, out)
            self.assertIn('scn: DIFF', out)
            self.assertNotIn('declared', out)

    def test_after_a_set_name(self):
        rc, out = self.diff_of(login(b'Pilot', stale=False), login(b'Pilot'))
        self.assertEqual(rc, 0, out)
        self.assertIn(f'scn: {ONE}', out)

    def test_only_the_named_bytes(self):
        rc, out = self.diff_of(NEXT, login(ticket=9))
        self.assertEqual(rc, 1, out)
        self.assertIn('channel 1: bytes 0 (', out)         # the ticket still differs; the name's rest is declared
        self.assertIn('declared: LOGIN Name', out)
        other = bytearray.fromhex(RETAIL)
        other[135] = 1                                      # the int behind the name
        rc, out = self.diff_of(NEXT, other.hex())
        self.assertIn('channel 1: bytes 135 (', out)

    def test_the_declaring_build_must_send_what_it_declares(self):
        rc, out = self.diff_of(login(stale=False, last=5), RETAIL)
        self.assertEqual(rc, 1, out)
        self.assertNotIn('declared', out)

    def test_another_size_is_not_declared(self):
        e = deviations.table('next-transitional', 'enb_transitional_client.exe')[0]
        a, b = [f'received c LOGIN 0x0002, 138 bytes | {NEXT}00'], [f'received c LOGIN 0x0002, 138 bytes | {RETAIL}00']
        self.assertEqual(deviations.apply(a, b, a, b, [(e[0], 0)])[2], {})
        a, b = [x.replace('received', 'sent') for x in a], [x.replace('received', 'sent') for x in b]
        self.assertEqual(deviations.apply(a, b, a, b, [(e[0], 0)])[2], {})


class Contract(Runs):
    ENTRY = {'message': 'LOGIN', 'opcode': '0x0002', 'size': 137, 'field': 'Name', 'bytes': [68, 65],
             'rule': 'zeroed_after_nul', 'against': ['retail'], 'reference': 'the portable ledger, row 3'}

    def contract(self, *entries, client='next-portable'):
        return {'deviations': list(entries)}

    def test_a_native_clients_own_declaration(self):
        a = self.run_dir('next-portable', NEXT, self.contract(self.ENTRY))
        out = self.assert_same_declared(a, self.run_dir('retail', RETAIL))
        self.assertIn('[contract.json: the portable ledger, row 3]', out)

    def test_the_64_bit_transitional_client_declares_for_itself(self):
        x64, retail = 'next-transitional-x64', self.run_dir('retail', RETAIL)
        self.assert_same_declared(self.run_dir(x64, NEXT, self.contract(self.ENTRY)), retail)
        # `build` may name either client: only the tag and `client` are read
        old = dict(self.contract(self.ENTRY), client=x64, build='next-transitional')
        build = deviations.run_build([self.run_dir(x64, NEXT, old)])
        self.assertEqual((build.kind, len(build.entries), build.problems), (x64, 1, ()))
        # the 32-bit client's row of the table is not its own
        self.assert_diff_undeclared(self.run_dir(x64, NEXT), retail)
        # and nothing is declared between the two
        self.assert_diff_undeclared(self.run_dir(x64, NEXT, self.contract(self.ENTRY)),
                                    self.run_dir('next-transitional', RETAIL))

    def test_against_is_honoured(self):
        a = self.run_dir('next-portable', NEXT, self.contract(self.ENTRY))
        self.assert_diff_undeclared(a, self.run_dir('client-exact', RETAIL))

    def test_contract_json_replaces_the_table(self):
        a = self.run_dir('next-transitional', NEXT, self.contract(client='next-transitional'))
        self.assert_diff_undeclared(a, self.run_dir('retail', RETAIL))

    def test_client_exact_declares_nothing(self):
        a = self.run_dir('client-exact', NEXT, self.contract(self.ENTRY, client='client-exact'))
        out = self.assert_diff_undeclared(a, self.run_dir('retail', RETAIL))
        self.assertIn('first run: contract.json: a client-exact run declares nothing', out)

    def test_a_bad_entry_is_named_and_ignored(self):
        for change, why in (({'rule': 'any'}, 'unknown rule'), ({'bytes': [68, 70]}, '"bytes" must be'),
                            ({'against': ['next-portable']}, '"against" must list'),
                            ({'reference': ' '}, '"reference" must be'), ({'extra': 1}, 'unknown key "extra"')):
            a = self.run_dir('next-portable', NEXT, self.contract(dict(self.ENTRY, **change)))
            out = self.assert_diff_undeclared(a, self.run_dir('retail', RETAIL))
            self.assertIn(f'first run: contract.json: entry 1 refused: ', out)
            self.assertIn(why, out)


class Table(unittest.TestCase):
    def test_every_entry_is_accepted_and_cites_its_record(self):
        with open(deviations.TABLE, encoding='utf-8') as f:
            rows = json.load(f)['builds']
        for row in rows:
            self.assertIn(row['kind'], deviations.DECLARING)
            good, bad = deviations.table(row['kind'], row['exe'].lower())
            self.assertEqual(bad, ())
            self.assertEqual(len(good), len(row['deviations']))

    def test_the_one_entry(self):
        (e,), _ = deviations.table('next-transitional', 'enb_transitional_client.exe')
        self.assertEqual((e.message, e.opcode, e.size, e.field, e.offset, e.length, e.rule, e.against, e.reference),
                         ('LOGIN', 2, 137, 'Name', 68, 65, 'zeroed_after_nul', ('retail', 'client-exact'), REF))


class Detrun(unittest.TestCase):
    OUT = (f'a: SAME 3 packets\nb: {ONE} 3 packets, declared: LOGIN Name 61 bytes of 1 message [x: y]\n'
           'c: DIFF packets 3 vs 4 (declared: LOGIN Name 61 bytes of 1 message [x: y])\n')

    def test_verdicts_are_parsed_and_counted_apart(self):
        res = detrun.parse_compare_runs(self.OUT, ['a', 'b', 'c'])
        self.assertEqual([res[s][0] for s in 'abc'], ['SAME', ONE, 'DIFF'])
        table = detrun.format_table(['a', 'b', 'c'], ['retail-1'], ['ours-1'], {('ours-1', 'retail-1'): res})
        self.assertIn(ONE, table)
        self.assertIn('detrun: 1 of 3 comparisons SAME, 1 more SAME only by declared deviations '
                      '(ours vs retail-1: 1/3 SAME, 1 declared)', table)
        self.assertTrue(detrun.is_same(ONE) and detrun.is_same('SAME') and not detrun.is_same('DIFF'))


class VerifyExact(Runs):
    def test_against_a_stored_retail_run(self):
        store = os.path.join(self.tmp.name, 'store')
        scen = os.path.join(store, 'runs', 'retail-249f8524', 'box-64x64', 'scn')
        stored = self.run_dir('retail', RETAIL)
        os.makedirs(scen)
        os.rename(stored, os.path.join(scen, '20261216-000001'))
        stored = os.path.join(scen, '20261216-000001')
        baseline.write_json(os.path.join(stored, 'packets.json'), {'scn': ['LOGIN 137']})
        baseline.write_json(os.path.join(stored, 'manifest.json'), {
            'scenario': 'scn', 'verdict': 'PASS', 'client': {'name': 'retail-249f8524'}, 'env': 'box-64x64'})
        for kind, rc_want, line in (('next-transitional', 0, f'scn: {ONE} '), ('client-exact', 1, 'scn: DIFF ')):
            out = io.StringIO()
            mine = self.run_dir(kind, NEXT)
            with contextlib.redirect_stdout(out):
                rc = baseline.main(['verify', '--exact', '--store', store, '--run', mine, '--client',
                                    'retail-249f8524', '--env', 'box-64x64', '--allow-stale'])
            self.assertEqual(rc, rc_want, out.getvalue())
            self.assertIn(line, out.getvalue())
            if rc == 0:
                self.assertIn('all SAME scenarios: declared: LOGIN Name', out.getvalue())
                self.assertIn('0 of 1 scenarios the same as the baseline, 1 more SAME only by declared deviations',
                              out.getvalue())


class Stored(Runs):
    """verify --exact --run and compare-runs over runs in the store: retail, client-exact and next-transitional,
    each stored as capture stores it (store_run), both directions."""
    CLIENTS = {'retail': 'retail-249f8524', 'client-exact': 'client-exact-11111111',
               'next-transitional': 'next-transitional-22222222'}

    def setUp(self):
        super().setUp()
        self.store = os.path.join(self.tmp.name, 'store')
        self.made = {}

    def session(self, kind, payload, contract=None):
        return self.run_dir(kind, payload, contract=contract, scenario='_det_idle')

    def stored(self, kind, payload, client=None, contract=None):
        """A stored run of KIND sending PAYLOAD -> its folder."""
        d = self.session(kind, payload, contract)
        client = client or self.CLIENTS[kind]
        common = {'method': 'det', 'exe_sha256': '0' * 64, 'data': {}, 'registry': {}, 'machine': {}, 'proxy': {},
                  'enb': {}, 'server': {}, 'contract': {}, 'builds': {}}
        with open(os.path.join(d, 'result-_det_idle.json'), encoding='utf-8') as f:
            res = json.load(f)
        return baseline.store_run(self.store, client, 'box', '_det_idle', d, res, 0, common, {}, None,
                                  lambda s: None)

    def verify(self, run, client=None, command=('verify', '--exact')):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = baseline.main([*command, '--store', self.store, '--run', run, '--allow-stale']
                               + (['--client', client] if client else []))
        return rc, out.getvalue()

    def check_declared(self, rc, out, verb):
        self.assertEqual(rc, 0, out)
        self.assertIn(f'_det_idle: {ONE} ', out)
        self.assertIn(f'{verb}: all {"SAME " if verb.startswith("verify") else ""}scenarios: declared: LOGIN Name', out)
        self.assertIn(f'{verb}: 0 of 1 scenarios the same', out)

    def check_plain(self, rc, out):
        self.assertEqual(rc, 0, out)
        self.assertIn('_det_idle: SAME ', out)
        self.assertNotIn('declared', out)

    def check_diff(self, rc, out):
        self.assertEqual(rc, 1, out)
        self.assertIn('_det_idle: DIFF ', out)
        self.assertNotIn('declared:', out)

    def test_next_against_retail_and_client_exact_both_ways(self):
        mine = self.stored('next-transitional', NEXT)
        for kind in ('retail', 'client-exact'):
            other = self.stored(kind, RETAIL)
            for run, client in ((mine, self.CLIENTS[kind]), (other, self.CLIENTS['next-transitional'])):
                self.check_declared(*self.verify(run, client), 'verify --exact --run')
            for a, b in ((mine, other), (other, mine)):
                self.check_declared(*self.compare(a, b), 'compare-runs')

    def test_a_session_against_a_stored_next_run(self):
        self.stored('next-transitional', NEXT)
        for kind in ('retail', 'client-exact'):
            rc, out = self.verify(self.session(kind, RETAIL), self.CLIENTS['next-transitional'])
            self.check_declared(rc, out, 'verify --exact --run')

    def test_next_against_itself(self):
        mine = self.stored('next-transitional', NEXT)
        stale = self.stored('next-transitional', RETAIL, client='next-transitional-33333333')
        self.check_plain(*self.verify(self.session('next-transitional', NEXT), self.CLIENTS['next-transitional']))
        self.check_diff(*self.verify(mine, 'next-transitional-33333333'))        # a build declares nothing to itself
        self.check_diff(*self.verify(stale, self.CLIENTS['next-transitional']))
        for a, b in ((mine, stale), (stale, mine)):
            self.check_diff(*self.compare(a, b))
        self.check_plain(*self.compare(mine, mine))

    def test_client_exact_against_retail_declares_nothing(self):
        exact = self.stored('client-exact', NEXT)
        retail = self.stored('retail', RETAIL)
        self.check_diff(*self.verify(exact, self.CLIENTS['retail']))
        self.check_diff(*self.verify(retail, self.CLIENTS['client-exact']))
        self.check_diff(*self.compare(exact, retail))
        self.check_diff(*self.compare(retail, exact))

    def test_a_stored_contract_json_is_what_the_stored_run_declares(self):
        entry = {'message': 'LOGIN', 'opcode': '0x0002', 'size': 137, 'field': 'Name', 'bytes': [68, 65],
                 'rule': 'zeroed_after_nul', 'against': ['retail'], 'reference': 'own record'}
        mine = self.stored('next-transitional', NEXT, contract={'deviations': [entry]})
        self.assertTrue(os.path.isfile(os.path.join(mine, 'contract.json')))
        self.stored('retail', RETAIL)
        rc, out = self.verify(mine, self.CLIENTS['retail'])
        self.assertEqual(rc, 0, out)
        self.assertIn('[contract.json: own record]', out)

    def test_a_refused_declaration_of_a_stored_run_is_reported(self):
        self.stored('next-transitional', NEXT, contract={'deviations': [{'message': 'LOGIN'}]})
        rc, out = self.verify(self.session('retail', RETAIL), self.CLIENTS['next-transitional'])
        self.assertEqual(rc, 1, out)
        self.assertEqual(out.count('stored run next-transitional-22222222/'), 1, out)
        self.assertIn('contract.json: entry 1 refused', out)

    def test_without_client_only_retail(self):
        self.stored('next-transitional', NEXT)
        for command in (('verify', '--exact'), ('verify',)):
            rc, out = self.verify(self.session('next-transitional', NEXT), command=command)
            self.assertEqual(rc, 1, out)
            self.assertIn('no stored retail baseline; give --client', out)
            self.assertNotIn(': SAME', out)

    def test_a_stored_next_run_without_client_is_compared_with_retail(self):
        mine = self.stored('next-transitional', NEXT)
        self.stored('next-transitional', NEXT)                      # a sibling it must not be compared with
        self.stored('retail', RETAIL)
        for command in (('verify', '--exact'), ('verify',)):
            rc, out = self.verify(mine, command=command)
            self.check_declared(rc, out, 'verify --exact --run')
            self.assertIn('[retail-249f8524/box-noshots/_det_idle, 1 runs]', out)
            self.assertNotIn('[next-transitional-', out)

    def test_stored_next_runs_without_client_and_no_retail_fail(self):
        first = self.stored('next-transitional', NEXT)
        second = self.stored('next-transitional', NEXT)
        for run in (first, second):
            for command in (('verify', '--exact'), ('verify',)):
                rc, out = self.verify(run, command=command)
                self.assertEqual(rc, 1, out)
                self.assertIn('no stored retail baseline; give --client', out)
                self.assertNotIn(': SAME', out)
        self.check_plain(*self.verify(first, self.CLIENTS['next-transitional']))     # named: its siblings

    def test_a_stored_retail_run_without_client_keeps_its_own(self):
        first = self.stored('retail', RETAIL)
        self.stored('retail', RETAIL)
        rc, out = self.verify(first)
        self.check_plain(rc, out)
        self.assertIn('the run itself left out', out)


if __name__ == '__main__':
    unittest.main()
