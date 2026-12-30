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
sys.path.insert(0, os.path.join(HERE, 'harness'))
import conv_variant as cv       # noqa: E402
import e2e                      # noqa: E402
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


class DecalTest(unittest.TestCase):
    PAYLOAD = struct.pack('<iH', 0x40000007, 2) + b''.join(struct.pack('<ii4f', s, -1, 0, 1, 1, 1) for s in (1, 2))

    def test_only_the_named_index_changes(self):
        out = cv.patch_decals(self.PAYLOAD, {1: (-1, 1000)})
        want = struct.pack('<iH', 0x40000007, 2) + struct.pack('<ii4f', 1, -1, 0, 1, 1, 1) + struct.pack('<ii4f', 2, 1000, 0, 1, 1, 1)
        self.assertEqual(out, want)

    def test_refused(self):
        for payload, decals, why in ((self.PAYLOAD, {0: (5, 1000)}, 'is -1, not 5'), (self.PAYLOAD, {2: (-1, 1)}, 'has 2 entries'),
                                     (self.PAYLOAD[:-1], {0: (-1, 1)}, 'stated 2'), (b'', {0: (-1, 1)}, 'stated 0'),
                                     (struct.pack('<iH', 7, 0), {0: (-1, 1)}, 'stated 0')):
            with self.assertRaisesRegex(cv.VariantError, why):
                cv.patch_decals(payload, decals)

    def test_file(self):
        head = ('[Variant]\nBase=b\n[Message.d]\nSession=antprox#1\nMs=20\nName=DECAL\nSha256='
                + hashlib.sha256(self.PAYLOAD).hexdigest() + '\n')
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'v.variant')

            def load(text):
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(head + text)
                return cv.load(path)
            spec = load('Opcode=0x0010\nDecal.0=-1 > 1000\n')
            line = f'20 s>c 0x0010 DECAL {self.PAYLOAD.hex()}'
            out = cv.apply(f'session antprox#1 0\n{line}\n', spec).split('\n')[1]
            self.assertEqual(bytes.fromhex(out.split()[4]), cv.patch_decals(self.PAYLOAD, {0: (-1, 1000)}))
            for text, why in (('Opcode=0x001b\nDecal.0=-1 > 1000\n', 'only of a DECAL'), ('Opcode=0x0010\n', 'changes nothing'),
                              ('Opcode=0x0010\nDecal.0=-1 > -1\n', 'two different'), ('Opcode=0x0010\nDecal.00=-1 > 5\n', 'unknown key'),
                              ('Opcode=0x0010\nDecal.0=-1 > x\n', 'two different'),
                              ('Opcode=0x0010\nDecal.0=-1 > 5\nVisible.0.0=11111 > 00000\n', 'in one message')):
                with self.assertRaisesRegex(cv.VariantError, why):
                    load(text)


class JobReplyTest(unittest.TestCase):
    """Reply (a JOB_ACCEPT_REPLY with the two fields Net-7 leaves out) and Instead (an AUX_DATA replaced or not sent)."""
    TEXT = ('conv 1\nsource test\nsession antprox#1 0\n'
            '20 s>c 0x0096 JOB_ACCEPT_REPLY a2bb0d00\n'
            '20 s>c 0x001b AUX_DATA 0102\n'
            '20 s>c 0x001b AUX_DATA 0304\n'
            '30 s>c 0x0096 JOB_ACCEPT_REPLY -\n')

    @staticmethod
    def section(ident, name, opcode, payload, key):
        return (f'[Message.{ident}]\nSession=antprox#1\nMs=20\nName={name}\nOpcode={opcode}\n'
                f'Sha256={hashlib.sha256(bytes.fromhex(payload)).hexdigest()}\n{key}\n')

    def load(self, *sections):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'x.variant')
            with open(path, 'w') as f:
                f.write('[Variant]\nBase=plain\n' + ''.join(sections))
            return cv.load(path)

    def reply(self, key):
        return self.section('r', 'JOB_ACCEPT_REPLY', '0x0096', 'a2bb0d00', key)

    def aux(self, payload, key):
        return self.section('m' + payload, 'AUX_DATA', '0x001b', payload, key)

    def test_reply_and_messages_left_out(self):
        out = cv.apply(self.TEXT, self.load(self.reply('Reply=- > 3 45'), self.aux('0102', 'Instead=-'), self.aux('0304', 'Instead=-')))
        self.assertEqual(out, 'conv 1\nsource test\nsession antprox#1 0\n'
                              '20 s>c 0x0096 JOB_ACCEPT_REPLY a2bb0d00' '03000000' '2d000000\n'
                              '30 s>c 0x0096 JOB_ACCEPT_REPLY -\n')

    def test_a_chat_line_in_place_of_a_message(self):
        out = cv.apply(self.TEXT, self.load(self.aux('0102', 'Instead=MESSAGE_STRING 17 Job unavailable.')))
        line = '20 s>c 0x001d MESSAGE_STRING 1100' '11' + b'Job unavailable.\0'.hex()
        self.assertEqual(out, self.TEXT.replace('20 s>c 0x001b AUX_DATA 0102', line))

    def test_empty_reply_and_job_delete(self):
        out = cv.apply(self.TEXT, self.load(self.reply('Reply=empty'), self.aux('0304', 'Then=JOB_DELETE 900002')))
        self.assertEqual(out, self.TEXT.replace('JOB_ACCEPT_REPLY a2bb0d00', 'JOB_ACCEPT_REPLY -').replace(
            'AUX_DATA 0304', 'AUX_DATA 0304\n20 s>c 0x0095 JOB_DELETE a2bb0d00'))
        for section in (self.reply('Then=JOB_DELETE 900002'), self.aux('0102', 'Then=JOB_DELETE'), self.aux('0102', 'Then=JOB_DELETE -1'),
                        self.aux('0102', 'Then=JOB_DELETE 5\nInstead=-')):
            with self.assertRaises(cv.VariantError, msg=section):
                self.load(section)

    def test_refused(self):
        for text in ('- > 3', '- > 3 45 6', '0 > 3 45', '3 45', '- > x 45', ''):
            with self.assertRaises(cv.VariantError, msg=text):
                self.load(self.reply('Reply=' + text))
        for text in ('MESSAGE_STRING 17', 'MESSAGE_STRING 256 x', 'MESSAGE_STRING 17 \u00e9', 'DECAL 1 x', '', 'MESSAGE_STRING 17 ' + 'x' * 201):
            with self.assertRaises(cv.VariantError, msg=text):
                self.load(self.aux('0102', 'Instead=' + text))
        for section in (self.aux('0102', 'Reply=- > 0 0'), self.reply('Instead=-'), self.aux('0102', 'Instead=-\nVisible.0.2=11111 > 00000')):
            with self.assertRaises(cv.VariantError, msg=section):
                self.load(section)

    def test_only_a_reply_without_the_fields(self):
        for payload in (b'', b'\1\0\0\0' * 3):
            with self.assertRaisesRegex(cv.VariantError, 'not of a JobID alone'):
                cv.patch_reply(payload, (0, 0))

    def test_committed_ones_on_the_recording(self):
        import machine
        base = os.path.join(machine.get('baselines') or '', 'inputs', 'conversations', 'sb_jobs_fixed.conv')
        if not os.path.isfile(base):
            self.skipTest('no stored conversation (' + base + ')')
        with open(base, encoding='ascii') as f:
            text = f.read()
        recorded = text.split('\n')
        at = next(i for i, line in enumerate(recorded) if ' JOB_ACCEPT_REPLY a2bb0d00' in line)
        reply, mission, rest = recorded[at], recorded[at + 1:at + 3], recorded[at + 3:]
        want = {'4_refused': [reply, '116283 s>c 0x001d MESSAGE_STRING ' + cv.chat_line(17, 'Job unavailable.').hex()],
                '0': [reply + '00000000' '00000000'] + mission, '1': [reply + '01000000' '00000000'],
                'empty': [reply.replace('a2bb0d00', '-')] + mission,
                '4_delete': [reply] + mission + ['116283 s>c 0x0095 JOB_DELETE a2bb0d00'],
                '2': [reply + '02000000' '00000000'], '3': [reply + '03000000' '2d000000']}
        for name, lines in want.items():
            out = cv.apply(text, cv.load(cv.variant_path('sb_jobs_reply_' + name))).split('\n')
            self.assertEqual(out[:at], recorded[:at], name)
            self.assertEqual(out[at:at + len(lines)], lines, name)
            self.assertEqual(out[at + len(lines):], rest, name)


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
                with mock.patch.object(testserver, 'MadeOnce') as lock, self.assertRaisesRegex(SystemExit, 'refused'):
                    testserver.conversation_file('sb_manufacture_visible')
                lock.assert_called_once_with('variant')
            self.assertFalse(os.path.exists(os.path.join(d, 'variant')))

    def test_two_sections_of_one_message_are_refused(self):
        payload = flags_message([1] * 50)
        spec = spec_for(payload)
        spec['messages'].append(dict(spec['messages'][0], id='w', visible={(0, 3): ('11111', '00000')}))
        with self.assertRaisesRegex(cv.VariantError, 'already changes'):
            cv.apply(conversation(payload), spec)

    def test_malformed_files(self):
        message = ('[Message.v]\nSession=antprox#1\nMs=20\nName=AUX_DATA\nOpcode=0x001b\nSha256=00\n'
                   'Visible.0.0=11111 > 00000\n')
        good = '[Variant]\nBase=plain\n' + message
        bad = {'no header': 'Base=plain\n', 'no [Variant]': message,
               'section twice': good + message, 'key twice': good + 'Ms=20\n',
               'bad encoding': b'\xff\xfe[Variant]\n', 'default': '[DEFAULT]\nX=1\n' + good,
               'key of [Variant]': good.replace('Base=plain\n', 'Base=plain\nBsae=x\n'),
               'key of a message': good + 'Lenght=1\n', 'alias': good + 'Visible.00.0=11111 > 11111\n',
               'no such category': good + 'Visible.0.5=11111 > 00000\n',
               'itself': good.replace('Base=plain', 'Base=bad'), 'a variant': good.replace('Base=plain', 'Base=other'),
               'a committed variant': good.replace('Base=plain', 'Base=sb_manufacture_visible'),
               'a path': good.replace('Base=plain', 'Base=../bad')}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'bad.variant')
            with open(os.path.join(d, 'other.variant'), 'w') as f:
                f.write(good.replace('Base=plain', 'Base=bad'))
            with open(path, 'w') as f:
                f.write(good)
            self.assertEqual(cv.load(path)['base'], 'plain')
            for what, text in bad.items():
                with self.subTest(what):
                    with open(path, 'wb') as f:
                        f.write(text if isinstance(text, bytes) else text.encode())
                    with self.assertRaises(cv.VariantError):
                        cv.load(path)

    def test_byte_places_by_hand(self):
        """The layout written out byte by byte, not by flags_message or the decoder: GameID, size 142, tree; the lab's
        block (PrimaryCategories), both primaries, then per primary its Categories block and five categories, each
        with its Subcategories block and five (block, Visible) pairs."""
        category = '22 f201 4201 4201 4201 4201 4201 '
        primary = '22 f201 ' + category * 5
        payload = bytes.fromhex('44332211 8e00 01 02400000 32 ' + primary * 2)
        places = [19, 21, 23, 25, 27, 32, 34, 36, 38, 40, 45, 47, 49, 51, 53, 58, 60, 62, 64, 66, 71, 73, 75, 77, 79,
                  87, 89, 91, 93, 95, 100, 102, 104, 106, 108, 113, 115, 117, 119, 121, 126, 128, 130, 132, 134,
                  139, 141, 143, 145, 147]
        fields = cv.lab_fields(payload)
        self.assertEqual([offset for offset, _kind, _bytes in fields.values()], places)
        out = cv.patch_payload(payload, {(0, 2): ('11111', '10100'), (1, 4): ('11111', '01111')})
        self.assertEqual([i for i, (a, b) in enumerate(zip(payload, out)) if a != b], [47, 51, 53, 139])

    def test_named_only_is_one_scenario(self):
        files = [n + '.scn' for n in ('sb_manufacture_visible', 'sb_manufacture_visible_x', 'sb_talk', 'ts_auth_x', 'sb_jobs_reply_0')]
        with mock.patch.object(e2e.os, 'listdir', return_value=files):
            self.assertEqual(sorted(e2e.scenario_names(True)), ['sb_manufacture_visible_x', 'sb_talk'])
            self.assertEqual(e2e.scenario_names(False), [])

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
