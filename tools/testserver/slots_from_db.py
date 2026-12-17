"""The [SlotN] sections of the live account (docs/test-server.md section 12) from the store's database state.

    python tools/testserver/slots_from_db.py [--db DIR] > slots.ini

DIR is the store's inputs/db (machine.py baselines + inputs/db): avatarN.sql, each the rows of one character as
e2e.py's db_snapshot dumps them. Each character's avatar_info and avatar_data rows become a slot as Net-7's
AccountManager builds GLOBAL_AVATAR_LIST from them (AccountManager.cpp: the levels, the sector, GM flag 1, the
appearance field by field; the colours are the rows' H, S, V as they are). Character select shows what Net-7's list
showed; the sector's recorded messages name the same characters. The ticket's id is Net-7's bytes (the client names
its options file by it), not the client-only echo the other test scenarios use.
"""
import argparse
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'harness'))

SECTOR_NAMES = {10701: "Jove's Fury", 1070: 'Jupiter'}     # net7.sectors; 10701 the starbase (test-server.md section 5)


def _values(text):
    """The values of an INSERT's VALUES (...) list, as Python values (NULL None, numbers, strings)."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in ' ,':
            i += 1
        elif c == "'":
            j, buf = i + 1, []
            while text[j] != "'" or (j + 1 < n and text[j + 1] == "'"):
                if text[j] == '\\':
                    buf.append(text[j + 1])
                    j += 2
                    continue
                if text[j] == "'":
                    buf.append("'")
                    j += 2
                    continue
                buf.append(text[j])
                j += 1
            out.append(''.join(buf))
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in ',':
                j += 1
            tok = text[i:j].strip()
            out.append(None if tok == 'NULL' else float(tok) if '.' in tok or 'e' in tok.lower() else int(tok))
            i = j
    return out


def rows(sql, table):
    """[{column: value}] of SQL's INSERT INTO `table` lines."""
    found = []
    for m in re.finditer(r'INSERT INTO `%s` \(([^)]*)\) VALUES \((.*)\);' % re.escape(table), sql):
        cols = [c.strip(' `') for c in m.group(1).split(',')]
        found.append(dict(zip(cols, _values(m.group(2)))))
    return found


def fmt(v):
    return ('%.6f' % v).rstrip('0').rstrip('.') if isinstance(v, float) else str(v)


def slot_section(info, data):
    hsv = lambda k: ','.join(fmt(float(data[f'{k}_{c}'])) for c in 'HSV')
    sector = int(info['sector']) or 10711
    lines = [f'[Slot{info["slot"]}]',
             f'; avatar {info["avatar_id"]} of account {info["account_id"]} (net7_user.avatar_info / avatar_data)',
             f'Id={info["avatar_id"]}', f'Sector={sector}', f'GalaxyId={info["galaxy"]}', f'SaveCount={info["count"]}',
             f'AccountId={info["account_id"]}', f'AdminLevel={info["admin"]}', 'GMFlag=1',
             f'LevelCombat={info["combat"]}', f'LevelExplore={info["explore"]}', f'LevelTrade={info["trade"]}',
             f'SectorName={SECTOR_NAMES.get(sector, "Sector %d" % sector)}',
             f'FirstName={data["first_name"]}']
    if data['last_name']:
        lines.append(f'LastName={data["last_name"]}')
    for key, col in (('AvatarType', 'type'), ('AvatarVersion', 'version'), ('Race', 'race'), ('Profession', 'prof'),
                     ('Gender', 'gender'), ('MoodType', 'mood'), ('Personality', 'personality'), ('NLP', 'nlp'),
                     ('BodyType', 'body'), ('PantsType', 'pants'), ('HeadType', 'head'), ('HairNum', 'hair'),
                     ('EarNum', 'ear'), ('GoggleNum', 'goggle'), ('BeardNum', 'beard'), ('WeaponHipNum', 'weapon_hip'),
                     ('WeaponUniqueNum', 'weapon_unique'), ('WeaponBackNum', 'weapon_back'),
                     ('HeadTextureNum', 'head_texture'), ('TattooTextureNum', 'tattoo_texture')):
        lines.append(f'{key}={data[col]}')
    lines.append('TattooOffset=' + ','.join(fmt(float(data[f'tattoo_{c}'])) for c in 'XYZ'))
    for key, col in (('HairColor', 'hair'), ('BeardColor', 'beard'), ('EyeColor', 'eye'), ('SkinColor', 'skin'),
                     ('ShirtPrimaryColor', 'shirt_p'), ('ShirtSecondaryColor', 'shirt_s'),
                     ('PantsPrimaryColor', 'pants_p'), ('PantsSecondaryColor', 'pants_s')):
        lines.append(f'{key}={hsv(col)}')
    for key, col in (('ShirtPrimaryMetal', 'shirt_p_metal'), ('ShirtSecondaryMetal', 'shirt_s_metal'),
                     ('PantsPrimaryMetal', 'pants_p_metal'), ('PantsSecondaryMetal', 'pants_s_metal')):
        lines.append(f'{key}={data[col]}')
    weights = ','.join(fmt(float(data[f'height_weight_{i}'])) for i in range(5))
    # Net-7 writes the ticket's id big-endian (0x40000000 | avatar id: '40 00 00 07' for avatar 7), which the client
    # reads as a little-endian int: 0x07000040, the game id it names its options file by (player117440576_options.ini
    # for Elanor). Our ticket's low half is written little-endian, so it gets the id the client must read.
    net7 = int.from_bytes((0x40000000 | int(info['avatar_id'])).to_bytes(4, 'big'), 'little')
    lines += [f'BodyWeight={weights}', f'HeadWeight={weights}', f'TicketToSector={sector}',
              f'TicketCharacterId=0x{net7:08X}']
    return '\n'.join(lines) + '\n'


def sections(db_dir):
    out = []
    for path in sorted(glob.glob(os.path.join(db_dir, 'avatar*.sql'))):
        with open(path, encoding='utf-8') as f:
            sql = f.read()
        info, data = rows(sql, 'avatar_info'), rows(sql, 'avatar_data')
        if info and data:
            out.append((int(info[0]['slot']), slot_section(info[0], data[0])))
    return [s for _, s in sorted(out)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--db', help="the store's inputs/db (default: machine.py baselines)")
    a = ap.parse_args(argv)
    if not a.db:
        import machine
        a.db = os.path.join(machine.get('baselines'), 'inputs', 'db')
    sys.stdout.write('\n'.join(sections(a.db)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
