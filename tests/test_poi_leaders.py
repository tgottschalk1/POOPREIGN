from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools/poopreign"))
import authored_encounters
import native_encounters as native
import poi_group_specs
import poi_group_workbook
import poi_leaders
import universal_pools
import world_spawns


class PoiLeaderTests(unittest.TestCase):
    def candidates(self):
        config = poi_leaders.policy()
        ids = {a["id"] for r in config["groups"].values() for a in r["actors"]}
        result = [dict(id="universal."+id_, canonical_registry=id_, difficulty=7.25,
                       pools=["enemy", "poi", "roaming"], members=[id_], health_bar="",
                       spawn=dict(stages=[dict(actors=[dict(id=id_, count=1)])])) for id_ in ids]
        formation = [dict(id="valheim.fuling", count=1, offset=[n, -n]) for n in range(50)]
        result.append(dict(id="authored.poi.silly_goblin_time", authored_source="custom.nightlord.silly_goblin_time",
                           difficulty=8, spawn=dict(stages=[dict(actors=formation)])))
        return result

    def recipes(self):
        return {e["id"]: e for e in poi_leaders.entries(self.candidates(), {})}

    def counts(self, recipe):
        counts = Counter()
        for stage in recipe["spawn"]["stages"]:
            for a in stage["actors"]:
                counts[a["id"]] += a["count"]
        return counts

    def test_enderman_trio_boost_is_local_to_leader_variant(self):
        sources = self.candidates()
        before = deepcopy(sources)
        entries = poi_leaders.entries(sources, {})
        elites = next(e for e in entries if e["id"] == "poi_leader.enderman_elites")
        self.assertEqual(self.counts(elites), {"minecraft.enderman": 3})
        self.assertEqual({a["hp_multiplier"] for s in elites["spawn"]["stages"] for a in s["actors"]}, {1.5})
        self.assertEqual(sources, before)

    def test_exact_evoker_ravager_pair_and_golem_trio(self):
        recipes = self.recipes()
        self.assertEqual(self.counts(recipes["poi_leader.evoker_ravager"]), {"minecraft.evoker": 1, "minecraft.ravager": 1})
        self.assertEqual(self.counts(recipes["poi_leader.iron_golem_trio"]), {"minecraft.iron_golem": 3})

    def test_fifty_fulings_keep_authored_formation_and_rating(self):
        candidates = self.candidates()
        goblins = next(e for e in poi_leaders.entries(candidates, {}) if e["id"] == "poi_leader.fuling_party")
        self.assertEqual(self.counts(goblins), {"valheim.fuling": 50})
        self.assertEqual(goblins["spawn"]["stages"], candidates[-1]["spawn"]["stages"])
        self.assertEqual(goblins["difficulty"], 8)
        self.assertNotIn("owner_any_poi", goblins)

    def test_goblin_source_count_change_is_rejected(self):
        candidates = self.candidates()
        candidates[-1]["spawn"]["stages"][0]["actors"].pop()
        with self.assertRaisesRegex(ValueError, "count"):
            poi_leaders.entries(candidates, {})

    def test_void_removed_and_castle_frozen_scope_explicit(self):
        groups = {g["id"]: g for g in poi_group_specs.GROUPS}
        self.assertNotIn("poi_group.ror2.void", groups)
        self.assertEqual(groups["poi_group.frozen_court"]["leader_scope"], "castle_only")
        pontiff = self.recipes()["poi_leader.pontiff_castle"]
        self.assertTrue(pontiff["castle_only_field_boss"])
        self.assertIn("field_boss", pontiff["pools"])
        self.assertNotIn("poi_boss", pontiff["pools"])

    def test_promoted_leaders_are_not_regular_deep_or_settlement_guards(self):
        groups = {g["id"]: g for g in poi_group_specs.GROUPS}
        self.assertNotIn("ds3.massive_giant_slave", groups["poi_group.deep_cult"]["enemy_ids"])
        self.assertEqual(groups["poi_group.minecraft.settlement"]["enemy_ids"], ["minecraft.pillager", "minecraft.vindicator"])
        castle = universal_pools.read(world_spawns.POLICY)["castle_themes"][0]["enemy_ids"]
        self.assertIn("minecraft.evoker", castle)
        self.assertIn("minecraft.iron_golem", castle)

    def test_multibody_leaders_cannot_use_single_actor_script_adapter(self):
        compiler = native.Compiler.__new__(native.Compiler)
        compiler.defs = {"minecraft.enderman": {}, "minecraft.evoker": {}, "minecraft.iron_golem": {}, "valheim.fuling": {}}
        for key in ("poi_leader.enderman_elites", "poi_leader.evoker_ravager", "poi_leader.iron_golem_trio", "poi_leader.fuling_party"):
            self.assertFalse(compiler.single_script_safe(self.recipes()[key], 32))

    def test_workbook_decisions_resolved_and_notes_round_trip(self):
        saved = universal_pools.read(poi_group_workbook.CHOICES)["entries"]
        self.assertEqual(poi_group_workbook.load_workbook_choices(poi_group_workbook.WORKBOOK), saved)
        data = poi_group_workbook.build(saved)
        self.assertEqual(len(data["groups"]), 21)
        self.assertFalse(any(g["placement"] == "needs_owner_decision" for g in data["groups"]))
        self.assertEqual(len(data["leader_recipes"]), 9)

    def test_hp_multiplier_expansion_does_not_change_regular_endermen(self):
        compiler = native.Compiler.__new__(native.Compiler)
        compiler.defs = {"minecraft.enderman": dict(id="minecraft.enderman")}
        recipe = self.recipes()["poi_leader.enderman_elites"]
        members = compiler.parts_for(recipe)
        self.assertEqual(len(members), 3)
        self.assertTrue(all(m["hp_multiplier"] == 1.5 for m in members))
        regular = next(e for e in self.candidates() if e.get("canonical_registry") == "minecraft.enderman")
        self.assertNotIn("hp_multiplier", compiler.parts_for(regular)[0])


if __name__ == "__main__":
    unittest.main()
