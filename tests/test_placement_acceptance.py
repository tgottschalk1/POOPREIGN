from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools/poopreign"))
import placement_rules
import poi_group_specs
import world_spawns
import test_world_spawns as fixtures
entry,part=fixtures.entry,fixtures.part


class PlacementAcceptanceTests(unittest.TestCase):
    def world(self,theme,entries):
        fixture=fixtures.WorldSpawnsTests();p=fixture.policy();c=fixture.compiler(entries)
        p.sites['central_castle']=dict(id=theme,castle=True,field=False,vanilla=False,enemy_entries=entries,boss_entries=[])
        return p,c

    def test_suggested_and_added_types_expand_without_losing_original_meaning(self):
        self.assertEqual(placement_rules.parse(' suggested add Open field / roaming','Large encampment, Village'),
                         ['Large encampment','Village','Open field / roaming'])
        self.assertEqual(placement_rules.parse('suggested add cathedral','Village, Major ruins'),
                         ['Village','Major ruins','Cathedral / great church'])
        self.assertEqual(placement_rules.parse('Cathedral / great church, Major Ruins, Village, fort/small castle'),
                         ['Cathedral / great church','Major ruins','Village','Fort / small castle'])
        self.assertIsNone(placement_rules.parse(''))
        with self.assertRaises(ValueError):placement_rules.parse('suggested add another unknown location','Village')

    def test_accepted_groups_cannot_leak_into_unselected_site_types(self):
        policy=placement_rules.load()
        self.assertTrue(placement_rules.allowed(policy,'poi_group.petrichor_elders','m34_00_00_00'))
        self.assertFalse(placement_rules.allowed(policy,'poi_group.petrichor_elders','m32_00_00_00'))
        self.assertFalse(placement_rules.allowed(policy,'poi_group.petrichor_elders','m60_42_36_00'))
        self.assertTrue(placement_rules.allowed(policy,'poi_group.valheim.plains','m60_42_36_00'))

    def test_evokers_and_golems_cannot_replace_ordinary_or_banished_guards(self):
        es=[entry(k) for k in ['minecraft.pillager','minecraft.vindicator','minecraft.evoker','minecraft.iron_golem']]
        p,c=self.world('castle.minecraft_mansion',es)
        for model in ['c3000','c3020','c3010']:
            actor=part();actor['ModelName']=model
            for i in range(12):
                chosen,_=p.draw(c,es,[actor],f'{model}/{i}','m49_41_00_00')
                self.assertIn(chosen['canonical_registry'],['minecraft.pillager','minecraft.vindicator'])

    def test_evokers_are_capped_even_with_nine_heavy_crucible_slots(self):
        es=[entry(k) for k in ['minecraft.evoker','minecraft.iron_golem']]
        p,c=self.world('castle.minecraft_mansion',es)
        actor=part();actor['ModelName']='c2500'
        draws=[p.draw(c,es,[actor],f'heavy/{i}','m49_43_00_00')[0]['canonical_registry'] for i in range(9)]
        self.assertEqual(draws.count('minecraft.evoker'),1)
        self.assertEqual(draws.count('minecraft.iron_golem'),8)

    def test_native_foot_soldiers_are_preserved_when_a_theme_has_no_light_import(self):
        p,c=self.world('castle.royal_court',[])
        self.assertTrue(p.retain_native_castle_guard(p.sites['central_castle'],[part()]))
        knight=part();knight['ModelName']='c3010'
        self.assertFalse(p.retain_native_castle_guard(p.sites['central_castle'],[knight]))
        self.assertEqual(p.castle_slot_role([knight]),'knight')

    def test_castle_boss_pieces_share_the_actual_castle_theme_roll(self):
        p,c=self.world('castle.minecraft_mansion',[])
        for name in ['m46_52_00_00','m46_81_00_00','m49_41_00_00','m49_43_00_00']:
            self.assertEqual(p.site_key(c,name,[part()]),'central_castle')

    def test_named_castle_boss_is_not_in_the_minecraft_elite_lottery(self):
        named=dict(entry('ds3.aldrich','boss',6.5),id='castle_leader.aldrich',reviewed_roles=['field_boss'],castle_only_field_boss=True)
        other=dict(entry('other','boss',7),reviewed_roles=['field_boss'])
        p,c=self.world('castle.royal_court',[named,other])
        self.assertEqual(p.draw(c,[named,other],[part()],'leader','m46_81_00_00',boss=True)[0]['id'],named['id'])
        p.sites['central_castle']['id']='castle.minecraft_mansion'
        self.assertEqual(p.draw(c,[named,other],[part()],'leader','m46_81_00_00',boss=True)[0]['id'],other['id'])

    def test_split_fire_rosters_and_removed_sif_association(self):
        groups={g['id']:g for g in poi_group_specs.GROUPS}
        self.assertEqual(groups['poi_group.fiery_demons']['enemy_ids'],['ds1.taurus_demon'])
        self.assertTrue(all(k.startswith('ror2.') for k in groups['poi_group.ror2_fire']['enemy_ids']))
        self.assertNotIn('ror2.lemurianbruiser',groups['poi_group.ror2_fire']['enemy_ids'])
        self.assertEqual(groups['poi_group.forest_guardians']['boss_review_ids'],['valheim.elder'])


if __name__=='__main__':unittest.main()
