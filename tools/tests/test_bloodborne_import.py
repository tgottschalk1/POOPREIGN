"""Bloodborne import units that run without game data: param rows (synthetic Bloodborne-shaped tables, not game data),
the hk2014 layout invariants, the PSF reader / writer and the TAE event map."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/bloodborne"))
sys.path.insert(0, str(ROOT / "tools/convert"))
import bb_common  # noqa: E402
import bb_havok  # noqa: E402
import bb_params  # noqa: E402
import bb_tae_map  # noqa: E402
import sekiro_params  # noqa: E402


def table(rows):
    return {"rows": [{"id": i, "name": "", "fields": f} for i, f in rows.items()]}


class ParamRowsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = Path(self.dir.name)
        npc = {"hp": 3000, "behaviorVariationId": 500, "superArmorDurability": 80, "turnVellocity": 120.0,
               "hitRadius": 1.2, "hitHeight": 3.0, "moveAnimId": 5000, "partsDamageRate1": 1.5, "weakPartsDamageRate": 2.0,
               **{f"modelDispMask{i}": 1 for i in range(16)}}
        (d / "NpcParam.json").write_text(json.dumps(table({500000: npc})))
        (d / "BehaviorParam.json").write_text(json.dumps(table({
            200500100: {"variationId": 500, "behaviorJudgeId": 100, "refType": 0, "refId": 5000100},
            200500200: {"variationId": 500, "behaviorJudgeId": 200, "refType": 0, "refId": 5000200},  # not played
        })))
        (d / "AtkParam_Npc.json").write_text(json.dumps(table({
            5000100: {"atkPhys": 300, "atkSuperArmor": 40, "dmgLevel": 3, "knockbackDist": 1.5, "hit0_Radius": 0.8,
                      "hit0_DmyPoly1": 100, "hit0_DmyPoly2": 101, "spEffectId0": 9001, "atkRegainHp": 1},
            5000200: {"atkPhys": 999, "hit0_Radius": 1.0},
        })))
        (d / "Bullet.json").write_text(json.dumps(table({})))
        (d / "SpEffectParam.json").write_text(json.dumps(table({9001: {"poizonAttackPower": 35, "effectEndurance": 0}})))
        self.tae = [{"id": 3000, "events": [{"type": 1, "start": 0.5, "end": 0.7, "params": {"Behavior Judge ID": "100"}}]},
                    {"id": 3001, "events": [{"type": 1, "start": 0.5, "end": 0.7, "params": {"Behavior Judge ID": "200"}}]}]

    def tearDown(self):
        self.dir.cleanup()

    def test_rows_namespace_knockback_and_mechanics(self):
        before = (sekiro_params.PARAMS, sekiro_params.ATK_BASE)
        v = {"npc": 500000, "kind": "boss", "size": "large", "index": 0, "name": "Test Beast"}
        rows, info = bb_params.variant_rows(self.dir.name, v, "c6200", self.tae, {3000})
        self.assertEqual((sekiro_params.PARAMS, sekiro_params.ATK_BASE), before, "sekiro_params must be restored")
        attacks = [r for r in rows if r["param"] == "AtkParam_Npc"]
        self.assertEqual([r["id"] for r in attacks], [bb_params.BB_ATK_BASE + 5000100], "only the judge the played clip emits")
        self.assertEqual(attacks[0]["set"]["knockbackDist"], 1.5)
        self.assertEqual(attacks[0]["set"]["atkPhys"], 300)
        behavior = next(r for r in rows if r["param"] == "BehaviorParam")
        self.assertEqual(behavior["set"]["refId"], bb_params.BB_ATK_BASE + 5000100)
        npc = next(r for r in rows if r["param"] == "NpcParam")
        self.assertEqual(npc["id"], 60000000 + 6200 * 1000)
        self.assertEqual(npc["set"]["hp"], round(3000 * sekiro_params.HP_SCALE["boss"]))
        self.assertTrue(all("Sekiro" not in r.get("name", "") for r in rows))
        bb = info["bloodborne"]
        self.assertEqual(bb["part_damage"], {"partsDamageRate1": 1.5, "weakPartsDamageRate": 2.0})
        self.assertEqual(bb["status_effects"], {9001: {"poizonAttackPower": 35}})
        self.assertIn(5000100, bb["rally_attacks"])


class HavokInvariantTest(unittest.TestCase):
    def clip(self, **kw):
        base = dict(numFrames=31, frameDuration=1 / 30, duration=1.0, numberOfTransformTracks=40, extractedMotion=None)
        base.update(kw)
        return type("hkaSplineCompressedAnimation", (), base)()

    def test_consistent_clip_passes(self):
        self.assertEqual(bb_havok.problems(self.clip()), [])

    def test_misread_duration_is_rejected(self):
        self.assertTrue(bb_havok.problems(self.clip(duration=0.0)))

    def test_root_motion_checks(self):
        em = SimpleNamespace(up=[0, 1, 0, 0], forward=[0, 0, 1, 0], duration=1.0, referenceFrameSamples=[[0, 0, 0, 0]] * 31)
        self.assertEqual(bb_havok.problems(self.clip(extractedMotion=em)), [])
        em.forward = [0, 0, 0.5, 0]
        self.assertTrue(bb_havok.problems(self.clip(extractedMotion=em)))

    def test_layouts_restore_soulstruct_classes(self):
        from soulstruct.havok.types.hk2014._hka.hkaSplineCompressedAnimation import hkaSplineCompressedAnimation as S
        before = [(m.name, m.offset) for m in S.members]
        with bb_havok.layout("pc"):
            self.assertEqual(dict((m.name, m.offset) for m in S.members)["duration"], 20)
        with bb_havok.layout("ps4"):
            self.assertEqual(dict((m.name, m.offset) for m in S.members)["duration"], 16)
        self.assertEqual([(m.name, m.offset) for m in S.members], before)


class SourceFormatTest(unittest.TestCase):
    def test_sfo_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "param.sfo"
            values = {"TITLE_ID": "CUSA03173", "APP_VER": "01.09", "VERSION": "01.00", "ATTRIBUTE": 0}
            bb_common.write_sfo(path, values)
            self.assertEqual(bb_common.read_sfo(path), values)

    def test_event_map_only_converts_reviewed_compatible_layouts(self):
        m = bb_tae_map.build("BB")
        for key, entry in m["events"].items():
            self.assertNotEqual("to" in entry, "todo" in entry, key)
            if "to" in entry:
                self.assertIn(int(key), bb_tae_map.REVIEWED)
                self.assertIn(entry["layout"], ("identical", "nr_extends", "source_pads"))
        self.assertIn("todo", m["events"]["128"])  # sounds go through the Boss Lab audio path
        self.assertIn("86", m["events"]["0"]["jump_table_ids"])  # AI attack cancel window
        self.assertNotIn("100", m["events"]["0"]["jump_table_ids"])  # renamed flag with another meaning


if __name__ == "__main__":
    unittest.main()
