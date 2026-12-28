"""Regression checks for package ownership and rollback; no game required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools/poopreign"))
import native_encounters as native
from placement_roles import hostile_placement,event_entity_ids


class NativeEventTests(unittest.TestCase):
    def test_lifecycle_receipts_use_registered_flag_banks(self):
        compiler=native.Compiler.__new__(native.Compiler)
        out=dict(prefix=48400000,flag_next=48408000,used={48408000},events=[])
        self.assertEqual(compiler.lifecycle_flag(out),48408001)
        out["flag_next"]=48410000
        with self.assertRaisesRegex(ValueError,"budget exhausted"):
            compiler.lifecycle_flag(out)

    def test_events_cannot_spill_into_another_map_flag_bank(self):
        compiler=native.Compiler.__new__(native.Compiler)
        out=dict(prefix=48400000,used=set(range(48407000,48410000)),events=[])
        with self.assertRaisesRegex(ValueError,"event budget exhausted"):
            compiler.event(out,[])

    def test_native_combat_factions_include_scripted_enemy_teams(self):
        for team in (6,7,9,27,33,48,49,50,51,52,53,80):
            with self.subTest(team=team):
                self.assertTrue(hostile_placement(dict(ModelName="c4311",NpcParamId=10),{10:dict(teamType=team)}))
        for team in (0,1,2,8,26,28,30,47,None):
            with self.subTest(team=team):
                self.assertFalse(hostile_placement(dict(ModelName="c4311",NpcParamId=10),{10:dict(teamType=team)}))
        self.assertFalse(hostile_placement(dict(ModelName="c0100",NpcParamId=10),{10:dict(teamType=6)}))

    def test_numeric_msb_contracts_preserve_combat_group_identity(self):
        events=dict(TeamFights=[dict(TargetEntityGroupID=30515000,LeaderEntityID=30510800,FirstItemLot=999)],
                    Other=[dict(EntityGroupIDs=[30515001,0])])
        self.assertEqual(event_entity_ids(events),{30515000,30510800,30515001})

    def test_authored_waves_reject_deadlocks_and_invalid_dependencies(self):
        actor=lambda id_:dict(id=id_,count=1,required=True)
        valid=[dict(phase="pre_boss",actors=[actor("a"),actor("b")]),
               dict(phase="main",trigger="previous_cleared",actors=[actor("boss")])]
        self.assertEqual(native.Compiler.stage_sequence_error(valid),"")
        invalid=[
            [dict(trigger="previous_cleared",actors=[actor("boss")])],
            [dict(trigger="health_below",of="boss",actors=[actor("boss")])],
            [dict(actors=[actor("boss")]),dict(trigger="health_below",of="missing",actors=[actor("add")])],
            [dict(phase="pre_boss",actors=[dict(id="a",count=1,required=False)]),valid[1]],
            [valid[1],valid[0]],
            [dict(phase="main",actors=[])],
            [dict(trigger="delay",delay_s=float("nan"),actors=[actor("boss")])],
        ]
        for stages in invalid:
            with self.subTest(stages=stages):self.assertTrue(native.Compiler.stage_sequence_error(stages))

    def test_open_arena_rule_covers_registry_aliases(self):
        compiler=native.Compiler.__new__(native.Compiler)
        compiler.cfg={}
        compiler.defs={}  # registry open_arena flags (Compiler.__init__); the rule must still cover the alias table
        e=dict(id="actor.valheim.moder",pools=["poi"],spawn=dict(stages=[dict(actors=[dict(id="valheim.moder",count=1)])]))
        self.assertFalse(compiler.compatible(e,[{}],True,"poi_boss",30))
        self.assertTrue(compiler.compatible(e,[{}],True,"poi_boss",60))

    def compile_night(self, day, preboss=False, inplace=False, choices=False, authored=False, slot_runes=101):
        compiler = native.Compiler.__new__(native.Compiler)
        class Bytecode:
            def ins(self, bank, id_, *args):
                return dict(bank=bank,id=id_,args=list(args))
        compiler.bc = Bytecode()
        compiler.cfg = {}
        compiler.defs = {"phase1": dict(spawn=dict(model="c1001",think_param=10,npc_param=20)),
                         "phase2": dict(spawn=dict(model="c1002",think_param=11,npc_param=21))}
        compiler.defs["phase1"]["successor"] = dict(id="phase2")
        for id_, definition in compiler.defs.items():
            definition.update(id=id_, spawn_difficulty=dict(rating=5, role="boss", source_progression="fixture", basis="fixture"))
        compiler.rune_rewards = native.rune_rewards.RuneRewards({"enemy":10,"boss":100}, {})
        compiler.parts_for = lambda _: [dict(registry="phase1",required=True,stage=0,root=0,after=None,delay=0,offset=(0,0)),
                                       dict(registry="phase2",required=True,stage=0,root=0,after=0,delay=5,offset=(0,0))]
        if preboss:
            compiler.parts_for = lambda _: [dict(registry="phase1",required=True,stage=0,root=0,after=None,delay=0,offset=(0,0)),
                                            dict(registry="phase2",required=True,stage=1,root=1,after=None,delay=0,offset=(0,0))]
        if inplace:
            compiler.parts_for = lambda _: [dict(registry="phase1",required=True,stage=0,root=0,after=None,delay=0,offset=(0,0))]
        compiler.serial = 0
        compiler.rows,compiler.encounters = [],[]
        compiler.npc_rows = set()
        compiler.npcs = {1:{"getSoul":slot_runes,"isSoulGetByBoss":0,"teamType":48}}
        compiler.name_ids,compiler.names = {},{}
        compiler.rating = lambda *args: 5
        out = dict(map="m48_40_00_00",prefix=48400000,flag_next=48408000,used=set(),events=[],actors=[],night_region=48402200)
        parts = [dict(Name="original_boss",EntityData=dict(EntityID=48400800,Variation=3 if inplace else -1,EntityGroupIDs=[48405100,48405101,0,0,0,0,0,0]),
                      Position=dict(X=0,Y=0,Z=0),NpcParamId=1)]
        e = dict(id="night.fixture",name="Fixture",difficulty=5,spawn=dict(stages=[dict(actors=[])]))
        if authored:
            e["authored_custom"] = True
        if preboss:
            e["spawn"]["stages"]=[dict(phase="pre_boss",trigger="start",actors=[]),dict(phase="main",trigger="previous_cleared",actors=[])]
        if choices:
            compiler.select=lambda pool,goal,key:(pool[0],1)
            return out,compiler.compile_choices(out,parts,[e],"fixture",5)
        record=compiler.compile_encounter(out,parts,e,"fixture",day,5,1,0 if inplace else 48400800 if day==1 else 48400850,night=not inplace,inplace=inplace)
        self.last_compiler = compiler
        return out,record

    def test_demoted_authored_boss_bar_excludes_cleared_approach_hp(self):
        out,record = self.compile_night(2,preboss=True,authored=True)
        first,main = record["members"]
        self.assertEqual(first["groups"][1],0)
        self.assertNotEqual(main["groups"][1],0)
        self.assertNotEqual(main["groups"][0],main["groups"][1])
        shown = [i for e in out["events"] for i in e["instructions"] if (i["bank"],i["id"]) == (2003,102) and i["args"][0]==1]
        self.assertTrue(shown)
        self.assertEqual({i["args"][2] for i in shown},{main["groups"][1]})

    def test_night_starts_with_wave_then_boss_arrives_through_native_effects(self):
        compiler = native.Compiler.__new__(native.Compiler)
        class Bytecode:
            def ins(self, bank, id_, *args):
                return dict(bank=bank,id=id_,args=list(args))
        compiler.bc = Bytecode()
        compiler.cfg, compiler.mode, compiler.seed = {}, "universal", 7
        compiler.defs = {"boss": dict(spawn=dict(model="c1001",think_param=10,npc_param=20)),
                         "mob": dict(spawn=dict(model="c1002",think_param=11,npc_param=21))}
        for id_, definition in compiler.defs.items():
            definition.update(id=id_, spawn_difficulty=dict(rating=1, role="boss" if id_=="boss" else "enemy", source_progression="fixture", basis="fixture"))
        compiler.rune_rewards = native.rune_rewards.RuneRewards({"enemy":10,"boss":100}, {})
        compiler.parts_for = lambda e: [dict(registry=e["spawn"]["stages"][0]["actors"][0]["id"],required=True,stage=0,
                                              root=0,after=None,delay=0,offset=(0,0))]
        compiler.serial, compiler.rows, compiler.encounters, compiler.fallbacks = 0, [], [], []
        compiler.npc_rows, compiler.name_ids, compiler.names = set(), {}, {}
        compiler.recent = native.collections.deque(maxlen=24)
        compiler.npcs = {1:{"getSoul":500,"teamType":48},2:{"getSoul":30,"teamType":6}}
        compiler.rating = lambda *args: 5
        mob = dict(id="universal.mob",name="Mob",difficulty=1,pools=["enemy","poi","roaming"],
                   spawn=dict(stages=[dict(phase="main",trigger="start",actors=[dict(id="mob",count=1,required=True)])]))
        boss = dict(id="universal.boss",name="Boss",difficulty=1,pools=["boss","night1","night2"],health_bar="Boss",
                    spawn=dict(stages=[dict(phase="main",trigger="start",actors=[dict(id="boss",count=1,required=True)])]))
        compiler.actor_entries = [mob, boss]
        out = dict(map="m48_00_00_00",prefix=48000000,flag_next=48008000,used=set(),events=[],actors=[],night_region=48002200)
        part = lambda name, npc, model: dict(Name=name,ModelName=model,NpcParamId=npc,Position=dict(X=0,Y=0,Z=0),
                    EntityData=dict(EntityID=0,Variation=0,EntityGroupIDs=[48005200,0,0,0,0,0,0,0]))
        # Gladius's hounds (c7810) are boss-range models, but the wave stays an enemy slot.
        wave = [part("c7810_9021",2,"c7810"), part("c3664_9001",2,"c3664")]
        gate = compiler.compile_night_wave(out, wave, "m48/night1", 1, 48000800, 48)
        self.assertTrue(gate)
        waves = [r for r in compiler.encounters if r["category"] == "night_wave"]
        self.assertEqual([r["encounter"] for r in waves], ["universal.mob"]*2)
        record = compiler.compile_encounter(out,[dict(part("c7800_9000",1,"c7800"),EntityData=dict(EntityID=48000800,Variation=-1,EntityGroupIDs=[0]*8))],
                                            boss,"m48/night1",1,5,1,48000800,night=True,boss_gate=gate,arrival_sfx=690048)
        events = [e["instructions"] for e in out["events"]]
        has = lambda ev, bank, id_, *prefix: any(i["bank"]==bank and i["id"]==id_ and i["args"][:len(prefix)]==list(prefix) for i in ev)
        # 1. The wave claims the Night at 23:00 in the circle, with the native wave sound.
        start = next(ev for ev in events if has(ev,2003,69,0,7501,1))
        self.assertTrue(has(start,1,7,1,23,0,0) and has(start,2010,2,48002200,1,999997310))
        started = start[-1]["args"][1]
        for r in waves:
            self.assertTrue(any(has(ev,3,0,0,1,0,started) and has(ev,2003,69,0,r["active_flag"],1) for ev in events))
        # 2. The boss gate: 23:59 AND (every wave member cleared OR 120 s).
        gate_event = next(ev for ev in events if ev[-1]==dict(bank=2003,id=69,args=[0,gate,1]))
        self.assertTrue(has(gate_event,1,7,1,23,59,0))
        for r in waves:
            self.assertTrue(has(gate_event,3,0,2,1,0,r["completion_flag"]))
        timer = next(ev for ev in events if has(ev,1,0,0) and has(ev,3,0,0,1,0,started))
        self.assertEqual(timer[-2]["args"], [0,120.])
        # 3. The boss waits for that gate only (no 23:00 clock of its own) ...
        boss_start = next(ev for ev in events if has(ev,2003,69,0,record["active_flag"],1))
        self.assertTrue(has(boss_start,3,0,0,1,0,gate))
        self.assertFalse(has(boss_start,1,7))
        # ... then appears through 690050 + the arena effect, once (not on a reload).
        member = record["members"][0]
        spawn = next(ev for ev in events if has(ev,2004,8,member["entity"],native.SPAWN_EFFECT))
        fx = [n for n,i in enumerate(spawn) if (i["bank"],i["id"])==(2006,3)]
        self.assertEqual([spawn[n]["args"] for n in fx], [[2,member["entity"],900,690050],[2,member["entity"],900,690048]])
        enable = spawn.index(dict(bank=2004,id=1,args=[member["entity"],1]))
        self.assertLess(fx[-1], enable)
        skip = spawn[fx[0]-1]
        self.assertEqual((skip["bank"],skip["id"],skip["args"][1:]), (1003,1,[1,0,member["spawned_flag"]]))
        # The skip covers exactly the effect block (sfx, 2.5 s, sfx, 4 s) and lands on activation.
        self.assertEqual(skip["args"][0], 4)
        self.assertEqual(spawn[fx[0]+4], dict(bank=2004,id=35,args=[member["entity"],1]))

    def test_native_day_choice_releases_only_current_day_and_never_after_clear(self):
        out,records=self.compile_night(1,choices=True)
        selector=out["events"][-1]["instructions"]
        labels={i["id"]:n for n,i in enumerate(selector) if i["bank"]==1014}
        for day in (1,2,3):
            for cleared in (False,True):
                flags={7500:True,7505:day>=2,7510:day>=3,records[0]["completion_flag"]:cleared}
                pc=0
                while pc<len(selector):
                    i=selector[pc];b,op,args=i["bank"],i["id"],i["args"]
                    if (b,op)==(1003,2) and flags.get(args[3],False)==bool(args[1]):break
                    if (b,op)==(1003,101) and flags.get(args[3],False)==bool(args[1]):pc=labels[args[0]]
                    if (b,op)==(2003,69):flags[args[1]]=bool(args[2])
                    if (b,op)==(1000,4):break
                    pc+=1
                self.assertEqual([bool(flags.get(r["selection_gate"])) for r in records],
                                 [not cleared and n==day for n in (1,2,3)])

    def test_day_alternatives_keep_one_reward_and_reserved_actor_gates(self):
        out,records=self.compile_night(1,choices=True)
        self.assertEqual(len({r["completion_flag"] for r in records}),1)
        self.assertEqual([r["target"] for r in records],[5,6.5,8])
        selector=out["events"][-1]["instructions"]
        proximity=next(n for n,i in enumerate(selector) if (i["bank"],i["id"])==(3,2))
        for record in records:
            self.assertIn(dict(bank=1003,id=2,args=[0,1,0,record["selection_gate"]]),selector[:proximity])
        for record in records:
            self.assertEqual(record["reward_allocated"],500)
            first=record["members"][0]
            start=next(e["instructions"] for e in out["events"] if dict(bank=2003,id=69,args=[0,record["active_flag"],1]) in e["instructions"])
            gate=dict(bank=3,id=0,args=[0,1,0,record["selection_gate"]])
            self.assertLess(start.index(gate),start.index(dict(bank=2003,id=69,args=[0,record["active_flag"],1])))
            self.assertIn(dict(bank=2004,id=5,args=[first["entity"],0]),start[:start.index(gate)])
            self.assertFalse(any((i["bank"],i["id"])==(2003,54) for i in start))

    def test_script_actor_keeps_variant_and_native_progression_identity(self):
        out,record=self.compile_night(1,inplace=True)
        actor=record["members"][0]
        self.assertEqual(actor["variation"],3)
        self.assertEqual(actor["entity"],48400800)
        self.assertTrue({48405100,48405101}.issubset(actor["groups"]))
        self.assertTrue(actor["preserve_native_links"])
        self.assertIn(dict(bank=1012,id=3,args=[0,0,3]),out["events"][0]["instructions"])
        self.assertFalse(any(i["bank"]==2004 and i["id"] in (1,5) for e in out["events"] for i in e["instructions"]))

    def test_preboss_stage_blocks_main_and_completion(self):
        out,record=self.compile_night(1,preboss=True)
        preliminary,main=record["members"]
        finished=next(e for e in out["events"] if dict(bank=3,id=0,args=[0,1,0,preliminary["dead_flag"]]) in e["instructions"] and e["instructions"][-1]["bank"]==2003)
        stage_flag=finished["instructions"][-1]["args"][1]
        mark=dict(bank=2004,id=8,args=[main["entity"],native.READY_EFFECT])
        activation=next(e["instructions"] for e in out["events"] if mark in e["instructions"])
        self.assertLess(activation.index(dict(bank=3,id=0,args=[0,1,0,stage_flag])),activation.index(mark))
        main_gate=next(e["instructions"] for e in out["events"] if dict(bank=2003,id=69,args=[0,7504,1]) in e["instructions"])
        self.assertIn(dict(bank=3,id=0,args=[0,1,0,main["active_flag"]]),main_gate)
        completion=next(e["instructions"] for e in out["events"] if dict(bank=2003,id=69,args=[0,7502,1]) in e["instructions"])
        self.assertIn(dict(bank=3,id=0,args=[0,1,0,stage_flag]),completion)

    def test_second_night_requires_first_night_completion(self):
        for day,expected in ((1,0),(2,1)):
            out,_=self.compile_night(day)
            start=out["events"][0]["instructions"]
            self.assertIn(dict(bank=3,id=0,args=[1,expected,0,7505]),start)

    def test_final_phase_death_gates_native_progression(self):
        out,record=self.compile_night(1)
        stage_finish=next(e["instructions"] for e in out["events"] if all(dict(bank=3,id=0,args=[0,1,0,a["dead_flag"]]) in e["instructions"] for a in record["members"]))
        for actor in record["members"]:
            self.assertIn(dict(bank=3,id=0,args=[0,1,0,actor["dead_flag"]]),stage_finish)
        completion=next(e["instructions"] for e in out["events"] if dict(bank=2003,id=69,args=[0,7502,1]) in e["instructions"])
        self.assertEqual(completion[-1],dict(bank=2003,id=69,args=[0,7502,1]))
        self.assertFalse(any(i==dict(bank=2003,id=69,args=[0,7502,1]) for i in out["events"][0]["instructions"]))

    def test_unload_cannot_report_member_dead(self):
        out,record=self.compile_night(1)
        for actor in record["members"]:
            event=next(e for e in out["events"] if dict(bank=2003,id=69,args=[0,actor["dead_flag"],1]) in e["instructions"])
            instructions=event["instructions"]
            death=instructions.index(dict(bank=2003,id=69,args=[0,actor["dead_flag"],1]))
            self.assertIn(dict(bank=4,id=5,args=[2,actor["entity"],native.SPAWN_EFFECT,1,0,1.0]),instructions[:death])
            self.assertIn(dict(bank=4,id=14,args=[2,actor["entity"],5,0,0,1.0]),instructions[:death])
            self.assertIn(dict(bank=4,id=7,args=[2,actor["entity"],1,0,1.0]),instructions[:death])
            # Reloading a still-live member must restore its per-instance
            # receipt; its global activation flag cannot substitute for it.
            restores=[e["instructions"] for e in out["events"] if
                      dict(bank=2004,id=8,args=[actor["entity"],native.READY_EFFECT]) in e["instructions"]]
            self.assertEqual(len(restores),2)
            self.assertIn(dict(bank=0,id=0,args=[0,1,2]),instructions[:death])
            lifecycle=next(code for code in restores if code is not instructions)
            self.assertIn(dict(bank=3,id=0,args=[0,1,0,actor["spawned_flag"]]),lifecycle)
            enable=lifecycle.index(dict(bank=2004,id=1,args=[actor["entity"],1]))
            loaded=lifecycle.index(dict(bank=4,id=7,args=[1,actor["entity"],1,0,1.]))
            self.assertLess(enable,loaded)
            self.assertFalse(any(i["bank"]==1000 and i["id"]==2 for i in lifecycle))
            self.assertIn(dict(bank=3,id=0,args=[-2,1,0,actor["dead_flag"]]),lifecycle)
            retry=next(e["instructions"] for e in out["events"] if
                       dict(bank=1001,id=0,args=[.5]) in e["instructions"] and
                       dict(bank=2004,id=1,args=[actor["entity"],1]) in e["instructions"])
            self.assertIn(dict(bank=3,id=0,args=[0,1,0,actor["spawned_flag"]]),retry)
            self.assertIn(dict(bank=1003,id=2,args=[0,1,0,actor["dead_flag"]]),retry)
            self.assertFalse(any(i==dict(bank=2003,id=69,args=[0,actor["dead_flag"],1]) for i in lifecycle))

    def test_native_bar_waits_for_ready_npc_and_tracks_native_group(self):
        out,record=self.compile_night(1)
        first,second=record["members"]
        bar=next(e["instructions"] for e in out["events"] if
                 any(i["bank"]==2003 and i["id"]==11 and i["args"][:3]==[1,first["entity"],0] for i in e["instructions"]))
        ready=bar.index(dict(bank=3,id=0,args=[3,1,0,first["active_flag"]]))
        show=next(n for n,i in enumerate(bar) if i["bank"]==2003 and i["id"]==11 and i["args"][0]==1)
        self.assertLess(ready,show)
        self.assertEqual(bar[show]["args"][1],first["entity"])
        group=first["groups"][0]
        self.assertTrue(5000<=group%10000<6000)
        self.assertTrue(all(m["groups"][0]==group for m in record["members"]))
        name=bar[show]["args"][3]
        self.assertIn(dict(bank=2003,id=102,args=[1,name,group]),bar)
        successor_bar=out["events"][-1]["instructions"]
        self.assertIn(dict(bank=3,id=0,args=[3,0,0,first["active_flag"]]),successor_bar)
        self.assertIn(dict(bank=2003,id=11,args=[1,second["entity"],0,name]),successor_bar)

    def test_actor_rating_reward_is_paid_once_across_phases(self):
        _,record=self.compile_night(1)
        self.assertEqual(record["reward_budget"],500)
        self.assertEqual(record["reward_allocated"],500)
        self.assertEqual(record["reward_basis"],"actor_difficulty")

    def test_hud_names_do_not_link_unrelated_identical_bosses(self):
        compiler=native.Compiler.__new__(native.Compiler)
        compiler.name_ids,compiler.names={},{}
        first=compiler.text("Bonemass","slot-a")
        second=compiler.text("Bonemass","slot-b")
        self.assertNotEqual(first,second)
        self.assertEqual(compiler.names[str(first)],compiler.names[str(second)])

    def test_native_bar_releases_on_escape_unload_and_player_death(self):
        out,record=self.compile_night(1)
        bar=out["events"][-1]["instructions"]
        anchor=record["members"][-1]["entity"]
        self.assertIn(dict(bank=3,id=3,args=[-3,0,20000,anchor,60.,1]),bar)
        self.assertIn(dict(bank=4,id=20,args=[-3,anchor,0,0,1.]),bar)
        self.assertIn(dict(bank=4,id=14,args=[-3,anchor,5,0,0,1.]),bar)
        self.assertIn(dict(bank=4,id=14,args=[-3,20000,5,0,0,1.]),bar)
        self.assertIn(dict(bank=2003,id=66,args=[0,5000,0]),bar)
        self.assertIn(dict(bank=2003,id=66,args=[0,5001,0]),bar)

    def test_each_actor_receives_its_own_native_activation_receipt(self):
        out,record=self.compile_night(1)
        for actor in record["members"]:
            self.assertEqual(actor["ready_effect"],native.READY_EFFECT)
            mark=dict(bank=2004,id=8,args=[actor["entity"],native.READY_EFFECT])
            event=next(e for e in out["events"] if mark in e["instructions"])
            created=dict(bank=4,id=7,args=[3,actor["entity"],1,0,1.])
            self.assertLess(event["instructions"].index(created),event["instructions"].index(mark))
            self.assertFalse(any(i["bank"]==2003 and i["id"]==54 for i in event["instructions"]))
            start=out["events"][0]["instructions"]
            self.assertIn(dict(bank=2004,id=5,args=[actor["entity"],0]),start)
            enabled=dict(bank=2004,id=5,args=[actor["entity"],1])
            self.assertLess(event["instructions"].index(enabled),event["instructions"].index(created))
            self.assertLess(event["instructions"].index(dict(bank=2004,id=1,args=[actor["entity"],1])),event["instructions"].index(created))


class NativeInstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.manifest = self.root/"data/poopreign/native_manifest.json"
        self.owned = self.root/"extracted/poopreign/native_owned.json"
        self.patcher = patch.multiple(native, ROOT=self.root, MANIFEST=self.manifest, OWNED=self.owned)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.closed = patch.object(native, "closed")
        self.closed.start()
        self.addCleanup(self.closed.stop)
        self.stage = self.root/"extracted/staging"
        for file, data in {"mod/regulation.bin": b"original regulation",
                           "data/poopreign/params.json": b"original fingerprints",
                           "data/poopreign/installed_rows.json": b"original index"}.items():
            self.put(self.root/file, data)
        self.put(self.stage/"mod/regulation.bin", b"appended regulation")
        self.put(self.stage/"mod/msg/engus/item_dlc01.msgbnd.dcx", b"native names")
        self.put(self.stage/"mod/event/m48_00_00_00.emevd.dcx", b"new event")
        self.put(self.stage/"mod/map/mapstudio/m48_00_00_00.msb.dcx", b"new map")
        self.plan = dict(seed=1, night={"1": "night.guardian_ape", "2": "night.isshin_the_sword_saint"},
                         encounters=[], maps=[dict(map="m48_00_00_00")], regulation_sha256=native.digest(self.root/"mod/regulation.bin"))

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def generate(self, *args, **kwargs):
        self.put(self.root/"data/poopreign/params.json", b"new fingerprints")
        self.put(self.root/"data/poopreign/installed_rows.json", b"new index")

    def installed(self):
        with patch.object(native.subprocess, "run", side_effect=self.generate):
            native.install(self.stage, self.plan)

    def assert_restored(self):
        self.assertEqual((self.root/"mod/regulation.bin").read_bytes(), b"original regulation")
        self.assertEqual((self.root/"data/poopreign/params.json").read_bytes(), b"original fingerprints")
        self.assertEqual((self.root/"data/poopreign/installed_rows.json").read_bytes(), b"original index")
        self.assertFalse((self.root/"mod/event/m48_00_00_00.emevd.dcx").exists())
        self.assertFalse(self.manifest.exists())
        self.assertFalse(self.owned.exists())

    def test_round_trip_restores_exact_previous_bytes(self):
        self.installed()
        self.assertTrue(json.loads(self.manifest.read_text())["installed"])
        native.uninstall()
        self.assert_restored()

    def test_unowned_override_is_preserved(self):
        path = self.root/"mod/event/m48_00_00_00.emevd.dcx"
        self.put(path, b"another mod")
        with self.assertRaisesRegex(RuntimeError, "Unowned override"):
            native.install(self.stage, self.plan)
        self.assertEqual(path.read_bytes(), b"another mod")
        self.assertFalse(self.owned.exists())

    def test_concurrent_regulation_change_is_preserved(self):
        path = self.root/"mod/regulation.bin"
        self.put(path, b"owner edit")
        with self.assertRaisesRegex(RuntimeError, "regulation changed"):
            native.install(self.stage, self.plan)
        self.assertEqual(path.read_bytes(), b"owner edit")

    def test_external_edit_blocks_uninstall_before_any_restore(self):
        self.installed()
        self.put(self.root/"mod/event/m48_00_00_00.emevd.dcx", b"owner edit")
        with self.assertRaisesRegex(RuntimeError, "changed externally"):
            native.uninstall()
        self.assertEqual((self.root/"mod/regulation.bin").read_bytes(), b"appended regulation")
        self.assertTrue(self.owned.exists())

    def test_partial_metadata_failure_rolls_back(self):
        def fail(*args, **kwargs):
            self.generate()
            raise subprocess.CalledProcessError(1, "metadata generator")
        with patch.object(native.subprocess, "run", side_effect=fail):
            with self.assertRaises(subprocess.CalledProcessError):
                native.install(self.stage, self.plan)
        self.assert_restored()

    def test_paths_cannot_escape_owned_directories(self):
        for relative in ("../outside", "src/app.cpp", "data/enemies.json"):
            with self.assertRaises(ValueError):
                native.owned_target(relative)

    def test_stale_staged_files_are_not_installed(self):
        self.put(self.stage/"mod/event/old_generation.emevd.dcx", b"stale native script")
        self.installed()
        self.assertFalse((self.root/"mod/event/old_generation.emevd.dcx").exists())

    def test_missing_package_output_is_rejected_before_install(self):
        (self.stage/"mod/map/mapstudio/m48_00_00_00.msb.dcx").unlink()
        with self.assertRaisesRegex(RuntimeError,"staged output is missing"):
            native.install(self.stage,self.plan)
        self.assert_restored()


if __name__ == "__main__":
    unittest.main()
