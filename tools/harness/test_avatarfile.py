"""avatarfile.py and clientrun.creator_dir: a run's own Character and Starship Creator folder (#45)."""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import avatarfile   # noqa: E402
import clientrun    # noqa: E402


class CreatorFolder(unittest.TestCase):
    def test_creator_dir_is_the_run_folders(self):
        out = os.path.join(tempfile.gettempdir(), 'run-x')
        self.assertEqual(clientrun.creator_dir(out), os.path.join(os.path.abspath(out), 'creator'))

    def test_write_into_a_run_folder_leaves_the_machines_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, 'creator')
            machine = avatarfile.FOLDER
            avatarfile.FOLDER = os.path.join(tmp, 'machine')       # not there: a write to it would fail
            try:
                avatarfile.write(3, avatarfile.NO_DECAL, 'Swatchy', folder)
            finally:
                avatarfile.FOLDER = machine
            path = avatarfile.path_of(3, folder)
            self.assertEqual(os.path.basename(path), 'Avatar4.dat')
            with open(path, 'rb') as f:
                data = f.read()
            self.assertEqual(struct.unpack('<I', data[:4])[0], avatarfile.checksum(data[4:]))
            self.assertEqual(os.listdir(folder), ['Avatar4.dat'])
            self.assertFalse(os.path.exists(os.path.join(tmp, 'machine')))


if __name__ == '__main__':
    unittest.main()
