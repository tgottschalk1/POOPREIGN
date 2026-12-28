"""Offline checks of the source-driven MHW hit data (fid24). Reads extracted files only."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_col as col  # noqa: E402
import mhw_hits as hits  # noqa: E402
import mhw_hurt as hurt  # noqa: E402

ROSTER = [p.name for p in sorted(col.FILES.glob("em*")) if p.name not in ("em001", "em127")]


class HitSourceTests(unittest.TestCase):
    def test_attack_records(self):
        by_name = {g["name"]: col.attack("em002", i) for i, g in col.read("em002")["groups"].items()}
        self.assertEqual((by_name["地上かみつき"]["power"], by_name["地上かみつき"]["reaction"]), (30, 16))
        self.assertEqual((by_name["空中必殺キック"]["power"], by_name["空中必殺キック"]["reaction"]), (75, 17))
        for em in ROSTER:
            self.assertTrue(col.read(em)["atk"], em)

    def test_scaling_keeps_the_mean(self):
        src = [{"judge": 1, "damage": 100, "power": 30}, {"judge": 2, "damage": 100, "power": 90}, {"judge": 3, "damage": 77}]
        hits.scale_to_power(src, [])
        self.assertEqual([s["damage"] for s in src], [50, 150, 77])

    def test_roar_uses_its_shell(self):
        start, end, radius = hits.roar_window("em101", 4, 4)
        self.assertEqual((start, radius), (1.5, 30.0))
        self.assertGreater(end, start)

    def test_hurt_volumes(self):
        for em in ROSTER:
            caps = hurt.source_capsules(em)
            self.assertGreater(len(caps), 10, em)
            self.assertTrue(all(0.05 < c[3] < 6 for c in caps), em)


if __name__ == "__main__":
    unittest.main()
