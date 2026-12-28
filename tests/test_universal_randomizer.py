import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools/poopreign"))
sys.path.insert(0,str(ROOT/"tools"))
import universal_pools
import native_encounters as native
from scaling.build import normalize
from scaling.matches import Attacks, phase_targets


def actor(id_, npc, kind="boss", **extra):
    return dict(id=id_, display_name=id_, kind=kind, origin="import", spawnable=True,
        status="IMPLEMENTED_PENDING_USER_TEST", health_bar_name=id_ if kind=="boss" else "",
        spawn=dict(model="c9990",npc_param=npc,think_param=npc),**extra)


class UniversalPoolsTests(unittest.TestCase):
    def build(self, defs):
        return universal_pools.build_pools(defs,{id_:dict(controller_loaded=True,independent_combat=True) for id_ in defs})

    def test_phase_and_companion_are_one_vote(self):
        defs={"a":actor("a",1,successor=dict(id="phase"),companions=[dict(id="partner")]),
              "phase":actor("phase",2),"partner":actor("partner",3)}
        pools, excluded=self.build(defs)
        self.assertEqual([e["id"] for e in pools],["universal.a"])
        self.assertEqual(pools[0]["members"],["a","partner","phase"])
        self.assertEqual(pools[0]["weight"],1)
        self.assertEqual(len(excluded),2)

    def test_enemy_and_night_pool_roles_are_distinct(self):
        pools,_=self.build({"a":actor("a",1),"b":actor("b",2,"enemy")})
        self.assertIn("night1",pools[0]["pools"])
        self.assertNotIn("night1",pools[1]["pools"])
        self.assertNotIn("enemy",pools[0]["pools"])

    def test_pre_boss_reservations_do_not_enter_general_enemy_or_boss_pools(self):
        defs = {id_: actor(id_, i + 1, "enemy") for i, id_ in enumerate(
            ("ror2.voidjailer", "sekiro.long_arm_centipede_giraffe", "ds3.crystal_lizard", "ds3.angel_pilgrim"))}
        pools, excluded = self.build(defs)
        self.assertFalse(pools)
        self.assertEqual(len(excluded), len(defs))
        self.assertTrue(all("pre-boss approaches" in e["reason"] for e in excluded))

    def test_independent_ordinary_species_can_spawn_outside_parent_fight(self):
        defs = {"boss": actor("boss", 1, companions=[dict(id="mob")]),
                "mob": actor("mob", 2, "enemy")}
        pools, excluded = self.build(defs)
        self.assertFalse(excluded)
        by_id = {e["canonical_registry"]: e for e in pools}
        self.assertEqual(set(by_id["boss"]["members"]), {"boss", "mob"})
        self.assertEqual(by_id["mob"]["members"], ["mob"])
        self.assertIn("enemy", by_id["mob"]["pools"])
        defs["boss"]["successor"] = dict(id="mob")
        pools, excluded = self.build(defs)
        self.assertEqual([e["canonical_registry"] for e in pools], ["boss"])
        self.assertIn("later phase", excluded[0]["reason"])

    def test_unlabelled_native_boss_corrections_are_not_normal_enemies(self):
        for model,correction in (("c2500",7740),("c3560",7740),("c4620",7750),("c4750",7758),("c4641",7767)):
            self.assertEqual(universal_pools.native_role(model,dict(spEffectID3=correction)),"boss")
        for correction in (7700,7710,7720,7730,7739):
            self.assertEqual(universal_pools.native_role("c4377",dict(spEffectID3=correction)),"enemy")
        self.assertEqual(universal_pools.native_role("c4750",dict(spEffectID3=7700),boss_models={"c4750"}),"boss")
        self.assertEqual(universal_pools.native_role("c0000",dict(spEffectID3=0)),"support")
        self.assertEqual(universal_pools.native_role("c5110",dict(spEffectID3=7777)),"support")

    def test_selection_and_emission_enforce_slot_roles(self):
        compiler=native.Compiler.__new__(native.Compiler);compiler.mode="universal"
        compiler.npcs={1:dict(spEffectID3=7700),2:dict(spEffectID3=7740)}
        compiler.boss_npcs={2};compiler.cfg={};compiler.defs={}
        enemy=dict(id="enemy",pools=["enemy","poi"],spawn=dict(stages=[dict(actors=[dict(id="enemy",count=1)])]))
        boss=dict(id="boss",pools=["boss","poi"],spawn=dict(stages=[dict(actors=[dict(id="boss",count=1)])]))
        part=dict(ModelName="c4377",NpcParamId=1)
        self.assertFalse(compiler.compatible(boss,[part],False,"camp",60))
        self.assertFalse(compiler.compatible(enemy,[part],True,"poi_boss",60))
        with self.assertRaisesRegex(ValueError,"role mismatch"):
            compiler.compile_encounter({},[part],boss,"ordinary",1,1,1)
        with self.assertRaisesRegex(ValueError,"role mismatch"):
            compiler.compile_encounter({},[dict(ModelName="c2500",NpcParamId=2)],enemy,"boss",1,1,1)
        compiler.boss_npcs.clear()
        self.assertFalse(compiler.is_boss_part(dict(ModelName="c4600",NpcParamId=2)),
                         "ordinary elite strength must not promote a mob slot to a boss")

    def test_duplicate_alias_is_not_an_extra_vote(self):
        pools,excluded=self.build({"a":actor("a",1),"alias":actor("alias",1)})
        self.assertEqual(len(pools),1)
        self.assertEqual(excluded[0]["reason"],"duplicate spawn composition")

    def test_enemy_with_boss_phase_or_companion_is_a_boss_encounter(self):
        for link in (dict(successor=dict(id="boss")),dict(companions=[dict(id="boss")])):
            pools,_=self.build({"root":actor("root",1,"enemy",**link),"boss":actor("boss",2)})
            self.assertEqual(len(pools),1)
            self.assertIn("boss",pools[0]["pools"])
            self.assertNotIn("enemy",pools[0]["pools"])

    def test_missing_phase_cannot_be_accepted_as_half_an_encounter(self):
        pools,excluded=self.build({"a":actor("a",1,successor=dict(id="missing"))})
        self.assertFalse(pools)
        self.assertIn("unavailable phase",excluded[0]["reason"])

    def test_later_phase_never_enters_a_pool_alone(self):
        # Owner rule: only first phases are lottery entries. With the first phase
        # unavailable, its phase 2 must not become an independent boss.
        defs={"p1":actor("p1",1,successor=dict(id="p2")),"p2":actor("p2",2),"other":actor("other",3)}
        controllers={id_:dict(controller_loaded=True,independent_combat=True) for id_ in defs}
        controllers["p1"]["controller_loaded"]=False
        pools,excluded=universal_pools.build_pools(defs,controllers)
        self.assertEqual([e["id"] for e in pools],["universal.other"])
        self.assertIn("later phase of p1",{x["registry"]:x["reason"] for x in excluded}["p2"])

    def test_custom_night_bosses_are_off_until_explicitly_allowed(self):
        rows=[dict(id="night.ornstein",name="Ornstein",category="night",pools=["night1"],status="IMPLEMENTED"),
              dict(id="night.ape_convention",name="The Ape Convention",category="night",pools=["night2"],status="IMPLEMENTED"),
              dict(id="field.eikthyr",name="Eikthyr",category="field_boss",pools=["field_boss"],status="IMPLEMENTED")]
        self.assertEqual(universal_pools.custom_night_bosses({},rows),([],[]))
        cfg=lambda include:dict(universal=dict(custom_night_bosses=dict(enabled=True,include=include)))
        self.assertEqual(universal_pools.custom_night_bosses(cfg([]),rows),([],[]))
        custom,skipped=universal_pools.custom_night_bosses(cfg(["night.ornstein","night.gone"]),rows)
        self.assertEqual([e["id"] for e in custom],["custom.night.ornstein"])
        self.assertEqual(custom[0]["pools"],["boss","night1"])
        self.assertEqual(custom[0]["weight"],1)
        self.assertEqual([s["encounter"] for s in skipped],["night.gone"])
        self.assertEqual(len(universal_pools.custom_night_bosses(cfg(["*"]),rows)[0]),2)
        # Never a field/POI boss: Night slots only.
        compiler=native.Compiler.__new__(native.Compiler);compiler.mode="universal";compiler.cfg={};compiler.defs={}
        custom[0]["spawn"]=dict(stages=[dict(actors=[dict(id="ds1.ornstein",count=1)])])
        self.assertFalse(compiler.compatible(custom[0],[{}],True,"poi_boss",60))

    def test_partial_actor_is_not_a_valid_tung_replacement_or_pool_member(self):
        d=actor("partial",1);d["status"]="PARTIAL"
        pools,excluded=self.build({"partial":d})
        self.assertFalse(pools)
        self.assertIn("status",excluded[0]["reason"])

    def test_universal_selection_ignores_workbook_ratings_and_weights(self):
        compiler=native.Compiler.__new__(native.Compiler);compiler.seed=123;compiler.mode="universal"
        entries=[dict(id="a",weight=0,difficulty=1000),dict(id="b",weight=99999,difficulty=1)]
        counts={"a":0,"b":0}
        for n in range(2000):
            e,w=compiler.select(entries,-1000,str(n));counts[e["id"]]+=1;self.assertEqual(w,1)
        self.assertTrue(850<counts["a"]<1150,counts)
        self.assertEqual(compiler.select(entries,0,"same"),compiler.select(list(reversed(entries)),100,"same"))

    def test_universal_slot_does_not_triple_day_actors_or_lottery_weight(self):
        compiler=native.Compiler.__new__(native.Compiler);compiler.mode="universal";compiler.seed=1
        compiler.is_boss_part=lambda part:False
        compiler.compile_encounter=lambda *args,**kwargs:args[3:6]
        records=compiler.compile_choices(dict(map="m60_00_00_00"),[{}],[dict(id="a")],"slot",5)
        self.assertEqual(len(records),1)
        self.assertEqual(records[0],("slot",0,5))

    def test_shifting_earth_alias_uses_its_real_native_flag_namespace(self):
        data=dict(Enemies=[dict(EntityData=dict(EntityID=1039100820))])
        self.assertEqual(native.map_prefix("m60_10_09_12",data),1039100000)
        data["Enemies"].append(dict(EntityData=dict(EntityID=1042370800)))
        self.assertIsNone(native.map_prefix("m60_10_09_12",data))


class CentralScalingTests(unittest.TestCase):
    def setUp(self):
        self.config=json.loads((ROOT/"data/scaling.json").read_text())
        self.base={100:dict(hp=100,spEffectID3=7740,spEffectID4=12345)}
        self.effects={7740:dict(maxHpRate=1.58,physicsAttackPowerRate=1.5),
                      7750:dict(maxHpRate=1.83,physicsAttackPowerRate=1.75),7700:dict(maxHpRate=1)}
        self.defs={"test":actor("test",200)}
        self.rows=[dict(param="NpcParam",id=200,copy_from=100,set={})]

    def run_generator(self):return normalize(self.rows,self.base,self.effects,self.defs,self.config)

    def test_template_bonus_is_removed_and_new_role_is_divided_out_once(self):
        rows,runtime=self.run_generator();npc=rows[0]["set"]
        self.assertEqual(npc["spEffectID3"],7750)
        self.assertLess(abs(npc["hp"]*1.83-100),1.0)
        correction=next(r for r in rows if r["param"]=="SpEffectParam")
        self.assertAlmostEqual(correction["set"]["physicsAttackPowerRate"]*1.75,1.0)
        self.assertNotIn("spEffectID4",npc)  # mechanic effect is not overwritten

    def test_raw_authored_input_is_unchanged_and_regeneration_cannot_compound(self):
        before=copy.deepcopy(self.rows)
        first=self.run_generator();second=self.run_generator()
        self.assertEqual(first,second);self.assertEqual(self.rows,before)

    def test_hp_and_attack_overrides_cover_native_attack_owner(self):
        self.config["characters"]["test"]=dict(effective_hp=1000,attack_multiplier=2)
        rows,runtime=self.run_generator()
        self.assertLess(abs(rows[0]["set"]["hp"]*1.83-1000),1)
        correction=next(r for r in rows if r["param"]=="SpEffectParam")
        self.assertAlmostEqual(correction["set"]["physicsAttackPowerRate"]*1.75,2)

    def test_conditional_context_is_not_a_second_mod_progression_factor(self):
        self.effects[7440]=dict(maxHpRate=1.3,bGameClearBonus=1)
        rows,runtime=self.run_generator()
        self.assertLess(abs(rows[0]["set"]["hp"]*1.83-100),1)
        self.assertIn(7440,runtime["effects"])

    def test_hd2_uses_the_same_role_normalization(self):
        self.defs["test"]["source_game"]="HELLDIVERS 2"
        rows,runtime=self.run_generator()
        self.assertLess(abs(rows[0]["set"]["hp"]*1.83-100),1)
        effect=next(r for r in rows if r["param"]=="SpEffectParam")
        self.assertAlmostEqual(effect["set"]["physicsAttackPowerRate"]*1.75,1)

    def test_phase_budget_counts_carried_health_once_and_fresh_bars_separately(self):
        fight = {"profiles": {"native": {"phases": 3, "name": "Native", "npcs": [10, 11]}},
                 "fights": {"root": {"profile": "native", "phases": 3}}}
        definitions = {"root": {"successor": {"id": "carried", "at_hp_ratio": .6, "carry_hp": True}},
                       "carried": {"successor": {"id": "fresh", "at_hp_ratio": .1}},
                       "fresh": {}}
        result = phase_targets(fight, definitions, definitions, {10: {"hp": 900}, 11: {"hp": 600}}, {})
        self.assertEqual(result["root"]["hp"], result["carried"]["hp"])
        self.assertAlmostEqual(result["root"]["hp"], 1000)
        self.assertEqual(result["fresh"]["hp"], 600)
        self.assertAlmostEqual(sum(m["hp"] * m["fraction"] for m in result.values()), 1500)

    def test_attack_measurement_follows_projectile_children_and_deduplicates_hits(self):
        attacks = Attacks({
            "BehaviorParam": {1: {"variationId": 10, "behaviorJudgeId": 20, "refType": 1, "refId": 30}},
            "Bullet": {30: {"atkId_Bullet": 40, "HitBulletID": 31}, 31: {"atkId_Bullet": 41, "HitBulletID": 30}},
            "AtkParam_Npc": {40: {"atkPhys": 100}, 41: {"atkPhys": 50, "atkFire": 150}},
        })
        self.assertEqual(attacks.strength(attacks.ids(10)), (150, 2))

    def test_source_area_conversion_is_not_removed_as_a_template_bonus(self):
        self.base[100]["spEffectID3"]=7150
        self.effects[7150]=dict(maxHpRate=6,physicsAttackPowerRate=3)
        rows,runtime=self.run_generator()
        self.assertLess(abs(rows[0]["set"]["hp"]*1.83-600),1)
        effect=next(r for r in rows if r["param"]=="SpEffectParam")
        self.assertAlmostEqual(effect["set"]["physicsAttackPowerRate"]*1.75,3)

    def test_tung_alias_cannot_hide_one_hp_override(self):
        self.defs={"encounter.tung_guest":actor("encounter.tung_guest",200),
                   "tung.tung_tung_tung_sahur":actor("tung.tung_tung_tung_sahur",200)}
        rows,runtime=self.run_generator()
        self.assertEqual(rows[0]["set"]["hp"],1)
        self.assertEqual(rows[0]["set"]["spEffectID3"],7700)
        self.assertEqual(len(runtime["records"]),1)

    def test_nonselectable_successor_gets_the_same_stat_normalization(self):
        self.defs["test"]["successor"]={"id":"phase"}
        self.defs["phase"]=actor("phase",201)
        self.defs["phase"]["spawnable"]=False
        self.rows.append(dict(param="NpcParam",id=201,copy_from=100,set={}))
        rows,runtime=self.run_generator()
        self.assertEqual(len(runtime["records"]),2)
        for r in runtime["records"]:
            self.assertEqual(r["target_effective_hp"],100)

    def test_bad_factor_fails_before_any_install(self):
        self.config["defaults"]["hp_multiplier"]=float("nan")
        with self.assertRaisesRegex(ValueError,"Invalid central scaling"):
            self.run_generator()


if __name__=="__main__":unittest.main()
