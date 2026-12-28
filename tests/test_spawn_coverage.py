"""Coverage audit must not mistake drafts, reserves, or helpers for live routes."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import audit_spawn_coverage as coverage


class SpawnCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = coverage.audit()
        cls.rows = {r["id"]: r for r in cls.report["rows"]}

    def test_every_registry_identity_has_one_row_and_2d_fights_are_excluded(self):
        self.assertEqual(len(self.rows), len(self.report["rows"]))
        self.assertTrue(set(coverage.universal_pools.definitions()) <= self.rows.keys())
        for path in (ROOT / "data/arenas").glob("*.json"):
            self.assertNotIn(json.loads(path.read_text())["id"], self.rows)

    def test_disabled_example_is_not_claimed_as_an_invasion_route(self):
        for row in self.rows.values():
            self.assertNotIn("Enabled invasion: Example Pillager Raid", row["routes"])
        for id_, row in self.rows.items():
            if id_.startswith("hd2."):
                self.assertEqual(row["coverage"], "Invasion reserved")

    def test_reserved_night_waves_are_not_active_just_because_they_have_designs(self):
        for id_ in ("sekiro.long_arm_centipede_giraffe", "ds3.crystal_lizard", "ds3.angel_pilgrim"):
            self.assertEqual(self.rows[id_]["coverage"], "Pre-night reserved")
            self.assertFalse(self.rows[id_]["routes"])

    def test_known_placement_conflicts_are_visible(self):
        self.assertIn("open-arena", self.rows["ror2.grandparent"]["issue"])
        self.assertTrue(self.rows["ds3.sulyvahns_beast"]["routes"])
        self.assertEqual(self.rows["ds3.sulyvahns_beast"]["issue"], "")
        self.assertIn("field_boss", self.rows["ds1.sif"]["roles"])
        self.assertIn("PARTIAL", self.rows["ds1.sif"]["issue"])
        self.assertEqual(self.rows["ror2.voidjailer"]["coverage"], "Pre-night reserved")
        self.assertTrue(any("Voidling" in a for a in self.rows["ror2.voidjailer"]["assignments"]))

    def test_castle_pontiff_and_phase_summons_are_accounted_for(self):
        self.assertTrue(self.rows["ds3.pontiff_sulyvahn"]["routes"])
        self.assertIn("ds3.pontiff_sulyvahn", self.rows["ds3.pontiff_clone"]["parents"])
        self.assertIn("ds3.abyss_watchers", self.rows["ds3.abyss_watcher_add"]["parents"])
        self.assertNotEqual(self.rows["ds3.pontiff_clone"]["coverage"], "Needs placement review")

    def test_fixed_ordinary_species_and_serpent_have_routes(self):
        for id_ in ("ror2.imp", "ror2.jellyfish", "ds2.charredloyceknight", "er.rykard.serpent", "ds3.crystal_sage"):
            self.assertTrue(self.rows[id_]["routes"], id_)

    def test_review_workbook_contains_filterable_separate_rosters(self):
        from openpyxl import load_workbook
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.xlsx"
            coverage.export(self.report, path)
            workbook = load_workbook(path, read_only=True)
            try:
                self.assertEqual(workbook["All imports"].max_row - 1,
                                 sum(r["origin"] == "import" for r in self.rows.values()))
                self.assertIn("Flagged imports", workbook.sheetnames)
                self.assertIn("Group viability", workbook.sheetnames)
                self.assertNotIn("2D arenas", workbook.sheetnames)
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
