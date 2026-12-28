"""Health budgets must match phase contracts before they guide boss pairings."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
from night_encounters import HealthAudit, rating


class HealthBudgetTests(unittest.TestCase):
    def audit(self, defs, health):
        audit = HealthAudit.__new__(HealthAudit)
        audit.defs = defs
        audit.actor_hp = lambda id_: dict(registry=id_, effective_hp=health[id_])
        return audit

    def test_shared_hp_switch_does_not_double_the_fight(self):
        audit = self.audit({"a": {"successor": dict(id="b", at_hp_ratio=.65, carry_hp=True)}, "b": {}},
                           {"a": 1000, "b": 1000})
        hp, actors = audit.fight_hp(["a"])
        self.assertEqual(hp, 1000)
        self.assertEqual([a["damage_budget_hp"] for a in actors], [350, 650])

    def test_fresh_phase_bar_adds_its_actual_remaining_health(self):
        audit = self.audit({"a": {"successor": dict(id="b", at_hp_ratio=.5)}, "b": {}},
                           {"a": 1000, "b": 800})
        self.assertEqual(audit.fight_hp(["a"])[0], 1300)

    def test_companion_and_death_successor_are_both_required_health(self):
        audit = self.audit({"a": {"companions": [{"id": "c"}], "successor": {"id": "b"}},
                            "b": {}, "c": {}}, {"a": 1000, "b": 500, "c": 300})
        self.assertEqual(audit.fight_hp(["a"])[0], 1800)

    def test_missing_phase_health_is_not_silently_zero(self):
        audit = self.audit({"a": {"successor": {"id": "missing"}}}, {"a": 1000})
        with self.assertRaises(KeyError):
            audit.fight_hp(["a"])

    def test_health_outweighs_source_progression(self):
        self.assertGreater(rating(12000, 2)[0], rating(2000, 10)[0])

    def test_permanent_hp_effects_count_but_conditional_context_does_not(self):
        audit = HealthAudit.__new__(HealthAudit)
        audit.defs = {"a": {"spawn": {"npc_param": 1}}}
        fields = {("NpcParam", 1): dict(hp=1000, spEffectID3=2, spEffectID4=3),
                  ("SpEffectParam", 2): dict(maxHpRate=2, bGameClearBonus=0),
                  ("SpEffectParam", 3): dict(maxHpRate=9, bGameClearBonus=1)}
        audit.fields = lambda param, id_: fields[param, id_]
        self.assertEqual(audit.actor_hp("a")["effective_hp"], 2000)


if __name__ == "__main__":
    unittest.main()
