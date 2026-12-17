"""avatarfile.py: a Creator file written into a run's own folder (D3D8SHOT_CREATOR_DIR, #45)."""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import avatarfile   # noqa: E402


class CreatorFolder(unittest.TestCase):
    def test_write_into_a_run_folder_leaves_the_machines_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, 'creator')
            os.makedirs(folder)
            machine = avatarfile.FOLDER
            avatarfile.FOLDER = os.path.join(tmp, 'machine')       # not there: a write to it would fail
            try:
                avatarfile.write(3, avatarfile.NO_DECAL, 'Swatchy', folder)
            finally:
                avatarfile.FOLDER = machine
            path = avatarfile.path_of(3, folder)
            self.assertEqual(path, os.path.join(folder, 'Avatar4.dat'))
            with open(path, 'rb') as f:
                data = f.read()
            self.assertEqual(struct.unpack('<I', data[:4])[0], avatarfile.checksum(data[4:]))
            self.assertEqual(os.listdir(folder), ['Avatar4.dat'])
            self.assertFalse(os.path.exists(os.path.join(tmp, 'machine')))

    def test_the_phantoms_look_has_no_head_weights(self):
        # the fourth avatar of #45: every head weight 0, so Apply_Head_Morph's scale is 0 ('bad head scale values')
        short = avatarfile.avatar_short('Elanor')
        self.assertEqual(struct.unpack('<5f', short[-20:]), (0.0,) * 5)


if __name__ == '__main__':
    unittest.main()
