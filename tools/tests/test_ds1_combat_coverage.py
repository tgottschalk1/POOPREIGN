import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'convert'))
from ds1_combat_coverage import summarize


class CoverageTests(unittest.TestCase):
    def test_bullets_and_missing_attacks_are_not_reported_as_melee(self):
        rows = {str(i): {'behaviorJudgeId': i, 'refType': kind, 'refId': ref}
                for i, kind, ref in [(1, 0, 10), (2, 1, 20), (3, 2, 30), (4, 0, 40)]}
        result = summarize({'behaviors': rows, 'attacks': {'10': {}}})
        self.assertEqual(result['source_behaviors'], 4)
        self.assertEqual([r['judge'] for r in result['melee_behaviors']], [1])
        self.assertEqual([r['judge'] for r in result['unsupported_references']], [2, 3])
        self.assertEqual([r['judge'] for r in result['missing_attack_references']], [4])


if __name__ == '__main__':
    unittest.main()
