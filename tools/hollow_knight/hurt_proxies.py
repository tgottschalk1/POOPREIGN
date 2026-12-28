"""Native hurt-proxy NPC rows for source-runtime-only Hollow Knight fights.

The DLL bridge places one invisible c8421 body per damageable boss at its
source hurtbox; the player's native hits on that body are forwarded as nail
hits. Fights from export_world.py without a native combat package get a row
here: Grimm's attack-free body variant with the capsule measured from the
boss's own source colliders and hp = source hp x 10 (bridge conversion).

  tools/.venv/Scripts/python.exe tools/hollow_knight/hurt_proxies.py [--install]
--install writes mod/hollow_knight/<key>/combat.json and rebuilds the
regulation (Nightreign must be closed).

--profiles measures every health owner in all 15 exported worlds and writes
data/hollow_knight_hurt_profiles.json plus the dedicated Lab NPC rows. Reapply
those rows through the preserved native-package regulation workflow.
"""
import argparse
import copy
import json
import math
import subprocess
import sys
from pathlib import Path
import numpy as np

from build_arena import ROOT, stopped

SCALE = .45
BASE_ID = 68436100
THINK = 68421500           # Grimm body variant think row (logicId 0)
TEMPLATE = (68421500, "c8421.json")
FIGHTS = ["failed_champion", "soul_tyrant", "lost_kin", "white_defender", "grey_prince_zote",
          "winged_nosk", "great_nailsage_sly", "paintmaster_sheo", "god_tamer"]
# Fights with an older native combat package keep it (its "npc" also drives the
# hero-strike host) and gain "hurt_npc"/"hurt_think": Pure Vessel's own body row
# never registered a player hit in game, while Grimm-variant hurt rows do.
MERGED = ["pure_vessel"]


def boss_bounds(world):
    """Source-unit size of the first listed boss's Enemies-layer colliders."""
    objects = world["objects"]
    bosses = []
    for o in objects.values():
        for c in o["components"]:
            if c["type"] == "BossSceneController":
                bosses = [b.get("go") for b in (c.get("data") or {}).get("bosses") or []]
    if not bosses:  # scenes that end elsewhere: the highest-hp HealthManager
        best = max(((c.get("data") or {}).get("hp", 0), oid) for oid, o in objects.items() if not o.get("prefab")
                   for c in o["components"] if c["type"] == "HealthManager")
        bosses = [best[1]]
    root = objects[bosses[0]]
    hp = next((c.get("data") or {}).get("hp", 100) for c in root["components"] if c["type"] == "HealthManager")
    xs, ys = [], []

    def visit(o, depth):
        sx, sy = abs((o.get("scale") or [1, 1])[0]), abs((o.get("scale") or [1, 1])[1])
        if o["layer"] == 11 and (depth == 0 or o.get("active")):
            for c in (c for c in o["components"] if c.get("enabled", True)):
                if c["type"] == "BoxCollider2D" and c.get("size"):
                    w, h = c["size"][0] * sx, c["size"][1] * sy
                    xs.append(w)
                    ys.append(h)
                elif c["type"] == "PolygonCollider2D" and c.get("paths"):
                    pts = [p for path in c["paths"] for p in path]
                    xs.append((max(p[0] for p in pts) - min(p[0] for p in pts)) * sx)
                    ys.append((max(p[1] for p in pts) - min(p[1] for p in pts)) * sy)
                elif c["type"] == "CircleCollider2D":
                    xs.append(2 * c.get("radius", .5) * sx)
                    ys.append(2 * c.get("radius", .5) * sy)
        if depth < 2:
            for child in o.get("children") or []:
                if child in objects and not any(c["type"] == "HealthManager" for c in objects[child]["components"]):
                    visit(objects[child], depth + 1)

    visit(root, 0)
    return root["name"], int(hp), (max(xs) if xs else 2.5), (max(ys) if ys else 4.0)


def rows():
    template = next(r for r in json.loads((ROOT / "extracted/sekiro/roster_specs" / TEMPLATE[1]).read_text())["rows"]
                    if r["param"] == "NpcParam" and r["id"] == TEMPLATE[0])
    out, manifests = [], {}
    for index, key in enumerate(FIGHTS + MERGED):
        world = json.loads((ROOT / "extracted/hollow_knight" / key / "world/world.json").read_text(encoding="utf-8"))
        name, hp, width, height = boss_bounds(world)
        row = copy.deepcopy(template)
        row["id"] = BASE_ID + index * 100
        row["name"] = f"{name} source-runtime hurt proxy"
        row["set"].update({"hp": hp * 10, "hitRadius": round(max(.25, width * SCALE / 2), 4),
                           "hitHeight": round(max(1.0, height * SCALE), 4)})
        out.append(row)
        manifests[key] = {"model": "c8421", "npc": row["id"], "think": THINK,
                          "source": "tools/hollow_knight/hurt_proxies.py", "source_boss": name, "source_hp": hp}
        print(f"{key}: {name} hp {hp} -> NpcParam {row['id']} radius {row['set']['hitRadius']} height {row['set']['hitHeight']}")
    return out, manifests


def tk2d_box(world, root):
    """Size of a tk2d-generated BoxCollider2D: the idle sprite's (else the median) collider box, sprite scale applied."""
    sprite = next((c for c in root["components"] if c["type"] == "tk2dSprite"), None)
    if not sprite:
        return None
    data = sprite.get("data") or {}
    collection = world["collections"].get((data.get("collection") or {}).get("asset"))
    if not collection:
        return None
    boxes = [(d["name"], d["collider_vertices"]) for d in collection["sprites"]
             if d.get("collider") == 2 and d.get("physics2d") and len(d.get("collider_vertices") or []) >= 2]
    if not boxes:
        return None
    idle = [b for b in boxes if "idle" in b[0].lower()]
    pick = idle[0] if idle else sorted(boxes, key=lambda b: abs(b[1][1][0] * b[1][1][1]))[len(boxes) // 2]
    scale = data.get("_scale") or {"x": 1, "y": 1}
    sx, sy = abs(scale.get("x", 1)) * abs((root.get("scale") or [1, 1])[0]), abs(scale.get("y", 1)) * abs((root.get("scale") or [1, 1])[1])
    return np.array([abs(2 * pick[1][1][0]) * sx, abs(2 * pick[1][1][1]) * sy])


def source_profiles(world):
    """Measure each health owner's authored hurt geometry, including intro-disabled boxes."""
    objects = world["objects"]
    def local(o):
        x, y, z, w = o.get("rotation", [0, 0, 0, 1])
        matrix = np.eye(4)
        matrix[:3, :3] = np.array([[1-2*y*y-2*z*z, 2*x*y-2*z*w, 2*x*z+2*y*w],
            [2*x*y+2*z*w, 1-2*x*x-2*z*z, 2*y*z-2*x*w],
            [2*x*z-2*y*w, 2*y*z+2*x*w, 1-2*x*x-2*y*y]]) @ np.diag(o.get("scale", [1, 1, 1]))
        matrix[:3, 3] = o.get("position", [0, 0, 0])
        return matrix

    def points(c):
        offset = c.get("offset", [0, 0])
        if c["type"] == "BoxCollider2D":
            sx, sy = c["size"]
            return [(offset[0] + x*sx/2, offset[1] + y*sy/2) for x in (-1, 1) for y in (-1, 1)]
        if c["type"] == "CircleCollider2D":
            radius = c["radius"]
            return [(offset[0] + x*radius, offset[1] + y*radius) for x in (-1, 1) for y in (-1, 1)]
        if c["type"] == "PolygonCollider2D":
            return [(x+offset[0], y+offset[1]) for path in c["paths"] for x, y in path]
        return []

    result = {}
    for owner, root in sorted(objects.items()):
        health = next((c for c in root["components"] if c["type"] == "HealthManager"), None)
        if not health: continue
        candidates = []
        def visit(id, matrix, depth):
            obj = objects[id]
            matrix = matrix @ local(obj)
            if obj["layer"] == 11 or (id == owner and obj["layer"] == 19):
                vertices = [matrix @ [x, y, 0, 1] for c in obj["components"] for x, y in points(c)]
                if vertices:
                    bounds = np.asarray(vertices)[:, :2]
                    size = bounds.max(axis=0) - bounds.min(axis=0)
                    candidates.append((id == owner, "idle" in obj["name"].lower(), size))
            if depth < 2:
                for child in obj.get("children", []):
                    if not any(c["type"] == "HealthManager" for c in objects[child]["components"]):
                        visit(child, matrix, depth+1)
        visit(owner, np.eye(4), 0)
        if not candidates:
            # Silksong: tk2d sprite definitions generate the hurtbox per frame
            # (tk2dBaseSprite.UpdateCollider). Use the idle sprite's box.
            size = tk2d_box(world, root)
            if size is not None:
                candidates.append((True, True, size))
        if not candidates:
            # Silksong scenes carry unrelated health owners (NPCs, props, prefab
            # effects) with no hurt geometry; they never receive native weapon hits.
            if world.get("source_game") == "silksong":
                continue
            raise ValueError(f"Health owner has no authored hurt collider: {root['name']} ({owner})")
        _, _, size = max(candidates, key=lambda c: (c[1], c[0], float(np.prod(c[2]))))
        width, height = (float(v) * SCALE for v in size)
        if width <= 0 or height <= 0: raise ValueError(f"Empty source hurtbox: {root['name']}")
        result[owner] = dict(name=root["name"], radius=round(width/2, 5), height=round(height, 5))
    return result


def write_profiles():
    path = ROOT / "data/hollow_knight_hurt_profiles.json"
    previous = json.loads(path.read_text()) if path.exists() else {}
    used = {p["npc"] for fight in previous.values() for p in fight.values()}
    next_id = max(used, default=68439999) + 1
    profiles, rows = {}, []
    for arena in sorted((ROOT/"data/arenas").glob("hollow_knight_*.json")):
        key = json.loads(arena.read_text())["boss_key"]
        # Silksong encounters (boss_key silksong_<key>) export under extracted/silksong/<key>.
        exported = (ROOT/"extracted/silksong"/key.removeprefix("silksong_") if key.startswith("silksong_") else ROOT/"extracted/hollow_knight"/key)
        world = json.loads((exported/"world/world.json").read_text(encoding="utf-8"))
        profiles[key] = source_profiles(world)
        for owner, profile in profiles[key].items():
            npc = previous.get(key, {}).get(owner, {}).get("npc")
            if npc is None:
                npc = next_id
                next_id += 1
            if npc >= 68450000: raise ValueError("Hollow Knight hurt profile ID range exhausted")
            profile["npc"] = npc
            rows.append(dict(param="NpcParam", id=npc, copy_from=68421500,
                name=f"Hollow Knight hurtbox: {key} / {profile['name']}",
                set=dict(hp=1000000, hitRadius=.001, hitHeight=.002, chrHitGroupAndNavimesh=0,
                         chrHitRadius=0, chrHitHeight=0, spEffectID30=66990300)))
            if previous.get(key, {}).get(owner, {}).get("model"):
                profile["model"] = previous[key][owner]["model"]
    stopped()
    path.write_text(json.dumps(profiles, indent=2)+"\n", encoding="utf-8")
    lab_path = ROOT/"data/lab_regulation_rows.json"
    lab = json.loads(lab_path.read_text())
    lab["rows"] = [r for r in lab["rows"] if r["id"] not in used] + rows
    lab_path.write_text(json.dumps(lab, indent=2)+"\n", encoding="utf-8")
    print(f"Measured {len(rows)} source health owners across {len(profiles)} encounters")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--profiles", action="store_true", help="Author per-actor source hurt profiles and Lab rows for a subsequent preserved regulation build")
    args = parser.parse_args()
    if args.profiles:
        write_profiles()
        return
    spec_rows, manifests = rows()
    spec = ROOT / "extracted/sekiro/roster_specs/c8421_hk_hurt.json"
    if not args.install:
        print("staged (use --install to write combat.json and rebuild the regulation)")
        return
    stopped()
    spec.write_text(json.dumps({"rows": spec_rows}, indent=2))
    for key, manifest in manifests.items():
        target = ROOT / "mod/hollow_knight" / key / "combat.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        if key in MERGED:
            merged = json.loads(target.read_text())
            merged.update({"hurt_npc": manifest["npc"], "hurt_think": manifest["think"], "hurt_source": manifest["source"]})
            manifest = merged
        target.write_text(json.dumps(manifest, indent=2))
    subprocess.run([sys.executable, str(ROOT / "tools/convert/build_sekiro_regulation.py"), "--install"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
