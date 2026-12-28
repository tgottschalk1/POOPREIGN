"""Validate extracted Hollow Knight attack geometry and generated fight manifests.

This is an offline package-integrity check. It does not claim native hitbox,
projectile, animation, or gameplay parity has been verified in Nightreign.
"""
import json
import math
import sys
import subprocess
from pathlib import Path

from build_arena import ROOT, TOOL
from build_encounters import PROFILES, VISUAL_EFFECTS, source_choice_conditions, source_choice_policy
from combat_source import actions

sys.path.insert(0, str(ROOT / "tools/convert"))
from hk_spline import decode_clip


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def finite_tree(value):
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return True
    if isinstance(value, (int, float)):
        return math.isfinite(value)
    if isinstance(value, list):
        return all(finite_tree(item) for item in value)
    if isinstance(value, dict):
        return all(finite_tree(item) for item in value.values())
    return False


def validate_encounter(key):
    source_dir = ROOT / "extracted/hollow_knight" / key / "boss"
    source = load(source_dir / "boss.json")
    package = load(ROOT / "extracted/hollow_knight/build" / ("encounter_" + key) / "combat.json")
    for fsm in source.get("source_fsm",[]):
        for state in fsm.get("fsm",{}).get("states",[]):
            data=state.get("actionData",{})
            for index,name in enumerate(data.get("actionNames",[])):
                if not data.get("actionEnabled",[])[index] or not name.endswith(("SendRandomEventV2","SendRandomEventV3")):
                    continue
                decoded=actions(state,strict=True,only=name.rsplit(".",1)[-1])
                if len(decoded)!=1:
                    raise ValueError(f"{key}/{state['name']}: active {name} was not decoded")
                params=decoded[0]["params"]
                if len(params.get("events",[]))!=len(params.get("weights",[])):
                    raise ValueError(f"{key}/{state['name']}: source choice event/weight arrays differ")
                if "eventMax" in params and len(params["events"])!=len(params["eventMax"]):
                    raise ValueError(f"{key}/{state['name']}: source choice repeat-limit array differs")
    animations = source["animations"]
    catalog = package["source_hitbox_catalog"]
    if not catalog:
        raise ValueError(f"{key}: no transformed source damage colliders")
    for name, entry in catalog.items():
        if entry["source_object"] != name or not entry["colliders"]:
            raise ValueError(f"{key}: malformed hitbox catalogue item {name}")
        if not finite_tree(entry):
            raise ValueError(f"{key}: non-finite source hitbox geometry {name}")
        if not entry.get("native_capsules"):
            raise ValueError(f"{key}: no usable native capsule approximation for {name}")
        if any(capsule["radius"] <= 0 or len(capsule["a"]) != 3 or len(capsule["b"]) != 3
               for capsule in entry["native_capsules"]):
            raise ValueError(f"{key}: invalid native capsule approximation for {name}")
        for shape in entry["colliders"]:
            if shape["type"] == "PolygonCollider2D" and any(len(path) < 3 for path in shape.get("paths", [])):
                raise ValueError(f"{key}: degenerate polygon collider {name}")
    mapped = 0
    for plan_name, steps in package["plans"].items():
        for step in steps:
            for field in ("sprite", "effect", "projectile"):
                clip=step.get(field)
                if clip and clip not in animations:
                    raise ValueError(f"{key}/{plan_name}: missing source {field} animation {clip}")
            expected_effect=VISUAL_EFFECTS.get(key,{}).get(step["source_state"],"")
            if package.get("fidelity_version", 1)<2 and key!="pure_vessel" and step.get("effect","")!=expected_effect:
                raise ValueError(f"{key}/{plan_name}: source visual effect mapping was lost")
            for hitbox in step.get("source_hitboxes", []):
                if hitbox["source_object"] not in catalog or not finite_tree(hitbox):
                    raise ValueError(f"{key}/{plan_name}: invalid source hitbox reference")
                mapped += 1
    plan_names=set(package["plans"])
    for phase,weights in package["phase_weights"].items():
        if not weights or not set(weights).issubset(plan_names):
            raise ValueError(f"{key}: phase {phase} has invalid move-family weights")
        if any(entry["weight"]<=0 for entry in weights.values()):
            raise ValueError(f"{key}: phase {phase} has a nonpositive move weight")
    exact=package.get("source_choice_policy")
    if not exact or set(exact.get("states",{}))!={"1","2","3"} or set(exact.get("phase_moves",{}))!={"1","2","3"}:
        raise ValueError(f"{key}: generated source choice policy is incomplete")
    if exact!=source_choice_policy(key,source):
        raise ValueError(f"{key}: generated move policy differs from the extracted PlayMaker choices")
    alternate=exact.get("alternates",{})
    expected_alternate={name:branch["phase_moves"] for name,branch in alternate.items()}
    if package.get("alternate_phase_weights",{})!=expected_alternate:
        raise ValueError(f"{key}: alternate runtime weights differ from extracted PlayMaker choices")
    if package.get("source_choice_conditions")!=source_choice_conditions(key,source):
        raise ValueError(f"{key}: runtime choice range conditions differ from source FSM data")
    if key=="watcher_knights" and "backroll" not in plan_names:
        raise ValueError("Watcher Knights source Double policy lacks its reverse-roll plan")
    for phase in ("1","2","3"):
        moves=exact["phase_moves"][phase]
        if not set(moves).issubset(plan_names):
            raise ValueError(f"{key}: source choice maps to a missing native move family")
        if package["phase_weights"].get(phase)!=moves:
            raise ValueError(f"{key}: generated source choice differs from phase {phase} policy")
        if not exact["states"][phase].get("events"):
            raise ValueError(f"{key}: source choice state {phase} has no mapped events")
        if any(event["family"] not in plan_names or not math.isfinite(event["weight"]) or event["weight"]<=0
               or event["max_consecutive"]<1 for event in exact["states"][phase]["events"]):
            raise ValueError(f"{key}: malformed mapped source choice event in phase {phase}")
    for branch,branch_data in alternate.items():
        for phase,weights in branch_data["phase_moves"].items():
            if phase not in ("1","2","3") or not weights or not set(weights).issubset(plan_names):
                raise ValueError(f"{key}: alternate branch {branch} has invalid phase weights")
            if any(entry["weight"]<=0 for entry in weights.values()):
                raise ValueError(f"{key}: alternate branch {branch} has a nonpositive weight")
    return len(catalog), mapped


def validate_pure_vessel():
    root = ROOT / "extracted/hollow_knight/build"
    candidates = sorted(root.glob("*-combat"), key=lambda p: p.name)
    if not candidates:
        raise ValueError("Pure Vessel offline combat package is missing")
    package_dir = candidates[-1]
    source = load(ROOT / "extracted/hollow_knight/pure_vessel_boss/boss.json")
    combat = load(package_dir / "combat.json")
    tae = load(package_dir / "tae_report.json")
    for plan_name, steps in combat["plans"].items():
        for step in steps:
            for field in ("sprite", "effect", "projectile"):
                clip = step.get(field)
                if clip and clip not in source["animations"]:
                    raise ValueError(f"Pure Vessel/{plan_name}: missing {field} clip {clip}")
    if combat.get("fidelity_version", 1)>=2:
        validate_timeline("pure_vessel", combat, source, package_dir)
        jump = combat["plans"]["dstab"][1]
        m = jump["motion"]
        peak = m["y"] + m["vy"] * jump["duration"] - .5 * m["gravity"] * jump["duration"]**2
        if not math.isclose(peak, 4.65125, abs_tol=.001):
            raise ValueError("Pure Vessel downstab no longer reaches its source-derived apex")
        native_jump = load(package_dir / "clips" / f"{jump['animation']}.json")
        samples = native_jump["root_motion"]["samples"]
        if max(p[1] for p in samples) < 4.64 or abs(samples[-1][1]) > .001:
            raise ValueError("Pure Vessel native root motion lacks its source jump/landing")
        dash = combat["plans"]["dash"][0]
        samples = load(package_dir / "clips" / f"{dash['animation']}.json")["root_motion"]["samples"]
        if abs(samples[-1][2]-samples[0][2]) < 1:
            raise ValueError("Pure Vessel native dash has no extracted translation")
        return package_dir.name, sum(len(s.get("projectiles", [])) for seq in combat["plans"].values() for s in seq)
    jump = combat["plans"]["dstab"][1]
    native_jump = load(package_dir / "clips" / f"{jump['animation']}.json")
    frame_count = native_jump.get("spline", {}).get("numFrames", 0)
    heights = [decode_clip(native_jump, i)[0][0][1] for i in range(frame_count)]
    if len(heights) < 3 or max(heights) < 1.0 or abs(heights[0]) > .01 or abs(heights[-1]) > .01:
        raise ValueError("Pure Vessel downstab Master bone lacks a vertical attack-capsule arc")
    if tae["events"].get("2", 0) < 1:
        raise ValueError("Pure Vessel TAE has no native projectile events")
    spec = load(package_dir / "spec.json")["rows"]
    bullet = next((row for row in spec if row["param"] == "Bullet" and row["id"] == 68421100), None)
    bullet_attack = next((row for row in spec if row["param"] == "AtkParam_Npc" and row["id"] == 684211000), None)
    projectile_behavior = next((row for row in spec if row["param"] == "BehaviorParam" and
                                row["id"] == 200000000 + 84210 * 1000 + 100), None)
    if not bullet or not bullet_attack or not projectile_behavior:
        raise ValueError("Pure Vessel projectile Bullet/AtkParam/BehaviorParam rows are incomplete")
    if bullet["set"].get("atkId_Bullet") != 684211000 or bullet["set"].get("life", 0) <= 0 or bullet["set"].get("hitRadius", 0) <= 0:
        raise ValueError("Pure Vessel projectile Bullet row has invalid attack or lifetime data")
    if projectile_behavior["set"].get("refType") != 1 or projectile_behavior["set"].get("refId") != 68421100:
        raise ValueError("Pure Vessel projectile behavior does not resolve to its Bullet row")
    event_data = load(package_dir / "events.json")["animations"]
    projectile_events = [event for anim in event_data.values() for event in anim["events"] if event["type"] == 2]
    if len(projectile_events) != 8:
        raise ValueError(f"Pure Vessel projectile volley should have 8 events, found {len(projectile_events)}")
    for event in projectile_events:
        values = {entry["offset"]: entry["i32"] for entry in event.get("set", [])}
        if values.get(0) != 221 or values.get(8) != 100 or not event.get("sample"):
            raise ValueError("Pure Vessel projectile TAE event has an unresolved socket, judge, or sample")
    model = load(package_dir / "model.json")
    dummy_bones = {int(dummy["id"]): int(dummy["bone"]) for dummy in model["dummies"]}
    downstab = next((row for row in spec if row["param"] == "AtkParam_Npc" and row.get("name") == "Pure Vessel Dstab Damage"), None)
    if not downstab:
        raise ValueError("Pure Vessel downstab attack judge is missing")
    attached = []
    for index in range(16):
        if downstab["set"].get(f"hit{index}_Radius", 0) <= 0:
            continue
        attached.extend((downstab["set"][f"hit{index}_DmyPoly1"], downstab["set"][f"hit{index}_DmyPoly2"]))
    if not attached or any(dummy_bones.get(dummy) != 0 for dummy in attached):
        raise ValueError("Pure Vessel downstab capsules are not attached to the animated Master bone")
    return package_dir.name, tae["events"].get("2", 0)


def validate_timeline(key, combat, source, package):
    """Check the packaged native clocks and damage rows, not just source drafts."""
    if not finite_tree(combat):
        raise ValueError(f"{key}: non-finite runtime manifest")
    rows = load(package / "spec.json")["rows"]
    npcs = {r["id"]: r for r in rows if r["param"] == "NpcParam"}
    attacks = {r["id"]: r for r in rows if r["param"] == "AtkParam_Npc"}
    behaviors = {(r["set"]["variationId"], r["set"]["behaviorJudgeId"]): r["set"]
                 for r in rows if r["param"] == "BehaviorParam"}
    events = load(package / "events.json")["animations"]
    requests = load(package / "anim_requests.json")
    native_clips = {c["anim_id"]: c for c in load(package / "clips/manifest.json")["clips"]}
    dummy_ids = {d["id"] for d in load(package / "model.json")["dummies"]}
    checked = set()
    sequences = [[combat["idle"]], [combat["death"]], *combat["plans"].values()]
    sequences += [[s] for s in combat.get("projectile_steps", [])]
    if combat.get("projectile_pool_size", 0):
        sequences.append([combat["projectile_idle"]])
    for sequence in sequences:
        for step in sequence:
            aid = step["animation"]
            request = step["request"]
            if requests.get(str(aid)) != request or not (3000 <= request <= 3039 or request == 20002 or 20005 <= request <= 20059):
                raise ValueError(f"{key}/{step['source_state']}: unsafe or mismatched native request {request}")
            if aid not in native_clips or step["start"] < 0 or step["duration"] <= 0 or step["start"] + step["duration"] > native_clips[aid]["duration"] + .001:
                raise ValueError(f"{key}: step lies outside its native animation clock")
            for field in ("sprite", "effect", "projectile"):
                if step.get(field) and step[field] not in source["animations"]:
                    raise ValueError(f"{key}: unresolved {field} {step[field]}")
            for shot in step.get("projectiles", []):
                flights = combat.get("projectile_steps", [])
                index = shot.get("flight_index", -1)
                if not 0 <= index < len(flights) or not 0 <= shot["time"] < step["duration"]:
                    raise ValueError(f"{key}: projectile flight or release time is invalid")
                if shot["clip"] not in source["animations"] or shot["life"] != flights[index]["duration"]:
                    raise ValueError(f"{key}: projectile sprite/lifetime differs from its damage host")
            if aid in checked:
                continue
            checked.add(aid)
            native_events = events[str(aid)]["events"]
            flags = {e["set"][0]["i32"] for e in native_events if e["type"] == 0}
            if not {27, 50}.issubset(flags):
                raise ValueError(f"{key}: timeline lacks native gravity/body-blocking controls")
            npc = combat["projectile_host"]["npc"] if step.get("kind", "").startswith("projectile") else combat["npc"]
            variation = npcs[npc]["set"]["behaviorVariationId"]
            for event in native_events:
                if not 0 <= event["start"] < event["end"] <= native_clips[aid]["duration"] + .001:
                    raise ValueError(f"{key}: invalid native event window")
                if event["type"] != 1:
                    continue
                judge = next(v["i32"] for v in event["set"] if v["offset"] == 8)
                behavior = behaviors.get((variation, judge))
                attack = attacks.get(behavior["refId"]) if behavior else None
                if not attack or behavior["refType"] != 0:
                    raise ValueError(f"{key}: native damage judge does not resolve")
                for i in range(16):
                    if attack["set"].get(f"hit{i}_Radius", 0) > 0:
                        if any(attack["set"][f"hit{i}_{suffix}"] not in dummy_ids for suffix in ("DmyPoly1", "DmyPoly2")):
                            raise ValueError(f"{key}: native damage dummy is missing")
    print(f"{key}: {len(checked)} native timelines and their damage references verified")


def validate_native_variants():
    root = ROOT / "extracted/hollow_knight/build"
    candidates = sorted(root.glob("*-combat"), key=lambda p: p.name)
    package = candidates[-1]
    variants = load(package / "native_variants.json")
    spec = load(package / "spec.json")["rows"]
    model = load(package / "model.json")
    scene_npcs = {load(path)["scenery_npc_param"] for path in
                  (ROOT / "data/arenas").glob("hollow_knight_*.json")}
    dummy_ids = {int(dummy["id"]) for dummy in model["dummies"]}
    if len(dummy_ids) != len(model["dummies"]):
        raise ValueError("native variant model contains duplicate dummy IDs")
    by_param = {}
    for row in spec:
        by_param.setdefault(row["param"], []).append(row)
    npc_rows = {row["id"]: row for row in by_param.get("NpcParam", [])}
    behavior_rows = by_param.get("BehaviorParam", [])
    attack_rows = {row["id"]: row for row in by_param.get("AtkParam_Npc", [])}
    base_npc = npc_rows.get(68421000)
    ragdoll = load(package / "ragdoll.json")
    if not base_npc or not all(0 <= base_npc["set"].get(f, -1) <= .001 for f in ("chrHitRadius", "chrHitHeight")):
        raise ValueError("Pure Vessel proxy still has a character-blocking capsule")
    if not ragdoll.get("bodies") or any(body["radius"] <= 0 for body in ragdoll["bodies"]):
        raise ValueError("Pure Vessel proxy is missing its native damage receiver")
    base_body = attack_rows.get(684210000)
    if not base_body or not any(base_body["set"].get(f"hit{i}_Radius", 0) > 0 for i in range(16)):
        raise ValueError("Pure Vessel pass-through body damage judge has no active hit capsule")
    variant_keys = set()
    for variant_index, variant in enumerate(variants.values()):
        variant_keys.add(("NpcParam", variant["npc"]))
        variant_keys.add(("NpcThinkParam", variant["think"]))
        variant_keys.update(("BehaviorParam", 200000000 + variant["variation"] * 1000 + judge)
                            for judge in [*range(11), 100])
        variant_keys.update(("AtkParam_Npc", 684217000 + variant_index * 1000 + judge)
                            for judge in range(11))
    collisions = []
    roster_dir = ROOT / "extracted/sekiro/roster_specs"
    for path in roster_dir.glob("*.json"):
        if path.name == "c8421.json":
            continue
        for row in load(path).get("rows", []):
            if (row["param"], row["id"]) in variant_keys:
                collisions.append((path.name, row["param"], row["id"]))
    if collisions:
        raise ValueError(f"native variant IDs collide with existing roster specs: {collisions[:5]}")
    for key, variant in variants.items():
        if variant["npc"] in scene_npcs:
            raise ValueError(f"{key}: native NPC ID collides with an arena host")
        npc = npc_rows.get(variant["npc"])
        if not npc or npc["set"]["behaviorVariationId"] != variant["variation"]:
            raise ValueError(f"{key}: missing or mismatched NpcParam variation")
        if not all(0 <= npc["set"].get(f, -1) <= .001 for f in ("chrHitRadius", "chrHitHeight")):
            raise ValueError(f"{key}: hidden native body retains a character-blocking capsule")
        combat = load(Path(variant["combat"]))
        if combat.get("fidelity_version", 1) >= 2:
            validate_timeline(key, combat, load(ROOT / "extracted/hollow_knight" / key / "boss/boss.json"), package)
        if combat["npc"] != variant["npc"] or combat["think"] != variant["think"]:
            raise ValueError(f"{key}: encounter does not use its native variation")
        arena=load(ROOT/"data/arenas"/("hollow_knight_"+key+".json"))
        offsets=combat.get("actor_spawns",[4.0])
        if not offsets or len(offsets)>8 or len(set(offsets))!=len(offsets):
            raise ValueError(f"{key}: invalid native actor roster")
        if any(abs(offset)>arena["half_width"] for offset in offsets):
            raise ValueError(f"{key}: actor spawn lies outside its arena bounds")
        expected_count={"sisters_of_battle":3,"watcher_knights":6}.get(key,1)
        if len(offsets)!=expected_count:
            raise ValueError(f"{key}: expected {expected_count} spawned actors, found {len(offsets)}")
        if not 1 <= combat.get("max_active_actors", len(offsets)) <= len(offsets):
            raise ValueError(f"{key}: invalid simultaneous actor limit")
        behaviors = [row for row in behavior_rows if row["set"].get("variationId") == variant["variation"]]
        if len(behaviors) < 2:
            raise ValueError(f"{key}: native BehaviorParam variation is incomplete")
        for behavior in behaviors:
            if behavior["set"]["refType"] != 0:
                continue
            attack = attack_rows.get(behavior["set"]["refId"])
            if not attack:
                raise ValueError(f"{key}: behavior references a missing native attack")
            for index in range(16):
                radius = attack["set"].get(f"hit{index}_Radius", 0)
                if radius > 0:
                    for suffix in ("DmyPoly1", "DmyPoly2"):
                        if attack["set"][f"hit{index}_{suffix}"] not in dummy_ids:
                            raise ValueError(f"{key}: attack references a missing native dummy")
        manifest = load(Path(variant["combat"]))
        if manifest["model"] != "c8421":
            raise ValueError(f"{key}: unexpected native model host")
    print(f"native variants: {len(variants)} unique NPC variations; all attack dummies resolve")


def world_path(key):
    """Exported world: Silksong encounters (silksong_<key>) live under extracted/silksong/<key>."""
    base = ROOT/"extracted/silksong"/key.removeprefix("silksong_") if key.startswith("silksong_") else ROOT/"extracted/hollow_knight"/key
    return base/"world/world.json"


def main():
    arenas = {}
    for path in (ROOT / "data/arenas").glob("hollow_knight_*.json"):
        config = load(path)
        arenas[config["boss_key"]] = config
    expected = {"pure_vessel", *PROFILES.keys()}
    if not expected <= set(arenas):
        raise ValueError(f"arena configs are missing native-package fights: {sorted(expected - set(arenas))}")
    # Later fights run only on the source runtime: they need an exported world.
    for key in sorted(set(arenas) - expected):
        if not world_path(key).is_file():
            raise ValueError(f"{key}: arena has no exported source-runtime world")
    print(f"arenas: {len(arenas)} ({len(set(arenas) - expected)} source-runtime only)")
    from hurt_proxies import source_profiles
    profiles = load(ROOT/"data/hollow_knight_hurt_profiles.json")
    lab_rows = {r["id"]: r for r in load(ROOT/"data/lab_regulation_rows.json")["rows"]}
    measured = 0
    for key in sorted(arenas):
        world = load(world_path(key))
        authored = source_profiles(world)
        actual = profiles[key]
        if set(authored) != set(actual):
            raise ValueError(f"{key}: source health owner profile coverage differs")
        for owner, shape in authored.items():
            profile = actual[owner]
            row = lab_rows[profile["npc"]]
            if profile["radius"] != shape["radius"] or profile["height"] != shape["height"]:
                raise ValueError(f"{key}: hurt dimensions differ from source {owner}")
            # Master ragdolls carry measured weapon receivers (hk-query-audit below).
            # The locomotion proxy must never use the dimensions of the boss.
            if (row["set"]["hitRadius"], row["set"]["hitHeight"], row["set"]["chrHitGroupAndNavimesh"]) != (.001,.002,0):
                raise ValueError(f"{key}: solid movement proxy for {owner}")
            if row["set"].get("chrHitRadius") != 0 or row["set"].get("chrHitHeight") != 0 or row["set"].get("spEffectID30") != 66990300:
                raise ValueError(f"{key}: receiver can block the player or receive status damage")
            measured += 1
    immunity=lab_rows[66990300]["set"]
    for field in ("disablePoison","disableDisease","disableBlood","disableCurse","disableFreeze","disableSleep","disableMadness"):
        if immunity.get(field)!=1: raise ValueError(f"Hollow Knight status immunity missing {field}")
    subprocess.run([str(TOOL),"hk-query-audit",str(ROOT/"data/hollow_knight_hurt_profiles.json"),str(ROOT/"mod/chr")],cwd=ROOT,check=True)
    print(f"hurt profiles: {measured} source health owners measured, no fallback dimensions")
    anchor = arenas["pure_vessel"]
    for key, config in arenas.items():
        floor = config["floor_height"]
        if not config.get("disable_sky_floor") and config.get("pit_floor_height", floor) != anchor["floor_height"]:
            raise ValueError(f"{key}: arena has no matching sky collision")
        if "ground_spans" in config:
            if floor <= anchor["floor_height"] or "native_center_x" not in config or "platform_offset_x" not in config:
                raise ValueError(f"{key}: raised ground spans require a fixed centre above the pit floor")
            if any(lo >= hi for lo, hi in config["ground_spans"]):
                raise ValueError(f"{key}: invalid ground span")
    for key in sorted(PROFILES):
        catalog, mapped = validate_encounter(key)
        print(f"{key}: {catalog} transformed source collider objects, {mapped} attack-step references")
    package, projectiles = validate_pure_vessel()
    print(f"pure_vessel: {package}, {projectiles} projectile releases; source clips resolve")
    validate_native_variants()
    print("Offline data checks passed; native runtime behavior remains unverified.")


if __name__ == "__main__":
    main()
