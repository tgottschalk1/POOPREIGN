import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/terraria"))
from source_inventory import string, tmod_index


def text(value):
    data = value.encode("utf-8")
    assert len(data) < 128
    return bytes([len(data)]) + data


def package(entries):
    payload = text("FixtureMod") + text("1.0") + struct.pack("<i", len(entries))
    for name, data in entries:
        payload += text(name) + struct.pack("<ii", len(data), len(data))
    payload += b"".join(data for _, data in entries)
    return b"TMOD" + text("2026.6.3.4") + bytes(276) + struct.pack("<i", len(payload)) + payload


class TerrariaSourcesTests(unittest.TestCase):
    def inspect(self, data):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "FixtureMod.tmod"
            path.write_bytes(data)
            result = tmod_index(path)
            for entry in result["entries"]:
                self.assertLessEqual(entry["offset"] + entry["packed_length"], len(data))
            return result

    def test_metadata_and_entry_offsets_match_original_payloads(self):
        data = package([("FixtureMod.dll", b"assembly"), ("Tiles/A.png", b"image")])
        index = self.inspect(data)
        self.assertEqual(index["version"], "1.0")
        self.assertEqual(index["built_for_tmodloader"], "2026.6.3.4")
        for entry, expected in zip(index["entries"], [b"assembly", b"image"]):
            self.assertEqual(data[entry["offset"]:entry["offset"] + entry["packed_length"]], expected)
        self.assertFalse(index["hash_verified"])

    def test_truncated_and_wrong_file_types_refuse(self):
        for data in (b"", b"NOT!", package([])[:-1]):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                self.inspect(data)

    def test_payload_size_mismatch_refuses(self):
        with self.assertRaisesRegex(ValueError, "length mismatch"):
            self.inspect(package([]) + b"unexpected")

    def test_duplicate_entry_names_refuse(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.inspect(package([("same", b"a"), ("same", b"b")]))

    def test_invalid_string_prefixes_refuse(self):
        for data in (b"\xff" * 5, b"\x80", b"\x04ab"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                string(io.BytesIO(data))


if __name__ == "__main__":
    unittest.main()
