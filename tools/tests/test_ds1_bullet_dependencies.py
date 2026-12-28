import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'convert'))
from ds1_bullet_dependencies import collect


class ProjectileDependencies(unittest.TestCase):
    def test_child_damage_and_cycle(self):
        bullets = {1: {'HitBulletID': 2, 'atkId_Bullet': 0},
                   2: {'HitBulletID': 1, 'atkId_Bullet': 9}}
        result = collect([1, 1], bullets.__getitem__, {9: {'atkMag': 80}}.__getitem__)
        self.assertEqual(set(result['bullets']), {1, 2})
        self.assertEqual(result['attacks'][9]['atkMag'], 80)
        self.assertFalse(result['missing'])
        self.assertEqual(result['runtime_status'], 'NOT_CONVERTED')

    def test_missing_child_and_damage_are_explicit(self):
        result = collect([1], {1: {'HitBulletID': 2, 'atkId_Bullet': 9}}.__getitem__, {}.__getitem__)
        self.assertEqual({(item['kind'], item['id']) for item in result['missing']},
                         {('bullet', 2), ('attack', 9)})


if __name__ == '__main__':
    unittest.main()
