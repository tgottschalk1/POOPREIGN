"""Economic regressions: identity-based payouts, phase ownership and native anchors."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools/poopreign"))
from rune_rewards import RuneRewards


def actor(id_, rating, role="enemy", **extra):
    return dict(id=id_, display_name=id_, native_assets=True, native_ai=True,
                status="PLAYABLE", spawnable=True, kind=role,
                spawn=dict(model="c"+id_, npc_param=int(id_), think_param=int(id_)),
                spawn_difficulty=dict(rating=rating, role=role, source_progression="fixture", basis="fixture"), **extra)


def member(id_, after=None, required=True):
    return dict(registry=id_, after=after, required=required)


class RuneRewardTests(unittest.TestCase):
    def setUp(self):
        self.policy=RuneRewards({"enemy":50,"boss":500}, {})

    def test_rating_and_role_determine_amount_without_placement_data(self):
        definitions={str(n):actor(str(n),n) for n in range(1,11)}
        rewards=[self.policy.allocate([member(str(n))],definitions)[0][0] for n in range(1,11)]
        self.assertEqual(rewards,[n*50 for n in range(1,11)])
        definitions["5"]["spawn_difficulty"]["role"]="boss"
        self.assertEqual(self.policy.allocate([member("5")],definitions)[0],[2500])

    def test_repeated_enemies_each_pay_full_amount(self):
        definitions={"1":actor("1",7)}
        self.assertEqual(self.policy.allocate([member("1") for _ in range(50)],definitions)[0],[350]*50)

    def test_successors_pay_once_and_use_highest_phase_rating(self):
        definitions={"1":actor("1",4,"boss",successor=dict(id="2")),"2":actor("2",7,"boss")}
        amounts,_=self.policy.allocate([member("1"),member("2",0)],definitions)
        self.assertEqual(amounts,[0,3500])

    def test_companion_with_same_activation_parent_is_a_separate_combatant(self):
        definitions={"1":actor("1",4,"boss",successor=dict(id="2")),
                     "2":actor("2",7,"boss"),"3":actor("3",2)}
        amounts,_=self.policy.allocate([member("1"),member("3",0),member("2",0)],definitions)
        self.assertEqual(amounts,[0,100,3500])

    def test_optional_summons_pay_zero_without_diluting_boss_reward(self):
        definitions={"1":actor("1",8,"boss"),"2":actor("2",10,"boss")}
        amounts,_=self.policy.allocate([member("1"),member("2",required=False)],definitions)
        self.assertEqual(amounts,[4000,0])

    def test_missing_or_held_rating_is_rejected(self):
        definition=actor("1",5)
        definition.pop("spawn_difficulty")
        with self.assertRaisesRegex(ValueError,"missing spawn difficulty"):
            self.policy.allocate([member("1")],{"1":definition})
        definition=actor("1",5)
        definition["spawn_difficulty"]["integration_hold"]=True
        with self.assertRaisesRegex(ValueError,"pending integration"):
            self.policy.allocate([member("1")],{"1":definition})

    def test_native_calibration_deduplicates_aliases_and_ignores_zero_rewards(self):
        definitions={"1":actor("1",2),"2":actor("2",4),"3":actor("3",5,"boss"),
                     "4":actor("4",10,"boss"),"5":actor("5",9,"boss")}
        definitions["alias"]=copy.deepcopy(definitions["1"])
        definitions["alias"]["id"]="alias"
        controllers={k:dict(controller_loaded=True,independent_combat=True) for k in definitions}
        npcs={1:dict(getSoul=100),2:dict(getSoul=200),3:dict(getSoul=2500),4:dict(getSoul=5000),5:dict(getSoul=0)}
        expand=lambda entry:[member(entry["canonical_registry"])]
        policy=dict(schema=1,method="native_median_runes_per_rating",role_multipliers=dict(enemy=1,boss=1))
        calibrated=RuneRewards.calibrate(definitions,controllers,npcs,{},expand,policy)
        self.assertEqual(calibrated.rates,dict(enemy=50,boss=500))
        self.assertEqual(len(calibrated.receipt["native_reference_samples"]),4)

    def test_compiled_rewards_do_not_depend_on_replaced_slot_runes(self):
        # Use the real compiler/event fixture, then change only the old slot's
        # rune award. Both compilations must emit the identical new actor award.
        from test_poopreign_native import NativeEventTests
        fixture=NativeEventTests()
        _,a=fixture.compile_night(1,slot_runes=1)
        _,b=fixture.compile_night(2,slot_runes=999999)
        self.assertEqual(a["reward_budget"],b["reward_budget"])
        self.assertEqual(a["reward_budget"],500)

    def test_compiled_phase_rows_and_loot_preserve_separate_ownership(self):
        from test_poopreign_native import NativeEventTests
        fixture=NativeEventTests()
        _,record=fixture.compile_night(1)
        self.assertEqual(record["rune_rewards"][0]["terminal"],1)
        self.assertEqual(record["rune_rewards"][0]["base_runes"],500)
        rows=fixture.last_compiler.rows
        self.assertEqual([row["set"]["getSoul"] for row in rows],[0,500])
        self.assertTrue(all(row["set"]["isSoulGetByBoss"]==0 for row in rows))

    def test_custom_final_combatants_now_earn_runes_too(self):
        from test_custom_nightlords import NativeTests, design, stage, actor as authored_actor
        compiler,_,_=NativeTests().compile(design([stage([authored_actor("a"),authored_actor("b")])]))
        self.assertEqual(sum(r["set"].get("getSoul",0) for r in compiler.rows),1000)


if __name__=="__main__":
    unittest.main()
