import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'convert'))
from mission_scope import check_new_import


class FrozenRoster(unittest.TestCase):
    def test_only_existing_frozen_characters_can_rebuild(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data').mkdir()
            (root / 'data/ds1_mission.json').write_text(json.dumps({
                'scope': 'POLISH_ONLY', 'frozen_source_roster': ['c5370']}))
            check_new_import(root, 'c5370', existing=True)
            for character, existing in [('c5370', False), ('c4510', True), ('c4510', False)]:
                with self.subTest(character=character, existing=existing):
                    with self.assertRaisesRegex(ValueError, 'roster is frozen'):
                        check_new_import(root, character, existing=existing)


if __name__ == '__main__':
    unittest.main()
