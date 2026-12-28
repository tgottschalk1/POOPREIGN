"""Hurtboxes for a DS3 import: a ragdoll fitted to the model's own skin (one capsule per major bone around the vertices
it drives), written in the JSON the native ragdoll builder reads (NrTool nr-ragdoll, also used for Sekiro).

    tools/.venv/Scripts/python.exe tools/ds3/mesh_ragdoll.py <chr> <converted mesh dump .json> <out .json>

Why: every DS3 import used the humanoid capsule preview (a donor ragdoll matched to bones by name), so only bones with
human names got bodies: Aldrich could only be hit on the head, Midir's head and Ariandel's bowl had no hitbox and the
Sand Worm could not be hit at all (owner test 2026-10-26). DS3's own ragdolls are hk2014 packfiles soulstruct cannot
fully unpack yet; the skin gives the shape the player actually sees.

Ragdoll bones = skeleton bones that dominate >= 1 % of the skin (min 40 vertices), minus cloth / hair and minus
weapons / props under 8 % of the skin (a weapon hurtbox would take the player's hits). Each capsule: the bone's vertices in bone space, principal axis,
5-95 % extent, 75th-percentile radius. Parents = nearest selected ancestor; bodies sit at the skeleton reference pose,
so both mappers are identities between same-named bones.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import render_pose  # noqa: E402
from ds3_common import SRC, read_json, write_json  # noqa: E402

# props / cloth: never a hurtbox unless the "weapon" is really body (Midir's R_Weapon drives 36k vertices of him)
PROP = re.compile(r"weapon|wepon|wep_|sword|shield|lance|spear|bow|staff|lod|nife|size|kama|axe|club|chain", re.I)
SKIP = re.compile(r"cloth|(?<![a-z])hair|cape|mant|skirt|^xxx|dummy|sfx|^sp_", re.I)


def quat(m):
    """(x, y, z, w) of a 3x3 rotation (column vectors)."""
    t = np.trace(m)
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        return [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s]
    i = int(np.argmax(np.diag(m)))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = np.sqrt(1.0 + m[i, i] - m[j, j] - m[k, k]) * 2
    q = [0.0, 0.0, 0.0, (m[k, j] - m[j, k]) / s]
    q[i] = 0.25 * s
    q[j] = (m[j, i] + m[i, j]) / s
    q[k] = (m[k, i] + m[i, k]) / s
    return q


def build(chr_id, mesh_path):
    skeleton = read_json(SRC / chr_id / "export/skeleton.json")
    bones = skeleton["bones"]
    names = [b["name"] for b in bones]
    local = [render_pose.trs(b["t"], b["r"], b["s"]) for b in bones]
    world = []
    for i, b in enumerate(bones):
        world.append(world[b["parent"]] @ local[i] if b["parent"] >= 0 else local[i])
    mesh = read_json(mesh_path)
    nodes = mesh["nodes"]
    positions = np.array(mesh["positions"], dtype=float)
    dominant = np.array([nodes[bs[int(np.argmax(ws))]] for bs, ws in zip(mesh["bones"], mesh["weights"])])
    total = len(positions)
    chosen = []
    for i, n in enumerate(names):
        count = int((dominant == n).sum())
        if count >= max(40, 0.01 * total) and not SKIP.search(n) and not (PROP.search(n) and count < 0.08 * total):
            chosen.append(i)
    if len(chosen) < 1:
        raise ValueError("no skin-dominant bones for a ragdoll")
    rag_index = {b: k for k, b in enumerate(chosen)}

    def rag_parent(i):
        p = bones[i]["parent"]
        while p >= 0 and p not in rag_index:
            p = bones[p]["parent"]
        return rag_index.get(p, -1)

    rag_bones, bodies = [], []
    for k, i in enumerate(chosen):
        w = world[i]
        parent = rag_parent(i)
        rel = np.linalg.inv(world[chosen[parent]]) @ w if parent >= 0 else w
        scale = np.linalg.norm(rel[:3, :3], axis=0)
        rag_bones.append({"name": names[i], "parent": parent, "t": [float(x) for x in rel[:3, 3]],
                          "r": [float(x) for x in quat(rel[:3, :3] / np.where(scale > 1e-9, scale, 1))], "s": [float(x) for x in scale]})
        pts = positions[dominant == names[i]]
        inv = np.linalg.inv(w)
        pl = (inv[:3, :3] @ pts.T).T + inv[:3, 3]
        centre = pl.mean(axis=0)
        u, _s, vt = np.linalg.svd(pl - centre, full_matrices=False)
        axis = vt[0]
        t = (pl - centre) @ axis
        lo, hi = np.percentile(t, 5), np.percentile(t, 95)
        perp = np.linalg.norm((pl - centre) - np.outer(t, axis), axis=1)
        radius = float(max(0.08, np.percentile(perp, 75)))
        half = max(0.0, (hi - lo) / 2 - radius)
        mid = centre + axis * (lo + hi) / 2
        a, b = mid - axis * half, mid + axis * half
        length = float(np.linalg.norm(b - a))
        mass = float(np.clip(500.0 * (np.pi * radius ** 2 * length + 4 / 3 * np.pi * radius ** 3), 1.0, 500.0))
        rot = w[:3, :3] / np.where(np.linalg.norm(w[:3, :3], axis=0) > 1e-9, np.linalg.norm(w[:3, :3], axis=0), 1)
        bodies.append({"name": names[i], "bone": k, "position": [float(x) for x in w[:3, 3]], "orientation": [float(x) for x in quat(rot)],
                       "a": [float(x) for x in a], "b": [float(x) for x in b], "radius": radius, "mass": mass,
                       "source_shape": "skin-fitted capsule", "vertices": int(len(pts))})
    identity = {"t": [0.0, 0.0, 0.0], "r": [0.0, 0.0, 0.0, 1.0], "s": [1.0, 1.0, 1.0]}
    rag_name, anim_name = f"{chr_id}_skin_ragdoll", f"{chr_id}_animation"
    mappers = [
        {"skeletonA": anim_name, "skeletonB": rag_name, "mappingType": 0, "keepUnmappedLocal": True, "unmapped": [],
         "simple": [{"a": i, "b": k, **identity} for k, i in enumerate(chosen)], "chain": [], "extracted": identity},
        {"skeletonA": rag_name, "skeletonB": anim_name, "mappingType": 0, "keepUnmappedLocal": True,
         "unmapped": [i for i in range(len(names)) if i not in rag_index],
         "simple": [{"a": k, "b": i, **identity} for k, i in enumerate(chosen)], "chain": [], "extracted": identity},
    ]
    return {"status": "SKIN_FITTED_HURTBOXES", "ragdoll_skeleton": {"name": rag_name, "bones": rag_bones},
            "bodies": bodies, "mappers": mappers,
            "limitations": ["capsules fitted to the skin (not DS3's authored ragdoll)", "native joint limits / motion settings"]}


if __name__ == "__main__":
    data = build(sys.argv[1], Path(sys.argv[2]))
    write_json(Path(sys.argv[3]), data)
    print(f"{len(data['bodies'])} skin-fitted bodies: " + ", ".join(f"{b['name']} r{b['radius']:.2f}" for b in data["bodies"]))
