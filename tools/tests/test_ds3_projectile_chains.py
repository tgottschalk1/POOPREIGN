"""Regressions for harmless DS3 carriers losing their damaging descendants."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ds3"))
import ds3_params
import sekiro_params


class ProjectileChains(unittest.TestCase):
    def test_interval_and_expiry_graph_including_cycle(self):
        # Carrier -> timed archer -> arrow; arrow expires into a blast, whose
        # timed link closes a cycle. All links must retain the private namespace.
        bullets = {
            10: {"atkId_Bullet": -1, "intervalCreateBulletId": 20, "intervalCreateTimeMin": .1, "intervalCreateTimeMax": .2},
            20: {"atkId_Bullet": -1, "HitBulletID": 30},
            30: {"atkId_Bullet": 50, "HitBulletID": 40, "initVellocity": 30, "isInheritSpeedToChild": 1},
            40: {"atkId_Bullet": 51, "intervalCreateBulletId": 10},
        }
        tables = {"Bullet": bullets, "AtkParam_Npc": {50: {"atkMag": 200}, 51: {"atkFire": 300}}}
        rows, done = [], set()
        with patch.object(sekiro_params, "table", side_effect=lambda name: tables[name]), \
             patch.object(sekiro_params, "bullet_rows", ds3_params.bullet_rows), \
             patch.object(sekiro_params, "ATK_BASE", 1100000000):
            result = ds3_params.bullet_rows(10, rows, done)
        self.assertEqual(result, 1100000010)
        built = {r["id"]: r["set"] for r in rows if r["param"] == "Bullet"}
        self.assertEqual(len(built), 4)
        self.assertEqual(built[1100000010]["intervalCreateBulletId"], 1100000020)
        self.assertEqual(built[1100000010]["intervalCreateTimeMax"], .2)
        self.assertEqual(built[1100000020]["HitBulletID"], 1100000030)
        self.assertEqual(built[1100000030]["HitBulletID"], 1100000040)
        self.assertEqual(built[1100000040]["intervalCreateBulletId"], result)
        self.assertEqual(built[1100000030]["isInheritSpeedToChild"], 1)
        self.assertEqual({r["id"] for r in rows if r["param"] == "AtkParam_Npc"}, {1100000050, 1100000051})

    def test_missing_interval_child_is_reported(self):
        tables = {"Bullet": {10: {"atkId_Bullet": -1, "intervalCreateBulletId": 99}}, "AtkParam_Npc": {}}
        with patch.object(sekiro_params, "table", side_effect=lambda name: tables[name]):
            with self.assertRaisesRegex(ValueError, "missing interval child 99"):
                ds3_params.bullet_rows(10, [], set())


if __name__ == "__main__":
    unittest.main()
