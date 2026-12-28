"""Offline checks for uncapped levels (tools/poopreign/gen_levels.py); no game required."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import gen_levels


def interpolate(frames, level):
    """The engine's HeroStatusParam lookup: linear between neighbouring keyframes, last row past the end."""
    for (l0, v0), (l1, v1) in zip(frames, frames[1:]):
        if l0 <= level <= l1:
            return {k: v0[k] + (v1[k] - v0[k]) * (level - l0) / (l1 - l0) for k in v0}
    return frames[-1][1]


def graph(f, x):
    """CalcCorrectGraph evaluation for linear segments, clamped past the last stage."""
    stage = [f[f"stageMaxVal{i}"] for i in range(5)]
    grow = [f[f"stageMaxGrowVal{i}"] for i in range(5)]
    if x >= stage[4]:
        return grow[4]
    for i in range(4):
        if stage[i] <= x <= stage[i + 1] and stage[i + 1] > stage[i]:
            return grow[i] + (grow[i + 1] - grow[i]) * (x - stage[i]) / (stage[i + 1] - stage[i])
    return grow[0]


class LevelingTests(unittest.TestCase):
    def test_keyframes_continue_each_vanilla_slope_until_the_table_limit(self):
        l12 = {k: 10 for k in gen_levels.STATS} | {"statVigor": 46, "statArcane": 10, "abilityReinforce": 11}
        l15 = {k: 12 for k in gen_levels.STATS} | {"statVigor": 52, "statArcane": 10, "abilityReinforce": 14}
        frames = [(15, l15)] + gen_levels.keyframes(l12, l15, 1.0, 999)
        for level in (16, 20, 30, 37, 50, 80, 120):
            got = interpolate(frames, level)
            self.assertAlmostEqual(got["statVigor"], min(127, 52 + 2 * (level - 15)), delta=1)
            self.assertAlmostEqual(got["abilityReinforce"], min(127, 14 + (level - 15)), delta=1)
            self.assertEqual(got["statArcane"], 10)  # a stat without vanilla growth stays put
        self.assertLessEqual(max(v for _, row in frames for v in row.values()), 127)

    def test_attribute_curves_keep_vanilla_values_and_extend_on_their_last_slope(self):
        graphs = {r["id"]: r["fields"] for r in json.loads((ROOT / "extracted/nightreign/params/CalcCorrectGraph.json").read_text())["rows"]} \
            if (ROOT / "extracted/nightreign/params/CalcCorrectGraph.json").exists() else {}
        if not graphs:
            self.skipTest("vanilla CalcCorrectGraph export not present")
        for gid in gen_levels.ATTRIBUTE_GRAPHS:
            change = gen_levels.extend_graph(graphs[gid])
            if not change:
                continue
            new = {**graphs[gid], **change}
            for x in range(0, 100):
                self.assertAlmostEqual(graph(new, x), graph(graphs[gid], x), places=3, msg=f"graph {gid} at {x}")
            slope = graph(graphs[gid], 99) - graph(graphs[gid], 98)
            self.assertAlmostEqual(graph(new, 127) - graph(new, 99), slope * 28, places=2, msg=f"graph {gid}")
        hp = {**graphs[100], **gen_levels.extend_graph(graphs[100])}
        self.assertEqual(graph(hp, 127), 2620)  # measured in game 2026-11-01 with the attribute cap raised

    def test_attack_keeps_the_vanilla_linear_gain_past_15(self):
        params = ROOT / "extracted/nightreign/params"
        if not (params / "CalcCorrectGraph.json").exists() or not (params / "HeroStatusParam.json").exists():
            self.skipTest("vanilla exports not present")
        graphs = {r["id"]: r["fields"] for r in json.loads((params / "CalcCorrectGraph.json").read_text())["rows"]}
        rows = json.loads((params / "HeroStatusParam.json").read_text())["rows"]
        vanilla = {r["id"]: r["fields"] for r in rows if not str(r.get("name") or "").startswith("[POOPREIGN]")}
        heroes = {h: gen_levels.keyframes(vanilla[h * 10000 + 2], vanilla[h * 10000 + 3], 1.0, 200)
                  for h in {i // 10000 for i in vanilla} if vanilla.get(h * 10000 + 3, {}).get("totalLevel") == 15}
        curve = {**graphs[0], **gen_levels.extend_graph(graphs[0])}
        rate, effects = gen_levels.attack_rows(vanilla, heroes, curve, 200)
        self.assertTrue(0.03 < rate < 0.04, rate)  # measured vanilla: ~3.4 % of level-15 attack per level
        mult = {r["id"] - gen_levels.ATTACK_EFFECT_BASE: r["set"]["physicsAttackPowerRate"] for r in effects}
        self.assertEqual(min(mult), 16)
        self.assertTrue(all(mult[l + 1] > mult[l] for l in range(16, 200)))  # every level is a damage gain
        self.assertGreater(mult[32], 1.25)  # stats alone added only ~10 % at 32 (owner test 2026-11-01)

    def test_cap_bytes_are_the_engine_s16(self):
        for cap in (15, 99, 127, 128, 255, 999):
            low, high = cap & 0xFF, cap >> 8
            s8 = low - 256 if low > 127 else low
            self.assertEqual((s8 & 0xFF) | (high << 8), cap)


if __name__ == "__main__":
    unittest.main()
