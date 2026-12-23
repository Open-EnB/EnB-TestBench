"""conv_variant.py: a variant of a recorded conversation (docs/test-server.md section 12)."""
import hashlib
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'testserver'))
import conv_variant as cv       # noqa: E402
import run as testserver        # noqa: E402


def flags_message(values):
    """A tree-form ManufacturingLab update of the 50 Visible flags only (all `updated`), built here by hand."""
    def block(children, count):
        bits = 2                                    # header: updated
        for slot in children:
            bits |= 1 << (4 + slot)
        return bits.to_bytes((4 + count + 7) // 8, 'little')

    data = b'\x01' + block([10], 21) + block([0, 1], 2)        # tree; the lab's PrimaryCategories; both primaries
    at = 0
    for _p in range(2):
        data += block([1], 2) + block(range(5), 5)             # the primary's Categories
        for _c in range(5):
            data += block([1], 3) + block(range(5), 5)         # the category's Subcategories
            for _s in range(5):
                data += block([2], 3) + bytes([values[at]])    # the subcategory's Visible
                at += 1
    return b'\x06\x00\x00\xc0' + struct.pack('<H', len(data)) + data


def conversation(payload):
    return ('conv 1\nsource test\nsession antprox#1 0\n'
            f'10 c>s 0x007e MANUFACTURE_ACTION 0000000600000000\n'
            f'20 s>c 0x001b AUX_DATA {payload.hex()}\n'
            f'30 s>c 0x001b AUX_DATA 0102\n')


def spec_for(payload, new='00000', old='11111', ms=20):
    return {'base': 'x', 'messages': [{'id': 'v', 'session': 'antprox#1', 'ms': ms, 'name': 'AUX_DATA',
                                       'opcode': 0x1B, 'sha256': hashlib.sha256(payload).hexdigest(),
                                       'visible': {(0, 2): (old, new)}}]}


class VariantTest(unittest.TestCase):
    def test_applied_to_its_bytes_only(self):
        payload = flags_message([1] * 50)
        out = cv.apply(conversation(payload), spec_for(payload, '10100'))
        before, after = conversation(payload).split('\n'), out.split('\n')
        self.assertEqual([i for i, (a, b) in enumerate(zip(before, after)) if a != b], [4])
        changed = bytes.fromhex(after[4].split()[4])
        self.assertEqual(len(changed), len(payload))
        fields = cv.lab_fields(changed)
        for p in range(2):
            for c in range(5):
                got = ''.join(str(fields[f'PrimaryCategories.{p}.Categories.{c}.Subcategories.{s}.Visible'][2][0])
                              for s in range(5))
                self.assertEqual(got, '10100' if (p, c) == (0, 2) else '11111', (p, c))
        self.assertEqual(sum(a != b for a, b in zip(payload, changed)), 3)

    def test_refused_on_other_bytes(self):
        payload = flags_message([1] * 50)
        other = flags_message([1] * 49 + [0])
        with self.assertRaisesRegex(cv.VariantError, '0 messages'):
            cv.apply(conversation(other), spec_for(payload))
        with self.assertRaisesRegex(cv.VariantError, '0 messages'):
            cv.apply(conversation(payload), spec_for(payload, ms=21))
        with self.assertRaisesRegex(cv.VariantError, 'not 0'):        # the recorded value is not the one said
            cv.apply(conversation(payload), spec_for(payload, old='00000'))
        twice = conversation(payload) + f'20 s>c 0x001b AUX_DATA {payload.hex()}\n'
        with self.assertRaisesRegex(cv.VariantError, '2 messages'):
            cv.apply(twice, spec_for(payload))
        with self.assertRaises(cv.VariantError):
            cv.lab_fields(payload + b'\x00')                          # not the stated size

    def test_absent_leaves_the_recording(self):
        self.assertIsNone(cv.variant_path('sb_manufacture'))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'plain.conv')
            with open(path, 'w') as f:
                f.write(conversation(b'\x01'))
            with mock.patch.object(testserver, 'CONV_DIR', d):
                self.assertEqual(testserver.conversation_file('plain'), path)

    def test_refusal_stops_the_run(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'sb_manufacture.conv'), 'w') as f:
                f.write(conversation(flags_message([1] * 50)))
            with mock.patch.object(testserver, 'CONV_DIR', d), \
                    mock.patch.object(testserver, 'VARIANT_DIR', os.path.join(d, 'variant')):
                with self.assertRaisesRegex(SystemExit, 'refused'):
                    testserver.conversation_file('sb_manufacture_visible')
            self.assertFalse(os.path.exists(os.path.join(d, 'variant')))

    def test_stored_recording(self):
        """The committed variant on the recording itself (the store's file, read-only), when it is here."""
        import machine
        base = os.path.join(machine.get('baselines') or '', 'inputs', 'conversations', 'sb_manufacture.conv')
        if not os.path.isfile(base):
            self.skipTest('no stored conversation (' + base + ')')
        spec = cv.load(cv.variant_path('sb_manufacture_visible'))
        with open(base, encoding='ascii') as f:
            text = f.read()
        out = cv.apply(text, spec).split('\n')
        changed = [(a.split(), b.split()) for a, b in zip(text.split('\n'), out) if a != b]
        self.assertEqual([a[0] for a, _ in changed], ['76671'])
        old, new = (bytes.fromhex(x[4]) for x in changed[0])
        offsets = [19 + 68 * p + 13 * c + 2 * s for p in range(2) for c in range(5) for s in range(5)]
        self.assertEqual([i for i, (a, b) in enumerate(zip(old, new)) if a != b],
                         [o for o in offsets if not new[o]])
        self.assertEqual(''.join(str(new[o]) for o in offsets),
                         '01010' '00000' '10100' '10000' '00000' + '0' * 25)


if __name__ == '__main__':
    unittest.main()
