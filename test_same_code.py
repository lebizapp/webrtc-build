"""Offline tests of same-code.py on small hand-made Mach-O files.
  python3 -m unittest test_same_code
"""
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def mach_o(uuid=1, code=b"code and data", signature=b"", tail=b"", magic=0xFEEDFACF):
    commands = [struct.pack("<II", 0x1B, 24) + bytes([uuid]) * 16]
    size = 32 + 24 + (16 if signature else 0)
    if signature:
        commands.append(struct.pack("<IIII", 0x1D, 16, size + len(code), len(signature)))
    header = struct.pack("<IIIIIIII", magic, 0x0100000C, 0, 6, len(commands), size - 32, 0, 0)
    return header + b"".join(commands) + code + signature + tail


class SameCodeTests(unittest.TestCase):
    def compare(self, old, new):
        with tempfile.TemporaryDirectory() as folder:
            for name, data in (("old", old), ("new", new)):
                (Path(folder) / name).write_bytes(data)
            return subprocess.run([sys.executable, HERE / "same-code.py", "old", "new"], cwd=folder, capture_output=True, text=True)

    def test_equal_files_are_the_same(self):
        self.assertIn("byte for byte", self.compare(mach_o(), mach_o()).stdout)

    def test_another_uuid_and_the_signature_over_it_do_not_count(self):
        for old, new in ((mach_o(), mach_o(uuid=2)), (mach_o(signature=b"sig1"), mach_o(uuid=2, signature=b"sig2"))):
            result = self.compare(old, new)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("the same code and data", result.stdout)

    def test_one_changed_byte_of_the_code_counts(self):
        result = self.compare(mach_o(), mach_o(uuid=2, code=b"code and dbta"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("DIFFERENT, 1 bytes", result.stdout)

    def test_longer_code_counts(self):
        self.assertEqual(self.compare(mach_o(), mach_o(code=b"code and data!")).returncode, 1)

    def test_bytes_after_the_signature_are_not_left_out_unseen(self):
        result = self.compare(mach_o(signature=b"sig1"), mach_o(signature=b"sig2", tail=b"more"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not at the end", result.stderr)

    def test_another_kind_of_file_is_an_error(self):
        self.assertNotEqual(self.compare(mach_o(magic=0xBEBAFECA), mach_o()).returncode, 0)


if __name__ == "__main__":
    unittest.main()
