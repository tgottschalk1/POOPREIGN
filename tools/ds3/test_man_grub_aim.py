"""Offline coverage for the narrow Man-Grub candidate and launch-aim inventory."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bullet_chain_audit as audit
import ds3_params
import sekiro_params


class ManGrubAim(unittest.TestCase):
    def test_spell_variant_wins_over_earlier_melee_clip(self):
        def animation(clip, judge):
            return {"id": clip, "events": [{"type": 2, "start": 2.5,
                                          "params": {"Behavior Judge ID": str(judge)}}]}
        source = [animation(3000, 10), animation(2003000, 110)]
        self.assertEqual(audit.judges(source, 2003000), [(2, 110, 2.5)])
        self.assertEqual(audit.judges(source[:1], 2003000), [(2, 10, 2.5)])

    def test_new_conversion_preserves_damage_links_and_source_launch(self):
        source = {"atkId_Bullet": -1, "initVellocity": 9, "maxVellocity": 9,
                  "life": 5, "dist": 20, "hitRadius": .1, "homingAngle": 0,
                  "hormingStopRange": 0, "homingAngleX": -1, "isPenetrate": 0,
                  "lockShootLimitAng": 45, "shootAngle": 0, "shootAngleXZ": 0}
        tables = {"Bullet": {2180110: source, 2180111: source}, "AtkParam_Npc": {}}
        rows = []
        with patch.object(sekiro_params, "table", side_effect=lambda name: tables[name]), \
             patch.object(sekiro_params, "ATK_BASE", 1200000000):
            ds3_params.bullet_rows(2180110, rows, set())
            ds3_params.bullet_rows(2180111, rows, set())
        bullets = {r["source_bullet"]: r for r in rows if r["param"] == "Bullet"}
        candidate = bullets[2180110]
        self.assertEqual(candidate["id"], 1202180110)
        self.assertEqual(candidate["set"]["homingAngleX"], 900)
        self.assertEqual(candidate["set"]["hormingStopRange"], .3)
        for key in ("life", "dist", "initVellocity", "lockShootLimitAng", "shootAngle", "shootAngleXZ"):
            self.assertEqual(candidate["set"][key], source[key])
        self.assertEqual(bullets[2180111]["set"]["homingAngle"], 0)
        self.assertEqual(bullets[2180111]["set"]["homingAngleX"], -1)
        self.assertFalse(ds3_params.apply_bullet_aim_override(candidate))
        other_game = copy.deepcopy(candidate)
        other_game["source_game"] = "DS2"
        other_game["set"]["homingAngleX"] = 0
        self.assertFalse(ds3_params.apply_bullet_aim_override(other_game))

    def test_inventory_distinguishes_children_stationary_and_inert_search(self):
        def bullet(i, **settings):
            return {"param": "Bullet", "id": 1100000000 + i, "source_bullet": i,
                    "set": {"initVellocity": 9, "homingAngle": 0, **settings}}
        rows = [bullet(10), bullet(11, homingAngle=900, autoSearchNPCThinkID=69990103,
                                  isEnableAutoHoming=1, nolockTargetDist=-1, dist=0),
                bullet(12, initVellocity=0), bullet(13, HitBulletID=1100000014), bullet(14),
                bullet(15, homingAngle=900, autoSearchNPCThinkID=69990103,
                       isEnableAutoHoming=1, nolockTargetDist=150)]
        source = {i: {"lockShootLimitAng": 45, "homingAngle": 0} for i in range(10, 16)}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "c6329.json"
            path.write_text(json.dumps({"rows": rows}))
            result = {r["source_bullet"]: r for r in audit.launch_aim_rows([path], source)}
        self.assertTrue(result[10]["aim_missing"])
        self.assertTrue(result[11]["aim_missing"])
        self.assertEqual(result[12]["kind"], "stationary")
        self.assertFalse(result[12]["aim_missing"])
        self.assertEqual(result[14]["kind"], "child")
        self.assertFalse(result[14]["aim_missing"])
        self.assertFalse(result[15]["aim_missing"])


if __name__ == "__main__":
    unittest.main()
