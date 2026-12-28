"""Global NPC ally-hit policy and the source-map Taurus jump regression."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools/poopreign"))
import combat_policy as policy


class CombatPolicyTests(unittest.TestCase):
    def test_existing_hostiles_unify_without_changing_players_allies_or_neutrals(self):
        tables={"NpcParam":{i:dict(teamType=t,hp=100) for i,t in enumerate((1,2,8,0,6,7,48,80))}}
        rows=policy.enforce([],tables)
        self.assertEqual({r["id"] for r in rows},{5,6,7})
        self.assertTrue(all(r["set"]==dict(teamType=6) and r["amend_existing"] for r in rows))

    def test_npc_attacks_and_chained_bullets_cannot_bypass_ally_filter(self):
        tables={"AtkParam_Npc":{1:dict(friendlyTarget=1,opposeTarget=1,atkPhys=999)},
                "Bullet":{2:dict(isHitBothTeam=1,HitBulletID=3),3:dict(isHitBothTeam=1,HitBulletID=-1)},
                "AtkParam_Pc":{4:dict(friendlyTarget=1)}}
        original=deepcopy(tables)
        rows=policy.enforce([],tables)
        self.assertEqual(tables,original)
        changes={(r["param"],r["id"]):r["set"] for r in rows}
        self.assertEqual(changes["AtkParam_Npc",1],dict(friendlyTarget=0))
        self.assertEqual(changes["Bullet",2],dict(isHitBothTeam=0))
        self.assertEqual(changes["Bullet",3],dict(isHitBothTeam=0))
        self.assertNotIn(("AtkParam_Pc",4),changes)

    def test_new_imports_and_derived_helpers_are_normalized(self):
        rows=[dict(param="NpcParam",id=11,copy_from=1,set=dict(hp=500)),
              dict(param="NpcParam",id=12,copy_from=11,set=dict(getSoul=0)),
              dict(param="AtkParam_Npc",id=21,copy_from=2,set=dict(atkPhys=400)),
              dict(param="Bullet",id=31,copy_from=3,set=dict(isHitBothTeam=1))]
        tables={"NpcParam":{1:dict(teamType=48)},"AtkParam_Npc":{2:dict(friendlyTarget=1)},"Bullet":{3:dict(isHitBothTeam=1)}}
        result=policy.enforce(rows,tables)
        self.assertEqual(result[0]["set"]["teamType"],6)
        self.assertEqual(result[1]["set"]["teamType"],6)
        self.assertEqual(result[2]["set"]["friendlyTarget"],0)
        self.assertEqual(result[3]["set"]["isHitBothTeam"],0)
        self.assertEqual(rows[0]["set"],dict(hp=500))
        self.assertEqual(policy.enforce(result,tables),result)

    def test_taurus_has_no_source_map_ledge_jump_in_combat(self):
        ai=json.loads((ROOT/"bosses/DarkSouls1/TaurusDemon/ai.json").read_text())
        self.assertNotIn("leap",ai)
        self.assertFalse({"3008","3009"}&set(ai["attacks"]))
        self.assertTrue(all(not {"3008","3009"}&set(b["weights"]) for b in ai["bands"]))
        self.assertEqual(ai["attacks"]["3002"]["combo"],3003)


if __name__=="__main__":unittest.main()
