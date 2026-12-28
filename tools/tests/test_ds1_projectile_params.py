import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'convert'))
from ds1_projectile_params import build_rows


class ProjectileConversion(unittest.TestCase):
    def setUp(self):
        self.combat = {'behaviors': {'1': {'refType': 1, 'refId': 10, 'behaviorJudgeId': 160}},
                       'projectile_dependencies': {
                           'bullets': {'10': {'atkId_Bullet': 20, 'sfxId_Bullet': 12520,
                                              'initVellocity': 10, 'HitBulletID': -1}},
                           'attacks': {'20': {'atkPhys': 80, 'atkFire': 15}}}}
        self.params = {'behavior_variation': 25200, 'donor_behavior': 246000350,
                       'projectiles': {'10': {'id': 92520000, 'attack_id': 92520000,
                                              'donor_bullet': 10170000, 'donor_attack': 4600350}}}

    def test_native_visuals_and_source_damage_use_independent_npc_rows(self):
        rows = build_rows(self.combat, self.params)
        bullet, attack, behavior = rows
        self.assertNotIn('sfxId_Bullet', bullet['set'])
        self.assertEqual(bullet['set']['atkId_Bullet'], attack['id'])
        self.assertEqual(attack['param'], 'AtkParam_Npc')
        self.assertEqual(attack['set']['atkPhys'], 80)
        self.assertEqual(attack['set']['atkFire'], 15)
        self.assertEqual(behavior['set']['refId'], bullet['id'])
        self.assertEqual(behavior['set']['refType'], 1)

    def test_unmapped_child_and_status_effect_fail_closed(self):
        for field, value in [('HitBulletID', 11), ('spEffectId0', 3151)]:
            combat = copy.deepcopy(self.combat)
            combat['projectile_dependencies']['bullets']['10'][field] = value
            with self.assertRaises(ValueError):
                build_rows(combat, self.params)

    def test_reviewed_effect_drop_and_pure_emitter(self):
        combat = copy.deepcopy(self.combat)
        bullet = combat['projectile_dependencies']['bullets']['10']
        bullet.update(atkId_Bullet=0, spEffectId0=5295)
        params = copy.deepcopy(self.params)
        params['projectiles']['10'] = {'id': 92520000, 'donor_bullet': 10301000, 'drop_effects': ['spEffectId0']}
        rows = build_rows(combat, params)
        self.assertEqual([r['param'] for r in rows], ['Bullet', 'BehaviorParam'])
        self.assertEqual(rows[0]['set']['atkId_Bullet'], -1)
        self.assertEqual(rows[0]['set']['spEffectId0'], 0)

    def test_existing_characters_are_unchanged_without_opt_in(self):
        self.assertEqual(build_rows(self.combat, {}), [])


if __name__ == '__main__':
    unittest.main()
