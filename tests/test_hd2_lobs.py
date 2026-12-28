"""Check the level-ground aim of installed Helldivers lobbed salvos."""
import json
import math
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text())


class LobTest(unittest.TestCase):
    def test_installed_salvos(self):
        for dst, folder in (("c6833", "BarragerTank"), ("c6816", "HulkFirebomber")):
            spec = ROOT / "extracted/sekiro/roster_specs" / (dst + ".json")
            if not spec.exists():
                self.skipTest("Requires local HD2 builds")
            builds = sorted((ROOT / "extracted/hd2/build").glob(dst + "-*"), reverse=True)
            work = next(p for p in builds if (p / "spec.json").exists() and read(p / "spec.json") == read(spec))
            events = read(work / "tae_events.json")["animations"]
            pods = {d["id"]: d for d in read(work / "model.json")["dummies"]}
            rows = read(spec)["rows"]
            shots = {r["id"]: r["set"] for r in rows if r["param"] == "Bullet"}
            refs = {r["set"]["behaviorJudgeId"]: r["set"]["refId"] for r in rows
                    if r["param"] == "BehaviorParam" and r["set"].get("refType") == 1}
            ai = read(ROOT / "bosses/Helldivers2" / folder / "hd2.json")
            rockets = ai["rockets"]
            start, end = rockets["range"]
            for band in rockets["bands"]:
                stop = min(end, band["max"])
                self.assertGreater(stop, start)
                clip = str(ai["clips"][band["clip"]])
                releases = [e for e in events[clip]["events"] if e["type"] == 2]
                self.assertEqual(len(releases), rockets["salvo"])
                for e in releases:
                    socket, judge = [v["i32"] for v in e["set"]]
                    shot = shots[refs[judge]]
                    x, y, z = pods[socket]["position"]
                    dx, dy, dz = pods[socket]["forward"]
                    v, g = shot["initVellocity"], shot["gravityInRange"]
                    flight = (dy*v + math.sqrt((dy*v)**2 + 2*g*y)) / g
                    self.assertLess(flight, shot["life"])
                    self.assertAlmostEqual(flight, band["flight"], delta=0.02)
                    self.assertLess(math.hypot(x + dx*v*flight, z + dz*v*flight + (start+stop)/2), 0.1)
                    self.assertLess((stop-start)/2, shots[shot["HitBulletID"]]["hitRadius"])
                start = stop
            self.assertEqual(start, end)


if __name__ == "__main__":
    unittest.main()
