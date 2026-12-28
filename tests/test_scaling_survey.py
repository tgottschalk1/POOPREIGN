"""Telemetry analysis checks: keep unknowns and static/runtime evidence separate."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("survey", Path(__file__).resolve().parents[1]/"tools/scaling/survey.py")
survey = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(survey)


class ScalingSurveyTests(unittest.TestCase):
    def report(self, records, imported=()):
        return survey.summarize(records, {1: {"hp": 100, "spEffectID3": 7750}},
            {7750: {"maxHpRate": 1.83}, 19351: {"maxHpRate": 1.122, "bGameClearBonus": 1}}, imported)

    def actor(self, effects, **extra):
        return dict(type="actor", npc=1, effects=effects, max_hp=205, sequence=1, **extra)

    def test_declared_role_is_not_reported_as_a_dynamic_effect(self):
        report = self.report([self.actor([7750, 19351])])
        g = report["vanilla_groups"][0]
        self.assertEqual(g["watched_additional"], [19351])
        self.assertEqual(g["watched_declared"], [7750])
        self.assertEqual(g["observed_hp_ratio"], 2.05)
        self.assertEqual(g["nominal_static_rates"]["maxHpRate"], 1.83)
        self.assertTrue(next(e for e in g["active_stat_effects"] if e["id"] == 19351)["game_clear_bonus"])

    def test_unknown_effect_list_does_not_become_empty_membership(self):
        report = self.report([self.actor(None), self.actor([])])
        self.assertEqual(report["unreadable_effect_lists"], 1)
        self.assertEqual(len(report["vanilla_groups"]), 1)
        self.assertEqual(report["vanilla_groups"][0]["watched_declared_not_active"], [7750])

    def test_imported_and_replacement_npcs_are_excluded_from_native_evidence(self):
        self.assertEqual(self.report([self.actor([7750])], imported={1})["vanilla_groups"], [])
        self.assertEqual(self.report([self.actor([7750], native_registry="ds1.taurus_demon")])["vanilla_groups"], [])

    def test_restarting_recorder_cannot_reuse_previous_sweep_context(self):
        records = [dict(type="session"), dict(type="sweep", sequence=1, label="night",
                       context={"flags": {"7504": True}}), self.actor([7750]),
                   dict(type="session"), dict(type="sweep", sequence=1, label="day",
                       context={"flags": {"7500": True}}), self.actor([7750])]
        groups = self.report(records)["vanilla_groups"]
        self.assertEqual([(g["phase_from_flags"], g["labels"]) for g in groups],
                         [("day1", ["day"]), ("night1", ["night"])])

    def test_operator_label_is_not_evidence_for_phase_or_party_size(self):
        records = [dict(type="session", label="night2_3players"), self.actor([7750])]
        self.assertEqual(self.report(records)["vanilla_groups"][0]["phase_from_flags"], "unknown")

    def test_source_and_native_effect_field_capitalization(self):
        self.assertEqual(survey.static_effects({"spEffectId0": 7120, "spEffectID3": 7750,
                         "spEffectID4": -1, "spEffectID5": 0}), [7120, 7750])

    def test_partial_last_line_is_skipped_but_malformed_complete_line_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"survey.jsonl"
            path.write_text('{"type":"session"}\n{"type":', encoding="utf-8")
            self.assertEqual(list(survey.load_records(path)), [{"type": "session"}])
            path.write_text('{bad}\n', encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                list(survey.load_records(path))

    def test_unknown_npc_and_effect_ids_remain_reported(self):
        missing = self.actor([7750])
        missing["npc"] = 123
        report = self.report([missing, self.actor([7750, 999999])])
        self.assertEqual(report["missing_npcs"], {123: 1})
        self.assertEqual(report["unknown_effect_ids"], {999999: 1})

    def test_replacement_with_unknown_clone_id_is_not_a_missing_native_row(self):
        replacement = self.actor([7750], native_registry="minecraft.zombie")
        replacement["npc"] = 960000001
        self.assertEqual(self.report([replacement])["missing_npcs"], {})

    def test_effect_presence_does_not_replace_observed_hp_with_a_product(self):
        report = self.report([self.actor([7750, 19351])])
        group = report["vanilla_groups"][0]
        self.assertEqual(group["observed_max_hp"], 205)
        # Arithmetic predicts 205.326, but a member may not be contributing or could round differently.
        self.assertNotEqual(group["observed_max_hp"], 100 * 1.83 * 1.122)


if __name__ == "__main__":
    unittest.main()
