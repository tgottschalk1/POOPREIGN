"""Draft a data/hd2_roster.json entry for a HELLDIVERS 2 infantry unit from its own files (the army pipeline).

    tools/.venv/Scripts/python.exe tools/hd2/hd2_autocfg.py <key> <entity path> --dst c68NN --name "Devastator" [--write]

From the entity: its unit (UnitComponent), weapons (Inventory + Mount) and the attach joints of the drawn weapons.
From the unit's state machine (every layer): each animation's length, loop flag and root travel, then
- Idle: a looping, travel-free animation of the default locomotion layer (the keyed, longest one), CombatIdle another;
- Aim: the "Actions/Aim" state (else an aim stance name), Reload / Grenade / Melee / Stunned by state name;
- WalkF / WalkB / WalkL / WalkR: looping animations travelling 1-3.5 m/s forward / back / left / right (Stingray +Y
  forward, +X right); Walk = WalkF; Run: the fastest forward loop above 4 m/s;
- StaggerB / F / L / R: the "Stagger_*" states, else ~1 s one-shot clips travelling 0.5-2 m in each direction;
- Death: synthesised from the back stagger (HD2 ragdolls).
The draft prints what it picked; review it (and the previews) before building.
"""
import argparse
import json
import math
from pathlib import Path
import re
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hd2_archive as ar  # noqa: E402
import hd2_datalib as dl  # noqa: E402
import hd2_unit as hu  # noqa: E402

ROOT = HERE.parents[1]


def analyse(unit_path, names, thin):
    dd = ar.DataDir()
    u = hu.read_unit(dd.read(unit_path, "unit"))
    bone_hashes, _ = hu.read_bones(dd.read(u["bones"], "bones"))
    root = next(j for j in u["joints"] if j.parent == j.index)
    ti = next((i for i, h in enumerate(bone_hashes) if h == root.name_hash), None)
    sm = hu.read_state_machine(dd.read(u["state_machine"], "state_machine"))
    anims = {}
    for li, layer in enumerate(sm["layers"]):
        for si, s in enumerate(layer["states"]):
            sname = names.get(s["name"], f"{s['name']:016x}")
            for h in s["animations"]:
                if h in anims:
                    anims[h]["states"].append((li, si, sname))
                    continue
                try:
                    a = hu.read_animation(dd.read(h, "animation"))
                except Exception:
                    continue
                dx = dy = 0.0
                if ti is not None and ti < a["bones"]:
                    keys = a["keys"].get(ti, {}).get("p")
                    p0 = a["initial"][ti][0]
                    p1 = keys[-1][1] if keys else p0
                    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                anims[h] = {"hash": h, "name": names.get(h, f"0x{h:016x}"), "length": a["length"], "loop": bool(s["loop"]),
                            "keyed": len(a["keys"]), "additive": any(i[3] for i in a["initial"]), "dx": dx, "dy": dy,
                            "states": [(li, si, sname)], "default": si == layer["default"] and li == 0}
    return u, sm, list(anims.values())


def pick(anims, cond, key=None, reverse=True):
    c = [a for a in anims if cond(a)]
    return sorted(c, key=key or (lambda a: 0), reverse=reverse)[0] if c else None


def draft(key, entity, dst, name):
    names = ar.known_names()
    thin = dl.thin_names()
    unit_b = dl.component("UnitComponentData", entity)
    unit = names.get(struct.unpack_from("<Q", unit_b, 0)[0], "")
    u, sm, anims = analyse(unit, names, thin)
    full = [a for a in anims if not a["additive"]]
    speed = lambda a: math.hypot(a["dx"], a["dy"]) / max(1e-3, a["length"])
    named = lambda pat: (lambda a: any(re.search(pat, s[2], re.I) for s in a["states"]))
    clips = {}

    def add(n, a, cid, **kw):
        if a is not None:
            clips[n] = {"id": cid, "animation": a["name"] if not a["name"].startswith("0x") else a["name"], "loop": kw.pop("loop", a["loop"]), **kw}

    loco0 = [a for a in full if any(s[0] == 0 for s in a["states"])]
    # state names are mostly hashes; the transition (event) names into a state survive: a clip whose layer-0 states are
    # only entered by limp / crawl / flight events is a damaged / special gait (the Devastators' "limp_left_leg" walk was
    # picked and they limped at the player - owner 2026-11-08); a clip in no layer-0 state is another layer's (the
    # Troopers' "run" 0x95dcad77b76a17d2)
    incoming = {}
    for s_ in sm["layers"][0]["states"]:
        for e_, t_ in s_["transitions"].items():
            incoming.setdefault(t_["to"], set()).add(thin.get(e_, f"{e_:08x}"))
    def bad_stance(a):
        l0 = [x[1] for x in a["states"] if x[0] == 0]
        if not l0:
            return True
        return all(any(re.search(r"limp|crawl|flight", n, re.I) for n in incoming.get(si, ())) for si in l0)
    odd = lambda a: bad_stance(a) or re.search(r"limp|crawl|heavy|flight|cover|sniper|berserker", a["name"] + " ".join(x[2] for x in a["states"]), re.I)
    still = [a for a in loco0 if a["loop"] and speed(a) < 0.05 and not odd(a)] or [a for a in loco0 if a["loop"] and speed(a) < 0.05]
    idle = pick(still, lambda a: re.search(r"stance/idle_0?1$", a["name"]) is not None) or         pick(still, lambda a: True, key=lambda a: (a["keyed"] > 0, a["length"]))
    add("Idle", idle, 3000, root_motion=False)
    combat = pick(still, lambda a: a is not idle and a["keyed"] == 0, key=lambda a: a["length"]) or idle
    add("CombatIdle", combat, 3001, root_motion=False)
    aim = pick(full, named(r"^Actions/Aim$")) or pick(full, lambda a: re.search(r"aim_0?1$", a["name"]) is not None) or combat
    add("Aim", aim, 3002, loop=True, root_motion=False)
    loops = [a for a in full if a["loop"] and not odd(a)]
    fwd = lambda a: a["dy"] > 0.5 and abs(a["dx"]) < 0.2 * a["dy"]
    walkf = pick(loops, lambda a: fwd(a) and 1.0 <= speed(a) <= 3.5, key=lambda a: -abs(speed(a) - 2.0))
    add("Walk", walkf, 3003)
    add("WalkF", walkf, 3004)
    add("WalkB", pick(loops, lambda a: a["dy"] < -0.5 and abs(a["dx"]) < 0.4 * -a["dy"] and speed(a) <= 3.5, key=speed), 3005)
    add("WalkL", pick(loops, lambda a: a["dx"] < -0.5 and abs(a["dy"]) < 0.4 * -a["dx"] and speed(a) <= 3.5, key=speed), 3006)
    add("WalkR", pick(loops, lambda a: a["dx"] > 0.5 and abs(a["dy"]) < 0.4 * a["dx"] and speed(a) <= 3.5, key=speed), 3007)
    add("Run", pick(loops, lambda a: fwd(a) and speed(a) > 4.0, key=lambda a: -abs(speed(a) - 6.0)), 3008)
    shots = [a for a in full if not a["loop"]]
    add("Reload", pick(shots, named(r"(Actions|Group_State)/[Rr]eload$")) or pick(shots, named(r"reload")), 3010, root_motion=False)
    add("Grenade", pick(shots, named(r"grenade")), 3011, root_motion=False)
    melee = []
    for pat in (r"Melee_Punch|melee_punch", r"Melee_Stomp|stomp", r"[Mm]elee|punch"):
        melee += [a for a in shots if named(pat)(a) and a not in melee and
                  ("berserker" in entity or not re.search("berserker", " ".join(x[2] for x in a["states"]), re.I))]
    if "berserker" in entity:  # its own chainsaw swings first
        melee = [a for a in shots if named(r"berserker_attack")(a)] + melee
    melee = melee or [a for a in shots if 0.5 < math.hypot(a["dx"], a["dy"]) < 2 and a["dy"] > abs(a["dx"]) and 0.9 < a["length"] < 1.6 and any(s[0] == 2 for s in a["states"])]
    for k, a in enumerate(melee[:2]):
        add("Melee" if k == 0 else "Melee2", a, 3012 + k, attack=True)
    # staggers: the "Stagger" states classified by where they travel (a Hulk's "stagger_back" is knocked forward);
    # else ~1 s one-shots travelling 0.5-2 m in each direction
    staggers = [a for a in shots if named(r"(?<!Miss_)[Ss]tagger")(a) and 0.3 < math.hypot(a["dx"], a["dy"]) < 2.5]
    for n, cid, cond in (("StaggerB", 3014, lambda a: a["dy"] < -abs(a["dx"])), ("StaggerF", 3015, lambda a: a["dy"] > abs(a["dx"])),
                         ("StaggerR", 3016, lambda a: a["dx"] > abs(a["dy"])), ("StaggerL", 3017, lambda a: a["dx"] < -abs(a["dy"]))):
        a = pick(staggers, cond, key=lambda a: a["length"], reverse=False) or             pick(shots, lambda a: cond(a) and 0.7 < a["length"] < 1.7 and 0.5 < math.hypot(a["dx"], a["dy"]) < 2.2 and not named(r"crawl|death|jump|spawn|stomp|attack|melee")(a),
                 key=lambda a: a["length"], reverse=False)
        add(n, a, cid)
    add("Stunned", pick(shots, named(r"Stunned$")), 3018, root_motion=False)
    # HD2 deaths are ragdolls (the Devastator's Death_Animated/Death_Idle only sways while powering down): the fall is
    # synthesised from the back stagger
    base = next((clips[k] for k in ("StaggerB", "StaggerF", "StaggerL", "StaggerR", "Idle") if k in clips), None)
    if base is not None:
        clips["Death"] = {**base, "id": 3019, "synth": "fall_back", "loop": False}
    g = json.loads(json.dumps({}))
    weapons = []
    inv = dl.component("InventoryComponentData", entity)
    items = [struct.unpack_from("<Q", inv, 8 * k)[0] for k in range(6)] if inv else []
    mount = dl.component("MountComponentData", entity)
    attach = []
    if mount:
        size = len(mount) // 5
        for k in range(5):
            h, node = struct.unpack_from("<QI", mount, size * k)
            if h:
                uh_ = struct.unpack_from("<Q", dl.component("UnitComponentData", h) or b"\0" * 8, 0)[0]
                # a unit missing from the known-name list is kept by hash (the Bruiser's rocket pod)
                attach.append({"unit": names.get(uh_, f"0x{uh_:016x}" if uh_ else ""),
                               "joint": thin.get(node, ""), "comment": f"MountComponent: {names.get(h, hex(h))}"})
    for h in items:
        if not h:
            continue
        ename = names.get(h, "")
        if any(k in ename for k in ("grenade", "flare")):
            continue
        eq = dl.component_json("EquipmentComponentData", h, thin)
        ub = dl.component("UnitComponentData", h)
        if eq and ub:
            uh_ = struct.unpack_from("<Q", ub, 0)[0]
            attach.append({"unit": names.get(uh_, f"0x{uh_:016x}" if uh_ else ""), "joint": str(eq.get("0:6", "")).lstrip("#"),
                           "comment": f"Inventory: {ename}"})
    hp = dl.component("HealthComponentData", entity)
    entry = {"name": name, "dst": dst, "folder": name.replace(" ", ""), "faction": "automaton", "kind": "enemy", "size": "human",
             "unit": unit, "entity": entity, "facing": "+y", "attachments": [a for a in attach if a["unit"] and a["joint"]],
             "clips": clips, "draft": "hd2_autocfg.py - review the picks and previews",
             "main_health": struct.unpack_from("<i", hp, 0)[0] if hp else None}
    print(json.dumps({k: v for k, v in entry.items() if k != "clips"}, indent=1))
    for n, c in clips.items():
        a = next(x for x in anims if x["name"] == c["animation"])
        print(f"  {n:10s} {c['id']} {c['animation'][-50:]:50s} {a['length']:.2f}s loop {int(a['loop'])} travel ({a['dx']:.2f},{a['dy']:.2f}) {[s[2] for s in a['states']][:2]}")
    return entry


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("key")
    ap.add_argument("entity")
    ap.add_argument("--dst", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--write", action="store_true", help="add / replace the entry in data/hd2_roster.json")
    a = ap.parse_args()
    e = draft(a.key, a.entity, a.dst, a.name)
    if a.write:
        p = ROOT / "data/hd2_roster.json"
        d = json.loads(p.read_text())
        old = d["units"].get(a.key, {})
        d["units"][a.key] = {**e, **{k: v for k, v in old.items() if k in ("spawn_difficulty", "melee_damage_type", "comment")}}
        p.write_text(json.dumps(d, indent=1) + "\n")
        print("written", a.key)
