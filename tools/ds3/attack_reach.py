"""Measured reach of every attack clip: the target distances at which the source hitboxes actually connect.

    tools/.venv/Scripts/python.exe tools/ds3/attack_reach.py <chr> <npc param id> [clip ...]

Approach constants in DS3 goals ('K - GetMapHitRadius(self)') only work with DS3's own distance semantics; started at
the wrong distance Yhorm swung over the player and Vordt ran on top of them (owner test 2026-10-26). This measures it
from the data instead: each clip is posed through its hit windows (TAE event 1 -> BehaviorParam -> AtkParam hit spheres
on dummy points, dummies following their attach bones), root motion applied, the model facing -Z. A target capsule
(radius 0.4 m, 0-1.8 m tall) straight ahead at centre distance D is hit when any active sphere touches it; the result
per clip is the set of D that connect (min / max), cached in extracted/ds3/src/<chr>/reach_<npc>.json.
"""
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import ds3_params  # noqa: E402
import render_pose  # noqa: E402
from ds3_common import SRC, nrtool, read_json, write_json  # noqa: E402

TARGET_R, TARGET_H = 0.4, 1.8


def _judge(e):
    try:
        return int(str(e["params"].get("Behavior Judge ID", "-1")).split("(")[0])
    except ValueError:
        return -1


def root_motion(clip, t):
    rm = clip.get("root_motion", {}).get("samples") or [[0, 0, 0, 0]]
    f = t / max(clip["duration"], 1e-6) * (len(rm) - 1)
    i = min(int(f), len(rm) - 1)
    j = min(i + 1, len(rm) - 1)
    a = np.array(rm[i], dtype=float) * (1 - (f - i)) + np.array(rm[j], dtype=float) * (f - i)
    return a


def connects(points):
    """Centre distances D (0.1 m steps, 0..40 m) at which spheres (x, y, z, r) touch the target capsule at (0, 0, -D)."""
    hit = set()
    for x, y, z, r in points:
        reach_r = r + TARGET_R
        if abs(x) >= reach_r:
            continue
        dy = max(0.0, -y, y - TARGET_H)  # vertical gap to the capsule segment
        if dy >= reach_r:
            continue
        clearance = reach_r ** 2 - x * x - dy * dy
        # Lateral and vertical gaps must fit together. Clamping a negative
        # radicand to zero credited a spurious hit at D=-z on grid-aligned
        # dummies even when the sphere missed diagonally above the player.
        if clearance < 0:
            continue
        half = np.sqrt(clearance)
        lo, hi = -z - half, -z + half
        for k in range(max(0, int(np.floor(lo * 10))), min(400, int(np.ceil(hi * 10))) + 1):
            if lo <= k / 10 <= hi:
                hit.add(k)
    return hit


def analyse(chr_id, npc_id, clip_ids=None, model=None, src=None, tae_path=None, table=None):
    """model: the converted FLVER (what Nightreign runs; its helper-node binds are repaired). Default: the source model,
    whose root-level helper binds are not meaningful (Yhorm's R_Weapon001), so only use it for comparison.
    src / tae_path / table: another game's source folder, DS3-schema TAE dump and param tables in Sekiro field names
    (DARK SOULS II: tools/ds2/ds2_params.py); default DS3."""
    src = Path(src) if src else SRC / chr_id
    table = table or ds3_params.table
    cache = src / f"reach_{npc_id}{'' if model else '_source'}.json"
    # a converted model is re-measured whenever it (or the measuring code) changed: keyed by their hashes
    key = None
    if model:
        import hashlib
        key = hashlib.sha256(Path(model).read_bytes() + Path(__file__).read_bytes()).hexdigest()[:16]
    result = read_json(cache) if cache.exists() else {}
    if result.get("_key") != key:
        result = {"_key": key} if key else {}
    tae = {a["id"]: a for a in read_json(Path(tae_path) if tae_path else src / "tae.json")}
    npc = table("NpcParam")[npc_id]
    behaviors = {b["behaviorJudgeId"]: b for b in table("BehaviorParam").values() if b["variationId"] == npc["behaviorVariationId"]}
    attacks = table("AtkParam_Npc")
    dump = src / ("mesh_dump_converted.json" if model else "mesh_dump.json")
    if model or not dump.exists():
        nrtool("flver-mesh-dump", model or src / "files" / f"{chr_id}.chrbnd.dcx", dump)
    mesh = read_json(dump)
    nodes = mesh["nodes"]
    binds = [np.array(m, dtype=float).reshape(4, 4).T for m in mesh["bind"]]
    dummies = {}
    for d in mesh["dummies"]:
        p = np.append(np.array(d["position"]), 1.0)
        model = binds[d["parent"]] @ p if d["parent"] >= 0 else p
        dummies.setdefault(d["id"], (d["attach"] if d["attach"] >= 0 else d["parent"], model))
    skeleton = read_json(src / "export/skeleton.json")
    clips_dir = src / "export/clips"
    wanted = clip_ids or [a for a in tae if any(e["type"] == 1 for e in tae[a]["events"])]
    for cid in wanted:
        if str(cid) in result or not (clips_dir / f"{cid}.json").exists() or cid not in tae:
            continue
        clip = read_json(clips_dir / f"{cid}.json")
        windows = [(e["start"], e["end"], _judge(e)) for e in tae[cid]["events"] if e["type"] == 1]
        hits, spheres_seen, static = set(), 0, set()
        # Turn-around attacks (Yhorm's 3001 / 3003 spin ~180 deg before the first hit window): their target stands behind
        # the attacker when the clip starts, so measure against a target at +Z instead of -Z.
        behind = bool(windows) and abs(root_motion(clip, min(w[0] for w in windows))[3]) > 2.0
        for start, end, judge in windows:
            b = behaviors.get(judge)
            if not b or b["refType"] != 0 or b["refId"] not in attacks:
                continue
            a = attacks[b["refId"]]
            spheres = [(a[f"hit{i}_DmyPoly1"], a[f"hit{i}_DmyPoly2"], a[f"hit{i}_Radius"]) for i in range(16) if a.get(f"hit{i}_Radius", 0) > 0]
            for t in np.arange(start, end + 1e-6, 1 / 30):
                frame = t / clip["spline"]["frameDuration"]
                frame = min(frame, clip["spline"]["numFrames"] - 1)
                posed = render_pose.pose(skeleton, clip, frame)
                rm = root_motion(clip, t)
                yaw = rm[3] if len(rm) > 3 else 0.0
                c, s = np.cos(yaw), np.sin(yaw)
                points, still = [], []
                for d1, d2, r in spheres:
                    ends = []
                    for dmy in (d1, d2):
                        if dmy < 0 or dmy not in dummies:
                            continue
                        node, model = dummies[dmy]
                        name = nodes[node] if node >= 0 else None
                        world = posed[name] @ np.linalg.inv(binds[node]) @ model if name in posed else model
                        x, y, z = world[:3]
                        e = np.array([c * x + s * z + rm[0], y + rm[1], -s * x + c * z + rm[2]])
                        ends.append(e * np.array([-1.0, 1.0, -1.0]) if behind else e)  # behind: mirror into the -Z frame
                    if len(ends) == 2:  # capsule between two dummies: sample along it
                        ends = [ends[0] + (ends[1] - ends[0]) * k / 4 for k in range(5)]
                    points += [(*e, r) for e in ends]
                    # the same spheres without the root's travel (its turn kept): the attacker stopped at the target
                    still += [(e[0] - (rm[0] if not behind else -rm[0]), e[1] - rm[1], e[2] - (rm[2] if not behind else -rm[2]), r) for e in ends]
                    spheres_seen += 1
                hits |= connects(points)
                static |= connects(still)
        # Up close a lunge does not travel through the target: Nightreign's capsules stop it at contact (the attacker's
        # radius + the target's), so the swing connects there if the clip's spheres reach that far without the root
        # travel. 'close': start it when the target is nearer than 'min' instead of backing off first (Pontiff stepped
        # back twice before almost every attack: 4.4 m minimum for 3003 measured with its whole lunge, 2026-10-30).
        contact = npc.get("hitRadius", 0.5) + TARGET_R
        close = bool(static) and min(static) / 10 <= contact + 0.3 and max(static) / 10 >= contact
        result[str(cid)] = {"min": min(hits) / 10 if hits else None, "max": max(hits) / 10 if hits else None,
                            "static": [min(static) / 10, max(static) / 10] if static else None, "close": close,
                            "windows": len(windows), "spheres": spheres_seen, **({"target_behind": True} if behind else {})}
    write_json(cache, result)
    return result


if __name__ == "__main__":
    chr_id, npc = sys.argv[1], int(sys.argv[2])
    model = next((a for a in sys.argv[3:] if a.endswith(".flver")), None)
    clips = [int(x) for x in sys.argv[3:] if x.isdigit()] or None
    for k, v in sorted(((k, v) for k, v in analyse(chr_id, npc, clips, model).items() if k.isdigit()), key=lambda kv: int(kv[0])):
        print(k, v)
