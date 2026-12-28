"""Workbook round trips, incomplete authoring and executable recipe boundaries."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import invasions


def definition(id_, **extra):
    return dict(id=id_, display_name=id_, source_game="Test", spawnable=True, status="PLAYABLE",
                spawn=dict(model="c8505", npc_param=68505000, think_param=68505000), **extra)


class InvasionTests(unittest.TestCase):
    def setUp(self):
        self.definitions = {id_: definition(id_) for id_ in ("minecraft.pillager", "minecraft.vindicator")}
        self.doc = invasions.defaults()

    def workbook(self, doc=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "invasions.xlsx"
        invasions.export_workbook(doc or self.doc, self.definitions, path)
        return path

    def test_defaults_are_not_automatic(self):
        result = invasions.compile_document(self.doc, self.definitions)
        self.assertEqual(len(result["entries"]), 1)
        self.assertFalse(result["entries"][0]["enabled"])
        self.assertEqual(result["entries"][0]["status"], "DRAFT")

    def test_exact_roundtrip_notes_and_source(self):
        e = self.doc["entries"][0]
        e["notes"] = "  exact owner notes\nSecond line / slash  "
        e["reward_notes"] = "=a reward idea, not a formula"
        e["mechanics_notes"] = "+literal text"
        e["waves"][0]["notes"] = " wave-specific notes\n "
        e["waves"][0]["actors"][0]["notes"] = " actor-specific notes "
        result = invasions.import_workbook(self.workbook(), self.definitions, self.doc)
        self.assertEqual(result, self.doc)

    def test_blank_draft_preserves_unresolved_idea(self):
        draft = deepcopy(self.doc["entries"][0])
        draft.update(id="invasion.future", name="Future invasion", waves=[], notes="not designed yet")
        self.doc["entries"].append(draft)
        result = invasions.import_workbook(self.workbook(), self.definitions, self.doc)
        self.assertEqual(result["entries"][1], draft)
        self.assertEqual(len(invasions.compile_document(result, self.definitions)["entries"]), 1)

    def test_ready_rejects_missing_actor_count(self):
        e = self.doc["entries"][0]
        e.update(status="READY", enabled=True)
        e["waves"][0]["actors"][0]["count"] = None
        with self.assertRaisesRegex(ValueError, "READY but incomplete"):
            invasions.compile_document(self.doc, self.definitions)

    def test_missing_enemy_retained_in_draft(self):
        self.doc["entries"][0]["waves"][0]["actors"][0]["id"] = "future.enemy"
        result = invasions.import_workbook(self.workbook(), self.definitions, self.doc)
        self.assertEqual(result["entries"][0]["waves"][0]["actors"][0]["id"], "future.enemy")
        self.assertEqual(invasions.compile_document(result, self.definitions)["entries"], [])

    def test_actor_budget_cannot_silently_drop_enemies(self):
        e = self.doc["entries"][0]
        e.update(status="READY", enabled=True)
        e["waves"][0]["actors"][0]["count"] = 25
        with self.assertRaisesRegex(ValueError, "25 source-family bodies"):
            invasions.compile_document(self.doc, self.definitions)

    def test_source_phases_and_companions_count(self):
        self.definitions["minecraft.pillager"]["successor"] = dict(id="phase")
        self.definitions["phase"] = definition("phase")
        self.definitions["minecraft.pillager"]["companions"] = [dict(id="companion")]
        self.definitions["companion"] = definition("companion")
        result = invasions.compile_document(self.doc, self.definitions)
        e = result["entries"][0]
        self.assertEqual(e["graph"]["required_member_counts"]["minecraft.pillager"],
                         {"minecraft.pillager": 1, "phase": 1, "companion": 1})
        self.assertEqual(e["graph"]["segments"][0]["family_cost"], 12)

    def test_source_cycles_and_helpers_block(self):
        self.definitions["minecraft.pillager"]["successor"] = dict(id="minecraft.pillager")
        self.assertIn("Cyclic", invasions.validate(self.doc, self.definitions)["invasion.example_pillagers"][0])
        self.definitions["minecraft.pillager"].pop("successor")
        self.definitions["minecraft.pillager"]["encounter_role"] = "summon"
        self.assertIn("helper", invasions.validate(self.doc, self.definitions)["invasion.example_pillagers"][0])

    def test_formula_in_numeric_field_rejected(self):
        from openpyxl import load_workbook
        path = self.workbook()
        wb = load_workbook(path)
        wb["Waves"]["E2"] = "=2+2"
        wb.save(path)
        with self.assertRaisesRegex(ValueError, "formulas are not supported"):
            invasions.import_workbook(path, self.definitions, self.doc)

    def test_new_owner_row_and_multiple_enemies(self):
        from openpyxl import load_workbook
        path = self.workbook()
        wb = load_workbook(path)
        ws = wb["Invasions"]
        values = ["new_raid", "My raid", "READY", "Yes", 2, "2", 3, None, 1, 10, 14, 5, "my description", "", "", "my notes"]
        for column, value in enumerate(values, 1):
            ws.cell(3, column, value)
        ws = wb["Waves"]
        for column, value in enumerate(["new_raid", 1, 0, "minecraft.pillager", 3, "exact enemy note", "first wave"], 1):
            ws.cell(4, column, value)
        for column, value in enumerate(["new_raid", 1, 0, "minecraft.vindicator", 1, "", "first wave"], 1):
            ws.cell(5, column, value)
        wb.save(path)
        result = invasions.import_workbook(path, self.definitions, self.doc)
        e = invasions.compile_document(result, self.definitions)["entries"][1]
        self.assertEqual(e["id"], "invasion.new_raid")
        self.assertEqual(e["days"], [2])
        self.assertEqual(sum(a["count"] for a in e["graph"]["segments"][0]["actors"]), 4)

    def test_duplicate_ids_and_inconsistent_wave_delays_rejected(self):
        self.doc["entries"].append(deepcopy(self.doc["entries"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            invasions.validate(self.doc, self.definitions)

    def test_bad_schedule_and_bool_count_rejected(self):
        self.doc["schedule"][0]["interval_min_s"] = 500
        with self.assertRaisesRegex(ValueError, "minimum exceeds maximum"):
            invasions.validate(self.doc, self.definitions)
        self.doc = invasions.defaults()
        e = self.doc["entries"][0]
        e["status"] = "READY"
        e["waves"][0]["actors"][0]["count"] = True
        with self.assertRaisesRegex(ValueError, "finite number"):
            invasions.validate(self.doc, self.definitions)

    def test_ready_does_not_execute_freeform_notes(self):
        e = self.doc["entries"][0]
        e.update(status="READY", enabled=True, mechanics_notes="Make everything invisible", reward_notes="Give a million runes")
        result = invasions.compile_document(self.doc, self.definitions)["entries"][0]
        self.assertEqual(result["mechanics_notes"], e["mechanics_notes"])
        self.assertNotIn("rewards", result["graph"])
        self.assertNotIn("effects", result["graph"])

    def test_extra_enemy_inherits_wave_metadata_when_blank(self):
        from openpyxl import load_workbook
        path = self.workbook()
        wb = load_workbook(path)
        ws = wb["Waves"]
        for column, value in enumerate(["example_pillagers", 2, None, "minecraft.pillager", 1, "extra guard", None], 1):
            ws.cell(4, column, value)
        wb.save(path)
        result = invasions.import_workbook(path, self.definitions, self.doc)
        wave = result["entries"][0]["waves"][1]
        self.assertEqual(wave["delay_s"], 5)
        self.assertEqual(wave["notes"], "Reinforcements")
        self.assertEqual(len(wave["actors"]), 2)

    def test_linked_fight_and_independent_phase_need_adapter(self):
        d = self.definitions["minecraft.pillager"]
        d["linked_companion"] = dict(id="minecraft.vindicator")
        self.assertIn("dedicated event adapter", invasions.validate(self.doc, self.definitions)["invasion.example_pillagers"][0])
        d.pop("linked_companion")
        d["encounter_role"] = "phase"
        self.assertIn("not an independent", invasions.validate(self.doc, self.definitions)["invasion.example_pillagers"][0])


if __name__ == "__main__":
    unittest.main()
