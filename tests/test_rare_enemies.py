"""Keep globally rare actors out of normal draws without bypassing slot safety."""
import copy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import native_encounters
from rare_enemies import RareEnemyPolicy


TUNG = dict(id="universal.tung", canonical_registry="tung.tung_tung_tung_sahur", pools=["enemy", "poi", "roaming"])
NORMAL = dict(id="ordinary", canonical_registry="normal", pools=["enemy", "poi", "roaming"])
CONFIG = dict(enabled=True, entries=[dict(registry="tung.tung_tung_tung_sahur", aliases=["encounter.tung_guest"], probability_per_enemy_slot=.0001)])


def rng(value):
    return SimpleNamespace(random=lambda: value)


class RareEnemyTests(unittest.TestCase):
    def setUp(self):
        self.policy = RareEnemyPolicy(copy.deepcopy(CONFIG))

    def test_exact_rare_chance_boundary(self):
        self.assertEqual(self.policy.draw([TUNG], rng(.0000999))[0], TUNG)
        self.assertIsNone(self.policy.draw([TUNG], rng(.0001))[0])

    def test_normal_weighted_draw_cannot_pick_tung_or_its_alias(self):
        alias = dict(TUNG, id="alias", canonical_registry="encounter.tung_guest")
        self.assertEqual(self.policy.ordinary([TUNG, alias, NORMAL]), [NORMAL])

    def test_aliases_do_not_double_the_rare_probability(self):
        alias = dict(TUNG, id="alias", canonical_registry="encounter.tung_guest")
        self.assertIsNone(self.policy.draw([TUNG, alias], rng(.00015))[0])

    def test_explicit_authored_recipe_keeps_its_counts(self):
        explicit = dict(TUNG, authored_custom=True)
        self.assertEqual(self.policy.ordinary([explicit]), [explicit])

    def test_rare_policy_never_promotes_actor_to_boss_slot(self):
        self.assertIsNone(self.policy.draw([dict(TUNG, pools=["boss"])], rng(0))[0])

    def test_invalid_or_accidentally_common_chance_is_rejected(self):
        for chance in (True, 0, -.1, float("nan"), .1):
            config = copy.deepcopy(CONFIG)
            config["entries"][0]["probability_per_enemy_slot"] = chance
            with self.assertRaises(ValueError):
                RareEnemyPolicy(config)

    def compiler(self):
        c = native_encounters.Compiler.__new__(native_encounters.Compiler)
        c.mode = "universal"
        c.rare_enemy_policy = self.policy
        c.rare_enemy_entries = [TUNG]
        c.rng = lambda key: rng(0)
        c.spawn_policy = SimpleNamespace(location=lambda *a, **kw: "starter_camp_church",
                                        draw=lambda entries, loc, r: (entries[0], 1))
        c.compatible = lambda *a: True
        c.single_script_safe = lambda *a: False
        return c

    def test_global_roll_bypasses_theme_and_rating_bands(self):
        c = self.compiler()
        # The themed local group contains only NORMAL. TUNG comes from the
        # separate global pool and never asks the site's rating band for entry.
        c.spawn_policy.draw = lambda *a: self.fail("Rare hit should bypass the normal band draw")
        picked, chance = c.select_at([NORMAL], [{}], 1, "slot", "m32_00_00_00")
        self.assertEqual(picked, TUNG)
        self.assertEqual(chance, .0001)

    def test_boss_and_script_owned_slots_keep_their_contracts(self):
        c = self.compiler()
        self.assertEqual(c.select_at([NORMAL], [{}], 1, "slot", "m32_00_00_00", boss=True)[0], NORMAL)
        self.assertEqual(c.select_at([NORMAL], [{}], 1, "slot", "m32_00_00_00", inplace=True)[0], NORMAL)

    def test_physical_incompatibility_cannot_be_overridden(self):
        c = self.compiler()
        c.compatible = lambda *a: False
        self.assertEqual(c.select_at([NORMAL, TUNG], [{}], 1, "slot", "m32_00_00_00")[0], NORMAL)


if __name__ == "__main__":
    unittest.main()
