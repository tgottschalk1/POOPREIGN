"""Final-fight graphs and real native bytecode, offline only."""
from copy import deepcopy
from contextlib import redirect_stdout
import base64
import json
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import native_encounters as native
import nightlord_designs as nd
import nightlord_graph as graph
import nightlord_native as final


def actor(id_, count=1):
    return dict(id=id_, count=count)


def design(stages):
    return dict(id="custom.nightlord.fixture", name="Secret Fight", status="APPROVED", difficulty=10, stages=stages)


def stage(values, trigger="start", **rules):
    return dict(actors=values, trigger=trigger, **rules)


def boss(id_):
    return dict(id="universal." + id_, name=id_, enabled=True, status="IMPLEMENTED", pools=["boss"],
                spawn=dict(stages=[stage([actor(id_)])]))


class GraphTests(unittest.TestCase):
    def plan(self, d, pool=()):
        return graph.prepare(d, pool, lambda pool, key: pool[0])

    def test_sequential_stages_have_separate_bars_and_hide_future(self):
        p = self.plan(design([stage([actor("margit")]), stage([actor("godrick")], "previous_cleared"), stage([actor("rennala")], "previous_cleared")]))
        self.assertEqual([r["segments"] for r in p["rounds"]], [[0], [1], [2]])
        self.assertEqual(p["segments"][1]["gate"], dict(kind="cleared", segments=[0]))
        self.assertFalse(p["health_bar"]["show_future"])
        self.assertFalse(p["health_bar"]["show_phase_count"])

    def test_simultaneous_bosses_and_late_join_share_one_bar(self):
        p = self.plan(design([stage([actor("a"), actor("b")]), stage([actor("c")], "health_below", of="a", fraction=.5)]))
        self.assertEqual(p["rounds"][0]["segments"], [0, 1])
        self.assertEqual(len(p["rounds"]), 1)
        self.assertEqual(p["segments"][1]["gate"]["actor"], "a")

    def test_death_branches_are_per_parent_and_do_not_clear_siblings(self):
        branches = [dict(parent="asylum", spawn=[actor("stray", 2)]), dict(parent="stray", spawn=[actor("firesage", 2)])]
        p = self.plan(design([stage([actor("asylum")], branches=branches)]))
        totals = {id_: sum(a["count"] for s in p["segments"] for a in s["actors"] if a["id"] == id_) for id_ in ("asylum", "stray", "firesage")}
        self.assertEqual(totals, dict(asylum=1, stray=2, firesage=4))
        self.assertEqual([s["gate"]["instance"] for s in p["segments"] if s["gate"].get("actor") == "stray"], [0, 1])
        self.assertEqual([r["segments"] for r in p["rounds"]], [[0], [1, 2, 3]])
        self.assertEqual(p["segments"][0]["completion"], [0, 1, 2, 3])

    def test_goblin_extreme_keeps_500_full_waves_and_nine_independent_boss_rolls(self):
        rolls = []
        def choose(pool, key):
            rolls.append(key)
            return pool[len(rolls) % len(pool)]
        d = design([stage([actor("fuling", 50)], repeat=10, intermission=dict(pool="boss_encounter", between_waves=True))])
        p = graph.prepare(d, [boss("a"), boss("b")], choose)
        self.assertEqual(len(rolls), 9)
        self.assertEqual(len(set(rolls)), 9)
        self.assertEqual(len(p["rounds"]), 19)
        self.assertEqual(sum(a["count"] for s in p["segments"] for a in s["actors"] if a["id"] == "fuling"), 500)
        self.assertEqual([s["actors"][0]["id"] for s in p["segments"]][::2], ["fuling"] * 10)
        self.assertEqual(len(p["completion"]), 19)

    def test_missing_intermission_pool_refuses_instead_of_skipping_bosses(self):
        d = design([stage([actor("fuling", 50)], repeat=10, intermission=dict(pool="boss_encounter"))])
        with self.assertRaisesRegex(ValueError, "no complete eligible"):
            self.plan(d)

    def test_recursive_custom_and_meta_intermission_entries_never_enter_draw(self):
        good = boss("a")
        meta = {**boss("b"), "meta": True}
        custom = {**boss("c"), "id": "custom.nightlord.c"}
        p = self.plan(design([stage([actor("fuling", 50)], repeat=2, intermission=dict(pool="boss_encounter"))]), [good, meta, custom])
        self.assertEqual(p["segments"][1]["actors"], [actor("a")])

    def test_roster_counts_complete_encounters_once_in_batches_of_five(self):
        p = self.plan(design([stage([dict(roster="every_boss", batch=5)])]), [boss(str(i)) for i in range(12)])
        self.assertEqual([len(r["segments"]) for r in p["rounds"]], [5, 5, 2])
        self.assertEqual(len(p["segments"]), 12)
        self.assertEqual(len({s["actors"][0]["id"] for s in p["segments"]}), 12)

    def test_unknown_actor_count_and_interpreted_timing_are_not_invented(self):
        for s in (stage([dict(missing="Malenia", count=3)]), stage([dict(id="a", count=None)]),
                  stage([actor("a")], staggered=True), stage([actor("a")], interpreted=True)):
            with self.subTest(stage=s), self.assertRaises(ValueError):
                self.plan(design([s]))

    def test_explicit_stagger_spacing_is_respected(self):
        p = self.plan(design([stage([actor("ape", 3)], staggered=True, stagger_s=7)]))
        self.assertEqual([s["gate"].get("delay_s") for s in p["segments"]], [None, 7, 7])
        self.assertEqual(len(p["rounds"]), 1)

    def test_source_pre_boss_phase_is_a_real_clear_barrier(self):
        p = self.plan(design([stage([actor("troop", 30)], phase="pre_boss"), stage([actor("boss")], phase="main")]))
        self.assertEqual(len(p["rounds"]), 2)
        self.assertEqual(p["segments"][1]["gate"]["kind"], "cleared")

    def test_pre_boss_survivors_join_timed_boss_entrance_on_same_bar(self):
        p = self.plan(design([stage([actor("troop", 30)], phase="pre_boss"),
                              stage([actor("boss")], "delay", delay_s=20, survivors_join=True, phase="main")]))
        self.assertEqual(len(p["rounds"]), 1)
        self.assertEqual(p["segments"][1]["gate"], dict(kind="delay", segment=0, delay_s=20))

    def test_unmapped_and_duplicate_death_branches_refuse(self):
        for branches in ([dict(parent="wrong name", spawn=[actor("b")])],
                         [dict(parent="a", spawn=[actor("b")]), dict(parent="a", spawn=[actor("c")])]):
            with self.subTest(branches=branches), self.assertRaisesRegex(ValueError, "death branch parent"):
                self.plan(design([stage([actor("a")], branches=branches)]))

    def test_branches_cannot_bypass_previous_stage_clear(self):
        p = self.plan(design([stage([actor("a")], branches=[dict(parent="a", spawn=[actor("b", 2)])]), stage([actor("c")], "previous_cleared")]))
        self.assertEqual(p["segments"][-1]["gate"]["segments"], [0, 1])

    def test_late_joiner_prevents_a_false_clear_barrier_at_branch_parent_death(self):
        p = self.plan(design([stage([actor("a")],branches=[dict(parent="a",spawn=[actor("child")])]),
                              stage([actor("joiner")],"health_below",of="a",fraction=.5)]))
        self.assertEqual(len(p["rounds"]),1)
        self.assertEqual(p["rounds"][0]["segments"],[0,1,2])

    def test_active_limit_is_per_round_not_500_lifetime_goblins(self):
        d = design([stage([actor("fuling", 50)], repeat=10)])
        self.assertEqual(len(graph.prepare(d, [], lambda p,k: None, max_active=50)["segments"]), 10)
        with self.assertRaisesRegex(ValueError, "requires 50"):
            graph.prepare(d, [], lambda p,k: None, max_active=49)


class ManualLabEligibilityTests(unittest.TestCase):
    def fixture(self):
        c = native.Compiler.__new__(native.Compiler)
        c.config = {}
        c.defs = {"fixture": dict(id="fixture", status="PARTIAL", spawnable=True, native_ai=True,
                                  native_assets=True, spawn=dict(model="c1234", npc_param=20, think_param=30))}
        c.controllers = {"fixture": dict(controller_loaded=True, independent_combat=True)}
        c.npc_rows, c.think_rows = {20}, {30}
        e = dict(id="test", status="IMPLEMENTED", enabled=True, difficulty=10,
                 spawn=dict(stages=[stage([actor("fixture")])]))
        return c, e

    def test_partial_import_is_manual_lab_only_and_still_needs_real_controller(self):
        c, e = self.fixture()
        self.assertIn("unavailable", c.eligibility(e, final=True))
        self.assertEqual(c.eligibility(e, final=True, lab_only=True), "")
        c.controllers["fixture"]["controller_loaded"] = False
        self.assertIn("rejected", c.eligibility(e, final=True, lab_only=True))
        with self.assertRaisesRegex(ValueError, "manual Nightlord"):
            c.eligibility(e, lab_only=True)

    def test_manual_lab_does_not_bypass_missing_native_contract(self):
        c, e = self.fixture()
        c.defs["fixture"]["universal_exclude_reason"] = "native rider/mount needs a dedicated adapter"
        self.assertIn("rider/mount", c.eligibility(e, final=True, lab_only=True))

    def test_recursive_runtime_summons_are_not_phase_cycles(self):
        c, e = self.fixture()
        c.defs["fixture"]["status"] = "PLAYABLE"
        c.defs["clone"] = dict(c.defs["fixture"], id="clone", spawnable=False)
        c.controllers["fixture"]["dependencies"] = ["clone"]
        c.controllers["clone"] = dict(controller_loaded=True, independent_combat=False,
                                      dependencies=["clone", "fixture"])
        self.assertEqual(c.eligibility(e, final=True), "")
        c.controllers["clone"]["dependencies"].append("missing")
        self.assertIn("missing: unavailable", c.eligibility(e, final=True))

    def test_declared_phase_cycles_still_refuse(self):
        c, e = self.fixture()
        c.defs["fixture"]["status"] = "PLAYABLE"
        c.defs["fixture"]["successor"] = dict(id="fixture")
        self.assertIn("cyclic source phase/companion", c.eligibility(e, final=True))

    def test_native_character_shadowed_by_import_is_unavailable(self):
        c, e = self.fixture()
        c.defs["fixture"]["status"] = "PLAYABLE"
        c.defs["foreign"] = dict(spawn=dict(model="c1234"), native_assets=False)
        with patch.object(Path, "exists", return_value=True):
            self.assertIn("shadowed by import foreign", c.eligibility(e, final=True))


class PublishedChoiceTests(unittest.TestCase):
    def test_workbook_roundtrip_preserves_all_counts_branches_and_entrance_choices(self):
        import nightlord_workbook as workbook
        before = native.read(nd.DESIGNS)
        saved = {}
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            path = Path(directory) / "Nightlords.xlsx"
            workbook.export(path)
            with patch.object(workbook, "write", side_effect=lambda path, data: saved.update({path: deepcopy(data)})):
                workbook.import_workbook(path)
        after = saved[nd.DESIGNS]
        for old, new in zip(before["entries"], after["entries"]):
            with self.subTest(design=old["name"]):
                self.assertEqual(old["source"], new["source"])
                self.assertEqual(old.get("placement","custom_nightlord"),new["placement"])
                self.assertEqual(len(old["stages"]), len(new["stages"]))
                for left, right in zip(old["stages"], new["stages"]):
                    # Workbook exposes default-valued fields explicitly. These
                    # differences do not change choreography; authored rules do.
                    right = deepcopy(right)
                    for key, value in list(right.items()):
                        if key not in left and (value in ("", 0) or (key == "fraction" and value == .5)):
                            right.pop(key)
                    for a, b in zip(left["actors"], right["actors"]):
                        if "roster" in a and "count" not in a and b.get("count") is None:
                            b.pop("count", None)
                        if "required" not in a and b.get("required") is True:
                            b.pop("required")
                        if "offset" not in a and b.get("offset") == [0, 0]:
                            b.pop("offset")
                    self.assertEqual(left, right)

    def test_all_designs_have_explicit_graph_shapes_even_when_named_import_is_missing(self):
        # Structural authoring check only. Replacing missing labels by dummy IDs
        # here never exports a playable graph or passes installed-asset checks.
        designs = native.read(nd.DESIGNS)["entries"]
        self.assertEqual(len(designs), 58)
        for original in designs:
            d = deepcopy(original)
            for s in d["stages"]:
                for a in s["actors"]:
                    if "missing" in a:
                        a["id"] = a.pop("missing")
                    self.assertNotIn("unspecified", a)
                    if "roster" not in a:
                        self.assertGreater(a["count"], 0)
            with self.subTest(design=d["name"]):
                if d["name"] == "My Favorite Game":
                    enemy, final = boss("ds2.enemy"), boss("ds2.boss")
                    enemy.update(canonical_registry="ds2.enemy", pools=["enemy"])
                    final.update(canonical_registry="ds2.boss", pools=["boss"])
                    plan = graph.prepare(d, [enemy, final, boss("ds3.other")], lambda pool, key: pool[0])
                    self.assertEqual([a["id"] for s in plan["segments"] for a in s["actors"]], ["ds2.enemy", "ds2.charredloyceknight", "ds2.boss"])
                else:
                    graph.prepare(d, [boss("one"), boss("two")], lambda pool, key: pool[0])

    def test_owner_fixed_counts_and_archive_survive_authoring_choices(self):
        ds = {d["name"]: d for d in native.read(nd.DESIGNS)["entries"]}
        goblins = ds["Silly Goblin Party!"]["stages"][0]
        self.assertEqual((goblins["actors"][0]["count"], goblins["repeat"]), (50, 10))
        self.assertEqual(ds["Demon Ruins"]["stages"][0]["actors"][0]["count"], 50)
        self.assertLessEqual(sum(a["count"] for a in ds["Radahn's Daycare"]["stages"][0]["actors"]),4)
        self.assertEqual([a["count"] for a in ds["Finger Your Butthole"]["stages"][1]["actors"]], [5, 5])
        self.assertTrue(all(d["source"].get("original_row") for d in ds.values()))


class NativeTests(unittest.TestCase):
    def test_large_roster_keeps_all_bosses_without_extra_gate_flags(self):
        d = design([stage([dict(roster="every_boss", batch=5)])])
        c, out, receipt = self.compile(d, [boss(str(i)) for i in range(350)])
        self.assertEqual(receipt["reserved_actors"], 350)
        self.assertEqual(len(c.encounters), 350)
        self.assertLess(out["flag_next"], out["prefix"] + 10000)
        self.assertEqual(len(receipt["rounds"]), 70)
        marker = c.bc.ins(3, 0, 0, 1, 0, receipt["completion_flag"])
        self.assertFalse(any(marker in e["instructions"] for e in out["events"]))

    def compile(self, d, pool=(), successor=False):
        c = native.Compiler.__new__(native.Compiler)
        c.bc = native.Bytecode()
        c.mode, c.seed, c.cfg = "universal", 17, {}
        c.config = dict(nightlord=dict(custom_pool=dict(max_active_actors=128, max_reserved_actors=1024)))
        ids = {a["id"] for s in d["stages"] for a in s["actors"] if "id" in a}
        ids |= {a["id"] for s in d["stages"] for b in s.get("branches", []) for a in b["spawn"]}
        ids |= {a["id"] for e in pool for s in e["spawn"]["stages"] for a in s["actors"]}
        if successor:
            ids.add("successor")
        c.defs = {id_: dict(id=id_, status="PLAYABLE", spawnable=True, native_ai=True, native_assets=True,
                            spawn_difficulty=dict(rating=5, role="boss", source_progression="fixture", basis="fixture"),
                            display_name=id_, spawn=dict(model="c1001", npc_param=20, think_param=30)) for id_ in ids}
        c.rune_rewards = native.rune_rewards.RuneRewards({"enemy":10,"boss":100}, {})
        if successor:
            c.defs["boss"]["successor"] = dict(id="successor", delay_s=1)
        c.controllers = {id_: dict(controller_loaded=True, independent_combat=True) for id_ in ids}
        c.npc_rows, c.think_rows = {20}, {30}
        c.npcs = {1: dict(getSoul=1234, teamType=6)}
        c.serial, c.rows, c.encounters, c.names, c.name_ids = 0, [], [], {}, {}
        c.rating = lambda *args: 10
        tail = dict(ID=90075901, Instructions=[dict(Bank=2003, ID=66, ArgData=c.bc.ins(2003,66,0,7512,1)["args"])] * 4, Parameters=[])
        c.common_events = lambda: {90075901: tail}
        out = dict(map=final.MAP, prefix=19000000, flag_next=19008000, used=set(), events=[], actors=[])
        anchor = dict(Name="source", NpcParamId=1, ModelName="c7500", Position=dict(X=0,Y=0,Z=0),
                      EntityData=dict(EntityID=19000800, EntityGroupIDs=[0]*8, Variation=0))
        receipt = final.compile_fight(c, out, anchor, d, pool)
        return c, out, receipt

    def decoded(self, c, out):
        import struct
        for event in out["events"]:
            decoded = []
            for ins in event["instructions"]:
                raw = base64.b64decode(ins["args"])
                values, cursor = [], 0
                for arg in c.bc.defs[ins["bank"], ins["id"]]["args"]:
                    fmt = native.TYPES[arg["type"]]
                    size = struct.calcsize(fmt)
                    cursor += (-cursor) % size
                    values.append(struct.unpack_from("<" + fmt, raw, cursor)[0]); cursor += size
                decoded.append((ins["bank"], ins["id"], values))
            yield decoded

    def test_one_gauge_shared_by_simultaneous_bosses_never_second_hud_slot(self):
        c, out, receipt = self.compile(design([stage([actor("a"), actor("b")])]))
        self.assertEqual(len(receipt["rounds"]), 1)
        self.assertEqual(len(receipt["rounds"][0]["members"]), 2)
        self.assertEqual(len({m["groups"][1] for m in out["actors"]}), 1)
        shown = [v for ev in self.decoded(c, out) for bank,id_,v in ev if (bank,id_) == (2003,11) and v[0] == 1]
        self.assertTrue(shown)
        self.assertEqual({v[2] for v in shown}, {0})

    def test_gauntlet_future_members_are_not_in_current_health_group(self):
        c, out, receipt = self.compile(design([stage([actor("a")]), stage([actor("b")], "previous_cleared")]))
        first, second = receipt["rounds"]
        self.assertNotEqual(first["group"], second["group"])
        self.assertTrue(set(first["members"]).isdisjoint(second["members"]))
        self.assertEqual([r["name"] for r in receipt["rounds"]], ["a", "b"])

    def test_authored_native_boss_label_replaces_an_opaque_model_name(self):
        first = actor("a"); first["label"] = "Divine Beast Dancing Lion"
        _,_,receipt = self.compile(design([stage([first]),stage([actor("b")],"previous_cleared")]))
        self.assertEqual(receipt["rounds"][0]["name"],"Divine Beast Dancing Lion")

    def test_500_goblins_fit_native_budgets_and_complete_after_all_19_segments(self):
        d = design([stage([actor("fuling",50)],repeat=10,intermission=dict(pool="boss_encounter"))])
        c, out, receipt = self.compile(d, [boss("boss")])
        self.assertEqual(len(out["actors"]), 509)
        self.assertEqual(len(receipt["segments"]), 19)
        self.assertLess(out["flag_next"], 19010000)
        self.assertLess(out["event_next"], 19008000)
        all_events = list(self.decoded(c,out))
        victory = next(ev for ev in all_events if (2003,66,[0,7512,1]) in ev)
        flags = {v[3] for bank,id_,v in victory if (bank,id_) == (3,0)}
        self.assertTrue({r["completion_flag"] for r in c.encounters}.issubset(flags))

    def test_source_successor_is_reserved_and_required_without_reward_duplication(self):
        c, out, receipt = self.compile(design([stage([actor("boss")])]), successor=True)
        self.assertEqual(len(out["actors"]), 2)
        self.assertEqual(out["actors"][1]["after"], 0)
        self.assertEqual([len(r["members"]) for r in receipt["rounds"]], [1, 1])
        self.assertNotEqual(receipt["rounds"][0]["group"], receipt["rounds"][1]["group"])
        self.assertEqual(sum(r["set"].get("getSoul",0) for r in c.rows), 500)

    def test_real_death_receipts_require_loaded_spawn_marker_and_zero_hp(self):
        c, out, receipt = self.compile(design([stage([actor("boss")])]))
        m = out["actors"][0]
        events = list(self.decoded(c,out))
        death = next(ev for ev in events if (2003,69,[0,m["dead_flag"],1]) in ev)
        self.assertIn((4,7,[2,m["entity"],1,0,1.]), death)
        self.assertIn((4,5,[2,m["entity"],native.SPAWN_EFFECT,1,0,1.]), death)
        self.assertIn((4,14,[2,m["entity"],5,0,0,1.]), death)
        self.assertIn((2004,30,[m["entity"],0]),death)

    def test_native_branch_children_warp_once_to_correct_parent(self):
        d = design([stage([actor("a",2)],branches=[dict(parent="a",spawn=[actor("b")])])])
        c, out, _ = self.compile(d)
        warps = [v for ev in self.decoded(c,out) for bank,id_,v in ev if (bank,id_) == (2004,42)]
        self.assertEqual(len(warps), 2)
        self.assertEqual(len({v[2] for v in warps}), 2)

    def test_source_victory_tail_parameter_binding_preserves_native_effects(self):
        c = native.Compiler.__new__(native.Compiler)
        c.bc = native.Bytecode()
        source = json.loads((native.INVENTORY/"common_func.emevd.json").read_text())
        c.common_events = lambda: {e["ID"]:e for e in source["Events"]}
        tail = c.bind_common_tail(90075901,3,[19008001,750000,907500000])
        self.assertEqual(len(tail),32)
        self.assertTrue(any(i == c.bc.ins(2003,69,0,7512,1) for i in tail))


class ActivationTests(unittest.TestCase):
    def test_config_flag_alone_cannot_claim_installed_adapter(self):
        cfg = dict(nightlord=dict(custom_pool=dict(enabled=True)))
        self.assertIn("installed",nd.activation_error(cfg))
        self.assertEqual(nd.activation_error(cfg,compiling=True), "")

    def test_malformed_or_vanilla_fallback_receipt_refuses_activation(self):
        cfg = dict(nightlord=dict(custom_pool=dict(enabled=True)))
        manifest = dict(installed=True,custom_nightlord=dict(adapter=final.ADAPTER,map=final.MAP,menu_row=0,
            encounter="custom.nightlord.a",original_bosses_removed=True,vanilla_fallback=False,
            segments=["a"],rounds=[{}],health_bar=deepcopy(graph.HUD_POLICY)), encounters=[dict(slot="a")],
            package_files={"mod/map/mapstudio/m19_00_00_00.msb.dcx":"sha", "mod/event/m19_00_00_00.emevd.dcx":"sha"})
        self.assertEqual(nd.activation_error(cfg,manifest), "")
        manifest["custom_nightlord"]["health_bar"]["show_future"] = True
        self.assertIn("hide future",nd.activation_error(cfg,manifest))

    def test_preview_is_not_installable(self):
        from unittest.mock import patch
        with patch.object(native,"closed"), self.assertRaisesRegex(RuntimeError,"previews cannot be installed"):
            native.install(Path("unused"),dict(preview_only=True,installable=False))


if __name__ == "__main__":
    unittest.main()
