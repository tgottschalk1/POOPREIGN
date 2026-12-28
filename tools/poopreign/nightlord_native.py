"""Native final-arena adapter, using reserved MSB actors and EMEVD receipts.

All actors are real native parts. No original/proxy boss is killed to win, and
no DLL census or missing/unloaded actor can grant completion.
"""
from copy import deepcopy
import math

import nightlord_graph as graph

MAP = "m19_00_00_00"
MENU_ROW = 0
ADAPTER = "custom_nightlord_native_v1"


def compile_fight(compiler, out, anchor, design, boss_pool):
    cfg = compiler.config.get("nightlord", {}).get("custom_pool", {})
    plan = graph.prepare(design, boss_pool, lambda pool, key: compiler.rng(key).choice(pool),
                         cfg.get("max_active_actors", 128), cfg.get("max_reserved_actors", 1024))
    expanded = []
    for segment in plan["segments"]:
        e = dict(id=design["id"] + "/" + segment["key"], name=design["name"], difficulty=design["difficulty"],
                 enabled=True, status="IMPLEMENTED", pools=["custom_nightlord"],
                 spawn=dict(type="encounter", stages=[dict(actors=segment["actors"], trigger="start", phase="main")]))
        # Use exactly the existing controller/phase/asset eligibility checks.
        reason = compiler.eligibility(e, final=True)
        if reason:
            raise ValueError(reason)
        members = compiler.parts_for(e)
        expanded.append((e, members))
    total = sum(len(members) for _, members in expanded)
    if total > cfg.get("max_reserved_actors", 1024):
        raise ValueError("complete source phases exceed reserved final-arena actor budget")
    for round_ in plan["rounds"]:
        cost = sum(len(expanded[s][1]) for s in round_["segments"])
        if cost > cfg.get("max_active_actors", 128):
            raise ValueError("complete source phases/companions exceed final-round actor budget")
    b = compiler.bc.ins
    active, done = compiler.flag(out), compiler.flag(out)
    # A fresh arena namespace has sufficient event space for all 500 goblins;
    # actual lifecycle flags remain in the engine's registered 8xxx/9xxx banks.
    out["event_next"] = out["prefix"] + 3000
    out["event_limit"] = out["prefix"] + 8000
    start = [b(1003, 6, 0, 1), b(1003, 2, 0, 1, 0, 7512),
             b(3, 0, 1, 1, 0, 7510), b(3, 2, 1, 1, 10000, 19002801, 1),
             b(0, 0, 0, 1, 1), b(2003, 66, 0, 7511, 1), b(2003, 66, 0, active, 1)]
    compiler.event(out, start)
    records = []
    bar_owned = compiler.flag(out)
    compiler.event(out, [b(2000,2,0), b(2003,66,0,bar_owned,0)])
    for segment, (e, _) in zip(plan["segments"], expanded):
        # Full roots have distinct source-based floor positions; branches use a
        # one-shot native floor-copy warp to their actual dead parent's position.
        values = deepcopy(segment["actors"])
        flat = []
        for a in values:
            for _ in range(a["count"]):
                n = len(flat)
                radius, angle = 3.5 * math.sqrt(n), n * 2.39996323
                offset = a.get("offset", [0, 0])
                flat.append({**a, "count": 1, "offset": [offset[0] + radius * math.cos(angle), offset[1] + radius * math.sin(angle)]})
        e["spawn"]["stages"][0]["actors"] = flat
        record = compiler.compile_encounter(out, [anchor], e, MAP + "/" + e["id"], 3, design["difficulty"], 1,
                                            start_gate=done, final=True, native_hud=True)
        record.update(category="custom_nightlord", custom_nightlord=design["id"],
                      hud_round=segment["round"], health_bar_mode="shared_per_round")
        records.append(record)
    # Wire gates after actual member identities exist. During assembly, the
    # global completion flag is a unique placeholder in each start event; it is
    # replaced before serialization. Inline conditions save one persistent flag
    # and one event per segment, which matters for the entire boss catalog.
    # All ordinary disable/readiness/ownership ordering remains in that event.
    for segment, record in zip(plan["segments"], records):
        gate = segment["gate"]
        inst = [b(1003, 6, 0, 1), b(1003, 2, 0, 1, 0, done), b(3, 0, 0, 1, 0, active)]
        if gate["kind"] in ("cleared", "released", "delay", "health_below", "death"):
            parent = records[gate["segments"][0] if gate["kind"] == "cleared" else gate["segment"]]
            if gate["kind"] == "cleared":
                inst += [b(3, 0, 0, 1, 0, records[s]["completion_flag"]) for s in gate["segments"]]
            elif gate["kind"] in ("released", "delay"):
                inst += [b(3, 0, 0, 1, 0, parent["active_flag"])]
                if gate["kind"] == "delay":
                    inst += [b(1001, 0, float(gate["delay_s"]))]
            else:
                roots = [m for i, m in enumerate(parent["members"]) if m["root"] == i and m["registry"] == gate["actor"]]
                root = roots[gate.get("instance", 0)]
                if gate["kind"] == "death":
                    root_index = parent["members"].index(root)
                    family = [m for m in parent["members"] if m["root"] == root_index and m["required"]]
                    inst += [b(3, 0, 0, 1, 0, m["dead_flag"]) for m in family]
                    # Each branch child appears at its own parent's death site,
                    # without moving or retiring surviving siblings.
                    terminal = family[-1]
                    for m in record["members"]:
                        if m["after"] is not None:
                            continue
                        for event in out["events"]:
                            if event["instructions"][-1:] == [b(2003, 69, 0, m["dead_flag"], 1)]:
                                ready = next(i for i, ins in enumerate(event["instructions"]) if ins == b(2004, 8, m["entity"], 99991000))
                                event["instructions"].insert(ready, b(2004, 42, m["entity"], 2, terminal["entity"], 900, terminal["entity"]))
                                break
                else:
                    # A lethal blow must also release a late join, but only after
                    # this particular parent was actually spawned and observed.
                    inst += [b(3, 0, 0, 1, 0, root["spawned_flag"]),
                             b(4, 2, -1, root["entity"], 5, float(gate["fraction"]), 0, 1.),
                             b(3, 0, -1, 1, 0, root["dead_flag"]), b(0, 0, 0, 1, -1)]
        elif gate["kind"] == "initial_delay":
            inst += [b(1001, 0, float(gate["delay_s"]))]
        marker = b(3, 0, 0, 1, 0, done)
        starts = [event for event in out["events"]
                  if event["instructions"][-1:] == [b(2003, 69, 0, record["active_flag"], 1)]]
        if len(starts) != 1 or starts[0]["instructions"].count(marker) != 1:
            raise ValueError("Final stage entry placeholder must bind exactly once")
        instructions = starts[0]["instructions"]
        pos = instructions.index(marker)
        instructions[pos:pos+1] = inst
    # A solo complete encounter can itself have death-separated source phases.
    # Give each a fresh gauge too; carry-HP/threshold transformations retain the
    # source's continuous pool. Multi-root rounds remain one aggregate fight.
    windows = []
    for round_ in plan["rounds"]:
        members = [m for s in round_["segments"] for m in records[s]["members"] if m["required"]]
        groups = [members]
        if len(round_["segments"]) == 1:
            all_members = records[round_["segments"][0]]["members"]
            roots = [i for i,m in enumerate(all_members) if m["root"] == i]
            if len(roots) == 1:
                phase = 0
                phase_after = {None: 0}
                for i,m in enumerate(all_members):
                    parent = m["after"]
                    if parent is not None and compiler.defs[all_members[parent]["registry"]].get("successor", {}).get("id") == m["registry"]:
                        if not m.get("at_hp_ratio"):
                            phase += 1
                        phase_after[parent] = phase
                groups = [[m for m in members if phase_after.get(m["after"], 0) == p] for p in range(phase + 1)]
        for phase, group_members in enumerate(groups):
            if group_members:
                windows.append((round_, phase, group_members))
    hud = []
    for round_, phase, members in windows:
        group = compiler.group(out)
        clear = compiler.flag(out)
        for m in members:
            m["groups"][1] = group
        finish = [b(1003, 6, 0, 1), b(3, 0, 0, 1, 0, active)]
        finish += [b(3, 0, 0, 1, 0, m["dead_flag"]) for m in members]
        finish += [b(2003, 66, 0, clear, 1)]
        compiler.event(out, finish)
        label = round_["name"]
        # Single sequential bosses reveal only that current opponent. Multi-boss
        # rounds keep their authored encounter title, with no phase numbering.
        roots = [m for s in round_["segments"] for i, m in enumerate(records[s]["members"]) if m["root"] == i]
        if len(roots) == 1 and len(windows) > 1 and not design["stages"][plan["segments"][round_["segments"][0]]["source_stage"]].get("name"):
            label = compiler.defs[members[0]["registry"]].get("display_name", label)
            actor = plan["segments"][round_["segments"][0]]["actors"][0]
            if members[0]["registry"] == actor["id"] and actor.get("label"):
                label = actor["label"]
        text = compiler.text(label, design["id"] + f"/round{round_['index']}/phase{phase}")
        compiler.final_boss_bar(out, members, group, clear, text, bar_owned)
        hud.append(dict(round=round_["index"], group=group, completion_flag=clear,
                        name_id=text, name=label, members=[m["entity"] for m in members]))
    complete = [b(1003, 6, 0, 1), b(1003, 2, 0, 1, 0, 7512), b(3, 0, 0, 1, 0, active)]
    complete += [b(3, 0, 0, 1, 0, r["completion_flag"]) for r in records]
    complete += [b(2003, 66, 0, done, 1)]
    # Copy the real final victory/reward tail, with parameters bound to a real
    # retained actor. Its HP trigger is replaced by ALL choreography receipts.
    complete += compiler.bind_common_tail(90075901, 3, [records[-1]["members"][-1]["entity"], 750000, 907500000])
    compiler.event(out, complete)
    # Retain the arena's native result transition (7512 -> 4000 -> 7000). None of
    # the old boss controllers or their HP-based completion scripts are called.
    compiler.event(out, [b(3, 0, 0, 1, 0, 7512), b(2007, 19, 4000), b(1001, 0, 15.), b(2003, 66, 0, 7000, 1)])
    return dict(adapter=ADAPTER, encounter=design["id"], name=design["name"], map=MAP,
                menu_row=MENU_ROW, active_flag=active, completion_flag=done,
                victory_flag=7512, health_bar=deepcopy(graph.HUD_POLICY), rounds=hud,
                segments=[r["slot"] for r in records], reserved_actors=total,
                original_bosses_removed=True, vanilla_fallback=False,
                verified_in_game=False)
