"""Unit tests of pktmask.py (python -m unittest discover -s tools/harness -p "test_*.py")."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baseline  # noqa: E402
import pktmask  # noqa: E402

# the sector LOGIN of 2026-12-16's final-gate runs (.work/detrun/final-gate, session 1): two retail runs and ours
_LOGIN = ('0000000000000000000000000000000040032fc90000042e00000000000000000000000000000000000000004d595f417661'
          '7461725f5469636b657400000000834f000000fbbc001900000008fbbc0017607e0008fbbc0008fbbc002408b700{pointers}'
          '54ec564030332f31362f30342031323a30303a3230008200{byte128}be000000000000')
RETAIL_1 = _LOGIN.format(pointers='2882751528827515', byte128='b896')
RETAIL_2 = _LOGIN.format(pointers='0087750900877509', byte128='b896')
OURS = _LOGIN.format(pointers='60f7621560f76215', byte128='6096')


def login(payload):
    return f'received Sector connection #1 LOGIN 0x0002, {len(payload) // 2} bytes on channel 1 | {payload}'


def create(first=b'Benchmade', first_tail=b'', last_tail=b'', account=b'tester', tail=b''):
    """A GLOBAL_CREATE_CHARACTER of 539 bytes: the account name at 12, first_name at 77, last_name at 97, the
    padding behind the ship from 512 (TAIL written at 528)."""
    p = bytearray(539)
    p[12:12 + len(account)] = account
    p[77:77 + len(first)] = first
    p[77 + len(first) + 1:77 + len(first) + 1 + len(first_tail)] = first_tail
    p[98:98 + len(last_tail)] = last_tail
    p[528:528 + len(tail)] = tail
    return f'received global#1 GLOBAL_CREATE_CHARACTER (0x0072) 539 bytes | {p.hex()}'


def avatar_list(slot, first_tail=b'', sector=b'Sector'):
    p = bytearray(1958)
    at = slot * 374
    p[at + 52:at + 52 + len(sector)] = sector
    p[at + 133:at + 133 + 9] = b'Benchmade'
    p[at + 143:at + 143 + len(first_tail)] = first_tail
    return f'sent global#1 GLOBAL_AVATAR_LIST (0x0070) 1958 bytes (slots) | {p.hex()}'


def diff(a, b):
    """compare-runs' verdict on two packet lists: the first difference under the masks, None when equal."""
    ma, mb, _ = pktmask.mask_packets(a, b)
    return baseline.packet_exact_diff(ma, mb)


def masked_at(item):
    return pktmask.apply(item)[2]


class Login(unittest.TestCase):
    def test_retail_against_retail(self):
        self.assertIsNotNone(baseline.packet_exact_diff([login(RETAIL_1)], [login(RETAIL_2)]))
        self.assertIsNone(diff([login(RETAIL_1)], [login(RETAIL_2)]))
        self.assertEqual(masked_at(login(RETAIL_1)), list(range(96, 104)))

    def test_ours_byte_128_still_shows(self):
        self.assertEqual(diff([login(RETAIL_1)], [login(OURS)]),
                         'packets 1 vs 1: message 0: received Sector connection #1 LOGIN 0x0002, 137 bytes on '
                         'channel 1: bytes 128')

    def test_the_bytes_after_the_unset_name_are_compared(self):
        for at in (69, 95, 104, 123, 128, 132, 136):
            other = bytearray.fromhex(RETAIL_1)
            other[at] ^= 0xFF
            self.assertIn(f': bytes {at}', diff([login(RETAIL_1)], [login(other.hex())]), at)

    def test_no_pointer_pair_no_mask(self):
        other = bytearray.fromhex(RETAIL_1)
        other[100] ^= 1
        self.assertEqual(masked_at(login(other.hex())), [])
        self.assertIn('bytes 96-103', diff([login(RETAIL_1)], [login(other.hex())]))

    def test_a_set_name_is_compared(self):
        named = bytearray.fromhex(RETAIL_1)
        named[68] = ord('x')
        self.assertEqual(masked_at(login(named.hex())), [])

    def test_wire_size_and_message(self):
        self.assertEqual(masked_at(login(RETAIL_1 + '00')), [])
        self.assertEqual(masked_at(login(RETAIL_1).replace('LOGIN 0x0002', 'GLOBAL_LOGIN 0x0076')), [])
        self.assertEqual(masked_at(login(RETAIL_1).replace('received', 'sent', 1)), [])
        self.assertEqual(masked_at('sent sector#1 CLIENT_SET_TIME (0x0034) 12 bytes (the client\'s LOGIN time) | '
                                   + '00' * 12), [])
        self.assertEqual(masked_at('received Sector connection #1 LOGIN 0x0002, 137 bytes'), [])


class CreateCharacter(unittest.TestCase):
    def test_leftovers_after_the_names(self):
        a = create(first_tail=bytes.fromhex('0415 00000000 34208409'), last_tail=b'\x5e\0\0\x88')
        b = create(first_tail=bytes.fromhex('0315 00000000 3c776809'), last_tail=b'\x11\x22')
        self.assertIsNotNone(baseline.packet_exact_diff([a], [b]))
        self.assertIsNone(diff([a], [b]))
        self.assertEqual(masked_at(a), list(range(87, 97)) + list(range(98, 117)))

    def test_the_name_and_its_nul_are_compared(self):
        self.assertIn('bytes 77', diff([create()], [create(first=b'Cenchmade')]))
        self.assertIsNotNone(diff([create()], [create(first=b'Benchmad')]))
        self.assertIsNotNone(diff([create()], [create(first=b'Benchmades')]))

    def test_ours_padding_528_538_still_shows(self):      # ours' bytes of 2026-12-16 (det/gate, run O/c1)
        ours = create(tail=bytes.fromhex('04000000 d058e600 8c0006'))
        text = diff([create()], [ours])
        self.assertIsNotNone(text)
        self.assertIn(': bytes 528, 532-534, 536, 538', text)

    def test_the_account_name_is_compared(self):
        other = create(account=b'tester\0x')
        self.assertIn('bytes 19', diff([create()], [other]))

    def test_a_name_that_fills_its_field(self):
        self.assertIsNotNone(diff([create(first=b'A' * 20)], [create(first=b'A' * 19 + b'B')]))


class AvatarList(unittest.TestCase):
    def test_the_echo_of_every_slot(self):
        for slot in range(5):
            a, b = avatar_list(slot, b'\x04\x15'), avatar_list(slot, b'\x77')
            self.assertIsNone(diff([a], [b]), slot)

    def test_other_fields_are_compared(self):
        self.assertIsNotNone(diff([avatar_list(2)], [avatar_list(2, sector=b'Sectro')]))


class Report(unittest.TestCase):
    def test_counts_per_message(self):
        _, _, report = pktmask.mask_packets([login(RETAIL_1), login(RETAIL_1)], [login(RETAIL_2), login(RETAIL_1)])
        self.assertEqual(report, {'LOGIN': [16, 2, 6]})
        self.assertEqual(pktmask.report_text(report), 'masked: LOGIN 16 bytes of 2 messages (6 differed)')
        total = {}
        pktmask.add(total, report)
        pktmask.add(total, report)
        self.assertEqual(total, {'LOGIN': [32, 4, 12]})

    def test_nothing_masked(self):
        a = ['received LOGIN 137', 'sent START 4']
        self.assertEqual(pktmask.mask_packets(a, a), (a, a, {}))
        self.assertEqual(pktmask.report_text({}), '')


class Table(unittest.TestCase):
    def test_every_mask_lies_in_its_message(self):
        for m in pktmask.MASKS:
            self.assertLessEqual(m.offset + m.length, m.size, m.field)
            self.assertIn(m.rule, ('after_nul', 'pointer_pair'), m.field)
            self.assertNotIn(128, range(m.offset, m.offset + m.length) if m.message == 'LOGIN' else ())


if __name__ == '__main__':
    unittest.main()
