from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools/poopreign"))
import native_encounters as native
import night_approaches
import spawn_review_workbook as review
import universal_pools


class SpawnReviewTests(unittest.TestCase):
    def test_small_proposals_cover_every_night_without_boss_changes(self):
        data=native.read(ROOT/"data/poopreign/night_encounters.json")
        before=deepcopy(data)
        proposals=night_approaches.build(data["encounters"],universal_pools.definitions())
        self.assertEqual(len(proposals["proposals"]),44)
        self.assertEqual(sum(len(p["bosses"]) for p in proposals["proposals"]),52)
        self.assertTrue(all(2<=p["total"]<=4 for p in proposals["proposals"]))
        self.assertFalse(proposals["runtime_enabled"])
        self.assertEqual(data,before)
        self.assertFalse(any("lookingglassphantom" in a["id"] for p in proposals["proposals"] for a in p["actors"]))

    def test_phantoms_are_not_lottery_entries_but_knight_is_available(self):
        ids=["ds2.lookingglassknight","ds2.lookingglassphantomugs","ds2.lookingglassphantomhalberd"]
        definitions={id_:dict(id=id_,display_name=id_,kind="boss" if i==0 else "enemy",spawnable=True,
                             status="COMPLETE",spawn=dict(model=f"c{i+1:04d}",npc_param=i+1,think_param=i+1)) for i,id_ in enumerate(ids)}
        controllers={id_:dict(controller_loaded=True,independent_combat=True) for id_ in ids}
        controllers[ids[0]]["dependencies"]=ids[1:]
        entries,excluded=universal_pools.build_pools(definitions,controllers)
        self.assertEqual([e["canonical_registry"] for e in entries],[ids[0]])
        self.assertEqual({e["registry"] for e in excluded},set(ids[1:]))
        self.assertEqual(controllers[ids[0]]["dependencies"],ids[1:])

    def test_world_boss_bar_requires_engagement_and_short_ranges(self):
        from test_poopreign_native import NativeEventTests
        fixture=NativeEventTests();_,record=fixture.compile_night(1)
        c=fixture.last_compiler
        anchor=dict(record["members"][-1],arena_fight=False,acquisition_range_m=10.)
        out=dict(prefix=32000000,flag_next=32008000,used=set(),events=[])
        c.boss_bar(out,[anchor],32005000,32000800,990000999)
        instructions=out["events"][-1]["instructions"];entity=anchor["entity"]
        self.assertIn(dict(bank=4,id=5,args=[3,entity,native.WORLD_ENGAGED_EFFECT,1,0,1.]),instructions)
        self.assertIn(dict(bank=3,id=3,args=[-1,1,20000,entity,10.,1]),instructions)
        self.assertIn(dict(bank=3,id=3,args=[-3,0,20000,entity,24.,1]),instructions)
        self.assertIn(dict(bank=4,id=5,args=[-3,entity,native.WORLD_ENGAGED_EFFECT,0,0,1.]),instructions)

    def test_review_workbook_complete_and_exact_text_round_trip(self):
        from openpyxl import load_workbook
        choices=review.read_choices()
        self.assertEqual(len(choices["Group placements"]),26)
        self.assertEqual(len(choices["Vanilla setups"]),99)
        self.assertEqual(len(choices["Night approaches"]),44)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"review.xlsx";book=load_workbook(review.WORKBOOK)
            book["Group placements"]["F2"]="Fort / small castle, Large encampment"
            note="  Keep these exact spaces\nand this second line.  "
            book["Group placements"]["G2"]=note
            book["Night approaches"]["F2"]="Change lineup";book["Night approaches"]["H2"]=2
            book.save(path);read=review.read_choices(path)
            first=next(iter(read["Group placements"].values()))
            self.assertEqual(first["Your POI types"],"Fort / small castle, Large encampment")
            self.assertEqual(first["Your notes"],note)
            self.assertEqual(next(iter(read["Night approaches"].values()))["Your total"],2)
            book["Group placements"].delete_rows(2);book.save(path)
            with self.assertRaisesRegex(ValueError,"rows changed"):
                review.read_choices(path)


if __name__=="__main__":unittest.main()
