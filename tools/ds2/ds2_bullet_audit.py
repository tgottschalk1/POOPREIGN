"""Every EnemyBulletParam row the DARK SOULS II roster actually shoots, and which of its features the import keeps.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_bullet_audit.py

Starts from the TAE shot events found by `ds2_tae_audit.py` (logs/ds2_tae_audit/<chr>.json), walks the whole
`childeBulletId` / `childeBulletId02` / `childeBulletId03` descendant graph and reports, per bullet:

  * the damage row the import pairs with it and whether that row carries any damage,
  * how the child is spawned in DS2 (`isChildeExplosion` on hit / `isChildeLife` at the end of its life /
    `isChildeContinue` every `childeInterval` / `isChildeArea`) - Nightreign has `HitBulletID` (on hit) and
    `intervalCreateBulletId` + `intervalCreateWaitTime` + `intervalCreateTimeMin/Max` (timed), so a child that DS2
    spawns on a timer must not be converted as a hit child: a stationary, damage-less parent never hits and the
    child never appears (Najka's ground spears, Lud & Zallen's eruptions),
  * repeat volleys (`automaticShootNum` / `automaticInterval` / `automaticAngleY` / `automaticAngleXZ`),
  * aiming fields DS2 applies at launch (`upDownCorrectAngle`, `rightleftCorrectAngle`, `upDownEstimateFuture`,
    `rightLeftEstimateFuture`, `homingStartTime`, `homingStopAngle`, `quickCorrect*`) and the muzzle offsets.

Output: logs/ds2_bullet_audit/{bullets.json,summary.json} plus a feature census on stdout.
"""
import collections
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ds2_attacks  # noqa: E402
from ds2_audit import damage_split  # noqa: E402
from ds2_common import ROOT, params, read_json, write_json  # noqa: E402

OUT = ROOT / "logs/ds2_bullet_audit"
TAE_AUDIT = ROOT / "logs/ds2_tae_audit"
CHILD_SLOTS = (("childeBulletId", "childeDamageId"), ("childeBulletId02", "childeDamageId02"),
               ("childeBulletId03", "childeDamageId03"))


def spawn_kind(b):
    """How DS2 creates this row's children. Several flags can be set together."""
    kinds = [name for flag, name in (("isChildeExplosion", "on_hit"), ("isChildeLife", "on_life_end"),
                                     ("isChildeContinue", "interval"), ("isChildeArea", "area")) if b.get(flag, 0)]
    return kinds or (["unflagged"] if any(b.get(c, 0) for c, _ in CHILD_SLOTS) else [])


def damage_total(did):
    chain = ds2_attacks.damage_chain(did)
    if not chain:
        return None
    return max(round(sum(r.get(f"damage0{k}", 0) for k in (1, 2, 3)) * (r.get("damageRate", 1) or 0))
               for _, r in chain)


def describe(bid, did, bullets):
    b = bullets[bid]
    children = [{"slot": i, "bullet": b.get(cb, 0), "damage": b.get(cd, 0), "damage_total": damage_total(b.get(cd, 0))}
                for i, (cb, cd) in enumerate(CHILD_SLOTS) if b.get(cb, 0)]
    return {"bullet": bid, "damage_id": did, "damage_total": damage_total(did),
            "damage_split": damage_split(ds2_attacks.damage_chain(did)),
            "speed": b.get("initialVelocity", 0), "max_speed": b.get("maxSpeed", 0),
            "accel": b.get("acceleration", 0), "accel_start": b.get("acceleStartTime", 0),
            "life": b.get("bulletLife", 0), "gravity": b.get("gravityValue", 0), "weight": b.get("weight", 0),
            "spawn_kind": spawn_kind(b), "children": children,
            "child_delay": b.get("childeDelay", 0), "child_interval": b.get("childeInterval", 0),
            "child_area": [b.get("childeAreaRange", 0), b.get("childeAreaUDAngle", 0), b.get("childeAreaLRAngle", 0)],
            "simultaneous": b.get("simultaneouslyNum", 1), "simultaneous_yaw": b.get("simultaneouslyAngleXZ", 0),
            "simultaneous_pitch": b.get("simultaneouslyAngleY", 0),
            "volleys": b.get("automaticShootNum", 1), "volley_interval": b.get("automaticInterval", 0),
            "volley_yaw": b.get("automaticAngleXZ", 0), "volley_pitch": b.get("automaticAngleY", 0),
            "launch_pitch": b.get("shootAngle", 0), "launch_yaw": b.get("shootAngleXZ", 0),
            "muzzle_offset": [b.get("shootOffsetX", 0), b.get("shootOffsetY", 0), b.get("shootOffsetZ", 0)],
            "auto_homing": b.get("enableAutoHoming", 0), "homing_angle": b.get("homingAngle", 0),
            "homing_start": b.get("homingStartTime", 0), "homing_stop_dist": b.get("homingStopTargetDistance", 0),
            "homing_stop_angle": b.get("homingStopAngle", 0), "homing_ud_type": b.get("homingUDType", 0),
            "homing_lr_type": b.get("homingLRType", 0),
            "correct_ud": b.get("upDownCorrectAngle", 0), "correct_lr": b.get("rightleftCorrectAngle", 0),
            "estimate_ud": b.get("upDownEstimateFuture", 0), "estimate_lr": b.get("rightLeftEstimateFuture", 0),
            "quick_correct": [b.get("quickCorrectTime", 0), b.get("quickCorrectUDAngle", 0), b.get("quickCorrectLRAngle", 0)],
            "penetration": b.get("penetration", 0)}


def main():
    bullets = params("EnemyBulletParam")
    roots, owners = {}, collections.defaultdict(set)
    for path in sorted(TAE_AUDIT.glob("c[0-9][0-9][0-9][0-9].json")):
        data = read_json(path)
        for e in data.get("events", []):
            if e["type"] not in (2300, 2301):
                continue
            for r in e["per_behaviour"]:
                if r.get("bullet_exists"):
                    roots[(r["bullet"], r.get("damage_id", -1))] = True
                    owners[r["bullet"]].add(data["chr"])
    out, queue, seen = {}, list(roots), set()
    while queue:
        bid, did = queue.pop()
        if (bid, did) in seen or bid not in bullets:
            continue
        seen.add((bid, did))
        entry = describe(bid, did, bullets)
        entry["shot_by"] = sorted(owners.get(bid, []))
        out[f"{bid}:{did}"] = entry
        for c in entry["children"]:
            queue.append((c["bullet"], c["damage"]))
    census = collections.Counter()
    problems = {"timed_child_converted_as_hit_child": [], "extra_children_dropped": [], "volleys_dropped": [],
                "damageless_root": [], "launch_aim_dropped": []}
    for key, e in out.items():
        for k in e["spawn_kind"]:
            census[f"spawn:{k}"] += 1
        if e["children"]:
            census["has_children"] += 1
        if len(e["children"]) > 1:
            census["children>1"] += 1
            problems["extra_children_dropped"].append(key)
        if any(k in ("on_life_end", "interval", "area") for k in e["spawn_kind"]):
            problems["timed_child_converted_as_hit_child"].append(key)
        if e["volleys"] > 1:
            census["volleys>1"] += 1
            problems["volleys_dropped"].append(key)
        if not e["damage_total"] and e["shot_by"]:
            problems["damageless_root"].append(key)
        if e["correct_ud"] or e["correct_lr"] or e["estimate_ud"] or e["estimate_lr"] or e["homing_start"]:
            problems["launch_aim_dropped"].append(key)
        census["total"] += 1
    OUT.mkdir(parents=True, exist_ok=True)
    write_json(OUT / "bullets.json", out)
    write_json(OUT / "summary.json", {"census": dict(census), "problems": {k: sorted(v) for k, v in problems.items()}})
    print(json.dumps(dict(census), indent=1))
    for k, v in problems.items():
        print(f"{k}: {len(v)}")
        for x in sorted(v)[:30]:
            print("   ", x, out[x]["shot_by"], out[x]["spawn_kind"], "dmg", out[x]["damage_total"])


if __name__ == "__main__":
    main()
