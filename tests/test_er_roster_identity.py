"""Shared rig validation must distinguish source phases from accidental reuse."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from validate_roster import shares_source_model
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/eldenring'))
from shared_assets import source_material_definition, target_material_definition


class OriginalActorIdentity(unittest.TestCase):
    def setUp(self):
        self.first = dict(id='er.example', source_game='Elden Ring — Base Game',
            source_recipe='content/eldenring/encounters.json#er.example',
            source_actor=dict(model='c2110', entity_id=13000801, npc_param=21100072, think_param=21100000))
        self.second = copy.deepcopy(self.first)
        self.second['id'] += '.phase2'
        self.second['source_actor'].update(entity_id=13000800, npc_param=21100032, think_param=21100100)

    def test_original_distinct_phase_actors_can_share_a_rig(self):
        self.assertTrue(shares_source_model(self.first, self.second))

    def test_same_actor_and_unrelated_encounter_still_fail(self):
        self.assertFalse(shares_source_model(self.first, self.first))
        self.second['source_recipe'] = 'content/eldenring/encounters.json#er.unrelated'
        self.assertFalse(shares_source_model(self.first, self.second))

    def test_missing_original_identity_is_not_an_escape_hatch(self):
        self.second['source_actor'].pop('npc_param')
        self.assertFalse(shares_source_model(self.first, self.second))

    def test_unrelated_games_cannot_claim_the_er_allowance(self):
        self.second['source_game'] = 'Risk of Rain 2'
        self.assertFalse(shares_source_model(self.first, self.second))


class OriginalMaterialPaths(unittest.TestCase):
    def test_private_alias_retains_original_case_and_borrowed_material_identity(self):
        models={'c2120':'c8730','c4730':'c8830'}
        for model,original,private in (
            ('c8730',r'N:\mtd\P[FG_A_0000]_teeth.matxml',r'N:\mtd\P[FG_A_8730]_teeth.matxml'),
            ('c8830',r'N:\mtd\C[c3110]_Belts.mtd',r'N:\mtd\C[c8830]_Belts.mtd')):
            self.assertEqual(target_material_definition(original,model,models),private)
            self.assertEqual(source_material_definition(private,model,models),original)
            self.assertEqual(source_material_definition(private.lower(),model,models).rsplit('\\',1)[1],original.rsplit('\\',1)[1])
            self.assertEqual(len(original),len(private))

    def test_unrelated_materials_keep_their_case(self):
        models={'c2120':'c8730'}
        original=r'N:\mtd\C[c2120]_Armor.matxml'
        private=r'N:\mtd\C[c8730]_Armor.matxml'
        self.assertEqual(target_material_definition(original,'c8730',models),private)
        self.assertEqual(source_material_definition(private,'c8730',models),original)


if __name__ == '__main__':
    unittest.main()
