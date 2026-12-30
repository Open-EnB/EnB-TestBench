"""A variant of a recorded conversation: named fields of named messages changed when the conversation is loaded
(docs/test-server.md section 12, 'Variants of a recording'). The recording is not stored twice: a variant is
scenarios/NAME.variant, and `--testserver live/NAME` builds its conversation from the base recording.

    [Variant]
    Base=sb_manufacture                 the recorded conversation the variant is made from
    [Message.ID]                        one server message of it
    Session=antprox#1                   its `session` line
    Ms=76671                            its time
    Name=AUX_DATA
    Opcode=0x001b
    Sha256=...                          of its payload bytes: any other payload is refused
    Visible.P.C=11111 > 10100           PrimaryCategories.P.Categories.C.Subcategories.0-4.Visible, recorded > new
    Decal.K=-1 > 1000                   (a DECAL message, 0x0010) its K-th entry's decal index, recorded > new
    Reply=- > 3 45                      (a JOB_ACCEPT_REPLY, 0x0096, of a JobID alone) the two fields the recorded one
                                        lacks: AcceptStatus and SecondsRemaining
    Reply=empty                         (the same) no JobID either: 0 bytes
    Then=JOB_DELETE 900002              (an AUX_DATA) the message, and after it a JOB_DELETE (0x0095) of that JobID
    Instead=-                           (an AUX_DATA) the message is not sent
    Instead=MESSAGE_STRING 17 TEXT      (an AUX_DATA) a chat line of that colour is sent in its place

A message is changed by one kind of key. Of AUX_DATA only the character's ManufacturingLab is decoded (the tree form).
Visible and Decal change the values of those fields, so the message keeps its length; Reply makes it 8 bytes longer or empty.
Anything unexpected raises VariantError and no file is made.
"""
import configparser
import hashlib
import os
import re
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
SCENARIOS = os.path.join(HERE, 'scenarios')


class VariantError(Exception):
    pass


def variant_path(name):
    """scenarios/NAME.variant, or None when NAME is a recording of its own."""
    path = os.path.join(SCENARIOS, name + '.variant')
    return path if os.path.isfile(path) else None


# ---------------------------------------------------------------- the ManufacturingLab aux tree
# EnB-Next's schema (src/protocol/auxdata_schemas.cpp, aux_manufacturing_lab_schema; the client's
# shared/auxdata/aux_manu.h): field names in wire order, a list for a container, a kind for a value.

def _numbered(count, fields):
    return [(str(i), fields) for i in range(count)]


_ITEM = [('ItemTemplateID', 'i32'), ('StackCount', 'i32'), ('Price', 'money'), ('AveCost', 'f32'),
         ('Structure', 'f32'), ('Quality', 'f32'), ('InstanceInfo', 'string'),
         ('InstanceActivatedEffectInfo', 'string'), ('InstanceEquipEffectInfo', 'string'), ('BuilderName', 'string')]
_SUBCATEGORY = [('Name', 'string'), ('ID', 'i32'), ('Visible', 'bool')]
_CATEGORY = [('Name', 'string'), ('Subcategories', _numbered(5, _SUBCATEGORY)), ('ID', 'i32')]
_PRIMARY = [('Name', 'string'), ('Categories', _numbered(5, _CATEGORY))]
_FORMULA = [('ItemName', 'string'), ('ItemID', 'i32'), ('TechLevel', 'i32')]
LAB = [('Name', 'string'), ('Mode', 'i32'), ('Validity', 'i32'), ('FailureMessage', 'string'), ('Difficulty', 'i32'),
       ('ManufactureTarget', _numbered(2, _ITEM)), ('ManufactureComponents', _numbered(6, _ITEM)),
       ('ManufactureOverride', _numbered(1, _ITEM)), ('NegotiatedCost', 'money'), ('BaseCost', 'money'),
       ('PrimaryCategories', _numbered(2, _PRIMARY)), ('KnownFormula', _numbered(500, _FORMULA)),
       ('PreviousAttempts', _numbered(15, _FORMULA)), ('CurrentItemCategory', 'i32'), ('SuccessProbability', 'f32'),
       ('CriticalSuccessProbability', 'f32'), ('ExpectedQuality', 'f32'), ('MinimumQuality', 'f32'),
       ('MaximumQuality', 'f32'), ('AdditionalIterations', 'u32'), ('TechLevelFilterBitfield', 'u32')]
_SIZE = {'bool': 1, 'i32': 4, 'u32': 4, 'f32': 4, 'money': 8}


def lab_fields(payload):
    """{'PrimaryCategories.0.Categories.0.Subcategories.0.Visible': (offset in payload, kind, bytes)} of every value
    an AUX_DATA payload of the ManufacturingLab carries (not the fields it only marks as defaulted or cleared)."""
    out = {}
    at = 0

    def take(n):
        nonlocal at
        if at + n > len(payload):
            raise VariantError(f'aux data: {n} bytes wanted at {at}, {len(payload)} there are')
        at += n
        return payload[at - n:at]

    def value(path, kind):
        start = at
        if kind == 'string':
            take(struct.unpack('<H', take(2))[0])
        else:
            take(_SIZE[kind])
        out[path] = (start, kind, payload[start:at])

    def whole(prefix, fields):
        for name, kind in fields:
            if isinstance(kind, list):
                whole(prefix + name + '.', kind)
            else:
                value(prefix + name, kind)

    def block(prefix, fields):
        if at >= len(payload):
            raise VariantError('aux data: a block is missing')
        head, n = payload[at], len(fields)
        states = [bool(head & bit) for bit in (2, 4, 8)]        # updated, defaulted, cleared
        if head & 1:                                            # one state for everything below
            take(1)
            if states[0]:
                whole(prefix, fields)
            return
        masks = take((4 + n * sum(states) + 7) // 8)
        for slot, (name, kind) in enumerate(fields):
            first, mine = 4, []
            for present in states:
                bit = first + slot
                mine.append(present and bool(masks[bit // 8] >> (bit % 8) & 1))
                first += n if present else 0
            if not any(mine):
                continue
            if isinstance(kind, list):
                block(prefix + name + '.', kind)
            elif mine[0]:
                value(prefix + name, kind)

    take(4)                                                     # the object's GameID
    size = struct.unpack('<H', take(2))[0]
    if size != len(payload) - at or take(1) == b'\0':
        raise VariantError('aux data: not a tree-form update of its stated size')
    block('', LAB)
    if at != len(payload):
        raise VariantError(f'aux data: {len(payload) - at} bytes left over: not a ManufacturingLab update')
    return out


# ---------------------------------------------------------------- DECAL (0x0010)

DECAL = 0x0010
_DECAL_ENTRY = 24       # slot i32, decal index i32, four floats; after GameID i32 and count u16


def patch_decals(payload, decals, where='message'):
    """payload with those entries' decal index changed; every one must be there with its recorded value."""
    count = struct.unpack_from('<H', payload, 4)[0] if len(payload) >= 6 else 0
    if len(payload) != 6 + count * _DECAL_ENTRY or not count:
        raise VariantError(f'{where}: not a DECAL message of its stated {count} entries')
    out = bytearray(payload)
    for k, (old, new) in decals.items():
        if k >= count:
            raise VariantError(f'{where}: Decal.{k}: the message has {count} entries')
        offset = 6 + k * _DECAL_ENTRY + 4
        got = struct.unpack_from('<i', payload, offset)[0]
        if got != old:
            raise VariantError(f'{where}: Decal.{k} is {got}, not {old}')
        struct.pack_into('<i', out, offset, new)
    return bytes(out)


# ---------------------------------------------------------------- JOB_ACCEPT_REPLY (0x0096) and a message replaced

JOB_ACCEPT_REPLY = 0x0096
JOB_DELETE = 0x0095
AUX_DATA = 0x001B
MESSAGE_STRING = 0x001D
MAX_TEXT = 200          # of a chat line, bytes without the closing 0


def patch_reply(payload, reply, where='message'):
    """A reply of JobID alone (4 bytes, what Net-7 sends) with (AcceptStatus, SecondsRemaining) after it: 12 bytes,
    what the client's constructor reads (0x896F60). 'empty': no bytes at all."""
    if len(payload) != 4:
        raise VariantError(f'{where}: a reply of {len(payload)} bytes, not of a JobID alone (4)')
    return b'' if reply == 'empty' else payload + struct.pack('<ii', *reply)


def chat_line(colour, text):
    """MESSAGE_STRING's payload as Net-7 sends it: length with the closing 0 (u16), colour, text, 0."""
    data = text.encode('ascii') + b'\0'
    return struct.pack('<HB', len(data), colour) + data


def _instead(text):
    """'-' -> '-'; 'MESSAGE_STRING COLOUR TEXT' -> (COLOUR, TEXT); else None."""
    if text == '-':
        return text
    m = re.fullmatch(r'MESSAGE_STRING ([0-9]{1,3}) ([ -~]{1,%d})' % MAX_TEXT, text)
    return (int(m[1]), m[2]) if m and int(m[1]) < 256 else None


# ---------------------------------------------------------------- the variant

def load(path):
    """{'base': NAME, 'messages': [{'id', 'session', 'ms', 'name', 'opcode', 'sha256', 'visible': {(p, c):
    (recorded, new)}, 'decal': {k: (recorded, new)}, 'reply': (status, seconds), 'empty' or None, 'instead': '-', (colour,
    text) or None, 'then': JobID or None}]}. A malformed file is a VariantError. Base is a recording, never a variant (no chains, so no
    cycle)."""
    ini = configparser.ConfigParser(comment_prefixes=(';', '#'), interpolation=None)
    ini.optionxform = str
    messages = []
    try:
        with open(path, encoding='utf-8') as f:
            ini.read_file(f)
        if ini.defaults():
            raise VariantError(f'{path}: [DEFAULT]: not a section of a variant')
        base = ini.get('Variant', 'Base')
        unknown = sorted(set(ini.options('Variant')) - {'Base'})
        if unknown:
            raise VariantError(f'{path}: [Variant]: unknown key {unknown[0]}')
        if not re.fullmatch(r'[A-Za-z0-9_-]+', base):
            raise VariantError(f'{path}: Base={base}: not a recording\'s name')
        own = os.path.splitext(os.path.basename(path))[0]
        if base == own or variant_path(base) or os.path.isfile(os.path.join(os.path.dirname(path), base + '.variant')):
            raise VariantError(f'{path}: Base={base}: a variant is made from a recording, not from a variant')
        for section in ini.sections():
            if section == 'Variant':
                continue
            if not section.startswith('Message.'):
                raise VariantError(f'{path}: [{section}]: not a section of a variant')
            keys = dict(ini.items(section))
            m = {'id': section[len('Message.'):], 'session': keys.pop('Session'), 'ms': int(keys.pop('Ms')),
                 'name': keys.pop('Name'), 'opcode': int(keys.pop('Opcode'), 16), 'sha256': keys.pop('Sha256').lower(),
                 'visible': {}, 'decal': {}, 'reply': None, 'instead': None, 'then': None}
            for key, text in keys.items():
                if key == 'Reply':
                    new = re.fullmatch(r'- > (-?[0-9]{1,9}) (-?[0-9]{1,9})', text)
                    if m['opcode'] != JOB_ACCEPT_REPLY or not (new or text == 'empty'):
                        raise VariantError(f'{path}: [{section}]: {key}={text}: Reply=- > STATUS SECONDS or empty, only '
                                           'of a JOB_ACCEPT_REPLY (0x0096)')
                    m['reply'] = (int(new[1]), int(new[2])) if new else text
                    continue
                if key == 'Then':
                    job = re.fullmatch(r'JOB_DELETE ([1-9][0-9]{0,8})', text)
                    if m['opcode'] != AUX_DATA or not job:
                        raise VariantError(f'{path}: [{section}]: {key}={text}: Then=JOB_DELETE JOBID, only of an '
                                           'AUX_DATA (0x001b)')
                    m['then'] = int(job[1])
                    continue
                if key == 'Instead':
                    m['instead'] = _instead(text)
                    if m['opcode'] != AUX_DATA or m['instead'] is None:
                        raise VariantError(f'{path}: [{section}]: {key}={text}: Instead=- or MESSAGE_STRING COLOUR '
                                           'TEXT, only of an AUX_DATA (0x001b)')
                    continue
                entry = re.fullmatch(r'Decal\.(0|[1-9][0-9]?)', key)
                if entry:
                    if m['opcode'] != DECAL:
                        raise VariantError(f'{path}: [{section}]: {key}: only of a DECAL message (0x0010)')
                    was, now = (s.strip() for s in text.split('>'))
                    if any(not re.fullmatch(r'-?[0-9]{1,9}', s) for s in (was, now)) or int(was) == int(now):
                        raise VariantError(f'{path}: {key}={text}: Decal.K=RECORDED > NEW, two different numbers')
                    m['decal'][int(entry[1])] = (int(was), int(now))
                    continue
                # one spelling a category, so that no two keys name the same one
                which = re.fullmatch(r'Visible\.([01])\.([0-4])', key)
                if not which:
                    raise VariantError(f'{path}: [{section}]: unknown key {key}')
                old, new = (s.strip() for s in text.split('>'))
                if any(len(s) != 5 or set(s) - {'0', '1'} for s in (old, new)):
                    raise VariantError(f'{path}: {key}={text}: Visible.P.C=RECORDED > NEW, five 0 / 1 each')
                m['visible'][int(which[1]), int(which[2])] = (old, new)
            kinds = [k for k in ('visible', 'decal', 'reply', 'instead', 'then') if m[k]]
            if len(kinds) > 1:
                raise VariantError(f'{path}: [{section}]: {" and ".join(k.capitalize() for k in kinds)} keys in one message')
            if not kinds:
                raise VariantError(f'{path}: [{section}] changes nothing')
            messages.append(m)
    except (configparser.Error, KeyError, ValueError) as e:     # ValueError: a bad encoding too
        raise VariantError(f'{path}: {e!r}') from None
    if not messages:
        raise VariantError(f'{path}: no [Message.ID] section')
    return {'base': base, 'messages': messages}


def patch_payload(payload, visible, where='message'):
    """payload with those Visible values changed; every one must be in it with its recorded value."""
    fields = lab_fields(payload)
    out = bytearray(payload)
    for (p, c), (old, new) in visible.items():
        for s in range(5):
            path = f'PrimaryCategories.{p}.Categories.{c}.Subcategories.{s}.Visible'
            if path not in fields:
                raise VariantError(f'{where}: {path}: not in this message')
            offset = fields[path][0]
            if out[offset] != int(old[s]):
                raise VariantError(f'{where}: {path} (byte {offset}) is {out[offset]:#04x}, not {old[s]}')
            out[offset] = int(new[s])
    return bytes(out)


def apply(text, spec, where='conversation'):
    """The conversation file's text with the variant's messages changed. Each must match exactly one line, by
    session, time, direction (s>c), opcode, name and the payload's SHA-256."""
    lines = text.split('\n')
    session = None
    found = {m['id']: [] for m in spec['messages']}
    for i, line in enumerate(lines):
        part = line.split()
        if part[:1] == ['session']:
            session = part[1]
        if len(part) != 5 or part[1] != 's>c':
            continue
        for m in spec['messages']:
            if (session, part[0], part[2].lower(), part[3]) != (
                    m['session'], str(m['ms']), '0x%04x' % m['opcode'], m['name']):
                continue
            payload = bytes.fromhex(part[4]) if part[4] != '-' else b''
            if hashlib.sha256(payload).hexdigest() == m['sha256']:
                found[m['id']].append((i, part, payload))
    changed = {}
    for m in spec['messages']:
        hits = found[m['id']]
        label = f'{where}: [Message.{m["id"]}] ({m["session"]} {m["ms"]} ms {m["name"]})'
        if len(hits) != 1:
            raise VariantError(f'{label}: {len(hits)} messages of the recording match it (wanted 1): '
                               'not the recording this variant was written for')
        i, part, payload = hits[0]
        if i in changed:        # the second section would be applied to the recorded bytes, over the first's
            raise VariantError(f'{label}: [Message.{changed[i]}] already changes this message')
        changed[i] = m['id']
        if m.get('instead'):
            lines[i] = None if m['instead'] == '-' else ' '.join(
                part[:2] + ['0x%04x' % MESSAGE_STRING, 'MESSAGE_STRING', chat_line(*m['instead']).hex()])
            continue
        if m.get('then'):
            lines[i] += '\n' + ' '.join(part[:2] + ['0x%04x' % JOB_DELETE, 'JOB_DELETE', struct.pack('<i', m['then']).hex()])
            continue
        if m.get('reply'):
            new = patch_reply(payload, m['reply'], label)
        elif m.get('decal'):
            new = patch_decals(payload, m['decal'], label)
        else:
            new = patch_payload(payload, m['visible'], label)
        lines[i] = ' '.join(part[:4] + [new.hex() or '-'])
    return '\n'.join(line for line in lines if line is not None)


def build(path, base_file, out):
    """out: the variant's conversation, made from base_file (written only when it differs)."""
    spec = load(path)
    try:
        with open(base_file, encoding='ascii', newline='') as f:
            text = apply(f.read().replace('\r\n', '\n'), spec, base_file)
    except ValueError as e:     # not ASCII, or a payload that is not hex
        raise VariantError(f'{base_file}: {e!r}') from None
    if os.path.isfile(out):
        with open(out, encoding='ascii', newline='') as f:
            if f.read() == text:
                return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = f'{out}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='ascii', newline='\n') as f:
        f.write(text)
    os.replace(tmp, out)
    return out
