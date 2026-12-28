"""The legacy DS1 path must not overwrite the combined roster or a live game."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "tools/convert"))
import build_boss


class StagingGuards(unittest.TestCase):
    def fixture(self,root):
        folder=root / "input"
        folder.mkdir()
        (folder / "boss.json").write_text(json.dumps(dict(id="ds1.gravelord_nito",source=dict(chr="c5220"),spawn=dict(model="c9522"),**{"import":dict(donor="c4600")})))
        (root / "mod").mkdir()
        (root / "mod/regulation.bin").write_bytes(b"owner combined regulation")
        return folder

    def test_running_game_refuses_even_isolated_staging_before_creating_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();folder=self.fixture(root)
            with patch.object(build_boss,"ROOT",root),patch.object(build_boss.os,"chdir"),patch.object(build_boss.subprocess,"check_output",return_value="nightreign.exe 1234"),self.assertRaisesRegex(RuntimeError,"running"):
                build_boss.main(folder,stage_only=True)
            self.assertFalse((root / "extracted").exists())
            self.assertEqual((root / "mod/regulation.bin").read_bytes(),b"owner combined regulation")

    def test_combined_roster_refuses_legacy_vanilla_regulation_install(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();folder=self.fixture(root)
            specs=root / "extracted/sekiro/roster_specs";specs.mkdir(parents=True)
            (specs / "c6350.json").write_text("{}")
            with patch.object(build_boss,"ROOT",root),patch.object(build_boss.os,"chdir"),patch.object(build_boss.subprocess,"check_output",return_value="No matching process"),self.assertRaisesRegex(ValueError,"Combined-roster"):
                build_boss.main(folder)
            self.assertFalse((root / "extracted/build").exists())
            self.assertEqual((root / "mod/regulation.bin").read_bytes(),b"owner combined regulation")


if __name__ == "__main__":
    unittest.main()
