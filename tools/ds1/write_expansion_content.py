"""Author isolated DS1 definitions from inspected source evidence.

This writes JSON content, not game assets. It never builds, validates, installs,
launches a process, edits the shared catalog, or changes existing boss folders.
The isolated content is intentionally invisible to all existing build scans.
"""
import ast
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "extracted/ds1_expansion/source"
DEST = ROOT / "content/ds1_expansion"

# Curated from the original battle listings; no equal-weight scaffolds.
# Boss tables below intentionally omit abilities needing an unavailable adapter.
ROSTER = [
    ("FourKings", "four_kings", "Four Kings", 5390, 539001, 539000),
    ("GravelordNito", "gravelord_nito", "Gravelord Nito", 5220, 522000, 522000),
    ("Pinwheel", "pinwheel", "Pinwheel", 3320, 332000, 332000),
    ("Kalameet", "kalameet", "Black Dragon Kalameet", 4510, 451001, 451000),
    ("SanctuaryGuardian", "sanctuary_guardian", "Sanctuary Guardian", 3471, 347100, 347100),
    ("BonewheelSkeleton", "bonewheel_skeleton", "Bonewheel Skeleton", 2930, 293000, 293000),
    ("SkeletonBeast", "skeleton_beast", "Skeleton Beast", 2950, 295000, 295000),
    ("MushroomParent", "mushroom_parent", "Mushroom Parent", 2270, 227000, 227000),
    ("MushroomChild", "mushroom_child", "Mushroom Child", 2280, 228000, 228000),
]


def read(path):
    return json.loads(re.sub(r"^\s*//.*$", "", path.read_text(encoding="utf-8-sig"), flags=re.M))


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def ranges(text):
    # Nito declares the local ranges inside Activate; all other new creatures
    # use lexical upvalues in the main function. Keep signed source distances.
    parts = re.split(r"(?=^  == function)", text, flags=re.M)
    for part in parts:
        match = re.search(r"locals (\[.*?\]) upvalues", part)
        if not match:
            continue
        names = ast.literal_eval(match[1])
        result = {}
        for register, value in re.findall(r"LOADK r(\d+) (-?\d+(?:\.\d+)?)\s*$", part, re.M):
            i = int(register)
            if i >= len(names):
                continue
            name = re.fullmatch(r"Att(\d+)_Dist_(min|max)", names[i])
            if name:
                result.setdefault(name[1], {}).setdefault(name[2], float(value))
        if result:
            return result
    return {}


def band(distance, **weights):
    return {"min_dist": distance, "weights": weights}


def table(combat, clips):
    ids = {a["id"] for a in clips}
    return {
        "comment": "UNBUILT/UNTESTED source-derived subset. Full source policy and unavailable mechanics are documented separately; this table does not certify a complete encounter.",
        "walk": 200, "run": 500 if 500 in ids else 200,
        "run_distance": 9 if 500 in ids else 9999,
        "turn": {"left90": 602, "right90": 603, "left180": 604, "right180": 605},
        "turn_speed_deg": combat["npc"]["turnVellocity"],
        "death": 2200,
        "attacks": {}, "bands": [], "reposition_odds": {},
        "reposition": {"step_back": 701 if 701 in ids else 201, "strafe_left": 202, "strafe_right": 203, "leave": 201,
                       "step_back_weight": 0, "strafe_weight": 0, "leave_weight": 100, "strafe_time": 0, "leave_time": 0},
        "track_time": 0, "recover_time": [0, 0],
        "reactions": [i for i in sorted(ids) if 1500 <= i < 2200],
        "reposition_from_root": True,
    }


def attack(ai, key, maximum, minimum=0, animation=None, branches=()):
    value = {"min": minimum, "max": maximum, "combo_require_range": False}
    if animation is not None:
        value["animation"] = animation
    if branches:
        value["combo_branches"] = [{"chance": chance, "clips": chain} for chance, chain in branches]
    ai["attacks"][str(key)] = value
    ai["reposition_odds"][str(key)] = 0


def configure(model, ai, source_ranges):
    if model == 2270:
        attack(ai, 3000, 2.5, branches=[(60, [3001]), (10, [3001, 10000])])
        attack(ai, 3001, 2.5)
        attack(ai, 10000, 2.5, animation=3000)  # terminal punch, never rebranches
        attack(ai, 3002, 3.2)
        ai["bands"] = [band(8, **{"3000": 70, "3002": 30}), band(0, **{"3000": 60, "3002": 40})]
        ai["comment"] += " Kinoko227000 lines36-41,67-75: 30% single,60% double,10% triple punch. Source postaction 70% no action/10% leave/20% wait is deferred; no invented side-stepping."
    elif model == 2280:
        attack(ai, 3000, .6, branches=[(50, [3001]), (25, [3001, 10000]), (15, [3001, 10000, 10001])])
        attack(ai, 3001, .6)
        attack(ai, 10000, .6, animation=3000)
        attack(ai, 10001, .6, animation=3001)
        attack(ai, 3002, 1.4)
        attack(ai, 10002, 8, minimum=6, animation=3002)
        ai["bands"] = [band(8, **{"3000": 10, "3002": 10, "10002": 80}), band(4, **{"3000": 60, "3002": 40}), band(0, **{"3000": 100})]
        ai["comment"] += " Child228000: >=8m uses a separate 6-8m falling attack action; close punches 10/50/25/15% one/two/three/four. Below-half-health flight and morale need the source-policy adapter; not replaced with permanent aggression."
    elif model == 2950:
        for clip, maximum in [(3000, 2.2), (3001, 2.9), (3002, 2.7), (3003, 6.1), (3004, 6.1), (3005, 10.7), (3006, 5.8)]:
            attack(ai, clip, maximum)
        ai["attacks"]["3005"]["min"] = 9
        # Source Act02 default 40% single/60% double. A terminal copy prevents
        # 3000->3001 from acquiring the opener's branch again.
        ai["attacks"]["3000"]["combo_branches"] = [{"chance": 60, "clips": [3001]}]
        ai["bands"] = [
            band(9, **{"3002": 15, "3000": 15, "3003": 45, "3005": 10, "3004": 15}),
            band(4, **{"3002": 25, "3000": 25, "3003": 25, "3004": 10, "3006": 15}),
            band(2.5, **{"3002": 40, "3000": 30, "3003": 10, "3006": 20}),
            band(0, **{"3002": 30, "3000": 50, "3003": 10, "3006": 10})]
        ai["comment"] += " Skeleton_Beast295000 bands9/4/2.5/0. At>=9 Act05 splits40% leap3005/60%3004; at4-9 it always uses3004. Ground four-hit3003 retains all original hit windows. Source 20% idle/30% leave/30% backstep/20% sidestep not expressible exactly by global reposition weights."
    elif model == 2930:
        attack(ai, 3000, 1.5)
        attack(ai, 3001, 10)
        ai["bands"] = [band(5, **{"3001": 100}), band(0, **{"3001": 90, "3000": 10})]
        ai["comment"] += " Entry roll3001; source SpEffect5401 selects offset10700 forward-roll steps and13000 stopping attack. That state change is NOT emulated by a self-looping combo. Close 75%leave/backstep+15%roll branches have only their attack weights combined here; full movement policy is deferred."
    elif model == 5220:
        for clip in range(3000, 3006):
            attack(ai, clip, source_ranges[str(clip)]["max"])
        ai["bands"] = [
            band(10, **{"3000": 10, "3001": 5, "3002": 20, "3003": 20, "3004": 5, "3005": 5}),
            band(6, **{"3000": 10, "3001": 5, "3002": 5, "3003": 20, "3004": 20, "3005": 20}),
            band(3.5, **{"3000": 10, "3001": 25, "3002": 25, "3003": 10, "3004": 10, "3005": 10}),
            band(0, **{"3001": 20, "3002": 20, "3003": 10})]
        ai["comment"] += " Hakaoh522000 original melee weights retained without rescaling; magic3006 (ESD700/710) and explosion3007 excluded until supported. Thus probabilities are conditional on the available melee subset."
    elif model == 5390:
        for clip in [3000, 3001, 3002, 3004, 3005, 3006]:
            maximum = 12.5 if clip == 3001 else 10.4 if clip == 3005 else source_ranges[str(clip)]["max"]
            attack(ai, clip, maximum)
        ai["attacks"]["3000"]["combo_branches"] = [{"chance": 80, "clips": [3001]}]
        ai["attacks"]["3004"]["combo_branches"] = [{"chance": 60, "clips": [3005]}]
        ai["bands"] = [band(22, **{"3000": 25, "3002": 25, "3004": 25, "3006": 20}),
                       band(13.4, **{"3000": 24, "3002": 24, "3004": 24, "3006": 24}),
                       band(8, **{"3000": 23, "3002": 23, "3004": 23, "3006": 19}),
                       band(4, **{"3000": 22, "3002": 22, "3004": 22, "3006": 22}),
                       band(0, **{"3000": 21, "3002": 21, "3004": 21, "3006": 21})]
        ai["comment"] += " Ja_yearl539000 attack-role, event request inactive. Original20%single/80%double3000 and40%single/60%double3004. Grab3003/3007 and magic3008/3009/3010 gated pending receiver/effect integration. Role coordination and30-60s magic cooldown remain separate."
    elif model == 3320:
        # Only the original hitbox-based close flame attack is representable
        # without inventing a native spell donor. Fireball actions are withheld.
        attack(ai, 3003, 6.5)
        ai["bands"] = [band(0, **{"3003": 100})]
        ai["comment"] += " ThreeHaori332000 close flame hitboxes only (source Act03). Fireballs3000/3001/3006/3007 require original FXR conversion; summon3004 and teleport3008 require encounter signal adapter. This is explicitly an incomplete source subset, not an implemented Pinwheel fight."
    elif model == 3471:
        # Original Acts02/03 always start3015/3016 (single branch has0%);
        # the second random roll chooses the short or long continuation50/50.
        for clip, maximum in [(3015, 2.5), (3016, 2.5), (3000, 2.5), (3001, 2.5), (3005, 2.5), (3011, 2.5), (3006, 5), (3014, 1)]:
            attack(ai, clip, maximum)
        ai["attacks"]["3015"]["combo_branches"] = [{"chance": 50, "clips": [3000]}, {"chance": 50, "clips": [3005, 3011, 3000]}]
        ai["attacks"]["3016"]["combo_branches"] = [{"chance": 50, "clips": [3011]}, {"chance": 50, "clips": [3001, 3000, 3011]}]
        ai["bands"] = [band(20, **{"3015": 5, "3016": 5}), band(15, **{"3015": 10, "3016": 10}),
                       band(10, **{"3015": 10, "3016": 10}), band(7, **{"3015": 5, "3016": 5, "3006": 35}),
                       band(4, **{"3015": 20, "3016": 20, "3006": 40, "3014": 10}), band(0, **{"3015": 33, "3016": 33, "3014": 34})]
        ai["comment"] += " GoldenChimera347100 supported front melee subset only. Original aerial decision callbacks, shockwave, lightning and tail poison omitted until their native resources/statuses are converted; full boss is incomplete."
    elif model == 4510:
        for clip, maximum in [(3003, 4), (3004, 5), (3014, 5), (3005, 4), (3006, 4), (3009, 5), (3010, 4), (3011, 4)]:
            attack(ai, clip, maximum)
        ai["attacks"]["3004"]["combo_branches"] = [{"chance": 75, "clips": [3014]}]
        ai["bands"] = [band(6, **{"3003": 20, "3004": 20}), band(4, **{"3003": 30, "3004": 50}),
                       band(2, **{"3004": 50, "3009": 10, "3010": 25, "3011": 15}),
                       band(0, **{"3004": 50, "3010": 25, "3011": 35})]
        ai["comment"] += " BlackDragon451000 supported ground melee subset only; source damaged-wing451001 NPC. Long-range breath, aerial states, tail-facing signed ranges, calamity grab and attack timers await the full source policy adapter. Source Act05 line510 gives25%single/75%3004->3014. Do not promote."


def main():
    pending = []
    template = ROOT / "bosses/DarkSouls1/TaurusDemon"
    graph_base, rig = read(template / "graph_map.json"), read(template / "rig_map.json")
    for ordinal, (folder_name, key, name, model, npc, think) in enumerate(ROSTER):
        src = f"c{model:04}"
        # Source identifiers overlap unrelated Nightreign characters. Keep ALL
        # new characters in an isolated range, including the noncolliding ones.
        destination = 8700 + ordinal
        dst = f"c{destination:04}"
        folder = DEST / folder_name
        combat = read(SOURCE / src / "combat.json")
        clips = read(SOURCE / src / "clips.json")
        tae = read(SOURCE / src / "tae.json")
        textures = read(SOURCE / src / "textures.json")
        source_ranges = ranges((SOURCE / f"{model * 100:06}_battle.txt").read_text(encoding="utf-8"))
        ai = table(combat, clips)
        configure(model, ai, source_ranges)
        ai["source_attack_ranges"] = source_ranges
        definition = {
            "id": f"ds1.{key}", "display_name": name, "source_game": "Dark Souls 1", "status": "importing", "spawnable": False,
            "spawn": {"model": dst, "npc_param": destination * 10000, "think_param": destination * 10000, "chara_init_param": -1},
            "controller": {"type": "ds1-table", "config": "ai.json"}, "health_bar_name": name,
            "test_arena": {"spawn_distance_m": 16 if model in [5390, 5220, 3320, 4510, 3471] else 4},
            "source": {"chr": src, "npc_param": npc, "think_param": think, "battle_goal": combat["think_variants"][str(think)]["battleGoalID"], "behavior_variation": combat["npc_variants"][str(npc)]["behaviorVariationId"]},
            "pipeline": {"status": "IMPORTING"},
            "notes": "ISOLATED SOURCE IMPLEMENTATION: no asset conversion, installation, builds or tests. Major missing mechanics are listed in fidelity.json. This is not a playable/complete import.",
            "import": {"donor": "c4600", "params": "params.json", "graph_map": "graph_map.json", "rig_map": "rig_map.json", "animation_purposes": "anim_purposes.json", "required_animations": "controller"},
        }
        if textures["texture_sources"]:
            definition["import"]["texture_sources"] = textures["texture_sources"]
        original = combat["npc_variants"][str(npc)]
        tuning = {"comment": "Source base HP/poise, before source map scaling. Native-only fields use existing Troll donors. No source bullet/status/effect IDs may be copied directly into Nightreign.",
                  "name": name, "npc_id": destination * 10000, "think_id": destination * 10000, "donor_think": 46000000,
                  "behavior_variation": destination * 10, "atk_base": destination * 1000, "donor_npc": 46000000,
                  "donor_behavior": 246000350, "donor_attack": 4600350,
                  "hp": original["hp"], "poise": max(0, original["superArmorDurability"]), "damage_scale": 1.0}
        graph = {"comment": "Only original-present role clips retained. Coverage/request mapping remains unbuilt. Source-specific airborne/rolling/receiver graph states are not certified by this map.",
                 "roles": {k: v for k, v in graph_base["roles"].items() if v["to"] in {c["id"] for c in clips}}}
        # Preserve the source distinction between an idle role and damage/death.
        mechanics = {"status": "UNBUILT_UNTESTED_NOT_REGISTERED", "source_model": src, "source_npc": npc,
                     "source_clip_count": len(clips), "runtime_animations_generated": False,
                     "implemented_content": "Source-derived supported combat subset in ai.json; original model/TAE/combat references in boss.json/params.json.",
                     "limitations": ["No converted model, textures, skeleton, ragdoll or runtime animation request map generated in this task.", "No original FMOD samples installed.", "DS1 FXR v1 is unsupported by the existing Sekiro/NR FXR adapter; original effects remain unavailable.", "No new character is registered or spawnable; catalog merge deferred to avoid concurrent edits.", "Generic donor graph limits, source NPC scaling/status immunity/part damage need dedicated adaptation."],
                     "excluded_attacks": [clip for clip in source_ranges if clip not in ai["attacks"]],
                     "source_evidence": f"extracted/ds1_expansion/source/{src}", "source_policy": f"{model * 100:06}_battle.txt"}
        writes = {"boss.json": definition, "params.json": tuning, "ai.json": ai, "graph_map.json": graph, "rig_map.json": rig,
                  "anim_purposes.json": {"animations": {}, "category_by_range": [{"from": 3000, "to": 3999, "category": "attack"}]}, "fidelity.json": mechanics}
        # Event payloads are source evidence, not native event mappings.
        event_index = [{"animation": a["id"], "events": [e for e in a["events"] if e["type"] in [2, 66, 96, 108, 109, 110, 118, 231]]} for a in tae]
        # Copyrighted binary/timeline extracts remain under extracted only.
        write(SOURCE / src / "special_event_index.json", [a for a in event_index if a["events"]])
        for filename, value in writes.items():
            write(folder / filename, value)
        pending.append({"replaces": f"ds1.{src}", "entry": {"id": definition["id"], "display_name": name, "source_game": "Dark Souls 1", "source_chr": src,
                       "kind": "boss" if model in [5390, 5220, 3320, 4510, 3471] else "enemy", "origin": "import", "status": "IMPORTING", "spawnable": False,
                       "identity_review": "reviewed_absent", "definition": f"bosses/DarkSouls1/{folder_name}/boss.json", "notes": definition["notes"],
                       "evidence": ["Original installed DSR model, clip headers, material references, battle Lua, TAE and combat rows inspected; target collisions must be rechecked at activation."]}})
    solaire = read(DEST / "SolaireHostile/boss.json")
    write(DEST / "catalog.pending.json", {"comment": "Not loaded by Boss Lab. Merge by id while preserving every unrelated entry after copying definitions to bosses/DarkSouls1; all records remain unspawnable until packages exist.",
        "replacements": pending,
        "additions": [{"id": solaire["id"], "display_name": solaire["display_name"], "source_game": "Dark Souls 1", "source_chr": "c0000",
                       "kind": "npc", "origin": "import", "status": "IMPORTING", "spawnable": False, "identity_review": "reviewed",
                       "definition": "bosses/DarkSouls1/SolaireHostile/boss.json", "notes": solaire["notes"]}]})
    print(f"Authored {len(pending)} creature source definitions plus Solaire's blocked source record at {DEST}; no assets built or installed.")


if __name__ == "__main__":
    main()
