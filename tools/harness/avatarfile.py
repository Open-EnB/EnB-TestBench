"""A Character and Starship Creator avatar file (Avatar<N>.dat) for the client's character select (test-plan UI-01).

python tools/harness/avatarfile.py write SLOT [--decal D] [--name NAME] [--folder DIR]   the file for slot SLOT (0-4)
python tools/harness/avatarfile.py restore SLOT                           the slot's file as it was before `write`

A harness run has its own Creator folder (#45): clientrun.py's use_proxy sets D3D8SHOT_CREATOR to the run folder's
`creator` (clientrun.creator_dir), and the proxy sends the client's opens of the machine's folder there, so a run
never sees another run's file. e2e's `creator-avatar` header writes into that folder (write's `folder`); nothing
is restored. Without --folder, `write` and `restore` are the machine's folder's, as before (a client started by
hand reads that one).

The client reads, for every slot the server's avatar list leaves empty, the Creator's file
'<Common AppData>\\Westwood Studios\\Earth and Beyond\\Character and Starship Creator\\Avatar<slot+1>.dat'
(AvatarFileClass 0x78CEE0 / Load_Avatar 0x78D480; only while the key 'SOFTWARE\\Westwood Studios\\Earth and
Beyond\\Character and Starship Creator' exists, as on this machine). Such a character has ID -1 and galaxy -1: not
registered, so Enter on its row opens character creation with its look and its ship (ui_avsel.cpp's
Set_Ship_Desc), and the ship page draws the ship's decal through the decal library
(Unknown620D20Class 0x621390 -> DecalLibraryClass::Get_Decal_Material 0x75CB10): Selected_Decal -2 is the first
swatch (a negative index, decal_swatches.ini's Decal00), 1000 the first secret decal (secret_decal_textures.ini's
Decal0124), which no click on the ship page reaches (its rows step 1..the textures' count).

The file: a checksum (4 bytes), AvatarDescriptionClass::Write_Short (0xEF bytes), ShipCustomizationDesc::
Write_Short (0xC1), LoginNameDataClass (0x80). The checksum (0x78D450) adds the first byte plus its count for every
byte: size * data[0] + size * (size - 1) / 2. The look and the ship are the local server's Elanor (avatar 7,
2026-12-14) with the first name given. The client opens the file only to read it, but Delete_Avatar (0x78DAF0)
opens it read-write (an empty Avatar4.dat after ui_charcreate's delete): `write` keeps the old file beside it
(.enb-saved) and `restore` puts it back.
"""
import os
import struct
import sys

FOLDER = os.path.join(os.environ.get('ProgramData', r'C:\ProgramData'), 'Westwood Studios', 'Earth and Beyond',
                      'Character and Starship Creator')
NO_DECAL = 0x7FFFFFF


def avatar_short(first):
    b = first.encode('latin1')[:19].ljust(0x14, b'\0') + b''.ljust(0x14, b'\0')
    b += struct.pack('<iBiiii', 0, 2, 0, 0, 1, 0)                       # type, version, race, profession, gender, mood
    b += bytes([4, 0, 0, 2, 1, 9, 3, 2, 0, 0, 0, 0, 0, 13])              # personality .. tattoo texture
    vec = [(0.28, 0.61, 1.0), (0.611765, 0.741176, 0.882353), (0.611765, 0.741176, 0.882353),
           (0.835294, 0.596078, 0.447059), (0.501961, 0.376471, 0.270588), (0.745098, 0.184314, 0.219608),
           (0.172549, 0.172549, 0.172549), (0.596078, 0.741176, 0.890196), (0.670588, 0.890196, 0.690196)]
    for v in vec:
        b += struct.pack('<3f', *v)
    b += struct.pack('<4i', 2, 0, -1, 2)                                 # the four metals
    b += struct.pack('<5f', 0.449275, 0.347826, 0.0, 0.0, 0.202899)      # body weights
    b += struct.pack('<5f', 0.0, 0.0, 0.0, 0.0, 0.0)                     # head weights
    assert len(b) == 0xEF, len(b)
    return b


def ship_short(decal):
    b = struct.pack('<5i', 0, 0, 1, 1, decal)                            # race, profession, hull, wing, decal
    b += b''.ljust(0x19, b'\0') + struct.pack('<3f', 1.0, 1.0, 1.0)      # name, its colour
    for _part in range(4):
        b += struct.pack('<3fBi', 0.0, 0.560784, 0.717647, 0, 0)
        b += struct.pack('<3fBi', 0.0, 0.505882, 0.615686, 0, 2)
    assert len(b) == 0xC1, len(b)
    return b


def checksum(data):
    n = len(data)
    return (n * data[0] + n * (n - 1) // 2) & 0xFFFFFFFF


def path_of(slot, folder=None):
    return os.path.join(folder or FOLDER, 'Avatar%d.dat' % (slot + 1))


def write(slot, decal, name, folder=None):
    """The file for SLOT; in FOLDER (a run's own, made here) when given, else in the machine's (its file kept)."""
    data = avatar_short(name) + ship_short(decal) + b''.ljust(0x80, b'\0')
    path = path_of(slot, folder)
    if folder:
        os.makedirs(folder, exist_ok=True)
    else:
        if not os.path.isdir(FOLDER):
            raise SystemExit(f'avatarfile: no {FOLDER} (the Creator key and folder are needed)')
        saved = path + '.enb-saved'
        if os.path.exists(path) and not os.path.exists(saved):
            os.replace(path, saved)
    with open(path, 'wb') as f:
        f.write(struct.pack('<I', checksum(data)) + data)
    print(f'avatarfile: {path}: {name}, decal {decal}')


def restore(slot):
    path = path_of(slot)
    saved = path + '.enb-saved'
    if os.path.exists(saved):
        os.replace(saved, path)
    elif os.path.exists(path):
        os.remove(path)
    print(f'avatarfile: {path} restored')


def main(argv):
    if len(argv) < 2 or argv[0] not in ('write', 'restore'):
        raise SystemExit(__doc__)
    slot = int(argv[1])
    if argv[0] == 'restore':
        return restore(slot)
    decal, name, folder = NO_DECAL, 'Creator', None
    rest = argv[2:]
    while rest:
        if rest[0] == '--decal':
            decal = int(rest[1]); rest = rest[2:]
        elif rest[0] == '--name':
            name = rest[1]; rest = rest[2:]
        elif rest[0] == '--folder':
            folder = rest[1]; rest = rest[2:]
        else:
            raise SystemExit(__doc__)
    write(slot, decal, name, folder)


if __name__ == '__main__':
    main(sys.argv[1:])
