"""The message bytes the client fills with garbage, which the exact comparison (baseline.py verify --exact,
compare-runs) does not compare: by message and field, the same for retail and ours. docs/test-server.md section 10
has each row's evidence. A byte belongs here only when the client never wrote it and no server reads it.

Rules:
  after_nul     a fixed-length string field: the bytes after its first NUL (the text and the NUL are compared; a
                field with no NUL is compared whole)
  pointer_pair  8 bytes of stale stack holding one heap pointer twice, inside a name the client left unset: only
                while the name's first byte is NUL and the two halves are equal; anything else is compared
  unwritten_tail  the space a sender reserved for a variable-length name and never writes: the message ends where the
                written data ends, the field's first byte plus the name's length (the bytes before that, the name and
                its NUL included, are compared); no NUL within the field, nothing is masked

A message is masked only at its wire size. A masked byte reads MARK in the payload's hex."""
import collections
import re
from typing import NamedTuple

MARK = '--'


class Mask(NamedTuple):
    direction: str            # 'received' (from the client) or 'sent' (to it), as the exact packet lines say
    message: str
    opcode: int
    size: int                 # the payload's wire size
    field: str
    rule: str
    offset: int               # the field's first byte in the payload
    length: int
    name_at: int = -1         # pointer_pair: the unset name's first byte; unwritten_tail: the sized name's


# GLOBAL_AVATAR_LIST: five slots of 374 bytes (133 of character info, 241 of avatar description, which starts with
# first_name[20] and last_name[20]), then the galaxies: 1958 bytes with the test server's one galaxy
_SLOT, _DESC = 374, 133

MASKS = (
    # LOGIN is ticket[64], TimeSent, Name[65], an int; Name[28..35] = bytes 96-103
    Mask('received', 'LOGIN', 0x0002, 137, 'Name[28..35] (a stale heap pointer, twice)', 'pointer_pair', 96, 8, 68),
    # GLOBAL_CREATE_CHARACTER: galaxy, slot, an int, the account's name[65], then the avatar description
    Mask('received', 'GLOBAL_CREATE_CHARACTER', 0x0072, 539, 'avatar first_name[20]', 'after_nul', 77, 20),
    Mask('received', 'GLOBAL_CREATE_CHARACTER', 0x0072, 539, 'avatar last_name[20]', 'after_nul', 97, 20),
    # ... and, behind the ship, the 27 bytes Get_Data_Size reserves for the skeleton name at 277 (empty at creation,
    # so the written data ends at 512); Encode never writes what the name does not fill
    Mask('received', 'GLOBAL_CREATE_CHARACTER', 0x0072, 539, 'padding behind the ship (512-538)', 'unwritten_tail',
         512, 27, 277),
    # the server's echo of those two fields
    *(Mask('sent', 'GLOBAL_AVATAR_LIST', 0x0070, 1958, f'slot {i} {name}[20]', 'after_nul',
           i * _SLOT + _DESC + at, 20)
      for i in range(5) for name, at in (('first_name', 0), ('last_name', 20))),
)

_BY_MESSAGE = collections.defaultdict(list)
for _m in MASKS:
    _BY_MESSAGE[_m.direction, _m.message, _m.opcode].append(_m)

# 'received|sent CONN NAME 0xOPCODE, ...' or '... NAME (0xOPCODE) ...'
_HEAD = re.compile(r'(received|sent) .*? ([A-Z][A-Z0-9_]*) \(?0x([0-9a-f]{4})\b')


def _positions(mask, data):
    """The payload offsets one mask covers in DATA (the hex's bytes as two-character strings)."""
    field = data[mask.offset:mask.offset + mask.length]
    if mask.rule == 'after_nul':
        if '00' not in field:
            return range(0)
        return range(mask.offset + field.index('00') + 1, mask.offset + mask.length)
    if mask.rule == 'pointer_pair':
        half = mask.length // 2
        if data[mask.name_at] != '00' or field[:half] != field[half:]:
            return range(0)
        return range(mask.offset, mask.offset + mask.length)
    if mask.rule == 'unwritten_tail':
        name = data[mask.name_at:mask.name_at + mask.length + 1]
        if '00' not in name:
            return range(0)
        return range(mask.offset + name.index('00'), mask.offset + mask.length)
    raise ValueError(f'unknown mask rule {mask.rule!r}')


def apply(item):
    """(item with its garbage bytes marked, the message's name, the masked offsets) of an exact packet line
    'received|sent CONN WHAT | HEX'; (item, None, []) when no mask covers any of it."""
    head, bar, payload = item.partition(' | ')
    m = _HEAD.match(head) if bar else None
    if not m:
        return item, None, []
    direction, message, opcode = m.group(1), m.group(2), int(m.group(3), 16)
    masks = [k for k in _BY_MESSAGE.get((direction, message, opcode), ()) if len(payload) == 2 * k.size]
    if not masks:
        return item, None, []
    data = [payload[i:i + 2] for i in range(0, len(payload), 2)]
    at = sorted({i for k in masks for i in _positions(k, data)})
    if not at:
        return item, None, []
    for i in at:
        data[i] = MARK
    return head + bar + ''.join(data), message, at


def mask_packets(pa, pb):
    """Both packet lists with their garbage bytes marked, and what that covered:
    {message: [bytes masked in the first list, its messages, bytes that differed under the mask]}."""
    one, two = [apply(x) for x in pa], [apply(x) for x in pb]
    report = collections.OrderedDict()
    for _, message, at in one:
        if message:
            row = report.setdefault(message, [0, 0, 0])
            row[0] += len(at)
            row[1] += 1
    for raw_a, raw_b, (_, message, at_a), (_, other, at_b) in zip(pa, pb, one, two):
        if message and message == other:
            x, y = raw_a.partition(' | ')[2], raw_b.partition(' | ')[2]
            report[message][2] += sum(x[2 * i:2 * i + 2] != y[2 * i:2 * i + 2] for i in set(at_a) & set(at_b))
    return [x for x, _, _ in one], [x for x, _, _ in two], report


def add(total, report):
    """REPORT's counts added into TOTAL."""
    for message, row in report.items():
        total[message] = [a + b for a, b in zip(total.get(message, (0, 0, 0)), row)]


def report_text(report):
    """'masked: LOGIN 24 bytes of 3 messages (9 differed), ...', '' when nothing was masked."""
    return 'masked: ' + ', '.join(
        f'{message} {n} bytes of {count} message{"s" if count != 1 else ""} ({hidden} differed)'
        for message, (n, count, hidden) in report.items()) if report else ''
