"""Offline formula invariants. Run directly, optionally against a staged runtime."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from scaling.formula import budget, allocate, progression

RUNTIME = Path(sys.argv.pop()) if len(sys.argv) > 1 and sys.argv[-1].endswith(".json") else None


class FormulaTests(unittest.TestCase):
    def setUp(self):
        self.policy = dict(match_clamp=[.6, 1.6], progression_base=.8, progression_slope=.5)

    def test_anchor_compression_and_progression_endpoints(self):
        low, anchor = budget(1, 1000, 0, self.policy)
        high, _ = budget(1000000, 1000, 1, self.policy)
        self.assertAlmostEqual(anchor, (600 * 1000) ** .5)
        self.assertAlmostEqual(low, anchor * .8)
        self.assertAlmostEqual(high, (1600 * 1000) ** .5 * 1.3)

    def test_explicit_owner_anchor_wins(self):
        hp, anchor = budget(5000, 1000, 1, self.policy, explicit=True)
        self.assertEqual(anchor, 5000)
        self.assertEqual(hp, 6500)

    def test_pressure_adjustment_does_not_change_progression(self):
        p, _ = progression("x", {}, {"x": dict(progression_rating=1, rating=10, source_progression="opening")}, {})
        self.assertEqual(p, 0)
        p, evidence = progression("unknown", {}, {}, {})
        self.assertIsNone(p)
        self.assertEqual(evidence["status"], "unresolved")

    def test_carried_pool_and_fresh_bar_conserve_budget(self):
        phases = {"a": dict(fight="a", fraction=.4), "b": dict(fight="a", fraction=.5),
                  "c": dict(fight="a", fraction=1)}
        defs = {"a": dict(spawn=dict(npc_param=1), successor=dict(id="b", carry_hp=True)),
                "b": dict(spawn=dict(npc_param=2), successor=dict(id="c")), "c": dict(spawn=dict(npc_param=3))}
        targets = {k: dict(hp=10, fight_hp=1500) for k in phases}
        allocate(targets, phases, {"fights": {"a": {}}}, defs, {1: dict(hp=1000), 2: dict(hp=9999), 3: dict(hp=600)}, {})
        self.assertEqual(targets["a"]["hp"], targets["b"]["hp"])
        self.assertAlmostEqual(sum(targets[k]["hp"] * v["fraction"] for k, v in phases.items()), 1500)

    def test_composition_splits_one_budget_and_absent_actor_cannot_consume_it(self):
        fight = {"fights": {}, "compositions": {"a": dict(members={"a": 2, "b": 1}, basis="source ratio")}}
        targets = {k: dict(hp=900, fight_hp=900) for k in ["a", "b"]}
        defs = {"a": dict(spawn=dict(npc_param=1)), "b": dict(spawn=dict(npc_param=2))}
        allocate(targets, {}, fight, defs, {1: dict(hp=1), 2: dict(hp=1)}, {})
        self.assertEqual([targets[k]["hp"] for k in ["a", "b"]], [600, 300])
        allocate(targets, {}, fight, defs, {1: dict(hp=1)}, {})
        self.assertEqual(targets["a"]["hp"], 900)
        self.assertEqual(targets["a"]["missing_members"], ["b"])

    @unittest.skipUnless(RUNTIME, "provide a staged scaling_runtime.json for integration checks")
    def test_staged_contracts(self):
        runtime = json.loads(RUNTIME.read_text())
        rows = runtime["matchups"]
        for k, r in rows.items():
            fm = r.get("formula", {})
            if fm.get("policy") == "preserved exception":
                self.assertAlmostEqual(r["target_hp"], fm["old_hp"], places=3, msg=k)
            if fm.get("ratio"):
                self.assertEqual(fm["review"], fm["ratio"] > 2 or fm["ratio"] < .5, k)
        for root in json.loads((ROOT / "data/scaling_fights.json").read_text())["fights"]:
            members = [r for r in rows.values() if r.get("phase", {}).get("fight") == root
                       and r.get("formula", {}).get("policy") == "tier/progression"
                       and not r["formula"].get("shared_npc_owner")]
            if members:
                self.assertAlmostEqual(sum(r["target_hp"] * r["phase"]["fraction"] for r in members),
                    members[0]["formula"]["fight_hp"], delta=.01, msg=root)
        for k in ["ds3.ringed_knight_sword", "ds3.ringed_knight_spear", "ds3.ringed_knight_greatswords"]:
            self.assertEqual(rows[k]["reference"], "c2500")
        self.assertGreater(rows["ds1.gwyn"]["target_hp"], rows["ds1.gwyn"]["formula"]["old_hp"] * 2)
        self.assertGreater(rows["ds3.crystal_lizard"]["target_hp"], 1500)


if __name__ == "__main__":
    unittest.main()
