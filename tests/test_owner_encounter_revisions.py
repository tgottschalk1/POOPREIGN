"""Owner gameplay contracts: counts, placement isolation and hidden phase gates."""
from copy import deepcopy
from pathlib import Path
import random
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/poopreign"))
import authored_encounters
import difficulty
import nightlord_designs as nd
import nightlord_graph as graph
import universal_pools


class OwnerRevisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = difficulty.read(nd.DESIGNS)
        cls.designs = {d["name"]: d for d in cls.doc["entries"]}

    def plan(self, name):
        return graph.prepare(self.designs[name], [], lambda *_: self.fail("fixed encounter used a random boss"))

    def main(self, name):
        return [s for s in self.designs[name]["stages"] if s.get("phase", "main") == "main"]

    def test_tung_only_between_all_ten_goblin_waves(self):
        plan = self.plan("Silly Goblin Party!")
        actors = [s["actors"] for s in plan["segments"]]
        self.assertEqual(len(actors), 19)
        self.assertEqual(actors[::2], [[dict(id="valheim.fuling", count=50)]] * 10)
        self.assertEqual(actors[1::2], [[dict(id="encounter.tung_guest", count=1)]] * 9)
        self.assertEqual(len(plan["rounds"]), 19)
        alias = universal_pools.definitions()["encounter.tung_guest"]
        self.assertFalse(alias["tung_replace_on_hit"])

    def test_nesting_doll_reaches_128_without_counting_dead_ancestors_as_live(self):
        plan = self.plan("Fat Cuck Nesting Doll")
        roots = [s for s in plan["segments"] if s["gate"]["kind"] != "death" and s["source_stage"] == len(self.designs["Fat Cuck Nesting Doll"]["stages"]) - 1]
        self.assertEqual(len(roots), 1)
        self.assertEqual(sum(a["count"] for s in plan["segments"] if s["source_stage"] == roots[0]["source_stage"] for a in s["actors"]), 255)
        self.assertEqual(max(r["peak_roots"] for r in plan["rounds"]), 128)

    def test_requested_simultaneous_and_wave_counts(self):
        self.assertEqual([sum(a["count"] for a in s["actors"]) for s in self.main("The Swordmasters")], [2, 2, 2])
        self.assertEqual([s["trigger"] for s in self.main("The Swordmasters")][1:], ["previous_cleared"] * 2)
        self.assertEqual([s["actors"][0]["count"] for s in self.main("Oops! All Malenias")], [3, 3])
        self.assertEqual(sum(a["count"] for s in self.main("The Lord of Frenzied Flame") for a in s["actors"]), 7)
        self.assertEqual(len(self.main("The Family Reunion")), 1)
        self.assertEqual(sum(a["count"] for a in self.main("The Family Reunion")[0]["actors"]), 5)
        self.assertEqual(sum(a["count"] for a in self.main("Granny Party")[0]["actors"]), 150)
        self.assertEqual(next(a["count"] for a in self.main("Furnace of Nightmares")[0]["actors"] if a.get("id") == "native.encounter.4385150484ed"), 10)

    def test_granny_has_all_ten_independent_thresholds(self):
        stages = self.main("Granny")
        self.assertEqual([s["fraction"] for s in stages[1:]], [.9,.8,.7,.6,.5,.4,.3,.2,.1])
        plan = self.plan("Granny")
        giants = [s for s in plan["segments"] if s["actors"][0]["id"] == "er.fire_giant"]
        self.assertEqual(sum(s["actors"][0]["count"] for s in giants), 100)
        self.assertEqual(sum(s["gate"]["kind"] == "death" for s in giants), 1)
        self.assertEqual(len({(s["gate"].get("segment"), s["gate"].get("fraction")) for s in giants}), 10)

    def test_preliminary_groups_stay_small(self):
        for d in self.doc["entries"]:
            with self.subTest(d=d["name"]):
                total = sum(a["count"] * s.get("repeat",1) for s in d["stages"] if s.get("phase") == "pre_boss" for a in s["actors"])
                self.assertLessEqual(total, 9 if d["name"] == "Performance Test" else 4)

    def test_demotions_are_disjoint_from_final_pool(self):
        defs = universal_pools.definitions()
        entries = authored_encounters.entries(defs)
        self.assertEqual({p:sum(e["placement"] == p for e in entries) for p in ("night1","night2","poi")}, {"night1":2,"night2":6,"poi":2})
        final = {e["id"] for e in nd.pool_document(self.doc, defs)["pending"]}
        self.assertTrue(final.isdisjoint(e["authored_source"] for e in entries))
        self.assertEqual(len(final),48)
        for e in entries:
            self.assertNotIn("custom_nightlord", e["pools"])
            if e["placement"] == "poi":
                self.assertEqual(e["rare_probability"], .01)
                self.assertEqual(len(e["spawn"]["stages"][0]["actors"]), 50)
                self.assertEqual(e["locations"], ["poi_boss"])
            else:
                self.assertTrue(e["night_only"])
                band = difficulty.SpawnPolicy().band(e["placement"])
                self.assertTrue(band["min"] <= e["difficulty"] <= band["max"])

    def test_additional_imports_have_explicit_progression_and_distinct_margit_ai(self):
        defs = universal_pools.definitions()
        ratings = difficulty.read(difficulty.RATINGS)["entries"]
        for id_ in ("ds3.stray_demon", "encounter.margit"):
            self.assertEqual(difficulty.profile(defs[id_], ratings)["role"],"boss")
        self.assertNotEqual(defs["encounter.margit"]["spawn"]["think_param"],defs["native.encounter.5ab75ed06e85"]["spawn"]["think_param"])
        self.assertEqual(defs["er.morgott"]["status"],"PARTIAL")
        self.assertTrue(defs["er.morgott"]["spawnable"])

    def test_demoted_designs_still_validate_ids_and_placement(self):
        doc = deepcopy(self.doc)
        doc["entries"][0]["placement"] = "night9"
        with self.assertRaisesRegex(ValueError,"placement"):
            nd.pool_document(doc,{})
        doc["entries"][0]["placement"] = "poi"
        doc["entries"].append(deepcopy(doc["entries"][0]))
        with self.assertRaisesRegex(ValueError,"unique"):
            nd.pool_document(doc,{})

    def test_rare_poi_groups_have_a_bounded_combined_two_percent_chance(self):
        policy = difficulty.SpawnPolicy()
        rare = [e for e in authored_encounters.entries() if e["placement"] == "poi"]
        ordinary = dict(id="ordinary", difficulty=policy.band("field_boss")["target"], weight=1)
        rng = random.Random(31)
        selected = [policy.draw([ordinary,*rare], "field_boss", rng)[0]["id"] for _ in range(10000)]
        for e in rare:
            self.assertTrue(65 < selected.count(e["id"]) < 140)
        for location in ("night1", "night2", "night1_wave", "night2_wave", "central_castle"):
            ordinary["difficulty"] = policy.band(location)["target"]
            self.assertTrue(all(policy.draw([ordinary,*rare],location,rng)[0]["id"] == "ordinary" for _ in range(100)))

    def test_enemy_role_audit_allows_declared_source_companions_but_rejects_boss_roots(self):
        import validate_universal as audit
        profile = dict(rating=7,source_progression="source encounter",basis="fixture")
        row = dict(id="source",canonical_registry="root",pools=["enemy"],members=["root","boss"],spawn=dict(stages=[dict(actors=[dict(id="root",count=1)])]))
        c = SimpleNamespace(entries=[row],defs={"root":dict(id="root",companions=[dict(id="boss")]),"boss":dict(id="boss")},
                            spawn_policy=SimpleNamespace(ratings={"root":dict(profile,role="enemy"),"boss":dict(profile,role="boss")}))
        with tempfile.TemporaryDirectory() as directory, patch.object(audit,"ROOT",Path(directory)), patch.object(audit,"read",return_value={}):
            self.assertEqual(audit.audit_roles(c,dict(encounters=[])),{})
            c.defs["root"].pop("companions")
            with self.assertRaisesRegex(RuntimeError,"Boss member"):
                audit.audit_roles(c,dict(encounters=[]))
            c.defs["root"]["companions"]=[dict(id="boss")]
            row["spawn"]["stages"][0]["actors"].append(dict(id="boss",count=1))
            with self.assertRaisesRegex(RuntimeError,"Boss member"):
                audit.audit_roles(c,dict(encounters=[]))


if __name__ == "__main__":
    unittest.main()
