from pathlib import Path
import random
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import difficulty
import world_spawns
import native_encounters as native
from daytime_lots import DaytimeLots


def entry(id_, kind="enemy", rating=5):
    return dict(id="universal."+id_, canonical_registry=id_, difficulty=rating, members=[id_],
                pools=[kind, "poi", "roaming"], health_bar=id_ if kind == "boss" else "",
                spawn=dict(stages=[dict(actors=[dict(id=id_, count=1)])]))


def part(x=0, z=0):
    return dict(Name="guard", Position=dict(X=x, Y=0, Z=z), ModelName="c3000", NpcParamId=1,
                EntityData=dict(EntityID=0, EntityGroupIDs=[], Variation=-1))


class WorldSpawnsTests(unittest.TestCase):
    def policy(self, groups=(), choices=None, review=None):
        return world_spawns.WorldSpawns(difficulty.read(world_spawns.POLICY), list(groups), choices or {}, review or {})

    def compiler(self, entries=()):
        policy = difficulty.SpawnPolicy()
        return SimpleNamespace(spawn_policy=policy, actor_entries=list(entries),
                               rng=lambda key: random.Random(1), is_boss_part=lambda p: False,
                               compatible=lambda *args: True, single_script_safe=lambda *args: True)

    def test_approved_castle_options_are_exact_and_exclude_unapproved_members(self):
        p = self.policy()
        self.assertEqual({t["approved_option"] for t in p.policy["castle_themes"]}, {1, 2, 4, 5, 6})
        actors = {id_ for t in p.policy["castle_themes"] for id_ in t["enemy_ids"]}
        self.assertNotIn("minecraft.ravager", actors)
        self.assertNotIn("sekiro.senpou_rat", actors)
        self.assertIn("ds3.sulyvahns_beast", actors)
        self.assertIn("sekiro.chained_ogre", actors)

    def test_blank_import_enemy_role_overrides_old_boss_kind_and_rating(self):
        p = self.policy(review={"x": dict(source_registry_ids=["x"], roles=["enemy"])})
        actual = p.apply_roles([entry("x", "boss", 10)], {"x": dict(kind="miniboss")})[0]
        self.assertIn("enemy", actual["pools"])
        self.assertNotIn("boss", actual["pools"])
        self.assertEqual(actual["health_bar"], "")

    def test_frozen_court_beast_is_rare_heavy_only_and_capped(self):
        p = self.policy()
        theme = next(t for t in p.policy["castle_themes"] if t["id"] == "castle.frozen_court")
        beast = "ds3.sulyvahns_beast"
        self.assertIn(beast, theme["slot_rosters"]["heavy"])
        self.assertNotIn(beast, theme["slot_rosters"]["common"] + theme["slot_rosters"]["knight"])
        entries = [entry(id_) for id_ in theme["slot_rosters"]["heavy"]]
        p.sites["central_castle"] = dict(id=theme["id"], castle=True, field=False, vanilla=False, enemy_entries=entries)
        c = self.compiler(entries)
        c.seed = 1
        counts = {id_: 0 for id_ in theme["slot_rosters"]["heavy"]}
        heavy = part(); heavy["ModelName"] = "c4600"
        for index in range(1200):
            c.rng = lambda key, index=index: random.Random(index)
            heavy["EntityData"]["Variation"] = index
            picked, _ = p.draw(c, entries, [heavy], str(index), "m49_41_00_00")
            counts[picked["canonical_registry"]] += 1
        self.assertGreater(counts[beast], 0)
        self.assertTrue(all(counts[beast] < count / 2 for id_, count in counts.items() if id_ != beast), counts)
        p.castle_counts.clear(); heavy["EntityData"]["Variation"] = 0
        seen = []
        for index in range(80):
            c.rng = lambda key, index=index: random.Random(index)
            picked, _ = p.draw(c, entries, [heavy], str(index), "m49_41_00_00")
            seen.append(picked["canonical_registry"])
        self.assertEqual(seen.count(beast), 1)

    def test_invalid_castle_rarity_cannot_silently_drop_an_actor(self):
        p = self.policy()
        for weight in (0, -1, float("nan"), True):
            policy = dict(p.policy)
            policy["castle_themes"] = [dict(p.policy["castle_themes"][0], member_weights={"minecraft.pillager": weight})]
            with self.assertRaisesRegex(ValueError, "finite and positive"):
                world_spawns.WorldSpawns(policy, [], {}, {})

    def test_chained_ogre_guard_exception_does_not_change_its_poi_leader(self):
        id_ = "sekiro.chained_ogre"
        p = self.policy(review={id_: dict(source_registry_ids=[id_], roles=["poi_boss"])})
        result = p.apply_roles([entry(id_, "boss")], {id_: dict(kind="miniboss")})
        leader = next(e for e in result if e["id"] == "universal."+id_)
        guard = next(e for e in result if e["id"] == "castle_guard."+id_)
        self.assertIn("poi_boss", leader["pools"])
        self.assertNotIn("enemy", leader["pools"])
        self.assertIn("enemy", guard["pools"])
        self.assertTrue(guard["castle_only"])

    def test_night_only_native_review_cannot_leak_into_daytime_field_pool(self):
        p = self.policy(review={"x": dict(source_registry_ids=["x"], roles=["night1"])})
        e = p.apply_roles([entry("x", "boss")], {"x": dict(kind="boss", native_assets=True)})[0]
        self.assertNotIn("field_boss", e["pools"])
        self.assertNotIn("enemy", e["pools"])

    def test_native_enemy_kind_cannot_override_an_explicit_boss_role(self):
        p = self.policy(review={"x": dict(source_registry_ids=["x"], roles=["field_boss"])})
        e = p.apply_roles([entry("x")], {"x": dict(kind="enemy", native_assets=True)})[0]
        self.assertIn("field_boss", e["pools"])
        self.assertNotIn("enemy", e["pools"])

    def test_reviewed_alias_role_reaches_the_only_canonical_pool_entry(self):
        p = self.policy(review={"review": dict(source_registry_ids=["alias"], roles=["field_boss"])})
        definitions = {"alias": dict(equivalent_to="source"), "source": dict(kind="boss")}
        result = p.apply_roles([entry("source", "boss")], definitions)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["reviewed_roles"], ["field_boss"])
        self.assertIn("field_boss", result[0]["pools"])

    def test_missing_dragon_clearance_metadata_cannot_put_midir_in_a_basement(self):
        c = native.Compiler.__new__(native.Compiler)
        c.mode, c.cfg, c.defs, c.world_spawns = "universal", {}, {}, self.policy()
        e = entry("ds3.midir", "boss", 10)
        self.assertFalse(c.compatible(e, [part()], True, "poi_boss", 46))
        self.assertTrue(c.compatible(e, [part()], True, "poi_boss", 60))

    def test_field_rating_boundary_is_complete_and_nonoverlapping(self):
        p = self.policy()
        entries = [dict(entry(str(x), "boss", x), reviewed_roles=["field_boss"]) for x in (1, 6, 6.49, 6.5, 8, 10)]
        c = self.compiler()
        normal = p.field_candidates(c, entries, "m60_42_36_00", [part()])
        elite = p.field_candidates(c, entries, "m46_81_00_00", [part()])
        self.assertEqual([e["difficulty"] for e in normal], [1, 6, 6.49])
        self.assertEqual([e["difficulty"] for e in elite], [6.5, 8, 10])
        self.assertFalse({e["id"] for e in normal} & {e["id"] for e in elite})

    def test_castle_layouts_and_world_tile_share_one_theme(self):
        p, c = self.policy(), self.compiler()
        keys = [p.site_key(c, name, [part()]) for name in ("m49_41_00_00", "m49_42_00_00", "m49_43_00_00", "m60_43_37_00")]
        self.assertEqual(set(keys), {"central_castle"})

    def test_shifting_earth_uses_map_identity_even_if_entity_namespace_is_different(self):
        p, c = self.policy(), self.compiler()
        actor = part(400, 400)
        actor["EntityData"]["EntityID"] = 1037500800
        for name in ("m60_43_37_50", "m60_43_38_20", "m60_42_36_10", "m60_44_37_30", "m60_10_09_42"):
            self.assertIn("vanilla", p.deferred(c, name, actor))
        self.assertFalse(p.deferred(c, "m60_42_36_00", actor))

    def test_unresolved_groups_do_not_silently_become_bossless(self):
        group = dict(id="pending", area="Pending", enemy_ids=["x"], boss_options=[])
        p, c = self.policy([group]), self.compiler([entry("x")])
        chosen = p.choose_site(c, "m32_00_00_00", [part()], [])
        self.assertEqual(chosen["options"], ["vanilla"])
        self.assertTrue(p.held)

    def test_bossless_choice_cannot_erase_a_native_completion_contract(self):
        group = dict(id="camp", area="Camp", enemy_ids=["x"], boss_options=[])
        p = self.policy([group], {"camp": dict(placement="bossless_encampment")})
        c = self.compiler([entry("x")])
        self.assertEqual(p.choose_site(c, "m32_00_00_00", [part()], [[part()]])["options"], ["vanilla"])
        p.sites.clear()
        self.assertIn("camp", p.choose_site(c, "m32_00_00_00", [part()], [])["options"])

    def test_guard_rating_never_filters_approved_site_species(self):
        p = self.policy()
        e = dict(entry("minecraft.evoker", rating=1), world_enemy=True)
        c = self.compiler([e])
        site = p.choose_site(c, "m49_41_00_00", [part()], [])
        self.assertIn("castle.minecraft_mansion", site["options"])
        site.update(vanilla=False, enemy_entries=[e])
        strong=part();strong["ModelName"]="c4600"
        chosen, _ = p.draw(c, [e], [strong], "slot", "m49_41_00_00")
        self.assertEqual(chosen, e)

    def test_every_compatible_site_retains_a_complete_vanilla_option(self):
        p = self.policy()
        c = self.compiler([entry("minecraft.pillager")])
        for name in ("m49_41_00_00", "m32_00_00_00", "m34_00_00_00"):
            self.assertIn("vanilla", p.choose_site(c, name, [part()], [])["options"])

    def test_imported_theme_is_used_at_most_once_across_distinct_sites(self):
        group = dict(id="camp", area="Camp", enemy_ids=["x"], boss_options=[])
        p = self.policy([group], {"camp": dict(placement="bossless_encampment")})
        p.policy["theme_weight"] = 100
        c = self.compiler([entry("x")])
        first = p.choose_site(c, "m32_00_00_00", [part()], [])
        self.assertEqual(first["id"], "camp")
        self.assertIs(p.choose_site(c, "m32_00_00_00", [part()], []), first)
        self.assertEqual(p.choose_site(c, "m32_10_00_00", [part()], [])["id"], "vanilla")

    def test_boss_suppression_uses_typed_target_and_keeps_interaction_flags(self):
        boss, another = 30000800, 30000810
        contract = [0, 0, boss, boss, 1030, 940000, 11200, 904311000, boss]
        match = lambda fn, args: native.replaces_day_boss_call(fn, args, contract, {boss})
        self.assertTrue(match(90015002, contract))
        self.assertTrue(match(90015000, [0, boss, 904311000]))
        self.assertFalse(match(90015000, [boss, another, 904311000]))
        self.assertFalse(match(90015006, [30001500, 30000500, boss]))
        self.assertFalse(match(90035280, [30002491, 30000700, 30000701, 30000702, 8060, 0, boss]))
        self.assertFalse(match(90085700, [701, 8475, 0, boss]))

    def test_reused_map_piece_keeps_one_imported_copy_per_pattern(self):
        def lot(id_, pattern, index, variation):
            return dict(id=id_, fields=dict(patternId=pattern, smallBaseMapId=3000,
                                            attachId=100+index, mapIndex=index, variationId=variation))
        rows = [lot(1, 1, 0, 0), lot(2, 1, 1, 0), lot(3, 1, 2, 1), lot(4, 2, 0, 0)]
        policy = DaytimeLots(rows)
        selected, native, shared = part(), part(), part()
        selected["EntityData"]["Variation"] = 0
        native["EntityData"]["Variation"] = 1
        self.assertEqual(policy.scope("m30_00_00_00", [selected, native, shared]), ([selected], 0))
        policy.register("m30_00_00_00", 0)
        changes = policy.amendments()
        self.assertEqual([(r["id"], r["set"]) for r in changes], [(2, {"variationId": 1})])
        policy.audit(changes)
        with self.assertRaisesRegex(ValueError, "repeat"):
            policy.audit([])

    def test_reused_map_with_one_native_setup_stays_vanilla(self):
        rows = [dict(id=i, fields=dict(patternId=0, smallBaseMapId=4600, attachId=10+i,
                                       mapIndex=i, variationId=0)) for i in (1, 2)]
        self.assertEqual(DaytimeLots(rows).scope("m46_00_00_00", [part()]), ([], None))

    def test_unrelated_guard_cannot_fill_a_theme_gap(self):
        p = self.policy()
        allowed = entry("minecraft.pillager")
        outsider = entry("ds2.ogre")
        c = self.compiler([allowed, outsider])
        site = p.choose_site(c, "m49_41_00_00", [part()], [])
        site.update(vanilla=False, enemy_entries=[allowed])
        self.assertIsNone(p.draw(c, [outsider], [part()], "slot", "m49_41_00_00")[0])


if __name__ == "__main__":
    unittest.main()
